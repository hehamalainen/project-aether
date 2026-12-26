"""Repeat retry_probe with a fresh Aether process after each SQL configuration change.

Keep the exact scoring, inputs, subjects, denials, order and comparisons from the
first probe. The collector field identifies the original protocol and analyzer.
The activation field binds this version of the process and database driver.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import gzip
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlparse

import retry_probe as probe
from local import observe
from protocol import PROFILES, check, compact, digest, submission

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent.parent / "promotion"))
from runtime import database, serve, sql  # noqa: E402


@contextmanager
def process(server, home, url):
    with serve(server, home, url, {"PATH": os.defpath}) as api:
        port = urlparse(api).port

        def send(path, payload=None):
            body = compact(payload).encode() if payload is not None else None
            client = HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                client.request("POST" if body else "GET", path, body, {"Content-Type": "application/json"})
                reply = client.getresponse()
                return {"path": path, "request": payload, "headers": {},
                        "status": reply.status, "body": reply.read().decode("utf-8")}
            finally:
                client.close()

        yield send


def trial(server, home, url, profile):
    def execute(statement):
        return sql(url, statement)

    prefix = "probe-" + profile
    with process(server, home, url) as send:
        created = send("/v1/repos", {"name": prefix})
        repo = json.loads(created["body"])["id"]
        root = "/v1/repos/" + repo
        probe.install(execute, repo, profile, None)
        inputs = {}
        ids = {}
        for tag in (*probe.LABELS, "advance"):
            inputs[tag] = send(root + "/proposals", submission(tag, prefix))
            check(inputs[tag]["status"] == 201, "unexpected submission status")
            ids[tag] = json.loads(inputs[tag]["body"])["proposal_id"]
    phases = []
    for step in probe.STEPS:
        tag = step.split("-")[-1]
        probe.install(execute, repo, profile, tag if step.startswith("deny") else None)
        with process(server, home, url) as send:
            attempt = send(root + "/promotions", {"proposal_ids": [ids[tag]]})
            before = observe(home, execute, repo)
            reads = {}
            for key in probe.LABELS:
                route = root + "/proposals/" + ids[key] + "/receipt"
                reads[key] = {"short": send(route), "full": send(route + "/evidence")}
            after = observe(home, execute, repo)
            phases.append({"step": step, "reply": attempt, "before": before,
                           "after": digest(compact(after).encode()), "reads": reads})
    return {"created": created, "profile": profile, "ids": ids, "inputs": inputs, "steps": phases}


def collect(server):
    with tempfile.TemporaryDirectory(prefix="ae-lab-", dir="/tmp") as directory:
        home = Path(directory).resolve()
        with database(home) as url:
            runs = [trial(server, home, url, profile) for profile in PROFILES]
    data = compact({"server_sha256": digest(server.read_bytes()),
                    "collector": digest(Path(probe.__file__).read_bytes()),
                    "activation": digest(HERE.read_bytes()), "runs": runs})
    data = re.sub(r"/(?:[\w.-]+/)*ae-lab-[a-z0-9_]{8}/\.aether/", "fixture://probe/", data)
    return gzip.compress(data.encode(), mtime=0)


def report(folder):
    for f in folder.glob("*.json.gz"):
        data = json.loads(gzip.decompress(f.read_bytes()))
        check(data["activation"] == digest(HERE.read_bytes()), "different activation protocol")
    return probe.report(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("binaries", nargs="*", help="NAME=SERVER. Omit to replay stored captures")
    parser.add_argument("--out", type=Path, help="Write the JSON summary to a new file")
    args = parser.parse_args()
    if args.binaries:
        args.folder.mkdir(exist_ok=False, parents=True)
    for entry in args.binaries:
        label, path = entry.split("=", 1)
        check(re.fullmatch(r"[a-z0-9-]+", label), "invalid variant label")
        with (args.folder / f"{label}.json.gz").open("xb") as f:
            f.write(collect(Path(path).resolve(strict=True)))
    result = json.dumps(report(args.folder), indent=2, sort_keys=True)
    if args.out:
        with args.out.open("x") as f:
            f.write(result + "\n")
    else:
        print(result)


if __name__ == "__main__":
    main()
