"""Run one arm of the fixed external study and retain lossless HTTP transcripts."""

from __future__ import annotations

import argparse
import gzip
import importlib
import json
import platform
from pathlib import Path

from local import configure, laboratory, observe
from protocol import (
    BASE, PROFILES, ROUNDS, UNKNOWN, WORKLOAD, check, compact, digest, submission,
)


def exercise(home, sql, send, client, profile: str, index: int, deep: bool = False) -> dict:
    run = {"profile": profile, "round": index, "ids": {"unknown": UNKNOWN}, "repos": {}}
    ids = run["ids"]
    work = WORKLOAD if not deep else {"deep": []}
    first = None
    for name, actions in work.items():
        prefix = f"{profile}-{index}-{name}"
        create = send("/v1/repos", {"name": prefix})
        check(create["status"] in (200, 201), "repository creation failed")
        repo = json.loads(create["body"])["id"]
        root = "/v1/repos/" + repo
        configure(sql, repo, profile, name == "gated")
        records = []
        run["repos"][name] = {"create": create, "events": records}
        if name == "history":
            first = repo
        if deep:
            actions = []
            for n in range(101):
                label = f"deep{n:03}"
                actions.extend([("submit", label), ("attempt", label, label)])
            actions.append(("lookup", "beyond_window", "deep000"))
        for kind, label, *targets in actions:
            event = {"kind": kind, "label": label, "targets": targets}
            records.append(event)
            if kind == "submit":
                response = send(root + "/proposals", submission(label, prefix))
                check(response["status"] == 201, f"{prefix} {label} submission failed")
                ids[label] = json.loads(response["body"])["proposal_id"]
                event["reply"] = response
                continue
            if kind == "attempt":
                reply, visible = client.attempt(send, root, [ids[t] for t in targets])
                event.update(reply=reply, visible=visible)
                if deep:
                    continue
            state = observe(home, sql, repo)
            event["state"] = state
            if kind == "lookup":
                event["visible"] = client.lookup(send, root, ids[targets[0]])
            else:
                event["full"] = client.evidence(send, root, reply)
                event["history"] = send(root + "/promotions")
            after = observe(home, sql, repo)
            event["after_read_sha256"] = digest(compact(after).encode())
            if state != after:
                event["changed_state"] = after
            if label == "foreign":
                event["origin"] = observe(home, sql, first)
    return run


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--server", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--client", choices=("reference", "candidate"), default="reference")
    p.add_argument("--smoke", action="store_true", help="one round per handler and no stress probe")
    args = p.parse_args()
    check(not args.output.exists(), "Use a fresh output file")
    client = importlib.import_module(args.client)
    binary = args.server.resolve(strict=True)
    metadata = {
        "reference_commit": BASE, "server_sha256": digest(binary.read_bytes()),
        "python": platform.python_version(), "client": args.client, "smoke": args.smoke,
        "files": {name: digest((Path(__file__).parent / name).read_bytes())
                  for name in ("PROTOCOL.md", "protocol.py", "collect.py", "local.py",
                               args.client + ".py")},
    }
    with laboratory(binary) as (home, sql, send):
        metadata["postgres"] = sql("SHOW server_version")
        runs = [exercise(home, sql, send, client, profile, i)
                for i in range(1, (1 if args.smoke else ROUNDS) + 1) for profile in PROFILES]
        if not args.smoke:
            runs.append(exercise(home, sql, send, client, "scalar", 0, deep=True))
    data = compact({"metadata": metadata, "runs": runs}).encode()
    archive = gzip.compress(data, mtime=0)
    with args.output.open("xb") as f:
        f.write(archive)
    print(f"{len(runs)} runs, {len(archive)} bytes, SHA-256 {digest(archive)}")


if __name__ == "__main__":
    main()
