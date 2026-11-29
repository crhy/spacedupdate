"""Guard the pkexec update helper's argument, selection, Flatpak, hold and
ERR-trap rules offline; no host packages are changed (same copied-helper and
fixture-PATH pattern as tests/test_update_reliability.py)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).parents[1] / 'src'


class UpdateHelperGuardrailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.helper = self.root / 'spaced-update-helper'
        # Substitute only the lock and guard pathnames; the helper logic runs
        # verbatim and every package command is a fixture executable in PATH.
        self.helper.write_text((SOURCE / 'spaced-update-helper').read_text().replace(
            '/run/lock/spaced-update.lock', str(self.root / 'lock')).replace(
            '/usr/lib/spaced-linux/spaced-update-apt-guard', str(self.root / 'guard')))
        self.guard = self.root / 'guard'
        self.guard.write_text((SOURCE / 'spaced-update-apt-guard').read_text())
        self.guard.chmod(0o755)
        stub = self.root / 'command-stub'
        stub.write_text('''#!/usr/bin/python3
import json, os, pathlib, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ['COMMAND_LOG'], 'a') as out:
    out.write(json.dumps([name] + args) + '\\n')
if name == os.environ.get('FAIL_COMMAND') and (not os.environ.get('FAIL_ARG') or os.environ['FAIL_ARG'] in args):
    print('fixture failure: ' + name)
    sys.exit(42)
if name == 'dpkg-query': print(os.environ.get('DPKG_STATUS', 'installed'), end='')
if name == 'apt-get' and '--simulate' in args: print(os.environ.get('APT_PLAN', 'Inst libexample [1] (2 Devuan:ceres [amd64])'))
if name == 'flatpak' and 'list' in args: print('user\\nsystem\\ndefault\\nextra\\nextra')
if name == 'apt-mark': print(os.environ.get('HELD', ''))
if name == 'stat': print(os.environ.get('GUARD_METADATA', '0 755'))
''')
        stub.chmod(0o755)
        for name in ('apt-get', 'apt', 'dpkg', 'dpkg-query', 'apt-mark', 'flatpak',
                     'update-initramfs', 'update-grub', 'stat'):
            (self.root / name).symlink_to(stub)
        self.log = self.root / 'commands.jsonl'
        self.env = {**os.environ, 'PATH': f'{self.root}:/usr/bin:/bin', 'COMMAND_LOG': str(self.log)}

    def run_helper(self, *args, **env):
        result = subprocess.run(['bash', str(self.helper), *args], env={**self.env, **env},
                                capture_output=True, text=True, timeout=10)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return result, calls

    def test_refresh_and_all_reject_extra_arguments(self):
        for args in (('apt-refresh', 'libexample'), ('apt-refresh', '--fix-broken'), ('all', 'libexample')):
            with self.subTest(args=args):
                result, _ = self.run_helper(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn('Unexpected update arguments.', result.stdout)

    def test_apt_install_without_a_selection_errors(self):
        result, calls = self.run_helper('apt-install')
        self.assertEqual(result.returncode, 2)
        self.assertIn('No APT packages were selected.', result.stdout)
        self.assertEqual(calls, [])

    def test_install_remove_instruction_suffix_is_not_a_selection(self):
        for package in ('libexample-', 'libexample+', 'libexample-:amd64'):
            with self.subTest(package=package):
                result, calls = self.run_helper('apt-install', package)
                self.assertEqual(result.returncode, 2)
                self.assertIn(f'Invalid or uninstalled APT package: {package}', result.stdout)
                self.assertFalse(any(call[0] == 'apt-get' for call in calls))

    def test_package_must_be_reported_installed_by_dpkg(self):
        result, calls = self.run_helper('apt-install', 'libexample', DPKG_STATUS='not-installed')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Invalid or uninstalled APT package: libexample', result.stdout)
        self.assertFalse(any(call[0] == 'apt-get' for call in calls))
        self.log.unlink()
        result, calls = self.run_helper('apt-install', 'libexample', DPKG_STATUS='installed')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any('install' in call and 'libexample' in call for call in calls))

    def test_all_mode_updates_only_extra_installations_never_user_system_default(self):
        result, calls = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(['flatpak', 'list', '--all', '--columns=installation'], calls)
        updates = [call for call in calls if call[:2] == ['flatpak', 'update']]
        self.assertEqual(updates, [['flatpak', 'update', '--noninteractive', '-y', '--system'],
                                   ['flatpak', 'update', '--noninteractive', '-y', '--installation=extra']])
        for call in calls:
            for forbidden in ('--installation=user', '--installation=system', '--installation=default'):
                self.assertNotIn(forbidden, call)

    def test_held_packages_log_the_named_warning(self):
        result, _ = self.run_helper('all', HELD='linux-image-amd64')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('SPACED_WARNING:Some packages are held', result.stdout)
        self.assertIn('linux-image-amd64', result.stdout)
        result, _ = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('SPACED_WARNING', result.stdout)

    def test_err_trap_reports_the_stopped_update(self):
        result, calls = self.run_helper('all', FAIL_COMMAND='apt-get', FAIL_ARG='update')
        self.assertEqual(result.returncode, 42)
        self.assertIn('Update stopped (status 42)', result.stdout)
        self.assertIn('completed package transactions are preserved.', result.stdout)
        self.assertNotIn('SPACED_STEP:100:', result.stdout)


if __name__ == '__main__':
    unittest.main()
