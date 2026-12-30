#!/usr/bin/python3
"""Guards for enumerate_flatpak (src/spaced-update.py:405) and flatpak_scope.

The shipped Flatpak reader documents that "individual unreachable remotes are
reported through warnings rather than aborting" and that ``stats`` lets the
caller tell "nothing to update" from "nothing could be checked". Nothing in
the suite asserted any of that (tests/test_spaced_update.py:137-140 only
checks the empty-when-unavailable path), so these cases pin the contract.
Updates are offered by comparing the installed version with every enabled
remote's version for the same application and branch, so the fixtures answer
the version columns enumerate_flatpak now reads.
"""
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "src" / "spaced-update.py"
SPEC = importlib.util.spec_from_file_location("spaced_update", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeCapture:
    """Stand-in for run_capture feeding canned tab-separated flatpak output.

    ``installed`` is the display listing (application, installation, ref,
    name); ``installs`` maps a scope flag to the ``application, branch,
    version`` rows ``flatpak list --all <scope>`` prints; ``remotes`` maps a
    scope flag to the text ``flatpak remotes`` would print; ``updates`` maps
    (scope_flag, remote) to the ``application, branch, version`` rows
    ``flatpak remote-ls`` would print, or to an exception to raise;
    ``remote_errors`` maps a scope flag to an exception to raise for the
    ``flatpak remotes`` step. Every remote-ls attempt is recorded in
    ``attempts`` so tests can prove a disabled remote is never queried.
    """

    def __init__(self, *, installed, installs=None, remotes=None, updates=None,
                 remote_errors=None):
        self.installed = installed
        self.installs = installs or {}
        self.remotes = remotes or {}
        self.updates = updates or {}
        self.remote_errors = remote_errors or {}
        self.attempts = []
        self.remote_calls = []

    def __call__(self, command, timeout=60):
        sub = command[1]
        if sub == "list":
            if "--columns=application,installation,ref,name" in command:
                return self.installed
            return self.installs[command[3]]
        if sub == "remotes":
            scope_flag = command[2]
            self.remote_calls.append(scope_flag)
            if scope_flag in self.remote_errors:
                raise self.remote_errors[scope_flag]
            return self.remotes[scope_flag]
        if sub == "remote-ls":
            remote, scope_flag = command[2], command[3]
            self.attempts.append((scope_flag, remote))
            value = self.updates[(scope_flag, remote)]
            if isinstance(value, BaseException):
                raise value
            return value
        raise AssertionError(f"unexpected flatpak command: {command}")


class FlatpakScopeTests(unittest.TestCase):
    def test_user_and_system_use_bare_flags(self):
        self.assertEqual(MODULE.flatpak_scope("user"), "--user")
        self.assertEqual(MODULE.flatpak_scope("system"), "--system")

    def test_named_installation_uses_installation_flag(self):
        self.assertEqual(
            MODULE.flatpak_scope("deb-system"), "--installation=deb-system"
        )
        self.assertEqual(
            MODULE.flatpak_scope("a.b-C_1"), "--installation=a.b-C_1"
        )

    def test_invalid_scope_raises(self):
        for bad in ("bad scope", "../evil", "", "sys tem", "rm -rf"):
            with self.subTest(scope=bad):
                with self.assertRaises(ValueError) as ctx:
                    MODULE.flatpak_scope(bad)
                self.assertEqual(str(ctx.exception), f"Invalid Flatpak installation: {bad}")


class EnumerateFlatpakGuardTests(unittest.TestCase):
    def run_enumerate(self, capture, **kwargs):
        with mock.patch.object(MODULE, "flatpak_available", return_value=True), \
             mock.patch.object(MODULE, "run_capture", new=capture):
            return MODULE.enumerate_flatpak(**kwargs)


class DisabledRemoteTests(EnumerateFlatpakGuardTests):
    # One scope, one enabled remote ("flathub") and one disabled remote
    # ("old"). Both remotes WOULD offer a newer version if queried, so the
    # disabled-token filter is the only difference between the two results.
    INSTALLED = (
        "org.gnome.Foobar\tsystem\tapp/org.gnome.Foobar/x86_64/stable\tFoobar\n"
        "com.example.Disabled\tsystem\tapp/com.example.Disabled/x86_64/stable\tDisabled\n"
    )
    INSTALLS = {"--system": "org.gnome.Foobar\tstable\t1\ncom.example.Disabled\tstable\t1\n"}
    UPDATES = {
        ("--system", "flathub"): "org.gnome.Foobar\tstable\t2\n",
        ("--system", "old"): "com.example.Disabled\tstable\t2\n",
    }

    def capture(self, old_options):
        return FakeCapture(
            installed=self.INSTALLED,
            installs=dict(self.INSTALLS),
            remotes={
                "--system": f"flathub\tgs,bo\nold\t{old_options}\n",
            },
            updates=dict(self.UPDATES),
        )

    def test_disabled_remote_never_queried_and_its_ref_absent(self):
        capture = self.capture("disabled,bo")
        items = self.run_enumerate(capture)
        names = [item["name"] for item in items]
        # Enabled remote's update is returned...
        self.assertIn("org.gnome.Foobar", names)
        # ...the disabled remote's ref is absent...
        self.assertNotIn("com.example.Disabled", names)
        # ...and the disabled remote was never handed to remote-ls.
        self.assertNotIn(("--system", "old"), capture.attempts)
        self.assertEqual([a[1] for a in capture.attempts], ["flathub"])

    def test_filter_is_the_only_difference(self):
        # Same data, same remote order, only the "disabled" token removed:
        # the disabled remote's ref now shows up, proving the filter matters.
        enabled = self.capture("bo")
        enabled_items = self.run_enumerate(enabled)
        self.assertIn(("--system", "old"), enabled.attempts)
        self.assertIn(
            "com.example.Disabled",
            [item["name"] for item in enabled_items],
        )
        disabled_items = self.run_enumerate(self.capture("disabled,bo"))
        self.assertNotIn(
            "com.example.Disabled",
            [item["name"] for item in disabled_items],
        )


class RemoteFailureTests(EnumerateFlatpakGuardTests):
    INSTALLED = (
        "org.User.App\tuser\tapp/org.User.App/x86_64/stable\tUser App\n"
        "org.User.Early\tuser\tapp/org.User.Early/x86_64/stable\tUser Early\n"
    )
    INSTALLS = {"--user": "org.User.App\tstable\t1\norg.User.Early\tstable\t1\n"}

    def test_one_failing_remote_ls_does_not_abort(self):
        # r1 times out, r2 returns a newer version. The whole run must not abort.
        capture = FakeCapture(
            installed=self.INSTALLED,
            installs=dict(self.INSTALLS),
            remotes={"--user": "r1\tgs,bo\nr2\tgs,bo\n"},
            updates={
                ("--user", "r1"): subprocess.TimeoutExpired("flatpak remote-ls", 90),
                ("--user", "r2"): "org.User.App\tstable\t2\n",
            },
        )
        warnings = []
        stats = {}
        items = self.run_enumerate(capture, warnings=warnings, stats=stats)

        # The healthy remote's update is still returned.
        self.assertEqual([item["name"] for item in items], ["org.User.App"])
        # The failure is surfaced through warnings, not raised.
        self.assertTrue(any("user/r1" in w for w in warnings), warnings)
        # stats separates "nothing to update" from "nothing could be checked".
        self.assertGreaterEqual(stats["remotes_failed"], 1)
        self.assertEqual(stats["remotes_total"], 2)  # both remotes consulted
        self.assertEqual(stats["remotes_failed"], 1)

    def test_warnings_none_raises_runtimeerror_joining_errors(self):
        # Two failing remotes -> two errors joined by "; " and raised.
        capture = FakeCapture(
            installed=self.INSTALLED,
            installs=dict(self.INSTALLS),
            remotes={"--user": "r1\tgs,bo\nr2\tgs,bo\n"},
            updates={
                ("--user", "r1"): OSError("network down"),
                ("--user", "r2"): RuntimeError("remote offline"),
            },
        )
        with self.assertRaises(RuntimeError) as ctx:
            self.run_enumerate(capture)  # warnings defaults to None
        message = str(ctx.exception)
        self.assertIn("; ", message)
        self.assertIn("user/r1", message)
        self.assertIn("user/r2", message)
        self.assertEqual(len(message.split("; ")), 2)

    def test_failing_remotes_listing_reports_and_continues_other_scopes(self):
        # A whole-scope remotes listing that raises is reported; a second
        # scope still contributes its updates.
        capture = FakeCapture(
            installed=(
                "org.One.App\tsystem\tapp/org.One.App/x86_64/stable\tOne App\n"
                "org.Two.App\tuser\tapp/org.Two.App/x86_64/stable\tTwo App\n"
            ),
            installs={
                "--system": "org.One.App\tstable\t1\n",
                "--user": "org.Two.App\tstable\t1\n",
            },
            remotes={"--user": "r2\tgs,bo\n"},
            updates={("--user", "r2"): "org.Two.App\tstable\t2\n"},
            remote_errors={"--system": RuntimeError("cannot list remotes")},
        )
        warnings = []
        items = self.run_enumerate(capture, warnings=warnings)
        self.assertTrue(any("system" in w for w in warnings), warnings)
        self.assertEqual([item["name"] for item in items], ["org.Two.App"])


class RefMatchAndSortTests(EnumerateFlatpakGuardTests):
    def test_prefixes_stripped_and_output_sorted_by_display(self):
        # Mixed-case display names to prove case-insensitive sorting; a runtime
        # row to prove a runtime is offered through its branch, with its ref
        # kept as listed.
        capture = FakeCapture(
            installed=(
                "org.Zeta.App\tsystem\tapp/org.Zeta.App/x86_64/stable\tzeta\n"
                "org.Alpha.App\tsystem\tapp/org.Alpha.App/x86_64/stable\tAlpha\n"
                "org.gnome.Platform\tsystem\truntime/org.gnome.Platform/x86_64/47\tnames not used here\n"
            ),
            installs={
                "--system": (
                    "org.Zeta.App\tstable\t1\n"
                    "org.Alpha.App\tstable\t1\n"
                    "org.gnome.Platform\t47\t46\n"
                )
            },
            remotes={"--system": "flathub\tgs,bo\n"},
            updates={
                ("--system", "flathub"): (
                    "org.Zeta.App\tstable\t2\n"
                    "org.Alpha.App\tstable\t2\n"
                    "org.gnome.Platform\t47\t47\n"
                )
            },
        )
        items = self.run_enumerate(capture)
        self.assertEqual(
            [item["display"] for item in items],
            ["Alpha", "names not used here", "zeta"],
        )
        # The runtime is offered because the remote carries a newer version of
        # the same application and branch (47).
        self.assertIn("org.gnome.Platform", [item["name"] for item in items])
        platform = next(i for i in items if i["name"] == "org.gnome.Platform")
        self.assertEqual(platform["ref"], "runtime/org.gnome.Platform/x86_64/47")


if __name__ == "__main__":
    unittest.main()
