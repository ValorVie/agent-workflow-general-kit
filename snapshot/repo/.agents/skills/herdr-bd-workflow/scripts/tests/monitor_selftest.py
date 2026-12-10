"""監控告警管道的離線檢查：假 systemctl、暫存 BACKGROUND_TASK_ROOT、可控時間。"""
import datetime as dt
import importlib
import io
import json
import os
import shlex
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
monitor = importlib.import_module("monitor")
REAL_SEND = monitor.send_discord  # setUp 會換成假的；Discord 這組測試要用真的函式配假執行檔
msys = importlib.import_module("monitor_systemd")
runs = monitor.runs
T0 = dt.datetime(2026, 11, 1, 12, 0, tzinfo=dt.timezone.utc)
FAKE = """#!/usr/bin/env bash
# 假 systemctl：記命令；enable --now 建狀態檔，disable --now 刪，is-active 看狀態檔
echo "$*" >> "$FAKE_STATE/calls"
unit="${*: -1}"
case "$2" in
  enable) touch "$FAKE_STATE/$unit" ;;
  disable) rm -f "$FAKE_STATE/$unit" ;;
  is-active) if [[ -e "$FAKE_STATE/$unit" ]]; then echo active; else echo inactive; exit 3; fi ;;
esac
exit 0
"""


class Monitor(unittest.TestCase):
    def test_escalate_keeps_manual_delivery_as_handled_with_legacy_queue(self):
        monitor.add_alerts('legacy', ['normal'])
        monitor.add_alerts('manual', ['uncertain'], manual_delivery=True)
        self.clock[0] += dt.timedelta(minutes=20)
        self.assertEqual(monitor.main(['escalate']), 0)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('normal', self.sent[0])
        self.assertNotIn('uncertain', self.sent[0])

    def test_manual_delivery_does_not_escalate_after_unknown(self):
        self.fail_send = True
        with mock.patch('sys.stdin', io.StringIO('unknown\n')):
            self.assertEqual(monitor.main(['alert', '--source', 'test', '--push', '--manual-on-unknown']), 3)
        self.assertTrue(self.alerts()[-1]['manual_delivery'])
        self.assertFalse(self.alerts()[-1]['discord_sent'])
        self.clock[0] += dt.timedelta(minutes=20)
        self.fail_send = False
        self.assertEqual(monitor.main(['escalate']), 0)
        self.assertEqual(self.sent, [])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        fake = t / "systemctl"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        (t / "state").mkdir()
        (t / "units").mkdir()
        self.old = dict(os.environ)
        os.environ.update(BACKGROUND_TASK_ROOT=str(t / "bt"), SYSTEMCTL_BIN=str(fake), FAKE_STATE=str(t / "state"),
                          MONITOR_UNIT_DIR=str(t / "units"))
        for k in [k for k in os.environ if k.startswith("FALLBACK_")]:
            del os.environ[k]
        runs.atomic(runs.root() / "fallback.conf", "FALLBACK_ALERT_QUIET_SEC=0.05\nFALLBACK_ALERT_MAX_WAIT_SEC=0.2\n")
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))
        self.clock = [T0]
        p = mock.patch.object(monitor, "now", lambda: self.clock[0])
        p.start()
        self.addCleanup(p.stop)
        self.sent = []
        self.fail_send = False
        p = mock.patch.object(monitor, "send_discord", self.send)
        p.start()
        self.addCleanup(p.stop)
        self.units = t / "units"

    def send(self, text):
        if self.fail_send:
            raise RuntimeError("down")
        self.sent.append(text)

    def sub(self, sid, sources):
        runs.atomic(runs.root() / "sessions" / sid / "scope.conf", f'FALLBACK_ALERT_SOURCES="{sources}"\n')

    def register(self, name, command="echo hi", expires="2027-01-01", extra="interval: 10min"):
        runs.atomic(runs.root() / "monitors" / f"{name}.md",
                    f"---\nname: {name}\ncommand: {command}\ncwd: {self.tmp.name}\n{extra}\ntimeout: 5\nowner_task: x\nexpires: {expires}\n---\n為什麼需要\n")

    def alerts(self):
        return monitor.rows(monitor.alerts_dir() / "alerts.jsonl")

    def advance(self, minutes):
        self.clock[0] += dt.timedelta(minutes=minutes)

    def test_rows_cache_reads_again_after_append_replace_and_missing(self):
        path = Path(self.tmp.name) / "rows.jsonl"
        path.write_text('{"seq": 1}\n')
        read_text = Path.read_text
        with mock.patch.object(Path, "read_text", autospec=True, side_effect=read_text) as read:
            self.assertEqual(monitor.rows(path), [{"seq": 1}])
            self.assertEqual(monitor.rows(path), [{"seq": 1}])
            self.assertEqual(read.call_count, 1)
            with path.open("a") as f:
                f.write('{"seq": 2}\n')
            self.assertEqual(monitor.rows(path), [{"seq": 1}, {"seq": 2}])
            replacement = path.with_suffix(".new")
            replacement.write_text('{"seq": 3}\n')
            replacement.replace(path)
            self.assertEqual(monitor.rows(path), [{"seq": 3}])
            path.unlink()
            self.assertEqual(monitor.rows(path), [])
            self.assertNotIn(path, monitor.ROWS_CACHE)
            self.assertEqual(read.call_count, 3)

    def test_unread_empty_alerts_ignores_invalid_subscription(self):
        sid = "sess-aaaa-0001"
        runs.atomic(runs.root() / "sessions" / sid / "scope.conf", 'FALLBACK_ALERT_SOURCES="alpha\n')
        self.assertEqual(monitor.unread(sid), [])

    def test_unread_targeted_alert_ignores_invalid_subscription(self):
        sid = "sess-aaaa-0001"
        runs.atomic(runs.root() / "sessions" / sid / "scope.conf", 'FALLBACK_ALERT_SOURCES="alpha\n')
        monitor.add_alerts("alpha", ["direct"], target_session=sid)
        self.assertEqual([r["text"] for r in monitor.unread(sid)], ["direct"])

    def test_unread_normal_sources_read_subscription_once(self):
        sid = "sess-aaaa-0001"
        self.sub(sid, "alpha")
        monitor.add_alerts("alpha", ["one", "two"])
        monitor.add_alerts("beta", ["other"])
        with mock.patch.object(monitor.inbox, "conf", wraps=monitor.inbox.conf) as conf:
            self.assertEqual([r["text"] for r in monitor.unread(sid)], ["one", "two"])
            self.assertEqual(sum(call.args == (sid,) for call in conf.call_args_list), 1)

    def test_unread_reads_subscription_once_and_refreshes_next_call(self):
        sid = "sess-aaaa-0001"
        self.sub(sid, "alpha")
        monitor.add_alerts("alpha", ["a1", "a2"])
        monitor.add_alerts("beta", ["b1"])
        with mock.patch.object(monitor.inbox, "conf", wraps=monitor.inbox.conf) as conf:
            self.assertEqual([r["text"] for r in monitor.unread(sid)], ["a1", "a2"])
            self.assertEqual(sum(call.args == (sid,) for call in conf.call_args_list), 1)
            self.sub(sid, "beta")
            self.assertEqual([r["text"] for r in monitor.unread(sid)], ["b1"])
            self.assertEqual(sum(call.args == (sid,) for call in conf.call_args_list), 2)

    def test_overdue_handoff_and_ack(self):
        a, b, c = "sess-aaaa-0001", "sess-bbbb-0002", "sess-cccc-0003"
        self.sub(a, "alpha")
        self.sub(b, "beta")
        self.sub(c, "alpha")
        monitor.add_alerts("alpha", ["sent"], discord_sent=True)
        monitor.add_alerts("alpha", ["targeted"], target_session=a)
        self.assertEqual(len(monitor.unread(a)), 2)
        self.assertEqual(monitor.unread(b), [])
        self.advance(10)
        self.assertEqual([r["seq"] for r in monitor.unread(b)], [1, 2])
        self.assertIn("（超過 10 分鐘沒人處理，轉給你）", monitor.render(b, monitor.unread(b)))
        self.assertNotIn("轉給你", monitor.render(a, monitor.unread(a)))
        monitor.main(["ack", "--session", b, "--seq", "1", "2"])
        self.assertEqual(monitor.unread(c), [])
        self.assertEqual(monitor.unread(a), [])
        self.assertEqual(monitor.unread(b), [])
        self.assertEqual(monitor.main(["escalate"]), 0)
        self.assertEqual(self.sent, [])

    def test_handoff_age_scope_and_early_ack(self):
        a, b = "sess-aaaa-0001", "sess-bbbb-0002"
        self.sub(a, "alpha")
        self.sub(b, "beta")
        monitor.add_alerts("alpha", ["early", "old"])
        monitor.main(["ack", "--session", a, "--seq", "1"])
        self.advance(11)
        self.assertEqual([r["seq"] for r in monitor.unread(b)], [2])
        self.sub("sess-cccc-0003", "alpha")
        self.assertEqual([r["seq"] for r in monitor.unread("sess-cccc-0003")], [1, 2])
        self.assertEqual(monitor.unread("sess-none-0004"), [])
        os.environ["FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS"] = "1"
        self.advance(50)
        self.assertEqual(monitor.unread(b), [])

    def test_push_success_and_failure_escalates(self):
        import io
        with mock.patch("sys.stdin", io.StringIO("first\nsecond\n")):
            self.assertEqual(monitor.main(["alert", "--source", "src", "--push"]), 0)
        self.assertEqual(self.sent, ["first\nsecond"])
        self.assertTrue(all(row["discord_sent"] for row in self.alerts()))
        self.fail_send = True
        with mock.patch("sys.stdin", io.StringIO("failed\n")):
            self.assertEqual(monitor.main(["alert", "--source", "src", "--push"]), 3)
        self.assertFalse(self.alerts()[-1]["discord_sent"])
        self.fail_send = False
        self.advance(11)
        self.assertEqual(monitor.main(["escalate"]), 0)
        self.assertIn("failed", self.sent[-1])
        self.assertNotIn("first", self.sent[-1])

    def test_push_partial_and_oversize_leave_unsent(self):
        import io
        calls = []
        def send(text):
            calls.append(text)
            if len(calls) == 2:
                raise RuntimeError("down")
        with mock.patch.object(monitor, "send_discord", send), \
             mock.patch("sys.stdin", io.StringIO("a" * 1000 + "\n" + "b" * 1000)):
            self.assertEqual(monitor.main(["alert", "--source", "src", "--push"]), 3)
        self.assertEqual([r["discord_sent"] for r in self.alerts()], [True, False])
        with mock.patch("sys.stdin", io.StringIO("x" * 1901)):
            self.assertEqual(monitor.main(["alert", "--source", "src", "--push"]), 3)
        self.assertFalse(self.alerts()[-1]["discord_sent"])

    def test_escalate_sends_each_full_alert_and_marks_only_success(self):
        import io
        from types import SimpleNamespace
        texts = [f"<ID-{i}>" + "x" * (1000 - len(f"<ID-{i}>")) for i in range(3)]
        self.fail_send = True
        with mock.patch("sys.stdin", io.StringIO("\n".join(texts))):
            self.assertEqual(monitor.main(["alert", "--source", "example-watch-b", "--push"]), 3)
        self.advance(11)
        delivered, attempts = [], []

        def fake_run(argv, **kwargs):
            if "--user" in argv:
                return SimpleNamespace(returncode=0, stdout="FAKE.token_abcdefghij1234567890", stderr="")
            payload = json.loads(Path(argv[argv.index("--data-binary") + 1][1:]).read_text())
            text = payload["content"]
            attempts.append(text)
            if len(attempts) == 2:
                return SimpleNamespace(returncode=0, stdout="500", stderr="")
            delivered.append(text)
            return SimpleNamespace(returncode=0, stdout="200", stderr="")

        with mock.patch.object(monitor, "send_discord", REAL_SEND), \
             mock.patch.object(monitor, "discord_target", return_value=("12345", "/fake")), \
             mock.patch.object(monitor.subprocess, "run", side_effect=fake_run):
            self.assertEqual(monitor.main(["escalate"]), 1)
            self.assertEqual([r["seq"] for r in monitor.rows(monitor.alerts_dir() / "escalated.jsonl")], [1])
            self.assertEqual(monitor.main(["escalate"]), 0)
        self.assertEqual([r["seq"] for r in monitor.rows(monitor.alerts_dir() / "escalated.jsonl")], [1, 2, 3])
        self.assertTrue(all(len(payload) <= 1900 for payload in delivered))
        for seq, text in enumerate(texts, 1):
            matches = [payload for payload in delivered if text in payload]
            self.assertEqual(len(matches), 1)
            self.assertIn(f"告警 #{seq}，", matches[0])

    def test_escalate_marks_truncated_single_alert(self):
        import io
        text = "<LONG>" + "x" * 1940
        with mock.patch("sys.stdin", io.StringIO(text)):
            self.assertEqual(monitor.main(["alert", "--source", "src", "--push"]), 3)
        self.advance(11)
        self.assertEqual(monitor.main(["escalate"]), 0)
        self.assertEqual(len(self.sent), 1)
        self.assertLessEqual(len(self.sent[0]), 1900)
        self.assertIn("<LONG>", self.sent[0])
        self.assertTrue(self.sent[0].endswith("…（已截斷）"))
        self.assertEqual([r["seq"] for r in monitor.rows(monitor.alerts_dir() / "escalated.jsonl")], [1])

    def test_push_record_write_and_mark_failures(self):
        import io
        with mock.patch("sys.stdin", io.StringIO("first")), \
             mock.patch.object(monitor, "append", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                monitor.main(["alert", "--source", "src", "--push"])
        self.assertEqual(self.alerts(), [])
        with mock.patch("sys.stdin", io.StringIO("second")), \
             mock.patch.object(monitor, "rewrite", side_effect=OSError("mark failed")):
            self.assertEqual(monitor.main(["alert", "--source", "src", "--push"]), 3)
        self.assertFalse(self.alerts()[-1]["discord_sent"])

    def test_seq_concurrent_and_torn_line(self):
        ts = [threading.Thread(target=monitor.add_alerts, args=("s", [f"t{i}"])) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(r["seq"] for r in self.alerts()), list(range(1, 13)))
        with (monitor.alerts_dir() / "alerts.jsonl").open("ab") as f:
            f.write(b'{"seq": 99, "at"')  # 寫一半被殺
        monitor.add_alerts("s", ["after"])
        rs = self.alerts()
        self.assertEqual(len(rs), 13)
        self.assertEqual(rs[-1]["text"], "after")
        self.assertEqual(stat.S_IMODE((monitor.alerts_dir() / "alerts.jsonl").stat().st_mode), 0o664)

    def test_subscription_listen_ack(self):
        self.sub("sess-aaaa-0001", "alpha")
        self.sub("sess-bbbb-0002", "*")
        monitor.add_alerts("alpha", ["a1"])
        monitor.add_alerts("beta", ["b1"])
        self.assertEqual([r["text"] for r in monitor.unread("sess-aaaa-0001")], ["a1"])
        self.assertEqual(len(monitor.unread("sess-bbbb-0002")), 2)
        self.assertEqual(monitor.main(["ack", "--session", "sess-aaaa-0001", "--seq", "1"]), 0)
        self.assertEqual(monitor.unread("sess-aaaa-0001"), [])
        with self.assertRaises(ValueError):
            monitor.main(["ack", "--session", "sess-aaaa-0001", "--seq", "77"])
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):  # 有未讀：靜止後輸出及 ack 命令
            monitor.main(["listen", "--session", "sess-bbbb-0002", "--timeout", "5"])
        self.assertIn("[自動告警，不是使用者訊息]", buf.getvalue())
        self.assertIn("ack --session sess-bbbb-0002 --seq 1 2", buf.getvalue())

    def test_listen_wakes_on_new_and_single_instance(self):
        sid = "sess-cccc-0003"
        self.sub(sid, "alpha")
        import contextlib
        import io
        out = []

        def go():
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                monitor.main(["listen", "--session", sid, "--poll-sec", "0.05", "--timeout", "5"])
            out.append(buf.getvalue())
        t = threading.Thread(target=go)
        t.start()
        import time
        time.sleep(0.3)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):  # 第二支直接結束
            monitor.main(["listen", "--session", sid, "--timeout", "1"])
        self.assertIn("已有 listen", buf.getvalue())
        monitor.add_alerts("alpha", ["new"])
        t.join(5)
        self.assertIn("alpha：new", out[0])

    def test_escalate(self):
        self.sub("sess-aaaa-0001", "alpha")
        monitor.add_alerts("alpha", ["handled"])
        monitor.add_alerts("alpha", ["open"])
        monitor.add_alerts("alpha", ["selfsent"], True)
        monitor.add_alerts("orphan", ["nobody"])  # 沒人訂閱也要轉
        monitor.main(["ack", "--session", "sess-aaaa-0001", "--seq", "1"])
        self.advance(9)
        monitor.main(["escalate"])
        self.assertEqual(self.sent, [])
        self.advance(2)
        monitor.main(["escalate"])
        self.assertEqual(len(self.sent), 1)
        text = self.sent[0]
        self.assertIn("沒有主控在處理", text)
        self.assertIn("open", text)
        self.assertIn("nobody", text)
        self.assertNotIn("handled", text)
        self.assertNotIn("selfsent", text)
        monitor.main(["escalate"])
        self.assertEqual(len(self.sent), 1, "已轉的不重送")
        monitor.add_alerts("alpha", ["later"])
        self.advance(11)
        self.fail_send = True
        self.assertEqual(monitor.main(["escalate"]), 1)
        self.fail_send = False
        monitor.main(["escalate"])
        self.assertIn("later", self.sent[-1], "送失敗下一輪重送")

    def test_apply_marks_and_retire_leaves_nothing(self):
        self.register("demo-mon")
        self.sub("sess-aaaa-0001", "demo-mon other")
        monitor.main(["apply"])
        self.assertEqual(list(self.units.iterdir()), [], "預覽不寫")
        monitor.main(["apply", "--apply", "--reviewed"])
        files = sorted(p.name for p in self.units.iterdir())
        self.assertEqual(files, ["acme-mon-demo-mon.service", "acme-mon-demo-mon.timer"])
        for f in files:
            self.assertTrue((self.units / f).read_text().startswith(msys.MARK))
        self.assertIn("monitor.py run demo-mon", (self.units / files[0]).read_text())
        self.assertEqual(msys.installed(), {"demo-mon": True})
        monitor.main(["apply", "--apply", "--reviewed"])  # 等冪
        monitor.main(["status"])
        monitor.main(["retire", "demo-mon"])
        self.assertEqual(len(list(self.units.iterdir())), 2, "retire 預覽不刪")
        monitor.main(["retire", "demo-mon", "--apply", "--reviewed"])
        self.assertEqual(list(self.units.iterdir()), [])
        self.assertFalse((runs.root() / "monitors" / "demo-mon.md").exists())
        self.assertFalse(monitor.state_path("demo-mon").exists())
        self.assertEqual(msys.installed(), {})
        self.assertNotIn("demo-mon", (runs.root() / "sessions/sess-aaaa-0001/scope.conf").read_text())
        self.assertIn("other", (runs.root() / "sessions/sess-aaaa-0001/scope.conf").read_text())
        with self.assertRaises(SystemExit):
            monitor.main(["apply", "--apply"])

    def test_retire_state_dir_only_inside_project_cache(self):
        t = Path(self.tmp.name)  # BACKGROUND_TASK_ROOT 是 t/bt，專案根目錄是 t
        inside, outside, target = t / ".cache/mon/inside", t / "elsewhere", t / "elsewhere-target"
        for d in (inside, outside, target):
            d.mkdir(parents=True)
            (d / "f").write_text("x")
        link = t / ".cache/mon/link"
        link.symlink_to(target)
        cases = [("in-cache", inside, True), ("outside", outside, False), ("via-symlink", link, False),
                 ("cache-itself", t / ".cache", False)]
        for name, path, deleted in cases:
            self.register(name, extra=f"interval: 10min\nstate_dir: {path}")
            monitor.main(["retire", name, "--apply", "--reviewed"])
            self.assertEqual(not path.exists(), deleted, name)
        self.assertTrue((target / "f").exists(), "symlink 指向的目錄不能被刪")
        self.register("preview", extra=f"interval: 10min\nstate_dir: {t / '.cache/mon/p'}")
        (t / ".cache/mon/p").mkdir()
        monitor.main(["retire", "preview"])
        self.assertTrue((t / ".cache/mon/p").exists(), "預覽不刪")
        self.register("relative", extra="interval: 10min\nstate_dir: .cache/mon/rel")
        (t / ".cache/mon/rel").mkdir()
        monitor.main(["retire", "relative", "--apply", "--reviewed"])
        self.assertFalse((t / ".cache/mon/rel").exists(), "相對路徑以專案根目錄為準")

    def test_reconcile(self):
        self.register("soon", expires="2026-11-03")
        self.register("late", expires="2026-10-31")
        self.register("fine")
        self.register("noinstall")
        monitor.main(["apply", "soon", "--apply", "--reviewed"])
        monitor.main(["apply", "fine", "--apply", "--reviewed"])
        (self.units / "acme-mon-ghost.service").write_text(msys.header() + "[Service]\n")  # 孤兒（有標記、同登記簿目錄）
        (self.units / "acme-mon-keep.service").write_text("[Service]\n")  # 沒標記，不能碰
        monitor.main(["reconcile"])
        text = "\n".join(r["text"] for r in self.alerts())
        self.assertIn("soon 將在 2026-11-03 到期", text)
        self.assertIn("late 已過期", text)
        self.assertIn("acme-mon-ghost", text)
        self.assertIn("noinstall 有登記檔但沒安裝", text)
        self.assertFalse((self.units / "acme-mon-ghost.service").exists())
        self.assertTrue((self.units / "acme-mon-keep.service").exists())
        self.assertFalse((runs.root() / "monitors/late.md").exists())
        self.assertEqual(msys.foreign(), ["acme-mon-keep.service"])
        n = len(self.alerts())
        monitor.main(["reconcile"])
        self.assertEqual(sum("soon 將在" in r["text"] for r in self.alerts()), 1, "到期提醒只一次")
        self.assertGreater(len(self.alerts()), n - 1)

    def test_stalled_and_retention(self):
        self.register("fine")
        monitor.main(["apply", "fine", "--apply", "--reviewed"])
        monitor.main(["run", "fine"])
        self.advance(31)  # 超過 3 個間隔（10min）
        monitor.main(["reconcile"])
        self.assertTrue(any("fine 停擺" in r["text"] for r in self.alerts()))
        monitor.add_alerts("old", ["x"])
        self.sub("sess-aaaa-0001", "*")
        monitor.main(["ack", "--session", "sess-aaaa-0001", "--seq", "1"])
        self.advance(31 * 24 * 60)
        monitor.main(["reconcile"])
        self.assertFalse(any(r["source"] == "old" for r in self.alerts()), "超過保留天數的舊行要清掉")
        self.assertEqual(monitor.rows(monitor.alerts_dir() / "acks.jsonl"), [], "acks 跟著清，避免 seq 重用被當已讀")

    def test_run_alerts_and_failure_streak(self):
        self.register("echoer", command="printf 'line1\\n\\nline2\\n'")
        monitor.main(["run", "echoer"])
        self.assertEqual([r["text"] for r in self.alerts()], ["line1", "line2"])
        self.assertEqual(monitor.state("echoer")["fails"], 0)
        self.register("bad", command="echo oops; exit 3")
        for _ in range(4):
            self.assertEqual(monitor.main(["run", "bad"]), 1)
        self.assertEqual(sum("監控自己失敗" in r["text"] for r in self.alerts()), 1, "達門檻只寫一次")
        self.assertEqual(monitor.state("bad")["fails"], 4)
        self.register("bad", command="true")
        monitor.main(["run", "bad"])
        self.assertEqual(monitor.state("bad")["fails"], 0, "成功後歸零")
        self.register("slow", command="sleep 9")
        self.assertEqual(monitor.main(["run", "slow"]), 1)
        self.assertEqual(monitor.state("slow")["last_rc"], 124)

    def test_failure_alert_repeats_after_hour_and_resets(self):
        self.register("bad", command="exit 3", extra="interval: 1min\nfail_alert_after: 1")
        def count():
            return sum("監控自己失敗" in r["text"] for r in self.alerts())
        self.assertEqual(monitor.main(["run", "bad"]), 1)
        self.assertEqual(count(), 1)
        self.assertEqual(monitor.state("bad")["last_fail_alert"], monitor.iso(self.clock[0]))
        self.advance(59)
        self.assertEqual(monitor.main(["run", "bad"]), 1)
        self.assertEqual(count(), 1)
        self.advance(1)
        self.assertEqual(monitor.main(["run", "bad"]), 1)
        self.assertEqual(count(), 2)
        self.assertEqual(monitor.state("bad")["last_fail_alert"], monitor.iso(self.clock[0]))
        self.register("bad", command="true", extra="interval: 1min\nfail_alert_after: 1")
        self.assertEqual(monitor.main(["run", "bad"]), 0)
        self.assertNotIn("last_fail_alert", monitor.state("bad"))
        self.register("bad", command="exit 3", extra="interval: 1min\nfail_alert_after: 1")
        self.assertEqual(monitor.main(["run", "bad"]), 1)
        self.assertEqual(count(), 3)

    def test_failure_alert_for_legacy_streak_without_timestamp(self):
        self.register("bad", command="exit 3", extra="interval: 1min\nfail_alert_after: 1")
        monitor.save_state("bad", {"fails": 10})
        self.assertEqual(monitor.main(["run", "bad"]), 1)
        self.assertEqual(len(self.alerts()), 1)

    def test_discord_self_marks_sent(self):
        self.register("selfie", extra="interval: 1h\ndiscord: self")
        runs.atomic(runs.root() / "monitors/selfie.md", (runs.root() / "monitors/selfie.md").read_text().replace("echo hi", "echo ping"))
        monitor.main(["run", "selfie"])
        self.assertTrue(self.alerts()[0]["discord_sent"])

    # ---- r2 ----
    def test_core_templates_stay_silent(self):
        skill = Path(__file__).resolve().parents[2]
        wrapper = Path(self.tmp.name) / "monitor_clock.py"
        wrapper.write_text(
            "import datetime as dt, sys\n"
            f"sys.path.insert(0, {str(skill / 'scripts')!r})\n"
            "import monitor\n"
            f"monitor.now = lambda: dt.datetime.fromisoformat({T0.isoformat()!r})\n"
            "sys.exit(monitor.main(sys.argv[1:]))\n"
        )
        for tpl in (skill / "templates/monitors").glob("*.md"):
            text = tpl.read_text().replace("@PYTHON@ @SKILL@/scripts/monitor.py", shlex.join([sys.executable, str(wrapper)])).replace("@PROJECT_ROOT@", self.tmp.name)
            runs.atomic(runs.root() / "monitors" / tpl.name, text)
        monitor.main(["apply", "--apply", "--reviewed"])
        for name in ("alert-escalate", "monitor-reconcile"):
            self.assertEqual(monitor.main(["run", name]), 0)
        self.assertEqual(self.alerts(), [], "core 監控沒事時不能寫告警（摘要印 stderr）")

    def test_two_roots_isolated_and_missing_monitors_dir(self):
        a, b = Path(self.tmp.name) / "rootA", Path(self.tmp.name) / "rootB"
        os.environ["BACKGROUND_TASK_ROOT"] = str(a)
        self.register("mon-a")
        monitor.main(["apply", "--apply", "--reviewed"])
        os.environ["BACKGROUND_TASK_ROOT"] = str(b)
        self.register("mon-b")
        monitor.main(["apply", "--apply", "--reviewed"])
        self.assertEqual(msys.installed(), {"mon-b": True})
        self.assertEqual(len(msys.elsewhere()), 2)
        monitor.main(["reconcile"])
        self.assertEqual(len(list(self.units.iterdir())), 4, "在 B 清點不能刪到 A 的 unit")
        self.register("mon-a")
        with self.assertRaises(ValueError):  # 同名但屬於別的目錄，不覆蓋
            monitor.main(["apply", "mon-a", "--apply", "--reviewed"])
        monitor.main(["retire", "mon-a", "--apply", "--reviewed"])
        self.assertTrue((self.units / "acme-mon-mon-a.timer").exists(), "B 撤除不能刪到 A 的 unit 檔")
        os.environ["BACKGROUND_TASK_ROOT"] = str(Path(self.tmp.name) / "nowhere")
        before = sorted(p.name for p in self.units.iterdir())
        for cmd in (["reconcile"], ["retire", "mon-a", "--apply", "--reviewed"], ["apply"]):
            with self.assertRaises(ValueError):
                monitor.main(cmd)
        self.assertEqual(sorted(p.name for p in self.units.iterdir()), before)
        self.assertIn(f"BACKGROUND_TASK_ROOT={b}", monitor.render("sess-aaaa-0001", [dict(seq=1, at="2026-11-01T12:00:00", source="s", text="t")]) .replace(str(Path(self.tmp.name) / "nowhere"), str(b)))

    def test_any_ack_counts_after_adopt_and_escalate_is_fast(self):
        self.sub("sess-aaaa-0001", "alpha")
        monitor.add_alerts("alpha", ["x"])
        monitor.main(["ack", "--session", "sess-aaaa-0001", "--seq", "1"])
        old = runs.root() / "sessions/sess-aaaa-0001"
        new = runs.root() / "sessions/sess-bbbb-0002"
        new.mkdir(parents=True)
        (old / "scope.conf").rename(new / "scope.conf")  # adopt：訂閱搬給新 session
        self.advance(30)
        monitor.main(["escalate"])
        self.assertEqual(self.sent, [], "換 session 後已處理過的舊告警不能再轉")
        d = monitor.alerts_dir()
        for i in range(15):
            self.sub(f"sess-s{i:03d}-0000", "src")
        lines = [json.dumps(dict(seq=i, at=monitor.iso(self.clock[0]), source="src", text="t", discord_sent=False)) for i in range(2, 5002)]
        (d / "alerts.jsonl").write_text((d / "alerts.jsonl").read_text() + "\n".join(lines) + "\n")
        (d / "acks.jsonl").write_text((d / "acks.jsonl").read_text() + "".join(json.dumps(dict(seq=i, session="sess-s000-0000", at="x")) + "\n" for i in range(2, 5002)))
        self.advance(30)
        import time
        t0 = time.monotonic()
        monitor.main(["escalate"])
        took = time.monotonic() - t0
        print(f"escalate 5000 則已讀告警：{took:.2f} 秒")
        self.assertLess(took, 5)
        self.assertEqual(self.sent, [])

    def test_render_acks_only_what_it_shows(self):
        sid = "sess-aaaa-0001"
        items = [dict(seq=i, at="2026-11-01T12:00:00+08:00", source="s", text=f"t{i}") for i in range(1, 47)]
        out = monitor.render(sid, items)
        cmd = out.splitlines()[-1]
        self.assertIn("--seq " + " ".join(str(i) for i in range(1, 41)) + "；", cmd)
        self.assertNotIn(" 41", cmd)
        self.assertIn("其餘", out)
        self.assertIn("BACKGROUND_TASK_ROOT=", cmd)

    def test_bad_registry_is_not_silent(self):
        self.register("pay", expires="2027/04/30")
        for _ in range(2):
            with self.assertRaises(ValueError):
                monitor.main(["run", "pay"])
        self.assertEqual(self.alerts(), [])
        with self.assertRaises(ValueError):
            monitor.main(["run", "pay"])
        self.assertEqual(len(self.alerts()), 1)
        self.assertIn("pay 登記檔解析失敗", self.alerts()[0]["text"])
        with self.assertRaises(ValueError):
            monitor.main(["run", "pay"])
        self.assertEqual(len(self.alerts()), 1, "同一輪失敗只在達門檻那次寫")
        self.register("pay")
        monitor.main(["run", "pay"])
        self.assertEqual(monitor.state("pay")["fails"], 0)

    def test_stale_after(self):
        self.register("weekly", extra="schedule: Mon *-*-* 04:00:00")
        self.register("weekly2", extra="schedule: Mon *-*-* 04:00:00\nstale_after: 8d")
        for n in ("weekly", "weekly2"):
            monitor.main(["apply", n, "--apply", "--reviewed"])
            monitor.save_state(n, dict(last_ok=monitor.iso(self.clock[0] - dt.timedelta(days=5))))
        monitor.main(["reconcile"])
        text = "\n".join(r["text"] for r in self.alerts())
        self.assertIn("weekly 停擺", text)
        self.assertNotIn("weekly2 停擺", text)

    def test_self_retire_inside_run(self):
        script = Path(__file__).resolve().parents[1] / "monitor.py"
        self.register("selfret", command=f"{sys.executable} {script} retire selfret --apply --reviewed")
        monitor.main(["apply", "--apply", "--reviewed"])
        self.assertEqual(msys.installed(), {"selfret": True})
        self.assertEqual(monitor.main(["run", "selfret"]), 0)
        self.assertEqual(list(self.units.iterdir()), [])
        self.assertFalse(monitor.state_path("selfret").exists(), "撤除自己後不能再寫回狀態檔")
        self.assertTrue(any("selfret" in r["text"] for r in self.alerts()), "撤除自己的輸出要寫成告警")
        self.assertNotIn("stop", [c.split()[1] for c in (Path(os.environ["FAKE_STATE"]) / "calls").read_text().splitlines()])

    # ---- r3 ----
    def test_timer_text_both_kinds(self):
        self.register("ivl")
        self.register("cal", extra="schedule: *-*-* 04:17:00")
        monitor.main(["apply", "--apply", "--reviewed"])
        ivl = (self.units / "acme-mon-ivl.timer").read_text()
        cal = (self.units / "acme-mon-cal.timer").read_text()
        self.assertIn("OnUnitActiveSec=10min", ivl)
        self.assertIn("OnActiveSec=1min", ivl)
        self.assertNotIn("OnCalendar", ivl)
        self.assertIn("OnCalendar=*-*-* 04:17:00", cal)
        self.assertNotIn("OnUnitActiveSec", cal)
        for text in (ivl, cal):
            self.assertNotIn("None", text)

    def test_orphan_in_vanished_root(self):
        a, b = Path(self.tmp.name) / "rootA", Path(self.tmp.name) / "rootB"
        os.environ["BACKGROUND_TASK_ROOT"] = str(a)
        self.register("wt-test")
        self.register("wt-keep")
        monitor.main(["apply", "--apply", "--reviewed"])
        os.environ["BACKGROUND_TASK_ROOT"] = str(b)
        self.register("mon-b")
        monitor.main(["apply", "--apply", "--reviewed"])
        monitor.main(["reconcile"])
        self.assertEqual(len(list(self.units.iterdir())), 6, "A 的登記檔都還在：不刪")
        (a / "monitors" / "wt-test.md").unlink()  # 只少一個登記檔
        monitor.main(["reconcile"])
        self.assertEqual(sorted(p.name for p in self.units.iterdir() if "wt-test" in p.name), [])
        self.assertEqual(len([p for p in self.units.iterdir() if "wt-keep" in p.name]), 2)
        self.assertTrue(any("wt-test" in r["text"] and "已刪" in r["text"] for r in self.alerts()))
        import shutil
        shutil.rmtree(a)  # 整個目錄不在（像合併後刪 worktree）
        monitor.main(["reconcile"])
        self.assertEqual(sorted(p.name for p in self.units.iterdir()), ["acme-mon-mon-b.service", "acme-mon-mon-b.timer"])

    def test_render_marks_other_session_ack_and_listen_needs_scope(self):
        self.sub("sess-aaaa-0001", "alpha")
        self.sub("sess-bbbb-0002", "alpha")
        monitor.add_alerts("alpha", ["x"])
        monitor.main(["ack", "--session", "sess-aaaa-0001", "--seq", "1"])
        self.assertIn("（已由其他 session 處理）", monitor.render("sess-bbbb-0002", monitor.unread("sess-bbbb-0002")))
        self.assertNotIn("（已由其他 session 處理）", monitor.render("sess-aaaa-0001", [dict(seq=1, at="2026-11-01T12:00:00+08:00", source="alpha", text="x")]))
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = monitor.main(["listen", "--session", "sess-nope-0003", "--timeout", "1"])
        self.assertEqual(rc, 1)
        self.assertIn("登記簿目錄可能不對", err.getvalue())
        self.assertIn(str(runs.root().resolve()), err.getvalue())

    # ---- r4 ----
    def fake_bins(self, decrypt_rc=0, curl_rc=0, code="200"):
        t = Path(self.tmp.name)
        (t / "cred.cred").write_text("x")
        (t / "dnd.toml").write_text(f'[discord]\nchannel_id = "100000000000000001"\ntoken_credential = "{t}/cred.cred"\n')
        dec, curl = t / "fake-decrypt", t / "fake-curl"
        dec.write_text(f'#!/usr/bin/env bash\necho "$*" > "{t}/decrypt.args"\nprintf "FAKE.token_abcdefghij1234567890"\nexit {decrypt_rc}\n')
        curl.write_text(f'#!/usr/bin/env bash\necho "$*" > "{t}/curl.args"\ncat > "{t}/curl.stdin"\nprintf "{code}"\nexit {curl_rc}\n')
        for f in (dec, curl):
            f.chmod(0o755)
        os.environ.update(SYSTEMD_CREDS_BIN=str(dec), CURL_BIN=str(curl))
        return t

    def test_discord_bot_send(self):
        t = self.fake_bins()
        runs.atomic(runs.root() / "dnd.toml", (t / "dnd.toml").read_text())  # 預設讀 <登記簿目錄>/dnd.toml
        REAL_SEND("測試內文")
        self.assertIn("--user decrypt --name=discord-bot-token " + str(t / "cred.cred") + " -", (t / "decrypt.args").read_text())
        stdin = (t / "curl.stdin").read_text()
        self.assertIn("channels/100000000000000001/messages", stdin)
        self.assertIn("Authorization: Bot FAKE.token_abcdefghij1234567890", stdin)
        self.assertNotIn("FAKE.token", (t / "curl.args").read_text(), "token 不能出現在 curl 參數列")
        self.assertNotIn("FAKE.token", (t / "decrypt.args").read_text())

    def test_discord_failures_hide_token_and_do_not_mark_escalated(self):
        t = self.fake_bins(code="401")
        os.environ["FALLBACK_ALERT_DISCORD_DNDTOML"] = str(t / "dnd.toml")
        with self.assertRaises(RuntimeError) as cm:
            REAL_SEND("x")
        self.assertNotIn("FAKE.token", str(cm.exception))
        self.fake_bins(decrypt_rc=1)
        with self.assertRaises(RuntimeError) as cm:
            REAL_SEND("x")
        self.assertNotIn("FAKE.token", str(cm.exception))
        # escalate 走真的 send_discord、送失敗：不標已轉，下一輪重送
        monitor.send_discord = REAL_SEND
        self.addCleanup(lambda: setattr(monitor, "send_discord", self.send))
        monitor.add_alerts("alpha", ["open"])
        self.advance(11)
        self.assertEqual(monitor.main(["escalate"]), 1)
        self.assertEqual(monitor.rows(monitor.alerts_dir() / "escalated.jsonl"), [])
        self.fake_bins()
        os.environ["FALLBACK_ALERT_DISCORD_DNDTOML"] = str(t / "dnd.toml")
        self.assertEqual(monitor.main(["escalate"]), 0)
        self.assertEqual(len(monitor.rows(monitor.alerts_dir() / "escalated.jsonl")), 1)


class SubscriptionPattern(unittest.TestCase):
    def test_glob_matches_per_run_release_source(self):
        with mock.patch.object(monitor.inbox, "conf", return_value={"FALLBACK_ALERT_SOURCES": "merge-deploy release-*"}):
            self.assertTrue(monitor.subscribed("s", "release-0123456789ab-20260101000000"))
            self.assertTrue(monitor.subscribed("s", "merge-deploy"))
            self.assertFalse(monitor.subscribed("s", "worktree-sweep"))
        with mock.patch.object(monitor.inbox, "conf", return_value={"FALLBACK_ALERT_SOURCES": "*"}):
            self.assertTrue(monitor.subscribed("s", "anything"))

    def test_unread_uses_same_pattern_match(self):
        with mock.patch.object(monitor.inbox, "conf", return_value={"FALLBACK_ALERT_SOURCES": "release-*"}), \
             mock.patch.object(monitor, "rows", side_effect=lambda path: [{"seq": 1, "at": "2026-12-05T16:00:00+08:00", "source": "release-abc-1", "text": "x"}] if path.name == "alerts.jsonl" else []):
            self.assertEqual([r["seq"] for r in monitor.unread("s")], [1])


if __name__ == "__main__":
    unittest.main()
