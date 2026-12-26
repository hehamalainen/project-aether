# Post-review repair plan

I started from a copy of the integrated conventional review candidate. The original intent asks why a change did not make it in. I interpret this to include an unsuccessful attempt that leaves the change eligible for retry. The failure should be inspectable even when there is no publication. A receipt must keep reporting the actual stored lifecycle state.

The shared orchestrator evaluates a batch, then may retry individual changes. A failed gate's result can be discarded during this fallback. When there are no winners the service returns a bad request. The scalar writers can leave a proposal pending. The CRDT writer can mark it rejected. A mixed batch can commit one candidate and discard another candidate's failed gate output. This explains why querying only the committed history is insufficient.

## Approach before implementation

1. Collect transient gate results and proposal-specific rejection or exclusion reasons during the existing evaluation. Preserve which proposals participated in a batch and which one was tested sequentially. Do not rerun gates or change ordering, trust, scores, winners, transaction checks, HTTP decisions or proposal statuses.
2. Add an independent, indexed diagnostic journal for SQLite and PostgreSQL. Do not write discarded runs to the gate table read by the promotion engine. Record a complete attempt in a separate transaction following the original decision, before replying. Reuse an existing connection if one is held. Log diagnostic failures without turning them into a promotion failure.
3. Keep the receipt and evidence URLs and fields. Explain an unsuccessful attempt for a pending or rejected subject without asserting a terminal rejection for a pending change. Keep raw gate output in the evidence response. Preserve historical publication precedence on retries. A matching destination is evidence of inclusion. The mutable canonical flag cannot establish whether a historical revision was the preferred head when published.
4. Exercise a real failed gate and retry with in-process SQLite requests, as well as subject isolation, mixed outcomes, diagnostic write failure and historical head flags. Run the offline locked Rust tests and compile both profiles. The coordinating agent will perform live PostgreSQL assessment.

## Implementation and review

The complete candidate is in `project/`. Compare it with the unmodified seed using `diff -ru study/seed study/repair-review/project`. Compare it with the earlier integrated review using `diff -ru study/review/project study/repair-review/project`. All Rust paths below are relative to `project/aether-rs/crates/`.

- `services/src/evaluation_trace.rs` and `services/src/promotion_orchestrator.rs` collect diagnostics from actual gate runs. The new `PromotionBasis` carries the existing snapshot IDs, active dot and frontier clock. The previous orchestrator entry points still work. The observer retains the initial unsuccessful batch, failed individual runs, displaced successful individual runs and gate policy failures. Each run records its participants, required gates and full gate results. A proposal removed before a batch has no claim on its logs.
- The SQLite handler in `server/src/main.rs`, the PostgreSQL scalar handler in `server/src/db_postgres.rs` and the PostgreSQL CRDT handler in `server/src/crdt_promotion.rs` pass an evaluation trace to the same orchestrator. Each wrapper lets the inner handler finish, release any checked-out connection and produce its normal response. The wrapper then saves diagnostics before returning that response. This supersedes the preliminary plan to reuse a held connection. The writer holds none when saving diagnostics.
- The migrations named `20261226000000_receipt_attempts.sql` in `server/migrations/` and `server/migrations_pg/` add two tables. `server/src/receipt/attempts.rs` saves each attempt's complete run list once and indexes participating proposals by repository, proposal, time and attempt ID. One transaction covers all diagnostic rows, including chunked inserts for large batches. The promotion engine reads the original gate table, so new diagnostics cannot become evidence for scoring a retry. The normal success path with no discarded evaluations skips diagnostic writes.
- `server/src/receipt.rs` retains both authenticated GET routes. The compact response has the same fields. For example, the scalar failure case gives `status = PENDING`, `promoted = false`, a null revision and the reason “Still pending. Last recorded attempt failed. A required gate failed (check).” A rejected proposal with no recorded status event gets the same gate diagnosis without the pending qualifier. A matching lifecycle event still supplies other specific reasons. The summary uses a bounded gate name and does not read the journal's gate logs.
- The existing `evidence_url` returns the complete gate records in `gate_results`. The additional `attempts` array groups those records by attempt, timestamp, raw reason, stage, participant IDs, required gate names and result IDs. A multi-proposal batch is shared context. Individual traces are filtered to the requested proposal. The new `repository_head_id` is the repository's stored pointer at read time. Both GET handlers retain their existing single-snapshot read semantics.

**Historical revisions.** An exact inclusion plus its matching destination head, sequence, repository and promotion ID answers the historical question. A later successful retry supersedes older negative explanations. The `is_canonical` flag can stay set on old scalar heads, be cleared on a later publication, or be false at creation for a CRDT destination when another frontier entry is preferred. The receipt therefore identifies the committed destination. It makes no claim that the destination was ever the preferred head, that its contents remain at the current head, or that its head ID equals the repository pointer today.

**Decision review.** I checked both gate-result ownership changes against the original control flow. A failed initial set enters sequential fallback. If that path accepts a change, its successful results replace the failed set before scoring. If it accepts none, the original bad-request branch runs before scoring. Only a later successful sequential candidate displaces a prior winner's results. The score calculation still sees the final winner's gate results. Selection, gate execution and early stopping, trust math, status updates, publication writes, conflict handling and CAS conditions retain their original logic. I also injected a diagnostic insert failure after a mixed publication and verified the same successful publication, rejected loser and an empty journal. This is a source review and regression test, with no formal proof of equivalence.

## Checks

I ran Rust and Cargo 1.94.1 with the study's shared `ordinary-target`, `CARGO_PROFILE_DEV_DEBUG=0`, `CARGO_PROFILE_TEST_DEBUG=0`, `CARGO_INCREMENTAL=0` and an isolated temporary HOME and TMPDIR. From `project/aether-rs/`, the final checks were

```sh
cargo test --locked --offline --workspace
cargo test --locked --offline --workspace --no-default-features --features db-postgres --no-run
cargo test --locked --offline --workspace --no-default-features --features db-postgres --lib --bins
cargo clippy --locked --offline --no-deps -p server -p services --all-targets --no-default-features --features db-sqlite
cargo clippy --locked --offline --no-deps -p server -p services --all-targets --no-default-features --features db-postgres
rustfmt --edition 2021 --check crates/server/src/receipt.rs crates/services/src/evaluation_trace.rs
```

| Check | Result | Log alongside this document |
| --- | --- | --- |
| SQLite workspace | 70 passed, 0 failed | `sqlite.log` |
| PostgreSQL workspace test targets | All compiled | `compile-pg.log` |
| PostgreSQL library and binary tests | 15 passed, 0 failed | `unit-pg.log` |
| Server and services Clippy | Passed in both profiles with existing warnings | `clippy-sqlite.log`, `clippy-pg.log` |
| Formatting of receipt modules and trace | Passed | No output |

The nine receipt tests in `server/src/receipt/tests.rs` include five new cases. The new tests exercise failed required gates after an optional failure, complete 4 KiB output and stderr, one-connection operation, failed attempts on a pending proposal, repeated reads and retries, historical flags, a rejected proposal without a status event, mixed winners and losers, overlapping candidates and a journal transaction failure. The separate test in `services/src/evaluation_trace.rs` executes the shared orchestrator with a CRDT dot and frontier clock, checks both failure stages, verifies the later gate did not execute and observes the original error. It passes in both profiles.

## Limits

- This work began after the stated counterexample. It is a post-hoc repair and should be reported separately from the original candidate. The earlier discarded outputs cannot be reconstructed. The migrations retain new attempts from the upgraded server onward.
- These tests use no network listener or live PostgreSQL database. The test for rejection without a status event models that database state in SQLite. Live PostgreSQL handling remains with the coordinating agent. Existing PostgreSQL scalar code can still hold a connection while looking up trust or backfilling timing through the pool. The journal adds no nested checkout.
- The journal is deliberately separate from the publication transaction. A crash, cancellation or storage error between the decision and the journal commit can lose evidence. A failed journal write is logged and leaves the original response intact. Concurrent readers can see a decision before its diagnostics. An extra transaction can increase latency, and stored traces consume space. This candidate includes no retention policy. The per-request attempt UUID identifies a diagnostic record independently of publication IDs.
- The journal covers discarded evaluations. It does not record every infrastructure error, request with no eligible proposals, or unrelated CAS failure. Gate stdout and stderr retain the runner's existing text conversion. The original discarded workspaces are still removed, so their snapshot IDs label evaluations and do not imply published snapshots. Individual and batch logs can be large and contain sensitive material. Access uses the server's existing authorization boundary.
