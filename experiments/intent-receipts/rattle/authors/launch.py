"""Repeat the four independent assignments on the original Aether source, using Rattle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "protocol"))
import generate  # noqa: E402

REV = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
DOCS = (
    "skills/rattle/SKILL.md",
    "skills/antt/SKILL.md",
    "rattle/docs/GUIDE.md",
    "rattle/tests/dialect/README.md",
    "LICENSE",
    "NOTICE",
)
TASK = """For this trial, use Anthropic's Rattle language for the feature's substantive decision logic. Integrate it into the existing Aether implementation. Choose the boundary and interface yourself. Put your Rattle crate inside aether-rs, with a BUILD.bazel the host can copy into Anthropic's rattle/ directory for a Linux x86-64 build. The host can run that build after submission. No Rattle compiler or Linux VM is exposed in this editor. Do not claim to have run them. The host requires a proved build with no user axioms or skipped modules. For help with Rattle and AnTT, read the supplied upstream handbook in upstream-guide/skills/rattle/SKILL.md and upstream-guide/skills/antt/SKILL.md and the guide in upstream-guide/rattle/docs/GUIDE.md. The handbook is read-only. Add the build and testing instructions in NOTES.md. No network or dependency installation."""
METHODS = {
    "conventional": """Use conventional AI-assisted development, with the Rust dialect of Rattle and its default safety checks. Supply behavioral tests and prepare the change for review. Explain what you exercised and what remains uncertain. Leave additional functional contracts and proofs to a separate experiment.""",
    "verified": """Use formal verification. Derive and record the mathematical specification yourself in the initial PLAN.md. Write functional contracts and machine-checkable AnTT proofs for the executable Rattle logic. Explain exactly what each proof establishes and which parts remain outside. No assumptions, admissions or unchecked shortcuts to get a pass. Include the build invocation.""",
}


def prompt(arm, files):
    provider, method = arm.split("-")
    environment = generate.read(provider + ".txt").format(listing="\n".join(sorted(files)))
    start = environment.find("If needed, a local Verus")
    if start >= 0:
        environment = environment[:start] + environment[environment.index("The following file list"):]
    common = generate.read("common.txt").replace("before editing Rust", "before editing code")
    return common.format(intent=generate.read("intent.txt"), method=TASK + "\n\n" + METHODS[method],
                         environment=environment) + "\n"


def handbook(repo):
    return {path: sp.check_output(["git", "-C", repo, "show", f"{REV}:{path}"]) for path in DOCS}


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--upstream", type=Path)
    opt, rest = parser.parse_known_args()
    if not opt.upstream and not {"-h", "--help"}.intersection(rest):
        parser.error("Pass --upstream PATH to a local full clone of anthropics/rattle")
    docs = handbook(opt.upstream) if opt.upstream else {}
    if docs and generate.manifest(docs) != json.loads((HERE / "guide.json").read_bytes()):
        raise SystemExit("Unexpected upstream source")
    prepare = generate.prepare

    def with_docs(*args):
        task = prepare(*args)
        for name, data in docs.items():
            dest = task[1] / "upstream-guide" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            dest.chmod(0o400)
        return task

    generate.prompt = prompt
    generate.prepare = with_docs
    sys.argv[1:] = rest
    generate.main()


if __name__ == "__main__":
    main()
