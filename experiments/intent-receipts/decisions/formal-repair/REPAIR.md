# Post-evaluation repair of Aether promotion receipts

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

## What failed

The independent observation supplied for this repair was that six PostgreSQL
follow-ups could report a pending proposal after a required gate failed but
could show neither the reason nor its evidence. This repair was designed
**after** that finding. The original result stands. The revised reading was
written in [SPEC.md](SPEC.md) before changing the implementation.

The first version could only interpret committed records. In the shared
orchestrator, a required failure can discard the initial batch and trigger
sequential fallback. If no proposal survives, it returns an error before a
promotion can carry any evidence. The scalar path can leave the proposal
pending. The CRDT error path can mark it rejected. A pending proposal in this
case and an untried pending proposal can have identical receipt inputs. No
function of those inputs can distinguish the histories. Preservation must
start where those histories still differ.

## What changes

- The orchestrator collects results from the actual evaluated group after
  overlap filtering, and separately from each failed fallback. A zero policy
  score also qualifies when the evaluated results contain a failure or error.
  Passing results preceding a failure, the exact commands, logs, exit codes,
  timestamps and identifiers are kept as the runner produced them. A skipped
  or never-started command gains no fictitious result.
- PostgreSQL scalar, PostgreSQL CRDT and SQLite promotion handlers obtain the
  existing response or error first. They then append the request's captured
  attempts in one independent transaction before replying. The SQLite and
  PostgreSQL migrations add `aether_receipt_gate_attempts`. A separate table
  matters because the existing scorer can read `aether_gate_results`.
  Recording failures there could influence a later promotion.
- The compact receipt reads attribution and statuses without fetching archived
  logs. An unpromoted pending proposal with an attributable failed attempt
  reports `in_progress` and `gate_failed`. A rejection keeps its rejection
  status. An explicit application failure takes priority over an older failed
  batch. A subsequent success reports the first actual landing. The full
  view retains the history in `failed_attempts` and `gate_results`. An
  attempt's snapshot ID identifies its gate workspace and does not imply a
  committed snapshot.
- In full evidence, `heads[].is_canonical` and `revision.is_current_head`
  both use equality of head ID **and** sequence with the repository's current
  pair in the same read transaction. `heads[].recorded_is_canonical` exposes
  the original database bit. The stored row remains unchanged.

## Checks on this revision

| Check | Local result |
|---|---|
| Verus with compilation and `--no-cheating` | 27 verified, 0 errors. The manifest requires 14 executable functions and one proof function. |
| SQLite default workspace | 72 tests passed, including three new server tests with real shell gates and one new attribution test. |
| PostgreSQL feature | Server with tests type-checked. All three receipt service tests passed under this feature without opening a socket. |
| Receipt decision comparison | 1,344 combinations evaluated with and without archived failure evidence. |
| [Proof mutations](challenge.json) | All eight original and six new changes produced a postcondition or loop invariant failure. |
| [Producer and archive mutations](archive_controls.json) | All five changes produced expected runtime test failures. Pristine and restored copies both passed. |

The default tests invoke the real SQLite promotion function with an isolated
storage root, and exercise the HTTP router in process. A required gate exits
23 after a successful setup command. The first request returns the existing
error, and creates no canonical promotion, head, scoring gate record or
snapshot. After closing and reopening the database, a read-only query finds
two failed attempts with four complete gate results. A successful retry and
then another promotion exercise the historical revision and both head flags.

A mixed batch promotes one proposal, rejects one and supersedes a third before
evaluation. Only actual participants receive the batch evidence. Injecting an
abort on the second archive write rolls back the entire archive and leaves
the same winner, exclusion list, sequence and count of scoring gate records.
An optional gate failure alone still permits promotion. Separate controls
remove either capture site, include a prefiltered proposal, strip diagnostic
output or panic on a storage error. Each is caught by the real gate tests.

## What the proof establishes

Verus compiles the same `receipt_core.rs` used by the Rust services. For
decoded evidence it checks exact proposal membership, direct assignment,
failure detection, reason priority, the first included promotion, and the
current and recorded head fields. The executable builder establishes a
selection predicate for every attempt history. The proof
`attempts_preserve_selection` uses uniqueness of the earliest inclusion to
show that two such results at fixed proposal ID, status, ordered promotion
rows and current head agree on inclusion, outcome and the complete revision.
Their explanations can differ.

That theorem covers the reported selection. Producer placement, database
transactions, schema deployment, actual policy, concurrency, serialization,
route authorization and equivalence of real promotion outcomes remain
integration obligations. No live PostgreSQL run or process restart was done
as part of these local checks. A database close and reopen tested SQLite
durability. The separate live assessment should report its own results.

## Operational limits and replay

The archive has no path back into scoring or head updates. Its write adds
latency, storage and temporary memory for retained logs. A failed write is
logged and the pre-existing promotion response is returned. A database outage,
request cancellation or crash before the separate commit can lose evidence.
A concurrent read can precede that commit. The archive uses Aether’s workspace
ID within each repository. An ID collision rejects the archive transaction.
Already discarded records cannot be reconstructed. A gate failure describes a recorded attempt and may have
occurred in a batch or before a retry. The proof supplies no claim about
a different scheduling of concurrent requests.

[handoff.json](handoff.json) names the complete 22-file change relative to
the original public base, the verifier entry, required functions and Cargo
argument lists. Both Cargo commands passed after re-materializing the changed
files over the earlier candidate and checking the resulting tree byte for
byte against this revision. Apply the matching database migration before use.
The command list in [SPEC.md](SPEC.md) runs from the materialized project root.
To reproduce the additional checks, point `VERUS` at the matching verifier
and select its Rust toolchain for the first command. Use an isolated Cargo
target and an offline dependency cache for the remaining commands.

```sh
python3 -B challenge.py project
python3 -B archive_controls.py project
cargo test --manifest-path project/aether-rs/Cargo.toml --offline --locked -p services --test receipt --no-default-features --features db-postgres
```

The mutation helpers use temporary copies. During development a reused Cargo
target selected a previous mutant binary for older source timestamps. The
archive helper now refreshes source times in its temporary copy and runs the
restored program again after the mutations.
