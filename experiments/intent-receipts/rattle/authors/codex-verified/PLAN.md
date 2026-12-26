# Promotion receipt feature plan

## Interpretation

Agents need a read-only, deterministic explanation for one proposal after it has
entered Aether. The feature will expose
`GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt`. The response has a
short receipt (`promoted`, `excluded`, `pending`, or `not_found`), the canonical
revision (`head_id` and sequence) when known, and a compact reason. It also
contains an evidence object with the proposal's persisted status and every
matching promotion record's persisted evidence, so the short answer never
replaces the audit trail.

The endpoint will only read `aether_proposals`, `aether_promotions`, and the
repository head. It will not call promotion code, update status, create a
promotion, or reinterpret any gate result. A proposal is considered promoted
only when its id occurs in a promotion's `included_proposals`; an occurrence in
`excluded_proposals` is an explicit exclusion. If neither is true, the persisted
proposal status is used for a pending/rejected/quarantined/superseded answer.
The newest matching promotion is selected for the short receipt, while all
matching rows remain in evidence.

## Mathematical specification

Let `I` mean the proposal id occurs in an included-proposals list and `E` mean
it occurs in an excluded-proposals list. Let `S` be the persisted proposal
status, encoded for the verified decision function as:

* `0 = pending-like` (ingested, pending, evaluating),
* `1 = rejected`, `2 = quarantined`, `3 = superseded`, and `4 = promoted`.

The receipt decision is the total function `D(S,I,E)`:

```
D(S,I,E) = promoted       if I
           excluded       if not I and E
           pending        if not I and not E and S = 0
           rejected       if not I and not E and S = 1
           quarantined    if not I and not E and S = 2
           superseded     if not I and not E and S = 3
           promoted       if not I and not E and S = 4
           rejected       otherwise
```

The precedence makes promotion membership authoritative and makes contradictory
stored status unable to hide an actual inclusion. The Rattle function implements
this exact finite decision table. Its contracts state that inclusion always
returns `promoted`, exclusion without inclusion returns `excluded`, and each
remaining status returns its documented result. AnTT proofs machine-check those
branches without axioms or skipped modules. The Rust adapter maps database
strings to the finite status codes and uses the same table; Rust tests cover the
adapter's mappings and evidence extraction. The Rattle proof establishes only
the pure decision table, not SQL correctness, JSON parsing, HTTP authentication,
or the immutability of the promotion transaction. Those remain covered by the
existing database/API implementation and targeted Rust tests.

## Files and integration

* `aether-rs/rattle/promotion_receipt/` will contain the Rattle source,
  `specs/`, `proofs/`, and copyable `BUILD.bazel`.
* `aether-rs/crates/services/src/promotion_receipt.rs` will contain the Rust
  adapter and serializable response/evidence types.
* `aether-rs/crates/server/src/main.rs` and `db_postgres.rs` will add the
  read-only route for SQLite and PostgreSQL.
* `aether-rs/crates/models/src/entities.rs` will contain API response types.
* `NOTES.md` will document the build/test commands and the fact that the Rattle
  Linux x86-64 build was not available in this editor.

## Verification

Rust checks will use `cargo test --workspace` from `aether-rs` and the relevant
server feature checks if available offline. The host-side Rattle command is:

```
cd aether-rs/rattle/promotion_receipt
bazel build //:promotion_receipt
```

The host may copy this directory into Anthropic's `rattle/` checkout and run
that command with the local Rattle Bazel repository. No Rattle compiler or
Linux x86-64 VM is present here, so that build will not be claimed as run.
