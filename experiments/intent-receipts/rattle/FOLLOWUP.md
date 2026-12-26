# Additional controls after the matched port

The initial [design](DESIGN.md) and its 14 changes hold the mathematical definitions fixed. Having seen the results of the four author builds and the matched port, we added these **exploratory** checks.

1. Change both the implementation of current-head detection and its AnTT definition to require only a matching identifier, dropping the sequence check. Keep Verus, the Rust reference, the external comparison, the other definitions, the controller and the admission commands unchanged. Try a new submission in a fresh repository. We predict a successful Rattle build, disagreement on a reused head ID with two different sequences, and refusal by the extra comparison. This is a specification change, separate from the 14 code faults.
2. Withhold the checked program from a copy of the running product and supply malformed output in a second test. Observe the actual HTTP result and repository head. A working receipt without the program would invalidate the runtime claim.
3. Build the original Rust hosts supplied with the Rattle libraries and run the original PostgreSQL clients without adapting them to new route or response choices. Record any interface mismatches as such. Count gate evidence separately. The fixed client was unknown to these authors. A mismatch cannot grade an alternative API or its business logic. These hosts use Cargo, so they cannot measure the runtime behavior of a Rattle executable.

These questions came from inspecting earlier results. They are outside the initial plan. The local Git history documents their order without providing an independent timestamp.
