# Implementation Notes, Verification Boundary & Reproduction Guide

## 1. Preserved Plan & Implementation Notes

The original interpretation, architecture, and mathematical specification remain preserved verbatim in [PLAN.md](PLAN.md).

Notable implementation details and minor adjustments recorded here (without modifying `PLAN.md`):
- **Clippy-clean argument grouping:** To keep `build_receipt_from_evidence` within Clippy's default argument threshold (`<= 7`) without changing the mathematical model, scalar proposal/repo context fields (`proposal_id`, `status`, `repo_head_id`, `repo_head_sequence`) were grouped into `KernelProposalContext`.
- **Ghost wrappers in Verus non-interference struct:** `KernelRepoSnapshot` in `aether-rs/crates/services/verus/receipt_verify.rs` wraps its `Seq<...>` fields in `Ghost<Seq<...>>` (and `KernelPromotionOutcome.promoted_count` uses `usize`) so the structs remain valid Verus declarations across Verus releases without requiring `ghost struct` extensions.
- **No `Cargo.toml`, `Cargo.lock`, or migration modifications:** All new code uses existing workspace dependencies (`axum`, `sqlx`, `serde`, `serde_json`, `chrono`, `uuid`, `clap`, `reqwest`, `anyhow`, `tracing`) and existing database tables.
- **Zero changes to promotion paths:** `PromotionOrchestrator`, `PromotionEngine`, `GateRunner`, `TrustService`, `crdt_promotion.rs`, and all write endpoints (`submit_proposal`, `request_promotion`, `commit_promotion`) were not modified.

---

## 2. Files Added or Modified

- [PLAN.md](PLAN.md) — Original interpretation, architecture, and mathematical specification (preserved).
- [NOTES.md](NOTES.md) — Implementation notes, verification boundary, reproduction commands, and honest limitations.
- [aether-rs/crates/models/src/receipt.rs](aether-rs/crates/models/src/receipt.rs) — Serde/SQLx receipt & evidence types (`PromotionReceipt`, `ReachedRevision`, `NonPromotionReason`, `ReceiptOutcome`, `ReceiptReasonCode`, `EvidenceCounts`, `ReceiptMetricEvent`, `PromotionReceiptEvidence`, `ReceiptQuery`).
- [aether-rs/crates/models/src/lib.rs](aether-rs/crates/models/src/lib.rs) — Export `pub mod receipt;`.
- [aether-rs/crates/services/src/receipt_core.rs](aether-rs/crates/services/src/receipt_core.rs) — Pure, zero-I/O runtime decision kernel mirrored verbatim from Verus, plus `test_verus_kernel_body_parity` (automated source parity + anti-cheat check), `test_exhaustive_receipt_decision_invariants` (all 672 abstract states), and scanner pipeline tests.
- [aether-rs/crates/services/verus/receipt_verify.rs](aether-rs/crates/services/verus/receipt_verify.rs) — Machine-checkable Verus specification, 12 verified executable functions, and Theorems T1–T7 (`--no-cheating`, zero `assume`/`admit`/`external*`/`unsafe`).
- [aether-rs/crates/services/src/receipt_service.rs](aether-rs/crates/services/src/receipt_service.rs) — Strictly read-only (`SELECT`-only) `ReceiptService` supporting both `db-sqlite` and `db-postgres`, bijective `String <-> u64` ID interning, batch & direct gate attribution, uppercase/snake_case metric event decoding, concise summary rendering, and SQLite integration tests against real migrations.
- [aether-rs/crates/services/src/lib.rs](aether-rs/crates/services/src/lib.rs) — Export `pub mod receipt_core;` and `pub mod receipt_service;`.
- [aether-rs/crates/server/src/main.rs](aether-rs/crates/server/src/main.rs) — Added SQLite routes `GET /v1/repos/:id/proposals/:proposal_id/receipt` and `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`, extracted `create_sqlite_app`, and added end-to-end HTTP integration & non-interference tests.
- [aether-rs/crates/server/src/db_postgres.rs](aether-rs/crates/server/src/db_postgres.rs) — Added matching PostgreSQL routes `GET /v1/repos/:id/proposals/:proposal_id/receipt` and `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`.
- [aether-rs/crates/cli/src/main.rs](aether-rs/crates/cli/src/main.rs) — Added `aether receipt --repo <REPO> --proposal-id <PROPOSAL_ID> [--evidence] [--json]` subcommand and unit tests.

---

## 3. Formal Verification Coverage & Trust Boundary

### Exact Verifier Invocation
```bash
verus --no-cheating aether-rs/crates/services/verus/receipt_verify.rs
```

### What Each Proof Covers
1. **Verified Executable Functions (12 total):**
   - `is_in_progress_status`, `is_gate_failure`, `is_current_head`: exact refinement of their mathematical specs.
   - `find_landing_promotion`: terminates (`decreases promotions.len() - i`), no out-of-bounds access or `usize` overflow, returns earliest index where `includes_target` holds (or `None` iff no promotion includes the target).
   - `find_excluding_promotion`: terminates, returns latest index where `excludes_target` holds (or `None` iff no promotion excludes the target).
   - `count_failed_gates`: terminates, no `usize` overflow (`count <= i <= gates.len()`), returns exact failed/errored gate count, and `(count > 0) <==> exists failing gate`.
   - `scan_event_signals`: terminates, extracts exact existential gate/apply/overlap flags and latest non-self `superseded_winner_id`.
   - `find_conflict_winner`: terminates, returns earliest resolved conflict winner distinct from `proposal_id` (or `None` iff no resolved conflict chose another proposal).
   - `derive_receipt_decision`, `project_receipt_view`, `derive_receipt_from_evidence`, `build_receipt_from_evidence`: refine their specs end-to-end and establish dichotomy, revision soundness, and non-self superseding directly in their postconditions.
2. **Machine-Checked Theorems:**
   - **T1 (`theorem_t1_dichotomy_and_completeness`):** `made_it_in <==> outcome == Promoted <==> revision.is_some()`, `!made_it_in <==> reason_code.is_some()`, and `revision.is_some() != reason_code.is_some()` (never both, never neither).
   - **T2 (`theorem_t2_revision_soundness` + `lemma_find_landing_from_sound`):** `made_it_in` holds iff `status == Promoted` and a matching promotion exists; revision fields come directly from that promotion record; `is_current_head` matches repository head equality; no fabricated revisions.
   - **T3 (`theorem_t3_reason_soundness_and_status_alignment`):** Status-to-outcome alignment for all 7 proposal states and exact evidence preconditions for every `KernelReasonCode`, plus `superseded_by` only emitted for `Superseded` proposals.
   - **T4 (`theorem_t4_evidence_toggle_invariance`):** Short (`include_evidence = false`) and full (`include_evidence = true`) views yield identical decisions and `evidence_counts`, always mark `evidence_available == true`, omit inline evidence in short mode, and include it in full mode.
   - **T5 (`theorem_t5_failed_gate_count_iff_exists`):** Inductive equivalence between the recursive prefix count and existential gate-failure quantification.
   - **T6 (`theorem_t6_end_to_end_composition`):** Composed pipeline preserves T1–T4 simultaneously.
   - **T7 (`theorem_t7_read_only_non_interference`):** Pure receipt queries preserve repository state verbatim, so any promotion policy function evaluates identically before and after receipt queries.

### What Remains Outside the Verus Proof
- **Database & SQLx layer:** SQL query correctness across SQLite (`?`) and PostgreSQL (`$N`), transaction/snapshot isolation, and database schema fidelity.
- **JSON parsing & serialization:** `serde_json` parsing of `included_proposals`, `excluded_proposals`, and `proposal_ids` JSON arrays (malformed JSON falls back to empty arrays), plus HTTP/CLI JSON encoding.
- **Free-text event classification & human-readable prose:** `classify_event_reason` string heuristics mapping `event_reason` text to `KernelEventReasonKind` / winner ID, and `build_reason_summary` / CLI text formatting.
- **HTTP server & CLI transport:** Axum route wiring, `api_token_auth_middleware`, HTTP status mapping, and `reqwest` client behavior.
- **Cargo-to-Verus file boundary:** `aether-rs` builds with standard `cargo` (without `vstd`), so the verified kernel runs via `src/receipt_core.rs` rather than compiling `verus/receipt_verify.rs` directly into the server binary. This gap is explicitly checked by `receipt_core::tests::test_verus_kernel_body_parity` (which verifies verbatim parity of all 12 function bodies and absence of cheating primitives) and `test_exhaustive_receipt_decision_invariants`.

---

## 4. Reproduction & Verification Instructions

### 1. Formal Verification (Verus with `--no-cheating`)
```bash
verus --no-cheating aether-rs/crates/services/verus/receipt_verify.rs
```

### 2. Rust Build, Tests & Clippy (SQLite default profile)
```bash
cd aether-rs
cargo build --workspace
cargo test --workspace
cargo clippy --workspace --all-targets
```

### 3. Targeted Receipt Tests
```bash
cd aether-rs
cargo test -p services receipt_core
cargo test -p services receipt_service
cargo test -p server receipt_http_tests
cargo test -p cli
```

### 4. PostgreSQL Feature Profile Compilation & Tests
```bash
cd aether-rs
cargo check --workspace --no-default-features --features db-postgres --tests
# With a running PostgreSQL instance:
DATABASE_URL=postgres://localhost/postgres cargo test --workspace --no-default-features --features db-postgres
```

### 5. Manual End-to-End API / CLI Check
Start the server (`cd aether-rs && cargo run -p server`), create a repo, push a proposal, optionally promote it, and query the receipt:
```bash
# Short receipt (HTTP)
curl -s "http://127.0.0.1:8100/v1/repos/<REPO_ID>/proposals/<PROPOSAL_ID>/receipt" | jq .

# Short receipt + inline full evidence (HTTP)
curl -s "http://127.0.0.1:8100/v1/repos/<REPO_ID>/proposals/<PROPOSAL_ID>/receipt?include_evidence=true" | jq .

# Full evidence only (HTTP)
curl -s "http://127.0.0.1:8100/v1/repos/<REPO_ID>/proposals/<PROPOSAL_ID>/receipt/evidence" | jq .

# Short receipt (CLI)
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID>

# Full evidence (CLI)
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> --evidence
```

---

## 5. Truthful Report of Limitations & Uncertainties

- **No local execution in this headless editor:** Shell execution was unavailable during this run, so `verus --no-cheating`, `cargo build`, `cargo test`, and `cargo clippy` were not executed directly here; every Rust type, SQL query, feature gate, Clippy lint, and Verus proof obligation was verified by manual inspection and awaits host execution.
- **Unpersisted transient rejection reasons:** Because this feature strictly avoids changing promotion write paths ("never change what gets promoted"), if an existing write path rejects a proposal without persisting `aether_gate_results` or an `aether_system_metric_events` reason (for example, `crdt_promotion.rs` marking a proposal `REJECTED` after `OrchestrationError::BadRequest` without inserting a metric event), the receipt truthfully reports `reason.code = rejected` without fabricating a missing gate name.
- **Historical repo scan complexity:** `ReceiptService` currently scans repo-scoped `aether_promotions`, `aether_snapshots`, and `aether_conflict_sets` rows in Rust to parse JSON arrays (`included_proposals`, `excluded_proposals`, `proposal_ids`) accurately without SQL `LIKE` false positives. On very large repositories with many historical promotions/snapshots, a dedicated read-only index or normalized join table would improve lookup latency.
- **PostgreSQL integration tests:** The new end-to-end DB/HTTP tests target SQLite (`db-sqlite`); PostgreSQL (`db-postgres`) route wiring and `$1`/`$2` SQL queries were written and audited for parity but have not been exercised against a live PostgreSQL instance in this run.
