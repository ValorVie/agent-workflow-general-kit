"""提交前自測執行器的隔離測試。"""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('guard_tests', ROOT / 'tools/git-hooks/guard-tests.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class GuardTests(unittest.TestCase):
    def test_actual_hook_covers_table_and_dispatch_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'repo'; root.mkdir()
            control = Path(tmp) / 'control'
            for name in ('.agents/skills/herdr-bd-workflow', 'docs/agents'):
                dest = root / name; dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(ROOT / name, dest, ignore=shutil.ignore_patterns('__pycache__'))
            for name in ('tools/git-hooks/guard-tests.tsv', 'tools/git-hooks/guard-tests.py'):
                dest = root / name; dest.parent.mkdir(parents=True, exist_ok=True); shutil.copy(ROOT / name, dest)
            hook = control / '.beads/hooks/pre-commit'; hook.parent.mkdir(parents=True)
            fd = os.open(hook, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o755)
            with os.fdopen(fd, 'wb') as stream:
                stream.write((ROOT / '.beads/hooks/pre-commit').read_bytes())
            runner = control / 'tools/git-hooks/guard-tests.py'; runner.parent.mkdir(parents=True)
            shutil.copy(ROOT / 'tools/git-hooks/guard-tests.py', runner)
            record = root / 'tools/git-hooks/tests/test_codex_rules_limit.py'; record.parent.mkdir(parents=True)
            record.write_text('pass\n')
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, env=env, capture_output=True, text=True, timeout=90)
            for args in (('init', '-q'), ('config', 'user.name', 'fixture'), ('config', 'user.email', 'fixture@example.invalid'),
                         ('add', '.'), ('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'baseline')):
                result = git(*args); self.assertEqual(result.returncode, 0, result.stderr)
            record.write_text('raise SystemExit(1)\n'); self.assertEqual(git('add', str(record)).returncode, 0)
            result = git('-c', f'core.hooksPath={hook.parent}', 'commit', '-qm', 'bad')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('test_codex_rules_limit.py', result.stderr)
            record.write_text('pass\n'); self.assertEqual(git('add', str(record)).returncode, 0)
            fixture = root / '.agents/skills/herdr-bd-workflow/scripts/tests/fixtures/agent_dispatch_prompts.json'
            fixture.write_text(fixture.read_text() + '\n'); self.assertEqual(git('add', str(fixture)).returncode, 0)
            result = git('-c', f'core.hooksPath={hook.parent}', 'commit', '-qm', 'fixture')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('--suite lanes-start', result.stdout + result.stderr)
            table = root / 'tools/git-hooks/guard-tests.tsv'
            contents = table.read_text()
            self.assertEqual(git('rm', '--cached', str(table)).returncode, 0)
            self.assertTrue(table.exists())
            result = git('-c', f'core.hooksPath={hook.parent}', 'commit', '-qm', 'delete-table')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('對照表已刪除', result.stderr)
            table.write_text(''); self.assertEqual(git('add', str(table)).returncode, 0)
            result = git('-c', f'core.hooksPath={hook.parent}', 'commit', '-qm', 'empty-table')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('對照表沒有測試項目', result.stderr)
            table.write_text(contents)

    def test_old_branch_and_staged_addition_missing_from_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, env=env, capture_output=True, text=True, check=True)
            git('init', '-q'); git('config', 'user.name', 'fixture'); git('config', 'user.email', 'fixture@example.invalid')
            (root / 'doc').write_text('old'); git('add', 'doc'); git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'old')
            command = ['uv', 'run', '--python', '3.14', '--no-project', '--offline', 'python', str(ROOT / 'tools/git-hooks/guard-tests.py')]
            old = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True)
            self.assertEqual(old.returncode, 0, old.stderr)
            self.assertIn('比提交前測試舊', old.stdout)
            table = root / 'tools/git-hooks/guard-tests.tsv'; table.parent.mkdir(parents=True)
            table.write_text('a\tpython test.py\t5\n'); git('add', str(table)); table.unlink()
            missing = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(missing.returncode, 0)

    def test_mapping_deduplicates_and_preserves_sources(self):
        rows = [('a/*', ('python', 'test.py'), 5), ('b/*', ('python', 'test.py'), 5)]
        selected = guard.select(rows, ['a/a.py', 'b/b.py', 'irrelevant'])
        self.assertEqual(list(selected), [(('python', 'test.py'), 5)])
        self.assertEqual(selected[(('python', 'test.py'), 5)], ['a/a.py', 'b/b.py'])

    def test_suites_share_one_runner_invocation(self):
        prefix = ('uv', 'run', 'python', 'tests/selftest-all.py')
        rows = [('a', prefix + ('--suite', 'one'), 20), ('a', prefix + ('--suite', 'two'), 30),
                ('b', prefix + ('--suite', 'one'), 20)]
        chosen = guard.select(rows, ['a', 'b'])
        self.assertEqual(chosen, {(prefix + ('--suite', 'one', '--suite', 'two'), 50): ['a', 'b']})

    def test_bad_table_and_missing_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'mapping.tsv'
            self.assertIsNone(guard.read_table(path))
            path.write_text('bad\tvalue\n')
            with self.assertRaises(ValueError):
                guard.read_table(path)
            path.write_text('# only comment\n')
            with self.assertRaises(ValueError):
                guard.read_table(path)

    def test_failure_and_timeout_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / '.agents/skills/herdr-bd-workflow/scripts'
            scripts.mkdir(parents=True)
            (scripts / 'selftest_env.py').write_text('def test_environment(): return {}\n')
            with patch.object(guard.subprocess, 'run', side_effect=guard.subprocess.TimeoutExpired('test', 1)):
                self.assertEqual(guard.execute(root, {(('python', 'test.py'), 1): ['a']}), 1)
            with patch.object(guard.subprocess, 'run', return_value=SimpleNamespace(returncode=3, stdout='', stderr='failed')):
                self.assertEqual(guard.execute(root, {(('python', 'test.py'), 1): ['a']}), 1)
            with patch.object(guard.subprocess, 'run', side_effect=OSError('missing')):
                self.assertEqual(guard.execute(root, {(('python', 'test.py'), 1): ['a']}), 1)

    def test_uses_current_repository_and_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            table = root / 'tools/git-hooks/guard-tests.tsv'
            table.parent.mkdir(parents=True)
            table.write_text('change.py\tpython test.py\t5\n')
            with patch.object(guard.sys, 'argv', ['guard-tests.py']), \
                 patch.object(guard.subprocess, 'check_output', side_effect=[str(root)+'\n', b'', b'change.py\0']), \
                 patch.object(guard, 'execute', return_value=0) as run:
                self.assertEqual(guard.main(), 0)
            self.assertEqual(run.call_args.args[0], root)
            self.assertIn((('python', 'test.py'), 5), run.call_args.args[1])


if __name__ == '__main__':
    unittest.main()
