"""Submit the sequence bug with a new seal and an unchanged Verus reference."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
from types import SimpleNamespace
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "promotion")]

import candidate  # noqa: E402
import challenge  # noqa: E402
import drift  # noqa: E402
import gate  # noqa: E402
import native  # noqa: E402
import run as controller  # noqa: E402
from runtime import database, serve  # noqa: E402

FAULT = 5
MAIN = "aether_rattle/port/src/main.rt"


def evidence(run, positive, *, both=False):
    read, require = gate.read, gate.require
    plan = read(run / "plan.json")
    reference = read(positive / "plan.json")
    actual, expected = plan["candidate"], reference["candidate"]
    require(actual.keys() == expected.keys() and
            {k for k in actual if actual[k] != expected[k]} == ({MAIN, drift.SPEC} if both else {MAIN}), "unexpected changed files")
    good = controller.load(positive, "candidate")
    bad = controller.load(run, "candidate")
    require(bad[MAIN].decode() == challenge.mutate.challenge(good[MAIN].decode(), FAULT), "unexpected fault")
    if both:
        require(bad[drift.SPEC].decode() == drift.change(good[drift.SPEC].decode()), "different definition")
    require({**plan, "candidate": expected} == reference, "different controller or policy")
    db = read(run / "postgres.json")
    http = run / "http"
    records = read(http / "traffic.json")
    statuses = {"create": 200, "empty": 200, "baseline": 200, "before": 200,
                "fault": 400, "after": 200, "restart": 200}
    require([r["label"] for r in records] == list(statuses), "unexpected calls")
    for r in records:
        name = r["label"]
        body = (http / (name + ".response")).read_bytes()
        sent = (http / (name + ".request")).read_bytes() if r["method"] == "POST" else b""
        require(len(sent) == r["sent"] and gate.sha(sent) == r["request_sha256"]
                and len(body) == r["received"] and gate.sha(body) == r["response_sha256"]
                and r["status"] == statuses[name], "HTTP evidence mismatch")
    before = read(http / "before.response")
    binding = native.digest(run / "plan.json")
    require(read(http / "fault.request") == controller.payload(plan["agent_id"], before, binding, bad),
            "unexpected submitted candidate")
    require(before == read(http / "after.response") == read(http / "restart.response")
            and before["sequence"] == db["repo"]["sequence"] == 1
            and before["head_id"] == db["repo"]["head"] and db["repo"]["binding"] == binding
            and len(db["promotions"]) == len(db["heads"]) == 1, "bad submission changed the head")
    audits = list((run / "audit").glob("*/checks.json"))
    require(len(audits) == 1, "expected exactly one application check")
    audit = audits[0].parent
    inv = read(audit / "invocation.json")
    require(inv["exit"] == 0 and inv["report"] == native.digest(audit / "verus.json")
            and inv["input"] == actual[plan["entry"]] and inv["toolchain"] == plan["verifier"],
            "Verus reference not accepted")
    verified = gate.check_report(read(audit / "verus.json"), plan["required"])
    checks = read(audits[0])
    stdout = audit / "test-0.stdout"
    stderr = audit / "test-0.stderr"
    require(len(checks) == 1 and checks[0]["exit"] != 0
            and checks[0]["argv"] == candidate.COMMAND and checks[0]["stdout"] == native.digest(stdout)
            and checks[0]["stderr"] == native.digest(stderr)
            and read(audit / "decision.json")["error"] == "test command 0 failed", "wrong gate")
    if both:
        report = read(run.parent / "changed/build.json")
        failed = drift.audit(run.parent, report, stderr.read_text())
    else:
        report = read(stdout)["build"]
        failed = challenge.classify(stderr.read_text(), report["exit"], challenge.FUNCTIONS[FAULT - 1])
        require(failed["result"] == "proof rejected", "not a Rattle proof failure")
    require(report["files"] == native.sources(run / "candidate/aether_rattle/port")
            and report["bazel"] == native.BAZEL and report["command"] == native.options(),
            "different Rattle sources or build options")
    return {"change": challenge.mutate.FAULTS[FAULT - 1][0], "verus": verified,
            "rattle": failed, "http": statuses["fault"], "revision_before": before["sequence"],
            "revision_after_restart": db["repo"]["sequence"], "promotions": len(db["promotions"])}


def submit(trial, verus, out, *, both=False):
    src = out / "input"
    candidate.assemble(src, fault=FAULT)
    if both:
        drift.run(out, native.read(trial.parent / "rattle-settings.json"))
    run = out / "run"
    args = SimpleNamespace(run=run, server=trial / "proof-server", verus=verus,
                           base=trial / "base", author=src / "source", spec=src / "handoff.json",
                           intent=candidate.KIT / "protocol/intent.txt")
    controller.prepare(args)
    policy = gate.read(run / "plan.json")
    (run / "audit").mkdir()
    env = controller.environment(args)
    binding = env["AETHER_BUNDLE_BINDING"]
    env["AETHER_API_TOKEN"] = secrets.token_hex(32)
    client = controller.Api(run, env["AETHER_API_TOKEN"])
    call = client.call
    with tempfile.TemporaryDirectory(prefix="server-", dir=run) as tmp:
        home = Path(tmp)
        with database(home) as url:
            with serve(args.server, home, url, env) as api:
                client.root = api
                repo = controller.token(call("create", "/repos", {"name": "decline-rattle"})["id"])
                root = "/repos/" + repo
                endpoint = root + "/verified-bundle"
                empty = call("empty", root + "/head")
                first = controller.payload("baseline", empty, binding, controller.load(run, "baseline"))
                gate.require(call("baseline", endpoint, first)["success"], "baseline rejected")
                head = call("before", root + "/head")
                fault = controller.payload(policy["agent_id"], head, binding, controller.load(run, "candidate"))
                call("fault", endpoint, fault, 400)
                call("after", root + "/head")
            with serve(args.server, home, url, env) as api:
                client.root = api
                call("restart", root + "/head")
                controller.audit(url, repo, run)
    summary = evidence(run, trial / "run", both=both)
    native.write(out / "summary.json", summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("promotion", "verus", "out"):
        cli.add_argument("--" + key, type=lambda s: Path(s).resolve(), required=True)
    cli.add_argument("--change-spec", action="store_true")
    opt = cli.parse_args()
    submit(opt.promotion, opt.verus, opt.out, both=opt.change_spec)
