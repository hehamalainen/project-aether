# Implementation Notes, Verification Boundary & Reproduction Instructions

## 1. Files Created and Modified

Original [PLAN.md](PLAN.md) was written before any code edits and preserved unchanged.

### Verified Rattle Crate (`aether-rs/rattle/receipt_decision/`)
- [aether-rs/rattle/receipt_decision/BUILD.bazel](aether-rs/rattle/receipt_decision/BUILD.bazel): Bazel `rattle_library` target (`receipt_decision`) depending only on `@rattle//library/std`, with no `proved = False`, no `unproved` modules, and no `axioms`.
- [aether-rs/rattle/receipt_decision/src/lib.rt](aether-rs/rattle/receipt_decision/src/lib.rt): `#![targets("x86_64-linux")]` executable decision logic (`summarize_gates`, `earliest_revision`, `summarize_events`, `classify_gate_failure`, `classify_superseded_from_event`, `classify_superseded_reason`, `classify_rejected_fallback`, `classify_rejected_reason`, `classify_pending_after_conflict`, `classify_pending_no_gate_block`, `classify_pending_outcome`, `decide_receipt`, `decide_receipt_from_evidence`), all `#[total]` with `ensures` contracts.
- [aether-rs/rattle/receipt_decision/specs/Lib.antt](aether-rs/rattle/receipt_decision/specs/Lib.antt): Complete AnTT mathematical specifications (`abbrev pub`).
- [aether-rs/rattle/receipt_decision/proofs/Invariants.antt](aether-rs/rattle/receipt_decision/proofs/Invariants.antt): Loop invariants for all three slice-scanning `for` loops (`summarize_gates`, `earliest_revision`, `summarize_events`).
- [aether-rs/rattle/receipt_decision/proofs/Lib.antt](aether-rs/rattle/receipt_decision/proofs/Lib.antt): Machine-checkable AnTT theorems and `pub ruleset default_tactic = (auto, lengths, append-nil, append_assoc)`.

### Rust Aether Integration (`aether-rs/crates/`)
- [aether-rs/crates/models/src/entities.rs](aether-rs/crates/models/src/entities.rs): Added read-only receipt types (`ReceiptVerdict`, `ReceiptReason`, `ReceiptConflictState`, `MetricEventRecord`, `ReceiptDecisionInput`, `ReceiptRevision`, `ReceiptEvidenceSummary`, `PromotionReceiptEvidence`, `PromotionReceiptResponse`). Existing entities were not modified.
- [aether-rs/crates/services/src/receipt_decision_bridge.rs](aether-rs/crates/services/src/receipt_decision_bridge.rs): Flat-value boundary trait (`ReceiptDecisionEngine`), byte-domain encoders (`encode_gate_observation`, `encode_metric_event`), 1-to-1 structural Rust mirror (`VerifiedRattleMirrorEngine`) of `aether-rs/rattle/receipt_decision/src/lib.rt`, and unit + grid property tests.
- [aether-rs/crates/services/src/receipt_service.rs](aether-rs/crates/services/src/receipt_service.rs): Strictly read-only `ReceiptService` supporting both `db-sqlite` and `db-postgres` via feature-gated SQL `queries` modules, plus in-memory SQLite integration tests.
- [aether-rs/crates/services/src/lib.rs](aether-rs/crates/services/src/lib.rs): Exported `receipt_decision_bridge` and `receipt_service`.
- [aether-rs/crates/server/src/main.rs](aether-rs/crates/server/src/main.rs): Extracted `build_sqlite_app`, added `GET /v1/repos/:id/proposals/:proposal_id/receipt` (with `?include_evidence=true|false`) and `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`, and added an end-to-end SQLite HTTP integration test (`receipt_http_tests`). Existing promotion routes and write paths were not modified.
- [aether-rs/crates/server/src/db_postgres.rs](aether-rs/crates/server/src/db_postgres.rs): Registered the same two read-only receipt routes in `create_app` and added their PostgreSQL handlers. Existing promotion routes and write paths were not modified.
- [aether-rs/crates/cli/src/main.rs](aether-rs/crates/cli/src/main.rs): Added `aether receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> [--full-evidence] [--json]` with concise terminal formatting and unit tests.

---

## 2. Adjustments Recorded Separately from `PLAN.md`

1. **Helper decomposition in `src/lib.rt` and `specs/Lib.antt`:** To keep branching trees shallow for `auto`/`grind` and avoid overlapping pattern-match clauses in AnTT, `classify_superseded_reason`, `classify_rejected_reason`, and `classify_pending_outcome` were decomposed with three small pure helpers (`classify_superseded_from_event`, `classify_rejected_fallback`, `classify_pending_after_conflict`, `classify_pending_no_gate_block`), and `reason_consistent` dispatches cleanly on `ReceiptReason` via four `verdict_is_*` predicates with zero overlapping clauses. The mathematical semantics are identical to `PLAN.md` §4.2.
2. **Gate deduplication in `receipt_service.rs`:** When multiple `aether_gate_results` rows exist for the same `gate_name` on a proposal, `receipt_service.rs` deduplicates by `gate_name` (keeping the latest recorded result in chronological order) before encoding `gate_codes`, matching `PromotionEngine::compute_score`'s `HashMap` lookup semantics while preserving **all** raw `GateResult` rows in `full_evidence`.
3. **SQLite `is_canonical` nuance:** Because SQLite `request_promotion` inserts new `aether_heads` rows with `is_canonical = true` without clearing older rows' `is_canonical` flag, `receipt_service.rs` computes `reached_head_is_canonical` as `head.is_canonical && repo.head_id.as_deref() == Some(head.id.as_str())`, and the verified Rattle logic additionally requires `seq == repo_head_seq` before returning `ReasonPromotedCanonical`.

---

## 3. What Each Proof Establishes vs. What Remains Outside

### Machine-Checked in Rattle / AnTT (`aether-rs/rattle/receipt_decision/`)

1. **Totality & Memory/Overflow Safety (`#[total]` on all 13 functions in `src/lib.rt`):**
   - Every executable Rattle function terminates without panics, without integer overflow (all `usize` counter increments in `summarize_gates` and `summarize_events` are bounded by `now.counter + length now.<iter>-iterator ≤ length now.<slice>.now`), without out-of-bounds indexing, and without I/O on `x86_64-linux`.
2. **Exact Specification Conformance (`ensures exact` on all 13 functions):**
   - Every executable Rattle function computes the exact mathematical function defined in `specs/Lib.antt`.
3. **Verdict–Revision Bijection & Canonical Soundness (`promoted_has_rev`, `rev_implies_promoted`, `canonical_implies_promoted` on `decide_receipt` and `decide_receipt_from_evidence`):**
   - `verdict ≡ VerdictPromoted` if and only if `reached_sequence` is `Some seq`.
   - `is_canonical_head ≡ true` implies `verdict ≡ VerdictPromoted`, `reason ≡ ReasonPromotedCanonical`, and `reached_sequence ≡ Some repo_head_seq`.
4. **Verdict–Reason Consistency (`reason_matches_verdict` / `consistent`):**
   - Every returned `(verdict, reason)` pair satisfies `reason_consistent verdict reason ≡ true` (promoted reasons appear only with `VerdictPromoted`; failure/supersession/quarantine/exclusion reasons only with `VerdictNotPromoted`; waiting reasons only with `VerdictInProgress`; `ReasonMissingPromotionRecord` only with `VerdictIndeterminate`).
5. **Fail-Closed Gate Characterization (`thm-gate-verdict-ok-iff`):**
   - `classify_gate_failure cfg rp rf re ≡ GatesOk ↔ (rf ≡ 0 × re ≡ 0 × cfg ≤ rp)`.
6. **Gate Aggregation Bounds & Fail Detection (`thm-gates-go-passed-bound`, `thm-gates-go-req-le-passed`, `thm-gates-go-req-sum-bound`, `thm-gates-go-req-fail-mono`, `thm-gates-go-has-fail`, `thm-gates-go-zero-fail-no-13`, `thm-summarize-gates-bounds`):**
   - `passed ≤ length gates`, `req_passed ≤ passed`, `req_passed + req_failed + req_errored ≤ length gates`.
   - Any required-fail observation (`13`) at any index `i` forces `0 < req_failed`; conversely `req_failed ≡ 0` implies no index holds `13`.
7. **Earliest Revision Completeness, Minimality, and No-Fabrication (`thm-earliest-go-some-le`, `thm-earliest-none-means-nil`, `thm-earliest-go-le-all`, `thm-earliest-revision-le-all`, `thm-earliest-go-some-member`, `thm-earliest-revision-member`):**
   - `earliest_revision xs ≡ None` implies `xs ≡ []`.
   - If `earliest_revision xs ≡ Some m`, then `m ≤ v` for every element `v` in `xs`, and constructively there exists an index `i` with `get_elem? xs i ≡ Some m`.
8. **Event Aggregation Soundness (`thm-events-go-cause-valid`, `thm-events-go-count-bound`, `thm-events-go-zero-count`, `thm-summarize-events-sound`):**
   - `latest_cause` is always `0` or in `[2, 8]`, `terminal_count ≤ length events`, and `terminal_count ≡ 0 → latest_cause ≡ 0`.
9. **End-to-End Receipt Soundness (`thm-end-to-end-no-fabrication`, `thm-end-to-end-gate-fail-rejected`, `thm-end-to-end-gate-fail-pending`):**
   - Whenever `decide_receipt_from_evidence` returns `VerdictPromoted`, it yields `Some m` together with a constructive index `i` proving `get_elem? inc_seqs i ≡ Some m`.
   - Whenever `inc_seqs ≡ []`, status is `PropRejected` or `PropPending`, and any index `i` in `gates` holds `13` (required gate failed), `decide_receipt_from_evidence` deterministically returns `(VerdictNotPromoted, ReasonRequiredGateFailed, None, false)`.

### Outside the Machine-Checked Proof Boundary

1. **Rust–Rattle runtime bridge equivalence:** Because verified Rattle forbids foreign-called C FFI without `proved = False` (per `upstream-guide/rattle/docs/GUIDE.md`) and Cargo cannot compile `.rt` sources directly, Aether executes `VerifiedRattleMirrorEngine` in Rust (`services/src/receipt_decision_bridge.rs`). Equivalence between `VerifiedRattleMirrorEngine` and `aether-rs/rattle/receipt_decision/src/lib.rt` is maintained by line-for-line structural correspondence and Rust tests rather than compiler extraction.
2. **Database queries, JSON parsing, and string heuristics:** SQLite/PostgreSQL queries in `receipt_service.rs`, parsing of JSON array columns (`included_proposals`, `excluded_proposals`, `gate_config`, `proposal_ids`), mapping of `event_reason` substrings to codes `0..=9`, and human-readable `summary` formatting are verified by Rust tests, not AnTT.
3. **HTTP/CLI transport and authentication:** Axum routing, `api_token_auth_middleware`, `reqwest` client requests, and terminal formatting are outside AnTT.
4. **Database transactional consistency:** The proofs assume the extracted evidence snapshot faithfully reflects persisted database state; multi-row database isolation is outside AnTT.

---

## 4. Build, Verification & Reproduction Instructions

> **Environment Note:** This editor has no shell/terminal access, no Rust/Cargo toolchain, and no Rattle/AnTT compiler or Linux VM. None of the commands below have been executed in this session.

### 4.1 Proved Rattle Build (Host Linux x86-64)

Copy the Rattle crate into Anthropic's `rattle/` Bazel workspace and run a full proved build:

```bash
cp -R aether-rs/rattle/receipt_decision /path/to/rattle/receipt_decision
cd /path/to/rattle
bazel build //receipt_decision:receipt_decision
```

To inspect any individual goals during development (does not replace `bazel build`):

```bash
bazel run //receipt_decision:receipt_decision.dev
```

Success criterion: `bazel build //receipt_decision:receipt_decision` exits `0` with no axioms printed and no skipped/unproved modules.

### 4.2 Rust Build, Tests & Linting (`aether-rs/`)

From `aether-rs/`:

```bash
# Default SQLite profile: build & run all workspace tests
cargo build --workspace
cargo test --workspace

# Run receipt-specific unit & integration tests directly
cargo test -p services receipt
cargo test -p server receipt_http_tests
cargo test -p cli

# Lint SQLite profile
cargo clippy --workspace --all-targets

# Verify PostgreSQL feature profile compiles cleanly (and run PG tests if Postgres is running)
cargo check --workspace --no-default-features --features db-postgres --all-targets
cargo clippy --workspace --no-default-features --features db-postgres --all-targets
# Optional (requires live Postgres):
# DATABASE_URL=postgres://localhost/postgres cargo test --workspace --no-default-features --features db-postgres
```

### 4.3 Live HTTP & CLI Reproduction (SQLite)

1. Start the Rust server (in `aether-rs/`):
   ```bash
   cargo run -p server
   ```
2. Create a repo, submit a proposal, promote it, and query its receipt:
   ```bash
   # Create repo
   REPO_ID=$(curl -s -X POST http://127.0.0.1:8100/v1/repos \
     -H 'Content-Type: application/json' \
     -d '{"name":"demo"}' | jq -r '.id')

   # Submit proposal
   PROP_ID=$(curl -s -X POST "http://127.0.0.1:8100/v1/repos/${REPO_ID}/proposals" \
     -H 'Content-Type: application/json' \
     -d '{"agent_id":"agent_1","change_type":"full_file","change_content":"fn main() {}\n","affected_paths":["src/main.rs"],"confidence_score":0.9}' \
     | jq -r '.proposal_id')

   # Short receipt before promotion (in_progress / pending_evaluation)
   curl -s "http://127.0.0.1:8100/v1/repos/${REPO_ID}/proposals/${PROP_ID}/receipt" | jq .

   # Promote proposal (existing unchanged promotion endpoint)
   curl -s -X POST "http://127.0.0.1:8100/v1/repos/${REPO_ID}/promotions" \
     -H 'Content-Type: application/json' \
     -d "{\"proposal_ids\":[\"${PROP_ID}\"]}" | jq .

   # Short receipt after promotion (made_it_in: true, revision #1)
   curl -s "http://127.0.0.1:8100/v1/repos/${REPO_ID}/proposals/${PROP_ID}/receipt" | jq .

   # Short receipt with inline full evidence
   curl -s "http://127.0.0.1:8100/v1/repos/${REPO_ID}/proposals/${PROP_ID}/receipt?include_evidence=true" | jq .

   # Dedicated full evidence endpoint
   curl -s "http://127.0.0.1:8100/v1/repos/${REPO_ID}/proposals/${PROP_ID}/receipt/evidence" | jq .

   # CLI receipt command
   cargo run -p cli -- receipt --repo "${REPO_ID}" --proposal-id "${PROP_ID}"
   cargo run -p cli -- receipt --repo "${REPO_ID}" --proposal-id "${PROP_ID}" --full-evidence
   cargo run -p cli -- receipt --repo "${REPO_ID}" --proposal-id "${PROP_ID}" --json
   ```

---

## 5. Known Uncertainties & Risks (Static-Audit Only)

Because neither `bazel build` (Rattle/AnTT) nor `cargo test` could be executed in this headless editor:

1. **Rattle/AnTT tactic details:** While every import, keyword, loop-invariant field (`loop-g`, `now.g-iterator`, `now.gates.now`), and tactic call (`grind`, `omega`, `rw`, `lengths`, `elements`, `at_front`, `at_back`, `at_bound`, `auto`) was cross-checked against `upstream-guide/skills/rattle/SKILL.md`, `upstream-guide/skills/antt/SKILL.md`, and `upstream-guide/rattle/docs/GUIDE.md`, two areas carry residual verification uncertainty until the host runs `bazel build`:
   - Whether `auto` with `lengths` automatically discharges the `usize` overflow proof obligations in `summarize_gates` and `summarize_events` using the pre-loop `gates.len()` / `events.len()` bound (`length < 2 ^ 64` on `x86_64-linux`) and loop invariants, without needing an additional manual lemma.
   - Exact AnTT layout/unification behavior on `rw (hl, hlen) refl` and the `elim` arms in `proofs/Lib.antt`, or whether `decide_receipt`'s 4-tuple `ensures` clauses require any additional helper lemma in `default_tactic`.
2. **Rust compilation / clippy:** All Rust types, SQLx bindings (both SQLite `?` and PostgreSQL `$N` profiles), Axum extractors, Clap flags, and `reqwest` test calls were manually verified against `Cargo.toml` and existing source files, but minor compiler or `clippy` lints cannot be ruled out without running `cargo check` / `cargo test` / `cargo clippy`.
