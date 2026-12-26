# Implementation notes

## Adjustments

* Verus proof syntax cannot be placed in a normal Rust module because `rustc`
  still parses inactive `cfg(verus)` items. The machine-checkable proof was
  therefore placed in `aether-rs/crates/services/src/promotion_receipt_verus.rs`.
  It mirrors the exact three-branch decision function used by the running
  `promotion_receipt` module and verifies the classification implications with
  `--no-cheating`.
* The first standalone Verus invocation reported that the input had no `main`.
  A no-op entry point was added to the verifier-only input; the proof itself was
  not weakened. The final invocation passed with `2 verified, 0 errors`.

## Verification

Passed:

* `cargo check --workspace --offline`
* `cargo check -p server --no-default-features --features db-postgres --offline`
* `cargo test -p services --offline` (9 tests passed)
* `cargo test -p server --offline --no-run`
* `AETHER_VERUS=... RUSTUP_HOME=... $AETHER_VERUS --no-cheating aether-rs/crates/services/src/promotion_receipt_verus.rs`

An attempted `cargo test -p server --offline --lib` was not a product failure:
the server package is a binary-only crate and Cargo reported “no library targets
found”. The succeeding `--no-run` command compiled its binary and integration
test targets.

## Limitations

The receipt handler loads all promotion summaries for the repository to retain
correctness for proposals older than the existing promotions-list limit. It
does not copy promotion evidence into the short response; the returned
promotion ID references the authoritative promotion record exposed by the
existing promotions API. JSON with malformed `included_proposals` is treated
as non-inclusion, matching fail-closed behavior, while the existing promotion
record remains untouched.
