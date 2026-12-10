"""叫醒設定的離線檢查；Herdr／ps 只用假輸出，不建立原生 cron。"""
import contextlib
import datetime as dt
import errno
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
wake = importlib.import_module("claude-wake")
guard = importlib.import_module("herdr-watch-guard")
runs = wake.runs
SID = "wake-settings-session"


class WakeSettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Path(tmp.name).chmod(0o2775)
        env = {k: v for k, v in os.environ.items() if not k.startswith("FALLBACK_")}
        env["BACKGROUND_TASK_ROOT"] = str(Path(tmp.name) / ".background-task")
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        runs.atomic(runs.root() / "sessions" / SID / "scope.conf", "FALLBACK_LEAD_HARNESS=claude-code\n")
        runs.atomic(runs.root().parent / ".beads/issues.jsonl", "")
        runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code",
                    harness_pid=os.getpid(), harness_pid_start=runs.pid_start(os.getpid()))
        self.now = dt.datetime(2026, 10, 23, 10, 5, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        patch = mock.patch.object(wake.background, "run_out", return_value=f"99999999 zsh -c watch # watch-uid={SID}:{'b' * 32}\n")
        patch.start(); self.addCleanup(patch.stop)

    def config(self, text):
        runs.atomic(runs.root() / "fallback.conf", text)

    def create(self, plan, job="feedcafe"):
        with mock.patch.object(runs, "now", return_value=self.now.isoformat()):
            return wake.post_tool(dict(session_id=SID, tool_name="CronCreate", tool_input=plan["params"],
                                       tool_response=dict(id=job, recurring=plan["params"]["recurring"])))

    def insurance(self):
        wake.insurance_reminder(SID, self.now)
        plan = wake.load(SID)["insurance_proposal"]
        self.create(plan)
        return plan

    def background(self, notify="", end=""):
        runs.atomic(wake.session_dir(SID) / "watch.md",
                    f"---\nkind: process\nstatus: active\nwatch_uid: {'b' * 32}\n{notify}{end}---\n")

    def pane(self):
        runs.atomic(wake.session_dir(SID) / "panes.tsv", "w4:p6G\tscreen.txt\tacme-arch-vnzn.2\n")

    def test_defaults_and_55_minutes_with_environment_override(self):
        plan = wake.next_wake(SID, self.now, force_running=True)
        self.assertEqual(runs.stamp(plan["nominal"]) - self.now, dt.timedelta(minutes=30))
        self.assertEqual(wake.insurance_proposal(SID, self.now)["params"]["cron"], "16 */4 * * *")
        self.config("FALLBACK_WAKE_RUNNING_MIN=55\n")
        plan = wake.next_wake(SID, self.now, force_running=True)
        self.assertEqual(plan["nominal"], "2026-10-23T11:00:00+08:00")
        self.assertEqual(plan["at"], "2026-10-23T10:59:00+08:00", "整點仍提前一分鐘避讓")
        with mock.patch.dict(os.environ, FALLBACK_WAKE_RUNNING_MIN="40"):
            plan = wake.next_wake(SID, self.now, force_running=True)
        self.assertEqual(runs.stamp(plan["nominal"]) - self.now, dt.timedelta(minutes=40))

    def test_numeric_bounds_and_invalid_values_warn_and_fall_back(self):
        for key, default, high in (("FALLBACK_WAKE_RUNNING_MIN", 30, 1440),
                                   ("FALLBACK_INSURANCE_HOURS", 4, 24)):
            for value in ("text", "", "0", "-1", "1.5", str(high + 1), "9" * 5000):
                with self.subTest(key=key, value=value[:20]):
                    self.config(f"{key}={value}\n")
                    with contextlib.redirect_stderr(io.StringIO()) as warning:
                        if key == "FALLBACK_WAKE_RUNNING_MIN":
                            plan = wake.next_wake(SID, self.now, force_running=True)
                            self.assertEqual(runs.stamp(plan["nominal"]) - self.now, dt.timedelta(minutes=default))
                        else:
                            self.assertEqual(wake.insurance_proposal(SID, self.now)["params"]["cron"], f"16 */{default} * * *")
                    self.assertEqual(len(warning.getvalue().splitlines()), 1)
                    self.assertIn("⚠", warning.getvalue())
            for value in (1, high):
                self.config(f"{key}={value}\n")
                with contextlib.redirect_stderr(io.StringIO()) as warning:
                    if key == "FALLBACK_WAKE_RUNNING_MIN":
                        self.assertEqual(runs.stamp(wake.next_wake(SID, self.now, True)["nominal"]) - self.now,
                                         dt.timedelta(minutes=value))
                    else:
                        self.assertEqual(wake.insurance_proposal(SID, self.now)["params"]["cron"], f"16 */{value} * * *")
                self.assertEqual(warning.getvalue(), "")

    def test_insurance_hours_divisors_and_next_time(self):
        for hours in (1, 2, 3, 4, 6, 8, 12, 24):
            self.config(f"FALLBACK_INSURANCE_HOURS={hours}\n")
            plan = wake.insurance_proposal(SID, self.now)
            target = runs.stamp(plan["at"]).astimezone(self.now.tzinfo)
            self.assertEqual(plan["params"]["cron"], f"16 */{hours} * * *")
            self.assertGreater(target, self.now)
            self.assertEqual(target.hour % hours, 0)
            self.assertEqual(target.minute, 16)
        self.config("FALLBACK_INSURANCE_HOURS=5\n")
        with contextlib.redirect_stderr(io.StringIO()) as warning:
            self.assertEqual(wake.insurance_proposal(SID, self.now)["params"]["cron"], "16 */4 * * *")
        self.assertEqual(len(warning.getvalue().splitlines()), 1)
        self.assertIn("⚠", warning.getvalue())

    def test_insurance_off_without_job_and_invalid_switch(self):
        with mock.patch.object(wake.inbox, 'conf', return_value={'FALLBACK_INSURANCE': 'off'}):
            plan = wake.parameters(SID, {'at': self.now.isoformat()})
            self.assertNotIn('保險回合只補漏排', plan['params']['prompt'])
        self.config("FALLBACK_INSURANCE=off\n")
        self.assertIsNone(wake.insurance_proposal(SID, self.now))
        self.assertEqual(wake.insurance_reminder(SID, self.now), "")
        self.config("FALLBACK_INSURANCE=typo\n")
        with contextlib.redirect_stderr(io.StringIO()) as warning:
            self.assertEqual(wake.insurance_proposal(SID, self.now)["params"]["cron"], "16 */4 * * *")
        self.assertEqual(len(warning.getvalue().splitlines()), 1)
        self.assertIn("⚠", warning.getvalue())

    def test_off_deletes_existing_insurance_and_tick_has_no_effect(self):
        plan = self.insurance()
        self.config("FALLBACK_INSURANCE=off\n")
        before = wake.load(SID)
        with mock.patch.object(wake.inbox, "pending_locked", side_effect=AssertionError("不得讀 inbox")), \
                mock.patch.object(wake, "once_reminder", side_effect=AssertionError("不得補排")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            wake.tick(SID, plan["token"], self.now)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(wake.load(SID), before, "off 的保險回合不能更新 last_fire")
        text = wake.insurance_reminder(SID, self.now)
        self.assertIn('CronDelete {"id": "feedcafe"}', text)
        self.assertNotIn("CronCreate", text)
        self.assertIsNone(wake.load(SID).get("insurance_proposal"))
        wake.post_tool(dict(session_id=SID, tool_name="CronDelete", tool_input=dict(id="feedcafe"), tool_response=dict(id="feedcafe")))
        self.assertEqual(wake.insurance_reminder(SID, self.now), "")

    def test_changed_insurance_replaces_old_only_after_delete(self):
        old = self.insurance()
        self.config("FALLBACK_INSURANCE_HOURS=6\n")
        text = wake.insurance_reminder(SID, self.now)
        self.assertLess(text.index("CronDelete"), text.index("CronCreate"))
        self.assertIn('"cron": "16 */6 * * *"', text)
        plan = wake.load(SID)["insurance_proposal"]
        self.assertNotEqual(plan["token"], old["token"])
        self.assertEqual(plan["params"]["cron"], "16 */6 * * *")
        later = wake.insurance_proposal(SID, self.now + dt.timedelta(hours=1))
        self.assertEqual(plan["token"], later["token"], "相同設定的 token 不能跟規劃時間改變")
        self.assertIn('CronDelete {"id": "deadbeef"}', self.create(plan, "deadbeef"))
        self.assertEqual(wake.load(SID)["insurance"]["job_id"], "feedcafe")
        wake.post_tool(dict(session_id=SID, tool_name="CronDelete", tool_input=dict(id="feedcafe"), tool_response=dict(id="feedcafe")))
        self.assertEqual(self.create(plan, "deadbeef"), "")
        self.assertEqual(wake.load(SID)["insurance"]["job_id"], "deadbeef")
        self.assertEqual(wake.insurance_reminder(SID, self.now), "")

    def test_off_removes_insurance_even_while_repair_is_paused(self):
        self.insurance()
        data = wake.load(SID)
        data.update(status="handoff", timer_at=self.now.isoformat())
        wake.save(SID, data)
        self.config("FALLBACK_INSURANCE=off\n")
        self.assertIn('CronDelete {"id": "feedcafe"}', wake.insurance_reminder(SID, self.now))

    def test_notify_self_excluded_but_unmarked_process_still_running(self):
        self.background()
        self.assertEqual(wake.next_wake(SID, self.now)["reason"], "running")
        self.background("notify: self\n")
        self.assertIsNone(wake.next_wake(SID, self.now))
        runs.append(SID, "run_start", kind="subagent", run_id="child", marker="none")
        self.assertEqual(wake.next_wake(SID, self.now)["reason"], "running")

    def test_self_notifier_does_not_hide_dnd_request(self):
        self.background("notify: self\n")
        request = dict(content=dict(expires_at=(self.now + dt.timedelta(hours=2)).isoformat()))
        with mock.patch.object(importlib.import_module("dnd"), "pending_requests", return_value=[request]):
            self.assertEqual(wake.next_wake(SID, self.now)["reason"], "running")

    def test_slow_unrelated_watchers_keep_hook_within_two_seconds(self):
        self.pane()
        self.config("FALLBACK_INSURANCE=off\n")
        fake_bin = runs.root().parent / "bin"
        fake_bin.mkdir()
        herdr = fake_bin / "herdr"
        herdr.write_text(f"#!{sys.executable}\n" + '''import json, sys, time
assert sys.argv[1:3] == ["agent", "get"]
time.sleep(0.8)
print(json.dumps({"result": {"agent": {"pane_id": sys.argv[3]}}}))
''')
        herdr.chmod(0o775)
        child = '''import importlib, io, json, sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
wake = importlib.import_module("claude-wake")
sys.stdin = io.StringIO(json.dumps({"session_id": "wake-settings-session",
    "hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {}, "tool_response": {}}))
sys.argv = ["inbox.py", "claude-hook"]
with mock.patch.object(wake.watch_guard, "watched_targets",
                       return_value={"unrelated-1", "unrelated-2", "unrelated-3"}):
    wake.inbox.main()
'''
        result = subprocess.run([sys.executable, "-c", child, str(Path(wake.__file__).parent)],
                                env=dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ["PATH"]),
                                capture_output=True, text=True, timeout=2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CronCreate", result.stdout)
        self.assertEqual(wake.load(SID)["proposal"]["reason"], "running")

    def test_direct_panes_all_watched_need_no_herdr_queries(self):
        self.pane()
        runs.atomic(wake.session_dir(SID) / "panes.tsv",
                    "w4:p6G\tscreen.txt\tacme-arch-vnzn.2\nw4:p6J\tscreen.txt\tacme-arch-vnzn.2\n")
        with mock.patch.object(guard, "watched_targets", return_value={"unrelated", "w4:p6G", "w4:p6J"}), \
                mock.patch.object(guard, "output") as query:
            self.assertFalse(wake.has_running(SID))
        query.assert_not_called()

    def test_all_panes_resolved_stop_before_other_aliases(self):
        self.pane()
        with mock.patch.object(guard, "watched_targets", return_value={"alias-1", "alias-2", "alias-3"}), \
                mock.patch.object(guard, "output", return_value=json.dumps(
                    dict(result=dict(agent=dict(pane_id="w4:p6G"))))) as query:
            self.assertFalse(wake.has_running(SID))
        self.assertEqual(query.call_count, 1)

    def test_ps_and_herdr_share_remaining_monotonic_budget(self):
        self.pane()
        clock = [10]
        def ps(timeout, table=None):
            clock[0] += 0.6
            return {"alias"}
        with mock.patch.object(wake.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(guard, "watched_targets", side_effect=ps) as targets, \
                mock.patch.object(guard, "output", return_value=json.dumps(
                    dict(result=dict(agent=dict(pane_id="w4:p6G"))))) as query:
            self.assertFalse(wake.has_running(SID))
        self.assertAlmostEqual(targets.call_args.kwargs["timeout"], 0.8)
        self.assertAlmostEqual(query.call_args.kwargs["timeout"], 0.2)
        with mock.patch.object(wake.time, "monotonic", side_effect=[10, 10.1, 10.9]), \
                mock.patch.object(guard, "watched_targets", return_value={"alias"}), \
                mock.patch.object(guard, "output") as query:
            self.assertTrue(wake.has_running(SID))
        query.assert_not_called()

    def test_panes_use_existing_guard_and_conservative_errors(self):
        self.pane()
        def fake_output(command, timeout=2):
            if command[0] == "ps":
                return "bash /repo/herdr-watch-agent.sh " + target + " --max-min 60\n"
            self.assertEqual(command[:3], ["herdr", "agent", "get"])
            return json.dumps(dict(result=dict(agent=dict(pane_id="w4:p6G" if command[3] == "alias" else command[3]))))
        for target in ("w4:p6G", "alias", "w4:p6G0", "w4:p6J"):
            with self.subTest(target=target), mock.patch.object(guard, "output", side_effect=fake_output), \
                    mock.patch.object(wake.background, "run_out", side_effect=lambda *args, **kw: "99999996 " + fake_output(["ps"])):
                plan = wake.next_wake(SID, self.now)
                if target in ("w4:p6G", "alias"):
                    self.assertIsNone(plan)
                else:
                    self.assertEqual(plan["reason"], "running")
        with mock.patch.object(guard, "output", return_value=""):
            self.assertEqual(wake.next_wake(SID, self.now)["reason"], "running")
        for table, failure in ((None, OSError("ps unreadable")), ("99999996 bash /repo/herdr-watch-agent.sh alias\n", ValueError("bad Herdr JSON"))):
            with mock.patch.object(wake.background, "run_out", return_value=table), mock.patch.object(guard, "output", side_effect=failure):
                self.assertEqual(wake.next_wake(SID, self.now)["reason"], "running")
        def herdr_error(command, timeout=2):
            if command[0] == "ps":
                return "bash /repo/herdr-watch-agent.sh alias --max-min 60\n"
            raise OSError("Herdr unreadable")
        with mock.patch.object(wake.background, "run_out", return_value="99999996 " + herdr_error(["ps"])), \
                mock.patch.object(guard, "output", side_effect=herdr_error):
            self.assertEqual(wake.next_wake(SID, self.now)["reason"], "running")

    def audit(self):
        return json.loads((wake.session_dir(SID) / "claude-wake-audit.json").read_text())

    def armed_digest(self):
        runs.atomic(runs.root() / "global/herdr-daily-digest.md",
                    "---\nkind: timer\nstatus: active\n---\n")
        wake.once_reminder(SID, self.now)
        self.create(wake.load(SID)["proposal"])
        self.pane()

    def test_xc0b_running_offer_withdrawn_after_successful_slow_watch_check(self):
        self.armed_digest()
        with mock.patch.object(guard, "watched_targets", return_value=set()):
            self.assertIn('CronDelete {"id": "feedcafe"}', wake.once_reminder(SID, self.now))
        offered = wake.load(SID)["proposal"]
        # ps 已成功讀到全部直接 pane id；解析／排程延遲跨過預算仍是確定有監看。
        clock = [10]
        def slow_ps(timeout, table=None):
            clock[0] += 0.9
            return {"w4:p6G"}
        later = self.now + dt.timedelta(minutes=1)
        with mock.patch.object(wake.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(guard, "watched_targets", side_effect=slow_ps):
            self.assertEqual(wake.once_reminder(SID, later), "")
        data = wake.load(SID)
        self.assertEqual(data["job_id"], "feedcafe")
        self.assertEqual(data["reason"], "daily-digest")
        self.assertEqual(data["proposal_withdrawn_at"], later.isoformat())
        self.assertFalse(self.audit()["running"])
        self.assertEqual(self.audit()["running_reason"], [dict(reason="panes-watched", run_ids=["w4:p6G"])])
        # 保留舊提議只為辨識遲到回應，不能再登記為新叫醒。
        self.assertIn('CronDelete {"id": "deadbeef"}', self.create(offered, "deadbeef"))
        wake.post_tool(dict(session_id=SID, tool_name="CronDelete", tool_input=dict(id="feedcafe"),
                            tool_response=dict(id="feedcafe")))
        self.assertIn('CronDelete {"id": "deadbeef"}', self.create(offered, "deadbeef"))
        self.assertIsNone(wake.load(SID)["job_id"])
        self.assertIn('CronDelete {"id": "deadbeef"}', wake.post_tool(dict(session_id=SID,
            tool_name="CronList", tool_response=dict(jobs=[dict(id="deadbeef", **offered["params"])]))))
        self.assertIsNone(wake.load(SID)["job_id"])

    def test_xc0b_real_unwatched_pane_keeps_offer_and_rearms_after_withdrawal(self):
        self.armed_digest()
        for targets, expected in ((set(), True), ({"w4:p6G"}, False), (set(), True)):
            with mock.patch.object(guard, "watched_targets", return_value=targets):
                message = wake.once_reminder(SID, self.now)
            self.assertEqual("CronCreate" in message, expected)
            self.assertEqual(self.audit()["running"], expected)
        self.assertNotIn("proposal_withdrawn_at", wake.load(SID))
        self.assertEqual(self.audit()["running_reason"], [dict(reason="unwatched-pane", run_id="w4:p6G")])

    def test_xc0b_timeout_is_conservative_and_clears_on_next_success(self):
        self.armed_digest()
        for stage in ("ps", "herdr"):
            with self.subTest(stage=stage):
                def ps(timeout, table=None):
                    if stage == "ps":
                        raise subprocess.TimeoutExpired(["ps"], timeout, output="SECRET")
                    return {"alias"}
                with mock.patch.object(guard, "watched_targets", side_effect=ps), \
                        mock.patch.object(guard, "output", side_effect=subprocess.TimeoutExpired(["herdr"], 0.1)):
                    self.assertIn("CronCreate", wake.once_reminder(SID, self.now))
                reason = self.audit()["running_reason"][0]
                self.assertEqual(reason["reason"], "watch-error")
                self.assertEqual(reason["stage"], stage)
                self.assertTrue(reason["timed_out"])
                self.assertEqual(reason["run_ids"], ["w4:p6G"])
                self.assertNotIn("SECRET", json.dumps(self.audit()))
                with mock.patch.object(guard, "watched_targets", return_value={"w4:p6G"}):
                    self.assertEqual(wake.once_reminder(SID, self.now), "")
                self.assertFalse(self.audit()["running"])

    def test_xc0b_successful_alias_resolution_survives_budget_boundary(self):
        self.pane()
        clock = [10]
        def resolved(command, timeout):
            clock[0] += 0.9
            return json.dumps(dict(result=dict(agent=dict(pane_id="w4:p6G"))))
        with mock.patch.object(wake.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(guard, "watched_targets", return_value={"alias"}), \
                mock.patch.object(guard, "output", side_effect=resolved):
            self.assertIsNone(wake.next_wake(SID, self.now))
        self.assertFalse(self.audit()["running"])

    def test_xc0b_exhausted_budget_and_read_errors_still_offer(self):
        self.armed_digest()
        for times, targets, stage in (([10, 10.9], set(), "ps"), ([10, 10.1, 10.9], {"alias"}, "herdr")):
            with self.subTest(stage=stage), \
                    mock.patch.object(wake.time, "monotonic", side_effect=times), \
                    mock.patch.object(guard, "watched_targets", return_value=targets), \
                    mock.patch.object(guard, "output") as query:
                self.assertIn("CronCreate", wake.once_reminder(SID, self.now))
                reason = self.audit()["running_reason"][0]
                self.assertEqual(reason["reason"], "watch-budget")
                self.assertEqual(reason["stage"], stage)
                self.assertTrue(reason["timed_out"])
                query.assert_not_called()
        with mock.patch.object(guard, "watched_targets", side_effect=OSError("SECRET")):
            self.assertIn("CronCreate", wake.once_reminder(SID, self.now))
        reason = self.audit()["running_reason"][0]
        self.assertEqual(reason["error"], "OSError")
        self.assertFalse(reason["timed_out"])
        self.assertNotIn("SECRET", json.dumps(self.audit()))

    def test_xc0b_audit_covers_forced_process_dnd_and_subagent(self):
        self.assertIsNone(wake.next_wake(SID, self.now))
        self.assertFalse(self.audit()["running"])
        wake.next_wake(SID, self.now, force_running=True)
        self.assertEqual(self.audit()["running_reason"], [dict(reason="forced")])
        self.background()
        wake.next_wake(SID, self.now)
        self.assertIn(dict(reason="process", item_id="watch", scope=SID, status="running"), self.audit()["running_reason"])
        self.background("notify: self\n")
        request = dict(content=dict(req_id="request-id", expires_at=(self.now + dt.timedelta(hours=2)).isoformat()))
        with mock.patch.object(importlib.import_module("dnd"), "pending_requests", return_value=[request]):
            wake.next_wake(SID, self.now)
        self.assertIn(dict(reason="dnd-pending", request_ids=["request-id"]), self.audit()["running_reason"])
        runs.append(SID, "run_start", kind="subagent", run_id="child", marker="none")
        wake.next_wake(SID, self.now)
        self.assertEqual(self.audit()["running_reason"], [dict(reason="run", run_id="child")])

    def hook(self):
        payload = dict(session_id=SID, hook_event_name="PostToolUse", tool_name="Bash",
                       tool_input={}, tool_response={})
        reminder = wake.reminder
        with mock.patch.object(sys, "argv", ["inbox.py", "claude-hook"]), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                mock.patch.object(wake, "reminder", side_effect=lambda sid, **kw: reminder(sid, self.now, **kw)), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            wake.inbox.main()
        return json.loads(output.getvalue())["hookSpecificOutput"]["additionalContext"]

    def test_xc0b_r1_audit_directory_does_not_block_hook_or_fallback(self):
        self.config("FALLBACK_INSURANCE=off\n")
        (wake.session_dir(SID) / "claude-wake-audit.json").mkdir()
        for bad_source in (False, True):
            with self.subTest(bad_source=bad_source):
                self.background("notify: self\n" if bad_source else "")
                if bad_source:
                    # 正常規劃的 Beads 錯誤仍要能改走強制 30 分鐘備援。
                    runs.atomic(runs.root().parent / ".beads/issues.jsonl", "invalid\n")
                with contextlib.redirect_stderr(io.StringIO()):
                    message = self.hook()
                self.assertIn("CronCreate", message)
                self.assertNotIn("30 分鐘叫醒也失敗", message)
                plan = wake.load(SID)["proposal"]
                self.assertEqual(plan["reason"], "running")
                self.assertEqual(runs.stamp(plan["nominal"]) - self.now, dt.timedelta(minutes=30))
                (wake.session_dir(SID) / "claude-wake.json").unlink()

    def test_xc0b_r1_audit_permission_and_full_disk_keep_decisions(self):
        atomic = runs.atomic
        for error in (PermissionError("SECRET"), OSError(errno.ENOSPC, "SECRET")):
            def write(path, content):
                if path.name == "claude-wake-audit.json":
                    raise error
                return atomic(path, content)
            for forced in (False, True):
                with self.subTest(error=type(error).__name__, forced=forced), \
                        mock.patch.object(runs, "atomic", side_effect=write), \
                        contextlib.redirect_stderr(io.StringIO()) as warning:
                    plan = wake.next_wake(SID, self.now, force_running=forced)
                self.assertEqual(plan is not None, forced)
                self.assertEqual(len(warning.getvalue().splitlines()), 1)
                self.assertIn(type(error).__name__, warning.getvalue())
                self.assertNotIn("SECRET", warning.getvalue())

    def test_xc0b_r2_withdrawn_offer_does_not_reject_new_timer_retry(self):
        self.armed_digest()
        original = wake.load(SID).copy()
        with mock.patch.object(guard, "watched_targets", return_value=set()):
            wake.once_reminder(SID, self.now)
        withdrawn = wake.load(SID)["proposal"]
        with mock.patch.object(guard, "watched_targets", return_value={"w4:p6G"}):
            self.assertEqual(wake.once_reminder(SID, self.now), "")
        snapshot = wake.load(SID)
        self.assertIn("proposal_withdrawn_at", snapshot)
        for tool in ("CronCreate", "CronList"):
            with self.subTest(tool=tool):
                wake.save(SID, snapshot)
                fired = dt.datetime.fromisoformat(original["at"])
                with mock.patch.object(wake, "timer_finished", return_value=False), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    wake.tick(SID, original["token"], fired)
                retry = wake.load(SID)["proposal"]
                self.assertIn("CronCreate", output.getvalue())
                self.assertEqual(retry["retry_count"], 1)
                self.assertEqual(runs.stamp(retry["at"]), fired + dt.timedelta(minutes=5))
                # 舊提議已被新的補排取代，遲到成功回應仍不能登記為叫醒。
                self.create(withdrawn, "badc0ffe")
                self.assertIsNone(wake.load(SID)["job_id"])
                self.assertEqual(wake.load(SID)["proposal"], retry)
                if tool == "CronCreate":
                    message = self.create(retry, "deadbeef")
                else:
                    message = wake.post_tool(dict(session_id=SID, tool_name=tool,
                        tool_response=dict(jobs=[dict(id="deadbeef", **retry["params"])])))
                self.assertNotIn("CronDelete", message)
                self.assertEqual(wake.load(SID)["job_id"], "deadbeef")
                self.assertEqual(wake.load(SID)["status"], "armed")


if __name__ == "__main__":
    unittest.main()
