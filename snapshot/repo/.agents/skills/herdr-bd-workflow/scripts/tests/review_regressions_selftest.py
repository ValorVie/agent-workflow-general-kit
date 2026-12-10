"""F1～F8 審查探針轉成正確行為斷言；只使用可丟棄的登記簿。"""
import contextlib
import datetime as dt
import fcntl
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
runs = importlib.import_module("agent-runs")
inbox = importlib.import_module("inbox")
SID = "review-session-0001"


class Review(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"BACKGROUND_TASK_ROOT": self.tmp.name, "PYTHONDONTWRITEBYTECODE": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        issues = runs.root() / "issues.jsonl"
        issues.write_text("")
        os.environ["FALLBACK_BEADS_JSONL"] = str(issues)
        self.scope()

    def scope(self, sid=SID):
        runs.atomic(runs.root() / "sessions" / sid / "scope.conf", 'FALLBACK_SCOPE_ROOTS="acme-arch-zrbw"\n')

    def fake_status(self):
        path = runs.root() / "status.sh"
        path.write_text('printf "⚠ fixed warning\\n"\n')
        return mock.patch.dict(os.environ, {"FALLBACK_STATUS_BIN": str(path)})

    def test_f1_hook_never_waits_for_inbox_lock(self):
        inbox.write(SID, "fallback", "⚠ lock test")
        with (inbox.folder(SID) / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            proc = subprocess.Popen([sys.executable, str(SCRIPTS / "agent-runs.py"), "hook", "--harness", "claude-code"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                out, err = proc.communicate(json.dumps(dict(session_id=SID, hook_event_name="UserPromptSubmit")), timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                self.fail("hook 等待 inbox 鎖超過 1 秒")
            self.assertEqual((proc.returncode, out, err), (0, "", ""))
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 0)

    def test_f2_accounts_do_not_share_scheduler_health(self):
        uid = os.getuid()
        other = "review-session-0002"
        self.scope(other)
        for sid, owner in [(SID, uid), (other, uid + 1)]:
            runs.append(sid, "session_start", uid=owner, harness="claude-code")
        with self.fake_status():
            inbox.tick("fallback")
            self.assertTrue(inbox.timer_ok())
            self.assertFalse(inbox.folder(other).exists())
            with mock.patch.object(os, "getuid", return_value=uid + 1):
                self.assertFalse(inbox.timer_ok(), "另一帳號的 timer 不算本帳號健康")
                inbox.tick("fallback", backup=True)
                self.assertTrue(inbox.pending(other))
                self.assertFalse(inbox.timer_ok(), "備援不得刷新 timer 心跳")

    def test_f3_user_activity_keeps_old_live_session_monitored(self):
        runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code", harness_pid=os.getpid(), harness_pid_start=runs.pid_start(os.getpid()))
        path = runs.root() / "runs" / (SID + ".jsonl")
        record = json.loads(path.read_text())
        record["ts"] = (dt.datetime.now(runs.UTC) - dt.timedelta(hours=25)).isoformat()
        path.write_text(json.dumps(record) + "\n")
        with self.fake_status():
            inbox.tick("fallback")
            self.assertFalse(inbox.folder(SID).exists(), "真正沒有活動 25 小時先略過")
            runs.hook(dict(session_id=SID, hook_event_name="UserPromptSubmit"), "claude-code")
            inbox.tick("fallback")
        self.assertTrue(inbox.pending(SID), "本輪使用者互動必須更新最後活動")
        row = runs.sessions(SID)[SID]
        self.assertEqual(row["harness_pid"], os.getpid())
        self.assertTrue(row["active"])

    def test_f4_removed_scope_stops_waiter_without_consuming(self):
        inbox.write(SID, "fallback", "⚠ retained opt-in reminder")
        scope = runs.root() / "sessions" / SID / "scope.conf"
        scope.unlink()
        proc = subprocess.run([sys.executable, str(SCRIPTS / "inbox-wait.py"), "--session", SID], capture_output=True, text=True, timeout=2)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 0)
        sent = []
        self.assertFalse(inbox.deliver(SID, "fallback", 1, "waiter", sent.append))
        self.assertEqual(sent, [])
        # scope 在等待中移除，下一輪必須退出；不以沒啟動過的案例代替。
        self.scope()
        inbox.ack(SID, "fallback", 1)
        runs.atomic(inbox.heartbeat(), runs.now())
        waiter = importlib.import_module("inbox-wait")
        with mock.patch.object(waiter.time, "sleep", side_effect=lambda _: scope.unlink()), contextlib.redirect_stdout(io.StringIO()) as output:
            waiter.wait(SID, 0.01)
        self.assertEqual(output.getvalue(), "")

    def test_f7_overdue_reminder_is_separate_from_first_delivery(self):
        inbox.write(SID, "fallback", "⚠ overdue")
        inbox.deliver(SID, "fallback", 1, "waiter", lambda body: None)
        data = inbox.state(inbox.folder(SID), "fallback")
        data["delivered_at"] = (dt.datetime.now(runs.UTC) - dt.timedelta(minutes=31)).isoformat()
        inbox.save(inbox.folder(SID), "fallback", data)
        with contextlib.redirect_stdout(io.StringIO()) as first:
            runs.context(dict(session_id=SID, hook_event_name="UserPromptSubmit"), "claude-code")
        with contextlib.redirect_stdout(io.StringIO()) as second:
            runs.context(dict(session_id=SID, hook_event_name="UserPromptSubmit"), "claude-code")
        self.assertIn("seq=1", first.getvalue())
        self.assertNotIn("seq=1", second.getvalue())
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["delivered_via"], "waiter")

    def test_f5_unknown_warning_survives_render_until_ack(self):
        runs.append(SID, "run_start", run_id="child", kind="subagent", marker="none")
        runs.append(SID, "session_end")
        first = runs.fallback(SID)
        inbox.write(SID, "fallback", "\n".join(first["warnings"]))
        second = runs.fallback(SID)
        inbox.write(SID, "fallback", "\n".join(second["warnings"]))
        self.assertTrue(inbox.pending(SID), "呈現第二次不能刪掉未送達的一次性異常")
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 0)
        inbox.deliver(SID, "fallback", 1, "waiter", lambda body: None)
        inbox.ack(SID, "fallback", 1)
        self.assertEqual(runs.fallback(SID)["warnings"], [])
        # ack 只消除當時項目的事件，重新開跑後的異常仍要提醒。
        runs.append(SID, "run_start", run_id="child", kind="subagent", marker="none")
        runs.append(SID, "session_end")
        self.assertTrue(runs.fallback(SID)["warnings"])

    def test_f6_real_dispatch_ids_change_warning_hash(self):
        agents = runs.root() / "agents.json"
        agents.write_text('{"result":{"agents":[]}}')
        issue_file = runs.root() / "issues.jsonl"
        def report(task):
            issue = dict(id=task, title="new work", status="open", issue_type="task", labels=["agent-ready", "proj:agents"],
                         metadata=dict(contract_confirmed=task + "@2026-10-20", origin="review fixture", milestone="常態", lane="fix", sev=2, urg=2, cx="S"))
            issue_file.write_text(json.dumps(issue) + "\n")
            return subprocess.run([sys.executable, str(SCRIPTS / "beads_waiting.py"), "--jsonl", str(issue_file), "--agents", str(agents),
                                   "--scope-roots", "acme-arch-zrbw", "--slots", "1"], capture_output=True, text=True, check=True).stdout
        one, two = report("acme-arch-zrbw.1"), report("acme-arch-zrbw.2")
        self.assertNotEqual(one, two)
        self.assertNotEqual(inbox.warning_hash(one), inbox.warning_hash(two), "數量相同、任務 id 改了也必須再送")
        inbox.write(SID, "fallback", one)
        inbox.deliver(SID, "fallback", 1, "waiter", lambda body: None)
        inbox.write(SID, "fallback", two)
        self.assertEqual(inbox.pending(SID, due_only=True)[0]["seq_written"], 2)
        self.assertEqual(inbox.warning_hash("⚠ A [12:14] 經過 15 分鐘\n  acme-arch-zrbw.1"),
                         inbox.warning_hash("⚠ A [12:44] 經過 45 分鐘\n  acme-arch-zrbw.1"))

    def test_f7_hook_output_and_mark_share_delivery_lock(self):
        inbox.write(SID, "fallback", "⚠ race")
        printed = []
        def publish(text, **kwargs):
            with (inbox.folder(SID) / ".lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    printed.append(text)
                else:
                    self.fail("hook 在送達鎖外輸出，waiter 可搶送同一 seq")
        with mock.patch("builtins.print", side_effect=publish):
            runs.context(dict(session_id=SID, hook_event_name="UserPromptSubmit"), "claude-code")
        self.assertEqual(len(printed), 1)
        self.assertIn("seq=1", printed[0])
        self.assertFalse(inbox.deliver(SID, "fallback", 1, "waiter", lambda body: self.fail("重送")))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            runs.context(dict(session_id=SID, hook_event_name="UserPromptSubmit"), "claude-code")
        self.assertNotIn("seq=1", output.getvalue())

    def test_f8_queue_failure_does_not_abort_other_sessions(self):
        other = "review-session-0002"
        self.scope(other)
        for sid, harness in [(SID, "codex"), (other, "claude-code")]:
            runs.append(sid, "session_start", uid=os.getuid(), harness=harness)
        fake = runs.root() / "codex"
        fake.write_text("#!/bin/sh\nexit 1\n")
        fake.chmod(0o775)
        with self.fake_status(), mock.patch.dict(os.environ, {"CODEX_BIN": str(fake)}):
            inbox.tick("fallback")
            self.assertTrue(inbox.pending(other), "第一個 session queue 失敗，第二個仍須檢查")
            self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 0)
            self.assertTrue(inbox.heartbeat().exists())
            health = json.loads(inbox.heartbeat().with_suffix(".json").read_text())
            self.assertEqual(health["status"], "partial")
            self.assertEqual(health["errors"][0]["session_id"], SID)
            self.assertFalse(inbox.timer_ok(), "部分失敗不可宣稱完全健康")
            fake.write_text("#!/bin/sh\nexit 0\n")
            inbox.tick("fallback")
            self.assertTrue(inbox.timer_ok())
            self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 1)

    def test_f8_status_timeout_keeps_pending_and_continues(self):
        other = "review-session-0002"
        self.scope(other)
        for sid in (SID, other):
            runs.append(sid, "session_start", uid=os.getuid(), harness="claude-code")
        inbox.write(SID, "fallback", "⚠ retained")
        def status(cmd, **kwargs):
            if SID in cmd:
                raise subprocess.TimeoutExpired(cmd, 180)
            return subprocess.CompletedProcess(cmd, 0, "⚠ other\n", "")
        with mock.patch.object(subprocess, "run", side_effect=status):
            inbox.tick("fallback")
        self.assertTrue(inbox.pending(SID))
        self.assertTrue(inbox.pending(other))
        health = json.loads(inbox.heartbeat().with_suffix(".json").read_text())
        self.assertEqual(health["errors"][0]["error"], "TimeoutExpired")


if __name__ == "__main__":
    unittest.main()
