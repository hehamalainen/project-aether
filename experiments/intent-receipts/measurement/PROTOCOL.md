# Promotion receipt experiment

Frozen before opening a candidate. The reference is the public Aether Git commit `545c0ab361c03fb5bc5a5f239eded6123025560b`. The external question is whether an agent can learn what happened to its change using fewer tokens while retaining evidence and the same promotion decisions.

## Design

Build unmodified and candidate Rust servers with the locked PostgreSQL profile. Compare the reference default, candidate default and candidate opt-in behavior on identical fresh fixtures. Use ordinary HTTP on loopback with an ephemeral private PostgreSQL cluster and disposable HOME. Configure each repository before its first submission via SQL. Use both scalar and CRDT promotion handlers with three rounds of new IDs. No retries of writes to recover evidence. Save raw UTF-8 reply bodies and HTTP statuses, including failed attempts. Log deviations and unsupported cases. Limit post-generation adaptations to the candidate observation interface, invocation and decoding. Keep the inputs, oracle, scoring and aggregation fixed.

In each round for each handler, use full-file edits with synthetic content.

1. Promote one edit, then advance the head with another. Look up the first again. Retry the first with nothing pending.
2. Promote two disjoint edits together. Ask about each member of the batch.
3. Replace one pending change by submitting another from the same agent. Check pending and superseded states. Request promotion of both and ask about each separately.
4. Request competing edits to one file by different agents with different confidence scores. Inspect both results.
5. Attempt an unknown proposal and one from a different repository. Check repository-local responses and the other repository.
6. In a separate repository force a required gate to fail with a fixed local file test. Record gate execution independently and inspect state even if the request creates no promotion.
7. Separately test a scalar repository after 101 successful revisions. Ask about its first revision beyond the baseline history window. Run this stress case once and exclude it from the primary totals.

## Observations

Distinguish a question about one promotion attempt from a later lookup with only a repository and proposal ID. Compare like-for-like workflows. Diagnostic SQL and fixture setup never enter agent observations. For the reference, use the immediate promotion reply for attempts. For fresh lookups, use ordinary proposal and promotion lists as needed. Include a local filtering control to separate the value of concise presentation from server-side work. Record a missed answer when a query cannot be answered. Do not assign a savings claim to a missing response.

Check individual inclusion, the committed revision for included changes and a supported reason for non-inclusion. Score explicit uncertainty separately from incorrect claims and missing detail. A generic exclusion shows membership but does not explain why. Generic request errors are weaker than a known gate cause. A retry that finds nothing pending cannot erase a previous inclusion. A current head does not establish a historical revision. Check the facts against PostgreSQL proposal state, exact promotion membership, linked heads and actual snapshot contents. Compare HTTP outcomes, stored decisions and content across runs after mapping generated identifiers to logical edits. Inspect full evidence through the public interface and compare with database records. Record which failures have no durable evidence. Check that reads leave the observed state unchanged.

A deterministic reader measures information present in each response. This does not measure human or language-model comprehension. For any separately authorized blinded reader trial, shuffle inputs, give only the target ID, question and exact visible reply, and record answers before revealing the oracle.

## Accounting and interpretation

Use local `tiktoken` with `o200k_base`, counting each literal response body independently and retaining byte lengths. Include necessary follow-up responses. Count a shared response once per workflow, even when scoring multiple proposals. Report per-case counts, totals and ranges across rounds by workflow. Separate primary attempt responses, submission plus attempt, fresh lookup, optional evidence inspection and the deep-history probe. Distinguish application payload counts from billed usage, request text, network framing and model-specific prompt overhead. Preserve raw transcripts so counts can be recomputed without running a server. Generated identifiers, timestamps and timings vary across runs.

These comparisons can test a feature and its evaluation process. Attribution to a development method requires a separate matched development comparison. The Git record should distinguish human input, model-authored changes, independent tests frozen before generation, any repairs, and the final measured outcomes. Replaying a captured implementation cannot establish that a fresh generation will produce identical code.
