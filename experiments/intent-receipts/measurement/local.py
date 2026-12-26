"""Private PostgreSQL and Aether lifecycle. Uses the public binary without patches."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote

from protocol import GATE, check, compact


@contextmanager
def laboratory(binary: Path):
    # A short path avoids the small Unix socket pathname limit on macOS.
    with tempfile.TemporaryDirectory(prefix="ae-lab-", dir="/tmp") as tmp:
        home = Path(tmp).resolve()
        data = home / "pg"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env["HOME"] = str(home)
        env["LC_ALL"] = "C"
        sp.run(
            ["initdb", "-D", data, "-U", "aether", "--auth-local=trust",
             "--auth-host=reject", "--encoding=UTF8", "--locale=C"],
            env=env, stdout=sp.DEVNULL, check=True,
        )
        ctl = ["pg_ctl", "-D", data, "-w"]
        url = "postgresql://aether@localhost/postgres?host=" + quote(str(home), safe="")

        def sql(statement: str) -> str:
            return sp.check_output(
                ["psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-d", url, "-c", statement],
                text=True, env=env, timeout=30,
            ).strip()

        try:
            sp.run([*ctl, "-l", home / "pg.log", "-o", f"-h '' -k {home}", "start"],
                   env=env, check=True, stdout=sp.DEVNULL)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            settings = {
                "HOME": str(home), "PATH": os.defpath, "RUST_LOG": "server=warn",
                "DATABASE_URL": url, "DATABASE_MAX_CONNECTIONS": "8",
                "AETHER_HOST": "127.0.0.1", "PORT": str(port),
            }

            def send(path: str, payload: dict | None = None, headers: dict | None = None) -> dict:
                conn = HTTPConnection("127.0.0.1", port, timeout=30)
                body = compact(payload) if payload is not None else None
                method = "POST" if body is not None else "GET"
                try:
                    conn.request(method, path, body.encode() if body else None,
                                 {"Content-Type": "application/json", **(headers or {})})
                    response = conn.getresponse()
                    return {"path": path, "request": payload, "headers": headers or {},
                            "status": response.status, "body": response.read().decode("utf-8")}
                finally:
                    conn.close()

            with (home / "server.log").open("wb") as log:
                proc = sp.Popen([binary], cwd=home, env=settings, stdout=log, stderr=log)
                try:
                    for _ in range(300):
                        check(proc.poll() is None, "Aether exited on startup")
                        try:
                            if send("/v1/health")["status"] == 200:
                                break
                        except OSError:
                            pass
                        time.sleep(0.05)
                    else:
                        raise TimeoutError("Aether startup")
                    yield home, sql, send
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=10)
                        except sp.TimeoutExpired:
                            proc.kill()
                            proc.wait()
        except BaseException:
            for name in ("server.log", "pg.log"):
                if (home / name).is_file():
                    print((home / name).read_text(errors="replace")[-1400:])
            raise
        finally:
            if (data / "postmaster.pid").exists():
                sp.run([*ctl, "-m", "fast", "stop"], env=env, check=True, stdout=sp.DEVNULL)


def configure(sql, repo: str, profile: str, gated: bool) -> None:
    check(re.fullmatch(r"repo_[a-zA-Z0-9]+", repo) is not None, "unexpected repo ID")
    config = compact([GATE] if gated else [])
    sql(f"""UPDATE aether_repositories SET crdt_enabled={profile == 'crdt'},
            gate_config='{config}' WHERE id='{repo}'""")


def observe(home: Path, sql, repo: str) -> dict:
    """Independent repository-scoped SQL facts, plus the files reached via each head."""
    check(re.fullmatch(r"repo_[a-zA-Z0-9]+", repo) is not None, "unexpected repo ID")
    raw = sql(f"""
    SELECT json_build_object(
      'head', r.head_id, 'sequence', r.head_sequence, 'crdt', r.crdt_enabled,
      'proposals', ARRAY(SELECT json_build_array(id,status)
        FROM aether_proposals WHERE repo_id=r.id ORDER BY id),
      'counts', json_build_array(
        (SELECT count(*) FROM aether_heads WHERE repo_id=r.id),
        (SELECT count(*) FROM aether_promotions WHERE repo_id=r.id),
        (SELECT count(*) FROM aether_snapshots WHERE repo_id=r.id)),
      'versions', ARRAY(SELECT json_build_object(
        'promotion', p.id, 'parent', p.from_head_sequence, 'sequence', h.sequence,
        'head', h.id, 'snapshot', s.id, 'hash', s.content_hash,
        'included', p.included_proposals::json, 'excluded', p.excluded_proposals::json,
        'evidence', p.evidence::json, 'score', p.final_score, 'policy', p.policy_score)
        FROM aether_promotions p JOIN aether_heads h ON h.promotion_id=p.id
          AND h.repo_id=p.repo_id AND h.sequence=p.to_head_sequence AND h.id=p.to_head_id
        JOIN aether_snapshots s ON s.id=h.snapshot_id AND s.repo_id=h.repo_id
          AND s.head_sequence=h.sequence
        WHERE p.repo_id=r.id ORDER BY h.sequence),
      'events', ARRAY(SELECT json_build_array(proposal_id,event_type,event_reason)
        FROM aether_system_metric_events WHERE repo_id=r.id
        ORDER BY proposal_id,event_type,event_reason),
      'gates', ARRAY(SELECT json_build_array(gate_name,status,exit_code)
        FROM aether_gate_results WHERE repo_id=r.id ORDER BY gate_name,status,exit_code))
    FROM aether_repositories r WHERE r.id='{repo}'
    """)
    result = json.loads(raw)
    for version in result["versions"]:
        snapshot = version["snapshot"]
        check(re.fullmatch(r"snap_[a-zA-Z0-9]+", snapshot) is not None, "unexpected snapshot")
        root = home / ".aether" / "aether_storage" / repo / "snapshots" / snapshot
        check(root.is_dir(), "missing snapshot")
        version["files"] = {
            p.name: p.read_bytes().decode("utf-8") for p in sorted(root.glob("*.txt"))
            if p.is_file() and not p.is_symlink()
        }
    log = home / "gate.log"
    result["gate_failures"] = len(log.read_text().splitlines()) if log.exists() else 0
    return result
