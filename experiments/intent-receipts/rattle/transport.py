"""Trusted local transport for the lab. Prefer direct execution on x86-64 Linux.

On the test Mac a Linux VM sees one private directory. Only an application
with a checked build can be registered there. A content digest chooses it.
This transport is an experimental tool on one trusted host, not a network API.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess as sp
import sys
import tempfile
import time
import traceback


def data(path):
    return json.loads(path.read_bytes())


def wait_for(folder, name, seconds):
    end = time.monotonic() + seconds
    while not (folder / name).is_file():
        if time.monotonic() >= end:
            raise TimeoutError("No VM response to " + folder.name)
        time.sleep(0.01)
    response = data(folder / name)
    if response.get("ok") is not True:
        raise RuntimeError(response.get("error", "failed request"))


def send(queue, mode, binary="", blob=b"", app=None):
    if not (queue / "ready").is_file():
        raise RuntimeError("The private VM worker is not running")
    req = queue / ("q_" + secrets.token_hex(16))
    req.mkdir(mode=0o700)
    if mode == "build":
        shutil.copytree(app, req / "port")
    else:
        (req / "input").write_bytes(blob)
    (req / "request").write_text(json.dumps({"mode": mode, "binary": binary}))
    (req / "request").replace(queue / "pending" / req.name)
    wait_for(req, "finished", 3700 if mode == "build" else 125)
    return req


def guest(queue, upstream, cache, bazel, compiler):
    import native
    queue.mkdir(mode=0o700, exist_ok=True)
    ready = queue / "ready"
    pending = queue / "pending"
    pending.mkdir(mode=0o700, exist_ok=True)
    if ready.exists() or any(pending.iterdir()):
        raise ValueError("use a new queue")
    with tempfile.TemporaryDirectory() as working:
        directory = Path(working)
        registered = {}
        ready.write_text("receipt trial\n")
        print("Serving a local x86-64 receipt trial", flush=True)
        try:
            while not (queue / "stop").exists():
                for path in pending.glob("q_*"):
                    box = queue / path.name
                    if path.resolve() != path or not path.is_file() or box.resolve() != box:
                        raise ValueError("redirected request")
                    path.rename(box / "received")
                    try:
                        request = data(box / "received")
                        if request["mode"] == "build":
                            report = native.build(box / "port", box / "checks", upstream, cache, bazel, compiler)
                            if report["exit"] == 0:
                                key = report["outputs"]["receipt"]
                                dest = directory / key
                                if key not in registered:
                                    shutil.copyfile(box / "checks/receipt", dest)
                                    dest.chmod(0o700)
                                native.require(native.digest(dest) == key, "changed executable")
                                registered[key] = dest
                            print(box.name, "build", report["exit"], flush=True)
                        elif request["mode"] == "execute":
                            binary = registered[request["binary"]]
                            raw = (box / "input").read_bytes()
                            native.require(native.digest(binary) == request["binary"], "executable digest mismatch")
                            result = sp.run([binary], input=raw, stdout=sp.PIPE, stderr=sp.PIPE,
                                            timeout=110, env={}, cwd=directory)
                            native.require(result.returncode == 0, "Rattle exited " + str(result.returncode))
                            (box / "output").write_bytes(result.stdout)
                        else:
                            raise ValueError("unknown request")
                        reply = {"ok": True}
                    except Exception as exc:
                        traceback.print_exc()
                        reply = {"ok": False, "error": str(exc)}
                    (box / "response").write_text(json.dumps(reply))
                    (box / "response").replace(box / "finished")
                time.sleep(0.02)
        finally:
            ready.unlink(missing_ok=True)


def build(config, port, out):
    import native
    if "queue" in config:
        native.sources(port)
        request = send(Path(config["queue"]), "build", app=port)
        shutil.copytree(request / "checks", out)
        report = data(out / "build.json")
    else:
        report = native.build(port, out, Path(config["upstream"]), Path(config["cache"]),
                              Path(config["bazel"]), config["compiler"])
    if report["exit"] == 0:
        return native.result(port, out, config["compiler"])
    return report


def install(config, checked, dest):
    """Install the checked ELF directly, or proxy it across the Mac's private mount."""
    import native
    dest.mkdir(parents=True, exist_ok=True)
    program = dest / "receipt-engine"
    if "queue" in config:
        py = os.fsencode(sys.executable)
        native.require(b"\n" not in py and b" " not in py, "use a Python path without whitespace")
        native.write(dest / "receipt-engine.json", {
            "queue": config["queue"], "binary": native.digest(checked / "receipt"),
        })
        program.write_bytes(b"#!" + py + b" -I\n" + Path(__file__).read_bytes())
    else:
        shutil.copyfile(checked / "receipt", program)
        native.require(native.digest(program) == native.digest(checked / "receipt"), "copy failed")
    program.chmod(0o700)
    return program


def main():
    if Path(__file__).name == "receipt-engine":
        config = data(Path(__file__).with_name("receipt-engine.json"))
        req = send(Path(config["queue"]), "execute", config["binary"], sys.stdin.buffer.read())
        sys.stdout.buffer.write((req / "output").read_bytes())
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import native
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--bazel", type=Path, required=True)
    parser.add_argument("--compiler-sha256", default=native.COMPILER)
    opt = parser.parse_args()
    guest(opt.queue.resolve(), opt.upstream.resolve(), opt.cache.resolve(), opt.bazel.resolve(),
          opt.compiler_sha256)


if __name__ == "__main__":
    main()
