# Plan: Short Promotion Receipt for Aether

## 1. Product Interpretation

Human-approved request:

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

I interpret this as a **strictly read-only query and adjudication feature** over Aether's existing persisted promotion state. An agent that submitted a proposal `(repo_id, proposal_id)` can ask Aether for a compact, answer-first **promotion receipt** that answers three concrete questions without dumping large gate logs or raw timing payloads by default:

1. **Did my change make it in?**
   - Returns an explicit boolean `made_it_in` and a normalized lifecycle `outcome` (`promoted`, `pending`, `evaluating`, `ingested`, `rejected`, `superseded`, `quarantined`).
   - Grounded in authoritative persisted promotion records (`aether_promotions.included_proposals`) as well as `aether_proposals.status`, explicitly surfacing any inconsistency as a non-fabricating `anomaly` rather than guessing.

2. **Which revision did it reach?**
   - When the proposal was included in a committed promotion, returns a compact `revision` object containing:
     - `promotion_id`
     - `head_id` (`to_head_id`)
     - `head_sequence` (`to_head_sequence`)
     - `snapshot_id` (from `aether_heads` / `aether_snapshots`, if present)
     - `content_hash` (from `aether_snapshots`, if present)
     - `operation_node_id` (from `aether_operation_graph_nodes`, if present)
     - `promoted_at` (promotion timestamp)
     - `is_current_head` and `revisions_behind_head` compared against the repository's current canonical head (`current_head_id`, `current_head_sequence`).
   - If multiple promotion rows ever reference the same proposal, selects the earliest landing revision deterministically by `(to_head_sequence ASC, promotion_id ASC)`.
   - If `proposal.status == PROMOTED` but no matching `aether_promotions` row exists, reports `made_it_in: true` with `revision: null` and an explicit anomaly rather than inventing a revision.

3. **Why didn't it make it in?**
   - Returns a structured `reason` object containing a machine-readable `code`, a concise single-sentence `summary`, optional `failed_gates` / `missing_required_gates` names, optional `winning_proposal_id` / `conflict_set_id`, and an optional bounded `recorded_reason`.
   - Reflects Aether's actual rejection, superseding, and pending paths across both SQLite and PostgreSQL backends (including CRDT and scalar promotion paths):
     - **Rejected**: required gate failure/error (from `aether_gate_results` matched against `repo.gate_config`), missing required gate, apply/path failure (from `STATUS_REJECTED` metric events such as `sequential_degradation_apply_failed`), gate-failure metric events (`sequential_degradation_gate_failed`), generic policy rejection reason, exclusion from a promotion record, or honest `rejected_no_recorded_reason` when a code path updated status to `REJECTED` without writing gate/event rows.
     - **Superseded**: resolved conflict set with a winning `active_choice_id`, `STATUS_SUPERSEDED` metric event (`Superseded by <id>`, `spatial_batching_exclusion`, `sequential_degradation_overlap`, or custom reason), implicit superseding by a newer submission from the same agent (as performed in the PostgreSQL `submit_proposal` path), or honest `superseded_no_recorded_reason`.
     - **Quarantined**: `quarantined` with any `STATUS_QUARANTINED` metric event reason.
     - **Pending**: distinguishes a pending proposal whose latest evaluation failed a required gate (`last_attempt_gate_failed` — notably possible in the SQLite promotion path where failed-gate snapshots and gate results are committed while leaving `aether_proposals.status = 'PENDING'`), missing required gate, unresolved conflict set (`awaiting_conflict_resolution`), prior exclusion (`excluded_from_prior_promotion`), stale base revision (`pending_stale_base` when `repo.head_sequence > proposal.base_head_sequence`), or normal `pending_promotion`.
     - **Evaluating / Ingested**: `evaluation_in_progress` / `awaiting_materialization`.

4. **Keep the full evidence available**:
   - The default short receipt omits large blobs (`stdout`, `stderr`, raw `evidence` maps, full lists of records) and instead returns an `evidence_ref` containing counts and the direct evidence URL (`/v1/repos/{repo_id}/proposals/{proposal_id}/receipt/evidence`).
   - Full, un-truncated evidence (proposal, configured gates, matching promotions, heads, snapshots, gate results with `stdout`/`stderr`/`exit_code`/`duration_ms`, conflict sets, system metric events, operation graph nodes) is available via:
     - `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`
     - `GET /v1/repos/:id/proposals/:proposal_id/receipt?include_evidence=true`
     - CLI flag `--evidence` on `aether receipt`.

5. **Never change what gets promoted**:
   - Zero changes to promotion orchestration, scoring, gate execution, trust math, CRDT merging, conflict resolution, proposal submission, or promotion commit logic.
   - Zero database schema migrations or write-path modifications. All receipt queries are strictly read-only.

---

## 2. Architecture & Rattle Boundary

### Substantive Decision Crate in Rattle (`aether-rs/crates/promotion_receipt/`)
- Implemented in the **Rust dialect of Rattle** (`.rs` root file `src/lib.rs`, `crate_edition = "2021"`, default safety checks, no `unsafe`, no user axioms, no skipped modules, no external crate dependencies — pure `std` only).
- Contains both:
  - `BUILD.bazel` (`rattle_library` depending only on `@rattle//library/std`) so the host can copy the crate directly into Anthropic's `rattle/` repository and run a proved Linux x86-64 Bazel build and test run.
  - `Cargo.toml` so the `aether-rs` Cargo workspace compiles and links the **exact same source file** directly into `services`, with no duplicated logic or FFI shim drift.
- Responsibilities owned by `promotion_receipt`:
  - Canonical input/output domain types (`ReceiptInput`, `ReceiptDecision`, `RevisionReached`, `ReceiptOutcome`, `ReasonCode`, etc.).
  - Authoritative promotion selection and deterministic tie-breaking.
  - Revision recency calculation (`is_current_head`, `revisions_behind_head`) and status/promotion consistency anomaly detection.
  - Gate evaluation analysis (required vs. optional gate filtering, direct proposal attribution vs. snapshot batch attribution, missing required gate detection, deduplication).
  - Prioritized causal adjudication across all proposal lifecycle states, conflict sets, metric events, exclusions, and same-agent superseding.
  - Concise, bounded single-sentence receipt summary generation and safe UTF-8 truncation of recorded reasons.
  - Self-contained behavioral `#[test]` suite executed by both Cargo and Bazel/Rattle.

### Aether Rust Integration Layer
1. **`aether-rs/crates/models/`**:
   - Add `receipt.rs` (exported via `lib.rs`) defining serde-serializable API response models:
     - `PromotionReceiptResponse`, `ReceiptRevision`, `ReceiptReason`, `ReceiptEvidenceRef`
     - `PromotionReceiptEvidence`, `MetricEventEvidence`
     - `ReceiptQuery` (`include_evidence: bool`)
2. **`aether-rs/crates/services/`**:
   - Depend on `promotion_receipt = { path = "../promotion_receipt" }`.
   - Add `receipt_service.rs` (exported via `lib.rs`) providing read-only evidence collection for both `db-sqlite` and `db-postgres` feature profiles:
     - Loads repository, proposal, promotions mentioning the proposal, associated heads/snapshots/operation nodes, directly and snapshot-attributed gate results, matching conflict sets, metric events (reading `event_type` as `String` to handle the codebase's uppercase `STATUS_*` inserts safely without SQLx enum decode errors), and any newer same-agent proposal when superseded.
     - Translates persisted entities into `promotion_receipt::ReceiptInput`, invokes `promotion_receipt::decide_receipt`, and maps `ReceiptDecision` + full evidence into `PromotionReceiptResponse` and `PromotionReceiptEvidence`.
3. **`aether-rs/crates/server/`**:
   - Register two read-only routes on both the SQLite router (`main.rs`) and PostgreSQL router (`db_postgres.rs`):
     - `GET /v1/repos/:id/proposals/:proposal_id/receipt`
     - `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`
   - Map `RepoNotFound` / `ProposalNotFound` to HTTP `404 Not Found` and database errors to `500 Internal Server Error`.
   - Both routes inherit the existing `api_token_auth_middleware` layer automatically.
4. **`aether-rs/crates/cli/`**:
   - Add `aether receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> [--evidence] [--json]` subcommand.
   - Prints a concise human/agent-readable short receipt by default, raw JSON with `--json`, and full evidence details with `--evidence`.

---

## 3. Verification & Test Plan

Because this headless editor environment has no shell, compiler, or Rattle/Linux VM, verification is designed for the host to run:

1. **Rattle proved build & behavioral tests** (host copies `aether-rs/crates/promotion_receipt/` into Anthropic's `rattle/` repo and builds/tests via Bazel on Linux x86-64):
   - Covers promoted (current head, behind head, deterministic earliest tie-break, status-lag anomaly, missing-record anomaly), rejected (required gate failure, optional-only failure ignored, missing required gate, apply failure, gate-failure event, policy rejection, excluded from promotion, no recorded reason), superseded (conflict loss, spatial overlap, `Superseded by` event, newer same-agent submission, no recorded reason), quarantined, pending (last attempt required gate failed, unresolved conflict, prior exclusion, stale base, normal pending), evaluating, ingested, and UTF-8 reason truncation.
2. **Rust workspace build & tests** (SQLite default + Postgres feature profile):
   - `services::receipt_service` async tests against an in-memory SQLite database running the real migrations (`migrations/*.sql`), exercising full read-only queries and verifying short receipt vs. full evidence parity across promoted, batch-promoted, pending-after-gate-fail, rejected, superseded-by-conflict, and not-found scenarios.
   - `server` HTTP route tests (under `db-sqlite`) exercising `/v1/repos/:id/proposals/:proposal_id/receipt`, `?include_evidence=true`, `/receipt/evidence`, and `404` handling, plus confirming promotion outcomes are unchanged.
   - `cli` unit tests for receipt response rendering (short text and evidence expansion).
3. **Documentation**:
   - Record build/test reproduction commands, any implementation adjustments discovered after writing this plan, and explicit verification uncertainties in `NOTES.md`.
