"""Small deterministic proof search. Candidate assertions carry no trust.

Mine unsigned operands, earlier calls and constant caps in the supported fragment.
Unrecognized expressions give no evidence. Only Verus can establish a candidate.
"""

from copy import deepcopy
from dataclasses import dataclass
import re
from support import hints, sha, validate, shape, NAMES, locked, TASKS

MAX_BYTE = (1 << 8) - 1
CASE_LIMIT = 8
RULES = ("products", "cases", "ranges", "wide_products")
MAX_ASSERTIONS = 32


@dataclass(frozen=True)
class Term:
    expr: str
    upper: int
    helper: bool = False


def caps(parent: str, step: int) -> dict[str, int]:
    """Suggest, never assume, a range for each earlier u8 contract."""
    limits = {}
    for name, _ in TASKS[:step]:
        marker = "pub open spec fn s_" + name + "("
        if marker not in parent:
            continue
        spec = (
            parent.split(marker, 1)[1].split("->int {", 1)[-1].split("\npub fn ", 1)[0]
        )
        # An upper clamp may occur inside a condition. Even a coincidental match
        # only suggests a lemma, which must be discharged with no preconditions.
        guesses = []
        for m in re.finditer(r"(?<![=<>])>\s*(\d{1,3})\s*\{\s*(\d{1,3})\s*\}", spec):
            if m[1] == m[2] and 0 < int(m[1]) < MAX_BYTE:
                guesses.append(int(m[1]))
        for m in re.finditer(
            r"\bif\s+(\d{1,3})\s*<\s*[^{};]{1,250}\{\s*(\d{1,3})\s*\}", spec
        ):
            if m[1] == m[2] and 0 < int(m[1]) < MAX_BYTE:
                guesses.append(int(m[1]))
        limits[name] = min(guesses, default=MAX_BYTE)
    return limits


# This lexer is a hint miner, not a Rust evaluator. No model text is interpolated
# into proof output. Only canonical symbols from TASKS, a/b/c and integers survive.
TOKENS = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|==|!=|>=|<=|&&|\|\||\S")


def mine(field: dict, bounds: dict) -> tuple[list[Term], list[tuple[Term, Term]]]:
    used = {}
    pairs = {}
    for kind in ("body", "spec"):
        aliases = {v: Term(f"({v} as int)", MAX_BYTE) for v in ("a", "b", "c")}
        symbols = {
            ("" if kind == "body" else "s_") + name: Term(f"s_{name}(a,b,c)", cap, True)
            for name, cap in bounds.items()
        }
        for chunk in field[kind].split(";"):
            tokens = TOKENS.findall(chunk)
            # Strip only syntax irrelevant to *suggesting* a range. A wrong
            # guess can cost a failed check, never change the submitted program.
            if "=" in tokens and tokens[0:1] == ["let"]:
                dest = tokens[1]
                tokens = tokens[tokens.index("=") + 1 :]
            else:
                dest = None
            flat = []
            j = 0
            while j < len(tokens):
                word = tokens[j]
                if word in symbols and tokens[j + 1 : j + 8] == [
                    "(",
                    "a",
                    ",",
                    "b",
                    ",",
                    "c",
                    ")",
                ]:
                    term = symbols[word]
                    j += 8
                elif word in aliases:
                    term = aliases[word]
                    j += 1
                elif word == "as" and tokens[j + 1 : j + 2] in (
                    ["u8"],
                    ["u16"],
                    ["u32"],
                    ["int"],
                ):
                    j += 2
                    continue
                elif word in ("(", ")"):
                    j += 1
                    continue
                else:
                    flat.append(word)
                    j += 1
                    continue
                used[term] = None
                flat.append(term)
            for i, op in enumerate(flat):
                if (
                    op == "*"
                    and 0 < i < len(flat) - 1
                    and isinstance(flat[i - 1], Term)
                    and isinstance(flat[i + 1], Term)
                ):
                    pairs[(flat[i - 1], flat[i + 1])] = None
            if dest is not None:
                if len(flat) == 1 and isinstance(flat[0], Term):
                    aliases[dest] = flat[0]
                else:
                    aliases.pop(dest, None)
    return list(used)[:8], list(pairs)[:4]


def assertions(field: dict, bounds: dict, rule: str) -> list[str]:
    terms, pairs = mine(field, bounds)
    lines = []

    def add(expr: str, nonlinear: bool = False):
        line = f"assert({expr})" + (" by(nonlinear_arith)" if nonlinear else "") + ";"
        if line not in lines and line not in field.get("proof", ""):
            lines.append(line)

    if rule in ("products", "wide_products"):

        def upper(t):
            return MAX_BYTE if rule == "wide_products" else t.upper

        for a, b in pairs:
            for t in (a, b):
                add(f"{t.expr} <= {upper(t)}")
            add(f"{a.expr} * {b.expr} <= {upper(a) * upper(b)}", True)
    elif rule == "cases":
        for t in terms:
            if not t.helper or t.upper > CASE_LIMIT:
                continue
            add(f"0 <= {t.expr} && {t.expr} <= {t.upper}")
            add(" || ".join(f"{t.expr} == {n}" for n in range(t.upper + 1)))
            for a, b in pairs:
                if t not in (a, b):
                    continue
                other = b if t == a else a
                for n in range(t.upper + 1):
                    add(
                        f"{t.expr} == {n} ==> {a.expr} * {b.expr} == {n} * {other.expr}"
                    )
    elif rule == "ranges":
        for t in terms:
            if t.helper:
                add(f"0 <= {t.expr} && {t.expr} <= {t.upper}")
        for a, b in pairs:
            add(
                f"0 <= {a.expr} * {b.expr} && {a.expr} * {b.expr} <= {a.upper * b.upper}",
                True,
            )
    else:
        raise ValueError("unrecognized search strategy")
    return lines[:MAX_ASSERTIONS]


def search(parent: str, step: int, switch: bool, draft: dict, seen: set):
    """Generate proof-only variants for this intact submission. Preserve all code and specs."""
    if not shape(draft, switch):
        return
    bounds = {} if switch else caps(parent, step)
    longest = max(map(len, hints(parent)), default=0)
    for rule in RULES:
        result = deepcopy(draft)
        edits = result["edits"] if switch else {TASKS[step][0]: result}
        additions = {}
        for name, field in sorted(edits.items()):
            idx = NAMES.index(name) if switch else step
            try:
                validate(field["body"], "body", 6 if switch else step)
                validate(field["spec"], "spec", 6 if switch else step)
                original = field.get("proof", "")
                if original:
                    validate(original, "proof", idx)
                lines = assertions(field, bounds, rule)
                if not lines:
                    continue
                proof = "\n".join(lines + ([original] if original else []))
                if len(proof) + longest + 1 > 6000:
                    continue
                validate(proof, "proof", idx)
            except ValueError:
                continue
            field["proof"] = proof
            additions[name] = lines
        key = sha(locked(result))
        if not additions or key in seen:
            continue
        seen.add(key)
        yield (
            dict(rule=rule, assertions=additions, source_sha256=sha(locked(draft))),
            result,
        )
