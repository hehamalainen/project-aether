# The rejected retry fixture

The [follow-up design](RETRY.md) preceded the repair measurements. Its [first driver](retry_probe.py) wrote a new gate configuration in SQL after submitting proposals. The unmodified PostgreSQL scalar path caches the repository during submission and can reuse that configuration during promotion. The relevant code is in `aether-rs/crates/server/src/db_postgres.rs` at revision `545c0ab`, in the accesses to `REPO_CACHE`.

In all [five recorded runs](../records/measurements/retry-warm), including the original server, neither scalar denial wrote the execution marker. Both changes landed at revisions 1 and 2. The CRDT attempts did run the gates. The original scorer raised `denial did not execute` and the replication driver exited with a failure. The first CLI demonstration changed the SQL configuration in the other direction and a scalar retry remained blocked. Direct out-of-band SQL writes do not establish that a running process used them. There is no claim here that a supported administrative interface has the same behavior.

## Correction before the next run

The [second driver](retry_cold.py) stops Aether, uses the same SQL setup, then starts a new process for each step. The PostgreSQL database and home directory stay in place. It keeps both subjects, submission order, gate names, exact commands, retry ordering, twenty queries and the original analysis function. Each new trace identifies the frozen protocol in `collector` and this additional driver in `activation`. The two cohorts must have the same baseline decisions within their respective experiments. There is no requirement that activating a previously inactive gate would leave outcomes unchanged.

The independent [CLI demonstration](../cli_demo.py) leaves the same server running. A fixed required gate installed before submission checks a file. Creating that file after the denial lets the same proposal try again. This tests live recovery with no SQL policy edits during the retry.

The original observations, scorer and rejected captures remain available. Neither retry probe contributes to token counts. The first 66-query study sets up gates before submitting proposals and independently checks the execution marker.
