"""Independent, standard-library readback of stored outcomes. No tokenizer or servers.

Match decisions and stored content after removing generated IDs. Compare gate
explanations and records separately from lifecycle status. Keep all misses.
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import candidate
import reference
from protocol import BASE, WORKLOAD, check, compact, digest, facts, state_hash

HERE = Path(__file__).resolve().parent


def read_trace(path, client, server=None):
    data = json.loads(gzip.decompress(path.read_bytes()))
    meta = data["metadata"]
    check(meta["reference_commit"] == BASE and meta["client"] == client, "wrong capture")
    check(not meta["smoke"], "requires full experiment")
    if server:
        check(server == meta["server_sha256"], "unexpected binary")
    for name in ("PROTOCOL.md", "protocol.py", "collect.py", "local.py", client + ".py"):
        check(meta["files"][name] == digest((HERE / name).read_bytes()), name)
    check([(r["round"], r["profile"]) for r in data["runs"]] == [
        (i, backend) for i in [1, 2, 3] for backend in ["scalar", "crdt"]
    ] + [(0, "scalar")], "incomplete run set")
    return data["runs"]


def normalized(raw, labels):
    versions = raw["versions"]
    check(raw["counts"] == [len(versions)] * 3 and raw["sequence"] == len(versions), "count")
    check(raw["head"] == (versions[-1]["head"] if versions else None), "head")
    rows = []
    for i, v in enumerate(versions, 1):
        check((v["parent"], v["sequence"]) == (i - 1, i), "broken chain")
        check(state_hash(v["files"]) == v["hash"], "corrupt contents")
        rows.append([sorted(labels[x] for x in v[key]) for key in ("included", "excluded")]
                    + [v["hash"], v["score"], v["policy"]])
    return [rows, sorted((labels[pid], s) for pid, s in raw["proposals"])]


def failed_gate_records(obj):
    """Recognize a recorded gate row independently of the containing data structure."""
    if isinstance(obj, dict):
        if (obj.get("gate_name") == "deny-blocked-file" and obj.get("status") == "FAIL"
                and obj.get("exit_code") == 1):
            yield obj
        for item in obj.values():
            yield from failed_gate_records(item)
    elif isinstance(obj, list):
        for item in obj:
            yield from failed_gate_records(item)


def compare(path, client, server=None):
    trace = read_trace(path, client, server)
    states = []
    normal, unseen, older, gates = [], [], [], []
    who = candidate if client == "candidate" else reference
    for run in trace:
        deep = run["round"] == 0
        labels = {v: k for k, v in run["ids"].items()}
        check(set(run["repos"]) == ({"deep"} if deep else set(WORKLOAD)), "missing repository")
        for group, repo in sorted(run["repos"].items()):
            if not deep:
                check([(e["kind"], e["label"], *e["targets"]) for e in repo["events"]]
                      == WORKLOAD[group], "different workload")
            for event in repo["events"]:
                if "state" not in event:
                    if event["kind"] == "attempt":
                        check(deep and event["reply"]["status"] == 200, "history setup")
                    continue
                state = event["state"]
                check(event["after_read_sha256"] == digest(compact(state).encode()), "read changed state")
                states.append([run["profile"], run["round"], group, event["kind"], event["label"],
                               event["reply"]["status"] if event["kind"] == "attempt" else None,
                               normalized(state, labels)])
                if event["kind"] != "lookup":
                    continue
                pid = run["ids"][event["targets"][0]]
                recorded = dict(state["proposals"]).get(pid)
                included = [v for v in state["versions"] if pid in v["included"]]
                if included:
                    expected = facts(True, included[0]["sequence"])
                elif recorded is not None:
                    expected = facts(False, reason=recorded.lower())
                else:
                    expected = facts(None, reason="unknown")
                actual = who.read("lookup", pid, event["visible"])
                if deep:
                    check(len(state["versions"]) == 101 and expected == facts(True, 1), "history")
                    older.append(actual == expected)
                elif recorded is None:
                    unseen.append(actual == expected)
                else:
                    normal.append(actual == expected)
                if event["label"] == "gate" and client == "candidate":
                    reply = event["visible"][0]
                    check(state["gate_failures"] > 0, "no failed gate")
                    body = candidate.object_body(reply)
                    reason = compact(body.get("reason")).lower()
                    evidence = candidate.object_body(reply["observations"]["direct"])
                    gates.append(["gate" in reason and "fail" in reason,
                                  bool(list(failed_gate_records(evidence)))])
    check((len(normal), len(unseen), len(older)) == (66, 12, 1), "case count")
    return {
        "states_sha256": digest(compact(states).encode()),
        "correct_existing_of_66": sum(normal), "correct_unknown_of_12": sum(unseen),
        "first_revision_after_101": older[0],
        "gate_queries": len(gates), "mentions_gate_failure": sum(g[0] for g in gates),
        "explicit_failed_gate_record": sum(g[1] for g in gates),
    }


def run(baseline, batches, builds=None):
    base = compare(baseline, "reference")
    result = {"baseline": base}
    for folder in batches:
        seen = set()
        for row in json.loads((folder / "index.json").read_bytes()):
            name, client = row["arm"], row["client"]
            check(row["status"] == "ok" and (name, client) not in seen, "incomplete capture")
            check(Path(row["file"]).name == row["file"], "unsafe archive name")
            seen.add((name, client))
            f = folder / row["file"]
            check(digest(f.read_bytes()) == row["sha256"], "invalid archive " + name)
            server = json.loads((builds / (name + ".json")).read_bytes())["server_sha256"] if builds else None
            if name not in result:
                result[name] = {}
            check(client not in result[name], "duplicate variant")
            result[name][client] = compare(f, client, server)
    for name, pair in result.items():
        if name != "baseline":
            check(set(pair) == {"reference", "candidate"}, "incomplete pair")
            pair["matched_promotion_state"] = (
                base["states_sha256"] == pair["reference"]["states_sha256"]
                == pair["candidate"]["states_sha256"])
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("batches", nargs="+", type=Path)
    p.add_argument("--builds", type=Path)
    a = p.parse_args()
    print(json.dumps(run(a.baseline, a.batches, a.builds), sort_keys=True, indent=2))
