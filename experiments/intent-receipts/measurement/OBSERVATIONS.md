# Compare the generated HTTP clients

This observation layer was written after the first four author sessions. It uses the frozen [workload](PROTOCOL.md), collector and reference client. The initial solutions all add a **fresh proposal lookup**. They leave the existing promotion request as the way to ask about a single attempt. The two questions can have different answers, especially after a retry.

## Run

Start in this directory. Use the Python environment, tokenizer cache, trusted server builds and private PostgreSQL prerequisites in [README.md](README.md). Provide a separate executable built from each source tree with the same Cargo flags. The example uses a directory of binaries named by arm. The names identify the recorded runs.

```sh
"$py" -B -m unittest discover -s "$lab" -v
"$py" -B "$lab/batch.py" --out "$work/initial" \
  codex-conventional="$bin/codex-conventional" \
  google-conventional="$bin/google-conventional" \
  codex-verified="$bin/codex-verified" \
  google-verified="$bin/google-verified"
"$py" -B "$lab/compare.py" --baseline "$work/reference.json.gz" \
  --out "$work/initial-report.json" "$work/initial"
```

For later revisions, collect a new directory with new labels. Pass either or both directories to `compare.py`. Each batch index records failures alongside the successful capture hashes. Each server runs once with the default list client and once with the new lookup client on separate fresh clusters. Omit a failed build from the numeric comparison. The script exits nonzero for missing captures, failed audits and differences in normalized state.

## What is compared

The lookup client requests `GET /v1/repos/{repo_id}/proposals/{proposal_id}/receipt`. It reads only the body, request subject and HTTP status. It never uses SQL or the supplementary responses to fill in missing facts. The promotion client and its reader are the original ones. Report their separate attempt results without attributing changes in timing text or generated IDs to a receipt.

Each lookup also records the original list client against **the same repository state and proposal ID**. These control responses appear under `observations.lists` outside the short body. The control queries recent promotions first and then proposals if necessary. Its locally filtered cost is the token count of a compact JSON array containing only the target ID and non-null facts actually recovered by the reference reader. This control assumes local processing before the output enters an agent context. It incurs the ordinary HTTP transfer and loses other detail. A negative percentage versus the local filter means the receipt uses more tokens.

The report separates all queries, known subjects, missing or foreign IDs and the deep-history probe. A bodyless 404 contributes zero payload tokens. It cannot earn a savings claim. The matched percentage uses only known subjects with a complete answer on both paths and consistent revision metadata. A missing or incorrect answer stays in the case report. The aggregate comparison also requires the same normalized state for the baseline, default and receipt runs. The 101-revision probe is separate because the bounded control cannot answer it.

The deterministic reader checks membership, original revision or proposal lifecycle status. Further fields record wrong subjects, potential false success, stale head claims, gate explanations and unsupported requests. A correct status alone cannot establish that the agent learned a specific gate failure. The supplementary gate checks distinguish an explicit explanation from a retained failing gate record.

## Evidence and limits

The collector probes the fixed evidence route for every lookup. For the `made_it_in` schema it also requests the expanded representation. No response-supplied link is followed automatically. All these replies are kept separate from the short body. A returned database row must match its promotion, revision, exact included and excluded IDs and stored evidence. A dedicated bundle must also identify the proposal, repository and lifecycle status. Evidence in an inline promotion row is already charged to the short response. For an advertised URL the report counts the matching full response separately. For a promotion-ID reference the extra cost is the existing promotions list, which can miss old rows.

A 404 on an unsupported dedicated route is distinct from losing promotion evidence. The report separately records availability inline, via the advertised path, and in the legacy list. Unlinked evidence remains unlinked even when the diagnostic list can locate it. A proposal with no durable promotion can have a valid proposal-only bundle. This is insufficient to reconstruct a transient failed attempt. The bundle check covers the records observable in the frozen experiment and makes no completeness claim about other tables.

Token costs count UTF-8 response body text with the frozen encoding. HTTP framing, request strings, timing, agent generation and billing are outside the measure. The original capture archives preserve the synthetic fixture values.

## Replay the portable copies

For a compact table, run `python3 -B brief.py BASELINE.json.gz BATCH_DIR` with the actual archive and batch paths. Append additional batch directories to compare revisions. The command performs the full audit in a temporary directory, prints the table to standard output and sends progress to standard error. Use `compare.py` above to retain the per-answer report.

The portable archives omit the machine's temporary storage root from optional evidence. [portable.py](portable.py) creates separate copies and changes only the prefix of generated `storage_path` fields in the direct and expanded evidence responses to `fixture://lab/`. The original requests, short replies, control replies and database observations remain unchanged. The batch index lists both SHA-256 values and the substitution count for each affected archive. The conversion checks the token count of every affected response and stops if a substitution changes it. All published counts reproduce from these portable copies.
