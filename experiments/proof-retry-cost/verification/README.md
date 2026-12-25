# Can Aether prove the code it already has?

Codex wrote two versions of the same Rust function. The first uses a 32-bit product and the second uses a 16-bit product. Both multiply a retry count by the price of one retry. In each run Verus reported a possible overflow, including after Aether tried earlier proof hints.

Aether found a cap of three in the existing retry specification. A price fits in a byte. It proposed the following three assertions for each version.

```rust
assert(s_retries(a,b,c) <= 3);
assert((b as int) <= 255);
assert(s_retries(a,b,c) * (b as int) <= 765) by(nonlinear_arith);
```

Even the smaller product type can hold 765. The cap comes from the earlier function and the price bound comes from its type. Verus must establish both, along with the multiplication bound, the implementation’s postcondition and its agreement with both frozen references. The search can suggest a false statement. It has no authority to accept one.

## Reconstruct the two edits

From this directory use Python 3.11 or later. No third-party Python packages, model accounts or running Aether server are required.

```sh
python3 -B replay.py
python3 -B replay.py --emit repaired
diff -u r1.rs repaired/r1.rs
diff -u r2.rs repaired/r2.rs
```

The output directory must be new. A nonzero diff status is expected. Only the proof block in `spend` changes. This step checks the regenerated inputs against hashes recorded in the trial. It does not execute the verifier.

## Recheck with Verus

Use your own local [Verus](https://github.com/verus-lang/verus) binary and its matching Rust toolchain. We used Verus `0.2026.04.12.f1166c4` on Apple Silicon with Rust 1.94.0. Proof search and diagnostics can change between versions. Set `RUSTUP_HOME` if you keep its toolchain in a separate directory.

```sh
python3 -B replay.py --verus /absolute/path/to/verus
```

This checks the two original failures, every earlier hint tried on those drafts and the generated proof inputs. The checker uses `--no-cheating --compile --output-json`. It also requires three rejections on each program. We add a false assertion, replace the implementation with zero, then try changing both the implementation and its specification to zero. The last case must fail against the frozen references.

After both histories were frozen, we also checked which lines mattered. On these two examples, the last assertion about the product alone was enough for Verus. The first two by themselves were insufficient. The replay checks this too. Both live proposals contained all three assertions.

## What is here

- [r1.rs](r1.rs) and [r2.rs](r2.rs) are the exact input programs from the first check on step three of each Codex run. Each contains the generated Rust, the corresponding mathematical functions and the independent reference equations.
- [synthesize.py](synthesize.py) contains the live search logic. Only its imports were redirected to the [standalone helpers](support.py). Inputs are limited to a small unsigned arithmetic fragment. The helper file omits model invocation and the rest of the workflow.
- [cases.json](cases.json) includes the two submitted functions, the search digest, the unsuccessful input digests and the digests of the accepted programs.
- [replay.py](replay.py) rebuilds the proof edits and runs the optional checks. It fails on different program bytes, absent verification results or unexpected acceptances.

This replay answers one narrow question about two saved examples. It does not reproduce live model calls or show that the requirements capture every possible meaning of the original request. The [cost comparison](../README.md) includes both providers and all ten changes.
