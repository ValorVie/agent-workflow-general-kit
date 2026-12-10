"""送達離線檢查：假 codex、真本機等待程序，不碰現役主控。"""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
inbox = importlib.import_module("inbox")
runs = inbox.runs
SID = "test-delivery-0001"
WAITER = str(Path(__file__).resolve().parents[1] / "inbox-wait.py")


class Delivery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = dict(os.environ)
        os.environ["BACKGROUND_TASK_ROOT"] = self.tmp.name
        runs.root.cache_clear()
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))
        runs.atomic(runs.root() / "sessions" / SID / "scope.conf", "FALLBACK_WAKE_MIN_GAP_MIN=0\nFALLBACK_KEEPWARM_MIN=\n")
        runs.atomic(inbox.heartbeat(), runs.now())

    def spawn(self):
        p = subprocess.Popen([sys.executable, WAITER, "--poll-seconds", "0.05"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p.stdin.write(json.dumps({'session_id': SID, 'hook_event_name': 'Stop'})); p.stdin.close(); p.stdin = None
        self.addCleanup(lambda: (p.terminate(), p.wait()) if p.poll() is None else None)
        return p

    def test_wait_and_lock_atomic_staging(self):
        p = self.spawn()
        import fcntl
        deadline = time.monotonic() + 3
        locked = False
        while time.monotonic() < deadline:
            path = inbox.folder(SID) / "waiter.lock"
            if path.exists():
                with path.open("a") as f:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        locked = True
                        break
            time.sleep(0.01)
        self.assertTrue(locked)
        q = self.spawn()
        out, err = p.communicate(timeout=2)
        self.assertEqual(p.returncode, 0, err)
        (inbox.folder(SID) / ".writing-half").write_text("⚠ half")
        time.sleep(0.15)
        self.assertIsNone(q.poll())
        inbox.write(SID, "fallback", "⚠ real")
        out, err = q.communicate(timeout=3)
        self.assertEqual(q.returncode, 2, err)
        self.assertIn("⚠ real", err)
        self.assertNotIn("half", err)
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 0)
        inbox.ack(SID, "fallback", 1)
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 1)

    def test_codex_not_alive_and_no_duplicate(self):
        fake = runs.root() / "codex"
        log = runs.root() / "queue.log"
        fake.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$QUEUE_LOG"\n')
        fake.chmod(0o775)
        os.environ.update(CODEX_BIN=str(fake), QUEUE_LOG=str(log))
        inbox.write(SID, "fallback", "⚠ queued")
        inbox.queue_pending(SID)
        self.assertFalse(log.exists())
        runs.append(SID, "session_start", uid=os.getuid(), harness="codex")
        inbox.queue_pending(SID)
        inbox.queue_pending(SID)
        self.assertEqual(len(log.read_text().splitlines()), 1)
        self.assertIn("[自動排程，不是使用者訊息]", log.read_text())
        runs.append(SID, "session_end")
        inbox.write(SID, "fallback", "⚠ changed")
        inbox.queue_pending(SID)
        self.assertEqual(len(log.read_text().splitlines()), 1)
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_delivered"], 1)


if __name__ == "__main__":
    unittest.main()
