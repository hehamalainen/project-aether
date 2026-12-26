# Protocol for the public replication

## Question

Can a human supply one English request for a previously unimplemented capability, leave both formalization and product integration to coding agents, and have Aether check a resulting package and decide whether to promote it? Separately, does the shipped capability reduce the text an agent needs to read?

The author selected an example proposed by a coordinating coding agent. The feature was a convenience sample. No random sampling from a population of features took place. Its only human-approved product requirement is [the original sentence](intent.txt).

## Starting point and order

An exploratory trial on a private research branch preceded this replication. Two agents independently read the sentence and designed different receipts. This motivated keeping the first interpretations. No results of that trial, reference implementations or solution-specific hints are included in the workspaces for this public replication. The coordinating agent has seen the exploratory work. Treat this protocol as a time-ordered local Git record, not a third-party preregistration.

1. Pin public Aether at `545c0ab361c03fb5bc5a5f239eded6123025560b`. Record this protocol, the input file digests, generator and assignment texts in Git before the four new author sessions.
2. Materialize four disjoint copies of the Rust workspace, `AGENTS.md` and `pyproject.toml` directly from that commit. Add no code or proofs. The agents see the original prompt, the starting repository extract, an instruction about their development method and provider-specific operating guidance. The measurement plan, private experiments, other solutions and automatic promotion machinery remain outside these copies.
3. Run one fresh author per cell. Use two providers and two methods. Require both methods to document the interpretation first. Sample for the first nonempty `PLAN.md` during execution. Compare the Rust tree at observation to the starting tree. This check is evidence of observed order only. It cannot establish when an agent formed an idea. Save failures, timeouts, missing plans, changes to plans and retries.
4. Save the initial changes before further work. Check builds, tests and submitted proofs independently. Inspect what each successful proof actually covers. An accepted proof of a separate model does not establish a claim about a Rust implementation.
5. Subject the ordinary submissions to independent agent review and tests. Subject the proof submissions to independent mathematical challenge and tests. Record divergences and corrections. A fresh agent may reconcile the formal submissions to produce one integrated candidate. Preserve all earlier submissions unchanged. The coordinator runs the experiment and collects evidence. The coordinator does not supply the feature's mathematical requirements, response design, code or product integration.
6. Use a separate opt-in build of the actual Aether control plane to check the resulting package against the starting revision. Exercise both acceptance and rejection on a temporary database. Record the canonical package after restart. A failed gate must be reported, including any subsequent repair. Do not silently substitute Git commits for Aether promotion.
7. Test the resulting feature separately against the unmodified public baseline using the [outcome protocol](workload.md). Preserve raw observations and compute results offline. Disclose any deviations or uncovered cases.

## Comparison

| Cell | Initial assignment |
| --- | --- |
| Codex, conventional | Interpret, implement, test and prepare for review |
| Gemini, conventional | Interpret, implement, test and prepare for review |
| Codex, verified | Interpret, formalize, implement, test and prove |
| Gemini, verified | Interpret, formalize, implement, test and prove |

The [shared prompt](common.txt), the [conventional instruction](conventional.txt) and the [formal instruction](verified.txt) describe the treatments. Both Codex runs have the same [workspace shell settings](codex.txt). Both Google runs have the same [editor-only settings](google.txt) because the headless editor cannot interactively approve shell commands. Provider comparisons are confounded by their tools. The host can run the exact files produced by each agent.

Report each initial attempt separately. Provider-reported usage, time and subsequent work are distinct from the user-visible size of a promotion receipt. Keep subsequent reviewer or resolution work separate from initial generation. Do not estimate whole-project costs, total savings, human time or a causal treatment effect from four sessions. An ordinary code review and a proof answer different questions. One observation per provider and method, a single feature, shared model families and selectively repaired code limit generalization. The primary evidence is the record of what happened, independently executable checks and the observed workflow difference.

## Repetition

From a full clone of the public Git repository, with Python 3.11 or later, prepare fresh workspaces without running any models.

~~~sh
D=$(mktemp -d)
P=experiments/intent-receipts/protocol
python3 -B "$P/generate.py" --out "$D/dry"
cmp "$P/inputs.json" "$D/dry/inputs.json"
~~~

The generator can launch **metered** sessions only when explicitly passed `--live` and a new output directory. Set `CODEX` and `AGY` if needed. Set `AETHER_VERUS` and optionally `VERUS_RUSTUP_HOME` for the verifier. Use authenticated, isolated local workspaces with the matching offline Cargo dependencies available. The providers may see source files from the public revision. The CLIs use their own environment and credentials. Do not put secrets in a trial workspace. Editor and shell restrictions differ by client. The launcher is orchestration code and does not sandbox a hostile provider. Keep raw logs private. Optional CLI flags select different models or a subset of cells. Disclose such changes.

~~~sh
python3 -B "$P/generate.py" --out "$D/new-trial" --live
~~~

A fresh trial will generally yield different code. The scientific replay uses saved changes and evidence, without model credentials. Local digests detect file drift. They do not authenticate the original action, authors or wall clock.
