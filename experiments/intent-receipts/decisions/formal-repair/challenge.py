"""Re-run the executable receipt proof and independent negative controls."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENTRY = Path("aether-rs/crates/services/src/receipt_verus.rs")
CORE = ENTRY.with_name("receipt_core.rs")
CONTROLS = [
    ("unchanged", "", ""),
    ("match prefixes", "if a.len() != b.len()", "if a.len() > b.len()"),
    ("prefer last inclusion", "if landing.is_none() && contains_id", "if contains_id"),
    ("ignore inclusion if active", "if included_in_promotion {", "if included_in_promotion && !is_pending_status {"),
    ("choose first history row", "let promotion = &rows[i]", "let promotion = &rows[0]"),
    ("ignore current sequence", "same_id(id, &promotion.to_head_id) && sequence == promotion.to_head_sequence", "same_id(id, &promotion.to_head_id)"),
    ("claim every batch", "None => gate.in_snapshot,", "None => true,"),
    ("forget gate errors", "matches!(gate.status, GateStatus::Fail | GateStatus::Error)", "matches!(gate.status, GateStatus::Fail)"),
    ("mask a failure", "_ if gate => Reason::GateFailed", "_ if gate => Reason::AwaitingPromotion"),
    ("ignore archived errors", "matches!(statuses[i], GateStatus::Fail | GateStatus::Error)", "matches!(statuses[i], GateStatus::Fail)"),
    ("accept nonmembers", "if !contains_id(&attempt.members, target)", "if false"),
    ("ignore direct assignment", "if !same_id(id, target)", "if false"),
    ("drop discarded gate failures", "has_failed_gate(gates, target) || has_failed_attempt(attempts, target)", "has_failed_gate(gates, target)"),
    ("trust stale canonical bit", "(current, recorded)", "(recorded, recorded)"),
    ("overwrite raw canonical bit", "(current, recorded)", "(current, current)"),
]


def check(root: Path, label: str, old: str, new: str) -> dict:
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        for src in [ENTRY, CORE]:
            (dest / src).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / src, dest / src)
        if old:
            text = (dest / CORE).read_text()
            if text.count(old) != 1:
                raise ValueError(f"{label} needs exactly one match")
            (dest / CORE).write_text(text.replace(old, new))
        result = subprocess.run(
            [os.environ["VERUS"], "--no-cheating", "--compile", "--output-json",
             "--crate-type=lib", "--crate-name", "candidate", "--edition=2021", str(ENTRY)],
            cwd=dest, capture_output=True, text=True, timeout=90, check=False,
        )
        output = json.loads(result.stdout)
        verdict = output["verification-results"]
        if not old:
            valid = result.returncode == 0 and verdict["success"] and verdict["verified"] > 0
        else:
            valid = (
                result.returncode != 0 and not verdict["success"]
                and not verdict.get("encountered-vir-error") and verdict.get("errors", 0) > 0
                and ("postcondition not satisfied" in result.stderr or "invariant not satisfied" in result.stderr)
            )
        if not valid:
            raise RuntimeError(f"{label}: {verdict} {result.stderr[:800]}")
        return {"change": label, "before": old, "after": new, "exit": result.returncode,
                "verified": verdict["verified"], "errors": verdict["errors"],
                "diagnostic": next((line for line in result.stderr.splitlines() if line.startswith("error:")), "")}


if __name__ == "__main__":
    print(json.dumps([check(Path(sys.argv[1]), *case) for case in CONTROLS], indent=2))
