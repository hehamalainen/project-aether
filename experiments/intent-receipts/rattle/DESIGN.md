# Rattle follow-up

Two separate questions follow the [original experiment](../README.md). The design is committed locally after seeing the Rust results, before launching new author sessions or implementing the matched port. A local Git history is not an independent time stamp. An initial empty-project build warms the Linux toolchain.

## Can agents start from the same English?

Run [the original launcher](../protocol/generate.py) through [this wrapper](authors/launch.py). Use the same four assignments and starting Rust files at `545c0ab361c03fb5bc5a5f239eded6123025560b`. Keep the user's single English request unchanged. Supply the language, target, tool availability and reference manuals. The agents see no feature contracts, implementation, test cases, existing solution or adapter. They choose how Rattle interacts with Aether.

Each provider has two assignments. One uses conventional tests and Rattle's Rust dialect with its standard safety checks. The other adds functional contracts and proofs. Both need a proved binary. The compiler runs on the host's Linux guest after submission. Neither author can query it during generation. Codex has a local shell for the Rust parts. Google has editor tools. The tools and the amount of language-specific context differ from the earlier Rust experiment.

Preserve each first plan, timing, provider accounting, submitted sources, checked build outcome and first diagnostic if a build fails. Note whether the product would actually invoke Rattle. Count an incorrect proof, a compile error and a missing artifact separately. Do not repair a first submission in place. These are attempts by individual sessions, with no statistical inference about a provider. The authors' reports and a zero exit from a CLI cannot establish a successful proof.

## Can we port the repaired decision?

Hold the existing [repaired English interpretation](../decisions/formal-repair/SPEC.md) and the original proof path fixed. Try to implement the decision logic in Rattle, check functional contracts with AnTT, and exercise an Aether service calling the resulting Linux program. The person running this second comparison has seen the repaired Rust source and all the earlier findings. Report any adaptation of inputs or outputs and any externally trusted step. Distinguish derived application code from a fresh agent result.

Use the original Aether revision with the repaired Rust implementation as the reference. Reuse its PostgreSQL workload, retry sequences, and [14 deliberate faults](../decisions/formal-repair/challenge.json) where applicable. Compare the decisions on identical inputs, including changes to head sequence with the same head ID. Report which faults reach proof checking, which build, and any failures that are only syntax or unsupported constructs. Check the relationship between the emitted executable, theorem and verdict. Reject a spurious verifier success and a bad submission if the promotion integration works.

Keep pure decision correctness, the transport, preservation of observed promotions and actual admission by Aether as distinct observations. A finite comparison cannot establish universal equivalence of two independent specifications. Compare only like measurements. Language runtime, CPU architecture, environment and the cost of a new process or VM transport confound speed comparisons. The operator's work is outside CLI usage. Neither test estimates the total cost of the SDLC.
