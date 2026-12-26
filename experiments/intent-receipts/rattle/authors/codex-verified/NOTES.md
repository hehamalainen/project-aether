# Promotion receipts

The feature adds a read-only endpoint:

```text
GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt
```

It returns a short `outcome`, `made_it_in`, optional canonical `revision`, and
`reason`. The `evidence.promotions` array retains every promotion row for the
repository, including the persisted included/excluded proposal lists, evidence
JSON/text, rationale, target revision, and timestamp. The server never updates
proposal, promotion, head, or gate state while serving this endpoint. Promotion
membership is authoritative, so a recorded inclusion wins even if a legacy
proposal status is stale; excluded membership is reported before a pending
status. Missing proposals return HTTP 404.

The pure decision table is duplicated at the Rust database boundary and in the
verified Rattle crate under `aether-rs/rattle/promotion_receipt`. The Rattle
codes are `0 promoted`, `1 excluded`, `2 pending`, `3 rejected`, `4 quarantined`,
and `5 superseded`. Its `ensures` clause points at the mathematical table in
`specs/Lib.antt`; the proof module installs the standard verified `auto` tactic
for all generated branch goals. It uses no axioms and does not mark any module
unproved. The proof covers only the finite decision function. SQL queries,
JSON decoding, HTTP routing/authentication, and the guarantee that promotion
transactions are unchanged remain outside the Rattle theorem and are tested or
reviewed in the Rust implementation.

## Checks

Run the Rust tests offline from the workspace:

```sh
cd aether-rs
cargo test --workspace
```

For the host's Anthropic Rattle checkout, copy the directory
`aether-rs/rattle/promotion_receipt` into the checkout's package area and run
the proved Linux x86-64 build (with the checkout's normal local Bazel setup):

```sh
cd rattle/promotion_receipt
bazel build //:promotion_receipt
```

This editor has no Rattle compiler, Bazel Rattle repository, or Linux x86-64
VM. I therefore did not run or claim the Rattle build. The host must treat a
non-zero Rattle build as a failure rather than relying on the Rust tests.
