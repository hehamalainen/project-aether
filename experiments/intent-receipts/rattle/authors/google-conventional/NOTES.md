# Implementation Notes, Adjustments, and Verification Instructions

## 1. Adjustments Since `PLAN.md`

`PLAN.md` has been preserved in its original form. The following implementation refinements were made while writing the code:

1. **Rattle Rust-dialect `std` compatibility hardening (`aether-rs/crates/promotion_receipt/src/lib.rs`)**:
   - Because `upstream-guide/rattle/tests/dialect/README.md` notes that `String` is not `Deref` or `Index<RangeFull>` in Rattle's standard library, the Rattle crate avoids all implicit `Deref` coercions and `Option::as_deref()` calls (using explicit `.as_str()`, `.as_slice()`, and pattern matching everywhere).
   - Replaced string slicing (`&s[i..j]`) and rarer `str` methods with small pure helpers over `.as_bytes()` and `.chars()` (`contains_ascii_ci`, `starts_with_bytes_ci`, `strip_superseded_by_prefix`, `trim_ascii_whitespace`, `truncate_chars`, `bytes_lt`) and eliminated `unreachable!()` and `i64::saturating_sub` in favor of exhaustive `match` and overflow-free `i128` subtraction.
2. **Latest-attempt gate semantics (`promotion_receipt` + `receipt_service`)**:
   - Updated `analyze_gates` in `promotion_receipt` to track the latest outcome per `gate_name` in chronological order, so a proposal that failed a required gate on attempt 1 and passed it on attempt 2 is not falsely reported as still failing that gate.
   - Updated `services::receipt_service::ReceiptService::collect_evidence` to order snapshots oldest-to-newest and sort deduplicated gate results by `(started_at, id)` before passing them to `promotion_receipt::decide_receipt`.
3. **Metric event decoding (`models::receipt::MetricEventEvidence`)**:
   - Inspection of `server/src/main.rs` and `server/src/db_postgres.rs` showed that server handlers insert uppercase event types (`STATUS_REJECTED`, `STATUS_SUPERSEDED`, `STATUS_PROMOTED`) into `aether_system_metric_events.event_type`, whereas `models::entities::SystemMetricEventType` uses `#[sqlx(rename_all = "snake_case")]`.
   - To avoid SQLx decode failures, `receipt_service` queries `aether_system_metric_events` into `MetricEventEvidence` with `event_type: String` and normalizes case-insensitively when translating into `promotion_receipt::MetricEventKind`.
4. **Offline lockfile update (`aether-rs/Cargo.lock`)**:
   - Added the local zero-dependency workspace member `promotion_receipt` to `aether-rs/Cargo.lock` (and under `services`'s dependency list) so `cargo build --locked --offline` / `cargo test --locked --offline` can resolve the workspace without network access.

---

## 2. Files Changed

- `PLAN.md` (original design and interpretation, preserved untouched)
- `NOTES.md` (this file)
- `aether-rs/Cargo.toml` & `aether-rs/Cargo.lock` (register `crates/promotion_receipt` workspace member)
- `aether-rs/crates/promotion_receipt/BUILD.bazel` (Rattle `rattle_library` target for Linux x86-64 proved build)
- `aether-rs/crates/promotion_receipt/Cargo.toml` (Cargo package manifest, zero external deps)
- `aether-rs/crates/promotion_receipt/src/lib.rs` (substantive receipt decision engine in the Rust dialect of Rattle + 17 unit/behavioral tests)
- `aether-rs/crates/models/src/receipt.rs` & `aether-rs/crates/models/src/lib.rs` (API response and full-evidence DTOs)
- `aether-rs/crates/services/Cargo.toml`, `aether-rs/crates/services/src/lib.rs`, `aether-rs/crates/services/src/receipt_service.rs` (read-only SQLite/Postgres evidence loader + Rattle integration + 4 SQLite integration tests)
- `aether-rs/crates/server/src/main.rs` (SQLite routes `GET /v1/repos/:id/proposals/:proposal_id/receipt` and `/receipt/evidence` + end-to-end HTTP test)
- `aether-rs/crates/server/src/db_postgres.rs` (PostgreSQL parity routes `GET /v1/repos/:id/proposals/:proposal_id/receipt` and `/receipt/evidence`)
- `aether-rs/crates/cli/src/main.rs` (`aether receipt` subcommand + formatting unit tests)

No existing promotion decision, orchestration, scoring, gate execution, CRDT merge, conflict resolution, or database migration files were modified.

---

## 3. Build and Testing Instructions (Host)

### A. Rattle Proved Build & Behavioral Tests (Linux x86-64)

Copy the Rattle crate directory into Anthropic's `rattle/` checkout and run a proved Bazel build and test pass:

```bash
# From the repository root containing this checkout:
cp -R aether-rs/crates/promotion_receipt /path/to/rattle/promotion_receipt

# Inside /path/to/rattle (Linux x86-64):
bazel build //promotion_receipt:promotion_receipt
bazel test //promotion_receipt:...
```

Notes for the Rattle build:
- `aether-rs/crates/promotion_receipt/BUILD.bazel` uses `rattle_library` with `crate_edition = "2021"` and `deps = ["@rattle//library/std"]`.
- There are **no user axioms**, **no `proved = False`**, and **no skipped/unproved modules**.
- `src/lib.rs` uses the Rust dialect of Rattle (`.rs` root) with default safety checks and includes 17 `#[test]` behavioral tests verified alongside the library.
- If iterating on a proof or dialect diagnostic, `bazel run //promotion_receipt:promotion_receipt.dev` and `bazel run //promotion_receipt:promotion_receipt.tests.dev` can be used before the final `bazel build` verdict.

### B. Rust Workspace Build, Lint, and Tests (SQLite Default)

```bash
cd aether-rs

# Run all unit, service, HTTP, and CLI tests (default db-sqlite feature)
cargo test --workspace

# Run targeted tests for the new feature
cargo test -p promotion_receipt
cargo test -p services receipt_service
cargo test -p server receipt_http_tests
cargo test -p server security_tests
cargo test -p cli

# Lint check (SQLite profile)
cargo clippy --workspace --all-targets
```

### C. Rust Workspace Build, Lint, and Tests (PostgreSQL Feature Profile)

```bash
cd aether-rs

# Compile & lint check (does not require a running Postgres server)
cargo check --workspace --tests --no-default-features --features db-postgres
cargo clippy --workspace --all-targets --no-default-features --features db-postgres

# Full Postgres test suite (requires a running Postgres database)
DATABASE_URL=postgres://localhost/postgres \
  cargo test --workspace --no-default-features --features db-postgres
```

### D. Manual API & CLI Reproduction

```bash
# Terminal 1: start the SQLite server
cd aether-rs
AETHER_DB_PATH="sqlite:///tmp/aether_receipt_demo.db" cargo run -p server

# Terminal 2: create a repo, submit a proposal, and ask for its receipt
curl -s -X POST http://127.0.0.1:8100/v1/repos \
  -H 'content-type: application/json' \
  -d '{"name":"receipt-demo"}'

# Short receipt (default: concise JSON, no large gate stdout/stderr blobs)
curl -s "http://127.0.0.1:8100/v1/repos/<REPO_ID>/proposals/<PROPOSAL_ID>/receipt"

# Short receipt with inline full evidence
curl -s "http://127.0.0.1:8100/v1/repos/<REPO_ID>/proposals/<PROPOSAL_ID>/receipt?include_evidence=true"

# Dedicated full-evidence endpoint
curl -s "http://127.0.0.1:8100/v1/repos/<REPO_ID>/proposals/<PROPOSAL_ID>/receipt/evidence"

# CLI short receipt and full evidence view
cd aether-rs
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID>
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> --evidence
cargo run -p cli -- receipt --repo <REPO_ID> --proposal-id <PROPOSAL_ID> --json
```

---

## 4. What Was Exercised vs. What Remains Uncertain

### Exercised in this editor
- Static code inspection of the existing `aether-rs` Rust workspace (`models`, `services`, `server`, `cli`, migrations) and the supplied `upstream-guide/` Rattle/AnTT documentation.
- Manual cross-checking of types, trait bounds, SQLite/PostgreSQL SQL placeholders and table schemas, Axum 0.7 route extractors, feature-gate symmetry, and Rattle Rust-dialect restrictions.

### Not executed / remains uncertain
- **No shell, Rust compiler, Cargo test runner, Bazel, Rattle compiler, or Linux x86-64 VM was available or run in this headless editor.** None of the code or tests have been compiled or executed yet.
- **Rattle toolchain verification**:
  - Whether `rattle_library` accepts `crate_edition = "2021"` alongside `src/lib.rs` cleanly in the host's exact Rattle checkout and whether all used `std` items (`String::from`, `String::push`, `String::push_str`, `String::as_str`, `Vec::as_slice`, `str::chars`, `str::as_bytes`, `format!`, `assert_eq!`) pass Rattle's proof checker without unexpected library gaps or step-limit issues.
- **Rust compilation & Clippy**:
  - Exact compiler/Clippy pass across both `db-sqlite` and `--no-default-features --features db-postgres` profiles, and exact `Cargo.lock` satisfaction under `--locked` (if the host uses a different Cargo lockfile version rule).
- **Live PostgreSQL execution**:
  - `receipt_service`'s `$N` PostgreSQL queries and `db_postgres.rs` route handlers have not been run against a live PostgreSQL instance (only SQLite in-memory tests are self-contained without an external DB).
- **Inherited Aether observability limits (intentional due to "never change what gets promoted")**:
  - Because no promotion write paths were modified, if an existing path rejects a proposal without persisting gate rows or metric events (for example, the PostgreSQL scalar `policy_score == 0.0` early rejection branch or the CRDT rejection branch), the receipt truthfully reports `pending_promotion` or `rejected_no_recorded_reason` rather than fabricating a cause.
- **Query scaling**:
  - `ReceiptService::collect_evidence` scans repository promotions, snapshots, and conflict sets and parses JSON ID lists in Rust for identical SQLite/PostgreSQL semantics. On repositories with very large histories, adding indexed proposal-to-promotion lookup or DB-side JSON filtering would improve latency.
- **Functional contracts / AnTT proofs**:
  - Per task instructions, this change uses the Rust dialect of Rattle with default safety checks and behavioral tests; additional functional `requires`/`ensures` contracts and AnTT proofs are left to a separate experiment.
