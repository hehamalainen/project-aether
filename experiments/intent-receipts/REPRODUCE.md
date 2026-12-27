# Reproducing the promotion receipt experiment

For the separate [Rattle and AnTT follow-up](rattle/REPRODUCE.md), use the same full checkout.

The experiment has three different replication targets. The recorded evidence should replay exactly. Rebuilding and executing the same source should reproduce the behavior, with new IDs, times and token counts. Fresh model sessions produce new observations and may reach different solutions.

The [Rust and Rattle comparison](rust-vs-rattle/README.md) uses the same full clone. Run `python3 -B -S experiments/intent-receipts/rust-vs-rattle/compare.py` from its root for the five Rust variants and matched Rattle results.

## 1. Check the saved Git evidence

Use an unprivileged user. Choose a local, nonsynced working directory. Start with the public repository. An existing complete Git bundle also works in place of the URL.

~~~sh
git clone https://github.com/hehamalainen/project-aether.git aether-receipts
cd aether-receipts
git fsck --full --strict
~~~

For an existing full clone, check out the study branch and start at its repository root. Downloaded source ZIPs and shallow clones lack required Git objects. Keep the following variables in one shell.

~~~sh
D=experiments/intent-receipts
work=$(mktemp -d)
git rev-parse HEAD
git cat-file -t 545c0ab361c03fb5bc5a5f239eded6123025560b
python3 -B "$D/verify.py"
python3 -B "$D/test_replay.py"
python3 -I -B "$D/promotion/test_http.py"
python3 -B "$D/viewer.py" --out "$work/receipts.html"
~~~

Git and Python 3.11+ suffice for those steps. The expected last line of the main audit is `Recorded experiment reproduced. The preserved failures are expected findings.` It checks the original Git mapping, 46 inputs, four prompts and observed plans, eight patches, promotion records, restored files, normalized database observations, first failure and repair. The tests exercise 16 changes to archived evidence and two HTTP checks. The local HTML reader has no external assets.

To inspect the actual Rust, proof and canonical files in separate directories, run the following.

~~~sh
python3 -B "$D/rebuild.py" --source-only --out "$work/source" \
  --arm baseline --arm review-repair --arm formal-repair
python3 -B "$D/transcript.py" "$D/records/promotions/formal-repair" \
  --out "$work/recorded"
cmp "$work/source/formal-repair/src/aether-rs/crates/services/src/receipt_core.rs" \
    "$work/recorded/canonical/aether-rs/crates/services/src/receipt_core.rs"
~~~

The [archive audit](promotion/evidence.py) validates consistency. A recorded successful verifier response is evidence about a past invocation. For independent proof checking, execute Verus below.

## 2. Run the independent tools

The measured host used macOS on Apple silicon, Python 3.14.3, Git 2.50.1, Rust 1.94.1, PostgreSQL 14.20 and Verus `0.2026.04.12.f1166c4` with Rust 1.94.0. Use a disposable Unix development environment with normal build tools, rustup, Cargo, Git and local PostgreSQL executables. The gate recognizes macOS and Linux library layouts. Other platforms have not been tested for these results. The submitted patches, Cargo builds, shell gates and tests execute code. Inspect them and isolate your credentials and network as appropriate.

### Count the literal responses

The initial setup downloads the package and vocabulary. The analysis checks the cached vocabulary digest before use. The exact replay compares the recorded tokenizer version too.

~~~sh
python3 -m venv "$work/venv"
py="$work/venv/bin/python"
"$py" -m pip install tiktoken==0.14.0
export TIKTOKEN_CACHE_DIR="$work/tokenizer"
"$py" -c 'import tiktoken; tiktoken.get_encoding("o200k_base")'
"$py" -B "$D/verify.py" --tokens
"$py" -B -m unittest discover -s "$D/measurement"
~~~

The tokenizer is optional for PostgreSQL, Verus and ordinary evidence replay. In the following commands you can set `py=python3` and omit `--tokens` to skip it.

### Prove the saved Rust and replay the deliberate faults

Unpack the matching [Verus release](https://github.com/verus-lang/verus/releases) with its solver, standard library and macros together. Set `VERUS` to its executable. Rustup must have the toolchain named by that release. If Verus uses a separate rustup installation, set `AETHER_VERUS_RUSTUP_HOME` to that directory. The regular Cargo build still uses the default Rust environment. Cache the locked dependencies first. Use the baseline and product trees from step 1.

~~~sh
export VERUS=/absolute/path/to/verus
rustup toolchain install 1.94.0
cargo fetch --locked --manifest-path "$work/source/baseline/src/aether-rs/Cargo.toml"
cargo fetch --locked --manifest-path "$work/source/formal-repair/src/aether-rs/Cargo.toml"
"$py" -B "$D/verify.py" --verus "$VERUS" --rust-tests --tokens
~~~

The Verus run compares the first drafts, compiles the integrated executable decision code with `--no-cheating` and reruns the original and revised proof challenges. The Rust flag runs the eight paired mutations against the original default workspace tests and five further mutations in capture and archiving. Cargo runs offline here. Expected rejections are verified as rejections. An unrelated compile failure does not count as a caught fault.

### Rebuild and exercise Aether on PostgreSQL

Ensure `initdb`, `pg_ctl` and `psql` are on PATH and that the user can create local Unix and loopback sockets. No running database, database credentials or external repository service are needed. The runner creates private clusters and temporary homes. It checks out locked sources in a new directory outside the clone. The complete run used about 10 GiB of working files on this host. Allow additional space for compiler caches.

~~~sh
"$py" -B "$D/replicate.py" --out "$work/trial" --verus "$VERUS" \
  --include-drafts --tokens
"$py" -B "$D/cli_demo.py" --build "$work/trial/builds/formal-repair" \
  --out "$work/cli.json"
~~~

Add `--offline` to the replication command with a populated Cargo cache. For a smaller run, omit `--include-drafts` and add `--round repair`. The default runs both integration stages. Each invocation needs a new output directory.

The [driver](replicate.py) rebuilds the selected versions, starts Aether's experimental proof gate, submits invalid controls and real candidates, restarts Aether and **builds the verified product from the recovered files**. It then runs the full workload and the [corrected retry probe](measurement/ACTIVATION.md). The [comparison](compare_run.py) checks the source of each capture against the binary, compares results with Git and exits nonzero on disagreement. It prints fresh token reductions for comparison. Token counts are allowed to vary. Inspect `facts.json`, `retry.json`, `promotions/*/run`, `batch` and, with token counting, `analysis.json` and `results.md`. A saved trial can be compared again.

~~~sh
"$py" -B "$D/compare_run.py" "$work/trial"
~~~

An original Google draft test changed outcome in the [clean-clone repeat](REPEAT.md). The current command reports this separately and rejects any previously unseen pattern. To demand the exact first result, run the stricter check below on a trial with drafts. This deliberately returns a failure if the draft now passes instead of producing the original error. The second command repeats the same selection 20 times and preserves the logs.

~~~sh
"$py" -B "$D/compare_run.py" "$work/trial" --strict-drafts
"$py" -B "$D/repeat_draft.py" --build "$work/trial/builds/google-conventional" \
  --out "$work/draft-runs" --runs 20
~~~

The real CLI demonstration runs a separate live scalar repository. A required gate fails, the same proposal succeeds when the missing input appears, and a second proposal moves the head. All three lookups retrieve the earlier failure log. The first landing stays at revision 1. The public study CLI supports `receipt --repo REPO --proposal-id ID`, `--json` and `--evidence`. Its server URL includes `/v1`.

To compare the complete default and PostgreSQL Rust test inventories on the baseline and both repairs, run the additional suite with cached dependencies and Clippy installed.

~~~sh
python3 -B "$D/suites.py" --out "$work/workspace-tests"
~~~

The supplemental suite limits the test server to 32 database connections. The unmodified server defaults to 100. In the first clean-clone suite the original server submitted 99 of 100 proposals and subsequent servers timed out. The [controlled follow-up](records/replication/database-pool.json) reproduced the exhausted database on two of four runs at the default setting. All four runs with 32 server connections completed. The comparison used the same compiled test and server. No product setting, test expectation or receipt workload was changed. To try the original configuration, use a fresh directory and append `--arm baseline --upstream-pool` to the suite command. Timing and local limits can change the outcome.

## 3. Start a new author experiment

First generate the four pristine workspaces without calling a model.

~~~sh
python3 -B "$D/protocol/generate.py" --out "$work/dry"
cmp "$D/protocol/inputs.json" "$work/dry/inputs.json"
~~~

For a new experiment, see the [assignment, permissions and limitations](protocol/DESIGN.md). Only `generate.py --live` launches metered model sessions. It requires separately authenticated Codex and Google Antigravity clients. The original CLI versions were Codex 0.144.5 and Antigravity 1.6.4. Codex used its CLI default. The Google request specified `gemini-4-neon-high`. Availability and responses may change.

~~~sh
export AETHER_VERUS="$VERUS"
python3 -B "$D/protocol/generate.py" --out "$work/new-authors" --live
~~~

This last step generates submissions only. Keep the first versions and failed attempts. Review, reconciliation, selection of an admissible proof scope and adaptation of a new output format require new work. The deterministic replay uses the saved results of those steps. Report tool or model changes and any new decisions separately.
