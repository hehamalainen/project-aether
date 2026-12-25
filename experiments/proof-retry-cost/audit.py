"""Recompute the six workflow comparisons from anonymous usage rows."""

from collections import Counter
import csv
from itertools import product
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
STUDIES = ("add", "switch", "replace", "reuse", "brace", "assert")
PAIRED = {"reuse", "brace", "assert"}
PROVIDERS = ("codex", "gemini")
FIELDS = "study call provider run step phase stage scope common_parent fresh cached visible reasoning".split()


EXTRA = "model_us base_verus base_us alt_verus alt_us tried proved hint_verus hint_us".split()
FIELDS.extend(EXTRA)
# The final study records task totals on its first model call, including all retries.
DETAIL = """matched_tasks divergent_tasks direct_tasks direct_model_us direct_hint_us
    other_calls step6_saved step6_direct step6_migration_saved step6_addition_saved
    tried proved hint_verus hint_us base_verus base_us alt_verus alt_us physical_verus""".split()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read():
    with (ROOT / "receipts.csv").open(newline="", encoding="utf-8") as src:
        reader = csv.DictReader(src)
        require(reader.fieldnames == FIELDS, "unexpected receipt columns")
        rows = list(reader)
    ids = Counter()
    for n, r in enumerate(rows, 2):
        bad = f"invalid receipt on line {n}"
        require(None not in r and None not in r.values(), bad)
        for k in ("call", "step", "fresh", "cached", "visible", "reasoning"):
            require(re.fullmatch(r"0|[1-9][0-9]*", r[k]), bad)
            r[k] = int(r[k])
        tag = r["study"]
        ids[tag] += 1
        require(tag in STUDIES and r["call"] == ids[tag] and r["provider"] in PROVIDERS, bad)
        require(r["run"] in (("r1", "r2") if tag in PAIRED else ("r1",)), bad)
        require(1 <= r["step"] <= 10 and r["scope"] in ("base", "alt", "both"), bad)
        require(
            r["phase"] == "addition"
            or (r["phase"] == "migration" and r["step"] == 6 and tag != "add"),
            bad,
        )
        require(
            re.fullmatch(r"author|tests|review\d*|repair\d+|testfix\d+", r["stage"]),
            bad,
        )
        if tag in PAIRED:
            require(r["common_parent"] in ("0", "1"), bad)
            require(r["scope"] != "both" or r["common_parent"] == "1", bad)
            require(r["stage"] == "author" or r["stage"].startswith("repair"), bad)
        else:
            require(r["common_parent"] == "", bad)
            require(
                (r["scope"] == "both") == (r["stage"] == "tests" and tag != "replace"),
                bad,
            )
        wanted = set()
        if tag == "assert":
            wanted.add("model_us")
            if r["stage"] == "author":
                if r["scope"] != "alt":
                    wanted.update(("base_verus", "base_us"))
                if r["scope"] != "base":
                    wanted.update(
                        (
                            "alt_verus",
                            "alt_us",
                            "tried",
                            "proved",
                            "hint_verus",
                            "hint_us",
                        )
                    )
        for k in EXTRA:
            if k in wanted:
                require(re.fullmatch(r"0|[1-9][0-9]*", r[k]), bad)
                r[k] = int(r[k])
            else:
                require(r[k] == "", bad)
                r[k] = 0
        if tag == "assert":
            require(0 <= r["proved"] <= r["tried"] <= 1, bad)
            require(r["tried"] <= r["hint_verus"] <= r["alt_verus"], bad)
            require(bool(r["tried"]) == bool(r["hint_verus"]) == bool(r["hint_us"]), bad)
            require(0 <= r["hint_us"] <= r["alt_us"], bad)
        r["uncached"] = r["fresh"] + r["visible"] + r["reasoning"]
        r["total"] = r["uncached"] + r["cached"]
    return rows


def compare(tag, provider, rows):
    runs = ("r1", "r2") if tag in PAIRED else ("r1",)
    providers = PROVIDERS if provider == "all" else (provider,)
    expected = set(product(providers, runs, range(1, 11)))
    checkpoints = {(*k, "addition") for k in expected}
    if tag != "add":
        checkpoints.update((p, r, 6, "migration") for p, r in product(providers, runs))
    steps = {}
    result = dict(study=tag, provider=provider, pairs=len(expected))
    total = {}
    for side in ("base", "alt", "both", "physical"):
        entries = [r for r in rows if side == "physical" or r["scope"] in ("both", side)]
        total[side] = sum(r["total"] for r in entries)
        result[side + "_calls"] = len(entries)
        result[side + "_tokens"] = total[side]
        if side in ("base", "alt"):
            result[side + "_uncached"] = sum(r["uncached"] for r in entries)
            by_step = Counter()
            authors = Counter()
            for r in entries:
                key = r["provider"], r["run"], r["step"]
                by_step[key] += r["total"]
                if r["stage"] == "author":
                    authors[(*key, r["phase"])] += 1
            require(
                authors == Counter(checkpoints),
                f"author checkpoints missing or repeated in {tag}/{side}",
            )
            steps[side] = by_step
    require(
        total["physical"] + total["both"] == total["base"] + total["alt"],
        "double counting",
    )
    diff = [steps["alt"][key] - steps["base"][key] for key in expected]
    result.update(
        fewer=sum(d < 0 for d in diff),
        equal=diff.count(0),
        more=sum(d > 0 for d in diff),
        delta=total["alt"] - total["base"],
        delta_pct=f"{100 * (total['alt'] - total['base']) / total['base']:+.2f}",
    )
    if tag in PAIRED:
        same = [r for r in rows if r["common_parent"] == "1"]
        require(all(r["scope"] != "alt" for r in same), "check same-parent attribution")
        omitted = [r for r in same if r["scope"] == "base"]
        require(
            all(r["stage"].startswith("repair") for r in omitted),
            "omitted call was not a retry",
        )
        direct = sum(r["total"] for r in omitted)
        result.update(
            direct_calls=len(omitted),
            direct_saved=direct,
            direct_uncached=sum(r["uncached"] for r in omitted),
            other_saved=-result["delta"] - direct,
        )
    else:
        result.update(direct_calls="", direct_saved="", direct_uncached="", other_saved="")
    result.update(dict.fromkeys(DETAIL, ""))
    if tag == "assert":
        details(rows, result)
    return result


def details(rows, result):
    """Check that the direct difference is confined to shared drafts."""
    tasks = {}
    for r in rows:
        key = r["provider"], r["run"], r["step"], r["phase"]
        tasks.setdefault(key, []).append(r)
    direct = []
    matched = 0
    direct_tasks = 0
    direct_hint_us = 0
    other_saved = 0
    other_calls = 0
    physical_verus = 0
    sixth = Counter()
    for key, entries in tasks.items():
        parents = {r["common_parent"] for r in entries}
        require(len(parents) == 1, "inconsistent parent attribution")
        same = parents == {"1"}
        authors = [r for r in entries if r["stage"] == "author"]
        require(
            same == (len(authors) == 1 and authors[0]["scope"] == "both"),
            "invalid draft pairing",
        )
        delta = sum(
            r["total"] * (int(r["scope"] == "base") - int(r["scope"] == "alt")) for r in entries
        )
        if key[2] == 6:
            sixth[key[3]] += delta
        if same:
            matched += 1
            first = authors[0]
            retries = [r for r in entries if r["scope"] == "base"]
            require(
                bool(retries) == bool(first["proved"]),
                "direct retries lack a successful local proof",
            )
            if retries:
                direct_tasks += 1
                direct.extend(retries)
                direct_hint_us += first["hint_us"]
            # The initial verification of this same draft is shared once.
            physical_verus += first["base_verus"] + first["hint_verus"]
        else:
            other_saved += delta
            other_calls += sum(
                int(r["scope"] == "base") - int(r["scope"] == "alt") for r in entries
            )
            physical_verus += sum(r["base_verus"] + r["alt_verus"] for r in entries)
    require(
        sum(r["total"] for r in direct) == result["direct_saved"],
        "direct retries differ",
    )
    require(other_saved == result["other_saved"], "different-parent comparison failed")
    require(
        result["base_calls"] - result["alt_calls"] == other_calls + len(direct),
        "unaccounted calls",
    )
    result.update(
        matched_tasks=matched,
        divergent_tasks=len(tasks) - matched,
        direct_tasks=direct_tasks,
        direct_model_us=sum(r["model_us"] for r in direct),
        direct_hint_us=direct_hint_us,
        other_calls=other_calls,
        step6_saved=sum(sixth.values()),
        step6_direct=sum(r["total"] for r in direct if r["step"] == 6),
        step6_migration_saved=sixth["migration"],
        step6_addition_saved=sixth["addition"],
        physical_verus=physical_verus,
    )
    for k in EXTRA[1:]:
        result[k] = sum(r[k] for r in rows)


def calculate():
    rows = read()
    return [
        compare(
            tag,
            p,
            [r for r in rows if r["study"] == tag and (p == "all" or r["provider"] == p)],
        )
        for tag in STUDIES
        for p in (*PROVIDERS, "all")
    ]


def main():
    report = calculate()
    if sys.argv[1:] == ["--csv"]:
        writer = csv.DictWriter(sys.stdout, fieldnames=report[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(report)
        return
    require(len(sys.argv) == 1, "use audit.py or audit.py --csv")
    with (ROOT / "results.csv").open(newline="", encoding="utf-8") as src:
        expected = list(csv.DictReader(src))
    require(
        [{k: str(v) for k, v in row.items()} for row in report] == expected,
        "recomputed values differ from results.csv",
    )
    print("Study     Provider   Base tokens   Alt tokens     Change    Fewer / tied / more")
    for r in report:
        print(
            f"{r['study']:9} {r['provider']:8} {r['base_tokens']:>12,} {r['alt_tokens']:>12,} {r['delta_pct']:>9}%     {r['fewer']:>2} / {r['equal']:>2} / {r['more']:>2}"
        )
    totals = [r for r in report if r["provider"] == "all"]
    for r in totals:
        if r["study"] in PAIRED:
            noun = "call" if r["direct_calls"] == 1 else "calls"
            print(
                f"{r['study']} directly avoided {r['direct_calls']} {noun} ({r['direct_saved']:,} tokens), remaining observed gap {r['other_saved']:,}."
            )
    r = totals[-1]
    print(
        f"At change six the observed gap was {r['step6_saved']:,} tokens. Directly avoided retries accounted for {r['step6_direct']:,}."
    )
    print(
        f"Local hints worked on {r['proved']} of {r['tried']} tasks and used {r['hint_verus']} Verus runs ({r['hint_us'] / 1e6:.3f} s)."
    )
    print(
        f"Checked {sum(r['physical_calls'] for r in totals)} recorded calls and {len(report)} comparisons."
    )


if __name__ == "__main__":
    main()
