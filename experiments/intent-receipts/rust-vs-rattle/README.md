# Rust vs. Rattle in Aether

**Both proof checkers caught all 14 deliberate code faults. Both accepted a change that gave 13,729 wrong answers once we changed the rule to agree with the bug.** The count comes from 111,569 deliberately constructed inputs. It does not estimate a production error rate.

The most revealing step was in Rust. We weakened the code and both helper contracts. Verus still rejected it because the overall receipt specification required the revision number to match. We then changed only that outer requirement. All 27 checks passed. The executable answers stayed exactly the same.

## Run it from a fresh clone

Use Git and Python 3.11 or later. These commands use no model account, database, compiler or network after cloning. Use a full clone so Git has the original inputs.

~~~sh
git clone https://github.com/hehamalainen/project-aether.git
cd project-aether
python3 -B -S experiments/intent-receipts/rust-vs-rattle/compare.py
~~~

The [replay](compare.py) reads [the original Git snapshot](https://github.com/hehamalainen/project-aether/tree/8b4e89f020efd09dd8a333f320e1752d13eb4ee0/experiments/intent-receipts) into a temporary directory, reconstructs the source Aether promoted, applies four changes independently and recalculates the expected outputs. It checks them against the [saved measurements](results.json), patches and Verus diagnostics. The default run labels earlier proof and runtime results as recorded. [Recompile and rerun the proofs](#rerun-the-rust-programs-and-proofs) for a new check.

## The question we gave the agents

> Let agents ask Aether for a short promotion receipt. Tell me whether my change made it in, which revision it reached, or why it didn’t. Keep the full evidence available and never change what gets promoted.

Codex and Google Antigravity worked on the [Rust feature](../README.md) and later tried the [same assignment with Rattle](../rattle/README.md). Neither initial Rust proof submission established the complete verified reader. One proved a separate model and the other failed to parse. The integrated Rust version needed a repair after a PostgreSQL workload exposed missing evidence for failed checks.

None of the four fresh Rattle authors delivered a checked Rattle executable on the request path. The coordinator built a separate port using the repaired Rust interpretation. It kept the Rust server, PostgreSQL and verified Rust reference. The comparison below concerns those two working implementations of the receipt decision.

## One old revision, five Rust variants

Suppose the repository is at head **H, revision 2**. A historical receipt refers to **H, revision 1**. Is that receipt current? Under the original rule, **no**. The identifier and revision must both match. We deliberately reused the identifier to test this decision over decoded inputs. This example makes no claim that normal database writes reuse head IDs.

| Rust variant | Result from Verus | Verified / errors | Answers changed from the original |
|---|---|---:|---:|
| [Original repaired decision](../decisions/formal-repair/SPEC.md) | Passed | 27 / 0 | 0 |
| [Remove the revision check from the receipt helper](published_rust_fault.patch) | [Rejected](published_rust_fault.txt) | 26 / 1 | 13,449 |
| [Remove it from both executable paths](both_code_paths.patch) | [Rejected](both_code_paths.txt) | 25 / 2 | 13,729 |
| [Also change both helper contracts](local_contracts_changed.patch) | [Outer requirement rejected it](local_contracts_changed.txt) | 26 / 1 | 13,729 |
| [Also change the outer selection requirement](all_contracts_changed.patch) | Passed | 27 / 0 | 13,729 |

Each patch starts from the same promoted source. The first fault affects only the receipt path. The second also changes a separate function that reports whether a stored head is current, accounting for 280 more changed answers. We deliberately compiled and exercised rejected variants in an isolated driver to observe their behavior.

[Rattle uses a shared definition](../rattle/port/specs/Lib.antt) on both paths. Removing the revision comparison from the implementation alone [failed the proof](../rattle/records/refusal/summary.json). Changing the shared definition as well [passed the proof](../rattle/records/drift/summary.json). The resulting outputs have the same digest as the fully weakened Rust version. The 13,729 changes comprise 13,440 ordinary receipt cases, nine long histories and 280 head-flag cases. Only the current-revision indicator flipped, always from false to true.

**Which change did Aether actually block?** In the live Rattle run, the [independent comparison](../rattle/check.py) still used the original Rust behavior and a separate Python reference. Aether refused the weakened submission with HTTP 400. The head remained at revision 1 after restart. The five Rust controls here ran locally without a new server submission. Their promotion outcome is unmeasured.

This difference came from where we wrote the rule. Either language can keep an independent requirement. A team using proof-gated promotion still needs to decide who can change that requirement.

## The two working implementations

| Measurement | Rust + Verus | Rattle + AnTT in a Rust service |
|---|---|---|
| Decision execution | In the Rust process on Apple silicon | A Rust adapter called a checked x86-64 Linux program in a local Ubuntu guest using Rosetta |
| Proof structure | Rust functions with Verus contracts, invariants and proofs | Rattle contracts with separate AnTT specifications, invariants and lemmas |
| Admission of the repaired feature | Rust proof plus Cargo checks | Retained those checks, added the Rattle build and output comparisons |
| Files in the successful submission | [22, promoted to revision 2](../records/promotions/formal-repair/summary.json) | [34, promoted to revision 2](../rattle/records/promotion/summary.json) |
| Code-only faults rejected by the proof checker | [14/14](../decisions/formal-repair/challenge.json) | [14/14](../rattle/records/faults.json) |
| Existing / unknown or foreign proposals | 66/66 and 12/12 | 66/66 and 12/12 |
| Failed checks with supporting evidence | 6/6 | 6/6 |
| Retry answers / matching diagnostics | 20/20 and 18/18 | 20/20 and 18/18 |
| SQLite / PostgreSQL tests passed | 72 / 75 | 73 / 76, adding a test for invalid messages in each suite |
| Receipt / list response tokens | [7,627 / 42,819](../records/replication/RESULTS.md) | [7,606 / 42,971](../rattle/records/observations/results.md) |
| Fewer response tokens than lists | 82.19% | 82.30% |

The correct implementations agreed on all [111,569 generated inputs](../rattle/cases.py) and [343 captured service calls](../rattle/records/observations/frames.json), of which 106 were distinct. The finite comparisons give evidence of agreement. They do not prove equivalence for every possible input. The functional proofs cover decisions over decoded values. The English interpretation, SQL, durable recording of every event, transport and full service remain outside those proofs.

The response counts use `o200k_base` on 66 known-subject questions per run. Different generated IDs affect token counts. Filtering list responses locally used 1,520 and 1,519 tokens, respectively. Neither the 0.11 percentage-point difference nor these separate runtime environments establish a language speed or development cost advantage.

## How much work did each take?

| Physical lines including blanks and comments | Rust + Verus | Rattle + AnTT |
|---|---:|---:|
| Decision source, specification and proof | 537 core + 4 entry = **541** | [202 main](../rattle/port/src/main.rt) + [88 specs](../rattle/port/specs/Lib.antt) + [63 proof](../rattle/port/proofs) = **353** |
| Additional process interface in the port | None | [106 wire](../rattle/port/src/wire.rt) + [227 Rust adapter](../rattle/receipt_rattle.rs) = **333** |

Rattle used 34.8% fewer lines for the selected decision and proof files. The Rust adapter includes tests. Both columns omit the common server, SQL, build files and other integration edits. The hybrid also retained the Rust reference. For this Aether service, keeping Rust and Verus avoids the added process boundary. These counts do not estimate a whole-system rewrite.

| First author session | Rust output tokens | Rattle output tokens | Rust seconds | Rattle seconds |
|---|---:|---:|---:|---:|
| Codex, proof assignment | 11,919 | 14,267 | 336 | 602 |
| Google, proof assignment | 131,409 | 149,514 | 880 | 956 |
| Codex, conventional assignment | 11,298 | 13,566 | 368 | 647 |
| Google, conventional assignment | 108,841 | 100,967 | 764 | 740 |

These are provider-reported counters from the [Rust sessions](../authors) and [Rattle sessions](../rattle/authors). Compare only within a row. Tool access, language manuals and accounting differed. Initial authors had no live Rattle compiler. Both Rattle proof drafts needed syntax or naming fixes. Timing and usage exclude later integration, debugging, repairs and checks. One feature and one session per cell cannot establish a productivity ranking.

## Rerun the Rust programs and proofs

From the repository root, run the regression checks, then compile and exercise all five decisions using `rustc`. Both commands use temporary files outside the clone.

~~~sh
C=experiments/intent-receipts/rust-vs-rattle
python3 -B -S "$C/test_comparison.py"
python3 -B -S "$C/compare.py" --rust
~~~

For fresh proof checking, see the [Verus setup](../REPRODUCE.md). This run used rustc 1.94.1 and Verus 0.2026.04.12.f1166c4 with Rust 1.94.0. Set `VERUS` to the actual executable and, if needed, `AETHER_VERUS_RUSTUP_HOME` to the separate Verus toolchain directory. The deliberately broken variants can produce unused-variable warnings.

~~~sh
export VERUS=/absolute/path/to/verus
work=$(mktemp -d)
python3 -B -S "$C/compare.py" --rust --verus "$VERUS" --record "$work/check"
cmp "$C/results.json" "$work/check/results.json"
git status --short
~~~

A successful run reaches the five rows above, including the three expected rejections. An unrelated compiler failure cannot count as a caught bug. The recorded JSON and new JSON should match byte for byte. The checkout should remain clean. Omit `--record` and the `cmp` command to check without keeping the new files.

## Recheck the underlying experiments

Run the earlier Git and database transcript audits locally with Git and Python. These commands replay recorded results.

~~~sh
python3 -B -S experiments/intent-receipts/verify.py
python3 -B -S experiments/intent-receipts/rattle/verify.py
python3 -B -S experiments/intent-receipts/rattle/counterexample.py
~~~

The [Rust guide](../REPRODUCE.md) covers cold PostgreSQL runs, token recounts and fresh agent sessions. The [Rattle guide](../rattle/REPRODUCE.md) covers fresh Linux compilation, the checked executable, model sessions, deliberate faults and live Aether submissions. New agent outputs may differ.

Credit to [Anthropic for Rattle and AnTT](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) and to the [Verus project](https://github.com/verus-lang/verus).
