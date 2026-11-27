"""Offline tests for the manual burst15 trial's session gate.

`apply_burst15.outcome` is the only place that decides whether a live level 32
or 33 result may be called done, or whether a level 34 result is the exact
read-only stock confirmation. These tests feed it synthetic session folders and
pin the fail-closed cases. Nothing here touches a camera.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply_burst15 as trial  # noqa: E402


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.result = b"a saved burst15 result"
        (self.folder / "readcheck_result.txt").write_bytes(self.result)
        self.sha = hashlib.sha256(self.result).hexdigest()

    def manifest(self, level, facts, **ct6_overrides):
        ct6 = {
            "library_on_camera_after": False,
            "library_sha256": trial.PINS[level],
            "library_sent": True,
            "write_status": 0,
            "result_found": True,
            "result": {"header_ok": True, "complete": True, "sha256": self.sha},
        }
        ct6["result"][facts[0]] = facts[1]
        ct6.update(ct6_overrides)
        (self.folder / "manifest.json").write_text(json.dumps(
            {"status": "completed", "results": {"ct6": ct6, "level": level, "design": trial.DESIGN}}))

    def level34(self, **overrides):
        facts = {"passed": True, "verdict": "STOCK", "read_only": True, "checks_passed": True, "failed": False}
        facts.update(overrides)
        self.manifest(34, ("level34", facts))
        return trial.outcome(self.folder, 34, trial.PINS[34])

    def level32(self, **overrides):
        facts = {"done": True, "nothing_to_do": False, "undone": False, "undo_incomplete": False,
                 "refused": [], "problems": []}
        facts.update(overrides)
        self.manifest(32, ("level3233", facts))
        return trial.outcome(self.folder, 32, trial.PINS[32])

    def level33(self, **overrides):
        facts = {"done": False, "nothing_to_do": True, "undone": False, "undo_incomplete": False,
                 "refused": [], "problems": []}
        facts.update(overrides)
        self.manifest(33, ("level3233", facts))
        return trial.outcome(self.folder, 33, trial.PINS[33])

    def test_exact_stock_inspection_passes(self):
        ok, text, sha = self.level34()
        self.assertTrue(ok, text)
        self.assertEqual(sha, self.sha)

    def test_any_other_inspection_verdict_fails(self):
        for verdict in ("CHANGED", "OTHER", "MIXED", "REFUSED", None):
            with self.subTest(verdict=verdict):
                ok, _, _ = self.level34(verdict=verdict, passed=False)
                self.assertFalse(ok)

    def test_inspection_requires_the_read_only_marker(self):
        self.assertFalse(self.level34(read_only=False)[0])
        self.assertFalse(self.level34(checks_passed=False)[0])
        self.assertFalse(self.level34(passed=False)[0])

    def test_apply_and_undo_success(self):
        self.assertTrue(self.level32()[0])
        self.assertTrue(self.level33()[0])

    def test_rollback_refusal_and_incomplete_undo_fail(self):
        for overrides in ({"undone": True, "done": False}, {"undo_incomplete": True, "done": False},
                          {"refused": ["!! refused; nothing is written"], "done": False},
                          {"problems": ["site 0x004a0340: !! mismatch"], "done": False},
                          {"done": False, "nothing_to_do": False}):
            with self.subTest(overrides=overrides):
                self.assertFalse(self.level32(**overrides)[0])

    def test_helper_must_be_gone_and_identified(self):
        facts = ("level3233", {"done": True, "nothing_to_do": False, "undone": False,
                               "undo_incomplete": False, "refused": [], "problems": []})
        self.manifest(32, facts, library_on_camera_after=True)
        self.assertFalse(trial.outcome(self.folder, 32, trial.PINS[32])[0])
        self.manifest(32, facts, library_sha256="0" * 64)
        self.assertFalse(trial.outcome(self.folder, 32, trial.PINS[32])[0])
        self.manifest(32, facts)
        self.assertFalse(trial.outcome(self.folder, 32, "0" * 64)[0])

    def test_result_must_match_the_saved_file(self):
        self.manifest(32, ("level3233", {"done": True, "nothing_to_do": False, "undone": False,
                                         "undo_incomplete": False, "refused": [], "problems": []}))
        (self.folder / "readcheck_result.txt").write_bytes(b"different")
        self.assertFalse(trial.outcome(self.folder, 32, trial.PINS[32])[0])

    def test_incomplete_session_fails(self):
        self.manifest(32, ("level3233", {"done": True, "nothing_to_do": False, "undone": False,
                                         "undo_incomplete": False, "refused": [], "problems": []}))
        man = json.loads((self.folder / "manifest.json").read_text())
        man["status"] = "stopped"
        (self.folder / "manifest.json").write_text(json.dumps(man))
        self.assertFalse(trial.outcome(self.folder, 32, trial.PINS[32])[0])

    def test_level_must_match(self):
        self.manifest(32, ("level3233", {"done": True, "nothing_to_do": False, "undone": False,
                                         "undo_incomplete": False, "refused": [], "problems": []}))
        self.assertFalse(trial.outcome(self.folder, 33, trial.PINS[33])[0])


class OrchestrationTests(unittest.TestCase):
    """The apply order is part of the safety gate, not just the session parser."""

    def test_apply_runs_34_then_32_with_the_inspection_hash(self):
        calls = []

        def fake_run(n, total, level, what, firmware, clear):
            calls.append((level, clear))
            return True, "ok", "hash-%d" % level

        with patch.object(trial, "run_step", side_effect=fake_run), \
             patch.object(trial, "require_ready", return_value=(True, False)), \
             patch("builtins.input", return_value="APPLY BURST15"):
            self.assertTrue(trial.live_apply("2.01", None))
        self.assertEqual(calls, [(34, None), (32, "hash-34")])

    def test_apply_stops_before_any_write_if_inspection_fails(self):
        with patch.object(trial, "run_step", return_value=(False, "not stock", None)) as run, \
             patch("builtins.input") as ask:
            self.assertFalse(trial.live_apply("2.01", None))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[2], 34)
        ask.assert_not_called()

    def test_apply_stops_before_the_write_if_confirmation_is_wrong(self):
        with patch.object(trial, "run_step", return_value=(True, "ok", "hash-34")) as run, \
             patch("builtins.input", return_value="no"):
            self.assertFalse(trial.live_apply("2.01", None))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[2], 34)


if __name__ == "__main__":
    unittest.main()
