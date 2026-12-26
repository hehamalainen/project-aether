"""Apply the fault manifest to one copy of the receipt program."""
from pathlib import Path
import argparse
import json
import shutil

HERE = Path(__file__).resolve().parent
PORT = HERE / "port"
FAULTS = [
    ("match prefixes", "    a == b\n", "    if a.len() < b.len() { a == &b[..a.len()] } else { a == b }\n"),
    ("prefer last inclusion", "hit.0 == 0 && contains_id", "contains_id"),
    ("ignore inclusion if active", "if made_it_in {", "if made_it_in && status > 2 {"),
    ("choose first history row", "hit = (ordinal, is_current", "hit = (1, is_current"),
    ("ignore current sequence", "same_id(head, row) && seq == n", "same_id(head, row)"),
    ("claim every batch", "    snapshot\n", "    true\n"),
    ("forget gate errors", "(gate.3 == 3 || gate.3 == 5)", "gate.3 == 3"),
    ("mask a failure", "if failed {\n        return 2;", "if failed {\n        return 1;"),
    ("ignore archived errors", "state == 3 || state == 5", "state == 3"),
    ("accept nonmembers", "if !contains_id(&attempt.0, target) {", "if false {"),
    ("ignore direct assignment", "if attempt.1 && !same_id(&attempt.2, target) {", "if false {"),
    ("drop discarded gate failures", "gate_failure(gates, target) || archived(attempts, target)",
     "gate_failure(gates, target)"),
    ("trust stale canonical bit", "(current, recorded)", "(recorded, recorded)"),
    ("overwrite raw canonical bit", "(current, recorded)", "(current, current)"),
]


def challenge(source, index):
    if not 1 <= index <= len(FAULTS):
        raise ValueError(index)
    name, before, after = FAULTS[index - 1]
    if source.count(before) != 1 or before == after:
        raise ValueError("ambiguous change " + name)
    return source.replace(before, after)


def paired():
    ref = HERE.parent / "decisions/formal-repair/challenge.json"
    cases = json.loads(ref.read_bytes())
    if [m["change"] for m in cases[1:]] != [f[0] for f in FAULTS]:
        raise ValueError("changed reference faults")
    return cases[1:]


def generate(root):
    paired()
    root.mkdir(exist_ok=False, parents=True)
    for i, (name, _, _) in enumerate(FAULTS, 1):
        tree = root / f"fault{i:02}"
        shutil.copytree(PORT, tree)
        f = tree / "src/main.rt"
        f.write_text(challenge(f.read_text(), i))
        print(i, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args().out)
