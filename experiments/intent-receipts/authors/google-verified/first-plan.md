# Promotion Receipt Feature — Interpretation, Architecture, and Formal Specification

## 1. Product Request

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

## 2. Interpretation & Design Decisions

### 2.1 Core Semantics
An agent submits a proposal (`proposal_id`) to a repository (`repo_id`). Later, the agent needs a **compact, deterministic answer**—without ingesting full stdout/stderr logs, diffs, timing maps, or CRDT internals—answering three questions:
1. **Did my change make it in?** (`made_it_in: bool`, `outcome: promoted | in_progress | not_promoted`)
2. **If yes, which revision did it reach?** (`revision`: `promotion_id`, `head_id`, `head_sequence`, `snapshot_id`, `content_hash`, `promoted_at`, `is_current_head`)
3. **If no, why didn't it?** (`reason`: structured `code`, concise single-line `summary`, optional `superseded_by`, optional list of `failed_gates`)

Two hard invariants govern the feature:
- **Keep the full evidence available:** The short receipt omits raw evidence payloads by default, but always reports `evidence_url` and `evidence_counts`. Agents can retrieve the complete, unmodified persisted evidence on demand via `?include_evidence=true` or the dedicated `/receipt/evidence` sub-resource.
- **Never change what gets promoted:** Receipt retrieval is strictly read-only and observational. It executes only SQL `SELECT` queries and leaves `PromotionOrchestrator`, `PromotionEngine`, `GateRunner`, `TrustService`, CRDT merging, CAS validation, and all write endpoints completely unchanged.

### 2.2 Edge Cases Observed in the Existing Aether-RS Codebase
Inspecting `aether-rs` reveals concrete lifecycle behaviors that receipts must handle truthfully:
1. **Batch-attributed gate results:** In `PromotionOrchestrator::orchestrate_promotion_bounded`, when more than one proposal is evaluated together (`included.len() > 1`), `aether_gate_results.proposal_id` is stored as `NULL`, and attribution flows through `aether_gate_results.snapshot_id -> aether_snapshots.included_proposals`. Receipt evidence loading must gather gate results both directly (`proposal_id = target`) and via matching snapshots (`included_proposals` contains `target`), deduplicated by `GateResult.id`.
2. **Failed gates leaving proposals `PENDING`:** In SQLite `request_promotion` (`crates/server/src/main.rs`), when `policy_score == 0.0`, the server persists the snapshot and failed `aether_gate_results` and returns `success: false`, leaving `aether_proposals.status = 'PENDING'`. The receipt must truthfully report `outcome = in_progress`, `made_it_in = false`, `proposal_status = PENDING`, and `reason.code = gate_failed` with the failing gate names.
3. **Superseded proposals from three sources:**
   - Conflict set resolution (`commit_promotion`): `aether_conflict_sets.active_choice_id` and `aether_system_metric_events.event_reason = "Superseded by <winner_id>"`.
   - Spatial/semantic batch exclusion (`PromotionOrchestrator`): `aether_system_metric_events.event_reason ∈ {"spatial_batching_exclusion", "sequential_degradation_overlap"}`.
   - Same-agent newer submission (`db_postgres.rs` `submit_proposal`): status updated to `SUPERSEDED` without an overlap/conflict event.
4. **Metric event casing mismatch:** `models::entities::SystemMetricEventType` uses `#[sqlx(rename_all = "snake_case")]`, whereas `main.rs`, `crdt_promotion.rs`, and `db_postgres.rs` insert UPPERCASE strings (`"STATUS_REJECTED"`, `"STATUS_SUPERSEDED"`, `"STATUS_PROMOTED"`). Receipt queries will decode `aether_system_metric_events.event_type` into `String` via `ReceiptMetricEvent` and normalize case-insensitively, avoiding runtime decode failures without modifying existing entities.
5. **Defensive integrity case (`PROMOTED` without a promotion row):** If database state marks a proposal `PROMOTED` yet no `aether_promotions` row includes `proposal_id`, Aether must **not** fabricate a revision. Instead, it reports `made_it_in = false`, `outcome = not_promoted`, `revision = None`, and `reason.code = missing_promotion_record`.

---

## 3. Interface & Architecture

### 3.1 HTTP API (SQLite & PostgreSQL Parity)
- `GET /v1/repos/:id/proposals/:proposal_id/receipt`
  - Query parameter: `include_evidence: bool` (optional, default `false`).
  - Returns `200 OK` with `PromotionReceipt` JSON, or `404 Not Found` if the repository or proposal does not exist in that repository.
  - Protected by existing `api_token_auth_middleware`.
- `GET /v1/repos/:id/proposals/:proposal_id/receipt/evidence`
  - Returns `200 OK` with `PromotionReceiptEvidence` JSON (complete unmodified persisted evidence bundle), or `404 Not Found`.

### 3.2 Short Receipt & Full Evidence JSON Shape
- `PromotionReceipt`:
  - `repo_id: String`
  - `proposal_id: String`
  - `proposal_status: ProposalStatus`
  - `made_it_in: bool`
  - `outcome: ReceiptOutcome` (`promoted` | `in_progress` | `not_promoted`)
  - `summary: String` (one-line concise summary)
  - `revision: Option<ReachedRevision>` (present iff `made_it_in == true`)
  - `reason: Option<NonPromotionReason>` (present iff `made_it_in == false`)
  - `evidence_url: String` (`/v1/repos/{repo_id}/proposals/{proposal_id}/receipt?include_evidence=true`)
  - `evidence_counts: EvidenceCounts` (`promotions`, `gate_results`, `metric_events`, `conflict_sets`, `operation_nodes`, `has_head`, `has_snapshot`)
  - `evidence: Option<PromotionReceiptEvidence>` (omitted when `include_evidence == false`; full unmodified evidence when `include_evidence == true`)
- `PromotionReceiptEvidence`:
  - `proposal: Proposal`
  - `landing_promotion: Option<Promotion>`
  - `related_promotions: Vec<Promotion>`
  - `head: Option<AetherHead>`
  - `snapshot: Option<Snapshot>`
  - `operation_nodes: Vec<OperationGraphNode>`
  - `gate_results: Vec<GateResult>`
  - `metric_events: Vec<ReceiptMetricEvent>`
  - `conflict_sets: Vec<ConflictSet>`

### 3.3 CLI Interface
Add subcommand to `aether-rs/crates/cli/src/main.rs`:
- `aether receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> [--evidence] [--json]`
  - Default prints a compact human-readable receipt with revision or non-promotion reason plus evidence pointer and counts.
  - `--evidence` requests `?include_evidence=true` and prints the full persisted evidence.
  - `--json` outputs raw JSON directly for agent/script consumption.

### 3.4 Module Layout (No `Cargo.toml` or Schema Changes)
- `aether-rs/crates/models/src/receipt.rs` (exported via `crates/models/src/lib.rs`)
- `aether-rs/crates/services/src/receipt_core.rs` (pure verified decision kernel, zero I/O, zero floats, executed at runtime)
- `aether-rs/crates/services/verus/receipt_verify.rs` (Verus formal specification, verified executable kernel, and machine-checked proofs T1–T7)
- `aether-rs/crates/services/src/receipt_service.rs` (read-only SQLx loader for SQLite and PostgreSQL, bijective `String <-> u64` ID interning, kernel invocation, human-readable summary rendering)
- `aether-rs/crates/server/src/main.rs` (SQLite routes + router helper + HTTP/SQLite integration tests)
- `aether-rs/crates/server/src/db_postgres.rs` (PostgreSQL routes)
- `aether-rs/crates/cli/src/main.rs` (`receipt` subcommand + unit tests)

---

## 4. Mathematical Specification

### 4.1 Abstract Domains
Let $\text{Id} = \mathbb{Z}_{\ge 0}$ (represented by `u64`, mapped bijectively from string IDs in a request scope via an interning table) and $\text{SeqNo} = \mathbb{Z}$ (`i64`).

- **Proposal status:**
  $$\mathcal{S} = \{\mathsf{Ingested}, \mathsf{Pending}, \mathsf{Evaluating}, \mathsf{Promoted}, \mathsf{Rejected}, \mathsf{Quarantined}, \mathsf{Superseded}\}$$
  Define $\mathsf{is\_in\_progress}(s) \iff s \in \{\mathsf{Ingested}, \mathsf{Pending}, \mathsf{Evaluating}\}$.

- **Gate status:**
  $$\mathcal{G} = \{\mathsf{Pending}, \mathsf{Running}, \mathsf{Pass}, \mathsf{Fail}, \mathsf{Skip}, \mathsf{Error}\}$$
  Define $\mathsf{is\_gate\_failure}(g) \iff g \in \{\mathsf{Fail}, \mathsf{Error}\}$.

- **Event reason class:**
  $$\mathcal{K} = \{\mathsf{None}, \mathsf{GateFailed}, \mathsf{ApplyFailed}, \mathsf{SpatialOverlap}, \mathsf{ConflictSuperseded}, \mathsf{Other}\}$$

- **Evidence records:**
  - Promotion record $r \in \text{PromoRec}$: `(promotion_id: Id, to_head_id: Id, to_head_sequence: SeqNo, includes_target: bool, excludes_target: bool)`
    *(Note: `includes_target` and `excludes_target` capture exact membership of `proposal_id` in parsed JSON arrays `included_proposals` and `excluded_proposals`; the kernel also models membership over explicit ID sequences `Seq<Id>`.)*
  - Gate record $g \in \text{GateRec}$: `(status: \mathcal{G})`
  - Metric event $e \in \text{EventRec}$: `(reason_kind: \mathcal{K}, winner_proposal_id: \text{Option}\langle\text{Id}\rangle)`
  - Conflict set $c \in \text{ConflictRec}$: `(resolved: \mathbb{B}, active_choice_id: \text{Option}\langle\text{Id}\rangle)`

- **Receipt outputs:**
  - $\mathcal{O} = \{\mathsf{Promoted}, \mathsf{InProgress}, \mathsf{NotPromoted}\}$
  - $\mathcal{R} = \{\mathsf{AwaitingPromotion}, \mathsf{GateFailed}, \mathsf{ApplyFailed}, \mathsf{SupersededByConflict}, \mathsf{SupersededByNewerProposal}, \mathsf{Quarantined}, \mathsf{Rejected}, \mathsf{ExcludedFromPromotion}, \mathsf{MissingPromotionRecord}\}$
  - $\text{RevisionRef} = (\text{promotion\_id}: \text{Id}, \text{head\_id}: \text{Id}, \text{head\_sequence}: \text{SeqNo}, \text{is\_current\_head}: \mathbb{B})$
  - $\text{ReceiptDecision} = (\text{made\_it\_in}: \mathbb{B}, \text{outcome}: \mathcal{O}, \text{revision}: \text{Option}\langle\text{RevisionRef}\rangle, \text{reason\_code}: \text{Option}\langle\mathcal{R}\rangle, \text{superseded\_by}: \text{Option}\langle\text{Id}\rangle)$

### 4.2 Evidence Scanner Specifications
Given ordered sequences $P = [p_0, \dots, p_{m-1}]$ (promotions ordered by `(to_head_sequence ASC, created_at ASC, id ASC)`), $G = [g_0, \dots, g_{k-1}]$ (gate results), $E = [e_0, \dots, e_{n-1}]$ (metric events ordered oldest-to-newest), $C = [c_0, \dots, c_{q-1}]$ (conflict sets), and target `proposal_id` $t$:

1. **Landing promotion lookup** $\mathsf{find\_landing\_promotion}(P)$:
   $$\mathsf{find\_landing\_promotion}(P) = \begin{cases} \mathsf{Some}(i) & \text{if } 0 \le i < |P| \land p_i.\text{includes\_target} \land (\forall j < i,\; \neg p_j.\text{includes\_target}) \\ \mathsf{None} & \text{if } \forall j \in [0, |P|),\; \neg p_j.\text{includes\_target} \end{cases}$$

2. **Excluding promotion lookup** $\mathsf{find\_excluding\_promotion}(P)$:
   $$\mathsf{find\_excluding\_promotion}(P) = \begin{cases} \mathsf{Some}(i) & \text{if } 0 \le i < |P| \land p_i.\text{excludes\_target} \land (\forall j \in (i, |P|),\; \neg p_j.\text{excludes\_target}) \\ \mathsf{None} & \text{if } \forall j \in [0, |P|),\; \neg p_j.\text{excludes\_target} \end{cases}$$

3. **Failed gate count** $\mathsf{count\_failed\_gates}(G)$:
   $$\mathsf{count\_failed\_gates}(G) = \big|\{j \in [0, |G|) \mid \mathsf{is\_gate\_failure}(g_j.\text{status})\}\big|$$
   with equivalence $\mathsf{count\_failed\_gates}(G) > 0 \iff \exists j \in [0, |G|),\; \mathsf{is\_gate\_failure}(g_j.\text{status})$.

4. **Event signal aggregation** $\mathsf{scan\_event\_signals}(E)$:
   - $\text{has\_gate\_failed\_event} \iff \exists j \in [0, |E|),\; e_j.\text{reason\_kind} = \mathsf{GateFailed}$
   - $\text{has\_apply\_failed\_event} \iff \exists j \in [0, |E|),\; e_j.\text{reason\_kind} = \mathsf{ApplyFailed}$
   - $\text{has\_overlap\_or\_conflict\_event} \iff \exists j \in [0, |E|),\; e_j.\text{reason\_kind} \in \{\mathsf{SpatialOverlap}, \mathsf{ConflictSuperseded}\}$
   - $\text{superseded\_winner\_id}$ is the `winner_proposal_id` of the latest event in $E$ with `winner_proposal_id = Some(w)` and $w \ne t$ (or `None` if no such event exists).

5. **Conflict winner lookup** $\mathsf{find\_conflict\_winner}(C, t)$:
   Returns $\mathsf{Some}(w)$ for the earliest $i \in [0, |C|)$ such that $c_i.\text{resolved} \land c_i.\text{active\_choice\_id} = \mathsf{Some}(w) \land w \ne t$; otherwise $\mathsf{None}$.

6. **Current head predicate** $\mathsf{is\_current\_head}(h_{\text{repo}}, q_{\text{repo}}, h, q)$:
   $$\mathsf{is\_current\_head}(h_{\text{repo}}, q_{\text{repo}}, h, q) \iff (h_{\text{repo}} = \mathsf{Some}(h)) \land (q_{\text{repo}} = q)$$

### 4.3 Core Decision Function $\delta(\text{facts})$
Let $\text{facts} = (s, \text{rev}, f_{\text{gate}}, f_{\text{apply}}, f_{\text{conflict}}, w_{\text{sup}}, f_{\text{excl}})$ be derived from the scanners:
- $\text{rev} = \mathsf{Some}(\text{RevisionRef}(p_i.\text{promotion\_id}, p_i.\text{to\_head\_id}, p_i.\text{to\_head\_sequence}, \mathsf{is\_current\_head}(\dots)))$ if $\mathsf{find\_landing\_promotion}(P) = \mathsf{Some}(i)$, else $\mathsf{None}$.
- $f_{\text{gate}} = (\mathsf{count\_failed\_gates}(G) > 0) \lor \text{ev.has\_gate\_failed\_event}$
- $f_{\text{apply}} = \text{ev.has\_apply\_failed\_event}$
- $f_{\text{conflict}} = \text{ev.has\_overlap\_or\_conflict\_event} \lor \mathsf{find\_conflict\_winner}(C, t).\text{is\_some}()$
- $w_{\text{sup}} = \mathsf{find\_conflict\_winner}(C, t).\text{or}(\text{ev.superseded\_winner\_id})$
- $f_{\text{excl}} = \mathsf{find\_excluding\_promotion}(P).\text{is\_some}()$

Define $\delta(\text{facts})$ totally by case analysis on $s$:

| `status` ($s$) | Condition | `made_it_in` | `outcome` | `revision` | `reason_code` | `superseded_by` |
|---|---|---|---|---|---|---|
| `Promoted` | $\text{rev} = \mathsf{Some}(r)$ | `true` | `Promoted` | $\mathsf{Some}(r)$ | `None` | `None` |
| `Promoted` | $\text{rev} = \mathsf{None}$ | `false` | `NotPromoted` | `None` | `Some(MissingPromotionRecord)` | `None` |
| `Ingested` \| `Pending` \| `Evaluating` | $f_{\text{gate}}$ | `false` | `InProgress` | `None` | `Some(GateFailed)` | `None` |
| `Ingested` \| `Pending` \| `Evaluating` | $\neg f_{\text{gate}} \land f_{\text{apply}}$ | `false` | `InProgress` | `None` | `Some(ApplyFailed)` | `None` |
| `Ingested` \| `Pending` \| `Evaluating` | $\neg f_{\text{gate}} \land \neg f_{\text{apply}} \land f_{\text{excl}}$ | `false` | `InProgress` | `None` | `Some(ExcludedFromPromotion)` | `None` |
| `Ingested` \| `Pending` \| `Evaluating` | otherwise | `false` | `InProgress` | `None` | `Some(AwaitingPromotion)` | `None` |
| `Rejected` | $f_{\text{gate}}$ | `false` | `NotPromoted` | `None` | `Some(GateFailed)` | `None` |
| `Rejected` | $\neg f_{\text{gate}} \land f_{\text{apply}}$ | `false` | `NotPromoted` | `None` | `Some(ApplyFailed)` | `None` |
| `Rejected` | $\neg f_{\text{gate}} \land \neg f_{\text{apply}} \land f_{\text{excl}}$ | `false` | `NotPromoted` | `None` | `Some(ExcludedFromPromotion)` | `None` |
| `Rejected` | otherwise | `false` | `NotPromoted` | `None` | `Some(Rejected)` | `None` |
| `Superseded` | $f_{\text{conflict}}$ | `false` | `NotPromoted` | `None` | `Some(SupersededByConflict)` | $w_{\text{sup}}$ |
| `Superseded` | $\neg f_{\text{conflict}}$ | `false` | `NotPromoted` | `None` | `Some(SupersededByNewerProposal)` | $w_{\text{sup}}$ |
| `Quarantined` | always | `false` | `NotPromoted` | `None` | `Some(Quarantined)` | `None` |

### 4.4 View Projection $\pi(\text{facts}, \text{meta}, \text{include\_evidence})$
$$\pi(\text{facts}, \text{meta}, b) = \bigl(\delta(\text{facts}),\; \text{evidence\_available} = \text{true},\; \text{evidence\_counts} = \text{meta},\; \text{inline\_evidence} = \text{if } b \text{ then } \mathsf{Some}(\text{meta}) \text{ else } \mathsf{None}\bigr)$$

### 4.5 Theorems to Prove in Verus (`--no-cheating`)
- **T1 (Dichotomy & Answer Completeness):** For all `facts`, letting $d = \delta(\text{facts})$:
  - $d.\text{made\_it\_in} \iff (d.\text{outcome} = \mathsf{Promoted})$
  - $d.\text{made\_it\_in} \iff d.\text{revision}.\text{is\_some}()$
  - $\neg d.\text{made\_it\_in} \iff d.\text{reason\_code}.\text{is\_some}()$
  - $d.\text{revision}.\text{is\_some}() \neq d.\text{reason\_code}.\text{is\_some}()$
- **T2 (Revision Soundness / No Fabricated Promotions):** For all inputs, $d.\text{made\_it\_in} \implies s = \mathsf{Promoted} \land (\exists i,\; p_i.\text{includes\_target} \land d.\text{revision} = \mathsf{Some}(\text{rev}(p_i)))$, and `is_current_head` matches repository head equality. Conversely, $s \ne \mathsf{Promoted} \lor (\forall i,\; \neg p_i.\text{includes\_target}) \implies \neg d.\text{made\_it\_in} \land d.\text{revision} = \mathsf{None}$.
- **T3 (Reason Soundness & Status-Outcome Alignment):**
  - $\mathsf{is\_in\_progress}(s) \implies d.\text{outcome} = \mathsf{InProgress} \land \neg d.\text{made\_it\_in}$.
  - $s \in \{\mathsf{Rejected}, \mathsf{Superseded}, \mathsf{Quarantined}\} \implies d.\text{outcome} = \mathsf{NotPromoted} \land \neg d.\text{made\_it\_in}$.
  - Every `ReceiptReasonCode` implies its exact supporting evidence precondition; `superseded_by.is_some()` implies $s = \mathsf{Superseded}$ and `superseded_by != Some(proposal_id)`.
- **T4 (Determinism & Evidence-Toggle Invariance):**
  - $\pi(\text{facts}, \text{meta}, \text{false}).\text{decision} = \pi(\text{facts}, \text{meta}, \text{true}).\text{decision}$.
  - $\pi(\text{facts}, \text{meta}, \text{false}).\text{inline\_evidence} = \mathsf{None}$ and $\pi(\text{facts}, \text{meta}, \text{true}).\text{inline\_evidence} = \mathsf{Some}(\text{meta})$.
  - Both views preserve `evidence_available == true` and `evidence_counts == meta`.
- **T5 (Executable Scanner Correctness):** Every executable scanner loop (`find_landing_promotion`, `find_excluding_promotion`, `count_failed_gates`, `scan_event_signals`, `find_conflict_winner`) terminates (proven via `decreases`), never overflows, and satisfies its exact quantifier specification.
- **T6 (End-to-End Composition):** `build_receipt_from_evidence` composing all scanners, $\delta$, and $\pi$ satisfies T1–T5 end-to-end.
- **T7 (Read-Only Non-Interference):** Modeling a repository state snapshot `RepoSnapshot` and an arbitrary promotion policy function $F: \text{RepoSnapshot} \to \text{PromotionOutcome}$, executing a receipt query leaves the state untouched ($S' = S$) and therefore $F(S') = F(S)$.

---

## 5. Formal Verification Strategy & Trust Boundary

### 5.1 Verifier Invocation
```bash
verus --no-cheating aether-rs/crates/services/verus/receipt_verify.rs
```
No `assume`, `admit`, `#[verifier::external_body]`, `#[verifier::external]`, `#[verifier::external_fn_specification]`, or `unsafe` will appear anywhere in the verification file.

### 5.2 Connection to Running Code
Because `aether-rs` is a standard Cargo workspace without `vstd` in `Cargo.lock`, the verified decision kernel is isolated in `aether-rs/crates/services/src/receipt_core.rs` with zero I/O, zero `serde`/`sqlx`/`chrono`, and zero floats, and executed directly at runtime by `ReceiptService`. The executable kernel functions in `aether-rs/crates/services/verus/receipt_verify.rs` have identical bodies to `receipt_core.rs`, verified by:
1. A Rust parity test (`test_verus_kernel_body_parity`) that reads both files and checks delimited kernel function bodies match verbatim.
2. An exhaustive Rust unit test enumerating all combinations of `KernelReceiptFacts` and checking T1–T4 directly on the compiled runtime code.

### 5.3 What Remains Outside the Verus Proof
- SQLx query correctness, SQL dialect parity (SQLite `?` vs PostgreSQL `$N`), and database transaction isolation.
- `serde_json` parsing of `included_proposals` / `excluded_proposals` / `proposal_ids` JSON arrays and HTTP JSON serialization.
- Heuristic string classification mapping free-text `event_reason` strings to `KernelEventReasonKind` and extracting winner IDs from `"Superseded by <id>"`.
- Axum HTTP routing, `api_token_auth_middleware`, and CLI rendering/HTTP client behavior.
- The file boundary between `receipt_core.rs` and `verus/receipt_verify.rs` (mitigated by the automated body-parity test and exhaustive runtime tests).

---

## 6. Verification & Test Plan
1. Run Verus: `verus --no-cheating aether-rs/crates/services/verus/receipt_verify.rs`
2. Run Rust workspace tests (SQLite default): `cd aether-rs && cargo test --workspace`
3. Run Rust linter: `cd aether-rs && cargo clippy --workspace --all-targets`
4. Run Rust PostgreSQL feature build/check: `cd aether-rs && cargo check --workspace --no-default-features --features db-postgres --tests` (and `cargo test` when `DATABASE_URL` is configured).
