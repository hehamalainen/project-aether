"""Reject executable producer and persistence mutations using real gate tests."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PRODUCER = "services/src/promotion_orchestrator.rs"
ARCHIVE = "services/src/receipt_attempts.rs"
SINGLE = "pending_failure_survives_reopen_and_successful_retry"
MIXED = "mixed_fallback_preserves_winner_even_if_archive_rolls_back"
CASES = [
    ("unchanged", None, "", "", None),
    ("drop initial attempt", PRODUCER, 'attempts.capture("initial", &included, &gate_results);', "", SINGLE),
    ("drop fallback attempt", PRODUCER, 'attempts.capture("fallback", std::slice::from_ref(&p), &gate_results);', "", SINGLE),
    ("include prefiltered proposal", PRODUCER, 'attempts.capture("initial", &included,', 'attempts.capture("initial", proposals,', MIXED),
    ("truncate diagnostic", ARCHIVE, "results: results.to_vec(),",
     "results: results.iter().cloned().map(|mut g| { g.stderr = None; g }).collect(),", SINGLE),
    ("fail the request on archive error", ARCHIVE, 'tracing::error!(%error, "Could not retain failed promotion gate evidence");',
     'panic!("archive error {error}");', MIXED),
    ("restored", None, "", "", None),
]


def run(root: Path) -> list[dict]:
    reports = []
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "project"
        # Preserve modes but refresh times when a Cargo target is reused.
        shutil.copytree(root, dest, copy_function=shutil.copy)
        for label, file, old, new, expected_failure in CASES:
            if file:
                source = dest / "aether-rs/crates" / file
                original = source.read_text()
                if original.count(old) != 1:
                    raise RuntimeError(f"Ambiguous mutation for {label}")
                source.write_text(original.replace(old, new))
            result = subprocess.run(
                ["cargo", "test", "--offline", "--locked", "--manifest-path", "aether-rs/Cargo.toml",
                 "-p", "server", "--bin", "server", "receipt_http_tests::failed_attempts"],
                cwd=dest, env={**os.environ, "TMPDIR": tmp},
                capture_output=True, text=True, timeout=300, check=False,
            )
            if file:
                source.write_text(original)
            if expected_failure:
                valid = (
                    result.returncode != 0 and "test result: FAILED" in result.stdout
                    and f"{expected_failure} ... FAILED" in result.stdout
                )
            else:
                valid = result.returncode == 0 and "3 passed" in result.stdout
            if not valid:
                raise RuntimeError(f"{label} {result.stdout[-1000:]} {result.stderr[-1000:]}")
            reports.append({"change": label, "exit": result.returncode, "failed_tests": [
                line.split("::")[-1].split()[0] for line in result.stdout.splitlines()
                if line.startswith("test ") and line.endswith("... FAILED")
            ]})
    return reports


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
