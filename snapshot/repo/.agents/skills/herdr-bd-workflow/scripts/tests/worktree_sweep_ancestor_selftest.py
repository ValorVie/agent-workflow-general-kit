"""主線前進與倒退的真實 Git 測試，只處理暫存 repo。"""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('base', Path(__file__).with_name('worktree_simple_selftest.py'))
base = importlib.util.module_from_spec(spec); spec.loader.exec_module(base)
spec = importlib.util.spec_from_file_location('sweep', Path(__file__).resolve().parents[1] / 'worktree-sweep.py')
sweep = importlib.util.module_from_spec(spec); spec.loader.exec_module(sweep)

class Mainline(base.Rules):
    def scan(self):
        self.age_index()
        with patch.object(sweep.simple, 'process_dirs', return_value=[]):
            main, rows = sweep.scan(self.repo, [], [], self.g(self.repo, 'rev-parse', 'main').strip(), mainline='local:main')
        self.assertEqual(rows[0]['class'], '可清')
        return main, rows

    def advance(self):
        (self.repo / 'file').write_text('main advanced\n')
        self.g(self.repo, 'commit', '-am', 'advance')
        return self.g(self.repo, 'rev-parse', 'main').strip()

    def apply(self, main, rows):
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep, 'pane_dirs', return_value=[]):
            return sweep.apply(self.repo, main, rows)

    def test_forward_after_scan_allows_cleanup(self):
        main, rows = self.scan()
        self.advance()
        self.assertFalse(self.apply(main, rows))
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.g(self.repo, 'branch', '--list', 'work').strip(), 'work')

    def test_forward_during_cleanup_allows_cleanup(self):
        main, rows = self.scan()
        def advance_during_check(path):
            self.advance()
            return False
        with patch.object(sweep, 'has_nested_git', side_effect=advance_during_check):
            self.assertFalse(self.apply(main, rows))
        self.assertFalse(self.wt.exists())

    def test_rewind_after_scan_keeps_worktree(self):
        self.advance()
        main, rows = self.scan()
        self.g(self.repo, 'update-ref', 'refs/heads/main', self.main)
        self.assertTrue(self.apply(main, rows))
        self.assertTrue(self.wt.is_dir())

    def test_rewind_during_cleanup_keeps_worktree(self):
        self.advance()
        main, rows = self.scan()
        def rewind_during_check(path):
            self.g(self.repo, 'update-ref', 'refs/heads/main', self.main)
            return False
        with patch.object(sweep, 'has_nested_git', side_effect=rewind_during_check):
            self.assertTrue(self.apply(main, rows))
        self.assertTrue(self.wt.is_dir())

    def test_rewritten_mainline_keeps_worktree(self):
        advanced = self.advance()
        main, rows = self.scan()
        tree = self.g(self.repo, 'rev-parse', advanced + '^{tree}').strip()
        rewritten = self.g(self.repo, 'commit-tree', tree, '-p', self.main, '-m', 'rewrite').strip()
        self.g(self.repo, 'update-ref', 'refs/heads/main', rewritten)
        self.assertTrue(self.apply(main, rows))
        self.assertTrue(self.wt.is_dir())

    def test_reference_change_during_cleanup_keeps_worktree(self):
        self.age_index()
        self.g(self.repo, 'update-ref', 'refs/remotes/origin/main', self.main)
        self.g(self.repo, 'update-ref', 'refs/remotes/origin/master', self.main)
        self.g(self.repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')
        with patch.object(sweep.simple, 'process_dirs', return_value=[]):
            main, rows = sweep.scan(self.repo, [], [], self.main, mainline='remote')
        def change_reference(path):
            self.g(self.repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/master')
            return False
        with patch.object(sweep, 'has_nested_git', side_effect=change_reference):
            self.assertTrue(self.apply(main, rows))
        self.assertTrue(self.wt.is_dir())

    def test_candidate_head_change_keeps_worktree(self):
        main, rows = self.scan()
        (self.wt / 'file').write_text('candidate advanced')
        self.g(self.wt, 'commit', '-am', 'candidate advanced')
        self.assertTrue(self.apply(main, rows))
        self.assertTrue(self.wt.is_dir())

    def test_ancestor_lookup_failure_is_not_success(self):
        self.assertFalse(sweep.mainline_descends_from(self.repo, 'missing-commit', self.main))

if __name__ == '__main__':
    unittest.main()
