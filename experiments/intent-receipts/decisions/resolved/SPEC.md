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
These are persisted records, not an archive of transient execution or a file
download. No write path, promotion policy, trust update, gate, schema or
background task is needed. Use existing authentication and repository scoping
on both backends. Verify the pure computation on shared executable Rust,
and test the database, HTTP, serialization and non-mutation boundaries separately.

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
