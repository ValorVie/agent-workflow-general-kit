"""三種模式的離線契約；外部送達使用替身，不讀現役設定。"""
import asyncio
import datetime as dt
import importlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dnd
import dnd_selftest as fixtures
SID, OTHER = fixtures.SID, fixtures.OTHER


class Modes(unittest.TestCase):
    setUp = fixtures.Dnd.setUp
    asked = fixtures.Dnd.asked

    def mode(self, value):
        dnd.save(dnd.root() / 'state.json', dict(enabled=value != 'normal', mode=value,
                 lead_session=SID, lead_name='lead', since=dnd.runs.now(),
                 until=(dt.datetime.now(dnd.runs.UTC) + dt.timedelta(hours=8)).isoformat()))

    def test_matrix_and_default_approval_level(self):
        for mode, expected in [('normal', []), ('notify', ['yellow', 'red']), ('dnd', ['red'])]:
            self.mode(mode)
            self.assertEqual([level for level in ('green', 'yellow', 'red') if dnd.should_push(level)], expected)
        self.mode('notify')
        data = dict(self.data); data.pop('level')
        rid = dnd.ask(SID, data)['req_id']
        self.assertEqual(dnd.request(rid)['content']['level'], 'yellow')

    def test_dnd_yellow_retained_then_flushed_once_to_origin_inbox(self):
        self.mode('dnd')
        rid = self.asked()
        self.assertFalse((dnd.root() / 'outbox' / (rid + '.json')).exists())
        self.assertTrue((dnd.root() / 'backlog' / (rid + '.json')).exists())
        self.assertEqual(len(dnd.pending_requests(SID)), 1)
        with patch.object(dnd, 'control'):
            dnd.turn_off(SimpleNamespace(session=SID))
            dnd.turn_off(SimpleNamespace(session=SID))
        inbox = importlib.import_module('inbox')
        text = (inbox.folder(SID) / 'dnd.md').read_text()
        for value in (rid, SID, self.data['context'], '累積清單'):
            self.assertIn(value, text)
        self.assertTrue(inbox.eligible(SID, 'dnd'))
        self.assertEqual(inbox.state(inbox.folder(SID), 'dnd')['seq_written'], 1)
        item_id = dnd.read(dnd.root() / 'backlog-done' / (rid + '.json'))['req_id']
        self.assertEqual(dnd.consume(SID, item_id)['kind'], 'backlog')

    def test_notify_expiry_is_pending_work_not_rejection(self):
        self.mode('notify')
        rid = self.asked()
        expiry = dnd.runs.stamp(dnd.request(rid)['content']['expires_at'])
        dnd.expire_requests(at=expiry)
        self.assertTrue((dnd.root() / 'backlog' / (rid + '.json')).exists())
        self.assertEqual(dnd.read(dnd.root() / 'decided' / (rid + '.json'))['decision'], 'expire')
        dnd.deliver()
        dnd.consume(SID, rid)
        with patch.object(dnd, 'control'):
            dnd.turn_off(SimpleNamespace(session=SID))
        self.assertIn(rid, (importlib.import_module('inbox').folder(SID) / 'dnd.md').read_text())
        item_id = dnd.read(dnd.root() / 'backlog-done' / (rid + '.json'))['req_id']
        self.assertEqual(dnd.consume(SID, item_id)['original_req_id'], rid)

    def test_backlog_returns_to_each_sending_session(self):
        self.mode('dnd')
        with patch.object(dnd, 'source', return_value=('codex-aux', True)):
            rid = dnd.ask(OTHER, self.data)['req_id']
        with patch.object(dnd, 'control'):
            dnd.turn_off(SimpleNamespace(session=SID))
        inbox = importlib.import_module('inbox')
        text = (inbox.folder(OTHER) / 'dnd.md').read_text()
        self.assertIn(OTHER, text)
        self.assertIn(rid, text)
        self.assertFalse((inbox.folder(SID) / 'dnd.md').exists())

    def test_deadline_escalation_immutable_and_once_even_in_dnd(self):
        self.c['timeouts']['yellow_minutes'] = 1
        for mode in ('notify', 'dnd'):
            self.mode(mode)
            at = dt.datetime.now(dnd.runs.UTC)
            deadline = at + dt.timedelta(hours=3)
            rid = dnd.ask(SID, dict(self.data, title=mode, deadline=deadline.isoformat()), at=at)['req_id']
            original = (dnd.root() / 'requests' / (rid + '.json')).read_bytes()
            dnd.expire_requests(at=at + dt.timedelta(minutes=2))
            dnd.escalate_requests(at=deadline - dt.timedelta(minutes=61))
            self.assertFalse((dnd.root() / 'escalated' / (rid + '.json')).exists())
            dnd.escalate_requests(at=deadline - dt.timedelta(minutes=60))
            link = dnd.read(dnd.root() / 'escalated' / (rid + '.json'))
            red = dnd.request(link['req_id'])
            self.assertEqual(red['content']['level'], 'red')
            self.assertEqual(red['original_req_id'], rid)
            self.assertTrue((dnd.root() / 'outbox' / (link['req_id'] + '.json')).exists())
            self.assertEqual((dnd.root() / 'requests' / (rid + '.json')).read_bytes(), original)
            issued = dnd.root() / 'issued' / (SID + '.jsonl')
            issued_before = issued.read_bytes()
            with patch.object(dnd, 'issue_request', wraps=dnd.issue_request) as issue:
                dnd.escalate_requests(at=deadline - dt.timedelta(minutes=1))
            issue.assert_not_called()
            self.assertEqual(dnd.read(dnd.root() / 'escalated' / (rid + '.json')), link)
            self.assertEqual(issued.read_bytes(), issued_before)

    def test_reports_stop_last_reply_only_dedupe_and_no_buttons(self):
        self.mode('notify')
        hook = importlib.import_module('agent-runs')
        line = '🟡 [01:23] task-1（測試：需要選擇）｜舊→新｜下一步｜要你：決定'
        transcript = self.base / 'transcript.jsonl'
        transcript.write_text(json.dumps(dict(type='assistant', message=dict(content=[dict(type='text', text='🔴 [01:22] 舊訊息')])), ensure_ascii=False) + '\n')
        payload = dict(session_id=SID, hook_event_name='Stop', last_assistant_message='說明\n' + line + '\n🟢 [01:23] 完成\n🔴 沒有時間', transcript_path=str(transcript))
        with patch.object(hook, 'context'), patch.object(hook, 'harness_pid', return_value=None):
            hook.hook(payload, 'claude-code')
            hook.hook(payload, 'claude-code')
        entries = [dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['kind'], 'notification')
        self.assertEqual(entries[0]['text'], line)
        self.assertNotIn('req_id', entries[0])
        self.assertEqual(sum(row.get('event') == 'report-line' for row in dnd.rows('log')), 2)
        self.assertEqual(dnd.report_lines(SID, '🔴 沒有時間'), dict(notifications=0))
        self.mode('dnd')
        dnd.report_lines(SID, line + '二\n🔴 [01:24] task-2（緊急）｜舊→新｜下一步｜要你：立即處理')
        self.assertEqual(len(list((dnd.root() / 'backlog').glob('*.json'))), 1)
        with patch.object(dnd, 'control'):
            dnd.turn_off(SimpleNamespace(session=SID))
        self.assertIn(line + '二', (importlib.import_module('inbox').folder(SID) / 'dnd.md').read_text())

    def test_mode_expiry_is_processed_before_new_work(self):
        self.mode('notify')
        rid = self.asked()
        s = dnd.state(); s['until'] = (dt.datetime.now(dnd.runs.UTC) - dt.timedelta(seconds=1)).isoformat()
        dnd.save(dnd.root() / 'state.json', s)
        with patch.object(dnd, 'control'):
            dnd.maintenance('fallback')
        self.assertEqual(dnd.mode(), 'normal')
        self.assertFalse(dnd.enabled())
        self.assertIn(rid, (importlib.import_module('inbox').folder(SID) / 'dnd.md').read_text())

    def worker_matrix(self, mode, expected, buttons):
        import dnd_bot as bot
        self.mode(mode)
        for emoji in ('🟢', '🟡', '🔴'):
            dnd.report_lines(SID, emoji + ' [01:23] task-1（離線核對）｜舊→新｜下一步｜要你：處理')
        dnd.ask(SID, self.data)
        dnd.ask(SID, dict(self.data, level='red', reason='window_blocker'))
        dnd.ask(SID, dict(self.data, level='red', reason='system_down', terminal_only=True))
        channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=11, channel=SimpleNamespace(id=789))))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        calls = channel.send.await_args_list
        self.assertEqual(len(calls), expected)
        self.assertEqual(sum(bool(call.kwargs.get('view')) for call in calls), buttons)
        self.assertFalse(any('🟢' in call.args[0] for call in calls))
        self.assertEqual(list((dnd.root() / 'sending').glob('*.json')), [])

    def test_worker_normal_zero_pushes(self):
        self.worker_matrix('normal', 0, 0)

    def test_worker_notify_five_pushes_four_button_sets(self):
        self.worker_matrix('notify', 5, 4)

    def test_worker_dnd_three_red_pushes_two_button_sets(self):
        self.worker_matrix('dnd', 3, 2)

    def test_report_only_last_payload_and_manual_cli(self):
        self.mode('notify')
        line = '🟡 [01:23] task-1（手動）｜舊→新｜下一步｜要你：處理'
        with patch.object(sys, 'stdin', __import__('io').StringIO(line)), patch.object(sys, 'argv', ['dnd.py', 'report-lines', '--session', SID]):
            dnd.main()
        dnd.stop_reports(dict(session_id=SID, transcript_path='/does-not-exist'))
        dnd.stop_reports(dict(session_id=SID, agent_id='child', last_assistant_message=line + '子代理'))
        self.assertEqual(len(list((dnd.root() / 'outbox').glob('*.json'))), 1)

    def test_mode_requires_future_until_and_old_on_means_dnd(self):
        self.mode('normal')
        dnd.runs.atomic(dnd.runs.root() / 'sessions' / SID / 'scope.conf', '')
        for until in (None, '2000-01-01T00:00:00+00:00', '2099-01-01T00:00:00'):
            with patch.object(dnd, 'control') as control:
                with self.assertRaises(ValueError):
                    dnd.turn_on(SimpleNamespace(session=SID, until=until, reviewed=True, reason='test'))
                control.assert_not_called()
        # 既有 on 的完整預檢以替身實跑，結果須是 dnd。
        fixtures.Dnd.test_on_preflight_no_service_until_reviewed(self)
        self.assertEqual(dnd.mode(), 'dnd')
        from zoneinfo import ZoneInfo
        same_until = dnd.runs.stamp(dnd.state()['until']).astimezone(ZoneInfo('Asia/Taipei')).isoformat()
        args = SimpleNamespace(session=SID, until=same_until, reviewed=True, reason='same')
        with patch.object(dnd, 'control') as control, patch.object(dnd.subprocess, 'run', side_effect=AssertionError('不應重做預檢')):
            self.assertTrue(dnd.turn_on(args)['already_enabled'])
            control.assert_not_called()

    def test_mode_switch_flushes_previous_period(self):
        self.mode('normal')
        fixtures.Dnd.test_on_preflight_no_service_until_reviewed(self)
        rid = self.asked()
        args = SimpleNamespace(session=SID, mode='notify', until=dnd.state()['until'], reviewed=True, reason='switch')
        response = lambda argv, **kw: SimpleNamespace(stdout='[]' if argv[0] == 'bd' else '{"result":{"agents":[]}}', returncode=0)
        with patch.object(dnd.subprocess, 'run', side_effect=response), patch.object(dnd, 'control') as control:
            dnd.turn_on(args)
            self.assertEqual(control.call_count, 2)
        self.assertEqual(dnd.mode(), 'notify')
        self.assertIn(rid, (importlib.import_module('inbox').folder(SID) / 'dnd.md').read_text())

    def test_rate_limit_never_discards_dnd_pending_requests(self):
        self.mode('dnd')
        self.c['limits']['max_messages_per_hour'] = 1
        for title in ('one', 'two', 'three'):
            self.assertIn('req_id', dnd.ask(SID, dict(self.data, title=title)))
        self.assertEqual(len(list((dnd.root() / 'backlog').glob('*.json'))), 3)

    def test_pending_list_counts_as_running_without_past_expiry_wake_loop(self):
        self.mode('notify')
        rid = self.asked()
        expiry = dnd.runs.stamp(dnd.request(rid)['content']['expires_at'])
        dnd.expire_requests(at=expiry)
        wake = importlib.import_module('claude-wake')
        at = dt.datetime.now(dnd.runs.UTC)
        plan = wake.next_wake(SID, at)
        self.assertEqual(plan['reason'], 'running')
        self.assertGreater(dnd.runs.stamp(plan['at']), at + dt.timedelta(minutes=10))

    def test_report_only_backlog_keeps_wake(self):
        self.mode('dnd')
        dnd.report_lines(SID, '🟡 [01:23] task-1（待決）｜舊→新｜下一步｜要你：處理')
        self.assertEqual(len(dnd.pending_requests(SID)), 1)
        plan = importlib.import_module('claude-wake').next_wake(SID, dt.datetime.now(dnd.runs.UTC))
        self.assertEqual(plan['reason'], 'running')

    def test_escalation_partial_issue_recovers_same_red_id(self):
        self.mode('dnd')
        at = dt.datetime.now(dnd.runs.UTC)
        rid = dnd.ask(SID, dict(self.data, deadline=(at + dt.timedelta(minutes=30)).isoformat()), at=at)['req_id']
        save = dnd.save
        def fail(path, value):
            if path.parent.name == 'outbox':
                raise OSError('synthetic outbox failure')
            return save(path, value)
        with patch.object(dnd, 'save', side_effect=fail):
            dnd.escalate_requests(at=at)
        red_id = dnd.read(dnd.root() / 'escalated' / (rid + '.json'))['req_id']
        dnd.escalate_requests(at=at)
        self.assertTrue((dnd.root() / 'outbox' / (red_id + '.json')).exists())
        self.assertEqual(len(list((dnd.root() / 'requests').glob('*.json'))), 2)

    def test_shared_hourly_budget_red_bypass(self):
        import dnd_bot as bot
        self.mode('notify')
        for color in ('🟡', '🔴'):
            dnd.report_lines(SID, color + ' [01:23] task-1（上限）｜舊→新｜下一步｜要你：處理')
        dnd.journal('audit', dict(event='posted', req_id='old'))
        self.c['limits']['max_messages_per_hour'] = 1
        channel = SimpleNamespace(send=AsyncMock())
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(channel.send.await_count, 1)
        self.assertIn('🔴', channel.send.await_args.args[0])
        self.assertEqual(len(list((dnd.root() / 'outbox').glob('*.json'))), 1)

    def test_sent_report_replay_does_not_repeat_after_marker_failure(self):
        import dnd_bot as bot
        self.mode('notify')
        line = '🟡 [01:23] task-1（重播）｜舊→新｜下一步｜要你：處理'
        dnd.report_lines(SID, line)
        channel = SimpleNamespace(send=AsyncMock())
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        for marker in (dnd.root() / 'report-lines').glob('*.json'):
            marker.unlink()
        dnd.report_lines(SID, line)
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(channel.send.await_count, 1)


if __name__ == '__main__':
    unittest.main()
