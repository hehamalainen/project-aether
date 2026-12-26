"""Test the behavior of the HTTP product with a missing or malformed receipt engine."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "measurement")]

import native  # noqa: E402
from local import configure, laboratory, observe  # noqa: E402
from protocol import check, submission  # noqa: E402


def verify(data):
    check(data["before"] == data["after"] and data["before"]["sequence"] == 1, "state changed")
    for mode in ("absent", "malformed"):
        check(500 <= data[mode]["status"] < 600, "unexpected response without a usable engine")
    body = json.loads(data["restored"]["body"])
    check(data["restored"]["status"] == 200 and body["made_it_in"] is True
          and body["revision"]["head_sequence"] == 1, "restored program did not answer")
    check(len({data[k]["path"] for k in ("absent", "malformed", "restored")}) == 1,
          "different questions")


def test(trial):
    product = trial / "product"
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d).resolve()
        server = folder / "server-pg"
        engine = folder / "receipt-engine"
        shutil.copy2(product / server.name, server)
        with laboratory(server) as (home, sql, send):
            new = send("/v1/repos", {"name": "unavailable-engine"})
            repo = json.loads(new["body"])["id"]
            root = "/v1/repos/" + repo
            configure(sql, repo, "scalar", False)
            proposal = send(root + "/proposals", submission("first", "boundary"))
            pid = json.loads(proposal["body"])["proposal_id"]
            promotion = send(root + "/promotions", {"proposal_ids": [pid]})
            check(promotion["status"] == 200 and json.loads(promotion["body"])["success"], "no promotion")
            route = root + "/proposals/" + pid + "/receipt"
            record = {"server": native.digest(server), "before": observe(home, sql, repo)}
            record["absent"] = send(route)
            # Correct length but no valid decision or reason. Exit successfully.
            engine.write_text("#!/bin/sh\ncat >/dev/null\nprintf '00000000000'\n")
            engine.chmod(0o700)
            record["malformed"] = send(route)
            for path in product.glob("receipt-engine*"):
                shutil.copy2(path, folder / path.name)
            record["restored"] = send(route)
            record["after"] = observe(home, sql, repo)
    native.write(trial / "observations/boundary.json", record)
    verify(record)
    print("Identical GET with engine absent, malformed, restored:",
          [record[k]["status"] for k in ("absent", "malformed", "restored")])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trial", type=Path, required=True)
    test(cli.parse_args().trial.resolve())
