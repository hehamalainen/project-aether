# Conventional review and rework

This is a third, reviewer-authored candidate. I started from a clean copy of baseline 545c0ab after reviewing both frozen conventional proposals. The two authors' submissions remain separate. I used the Codex proposal's read-only approach and the Google proposal's separate evidence URL and proposal-specific status events. I implemented the shared handlers and tests afresh. I chose HTTP as the agent interface and interpreted “made it in” as inclusion in a committed promotion with a matching destination revision. The current head may have advanced since that promotion.

## Interface

The same routes run behind the existing API token middleware on SQLite and PostgreSQL. Both return HTTP 404 for an unknown proposal or a proposal belonging to a different repository.

`GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt` returns the following shape for an included proposal.

```json
{
  "repo_id": "r",
  "proposal_id": "p_a",
  "status": "PROMOTED",
  "promoted": true,
  "revision": {"head_id": "h1", "sequence": 1},
  "reason": null,
  "evidence_url": "/v1/repos/r/proposals/p_a/receipt/evidence"
}
```

- `status` is the recorded lifecycle state. `promoted` answers the historical question. A later exclusion or status change does not erase the inclusion. When multiple records exist, the first inclusion in destination sequence and promotion ID order is checked against its head, sequence, repo and promotion ID.
- A negative answer has no revision. The service uses a matching status event if available, translates common gate, overlap and apply failures, and limits other reason text to 128 characters plus an ellipsis. Otherwise it reports the lifecycle stage. A pending answer can change.
- A promoted status with no corresponding publication, or an inclusion without a matching head, yields `promoted: null` with an explanation and no invented revision.
- `GET` on `evidence_url` returns the stored proposal, matching promotion records, heads, operation nodes, events, conflict sets, relevant snapshot rows and gate results, including the original stdout and stderr. It preserves the stored strings for evidence and proposal lists. Gates tied to the proposal or the included snapshot are available. An exclusion alone does not attach the winning batch's gates to the loser.

## What changed

Both routers merge the new receipt module before the existing authentication layer. Each response reads from one database snapshot. PostgreSQL explicitly uses repeatable read and a read-only transaction. The compact query selects lifecycle status, membership lists, destination identifiers and, for a negative result, the applicable event reason. It avoids fetching proposal content, full promotion evidence or gate logs.

The changes leave the submission, promotion, scoring, gate, conflict resolution and CRDT implementations as they were. There are no migrations, new persistence hooks or new runtime dependencies. The server declares Tower as a direct test dependency for in-process HTTP requests. Tower was already present in the workspace lockfile.

## Verification

I used Rust and Cargo 1.94.1. Run these checks from the candidate's `aether-rs` directory with the locked dependencies cached locally.

```sh
cargo build --locked --offline -p server
cargo test --locked --offline --workspace
cargo test --locked --offline --workspace --no-default-features --features db-postgres --no-run
cargo test --locked --offline --workspace --no-default-features --features db-postgres --lib --bins
cargo clippy --locked --offline --workspace --all-targets
cargo clippy --locked --offline --workspace --all-targets --no-default-features --features db-postgres
cargo clippy --locked --offline -p server --all-targets --no-deps --no-default-features --features db-sqlite
cargo clippy --locked --offline -p server --all-targets --no-deps --no-default-features --features db-postgres
rustfmt --edition 2021 --check crates/server/src/receipt.rs
```

The default workspace suite passed 64 tests. Four new tests send requests through the receipt router against a migrated in-memory SQLite database. They check a later exclusion, full retained logs, a read-only connection, bounded replies, separate reasons, wildcard lookalikes, missing records, changed lifecycle state, repeated reads and repository isolation. The PostgreSQL workspace test targets compiled and its 14 library and binary tests passed. These checks do not run a live PostgreSQL server or a network listener.

Workspace Clippy stopped in both profiles on two existing `absurd_extreme_comparisons` errors at `crates/crdt/src/symbol_adapters.rs` lines 156 and 204. Both failures also reproduced on baseline 545c0ab. The server-only Clippy runs succeeded in both profiles, with the same six PostgreSQL warnings as the baseline and no warnings in the new module. The new source and tests passed the formatting check.

## Limitations

The existing writers discard some failed attempts. For example, a SQLite request with no successful candidates can return HTTP 400 before any attempt record is written, leaving a pending proposal. A later read can report that stored state but cannot recover the failed gate output. This candidate keeps existing evidence retrievable and adds no attempt journal. Subsequent edits may have changed the content at today's head.

The SQL prefilter assumes IDs serialized as the server writes them. Membership is checked again by decoding each candidate JSON array. Malformed arrays cannot establish inclusion. A lookup can still scan a repository's history, and the optional full evidence response can be large. Each GET sees a consistent snapshot independently, so a later evidence request may include newer information.
