"""Seal, preflight, promote and replay one trusted local Aether Rust bundle."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gate  # noqa: E402
from gate import encode, hashes, load_files, put, read, require, sha, state_hash, write  # noqa: E402

GATE = (
    'exec /usr/bin/env -i PATH="$PATH" HOME="$HOME" CARGO_HOME="$CARGO_HOME" '
    'CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 '
    'CARGO_PROFILE_DEV_DEBUG=0 CARGO_TARGET_DIR="$CARGO_TARGET_DIR" '
    'AETHER_SNAPSHOT_ID="$AETHER_SNAPSHOT_ID" AETHER_TOOLS="$AETHER_TOOLS" '
    'AETHER_VERUS_RUSTUP_HOME="$AETHER_VERUS_RUSTUP_HOME" '
    'AETHER_BUNDLE_VERUS="$AETHER_BUNDLE_VERUS" '
    '"$AETHER_BUNDLE_PYTHON" -I -B "$AETHER_BUNDLE_SCRIPT" '
    '"$AETHER_BUNDLE_RUN" "$AETHER_BUNDLE_BINDING"'
)


def token(value: str) -> str:
    require(re.fullmatch(r"[a-zA-Z0-9_-]+", value), "invalid identifier")
    return value


def prepare(args: argparse.Namespace) -> None:
    run = args.run
    spec = read(args.spec)
    require(set(spec) <= {"paths", "entry", "required", "commands", "context", "agent_id"},
            "unexpected handoff property")
    paths = sorted(spec["paths"])
    require(2 <= len(paths) <= 128 and len(set(p.lower() for p in paths)) == len(paths),
            "expected unique package paths")
    require(spec["entry"].endswith(".rs") and spec["entry"] in paths, "proof entry must be supplied")
    require(spec["required"] and all(n.startswith("candidate::") for n in spec["required"]),
            "required functions must use the candidate:: prefix")
    require(spec["commands"] and all(isinstance(c, list) and c and
            all(isinstance(v, str) and not Path(v).is_absolute() for v in c)
            for c in spec["commands"]), "expected portable test command arrays")
    files = load_files(args.author, paths)
    require(all("\0" not in v.decode("utf-8") for v in files.values()), "binary package")
    baseline = load_files(args.base, [p for p in paths if (args.base / p).is_file()])
    require(baseline and baseline != files, "need a nonempty baseline and a change")
    context = set()
    for name in spec.get("context", ["aether-rs"]):
        require(gate.valid(name), "context must be project-relative")
        root = args.base / name
        require(root.exists() and root.resolve() == root, f"invalid context {name}")
        for path in ([root] if root.is_file() else root.rglob("*")):
            key = path.relative_to(args.base)
            if path.is_file() and not any(part in {"target", "__pycache__"} or part.startswith(".")
                                          for part in key.parts):
                context.add(str(key))
    support = load_files(args.base, sorted(context - set(paths)))
    intent = args.intent.read_bytes()
    require(intent.strip(), "empty intent")
    policy = {
        "version": 1, "intent": sha(intent), "gate": sha((HERE / "gate.py").read_bytes()),
        "server": sha(args.server.read_bytes()), "verifier": gate.identity(args.verus),
        "baseline": hashes(baseline), "candidate": hashes(files), "context": hashes(support),
        "entry": spec["entry"], "required": spec["required"], "commands": spec["commands"],
        "agent_id": spec.get("agent_id", "authors"),
    }
    run.mkdir(parents=True, exist_ok=False)
    (run / "intent.txt").write_bytes(intent)
    for sub, content in [("context", support), ("baseline", baseline), ("candidate", files)]:
        put(run / sub, content)
    write(run / "plan.json", policy)
    print("sealed", sha((run / "plan.json").read_bytes()), len(files), "files")


def load(run: Path, phase: str, folder: str | None = None) -> dict[str, bytes]:
    expected = read(run / "plan.json")[phase]
    files = load_files(run / (folder or phase), expected)
    require(hashes(files) == expected, f"changed {phase} files")
    return files


def broken(files: dict[str, bytes], policy: dict) -> dict[str, bytes]:
    entry = policy["entry"]
    return {**files, entry: files[entry] + gate.NEGATIVE}


def proof_failed(folder: Path) -> bool:
    call = read(folder / "invocation.json")
    raw = (folder / "verus.json").read_bytes()
    report = json.loads(raw)
    result = report["verification-results"]
    return (call["exit"] != 0 and call["report"] == sha(raw)
            and result["success"] is False and result["errors"] > 0
            and "candidate::aether_reject_false" in report["func-details"]
            and b"assertion failed" in (folder / "verus.stderr").read_bytes())


def environment(args: argparse.Namespace) -> dict[str, str]:
    rust = Path(subprocess.check_output(["rustup", "which", "rustc"], text=True).strip()).parent
    target = os.environ.get("CARGO_TARGET_DIR", str(args.run.parent / "cargo-target"))
    sibling = args.verus.parents[1] / "rustup"
    verus_home = os.environ.get("AETHER_VERUS_RUSTUP_HOME", str(
        sibling if sibling.is_dir() else os.environ.get("RUSTUP_HOME", Path.home() / ".rustup")))
    return {
        "PATH": os.pathsep.join([str(rust), str(Path(sys.executable).parent),
                                 str(Path(shutil.which("rustup")).parent), *os.defpath.split(os.pathsep)]),
        "CARGO_HOME": os.environ.get("CARGO_HOME", str(Path.home() / ".cargo")),
        "CARGO_TARGET_DIR": str(Path(target).resolve()), "CARGO_NET_OFFLINE": "true",
        "CARGO_INCREMENTAL": "0", "CARGO_PROFILE_TEST_DEBUG": "0", "CARGO_PROFILE_DEV_DEBUG": "0",
        "AETHER_VERUS_RUSTUP_HOME": verus_home,
        "AETHER_BUNDLE_VERUS": str(args.verus), "AETHER_TOOLS": str(args.verus.parents[1]),
        "AETHER_BUNDLE_SCRIPT": str(HERE / "gate.py"), "AETHER_BUNDLE_PYTHON": sys.executable,
        "AETHER_BUNDLE_RUN": str(args.run), "AETHER_BUNDLE_PLAN": str(args.run / "plan.json"),
        "AETHER_BUNDLE_BINDING": sha((args.run / "plan.json").read_bytes()),
        "AETHER_BUNDLE_AUDIT": str(args.run / "audit"), "AETHER_BUNDLE_GATE": GATE,
    }


def recheck(args: argparse.Namespace) -> None:
    run = args.run
    policy = read(run / "plan.json")
    binding = sha((run / "plan.json").read_bytes())
    if args.action == "replay":
        from evidence import inspect
        inspect(run)
        files = load(run, "candidate", "canonical")
    else:
        files = load(run, "candidate")
    with tempfile.TemporaryDirectory(prefix="recheck-") as tmp:
        root = Path(tmp).resolve()
        env = environment(args)
        env["HOME"] = str(root)
        for label, content in [("negative", broken(files, policy)), ("positive", files)]:
            work = root / label
            work.mkdir()
            env["AETHER_SNAPSHOT_ID"] = "snap_" + secrets.token_hex(6)
            listing = hashes(content)
            put(work, content)
            write(work / ".aether_crdt_state.json", {})
            write(work / ".aether_snapshot_manifest.json", {
                "mode": "full", "repo_id": "offline", "snapshot_id": env["AETHER_SNAPSHOT_ID"],
                "file_count": len(content), "changed_paths": list(content),
                "total_bytes": sum(map(len, content.values())), "content_hash": state_hash(listing),
            })
            # Use a private report directory. Rechecking must leave original evidence intact.
            copy = root / ("archive-" + label)
            copy.mkdir()
            for name in ("intent.txt", "plan.json"):
                (copy / name).write_bytes((run / name).read_bytes())
            put(copy / "context", load_files(run / "context", policy["context"]))
            (copy / "audit").mkdir()
            env["AETHER_BUNDLE_RUN"] = str(copy)
            attempt = subprocess.run(["/bin/sh", "-c", GATE], cwd=work, env=env, capture_output=True)
            folder = copy / "audit" / env["AETHER_SNAPSHOT_ID"]
            if label == "negative":
                require(attempt.returncode != 0 and proof_failed(folder), "expected failed assertion")
                print("false assertion rejected by Verus")
            else:
                if attempt.returncode != 0:
                    for log in sorted(folder.glob("*.stderr")) + sorted(folder.glob("*.stdout")):
                        print(log.name, log.read_text(errors="replace")[-2000:], file=sys.stderr)
                    raise RuntimeError(attempt.stderr.decode(errors="replace")[-2000:])
                receipt = json.loads(attempt.stdout)
                require(receipt["phase"] == "feature" and receipt["binding"] == binding
                        and receipt["files"] == listing, "unexpected gate receipt")
                print(args.action, "verified", receipt["proof"]["verified"], "functions and",
                      len(policy["commands"]), "test commands", flush=True)


class Api:
    def __init__(self, run: Path, key: str):
        self.home = run / "http"
        self.home.mkdir()
        self.key = key
        self.records: list[dict] = []
        self.root = ""
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, label: str, path: str, body: dict | None = None, expected: int = 200,
             auth: bool = True) -> dict:
        data = encode(body) if body is not None else None
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["X-Aether-Token"] = self.key
        request = urllib.request.Request(self.root + path, data=data, headers=headers)
        try:
            response = self.opener.open(request, timeout=630)
        except HTTPError as exc:
            response = exc
        with response:
            status = response.getcode()
            raw = response.read()
        token(label)
        (self.home / f"{label}.response").write_bytes(raw)
        if data is not None:
            (self.home / f"{label}.request").write_bytes(data)
        self.records.append({"label": label, "path": path, "status": status, "method": request.get_method(),
                             "sent": len(data or b""), "received": len(raw), "response_sha256": sha(raw),
                             "request_sha256": sha(data or b"")})
        write(self.home / "traffic.json", self.records)
        require(status == expected, f"{label} HTTP {status}, expected {expected} {raw[:300]!r}")
        return json.loads(raw) if status == 200 and raw else {}


def payload(agent: str, head: dict, binding: str, files: dict[str, bytes]) -> dict:
    return {"agent_id": agent, "base_head_id": head["head_id"] or None,
            "base_head_sequence": head["sequence"], "binding": binding,
            "files": {p: data.decode() for p, data in files.items()}}


def audit(url: str, repo: str, run: Path) -> None:
    from runtime import sql
    repo = token(repo)
    rows = json.loads(sql(url, f"""
    SELECT json_build_object(
        'repo', (SELECT json_build_object('id',id,'head',head_id,'sequence',head_sequence,
              'binding',description,'policy',proof_policy,'auto',auto_promote,'crdt',crdt_enabled,
              'config',gate_config::json) FROM aether_repositories WHERE id='{repo}'),
        'heads', (SELECT json_agg(h ORDER BY h.sequence) FROM aether_heads h WHERE repo_id='{repo}'),
        'promotions', (SELECT json_agg(m ORDER BY m.to_head_sequence)
             FROM aether_promotions m WHERE repo_id='{repo}'),
        'snapshots', (SELECT json_agg(to_jsonb(s)-'storage_path' ORDER BY s.head_sequence)
             FROM aether_snapshots s WHERE repo_id='{repo}'),
        'gates', (SELECT json_agg(g ORDER BY g.started_at) FROM aether_gate_results g WHERE repo_id='{repo}'),
        'proposals', (SELECT json_agg(json_build_object('id',id,'head',base_head_id,
             'sequence',base_head_sequence,'actor',source_agent_id,'path',affected_paths::json,
             'digest',encode(sha256(convert_to(change_content,'UTF8')),'hex'),'status',status,
             'binding',task_id,'type',change_type) ORDER BY submitted_at)
             FROM aether_proposals WHERE repo_id='{repo}'))"""))
    write(run / "postgres.json", rows)


def promote(args: argparse.Namespace) -> None:
    from runtime import database, serve, sql
    from evidence import inspect

    run = args.run
    policy = read(run / "plan.json")
    require(sha(args.server.read_bytes()) == policy["server"], "changed server")
    baseline = load(run, "baseline")
    candidate = load(run, "candidate")
    (run / "audit").mkdir()
    env = environment(args)
    binding = env["AETHER_BUNDLE_BINDING"]
    key = secrets.token_hex(32)
    env["AETHER_API_TOKEN"] = key
    client = Api(run, key)
    call = client.call
    with tempfile.TemporaryDirectory(prefix="server-", dir=run) as tmp:
        home = Path(tmp)
        with database(home) as url:
            # Even a trusted operator installing a zero-exit gate without a
            # receipt cannot commit a snapshot. Use a distinct disposable repo.
            corrupt = {**env, "AETHER_BUNDLE_GATE": "printf '{}'"}
            with serve(args.server, home, url, corrupt) as api:
                client.root = api
                decoy = token(call("invalid-create", "/repos", {"name": "missing-receipt"})["id"])
                root = "/repos/" + decoy
                empty = call("invalid-empty", root + "/head")
                failed = call("invalid-receipt", root + "/verified-bundle", payload("fixture", empty, binding, baseline))
                require(failed["success"] is False and failed["evidence"]["bundle-verus"] == "PASS"
                        and call("invalid-after", root + "/head") == empty, "missing receipt accepted")
                require(sql(url, f"SELECT count(*) FROM aether_promotions WHERE repo_id='{decoy}'") == "0",
                        "missing receipt wrote a promotion")
            with serve(args.server, home, url, env) as api:
                client.root = api
                repo = token(call("create", "/repos", {"name": "verified-bundle"})["id"])
                root = "/repos/" + repo
                endpoint = root + "/verified-bundle"
                empty = call("empty", root + "/head")
                first = call("baseline", endpoint, payload("baseline", empty, binding, baseline))
                require(first["success"], "baseline rejected")
                head = call("base-head", root + "/head")
                item = payload(policy["agent_id"], head, binding, candidate)
                call("unauthorized", endpoint, item, 401, False)
                call("binding", endpoint, dict(item, binding="0" * 64), 403)
                call("stale", endpoint, dict(item, base_head_sequence=0, base_head_id=None), 409)
                call("force", endpoint, dict(item, force=True), 422)
                call("fake-receipt", endpoint, dict(item, verified=True), 422)
                missing = dict(item["files"])
                del missing[policy["entry"]]
                call("missing-proof", endpoint, dict(item, files=missing), 422)
                for direct in ("proposals", "promotions", "commit_promotion"):
                    call("blocked-" + direct, root + "/" + direct, {}, 405 if direct == "promotions" else 404)
                bad = payload("control", head, binding, broken(candidate, policy))
                call("false-proof", endpoint, bad, 400)
                require(call("after-refusals", root + "/head") == head, "refusal advanced the head")
                rejected = [d for d in (run / "audit").iterdir() if (d / "verus.json").is_file()]
                require(len(rejected) == 1 and proof_failed(rejected[0]), "expected genuine Verus rejection")
                print("negative controls passed", flush=True)
                decision = call("feature", endpoint, item)
                require(decision["success"], "feature rejected")
                final = call("feature-head", root + "/head")
                call("duplicate", endpoint, item, 409)
                require(call("after-duplicate", root + "/head") == final, "duplicate moved the head")
                print("automatically promoted", final["head_id"], flush=True)
            with serve(args.server, home, url, env) as api:
                client.root = api
                require(call("cold-head", root + "/head") == final, "cold head differs")
                for n, label, expected in [(1, "baseline", baseline), (2, "feature", candidate)]:
                    served = call("cold-" + label, root + f"/bundles/{n}")
                    files = {p: v.encode() for p, v in served["files"].items()}
                    require(files == expected, "retrieved files differ")
                    if n == 2:
                        put(run / "canonical", files)
                call("cold-promotions", root + "/promotions")
                audit(url, repo, run)
                inspect(run)
        print("restart and PostgreSQL evidence verified", flush=True)


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "preflight", "promote", "audit", "replay"])
    for name in ["run", "server", "verus", "base", "author", "spec", "intent"]:
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=name == "run")
    args = parser.parse_args()
    if args.action == "audit":
        from evidence import inspect
        inspect(args.run)
        print("evidence verified")
        return
    if not args.verus or (args.action in ("prepare", "promote") and not args.server):
        parser.error("--verus is required, and --server for prepare and promote")
    if args.action == "prepare":
        if not (args.base and args.author and args.spec and args.intent):
            parser.error("prepare needs --base --author --spec --intent")
        prepare(args)
    elif args.action == "promote":
        promote(args)
    else:
        recheck(args)


if __name__ == "__main__":
    main()
