# Promotion receipt feature plan

## Interpretation

Agents need a short, queryable answer for one proposal: whether it reached a
canonical promotion, the destination revision if it did, or the current reason
it did not. The answer must be an observation of Aether's existing records; it
must not re-run gates, score proposals, mutate statuses, or alter promotion
selection.

## Design

Add a read-only endpoint:

`GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt`

The response will contain the proposal status, a boolean `promoted`, the
promotion and destination head/sequence when the proposal is included, and a
short `reason` when it is pending or excluded. It will also include the stored
promotion record as `promotion` and gate rows as `gate_results`, preserving the
full evidence needed to audit the short answer. A proposal that has not yet
been observed in a promotion will report its lifecycle status and a stable
explanation; an excluded proposal will use the promotion's decision rationale
when available.

The lookup will verify both repository and proposal identity, then inspect
promotion records and parse their existing JSON proposal lists. It will not
use a new database table or change any existing write/query used by promotion.

## Tests and reproduction

Add model serialization coverage for the receipt shape and server-side tests
for included, excluded, and still-pending outcomes. Build and run the Rust
workspace tests offline. For a live manual check, start the SQLite server with
an isolated `AETHER_DB_PATH`, submit a proposal, promote it using the existing
endpoint, and GET the receipt URL; repeat with a proposal that is not included.

## Constraints

Only `PLAN.md`, `NOTES.md`, and files under `aether-rs` are in scope. This
original plan is preserved; any later discoveries or deviations belong in
`NOTES.md`.
