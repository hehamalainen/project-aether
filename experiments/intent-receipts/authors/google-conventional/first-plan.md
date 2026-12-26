# PLAN.md — Short Promotion Receipts for Aether

## 1. Product Request & Interpretation

> "Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted."

### Core Interpretation
An agent submits a change to Aether as a **proposal** (`proposal_id`) inside a repository (`repo_id`). Today, an agent trying to learn what happened to its change has to scrape `/v1/repos/:id/proposals`, `/v1/repos/:id/promotions`, and `/v1/repos/:id/head`, parse JSON arrays, and still cannot always see *why* a proposal was rejected or failed gates (for example, failing gate logs and single-proposal rejection reasons are currently discarded when `PromotionOrchestrator` returns `No valid changes to promote`).

This feature gives agents a direct, concise **promotion receipt** lookup keyed by `(repo_id, proposal_id)`:

1. **Short promotion receipt by default**: A compact, bounded-size response answering:
   - **Did my change make it in?** (`made_it_in: bool`, `outcome`, `proposal_status`)
   - **Which revision did it reach?** (`revision`: `head_id`, `head_sequence`, `snapshot_id`, `content_hash`, `promotion_id`, `promoted_at`, `is_canonical_head`) when promoted
   - **Why didn't it make it in?** (`reason`: machine-readable `code`, concise `summary`, optional `failed_gates`, `superseded_by_proposal_id`, `conflict_set_id`, `promotion_id`) when not promoted (rejected, superseded, quarantined, or still pending—including when a previous promotion attempt failed while leaving the proposal pending)
   - **Single-line `summary`** suitable for direct agent consumption or CLI display
   - **Compact `evidence` summary** with counts and an explicit `evidence_url` pointer to the full evidence payload
2. **Full evidence preserved and retrievable on demand**:
   - Dedicated full-evidence endpoint (`GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`) and optional inline expansion (`?include_evidence=true` on the receipt endpoint).
   - Full evidence includes the complete `Proposal`, matching `Promotion` (and any batch promotions that excluded the proposal), `AetherHead`, `Snapshot`, `OperationGraphNode`, full `GateResult` entries (including `stdout`, `stderr`, `exit_code`, `gate_command`, `duration_ms`), `SystemMetricEvent` entries, matching `ConflictSet` entries, and recorded non-promoted attempt diagnostics.
   - All existing Aether endpoints (`/proposals`, `/promotions`, `/head`, `/frontier`, `/system/physics`) remain completely unchanged.
3. **Zero change to what gets promoted**:
   - No changes to scoring weights, trust math, gate execution, overlap/conflict resolution, CAS validation, CRDT frontier arbitration, proposal status transitions, or HTTP status codes/responses of existing write endpoints (`POST /proposals`, `POST /promotions`, `POST /commit_promotion`).
   - Diagnostic outcome recording is strictly additive, uses a dedicated table (`aether_proposal_outcomes`), performs zero writes on the clean/happy promotion path, and is best-effort on failure paths so it can never alter promotion outcomes.

---

## 2. User Interface Design

### HTTP REST API (Both SQLite and PostgreSQL Server Backends)
- **`GET /v1/repos/:id/proposals/:proposal_id/receipt`**
  - Optional query parameter: `?include_evidence=true` (defaults to `false`).
  - Returns `200 OK` with `PromotionReceipt` JSON (`full_evidence` omitted unless `include_evidence=true`).
  - Returns `404 Not Found` if the repository does not exist or the proposal does not belong to that repository.
  - Subject to existing `api_token_auth_middleware`.
- **`GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`**
  - Returns `200 OK` with `PromotionReceiptEvidence` JSON containing the complete evidence record.
  - Returns `404 Not Found` if the repository does not exist or the proposal does not belong to that repository.
  - Subject to existing `api_token_auth_middleware`.

### CLI (`aether-rs/crates/cli`)
- **`aether receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> [--evidence] [--json]`**
  - Default: fetches `/v1/repos/{repo}/proposals/{proposal_id}/receipt` and prints a concise human/agent-readable receipt summary (status/outcome, revision reached or failure reason, evidence URL).
  - `--json`: prints raw pretty-formatted JSON response.
  - `--evidence`: fetches `/v1/repos/{repo}/proposals/{proposal_id}/receipt/evidence` to inspect full underlying evidence.
  - Exits non-zero with an error message on non-2xx responses.

---

## 3. Architecture & Data Model

### 3.1 Models (`aether-rs/crates/models/src/receipt.rs`)
Add a `receipt` module exported from `models::receipt`:
- `ReceiptOutcome`: `promoted | rejected | superseded | quarantined | pending | evaluating | ingested`
- `RevisionReached`: `head_id`, `head_sequence`, `snapshot_id`, `content_hash`, `promotion_id`, `promoted_at`, `is_canonical_head`
- `ReceiptReason`: `code`, `summary`, `failed_gates`, `superseded_by_proposal_id`, `conflict_set_id`, `promotion_id`
- `EvidenceSummary`: `available`, `evidence_url`, `promotion_id`, `snapshot_id`, `gate_count`, `passed_gate_count`, `failed_gate_count`, `event_count`, `attempt_count`, `conflict_set_count`, `final_score`, `policy_score`
- `PromotionReceipt`: concise top-level receipt struct (`proposal_id`, `repo_id`, `agent_id`, `task_id`, `made_it_in`, `outcome`, `proposal_status`, `summary`, `revision`, `reason`, `evidence`, `submitted_at`, `decided_at`, optional `full_evidence`)
- `PromotionReceiptEvidence`, `PromotionEvidenceDetail`, `ReceiptMetricEvent`, `ProposalOutcomeRecord`: full evidence payload structs
- `ProposalDiagnostic`: structured in-memory diagnostic produced during promotion orchestration/handling to persist non-promoted failure/superseding evidence without mutating promotion decisions

### 3.2 Additive Persistence (`aether_proposal_outcomes`)
Add matching SQLite (`migrations/20260601000000_proposal_receipt_outcomes.sql`) and PostgreSQL (`migrations_pg/20260601000000_proposal_receipt_outcomes.sql`) migrations creating:
- `aether_proposal_outcomes` with `id`, `repo_id` (FK `ON DELETE CASCADE`), `proposal_id` (FK `ON DELETE CASCADE`), `promotion_id`, `outcome_kind`, `reason_code`, `reason_summary`, `related_proposal_id`, `gate_results_json`, `details_json`, `created_at`, plus index `(repo_id, proposal_id, created_at DESC)`.

Why a dedicated additive table:
- `aether_gate_results.snapshot_id` has a `NOT NULL REFERENCES aether_snapshots(id)` foreign key, so failed promotion attempts that discard their temporary workspace cannot write failing `GateResult` rows there without creating orphan snapshots.
- `aether_system_metric_events` feeds `/v1/system/physics` (`mu_tps`), so adding non-status-transition diagnostic records there could skew queue telemetry.
- `aether_proposal_outcomes` keeps failed gate outputs (`stdout`, `stderr`, `exit_code`, `gate_name`, `duration_ms`), conflict/CAS/frontier errors, and superseding links intact while leaving all existing tables and hot paths untouched.

### 3.3 Services (`aether-rs/crates/services`)
1. **`promotion_orchestrator.rs`**:
   - Attach `proposal_diagnostics: Vec<ProposalDiagnostic>` to `OrchestratedPromotion`.
   - Add `OrchestrationError::NoPromotableProposals { message: String, diagnostics: Vec<ProposalDiagnostic> }` for the `included.is_empty()` path so callers receive the failing gate results and per-proposal rejection/overlap reasons that were previously discarded.
   - Keep `included_proposals`, `rejected_proposals`, `superseded_proposals`, scoring, overlap checks, and gate execution behavior 100% identical.
2. **`receipt_service.rs`** (new module, supporting both `db-sqlite` and `db-postgres` via `crate::db::Pool`):
   - `record_proposal_outcomes(pool, repo_id, promotion_id, diagnostics)` and `record_proposal_outcomes_tx(tx, repo_id, promotion_id, diagnostics)` for persisting non-promoted diagnostics.
   - `get_receipt(pool, repo_id, proposal_id, include_evidence)` and `get_evidence(pool, repo_id, proposal_id)` reading from `aether_repositories`, `aether_proposals`, `aether_promotions`, `aether_heads`, `aether_snapshots`, `aether_gate_results`, `aether_system_metric_events`, `aether_conflict_sets`, `aether_operation_graph_nodes`, and `aether_proposal_outcomes`.
   - Pure deterministic `assemble_receipt(repo, evidence_bundle, include_evidence)` function mapping all proposal statuses and evidence sources into `PromotionReceipt` cleanly (including reading `aether_system_metric_events.event_type` as `String` to avoid case mismatch between uppercase SQL writes and snake_case enum definitions).

### 3.4 Server Integration (`aether-rs/crates/server`)
- **SQLite (`server/src/main.rs`)**:
  - Extract router construction into a testable helper (`create_sqlite_app` with `AppState` holding `pool`, `trust_service`, `storage_base`) without changing runtime behavior.
  - Register `GET /v1/repos/:id/proposals/:proposal_id/receipt` and `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`.
  - Persist `ProposalDiagnostic`s on failed/partial-batch promotions without altering status codes, proposal statuses, or promotion outcomes.
- **PostgreSQL (`server/src/db_postgres.rs` and `server/src/crdt_promotion.rs`)**:
  - Register the same two receipt routes in `create_app`.
  - Persist `ProposalDiagnostic`s on `submit_proposal` same-agent superseding, scalar/CRDT gate rejections, partial-batch rejections/supersedings, policy rejections, CAS conflicts, and `FRONTIER_AT_CAPACITY` errors—without changing any promotion decision or HTTP response.

---

## 4. Planned Verification & Testing Strategy

1. **Pure unit tests (`services::receipt_service`)**:
   - Cover every `ProposalStatus` (`Promoted`, `Rejected`, `Superseded`, `Quarantined`, `Pending`, `Evaluating`, `Ingested`).
   - Verify revision fields when promoted (single & batch promotions, canonical vs non-canonical head, missing promotion fallback).
   - Verify reason precedence and concise summaries (gate failures with exit codes, apply failures, spatial batching exclusion, sequential degradation overlap, conflict-set superseding, newer-agent-proposal superseding, pending with prior failed attempt, pending with no attempts, quarantined).
   - Verify short receipt omits large `stdout`/`stderr` payloads while `full_evidence` preserves complete gate outputs, events, conflict sets, snapshot, head, and operation node.
2. **Database-backed service tests (`services::receipt_service`, SQLite in-memory)**:
   - Run real SQLite migrations, insert fixtures and recorded outcomes, and verify `get_receipt` and `get_evidence` end-to-end (including repo scoping / 404 isolation and uppercase `STATUS_*` metric event compatibility).
3. **Orchestrator diagnostic tests (`services::promotion_orchestrator`)**:
   - Verify failing required gates return `NoPromotableProposals` with full `GateResult` evidence while preserving identical promotion/rejection decisions.
   - Verify partial batch with overlap & failing proposal emits diagnostics for excluded proposals without altering winners.
4. **Server HTTP end-to-end tests (`server`, SQLite on ephemeral localhost port)**:
   - Full lifecycle via HTTP: create repo -> submit proposal -> receipt shows `pending` -> promote -> receipt shows `promoted` with exact `head_id`, `head_sequence`, `snapshot_id`, `content_hash`, `promotion_id`, and `/receipt/evidence` returns full gate/promotion/snapshot evidence.
   - Gate failure via HTTP: repo with failing required gate -> submit proposal -> attempt promotion (unchanged 400 behavior) -> receipt explains exact failing gate and `/receipt/evidence` preserves full gate `stdout`/`stderr`/`exit_code`.
   - Batch promotion with spatial overlap via HTTP: two overlapping proposals -> winner promoted, loser superseded -> receipt for winner reports `made_it_in: true` + revision; receipt for loser reports `made_it_in: false` + `spatial_batching_exclusion` + winning proposal ID.
   - Conflict resolution via `commit_promotion`: winner promoted with operation node, loser superseded via conflict set -> both receipts accurate, full evidence contains operation node and conflict set.
   - Unknown repo / cross-repo proposal lookup returns `404 Not Found`.
5. **CLI unit tests (`cli`)**:
   - Verify `receipt` subcommand CLI argument parsing and concise receipt formatting helper.
6. **Untested in headless environment / PostgreSQL profile**:
   - Because shell execution is unavailable here, compilation and tests must be verified by the host (`cargo test --workspace`, `cargo clippy --workspace --all-targets --all-features`, and optionally PG profile `cargo test --workspace --no-default-features --features db-postgres`).
