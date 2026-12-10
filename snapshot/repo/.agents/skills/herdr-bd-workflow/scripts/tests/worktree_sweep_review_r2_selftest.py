"""複審 r2 反例；僅使用暫存 Git repo 與本機 bare remote。"""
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

spec=importlib.util.spec_from_file_location('review',Path(__file__).with_name('worktree_sweep_review_r1_selftest.py'))
review=importlib.util.module_from_spec(spec);spec.loader.exec_module(review)
simple=review.simple
sweep=review.sweep

class ReviewR2(review.Review):
    def test_r3_intent_to_add_rename_hides_recent_deletion(self):
        (self.wt/'new').write_text((self.wt/'file').read_text())
        self.g(self.wt,'add','-N','new')
        self.age_index()
        old=time.time()-90000;os.utime(self.wt/'new',(old,old))
        (self.wt/'file').unlink()
        status=subprocess.check_output(['git','status','--porcelain=v1','-z'],cwd=self.wt,env={**os.environ,'GIT_OPTIONAL_LOCKS':'0'})
        self.assertIn(b' R ',status)
        self.assertEqual(self.classify()['class'],'保留')
        self.assertIn('未暫存的刪除',self.classify()['reason'])

    def test_r4_fetch_must_not_move_any_existing_ref(self):
        remote=self.make_remote();self.unmerged();branch=simple.PREFIX+self.wt.name
        self.g(self.repo,'push','origin',self.row['HEAD']+':'+branch)
        other=self.root/'other'
        subprocess.run(['git','clone','--branch','archive/worktree/wt',str(remote),str(other)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.g(other,'config','user.name','Test');self.g(other,'config','user.email','test@example.invalid')
        (other/'file').write_text('remote ahead');self.g(other,'commit','-am','ahead')
        ahead=self.g(other,'rev-parse','HEAD').strip();self.g(other,'push','origin','HEAD:'+branch)
        self.g(self.repo,'branch','fixture-release',self.main)
        self.g(self.repo,'config','--add','remote.origin.fetch','+'+branch+':refs/heads/fixture-release')
        self.g(self.repo,'update-ref','-d','refs/remotes/origin/archive/worktree/wt')
        self.age_index(8*86400)
        with patch.object(simple.time,'time',return_value=time.time()+8*86400):
            simple.execute(self.repo,self.row,lambda:[],self.main)
        self.assertEqual(self.g(self.repo,'rev-parse','fixture-release').strip(),self.main)
        refs=self.g(self.repo,'for-each-ref','--format=%(refname)','refs/remotes/origin/','refs/worktree-sweep/')
        self.assertEqual(refs,'')
        self.assertEqual(self.g(remote,'rev-parse',branch).strip(),ahead)

    def test_r6_daily_exit_nonzero_after_legacy_error_and_new_cleanup(self):
        self.age_index();raw=self.row|{'class':'可清','mainline':'local:main','mainline_ref':'refs/heads/main','upstream':self.main,'repo':'fixture','repo_path':str(self.repo),'fetch_ok':True,'size_kib':1,'reason':'已合併'}
        snap=self.root/'snapshot.json';snap.write_text(json.dumps({'created':dt.datetime.now().isoformat()}))
        cfg=self.root/'config.json';cfg.write_text(json.dumps({'issues_repo':str(self.repo),'snapshot_dir':str(self.root),'log_root':str(self.repo),'keep':2,'review_alert_threshold':10}))
        args=['worktree-sweep.py','--daily','--apply','--config',str(cfg)]
        stdout=io.StringIO();stderr=io.StringIO()
        with patch.object(sys,'argv',args), patch.object(sweep,'snapshots',return_value=[str(snap)]), patch.object(sweep,'collect',return_value=([raw],[])), patch.object(sweep,'discover',return_value=[('fixture',self.repo)]), patch.object(sweep,'apply_locked',side_effect=RuntimeError('old failure')), patch.object(sweep,'pane_dirs',return_value=[]), patch.object(sweep,'has_nested_git',return_value=False), patch.object(sweep.simple,'process_dirs',return_value=[]),contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr):
            rc=sweep.main()
        self.assertFalse(self.wt.exists(), stdout.getvalue() + stderr.getvalue())
        self.assertNotEqual(rc,0)
        # Exercise the real monitor entry, with only the child result substituted.
        import importlib, types
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        monitor=importlib.import_module('monitor')
        item={'command':'fixture','cwd':str(self.repo),'timeout_sec':1,'self_discord':False,'fail_after':1,'path':self.repo}
        alerts=[]
        child=subprocess.CompletedProcess(['fixture'],rc,stdout.getvalue(),stderr.getvalue())
        with patch.object(monitor,'load',return_value=item),patch.object(monitor,'state',return_value={}),patch.object(monitor,'save_state'),patch.object(monitor,'add_alerts',side_effect=lambda name,lines,flag:alerts.extend(lines)),patch.object(monitor.subprocess,'run',return_value=child):
            self.assertEqual(monitor.cmd_run(types.SimpleNamespace(name='fixture')),1)
        self.assertTrue(any('舊隔離區檢查失敗' in line for line in alerts))

    def test_r7_digest_includes_legacy_residual_and_check_failure(self):
        log=self.repo/'docs/records/worktree-sweep'/('sweep-'+dt.date.today().strftime('%Y%m%d')+'.md');log.parent.mkdir(parents=True)
        log.write_text('- 保留待刪殘留 `/old`：無可核對隔離紀錄或項目缺少。\n- 保留或待查 `/failed`：到期檢查失敗（OSError）。\n')
        output=sweep.summary([],True,self.repo)
        self.assertIn('保留待刪殘留 `/old`',output)
        self.assertIn('保留或待查 `/failed`',output)
        self.assertNotIn('沒有列出需主控處理',output)

if __name__=='__main__':unittest.main()
