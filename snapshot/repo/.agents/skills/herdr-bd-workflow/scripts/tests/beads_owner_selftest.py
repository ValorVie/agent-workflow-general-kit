"""任務歸屬的離線自測：假登記簿、固定時間，不讀寫真實任務。"""
import datetime as dt
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
inbox = importlib.import_module("inbox")
runs = inbox.runs
A, B, OLD = "aaaaaaaa-1111-1111-1111-111111111111", "bbbbbbbb-2222-2222-2222-222222222222", "cccccccc-3333-3333-3333-333333333333"
NOW = "2026-10-21T12:00:00+00:00"
PAST, FUTURE = "2026-10-20T10:00:00+00:00", "2026-10-22T10:00:00+00:00"


def issue(iid, **kw):
    return {"id": iid, "title": iid, "status": "open", "created_at": "2026-10-11T12:00:00Z", "updated_at": "2026-10-18T12:00:00Z", **kw}


class Ownership(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.root.chmod(0o2775)
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        for key in list(os.environ):
            if key.startswith("FALLBACK_"):
                os.environ.pop(key)
        os.environ["BACKGROUND_TASK_ROOT"] = str(self.root)
        os.environ["HERDR_BIN"] = "/bin/false"
        for sid, roots in ((A, "up !up.ex"), (B, "sec up.ex")):
            self.scope(sid, roots)
            runs.append(sid, "session_start", uid=os.getuid(), harness="claude-code")
        # 固定登記時間；測試不依機器時鐘。
        for path in (self.root / "runs").glob("*.jsonl"):
            row = json.loads(path.read_text())
            row["ts"] = NOW
            path.write_text(json.dumps(row) + "\n")
        self.agents = self.root / "agents.json"
        self.agents.write_text(json.dumps({"result": {"agents": []}}))

    def scope(self, sid, roots, unowned=""):
        runs.atomic(self.root / "sessions" / sid / "scope.conf", f'FALLBACK_SCOPE_ROOTS="{roots}"\nFALLBACK_UNOWNED={unowned}\n')

    def call(self, sid, rows, *extra, preserve=False):
        path = self.root / "issues.jsonl"
        if not preserve:
            (self.root / "inbox" / sid / "beads-waiting.state.json").unlink(missing_ok=True)
        path.write_text("".join(json.dumps(i) + "\n" for i in rows))
        p = subprocess.run([sys.executable, str(SCRIPTS / "beads_waiting.py"), "--session", sid,
                            "--jsonl", str(path), "--now", NOW, "--agents", str(self.agents), *extra],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_all_other_categories_hidden_and_daily_count(self):
        rows = [
            issue("sec.human", labels=["ready-for-human"]),
            issue("sec.late", due_at=PAST),
            issue("sec.lead", labels=["waiting-lead"], defer_until=PAST),
            issue("sec.nogate", labels=["waiting-lead"]),
            issue("sec.defer", defer_until=PAST),
            issue("sec.nolabel", status="in_progress", comments=[{"text": "等 Lead", "created_at": NOW}]),
            issue("sec.deadline", due_at=FUTURE, defer_until=FUTURE),
            issue("sec.gate", issue_type="gate", due_at=PAST),
            issue("sec.broken", labels=["waiting-lead"], metadata={"gate_when": "bad:x"}),
            issue("sec.state", issue_type="task"),
            issue("sec.dispatch", labels=["agent-ready"], metadata={"contract_confirmed": "sec.dispatch@2026-10-21"}),
            issue("sec.tomorrow", due_at=FUTURE),
            issue("sec.ack", metadata={"state_ack": "2026-10-21:known"}),
            issue("sec.closed", status="closed", closed_at=NOW, close_reason="下一步尚未定"),
        ]
        out = self.call(A, rows, "--scope-roots", "up sec", "--all", "--slots", "2")
        for row in rows:
            self.assertNotIn(row["id"], out, out)
        daily = self.call(A, rows, "--digest", "--slots", "2")
        self.assertIn("其他主控負責：13 件", daily)
        for row in rows:
            self.assertNotIn(row["id"], daily)
        theirs = self.call(B, rows)
        for iid in ("sec.human", "sec.late", "sec.lead", "sec.nolabel", "sec.defer"):
            self.assertIn(iid, theirs)

    def test_unowned_switch_and_no_switch_fallback(self):
        rows = [issue("orphan.human", labels=["ready-for-human"]), issue("orphan.late", due_at=PAST),
                issue("orphan.ask", labels=["ready-for-human"], defer_until=PAST),
                issue("orphan.lead", labels=["waiting-lead"]),
                issue("orphan.deadline", due_at=FUTURE, defer_until=FUTURE)]
        self.scope(A, "up", "yes")
        for iid in [r["id"] for r in rows]:
            own = self.call(A, rows)
            self.assertIn(iid, own)
            self.assertIn("沒人負責、擱了 3 天", own)
            for line in own.splitlines():
                if iid in line:
                    self.assertIn("問使用者由誰接手", line)
                    self.assertNotIn("只" + "轉告", line)
            self.assertNotIn(iid, self.call(B, rows))
        # ack／重複讀不消除等使用者；下一輪仍列。
        self.assertEqual(self.call(A, rows), self.call(A, rows))
        daily = self.call(B, rows, "--digest")
        self.assertIn("## 沒人負責", daily)
        self.assertNotIn("orphan.human", daily)
        self.assertIn("共 5 件，由 aaaaaaaa 問使用者由誰接手。", daily)
        daily_own = self.call(A, rows, "--digest")
        for row in rows:
            line = next(line for line in daily_own.splitlines() if row["id"] in line)
            self.assertIn("問使用者由誰接手", line)
            self.assertNotIn("只" + "轉告", line)
        deferred = issue("orphan.deferred", labels=["ready-for-human"], defer_until=FUTURE)
        self.assertIn("defer_until " + FUTURE, self.call(A, [deferred], "--digest"))
        deferred["defer_until"] = "2099-01-01T00:00:00Z"
        self.assertNotIn("orphan.deferred", self.call(A, [deferred], "--digest"))
        created = issue("orphan.created", labels=["ready-for-human"], updated_at=None)
        self.assertIn("擱了 10 天", self.call(A, [created]))
        self.scope(A, "up")
        for sid in (A, B):
            for row in rows:
                self.assertIn(row["id"], self.call(sid, rows))

    def test_digest_top_stuck_p0p1(self):
        rows = [issue("orphan.p0", priority=0), issue("orphan.p1", priority=1, status="in_progress"),
                issue("orphan.p2", priority=2), issue("orphan.future", priority=0, defer_until=FUTURE), issue("orphan.expired", priority=1, defer_until=PAST, updated_at="2026-10-30T00:00:00Z"), issue("orphan.closed", priority=0, status="closed"),
                issue("sec.p0", priority=0, defer_until=PAST, updated_at="2026-10-01T00:00:00Z"), issue("up.p1", priority=1, status="deferred", updated_at="2026-10-01T00:00:00Z")]
        self.scope(A, "up !up.ex", "yes")  # 只有 A 負責問沒人負責的；置頂段每個主控都列
        for sid, want, absent in ((A, ["orphan.p0", "up.p1", "orphan.p1", "orphan.expired"], "sec.p0"), (B, ["sec.p0", "orphan.p0", "orphan.p1", "orphan.expired"], "up.p1")):
            top = self.call(sid, rows, "--digest").split("## 重要且卡住", 1)[1].split("\n## ", 1)[0]
            ids = [ln.split("`")[1] for ln in top.splitlines() if "`" in ln]
            self.assertEqual(ids, want, top)  # P0 先；同級舊的先
            self.assertNotIn(absent, top)
            self.assertNotIn("orphan.p2", top)
            self.assertNotIn("orphan.future", top)  # 沒人負責＋未來延後＝不列
            self.assertNotIn("orphan.closed", top)
            self.assertIn("沒人負責、擱了 3 天", top)

    def test_marker_priority_and_inactive_marker(self):
        rows = [issue("up.marked", labels=["ready-for-human"], metadata={"lead_session": B}),
                issue("sec.mine", labels=["ready-for-human"], metadata={"lead_session": A}),
                issue("up.gone", labels=["ready-for-human"], metadata={"lead_session": OLD}),
                issue("up.ex.human", labels=["ready-for-human"])]
        self.scope(B, "sec up.ex", "yes")
        self.scope(OLD, "up", "yes")
        runs.append(OLD, "session_start", uid=os.getuid())
        path = self.root / "runs" / (OLD + ".jsonl")
        old = json.loads(path.read_text()); old["ts"] = "2026-10-19T12:00:00Z"
        path.write_text(json.dumps(old) + "\n")
        a = self.call(A, rows)
        b = self.call(B, rows)
        self.assertNotIn("up.marked", a)
        self.assertIn("sec.mine", a)
        self.assertNotIn("sec.mine", b)
        self.assertIn("up.marked", b)
        self.assertIn("up.gone", a)
        self.assertNotIn("up.gone", b)
        self.assertNotIn("up.ex.human", a)
        self.assertIn("up.ex.human", b)
        # 明確標自己且在 scope 外，也應檢查狀態、列可派。
        row = issue("external.claim", labels=["agent-ready"], metadata={"lead_session": A, "contract_confirmed": "external.claim@2026-10-21", "lane": "fix", "sev": 2, "urg": 2, "cx": "S"})
        self.assertIn("external.claim", self.call(A, [row], "--slots", "1"))
        self.assertNotIn("external.claim", self.call(B, [row], "--slots", "1"))

    def test_selection_and_environment_isolation(self):
        # timer 對子程序注入目前 session 的 scope；不得污染另一主控的範圍／開關。
        os.environ["FALLBACK_SCOPE_ROOTS"] = "sec"
        os.environ["FALLBACK_UNOWNED"] = "yes"
        selected, errors = inbox.selected_sessions(dt.datetime.fromisoformat(NOW), inherit_env=False)
        self.assertFalse(errors)
        self.assertEqual(selected[A][1]["FALLBACK_SCOPE_ROOTS"], "up !up.ex")
        self.assertEqual(selected[B][1]["FALLBACK_UNOWNED"], "")
        for sid, uid, stamp, scope in ((OLD, os.getuid(), "2026-10-19T12:00:00Z", True),
                                      ("different-uid", os.getuid() + 1, NOW, True),
                                      ("missing-scope", os.getuid(), NOW, False)):
            if scope:
                self.scope(sid, "other", "yes")
            runs.append(sid, "session_start", uid=uid)
            path = self.root / "runs" / (sid + ".jsonl")
            row = json.loads(path.read_text()); row["ts"] = stamp
            path.write_text(json.dumps(row) + "\n")
        selected, _ = inbox.selected_sessions(dt.datetime.fromisoformat(NOW), inherit_env=False)
        self.assertEqual(set(selected), {A, B})

    def assert_retired_lead_is_unowned(self):
        # 保留 inbox 紀錄不表示仍能負責；失效 owner 與唯一失效轉告者都不能壓掉提醒。
        self.scope(B, "sec", "yes")
        rows = [issue("up.marked", labels=["ready-for-human"], metadata={"lead_session": B}),
                issue("sec.scoped", labels=["waiting-lead"], defer_until=PAST),
                issue("orphan.human", labels=["ready-for-human"]),
                issue("orphan.late", due_at=PAST), issue("orphan.lead", labels=["waiting-lead"])]
        selected, errors = inbox.selected_sessions(dt.datetime.fromisoformat(NOW), inherit_env=False)
        self.assertFalse(errors)
        self.assertIn(B, selected, "近期紀錄仍須保留給 inbox／resume")
        self.assertFalse(selected[B][0]["active"] and runs.alive(selected[B][0]))
        for switch in ("", "yes"):
            self.scope(A, "up", switch)
            for extra in ((), ("--digest",)):
                with self.subTest(switch=switch, output=extra):
                    out = self.call(A, rows, *extra)
                    for row in rows:
                        self.assertIn(row["id"], out, out)
                    self.assertIn("沒人負責、擱了 3 天", out)
                    marked = next(line for line in out.splitlines() if "up.marked" in line)
                    self.assertNotIn("沒人負責", marked)
                    if extra:
                        self.assertIn("其他主控負責：0 件", out)
                    self.assertEqual(out, self.call(A, rows, *extra), "下一輪仍要列")

    def test_recent_session_end_cannot_own_or_forward(self):
        with mock.patch.object(runs, "now", return_value=NOW):
            runs.append(B, "session_end", uid=os.getuid())
        self.assert_retired_lead_is_unowned()

    def test_dead_process_cannot_own_or_forward(self):
        # 真實的測試子程序正常退出；沿用 runs.alive 的 PID＋啟動時間檢查，不假造存活結果。
        with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE) as process:
            row = dict(uid=os.getuid(), harness_pid=process.pid, harness_pid_start=runs.pid_start(process.pid))
            self.assertTrue(runs.alive(row))
            with mock.patch.object(runs, "now", return_value=NOW):
                runs.append(B, "session_start", **row)
            process.communicate(timeout=10)
        self.assertFalse(runs.alive(row))
        self.assert_retired_lead_is_unowned()

    def test_cross_round_new_due_and_project_once(self):
        human = issue("up.human", issue_type="task", labels=["ready-for-human"])
        future = issue("up.future", issue_type="task", labels=["ready-for-human"], defer_until=FUTURE)
        first = self.call(A, [human, future], preserve=True)
        self.assertIn("up.human", first)
        self.assertIn("⚠ 缺專案欄位", first)
        second = self.call(A, [human, future], preserve=True)
        self.assertNotIn("up.human", second)
        self.assertIn("1 件與上一輪相同", second)
        self.assertNotIn("⚠ 缺專案欄位", second)
        future["defer_until"] = PAST
        new = issue("up.new", issue_type="task", labels=["ready-for-human"])
        third = self.call(A, [human, future, new], preserve=True)
        self.assertIn("up.future", third)
        self.assertIn("up.new", third)
        self.assertIn("⚠ 缺專案欄位", third)
        digest = self.call(A, [human, future, new], "--digest", preserve=True)
        for row in (human, future, new):
            self.assertIn(row["id"], digest)
        self.assertNotIn("up.future", self.call(A, [human, future, new], preserve=True))

    def test_label_resolution_and_fallback(self):
        agents = [{"pane_id": "w1:p1", "workspace_id": "w1", "tab_id": "w1:t1",
                   "agent_session": {"value": A}, "terminal_title": "upgrade-session"}]
        label = inbox.lead_names({A: ({"lead_pane": "w1:p1"}, {})}, agents,
                                   [{"workspace_id": "w1", "label": "stackupgrade"}],
                                   [{"tab_id": "w1:t1", "label": "claude-mainline"}])[A]
        self.assertEqual(label, "stackupgrade／claude-mainline／upgrade-session")
        self.assertNotIn("w1:p1", label)
        self.assertEqual(inbox.lead_names({A: ({}, {})}, [], [], [])[A], A[:8])


if __name__ == "__main__":
    unittest.main()
