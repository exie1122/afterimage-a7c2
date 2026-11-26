"""Offline regression checks for the desktop step boundary."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import open_gate_apply_c2 as launcher
import ct6_level1_run as runner


class CleanupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.level, self.design, self.library_sha, self.facts_key, _ = launcher.DMM
        result = b"saved test result"
        (self.folder / "readcheck_result.txt").write_bytes(result)
        self.step = {"done": True, "undo_incomplete": False}
        self.ct6 = {"library_on_camera_after": False, "result_found": True, "library_sent": True, "write_status": 0,
                    "library_sha256": self.library_sha, "result": {"complete": True, "header_ok": True,
                    "sha256": hashlib.sha256(result).hexdigest(), self.facts_key: self.step}}
        self.manifest = {"status": "completed", "results": {"ct6": self.ct6, "level": self.level, "design": self.design}}

    def outcome(self):
        (self.folder / "manifest.json").write_text(json.dumps(self.manifest))
        return launcher.outcome(self.folder, self.facts_key, self.level, self.design, self.library_sha)

    def test_completed_step_requires_literal_absence(self):
        self.assertTrue(self.outcome()[0])
        for field in (True, None, 0, "false"):
            with self.subTest(field=field):
                self.ct6["library_on_camera_after"] = field
                self.assertFalse(self.outcome()[0])
        del self.ct6["library_on_camera_after"]
        self.assertFalse(self.outcome()[0])

    def test_absence_does_not_override_failed_step(self):
        self.step["undo_incomplete"] = True
        self.assertFalse(self.outcome()[0])
        self.step = self.ct6["result"][self.facts_key] = {"undo_incomplete": False}
        self.step["nothing_to_do"] = True
        self.assertTrue(self.outcome()[0])
        self.manifest["status"] = "stopped"
        self.assertFalse(self.outcome()[0])

    def test_incorrect_step_and_helper(self):
        self.manifest["results"]["design"] = "another design"
        self.assertFalse(self.outcome()[0])
        self.manifest["results"]["design"] = self.design
        self.ct6["library_sha256"] = "0" * 64
        self.assertFalse(self.outcome()[0])

    def test_conflicting_verdict(self):
        self.step["undone"] = True
        self.assertFalse(self.outcome()[0])
        self.step["undone"] = False
        self.step["nothing_to_do"] = True
        self.assertFalse(self.outcome()[0])

    def test_write_acknowledgement_is_required(self):
        for value in (None, 1, False, "0"):
            with self.subTest(value=value):
                self.ct6["write_status"] = value
                self.assertFalse(self.outcome()[0])

    @unittest.skipUnless(hasattr(runner.c.os, "fchown"), "POSIX session ownership")
    def test_only_new_log_files_are_given_to_owner(self):
        c = runner.c
        with patch.object(c.os, "geteuid", return_value=0), patch.dict(c.os.environ, {"SUDO_UID": "1000", "SUDO_GID": "1000"}), \
                patch.object(c.os, "fchown") as give_back, contextlib.redirect_stdout(io.StringIO()):
            with c.Session("test", root=self.folder) as session:
                outside = self.folder / "unrelated"
                outside.write_bytes(b"original")
                (session.dir / "link").symlink_to(outside)
                with self.assertRaises(FileExistsError):
                    session.save_bytes("link", b"replacement")
                session.save_bytes("result.txt", b"result")
            self.assertEqual(give_back.call_count, 4)  # result, transcript, manifest, directory
            self.assertIsNone(session.dir_fd)
            self.assertEqual(outside.read_bytes(), b"original")

    def test_saved_bytes_required(self):
        result = self.folder / "readcheck_result.txt"
        result.write_bytes(b"changed")
        self.assertFalse(self.outcome()[0])
        result.unlink()
        self.assertFalse(self.outcome()[0])

    def test_prior_session_does_not_authorize_clearing_after_interruption(self):
        session = self.folder / "CT6_1"
        session.mkdir()
        (self.folder / "readcheck_result.txt").rename(session / "readcheck_result.txt")
        (session / "manifest.json").write_text(json.dumps(self.manifest))
        with patch.object(launcher, "PRIVATE", self.folder):
            self.assertEqual(launcher.last_result_sha(), self.ct6["result"]["sha256"])
            (self.folder / "CT6_2").mkdir()
            self.assertIsNone(launcher.last_result_sha())

    def test_initial_usb_failure_preserves_cause(self):
        self.manifest.update(status="failed", error="USB inquiry failed", results={})
        ok, message, _ = self.outcome()
        self.assertFalse(ok)
        self.assertIn("USB inquiry failed", message)

    def test_sequence_stops_before_next_stage(self):
        self.ct6["library_on_camera_after"] = None
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch("sys.argv", ["open_gate_apply_c2.py", "--pal"]))
            stack.enter_context(patch("builtins.input", side_effect=["2.01", "YES"]))
            stack.enter_context(patch.object(launcher, "last_result_sha", return_value=None))
            wait = stack.enter_context(patch.object(launcher, "wait_for_drive", return_value=True))
            run = stack.enter_context(patch.object(launcher, "run_step", return_value=self.outcome()))
            output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            with self.assertRaises(SystemExit) as stopped:
                launcher.main()
            self.assertNotEqual(stopped.exception.code, 0)
            wait.assert_called_once()
            run.assert_called_once()
            self.assertNotIn("STEPS ARE IN PLACE", output.getvalue())

    def test_missing_path_acknowledgement_stops(self):
        with patch.object(runner, "command", return_value=(None, b"")):
            with self.assertRaises(runner.c.StopTest):
                runner.select(None, runner.LIB_PATH)

    def test_clear_only_requires_hash_before_library_selection(self):
        with patch("sys.argv", ["ct6_level1_run.py", "--clear-only"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as stopped:
                runner.main()
        self.assertEqual(stopped.exception.code, 2)

    def test_child_stop_returns_nonzero_after_saving_manifest(self):
        import c2_level_run
        import ct1_stage2_service

        level, design, digest, _, _ = launcher.DMM
        args = ["c2_level_run.py", "--go", "--level", str(level), "--design", design,
                "--firmware-shown", launcher.FIRMWARE, "--library-sha256", digest]
        with contextlib.ExitStack() as stack:
            for owner, name in ((runner, "DESIGN_LIBS"), (runner, "run_helper"),
                                (runner.c, "EXPECTED_FIRMWARE"), (runner, "LEVEL"),
                                (runner, "DESIGN"), (runner, "LIB"), (runner, "LIB_SHA256")):
                stack.enter_context(patch.object(owner, name, getattr(owner, name)))
            c2_level_run.install()
            stack.enter_context(patch.dict("os.environ"))
            stack.enter_context(patch("sys.argv", args))
            stack.enter_context(patch.object(runner.c, "PRIVATE_ROOT", self.folder))
            stack.enter_context(patch.object(runner, "selftest"))
            stack.enter_context(patch.object(runner, "refusals"))
            stack.enter_context(patch.object(ct1_stage2_service, "connect", side_effect=runner.c.StopTest("test stop")))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            with self.assertRaises(SystemExit) as stopped:
                runner.main()
        self.assertEqual(stopped.exception.code, 1)
        saved = next(self.folder.glob("*/manifest.json"))
        self.assertEqual(json.loads(saved.read_text())["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
