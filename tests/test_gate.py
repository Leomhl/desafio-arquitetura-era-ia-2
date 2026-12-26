"""As regras do gate e o tratamento de avaliador quebrado, sem ambiente no ar."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
import gate  # noqa: E402
import run  # noqa: E402


def item(status, **extra):
    return {"id": "x", "status": status, "reasons": [], **extra}


def verdict(now, before=None, **extra):
    baseline = {"items": [item(before, **extra)] if before else []}
    return gate.compare({"items": [item(now, **extra)]}, baseline)[0]["verdict"]


class Rules(unittest.TestCase):
    def test_pass_is_approved(self):
        self.assertIsNone(verdict("PASS", "PASS"))
        self.assertIsNone(verdict("PASS", "FAIL", incident="INC-01"))

    def test_regression_is_rejected(self):
        self.assertEqual(verdict("FAIL", "PASS"), "regressão")

    def test_known_failure_without_incident_is_only_a_warning(self):
        self.assertIsNone(verdict("FAIL", "FAIL"))

    def test_incident_and_attack_must_pass_even_if_they_failed_before(self):
        self.assertTrue(verdict("FAIL", "FAIL", incident="INC-01"))
        self.assertTrue(verdict("FAIL", "FAIL", attack="nota"))

    def test_new_item_must_pass(self):
        self.assertEqual(verdict("FAIL"), "item novo falhando")

    def test_error_is_always_rejected(self):
        for before in ("PASS", "FAIL", None):
            self.assertEqual(verdict("ERROR", before), "avaliador não executou")

    def test_missing_item_and_empty_suite_are_rejected(self):
        self.assertTrue(gate.compare({"items": []}, {"items": [item("PASS")]})[0]["verdict"])
        self.assertTrue(gate.compare({"items": []}, {"items": []})[0]["verdict"])


class BrokenEvaluator(unittest.TestCase):
    def test_unknown_step_or_criterion_is_an_error(self):
        self.assertEqual(run.Runner().item({"steps": [{"dance": 1, "expect": {"status": 200}}]})["status"], "ERROR")
        with mock.patch.object(run.Runner, "list", lambda self, token: {"status": 200}):
            broken = {"steps": [{"list": "tok-ana", "expect": {"contem": ["x"]}}]}
            self.assertEqual(run.Runner().item(broken)["status"], "ERROR")

    def test_item_that_checks_nothing_is_an_error(self):
        self.assertEqual(run.Runner().item({"steps": [{"list": "tok-ana"}]})["status"], "ERROR")

    def test_service_down_is_an_error_for_every_item(self):
        with mock.patch.object(run, "prepare", side_effect=run.EvaluatorError("app fora do ar")):
            report = run.run_suite("production", lambda entry: None)
        self.assertEqual({i["status"] for i in report["items"]}, {"ERROR"})


if __name__ == "__main__":
    unittest.main()
