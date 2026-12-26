# Promotion receipt feature plan

## Interpretation

Add a short, queryable receipt for each promotion attempt. An agent should be
able to ask for a receipt using a stable receipt identifier and learn whether
the submitted change was promoted, the canonical revision it reached, or the
reason it was rejected or otherwise did not reach the head. The receipt is a
projection of existing promotion facts; it must not participate in candidate
selection, scoring, gate execution, or head advancement.

## Design

- Add an in-memory receipt ledger to the Rust service layer, keyed by a
  generated receipt ID and retaining the full promotion evidence separately
  from the short summary.
- Have the promotion orchestrator create a receipt at request time and update
  it at each terminal outcome, including gate rejection and promotion failure.
- Expose a read-only server endpoint for a receipt's short answer and full
  evidence. Return `404` for an unknown receipt and `202` for an in-progress
  receipt.
- Keep receipt state additive and best-effort: existing promotion return
  values and decisions remain authoritative, and receipt bookkeeping cannot
  change them.
- Put substantive short-answer classification in a small Rust-dialect Rattle
  crate under `aether-rs/rattle/promotion_receipt`, with explicit contracts
  and complete proof files. Provide a host-copyable `BUILD.bazel` but do not
  claim to run the unavailable Linux/Rattle toolchain locally.

## Verification

Add behavioral Rust tests for promoted, rejected, failed, pending, and
unknown receipts, plus tests that the full evidence is retained. Run the
offline Rust workspace tests and document the exact commands and the
unverified host-side Rattle build in `NOTES.md`.

## Scope

Only `PLAN.md`, `NOTES.md`, and files below `aether-rs/` will be changed.
