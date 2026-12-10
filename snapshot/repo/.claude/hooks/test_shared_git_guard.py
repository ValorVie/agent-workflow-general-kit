import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PATH = Path(__file__).with_name('shared-git-guard.py')
spec = importlib.util.spec_from_file_location('guard', PATH)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

class SharedGit(unittest.TestCase):
    def test_recorded_merge(self):
        if os.environ.get('C98LA_NEGATIVE_CONTROL') == '1':
            guard.decide = lambda *args: None
        self.assertEqual(guard.decide('git merge --no-ff stack2-x', '/shared', lambda p: p == '/shared')[0], 'merge')
    def test_decision_table(self):
        check = lambda cmd, cwd='/shared': bool(guard.decide(cmd, cwd, lambda p: p == '/shared'))
        for cmd in ('cd /shared && git pull', 'git -C /shared rebase master', 'git stash', 'git stash pop', 'git checkout branch', 'git switch -c x', 'git merge x 2>&1 | tail -3', 'env GIT_EDITOR=true git merge x'):
            self.assertTrue(check(cmd), cmd)
        for cmd in ('git merge-tree a b', 'git stash list', 'git checkout HEAD -- file', 'git merge --abort', "ssh app-host-1 'git pull'", 'echo "git merge"', "cat <<'END'\ngit merge x\nEND", 'git -C "$W" merge x'):
            self.assertFalse(check(cmd), cmd)
        self.assertFalse(check('git pull', '/other'))
    def test_r2_regressions(self):
        check = lambda cmd: bool(guard.decide(cmd, '/linked', lambda p: p == '/shared'))
        self.assertTrue(check('cd /shared 2>&1 && git pull'))
        self.assertFalse(check('cd /other 2>&1 && git pull'))
        self.assertFalse(guard.decide("printf '%s' ';' git pull", '/shared', lambda p: True))
        self.assertFalse(guard.decide("cat <<'END'\n END\ngit pull\nEND", '/shared', lambda p: True))

    def test_probe_error_redacts_details(self):
        from unittest.mock import patch
        import contextlib, io
        err = io.StringIO()
        with patch.object(guard.subprocess, 'run', side_effect=TimeoutError('sensitive')), contextlib.redirect_stderr(err):
            self.assertFalse(guard.is_shared('/shared'))
        self.assertIn('TimeoutError', err.getvalue())
        self.assertNotIn('sensitive', err.getvalue())

    def test_real_repositories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'repo'; root.mkdir()
            other = Path(tmp)/'other'; other.mkdir()
            def git(cwd, *args):
                subprocess.run(['git', *args], cwd=cwd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            git(root, 'init'); git(root, '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-m', 'init')
            git(other, 'init')
            linked = Path(tmp)/'linked'; git(root, 'worktree', 'add', '-b', 'linked', str(linked))
            for hook in (root, linked):
                self.assertTrue(guard.is_shared(str(root), hook))
                self.assertFalse(guard.is_shared(str(linked), hook))
                self.assertFalse(guard.is_shared(str(other), hook))
                self.assertFalse(guard.is_shared(str(root/'missing'), hook))
    def test_invalid_json(self):
        p = subprocess.run([os.sys.executable, str(PATH)], input='{', text=True, capture_output=True)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout, '')

if __name__ == '__main__': unittest.main()
