"""無網路拋棄式 Git 測試；不讀取任何專用金鑰。"""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('simple', Path(__file__).resolve().parents[1] / 'worktree_simple.py')
simple = importlib.util.module_from_spec(spec)
spec.loader.exec_module(simple)

class Rules(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.g(self.repo, 'init', '-b', 'main')
        self.g(self.repo, 'config', 'user.name', 'Test')
        self.g(self.repo, 'config', 'user.email', 'test@example.invalid')
        (self.repo / 'file').write_text('base\n')
        self.g(self.repo, 'add', 'file')
        self.g(self.repo, 'commit', '-m', 'base')
        self.main = self.g(self.repo, 'rev-parse', 'HEAD').strip()
        self.wt = self.root / 'wt'
        self.g(self.repo, 'worktree', 'add', '-b', 'work', str(self.wt))
        self.row = {'worktree': str(self.wt), 'branch': 'work', 'HEAD': self.main}
        self.p = patch.object(simple, 'process_dirs', return_value=[])
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.temp.cleanup()

    def g(self, cwd, *args):
        return subprocess.run(['git', *args], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode()

    def age_index(self, seconds=90000):
        index = Path(self.g(self.wt, 'rev-parse', '--path-format=absolute', '--git-path', 'index').strip())
        os.utime(index, (time.time()-seconds, time.time()-seconds))

    def classify(self):
        return simple.classify(self.row, [], self.main)

    def test_new_merged_waits_and_old_merged_eligible(self):
        self.assertEqual(self.classify()['class'], '保留')
        self.age_index()
        self.assertEqual(self.classify()['class'], '可清')

    def test_merged_clean_removes_disposable_tree(self):
        self.age_index()
        simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertFalse(self.wt.exists())

    def test_busy_at_removal_preserves_disposable_tree(self):
        self.age_index()
        with patch.object(simple, 'busy', side_effect=[False, True]):
            with self.assertRaises(RuntimeError):
                simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertTrue(self.wt.is_dir())

    def test_manual_skip_worktree_hides_changed_file(self):
        self.g(self.wt, 'update-index', '--skip-worktree', 'file')
        (self.wt / 'file').write_text('hidden change')
        self.age_index()
        result = self.classify()
        self.assertEqual(result['class'], '保留')
        self.assertIn('skip-worktree', result['reason'])

    def test_process_and_pane_protect(self):
        self.age_index()
        with patch.object(simple, 'process_dirs', return_value=[self.wt]):
            self.assertEqual(self.classify()['class'], '保留')
        self.assertEqual(simple.classify(self.row, [self.wt], self.main)['class'], '保留')

    def test_unmerged_age_and_push_failure_preserves_tree(self):
        (self.wt / 'file').write_text('new\n')
        self.g(self.wt, 'commit', '-am', 'new')
        self.row['HEAD'] = self.g(self.wt, 'rev-parse', 'HEAD').strip()
        self.age_index(8*86400)
        self.assertEqual(self.classify()['class'], '保留')
        with patch.object(simple.time, 'time', return_value=time.time()+8*86400):
            self.assertEqual(self.classify()['class'], '可清')
            with self.assertRaises((RuntimeError, subprocess.SubprocessError)):
                simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertTrue(self.wt.is_dir())

    def test_failed_push_never_removes(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        (self.wt / 'file').write_text('changed\n')
        self.g(self.wt, 'commit', '-am', 'change')
        self.row['HEAD'] = self.g(self.wt, 'rev-parse', 'HEAD').strip()
        self.age_index(8*86400)
        real_git = simple.git
        def fail_push(path, *args, **kwargs):
            if 'push' in args:
                raise subprocess.CalledProcessError(1, ['git', 'push'])
            return real_git(path, *args, **kwargs)
        with patch.object(simple.time, 'time', return_value=time.time()+8*86400), patch.object(simple, 'git', side_effect=fail_push):
            with self.assertRaises(subprocess.CalledProcessError):
                simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertTrue(self.wt.is_dir())

    def test_detached_unmerged_is_archived(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        self.g(self.wt, 'checkout', '--detach')
        (self.wt / 'file').write_text('detached change')
        self.g(self.wt, 'commit', '-am', 'detached')
        self.row['HEAD'] = self.g(self.wt, 'rev-parse', 'HEAD').strip()
        self.row['branch'] = ''
        self.age_index(8 * 86400)
        with patch.object(simple.time, 'time', return_value=time.time() + 8*86400):
            head = simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertEqual(self.g(remote, 'rev-parse', 'refs/heads/archive/worktree/wt').strip(), head)
        self.assertFalse(self.wt.exists())

    def test_two_versions_are_both_preserved(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        (self.wt / 'file').write_text('staged version')
        self.g(self.wt, 'add', 'file')
        (self.wt / 'file').write_text('working version')
        os.utime(self.wt / 'file', (time.time()-90000, time.time()-90000))
        self.age_index()
        head = simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertEqual(self.g(self.repo, 'show', head + ':file').strip(), 'working version')
        self.assertEqual(self.g(self.repo, 'show', head + '^:file').strip(), 'staged version')

    def test_staged_secret_blocks_before_objects(self):
        (self.wt / 'file').write_text('password=abcdefghijklmnop')
        self.g(self.wt, 'add', 'file')
        (self.wt / 'file').write_text('normal text')
        before = set((self.repo / '.git/objects').rglob('*'))
        with self.assertRaisesRegex(RuntimeError, '帳密'):
            simple.snapshot(self.wt)
        self.assertEqual(before, set((self.repo / '.git/objects').rglob('*')))

    def test_archive_local_bare_and_readback(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        (self.wt / 'file').write_text('changed\n')
        self.g(self.wt, 'commit', '-am', 'change')
        self.row['HEAD'] = self.g(self.wt, 'rev-parse', 'HEAD').strip()
        self.age_index(8 * 86400)
        with patch.object(simple.time, 'time', return_value=time.time() + 8*86400):
            head = simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.g(remote, 'rev-parse', 'refs/heads/archive/worktree/wt').strip(), head)
        self.assertEqual(self.g(self.repo, 'rev-parse', 'work').strip(), head)

    def test_dirty_snapshot_preserves_original_branch(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        (self.wt / 'new').write_text('ordinary text')
        os.utime(self.wt / 'new', (time.time()-90000, time.time()-90000))
        self.age_index()
        head = simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertEqual(self.g(self.repo, 'rev-parse', 'work').strip(), self.main)
        self.assertEqual(self.g(remote, 'rev-parse', 'refs/heads/archive/worktree/wt').strip(), head)
        self.assertEqual(self.g(self.repo, 'show', head + ':new').strip(), 'ordinary text')

    def test_env_and_credential_protect(self):
        self.age_index()
        (self.wt / '.env').write_text('test only')
        self.assertIn('環境設定', self.classify()['reason'])
        (self.wt / '.env').unlink()
        (self.wt / 'new').write_text('password=abcdefghijklmnop')
        before = set((self.repo / '.git/objects').rglob('*'))
        with self.assertRaisesRegex(RuntimeError, '帳密'):
            simple.snapshot(self.wt)
        self.assertEqual(before, set((self.repo / '.git/objects').rglob('*')))
        (self.wt / 'new').write_text('plain text')
        tree = simple.snapshot(self.wt)
        self.assertTrue(tree)

    def test_rule_parity_and_failure(self):
        self.assertTrue(simple.credential_hit(b'token=abcdefghijklmnop'))
        self.assertFalse(simple.credential_hit(b'token=small'))
        self.assertFalse(simple.credential_hit(b'token=selectabcdefghijk'))
        (self.wt / 'new').write_text('plain text')
        before = set((self.repo / '.git/objects').rglob('*'))
        with patch.object(simple, 'credential_hit', side_effect=ValueError('scanner failed')):
            with self.assertRaises(ValueError):
                simple.snapshot(self.wt)
        self.assertEqual(before, set((self.repo / '.git/objects').rglob('*')))

    def test_classify_does_not_refresh_index(self):
        # A stat-only change (same content, new mtime) must not make classify rewrite the index.
        self.age_index()
        index = Path(self.g(self.wt, 'rev-parse', '--path-format=absolute', '--git-path', 'index').strip())
        before = index.stat().st_mtime
        os.utime(self.wt / 'file', (time.time()-90000, time.time()-90000))
        self.classify()
        self.assertEqual(before, index.stat().st_mtime)

if __name__ == '__main__':
    unittest.main()
