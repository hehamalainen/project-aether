# Can an agent tell what happened to its change?

This plan predates inspection of either implementation. The input is the request in `intent.txt`. A receipt is useful if an agent can act on its answer and still inspect the evidence later.

## Paired runs

Use disposable private PostgreSQL clusters and loopback Rust servers. Record the build and feature flags. Run the same scripted changes on the original server and each candidate, both with default behavior and with short receipts requested. Use fresh repositories for writes. For a read-only receipt, compare views of the same committed data. Never replay a promotion to fetch its evidence.

Run three independent rounds with new IDs. Submit a single change, advance the head with another change, then ask about the first. Submit two disjoint edits together. Include a superseded proposal alongside a valid replacement and ask separately about each. Also test a failed required gate, a repeat with nothing pending, an unknown ID and a real ID from a different repository. Probe older history beyond the baseline's 100-row list separately. Keep unsupported cases and errors visible. Separate read-after-the-fact questions from answers about one attempt.

## What the agent sees

Give a reader only the target proposal ID, the question and the unedited output normally shown to the agent. Ask “Did my change get in? Which revision, or what prevented it? Is there enough evidence to say?” Hide server identity, scenario names, SQL and expected answers. Shuffle cases and save answers before joining them to database observations. A deterministic reader can test recoverable facts offline. Report actual model comprehension only if separately authorized blinded sessions run.

Check individual inclusion, exact committed revision, supported reason and explicit uncertainty separately. Flag false success, stale head confusion, invented reasons, and inability to answer. A successful batch need not include the target. A failed retry does not undo an earlier commit. Check against repository-scoped proposal state, promotion membership, recorded heads and snapshot contents. For attempts with no durable row, use the known input, gate outcome and before/after state. Compare default and compact behavior across builds after mapping generated IDs to logical edits. Inspect evidence through the advertised path, including after a later promotion, and verify that reads leave state unchanged.

## Cost and reporting

Save raw response bytes, statuses and exact agent-visible text. Count each UTF-8 output using the local `tiktoken` `o200k_base` encoding, without reformatting JSON. Measure the shortest existing full workflow for the same question. Show a separate local-filter comparison where practical. Include all follow-up calls needed to obtain a usable answer. Also show the full workflow from submission and the cost of opening evidence. Keep diagnostic SQL and experiment setup out of agent costs. Distinguish local text counts from any separately recorded provider usage.

Publish paired counts by case, totals for one fixed workload, ranges over repeats, sample receipts, missing answers and regressions. Count each shared batch response once in workflow totals. Report evidence checks and changed promotion outcomes alongside savings. Retain the raw observations for replay.
