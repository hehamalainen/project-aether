# Promotion receipts implementation notes

## Behavior

`POST /v1/repos/{repo_id}/promotions` creates a receipt whose ID is the
returned `promotion_id`. Query it with:

```text
GET /v1/repos/{repo_id}/promotions/{promotion_id}/receipt
```

The JSON response is durable and read-only. `summary` gives the short answer;
`status` is `PROMOTED`, `REJECTED`, `FAILED`, or `PENDING`; `revision_id` and
`revision_sequence` identify the canonical revision when promotion succeeded;
`reason` explains a rejection; and `evidence` retains the complete evidence
JSON already produced by the promotion path. An unknown receipt returns 404.

Receipt writes happen after the request is accepted and before evaluation, but
the promotion engine never reads them. The canonical head CAS, candidate
ordering, gate execution, and scoring are unchanged. Receipt bookkeeping is
best-effort after the existing promotion result has been determined, so a
receipt update failure is logged and cannot retroactively change promotion.

The original plan called for an in-memory ledger; implementation changed this
to the existing SQL migration path so receipts survive process restarts. A
pending lookup returns HTTP 202 as planned; terminal receipts return HTTP 200.

## Local checks

From the repository root, the available offline Rust checks are:

```sh
cargo test --manifest-path aether-rs/Cargo.toml -p services --lib
cargo test --manifest-path aether-rs/Cargo.toml -p server --lib
cargo test --manifest-path aether-rs/Cargo.toml --workspace
```

For a manual API check, use a temporary database path and start the SQLite
server, then submit a proposal and promotion request. Fetch the receipt using
the `promotion_id` from the promotion response. Do not point the check at an
existing Aether database.

## Rattle build

The host can copy `aether-rs/rattle/promotion_receipt` into Anthropic's
`rattle/` Bazel module and run:

```sh
bazel build //promotion_receipt:promotion_receipt
```

The crate is Rust-dialect Rattle, targets `x86_64-linux`, has no user axioms,
and does not mark any module unproved. This editor has no Rattle compiler,
Linux x86-64 VM, or host Bazel module, so that build was not run here and is
the remaining host-side uncertainty. The local Rust adapter mirrors the
proved crate's four-way classification and has unit tests.

## Limitations

Receipts are currently attached to the SQLite server route. The separate
PostgreSQL server implementation was not changed because its route and state
types are independently compiled; the shared migration is included for schema
parity, but PostgreSQL receipt lookup remains a follow-up integration.
