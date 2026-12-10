"""N1～N3：真正 CLI、升級鏈與雙程序送達；全部資料在臨時登記簿。"""
import datetime as dt
import importlib
import json
import os
import select
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import notify_fixes_selftest as fixtures

dnd, SID = fixtures.dnd, fixtures.SID


class Delivery(unittest.TestCase):
    setUp = fixtures.Fixes.setUp
    reply = fixtures.Fixes.reply
    issued = fixtures.Fixes.issued
    interaction = fixtures.Fixes.interaction
    click = fixtures.Fixes.click
    approve = fixtures.Fixes.approve
    deadline_request = fixtures.Fixes.deadline_request
    fail_cancel = fixtures.Fixes.fail_cancel
    off = fixtures.Fixes.off
    inbox_text = fixtures.Fixes.inbox_text

    def pending_backlog(self):
        return [dnd.read(p) for p in (dnd.root() / 'items' / SID).glob('*.json') if dnd.read(p).get('kind') == 'backlog']

    def test_real_cli_delivers_in_normal_and_expired_modes(self):
        for mode in ('normal', 'expired'):
            with self.subTest(mode=mode):
                dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='notify', lead_session=SID))
                req = self.issued(self.reply().replace('task-1', mode)); rid = req['content']['req_id']
                self.assertTrue(self.click(req, 'o0')[0])
                s = dnd.state()
                if mode == 'normal': s.update(enabled=False, mode='normal')
                else: s['until'] = (dt.datetime.now(dnd.runs.UTC) - dt.timedelta(seconds=1)).isoformat()
                dnd.save(dnd.root() / 'state.json', s)
                for command in ('health', 'summary'):
                    p = subprocess.run([sys.executable, dnd.__file__, command], capture_output=True, text=True, timeout=15)
                    self.assertEqual((p.returncode, p.stdout), (0, ''))
                p = subprocess.run([sys.executable, dnd.__file__, 'deliver'], capture_output=True, text=True, timeout=15)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertTrue(p.stdout.strip(), 'CLI 不得成功返回卻跳過送達')
                self.assertEqual(json.loads(p.stdout)['delivered'], 1)
                self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
                self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')

    def test_original_committed_decision_resolves_failed_upgrade_backlog(self):
        for decision in ('approve', 'reject'):
            with self.subTest(decision=decision):
                dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='notify', lead_session=SID))
                at, old = self.deadline_request(); rid = old['content']['req_id']
                with self.fail_cancel(rid): dnd.escalate_requests(at=at)
                action = 'a' if decision == 'approve' else 'r'
                self.assertTrue(fixtures.asyncio.run(fixtures.bot.click(self.interaction(old), fixtures.bot.custom_id(old, action), self.c)))
                dnd.deliver(); self.assertEqual(dnd.consume(SID, rid)['decision'], decision)
                dnd.escalate_requests(at=at)
                self.off()
                self.assertEqual(self.pending_backlog(), [])

    def test_unresolved_upgrade_chain_returns_one_item(self):
        at, old = self.deadline_request(); old_id = old['content']['req_id']
        dnd.escalate_requests(at=at)
        red_id = dnd.read(dnd.root() / 'escalated' / (old_id + '.json'))['req_id']
        self.off()
        pending = self.pending_backlog()
        self.assertEqual(len(pending), 1, '同一升級鏈只能交回一項待決')
        self.assertEqual(pending[0]['original_req_id'], old_id)
        self.assertEqual(dnd.consume(SID, pending[0]['req_id'])['kind'], 'backlog')
        self.assertTrue((dnd.root() / 'requests' / (red_id + '.json')).exists())

    def test_partially_moved_chain_does_not_create_another_pending_item(self):
        at, old = self.deadline_request(); old_id = old['content']['req_id']
        dnd.escalate_requests(at=at)
        red_id = dnd.read(dnd.root() / 'escalated' / (old_id + '.json'))['req_id']
        self.off()
        original_items = [item['req_id'] for item in self.pending_backlog()]
        inbox = importlib.import_module('inbox')
        seq = inbox.state(inbox.folder(SID), 'dnd')['seq_written']
        # 搬移階段中斷的合法快照：原件已搬走，新件還在 backlog。
        (dnd.root() / 'backlog-done' / (red_id + '.json')).rename(dnd.root() / 'backlog' / (red_id + '.json'))
        self.off()
        self.assertEqual([item['req_id'] for item in self.pending_backlog()], original_items)
        self.assertEqual(inbox.state(inbox.folder(SID), 'dnd')['seq_written'], seq)

    def test_committed_successor_resolves_whole_chain(self):
        at, old = self.deadline_request(); old_id = old['content']['req_id']
        dnd.escalate_requests(at=at)
        red_id = dnd.read(dnd.root() / 'escalated' / (old_id + '.json'))['req_id']
        self.assertTrue(self.approve(dnd.request(red_id)))
        dnd.deliver(); dnd.consume(SID, red_id)
        self.off()
        self.assertEqual(self.pending_backlog(), [])

    def test_committed_original_resolves_only_successor_backlog(self):
        at, old, red = fixtures.Fixes.prepared_successor(self)
        self.assertTrue(self.approve(old))
        dnd.deliver(); dnd.consume(SID, old['content']['req_id'])
        dnd.defer_request(red)
        self.off()
        self.assertEqual(self.pending_backlog(), [])

    def test_uncommitted_choice_keeps_one_chain_pending_for_review(self):
        at, old = self.deadline_request(); old_id = old['content']['req_id']
        dnd.escalate_requests(at=at)
        red_id = dnd.read(dnd.root() / 'escalated' / (old_id + '.json'))['req_id']
        with patch.object(fixtures.bot, 'journal', side_effect=OSError('synthetic audit failure')):
            self.assertFalse(self.approve(dnd.request(red_id)))
        self.off()
        pending = self.pending_backlog()
        self.assertEqual(len(pending), 1)
        self.assertIn(red_id, pending[0]['text'])
        self.assertIn('未提交', pending[0]['text'])
        self.assertFalse(dnd.committed(dnd.read(dnd.root() / 'decided' / (red_id + '.json'))))

    def child(self, body, rid):
        base = str(Path(dnd.__file__).parent)
        code = 'import sys\nsys.path[:0] = [sys.argv[1], sys.argv[1] + "/tests"]\n' + body
        p = subprocess.Popen([sys.executable, '-u', '-c', code, base, rid], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=os.environ.copy())
        self.addCleanup(self.finish_child, p)
        return p

    def finish_child(self, p):
        if p.poll() is None:
            p.kill(); p.communicate(timeout=10)
        for stream in (p.stdin, p.stdout, p.stderr):
            if stream and not stream.closed: stream.close()

    def child_line(self, p):
        self.assertTrue(select.select([p.stdout], [], [], 10)[0], '子程序必須到達可控制交錯的位置')
        return p.stdout.readline().strip()

    def test_two_process_turn_off_delivery_and_consume_do_not_resurrect(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        slow = self.child('''import dnd
save = dnd.save
def pause(path, value):
    if path.name == sys.argv[2] + '.json' and path.parent.parent.name == 'items':
        print('before-item', flush=True)
        assert sys.stdin.readline().strip() == 'resume'
    return save(path, value)
dnd.save = pause
print(dnd.deliver(), flush=True)
''', rid)
        self.assertEqual(self.child_line(slow), 'before-item')
        other = self.child('''from notify_fixes_selftest import Fixes, dnd, SID
import inbox
dnd.config = lambda: {'discord': {'user_id': '123'}}
f = Fixes()
print('off-start', flush=True)
f.off()
result = dnd.consume(SID, sys.argv[2])
state = inbox.state(inbox.folder(SID), 'dnd')
inbox.ack(SID, 'dnd', state['seq_written'])
print(result['decision'], flush=True)
''', rid)
        self.assertEqual(self.child_line(other), 'off-start')
        try:
            other.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            pass  # 正確實作讓第二程序等待同一把鎖。
        slow_out, slow_err = slow.communicate('resume\n', timeout=15)
        other_out, other_err = other.communicate(timeout=15)
        self.assertEqual(slow.returncode, 0, slow_out + slow_err)
        self.assertEqual(other.returncode, 0, other_out + other_err)
        item = dnd.root() / 'items' / SID / (rid + '.json')
        self.assertFalse(item.exists(), '已 consume 的決定不得重新出現在待處理目錄')
        self.assertTrue((item.parent / 'done' / item.name).is_file())
        inbox = importlib.import_module('inbox')
        state = inbox.state(inbox.folder(SID), 'dnd')
        self.assertEqual((state['seq_written'], state['seq_acked']), (1, 1))
        self.assertFalse((dnd.root() / 'failed' / rid).exists())
        with self.assertRaises(ValueError): dnd.consume(SID, rid)

    def test_done_request_with_late_trigger_does_not_notify_again(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        dnd.deliver(); dnd.consume(SID, rid)
        dnd.save(dnd.root() / 'deliver-queue' / rid, {})
        dnd.deliver()
        self.assertFalse((dnd.root() / 'items' / SID / (rid + '.json')).exists())
        inbox = importlib.import_module('inbox')
        self.assertEqual(inbox.state(inbox.folder(SID), 'dnd')['seq_written'], 1)
        self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())

    def test_other_process_cleared_trigger_before_claim_is_skipped(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        slow = self.child('''import contextlib, json, dnd
locked, calls = dnd.locked, 0
@contextlib.contextmanager
def pause(*args, **kwargs):
    global calls
    calls += 1
    if calls == 2:
        print('before-claim', flush=True)
        assert sys.stdin.readline().strip() == 'resume'
    with locked(*args, **kwargs) as held:
        yield held
dnd.locked = pause
print(json.dumps(dnd.deliver()), flush=True)
''', rid)
        self.assertEqual(self.child_line(slow), 'before-claim')
        dnd.deliver(); dnd.consume(SID, rid)
        out, err = slow.communicate('resume\n', timeout=15)
        self.assertEqual(slow.returncode, 0, out + err)
        self.assertEqual(json.loads(out)['delivered'], 0)
        self.assertFalse((dnd.root() / 'failed' / rid).exists())
        self.assertFalse((dnd.root() / 'items' / SID / (rid + '.json')).exists())

    def test_consume_waits_until_inbox_write_finishes(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        slow = self.child('''import dnd
notify = dnd.notify
def pause(sid):
    print('before-notify', flush=True)
    assert sys.stdin.readline().strip() == 'resume'
    return notify(sid)
dnd.notify = pause
print(dnd.deliver(), flush=True)
''', rid)
        self.assertEqual(self.child_line(slow), 'before-notify')
        other = self.child('''import dnd, inbox
sid = dnd.request(sys.argv[2])['content']['session']
print('consume-start', flush=True)
dnd.consume(sid, sys.argv[2])
inbox.ack(sid, 'dnd', inbox.state(inbox.folder(sid), 'dnd')['seq_written'])
''', rid)
        self.assertEqual(self.child_line(other), 'consume-start')
        finished_early = False
        try:
            other.wait(timeout=0.25)
            finished_early = True
        except subprocess.TimeoutExpired:
            pass
        out, err = slow.communicate('resume\n', timeout=15)
        other_out, other_err = other.communicate(timeout=15)
        self.assertEqual(slow.returncode, 0, out + err)
        self.assertEqual(other.returncode, 0, other_out + other_err)
        self.assertFalse(finished_early, 'consume 必須等送達與 inbox 寫入完成')
        inbox = importlib.import_module('inbox')
        state = inbox.state(inbox.folder(SID), 'dnd')
        self.assertEqual((state['seq_written'], state['seq_acked']), (1, 1))


if __name__ == '__main__':
    unittest.main()
