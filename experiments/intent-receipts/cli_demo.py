"""Ask the real Aether CLI about one proposal before and after a retry.

Requires the PostgreSQL server and CLI built from a repaired public package.
All repositories, files, authentication and databases are local and disposable.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "promotion"))
sys.path.insert(0, str(HERE / "measurement"))
from protocol import check, compact, digest, submission  # noqa: E402
from runtime import database, serve, sql  # noqa: E402


def ask(cli, env, repo, proposal):
    args = [cli, "receipt", "--repo", repo, "--proposal-id", proposal]

    def read(*extra):
        return sp.check_output([*args, *extra], cwd=env["HOME"], env=env, timeout=30)

    short = json.loads(read("--json"))
    expanded = json.loads(read("--json", "--evidence"))
    detail = expanded.pop("evidence")
    check(short == expanded, "changing projection changed the answer")
    return short, detail, read().decode().strip()


def demonstrate(server, cli, home, url, api, env):
    opener = build_opener(ProxyHandler({}))

    def submit(path, body):
        req = Request(api + path, data=compact(body).encode(), headers={
            "Content-Type": "application/json", "X-Aether-Token": env["AETHER_API_TOKEN"],
        })
        try:
            with opener.open(req, timeout=30) as reply:
                return reply.status, json.loads(reply.read())
        except HTTPError as exc:
            with exc:
                return exc.code, {}

    repo = submit("/repos", {"name": "receipt-demo"})[1]["id"]
    check(re.fullmatch(r"repo_[a-zA-Z0-9]+", repo), "invalid repository")
    root = "/repos/" + repo
    # Install the gate before submit populates the scalar repository cache.
    # Only the disposable input file changes between attempts.
    gate = {"name": "candidate-check", "required": True,
            "command": 'test -f "$HOME/ready" || { echo missing-fixture >&2; exit 1; }'}
    sql(url, f"""UPDATE aether_repositories SET crdt_enabled=FALSE, gate_config='{compact([gate])}'
                WHERE id='{repo}'""")
    pid = submit(root + "/proposals", submission("first", "demo"))[1]["proposal_id"]
    result = {"server_sha256": digest(server.read_bytes()), "cli_sha256": digest(cli.read_bytes())}

    def query(step, expected):
        before = sql(url, f"SELECT head_sequence FROM aether_repositories WHERE id='{repo}'")
        short, full, text = ask(cli, env, repo, pid)
        after = sql(url, f"SELECT head_sequence FROM aether_repositories WHERE id='{repo}'")
        check(before == after and short["repo_id"] == repo and short["proposal_id"] == pid,
              "lookup changed head or subject")
        check(short["made_it_in"] is bool(expected), "wrong decision")
        if expected:
            check(short["revision"]["head_sequence"] == expected, "wrong historical revision")
        else:
            check("gate" in compact(short["reason"]).lower(), "missing gate explanation")
        check("missing-fixture" in compact(full), "lost failed gate output")
        result[step] = {"response": short, "head": int(after), "cli": text,
                        "earlier_failure_available": True}

    denied = submit(root + "/promotions", {"proposal_ids": [pid]})
    check(denied[0] == 400 or not denied[1].get("success", True), "expected required gate to block")
    query("denied", None)
    (home / "ready").touch(exist_ok=False)
    retry = submit(root + "/promotions", {"proposal_ids": [pid]})
    check(retry[0] == 200 and retry[1].get("success"), f"retry failed with HTTP {retry[0]}")
    query("accepted", 1)
    next_id = submit(root + "/proposals", submission("next", "demo"))[1]["proposal_id"]
    later = submit(root + "/promotions", {"proposal_ids": [next_id]})
    check(later[0] == 200 and later[1].get("success"), f"advance failed with HTTP {later[0]}")
    query("later", 1)
    check(result["later"]["head"] == 2, "wrong final revision")
    return result


def demo(build):
    server = (build / "server-pg").resolve(strict=True)
    cli = (build / "cli").resolve(strict=True)
    token = secrets.token_hex(24)
    with tempfile.TemporaryDirectory() as d:
        home = Path(d).resolve()
        env = {"HOME": str(home), "PATH": os.defpath, "AETHER_API_TOKEN": token,
               "AETHER_PG_LOOPBACK": "1", "NO_PROXY": "127.0.0.1,localhost"}
        with database(home) as url, serve(server, home, url, env) as api:
            return demonstrate(server, cli, home, url, api, dict(env, AETHER_SERVER_URL=api))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", required=True, type=Path)
    p.add_argument("--out", type=Path, help="New file to preserve the compact results")
    opt = p.parse_args()
    res = demo(opt.build)
    for step in ("denied", "accepted", "later"):
        print("\n", step, "(repository at revision", str(res[step]["head"]) + ")")
        print(res[step]["cli"])
    if opt.out:
        with opt.out.open("x") as f:
            json.dump(res, f, sort_keys=True, indent=2)
            f.write("\n")
