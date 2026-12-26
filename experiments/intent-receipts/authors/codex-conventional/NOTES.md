# Promotion receipt implementation notes

## Adjustment to the plan

The initial plan identified the SQLite route as the first integration point,
but the workspace has a separate PostgreSQL router in
`aether-rs/crates/server/src/db_postgres.rs`. The feature was therefore added
to both routers with backend-native SQL placeholders. No promotion write path,
gate, score, or selection check was changed.

## Behavior

Use:

```text
GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt
```

`promoted: true` means the proposal is in a stored promotion's
`included_proposals`; `revision.head_id` and `revision.sequence` are that
promotion's destination revision. Excluded proposals return the stored
decision rationale when present. Pending or terminal proposals return a
short lifecycle explanation. When a containing promotion exists, the response
also returns the complete stored `promotion` row and gate results associated
with its destination head.

## Checks

Successful offline checks:

```bash
cd aether-rs
cargo test --workspace --offline
cargo check --workspace --offline
cargo check --workspace --no-default-features --features db-postgres --offline
```

The new unit tests verify exact included/excluded list membership and explicit
pending/rejected explanations. The workspace tests compile the route and model
integration, but no live HTTP/database integration test was added because this
run was required to avoid using an existing database or leaving a server
running. PostgreSQL compilation passes; its existing unrelated warnings remain.

`cargo fmt --all -- --check` reports pre-existing formatting differences across
the workspace. The implementation was not mass-formatted so unrelated files
remain untouched.
