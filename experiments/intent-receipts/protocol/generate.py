"""Materialize pristine workspaces from Git. Running models requires explicit --live."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

BASE = "545c0ab361c03fb5bc5a5f239eded6123025560b"
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ARMS = ("codex-verified", "google-conventional", "google-verified", "codex-conventional")
ROOTS = ("AGENTS.md", "pyproject.toml", "aether-rs")
GOOGLE_MODEL = "gemini-4-neon-high"


def digest(data):
    return sha256(data).hexdigest()


def write(path, data):
    tmp = path.with_suffix(".writing")
    tmp.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def git(*args):
    return subprocess.check_output(["git", "-C", REPO, *args])


def initial_files():
    files = {}
    listing = git("ls-tree", "-r", "-z", BASE, "--", *ROOTS)
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, name = record.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError("unexpected file type")
        files[name.decode()] = git("cat-file", "blob", oid.decode())
    return files


def read(name):
    return (HERE / name).read_text(encoding="utf-8").strip()


def prompt(arm, files):
    provider, method = arm.split("-")
    listing = "\n".join(sorted(files))
    return (
        read("common.txt").format(
            intent=read("intent.txt"),
            method=read(method + ".txt"),
            environment=read(provider + ".txt").format(listing=listing),
        )
        + "\n"
    )


def manifest(files):
    return {name: digest(data) for name, data in sorted(files.items())}


def current_source(site):
    paths = {}
    for folder, dirs, names in os.walk(site / "aether-rs", followlinks=False):
        dirs[:] = [d for d in dirs if d not in ("target", ".git")]
        for n in names:
            path = Path(folder) / n
            if path.is_file() and not path.is_symlink():
                paths[str(path.relative_to(site))] = path.read_bytes()
    return paths


def prepare(root, arm, files):
    home = root / arm
    site = home / "checkout"
    site.mkdir(parents=True)
    for name, data in files.items():
        dest = site / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    text = prompt(arm, files)
    (home / "prompt.txt").write_text(text, encoding="utf-8")
    status = dict(
        arm=arm,
        base=BASE,
        prompt_sha256=digest(text.encode()),
        source_list_sha256=digest((root / "inputs.json").read_bytes()),
        intent_sha256=digest((HERE / "intent.txt").read_bytes()),
    )
    write(home / "status.json", status)
    return home, site, status, text


def execute(task, files, opt):
    home, site, status, text = task
    name = status["arm"]
    google = name.startswith("google-")
    if google:
        cmd = [
            opt.agy,
            "--mode",
            "accept-edits",
            "--model",
            opt.google_model,
            "--output-format",
            "stream-json",
            "--disable-slash-commands",
            "--print-timeout",
            f"{opt.timeout}s",
            "-p",
            text,
        ]
    else:
        cmd = [
            opt.codex,
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--sandbox",
            "workspace-write",
            "--disable",
            "multi_agent",
            "--disable",
            "apps",
            "--disable",
            "plugins",
            "--json",
            "--output-last-message",
            str(home / "answer.txt"),
        ]
        if opt.codex_model:
            cmd.extend(["--model", opt.codex_model])
        cmd.append("-")
    env = dict(os.environ)
    env.update(
        CARGO_TARGET_DIR=str(site / "target"),
        CARGO_INCREMENTAL="0",
        CARGO_PROFILE_DEV_DEBUG="0",
        CARGO_PROFILE_TEST_DEBUG="0",
        CARGO_NET_OFFLINE="true",
        PYTHONDONTWRITEBYTECODE="1",
    )
    for key in (
        "DATABASE_URL",
        "AETHER_DB_PATH",
        "AETHER_SERVER_URL",
        "AETHER_API_TOKEN",
        "CODEX",
        "AGY",
        "AETHER_TOOLS",
        "work",
        "aether",
        "rs",
        "scripts",
        "data",
        "previous",
        "ruff",
        "v",
        "PYTHONPATH",
        "TIKTOKEN_CACHE_DIR",
    ):
        env.pop(key, None)
    if "AETHER_VERUS" in env:
        env["AETHER_VERUS"] = str(Path(env["AETHER_VERUS"]).resolve())
    status["cli_version"] = subprocess.check_output([cmd[0], "--version"], text=True).strip()
    status["requested_model"] = opt.google_model if google else opt.codex_model or "CLI default"
    status["start"] = time.time()
    write(home / "status.json", status)
    plan = site / "PLAN.md"
    original = {k: v for k, v in files.items() if k.startswith("aether-rs/")}
    print(name, "starting", flush=True)
    with (home / "events.jsonl").open("xb") as out, (home / "stderr.log").open("xb") as err:
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=site,
            stdin=subprocess.PIPE,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        if not google:
            proc.stdin.write(text.encode())
        proc.stdin.close()
        while True:
            if "plan_at" not in status and plan.is_file() and not plan.is_symlink():
                data = plan.read_bytes()
                if data:
                    (home / "first-plan.md").write_bytes(data)
                    status.update(
                        plan_at=time.time(),
                        plan_sha256=digest(data),
                        rust_unchanged_at_capture=current_source(site) == original,
                    )
                    write(home / "status.json", status)
                    print(name, "captured first plan", flush=True)
            if proc.poll() is not None:
                break
            if time.time() - status["start"] > opt.timeout + 15:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                status["timed_out"] = True
                break
            time.sleep(0.25)
    log = (home / "events.jsonl").read_bytes()
    status.update(end=time.time(), exit=proc.returncode, events_sha256=digest(log))
    try:
        records = [json.loads(line) for line in log.splitlines() if line.strip()]
        terminal = records[-1]
        if google:
            info = terminal["result"]
            status["terminal"] = info["status"]
            status["usage"] = info["usage"]
            status["session_hash"] = digest(info["conversation_id"].encode())
            (home / "answer.txt").write_text(info.get("response") or "", encoding="utf-8")
        else:
            status["terminal"] = terminal["type"]
            status["usage"] = terminal["usage"]
            status["session_hash"] = digest(records[0]["thread_id"].encode())
    except (ValueError, KeyError, TypeError, IndexError):
        status["incomplete_record"] = True
    after = current_source(site)
    changes = {
        n: digest(after[n]) if n in after else None
        for n in sorted(set(original) | set(after))
        if original.get(n) != after.get(n)
    }
    write(home / "changes.json", changes)
    status["source_changes"] = len(changes)
    status["plan_preserved"] = (
        plan.is_file()
        and not plan.is_symlink()
        and digest(plan.read_bytes()) == status.get("plan_sha256")
    )
    write(home / "status.json", status)
    print(name, status.get("terminal"), len(changes), "changed files", flush=True)
    return (
        status.get("terminal") in ("SUCCESS", "turn.completed")
        and proc.returncode == 0
        and bool(changes)
        and status["plan_preserved"]
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--out", type=Path, required=True, help="New directory outside your Git checkout"
    )
    cli.add_argument("--arm", action="append", choices=ARMS)
    cli.add_argument(
        "--live", action="store_true", help="Run metered model sessions with editor access"
    )
    cli.add_argument("--timeout", type=int, default=1800)
    cli.add_argument("--codex", default=os.environ.get("CODEX", "codex"))
    cli.add_argument("--agy", default=os.environ.get("AGY", "agy"))
    cli.add_argument("--google-model", default=GOOGLE_MODEL)
    cli.add_argument("--codex-model")
    opt = cli.parse_args()
    arms = opt.arm or ARMS
    if len(set(arms)) != len(arms) or opt.timeout <= 0:
        cli.error("Use a positive timeout and unique arms")
    root = opt.out.resolve()
    if root.is_relative_to(REPO) or (Path.home() / "Library") in root.parents or "CloudDocs" in str(root):
        cli.error("Use a separate, local directory")
    if opt.live:
        for name in arms:
            if not shutil.which(opt.agy if name.startswith("google-") else opt.codex):
                cli.error("Provider CLI missing for " + name)
    os.umask(0o077)
    files = initial_files()
    root.mkdir(exist_ok=False, parents=True)
    write(root / "inputs.json", manifest(files))
    tasks = [prepare(root, name, files) for name in arms]
    if not opt.live:
        print("Prepared", len(tasks), "isolated workspaces. No model calls.")
        return
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        results = list(pool.map(lambda task: execute(task, files, opt), tasks))
    if not all(results):
        raise SystemExit("At least one initial attempt was incomplete. Keep its artifacts.")


if __name__ == "__main__":
    main()
