"""S9 修訂：單次叫醒、時間來源與原生 Cron 工具回應重播；不安裝現役排程。"""
import contextlib
import datetime as dt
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
inbox = importlib.import_module("inbox")
runs = inbox.runs
SID = "wake-session-0001"
TZ = dt.timezone(dt.timedelta(hours=8))


class Wake(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.issues = Path(self.tmp.name) / "issues.jsonl"
        self.issues.write_text("")
        status = Path(self.tmp.name) / "status.sh"
        status.write_text('printf "synthetic status\\n"\n')
        patch = mock.patch.dict(os.environ, {"BACKGROUND_TASK_ROOT": str(Path(self.tmp.name) / ".background-task"), "FALLBACK_BEADS_JSONL": str(self.issues), "FALLBACK_STATUS_BIN": str(status), "CODEX_BIN": str(Path(self.tmp.name) / "no-codex")})
        patch.start()
        self.addCleanup(patch.stop)
        runs.atomic(runs.root() / "sessions" / SID / "scope.conf", 'FALLBACK_LEAD_HARNESS="claude-code"\nFALLBACK_SCOPE_ROOTS="acme-arch-zrbw !acme-arch-zrbw.9"\n')
        runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code", harness_pid=os.getpid(), harness_pid_start=runs.pid_start(os.getpid()))
        self.cron = importlib.import_module("claude-wake")
        self.now = dt.datetime(2026, 10, 20, 22, 0, tzinfo=TZ)
        data = self.cron.load(SID)
        data["insurance_proposal"] = self.cron.insurance_proposal(SID, self.now)
        self.cron.save(SID, data)
        self.created(data["insurance_proposal"], "feedcafe")

    def tasks(self, *rows):
        self.issues.write_text("".join(json.dumps(dict(id="acme-arch-zrbw.1", status="in_progress", **row)) + "\n" for row in rows))

    def test_context_shows_first_waiting_for_both_events(self):
        inbox.write(SID, 'fallback', '⚠ 其他警示\n⚠ 等Lead 已觸發 acme-arch-first  等待交件\n⚠ 等Lead 已觸發 acme-arch-second  等待交件')
        for event in ('SessionStart', 'UserPromptSubmit'):
            with self.subTest(event=event), mock.patch.object(inbox, 'delivery_due', return_value=True), \
                 mock.patch.object(self.cron, 'reminder', return_value=''), contextlib.redirect_stdout(io.StringIO()) as output:
                runs.context(dict(session_id=SID, hook_event_name=event), 'claude-code')
            message = json.loads(output.getvalue())['hookSpecificOutput']['additionalContext']
            self.assertIn('⚠ 等Lead 已觸發 acme-arch-first', message)
            self.assertNotIn('acme-arch-second', message)
            self.assertNotIn('⚠ 3：', message)

    def test_9nu5_busy_1839_until_1844_waits_for_actual_token(self):
        self.now = dt.datetime(2026, 10, 23, 18, 9, tzinfo=TZ)
        runs.append(SID, "run_start", kind="subagent", run_id="busy-child", marker="none")
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        self.assertEqual(first["params"]["cron"], "39 18 23 10 *")
        self.created(first, "cab062bb")
        for minute in (39, 42, 43, 44):
            at = self.now.replace(minute=minute)
            message = self.cron.once_reminder(SID, at)
            self.assertIn("延後中", message)
            self.assertNotIn("CronCreate", message)
            self.assertNotIn("未確認建立", message)
            self.assertEqual(self.cron.load(SID)["job_id"], "cab062bb")
            self.assertEqual(self.cron.load(SID)["proposal"], first)
            self.assertIsNone(self.cron.propose(SID, at))
        runs.atomic(inbox.heartbeat(), first["timer_at"])
        fired = self.now.replace(minute=44)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, first["token"], fired)
        self.assertIn("CronCreate", output.getvalue())
        second = self.cron.load(SID)["proposal"]
        self.assertNotEqual(second["token"], first["token"])
        self.created(second, "abcddcba")
        before = self.cron.load(SID)
        with contextlib.redirect_stdout(io.StringIO()) as duplicate:
            self.cron.tick(SID, first["token"], fired + dt.timedelta(seconds=1))
        self.assertEqual(duplicate.getvalue(), "")
        self.assertEqual(self.cron.load(SID), before)

    def test_9nu5_unconfirmed_plan_has_explicit_recovery(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        later = runs.stamp(first["at"]) + dt.timedelta(minutes=4)
        warning = self.cron.once_reminder(SID, later)
        self.assertIn("未確認建立", warning)
        self.assertIn(f"claude-plan --session {SID} --resume", warning)
        self.cron.resume(SID, later)
        self.assertIn("CronCreate", self.cron.once_reminder(SID, later))
        self.assertNotEqual(self.cron.load(SID)["proposal"]["token"], first["token"])

    def test_r1_delayed_wake_warns_after_thirty_minutes_including_insurance(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        self.created(first)
        due = runs.stamp(first["at"])
        for minutes in (3, 30):
            message = self.cron.once_reminder(SID, due + dt.timedelta(minutes=minutes))
            self.assertIn("延後中", message)
            self.assertNotIn("⚠", message)
        late = due + dt.timedelta(minutes=30, seconds=1)
        warning = self.cron.once_reminder(SID, late)
        self.assertIn("⚠", warning)
        self.assertIn("CronList", warning)
        self.assertNotIn("CronCreate", warning)
        self.assertEqual(self.cron.once_reminder(SID, late + dt.timedelta(minutes=1)), "")
        insurance = self.cron.load(SID)["insurance"]
        with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("保險不讀 inbox")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, insurance["token"], late)
        self.assertNotIn("⚠", output.getvalue())
        self.assertIn("保險略過", output.getvalue())
        jobs = [dict(id="1234abcd", **first["params"]), dict(id=insurance["job_id"], **insurance["params"])]
        self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=jobs)))
        self.assertEqual(self.cron.load(SID)["job_id"], "1234abcd", "查到就沿用，不自行刪建")
        self.confirm_missing()
        self.assertIn("CronCreate", self.cron.once_reminder(SID, late))

    def test_9nu5_claude_plan_cli_recovers_unconfirmed_but_preserves_armed(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        later = runs.stamp(first["at"]) + dt.timedelta(minutes=4)
        resume, reminder = self.cron.resume, self.cron.reminder
        for registered in (False, True):
            data = self.cron.load(SID)
            if registered:
                self.created(data["proposal"])
                later = runs.stamp(data["proposal"]["at"]) + dt.timedelta(minutes=4)
            with mock.patch.object(sys, "argv", ["inbox.py", "claude-plan", "--session", SID, "--resume"]), \
                    mock.patch.object(self.cron, "resume", side_effect=lambda sid: resume(sid, later)), \
                    mock.patch.object(self.cron, "reminder", side_effect=lambda sid: reminder(sid, later)), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                inbox.main()
            if registered:
                self.assertIn("延後中", output.getvalue())
                self.assertNotIn("CronCreate", output.getvalue())
                self.assertEqual(self.cron.load(SID)["job_id"], "1234abcd")
            else:
                self.assertIn("CronCreate", output.getvalue())
                self.assertNotEqual(self.cron.load(SID)["proposal"]["token"], first["token"])

    def digest(self):
        runs.atomic(runs.root() / "global/herdr-daily-digest.md", "---\nkind: timer\nstatus: active\nschedule: 0 9 * * *\n---\n")

    def created(self, proposal, job="1234abcd"):
        fixture = json.loads((Path(__file__).with_name("fixtures") / "cc-cron-tools.json").read_text())[0]
        fixture.update(session_id=SID, tool_input=proposal["params"])
        fixture["tool_response"]["id"] = job
        fixture["tool_response"]["recurring"] = proposal["params"]["recurring"]
        # post_tool 會記實際建立日；和本測試固定時鐘一致，六天續建才能不受執行日期影響。
        with mock.patch.object(runs, "now", return_value=self.now.astimezone(runs.UTC).isoformat()):
            self.cron.post_tool(fixture)

    def confirm_missing(self):
        insurance = self.cron.load(SID)["insurance"]
        return self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(
            jobs=[dict(id=insurance["job_id"], **insurance["params"])])))

    def test_night_has_only_readback_and_digest_wakes(self):
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        self.digest()
        first = self.cron.propose(SID, self.now)
        self.assertEqual(first["nominal"], "2026-10-21T07:30:00+08:00")
        self.assertEqual(first["params"]["cron"], "46 7 21 10 *")
        self.assertIs(first["params"]["recurring"], False)
        self.created(first)
        runs.atomic(inbox.heartbeat(), first["timer_at"])
        with mock.patch.object(inbox, "tick", side_effect=AssertionError("不得重跑檢查")), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, first["token"], at=dt.datetime(2026, 10, 21, 7, 46, 1, tzinfo=TZ))
        self.assertIn('"cron": "2 9 21 10 *"', output.getvalue())
        second = self.cron.load(SID)["proposal"]
        self.created(second, "abcd1234")
        runs.atomic(inbox.heartbeat(), second["timer_at"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.cron.tick(SID, second["token"], at=dt.datetime(2026, 10, 21, 9, 2, 1, tzinfo=TZ))
        third = self.cron.load(SID)["proposal"]
        self.assertEqual(third["params"]["cron"], "2 16 21 10 *", "下一個是 16:00 清單")

    def test_running_insurance_and_no_work(self):
        self.assertIsNone(self.cron.propose(SID, self.now))
        runs.append(SID, "run_start", kind="process", run_id="watch", marker="none")
        plan = self.cron.propose(SID, self.now)
        self.assertEqual(plan["at"], "2026-10-20T22:29:00+08:00")
        self.assertEqual(plan["reason"], "running")
        self.assertIs(plan["params"]["recurring"], False)

    def test_utc_expiry_and_all_cron_parameters_use_host_timezone(self):
        dnd = importlib.import_module('dnd')
        at = dt.datetime(2026, 10, 23, 16, 51, tzinfo=TZ)
        pending = [dict(content=dict(expires_at='2026-10-23T08:53:00+00:00'))]
        with mock.patch.dict(os.environ, TZ='Asia/Taipei'):
            time.tzset()
            try:
                with mock.patch.object(dnd, 'pending_requests', return_value=pending), mock.patch.object(self.cron, 'has_running', return_value=False):
                    plan = self.cron.proposal(SID, at)
                    self.assertEqual(plan['reason'], 'dnd-expiry')
                    self.assertEqual(plan['params']['cron'], '16 17 23 10 *')
                    late = self.cron.proposal(SID, at.replace(minute=55))
                    self.assertEqual(late['params']['cron'], '16 17 23 10 *')
                    overdue = self.cron.proposal(SID, at.replace(hour=17, minute=16))
                    self.assertEqual(overdue['params']['cron'], '17 17 23 10 *')
                # 共用轉換入口也涵蓋跨日、其他來源及以 UTC 保存的重試。
                for stamp, cron in [('2026-10-23T16:02:00+00:00', '2 0 24 10 *'),
                                    ('2026-10-23T08:55:00+00:00', '55 16 23 10 *')]:
                    result = self.cron.parameters(SID, dict(at=stamp))
                    self.assertEqual(result['params']['cron'], cron)
                # 已清掃或關閉時不再根據待決請求叫醒；無其他工作便不排。
                with mock.patch.object(dnd, 'pending_requests', return_value=[]), mock.patch.object(self.cron, 'has_running', return_value=False):
                    self.assertIsNone(self.cron.proposal(SID, at.replace(minute=55)))
                    running = self.cron.proposal(SID, at.replace(minute=55), force_running=True)
                    self.assertEqual(running['reason'], 'running')
                    self.assertEqual(running['params']['cron'], '25 17 23 10 *')
            finally:
                self.addCleanup(time.tzset)
        time.tzset()

    def test_6skz_expiries_share_wake_after_next_fallback_and_tick_once(self):
        dnd = importlib.import_module("dnd")
        for minute, expiries, timer in ((20, (23, 40), "2026-10-20T22:44:00+08:00"),
                                       (50, (53, 59), "2026-10-20T23:14:00+08:00")):
            with self.subTest(minute=minute), mock.patch.dict(os.environ, FALLBACK_WAKE_RUNNING_MIN="55"):
                self.cron.save(SID, dict(insurance=self.cron.load(SID)["insurance"]))
                at = self.now.replace(minute=minute)
                pending = [dict(content=dict(expires_at=at.replace(minute=m).isoformat())) for m in reversed(expiries)]
                with mock.patch.object(dnd, "pending_requests", return_value=pending):
                    message = self.cron.once_reminder(SID, at)
                    self.assertEqual(message.count("CronCreate "), 1)
                    plan = self.cron.load(SID)["proposal"]
                    expected_timer = dt.datetime.fromisoformat(timer)
                    self.assertEqual(plan["reason"], "dnd-expiry")
                    self.assertEqual(runs.stamp(plan["nominal"]), at.replace(minute=expiries[0]))
                    self.assertEqual(runs.stamp(plan["timer_at"]), expected_timer)
                    self.assertEqual(runs.stamp(plan["at"]), expected_timer + dt.timedelta(minutes=2))
                    self.created(plan)
                    self.assertEqual(self.cron.once_reminder(SID, at + dt.timedelta(minutes=1)), "")
                    self.assertEqual(self.cron.load(SID)["token"], plan["token"])
                # 模擬兜底檢查在 :44／:14 後完成並交回清單，:46／:16 才觸發。
                runs.atomic(inbox.heartbeat(), (expected_timer + dt.timedelta(seconds=30)).isoformat())
                inbox.write(SID, "fallback", f"⚠ EXPIRIES_SWEPT_{minute}")
                with mock.patch.object(dnd, "pending_requests", return_value=[]), contextlib.redirect_stdout(io.StringIO()) as output:
                    self.cron.tick(SID, plan["token"], runs.stamp(plan["at"]))
                self.assertIn("EXPIRIES_SWEPT", output.getvalue())
                self.assertNotIn("補排", output.getvalue())
                self.assertNotIn("交主控", output.getvalue())
                self.assertEqual(self.cron.load(SID)["status"], "fired")
                self.assertEqual(self.cron.load(SID)["retry_count"], 0)

    def test_6skz_expiry_only_preempts_a_later_candidate(self):
        dnd = importlib.import_module("dnd")
        at = self.now.replace(minute=20)
        pending = [dict(content=dict(expires_at=at.replace(minute=23).isoformat()))]
        for minutes, reason, wake_minute in ((10, "running", 29), (26, "running", 46), (55, "dnd-expiry", 46)):
            with self.subTest(minutes=minutes), mock.patch.dict(os.environ, FALLBACK_WAKE_RUNNING_MIN=str(minutes)), \
                    mock.patch.object(dnd, "pending_requests", return_value=pending):
                plan = self.cron.next_wake(SID, at)
                self.assertEqual(plan["reason"], reason)
                self.assertEqual(runs.stamp(plan["at"]), at.replace(minute=wake_minute))

    def test_8o1g_only_approval_and_option_expiries_wake(self):
        dnd = importlib.import_module("dnd")
        at = self.now.replace(minute=20)
        def pending(version, minute):
            return dict(content=dict(v=version, expires_at=at.replace(minute=minute).isoformat()))
        with mock.patch.dict(os.environ, FALLBACK_WAKE_RUNNING_MIN="55"), \
                mock.patch.object(self.cron, "has_running", return_value=False):
            for versions, reason in [([3], "running"), ([1], "dnd-expiry"), ([2], "dnd-expiry"), ([3, 1], "dnd-expiry"), ([3, 2], "dnd-expiry")]:
                with self.subTest(versions=versions), mock.patch.object(dnd, "pending_requests", return_value=[pending(v, 21 if v == 3 else 25) for v in versions]):
                    plan = self.cron.next_wake(SID, at)
                    self.assertEqual(plan["reason"], reason)
                    if reason == "dnd-expiry":
                        self.assertEqual(runs.stamp(plan["nominal"]), at.replace(minute=25))

    def test_r2_daily_digest_across_dst_keeps_local_nine(self):
        self.digest()
        cases = [('America/New_York', '2026-10-31T22:00:00-04:00', '2 9 1 11 *', '2026-11-01T09:00:00-05:00'),
                 ('America/New_York', '2026-03-07T22:00:00-05:00', '2 9 8 3 *', '2026-03-08T09:00:00-04:00'),
                 ('Asia/Taipei', '2026-10-31T22:00:00+08:00', '2 9 1 11 *', '2026-11-01T09:00:00+08:00'),
                 ('UTC', '2026-03-07T22:00:00+00:00', '2 9 8 3 *', '2026-03-08T09:00:00+00:00')]
        self.addCleanup(time.tzset)
        for zone, stamp, expected, nominal in cases:
            with self.subTest(zone=zone, stamp=stamp), mock.patch.dict(os.environ, TZ=zone):
                time.tzset()
                at = dt.datetime.fromisoformat(stamp).astimezone()
                plan = self.cron.proposal(SID, at)
                self.assertEqual(plan['reason'], 'daily-digest')
                self.assertEqual(plan['params']['cron'], expected)
                self.assertEqual(plan['nominal'], nominal)

    def test_r2_absolute_beads_and_gate_sources_across_dst(self):
        cases = [('2026-10-30T22:00:00-04:00', '2026-11-01T09:00:00-05:00',
                  '16 9 1 11 *', '16 10 31 10 *'),
                 ('2026-03-06T22:00:00-05:00', '2026-03-08T09:00:00-04:00',
                  '16 9 8 3 *', '16 8 7 3 *')]
        self.addCleanup(time.tzset)
        with mock.patch.dict(os.environ, TZ='America/New_York'):
            time.tzset()
            for stamp, target, defer_cron, due_cron in cases:
                at = dt.datetime.fromisoformat(stamp).astimezone()
                for source in ('defer_until', 'due_at', 'gate'):
                    with self.subTest(stamp=stamp, source=source):
                        row = dict(metadata=dict(gate_when='time:' + target)) if source == 'gate' else {source: target}
                        self.tasks(row)
                        plan = self.cron.proposal(SID, at)
                        self.assertEqual(plan['params']['cron'], due_cron if source == 'due_at' else defer_cron)
                        expected = dt.datetime.fromisoformat(target).astimezone(dt.UTC)
                        if source == 'due_at':
                            expected -= dt.timedelta(hours=24)
                        self.assertEqual(dt.datetime.fromisoformat(plan['nominal']).astimezone(dt.UTC), expected)

    def test_relative_beads_path_from_subdirectory(self):
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        runs.atomic(runs.root() / "fallback.conf", "FALLBACK_BEADS_JSONL=issues.jsonl\n")
        nested = Path(self.tmp.name) / "tools" / "nested"
        nested.mkdir(parents=True)
        with mock.patch.dict(os.environ):
            os.environ.pop("FALLBACK_BEADS_JSONL", None)
            with contextlib.chdir(nested):
                plan = self.cron.next_wake(SID, self.now, recover=True)
        self.assertEqual(plan["nominal"], "2026-10-21T07:30:00+08:00")

    def test_delayed_armed_wake_only_recovers_after_confirmed_missing(self):
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        fired = runs.stamp(plan["at"]).astimezone(TZ)
        self.assertIn("延後中", self.cron.once_reminder(SID, fired + dt.timedelta(minutes=3)))
        self.assertEqual(self.cron.load(SID)["job_id"], "1234abcd")
        later = fired + dt.timedelta(minutes=3, seconds=1)
        self.assertIn("延後中", self.cron.once_reminder(SID, later))
        self.confirm_missing()
        message = self.cron.once_reminder(SID, later)
        self.assertIn("CronCreate", message)
        self.assertNotIn("CronDelete", message)
        recovered = self.cron.load(SID)
        self.assertIsNone(recovered["job_id"])
        self.assertGreater(runs.stamp(recovered["proposal"]["at"]), later)
        self.assertEqual(recovered["proposal"]["timer_at"], plan["timer_at"])
        self.created(recovered["proposal"], "abcd5678")
        self.assertEqual(self.cron.load(SID)["job_id"], "abcd5678")
        self.assertEqual(self.cron.once_reminder(SID, later), "")

    def test_due_gate_scope_and_user_wait_exclusion(self):
        self.tasks(dict(due_at="2026-10-22T05:00:00+08:00", defer_until="2026-10-21T07:30:00+08:00",
                        metadata=dict(gate_when="time:2026-10-21T06:00:00+08:00")))
        plan = self.cron.propose(SID, self.now)
        self.assertEqual(plan["nominal"], "2026-10-21T05:00:00+08:00")
        self.tasks(dict(labels=["ready-for-human"], defer_until="2026-10-21T07:30:00+08:00"))
        self.assertIsNone(self.cron.propose(SID, self.now))
        self.issues.write_text(json.dumps(dict(id="acme-arch-zrbw.9.1", status="open", defer_until="2026-10-21T07:30:00+08:00")) + "\n")
        self.assertIsNone(self.cron.propose(SID, self.now))

    def test_no_duplicate_job_and_restart_invalidates_record(self):
        self.digest()
        proposal = self.cron.propose(SID, self.now)
        self.created(proposal)
        self.assertEqual(self.cron.reminder(SID, self.now), "")
        self.assertEqual(self.cron.reminder(SID, self.now + dt.timedelta(minutes=1)), "")
        self.assertEqual(self.cron.load(SID)["job_id"], "1234abcd")
        runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code", harness_pid=os.getpid(), harness_pid_start="restarted")
        reminder = self.cron.reminder(SID, self.now)
        self.assertNotIn("CronDelete", reminder)
        self.assertIn("CronCreate", reminder)

    def test_fmdd_first_offer_contains_only_create_parameters(self):
        self.digest()
        message = self.cron.once_reminder(SID, self.now)
        self.assertTrue(message.startswith("CronCreate "))
        self.assertNotIn("CronList", message)
        self.assertEqual(json.loads(message.removeprefix("CronCreate ")), self.cron.load(SID)["proposal"]["params"])

    def test_fmdd_earlier_wake_is_kept_and_earlier_replacement_deletes_first(self):
        self.digest()
        first = self.cron.propose(SID, self.now)
        self.created(first)
        self.assertEqual(self.cron.once_reminder(SID, self.now), "")
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        message = self.cron.once_reminder(SID, self.now)
        prefix = '先 CronDelete {"id": "1234abcd"}，成功後再建立；CronCreate '
        self.assertTrue(message.startswith(prefix))
        self.assertNotIn("CronList", message)
        self.assertEqual(json.loads(message.removeprefix(prefix)), self.cron.load(SID)["proposal"]["params"])

    def test_fmdd_unregistered_offer_stays_bounded_even_after_expiry(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        fired = runs.stamp(first["at"]).astimezone(TZ)
        for at in (self.now + dt.timedelta(minutes=1), fired, fired + dt.timedelta(minutes=4), fired + dt.timedelta(days=10)):
            with self.subTest(at=at):
                message = self.cron.once_reminder(SID, at)
                self.assertEqual(self.cron.load(SID)["proposal"], first)
                if at >= fired:
                    self.assertIn("未確認建立", message)
                    self.assertIn("CronList", message)
                    self.assertEqual(len(message.splitlines()), 1)
                    self.assertNotIn("CronCreate", message, "過期提議只能警示，不能直接重建舊 cron 日期")
                self.assertEqual(self.cron.propose(SID, at), first, "claude-plan 的相容入口也不能換提議")
        runs.atomic(inbox.heartbeat(), first["timer_at"])
        inbox.write(SID, "fallback", "⚠ MISSED_CREATE_REGISTRATION")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, first["token"], at=fired)
        self.assertIn("MISSED_CREATE_REGISTRATION", output.getvalue())
        after = self.cron.load(SID)
        with contextlib.redirect_stdout(io.StringIO()) as duplicate:
            self.cron.tick(SID, first["token"], at=fired + dt.timedelta(seconds=1))
        self.assertEqual(duplicate.getvalue(), "")
        self.assertEqual(self.cron.load(SID), after)

    def test_fmdd_insurance_waits_for_delayed_wake_then_repairs_confirmed_loss(self):
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        first = self.cron.propose(SID, self.now)
        self.created(first)
        insurance = self.cron.load(SID)["insurance"]
        fired = runs.stamp(first["at"]).astimezone(TZ)
        with contextlib.redirect_stdout(io.StringIO()) as grace:
            self.cron.tick(SID, insurance["token"], at=fired + dt.timedelta(minutes=3))
        self.assertNotIn("CronCreate", grace.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as expired:
            self.cron.tick(SID, insurance["token"], at=fired + dt.timedelta(minutes=4))
        self.assertNotIn("CronCreate", expired.getvalue())
        self.confirm_missing()
        with contextlib.redirect_stdout(io.StringIO()) as expired:
            self.cron.tick(SID, insurance["token"], at=fired + dt.timedelta(minutes=6))
        self.assertIn("CronCreate", expired.getvalue())
        self.assertNotIn("CronList", expired.getvalue())
        repair = self.cron.load(SID)["proposal"]
        with contextlib.redirect_stdout(io.StringIO()) as repeated:
            self.cron.tick(SID, insurance["token"], at=fired + dt.timedelta(hours=4))
        self.assertNotIn("CronCreate", repeated.getvalue())
        self.assertEqual(self.cron.load(SID)["proposal"], repair)

    def test_fmdd_unregistered_tick_without_next_wake_runs_once(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        plan = self.cron.load(SID)["proposal"]
        (runs.root() / "global/herdr-daily-digest.md").unlink()
        runs.atomic(inbox.heartbeat(), plan["timer_at"])
        fired = runs.stamp(plan["at"]).astimezone(TZ)
        with contextlib.redirect_stdout(io.StringIO()) as first:
            self.cron.tick(SID, plan["token"], at=fired)
        self.assertTrue(first.getvalue())
        before = self.cron.load(SID)
        with contextlib.redirect_stdout(io.StringIO()) as duplicate:
            self.cron.tick(SID, plan["token"], at=fired + dt.timedelta(seconds=1))
        self.assertEqual(duplicate.getvalue(), "")
        self.assertEqual(self.cron.load(SID), before)
        late = dict(session_id=SID, tool_name="CronCreate", tool_input=plan["params"], tool_response=dict(id="deadbeef", recurring=False))
        self.assertIn('CronDelete {"id": "deadbeef"}', self.cron.post_tool(late))
        listed = dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=[dict(id="deadbeef", **plan["params"])]))
        self.assertIn('CronDelete {"id": "deadbeef"}', self.cron.post_tool(listed))
        self.assertEqual(self.cron.load(SID)["status"], "fired")

    def test_fmdd_optional_list_can_release_an_unconfirmed_offer(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        plan = self.cron.load(SID)["proposal"]
        later = runs.stamp(plan["at"]) + dt.timedelta(minutes=4)
        self.assertIn("未確認建立", self.cron.once_reminder(SID, later))
        self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=[])))
        self.assertIn("CronCreate", self.cron.once_reminder(SID, later))
        self.assertNotEqual(self.cron.load(SID)["proposal"]["token"], plan["token"])

    def test_fmdd_repeated_confirmed_loss_stops_after_two_repairs(self):
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        plan = self.cron.propose(SID, self.now)
        for attempt in range(3):
            self.created(plan)
            # 即使 timer 健康，連續確認遺失的叫醒鏈也不能一直補建。
            runs.atomic(inbox.heartbeat(), plan["timer_at"])
            later = runs.stamp(plan["at"]) + dt.timedelta(minutes=4)
            message = self.confirm_missing() + self.cron.once_reminder(SID, later)
            if attempt < 2:
                self.assertIn("CronCreate", message)
                plan = self.cron.load(SID)["proposal"]
            else:
                self.assertNotIn("CronCreate", message)
                self.assertIn("交主控", message)
        for hours in (1, 4, 24):
            at = later + dt.timedelta(hours=hours)
            self.assertEqual(self.cron.reminder(SID, at), "")
            self.assertIsNone(self.cron.propose(SID, at))
        self.cron.resume(SID)
        self.assertIn("CronCreate", self.cron.once_reminder(SID, later))

    def test_fmdd_valid_tick_clears_consecutive_expiry_count(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        later = runs.stamp(plan["at"]) + dt.timedelta(minutes=4)
        self.confirm_missing()
        self.cron.once_reminder(SID, later)
        repair = self.cron.load(SID)["proposal"]
        self.created(repair)
        self.assertEqual(self.cron.load(SID)["expiry_count"], 1)
        runs.atomic(inbox.heartbeat(), repair["timer_at"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.cron.tick(SID, repair["token"], at=runs.stamp(repair["at"]))
        self.assertEqual(self.cron.load(SID)["expiry_count"], 0)

    def test_fmdd_insurance_offer_and_prompt_never_require_list(self):
        message = self.cron.insurance_reminder(SID, self.now + dt.timedelta(days=6))
        self.assertTrue(message.startswith('先 CronDelete {"id": "feedcafe"}，成功後再建立；CronCreate '))
        self.assertNotIn("CronList", message)
        data = self.cron.load(SID)
        data["insurance"]["job_id"] = None
        self.cron.save(SID, data)
        message = self.cron.insurance_reminder(SID, self.now)
        self.assertTrue(message.startswith("CronCreate "))
        self.assertNotIn("CronList", message)

    def test_fmdd_non_wake_create_advises_beads_without_mutation(self):
        payload = dict(session_id=SID, hook_event_name="PostToolUse", tool_name="CronCreate",
                       tool_input=dict(cron="3 14 * * *", prompt="另建提醒", recurring=False),
                       tool_response=dict(id="1234abcd", recurring=False))
        before = self.cron.load(SID)
        # CLI 使用真實時鐘；本案例不應因固定測試日超過六天而觸發保險續建。
        before["insurance"]["created_at"] = dt.datetime.now(runs.UTC).isoformat()
        self.cron.save(SID, before)
        for prompt, expected in (("另建提醒", True), ("zrbw-wake:example:token", False)):
            payload["tool_input"]["prompt"] = prompt
            result = subprocess.run([sys.executable, str(SCRIPTS / "inbox.py"), "claude-hook"], input=json.dumps(payload), capture_output=True, text=True, check=True)
            message = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"] if result.stdout else ""
            self.assertEqual("waiting-lead" in message, expected)
            if expected:
                self.assertEqual(len(message.splitlines()), 1)
                for word in ("Beads", "延後", "scope.conf", "session", "內容會留在對話脈絡中，直到對話被壓縮"):
                    self.assertIn(word, message)
                self.assertNotIn("CronDelete", message)
                self.assertNotIn("CronCreate", message)
            self.assertEqual(self.cron.load(SID), before)
        (runs.root() / "sessions" / SID / "scope.conf").unlink()
        payload["tool_input"]["prompt"] = "另建提醒"
        self.assertEqual(self.cron.post_tool(payload), "")

    def test_fix_r1_expired_offer_warns_in_hook_and_insurance(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        later = runs.stamp(first["at"]) + dt.timedelta(minutes=4)
        for mode in ("off", "on"):
            with self.subTest(insurance=mode), mock.patch.dict(os.environ, FALLBACK_INSURANCE=mode):
                warning = self.cron.once_reminder(SID, later)
                self.assertTrue(warning.startswith("⚠ 叫醒提議 " + first["at"]))
                self.assertIn("未確認建立", warning)
                self.assertIn("交主控", warning)
                self.assertIn("CronList", warning)
                self.assertEqual(self.cron.load(SID)["proposal"], first)
        insurance = self.cron.load(SID)["insurance"]
        with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("保險不得讀 inbox")), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, insurance["token"], at=later)
        self.assertEqual(output.getvalue().strip(), warning)
        self.assertEqual(self.cron.load(SID)["proposal"], first)
        payload = dict(session_id=SID, hook_event_name="PostToolUse", tool_name="Bash", tool_input={}, tool_response={})
        remind = self.cron.reminder
        with mock.patch.object(self.cron, "reminder", side_effect=lambda sid, **kw: remind(sid, later, **kw)), mock.patch.object(sys, "argv", ["inbox.py", "claude-hook"]), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(io.StringIO()) as hook:
            inbox.main()
        self.assertEqual(json.loads(hook.getvalue())["hookSpecificOutput"]["additionalContext"], warning)

    def test_fix_r2_unregistered_insurance_offers_only_three_times(self):
        data = self.cron.load(SID)
        data["insurance"] = {}
        self.cron.save(SID, data)
        first = None
        for attempt in range(10):
            message = self.cron.insurance_reminder(SID, self.now + dt.timedelta(hours=attempt))
            plan = self.cron.load(SID)["insurance_proposal"]
            if first is None:
                first = plan
            self.assertEqual(plan, first, "未確認保險不能換提議或 token")
            if attempt < 3:
                self.assertTrue(message.startswith("CronCreate "))
                self.assertNotIn("CronList", message)
            else:
                self.assertIn("停止重提", message)
                self.assertIn("未確認建立", message)
                self.assertIn("CronList", message)
                self.assertNotIn("CronCreate", message)
        self.assertEqual(self.cron.load(SID)["insurance_offer_count"], 3)

    def test_fix_r2_missed_insurance_registration_warns_on_tick_then_list_recovers(self):
        data = self.cron.load(SID)
        data["insurance"] = {}
        self.cron.save(SID, data)
        self.cron.insurance_reminder(SID, self.now)
        first = self.cron.load(SID)["insurance_proposal"]
        # 假定建立成功，但刻意不送入 PostToolUse；再次提醒仍是同一份提議。
        self.cron.insurance_reminder(SID, self.now + dt.timedelta(hours=1))
        self.assertEqual(self.cron.load(SID)["insurance_proposal"], first)
        before = self.cron.load(SID)
        with mock.patch.dict(os.environ, FALLBACK_INSURANCE="off"), contextlib.redirect_stdout(io.StringIO()) as disabled:
            self.cron.tick(SID, first["token"], at=runs.stamp(first["at"]))
        self.assertEqual(disabled.getvalue(), "")
        self.assertEqual(self.cron.load(SID), before)
        with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("未確認保險不得讀 inbox")), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, first["token"], at=runs.stamp(first["at"]))
        self.assertIn("⚠ 保險提議", output.getvalue())
        self.assertIn("未確認建立", output.getvalue())
        self.assertIn("CronList", output.getvalue())
        self.assertIn("停止重提", self.cron.insurance_reminder(SID, self.now))
        self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=[dict(id="feedcafe", **first["params"])])))
        current = self.cron.load(SID)
        self.assertEqual(current["insurance"]["job_id"], "feedcafe")
        self.assertEqual(current["insurance_offer_count"], 0)
        with contextlib.redirect_stdout(io.StringIO()) as registered:
            self.cron.tick(SID, first["token"], at=runs.stamp(first["at"]) + dt.timedelta(hours=4))
        self.assertNotIn("未確認建立", registered.getvalue())

    def test_fix_r2_list_absence_and_successful_create_release_offer_limit(self):
        data = self.cron.load(SID)
        data["insurance"] = {}
        self.cron.save(SID, data)
        for attempt in range(4):
            self.cron.insurance_reminder(SID, self.now)
        self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=[])))
        self.assertTrue(self.cron.insurance_reminder(SID, self.now).startswith("CronCreate "))
        first = self.cron.load(SID)["insurance_proposal"]
        self.created(first, "feedcafe")
        self.assertEqual(self.cron.load(SID)["insurance_offer_count"], 0)
        self.assertEqual(self.cron.insurance_reminder(SID, self.now), "")

    def test_fix_r2_setting_and_identity_changes_reset_pending_insurance(self):
        data = self.cron.load(SID)
        data["insurance"] = {}
        self.cron.save(SID, data)
        for attempt in range(4):
            self.cron.insurance_reminder(SID, self.now)
        old = self.cron.load(SID)["insurance_proposal"]
        with mock.patch.dict(os.environ, FALLBACK_INSURANCE_HOURS="6"):
            self.assertTrue(self.cron.insurance_reminder(SID, self.now).startswith("CronCreate "))
            changed = self.cron.load(SID)["insurance_proposal"]
            self.assertEqual(changed["params"]["cron"], "16 */6 * * *")
            self.assertNotEqual(changed["token"], old["token"])
            for attempt in range(3):
                self.cron.insurance_reminder(SID, self.now)
            runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code", harness_pid=os.getpid(), harness_pid_start="restarted")
            self.assertTrue(self.cron.insurance_reminder(SID, self.now).startswith("CronCreate "))
            self.assertNotEqual(self.cron.load(SID)["insurance_proposal"]["token"], changed["token"])
        with mock.patch.dict(os.environ, FALLBACK_INSURANCE="off"):
            self.assertEqual(self.cron.insurance_reminder(SID, self.now), "")
        self.assertIsNone(self.cron.load(SID)["insurance_proposal"])
        self.assertEqual(self.cron.load(SID)["insurance_offer_count"], 0)

    def test_identity_change_accepts_new_once_and_insurance(self):
        self.digest()
        self.created(self.cron.propose(SID, self.now))
        runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code", harness_pid=os.getpid(), harness_pid_start="restarted")
        message = self.cron.reminder(SID, self.now)
        self.assertNotIn("CronDelete", message, "舊程序的排程已消失，不能要求刪除舊 id")
        self.assertEqual(message.count("CronCreate"), 2)
        pending = self.cron.load(SID)
        for key, job in (("proposal", "abcd5678"), ("insurance_proposal", "1088fc7f")):
            plan = pending[key]
            payload = dict(session_id=SID, tool_name="CronCreate", tool_input=plan["params"],
                           tool_response=dict(id=job, recurring=plan["params"]["recurring"]))
            self.assertEqual(self.cron.post_tool(payload), "", "新程序的排程不能被當成重複項刪掉")
        current = self.cron.load(SID)
        self.assertEqual(current["job_id"], "abcd5678")
        self.assertEqual(current["insurance"]["job_id"], "1088fc7f")
        self.assertEqual(current["identity"], self.cron.identity(SID))
        self.assertEqual(current["insurance"]["identity"], self.cron.identity(SID))
        self.assertEqual(self.cron.reminder(SID, self.now), "")

    def test_tick_reads_inbox_and_ack_prevents_reprocessing(self):
        self.digest()
        proposal = self.cron.propose(SID, self.now)
        self.created(proposal)
        runs.atomic(inbox.heartbeat(), proposal["timer_at"])
        inbox.write(SID, "fallback", "⚠ PROCESS_ONCE")
        with mock.patch.object(inbox, "tick", side_effect=AssertionError("不得重跑檢查")), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, proposal["token"], at=dt.datetime.fromisoformat(proposal["at"]) + dt.timedelta(seconds=1))
        self.assertIn("PROCESS_ONCE", output.getvalue())
        inbox.ack(SID, "fallback", 1)
        with contextlib.redirect_stdout(io.StringIO()) as duplicate:
            self.cron.tick(SID, proposal["token"], at=dt.datetime.fromisoformat(proposal["at"]) + dt.timedelta(seconds=2))
        self.assertNotIn("PROCESS_ONCE", duplicate.getvalue())
        self.assertNotIn("CronCreate", duplicate.getvalue())

    def test_late_timer_retries_twice_without_sleep(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        for attempt in (1, 2):
            fired = dt.datetime.fromisoformat(plan["at"])
            with mock.patch.object(subprocess, "run", side_effect=AssertionError("不得重跑檢查")), contextlib.redirect_stdout(io.StringIO()) as output:
                self.cron.tick(SID, plan["token"], at=fired)
            self.assertEqual(len(output.getvalue().splitlines()), 1)
            self.assertIn("CronCreate", output.getvalue())
            plan = self.cron.load(SID)["proposal"]
            self.assertEqual(plan["retry_count"], attempt)
            self.assertEqual(dt.datetime.fromisoformat(plan["at"]), fired + dt.timedelta(minutes=5))
            self.created(plan, f"abcd123{attempt}")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, plan["token"], at=dt.datetime.fromisoformat(plan["at"]))
        self.assertIn("交主控", output.getvalue())
        self.assertNotIn("CronCreate", output.getvalue())
        self.assertEqual(self.cron.load(SID)["status"], "handoff")

    def test_6skz_r2_early_wake_retry_succeeds_after_next_fallback(self):
        with mock.patch.dict(os.environ, FALLBACK_WAKE_RUNNING_MIN="10"):
            self.cron.once_reminder(SID, self.now, force_running=True)
        plan = self.cron.load(SID)["proposal"]
        self.assertEqual(plan["at"], "2026-10-20T22:10:00+08:00")
        self.assertEqual(plan["timer_at"], "2026-10-20T22:14:00+08:00")
        self.created(plan)
        runs.atomic(inbox.heartbeat(), "2026-10-20T22:00:30+08:00")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, plan["token"], runs.stamp(plan["at"]))
        self.assertIn("補排 1/2", output.getvalue())
        retry = self.cron.load(SID)["proposal"]
        self.assertEqual(runs.stamp(retry["at"]), dt.datetime(2026, 10, 20, 22, 16, tzinfo=TZ))
        self.assertEqual(retry["timer_at"], plan["timer_at"])
        self.created(retry, "abcd1231")
        runs.atomic(inbox.heartbeat(), "2026-10-20T22:14:30+08:00")
        inbox.write(SID, "fallback", "⚠ TIMER_CAUGHT_UP")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, retry["token"], runs.stamp(retry["at"]))
        self.assertIn("TIMER_CAUGHT_UP", output.getvalue())
        self.assertNotIn("補排", output.getvalue())
        self.assertNotIn("交主控", output.getvalue())
        self.assertNotEqual(self.cron.load(SID)["status"], "handoff")
        self.assertEqual(self.cron.load(SID)["retry_count"], 1)

    def test_6skz_r2_overdue_timer_retries_at_2251_and_2256_then_handoff(self):
        self.tasks(dict(defer_until="2026-10-20T22:30:00+08:00"))
        for partial in (False, True):
            with self.subTest(partial=partial):
                self.cron.save(SID, dict(insurance=self.cron.load(SID)["insurance"]))
                plan = self.cron.propose(SID, self.now)
                self.assertEqual(plan["at"], "2026-10-20T22:46:00+08:00")
                self.created(plan)
                if partial:
                    runs.atomic(inbox.heartbeat(), plan["timer_at"])
                    runs.atomic(inbox.heartbeat().with_suffix(".json"), json.dumps(dict(errors=[dict(session_id=SID)])))
                for attempt, minute in ((1, 51), (2, 56)):
                    with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("未完成不得讀 inbox")), \
                            contextlib.redirect_stdout(io.StringIO()) as output:
                        self.cron.tick(SID, plan["token"], runs.stamp(plan["at"]))
                    self.assertIn(f"補排 {attempt}/2", output.getvalue())
                    retry = self.cron.load(SID)["proposal"]
                    self.assertEqual(runs.stamp(retry["at"]), self.now.replace(minute=minute))
                    self.assertEqual(retry["timer_at"], plan["timer_at"])
                    self.created(retry, f"abcd123{attempt}")
                    plan = retry
                with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("未完成不得讀 inbox")), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    self.cron.tick(SID, plan["token"], runs.stamp(plan["at"]))
                self.assertIn("交主控", output.getvalue())
                self.assertNotIn("CronCreate", output.getvalue())
                self.assertEqual(self.cron.load(SID)["status"], "handoff")

    def test_partial_failure_for_this_session_retries(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        runs.atomic(inbox.heartbeat(), plan["timer_at"])
        runs.atomic(inbox.heartbeat().with_suffix(".json"), json.dumps(dict(status="partial", errors=[dict(session_id=SID, stage="status", error="TimeoutExpired")])))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, plan["token"], at=dt.datetime.fromisoformat(plan["at"]))
        self.assertIn("補排 1/2", output.getvalue(), "有心跳但本 session 失敗也不能視為 timer 已完成")

    def test_time_gate_and_digest_month_rollover(self):
        self.tasks(dict(metadata=dict(gate_when="time:2026-10-21T06:00:00+08:00")))
        self.assertEqual(self.cron.propose(SID, self.now)["params"]["cron"], "16 6 21 10 *")
        waiting = importlib.import_module("beads_waiting")
        self.assertFalse(waiting.check_cond("time:2026-10-21T06:00:00+08:00", None, ".", {}, self.now)[0])
        self.assertTrue(waiting.check_cond("time:2026-10-21T06:00:00+08:00", None, ".", {}, self.now + dt.timedelta(hours=8))[0])
        self.tasks()
        self.digest()
        self.assertEqual(self.cron.propose(SID, dt.datetime(2026, 10, 31, 22, 0, tzinfo=TZ))["params"]["cron"], "2 9 1 11 *")

    def test_native_cron_list_recovers_missed_create_registration(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        payload = json.loads((Path(__file__).with_name("fixtures") / "cc-cron-tools.json").read_text())[1]
        payload["session_id"] = SID
        payload["tool_response"]["jobs"][0].update(prompt=plan["params"]["prompt"], cron=plan["params"]["cron"])
        insurance = self.cron.load(SID)["insurance"]
        payload["tool_response"]["jobs"].append(dict(id=insurance["job_id"], prompt=insurance["params"]["prompt"], cron=insurance["params"]["cron"]))
        self.cron.post_tool(payload)
        self.assertEqual(self.cron.load(SID)["job_id"], "398750f1")
        self.assertEqual(self.cron.reminder(SID, self.now), "")

    def test_opt_in_and_dispatch_reminders(self):
        runs.append(SID, "run_start", kind="subagent", run_id="child", marker="none")
        with contextlib.redirect_stdout(io.StringIO()) as context:
            runs.context(dict(session_id=SID, hook_event_name="UserPromptSubmit"), "claude-code")
        self.assertIn("CronCreate", context.getvalue())
        command = [sys.executable, str(SCRIPTS / "background-task.py"), "pane-add", "w1:p1", "--session", SID, "--save", "screen.txt", "--bead", "acme-arch-zrbw"]
        fake_bd = runs.root() / 'fake-bd'
        fake_bd.write_text('#!/bin/sh\nif [ "$1" = "--readonly" ]; then printf \'[{"metadata":{"lead_session":"fixture"}}]\'; fi\n')
        fake_bd.chmod(0o755)
        result = subprocess.run(command, capture_output=True, text=True, check=True, env=dict(os.environ, BD_BIN=str(fake_bd)))
        self.assertIn("CronCreate", result.stdout)
        (runs.root() / "sessions" / SID / "scope.conf").unlink()
        self.assertEqual(self.cron.reminder(SID, self.now), "")

    def test_subagent_registration_stays_silent_and_parent_gets_rearm(self):
        fixture = json.loads((Path(__file__).with_name("fixtures") / "cc-run1-background.json").read_text())
        payload = next(row for row in fixture if row["hook_event_name"] == "SubagentStart")
        payload["session_id"] = SID
        with contextlib.redirect_stdout(io.StringIO()) as output:
            runs.hook(payload, "claude-code")
        self.assertEqual(output.getvalue(), "", "登記 hook stdout 仍須為空")
        self.assertIn("CronCreate", (runs.root() / "sessions" / SID / "claude-wake-rearm.txt").read_text())
        payload = next(row for row in fixture if row["hook_event_name"] == "PostToolUse" and row.get("tool_name") == "Agent")
        payload["session_id"] = SID
        result = subprocess.run([sys.executable, str(SCRIPTS / "inbox.py"), "claude-hook"], input=json.dumps(payload), capture_output=True, text=True, timeout=1)
        self.assertEqual(result.returncode, 0)
        self.assertIn("CronCreate", json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"])
        result = subprocess.run([sys.executable, str(SCRIPTS / "agent-runs.py"), "start", "--session", SID, "--kind", "process", "--run-id", "monitor"], capture_output=True, text=True, check=True)
        self.assertIn("CronCreate", result.stdout)

    def test_replacement_deletes_old_before_binding_new(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        runs.append(SID, "run_start", kind="subagent", run_id="child", marker="none")
        message = self.cron.reminder(SID, self.now)
        self.assertLess(message.index("CronDelete"), message.index("CronCreate"))
        replacement = self.cron.load(SID)["proposal"]
        # 忽略先刪的要求時，成功回應也不能覆蓋現存 job；須印出清除重複項目的命令。
        fixture = json.loads((Path(__file__).with_name("fixtures") / "cc-cron-tools.json").read_text())
        duplicate = fixture[0]
        duplicate.update(session_id=SID, tool_input=replacement["params"])
        duplicate["tool_response"]["id"] = "abcd5678"
        self.assertIn('CronDelete {"id": "abcd5678"}', self.cron.post_tool(duplicate))
        self.assertEqual(self.cron.load(SID)["job_id"], "1234abcd")
        deleted = fixture[2]
        deleted.update(session_id=SID, tool_input=dict(id="1234abcd"), tool_response=dict(id="1234abcd"))
        self.cron.post_tool(deleted)
        self.created(replacement, "abcd5678")
        self.assertEqual(self.cron.load(SID)["job_id"], "abcd5678")

    def test_four_hour_insurance_renewal_and_lost_one_shot(self):
        old = self.cron.load(SID)["insurance"]
        self.assertEqual(old["params"]["cron"], "16 */4 * * *")
        self.assertIs(old["params"]["recurring"], True)
        self.assertEqual(self.cron.insurance_reminder(SID, self.now), "")
        self.assertIn('CronDelete {"id": "feedcafe"}', self.cron.insurance_reminder(SID, self.now + dt.timedelta(days=6)))
        self.digest()
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, old["token"], at=self.now)
        self.assertIn('"recurring": false', output.getvalue(), "保險回合補回漏掛的單次叫醒")
        self.assertEqual(self.cron.load(SID)["insurance"]["job_id"], "feedcafe")

    def test_insurance_only_repairs_without_reading_inbox(self):
        self.digest()
        inbox.write(SID, "fallback", "⚠ INSURANCE_MUST_NOT_READ")
        before = inbox.state(inbox.folder(SID), "fallback")
        insurance = self.cron.load(SID)["insurance"]
        with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("保險不得讀 inbox")), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, insurance["token"], at=self.now)
        self.assertEqual(len(output.getvalue().splitlines()), 1)
        self.assertIn('"recurring": false', output.getvalue())
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback"), before)
        plan = self.cron.load(SID)["proposal"]
        self.created(plan)
        for fired in (self.now + dt.timedelta(hours=2), runs.stamp(plan["at"]) + dt.timedelta(minutes=3)):
            # 等待實際 tick；不能因為排定時間已過而重排或讀 inbox。
            with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("保險不得讀 inbox")), contextlib.redirect_stdout(io.StringIO()) as skipped:
                self.cron.tick(SID, insurance["token"], at=fired)
            self.assertEqual(len(skipped.getvalue().splitlines()), 1)
            self.assertNotIn("CronCreate", skipped.getvalue())
            self.assertEqual(self.cron.load(SID)["job_id"], "1234abcd")
            self.assertEqual(inbox.state(inbox.folder(SID), "fallback"), before)

    def test_insurance_duplicate_and_rearm_check_both_jobs(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        insurance = self.cron.load(SID)["insurance"]
        fixture = json.loads((Path(__file__).with_name("fixtures") / "cc-cron-tools.json").read_text())[0]
        fixture.update(session_id=SID, tool_input=insurance["params"])
        fixture["tool_response"].update(id="deadbeef", recurring=True)
        self.assertIn('CronDelete {"id": "deadbeef"}', self.cron.post_tool(fixture))
        self.assertEqual(self.cron.load(SID)["insurance"]["job_id"], "feedcafe")
        data = self.cron.load(SID)
        data["insurance"]["job_id"] = None
        self.cron.save(SID, data)
        message = self.cron.reminder(SID, self.now)
        self.assertIn('"recurring": true', message)
        self.assertNotIn('"recurring": false', message)
        data = self.cron.load(SID)
        data["insurance"] = insurance
        data["job_id"] = None
        self.cron.save(SID, data)
        message = self.cron.reminder(SID, self.now)
        self.assertIn('"recurring": false', message)
        self.assertNotIn('"recurring": true', message)
        (runs.root() / "sessions" / SID / "scope.conf").unlink()
        self.assertEqual(self.cron.reminder(SID, self.now), "")

    def test_insurance_recovers_job_missing_from_native_list(self):
        self.digest()
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        insurance = self.cron.load(SID)["insurance"]
        self.assertNotIn("CronList", insurance["params"]["prompt"])
        self.assertNotIn("先 CronList", plan["params"]["prompt"], "單次 job 觸發後會消失，不能先清掉其登記")
        payload = json.loads((Path(__file__).with_name("fixtures") / "cc-cron-tools.json").read_text())[1]
        payload.update(session_id=SID, tool_response=dict(jobs=[dict(id=insurance["job_id"], **insurance["params"])]))
        self.cron.post_tool(payload)
        self.assertIsNone(self.cron.load(SID)["job_id"])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, insurance["token"], at=self.now)
        self.assertIn('"recurring": false', output.getvalue())

    def test_channel_is_reserved_and_waiter_remains_available(self):
        self.digest()
        inbox.write(SID, "fallback", "⚠ RESERVED_CHANNEL")
        before = inbox.state(inbox.folder(SID), "fallback")
        waiter = importlib.import_module("inbox-wait")
        self.assertEqual(inbox.claude_delivery(SID), "cron")
        with mock.patch.dict(os.environ, FALLBACK_CLAUDE_DELIVERY="channel"):
            self.assertEqual(inbox.claude_delivery(SID), "channel")
            data = self.cron.load(SID)
            with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("channel 尚未實作")), mock.patch.object(waiter.time, "sleep", side_effect=AssertionError("channel 不啟動 waiter")), contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(self.cron.reminder(SID, self.now), "")
                self.cron.tick(SID, data["insurance"]["token"], at=self.now)
                waiter.wait(SID, 0.01)
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(self.cron.load(SID), data)
            self.assertEqual(inbox.state(inbox.folder(SID), "fallback"), before)
        with mock.patch.dict(os.environ, FALLBACK_CLAUDE_DELIVERY="waiter", FALLBACK_WAKE_MIN_GAP_MIN="0", FALLBACK_KEEPWARM_MIN=""), contextlib.redirect_stderr(io.StringIO()) as output:
            self.assertEqual(inbox.claude_delivery(SID), "waiter")
            self.assertEqual(self.cron.reminder(SID, self.now), "")
            self.assertEqual(waiter.wait(SID, 0.01), 2)
        self.assertIn("RESERVED_CHANNEL", output.getvalue())
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_acked"], 0)
        with mock.patch.dict(os.environ, FALLBACK_CLAUDE_DELIVERY="typo"):
            with self.assertRaises(ValueError):
                inbox.claude_delivery(SID)

    def test_unconfirmed_create_keeps_same_request_until_readback(self):
        self.digest()
        self.cron.once_reminder(SID, self.now)
        first = self.cron.load(SID)["proposal"]
        self.tasks(dict(defer_until="2026-10-21T07:30:00+08:00"))
        self.cron.once_reminder(SID, self.now)
        self.assertEqual(self.cron.load(SID)["proposal"], first)
        self.created(first)
        self.assertIn('CronDelete {"id": "1234abcd"}', self.cron.once_reminder(SID, self.now))

    def test_child_tool_hook_does_not_schedule_for_lead(self):
        fixture = json.loads((Path(__file__).with_name("fixtures") / "cc-run1-background.json").read_text())
        payload = next(row for row in fixture if row["hook_event_name"] == "PostToolUse" and row.get("tool_name") == "Agent")
        payload.update(session_id=SID, agent_id="nested-agent")
        runs.append(SID, "run_start", kind="subagent", run_id="nested-agent", marker="none")
        result = subprocess.run([sys.executable, str(SCRIPTS / "inbox.py"), "claude-hook"], input=json.dumps(payload), capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_time_gate_requires_timezone_and_source_rejects_bad_rows(self):
        waiting = importlib.import_module("beads_waiting")
        with self.assertRaises(ValueError):
            waiting.check_cond("time:2026-10-21T06:00:00", None, ".", {}, self.now)
        self.issues.write_text("[]\n")
        with self.assertRaises(ValueError):
            self.cron.propose(SID, self.now)

    def test_r2_r1_insurance_recovers_overdue_lost_wake(self):
        self.tasks(dict(defer_until="2026-10-20T07:30:00+08:00"))
        plan = self.cron.propose(SID, self.now.replace(hour=7))
        self.assertEqual(plan["params"]["cron"], "46 7 20 10 *")
        self.created(plan)
        inbox.write(SID, "fallback", "⚠ 到期重看 acme-arch-zrbw.1")
        insurance = self.cron.load(SID)["insurance"]
        payload = dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=[dict(id=insurance["job_id"], **insurance["params"])]))
        self.cron.post_tool(payload)
        at = self.now.replace(hour=8, minute=16)
        with mock.patch.object(inbox, "pending_locked", side_effect=AssertionError("保險不讀 inbox")), contextlib.redirect_stdout(io.StringIO()) as output:
            self.cron.tick(SID, insurance["token"], at=at)
        self.assertIn('"recurring": false', output.getvalue())
        repair = self.cron.load(SID)["proposal"]
        self.assertEqual(repair["at"], "2026-10-20T08:17:00+08:00")
        self.assertEqual(repair["timer_at"], plan["timer_at"])
        self.created(repair)
        runs.atomic(inbox.heartbeat(), repair["timer_at"])
        with contextlib.redirect_stdout(io.StringIO()) as delivered:
            self.cron.tick(SID, repair["token"], at=dt.datetime.fromisoformat(repair["at"]))
        self.assertIn("到期重看", delivered.getvalue())
        inbox.ack(SID, "fallback", 1)
        self.issues.write_text(json.dumps(dict(id="acme-arch-zrbw.1", status="closed", defer_until="2026-10-20T07:30:00+08:00")) + "\n")
        with contextlib.redirect_stdout(io.StringIO()) as finished:
            self.cron.tick(SID, insurance["token"], at=at + dt.timedelta(hours=2))
        self.assertNotIn("CronCreate", finished.getvalue(), "已完成事項不能用舊紀錄重新叫醒")

    def test_r2_r1_recovers_lost_daily_digest_before_tomorrow(self):
        self.digest()
        plan = self.cron.propose(SID, self.now.replace(hour=8))
        self.created(plan)
        insurance = self.cron.load(SID)["insurance"]
        self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=[dict(id=insurance["job_id"], **insurance["params"])])))
        with contextlib.redirect_stdout(io.StringIO()):
            self.cron.tick(SID, insurance["token"], at=self.now.replace(hour=10, minute=16))
        self.assertEqual(self.cron.load(SID)["proposal"]["at"], "2026-10-20T10:17:00+08:00")

    def test_r2_r2_waiter_and_cron_share_first_delivery_and_reminder(self):
        runs.append(SID, "run_start", kind="subagent", run_id="child", marker="none")
        at = self.now.replace(hour=7)
        plan = self.cron.propose(SID, at)
        self.created(plan)
        inbox.write(SID, "fallback", "⚠ SAME_ITEM")
        fired = dt.datetime.fromisoformat(plan["at"])
        with mock.patch.object(runs, "now", return_value=(fired - dt.timedelta(seconds=1)).isoformat()):
            self.assertTrue(inbox.deliver(SID, "fallback", 1, "waiter", lambda body: None))
        before = inbox.state(inbox.folder(SID), "fallback")
        runs.atomic(inbox.heartbeat(), plan["timer_at"])
        with contextlib.redirect_stdout(io.StringIO()) as duplicate:
            self.cron.tick(SID, plan["token"], at=fired)
        self.assertNotIn("SAME_ITEM", duplicate.getvalue())
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback"), before)
        # 30 分鐘未 ack 才重提醒；重提醒不覆寫首次送達來源，且下一次不再重印。
        for minutes, expected in ((31, True), (32, False)):
            later = fired + dt.timedelta(minutes=minutes)
            plan = self.cron.propose(SID, later - dt.timedelta(minutes=30))
            self.created(plan)
            runs.atomic(inbox.heartbeat(), plan["timer_at"])
            with mock.patch.object(runs, "now", return_value=later.isoformat()), contextlib.redirect_stdout(io.StringIO()) as reminder:
                self.cron.tick(SID, plan["token"], at=later)
            self.assertEqual("SAME_ITEM" in reminder.getvalue(), expected)
        state = inbox.state(inbox.folder(SID), "fallback")
        self.assertEqual(state["delivered_via"], "waiter")
        self.assertEqual(state["delivered_at"], before["delivered_at"])
        self.assertEqual(state["reminded_at"], (fired + dt.timedelta(minutes=31)).isoformat())

    def test_r2_r3_handoff_survives_post_tool_until_recovery_or_resume(self):
        self.digest()
        runs.append(SID, "run_start", kind="subagent", run_id="child", marker="none")
        plan = self.cron.propose(SID, self.now)
        self.created(plan)
        for attempt in range(3):
            fired = dt.datetime.fromisoformat(plan["at"])
            with contextlib.redirect_stdout(io.StringIO()) as message:
                self.cron.tick(SID, plan["token"], at=fired)
            if attempt < 2:
                plan = self.cron.load(SID)["proposal"]
                self.created(plan)
        self.assertIn("交主控", message.getvalue())
        stopped = self.cron.load(SID)
        self.assertEqual(stopped["status"], "handoff")
        payload = dict(session_id=SID, hook_event_name="PostToolUse", tool_name="Bash", tool_input=dict(command="claude-tick"), tool_response=dict(stdout=message.getvalue()))
        with mock.patch.object(sys, "argv", ["inbox.py", "claude-hook"]), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(io.StringIO()) as hook:
            inbox.main()
        self.assertNotIn("CronCreate", hook.getvalue())
        self.assertEqual(self.cron.load(SID)["status"], "handoff")
        self.assertIsNone(self.cron.propose(SID, fired))
        self.assertEqual(self.cron.reminder(SID, fired, force_running=True), "")
        # 已送出的舊建立要求遲到，也不能清掉 handoff。
        late = dict(session_id=SID, tool_name="CronCreate", tool_input=plan["params"], tool_response=dict(id="deadbeef", recurring=False))
        self.assertIn('CronDelete {"id": "deadbeef"}', self.cron.post_tool(late))
        self.assertEqual(self.cron.load(SID)["status"], "handoff")
        insurance = stopped["insurance"]
        jobs = [dict(id="deadbeef", **plan["params"]), dict(id=insurance["job_id"], **insurance["params"])]
        self.assertIn('CronDelete {"id": "deadbeef"}', self.cron.post_tool(dict(session_id=SID, tool_name="CronList", tool_response=dict(jobs=jobs))))
        self.assertEqual(self.cron.load(SID)["status"], "handoff")
        runs.atomic(inbox.heartbeat(), stopped["timer_at"])
        self.assertIn("CronCreate", self.cron.reminder(SID, fired))
        self.assertEqual(self.cron.load(SID)["proposal"]["retry_count"], 0)
        # 主控明確解除是另一條合法入口；一般 hook 不會帶 --resume。
        self.cron.save(SID, stopped)
        inbox.heartbeat().unlink()
        with mock.patch.object(sys, "argv", ["inbox.py", "claude-plan", "--session", SID, "--resume"]), contextlib.redirect_stdout(io.StringIO()) as resumed:
            inbox.main()
        self.assertIn("CronCreate", resumed.getvalue())
        self.assertEqual(self.cron.load(SID)["status"], "offered")
        self.assertIn("resumed_at", self.cron.load(SID))


if __name__ == "__main__":
    unittest.main()
