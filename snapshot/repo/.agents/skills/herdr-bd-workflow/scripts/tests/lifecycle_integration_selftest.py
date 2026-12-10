"""子代理兜底計數與 session inbox 接手的端到端離線檢查。"""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
inbox = importlib.import_module("inbox")
runs = inbox.runs
SID = "test-integration-0001"


class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = dict(os.environ)
        os.environ["BACKGROUND_TASK_ROOT"] = self.tmp.name
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))

    def test_adopt_inbox_ack_and_scope(self):
        runs.atomic(runs.root() / "sessions" / SID / "scope.conf", 'FALLBACK_SCOPE_ROOTS="acme-arch-zrbw"\n')
        inbox.write(SID, "fallback", "⚠ pending")
        new = "test-integration-0002"
        p = subprocess.run([sys.executable, str(SCRIPTS / "background-task.py"), "adopt", "--from", SID, "--session", new], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((runs.root() / "sessions" / new / "scope.conf").is_file())
        item = inbox.pending(new)[0]
        self.assertIn("--session " + new, Path(item["path"]).read_text().splitlines()[5])
        self.assertFalse(inbox.folder(SID).exists())
        inbox.ack(new, "fallback", item["seq_written"])
        self.assertEqual(inbox.pending(new), [])

    def test_adopt_refuses_active_waiter_and_scope_collision(self):
        import fcntl
        runs.atomic(runs.root() / "sessions" / SID / "scope.conf", "old")
        inbox.write(SID, "fallback", "⚠ pending")
        new = "test-integration-0002"
        cmd = [sys.executable, str(SCRIPTS / "background-task.py"), "adopt", "--from", SID, "--session", new]
        with (inbox.folder(SID) / "waiter.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            p = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("正在使用", p.stderr)
            self.assertTrue(inbox.folder(SID).exists())
        runs.atomic(runs.root() / "sessions" / new / "scope.conf", "new")
        p = subprocess.run(cmd, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("scope.conf", p.stderr)
        self.assertTrue(inbox.folder(SID).exists())
        self.assertFalse((runs.root() / "sessions" / SID / "HANDOFF.md").exists())

    def test_subagent_counts_and_prevents_redispatch(self):
        fake = runs.root() / "herdr"
        fake.write_text('#!/bin/sh\nprintf \'%s\\n\' \'{"result":{"agents":[]}}\'\n')
        fake.chmod(0o775)
        issues = runs.root() / "issues.jsonl"
        issues.write_text(json.dumps(dict(id="acme-arch-zrbw", title="test", status="open", issue_type="task", labels=["agent-ready", "proj:agents"],
             metadata=dict(contract_confirmed="acme-arch-zrbw@2026-10-20", origin="test", milestone="常態"))) + "\n")
        runs.atomic(runs.root() / "sessions" / SID / "scope.conf", 'FALLBACK_SCOPE_ROOTS="acme-arch-zrbw"\nFALLBACK_WORKING_CAP=1\n')
        runs.append(SID, "run_start", run_id="child", kind="subagent", marker="lens-run", task_ids=["acme-arch-zrbw"])
        env = dict(os.environ, HERDR_BIN=str(fake), FALLBACK_BEADS_JSONL=str(issues), FALLBACK_FRESH_EXPORT="0")
        p = subprocess.run(["bash", str(SCRIPTS / "herdr-agents-status.sh"), "--session", SID], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("working＋blocked 1／上限 1", p.stdout)
        self.assertNotIn("有空位可派", p.stdout)
        self.assertNotIn("⚠ 狀態不明", p.stdout)


if __name__ == "__main__":
    unittest.main()
