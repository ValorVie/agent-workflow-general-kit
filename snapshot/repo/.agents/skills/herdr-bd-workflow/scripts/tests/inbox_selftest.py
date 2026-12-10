"""inbox 去重、ack、選取 session 與範圍的離線檢查。"""
import importlib
import datetime as dt
import os
import sys
import tempfile
import subprocess
import unittest
import contextlib
import io
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
inbox = importlib.import_module("inbox")
runs = inbox.runs
SID = "test-inbox-0001"


class Inbox(unittest.TestCase):
    def test_m4_failed_card_does_not_block_digest(self):
        inbox.write(SID, 'card', 'card', card_id='acme-a')
        inbox.write(SID, 'digest', 'digest')
        sent = []
        def run(args, **kwargs):
            sent.append(args[-1])
            return mock.Mock(returncode=1 if '決策卡已有回覆' in args[-1] else 0)
        with mock.patch.object(runs, 'sessions', return_value={SID: {'active': True}}), \
             mock.patch.object(runs, 'alive', return_value=True), \
             mock.patch.object(inbox.subprocess, 'run', side_effect=run), \
             contextlib.redirect_stderr(io.StringIO()) as error:
            inbox.queue_pending(SID)
        self.assertEqual(len(sent), 2)
        self.assertIn('card', error.getvalue())
        self.assertEqual([r['kind'] for r in inbox.pending(SID, due_only=True)], ['card'])

    def test_m5_hook_mixed_items_share_delivery_state(self):
        inbox.write(SID, 'card', 'card', card_id='acme-a')
        inbox.write(SID, 'fallback', '⚠ fallback')
        wake = importlib.import_module('claude-wake')
        with mock.patch.object(wake, 'reminder', return_value=''), contextlib.redirect_stdout(io.StringIO()) as output:
            runs.context(dict(session_id=SID, hook_event_name='UserPromptSubmit'), 'claude-code')
            self.assertIn('card', output.getvalue())
            self.assertIn('fallback', output.getvalue())
            self.assertEqual(inbox.pending(SID, due_only=True), [])
            self.assertEqual(len(inbox.pending(SID)), 2)
            with contextlib.redirect_stdout(io.StringIO()) as again:
                runs.context(dict(session_id=SID, hook_event_name='UserPromptSubmit'), 'claude-code')
            self.assertNotIn('inbox card', again.getvalue())

    def test_m5_cron_mixed_items_mark_delivered(self):
        inbox.write(SID, 'card', 'card body', card_id='acme-a')
        inbox.write(SID, 'fallback', '⚠ fallback')
        wake = importlib.import_module('claude-wake')
        data = {'job_id': 'job', 'token': 'token', 'identity': ['test'], 'timer_at': runs.now()}
        with mock.patch.object(wake, 'enabled', return_value=True), \
             mock.patch.object(wake, 'locked', return_value=contextlib.nullcontext(True)), \
             mock.patch.object(wake, 'load', return_value=data), mock.patch.object(wake, 'save'), \
             mock.patch.object(wake, 'identity', return_value=['test']), \
             mock.patch.object(wake, 'timer_finished', return_value=True), \
             mock.patch.object(wake, 'reminder', return_value=''), \
             mock.patch.object(runs, 'append'), contextlib.redirect_stdout(io.StringIO()) as output:
            wake.tick(SID, 'token')
        self.assertIn('card body', output.getvalue())
        self.assertIn('fallback', output.getvalue())
        self.assertEqual(inbox.pending(SID, due_only=True), [])
        self.assertEqual(len(inbox.pending(SID)), 2)

    def test_n1_cli_card_only_available_for_ack(self):
        with mock.patch.object(sys, 'argv', ['inbox.py', 'write', '--session', SID, '--kind', 'card']), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            inbox.main()
        self.assertEqual(error.exception.code, 2)

    def test_n3_bad_card_state_does_not_hide_other_items(self):
        item = inbox.write(SID, 'card', 'card', card_id='acme-a')
        inbox.write(SID, 'digest', 'digest')
        Path(item['path'] + '.state.json').write_text('{')
        with contextlib.redirect_stderr(io.StringIO()) as error:
            rows = inbox.pending(SID)
        self.assertIn('digest', [r['kind'] for r in rows])
        self.assertIn(item['seq_written'], error.getvalue())

    def test_n3_failed_write_never_exposes_partial_card(self):
        with mock.patch.object(inbox.os, 'link', side_effect=OSError('injected')):
            with self.assertRaises(OSError):
                inbox.write(SID, 'card', 'body', card_id='acme-a')
        self.assertEqual(inbox.pending(SID), [])
    def test_card_messages_are_independent_and_ack_one(self):
        with mock.patch.object(inbox.dt, 'datetime', wraps=dt.datetime) as clock:
            clock.now.return_value = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
            a = inbox.write(SID, 'card', 'first', card_id='acme-abc')
            b = inbox.write(SID, 'card', 'second', card_id='acme-abc')
        self.assertNotEqual(a['seq_written'], b['seq_written'])
        rows = inbox.pending(SID)
        self.assertEqual(len(rows), 2)
        self.assertEqual({Path(row['path']).read_text().splitlines()[-1] for row in rows}, {'first', 'second'})
        inbox.ack(SID, 'card', a['seq_written'])
        self.assertEqual(len(inbox.pending(SID)), 1)
        self.assertEqual(inbox.pending(SID)[0]['seq_written'], b['seq_written'])
        with self.assertRaises(ValueError):
            inbox.ack(SID, 'card', '../escape')

    def test_card_delivery_claim_and_ack(self):
        item = inbox.write(SID, 'card', 'hello', card_id='acme-a')
        delivered = []
        def send(body):
            delivered.append(body)
            self.assertFalse(inbox.deliver(SID, 'card', item['seq_written'], 'other', lambda _: None))
        self.assertTrue(inbox.deliver(SID, 'card', item['seq_written'], 'test', send))
        self.assertEqual(len(delivered), 1)
        self.assertEqual(inbox.pending(SID, due_only=True), [])
        self.assertEqual(len(inbox.pending(SID)), 1)
        inbox.ack(SID, 'card', item['seq_written'])
        self.assertEqual(inbox.pending(SID), [])
    def test_digest_real_output_and_priority_change_requeues(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            issues = Path(tmp) / 'issues.jsonl'
            def task(iid, date):
                return dict(id=iid, title=iid, status='open', labels=['waiting-lead'],
                            metadata={'gate_when': 'file:/'}, due_at=date,
                            comments=[dict(text='觸發條件：交件', created_at='2026-10-01T00:00:00Z')])
            entries = [task('one', '2026-10-19T00:00:00Z'), task('two', '2026-10-20T00:00:00Z')]
            def render(digest):
                issues.write_text(''.join(json.dumps(x) + '\n' for x in entries))
                args = [sys.executable, str(Path(__file__).parents[1] / 'beads_waiting.py'), '--jsonl', str(issues), '--now', '2026-10-17T12:00:00Z']
                proc = subprocess.Popen(args + (['--digest'] if digest else []), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                output, error = proc.communicate(timeout=10)
                self.assertEqual(proc.returncode, 0, error)
                return output
            sent = []
            fake = mock.Mock(returncode=0)
            with mock.patch.object(runs, 'sessions', return_value={SID: {'active': True}}), \
                 mock.patch.object(runs, 'alive', return_value=True), \
                 mock.patch.object(inbox.subprocess, 'run', side_effect=lambda args, **kw: (sent.append(args[-1]) or fake)):
                body = render(True)
                self.assertIn('- ⚠ 等Lead 已觸發 `one`', body)
                inbox.write(SID, 'digest', body)
                inbox.queue_pending(SID)
                self.assertIn('`one`', sent[-1])
                body = render(False)
                inbox.write(SID, 'fallback', body)
                inbox.queue_pending(SID)
                entries[0]['due_at'], entries[1]['due_at'] = entries[1]['due_at'], entries[0]['due_at']
                inbox.write(SID, 'fallback', render(False))
                inbox.queue_pending(SID)
                self.assertIn('two', sent[-1])
                self.assertEqual(len(sent), 3)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = dict(os.environ)
        os.environ["BACKGROUND_TASK_ROOT"] = self.tmp.name
        runs.root.cache_clear()
        os.environ["HERDR_BIN"] = "/bin/false"
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))
        for sid in (SID, "test-inbox-0002"):
            runs.atomic(runs.root() / "sessions" / sid / "scope.conf", "")

    def test_five_cases(self):
        self.assertEqual(inbox.write(SID, "fallback", "ok")["seq_written"], 0)
        a = inbox.write(SID, "fallback", "⚠ A [12:14] 經過 15 分鐘")
        self.assertEqual(a["seq_written"], 1)
        a = inbox.write(SID, "fallback", "⚠ A [12:44] 經過 45 分鐘")
        self.assertEqual(a["seq_written"], 1)
        a = inbox.write(SID, "fallback", "⚠ B")
        self.assertEqual(a["seq_written"], 2)
        with self.assertRaises(ValueError):
            inbox.ack(SID, "fallback", 1)
        inbox.ack(SID, "fallback", 2)
        self.assertEqual(inbox.state(inbox.folder(SID), "fallback")["seq_acked"], 2)
        self.assertEqual(inbox.pending(SID), [])
        self.assertTrue((inbox.folder(SID) / "done/2-fallback.md").exists())
        self.assertEqual(inbox.write(SID, "fallback", "⚠ B")["seq_written"], 3)
        inbox.write(SID, "fallback", "ok")
        self.assertFalse((inbox.folder(SID) / "fallback.md").exists())
        self.assertEqual(inbox.write(SID, "fallback", "⚠ B")["seq_written"], 4)
        a = inbox.write(SID, "digest", "one")
        self.assertEqual(inbox.write(SID, "digest", "two"), a)
        self.assertNotIn("two", (inbox.folder(SID) / "digest.md").read_text())

    def test_two_digest_slots(self):
        with mock.patch.object(inbox.dt, "datetime", wraps=dt.datetime) as clock:
            clock.now.return_value = dt.datetime(2026, 10, 30, 9, 1)
            morning = inbox.write(SID, "digest", "morning")
            self.assertEqual(morning["seq_written"], 2026103009)
            self.assertEqual(inbox.write(SID, "digest", "duplicate"), morning)
            clock.now.return_value = dt.datetime(2026, 10, 30, 16, 1)
            evening = inbox.write(SID, "digest", "evening")
            self.assertEqual(evening["seq_written"], 2026103016)
            self.assertIn("evening", (inbox.folder(SID) / "digest.md").read_text())

    def test_pane_warning_glyph_does_not_send_fallback(self):
        body = ("ok               w4:p86  k26a-job-review  codex  done  監看=no  派工中=no  ? for shortcut  ⚠ 1 · f2\n"
                "ok               w4:p87  other-review     codex  done  監看=no  派工中=other  ⚠ 2 warnings\n"
                "同時在跑            working＋blocked 0／上限 10\n")
        self.assertEqual(inbox.warning_hash(body), inbox.warning_hash("ok"))
        self.assertEqual(inbox.write(SID, "fallback", body)["seq_written"], 0)
        self.assertEqual(inbox.pending(SID), [])
        self.assertFalse((inbox.folder(SID) / "fallback.md").exists())
        sent = []
        self.assertFalse(inbox.deliver(SID, "fallback", 1, "waiter", sent.append))
        self.assertEqual(sent, [])
        inbox.write(SID, "fallback", "⚠ 停手沒人接    w4:p86")
        inbox.write(SID, "fallback", body)
        self.assertFalse((inbox.folder(SID) / "fallback.md").exists())
        self.assertEqual(inbox.pending(SID), [])

    def test_warning_status_column_and_continuations(self):
        body = ("⚠ 停手沒人接    w4:p86  review  codex  done  監看=no  派工中=yes  ⚠ 1 · f2\n"
                "⚠ 等Lead 已觸發 acme-arch-test  觸發條件：讀報告\n"
                "  acme-arch-test.1  摘錄裡也有 ⚠\n"
                "⚠ 監控沒在跑：session/test\n"
                "  命令：run-test\n"
                "ok               w4:p87  other-review  codex  done  ⚠ 2 warnings\n")
        digest, count = inbox.warning_hash(body)
        self.assertEqual(count, 3)
        result = inbox.write(SID, "fallback", body)
        self.assertEqual(result["warn_count"], 3)
        self.assertIn("acme-arch-test", result["first_warning"])
        self.assertEqual(inbox.warning_hash(body.replace("⚠ 2 warnings", "⚠ 3 warnings")), (digest, count))
        changed, changed_count = inbox.warning_hash(body.replace("acme-arch-test.1", "acme-arch-test.2"))
        self.assertNotEqual(changed, digest)
        self.assertEqual(changed_count, count)

    def test_sessions_delivery_and_heartbeat(self):
        inbox.write(SID, "fallback", "⚠ one")
        inbox.write("test-inbox-0002", "fallback", "⚠ two")
        self.assertNotIn("two", (inbox.folder(SID) / "fallback.md").read_text())
        sent = []
        self.assertTrue(inbox.deliver(SID, "fallback", 1, "waiter", sent.append))
        self.assertFalse(inbox.deliver(SID, "fallback", 1, "waiter", sent.append))
        self.assertEqual(len(sent), 1)
        self.assertEqual(inbox.pending(SID, True), [])
        self.assertEqual(len(inbox.pending(SID)), 1)
        self.assertFalse(inbox.timer_ok())
        runs.atomic(inbox.heartbeat(), runs.now())
        self.assertTrue(inbox.timer_ok())
        self.assertTrue(inbox.overlap(["a"], ["a.b"]))
        self.assertFalse(inbox.overlap(["a", "!a.b"], ["a.b.c"]))

    def test_backup_does_not_refresh_timer_heartbeat(self):
        inbox.tick("fallback", backup=True)
        self.assertFalse((inbox.heartbeat()).exists())
        self.assertTrue((inbox.heartbeat(backup=True)).exists())
        runs.atomic(inbox.heartbeat(), runs.now())
        before = (inbox.heartbeat(backup=True)).read_text()
        inbox.tick("fallback", backup=True)
        self.assertEqual((inbox.heartbeat(backup=True)).read_text(), before)

    def test_tick_uid_scope_overlap(self):
        fake = runs.root() / "status.sh"
        fake.write_text('printf "⚠ fake\\n"\n')
        os.environ["FALLBACK_STATUS_BIN"] = str(fake)
        herdr = runs.root() / "herdr"
        herdr.write_text('#!/bin/sh\nprintf \'{"result":{"agents":[]}}\\n\'\n')
        herdr.chmod(0o755)
        os.environ["HERDR_BIN"] = str(herdr)
        for sid, uid in [(SID, os.getuid()), ("test-inbox-0002", os.getuid()), ("test-inbox-0003", os.getuid() + 1)]:
            scope = runs.root() / "sessions" / sid / "scope.conf"
            runs.atomic(scope, 'FALLBACK_SCOPE_ROOTS="acme-arch-zrbw"\n')
            runs.append(sid, "session_start", uid=uid, harness="claude-code")
        inbox.tick("fallback")
        self.assertIn("主控範圍重疊", (inbox.folder(SID) / "fallback.md").read_text())
        self.assertFalse(inbox.folder("test-inbox-0003").exists())
        self.assertTrue(inbox.timer_ok())


if __name__ == "__main__":
    unittest.main()
