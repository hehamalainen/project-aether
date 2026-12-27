# What if an agent changes the rule as well as the code?

**The proof passed. Aether rejected the change.** We took a working receipt reader, deliberately made one decision wrong, then changed its specification to agree with the mistake. Anthropic’s [Rattle and AnTT](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) accepted that pair. An independent comparison with the earlier rule stopped promotion.

This is a follow-up to [the Rust experiment](../README.md). The same person approved the same [request](../protocol/intent.txt).

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

**[What happened when we changed the Rust rule too?](../rust-vs-rattle/README.md)** We repeated this control locally with five Rust variants. Weakening every matching requirement produced the same 13,729 changed answers as Rattle. Only the Rattle version went through the live refusal trial.

## Reproduce the evidence

Use a full Git clone and Python 3.11 or later. These commands need no API keys, package installation, running server or model.

~~~sh
git clone https://github.com/hehamalainen/project-aether.git
cd project-aether
D=experiments/intent-receipts
python3 -B -S "$D/verify.py"
python3 -B -S "$D/rattle/verify.py"
python3 -B -S "$D/rattle/counterexample.py"
~~~

The scripts reconstruct the submitted files and recompute results from the archived HTTP, PostgreSQL and verifier records. **Checking a saved record and running a proof checker are different experiments.** The [replication guide](REPRODUCE.md) includes actual compilation, new proofs, new databases, and optional fresh agent sessions.

## One decision, three submissions

The receipt reports the revision a change reached and whether that revision is still current. The selected rule requires the head ID **and** the sequence number to match. We deliberately supplied a synthetic case in which two rows share an ID. The repository is at `H, 2` and the receipt names `H, 1`. The earlier row carries a historical flag of true. The answer should preserve that raw flag and report that the earlier revision is no longer current. This counterexample exercises the classifier's input domain. It makes no claim that normal PostgreSQL writes reuse head IDs.

| Submitted to a new Aether repository | Rust reference in Verus | Rattle functional proof | Independent comparison | Head after restart |
|---|---|---|---|---|
| [Original repaired behavior](records/promotion/summary.json) | Pass | Pass | Pass | 2, promoted |
| [Remove sequence check from code](records/refusal/summary.json) | Pass | Rejected at `is_current` | Never reached | 1, refused |
| [Remove it from both code and definition](records/drift/summary.json) | Pass | Pass | Disagreed | 1, refused |

The last two HTTP requests returned 400. Each repository had exactly one promotion left, its starting baseline. In the last case the [two-byte answers](records/drift/difference.json) are `00 01` for the reference and `01 01` for the weakened rule. All 27 Rust checks still passed because the Rust code stayed unchanged.

Replaying the changed definition flipped exactly one field, from historical to current, in **13,729 of the 111,569 generated inputs**. The [small replay](counterexample.py) reproduces the two entire output digests. The inputs intentionally stress equality and duplicate IDs. This is a count of counterexamples in this fixture, with no estimate of production frequency.

The code-only change was one of 14 [matched faults](mutate.py). The change to both the rule and code was a [follow-up](FOLLOWUP.md) after seeing that result. Aether had **already** accepted the first Rust implementation when its specification missed an entire class of failures. No check can recover an event that the product never recorded.

## Two different attempts with Rattle

### Four new authors started from English

Four overlapping Codex and Google Antigravity sessions received the original 46 files and the same request. The only feature input was the English text. They also received development-method instructions, a target platform and an upstream handbook. They could choose the interfaces, integration and contracts. They had no Rattle compiler during generation. The [design](DESIGN.md) predates the new author sessions in this Git history. See the [original prompts, plans, notes, patches and usage](authors) and [build results](records/authors).

| Assignment | First Rattle library check | Separate coordinator fix | Rust host tests passed | What the host actually ran |
|---|---|---|---:|---|
| [Codex, tests](authors/codex-conventional) | Built | — | 62 | Rust counterpart, SQLite receipt route |
| [Google, tests](authors/google-conventional) | Built | — | 86 | Same library source built by Cargo |
| [Codex, functional proof](authors/codex-verified) | Import syntax error | [Remove redundant import](authors/codex-fix.patch), built | 62 | A separate Rust decision table |
| [Google, functional proof](authors/google-verified) | Three name collisions | [Alias imported definitions](authors/google-fix.patch), built | 73 | A separate Rust implementation |

All four Rust hosts passed a PostgreSQL test build. A first socket-restricted run blocked a Google HTTP test from opening a local port. The table uses the common rerun with loopback available. The two conventional builds used Rattle's standard checks. Only the two proof assignments added functional claims. Both first failures occurred before those claims could be checked. The library check includes test-module proof work. Trying `bazel test` on the two conventional library `.tests` targets found no runnable test targets. The test counts above come from Cargo.

**None of the four supplied a checked Rattle executable on the running request path.** A follow-up [compatibility run](records/authors/hosts/facts.json) exercised their Cargo binaries using the original PostgreSQL client. Both Google versions gave 66/66 compatible status or revision answers. One Codex version exposed a different route on SQLite. The other returned HTTP 200 on existing proposals but omitted the repository ID required by the client. The fixed client scored both 0/66. These are interface findings, and cannot rank the authors. None exposed the matching failed-gate records through the tested evidence route in the six cases. Their original choices and failures remain in Git.

### A separate port used the repaired Rust interpretation

The coordinating agent had already seen the repaired Rust implementation. It wrote the [Rattle decision logic](port/src/main.rt), [AnTT definitions](port/specs/Lib.antt), [loop invariants](port/proofs/Invariants.antt), [lemmas](port/proofs/Lib.antt), [Rust adapter](receipt_rattle.rs) and [integration patch](integration.patch). The first port needed a multiline contract syntax fix and a stronger invariant about an empty scan. The [development records](records/implementation.json.gz) include both failures.

The experimental Rust controller remained in place. The operator sealed the exact 34 files and required commands before submission. Aether checked the unchanged Rust reference with Verus, ran the [additional gate](check.py) to build the Rattle program and compare its output with both the reference and a Python oracle, then ran Cargo tests and a PostgreSQL build check. A successful submission advanced a disposable Aether head without a human code review or PR. After restart the runner retrieved the files, checked their hashes, rebuilt both programs and exercised the product. The repository's default server remains unchanged.

| Same behavior, different implementation | [Repaired Rust](../records/replication/RESULTS.md) | [Rust service calling Rattle](records/observations/results.md) |
|---|---:|---:|
| Deliberate code faults refused by the respective proof checker | [14/14](../decisions/formal-repair/challenge.json) | [14/14](records/faults.json) |
| Status or revision on existing proposals | 66/66 | 66/66 |
| Missing or foreign proposal IDs | 12/12 | 12/12 |
| Explicit failed-gate records | 6/6 | 6/6 |
| First revision after 101 promotions | Correct | Correct |
| Retry answers / matching failure records | 20/20 · 18/18 | 20/20 · 18/18 |
| Observed promotion state vs original server | Matched | Matched |
| Receipt / list response tokens | 7,627 / 42,819 | 7,606 / 42,971 |
| Fewer response tokens vs list lookups | 82.19% | 82.30% |
| Filter list results locally, then send just the recovered facts | 1,520 tokens | 1,519 tokens |

The comparison counts response bodies for the same 66 known-subject questions in each run, using `o200k_base`. Both versions have the same HTTP projection. Random IDs and separate database runs change token counts slightly. These numbers tell us nothing about language speed or total development cost. The [author usage](authors) is per provider and excludes the coordinator and the subsequent port.

A [generated comparison](cases.py) agreed byte for byte on 111,569 inputs. The instrumented service sent [343 requests](records/observations/frames.json) to the checked program, covering 106 distinct inputs. All 250 receipt decisions and 93 head-flag responses agreed with Rust. These are calls across the HTTP, retry and CLI workloads, including repeated projections. They do not represent 343 independent users. With the engine [absent or malformed](records/observations/boundary.json) the same read returned HTTP 500. Restoring it returned 200. The head stayed unchanged. The full product suites passed [73 SQLite and 76 PostgreSQL tests](records/observations/regression.json).

## Where the proof ends

Rattle checks 15 total functions over decoded values. The [selection lemma](port/proofs/Lib.antt) says replacing archived failures cannot change the chosen row, currentness or outcome when other inputs stay fixed. It can change the explanation. The Rust service still loads data, filters evidence, handles HTTP and database transactions, and converts the returned row number into the actual promotion. The [wire code](port/src/wire.rt), adapter, SQL, durable recording of every event, controller and English interpretation have no end-to-end functional proof here. The finite comparisons provide evidence of agreement. They do not establish mathematical equivalence for all inputs.

The code ran on a Mac with a local x86-64 Linux guest for Rattle. Each query crosses a process boundary. The proof verifier, pinned build inputs, operator, temporary directories and VM transport are trusted. Aether checks Verus evidence directly and requires the extra Rattle command to succeed. Its Rust controller does not parse an AnTT proof itself. This is a feasibility study on one selected feature, with no speed or provider ranking.

**The SDLC question is who owns the acceptance rule.** A machine checked the implementation against a precise rule. An earlier, independent expectation caught the rule changing. Deciding when that expectation should change remains a product decision.
