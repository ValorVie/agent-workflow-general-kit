"""安裝器只在 scratch 演練；systemctl 與 crontab 都用假程式。"""
import os
import contextlib
import importlib
import io
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.env = dict(os.environ, BACKGROUND_TASK_ROOT=str(self.base / "registry"))
        self.ctl = self.base / "systemctl"
        self.ctl.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$CTL_LOG"\n')
        self.ctl.chmod(0o775)
        self.env.update(SYSTEMCTL_BIN=str(self.ctl), CTL_LOG=str(self.base / "ctl.log"))
        for name in ("uv", "herdr", "bd", "codex"):
            fake = self.base / name
            fake.write_text('#!/bin/sh\nexit 0\n')
            fake.chmod(0o775)
        self.env["PATH"] = str(self.base) + ":/usr/bin:/bin"
        fake = self.base / "crontab"
        fake.write_text(f'#!{sys.executable}\n' + '''import os,sys
from pathlib import Path
p=Path(os.environ["CRON_FILE"])
if sys.argv[1]=="-l":
 if not p.exists():
  print("no crontab for test",file=sys.stderr);sys.exit(1)
 print(p.read_text(),end="")
elif sys.argv[1]=="-":p.write_text(sys.stdin.read())
elif sys.argv[1]=="-r":p.unlink()
else:sys.exit(2)
''')
        fake.chmod(0o775)
        self.env.update(CRONTAB_BIN=str(fake), CRON_FILE=str(self.base / "cron.txt"))

    def run_tool(self, name, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPTS / name), *args], env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def test_timer_preview_apply_repeat_drift_rollback(self):
        target = self.base / "units"
        args = ["--unit-dir", str(target)]
        self.run_tool("schedule-install.py", *args)
        self.assertFalse(target.exists())
        self.assertFalse((self.base / "registry").exists())
        self.run_tool("schedule-install.py", *args, "--apply", ok=False)
        self.assertFalse(target.exists())
        self.run_tool("schedule-install.py", *args, "--apply", "--reviewed")
        self.assertEqual(len(list(target.iterdir())), 3)
        self.assertTrue((self.base / "registry/install" / str(os.getuid()) / "timer.json").is_file())
        self.assertIn("無需異動", self.run_tool("schedule-install.py", *args, "--apply", "--reviewed"))
        unit = target / "herdr-lead-fallback.timer"
        original = unit.read_text()
        unit.write_text("drift")
        self.run_tool("schedule-install.py", *args, "--rollback", "--apply", "--reviewed", ok=False)
        self.assertEqual(unit.read_text(), "drift")
        unit.write_text(original)
        self.run_tool("schedule-install.py", *args, "--rollback", "--apply", "--reviewed")
        self.assertEqual(list(target.iterdir()), [])
        self.assertIn("disable --now", (self.base / "ctl.log").read_text())

    def test_cron_preview_apply_repeat_drift_rollback(self):
        table = self.base / "cron.txt"
        table.write_text("# keep user job\n0 1 * * * date\n")
        before = table.read_text()
        self.run_tool("cron-install.py")
        self.assertEqual(table.read_text(), before)

        self.assertFalse((self.base / "registry").exists())
        self.run_tool("cron-install.py", "--apply", ok=False)
        self.run_tool("cron-install.py", "--apply", "--reviewed")
        installed = table.read_text()
        self.assertTrue((self.base / "registry/install" / str(os.getuid()) / "cron-before.txt").is_file())
        self.assertTrue(installed.startswith(before))
        self.assertIn("--backup --all", installed)
        self.assertIn("無需異動", self.run_tool("cron-install.py", "--apply", "--reviewed"))
        table.write_text(installed + "# user changed\n")
        self.run_tool("cron-install.py", "--rollback", "--apply", "--reviewed", ok=False)
        self.assertIn("user changed", table.read_text())
        table.write_text(installed)
        self.run_tool("cron-install.py", "--rollback", "--apply", "--reviewed")
        self.assertEqual(table.read_text(), before)

    def test_dnd_stdin_pipeline_template(self):
        unit = (SCRIPTS.parent / 'templates/systemd-dnd/herdr-dnd-bot.service').read_text()
        for forbidden in ('LoadCredential', 'RuntimeDirectory', 'CREDENTIALS_DIRECTORY', 'ExecStartPre='):
            self.assertNotIn(forbidden, unit)
        command = next(line.removeprefix('ExecStart=') for line in unit.splitlines() if line.startswith('ExecStart='))
        self.assertEqual(shlex.split(command)[:4], ['/bin/bash', '--noprofile', '--norc', '-c'])
        unset = next(line.removeprefix('UnsetEnvironment=').split() for line in unit.splitlines() if line.startswith('UnsetEnvironment='))
        self.assertTrue({'SHELLOPTS', 'BASHOPTS', 'BASH_ENV', 'ENV'} <= set(unset))
        self.assertTrue(shlex.split(command)[4].startswith('set +x +a;'))
        self.assertIn('set -o pipefail;', command)
        self.assertIn('/usr/bin/systemd-creds --user decrypt --name=discord-bot-token "@CREDENTIAL@" -', command)

    def shell_option_result(self, option):
        unit = (SCRIPTS.parent / 'templates/systemd-dnd/herdr-dnd-bot.service').read_text()
        command = next(line.removeprefix('ExecStart=') for line in unit.splitlines() if line.startswith('ExecStart='))
        unset = next(line.removeprefix('UnsetEnvironment=').split() for line in unit.splitlines() if line.startswith('UnsetEnvironment='))
        secret = 'synthetic-shell-option-token'
        decrypt = self.base / 'decrypt'
        decrypt.write_text(f'#!{sys.executable}\nimport sys\nsys.stdout.write({secret!r})\n')
        decrypt.chmod(0o775)
        bot = self.base / 'bot.py'
        bot.write_text('''import sys
from pathlib import Path
with open(0, encoding='utf-8') as stream:
    token = stream.read().strip()
assert token
for metadata in ('cmdline', 'environ'):
    assert token.encode() not in (Path('/proc/self') / metadata).read_bytes(), 'token found in process metadata'
print('STARTED')
''')
        command = command.replace('$$', '$').replace('%%', '%').replace('/usr/bin/systemd-creds', str(decrypt))
        command = command.replace('/usr/bin/env uv run --python 3.14 --locked --script @BOT_SCRIPT@', shlex.join([sys.executable, str(bot)]))
        env = dict(self.env, SHELLOPTS=option, PYTHONDONTWRITEBYTECODE='1')
        env = {key: value for key, value in env.items() if key not in unset}
        p = subprocess.run(shlex.split(command), cwd=self.base, env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, 'shell option leaked token or stopped startup')
        self.assertEqual(p.stdout.strip(), 'STARTED')
        self.assertNotIn(secret, p.stdout + p.stderr)

    def test_dnd_shell_allexport_does_not_expose_token(self):
        self.shell_option_result('allexport')

    def test_dnd_shell_xtrace_does_not_expose_token(self):
        self.shell_option_result('xtrace')

    def test_dnd_pipeline_checks_decrypt_before_start(self):
        unit = (SCRIPTS.parent / 'templates/systemd-dnd/herdr-dnd-bot.service').read_text()
        command = next(line.removeprefix('ExecStart=') for line in unit.splitlines() if line.startswith('ExecStart='))
        fake = self.base / 'decrypt'
        fake.write_text(f'#!{sys.executable}\n' + '''import os, sys
if os.environ['DECRYPT_CASE'] != 'empty-failure':
    sys.stdout.write('synthetic-token')
sys.exit(0 if os.environ['DECRYPT_CASE'] == 'success' else 7)
''')
        fake.chmod(0o775)
        fake_bot = self.base / 'bot.py'
        fake_bot.write_text("import os, sys\nprint('STARTED', flush=True)\nassert sys.stdin.read() == 'synthetic-token'\nassert 'dnd_token' not in os.environ\n")
        # 解開 unit 檔的 systemd dollar／percent escaping；執行相同 Bash 內容。
        command = command.replace('$$', '$').replace('%%', '%').replace('/usr/bin/systemd-creds', str(fake))
        command = command.replace('/usr/bin/env uv run --python 3.14 --locked --script @BOT_SCRIPT@', shlex.join([sys.executable, str(fake_bot)]))
        before = set(self.base.rglob('*'))
        for case in ('success', 'empty-failure', 'partial-failure'):
            with self.subTest(case=case):
                # 即使同名變數原本在環境內，也不能把解密後 token 匯出給 bot。
                env = dict(self.env, DECRYPT_CASE=case, dnd_token='old-exported-value', PYTHONDONTWRITEBYTECODE='1')
                result = subprocess.run(shlex.split(command), cwd=self.base, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0 if case == 'success' else 7, result.stderr)
                self.assertEqual(result.stdout.strip(), 'STARTED' if case == 'success' else '')
                self.assertNotIn('synthetic-token', result.stdout + result.stderr)
                self.assertEqual(set(self.base.rglob('*')), before)

    def test_dnd_upgrade_legacy_template_via_rollback(self):
        install = importlib.import_module('schedule-install')
        target = self.base / 'units'
        args = ['--set', 'dnd', '--unit-dir', str(target)]
        self.run_tool('schedule-install.py', *args, '--apply', '--reviewed')
        unit = target / 'herdr-dnd-bot.service'
        desired = unit.read_text()
        legacy = '\n'.join('LoadCredentialEncrypted=discord-bot-token:/synthetic/old.cred\nExecStart=/usr/bin/env uv run --python 3.14 --locked --script /synthetic/old-bot.py' if line.startswith('ExecStart=') else line for line in desired.splitlines()) + '\n'
        unit.write_text(legacy)
        manifest = self.base / 'registry/install' / str(os.getuid()) / 'dnd.json'
        record = json.loads(manifest.read_text())
        for field in ('files', 'planned_files'):
            record[field][unit.name] = install.sha(legacy)
        manifest.write_text(json.dumps(record))
        before = {p: p.read_bytes() for p in (*target.iterdir(), manifest)}
        log = self.base / 'ctl.log'
        log_before = log.read_text()
        self.run_tool('schedule-install.py', *args)
        self.run_tool('schedule-install.py', *args, '--rollback')
        self.assertIn('範本已變', self.run_tool('schedule-install.py', *args, '--apply', '--reviewed', ok=False))
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertEqual(log.read_text(), log_before)
        self.run_tool('schedule-install.py', *args, '--rollback', '--apply', '--reviewed')
        self.assertFalse(manifest.exists())
        self.assertEqual(json.loads(manifest.with_suffix('.rolled-back.json').read_text()), record)
        self.assertEqual(list(target.iterdir()), [])
        self.run_tool('schedule-install.py', *args, '--apply', '--reviewed')
        self.assertEqual(unit.read_text(), desired)
        self.assertNotIn('LoadCredentialEncrypted', unit.read_text())
        self.assertIn('set -o pipefail;', unit.read_text())
        self.assertIn('無需異動', self.run_tool('schedule-install.py', *args, '--apply', '--reviewed'))
        self.assertIn('disable --now herdr-dnd-bot.service', log.read_text())
        self.assertNotIn('enable --now herdr-dnd-bot.service', log.read_text())

    def test_f9_every_install_write_can_rollback_and_resume(self):
        install = importlib.import_module('schedule-install')
        original = install.runs.atomic
        def scenario(index=0, after=False, resume=False, control_index=0, rollback_index=0):
            case = self.base / f'case-{index}-{after}-{resume}-{control_index}-{rollback_index}'
            units, registry = case / 'units', case / 'registry'
            argv = ['schedule-install.py', '--set', 'dnd', '--unit-dir', str(units), '--apply', '--reviewed']
            writes, controls = [], []
            def atomic(path, text):
                writes.append(path)
                if len(writes) == index and not after:
                    raise OSError('synthetic write failure')
                original(path, text)
                if len(writes) == index and after:
                    raise OSError('synthetic failure after write')
            def control(*args):
                controls.append(args)
                missing = args[:2] == ('disable', '--now') and not (units / args[2]).is_file()
                return SimpleNamespace(returncode=1 if missing or len(controls) == control_index else 0)
            with patch.dict(os.environ, BACKGROUND_TASK_ROOT=str(registry)), patch.object(install.shutil, 'which', return_value='/synthetic-tool'), \
                 patch.object(install, 'control', side_effect=control), contextlib.redirect_stdout(io.StringIO()):
                with patch.object(sys, 'argv', argv), patch.object(install.runs, 'atomic', side_effect=atomic):
                    if index or control_index:
                        with self.assertRaises((OSError, RuntimeError)): install.main()
                    else:
                        install.main()
                count = len(writes)
                manifest = registry / 'install' / str(os.getuid()) / 'dnd.json'
                if resume:
                    with patch.object(sys, 'argv', argv): install.main()
                if rollback_index:
                    removed = 0
                    original_unlink = Path.unlink
                    def unlink(path, *args, **kwargs):
                        nonlocal removed
                        removed += 1
                        if removed == rollback_index and not after:
                            raise OSError('synthetic removal failure')
                        original_unlink(path, *args, **kwargs)
                        if removed == rollback_index and after:
                            raise OSError('synthetic failure after removal')
                    def backup(path, text):
                        if rollback_index == 6 and path.name.endswith('.rolled-back.json') and not after:
                            raise OSError('synthetic rollback record failure')
                        original(path, text)
                        if rollback_index == 6 and path.name.endswith('.rolled-back.json') and after:
                            raise OSError('synthetic failure after rollback record')
                    with patch.object(sys, 'argv', argv + ['--rollback']), patch.object(Path, 'unlink', unlink), patch.object(install.runs, 'atomic', side_effect=backup):
                        with self.assertRaises(OSError): install.main()
                with patch.object(sys, 'argv', argv + ['--rollback']): install.main()
                self.assertFalse(manifest.exists())
                self.assertFalse((registry / 'global/herdr-dnd-bot.md').exists())
                self.assertFalse(any(units.glob('*')))
                with patch.object(sys, 'argv', argv): install.main()
                self.assertEqual(len(json.loads(manifest.read_text())['files']), 3)
                with patch.object(sys, 'argv', argv + ['--rollback']): install.main()
            self.assertTrue(all(args[2] != 'herdr-dnd-bot.service' for args in controls if args[:2] == ('enable', '--now')))
            return count
        count = scenario()
        self.assertGreater(count, 3)
        for index in range(1, count + 1):
            for after in (False, True):
                for resume in (False, True):
                    with self.subTest(write=index, after=after, resume=resume):
                        scenario(index, after, resume)
        for index in range(1, 4):
            for resume in (False, True):
                with self.subTest(control=index, resume=resume):
                    scenario(control_index=index, resume=resume)
        for index in range(1, 7):
            for after in (False, True):
                with self.subTest(rollback=index, after=after):
                    scenario(rollback_index=index, after=after)
        print(json.dumps(dict(install_write_points=count, failure_scenarios=count * 4 + 18)))



if __name__ == "__main__":
    unittest.main()
