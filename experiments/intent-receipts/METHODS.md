# Evidence and limits

## How this run was organized

A human selected one feature proposed by the coordinator. This is a convenience sample of one new capability. An exploratory private implementation preceded the recorded study against a public Git revision. Those pilots used different source trees. Everything quantified here comes from the public revision.

The [assignment](protocol/DESIGN.md), [baseline input manifest](protocol/inputs.json), [reference client](measurement/reference.py), [workload](protocol/workload.md) and [launcher](protocol/generate.py) were recorded locally before four new overlapping author sessions. The frozen inputs were 46 files from the same Git commit. Each author had its own copy. The coordinator supplied the English request, method and operational guidance. It did not supply the receipt contract, feature implementation, route, integration glue or examples of a solution. The coordinator had seen the exploratory work. The separate evaluation and promotion systems are experiment infrastructure.

| Author | Plan and implementation | Elapsed seconds | Selected Rust tests | Initial proof |
|---|---|---:|---|---|
| Codex, review path | [Plan](authors/codex-conventional/first-plan.md) · [Patch](authors/codex-conventional/source.patch) | 368 | 2 passed | Outside assignment |
| Google, review path | [Plan](authors/google-conventional/first-plan.md) · [Patch](authors/google-conventional/source.patch) | 764 | 6 passed, 1 failed | Outside assignment |
| Codex, proof path | [Plan](authors/codex-verified/first-plan.md) · [Patch](authors/codex-verified/source.patch) | 336 | 3 passed | 2 items in a separate model |
| Google, proof path | [Plan](authors/google-verified/first-plan.md) · [Patch](authors/google-verified/source.patch) | 880 | 9 passed | Parser error, unsuccessful exit |

The [build records](records/builds) retain the earlier socket-restricted runs and the common rerun with loopback access. The plan monitor sampled files. It observed each plan with the original Rust tree. It cannot prove the order of every internal action. The Codex formal plan changed later, so the launcher's preservation condition failed. Both versions appear in Git.

The four CLI status files include their own clocks and provider usage. The Google editor could read and edit files. Codex also had shell access. Provider counters differ in cache and reasoning accounting, and later review, integration, troubleshooting and verification work is outside these four counters. The sessions overlapped. Neither summing their wall times nor comparing their token counters estimates end-to-end development cost.

## Decision procedure

The ordinary reviewer and formal resolver each got the corresponding first submissions without the measurement fixtures. The agent resolver challenged the formal drafts on synthetic histories. On two inclusions at revisions 3 and 9 they would report different landings. The resolver chose the earliest recorded inclusion. [The other disagreement](decisions/resolved/disagreements.json) concerned an inclusion with a still-pending status. These inputs challenge the interpretation. They need not be reachable production states.

The coordinator operated an [opt-in Aether profile](promotion/README.md). A trusted handoff fixed the submission, verification entry, required functions, dependency context, tool identity, and allowed commands after generation. The proof path exercised a real PostgreSQL promotion for each integration in a **separate** repository, with the baseline at revision 1. Each real submission received an accept or reject decision without human review. See the [original](records/promotions/resolved/summary.json), [repeat](records/replication/resolved/summary.json) and [repair](records/promotions/formal-repair/summary.json). The reviewed path is an independently built comparator without a proof-gated submission. Git distributes the experiment and its evidence. Aether was the system under test.

The [proof controller](promotion/proof-bundle.patch) and the [product](decisions/formal-repair/source.patch) are separate patches. The controller checks the precise product package and reuses neither a previous proof for changed bytes nor an arbitrary client-provided success flag. A false assertion exercises the verifier. A separate invalid-verifier control returns process success without a valid receipt. Some rejected operations are represented by HTTP 200 with a negative application decision. The replay checks application outcomes, the head and storage. This exercise assumes trusted local code, toolchain and operating environment. It gives no claim of a universally correct or adversary-resistant control plane.

## What was measured

- **Primary unit.** A proposal lookup on a synthetic repository state reached through the actual Rust server. Each of three rounds exercised the scalar and CRDT promotion handlers. Each handler contributed 11 known-subject and two absent or foreign-subject queries per round. Each workload used 54 promotion attempts across these six runs, with 27 promotions and 33 included proposals. Multiple observations share a repository and are correlated.
- **Truth source.** [The observer](measurement/local.py) checked proposal states, head sequences, links, exact membership and the files reached through the snapshot. [The independent reader](measurement/facts.py) compared normalized outcomes with the baseline after replacing generated identifiers with logical labels. Each trial ran a default client and an opt-in receipt client. The latter also recorded the paired legacy list responses against that same subject and state. Reads were checked for changes to observed state.
- **Outcome definition.** A correct known-subject answer names the original inclusion and revision, or recovers the current recorded status. A correct status alone cannot explain a gate failure. Separate measures count the reason and the underlying failing record. The original prediction about a CRDT replacement failed in all three CRDT rounds. We retained the observed 409s and [documented the failed prediction](measurement/BASELINE.md).
- **Cost.** Each HTTP body is encoded separately. For the matched known-subject queries, reduction is `100 × (1 − sum(receipt tokens) / sum(list tokens))`. The repaired proof path ranged from 81.23% to 82.94% across its six groups of 11. The adjacent local-filter control sends only the recovered facts and loses detail. Neither estimate includes model training, generated code, requests, network overhead, verifier CPU, server memory or development labor.
- **Full evidence.** The 42 related promotion lookups include exclusions. All 66 known-subject evidence requests on the repaired proof path returned HTTP 200. Captures contain complete synthetic response bodies except for [documented storage-prefix substitutions](measurement/portable.py) in some optional evidence. The substitutions preserve the token counts. The reviewed repair exposed a historical head flagged canonical by the stored row on seven reads. The proof repair computes current status from both the ID and sequence, preserving that stored flag separately.
- **Post hoc repair.** Both teams received the missed gate case. Their changes are responses to this finding. The [repair note](decisions/formal-repair/REPAIR.md) describes the motivating pending case. Actual primary traces contained three pending scalar cases and three rejected CRDT cases. Separate rows retain failures after decisions, keeping them out of the scorer's input tables. Both repairs carried new migrations.
- **Additional check.** The [retry design](measurement/RETRY.md) was kept apart from the repair agents. It was added after the initial finding. Each new database held two repositories. Each had two denied changes, two retries in reverse order and one later submission attempted, with both subjects read after each step. The first driver failed its own denial requirement on every binary. The [revised process setup](measurement/ACTIVATION.md) reused the exact original scorer. On the scalar path retries could land. On the CRDT path the rejected changes stayed rejected. Both repairs showed the right earlier output in all 18 eligible observations. The [CLI trial](records/replication/cli.json) separately used one running process with a fixed gate and a changing input.

## What was repeated

The original four submissions and both first integrations ran again from a clean Git clone. All six recompiled server hashes matched their first counterparts on this Mac. The two repaired versions entered the data set during that run. Their rows are shared between the combined and repeat tables and count **once**. The first six versions have distinct archived responses for both runs. The first integrated proof path yielded 82.34% and 82.11% reductions, and the reviewed path yielded 85.99% and 86.08%. Normalized answers, promotion state, and the absence of six earlier gate records matched.

The [full workspace results](records/replication/suites.json) are supplemental. They are separate from the selected tests and Verus invocation used during admission.

| Public source | SQLite passed | PostgreSQL passed |
|---|---:|---:|
| Original | 60 | 70 |
| Reviewed repair | 70 | 71 |
| Verified repair | 72 | 75 |

The public checkout's Python suite reported 338 passed and 7 skipped. All five PostgreSQL-specific Python checks passed separately. Clippy completed for the formal repair with warnings. See [the reproduction guide](REPRODUCE.md) for running the actual suites.

The subsequent [clean-clone repeat](REPEAT.md) adds a separate complete capture of both repairs and all earlier versions. It also exposed variability in one original Google submission and a connection-limit issue in the unmodified Rust stress tests. All seven public release-hygiene checks passed in the full clone.

## What would strengthen the conclusion?

Repeat with a prospectively selected set of unrelated features, independent authors and reviewers, balanced tool access, blinded outcome evaluation, and a complete budget for integration and rework. Lock each externally meaningful failure scenario before generation, retain every failed run, and measure how often a promoted package fulfills the original request on cases no author saw. These would be new experiments. This case study alone cannot answer whether proof gates should replace human code review.
