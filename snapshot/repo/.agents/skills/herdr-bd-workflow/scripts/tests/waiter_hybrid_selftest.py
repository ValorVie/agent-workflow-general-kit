"""混合叫醒的邊界與外部檢查。"""
import importlib
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
waiter = importlib.import_module("inbox-wait")
inbox = importlib.import_module("inbox")


class Hybrid(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"BACKGROUND_TASK_ROOT": self.tmp.name}, clear=False)
        patch.start()
        self.addCleanup(patch.stop)
        inbox.runs.root.cache_clear()
        self.addCleanup(inbox.runs.root.cache_clear)

    def spawn_hook(self, sid):
        p = subprocess.Popen([sys.executable, waiter.__file__, "--poll-seconds", "0.05"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p.stdin.write(json.dumps({'session_id': sid, 'hook_event_name': 'Stop'})); p.stdin.close(); p.stdin = None
        return p

    def test_wait_decision(self):
        self.assertEqual(waiter.decision(True, 1799, 30, 55, 0), "wait")
        self.assertEqual(waiter.decision(True, 1800, 30, 55, 0), "deliver")
        self.assertEqual(waiter.decision(False, 3300, 30, 55, 0), "keepwarm")
        self.assertEqual(waiter.decision(False, 3300, 30, None, 0), "wait")
        self.assertEqual(waiter.decision(False, 3300, 30, 55, 36 * 3600), "wait")
        self.assertEqual(waiter.decision(True, 3300, 30, 55, 36 * 3600), "deliver")

    def test_default_intervals(self):
        class StillWaiting(Exception):
            pass
        now = time.time()
        due, warm = "test-default-due", "test-default-warm"
        for sid in (due, warm):
            inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "")
        inbox.write(due, "fallback", "⚠ 待送")
        for sid, seconds in ((due, 1799), (warm, 3299)):
            with self.subTest(session=sid), mock.patch.object(waiter.time, "time", side_effect=[now - seconds, now]), mock.patch.object(waiter.time, "sleep", side_effect=StillWaiting):
                with self.assertRaises(StillWaiting):
                    waiter.wait(sid, .01, generation=1)
        for sid, seconds in ((due, 1800), (warm, 3300)):
            with self.subTest(session=sid), mock.patch.object(waiter.time, "time", side_effect=[now - seconds, now]):
                self.assertEqual(waiter.wait(sid, .01, generation=2), 2)

    def test_external_thresholds(self):
        self.assertFalse(inbox.waiter_faults(600, 181, 2700))
        self.assertEqual(inbox.waiter_faults(601, 181, 2701), {"stale", "overdue"})
        self.assertFalse(inbox.waiter_faults(601, 180, 0))

    def test_pending_since_keeps_sequence_age_and_resets_for_new_item(self):
        sid = "test-since-0001"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "")
        first = "2026-12-07T00:00:00+00:00"
        second = "2026-12-07T00:30:00+00:00"
        with mock.patch.object(inbox.runs, "now", return_value=first):
            inbox.write(sid, "fallback", "⚠ first")
        with mock.patch.object(inbox.runs, "now", return_value=second):
            self.assertEqual(inbox.write(sid, "fallback", "⚠ first")["pending_since"], first)
            self.assertEqual(inbox.write(sid, "fallback", "⚠ first\n⚠ replacement")["pending_since"], first)
            self.assertEqual(inbox.write(sid, "fallback", "⚠ replacement")["pending_since"], second)

    def test_legacy_bulleted_warning_keeps_age_after_upgrade(self):
        sid = "test-legacy-0001"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "")
        first, second = "2026-12-07T00:00:00+00:00", "2026-12-07T00:30:00+00:00"
        with mock.patch.object(inbox.runs, "now", return_value=first):
            inbox.write(sid, "fallback", "- ⚠ first")
        data = inbox.state(inbox.folder(sid), "fallback")
        data.pop("pending_warnings")
        data.pop("pending_since")
        inbox.save(inbox.folder(sid), "fallback", data)
        with mock.patch.object(inbox.runs, "now", return_value=second):
            self.assertEqual(inbox.write(sid, "fallback", "- ⚠ first\n- ⚠ next")["pending_since"], first)

    def test_existing_dnd_only_receiver(self):
        with mock.patch.object(inbox, "opted_in", return_value=False), mock.patch.object(inbox, "eligible", return_value=True):
            self.assertTrue(waiter.receives("test-dnd-0001"))

    def test_scope_opt_in_and_stop_records(self):
        sid = "test-stop-0001"
        scope = inbox.runs.root() / "sessions" / sid / "scope.conf"
        inbox.runs.atomic(scope, 'FALLBACK_LEAD_HARNESS="claude-code"\n')
        inbox.runs.append(sid, "session_start", uid=os.getuid(), harness="claude-code")
        self.assertFalse(inbox.waiter_enabled(sid))
        inbox.runs.atomic(scope, 'FALLBACK_WAKE_MIN_GAP_MIN=30\n')
        self.assertTrue(inbox.waiter_enabled(sid))
        dnd = importlib.import_module("dnd")
        with mock.patch.object(dnd, "stop_reports"), mock.patch.object(inbox.runs, "context"):
            inbox.runs.hook({"session_id": sid, "hook_event_name": "Stop"}, "claude-code")
            inbox.runs.hook({"session_id": sid, "hook_event_name": "Stop", "agent_id": "child"}, "claude-code")
        events, _ = inbox.runs.events(sid)
        self.assertEqual(sum(row["ev"] == "session_stop" for row in events), 1)
        row = inbox.runs.sessions(sid)[sid]
        self.assertEqual(row["last_stop"], row["last_activity"])

    def test_stale_uses_stop_not_old_waiter_start(self):
        sid = "test-stop-0002"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\n")
        path = inbox.folder(sid)
        now = dt.datetime.now(inbox.runs.UTC)
        inbox.runs.atomic(path / "waiter.started", (now - dt.timedelta(hours=5)).isoformat())
        inbox.runs.atomic(path / "waiter.heartbeat", (now - dt.timedelta(minutes=4)).isoformat())
        recent = {"last_stop": (now - dt.timedelta(minutes=1)).isoformat()}
        old = {"last_stop": (now - dt.timedelta(minutes=11)).isoformat()}
        monitor = mock.Mock()
        real_import = importlib.import_module
        with mock.patch("importlib.import_module", side_effect=lambda name: monitor if name == "monitor" else real_import(name)):
            inbox.check_waiter(sid, "測試", recent, {"agent_status": "done"}, now)
            self.assertEqual(monitor.send_discord.call_count, 0)
            inbox.check_waiter(sid, "測試", old, {"agent_status": "done"}, now)
            inbox.check_waiter(sid, "測試", old, {"agent_status": "done"}, now)
            self.assertEqual(monitor.send_discord.call_count, 1)
            inbox.runs.atomic(path / "waiter.heartbeat", now.isoformat())
            inbox.check_waiter(sid, "測試", old, {"agent_status": "done"}, now)
            inbox.runs.atomic(path / "waiter.heartbeat", (now - dt.timedelta(minutes=4)).isoformat())
            inbox.check_waiter(sid, "測試", old, {"agent_status": "done"}, now)
            self.assertEqual(monitor.send_discord.call_count, 2)

    def test_tick_only_checks_enabled_scope(self):
        enabled, other = "test-enabled-01", "test-not-enabled-01"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / enabled / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\n")
        inbox.runs.atomic(inbox.runs.root() / "sessions" / other / "scope.conf", "FALLBACK_LEAD_HARNESS=claude-code\n")
        selected = {sid: ({"active": True, "harness": "claude-code"}, {}) for sid in (enabled, other)}
        dnd = importlib.import_module("dnd")
        background = importlib.import_module("background-task")
        def run(args, **kwargs):
            if args[:1] == ["herdr"]:
                return mock.Mock(stdout='{"result":{"agents":[]}}', returncode=0)
            return mock.Mock(stdout="ok", returncode=0)
        with mock.patch.object(inbox, "selected_sessions", return_value=(selected, [])), \
             mock.patch.object(inbox.runs, "alive", return_value=True), \
             mock.patch.object(inbox.subprocess, "run", side_effect=run), \
             mock.patch.object(dnd, "needs_maintenance", return_value=False), \
             mock.patch.object(dnd, "enabled", return_value=False), \
             mock.patch.object(background, "process_warnings", return_value=""), \
             mock.patch.object(inbox, "check_waiter") as check:
            inbox.tick("fallback")
            self.assertEqual([c.args[0] for c in check.call_args_list], [enabled])

    def test_tick_still_checks_old_live_session(self):
        sid = "test-old-session-01"
        gone = "test-old-session-02"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\n")
        inbox.runs.atomic(inbox.runs.root() / "sessions" / gone / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\n")
        row = {"uid": os.getuid(), "active": True, "harness": "claude-code", "last_activity": "2026-01-01T00:00:00+00:00"}
        agents = [{"agent_session": {"value": sid}, "agent_status": "done"}]
        dnd = importlib.import_module("dnd")
        with mock.patch.object(inbox, "selected_sessions", return_value=({}, [])), \
             mock.patch.object(inbox.runs, "sessions", return_value={sid: row, gone: row}), \
             mock.patch.object(inbox.runs, "alive", return_value=True), \
             mock.patch.object(inbox.subprocess, "run", return_value=mock.Mock(stdout=json.dumps({"result": {"agents": agents}}), returncode=0)), \
             mock.patch.object(inbox, "lead_names", return_value={sid: "測試"}), \
             mock.patch.object(dnd, "needs_maintenance", return_value=False), \
             mock.patch.object(inbox, "check_waiter") as check:
            inbox.tick("fallback")
            check.assert_called_once()
            self.assertEqual(check.call_args.args[0], sid)

    def test_keepwarm_limit_and_user_reset(self):
        sid = "test-warm-0001"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\nFALLBACK_KEEPWARM_MIN=55\n")
        path = inbox.folder(sid)
        now = time.time()
        warm = path / "waiter.keepwarm.json"
        inbox.runs.atomic(warm, json.dumps({"since": now - 37 * 3600, "activity": None}))
        class StillWaiting(Exception):
            pass
        with mock.patch.object(waiter.time, "time", side_effect=[now - 3301, now]), mock.patch.object(waiter.time, "sleep", side_effect=StillWaiting):
            with self.assertRaises(StillWaiting):
                waiter.wait(sid, .01, generation=1)
        inbox.runs.append(sid, "session_activity", harness="claude-code", source="UserPromptSubmit")
        with mock.patch.object(waiter.time, "time", side_effect=[now - 3301, now]):
            self.assertEqual(waiter.wait(sid, .01, generation=2), 2)
        self.assertGreater(json.loads(warm.read_text())["since"], now - 60)

    def test_error_exits_two(self):
        sid = "test-error-0001"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=bad\n")
        proc = subprocess.run([sys.executable, waiter.__file__], input=json.dumps({'session_id': sid, 'hook_event_name': 'Stop'}), capture_output=True, text=True, timeout=3)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("等待程式失敗", proc.stderr)
        self.assertIn("FALLBACK_WAKE_MIN_GAP_MIN", proc.stderr)

    def test_user_input_stops_old_waiter(self):
        sid = "test-input-0001"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\nFALLBACK_KEEPWARM_MIN=\n")
        p = self.spawn_hook(sid)
        try:
            limit = time.monotonic() + 3
            while not (inbox.folder(sid) / "waiter.heartbeat").exists() and time.monotonic() < limit:
                time.sleep(.01)
            self.assertTrue((inbox.folder(sid) / "waiter.heartbeat").exists())
            tick, pid = inbox.waiter_generation_now()
            with mock.patch.object(inbox.runs, "context"), mock.patch.object(inbox, "hook_generation", return_value=(tick + 1, pid)):
                inbox.runs.hook({"session_id": sid, "hook_event_name": "UserPromptSubmit"}, "claude-code")
            p.communicate(timeout=3)
            self.assertEqual(p.returncode, 0)
        finally:
            if p.poll() is None:
                p.terminate()
                p.communicate(timeout=3)

    def test_terminated_waiter_exits_two(self):
        sid = "test-term-0001"
        inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=30\nFALLBACK_KEEPWARM_MIN=\n")
        p = self.spawn_hook(sid)
        try:
            limit = time.monotonic() + 3
            while not (inbox.folder(sid) / "waiter.heartbeat").exists() and time.monotonic() < limit:
                time.sleep(.01)
            self.assertTrue((inbox.folder(sid) / "waiter.heartbeat").exists())
            p.terminate()
            _, err = p.communicate(timeout=3)
            self.assertEqual(p.returncode, 2)
            self.assertIn("等待程式失敗", err)
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate(timeout=3)

    def test_delivery_replacement_and_overdue_dedup(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, {"BACKGROUND_TASK_ROOT": temp}, clear=False):
            inbox.runs.root.cache_clear()
            sid = "test-hybrid-0001"
            inbox.runs.atomic(inbox.runs.root() / "sessions" / sid / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=0\nFALLBACK_KEEPWARM_MIN=\n")
            script = Path(waiter.__file__)
            def spawn():
                return self.spawn_hook(sid)
            first = spawn()
            second = None
            try:
                heartbeat = inbox.folder(sid) / "waiter.heartbeat"
                limit = time.monotonic() + 3
                while not heartbeat.exists() and time.monotonic() < limit:
                    time.sleep(0.01)
                self.assertTrue(heartbeat.exists())
                second = spawn()
                first.communicate(timeout=3)
                self.assertEqual(first.returncode, 0)
                inbox.write(sid, "fallback", "⚠ isolated event")
                _, err = second.communicate(timeout=3)
                self.assertEqual(second.returncode, 2)
                self.assertIn("isolated event", err)
                self.assertEqual(inbox.state(inbox.folder(sid), "fallback")["seq_delivered"], 0)
                inbox.ack(sid, "fallback", 1)
                self.assertEqual(inbox.state(inbox.folder(sid), "fallback")["seq_delivered"], 1)
                inbox.write(sid, "fallback", "⚠ another event")
                state = inbox.state(inbox.folder(sid), "fallback")
                state["pending_since"] = (dt.datetime.now(inbox.runs.UTC) - dt.timedelta(minutes=46)).isoformat()
                inbox.save(inbox.folder(sid), "fallback", state)
                real_import = importlib.import_module
                with mock.patch("importlib.import_module", wraps=real_import) as imports:
                    monitor = mock.Mock()
                    imports.side_effect = lambda name: monitor if name == "monitor" else real_import(name)
                    inbox.check_waiter(sid, "測試主控", {}, None)
                    inbox.check_waiter(sid, "測試主控", {}, None)
                    self.assertEqual(monitor.send_discord.call_count, 1)
                    inbox.deliver(sid, "fallback", 2, "test", lambda _: None)
                    inbox.check_waiter(sid, "測試主控", {}, None)
                    self.assertEqual(json.loads((inbox.folder(sid) / "waiter.alert.json").read_text())["sent"], [])
            finally:
                for proc in (first, second):
                    if proc and proc.poll() is None:
                        proc.terminate()
                        proc.communicate(timeout=3)


if __name__ == "__main__":
    unittest.main()
