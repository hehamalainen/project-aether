"""Verify the stored PostgreSQL chain, downloaded bytes and verifier records without a server."""

from __future__ import annotations

import json
from pathlib import Path

from gate import check_report, hashes, load_files, read, require, sha, state_hash
from run import GATE, broken, load, payload, proof_failed, token

REFUSALS = {
    "unauthorized": 401, "binding": 403, "stale": 409, "force": 422, "fake-receipt": 422,
    "missing-proof": 422, "blocked-proposals": 404, "blocked-promotions": 405,
    "blocked-commit_promotion": 404, "false-proof": 400, "duplicate": 409,
}


def traffic(run: Path) -> dict:
    http = run / "http"
    records = read(http / "traffic.json")
    responses = {}
    for item in records:
        name = token(item["label"])
        raw = (http / (name + ".response")).read_bytes()
        sent = (http / (name + ".request")).read_bytes() if item["method"] == "POST" else b""
        require(
            name not in responses and len(raw) == item["received"] and len(sent) == item["sent"]
            and sha(raw) == item["response_sha256"] and sha(sent) == item["request_sha256"]
            and item["status"] == REFUSALS.get(name, 200),
            "inconsistent HTTP record " + name,
        )
        responses[name] = json.loads(raw) if item["status"] == 200 else {}
    require(REFUSALS.keys() <= responses.keys(), "missing negative control")
    plan = read(run / "plan.json")
    binding = sha((run / "plan.json").read_bytes())
    baseline, candidate = load(run, "baseline"), load(run, "candidate")
    feature = payload(plan["agent_id"], responses["base-head"], binding, candidate)
    missing = dict(feature["files"])
    del missing[plan["entry"]]
    expected = {
        "baseline": payload("baseline", responses["empty"], binding, baseline),
        "invalid-receipt": payload("fixture", responses["invalid-empty"], binding, baseline),
        "feature": feature, "unauthorized": feature, "duplicate": feature,
        "binding": dict(feature, binding="0" * 64),
        "stale": dict(feature, base_head_sequence=0, base_head_id=None),
        "force": dict(feature, force=True), "fake-receipt": dict(feature, verified=True),
        "missing-proof": dict(feature, files=missing),
        "false-proof": payload("control", responses["base-head"], binding, broken(candidate, plan)),
    }
    by_name = {r["label"]: r for r in records}
    for name, body in expected.items():
        repo = responses["invalid-create" if name == "invalid-receipt" else "create"]["id"]
        require(by_name[name]["path"] == f"/repos/{repo}/verified-bundle"
                and by_name[name]["method"] == "POST"
                and read(http / (name + ".request")) == body, "wrong submission " + name)
    for endpoint in ("proposals", "promotions", "commit_promotion"):
        row = by_name["blocked-" + endpoint]
        require(row["method"] == "POST" and row["path"] == f"/repos/{responses['create']['id']}/{endpoint}",
                "missing direct-route control")
    require(responses["invalid-empty"] == responses["invalid-after"]
            and responses["invalid-receipt"]["success"] is False
            and responses["invalid-receipt"]["evidence"]["bundle-verus"] == "PASS",
            "expected rejection despite zero exit")
    require(responses["empty"]["sequence"] == 0
            and responses["after-refusals"] == responses["base-head"]
            and responses["feature-head"] == responses["after-duplicate"] == responses["cold-head"],
            "head moved after rejection or restart")
    return responses


def proof(folder: Path, receipt: dict, policy: dict) -> None:
    raw = (folder / "verus.json").read_bytes()
    checks_raw = (folder / "checks.json").read_bytes()
    invocation = read(folder / "invocation.json")
    count = check_report(json.loads(raw), policy["required"])
    entry = policy["entry"]
    require(receipt["entry"] == entry and receipt["verified"] == count
            and receipt["input"] == policy["candidate"][entry] == invocation["input"]
            and receipt["verifier"] == policy["verifier"] == invocation["toolchain"]
            and receipt["report"] == sha(raw) == invocation["report"]
            and receipt["checks"] == sha(checks_raw) and invocation["exit"] == 0
            and invocation["argv"] == ["verus", "--no-cheating", "--compile", "--output-json",
                                       "--crate-type=lib", "--crate-name", "candidate", "--edition=2021", entry],
            "proof mismatch")
    checks = json.loads(checks_raw)
    require([t["argv"] for t in checks] == policy["commands"] and checks, "wrong commands")
    for index, record in enumerate(checks):
        require(record["exit"] == 0 and all(
            sha((folder / f"test-{index}.{stream}").read_bytes()) == record[stream]
            for stream in ("stdout", "stderr")
        ), "test output mismatch")


def inspect(run: Path) -> None:
    results = traffic(run)
    plan = read(run / "plan.json")
    binding = sha((run / "plan.json").read_bytes())
    db = read(run / "postgres.json")
    repo = db["repo"]
    require(repo["binding"] == binding and repo["id"] == results["create"]["id"]
            and repo["head"] == results["feature-head"]["head_id"] and repo["sequence"] == 2
            and repo["auto"] is True and repo["crdt"] is False and repo["policy"] == "rust.bundle.v1"
            and repo["config"] == [{"name": "bundle-verus", "command": GATE,
                                   "order": 0, "required": True, "timeout_seconds": 600}],
            "wrong repository policy or head")
    require(sha((run / "intent.txt").read_bytes()) == plan["intent"]
            and hashes(load_files(run / "context", plan["context"])) == plan["context"],
            "changed intent or build context")
    require(all(len(db[k]) == 2 for k in ("heads", "snapshots", "promotions", "gates"))
            and results["cold-promotions"]["total"] == 2, "wrong revision count")
    require({p["id"] for p in results["cold-promotions"]["promotions"]}
            == {p["id"] for p in db["promotions"]}, "cold promotion history differs")
    proposals = {p["id"]: p for p in db["proposals"]}
    require(len(proposals) == len(db["proposals"]), "repeated proposal")
    parent = None
    committed = set()
    for i, label in enumerate(["baseline", "feature"]):
        data = load(run, "candidate" if i else "baseline")
        digest = hashes(data)
        state = state_hash(digest)
        current = results["feature-head" if i else "base-head"]
        response = results[label]
        fetched = results["cold-" + label]
        h, s, m = (db[key][i] for key in ("heads", "snapshots", "promotions"))
        gates = [g for g in db["gates"] if g["snapshot_id"] == s["id"]]
        require(len(gates) == 1, "wrong number of gates")
        g = gates[0]
        ids = json.loads(s["included_proposals"])
        evidence = json.loads(m["evidence"])
        require(evidence["bundle-verus"] == "PASS" and evidence["content_hash"] == state
                and int(evidence["file_count"]) == len(data), "wrong promotion evidence")
        require(
            response["success"] is True and response["evidence"]["bundle-verus"] == "PASS"
            and response["included_proposals"] == ids == json.loads(m["included_proposals"])
            and response["excluded_proposals"] == json.loads(m["excluded_proposals"]) == []
            and h["sequence"] == s["head_sequence"] == m["to_head_sequence"] == current["sequence"]
            == response["new_head_sequence"] == fetched["sequence"] == i + 1
            and h["is_canonical"] is bool(i) and m["from_head_id"] == parent
            and m["from_head_sequence"] == i and m["triggered_by"] == "bundle_proof_auto"
            and h["repo_id"] == s["repo_id"] == m["repo_id"] == g["repo_id"] == fetched["repo"] == repo["id"]
            and response["promotion_id"] == m["id"] == h["promotion_id"] == current["last_promotion_id"]
            and response["new_head_id"] == h["id"] == m["to_head_id"] == current["head_id"] == fetched["head_id"]
            and h["snapshot_id"] == s["id"] == current["snapshot_id"] == fetched["snapshot_id"]
            and current["content_hash"] == s["content_hash"] == fetched["content_hash"] == state
            and s["file_count"] == len(data) == len(ids) == len(set(ids)) and s["total_bytes"] == sum(map(len, data.values()))
            and {p: text.encode() for p, text in fetched["files"].items()} == data
            and g["status"] == "PASS" and g["exit_code"] == 0 and g["gate_name"] == "bundle-verus"
            and g["gate_command"] == GATE and g["proposal_id"] == (ids[0] if len(ids) == 1 else None),
            "inconsistent " + label + " audit chain",
        )
        expected_actor = plan["agent_id"] if i else "baseline"
        for key in ids:
            row = proposals[key]
            require(key not in committed and row["status"] == "PROMOTED" and row["head"] == parent
                    and row["sequence"] == i and row["binding"] == binding and row["type"] == "full_file"
                    and row["actor"] == expected_actor and len(row["path"]) == 1,
                    "invalid promoted proposal")
            committed.add(key)
        require({proposals[k]["path"][0]: proposals[k]["digest"] for k in ids} == digest,
                "database proposal bytes differ")
        folder = run / "audit" / token(s["id"])
        receipt = read(folder / "decision.json")
        manifest = read(folder / "manifest.json")
        require(receipt == json.loads(g["stdout"]) and receipt["binding"] == binding
                and receipt["repo"] == manifest["repo_id"] == repo["id"]
                and receipt["phase"] == label and receipt["files"] == digest
                and receipt["state"] == state == manifest["content_hash"]
                and receipt["snapshot"] == s["id"] == manifest["snapshot_id"]
                and sorted(manifest["changed_paths"]) == sorted(data),
                "receipt mismatch")
        if i:
            proof(folder, receipt["proof"], plan)
            require(data == load(run, "candidate", "canonical"), "changed retrieved files")
        parent = h["id"]
    rejected = [v for k, v in proposals.items() if k not in committed]
    mutated = broken(load(run, "candidate"), plan)
    require(len(rejected) == len(mutated) and all(
        p["status"] == "REJECTED" and p["actor"] == "control"
        and p["head"] == db["heads"][0]["id"] and p["sequence"] == 1 for p in rejected
    ) and {p["path"][0]: p["digest"] for p in rejected} == hashes(mutated), "wrong rejection rows")
    failed = [p for p in (run / "audit").iterdir() if "error" in read(p / "decision.json")]
    require(len(failed) == 1 and proof_failed(failed[0])
            and read(failed[0] / "manifest.json")["content_hash"] == state_hash(hashes(mutated))
            and read(failed[0] / "invocation.json")["input"] == sha(mutated[plan["entry"]]),
            "missing real verifier rejection")
