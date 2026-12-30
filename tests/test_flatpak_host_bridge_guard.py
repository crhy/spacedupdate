#!/usr/bin/python3
"""Guards for the Flatpak host bridge (host, run_capture, read_installed_version).

Inside the Flatpak sandbox the app cannot see the host's APT, Flatpak
installation, or pkexec helper, so commands must be spawned on the host
through flatpak-spawn (src/spaced-update.py:203). The contract says the
bridge is applied exactly once: run_capture must hand subprocess.run the
command already wrapped by host() with a single flatpak-spawn prefix, and
read_installed_version must pass an unbridged command so the sandbox OS
version read never nests a second flatpak-spawn (src/spaced-update.py:184).
Nothing in the suite referenced host() before this file (grep -c 'host('
tests/*.py was 0 everywhere), so these cases pin the contract.
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "src" / "spaced-update.py"
SPEC = importlib.util.spec_from_file_location("spaced_update", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

FLATPAK_ID = "org.spacedlinux.SpacedUpdate"


class HostBridgeTests(unittest.TestCase):
    def test_host_wraps_the_command_exactly_once_inside_flatpak(self):
        with mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertEqual(
                MODULE.host(["apt", "update"]),
                ["flatpak-spawn", "--host", "--env=LC_ALL=C", "apt", "update"],
            )

    def test_host_leaves_the_command_unchanged_outside_flatpak(self):
        command = ["apt", "update"]
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIs(MODULE.host(command), command)

    def test_host_leaves_an_empty_command_unchanged(self):
        with mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertEqual(MODULE.host([]), [])
            self.assertEqual(MODULE.host(""), "")


class RunCaptureTests(unittest.TestCase):
    def test_run_capture_bridges_once_with_the_c_locale(self):
        completed = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        with mock.patch.object(
            MODULE.subprocess, "run", return_value=completed
        ) as run, mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertEqual(MODULE.run_capture(["apt", "update"]), "ok")

        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(
            command,
            ["flatpak-spawn", "--host", "--env=LC_ALL=C", "apt", "update"],
        )
        self.assertEqual(command.count("flatpak-spawn"), 1)
        self.assertEqual(run.call_args.kwargs["env"]["LC_ALL"], "C")

    def test_run_capture_passes_the_command_unchanged_outside_flatpak(self):
        completed = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        with mock.patch.object(
            MODULE.subprocess, "run", return_value=completed
        ) as run, mock.patch.dict(os.environ, {}, clear=True):
            MODULE.run_capture(["apt", "update"])

        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(command, ["apt", "update"])
        self.assertEqual(command.count("flatpak-spawn"), 0)

    def test_failed_run_reports_the_stderr(self):
        completed = subprocess.CompletedProcess(
            [], 100, stdout="", stderr="  E: Unable to fetch some archives  \n"
        )
        with mock.patch.object(MODULE.subprocess, "run", return_value=completed):
            with self.assertRaises(RuntimeError) as caught:
                MODULE.run_capture(["apt", "update"])
        self.assertEqual(caught.exception.args[0], "E: Unable to fetch some archives")

    def test_failed_run_falls_back_to_the_stdout(self):
        completed = subprocess.CompletedProcess(
            [], 1, stdout="no such file or directory\n", stderr=""
        )
        with mock.patch.object(MODULE.subprocess, "run", return_value=completed):
            with self.assertRaises(RuntimeError) as caught:
                MODULE.run_capture(["pkexec", "spaced-update-helper"])
        self.assertEqual(caught.exception.args[0], "no such file or directory")

    def test_failed_run_falls_back_to_the_exit_status(self):
        completed = subprocess.CompletedProcess([], 7, stdout="", stderr="")
        with mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            with mock.patch.object(MODULE.subprocess, "run", return_value=completed):
                with self.assertRaises(RuntimeError) as caught:
                    MODULE.run_capture(["apt", "update"])
        # The message joins the command the caller passed, not the bridged one.
        self.assertEqual(caught.exception.args[0], "apt update exited with status 7")


class ReadInstalledVersionTests(unittest.TestCase):
    def test_host_release_read_is_not_double_wrapped(self):
        seen = []

        def fake_run_capture(command, timeout=60):
            seen.append(command)
            return 'NAME="Spaced Linux"\nVERSION_ID="8.26.9"\n'

        with mock.patch.object(
            MODULE, "run_capture", side_effect=fake_run_capture
        ), mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertEqual(MODULE.read_installed_version(), "8.26.9")
            # read_installed_version must hand run_capture the bare command;
            # run_capture applies the bridge, so pre-wrapping would nest it.
            self.assertEqual(seen, [["cat", "/etc/os-release"]])
            self.assertEqual(MODULE.host(seen[0]).count("flatpak-spawn"), 1)

    def test_host_release_read_reaches_subprocess_with_one_bridge(self):
        completed = subprocess.CompletedProcess(
            [], 0, stdout='NAME="Spaced Linux"\nVERSION_ID="8.26.9"\n', stderr=""
        )
        with mock.patch.object(
            MODULE.subprocess, "run", return_value=completed
        ) as run, mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertEqual(MODULE.read_installed_version(), "8.26.9")

        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(
            command,
            ["flatpak-spawn", "--host", "--env=LC_ALL=C", "cat", "/etc/os-release"],
        )
        self.assertEqual(command.count("flatpak-spawn"), 1)

    def test_missing_version_id_returns_none(self):
        with mock.patch.object(
            MODULE, "run_capture", return_value='NAME="Spaced Linux"\n'
        ), mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertIsNone(MODULE.read_installed_version())

    def test_failed_host_read_returns_none(self):
        with mock.patch.object(
            MODULE, "run_capture", side_effect=RuntimeError("flatpak-spawn: not found")
        ), mock.patch.dict(os.environ, {"FLATPAK_ID": FLATPAK_ID}, clear=True):
            self.assertIsNone(MODULE.read_installed_version())

    def test_outside_flatpak_reads_the_file_directly(self):
        handle = mock.mock_open(read_data='NAME="Spaced Linux"\nVERSION_ID="12.26"\n')
        with mock.patch("builtins.open", handle), mock.patch.object(
            MODULE.subprocess, "run"
        ) as run, mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(MODULE.read_installed_version(), "12.26")
        run.assert_not_called()
        self.assertEqual(handle.call_args.args[0], "/etc/os-release")


if __name__ == "__main__":
    unittest.main()
