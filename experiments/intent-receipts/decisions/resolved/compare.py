"""Exercise both incoming pure decisions and their actual SQLite history order."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

RUST = """
mod codex;
mod google;
use google::{KernelPromotionRecord, KernelProposalContext, KernelProposalStatus};

fn main() {
    let codex_order: [i64; 2] = CODEX_ORDER;
    let google_order: [i64; 2] = GOOGLE_ORDER;
    let history = google_order.map(|seq| KernelPromotionRecord {
        promotion_id: seq as u64, to_head_id: seq as u64, to_head_sequence: seq,
        includes_target: true, excludes_target: false,
    });
    let google = |status, rows: &[KernelPromotionRecord]| {
        let ctx = KernelProposalContext {
            proposal_id: 100, status, repo_head_id: Some(9), repo_head_sequence: 9,
        };
        google::derive_receipt_from_evidence(ctx, rows, &[], &[], &[])
    };
    let pending = google(KernelProposalStatus::Pending, &history[..1]);
    let promoted = google(KernelProposalStatus::Promoted, &history);
    println!("{:?} {:?} {} {}", codex::decide(true, true), pending.outcome,
        codex_order[0], promoted.revision.unwrap().head_sequence);
}
"""


def history_order(source: Path, pattern: str) -> list[int]:
    statement = re.search(pattern, source.read_text()).group(1)
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE aether_promotions(id TEXT, repo_id TEXT, to_head_id TEXT, "
        "to_head_sequence INTEGER, included_proposals TEXT, created_at INTEGER)"
    )
    for n in (3, 9):
        db.execute(
            "INSERT INTO aether_promotions VALUES (?,?,?,?,?,?)",
            (f"m{n}", "r", f"h{n}", n, '["p"]', n),
        )
    db.row_factory = sqlite3.Row
    result = [row["to_head_sequence"] for row in db.execute(statement, ("r",))]
    db.close()
    return result


def compare(codex: Path, google: Path) -> dict:
    c = codex / "aether-rs/crates"
    g = google / "aether-rs/crates"
    c_order = history_order(
        c / "server/src/main.rs",
        r'"(SELECT id, to_head_id, to_head_sequence, included_proposals[^"]+ORDER BY created_at DESC)"',
    )
    g_order = history_order(
        g / "services/src/receipt_service.rs", r'LIST_PROMOTIONS: &str =\s*"([^"]+)"'
    )
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        src = dest / "src"
        src.mkdir()
        (dest / "Cargo.toml").write_text(
            '[package]\nname = "receipt_compare"\nversion = "0.1.0"\nedition = "2021"\n'
        )
        (dest / "Cargo.lock").write_text(
            'version = 4\n\n[[package]]\nname = "receipt_compare"\nversion = "0.1.0"\n'
        )
        shutil.copyfile(c / "services/src/promotion_receipt.rs", src / "codex.rs")
        shutil.copyfile(g / "services/src/receipt_core.rs", src / "google.rs")
        (src / "main.rs").write_text(
            RUST.replace("CODEX_ORDER", str(c_order)).replace("GOOGLE_ORDER", str(g_order))
        )
        result = subprocess.run(
            ["cargo", "run", "--offline", "--locked", "--quiet"],
            cwd=dest, capture_output=True, text=True, timeout=90, check=True,
        )
        cp, gp, cs, gs = result.stdout.split()
        return {
            "pending_with_inclusion_at_3": {"codex": cp, "google": gp},
            "promoted_with_inclusions_at_3_and_9": {
                "codex_sql_order": c_order, "google_sql_order": g_order,
                "codex_first_match": int(cs), "google_first_match": int(gs),
            },
        }


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
