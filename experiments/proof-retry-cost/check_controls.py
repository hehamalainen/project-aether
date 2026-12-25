"""Check that edited accounting rows and proof fixtures fail closed in private copies."""

from pathlib import Path
import csv
import json
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent


def run(folder, script, error=None):
    cmd = [sys.executable, "-B", script]
    result = subprocess.run(cmd, cwd=folder, timeout=60, capture_output=True, text=True)
    if error is None:
        if result.returncode:
            raise RuntimeError(result.stderr)
    elif result.returncode == 0 or error not in result.stderr:
        raise RuntimeError("expected " + error + " but saw " + result.stderr)


def wrong_row(folder, rows, key, field, value, expected):
    working = [dict(r) for r in rows]
    if key is None:
        row = working[0]
    else:
        scope, stage, step = key
        row = next(
            r
            for r in working
            if r["study"] == "assert"
            and r["scope"] == scope
            and r["stage"] == stage
            and r["step"] == step
        )
    if row[field] == value:
        raise ValueError("control must change the receipt")
    row[field] = value
    with (folder / "receipts.csv").open("w", newline="", encoding="utf-8") as dest:
        writer = csv.DictWriter(dest, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(working)
    run(folder, "audit.py", expected)


def main():
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work) / "cases"
        shutil.copytree(HERE, folder)
        run(folder, "audit.py")
        run(folder, "verification/replay.py")
        with (folder / "receipts.csv").open(encoding="utf-8", newline="") as src:
            rows = list(csv.DictReader(src))
        shared = ("both", "author", "3")
        retry = ("base", "repair1", "3")
        miss = "recomputed values differ"
        bad = "invalid receipt"
        cases = [
            (None, "fresh", str(int(rows[0]["fresh"]) + 1), miss),
            (None, "scope", "bogus", bad),
            (None, "reasoning", "-1", bad),
            (retry, "common_parent", "0", "inconsistent parent attribution"),
            (shared, "proved", "0", "lack a successful local proof"),
            (shared, "hint_verus", "0", bad),
            (("alt", "author", "6"), "base_verus", "1", bad),
            (retry, "cached", "1", miss),
        ]
        for c in cases:
            wrong_row(folder, rows, *c)
        path = folder / "verification/cases.json"
        for field, message in (
            ("failed", "changed input"),
            ("verified", "proof digest changed"),
            ("assertion_source", "draft changed"),
        ):
            fixture = json.loads((HERE / "verification/cases.json").read_text())
            fixture["programs"]["r1"][field] = "0" * 64
            path.write_text(json.dumps(fixture))
            run(folder, "verification/replay.py", message)
        print("Rejected eight altered receipts and three altered proof digests.")


if __name__ == "__main__":
    main()
