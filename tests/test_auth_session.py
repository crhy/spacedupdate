#!/usr/bin/python3
"""Issue #19: one authentication per app run, cached for every later action.

The privileged invoker is mocked; pkexec and sudo are never executed.
"""
import os
import unittest
from unittest import mock

from test_spaced_update import MODULE


class _Process:
    def __init__(self, command):
        self.command = command
        self.terminated = False

    def terminate(self):
        self.terminated = True


class AuthSessionTests(unittest.TestCase):
    def setUp(self):
        MODULE.AUTH_SESSION["authorised"] = False
        MODULE.AUTH_SESSION["closing"] = False
        MODULE.AUTH_SESSION["keepalive"] = None
        self.processes = []

        def popen(command, **kwargs):
            process = _Process(command)
            self.processes.append(process)
            return process

        patcher = mock.patch.object(MODULE.subprocess, "Popen", side_effect=popen)
        self.Popen = patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        MODULE.AUTH_SESSION["authorised"] = False
        MODULE.AUTH_SESSION["closing"] = False
        MODULE.AUTH_SESSION["keepalive"] = None

    def test_one_authentication_for_the_whole_run(self):
        seen = []

        def invoker(command):
            seen.append(list(command))

        with mock.patch.object(MODULE, "run_capture", return_value="") as capture:
            MODULE.privileged(["apt-refresh"], invoker)
            MODULE.privileged(["apt-install", "curl"], invoker)
            MODULE.privileged(
                ["flatpak-update", "--system", "org.example.App/x86_64/stable"], invoker
            )

        self.assertEqual(len(seen), 3)
        for command in seen:
            self.assertEqual(command[:4], ["sudo", "-n", "--", MODULE.HELPER])
            self.assertNotIn("pkexec", command)
        self.assertEqual(seen[0][4:], ["apt-refresh"])
        self.assertEqual(seen[1][4:], ["apt-install", "curl"])
        self.assertEqual(capture.call_count, 1)
        self.assertEqual(capture.call_args.args[0], ["pkexec", MODULE.HELPER, "auth"])

    def test_keepalive_is_bounded_and_terminates_with_the_window(self):
        with mock.patch.object(MODULE, "run_capture", return_value=""):
            MODULE.privileged([], lambda command: None)
        keepalive = MODULE.AUTH_SESSION["keepalive"]
        self.assertIsNotNone(keepalive)
        script = keepalive.command[-1]
        self.assertIn("sudo -n true", script)
        self.assertIn("86400", script)
        self.assertIn(f"kill -0 {os.getpid()}", script)

        MODULE.stop_privileged_keepalive()
        self.assertTrue(keepalive.terminated)
        self.assertIsNone(MODULE.AUTH_SESSION["keepalive"])
        self.assertFalse(MODULE.AUTH_SESSION["authorised"])

    def test_cancelled_authentication_never_re_prompts(self):
        def fail(command, timeout=60):
            if "pkexec" in command:
                raise RuntimeError(
                    "pkexec Authorization cancelled by user's request. "
                    "exited with status 126"
                )
            return ""

        with mock.patch.object(MODULE, "run_capture", side_effect=fail) as capture:
            with self.assertRaises(MODULE.UpdateCancelled):
                MODULE.privileged(
                    ["apt-refresh"], lambda command: capture(command, timeout=300)
                )
        # One authentication attempt surfaced the existing not-authorised
        # error; the action never opened a second dialog or ran the command.
        self.assertEqual(capture.call_count, 1)
        self.assertEqual(capture.call_args.args[0], ["pkexec", MODULE.HELPER, "auth"])
        self.assertFalse(MODULE.AUTH_SESSION["authorised"])

    def test_window_close_stops_the_keepalive(self):
        with mock.patch.object(MODULE, "run_capture", return_value=""):
            MODULE.privileged([], lambda command: None)
        keepalive = MODULE.AUTH_SESSION["keepalive"]
        self.assertIsNotNone(keepalive)

        app = mock.MagicMock(spec=MODULE.App)
        app._busy = False
        with mock.patch.object(MODULE.Gtk, "main_quit"):
            MODULE.App._on_close(app)
            MODULE.App._on_destroy(app)

        self.assertTrue(keepalive.terminated)
        self.assertTrue(MODULE.AUTH_SESSION["closing"])
        self.assertIsNone(MODULE.AUTH_SESSION["keepalive"])
        self.assertFalse(MODULE.AUTH_SESSION["authorised"])

        # Once the window starts closing, a later privileged action refuses to
        # authenticate again instead of opening a fresh dialog after the hold.
        with mock.patch.object(MODULE, "run_capture") as capture:
            with self.assertRaises(MODULE.UpdateCancelled):
                MODULE.privileged(["apt-refresh"], lambda command: capture(command))
        capture.assert_not_called()


if __name__ == "__main__":
    unittest.main()
