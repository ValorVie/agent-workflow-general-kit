"""M1：慢 queue 不占共用鎖；僅使用臨時登記簿、假 queue 與假按鈕。"""
import datetime as dt
import importlib
import json
import os
import select
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import delivery_fixes_selftest as fixtures

dnd, SID = fixtures.dnd, fixtures.SID
inbox = importlib.import_module('inbox')


class Queue(unittest.TestCase):
    reply = fixtures.Delivery.reply
    issued = fixtures.Delivery.issued
    interaction = fixtures.Delivery.interaction
    click = fixtures.Delivery.click
    child = fixtures.Delivery.child
    child_line = fixtures.Delivery.child_line
    finish_child = fixtures.Delivery.finish_child

    def setUp(self):
        fixtures.Delivery.setUp(self)
        def deadline(signum, frame):
            raise AssertionError('M1 自測超過15秒，疑似鎖住外部callback')
        old_handler = signal.signal(signal.SIGALRM, deadline)
        old_timer = signal.setitimer(signal.ITIMER_REAL, 15)
        def restore_alarm():
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old_handler)
            if old_timer[0]: signal.setitimer(signal.ITIMER_REAL, *old_timer)
        self.addCleanup(restore_alarm)
        config = self.base / 'config.json'
        config.write_text(json.dumps(self.c))
        env = patch.dict(os.environ, DND_TEST_CONFIG=str(config))
        env.start(); self.addCleanup(env.stop)

    def accepted(self, task='first'):
        req = self.issued(self.reply().replace('task-1', task))
        self.assertTrue(self.click(req, 'o0')[0])
        return req

    def codex(self):
        sessions = patch.object(dnd.runs, 'sessions', return_value={SID: dict(harness='codex', active=True)})
        alive = patch.object(dnd.runs, 'alive', return_value=True)
        sessions.start(); alive.start()
        self.addCleanup(sessions.stop); self.addCleanup(alive.stop)

    def slow_queue(self, rid):
        return self.child('''import json, dnd
from types import SimpleNamespace
dnd.runs.sessions = lambda *args: {'session-test-0001': dict(harness='codex', active=True)}
dnd.runs.alive = lambda row: True
def queue(command, **kwargs):
    print('queue-start ' + str(kwargs['timeout']), flush=True)
    assert sys.stdin.readline().strip() == 'resume'
    return SimpleNamespace(returncode=0)
dnd.subprocess.run = queue
print(json.dumps(dnd.deliver()), flush=True)
''', rid)

    def state(self):
        return inbox.state(inbox.folder(SID), 'dnd')

    def test_slow_queue_keeps_stop_and_button_event_loop_within_budget(self):
        req = self.accepted(); rid = req['content']['req_id']
        other_req = self.issued(self.reply().replace('task-1', 'second'))
        slow = self.slow_queue(rid)
        self.assertEqual(self.child_line(slow), 'queue-start 20')
        queued_at = time.monotonic()
        stop = self.child('''import json, os, time, dnd
dnd.config = lambda: json.loads(open(os.environ['DND_TEST_CONFIG']).read())
line = '🔴 [05:00] task-lock（緊急回報）｜舊→新｜下一步｜要你：立即處理'
start = time.monotonic()
dnd.stop_reports(dict(session_id='session-test-0001', last_assistant_message=line))
print(time.monotonic() - start, flush=True)
''', rid)
        button = self.child('''import asyncio, json, os, time
from delivery_fixes_selftest import Delivery, dnd, SID
import dnd_bot as bot
f = Delivery(); f.c = json.loads(open(os.environ['DND_TEST_CONFIG']).read())
req = dnd.request(sys.argv[2]); interaction = f.interaction(req)
print('click-start', flush=True)
async def run():
    start = time.monotonic()
    async def pulse():
        await asyncio.sleep(.05)
        print('pulse ' + str(time.monotonic() - start), flush=True)
    probe = asyncio.create_task(pulse())
    accepted = await bot.click(interaction, bot.option_custom_id(req, 'o0'), f.c)
    await probe
    print('accepted ' + str(accepted), flush=True)
asyncio.run(run())
''', other_req['content']['req_id'])
        self.assertEqual(self.child_line(button), 'click-start')
        hook_ok, pulse = True, ''
        try:
            hook_out, hook_err = stop.communicate(timeout=2)
            hook_ok = stop.returncode == 0
        except subprocess.TimeoutExpired:
            hook_ok = False
            stop.kill(); hook_out, hook_err = stop.communicate(timeout=5)
        if select.select([button.stdout], [], [], .3)[0]: pulse = button.stdout.readline().strip()
        report_queued = any(dnd.read(p).get('text', '').startswith('🔴 [05:00] task-lock') for p in (dnd.root() / 'outbox').glob('*.json'))
        remaining = 2.2 - (time.monotonic() - queued_at)
        if remaining > 0: time.sleep(remaining)
        slow_out, slow_err = slow.communicate('resume\n', timeout=10)
        button_out, button_err = button.communicate(timeout=10)
        print(json.dumps(dict(queue_held_seconds=round(time.monotonic() - queued_at, 3),
                              hook_ok=hook_ok, hook_seconds=float(hook_out.strip()) if hook_ok else None,
                              report_queued_before_release=report_queued, event_loop_pulse=pulse), ensure_ascii=False))
        self.assertEqual(slow.returncode, 0, slow_out + slow_err)
        self.assertTrue(hook_ok, hook_out + hook_err)
        self.assertLess(float(hook_out.strip()), 2)
        self.assertTrue(report_queued, '慢 queue 未結束前紅燈就必須進 outbox')
        self.assertTrue(pulse.startswith('pulse '), button_out + button_err)
        self.assertLess(float(pulse.split()[1]), .5)
        self.assertEqual(button.returncode, 0, button_out + button_err)
        self.assertTrue(dnd.committed(dnd.read(dnd.root() / 'decided' / (other_req['content']['req_id'] + '.json'))))

    def test_queue_runs_outside_both_locks_and_does_not_mark_new_seq_sent(self):
        req = self.accepted(); self.codex()
        def queue(command, **kwargs):
            with dnd.locked(blocking=False) as held: self.assertTrue(held, 'queue 不可持 dnd 共用鎖')
            with inbox.locked(SID, blocking=False) as path: self.assertIsNotNone(path, 'queue 不可持 inbox 鎖')
            self.assertFalse(inbox.deliver(SID, 'dnd', 1, 'other', lambda body: self.fail('同一認領不可同時外送')))
            inbox.write(SID, 'dnd', '後來的新事件')
            return subprocess.CompletedProcess(command, 0)
        with patch.object(dnd.subprocess, 'run', side_effect=queue):
            self.assertEqual(dnd.deliver()['delivered'], 1)
        self.assertEqual((self.state()['seq_written'], self.state()['seq_delivered']), (2, 1))
        self.assertEqual(dnd.consume(SID, req['content']['req_id'])['selection'], 'a')

    def test_queue_failure_retries_without_duplicate_local_notice(self):
        req = self.accepted(); rid = req['content']['req_id']; self.codex()
        with patch.object(dnd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            self.assertEqual(dnd.deliver()['failed'], [rid])
        self.assertEqual(self.state()['seq_written'], 1)
        dnd.save(dnd.root() / 'state.json', dict(enabled=False))
        with patch.object(dnd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as queue:
            dnd.maintenance('fallback')
            self.assertEqual(queue.call_count, 1)
        self.assertEqual((self.state()['seq_written'], self.state()['seq_delivered']), (1, 1))
        dnd.consume(SID, rid); inbox.ack(SID, 'dnd', 1)
        self.assertEqual(self.state()['seq_acked'], 1)

    def test_late_queue_result_preserves_newer_delivery_metadata(self):
        self.accepted(); self.codex()
        def queue(command, **kwargs):
            inbox.write(SID, 'dnd', '已由另一入口讀走的新事件')
            with inbox.locked(SID) as path:
                inbox.mark_delivered(path, 'dnd', inbox.state(path, 'dnd'), 'hook')
            return subprocess.CompletedProcess(command, 0)
        with patch.object(dnd.subprocess, 'run', side_effect=queue):
            self.assertEqual(dnd.deliver()['delivered'], 1)
        self.assertEqual((self.state()['seq_delivered'], self.state()['delivered_via']), (2, 'hook'))

    def test_notice_receipt_survives_progress_write_failure(self):
        req = self.accepted(); rid = req['content']['req_id']
        save = dnd.save
        def fail(path, value):
            if path.parent.name == 'deliver-queue' and value.get('notified'):
                raise OSError('synthetic progress failure after inbox write')
            return save(path, value)
        with patch.object(dnd, 'save', side_effect=fail):
            self.assertEqual(dnd.deliver()['failed'], [rid])
        self.assertEqual(self.state()['seq_written'], 1)
        dnd.save(dnd.root() / 'state.json', dict(enabled=False))
        dnd.maintenance('fallback')
        self.assertEqual(self.state()['seq_written'], 1)
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')

    def test_abandoned_claim_expires_and_retries_once(self):
        req = self.accepted(); rid = req['content']['req_id']
        slow = self.slow_queue(rid)
        self.assertEqual(self.child_line(slow), 'queue-start 20')
        claim_path = dnd.root() / 'delivering' / rid
        self.assertTrue(claim_path.is_file(), '外送前要保存可回收認領')
        claim = dnd.read(claim_path)
        self.assertEqual(self.state()['delivery_claim']['until'], claim['until'])
        checker = self.child('import json, dnd\nprint(json.dumps(dnd.deliver()), flush=True)\n', rid)
        try:
            out, err = checker.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            checker.kill(); checker.communicate(timeout=5)
            self.fail('已有外送認領時，另一送達入口不可被queue鎖住')
        self.assertEqual(checker.returncode, 0, err)
        self.assertEqual(json.loads(out)['delivered'], 0)
        slow.kill(); slow.communicate(timeout=5)
        expired = (dt.datetime.now(dnd.runs.UTC) - dt.timedelta(seconds=1)).isoformat()
        claim['until'] = expired; dnd.save(claim_path, claim)
        state = self.state(); state['delivery_claim']['until'] = expired
        inbox.save(inbox.folder(SID), 'dnd', state)
        dnd.save(dnd.root() / 'state.json', dict(enabled=False))
        self.assertTrue(dnd.needs_maintenance())
        self.codex()
        with patch.object(dnd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as queue:
            dnd.maintenance('fallback')
            self.assertEqual(queue.call_count, 1)
        self.assertFalse(claim_path.exists())
        self.assertEqual((self.state()['seq_written'], self.state()['seq_delivered']), (1, 1))
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')

    def test_inbox_text_without_state_is_repaired_without_new_sequence(self):
        req = self.accepted(); rid = req['content']['req_id']
        with patch.object(inbox, 'save', side_effect=OSError('synthetic state write failure')):
            self.assertEqual(dnd.deliver()['failed'], [rid])
        self.assertEqual(self.state()['seq_written'], 0)
        self.assertTrue((inbox.folder(SID) / 'dnd.md').is_file())
        dnd.save(dnd.root() / 'state.json', dict(enabled=False))
        dnd.maintenance('fallback')
        self.assertEqual(self.state()['seq_written'], 1)
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')

    def test_old_owner_cannot_finalize_new_claim(self):
        req = self.accepted(); rid = req['content']['req_id']; self.codex()
        def queue(command, **kwargs):
            path = dnd.root() / 'delivering' / rid
            self.assertTrue(path.is_file())
            claim = dnd.read(path); claim['owner'] = 'new-owner'; dnd.save(path, claim)
            data = self.state(); data['delivery_claim']['owner'] = 'new-owner'
            inbox.save(inbox.folder(SID), 'dnd', data)
            return subprocess.CompletedProcess(command, 0)
        with patch.object(dnd.subprocess, 'run', side_effect=queue):
            self.assertEqual(dnd.deliver()['delivered'], 0)
        claim_path = dnd.root() / 'delivering' / rid
        self.assertTrue(claim_path.is_file(), '舊owner不可刪除或搬走新認領')
        self.assertEqual(dnd.read(claim_path)['owner'], 'new-owner')
        self.assertEqual((self.state().get('delivery_claim') or {}).get('owner'), 'new-owner')
        self.assertEqual(self.state()['seq_delivered'], 0)


if __name__ == '__main__':
    unittest.main()
