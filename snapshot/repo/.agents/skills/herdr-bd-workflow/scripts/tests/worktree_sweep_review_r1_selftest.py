"""Review r1 的反例：只使用臨時 Git 儲存庫與本機 bare remote。"""
import contextlib
import datetime as dt
import importlib.util
import io
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('base_test', Path(__file__).with_name('worktree_simple_selftest.py'))
base = importlib.util.module_from_spec(spec); spec.loader.exec_module(base)
simple = base.simple
spec2 = importlib.util.spec_from_file_location('sweep', Path(__file__).resolve().parents[1] / 'worktree-sweep.py')
sweep = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(sweep)

class Review(base.Rules):
    def make_remote(self):
        remote = self.root / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.g(self.repo, 'remote', 'add', 'origin', str(remote))
        return remote

    def unmerged(self):
        (self.wt / 'file').write_text('new commit\n')
        self.g(self.wt, 'commit', '-am', 'new')
        self.row['HEAD'] = self.g(self.wt, 'rev-parse', 'HEAD').strip()
        self.age_index(8*86400)

    def test_r1_follow_tags_never_pushes_tags(self):
        remote = self.make_remote(); self.unmerged()
        self.g(self.repo, 'tag', '-a', 'fixture-release', '-m', 'test', self.row['HEAD'])
        self.g(self.repo, 'config', 'push.followTags', 'true')
        self.g(self.repo, 'config', 'remote.origin.mirror', 'true')
        with patch.object(simple.time, 'time', return_value=time.time()+8*86400):
            simple.execute(self.repo, self.row, lambda: [], self.main)
        self.assertEqual(self.g(remote, 'tag', '--list'), '')
        self.assertEqual(self.g(remote, 'for-each-ref', '--format=%(refname)').strip(), simple.PREFIX + self.wt.name)

    def test_r2_pane_enters_during_last_snapshot(self):
        self.make_remote(); (self.wt / 'new').write_text('normal')
        old=time.time()-90000; import os; os.utime(self.wt / 'new', (old,old)); self.age_index()
        calls=[]; original=simple.snapshot
        def capture(path):
            result=original(path); calls.append(1); return result
        def panes(): return [self.wt] if len(calls)>=2 else []
        with patch.object(simple, 'snapshot', side_effect=capture):
            with self.assertRaises(RuntimeError): simple.execute(self.repo,self.row,panes,self.main)
        self.assertTrue(self.wt.is_dir())

    def test_r3_staged_delete_and_rename(self):
        self.g(self.wt, 'rm', 'file'); self.age_index()
        self.assertEqual(self.classify()['class'], '可清')
        self.g(self.wt, 'restore', '--staged', 'file'); self.g(self.wt, 'restore', 'file')
        self.g(self.wt, 'mv', 'file', 'renamed'); self.age_index()
        old=time.time()-90000; import os; os.utime(self.wt/'renamed',(old,old))
        self.assertEqual(self.classify()['class'], '可清')

    def test_r4_remote_ahead_is_accepted_without_push(self):
        remote=self.make_remote(); self.unmerged(); branch=simple.PREFIX+self.wt.name
        self.g(self.repo,'push','origin',self.row['HEAD']+':'+branch)
        other=self.root/'other'
        subprocess.run(['git','clone','--branch','archive/worktree/wt',str(remote),str(other)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.g(other,'config','user.name','Test'); self.g(other,'config','user.email','test@example.invalid')
        (other/'file').write_text('remote ahead\n'); self.g(other,'commit','-am','ahead')
        ahead=self.g(other,'rev-parse','HEAD').strip(); self.g(other,'push','origin','HEAD:'+branch)
        self.assertNotEqual(subprocess.run(['git','cat-file','-e',ahead],cwd=self.repo,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode,0)
        self.age_index(8*86400)
        with patch.object(simple.time,'time',return_value=time.time()+8*86400):
            simple.execute(self.repo,self.row,lambda:[],self.main)
        self.assertEqual(self.g(remote,'rev-parse',branch).strip(),ahead)
        self.assertFalse(self.wt.exists())

    def test_r5_service_command_supplies_both_paths(self):
        text=(Path(__file__).resolve().parents[5]/'tools/lead-monitors/monitors/worktree-sweep.md').read_text()
        self.assertIn('ACME_ARCHIVE_KEY=',text); self.assertIn('ACME_ARCHIVE_KNOWN_HOSTS=',text); self.assertIn('ACME_BASE_ARCHIVE_KEY=',text)
        import importlib, shlex, sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        adapter = importlib.import_module('monitor_systemd')
        command = next(line.removeprefix('command: ') for line in text.splitlines() if line.startswith('command: '))
        written = {}
        def write(path, data): written[str(path)] = data; return False
        with patch.object(adapter, 'unit_dir', return_value=self.root), patch.object(adapter, 'write', side_effect=write), patch.object(adapter, 'ctl'), patch.object(adapter.runs, 'root', return_value=self.repo):
            adapter.install('worktree-sweep', [sys.executable, str(Path(__file__).resolve().parents[1] / 'monitor.py'), 'run', 'worktree-sweep'], schedule='*-*-* 05:00:00')
        service = next(value for path, value in written.items() if path.endswith('.service'))
        for token in shlex.split(command):
            if token.startswith(('ACME_BASE_ARCHIVE_KEY=', 'ACME_ARCHIVE_KEY=', 'ACME_ARCHIVE_KNOWN_HOSTS=')):
                self.assertIn('Environment="' + token + '"', service)

    def test_r6_old_failure_does_not_block_new(self):
        self.age_index(); raw=self.row | {'class':'可清','mainline':'local:main','mainline_ref':'refs/heads/main','upstream':self.main}
        with patch.object(sweep,'apply_locked',side_effect=RuntimeError('old failure')), patch.object(sweep,'pane_dirs',return_value=[]), patch.object(sweep,'has_nested_git',return_value=False), patch.object(sweep.simple,'process_dirs',return_value=[]):
            sweep.apply(self.repo,self.repo,[raw])
        self.assertFalse(self.wt.exists())

    def test_r6_prunable_entry_does_not_block_new(self):
        import shutil
        orphan = self.root / 'orphan'
        self.g(self.repo, 'worktree', 'add', '-b', 'orphan', str(orphan))
        shutil.rmtree(orphan)
        self.age_index()
        raw=self.row | {'class':'可清','mainline':'local:main','mainline_ref':'refs/heads/main','upstream':self.main}
        with patch.object(sweep,'pane_dirs',return_value=[]), patch.object(sweep,'has_nested_git',return_value=False), patch.object(sweep.simple,'process_dirs',return_value=[]):
            sweep.apply(self.repo,self.repo,[raw])
        self.assertFalse(self.wt.exists())
        self.assertTrue(any('prunable' in row for row in sweep.worktrees(self.repo)))

    def test_r3_unstaged_deletion_is_still_protected(self):
        (self.wt / 'file').unlink()
        self.age_index()
        self.assertIn('未暫存的刪除', self.classify()['reason'])

    def test_r3_staged_deletion_and_rename_are_in_backup_tree(self):
        self.g(self.wt, 'rm', 'file')
        tree, stage = simple.snapshot(self.wt)
        self.assertEqual(self.g(self.repo, 'ls-tree', '-r', '--name-only', tree), '')
        self.g(self.wt, 'restore', '--staged', 'file'); self.g(self.wt, 'restore', 'file')
        self.g(self.wt, 'mv', 'file', 'renamed')
        tree, stage = simple.snapshot(self.wt)
        self.assertEqual(self.g(self.repo, 'ls-tree', '-r', '--name-only', tree).strip(), 'renamed')

    def test_r7_digest_includes_classification_and_error(self):
        log=self.repo/'docs/records/worktree-sweep'/('sweep-'+dt.date.today().strftime('%Y%m%d')+'.md');log.parent.mkdir(parents=True)
        log.write_text('- 保留 `fixture` `/x`：敏感檔名；1 KiB。\n- 待看 `fixture` `/y`：量測失敗；None KiB。\n- 待看：主線檢查失敗\n')
        result=sweep.summary([],True,self.repo)
        self.assertIn('敏感檔名',result); self.assertIn('量測失敗',result); self.assertIn('主線檢查失敗',result)
        skill=(Path(__file__).resolve().parents[2]/'SKILL.md').read_text()
        self.assertIn('worktree-create.py',skill)

if __name__=='__main__': unittest.main()
