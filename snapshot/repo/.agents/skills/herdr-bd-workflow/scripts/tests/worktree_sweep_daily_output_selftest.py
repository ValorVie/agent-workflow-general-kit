"""每日摘要輸出與逐筆紀錄；所有資料在暫存目錄。"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('sweep', Path(__file__).resolve().parents[1] / 'worktree-sweep.py')
sweep = importlib.util.module_from_spec(spec); spec.loader.exec_module(sweep)

class DailyOutput(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps({'issues_repo': str(self.root), 'log_root': str(self.root), 'snapshot_dir': str(self.root), 'keep': 2, 'review_alert_threshold': 100}))
        self.snapshot = self.root / 'snapshot.json'
        self.snapshot.write_text(json.dumps({'created': dt.datetime.now().isoformat()}))
        self.rows = [{'class':'保留','worktree':str(self.root / f'work{i}'),'branch':'fixture','HEAD':'a'*40,'issues':[], 'reason':'測試保留', 'repo':'fixture','repo_path':str(self.root),'fetch_ok':True,'size_kib':1} for i in range(3)]

    def daily(self, apply, errors):
        output=io.StringIO(); err=io.StringIO()
        args=['worktree-sweep.py','--daily','--config',str(self.config)] + (['--apply'] if apply else [])
        with patch.object(sys,'argv',args), patch.object(sweep.os,'nice'), patch.object(sweep,'run',return_value=b''), patch.object(sweep,'snapshots',return_value=[str(self.snapshot)]), patch.object(sweep,'collect',return_value=(self.rows,errors)), patch.object(sweep,'discover',return_value=[]), contextlib.redirect_stdout(output), contextlib.redirect_stderr(err):
            rc=sweep.main()
        return rc, output.getvalue(), err.getvalue()

    def test_daily_one_error_has_two_stdout_lines_and_full_log(self):
        for apply in (False,True):
            with self.subTest(apply=apply):
                rc,out,err=self.daily(apply,['fixture：測試錯誤'])
                self.assertEqual(rc,1)
                self.assertEqual(len(out.splitlines()),2,out)
                self.assertIn('fixture：測試錯誤',out)
                self.assertIn('工作樹檢查',out)
                self.assertNotIn('測試保留',out+err)
                log=next((self.root/'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
                for row in self.rows:self.assertIn(row['worktree'],log)
                self.assertIn('fixture：測試錯誤',log)

    def test_multiline_error_does_not_create_extra_alerts(self):
        rc, out, _ = self.daily(False, ['第一行\n第二行'])
        self.assertEqual(rc, 1)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn('第一行 第二行', out.splitlines()[0])

    def test_daily_no_error_prints_nothing(self):
        for apply in (False,True):
            with self.subTest(apply=apply):
                rc,out,err=self.daily(apply,[])
                self.assertEqual(rc,0)
                self.assertEqual(out,'',out)
                self.assertNotIn('測試保留',out+err)

    def test_monitor_does_not_alert_per_retained_worktree(self):
        rc, out, err = self.daily(True, ['fixture：測試錯誤'])
        import importlib, subprocess, types
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        monitor = importlib.import_module('monitor')
        item = {'command':'fixture','cwd':str(self.root),'timeout_sec':1,'self_discord':False,'fail_after':1,'path':self.root}
        alerts = []
        child = subprocess.CompletedProcess(['fixture'], rc, out, err)
        with patch.object(monitor,'load',return_value=item), patch.object(monitor,'state',return_value={}), patch.object(monitor,'save_state'), patch.object(monitor,'add_alerts',side_effect=lambda name,lines,flag:alerts.extend(lines)), patch.object(monitor.subprocess,'run',return_value=child):
            self.assertEqual(monitor.cmd_run(types.SimpleNamespace(name='fixture')),1)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertTrue(any('測試錯誤' in line for line in alerts))
        self.assertTrue(any('工作樹檢查' in line for line in alerts))
        self.assertFalse(any('測試保留' in line for line in alerts))

    def test_interactive_preview_still_lists_each_worktree(self):
        output=io.StringIO()
        with patch.object(sys,'argv',['worktree-sweep.py','--config',str(self.config)]), patch.object(sweep.os,'nice'), patch.object(sweep,'run',return_value=b''), patch.object(sweep,'auth_for_repo',return_value={'mainline':'local:master'}), patch.object(sweep,'resolve_mainline',return_value='a'*40), patch.object(sweep,'scan',return_value=(str(self.root),self.rows)), contextlib.redirect_stdout(output):
            self.assertEqual(sweep.main(),0)
        for row in self.rows:self.assertIn(row['worktree'],output.getvalue())

if __name__=='__main__':unittest.main()
