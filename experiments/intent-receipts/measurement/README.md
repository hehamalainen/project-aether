# Replay a PostgreSQL promotion experiment

[PROTOCOL.md](PROTOCOL.md) describes the pre-generation study. The [reference audit](BASELINE.md) covers the observed results and the failed CRDT replacement prediction. Start in this directory. The capture uses Python 3.11+ and standard PostgreSQL executables on a Unix host. The analysis adds one Python dependency. No model credentials or provider calls are required.

## Set up the analysis environment

The one-time setup downloads the tokenizer and encoding. Reuse an existing environment and cache to work offline.

```sh
lab=$(pwd)
work=$(mktemp -d)
python3 -m venv "$work/env"
py="$work/env/bin/python"
"$py" -m pip install tiktoken==0.14.0
export TIKTOKEN_CACHE_DIR="$work/tokenizer"
"$py" -c 'import tiktoken; tiktoken.get_encoding("o200k_base")'
"$py" -B "$lab/test_audit.py"
```

For archived data, run `"$py" -B "$lab/audit.py" reference.json.gz --out "$work/report.json"` with the actual archive path. The audit checks the locally cached vocabulary hash, the collection source hashes, the fixed case matrix, repository state and visible output. An archive hash printed by the tool identifies the exact input. Compare it to the published Git evidence. The checks cannot authenticate an untrusted collector.

## Collect an independent reference

Use an unprivileged user with Rust 1.88+ and `initdb`, `pg_ctl` and `psql` on PATH. The collector creates a private temporary PostgreSQL cluster using only a local Unix socket. It starts the Rust server on an ephemeral loopback port and removes the cluster and snapshots on exit. It ignores any existing DATABASE_URL. Only run trusted local builds. The fixture configures one fixed test gate in its own database.

```sh
git clone https://github.com/hehamalainen/project-aether.git "$work/base"
git -C "$work/base" checkout --detach 545c0ab361c03fb5bc5a5f239eded6123025560b
cargo build --manifest-path "$work/base/aether-rs/Cargo.toml" --locked --release \
  -p server --no-default-features --features db-postgres --target-dir "$work/build"
"$py" -B "$lab/collect.py" --server "$work/build/release/server" --output "$work/reference.json.gz"
"$py" -B "$lab/audit.py" "$work/reference.json.gz" --out "$work/reference-report.json"
```

For a quick diagnostic add `--smoke` to collection. This runs one round per handler and skips the 101-revision probe. The report marks it as incomplete for study purposes. Use a new output path on every run.

## Compare a candidate

Build the candidate checkout with the same flags into a separate target directory. Capture its default behavior with the same command. A solution-specific `candidate.py` adapter can be added after implementation. It must expose the four functions in [reference.py](reference.py). The adapter may change how a receipt is requested and decoded. It should preserve the sequence of proposal IDs and use no SQL information. Record all visible responses, including fallback calls. Use the existing full path for unsupported operations and disclose the fallback.

```sh
server="$work/candidate-build/release/server"
"$py" -B "$lab/collect.py" --server "$server" --output "$work/default.json.gz"
"$py" -B "$lab/collect.py" --server "$server" --client candidate --output "$work/short.json.gz"
"$py" -B "$lab/audit.py" "$work/reference.json.gz" "$work/default.json.gz" \
  "$work/short.json.gz" --out "$work/comparison.json"
```

Compare normalized outcome hashes across arms. They cover attempt HTTP status, proposal states, included and excluded members, snapshot content hashes, scores, evidence keys, stored gate results and status events. The audit checks each actual snapshot against the submitted text and checks the public promotion history against SQL after every primary attempt. It also compares state before and after the observation calls. A failure with no committed promotion can have evidence only in the immediate response or a separate retrieval mechanism. The history check alone cannot establish that the agent retained that evidence.

## Read the results

Each gzip archive contains UTF-8 JSON with metadata, synthetic requests, exact response body strings, statuses, and database observations without credentials or runtime paths. For each profile and round, the report lists per-case scores, sums, and the range of visible reply token counts across runs. The shared batch reply counts once. The submission column counts each proposal once at its next attempt. Add it to the visible attempt column for end-to-end response payloads. Extra evidence tokens are responses beyond the immediately visible output. The reference already returns the full attempt response. The filtered control shows the local cost of serializing only the target IDs and recovered facts. It assumes a purpose-built reader and discards all other detail. A missing or generic explanation can yield a smaller response and a lower completeness score.

The lookup client starts with the latest 100 promotions and uses the latest 100 proposals when membership is absent. The single deep-history probe appears separately. The workload and lookup order affect savings. Neither the payload counts nor the deterministic reader measure actual model billing or comprehension. A different tool wrapper, API or tokenizer can change the results.

To create separate reading packets, use `"$py" -B "$lab/packets.py" "$work/reference.json.gz" "$work/short.json.gz" --out "$work/packets"`. Give readers only the parsed question, proposal ID and output strings from `questions.jsonl`. Keep `key.jsonl` separate until answers are fixed. The format itself may reveal which arm produced a reply.
