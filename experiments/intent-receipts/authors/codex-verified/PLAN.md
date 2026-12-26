# Promotion receipt plan

## Interpretation

Agents need a read-only, compact answer for one proposal: whether it reached a
canonical promotion, which revision it reached, or why it has not. The full
promotion evidence must remain available, so the receipt will contain only a
bounded summary and a `promotion_id` that can be used with the existing
promotion listing endpoint. It must not invoke promotion, mutate rows, or
change selection, scoring, gates, or head advancement.

## API

Add `GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt`.

The JSON response is:

* `proposal_id`, `repo_id`
* `outcome`: `promoted`, `pending`, or `not_promoted`
* `revision`: the canonical `to_head_id` when promoted, otherwise `null`
* `head_sequence`: the reached sequence when promoted, otherwise `null`
* `promotion_id`: the promotion containing the proposal when promoted, otherwise `null`
* `reason`: a short stable explanation
* `evidence`: a compact list of promotion IDs and proposal status details; the
  complete evidence remains available from the existing promotion record.

The endpoint returns 404 for an unknown repository or proposal. A proposal is
considered promoted iff its ID appears in a promotion's `included_proposals`
JSON array. If it is not promoted and its current status is pending/evaluating/
ingested, the outcome is `pending`; all other known statuses are
`not_promoted`. Promotion lookup is ordered newest-first, so the first match is
the canonical receipt if legacy data contains duplicate inclusion records.

## Mathematical specification

Let `P` be the requested proposal ID, `S` its stored status, and `M` the list of
promotion rows for the same repository ordered by descending creation time.
For a promotion `m`, let `I(m)` be the decoded set of IDs in its
`included_proposals` field. Define:

```
first(P, M) = the least index i such that P ∈ I(M[i]), or ⊥ if none exists
promoted(P, M) = first(P, M) ≠ ⊥
pending(S) = S ∈ {INGESTED, PENDING, EVALUATING}
outcome(P, S, M) = PROMOTED if promoted(P, M)
                      PENDING if not promoted(P, M) ∧ pending(S)
                      NOT_PROMOTED otherwise
```

The revision and sequence are exactly `M[first(P, M)].to_head_id` and
`to_head_sequence` for `PROMOTED`, and absent otherwise. The implementation
must preserve the invariant that a promoted receipt is never produced without
an inclusion match, and that producing a receipt performs no write.

## Formal verification

`services::promotion_receipt` will contain the pure decision function and
Verus specifications. The proof establishes the two key implications for the
decision function: `PROMOTED` implies an inclusion match exists, and absence of
an inclusion match plus a pending status implies `PENDING`. The SQL query,
JSON decoding, HTTP routing, and database consistency are integration concerns
outside this proof and will be covered by Rust tests/build checks.

Exact verifier invocation:

```sh
RUSTUP_HOME="${VERUS_RUSTUP_HOME:-${RUSTUP_HOME:-}}" \
  "${AETHER_VERUS:?set AETHER_VERUS to the local Verus binary}" \
  --no-cheating aether-rs/crates/services/src/promotion_receipt_verus.rs
```

## Tests and reproduction

Add unit tests for the pure outcome mapping and route/handler tests where the
existing backend test setup permits. Reproduce with:

```sh
cargo test --workspace --offline
RUSTUP_HOME="${VERUS_RUSTUP_HOME:-${RUSTUP_HOME:-}}" \
  "${AETHER_VERUS:?set AETHER_VERUS to the local Verus binary}" \
  --no-cheating aether-rs/crates/services/src/promotion_receipt_verus.rs
```
