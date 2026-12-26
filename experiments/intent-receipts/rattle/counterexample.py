"""Replay both definitions on the exact bytes supplied to the Rattle control."""
from collections import Counter
import json
from pathlib import Path
import subprocess as sp

import cases
import drift
from frames import Request
from native import read, require


def explain(sample, program=None):
    msg, expected = drift.witness()
    _, changed = Request(msg).decode(ignore_sequence=True)
    require(expected == Request(msg).decode()[1] and msg.hex() == sample["request"]
            and expected.hex() == sample["reference"] and changed.hex() == sample["weaker"],
            "the recorded witness did not reproduce")
    count = Counter()
    sent, original, weaker = bytearray(), bytearray(), bytearray()
    for family, (payload, answer) in cases.families():
        name, result = Request(payload).decode(ignore_sequence=True)
        changed_offsets = [i for i, (x, y) in enumerate(zip(answer, result, strict=True)) if x != y]
        if changed_offsets:
            index = 0 if name == "head_flags" else 8
            require(changed_offsets == [index] and answer[index] == 0 and result[index] == 1,
                    "an unexpected field changed")
            count[family] += 1
        sent.extend(payload)
        original.extend(answer)
        weaker.extend(result)
    require(cases.sha(original) == sample["expected_sha256"]
            and cases.sha(weaker) == sample["observed_sha256"]
            and cases.sha(sent) == sample["vector_sha256"]
            and len(weaker) == sample["size"]
            and count.total() == sample["different_bytes"]
            and next(i for i, (x, y) in enumerate(zip(original, weaker, strict=True))
                     if x != y) == sample["first_mismatch"], "different drift result")
    if program:
        require(sp.check_output([program], input=msg, timeout=30) == changed, "witness changed")
        cases.check_run(program, bytes(sent), bytes(weaker))
    return dict(count)


if __name__ == "__main__":
    sample = read(Path(__file__).resolve().parent / "records/drift/difference.json")
    data = explain(sample)
    print("Repository head H at revision 2. Stored row H at revision 1.")
    print("Is the stored row current?")
    print("  Original rule (ID and sequence)   No")
    print("  Weaker rule   (ID alone)         Yes")
    print(sum(data.values()), "generated answers change, each only in the currentness bit.")
    print(json.dumps(data, sort_keys=True))
