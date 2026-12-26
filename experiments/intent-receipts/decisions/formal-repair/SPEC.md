# A promotion receipt for one proposal

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

## Observable answer

For a repository `r` and proposal `p`, use one committed database snapshot per
request. Missing pairs return 404. Answer the historical question from promotion
records. A proposal's current status and the current head can both change.
A failed attempt can even leave a snapshot and gate results without promoting
anything. The receipt always includes the recorded proposal status.

Let `P` contain all of r's promotion rows in increasing order of destination
sequence, creation time and promotion ID. For each row, decode the included and
excluded JSON arrays independently as lists of strings. Membership means exact
string equality. Invalid lists witness nothing. Indicate an incomplete history
if a promotion list failed to decode. A negative answer means there is no
confirmed inclusion in this snapshot.

```text
I = { i | 0 ≤ i < |P| and p occurs in P[i].included }
X = { i | 0 ≤ i < |P| and p occurs in P[i].excluded }
A = { INGESTED, PENDING, EVALUATING }
made_it_in ⇔ I ≠ ∅ ⇔ outcome = promoted ⇔ revision exists ⇔ reason absent
in_progress ⇔ I = ∅ and status ∈ A
not_promoted ⇔ I = ∅ and status ∉ A
```

For nonempty I use the first reached revision, P[min I]. Copy its promotion ID,
destination head ID and sequence together. Mark it current exactly when both
head ID and sequence equal r's current pair. A subsequent exclusion, a later
promotion or a changed status cannot erase an earlier confirmed inclusion.
The revision identifies a recorded promotion, with no claim about whether its
content survived subsequent edits or which CRDT frontier is now preferred.

## Reasons without a confirmed inclusion

| Status | Priority, highest first |
|---|---|
| PROMOTED | Missing promotion record |
| QUARANTINED | Quarantined |
| SUPERSEDED | Resolved conflict with another winner or recorded overlap, then generic supersession |
| REJECTED | Recorded application or gate rejection, then a failed or errored gate, then X nonempty, then generic rejection |
| Member of A | Failed or errored gate, then X nonempty, then awaiting promotion |

Only recognize Aether's specific status event types and reason formats. A
failure in the history is an observation about an attempt. A failed gate may
be optional or older than another attempt. The short answer must avoid
attributing causality beyond the records. Never infer a particular winner from
the absence of conflict data. A gate belongs to p when its proposal ID equals p,
or when its proposal ID is null and its snapshot includes p. A gate explicitly
assigned to another proposal is never p's gate.

## Read and evidence contract

`GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt` returns the short
answer and an `evidence_url`. It includes exactly one of `revision` and `reason`.
The number of fields and size of the explanatory text are bounded independently
of history size, log length and change size. Identifiers remain lossless.
`?include_evidence=true` adds a full evidence object without changing the
decision in that snapshot. `/receipt/evidence` returns the evidence object alone.
A later request can of course observe a newer snapshot.

Keep the stored proposal, including and excluding promotions with original
evidence strings, their head and operation records, attributable gates,
relevant snapshots, proposal events and conflicts accessible from this route.
These are persisted records. File contents and unrecorded transient work are
outside this interface. The GET handlers remain read-only and use the existing
authentication and repository scope. The post-evaluation revision below adds a
separate durable record for failed evaluations that the existing promotion
path discards.

## Post-evaluation revision for discarded failures

A concrete counterexample changed the original reading. A required gate can
fail on a pending proposal, the fallback can fail too, and the orchestrator
can return an error before a promotion, snapshot or gate result is committed.
Two histories then have identical database inputs to a receipt query. One was
never tried and the other failed. No read-only query on those inputs can
distinguish them. Preserve the observed gate records at the producer.

Let a failed evaluation a consist of its repository, workspace snapshot ID,
stage, actual proposal IDs M(a), optional direct attribution D(a) and the
ordered gate results G(a). M(a) is the evaluated group after overlap filtering
for the initial attempt and the single tested proposal for a fallback. It must
never default to all requested IDs. The runner gives each result in one
evaluation the same direct attribution. An attempt can explain p exactly when

```text
relevant(a,p) ⇔ p ∈ M(a) and (D(a) is absent or D(a) = p)
failure(a,p) ⇔ relevant(a,p) and ∃ g ∈ G(a) with status FAIL or ERROR
```

Only evaluations declined by the existing required-gate check or a zero policy
score with an actual failure qualify for new storage. Preserve every result of
such an evaluation, including earlier passes, logs, commands, exit codes and
timestamps as the runner produced them. Keep initial and fallback attempts
separate. Retain the original gate result IDs and snapshot IDs. An evaluation
workspace ID supplies provenance without creating a canonical snapshot.
Successful, optional-only or never-run gates cannot generate a failed attempt
merely because a request was rejected.

Add the existential failure above to the original gate signal. In particular,
a pending proposal without a promotion now has reason `gate_failed` after a
recorded failure. A CRDT rejection can have the same reason with its recorded
terminal status. An explicit application rejection still outranks an older
batch failure. A retry that lands still has the first actual landing as its
revision and retains the failed attempts in its evidence. For any two attempt
histories, holding promotion history, current head and proposal status fixed
must preserve the outcome, inclusion bit and selected revision. Only the
explanation and evidence may change.

For a promotion request, first obtain the ordinary promotion result, including
the pre-existing response or error, and complete its state changes. Then append
the captured observations in their own transaction before returning that
same result. Write only to the new receipt relation. The scorer can read
`aether_gate_results`, so adding discarded evaluations to that table could
affect future choices. No receipt write should enter a promotion transaction,
change status, influence the CAS, alter trust or backlog, run another gate,
or feed future selection. A failed evidence transaction must log the failure
and leave the promotion result unchanged. This design cannot recover old
discarded evidence, guarantee persistence during a database outage or span
a process crash between the decision and the separate commit.

The full view exposes attempt metadata in `failed_attempts` and the unabridged
results in `gate_results`. It also reconciles old head flags. A head in
`heads` has `is_canonical` computed from the same repository ID and sequence
pair as the revision's `is_current_head`. Preserve the original storage bit in
`recorded_is_canonical`. Neither field changes the underlying row. This is the
repository pair in the read transaction, without reconstructing a projected
frontier view.

Verify exact attempt membership, failure recognition, reason priority,
inclusion and first-revision preservation, and head flag projection on the
shared Rust implementation. Test the separate persistence and decision paths
with real gate commands, retries, rejection, mixed outcomes, failed writes,
restart and database reads. Keep the original negative proof controls.

## Resolution of the two first readings

Codex gives inclusion precedence. Google requires both inclusion and PROMOTED.
For P containing p once and status PENDING the two answers disagree. A past
promotion is direct positive evidence, so use Codex's precedence and retain the
status for inspection. For two inclusions at sequences 3 and 9 with increasing
timestamps, Codex chooses 9 and Google chooses 3. Use Google's first landing,
which remains meaningful after a repeated inclusion. The ordinary promotion
list is capped at 100 on both backends, so an ID by itself cannot guarantee
access to older evidence. Use Google's separate evidence projection and
status-aware explanations, with conservative fallbacks where a cause was
never recorded.

## Interface and reproduction

From the repository root, against a running server, a script can request
`cargo run --manifest-path aether-rs/Cargo.toml -p cli -- receipt --repo REPO_ID --proposal-id PROPOSAL_ID --json`.
Add `--evidence` to include persisted records or omit `--json` for terminal text.
The CLI accepts `AETHER_SERVER_URL` and sends `AETHER_API_TOKEN` when configured.
The compact JSON uses fields `repo_id`, `proposal_id`, `proposal_status`,
`made_it_in`, `outcome`, `incomplete_history`, `evidence_url` and one of the
following objects.

- A `revision` has `promotion_id`, `head_id`, `head_sequence` and `is_current_head`.
- A `reason` has `code`, `summary` and, when available, `superseded_by`.

`incomplete_history` flags at least one undecodable included or excluded list
in the repository's promotion records. The answer then concerns valid lists
only. A missing promotion record cannot establish a revision. The evidence
route returns rows linked by valid membership or direct IDs.

From the repository root with Verus and its matching toolchain installed, run

```sh
verus --no-cheating --compile --output-json --crate-type=lib --crate-name candidate --edition=2021 aether-rs/crates/services/src/receipt_verus.rs
cargo test --manifest-path aether-rs/Cargo.toml --offline --locked --workspace
cargo check --manifest-path aether-rs/Cargo.toml --offline --locked -p server --no-default-features --features db-postgres --tests
```

The standalone entry imports the same `receipt_core.rs` functions as the
service. Verification covers exact byte comparison and list membership, the
first witness in the supplied order, exclusion, gate attribution from decoded
facts, failure detection, reason priority, the returned promotion reference,
current-head equality and the outcome equivalences. The verifier also checks
the loops for termination, indexing and arithmetic safety. It receives
already-decoded input. SQL ordering, repository and snapshot scoping, event and
conflict interpretation, UTF-8 conversion, JSON, HTTP, CLI and absence of
database writes remain integration obligations. Reads scale with repository
history because the current schema stores proposal lists as serialized text.
