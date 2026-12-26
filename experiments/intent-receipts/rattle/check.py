"""Required gate command for the experimental, sealed Rattle port.

The controller already checked Verus on the original Rust reference before
running this file. The operator supplies a local toolchain configuration
outside the submitted tree. Run only on trusted, inspected source.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases  # noqa: E402
import native  # noqa: E402
import transport  # noqa: E402

CORE = "aether-rs/crates/services/src/receipt_core.rs"
PIN = "d478796f06f71106e5d4fc6962d9ba505653d419e0fd496a70eb4093f97bdad6"


def check(config, out, dest, core, port=HERE / "port"):
    native.require(native.digest(core) == PIN, "changed Rust reference")
    checked = out / "checked"
    report = transport.build(config, port, checked)
    if report["exit"]:
        print(json.dumps({"build": report}), flush=True)
        sys.stderr.buffer.write((checked / "build.log").read_bytes())
        raise RuntimeError("Rattle build or proof failed")
    program = transport.install(config, checked, dest)
    sent, expected, stats = cases.vectors()
    rust = cases.reference(out, core)
    stats["rust_sha256"] = cases.check_run(rust, sent, expected)
    stats["rattle_sha256"] = cases.check_run(program, sent, expected)
    return {"build": report, "comparison": stats, "reference": PIN}


def main():
    target = Path(os.environ["CARGO_TARGET_DIR"]).resolve()
    config = native.read(target.parent / "rattle-settings.json")
    with tempfile.TemporaryDirectory() as d:
        result = check(config, Path(d).resolve(), target / "debug", Path.cwd() / CORE)
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
