# Promotion Receipt Feature Plan & Mathematical Specification

## 1. Product Request & Interpretation

> "Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted."

### Interpretation

Agents submitting proposals to Aether currently have to inspect multiple tables and endpoints (`/proposals`, `/promotions`, `/head`, plus database-level gate results, metric events, and conflict sets) and reconstruct whether a proposal actually entered canonical history, which revision it landed at, or why it was rejected, superseded, quarantined, or is still waiting.

This feature adds a **read-only promotion receipt query** that answers an agent's question directly in a compact response while keeping all underlying evidence intact and accessible on demand:

1. **Did my change make it in?** (`made_it_in: bool`, `verdict: promoted | not_promoted | in_progress | indeterminate`)
2. **Which revision did it reach?** (`revision: { head_sequence, head_id, snapshot_id, content_hash, promotion_id, is_canonical_head, promoted_at }` present if and only if `verdict == promoted`)
3. **Why didn't it make it in (or why hasn't it settled yet)?** (`reason_code` + concise one-line `summary`)
4. **Keep the full evidence available:**
   - All existing tables and endpoints remain untouched.
   - The short receipt includes compact `evidence_summary` counters and a `full_evidence_url` pointing to the full evidence endpoint.
   - Agents can also request full evidence inline via `?include_evidence=true` or via `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence` (and `--full-evidence` in the CLI).
5. **Never change what gets promoted:**
   - The receipt feature is **strictly read-only**.
   - `PromotionEngine`, `PromotionOrchestrator`, `GateRunner`, `submit_proposal`, `request_promotion`, `commit_promotion`, and `crdt_promotion` are **not modified** in any way.
   - No database schema migrations are required.

### Codebase Realities Accounted For

Inspection of `aether-rs` revealed four concrete behaviors across the SQLite, PostgreSQL scalar, PostgreSQL CRDT, and external `commit_promotion` paths that the receipt logic must handle faithfully:

1. **SQLite gate failure leaves proposal status `PENDING`:** In `aether-rs/crates/server/src/main.rs` (`request_promotion`), when `policy_score == 0.0`, the server persists the snapshot and `aether_gate_results` rows and returns `success: false`, but does not flip `aether_proposals.status` from `PENDING` to `REJECTED`. Therefore, a `PENDING` proposal with recorded failing/errored/missing required gate evidence must be reported as `not_promoted` with the corresponding gate failure reason rather than falsely claiming it is merely awaiting evaluation.
2. **Batch gate attribution via `snapshot_id`:** In `PromotionOrchestrator::orchestrate_promotion_bounded`, batch promotions set `GateResult.proposal_id = None` and attach gate results to `snapshot_id`. Evidence loading must therefore gather gate results matched by `proposal_id = :proposal_id` **or** by `snapshot_id` of any promotion that included the proposal, deduplicated by `GateResult.id`.
3. **System metric event casing:** `main.rs`, `db_postgres.rs`, and `crdt_promotion.rs` insert uppercase strings (`"STATUS_PROMOTED"`, `"STATUS_REJECTED"`, `"STATUS_SUPERSEDED"`) into `aether_system_metric_events.event_type`, while `models::entities::SystemMetricEventType` derives `#[sqlx(rename_all = "snake_case")]`. The receipt loader reads `event_type` as raw `String` and normalizes case-insensitively so both uppercase and snake-case rows decode reliably.
4. **CRDT / sequential-fallback rejection reasons without gate rows:** In `crdt_promotion.rs` and sequential degradation fallback, rejected or superseded proposals record `event_reason` in `aether_system_metric_events` (e.g., `"sequential_degradation_gate_failed"`, `"sequential_degradation_apply_failed: ..."`, `"spatial_batching_exclusion"`, `"sequential_degradation_overlap"`, `"Superseded by <id>"`), and conflict resolution records `active_choice_id` in `aether_conflict_sets`.

---

## 2. User Interface & API Surface

### HTTP REST API (Both `db-sqlite` and `db-postgres` Backends)

1. **`GET /v1/repos/:id/proposals/:proposal_id/receipt`**
   - Query parameter: `include_evidence: bool` (optional, default `false`).
   - Returns `404 Not Found` if repository `:id` or proposal `:proposal_id` (in `:id`) does not exist.
   - Returns `200 OK` with `PromotionReceiptResponse`:
     - `repo_id`, `proposal_id`, `agent_id`, `proposal_status`
     - `made_it_in: bool`
     - `verdict: ReceiptVerdict` (`"promoted" | "not_promoted" | "in_progress" | "indeterminate"`)
     - `reason_code: ReceiptReason` (snake_case machine-readable cause)
     - `summary: String` (single concise human-readable sentence)
     - `revision: Option<ReceiptRevision>` (`head_sequence`, `head_id`, `snapshot_id`, `content_hash`, `promotion_id`, `is_canonical_head`, `promoted_at`) — omitted when `None`
     - `current_repo_head_sequence: i64`, `base_head_sequence: i64`
     - `evidence_summary: ReceiptEvidenceSummary` (counts of promotions, gates, required gates, events, conflict-set presence, semantic-fallback flag)
     - `full_evidence_url: String` (`"/v1/repos/{repo_id}/proposals/{proposal_id}/receipt/evidence"`)
     - `full_evidence: Option<PromotionReceiptEvidence>` — omitted by default; populated when `include_evidence=true`.

2. **`GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`**
   - Returns `404 Not Found` if repository `:id` or proposal `:proposal_id` does not exist.
   - Returns `200 OK` with `PromotionReceiptEvidence`:
     - Full `Proposal` entity
     - Repository head metadata (`repository_head_id`, `repository_head_sequence`) and parsed `configured_gates: Vec<GateConfig>`
     - `matching_promotions: Vec<Promotion>` (promotions whose `included_proposals` contains `proposal_id`)
     - `excluding_promotions: Vec<Promotion>` (promotions whose `excluded_proposals` contains `proposal_id`)
     - `reached_head: Option<AetherHead>`, `reached_snapshot: Option<Snapshot>`, `operation_graph_nodes: Vec<OperationGraphNode>`
     - `gate_results: Vec<GateResult>` (full stdout, stderr, exit codes, commands, durations)
     - `metric_events: Vec<MetricEventRecord>` (raw chronological system metric events)
     - `conflict_set: Option<ConflictSet>`
     - `decision_input: ReceiptDecisionInput` (the exact normalized input fed into the verified decision logic)

### CLI Interface (`aether-rs/crates/cli`)

```
aether receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> [--full-evidence] [--json]
```

- Sends `GET {base_url}/repos/{repo}/proposals/{proposal_id}/receipt` (adding `?include_evidence=true` when `--full-evidence` is passed, and `Authorization: Bearer $AETHER_API_TOKEN` when `AETHER_API_TOKEN` is set).
- Prints a concise multi-line receipt by default (or raw JSON with `--json`), plus pretty-printed full evidence when `--full-evidence` is supplied.

---

## 3. Architecture & Rattle / Rust Boundary

### Crate Layout

- **Verified Rattle Decision Crate:** `aether-rs/rattle/receipt_decision/`
  - `BUILD.bazel` — single `rattle_library(name = "receipt_decision", deps = ["@rattle//library/std"])` rule, directly copyable into Anthropic's `rattle/` directory for a Linux x86-64 proved build with zero axioms and zero skipped modules.
  - `src/lib.rt` — `#![targets("x86_64-linux")]`; all executable decision logic, marked `#[total]` with complete `ensures` contracts.
  - `specs/Lib.antt` — complete AnTT mathematical specifications (`abbrev pub`).
  - `proofs/Invariants.antt` — loop invariants for all slice-scanning loops.
  - `proofs/Lib.antt` — `default_tactic` plus machine-checked AnTT theorems establishing soundness, completeness, bounds, no-fabrication, and end-to-end consistency.
- **Rust Workspace Integration:**
  - `aether-rs/crates/models/src/entities.rs` — receipt API models (`ReceiptVerdict`, `ReceiptReason`, `ReceiptRevision`, `ReceiptEvidenceSummary`, `MetricEventRecord`, `ReceiptDecisionInput`, `PromotionReceiptEvidence`, `PromotionReceiptResponse`).
  - `aether-rs/crates/services/src/receipt_decision_bridge.rs` — strict boundary adapter mirroring the exact types, integer observation encodings, and function structure of `aether-rs/rattle/receipt_decision/src/lib.rt`, behind a `ReceiptDecisionEngine` trait.
  - `aether-rs/crates/services/src/receipt_service.rs` — read-only DB loader (dual SQLite / PostgreSQL via feature-gated `queries` modules, matching `trust_service.rs`), evidence normalizer, receipt assembler, and summary formatter.
  - `aether-rs/crates/server/src/main.rs` & `aether-rs/crates/server/src/db_postgres.rs` — route registration and read-only handlers for `/receipt` and `/receipt/evidence`.
  - `aether-rs/crates/cli/src/main.rs` — `aether receipt` subcommand.

### Boundary Justification & Trust Scope

Per `upstream-guide/rattle/docs/GUIDE.md` (§"What is missing" → *Verified FFI*), foreign code calling into a Rattle library requires `proved = False`, and Cargo does not compile `.rt` sources directly. To preserve a **fully proved** Rattle build with zero axioms and zero skipped modules while integrating cleanly into the existing Rust workspace:

- All substantive receipt decision logic (gate aggregation, earliest-revision selection, event aggregation, fail-closed gate verdict, precedence-ordered verdict and reason classification) is authored, formally specified, and machine-proved in `aether-rs/rattle/receipt_decision/`.
- The Rust/Rattle boundary is a narrow, pure, flat-value interface over primitive codes and enums (`ProposalState`, `ConflictState`, `&[u8]` gate codes, `&[u64]` included promotion sequences, `&[u8]` event codes, `u64` head/base sequences, `usize` configured required gate count, `bool` flags) returning `(ReceiptVerdict, ReceiptReason, Option<u64>, bool)`.
- Inside `aether-rs`, `services::receipt_decision_bridge` executes a line-for-line Rust realization of the verified Rattle functions over that exact boundary, validated by comprehensive Rust unit and SQLite integration tests.

---

## 4. Mathematical Specification

### 4.1 Domains & Encodings

Let $\mathbb{N}$ denote native natural numbers (`Prim.Native.Nat.ℕ`), $\mathbb{B} = \{\mathsf{false}, \mathsf{true}\}$ (`Bool`), and $\mathsf{Option}\;\mathbb{N} = \mathsf{None} \mid \mathsf{Some}\;n$.

#### Enumerations (defined in `src/lib.rt`, exported via `Rattle.receipt_decision.types`)

- $\mathsf{ProposalState}$:
  $\mathsf{PropIngested} \mid \mathsf{PropPending} \mid \mathsf{PropEvaluating} \mid \mathsf{PropPromoted} \mid \mathsf{PropRejected} \mid \mathsf{PropQuarantined} \mid \mathsf{PropSuperseded}$
- $\mathsf{ConflictState}$:
  $\mathsf{ConflictNone} \mid \mathsf{ConflictPending} \mid \mathsf{ConflictWonBySelf} \mid \mathsf{ConflictWonByOther}$
- $\mathsf{GateVerdict}$:
  $\mathsf{GatesOk} \mid \mathsf{GatesFailed} \mid \mathsf{GatesErrored} \mid \mathsf{GatesMissing}$
- $\mathsf{ReceiptVerdict}$:
  $\mathsf{VerdictPromoted} \mid \mathsf{VerdictNotPromoted} \mid \mathsf{VerdictInProgress} \mid \mathsf{VerdictIndeterminate}$
- $\mathsf{ReceiptReason}$:
  - Promoted reasons: $\mathsf{ReasonPromotedCanonical}$, $\mathsf{ReasonPromotedEarlier}$
  - Not-promoted reasons: $\mathsf{ReasonRequiredGateFailed}$, $\mathsf{ReasonRequiredGateErrored}$, $\mathsf{ReasonRequiredGateMissing}$, $\mathsf{ReasonApplyFailed}$, $\mathsf{ReasonSupersededByConflictWinner}$, $\mathsf{ReasonSupersededBySpatialOverlap}$, $\mathsf{ReasonSupersededOther}$, $\mathsf{ReasonQuarantined}$, $\mathsf{ReasonExcludedFromPromotion}$, $\mathsf{ReasonRejectedOther}$
  - In-progress reasons: $\mathsf{ReasonPendingEvaluation}$, $\mathsf{ReasonPendingStaleBase}$, $\mathsf{ReasonEvaluating}$, $\mathsf{ReasonIngested}$
  - Indeterminate reason: $\mathsf{ReasonMissingPromotionRecord}$

#### Compact Observation Byte Encodings (`u8` → $\mathbb{N}$)

- **Gate observation code $g \in \mathbb{N}$:**
  - Optional gates: $0=\text{Pending}, 1=\text{Running}, 2=\text{Pass}, 3=\text{Fail}, 4=\text{Skip}, 5=\text{Error}$
  - Required gates: $10=\text{Pending}, 11=\text{Running}, 12=\text{Pass}, 13=\text{Fail}, 14=\text{Skip}, 15=\text{Error}$
- **Chronological system metric event code $e \in \mathbb{N}$:**
  - $0=\text{Informational/Other}$, $1=\text{StatusPromoted}$
  - Terminal cause codes ($2 \le e \le 8$):
    $2=\text{Rejected(gate)}$, $3=\text{Rejected(apply)}$, $4=\text{Rejected(other)}$,
    $5=\text{Superseded(conflict winner)}$, $6=\text{Superseded(spatial/overlap)}$, $7=\text{Superseded(other)}$,
    $8=\text{Quarantined}$
  - $9=\text{SemanticFallback}$

### 4.2 Formal Functions

#### 1. Gate Evidence Aggregation
$$\mathsf{gate\_step}((p, rp, rf, re), g) = \begin{cases}
(p+1, rp, rf, re) & g \in \{2, 4\} \\
(p+1, rp+1, rf, re) & g \in \{12, 14\} \\
(p, rp, rf+1, re) & g = 13 \\
(p, rp, rf, re+1) & g = 15 \\
(p, rp, rf, re) & \text{otherwise}
\end{cases}$$
$$\mathsf{gates\_go}(acc, []) = acc, \qquad \mathsf{gates\_go}(acc, g \mathbin{::} xs) = \mathsf{gates\_go}(\mathsf{gate\_step}(acc, g), xs)$$
$$\mathsf{summarize\_gates}(xs) = \mathsf{gates\_go}((0, 0, 0, 0), xs)$$

#### 2. Earliest Reached Revision Selection
$$\mathsf{opt\_min}(\mathsf{None}, x) = \mathsf{Some}\;x, \qquad \mathsf{opt\_min}(\mathsf{Some}\;c, x) = \mathsf{Some}(\min(x, c))$$
$$\mathsf{earliest\_go}(acc, []) = acc, \qquad \mathsf{earliest\_go}(acc, x \mathbin{::} xs) = \mathsf{earliest\_go}(\mathsf{opt\_min}(acc, x), xs)$$
$$\mathsf{earliest\_revision}(xs) = \mathsf{earliest\_go}(\mathsf{None}, xs)$$

#### 3. System Event Aggregation
$$\mathsf{ev\_step}((c, n, fb), e) = \begin{cases}
(e, n+1, fb) & 2 \le e \le 8 \\
(c, n, \mathsf{true}) & e = 9 \\
(c, n, fb) & \text{otherwise}
\end{cases}$$
$$\mathsf{events\_go}(acc, []) = acc, \qquad \mathsf{events\_go}(acc, e \mathbin{::} xs) = \mathsf{events\_go}(\mathsf{ev\_step}(acc, e), xs)$$
$$\mathsf{summarize\_events}(xs) = \mathsf{events\_go}((0, 0, \mathsf{false}), xs)$$

#### 4. Fail-Closed Gate Verdict
$$\mathsf{classify\_gate\_failure}(cfg, rp, rf, re) = \begin{cases}
\mathsf{GatesFailed} & rf > 0 \\
\mathsf{GatesErrored} & rf = 0 \land re > 0 \\
\mathsf{GatesMissing} & rf = 0 \land re = 0 \land rp < cfg \\
\mathsf{GatesOk} & \text{otherwise}
\end{cases}$$

#### 5. Non-Promoted & Pending Reason Classifiers

- $\mathsf{classify\_superseded\_reason}(e, cs)$:
  1. If $cs = \mathsf{ConflictWonByOther}$ or $e = 5 \implies \mathsf{ReasonSupersededByConflictWinner}$
  2. Else if $e = 6 \implies \mathsf{ReasonSupersededBySpatialOverlap}$
  3. Else $\implies \mathsf{ReasonSupersededOther}$

- $\mathsf{classify\_rejected\_reason}(gv, has\_gates, e, excl)$:
  1. If $gv = \mathsf{GatesFailed} \implies \mathsf{ReasonRequiredGateFailed}$
  2. Else if $gv = \mathsf{GatesErrored} \implies \mathsf{ReasonRequiredGateErrored}$
  3. Else if $e = 2 \implies \mathsf{ReasonRequiredGateFailed}$
  4. Else if $e = 3 \implies \mathsf{ReasonApplyFailed}$
  5. Else if $has\_gates \land gv = \mathsf{GatesMissing} \implies \mathsf{ReasonRequiredGateMissing}$
  6. Else if $excl \implies \mathsf{ReasonExcludedFromPromotion}$
  7. Else $\implies \mathsf{ReasonRejectedOther}$

- $\mathsf{classify\_pending\_outcome}(gv, has\_gates, cs, excl, base\_seq, repo\_seq)$:
  1. If $has\_gates \land gv = \mathsf{GatesFailed} \implies (\mathsf{VerdictNotPromoted}, \mathsf{ReasonRequiredGateFailed}, \mathsf{None}, \mathsf{false})$
  2. Else if $has\_gates \land gv = \mathsf{GatesErrored} \implies (\mathsf{VerdictNotPromoted}, \mathsf{ReasonRequiredGateErrored}, \mathsf{None}, \mathsf{false})$
  3. Else if $has\_gates \land gv = \mathsf{GatesMissing} \implies (\mathsf{VerdictNotPromoted}, \mathsf{ReasonRequiredGateMissing}, \mathsf{None}, \mathsf{false})$
  4. Else if $cs = \mathsf{ConflictWonByOther} \implies (\mathsf{VerdictNotPromoted}, \mathsf{ReasonSupersededByConflictWinner}, \mathsf{None}, \mathsf{false})$
  5. Else if $excl \implies (\mathsf{VerdictNotPromoted}, \mathsf{ReasonExcludedFromPromotion}, \mathsf{None}, \mathsf{false})$
  6. Else if $base\_seq < repo\_seq \implies (\mathsf{VerdictInProgress}, \mathsf{ReasonPendingStaleBase}, \mathsf{None}, \mathsf{false})$
  7. Else $\implies (\mathsf{VerdictInProgress}, \mathsf{ReasonPendingEvaluation}, \mathsf{None}, \mathsf{false})$

#### 6. Core Receipt Decision & End-to-End Pipeline

$$\mathsf{decide\_receipt}(st, rev, is\_canon, repo\_seq, base\_seq, gv, has\_gates, ev, cs, excl) =$$
- When $rev = \mathsf{Some}\;s$:
  let $c = (is\_canon \land s = repo\_seq)$ in
  $(\mathsf{VerdictPromoted}, \mathsf{cond}\;c\;\mathsf{ReasonPromotedCanonical}\;\mathsf{ReasonPromotedEarlier}, \mathsf{Some}\;s, c)$.
- When $rev = \mathsf{None}$:
  - $\mathsf{PropPromoted} \implies (\mathsf{VerdictIndeterminate}, \mathsf{ReasonMissingPromotionRecord}, \mathsf{None}, \mathsf{false})$
  - $\mathsf{PropQuarantined} \implies (\mathsf{VerdictNotPromoted}, \mathsf{ReasonQuarantined}, \mathsf{None}, \mathsf{false})$
  - $\mathsf{PropSuperseded} \implies (\mathsf{VerdictNotPromoted}, \mathsf{classify\_superseded\_reason}(ev, cs), \mathsf{None}, \mathsf{false})$
  - $\mathsf{PropRejected} \implies (\mathsf{VerdictNotPromoted}, \mathsf{classify\_rejected\_reason}(gv, has\_gates, ev, excl), \mathsf{None}, \mathsf{false})$
  - $\mathsf{PropPending} \implies \mathsf{classify\_pending\_outcome}(gv, has\_gates, cs, excl, base\_seq, repo\_seq)$
  - $\mathsf{PropEvaluating} \implies (\mathsf{VerdictInProgress}, \mathsf{ReasonEvaluating}, \mathsf{None}, \mathsf{false})$
  - $\mathsf{PropIngested} \implies (\mathsf{VerdictInProgress}, \mathsf{ReasonIngested}, \mathsf{None}, \mathsf{false})$

$$\mathsf{decide\_receipt\_from\_evidence}(st, inc\_seqs, is\_canon, repo\_seq, base\_seq, cfg\_req, gates, events, cs, excl)$$
composes $\mathsf{summarize\_gates}(gates)$, $\mathsf{earliest\_revision}(inc\_seqs)$, $\mathsf{summarize\_events}(events)$, $\mathsf{classify\_gate\_failure}(cfg\_req, rp, rf, re)$, and $\mathsf{decide\_receipt}(\dots)$ with $has\_gates = (0 < \mathsf{length}(gates))$.

### 4.3 Formal Contracts & Machine-Checkable Theorems

Every executable function in `src/lib.rt` is marked `#[total]` (guaranteed panic-free, overflow-free, and terminating without IO on `x86_64-linux`) and carries functional `ensures` contracts tying its result to the AnTT specification and core safety/consistency invariants:

1. **Exact Specification Conformance (`ensures exact`)** for all 9 Rattle functions (`summarize_gates`, `earliest_revision`, `summarize_events`, `classify_gate_failure`, `classify_superseded_reason`, `classify_rejected_reason`, `classify_pending_outcome`, `decide_receipt`, `decide_receipt_from_evidence`).
2. **Verdict–Revision Bijection (`promoted_has_rev`, `rev_implies_promoted`)**:
   `verdict ≡ VerdictPromoted ↔ is_some reached_seq ≡ true`.
3. **Canonical Head Soundness (`canonical_implies_promoted`)**:
   `is_canonical_head ≡ true → (verdict ≡ VerdictPromoted) × (reason ≡ ReasonPromotedCanonical) × (reached_seq ≡ Some repo_head_seq)`.
4. **Verdict–Reason Consistency (`reason_matches_verdict`)**:
   Every returned `(verdict, reason)` satisfies `reason_consistent verdict reason ≡ true` (promoted reasons only for `VerdictPromoted`, non-promoted reasons only for `VerdictNotPromoted`, in-progress reasons only for `VerdictInProgress`, missing-record reason only for `VerdictIndeterminate`).
5. **No Fabricated Revisions (`thm-earliest-revision-member`, `thm-end-to-end-no-fabrication`)**:
   Whenever `decide_receipt_from_evidence` yields `VerdictPromoted`, it produces `Some m` together with a constructive index `i` such that `get_elem? included_seqs i ≡ Some m` (and `m` is minimal across all sequences in `included_seqs` via `thm-earliest-go-le-all`). Conversely, if `included_seqs ≡ []`, `verdict ≢ VerdictPromoted` and `reached_seq ≡ None`.
6. **Gate Aggregation Soundness & Bounds (`thm-gates-go-passed-bound`, `thm-gates-go-req-le-passed`, `thm-gates-go-req-sum-bound`, `thm-gates-go-has-fail`, `thm-gates-go-zero-fail-no-13`, `thm-gate-verdict-ok-iff`)**:
   All counters are bounded by `length gates`; `req_passed ≤ passed`; `req_passed + req_failed + req_errored ≤ length gates`; any required-fail gate (`13`) forces `req_failed > 0`; `GatesOk ↔ (req_failed ≡ 0 × req_errored ≡ 0 × cfg_req ≤ req_passed)`.
7. **End-to-End Gate Failure Propagation (`thm-end-to-end-gate-fail-not-promoted`)**:
   If `included_seqs ≡ []`, status is `PropRejected` or `PropPending`, and any element of `gates` is `13` (required gate failed), then `decide_receipt_from_evidence` deterministically returns `(VerdictNotPromoted, ReasonRequiredGateFailed, None, false)`.
8. **Event Aggregation Soundness (`thm-events-go-cause-valid`, `thm-events-go-count-bound`, `thm-events-go-zero-count`)**:
   `latest_cause` is always `0` or in `[2, 8]`, `terminal_count ≤ length events`, and `terminal_count ≡ 0 → latest_cause ≡ 0`.

### 4.4 What Remains Outside the Machine-Checked Proof

- **Rust–Rattle Equivalence:** Because verified Rattle prohibits foreign-called FFI without `proved = False`, the in-process Rust execution path (`services::receipt_decision_bridge`) is a manual structural mirror of `aether-rs/rattle/receipt_decision/src/lib.rt`, validated by tests rather than compiled directly from `.rt`.
- **Database Queries, JSON Parsing & String Classification:** SQL queries in `receipt_service.rs`, JSON parsing of `included_proposals`/`excluded_proposals`/`gate_config`, mapping of `event_reason` substrings to event codes `0..9`, and formatting of the human-readable `summary` string live in Rust outside AnTT.
- **HTTP Transport, Auth Middleware & CLI:** Axum routing, `AETHER_API_TOKEN` enforcement, `reqwest` HTTP calls, and terminal printing are outside AnTT and covered by Rust tests.
- **Database Consistency & Concurrency:** AnTT proves properties of the receipt decision function given its extracted evidence snapshot; it does not verify SQLite/PostgreSQL transaction isolation or external writes to the database.

---

## 5. Build & Verification Plan

### Rattle Proved Build (Host Linux x86-64)

Copy `aether-rs/rattle/receipt_decision` into Anthropic's `rattle/` repository (e.g., `rattle/receipt_decision`) and run from the `rattle` Bazel workspace root:

```bash
bazel build //receipt_decision:receipt_decision
```

No `proved = False`, no `unproved` modules, and no `axioms` are declared in `BUILD.bazel`.

### Rust Build, Lint & Tests (`aether-rs/`)

```bash
cargo build --workspace
cargo test --workspace
cargo clippy --workspace --all-targets --all-features
```
