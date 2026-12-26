"""Small synthetic fixtures for the observation client. No servers or providers."""

import unittest

import audit
import candidate
from compare import aggregate, classify, integrity, lookup_evidence, verify_controls
from protocol import compact, facts

ROOT = "/v1/repos/repo_sample"
REPO = "repo_sample"
TARGET = "prop_sample"
URL = f"{ROOT}/proposals/{TARGET}/receipt"
SUBJECT = {"repo_id": REPO, "proposal_id": TARGET}
REV = {"head_id": "h1", "head_sequence": 1, "promotion_id": "m1"}


def reply(body=None, status=200, path=URL):
    return {"body": compact(body) if body is not None else "", "status": status, "path": path,
            "request": None, "headers": {}}


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.version = {"promotion": "m1", "sequence": 1, "head": "h1",
                        "included": [TARGET], "excluded": [], "evidence": {"gate": "PASS"}}
        self.state = {"head": "h2", "versions": [self.version], "proposals": [[TARGET, "PROMOTED"]]}
        self.promotion = {
            "id": "m1", "repo_id": REPO, "to_head_id": "h1", "to_head_sequence": 1,
            "included_proposals": compact([TARGET]), "excluded_proposals": "[]",
            "evidence": compact(self.version["evidence"]),
        }
        self.details = {"proposal": {"id": TARGET, "repo_id": REPO, "status": "PROMOTED"},
                        "related_promotions": [self.promotion]}
        self.body = {**SUBJECT, "made_it_in": True, "revision": REV,
                     "proposal_status": "PROMOTED", "evidence_url": URL + "/evidence"}

    def recorded(self, short, direct=None):
        def send(path):
            if path == URL:
                return reply(short)
            if path == URL + "/evidence":
                return reply(direct, 200 if direct else 404, path)
            if path == ROOT + "/promotions":
                return reply({"promotions": [self.promotion]}, path=path)
            if path == URL + "?include_evidence=true":
                return reply({**short, "evidence": direct}, path=path)
            raise AssertionError(path)
        out, = candidate.lookup(send, ROOT, TARGET)
        verify_controls(out["observations"], URL, ROOT, TARGET)
        return out

    def test_three_promoted_encodings(self):
        fixtures = [
            {**SUBJECT, "promoted": True, "revision": {"sequence": 1, "head_id": "h1"}},
            {**SUBJECT, "outcome": "promoted", "head_sequence": 1, "revision": "h1"},
            self.body,
        ]
        for body in fixtures:
            self.assertEqual(candidate.read("lookup", TARGET, [reply(body)]), facts(True, 1))

    def test_pending_superseded_rejected(self):
        examples = [
            ({"promoted": False, "status": "SUPERSEDED"}, "superseded"),
            ({"outcome": "pending"}, "pending"),
            ({"made_it_in": False, "proposal_status": "REJECTED"}, "rejected"),
            ({"outcome": "not_promoted", "reason": "Proposal status is Superseded."}, "superseded"),
        ]
        for fields, reason in examples:
            obj = {**SUBJECT, **fields}
            self.assertEqual(candidate.decode(reply(obj), TARGET), facts(False, reason=reason))

    def test_scoped_missing_and_failed_service(self):
        expected = facts(None, reason="unknown")
        self.assertEqual(candidate.decode(reply(status=404), TARGET), expected)
        error = candidate.decode(reply(status=500), TARGET)
        self.assertEqual(classify(error, audit.score(error, expected), {}, 500), "server_error")
        other = reply({**self.body, "repo_id": "another"})
        self.assertEqual(candidate.decode(other, TARGET), facts(None, reason="wrong_subject"))
        self.assertTrue(integrity(other, self.state, TARGET, expected)["potential_false_success"])

    def test_controls_cannot_repair_the_short_response(self):
        out = self.recorded({**SUBJECT, "promoted": None}, self.details)
        self.assertEqual(candidate.read("lookup", TARGET, [out]), facts(None, reason="unresolved"))

    def test_inline_and_history_fallback(self):
        inline = self.recorded({**SUBJECT, "promoted": True, "promotion": self.promotion})
        data = lookup_evidence(inline, self.state, REPO, TARGET, len)
        self.assertEqual((data["access"], data["extra_tokens"], data["direct_http"]), ("inline", 0, 404))
        indirect = self.recorded({**SUBJECT, "outcome": "promoted", "evidence": ["m1"]})
        data = lookup_evidence(indirect, self.state, REPO, TARGET, len)
        self.assertEqual(data["access"], "history")
        self.assertGreater(data["extra_tokens"], 0)
        indirect["observations"]["lists"][0]["body"] = '{"promotions":[]}'
        self.assertEqual(lookup_evidence(indirect, self.state, REPO, TARGET, len)["access"], "history_miss")

    def test_direct_and_expanded_evidence(self):
        for name, suffix in (("direct", "/evidence"), ("expanded", "?include_evidence=true")):
            out = self.recorded({**self.body, "evidence_url": URL + suffix}, self.details)
            data = lookup_evidence(out, self.state, REPO, TARGET, len)
            self.assertEqual(name, data["access"])
            self.assertTrue(data["same_expanded_facts"])
            self.assertTrue(data["direct_complete_for_visible_records"])
        altered = {**self.details, "related_promotions": [{**self.promotion, "evidence": "{}"}]}
        out = self.recorded(self.body, altered)
        self.assertEqual(lookup_evidence(out, self.state, REPO, TARGET, len)["access"], "direct_incomplete")

    def test_bad_head_or_false_inclusion(self):
        wrong = reply({**self.body, "revision": {**REV, "head_id": "h2", "is_current_head": True}})
        detail = integrity(wrong, self.state, TARGET, facts(True, 1))
        self.assertTrue(detail["current_head_mismatch"] and detail["revision_id_mismatch"])
        wrong_score = audit.score(facts(True, 1), facts(False, reason="pending"))
        self.assertEqual(classify(facts(True, 1), wrong_score, {}, 200), "false_success")

    def test_no_savings_claim_with_empty_comparison(self):
        self.assertIsNone(aggregate([], True)["matched_reduction_pct"])


if __name__ == "__main__":
    unittest.main()
