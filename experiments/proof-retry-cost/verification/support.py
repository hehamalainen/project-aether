"""Field roster, proof grammar and serialization from the measured Rust trial."""

import hashlib
import json
import re

TASKS = (
    ("retries", ""),
    ("review_blocks", ""),
    ("capacity", ""),
    ("spend", ""),
    ("balance", ""),
    ("slack", ""),
    ("stop_reason", ""),
    ("shortfall", ""),
    ("price_ceiling", ""),
    ("discount", ""),
    ("stress_retries", ""),
)
NAMES = tuple(name for name, _ in TASKS[:6])


def sha(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()


def validate(fragment: str, mode: str, step: int) -> None:
    """Constrain inputs to first-order arithmetic over already accepted functions."""
    if (
        not isinstance(fragment, str)
        or not 0 < len(fragment) <= 6000
        or not re.fullmatch(r"[a-zA-Z0-9_ \t\r\n;,:{}()<>+*/%=&|!\-]+", fragment)
    ):
        raise ValueError(f"{mode} must be a nonempty string of simple arithmetic")
    if any(item in fragment for item in ("::", "//", "/*", "*/", "->", "=>{")):
        raise ValueError(f"{mode} contains a disallowed token")
    stack = []
    for char in fragment:
        if char in "{(":
            stack.append(char)
        elif char in "})" and (not stack or stack.pop() != {"}": "{", ")": "("}[char]):
            raise ValueError(f"{mode} unbalanced delimiters")
    if stack:
        raise ValueError(f"{mode} unbalanced delimiters")
    words = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", fragment))
    allowed = {"a", "b", "c", "u8", "u16", "u32", "as", "if", "else", "true", "false"}
    names = {name for name, _ in TASKS[:step]}
    if mode == "body":
        allowed.update(names)
    else:
        allowed.add("int")
        allowed.update("s_" + s for s in names)
    if mode == "proof":
        allowed.update(("assert", "by", "nonlinear_arith"))
        if "{" in fragment or not fragment.strip().startswith("assert"):
            raise ValueError("use only entry assertions, no surrounding proof block")
    else:
        allowed.add("let")
        locals_ = set(re.findall(r"\blet\s+([A-Za-z_][A-Za-z0-9_]*)\b", fragment))
        if locals_.intersection(
            "fn mod use impl unsafe assume assert admit return while for loop static const extern external proof requires ensures pub type exec axiom trait spec mut let broadcast self verus verifier ghost tracked".split()
        ):
            raise ValueError(f"{mode} invalid binding")
        allowed.update(locals_)
    if words - allowed:
        raise ValueError(f"{mode} unsupported identifiers: {sorted(words - allowed)[:6]}")
    if re.search(r"\w\s*!\s*[^=]", fragment):
        raise ValueError("macros forbidden")


def assemble(parent: str, step: int, answer: dict, hint: str = "") -> str:
    name = TASKS[step][0]
    proof = "\n".join(s for s in [hint, answer.get("proof", "")] if s)
    ghost = "proof {\n" + proof + "\n}\n" if proof else ""
    return (
        parent
        + f"""
verus! {{
pub open spec fn s_{name}(a:u8,b:u8,c:u8)->int {{
{answer["spec"]}
}}
pub fn {name}(a: u8, b: u8, c: u8) -> (r: u8)
 ensures r as int == s_{name}(a,b,c)
{{
{ghost}{answer["body"]}
}}
}}
"""
    )


def hints(parent: str) -> dict[str, str]:
    """Find the most recent donor for each distinct nonempty entry block."""
    result = {}
    for i, (name, _) in enumerate(TASKS):
        key = "pub fn " + name + "("
        if key not in parent:
            break
        tail = parent.split(key, 1)[1].split("\n{\n", 1)[1]
        if tail.startswith("proof {\n"):
            block = tail[8:].split("\n}\n", 1)[0].strip()
            validate(block, "proof", i)
            result[block] = name
    return dict(reversed(list(result.items())))


def locked(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def shape(obj: dict, switching: bool) -> bool:
    def field(val) -> bool:
        return (
            isinstance(val, dict)
            and set(val) in ({"body", "spec"}, {"body", "spec", "proof"})
            and all(isinstance(s, str) for s in val.values())
        )

    if not switching:
        return field(obj)
    edits = obj.get("edits")
    return (
        set(obj) == {"edits"}
        and isinstance(edits, dict)
        and bool(edits)
        and set(edits) <= set(NAMES)
        and all(field(v) for v in edits.values())
    )


def complete(report: dict, step: int) -> bool:
    checks = report.get("verification-results", {})
    funcs = report.get("func-details", {})
    return (
        checks.get("success") is True
        and checks.get("is-verifying-entire-crate") is True
        and checks.get("encountered-error") is False
        and checks.get("encountered-vir-error") is False
        and checks.get("errors") == 0
        and checks.get("verified", 0) >= 2 * (step + 1)
        and all(
            isinstance(funcs.get("series::" + prefix + name), dict)
            for name, _ in TASKS[: step + 1]
            for prefix in ("", "bind_")
        )
    )
