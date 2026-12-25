# What if the coding agent got it right the first time?

Twice, Codex wrote a Rust calculation that [Aether](https://github.com/hehamalainen/project-aether) could verify without changing a line of executable code. Both first attempts failed the proof check. Before sending the work back, Aether tried writing the missing proof steps itself.

The calculation was how much to charge for retries. The planner allows at most **3 retries**. The price fits in one byte, so it can be at most **255**. That gives the verifier a useful bound on the multiplication.

**3 × 255 = 765**

Aether generated three assertions expressing those bounds. [Verus](https://github.com/verus-lang/verus) checked them against the existing specification. Both programs passed. The baseline received the same two initial drafts and asked Codex for three more responses. Those retries used **37,576 tokens**.

[Replay both Rust proofs and the negative controls](verification/README.md) or [check the token arithmetic](#check-the-token-arithmetic).

![The two matched cases avoided 37,576 of 191,703 fewer reported tokens. The remaining difference appeared on different inputs.](aether-assertions.png)

## How much did this save?

We asked OpenAI Codex and Google Gemini via Antigravity to make ten consecutive changes to Aether’s Rust retry planner, twice each. Both workflows could repair a missing JSON brace and combine parts of earlier rejected submissions. One could also generate local proof assertions before asking the agent to try again.

| Workflow comparison | Baseline tokens | With local assertions | Change | Model calls |
| --- | ---: | ---: | ---: | ---: |
| Codex | 468,798 | 277,095 | −40.89% | 37 → 23 |
| Gemini | 799,278 | 799,278 | 0.00% | 22 → 22 |
| Combined | 1,268,076 | 1,076,373 | −15.12% | 59 → 45 |

The difference was **191,703 tokens** across 40 paired changes. The workflow with assertions used fewer tokens on 11, tied on 24 and used more on five. All 20 Gemini comparisons tied.

Only **37,576 tokens**, or **2.96% of the baseline**, came from retries we could isolate on matching inputs. The other **154,127** came after the histories had diverged. Later requests saw different code or proof text and could produce different responses.

| Where the difference appeared | Baseline minus alternative | What we can attribute |
| --- | ---: | --- |
| Change 3, first Codex sequence | 25,042 | Two retries on a shared draft |
| Change 3, second Codex sequence | 12,534 | One retry on a shared draft |
| Change 6, migrating the reserve rule | 42,115 | Different starting versions |
| Change 6, explaining why retries stopped | 84,413 | Different starting versions |
| All other changes combined | 27,599 | Net difference after divergence |

Change six alone accounts for 126,528 tokens of the gap. It included a real change in requirements. With ten blocks left and 25% reserved for review, the old rule rounded up to three blocks. The new rule rounded up to a pair of blocks, protecting four. A retry costing seven went from affordable to unaffordable. The starting versions had already diverged by then.

Counts include cache reads. Excluding them, the workflows used 617,918 and 526,951 tokens, a difference of 90,967. Of those, 16,328 came from the three matched retries.

## What did the local checks cost?

Aether tried local assertions on four tasks and succeeded on three. The two spending checks took a combined **0.997 seconds** of additional verifier time. The three corresponding baseline retries took **99.82 seconds** of model-call time. These sums measure different kinds of work and cannot predict elapsed time for a parallel run.

At change six the generator also succeeded on one migration and failed on one stop-reason task. The latter went back to Codex. Across all four attempts, generated assertions used **8 Verus invocations and 3.838 seconds**. These are included in the totals below.

| All verification work in the trial | Invocations | Sum of execution times |
| --- | ---: | ---: |
| Baseline | 86 | 61.22 s |
| With local assertions | 66 | 43.23 s |

The workflows shared initial checks, leaving 118 distinct Verus invocations. The two sequences per provider are small samples. Whether this works on another task depends on which proof steps are missing and whether the local rules can supply them.

## Could the same trick hide a bug?

The generator can propose a false bound. It cannot mark it true. Verus must establish each assertion and compare the program with both frozen sets of requirements. The [small replay](verification/README.md) includes a false assertion, a wrong function, and a wrong function paired with a matching wrong specification. All three are rejected.

We froze the eight histories before running the independent checks. All 88 states, including the eight rule migrations, matched an independent calculation on every one of the 16,777,216 input triples, both as ordinary Rust and as libraries built by Verus. The 18 pairs with different Rust or proof text also passed direct Verus equivalence checks. In a separate integration replay, isolated Aether repositories on PostgreSQL promoted the 80 saved changes and blocked eight altered submissions and eight stale policies.

Among the 18 rejected candidates, 15 had executable bodies that matched the calculation, including duplicates. One had invalid structure. Two gave wrong answers. One of those would have protected just **two blocks** on a budget of 100 with a 3% reserve. The new rule required **four**. A failed proof can be a missing explanation or a real bug.

The public replay focuses on the two matched savings cases. It includes the actual bound Verus inputs, assertion generator and negative controls. The larger checks and the database results above describe the original run. The live service, private provider logs and full research checkout are outside this release.

## Check the token arithmetic

Run these commands from this directory with Python 3.11 or later. They use the standard library and work offline.

```sh
python3 -B audit.py
python3 -B audit.py --csv
```

The first command recomputes 18 comparisons from [542 anonymous call records](receipts.csv) and checks them against [the published totals](results.csv). The second prints the recomputed CSV. The [proof replay](verification/README.md) is a separate check requiring Verus. Run `python3 -B check_controls.py` to check that eight altered receipts and three altered proof digests are rejected in temporary copies. Run `shasum -a 256 -c SHA256SUMS` to check all files in this directory.

Each receipt represents one physical call. The number in `call` restarts for each study. A `both` row counts once in each workflow and once in the physical total. In the latest experiment, 59 baseline calls and 45 alternative calls shared 28 responses, giving 76 distinct calls. Each workflow had 40 numbered changes plus four migration checkpoints within change six. Of the 44 task pairs, 28 had matching parents and 16 had different parents.

Tokens equal fresh inputs plus cache reads plus visible output plus reasoning. `uncached` excludes cache reads. `delta` equals alternative minus baseline. Negative values mean fewer tokens. For the last three studies, `direct_saved` counts baseline-only retries on the same incoming task and parent. `other_saved` is the remaining baseline minus alternative gap.

The final study records call time in `model_us`. Its author rows also carry the task’s verifier totals, including checks on retries. `base` and `alt` identify workflows. `tried` and `proved` count attempted and successful local repairs. `hint_verus` and `hint_us` record the subset of checks spent on generated assertions. Times ending in `_us` use microseconds. Blank fields are unavailable or inapplicable.

## Six experiments, six comparisons

Each change added an output explaining the planner’s decision. Starting with the second experiment, we changed the reserve rule after change five. The first three studies had one sequence per provider per workflow, giving 20 paired changes per study. The last three had two sequences per provider per workflow, giving 40 pairs each. Compare within each row. Each study started fresh and the percentages cannot be added.

| Study | Baseline | Alternative | Baseline tokens | Alternative tokens | Change |
| --- | --- | --- | ---: | ---: | ---: |
| add | Tests and review | Also require proofs | 1,366,358 | 1,469,986 | +7.58% |
| switch | Tests and review with the rule change | Also require proofs | 1,626,603 | 1,928,782 | +18.58% |
| replace | Tests and review with the rule change | Admit by proof alone, assisted run | 1,533,655 | 718,880 | −53.13% |
| reuse | Combine rejected drafts after exhausting retries | Try combinations after the second rejection | 1,344,580 | 1,297,218 | −3.52% |
| brace | Early combination with strict JSON | Also repair one missing closing brace | 1,151,823 | 1,110,734 | −3.57% |
| assert | Early combination and JSON repair | Also generate local proof assertions | 1,268,076 | 1,076,373 | −15.12% |

* Adding proofs consumed more tokens in all 20 pairs under the original rule and 19 of 20 pairs in the second study.
* The initial proof-only run stalled. We extended the retry limit and introduced recombination to finish it. Failed calls count. An independent exhaustive check followed the freeze. With cache reads excluded, Codex used 6.7% more tokens for the proof workflow.
* Earlier recombination helped one of 40 pairs. The other 39 tied.
* Closing one brace directly avoided one 12,471-token retry. The full observed difference was 41,089 tokens.

## What these numbers cover

These are provider-reported model tokens in the measured workflows. Tokenizers, cache behavior and prices vary. Compare each provider separately first. The totals exclude coordination, engineering the benchmark and recovery, building earlier references, local compute and offline audits. The [source digests](source-digests.csv) identify original accounting files for anyone with independent access. Arithmetic alone cannot authenticate the counters or establish which responses were shared.

The local rules were developed using failures from an earlier run of the same workload. The authors in this trial were fresh. The Rust work covers pure functions over three byte inputs with restricted syntax and existing mathematical references. Verus checked functional properties against stated specifications. Those specifications may still omit human requirements. The figures give no estimate of production-wide reliability or the cost of writing a trustworthy specification from scratch.

Earlier work on Aether history comparisons used Anthropic’s [Rattle](https://github.com/anthropics/rattle) and [AnTT](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/antt/README.md). A separate [Apple Silicon fork](https://github.com/hehamalainen/antt-macos) adapted the second AnTT checker and cache. Rattle also ran a separate safety check of the first study’s final programs under x86-64 Linux on a Mac. That work stayed outside these token comparisons. The [blind specification challenge](https://github.com/hehamalainen/aether-blind-challenge) explores who checks the specification.
