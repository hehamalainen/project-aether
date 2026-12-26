# Reproduce protected multi-file promotion

The runner builds a local Aether server from the [pinned public commit](https://github.com/hehamalainen/project-aether/tree/545c0ab361c03fb5bc5a5f239eded6123025560b) plus [the control-plane patch](proof-bundle.patch). It uses the original PostgreSQL proposal, snapshot, gate runner, scoring and promotion code. The patch adds an opt-in `proof-bundle` profile. A full run starts and stops a disposable PostgreSQL cluster, tests refusals, promotes a baseline and a feature, restarts Aether, retrieves both versions, audits the database records and reruns the proof and tests from the retrieved files.

## Prerequisites

Use a non-root account on a trusted Unix machine. Install Git, Python 3.11+, Rust via rustup with a recent stable toolchain and the normal C build tools for the workspace. Put `initdb`, `pg_ctl` and `psql` from a local PostgreSQL installation on PATH. The runner needs no database passwords or existing server. Install [Verus](https://github.com/verus-lang/verus/releases) with its matching Rust toolchain. The tested Verus build is `0.2026.04.12.f1166c4` on Apple silicon. The runner recognizes macOS and Linux library names. It expects the unpacked Verus binaries, solver, standard library and macros together. Point `AETHER_VERUS_RUSTUP_HOME` at a separate rustup installation if needed. That override applies only to Verus.

Run from this kit directory. Set `VERUS` to the path to your Verus executable. The output path must be new. A fresh clone includes the pinned revision in its history. You can also use an existing local clone that has this revision.

~~~sh
git clone https://github.com/hehamalainen/project-aether.git aether-upstream
git -C aether-upstream rev-parse 545c0ab361c03fb5bc5a5f239eded6123025560b^{commit}
python3 -B reproduce.py --repo aether-upstream --out trial --verus "$VERUS" --smoke
~~~

The smoke example proves a byte identity function and runs a separate Rust test over all 256 values. It includes the upstream Cargo workspace manifest as the baseline. This example checks the delivery mechanism. Use the actual product input below to test a feature.

Add `--offline` if the pinned Rust dependencies are already cached. Otherwise the runner first runs `cargo fetch --locked` for the public workspace. Builds, verification, tests, promotion, retrieval and replay use offline Cargo. Set `CARGO_TARGET_DIR` to reuse a build cache. The runner extracts only `AGENTS.md` and `aether-rs` from Git and applies the control-plane patch inside the output directory. Your original checkout stays unchanged.

## Run a product change

Use the feature's handoff JSON, English intent and either a project-relative source tree or a patch against the pinned checkout.

~~~sh
python3 -B reproduce.py --repo aether-upstream --out feature-run \
  --verus "$VERUS" --author "$PRODUCT_TREE" --spec "$HANDOFF" --intent "$INTENT"
~~~

Replace `--author "$PRODUCT_TREE"` with `--product-patch "$PRODUCT_PATCH"` to apply the product patch to a second copy of the clean public baseline. The controller and the product build independently. A product can change Aether's own server. Install or cache any additional dependencies that product introduces before running offline.

The handoff is a trusted local input. The following illustrates its shape for a standalone proof and a separate test.

~~~json
{
  "paths": ["aether-rs/Cargo.toml", "lib.rs", "tests.rs"],
  "entry": "lib.rs",
  "required": ["candidate::identity"],
  "commands": [
    ["rustc", "--test", "--edition=2021", "lib.rs", "-o", "suite"],
    ["./suite"]
  ],
  "context": []
}
~~~

- `paths` lists all UTF-8 product, proof, specification and test files in the submission. Include at least one path shared with the baseline. Files may be added or replaced. Deletion is outside this pilot. Use 2–128 unique simple relative paths. The local HTTP JSON body must fit Axum's default request limit.
- `entry` names a submitted Rust library file that Verus can compile directly as crate `candidate`. The runner invokes Verus with `--no-cheating --compile --output-json --crate-type=lib --crate-name candidate --edition=2021`. Every name in `required` must appear in `func-details` of an error-free, full-crate Verus result.
- `commands` contains trusted argument arrays executed at the root of a private build copy. Include the project's own source-binding checks and tests when the proof and deployed implementation are distinct. At least one successful command is required. The runner records stdout, stderr and exit status.
- `context` lists additional unmodified baseline files or directories for the build. Its default is `["aether-rs"]`. The gate hashes this context, reconstructs the workspace with the submitted files and checks again after running the commands.
- Optional `agent_id` records attribution. Agent labels are supplied by the runner. They do not authenticate authors.

## Inspect or replay

Run `python3 -I -B test_http.py` to test all 27 transcript entries with mock HTTP responses and no sockets. This covers GET and POST, refusal bodies, tampering and an empty failure response.

~~~sh
python3 -B run.py audit --run trial/run
python3 -B run.py replay --run trial/run --verus "$VERUS"
~~~

The audit reads local evidence only. Replay additionally runs Verus, compilation and the declared tests from the retrieved canonical bytes. It also checks the deliberately false assertion. Replay requires the same Verus toolchain digest and gate script used when sealing the trial. A new full run seals your local toolchain. Add `--preflight-only` to `reproduce.py` to run a local rejection and acceptance check without PostgreSQL.

| Output | Contents |
| --- | --- |
| `build.json` | Git revision, patch digest, server binary digest and Rust version |
| `run/plan.json`, `run/intent.txt` | Frozen inputs, hashes and required checks |
| `run/baseline`, `run/candidate`, `run/context` | Inputs used by the local gate |
| `run/canonical` | Downloaded files from the restarted server |
| `run/http` | Raw HTTP request and response **bodies**, body byte counts, statuses and hashes. Headers are excluded. |
| `run/postgres.json` | Exported repository, head, gate, promotion, proposal and snapshot records |
| `run/audit` | Per-attempt manifests, decisions, original Verus JSON, diagnostics and test records |

## Trust and limits

The controller binds to IPv4 loopback, uses Aether's existing token middleware, and connects to an owner-only PostgreSQL socket. No ordinary proposal, manual promotion or external commit route is registered in the profile. A submission creates one full-file proposal per path. Aether evaluates the entire set in one batch. A failed gate cannot fall back to publishing a subset. The server checks the exact file digests, snapshot, repository, proof result and declared test evidence before advancing the head. It rechecks the policy and parent in the transaction.

The operator seals the candidate **after authoring**. The baseline receives only an identity check. The feature must also pass Verus and tests. Negative controls include a real false assertion appended to the submitted proof, an omitted proof, a stale parent, a foreign binding, replay, unauthorized access, direct write routes, and an isolated zero-exit gate missing its receipt. A false assertion tests rejection by the verifier. It does not show that the English requirement was translated correctly. The gate proves only the obligations in the submitted Verus crate. Code outside that scope needs separate source-binding checks, testing or review.

Use only trusted local code and commands. The gate compiles and executes the sealed program with local user privileges. Process isolation, the host, compiler, verifier, PostgreSQL and Aether implementation remain trusted. The evidence supports independent local consistency checks. It is unsigned. Local compiler or test diagnostics can include machine paths, so review raw output before sharing it.
