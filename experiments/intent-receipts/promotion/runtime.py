"""Disposable, socket-only PostgreSQL and a loopback Aether server for a local run."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.parse import quote
import urllib.request


def postgres_env() -> dict[str, str]:
    # In particular ignore PGHOST, PGSERVICE and the caller's connection settings.
    return {k: v for k, v in os.environ.items() if not k.startswith("PG")}


def sql(url: str, statement: str) -> str:
    return subprocess.check_output(
        ["psql", "-XAtw", "-v", "ON_ERROR_STOP=1", "-d", url, "-c", statement],
        text=True, env=postgres_env(),
    ).strip()


@contextmanager
def database(home: Path):
    # A short directory is necessary for Unix socket length limits on macOS.
    with tempfile.TemporaryDirectory(prefix="ae-", dir="/tmp") as name:
        socket_path = Path(name).resolve()
        data = home / "data"
        ctl = ["pg_ctl", "-D", data, "-w"]
        env = postgres_env()
        with (home / "init.log").open("wb") as log:
            subprocess.run(
                ["initdb", "-D", data, "-U", "aether", "--auth-local=trust",
                 "--auth-host=reject", "--encoding=UTF8", "--locale=C"],
                check=True, stdout=log, env=env,
            )
        subprocess.run(
            [*ctl, "-l", home / "pg.log", "-o", f"-h '' -k {socket_path}", "start"],
            check=True, env=env,
        )
        try:
            yield f"postgresql://aether@localhost/postgres?host={quote(str(socket_path), safe='')}"
        finally:
            subprocess.run([*ctl, "-m", "fast", "stop"], check=True, env=env)


@contextmanager
def serve(server: Path, home: Path, url: str, settings: dict[str, str]):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    api = f"http://127.0.0.1:{port}/v1"
    with (home / "server.log").open("ab") as log:
        proc = subprocess.Popen(
            [server], cwd=home, stdout=log, stderr=log,
            env={
                **settings, "HOME": str(home), "DATABASE_URL": url, "DATABASE_MAX_CONNECTIONS": "12",
                "PORT": str(port), "AETHER_HOST": "127.0.0.1", "RUST_LOG": "server=warn",
            },
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError("server exited\n" + (home / "server.log").read_text()[-2000:])
                try:
                    with opener.open(api + "/health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Aether did not become ready")
            yield api
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)
