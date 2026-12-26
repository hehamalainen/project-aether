# Resolving the two promotion receipt proposals

The only product requirement was the sentence below. The third session read
the public Rust base at `545c0ab`, the two initial interpretations and the
two frozen submissions. It wrote the mathematical reading in `SPEC.md` before
implementing the integrated proposal. The choices below are interpretations
of the request. They were not supplied acceptance criteria.

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

## Two inputs that distinguish the proposals

| Same stored facts | Codex | Google | Integrated receipt |
|---|---|---|---|
| PENDING with a committed inclusion at sequence 3 | Promoted | In progress | Promoted at 3, with stored status PENDING visible |
| PROMOTED with inclusions at 3 and 9, increasing timestamps | 9 | 3 | 3, the first landing |
| PROMOTED without inclusion | Generic status explanation | Missing record | Missing record, no revision |
| A failed batch gate and PENDING, without inclusion | Pending | In progress, gate failed | In progress, gate failed on a recorded attempt |

The first two rows are executable counterexamples to equivalence.
`compare.py` compiled the two original pure Rust modules in one temporary
Cargo package. It also ran the original SQLite history queries on an
in-memory table with two matching rows. The compact classifier takes a
membership bit, so the comparison supplied that bit directly and used the
first matching row in its actual query order. The other classifier took the
ordered promotion inputs. `disagreements.json` records the results. This
comparison isolates the decisions and query ordering. It does not simulate
HTTP or establish how frequently inconsistent histories arise.

The distinction matters in a receipt. A recorded inclusion is positive
historical evidence even if the status column changed. A later successful
attempt should not move the first reached revision. A failed gate can leave
the proposal pending, so a recorded failed attempt and a final rejection are
different facts. An unrecorded failure cannot be reconstructed by reading.

## How the integration used each submission

- Codex contributed the three-way inclusion-first classifier and its test
  cases, the compact promotion-column query and exact decoded ID matching.
  Its proof operated on a separate specification with two Boolean inputs.
  Its evidence ID alone could point outside the most recent 100 promotions
  returned by either backend's listing route.
- Google contributed the structured revision and reason types, the distinction
  between direct and batch gates, status-aware handling of missing records,
  evidence retrieval, the CLI command and the competing-proposal HTTP test.
  Its planned verification used a separate executable mirror. The submitted
  proof did not parse in the clean replay. The proposal's source-parity test
  alone could not establish the proposed theorems.
- The integrating session replaced both mirrors with proof annotations on
  the executable Rust functions used by the service. It added exact byte
  membership, joint classification and revision obligations, conservative
  event recognition, snapshot-consistent reads, selective evidence loading,
  one shared authenticated router, in-process HTTP tests and the negative
  controls below. The server tests use Tower, already present in the lockfile
  through Axum. The only lockfile edit is a direct test dependency edge.

## What was measured

| Local check | Result |
|---|---|
| Clean Verus library build with `--no-cheating --compile` | 20 verified, 0 errors, 10 executable functions named in the handoff |
| Default offline locked Rust workspace | 68 passed, 0 failed, including eight new tests |
| Reconstructed project from the base plus the 17 listed files | Both handoff commands passed with an API token configured |
| PostgreSQL profile | Server and test targets compiled. Live execution is a separate assessment |
| Exhaustive small decision matrix | 1,344 combinations of seven statuses, three rejection signals and six Boolean choices |
| Scoped Clippy on the four affected packages | Passed, with warnings in unchanged promotion code |
| Workspace Clippy | Stopped on two existing unsigned comparisons in `crdt/src/symbol_adapters.rs` at lines 156 and 204 |

The test harness measures compact JSON serialization in bytes. Both cases
compare the short answer to the inline answer with the evidence field removed.

| Migrated SQLite fixture | Short | Including evidence |
|---|---:|---:|
| Pending batch gate with 110,000 bytes of raw stdout | 281 | 121,859 |
| 503 related history records including a 128 KiB log | 281 | 300,904 |

These are fixture sizes. Actual identifiers affect the byte count. The short
query avoids loading proposal diffs, gate output and promotion evidence.
It still scans serialized promotion lists and relevant gate metadata. The
results provide no latency, throughput or large-repository memory guarantee.

## Direct proof challenges

Each run used a fresh scratch library. The unmodified source passed.
`challenge.py` changes one piece of executable Rust at a time and leaves
contracts unchanged. Each of the following eight changes produced one
verification error. Syntax errors and unsupported verifier constructs are
excluded from the accepted negative controls.

| Executable change | Failed obligation |
|---|---|
| Allow an identifier prefix to match | Equality loop entry invariant |
| Replace the first match with the last | First-witness loop invariant |
| Hide an inclusion when the status is active | Classification postcondition |
| Return row zero instead of the matched row | Composed revision postcondition |
| Ignore sequence when checking the current head | Current-head postcondition |
| Attribute every unassigned gate to the proposal | Gate attribution postcondition |
| Ignore errored gates | Failure scan invariant |
| Replace a failed gate reason with a waiting message | Reason postcondition |

`challenge.json` retains the exact edits and verdicts. For local reproduction
set `VERUS` to the installed verifier and configure the matching Rust toolchain.
Pass the extracted candidate root to `python3 -B challenge.py PROJECT`. Use
`python3 -B compare.py CODEX_PROJECT GOOGLE_PROJECT` for the two original
submitted project roots. The product test commands are recorded in `SPEC.md`
and `handoff.json`.

## Boundaries of the evidence

The proof starts with decoded, ordered, repository-scoped records. It covers
identifier comparison and membership, first inclusion, exclusion, gate
attribution from the assigned ID and snapshot membership flag, recognition
of failed and errored gates, the priority of reason codes, and the decision's
relationship to the borrowed promotion row. It checks bounds and termination
of the executable loops. It does not establish database completeness,
transaction isolation, SQL ordering, JSON parsing, the event decoder, winner
identity, wire formatting or application-wide non-interference.

Both routes query under one database transaction per request. PostgreSQL uses
repeatable read and read-only mode. No promotion, scoring, trust or gate write
path changed. The SQLite HTTP test commits between two sets of reads, then
enables query-only mode, checks both evidence views, and compares the head
before and after. This is runtime evidence for the exercised paths. It cannot
rule out every effect of database load or contention. Optional gate failures
and older attempts are described as recorded observations. Full evidence
covers linked persisted records only. Malformed promotion lists set
`incomplete_history` and cannot serve as positive witnesses.
