# Audit of the unmodified public server

The saved baseline used the PostgreSQL build of [Aether 545c0ab](https://github.com/hehamalainen/project-aether/tree/545c0ab361c03fb5bc5a5f239eded6123025560b), Python 3.14.3 and PostgreSQL 14.20. The archived bytes have SHA-256 `be991b1cfcdc44db39f8e2f6279a28b6002c7b32783ea35769ac30633df5a902`. The unmodified server binary used for the recording has SHA-256 `591f5bf3fd8bc9623848ac62211f13c2ad5cadcc062366758ca2120988df7e67`. Independent builds can differ.

Commit `2167ff2299de8927ec53b66626e895a517404f06` recorded the plan, workload, collection code and reference reader. All five file hashes inside the recording match that commit byte for byte. The analysis program and this report came later. The raw recording has six ordinary runs and a separate history probe. Counts below use `tiktoken` 0.14.0 with `o200k_base`.

## A prediction failed on the baseline

The original `WINNERS` sanity table in [protocol.py](protocol.py) predicted that a request containing an already superseded proposal and its replacement would promote the replacement. All three scalar runs did so. **All three CRDT runs returned HTTP 409.** The old proposal stayed superseded, the replacement stayed pending, and the repository had no promotion, head or snapshot. The [public handler](https://github.com/hehamalainen/project-aether/blob/545c0ab361c03fb5bc5a5f239eded6123025560b/aether-rs/crates/server/src/crdt_promotion.rs#L527-L565) requires every requested proposal to be pending during locked validation. This can fail in a single sequential client. The returned message alone does not establish a concurrent write.

The first analysis tried to access a missing winning revision and stopped. We kept the original prediction, every request and every observation. Before examining candidate implementations, we added an explicit exception to the analysis for this cell. Each comparison arm must reproduce HTTP 409, both proposal states and the absence of a commit. The answer key for the old proposal records supersession and the key for the new proposal records a conflict. The original reader records only generic exclusion for both, despite the batch-level conflict message. These are limitations of the reader.

The report marks these three rows with `fixture_prediction_matched=false`. Run the audit with `--strict-predictions` to make the original failed expectation exit nonzero. As a sensitivity check, removing only the three affected attempts leaves 13,012 visible tokens and 54 complete answers among 66 questions. All rows remain in the primary totals.

## Observations

| Workflow | Responses or queries | Visible tokens | Locally filtered tokens | Complete answers |
|---|---:|---:|---:|---:|
| Promotion attempts | 54 | 13,832 | 1,568 | 54 of 72 |
| Fresh lookups | 78 | 43,116 | 1,717 | 78 of 78 |
| Separate lookup of revision 1 after 101 commits | 1 | 78,387 | 18 | 0 of 1 |

The 54 proposal submission responses added 2,256 tokens. Submission and promotion together used 16,088 response tokens. The local filter reports only facts recovered by the reference reader. It is an alternative presentation of the same replies. It can drop useful text. The 18-token filtered history result is an unknown answer.

Across the six ordinary runs, 27 commits included 33 proposals. The reader got all 72 attempt-level membership decisions and all 33 included revisions right. It recovered a specific reason in 21 of 39 exclusions. A generic exclusion, including one in a successful batch, did not count as a specific reason. No false success was recorded.

The lookup client used one response on 33 queries and two responses on 45. Twelve successful evaluations of missing or foreign IDs represent appropriate uncertainty. The latest 100 rows alone cannot demonstrate that a proposal never existed. In the separate 101-revision run, both bounded lists omitted the first edit. The reader returned unknown even though the database and snapshot established revision 1. This probe is excluded from the primary totals.

| Per-round response totals | Minimum | Median | Maximum |
|---|---:|---:|---:|
| Scalar attempts | 2,163 | 2,183 | 2,209 |
| CRDT attempts | 2,404 | 2,431 | 2,442 |
| Scalar lookups | 7,353 | 7,410 | 7,455 |
| CRDT lookups | 6,954 | 6,962 | 6,982 |

## Interpretation limits

- A failed gate produced HTTP 400 and a pending proposal on the scalar path. The response did not identify a gate. The CRDT path returned HTTP 200 with a rejection message and a rejected proposal. The gate marker showed two executions per failed request during batch evaluation and fallback. Neither path committed a promotion for that request.
- A retry with nothing pending returned HTTP 200 on the scalar path and HTTP 409 on the CRDT path. Previously included proposals remained at their original revisions.
- All 54 default attempt replies had the full response shape. Of those, 45 carried timing evidence. The nine scalar requests with no pending proposals returned an empty evidence map. A full reply does not guarantee durable evidence for failed attempts.
- The normalized outcome digest was `3772160516699fffd7e52e0be114b1d87b7b895ba6e09d82debf0f7c2d8c94a6`. The audit checks linked database rows, snapshot text, evidence from promotion history and unchanged observed state across reads. These checks cover the sampled workflows. Payload counts measure response text only. The reader is deterministic and has no model or human comprehension data.
