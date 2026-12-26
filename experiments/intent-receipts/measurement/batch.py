"""Collect independent default and receipt runs for each named PostgreSQL binary."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from protocol import check, digest


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="a new directory")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("arms", nargs="+", metavar="NAME=SERVER", help="repeat once per built binary")
    args = p.parse_args()
    settings = {}
    for arg in args.arms:
        name, sep, path = arg.partition("=")
        check(sep and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name), "use NAME=SERVER")
        check(name not in settings, "duplicate arm")
        settings[name] = Path(path).resolve()
    args.out.mkdir(parents=True)
    records = []
    failed = False
    for name, binary in settings.items():
        for client in ("reference", "candidate"):
            output = args.out / f"{name}-{client}.json.gz"
            print(f"Collecting {name} {client}", flush=True)
            record = {"arm": name, "client": client, "file": output.name}
            if not binary.is_file():
                record["status"] = "missing_binary"
            else:
                cmd = [sys.executable, "-B", str(Path(__file__).with_name("collect.py")),
                       "--client", client, "--server", str(binary), "--output", str(output)]
                result = subprocess.run(cmd + (["--smoke"] if args.smoke else []), check=False)
                record["status"] = "ok" if result.returncode == 0 else "collection_failed"
                if result.returncode == 0:
                    record["sha256"] = digest(output.read_bytes())
            failed |= record["status"] != "ok"
            records.append(record)
            (args.out / "index.json").write_text(json.dumps(records, indent=2) + "\n")
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
