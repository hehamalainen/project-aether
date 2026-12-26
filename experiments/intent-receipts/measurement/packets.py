"""Export shuffled, unlabeled questions for separate reading. No provider calls."""

from __future__ import annotations

import argparse
import gzip
import json
import random
from pathlib import Path

from protocol import check, compact, digest

QUESTIONS = {
    "attempt": ("Was my proposal included in this attempt? Give its revision if included, "
                "otherwise the reason if shown. State what you cannot tell."),
    "lookup": ("Has my proposal reached a revision in this repository? Give that revision, "
               "or its status and reason if shown. State what you cannot tell."),
}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("captures", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=1907)
    args = p.parse_args()
    pairs = []
    for path in args.captures:
        data = path.read_bytes()
        archive = digest(data)
        for run in json.loads(gzip.decompress(data))["runs"]:
            if run["round"] == 0:
                continue
            for repo in run["repos"].values():
                for e in repo["events"]:
                    if e["kind"] not in QUESTIONS:
                        continue
                    for target in e["targets"]:
                        packet = {"question": QUESTIONS[e["kind"]], "proposal_id": run["ids"][target],
                                  "outputs": [reply["body"] for reply in e["visible"]]}
                        key = [archive, run["profile"], run["round"], e["kind"], e["label"], target]
                        pairs.append((packet, key))
    check(len(pairs) > 0, "No packets")
    random.Random(args.seed).shuffle(pairs)
    args.out.mkdir()
    with (args.out / "questions.jsonl").open("x") as questions, (args.out / "key.jsonl").open("x") as key:
        for i, (q, k) in enumerate(pairs):
            print(compact({"n": i, **q}), file=questions)
            print(compact({"n": i, "source": k}), file=key)


if __name__ == "__main__":
    main()
