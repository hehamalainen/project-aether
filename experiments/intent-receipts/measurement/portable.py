"""Derive path-neutral delivery archives without overwriting original observations."""

from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

from audit import encoding
from protocol import check, compact, digest

# Match only paths created by the disposable collector, inside snapshot rows.
PREFIX = re.compile(
    r'("storage_path":")(/(?:[\w.-]+/)+)(?=ae-lab-[a-z0-9_]{8}/\.aether/aether_storage/'
    r'repo_[a-zA-Z0-9]+/snapshots/snap_[a-zA-Z0-9]+")'
)
URI = "fixture://lab/"


def portable(source: bytes, enc) -> tuple[bytes, int]:
    trace = json.loads(gzip.decompress(source))
    replacements = 0
    for run in trace["runs"]:
        for repo in run["repos"].values():
            for event in repo["events"]:
                if event["kind"] != "lookup":
                    continue
                observations = event["visible"][0].get("observations", {})
                for key in ("direct", "expanded"):
                    if key not in observations:
                        continue
                    response = observations[key]
                    original = response["body"]
                    neutral, n = PREFIX.subn(lambda m: m[1] + URI, original)
                    if n:
                        check(len(enc.encode_ordinary(original)) == len(enc.encode_ordinary(neutral)),
                              "optional evidence token count would change")
                        response["body"] = neutral
                        replacements += n
    if not replacements:
        return source, 0
    body = compact(trace).encode()
    return gzip.compress(body, mtime=0), replacements


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", type=Path)
    p.add_argument("--out", type=Path, required=True, help="a new, separate directory")
    args = p.parse_args()
    args.out.mkdir(parents=True)
    records = json.loads((args.batch / "index.json").read_text())
    enc = encoding()
    for entry in records:
        if entry["status"] != "ok":
            continue
        name = entry["file"]
        check(name == Path(name).name and name.endswith(".json.gz"), "invalid batch filename")
        src = (args.batch / name).read_bytes()
        check(entry["sha256"] == digest(src), "capture drift")
        data, n = portable(src, enc)
        if n:
            entry["original_sha256"] = entry["sha256"]
            entry["sha256"] = digest(data)
            entry["snapshot_roots_replaced"] = n
            entry["replacement_uri"] = URI
            print(name, n, "snapshot roots replaced. Optional evidence token counts unchanged.")
        with (args.out / name).open("xb") as f:
            f.write(data)
    (args.out / "index.json").write_text(json.dumps(records, indent=2) + "\n")


if __name__ == "__main__":
    main()
