"""Socket-free exercise of the real urllib recording and transcript validation code."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.response import addinfourl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence  # noqa: E402
from gate import encode, hashes, put, read, sha, write  # noqa: E402
from run import Api, broken, payload  # noqa: E402


class HttpTranscript(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run = Path(temp.name).resolve()
        self.client = Api(self.run, "secret-token")
        self.client.root = "http://example.invalid/v1"
        self.http = self.run / "http"

    def record(self, name, path, body=None, reply=None, status=200, auth=True):
        raw = encode(reply) if status == 200 else b"rejected\n"
        with patch.object(self.client.opener, "open") as opener:
            if status == 200:
                opener.return_value = addinfourl(BytesIO(raw), {}, self.client.root + path, code=status)
            else:
                opener.side_effect = HTTPError(self.client.root + path, status, "denied", {}, BytesIO(raw))
            result = self.client.call(name, path, body, expected=status, auth=auth)
            request = opener.call_args.args[0]
            self.assertEqual(request.get_method(), "GET" if body is None else "POST")
            self.assertEqual(request.data, None if body is None else encode(body))
            self.assertEqual(request.get_header("X-aether-token"), "secret-token" if auth else None)
        self.assertEqual(result, reply if status == 200 else {})
        self.assertEqual((self.http / f"{name}.response").read_bytes(), raw)

    def test_complete_transcript(self) -> None:
        baseline = {"lib.rs": b"old\n"}
        files = {"lib.rs": b"new\n", "notes.txt": "Ää\n".encode()}
        put(self.run / "baseline", baseline)
        put(self.run / "candidate", files)
        plan = {"entry": "lib.rs", "agent_id": "team",
                "baseline": hashes(baseline), "candidate": hashes(files)}
        write(self.run / "plan.json", plan)
        binding = sha((self.run / "plan.json").read_bytes())
        empty = dict(sequence=0, head_id="")
        base = dict(sequence=1, head_id="base")
        final = dict(sequence=2, head_id="feature")
        decoy = "/repos/decoy"
        root = "/repos/real"
        submit = root + "/verified-bundle"
        self.record("invalid-create", "/repos", {}, {"id": "decoy"})
        self.record("invalid-empty", decoy + "/head", reply=empty)
        self.record("invalid-receipt", decoy + "/verified-bundle", payload("fixture", empty, binding, baseline),
                    {"success": False, "evidence": {"bundle-verus": "PASS"}})
        self.record("invalid-after", decoy + "/head", reply=empty)
        self.record("create", "/repos", {}, {"id": "real"})
        self.record("empty", root + "/head", reply=empty)
        self.record("baseline", submit, payload("baseline", empty, binding, baseline), {"success": True})
        self.record("base-head", root + "/head", reply=base)
        good = payload("team", base, binding, files)
        self.record("unauthorized", submit, good, status=401, auth=False)
        self.record("binding", submit, dict(good, binding="0" * 64), status=403)
        self.record("stale", submit, dict(good, base_head_sequence=0, base_head_id=None), status=409)
        self.record("force", submit, dict(good, force=True), status=422)
        self.record("fake-receipt", submit, dict(good, verified=True), status=422)
        self.record("missing-proof", submit, dict(good, files={"notes.txt": "Ää\n"}), status=422)
        for route, status in [("proposals", 404), ("promotions", 405), ("commit_promotion", 404)]:
            self.record("blocked-" + route, root + "/" + route, {}, status=status)
        self.record("false-proof", submit, payload("control", base, binding, broken(files, plan)), status=400)
        self.record("after-refusals", root + "/head", reply=base)
        self.record("feature", submit, good, {"success": True})
        self.record("feature-head", root + "/head", reply=final)
        self.record("duplicate", submit, good, status=409)
        for label in ("after-duplicate", "cold-head"):
            self.record(label, root + "/head", reply=final)
        self.record("cold-baseline", root + "/bundles/1", reply={"files": {"lib.rs": "old\n"}})
        self.record("cold-feature", root + "/bundles/2", reply={"files": good["files"]})
        self.record("cold-promotions", root + "/promotions", reply={"total": 2})
        self.assertEqual(evidence.traffic(self.run)["cold-head"], final)
        self.assertNotIn(b"secret-token", (self.http / "traffic.json").read_bytes())
        records = read(self.http / "traffic.json")
        self.assertEqual(len(records), 27)
        by_name = {r["label"]: r for r in records}
        self.assertEqual(by_name["feature"]["sent"], len(encode(good)))
        self.assertEqual(by_name["cold-head"]["sent"], 0)
        (self.http / "feature.response").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "inconsistent HTTP record"):
            evidence.traffic(self.run)

    def test_failed_attempt_is_recorded_before_error(self) -> None:
        url = self.client.root + "/head"
        exc = HTTPError(url, 503, "failed", {}, BytesIO())
        with patch.object(self.client.opener, "open", side_effect=exc):
            with self.assertRaisesRegex(ValueError, "HTTP 503"):
                self.client.call("failure", "/head")
        row, = read(self.http / "traffic.json")
        self.assertEqual((row["status"], row["method"], row["received"]), (503, "GET", 0))


if __name__ == "__main__":
    unittest.main()
