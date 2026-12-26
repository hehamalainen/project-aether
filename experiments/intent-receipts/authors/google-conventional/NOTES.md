# NOTES.md — Implementation Notes, Adjustments & Verification Guide

`PLAN.md` is preserved unchanged as originally written prior to Rust edits. This file records discoveries, design adjustments, file inventory, test coverage, limitations, and exact host verification instructions.

## 1. Adjustments & Discoveries During Implementation

1. **Case-insensitive decoding of `aether_system_metric_events.event_type`**:
   - `models::entities::SystemMetricEventType` is annotated with `#[sqlx(rename_all = "snake_case")]`, while existing server code in `server/src/main.rs`, `server/src/db_postgres.rs`, and `server/src/crdt_promotion.rs` inserts uppercase strings (`"STATUS_REJECTED"`, `"STATUS_SUPERSEDED"`, `"STATUS_PROMOTED"`).
   - To avoid `sqlx` decode errors against existing rows, `models::receipt::ReceiptMetricEvent` reads `event_type` as `String` and `services::receipt_service` matches event types case-insensitively.

2. **Post-commit best-effort persistence for `aether_proposal_outcomes`**:
   - In `PLAN.md`, persisting diagnostics for partial-batch promotions inside the promotion transaction was considered. During implementation, we chose to persist `aether_proposal_outcomes` best-effort on `&state.pool` immediately after `tx.commit()` (and before sending the HTTP response).
   - Rationale: In PostgreSQL, any error inside a transaction puts the transaction into an aborted state. Performing diagnostic writes post-commit guarantees that receipt diagnostic persistence can never roll back or alter a valid promotion, while awaiting the write before responding ensures diagnostics are visible on an immediate `GET /receipt` call. Clean/happy-path promotions with no excluded proposals execute zero writes to `aether_proposal_outcomes`.

3. **Isolated `storage_base` on SQLite `AppState`**:
   - `AppState` in `aether-rs/crates/server/src/main.rs` now carries `storage_base: std::path::PathBuf` (still initialized from `{HOME}/.aether/aether_storage` in `main()`).
   - Extracting `create_sqlite_app(state)` with injected `storage_base` allows in-process HTTP end-to-end tests to run in parallel using temporary directories without mutating `HOME` or touching `~/.aether`.

4. **Workspace `clippy` feature mutual exclusion**:
   - `aether-rs/crates/services/src/lib.rs` enforces mutually exclusive database features (`db-sqlite` vs `db-postgres`) via `compile_error!`. Therefore, `cargo clippy --workspace --all-targets --all-features` cannot be used directly; run `clippy` once with default features (`db-sqlite`) and once with `--no-default-features --features db-postgres`.

5. **CLI `aether receipt` dependency footprint**:
   - `crates/cli` does not depend on `models` (which depends on `sqlx`). To keep the CLI lightweight and avoid pulling `sqlx` into `cli`, the `receipt` subcommand parses JSON responses via `serde_json::Value` and formats the short receipt cleanly in `format_short_receipt`.

---

## 2. File Inventory

### New Files
- `PLAN.md` — Original design and interpretation written before editing Rust.
- `NOTES.md` — This file.
- `aether-rs/crates/models/src/receipt.rs` — Receipt, reason, revision, evidence summary, full evidence, and diagnostic models.
- `aether-rs/crates/services/src/receipt_service.rs` — Dual-backend (`db-sqlite` / `db-postgres`) `ReceiptService`, deterministic `assemble_receipt`, and unit + SQLite DB tests.
- `aether-rs/crates/server/migrations/20260601000000_proposal_receipt_outcomes.sql` — Additive SQLite migration for `aether_proposal_outcomes`.
- `aether-rs/crates/server/migrations_pg/20260601000000_proposal_receipt_outcomes.sql` — Additive PostgreSQL migration for `aether_proposal_outcomes`.

### Modified Files
- `aether-rs/crates/models/src/lib.rs` — Export `pub mod receipt;`.
- `aether-rs/crates/services/src/lib.rs` — Export `pub mod receipt_service;`.
- `aether-rs/crates/services/src/promotion_orchestrator.rs` — Add `summarize_failed_gates`, `OrchestrationError::NoPromotableProposals`, `OrchestratedPromotion.proposal_diagnostics`, and diagnostic unit tests without altering promotion decisions.
- `aether-rs/crates/server/src/main.rs` — Add SQLite receipt & evidence routes, `create_sqlite_app`, non-invasive diagnostic recording on failed/partial promotions, and 4 end-to-end HTTP tests.
- `aether-rs/crates/server/src/db_postgres.rs` — Add PostgreSQL receipt & evidence routes and non-invasive diagnostic recording for same-agent superseding and scalar promotion failures/partials.
- `aether-rs/crates/server/src/crdt_promotion.rs` — Record non-invasive diagnostics for CRDT gate rejections, bad requests, policy rejections, CAS conflicts, frontier-at-capacity errors, and partial batches without altering promotion behavior.
- `aether-rs/crates/cli/src/main.rs` — Add `aether receipt --repo <REPO> --proposal-id <PROPOSAL_ID> [--evidence] [--json]` subcommand and unit tests.

---

## 3. How Tests Exercise the Requested Behavior

1. **Short receipt accuracy & evidence completeness (`services::receipt_service::tests`)**:
   - `test_assemble_promoted_receipt_is_short_and_points_to_full_evidence`: Verifies `made_it_in == true`, `outcome == promoted`, exact `revision` (`head_id`, `head_sequence`, `snapshot_id`, `content_hash`, `promotion_id`, `is_canonical_head`), `evidence_url`, exclusion of large gate `stdout` logs from the short receipt, and preservation of full logs when expanded.
   - `test_assemble_rejected_receipt_with_gate_outcome_and_full_logs`: Verifies rejected receipt reports `made_it_in == false`, `code == "required_gate_failed"`, failed gate names, and concise summary.
   - `test_assemble_superseded_receipt_from_conflict_set_and_metric_event`: Verifies conflict-set resolution surfaces `conflict_superseded`, winning proposal ID, and conflict set ID.
   - `test_assemble_pending_receipt_with_and_without_prior_failed_attempt`: Verifies fresh pending vs. still-pending-after-failed-attempt (`frontier_at_capacity`).
   - `test_sqlite_receipt_service_roundtrip_and_isolation`: Exercises real SQLite migrations, `record_proposal_outcomes`, uppercase `STATUS_REJECTED` metric event decoding, cross-repo 404 isolation, short receipt summary, and full evidence retrieval.

2. **Orchestrator diagnostic capture without changing winners (`services::promotion_orchestrator::tests`)**:
   - `test_orchestration_captures_gate_failure_diagnostics`: Runs a real failing shell gate and confirms `NoPromotableProposals` retains full `GateResult` (`stdout`, `stderr`, `exit_code`) and failure summary.
   - `test_orchestration_partial_batch_preserves_winner_and_diagnostics`: Runs a 3-proposal batch (winner + spatial overlap + failing gate) and verifies the exact same winner is promoted while both non-promoted proposals emit accurate diagnostics.

3. **End-to-end HTTP behavior (`server::receipt_http_tests`, SQLite)**:
   - `test_http_receipt_lifecycle_pending_to_promoted_and_evidence`: Tests full HTTP lifecycle (`POST /repos` -> `POST /proposals` -> `GET /receipt` pending -> `POST /promotions` -> `GET /receipt` promoted with exact revision and no raw stdout -> `GET /receipt/evidence` with full stdout/snapshot/head/promotion -> `?include_evidence=true` -> cross-repo/missing 404s).
   - `test_http_receipt_gate_failure_preserves_full_evidence_without_changing_promotion`: Verifies failing required gate preserves existing HTTP 400 and unchanged head sequence 0, while `GET /receipt` explains the failing gate/exit code concisely and `GET /receipt/evidence` retains full `stdout`/`stderr`.
   - `test_http_receipt_batch_overlap_superseding_and_partial_gate_rejection`: Verifies batch promotion promotes winner, marks overlapping proposal `superseded` (with winning proposal ID), marks gate-failing proposal `rejected` (with failing gate name and full stderr in evidence).
   - `test_http_receipt_commit_promotion_with_conflict_resolution_and_op_node`: Verifies external `/commit_promotion` receipts expose `operation_node` for the winner and `conflict_superseded` + `conflict_sets` for the superseded proposal.

4. **CLI parsing and rendering (`cli::tests`)**:
   - `test_cli_parses_receipt_subcommand`, `test_format_short_receipt_promoted`, `test_format_short_receipt_rejected`.

---

## 4. What Remains Untested & Known Limitations

- **Uncompiled / unexecuted in this session**: Shell permissions were unavailable in this headless editor, so `cargo build`, `cargo test`, and `cargo clippy` have **not** been executed yet. Compilation and runtime verification must be run on the host.
- **PostgreSQL integration tests**: The PostgreSQL routes and diagnostic hooks in `db_postgres.rs` and `crdt_promotion.rs` share `ReceiptService` and mirror the SQLite flow, but no new PostgreSQL-specific HTTP receipt test was added because PostgreSQL tests require an external `DATABASE_URL` server. Both compilation under `--no-default-features --features db-postgres` and live PostgreSQL receipt/CRDT scenarios should be verified on a host with Postgres running.
- **CLI live HTTP roundtrip**: CLI tests cover flag parsing and short receipt formatting, not a live `aether receipt` invocation against a running server.
- **Historical/pre-migration rejections**: Proposals rejected before `aether_proposal_outcomes` existed will still get truthful receipts synthesized from `aether_proposals`, `aether_promotions`, `aether_gate_results`, `aether_conflict_sets`, and `aether_system_metric_events`, though failing gate stdout/stderr that was never persisted by older server builds cannot be recovered retroactively.
- **Unpersisted intake rejections**: Proposals rejected at HTTP intake (`400 Bad Request` for invalid paths or `429 Too Many Requests` for backpressure) never create a proposal row in `aether_proposals`, so they have no `proposal_id` to look up via `/receipt`.

---

## 5. Reproduction & Host Verification Instructions

From `aether-rs/`:

```bash
# 1. Build and run all workspace tests (default SQLite backend)
cargo test --workspace

# 2. Run targeted receipt & orchestrator tests with output
cargo test -p services receipt_service -- --nocapture
cargo test -p services test_orchestration_ -- --nocapture
cargo test -p server receipt_http_tests -- --nocapture
cargo test -p cli -- --nocapture

# 3. Check clippy cleanliness (SQLite backend)
cargo clippy --workspace --all-targets

# 4. Check PostgreSQL compilation and clippy cleanliness
cargo check --workspace --all-targets --no-default-features --features db-postgres
cargo clippy --workspace --all-targets --no-default-features --features db-postgres

# 5. (Optional, requires running PostgreSQL) Run PostgreSQL test suite
DATABASE_URL=postgres://localhost/postgres cargo test --workspace --no-default-features --features db-postgres
```

### Manual End-to-End Smoke Test (Server + CLI)
```bash
# Terminal 1: start SQLite server
cargo run -p server

# Terminal 2: create repo, submit proposal, promote, and fetch receipt
curl -s -X POST http://127.0.0.1:8100/v1/repos \
  -H 'content-type: application/json' \
  -d '{"name":"demo"}'

# Using the returned repo_id and proposal_id:
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID>
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> --json
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> --evidence
```
