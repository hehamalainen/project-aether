# Can a formally verified change still miss the request?

**Yes. Aether promoted a verified implementation that could tell an agent its change was still pending, but had lost the reason why.** A parallel implementation that went through code review and testing had the same problem.

A human chose and approved [one request](protocol/intent.txt).

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

Four fresh sessions started from the same public Aether revision. One Codex and one Google Antigravity session worked on each development path. The authors chose the interface, integration and, on the proof path, the mathematics. There was no prewritten receipt implementation or product specification in their workspaces. The study also had an agent coordinator, separate reviewer and resolver roles, a prepared evaluation workload, and an experimental Aether promotion controller. The human did not review the code.

**[We tried the same request with Rattle and AnTT](rattle/README.md).** The working port matched Rust on 111,569 generated inputs. When we deliberately weakened the code and its mathematical definition together, Rattle proved the changed behavior. A separate comparison stopped the promotion. [Replay both outcomes](rattle/REPRODUCE.md).

**[Compare Rust and Rattle on the same faulty rule](rust-vs-rattle/README.md)**. The five Rust controls show why weakening both helper contracts still failed one outer requirement. The replay compares the new Rust results with the earlier Rattle build.

## Try it from Git

Use a **full clone** which includes the study commits and their parent. Run from the repository root with Git and Python 3.11 or later.

~~~sh
D=experiments/intent-receipts
python3 -B "$D/verify.py"
work=$(mktemp -d)
python3 -B "$D/viewer.py" --out "$work/receipts.html"
~~~

The first command reconstructs all eight submitted or integrated versions, checks the recorded proof and promotion evidence, and recomputes observed decisions and answers. It uses no network, model account, compiler or database. Open the HTML file locally, select **Why did the gate block it?** and switch between the two stages to read the actual responses.

[Run Verus, rebuild Aether, repeat the PostgreSQL experiment or launch new authors](REPRODUCE.md). The executable feature and the separate server that enforces proof submission are patches against `545c0ab361c03fb5bc5a5f239eded6123025560b`. The study leaves the repository's default server unchanged.

## What changed in the development process?

| Step | AI-assisted review and testing | Proof-gated Aether |
|---|---|---|
| Human input | Same English request | Same English request |
| Authors | Codex and Google each planned and built a Rust implementation with tests | Codex and Google each proposed a contract, Rust implementation, tests and proof |
| Integration | A separate agent [reviewed](decisions/reviewed/REVIEW.md) the two proposals and [reworked the code](decisions/reviewed/REWORK.md) | A separate agent [found two disagreements](decisions/resolved/disagreements.json), chose an interpretation and proved the integrated decision code |
| Acceptance | The reviewed implementation was built and run as a comparison | An opt-in Rust server required the sealed source, specification, Verus results and Cargo checks before advancing a disposable Aether repository |
| After a counterexample | An agent [repaired capture and retrieval](decisions/review-repair/REPAIR.md) | An agent [revised the specification and code](decisions/formal-repair/REPAIR.md). Aether verified and promoted the new package in a fresh repository |
| External check | Same PostgreSQL workload and independent comparison with the original server | Same workload, using the product built from files retrieved after restarting Aether |

The acceptance rule changed. A version control operation could reject a proof failure before the code reached the head. The [recorded trial](records/promotions/formal-repair/summary.json) rejected a deliberately false assertion. A process that returned success without supplying the required verifier receipt also failed to advance the head. A valid 22-file submission advanced its repository from revision 1 to 2. All 22 files matched after restart.

This was a prototype with an operator-triggered submission. A trusted local process chose the candidate, commands and policy after generation. No human pull request or code review was used for that promotion. Both development paths used tests, and both used additional agents. The review comparison models one workflow. It does not measure a human team's pull request process.

## The most useful failure

In the first round, both integrations answered 66 of 66 questions about inclusion, historical revision or proposal status correctly. **Both lost the underlying evidence in all six required-gate failures.** Three scalar requests left the proposal pending. Three CRDT requests left it rejected. One of the original Google drafts actually kept the evidence. That behavior was lost during integration. The [first-round report](records/FIRST-ROUND.md) preserves this failure and every initial submission.

A gate can run and fail before a promotion record exists. An untried pending change and a blocked pending change can then look identical to a reader. Proving a reader correct over those records cannot recover the missing event.

Both repairs recorded failed attempts separately from the rows used to score promotions. In the [follow-up](measurement/RETRY.md), both answered **20/20** queries, retained the matching gate name, failure, exit status and diagnostic in **18/18** eligible queries, and returned **zero** diagnostics from the other subject. We also retained a [rejected version of the test](measurement/ACTIVATION.md) where an out-of-band configuration update failed to activate the gate.

## How much text did the agent receive?

Each row pairs a short receipt with the existing list endpoints **on the same repository state and subject**. Only the 66 known-subject queries with a correct answer on both paths are included. Tokens are literal response bodies counted with `o200k_base`.

| Integrated version | List tokens | Receipt tokens | Reduction | Locally filtered list tokens | Gate records | Promotion state matched |
|---|---:|---:|---:|---:|---:|---|
| Reviewed, first | 42,842 | 6,004 | 85.99% | 1,502 | 0/6 | Yes |
| Verified, first | 42,927 | 7,583 | 82.34% | 1,513 | 0/6 | Yes |
| Reviewed, repaired | 42,895 | 6,032 | 85.94% | 1,506 | 6/6 | Yes |
| Verified, repaired | 42,819 | 7,627 | 82.19% | 1,520 | 6/6 | Yes |

The reviewed receipts were shorter. A local filter that forwarded just the recovered facts was cheaper still. All four designs added a follow-up read. They left the original promotion response intact. Fetching detailed evidence on all 42 related promotion lookups added **45,771 tokens** to the repaired verified path. Requesting this evidence selectively matters.

A separate long-history check asked about the first change after 101 revisions. The bounded lists used 78,548 tokens and missed it. The repaired verified receipt identified revision 1 in 122 tokens. That comparison and 12 missing or foreign IDs are outside the 66-query totals.

A [clean-clone repeat](REPEAT.md) rebuilt the same eight versions from Git. The reviewed repair reduced response tokens by 85.70% and the verified repair by 82.27%. The promotion outcomes and gate findings held. One original draft test changed result and the first strict comparison exited nonzero. Eleven of 20 additional runs of that draft passed.

[All eight versions](records/measurements/RESULTS.md) · [Second capture of the first six, plus the first two repairs](records/replication/RESULTS.md) · [Clean-clone measurements](records/bundle-run/RESULTS.md) · [Real CLI output](records/replication/cli.json)

## What is actually proved?

The [repaired specification](decisions/formal-repair/SPEC.md) and [proof entry](decisions/formal-repair/handoff.json) cover the executable Rust decision logic over decoded records. Verus reported 27 verified items and zero errors. With the proposal ID, status, ordered promotion rows and head fixed, changing the failed-attempt evidence can change the explanation while preserving inclusion, outcome and the complete revision. The theorem applies to the reported selection.

An extra diagnostic changed the same first integration in eight ways. Its 68 default Rust tests caught seven. Verus caught all eight. Dropping the sequence comparison from the current-head check escaped the tests. The faults were hand-picked to challenge the proof. [See the exact mutations](records/mutations.json).

The PostgreSQL comparison found the same promotion outcomes, scores and snapshot contents on the exercised workload. That is empirical evidence. SQL, concurrency, completeness of recorded inputs, storage durability, the English interpretation and the whole server remain outside the theorem. A crash or failed archive transaction can lose a diagnostic. Records already discarded cannot be reconstructed.

**This is one chosen feature.** It establishes feasibility and exposes a failure mode. It gives no general estimate of cost, productivity or whether teams can dispense with review. [Study design](protocol/DESIGN.md) · [Methods and limitations](METHODS.md) · [Provenance](PROVENANCE.md) · [Reproduction guide](REPRODUCE.md)
