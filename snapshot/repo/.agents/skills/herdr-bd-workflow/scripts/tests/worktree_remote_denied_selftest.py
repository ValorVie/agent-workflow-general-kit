"""本機 bare remote 驗證原分支與拒絕推送的行為。"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('base', Path(__file__).with_name('worktree_simple_selftest.py'))
base = importlib.util.module_from_spec(spec); spec.loader.exec_module(base)
spec = importlib.util.spec_from_file_location('sweep', Path(__file__).resolve().parents[1] / 'worktree-sweep.py')
sweep = importlib.util.module_from_spec(spec); spec.loader.exec_module(sweep)

class RemoteDenied(base.Rules):
    def setup_remote(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        (self.wt / 'file').write_text('new commit')
        self.g(self.wt, 'commit', '-am', 'new')
        self.row['HEAD'] = self.g(self.wt, 'rev-parse', 'HEAD').strip()
        self.row = next(row for row in sweep.worktrees(self.repo) if row['worktree'] == str(self.wt))
        self.age_index(8 * 86400)
        return remote

    def deny(self, remote):
        hook = remote / 'hooks/pre-receive'
        hook.write_text('#!/bin/sh\nprintf "remote: Write access to repository not granted.\\nremote: HTTP 403 denied\\n" >&2\nexit 1\n')
        hook.chmod(0o755)

    def test_existing_original_branch_skips_push(self):
        remote = self.setup_remote()
        self.g(self.repo, 'push', 'origin', self.row['HEAD'] + ':refs/heads/work')
        self.deny(remote)
        classify = sweep.simple.classify
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep.simple, 'classify', side_effect=lambda row, panes, upstream: classify(row, panes, upstream, now=time.time()+8*86400)):
            sweep.simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.g(remote, 'for-each-ref', '--format=%(refname)').strip(), 'refs/heads/work')

    def test_denied_daily_preserves_tree_without_alert(self):
        remote = self.setup_remote(); self.deny(remote)
        raw = self.row | {'class':'可清', 'mainline':'local:main', 'mainline_ref':'refs/heads/main', 'upstream':self.main, 'repo':'fixture', 'repo_path':str(self.repo), 'fetch_ok':True, 'size_kib':1, 'reason':'未合併'}
        snap = self.root / 'snapshot.json'; snap.write_text(json.dumps({'created':dt.datetime.now().isoformat()}))
        cfg = self.root / 'config.json'; cfg.write_text(json.dumps({'issues_repo':str(self.repo), 'snapshot_dir':str(self.root), 'log_root':str(self.repo), 'keep':2, 'review_alert_threshold':10, 'push_by_repo':{'fixture':{'enabled':True}}}))
        output = io.StringIO()
        classify = sweep.simple.classify
        with patch.object(sys, 'argv', ['worktree-sweep.py','--daily','--apply','--config',str(cfg)]), patch.object(sweep, 'snapshots', return_value=[str(snap)]), patch.object(sweep, 'collect', return_value=([raw], [])), patch.object(sweep, 'discover', return_value=[('fixture', self.repo)]), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep, 'has_nested_git', return_value=False), patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep.simple, 'remote', return_value=('origin', sweep.simple.ENV)), patch.object(sweep.simple, 'classify', side_effect=lambda row, panes, upstream: classify(row, panes, upstream, now=time.time()+8*86400)), contextlib.redirect_stdout(output):
            rc = sweep.main()
        log = self.repo / 'docs/records/worktree-sweep' / ('sweep-' + dt.date.today().strftime('%Y%m%d') + '.md')
        self.assertEqual(rc, 0, output.getvalue() + (log.read_text() if log.exists() else ''))
        self.assertEqual(output.getvalue(), '')
        self.assertTrue(self.wt.is_dir())
        self.assertIn('備份推送未完成，等待推送設定或金鑰確認', log.read_text())

    def test_remote_branch_changes_before_removal(self):
        remote = self.setup_remote()
        self.g(self.repo, 'push', 'origin', self.row['HEAD'] + ':refs/heads/work')
        classify = sweep.simple.classify
        original_git = sweep.simple.git
        checks = []
        def git(path, *args, **kwargs):
            if 'ls-remote' in args and 'refs/heads/work' in args:
                checks.append(1)
                if len(checks) == 2:
                    return b''
            return original_git(path, *args, **kwargs)
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep.simple, 'classify', side_effect=lambda row, panes, upstream: classify(row, panes, upstream, now=time.time()+8*86400)), patch.object(sweep.simple, 'git', side_effect=git):
            with self.assertRaisesRegex(RuntimeError, '遠端分支已變動'):
                sweep.simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertTrue(self.wt.is_dir())

    def test_configured_remote_push_and_readback(self):
        remote = self.setup_remote()
        classify = sweep.simple.classify
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep.simple, 'remote', return_value=('origin', sweep.simple.ENV)), patch.object(sweep.simple, 'classify', side_effect=lambda row, panes, upstream: classify(row, panes, upstream, now=time.time()+8*86400)):
            head = sweep.simple.execute(self.repo, self.row, lambda: [], self.main, push_settings={'enabled':True})
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.g(remote, 'rev-parse', 'refs/heads/archive/worktree/wt').strip(), head)

    def test_remote_uses_configured_target_and_environment_names(self):
        key = self.root / 'test-key'; key.touch()
        hosts = self.root / 'test-hosts'; hosts.touch()
        settings = {'target':'local-target', 'key_env':'TEST_SWEEP_KEY', 'known_hosts_env':'TEST_SWEEP_HOSTS'}
        with patch.dict(os.environ, {'TEST_SWEEP_KEY':str(key), 'TEST_SWEEP_HOSTS':str(hosts)}):
            target, env = sweep.simple.remote(self.wt, False, settings)
        self.assertEqual(target, 'local-target')
        self.assertIn(str(key), env['GIT_SSH_COMMAND'])
        self.assertIn(str(hosts), env['GIT_SSH_COMMAND'])

    def test_missing_target_preserves_worktree(self):
        (self.wt / 'file').write_text('new commit')
        self.g(self.wt, 'commit', '-am', 'new')
        self.row = next(row for row in sweep.worktrees(self.repo) if row['worktree'] == str(self.wt))
        self.age_index(8 * 86400)
        classify = sweep.simple.classify
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep.simple, 'classify', side_effect=lambda row, panes, upstream: classify(row, panes, upstream, now=time.time()+8*86400)):
            with self.assertRaises(sweep.simple.PushDenied):
                sweep.simple.execute(self.repo, self.row, lambda: [], self.main, push_settings={})
        self.assertTrue(self.wt.is_dir())

if __name__ == '__main__':
    unittest.main()
