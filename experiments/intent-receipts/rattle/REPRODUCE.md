# Replicate the receipt experiment

Use a normal unprivileged user on a disposable development machine with local storage. The optional live part builds and executes code and starts private servers. Inspect the sources first. The runner assumes a trusted operator and a private build directory. Keep credentials, other repositories and production databases out of the lab.

The [follow-up comparison](../rust-vs-rattle/README.md) tests the corresponding changes in Rust. It also explains how to rerun Verus on all five Rust variants.

## 1. Replay without a compiler

Use a **full clone**. A ZIP or shallow clone can lack the starting revision and checkpoints. These shell examples share a working directory and variables.

~~~sh
git clone https://github.com/hehamalainen/project-aether.git
cd project-aether
git fsck --full --strict
git rev-parse HEAD
D="$PWD/experiments/intent-receipts"
R="$D/rattle"
work=$(mktemp -d)
python3 -B -S "$D/verify.py"
python3 -B -S "$R/verify.py"
python3 -B -S "$R/counterexample.py"
python3 -B -S "$R/test_port.py"
git status --short
~~~

Python 3.11+ and Git suffice. The second audit checks the [Git inputs](records/index.json), rematerializes the four author submissions and the 34-file port, checks recorded compiler diagnostics and HTTP interactions, reconstructs the server's canonical snapshot and the two refused submissions, and scores the published workload again. The counterexample script reproduces the changed currentness flag on 13,729 deliberately generated inputs. Both implementations' remaining output bytes agree. A clean checkout stays clean.

The [design](DESIGN.md) was committed at `d5a8257129e85b8974644ed64b574fa60af9bcf6`. The author checkpoint is `32863e79b266f3566a7026b9ee4f2c66e89f947f` and the [follow-up controls](FOLLOWUP.md) are described at `2d8ab705b6ebb398a022c5652cc531160be302a7`. Git demonstrates the ancestry and content of these checkpoints. It cannot authenticate the time of a model call or independently attest to its account. The checks test consistency of the public record.

To inspect the original candidate after Aether restarted, expand the recorded trial.

~~~sh
python3 -B "$D/transcript.py" "$R/records/promotion" --out "$work/accepted"
python3 -B "$R/candidate.py" --out "$work/derived"
diff -ru "$R/port" "$work/accepted/canonical/aether_rattle/port"
python3 -B "$R/authors/rebuild.py" --out "$work/submissions"
~~~

The example contains UTF-8 source and synthetic data. The [compressed promotion record](records/promotion/run.json.gz) maps relative paths to literal file contents. The same format holds the [refusal](records/refusal/run.json.gz) and [changed rule](records/drift/run.json.gz). Only expand trusted archives with validated paths. Capture delivery replaces disposable home prefixes in snapshot fields, retaining the original archive hashes and the exact token counts. Some hashed test diagnostics show anonymous temporary build paths. No authentication headers, model histories, compiler binaries, database directories or VM images are required to replay the results.

## 2. Run the independent comparison

With Rust installed, `--rust` compiles the reconstructed, byte-pinned Rust core with the [reference driver](reference.rs) and replays the generated and instrumented workloads. The token step is optional. The first tokenizer use downloads a vocabulary.

~~~sh
python3 -B "$R/verify.py" --rust
python3 -m venv "$work/venv"
py="$work/venv/bin/python"
"$py" -m pip install tiktoken==0.14.0
export TIKTOKEN_CACHE_DIR="$work/tokenizer"
"$py" -c 'import tiktoken; tiktoken.get_encoding("o200k_base")'
"$py" -B "$R/verify.py" --rust --tokens
~~~

The [generator](cases.py) builds 107,520 combinations of status, rejection, conflict, history, head, gate and prior failures. It adds 1,225 ID comparisons, 24 long histories and 2,800 head-flag inputs. It uses exact byte IDs and the two's-complement bits of signed sequences. A response contains either a one-based row ordinal with zero meaning no match, a currentness bit, outcome and reason, or the two head flags. The Rust adapter recovers the actual promotion identity from that ordinal. The [tap](tap.py) separately collected input and output pairs from the synthetic service workload. [Replay](frames.py) does not assume the pairs are independent samples.

## 3. Build and verify with Anthropic's toolchain

The [pinned Rattle release](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) targets x86-64 Linux. Use a dedicated checkout. Follow [upstream's build instructions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source) for the prerequisites including AVX2, Rustup, GCC, GNU tools and Bash. Upstream budgets four to six hours on a 12-core machine with 32 GiB of RAM for a compiler bootstrap. Allow extra space for Rust, Bazel and their caches. This study reused a compiler bootstrapped locally from this revision. The compiler's last two stages matched. No theorem covers the compiler itself.

~~~sh
git clone https://github.com/anthropics/rattle.git "$work/upstream"
git -C "$work/upstream" checkout --detach 3237c1496bb7566637d2bacf51c67d8c984d4e56
up="$work/upstream/rattle"
(cd "$work/upstream/antt" && rustup target add x86_64-unknown-linux-musl)
(cd "$up" && ./bootstrap.sh)
bazel="$work/bazel"
curl -fLSs https://releases.bazel.build/9.3.1/release/bazel-9.3.1-linux-x86_64 -o "$bazel"
printf '%s  %s\n' 7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c "$bazel" | sha256sum -c -
chmod 700 "$bazel"
sha256sum "$up/build/rattle"
python3 -B "$R/native.py" --upstream "$up" --cache "$work/cache" \
  --bazel "$bazel" --out "$work/checked"
cmp "$work/checked/receipt" "$work/checked/receipt.verdict"
python3 -B "$R/verify.py" --rust --program "$work/checked/receipt"
~~~

The pinned compiler SHA-256 is `f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0`. The observed Linux executable and verdict both hashed to `e6e0b3044ece092037b3853654b2e213ed99e95d5fc990227bbb096854a9fcb4`. Built artifacts can depend on the toolchain. Investigate any compiler mismatch before trying a separate build with `--compiler-sha256`. Keep that toolchain change in the report.

The [Bazel target](port/BUILD.bazel) sets `proved = True`. The upstream [checked option](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/checked.bzl) controls reuse of packaged logic and library proof results. Here `--define checked=off` disables that shortcut. We require the expected package inputs, a successful proved build, a nonempty theorem, an x86-64 ELF matching the verdict byte for byte and no extra verdict axioms file. Bazel can cache unchanged actions. The archive supplies logs and hashes, so proving the source again requires the tools above.

## 4. Repeat the live Aether trial

Install the tools in the [Rust replication guide](../REPRODUCE.md#2-run-the-independent-tools) including Rust 1.94.1, the [Verus release](https://github.com/verus-lang/verus/releases) `0.2026.04.12.f1166c4` with its dependencies and Rust 1.94.0, and PostgreSQL utilities `initdb`, `pg_ctl` and `psql`. On Linux distributions that put PostgreSQL tools outside PATH, add the directory from `pg_config --bindir`. The original Mac used PostgreSQL 14.20. No existing database or API credentials are used. Allow loopback connections. Set `AETHER_VERUS_RUSTUP_HOME` if Verus uses a separate toolchain directory. Use the same user, upstream checkout and warmed Bazel cache throughout.

~~~sh
export VERUS=/absolute/path/to/verus
rustup toolchain install 1.94.0
rustup toolchain install 1.94.1 --component clippy
export RUSTUP_TOOLCHAIN=1.94.1
export PATH="$(pg_config --bindir):$PATH"
"$py" -B "$R/replicate.py" --upstream "$up" --cache "$work/cache" \
  --bazel "$bazel" --verus "$VERUS" --out "$work/trial" --tokens
~~~

For a run without token counting substitute `python3` for `"$py"` and omit `--tokens`. Add `--offline` to skip fetching Cargo dependencies once they are cached. This flag covers Cargo only. Bazel needs its own dependencies. Add `--full` for both full workspace suites, the original Cargo hosts with their HTTP compatibility checks, and, on direct Linux, the six Rattle library checks. Individual commands can be rerun in new output directories.

~~~sh
python3 -B "$R/regression.py" --trial "$work/trial" --out "$work/regression"
python3 -B "$R/authors/libraries.py" --config "$work/trial/rattle-settings.json" \
  --out "$work/library-results"
python3 -B "$R/challenge.py" --config "$work/trial/rattle-settings.json" \
  --out "$work/faults"
~~~

The [live runner](replicate.py) starts separate repositories for the good change, the sequence fault and the changed definition. Aether checks the exact sealed inputs. Each repository starts at revision 1. Verify the good repository reached revision 2 and the other two stayed at revision 1. Examine `promotion/run/plan.json`, `refusal/summary.json`, `drift/summary.json`, `observations/facts.json`, `observations/retry.json`, `observations/frames.json` and `challenge/results.json`. IDs, timing, diagnostic paths, server hashes and token totals may vary. Compare the decisions, refusal stages and evidence counts. Missing dependencies or timeouts are infrastructure failures. Do not count them as a refused proof.

### How the Mac run worked

The Rust server, Cargo, Verus and PostgreSQL ran on Apple silicon. A disposable Ubuntu 24.04 Linux VM used Rosetta to run an amd64 container. The guest saw a private lab directory only. This is native Rattle compilation for Linux x86-64 with local translation on the Mac. It does not produce an ARM64 macOS Rattle binary.

For an equivalent split setup, use the same release in the guest and on the host. Mount an empty, private shared directory. Start the [worker](transport.py) inside the Linux environment after the build above, using guest paths.

~~~sh
python3 -IBu "$R/transport.py" --queue /shared/queue --upstream "$up" \
  --cache "$work/cache" --bazel "$bazel"
~~~

From the host, use the corresponding mounted directory. Wait for the worker's `ready` file before starting. Use a single trusted worker. It builds the submitted tree and registers a checked executable by digest. The host forwards bytes to that program. The queue retains synthetic inputs for inspection. Keep it private and do not accept requests from other users.

~~~sh
python3 -B "$R/replicate.py" --queue /path/on/host/queue \
  --verus "$VERUS" --out "$work/vm-trial"
touch /path/on/host/queue/stop
~~~

The independent library replay in a split setup runs separately on Linux with a settings JSON object containing absolute `upstream`, `cache`, `bazel` paths and the `compiler` digest. The direct mode creates this file at `rattle-settings.json` automatically. Here is the equivalent guest setup for a split run, using the same Linux variables as step 3.

~~~sh
python3 - "$up" "$work/cache" "$bazel" "$work/guest-config.json" <<'PY'
import hashlib, json, pathlib, sys
up, cache, bazel, dest = map(pathlib.Path, sys.argv[1:])
compiler = hashlib.sha256((up / "build/rattle").read_bytes()).hexdigest()
dest.write_text(json.dumps(dict(upstream=str(up), cache=str(cache), bazel=str(bazel), compiler=compiler)))
PY
python3 -B "$R/authors/libraries.py" --config "$work/guest-config.json" \
  --out "$work/guest-library-results"
~~~

## 5. Generate new submissions

New model output is nondeterministic. See the [original author protocol](../protocol/DESIGN.md) and [Rattle assignments](DESIGN.md). Creating the workspaces is free of model calls.

~~~sh
python3 -B "$R/authors/launch.py" --upstream "$work/upstream" --out "$work/dry"
cmp "$D/protocol/inputs.json" "$work/dry/inputs.json"
~~~

Adding `--live` in a new directory uses authenticated Codex and Google Antigravity CLIs and consumes model usage. Editor permissions, shell access, language manuals and provider counters differ. Do not sum those counters across providers as a cost estimate. Save initial failures before intervening. Fresh proposals can choose a different API and require new integration work. The matched port above uses the archived repaired interpretation and is explicitly separate from new authoring.
