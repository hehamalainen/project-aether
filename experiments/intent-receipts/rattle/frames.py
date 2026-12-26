"""Recheck the instrumented service's actual request and result pairs."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
import struct
import tempfile

import cases
import check
import native


class Request(BytesIO):
    def exact(self, n):
        native.require(0 <= n <= len(self.getbuffer()), "bad length")
        data = self.read(n)
        native.require(len(data) == n, "truncated frame")
        return data

    def byte(self):
        return self.exact(1)[0]

    def word(self):
        return struct.unpack("<Q", self.exact(8))[0]

    def blob(self):
        return self.exact(self.word())

    def flag(self):
        n = self.byte()
        native.require(n < 2, "not a flag")
        return bool(n)

    def maybe(self):
        present, data = self.flag(), self.blob()
        native.require(present or not data, "nonempty absent value")
        return data if present else None

    def many(self, item):
        count = self.word()
        native.require(count <= len(self.getbuffer()), "bad list")
        return [item() for _ in range(count)]

    def row(self):
        return self.many(self.blob), self.many(self.blob), self.blob(), self.word()

    def gate(self):
        return self.maybe(), self.flag(), self.byte()

    def attempt(self):
        return self.many(self.blob), self.maybe(), self.blob()

    def decode(self, *, ignore_sequence=False):
        opcode = self.byte()
        if opcode == 2:
            head = (self.maybe(), self.word())
            row = (self.blob(), self.word())
            current = head[0] == row[0] if ignore_sequence else head == row
            expected = bytes([current, self.flag()])
            name = "head_flags"
        elif opcode == 1:
            args = (self.blob(), self.byte(), self.byte(), self.flag(), self.maybe(), self.word(),
                    self.many(self.row), self.many(self.gate), self.many(self.attempt))
            raw, expected = cases.record(*args)
            ordinal, = struct.unpack_from("<Q", expected)
            if ignore_sequence and ordinal:
                current = args[4] == args[6][ordinal - 1][2]
                expected = expected[:8] + bytes([current]) + expected[9:]
            native.require(raw == self.getvalue(), "non-canonical request")
            name = "receipt"
        else:
            raise ValueError("unexpected opcode")
        native.require(not self.read(1), "trailing bytes")
        return name, expected


def capture(trial):
    pairs = sorted(((p / "input").read_bytes().hex(), (p / "output").read_bytes().hex())
                   for p in (trial / "instrumented/frames").iterdir())
    raw = json.dumps(pairs, separators=(",", ":")).encode()
    file = trial / "observations/frames.json.gz"
    with file.open("xb") as f:
        f.write(gzip.compress(raw, mtime=0))
    return file


def verify(file, core=None, program=None):
    with gzip.open(file, "rb") as f:
        raw = f.read(48 * 1024 * 1024)
        native.require(not f.read(1), "oversized trace")
    frames = [(bytes.fromhex(a), bytes.fromhex(b)) for a, b in json.loads(raw)]
    count = Counter()
    for data, actual in frames:
        name, expected = Request(data).decode()
        native.require(expected == actual, "mismatched captured response")
        count[name] += 1
    native.require(set(count) == {"head_flags", "receipt"}, "incomplete capture")
    payload, expected = (b"".join(v) for v in zip(*frames, strict=True))
    report = {"calls": len(frames), "distinct_requests": len({f[0] for f in frames}),
              "counts": dict(count), "input_sha256": cases.sha(payload), "output_sha256": cases.sha(expected)}
    if core:
        native.require(native.digest(core) == check.PIN, "wrong Rust core")
        with tempfile.TemporaryDirectory() as d:
            rust = cases.reference(Path(d).resolve(), core)
            report["rust_sha256"] = cases.check_run(rust, payload, expected)
    if program:
        report["rattle_sha256"] = cases.check_run(program, payload, expected)
    return report


def process(trial):
    result = verify(capture(trial), trial / "product/src" / check.CORE,
                    trial / "product/receipt-engine")
    native.write(trial / "observations/frames.json", result)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trial", type=Path, required=True)
    opt = cli.parse_args()
    process(opt.trial.resolve())
