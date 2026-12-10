"""監看登記、兜底與叫醒的隔離檢查；寬度回歸使用自建程序，其餘 ps 注入。"""
import argparse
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
background = importlib.import_module("background-task")
wake = importlib.import_module("claude-wake")
inbox, runs = wake.inbox, wake.runs
SID = "process-watch-session"
UID = "a" * 32


class ProcessWatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / ".background-task"
        env = {k: v for k, v in os.environ.items() if not k.startswith("FALLBACK_")}
        env["BACKGROUND_TASK_ROOT"] = str(self.root)
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch.object(background, "ROOT", self.root)
        patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch.object(background, "own_ancestors", return_value={"1"})
        patch.start(); self.addCleanup(patch.stop)
        runs.atomic(self.root / "sessions" / SID / "scope.conf", "FALLBACK_LEAD_HARNESS=claude-code\nFALLBACK_INSURANCE=off\n")
        runs.atomic(self.root.parent / ".beads/issues.jsonl", "")
        runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code",
                    harness_pid=os.getpid(), harness_pid_start=runs.pid_start(os.getpid()))
        self.at = dt.datetime.now().astimezone().replace(second=0, microsecond=0)

    def item(self, scope=SID, **fields):
        folder = self.root / "global" if scope == "global" else self.root / "sessions" / scope
        meta = dict(kind="process", status="active", watch_uid=UID, command="bash watch.sh", cwd="/work/watch", notify="self")
        meta.update(fields)
        path = folder / "watch.md"
        runs.atomic(path, "---\n" + "".join(f"{k}: {v}\n" for k, v in meta.items()) + "---\n監看用途\n")
        return path

    def table(self, scope=SID, uid=UID):
        return f"42 /bin/zsh -c -l bash watch.sh # watch-uid={scope}:{uid}\n"

    def test_uid_scoped_exact_match_and_ancestors(self):
        self.item()
        for table, expected in [(self.table(), "running"), (self.table("other-session"), "missing"),
                                (self.table(uid=UID + "b"), "missing"),
                                (self.table().replace("42 ", "1 "), "missing")]:
            with self.subTest(table=table), mock.patch.object(background, "run_out", return_value=table):
                self.assertEqual(background.check_processes(SID, self.at)[0]["status"], expected)

    def test_columns_60_keeps_long_uid_and_pane(self):
        uid = os.urandom(16).hex()
        self.item(watch_uid=uid)
        pane = f"rbzg-width:p{os.getpid()}"
        script = self.root.parent / ("long-" + "x" * 120) / "herdr-watch-agent.sh"
        script.parent.mkdir()
        script.write_text("read -r _\n")
        herdr = self.root.parent / "herdr"
        agents = dict(result=dict(agents=[dict(pane_id=pane, name="width-watch", agent="codex", agent_status="working")]))
        herdr.write_text(f"#!{sys.executable}\nimport sys\nif sys.argv[1:3] == ['agent', 'list']: print({json.dumps(agents)!r})\n")
        herdr.chmod(0o755)
        with subprocess.Popen(["bash", str(script), pane, "#", f"watch-uid={SID}:{uid}"], stdin=subprocess.PIPE) as process:
            try:
                with mock.patch.dict(os.environ, COLUMNS="60"):
                    with self.subTest(entry="background-task"):
                        monitor = dict(deadline=time.monotonic() + 0.8)
                        row = background.check_processes(SID, self.at, monitor=monitor)[0]
                        self.assertEqual(row["pids"], [str(process.pid)], "COLUMNS=60 仍須辨識命令列尾端 UID")
                        table = "\n".join(parts[1] for line in monitor["table"].splitlines() if len(parts := line.strip().split(None, 1)) == 2)
                        self.assertIn(pane, wake.watch_guard.watched_targets(table=table))
                    with self.subTest(entry="watch-guard"):
                        self.assertIn(pane, wake.watch_guard.watched_targets())
                    with self.subTest(entry="agents-status"):
                        env = dict(os.environ, HERDR_BIN=str(herdr), HERDR_WORKSPACE_ID="", HERDR_PANE_ID="",
                                   HERDR_ACTIVE_FILE=str(self.root / "none.tsv"), FALLBACK_FRESH_EXPORT="0",
                                   FALLBACK_BEADS_JSONL=str(self.root.parent / ".beads/issues.jsonl"))
                        result = subprocess.run(["bash", str(Path(background.__file__).with_name("herdr-agents-status.sh")),
                                                 "--session", SID], env=env, capture_output=True, text=True, timeout=10)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        line = next(line for line in result.stdout.splitlines() if pane in line)
                        self.assertIn("監看=yes", line, "COLUMNS=60 仍須辨識長路徑後的 pane")
            finally:
                process.terminate()

    def test_list_uses_uid_and_reports_query_failure(self):
        self.item()
        for table, expected in [(self.table(), "在跑（pid 42）"), ("", "沒在跑"), (None, "無法確認")]:
            with self.subTest(table=table), mock.patch.object(background, "run_out", return_value=table), \
                    mock.patch.object(wake, "reminder", return_value=""), contextlib.redirect_stdout(io.StringIO()) as output:
                background.main(["list", "--session", SID])
            self.assertIn(expected, output.getvalue())

    def test_ps_command_failure_and_timeout(self):
        for result in (argparse.Namespace(returncode=1, stdout=""), OSError("no ps"), subprocess.TimeoutExpired("ps", 2)):
            with self.subTest(result=result), mock.patch.object(background.subprocess, "run") as command:
                if isinstance(result, Exception):
                    command.side_effect = result
                else:
                    command.return_value = result
                self.assertIsNone(background.run_out("ps", "-A", "-o", "pid=,args="))

    def test_fallback_warning_global_done_and_no_registry_mutation(self):
        current = self.item()
        global_item = self.item("global")
        before = {p: p.read_bytes() for p in (current, global_item)}
        with mock.patch.object(background, "run_out", return_value=self.table()):
            text = background.process_warnings(SID, self.at)
        self.assertEqual(text.count("⚠ 監控沒在跑"), 1, text)
        self.assertIn("global/watch", text)
        self.assertIn("bash watch.sh", text)
        self.assertIn("/work/watch", text)
        for p, value in before.items():
            self.assertEqual(p.read_bytes(), value)
        self.item(status="done"); self.item("global", status="done")
        with mock.patch.object(background, "run_out", side_effect=AssertionError("done 不查 ps")):
            self.assertEqual(background.process_warnings(SID, self.at), "")

    def test_ps_failure_unknown_and_wake_including_self_and_global(self):
        for scope in (SID, "global"):
            with self.subTest(scope=scope):
                self.item(scope)
                for table, expected in [(None, "無法確認"), ("", "監控沒在跑")]:
                    with mock.patch.object(background, "run_out", return_value=table):
                        self.assertIn(expected, background.process_warnings(SID, self.at))
                        plan = wake.next_wake(SID, self.at)
                    self.assertEqual(plan["reason"], "running")
                    self.assertLessEqual(runs.stamp(plan["at"]) - self.at, dt.timedelta(minutes=30))
                (self.root / ("global" if scope == "global" else "sessions/" + SID) / "watch.md").unlink()

    def test_live_self_excluded_but_other_notifications_keep_wake(self):
        self.item()
        with mock.patch.object(background, "run_out", return_value=self.table()):
            self.assertIsNone(wake.next_wake(SID, self.at))
            self.item(notify="")
            self.assertEqual(wake.next_wake(SID, self.at)["reason"], "running")

    def test_legacy_running_check_and_expired(self):
        self.item(watch_uid="", running_check="legacy-watch")
        with mock.patch.object(background, "run_out", return_value="52 legacy-watch\n") as query:
            self.assertEqual(background.process_warnings(SID, self.at), "")
            self.assertEqual(query.call_count, 1)
            self.assertEqual(query.call_args.args, ("ps", "-A", "-ww", "-o", "pid=,args="))
        past = (self.at - dt.timedelta(minutes=1)).strftime(background.TIME_FMT)
        self.item(end=past)
        with mock.patch.object(background, "run_out", side_effect=AssertionError("過期不查 ps")):
            self.assertEqual(background.process_warnings(SID, self.at), "")

    def test_register_and_supplement_uid_idempotently(self):
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["process-add", "new-watch", "--command", "bash watch.sh", "--cwd", "/work", "--session", SID])
        path = self.root / "sessions" / SID / "new-watch.md"
        meta, _ = background.read_item(path)
        self.assertRegex(meta["watch_uid"], r"^[0-9a-f]{32}$")
        self.assertIn(f"watch-uid={SID}:{meta['watch_uid']}", meta["command"])
        before = path.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["process-uid", "new-watch", "--session", SID])
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaises(SystemExit):
            background.main(["process-add", "new-watch", "--command", "other", "--cwd", "/work", "--session", SID])
        self.assertEqual(path.read_bytes(), before)
        self.item(watch_uid="")
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["process-uid", "watch", "--session", SID])
        meta, _ = background.read_item(self.root / "sessions" / SID / "watch.md")
        self.assertTrue(meta["watch_uid"])
        self.assertIn(f"watch-uid={SID}:", meta["command"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o664)
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["process-add", "new-watch", "--command", "bash watch.sh", "--cwd", "/work", "--global"])
        global_meta, _ = background.read_item(self.root / "global/new-watch.md")
        self.assertNotEqual(global_meta["watch_uid"], meta["watch_uid"])
        self.assertIn("watch-uid=global:", global_meta["command"])
        with self.assertRaises(SystemExit):
            background.main(["process-add", "../bad", "--command", "sleep 1", "--cwd", "/work", "--session", SID])

    def test_r3_adopt_rotates_uid_and_relaunch_is_recognized(self):
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["process-add", "adopted", "--command", "bash watch.sh", "--cwd", "/work", "--session", SID])
        original = self.root / "sessions" / SID / "adopted.md"
        old_meta, _ = background.read_item(original)
        next_sid = "process-watch-adopted"
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["adopt", "--from", SID, "--session", next_sid])
        target = self.root / "sessions" / next_sid / "adopted.md"
        meta, _ = background.read_item(target)
        self.assertNotEqual(meta["watch_uid"], old_meta["watch_uid"])
        self.assertIn(f"watch-uid={next_sid}:{meta['watch_uid']}", meta["command"])
        self.assertNotIn(f"watch-uid={SID}:", meta["command"])
        table = "42 /bin/zsh -c -l " + meta["command"] + "\n"
        with mock.patch.object(background, "run_out", return_value=table):
            self.assertEqual(background.check_processes(next_sid, self.at)[0]["status"], "running")
        before = target.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            background.main(["process-uid", "adopted", "--session", next_sid])
        self.assertEqual(target.read_bytes(), before)

    def test_r2_one_ps_for_legacy_uid_recovery_and_real_hook_timeout(self):
        self.item()
        for name, pattern in (("legacy1", "legacy-watch"), ("legacy2", r"legacy-(side|watch)$")):
            runs.atomic(self.root / "sessions" / SID / (name + ".md"),
                        f"---\nkind: process\nstatus: active\nnotify: self\nrunning_check: {pattern}\n---\n")
        fake_bin = self.root.parent / "bin"
        fake_bin.mkdir()
        calls = self.root.parent / "ps.calls"
        body = "900000042 legacy-watch\n900000043 legacy-side\n" + self.table().replace("42 ", "900000044 ")
        ps = fake_bin / "ps"
        ps.write_text(f"#!{sys.executable}\nimport os,time\nfrom pathlib import Path\n"
                      f"with Path({str(calls)!r}).open('a') as f: f.write('ps\\n')\n"
                      f"time.sleep(float(os.environ.get('FAKE_PS_DELAY','0')))\nprint({body!r})\n")
        ps.chmod(0o755)
        pgrep = fake_bin / "pgrep"
        pgrep.write_text(f"#!{sys.executable}\nfrom pathlib import Path\n"
                         f"with Path({str(calls)!r}).open('a') as f: f.write('pgrep\\n')\nraise SystemExit(2)\n")
        pgrep.chmod(0o755)
        env = dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ["PATH"])
        script = Path(background.__file__).with_name("inbox.py")
        child = "import importlib,datetime as dt,sys;sys.path.insert(0,sys.argv[1]);w=importlib.import_module('claude-wake');w.proposal(sys.argv[2],dt.datetime.now().astimezone(),recover=True)"
        p = subprocess.run([sys.executable, "-c", child, str(script.parent), SID], env=env, capture_output=True, text=True, timeout=2)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(calls.read_text().splitlines(), ["ps"], "recover 共用快照，舊登記不呼叫 pgrep")
        for entry in ("claude-hook", "context"):
            payload = json.dumps(dict(session_id=SID, hook_event_name="PostToolUse" if entry == "claude-hook" else "UserPromptSubmit", tool_name="Bash", tool_response={}))
            command = [sys.executable, str(script), "claude-hook"] if entry == "claude-hook" else [sys.executable, runs.__file__, "hook", "--harness", "claude-code"]
            for delay in ("0", "5"):
                calls.write_text("")
                started = time.monotonic()
                p = subprocess.run(command, input=payload,
                                   env=dict(env, FAKE_PS_DELAY=delay, FALLBACK_BEADS_JSONL=str(self.root.parent / "missing.jsonl")),
                                   capture_output=True, text=True, timeout=2)
                self.assertLess(time.monotonic() - started, 2)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("CronCreate", p.stdout)
                self.assertEqual(calls.read_text().splitlines(), ["ps"], "hook／錯誤備援只查一次 ps")
                if delay == "5":
                    audit = json.loads((wake.session_dir(SID) / "claude-wake-audit.json").read_text())
                    self.assertTrue(any(row.get("status") == "unknown" for row in audit["running_reason"]))

    def test_r2_pane_and_process_share_budget_and_recovery_snapshot(self):
        self.item()
        runs.atomic(self.root / "sessions" / SID / "panes.tsv", "w4:p1\tscreen.txt\tacme-arch-on0r\n")
        clock = [10.0]
        def ps(*args, timeout):
            self.assertLessEqual(timeout, 0.8 + 1e-6)
            clock[0] += 0.6
            return self.table() + "900000055 bash herdr-watch-agent.sh alias\n"
        def herdr(command, timeout):
            self.assertLessEqual(timeout, 0.2 + 1e-6)
            clock[0] += herdr_time
            return json.dumps(dict(result=dict(agent=dict(pane_id="w4:p1"))))
        for herdr_time in (0.1, 0.21):
            clock[0] = 10.0
            with self.subTest(herdr_time=herdr_time), \
                    mock.patch.object(wake.time, "monotonic", side_effect=lambda: clock[0]), \
                    mock.patch.object(background, "run_out", side_effect=ps) as query, \
                    mock.patch.object(wake.watch_guard, "output", side_effect=herdr) as resolve:
                plan = wake.proposal(SID, self.at, recover=True)
            self.assertEqual(query.call_count, 1)
            self.assertEqual(resolve.call_count, 1)
            audit = json.loads((wake.session_dir(SID) / "claude-wake-audit.json").read_text())
            if herdr_time == 0.1:
                self.assertIsNone(plan)
                self.assertFalse(audit["running"])
            else:
                self.assertEqual(plan["reason"], "running")
                self.assertTrue(any(row.get("status") == "unknown" for row in audit["running_reason"]))

    def test_r3_adopt_validates_all_markers_before_moving(self):
        good = self.item(command=f"bash watch.sh # watch-uid={SID}:{UID}")
        bad = good.with_name("bad.md")
        bad.write_text(good.read_text().replace(f"watch-uid={SID}:", "watch-uid=other-session:"))
        before = {p: p.read_bytes() for p in (good, bad)}
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            background.main(["adopt", "--from", SID, "--session", "process-watch-adopted"])
        self.assertTrue(all(p.read_bytes() == value for p, value in before.items()))
        self.assertFalse((self.root / "sessions/process-watch-adopted").exists())
        self.assertFalse((good.parent / "HANDOFF.md").exists())

    def test_inbox_fallback_contains_process_failure_each_round(self):
        self.item()
        row = runs.sessions(SID)[SID]
        with mock.patch.object(inbox, "selected_sessions", return_value=({SID: (row, inbox.conf(SID))}, [])), \
                mock.patch.object(inbox, "queue_pending"), \
                mock.patch.object(inbox.subprocess, "run", return_value=argparse.Namespace(stdout="status\n", returncode=0)), \
                mock.patch.object(background, "run_out", return_value=""):
            for _ in range(2):
                inbox.tick("fallback")
                self.assertIn("⚠ 監控沒在跑", (inbox.folder(SID) / "latest-fallback.txt").read_text())


if __name__ == "__main__":
    unittest.main()
