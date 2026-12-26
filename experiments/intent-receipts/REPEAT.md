# Clean-clone repeat and discrepancies

We made a complete Git bundle at `c361864ac1b87b4431c1b16083cec6367c6c35cc`, cloned it into an empty directory on the same Mac, and ran the saved code again. The script rebuilt all four author drafts, both initial integrations, both repairs and the unmodified server. Aether checked and promoted the two formal versions in separate fresh repositories. For each, the product was built from the files Aether served after restart. We used fresh PostgreSQL databases, request identifiers and timestamps.

This was a repeat by the same operator on the same host. It did not involve an independent lab, human evaluation or new model calls. All submissions were already fixed. Both the repeat's first failed comparison and its later diagnosis are part of the findings.

## Results that held

The [complete clean-clone table](records/bundle-run/RESULTS.md) comes from 17 new captures. The [manifest](records/bundle-run/manifest.json) identifies the original bundle, study commit and nine binaries. Verify against the earlier [first-round](records/measurements/FIRST.md) and [combined](records/measurements/RESULTS.md) reports. Repeated observations of the same feature do not create independent samples of new features.

| Observation | First repaired measurement | New measurement |
|---|---:|---:|
| Reviewed receipts / lists, tokens | 6,032 / 42,895 | 6,120 / 42,786 |
| Reviewed reduction | 85.94% | 85.70% |
| Proof-gated receipts / lists, tokens | 7,627 / 42,819 | 7,593 / 42,833 |
| Proof-gated reduction | 82.19% | 82.27% |
| Known-subject answers, each repair | 66/66 | 66/66 |
| Matching gate evidence, each repair | 6/6 | 6/6 |
| Related promotion evidence, each repair | 42/42 | 42/42 |
| Follow-up answers, each repair | 20/20 | 20/20 |
| Correct earlier diagnostics, each repair | 18/18 | 18/18 |
| Other subject's diagnostics, each repair | 0 | 0 |
| Repaired proof and files recovered | 27 verified, 22/22 files | 27 verified, 22/22 files |

The original integrations again missed all six failed-gate records. Observed promotions, exclusions, scores, proposal states and snapshot content matched across the eight candidate versions and the baseline on the fixed workload. The repeated [promotion](records/bundle-run/formal-repair/summary.json) and [CLI](records/bundle-run/cli.json) use different IDs from the earlier records. The repeated long-history probe returned revision 1 in 124 tokens and the bounded lists missed it in 78,845 tokens. These observations do not test cost on arbitrary repositories.

## Results that varied

### One original draft test suite

The original Google conventional draft first returned an empty body to an HTTP test. A second build produced the same failure. In the clean clone, all 12 selected tests passed on an identical supplied draft, including the five service tests Cargo previously skipped after the earlier failure. The original replication command correctly **exited nonzero** on this discrepancy following collection. The subsequent CLI demonstration was run separately on the same recovered product.

We [repeated](repeat_draft.py) the same selection 20 more times with fresh temporary homes. [Every run](records/replication/draft-variation.json) includes a log digest and the test names. Eleven passed. Seven runs encountered an empty-body decoding error at the proposal submission in `main.rs` line 2030. Three received HTTP 503 at the commit assertion on line 2245. One run had both failures, giving nine failed runs overall. The underlying cause of these intermittent draft errors was not established. The original Google submission remains unchanged.

The final comparator separates the primary behavior from these observed test signatures. It prints `VARIABLE DRAFT` for this submission and reports which tests failed. An unobserved signature, a changed decision, mismatched source, an unexpected verification outcome or any change to the checks on the two repairs still fails comparison. The strict mode retains the first observed draft signature and exits nonzero when it changes. This distinction was added after the surprise. No absence of a flaky failure counts as evidence for formal verification.

### PostgreSQL connection exhaustion in the original workspace tests

In a separate full workspace run the original server accepted 99 of 100 simultaneous submissions. Its test panicked before shutting down a child process. Eight subsequent tests failed during startup. The orphaned test server was stopped. The fresh PostgreSQL cluster accepted 100 connections in total and Aether's default pool could request 100 while the testing client also held a connection.

Four paired [diagnostic repeats](records/replication/database-pool.json) used the same original Rust concurrency test and server on fresh clusters. Two default runs lost a submission and logged 14 PostgreSQL connection-limit errors each. All four 32-connection runs reached 100 submissions and 20 promotions, with no connection-limit errors. Some runs logged a client disconnection during teardown. The diagnostic did not establish the cause of every original timeout.

The [supplemental suite runner](suites.py) now reserves database capacity and isolates children in their own process group. With that change the unchanged test names matched for all three versions. The SQLite and PostgreSQL pass counts were 60 and 70 on the baseline, 70 and 71 after review, and 72 and 75 after proof. The data collection code and product defaults are unaffected. See [the commands](REPRODUCE.md) for reproducing both configurations.
