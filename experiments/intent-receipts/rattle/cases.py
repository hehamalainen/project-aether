"""Independent finite comparison inputs for the two receipt implementations."""
from __future__ import annotations

import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import shutil
import struct
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parent
LIMITS = (-(2**63), -1, 0, 1, 2**63 - 1)
IDS = (b"", b"p", b"p0", b"p\0", "ä".encode(), "a\u0308".encode(), b"\xff")
MASK = (1 << 64) - 1


def sha(data):
    return hashlib.sha256(data).hexdigest()


def word(n):
    return struct.pack("<Q", n & MASK)


def blob(b):
    return word(len(b)) + b


def optional(b):
    return bytes([b is not None]) + blob(b or b"")


def group(seq, encode):
    return word(len(seq)) + b"".join(encode(item) for item in seq)


def row(p):
    inc, exc, head, n = p
    return group(inc, blob) + group(exc, blob) + blob(head) + word(n)


def gate(g):
    who, snapshot, state = g
    return optional(who) + bytes([snapshot, state])


def attempt(a):
    members, owner, states = a
    return group(members, blob) + optional(owner) + blob(bytes(states))


def record(t, s, r, conflict, head, seq, rows, gates, past):
    # This producer encodes observations, including contradictory histories.
    request = (b"\x01" + blob(t) + bytes([s, r, conflict]) + optional(head) + word(seq)
               + group(rows, row) + group(gates, gate) + group(past, attempt))
    hit = next((i for i, p in enumerate(rows, 1) if t in p[0]), 0)
    if hit:
        return request, word(hit) + bytes([(head, seq) == rows[hit - 1][2:], 1, 0])
    failed_now = any(st in (3, 5) and (o == t if o is not None else m) for o, m, st in gates)
    archive = any(t in members and o in (None, t) and {3, 5}.intersection(statuses)
                  for members, o, statuses in past)
    active = s in (0, 1, 2)
    excluded = any(t in p[1] for p in rows)
    # Priority table from SPEC.md. The status can stay pending after a failed gate.
    if s == 3:
        why = 9
    elif s == 6:
        why = 4 if conflict else 5
    elif s == 5:
        why = 6
    elif s == 4 and r == 1:
        why = 3
    elif (s == 4 and r == 0) or failed_now or archive:
        why = 2
    elif excluded:
        why = 8
    elif active:
        why = 1
    else:
        why = 7
    return request, word(0) + bytes([0, 2 if active else 3, why])


def families():
    t, other, h = b"p", b"p0", b"h"
    miss = ([other], [], b"old", 0)
    deny = ([], [other, t], b"old", 0)
    admit = ([other, t], [], h, 1)
    later = ([t], [], b"later", 2)
    histories = [[], [miss], [deny], [admit], [miss, admit], [deny, admit, later],
                 [admit, ([other], [t], b"later", 2)], [([t, t], [t], h, 1)]]
    heads = [(None, 1), (h, 1), (h, 2), (b"h2", 1), (b"later", 2)]
    gates = [[], [(None, False, 3)], [(None, True, 3)], [(other, True, 5)],
             [(t, False, 5)], [(t, True, 2)], [(t, False, 3)],
             [(other, False, 3), (None, True, 4), (t, False, 5)]]
    archive = [[], [([t], None, [])], [([other], t, [3])], [([t], other, [5])],
               [([t], None, [0, 1, 2, 4])], [([t], None, [5])], [([other, t], t, [3])],
               [([other], None, [3]), ([t], t, [2, 5])]]
    for s, r, f, rows, (head, seq), gs, attempts in product(
            range(7), range(3), (False, True), histories, heads, gates, archive):
        yield "matrix", record(t, s, r, f, head, seq, rows, gs, attempts)
    for t, name, n in product(IDS, IDS, LIMITS):
        # The same bytes must mean the same thing for every source of evidence.
        for rows, gs, runs in (
            ([([name], [], name, n)], [], []),
            ([([], [name], name, n)], [], []),
            ([], [(name, True, 3)], []),
            ([], [], [([name], t, [5])]),
            ([], [], [([t], name, [3])]),
        ):
            yield "ids", record(t, 1, 2, False, t, n, rows, gs, runs)
    for size in (1, 2, 100, 101, 257, 1024):
        for chosen in (0, size // 2, size - 1, None):
            rows = [([t] if i == chosen else [other], [], h, i + 1) for i in range(size)]
            yield "long", record(t, 6, 2, True, h, size, rows, [], [])
    for head, name, seq, n, flag in product((None, *IDS), IDS, LIMITS, LIMITS, (0, 1)):
        request = b"\x02" + optional(head) + word(seq) + blob(name) + word(n) + bytes([flag])
        yield "flags", (request, bytes([head == name and seq == n, flag]))


def vectors():
    counts = {}
    sent, expected = bytearray(), bytearray()
    for name, (payload, response) in families():
        counts[name] = counts.get(name, 0) + 1
        sent.extend(payload)
        expected.extend(response)
    meta = {"families": counts, "cases": sum(counts.values()), "input_bytes": len(sent),
            "output_bytes": len(expected), "input_sha256": sha(sent), "expected_sha256": sha(expected)}
    return bytes(sent), bytes(expected), meta


def reference(out, core, source=ROOT / "reference.rs"):
    target = out / "reference"
    shutil.copyfile(source, out / "reference.rs")
    shutil.copyfile(core, out / "receipt_core.rs")
    sp.run(["rustc", "--edition=2021", "-C", "overflow-checks=yes", "-O", "reference.rs",
            "-o", target], cwd=out, check=True)
    return target


def check_run(program, payload, expected):
    got = sp.run([program], input=payload, stdout=sp.PIPE, check=True, timeout=180).stdout
    if got != expected:
        first = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b),
                     min(len(got), len(expected)))
        raise ValueError(f"{program.name} disagrees at byte {first}, received {len(got)} bytes")
    return sha(got)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--rust-core", type=Path)
    parser.add_argument("--rattle", type=Path)
    args = parser.parse_args()
    sent, expected, report = vectors()
    if args.rust_core:
        rel = "aether-rs/crates/services/src/receipt_core.rs"
        pins = json.loads((ROOT.parent / "decisions/formal-repair/changes.json").read_bytes())
        if sha(args.rust_core.read_bytes()) != pins[rel]:
            raise ValueError("Expected the original repaired Rust decision source")
        with tempfile.TemporaryDirectory() as tmp:
            rust = reference(Path(tmp).resolve(), args.rust_core)
            report["rust_sha256"] = check_run(rust, sent, expected)
    if args.rattle:
        report["rattle_sha256"] = check_run(args.rattle.resolve(), sent, expected)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "input.bin").write_bytes(sent)
        (args.out / "expected.bin").write_bytes(expected)
        (args.out / "cases.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
