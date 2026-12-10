"""REVIEW_HIGH R1～R4 與 Lead 粗體選項；只操作臨時登記簿與假 Discord。"""
import asyncio
import datetime as dt
import importlib
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import report_options_selftest as options

dnd, bot, SID = options.dnd, options.bot, options.SID


class Fixes(unittest.TestCase):
    setUp = options.Options.setUp
    reply = options.Options.reply
    issued = options.Options.issued
    interaction = options.Options.interaction
    click = options.Options.click

    def worker(self):
        channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=12, channel=SimpleNamespace(id=789))),
                                  fetch_message=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock())))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        with patch.object(bot, 'escalate_requests'), patch.object(bot, 'expire_requests'):
            asyncio.run(bot.Bot.worker.coro(client))
        return channel

    def approve(self, req):
        return asyncio.run(bot.click(self.interaction(req), bot.custom_id(req, 'a'), self.c))

    def deadline_request(self):
        at = dt.datetime.now(dnd.runs.UTC)
        rid = dnd.ask(SID, dict(self.data, deadline=(at + dt.timedelta(minutes=30)).isoformat(),
                               steps=[dict(descriptor_sha256='a' * 64)]), at=at)['req_id']
        return at, dnd.request(rid)

    def fail_cancel(self, old_id):
        exclusive = dnd.exclusive
        def fail(path, value):
            if path.parent.name == 'decided' and path.stem == old_id and value.get('decision') == 'cancel':
                raise OSError('synthetic cancel failure')
            return exclusive(path, value)
        return patch.object(dnd, 'exclusive', side_effect=fail)

    def test_escalation_cancel_failure_never_exposes_two_approvals(self):
        at, old = self.deadline_request(); old_id = old['content']['req_id']
        self.interaction(old)
        with self.fail_cancel(old_id):
            dnd.escalate_requests(at=at)
        red_id = dnd.read(dnd.root() / 'escalated' / (old_id + '.json'))['req_id']
        self.assertFalse((dnd.root() / 'outbox' / (red_id + '.json')).exists())
        self.assertTrue(self.approve(old))
        dnd.escalate_requests(at=at)
        if (dnd.root() / 'requests' / (red_id + '.json')).exists():
            self.assertFalse(self.approve(dnd.request(red_id)))
        dnd.deliver()
        self.assertEqual(dnd.consume(SID, old_id)['decision'], 'approve')

    def prepared_successor(self, queued=True):
        at, old = self.deadline_request(); old_id = old['content']['req_id']; red_id = 'rbbbbbbbbbb'
        dnd.save(dnd.root() / 'escalated' / (old_id + '.json'), dict(req_id=red_id, at=at.isoformat()))
        data = dict(old['content'], level='red', reason='window_blocker', deadline=old['deadline'])
        dnd.issue_request(red_id, SID, old['content']['source_name'], data, self.c, at, original_req_id=old_id)
        if queued:  # 模擬舊版本已建新件及 outbox、但尚未取消舊件的中斷狀態。
            dnd.save(dnd.root() / 'outbox' / (red_id + '.json'), dict(kind='request', req_id=red_id))
        return at, old, dnd.request(red_id)

    def test_successor_created_before_cancel_is_not_queued(self):
        at, old, red = self.prepared_successor(queued=False)
        self.assertFalse((dnd.root() / 'outbox' / (red['content']['req_id'] + '.json')).exists())

    def test_prepared_red_is_not_sent_or_clicked_before_old_cancel(self):
        at, old, red = self.prepared_successor(); old_id = old['content']['req_id']
        self.interaction(old)
        with self.fail_cancel(old_id):
            dnd.escalate_requests(at=at)
        self.assertEqual(self.worker().send.await_count, 0)
        self.assertFalse(self.approve(red))
        self.assertTrue(self.approve(old))
        self.assertFalse(self.approve(red))  # 舊件先獲批准，尚未復原也不能接受新件。
        dnd.escalate_requests(at=at)
        self.assertFalse(self.approve(red))

    def test_prepared_red_recovers_same_id_only_after_old_cancel(self):
        at, old, red = self.prepared_successor()
        dnd.escalate_requests(at=at)
        decision = dnd.read(dnd.root() / 'decided' / (old['content']['req_id'] + '.json'), {})
        self.assertEqual(decision.get('decision'), 'cancel')
        self.assertFalse(self.approve(old))
        self.assertTrue(self.approve(red))
        dnd.escalate_requests(at=at)
        self.assertEqual(len(list((dnd.root() / 'requests').glob('*.json'))), 2)

    def test_unfinished_successor_cannot_be_committed_or_consumed(self):
        at, old, red = self.prepared_successor()
        decision = options.fixtures.Dnd.decision(self, red['content']['req_id'])
        self.assertFalse(dnd.committed(decision))
        with self.assertRaises(ValueError): dnd.consume(SID, red['content']['req_id'])

    def test_cancelled_old_stays_local_if_successor_creation_fails(self):
        at, old = self.deadline_request(); old_id = old['content']['req_id']
        exclusive = dnd.exclusive
        def fail(path, value):
            if path.parent.name == 'requests' and path.stem != old_id:
                raise OSError('synthetic successor creation failure')
            return exclusive(path, value)
        with patch.object(dnd, 'exclusive', side_effect=fail): dnd.escalate_requests(at=at)
        self.off()
        self.assertIn(old_id, self.inbox_text())
        self.assertIn(old['content']['context'], self.inbox_text())

    def off(self):
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True), patch.object(dnd.time, 'monotonic', side_effect=[0, 61]):
            return dnd.turn_off(SimpleNamespace(session=SID))

    def inbox_text(self):
        path = importlib.import_module('inbox').folder(SID) / 'dnd.md'
        self.assertTrue(path.is_file(), '原 session 應收到本機 inbox')
        return path.read_text()

    def test_switch_dnd_to_notify_returns_unsent_red_to_origin(self):
        dnd.save(dnd.root() / 'state.json', dict(enabled=False))
        with redirect_stdout(io.StringIO()): options.fixtures.Dnd.test_on_preflight_no_service_until_reviewed(self)
        line = '🔴 [02:17] task（未送事件）｜舊→新｜下一步｜要你：立即處理'
        dnd.report_lines(SID, line)
        args = SimpleNamespace(session=SID, mode='notify', until=dnd.state()['until'], reviewed=True, reason='test')
        response = lambda command, **kw: SimpleNamespace(stdout='[]' if command[0] == 'bd' else '{"result":{"agents":[]}}', returncode=0)
        with patch.object(dnd, 'control'), patch.object(dnd.subprocess, 'run', side_effect=response), redirect_stdout(io.StringIO()):
            dnd.turn_on(args)
        self.assertEqual(dnd.mode(), 'notify')
        self.assertIn(line, self.inbox_text())
        self.assertEqual(dnd.report_lines(SID, line)['notifications'], 0)

    def test_expired_turn_off_keeps_unsent_red_and_allowed_yellow(self):
        lines = [color + ' [02:17] task（未送）｜舊→新｜下一步｜要你：處理' for color in ('🟡', '🔴')]
        for line in lines: dnd.report_lines(SID, line)
        red = dnd.ask(SID, dict(self.data, level='red', reason='system_down'))['req_id']
        dnd.save(dnd.root() / 'outbox' / 'system-lead.json', dict(kind='system', level='red', text='🔴 主控未存活'))
        s = dnd.state(); s['until'] = (dt.datetime.now(dnd.runs.UTC) - dt.timedelta(seconds=1)).isoformat()
        dnd.save(dnd.root() / 'state.json', s)
        self.off()
        for text in [*lines, red, SID, '🔴 主控未存活']: self.assertIn(text, self.inbox_text())
        self.assertTrue(all(dnd.read(p).get('mode_change') for p in (dnd.root() / 'outbox').glob('*.json')))

    def test_accept_before_expiry_deliver_after_expiry_once(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        s = dnd.state(); s['until'] = (dt.datetime.now(dnd.runs.UTC) - dt.timedelta(seconds=1)).isoformat()
        dnd.save(dnd.root() / 'state.json', s)
        self.assertEqual(dnd.deliver()['delivered'], 1)
        self.assertIn('使用者選 a', self.inbox_text())
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')
        dnd.deliver()
        with self.assertRaises(ValueError): dnd.consume(SID, rid)

    def test_mode_end_recovers_accepted_choice_with_missing_trigger(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o1')[0])
        (dnd.root() / 'deliver-queue' / rid).unlink()
        self.off()
        self.assertIn('使用者選 b', self.inbox_text())
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'b')

    def test_normal_maintenance_retries_failed_local_delivery(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        with patch.object(dnd, 'notify', side_effect=OSError('synthetic inbox failure')): self.off()
        self.assertTrue((dnd.root() / 'failed' / rid).exists())
        self.assertTrue(dnd.needs_maintenance())
        dnd.maintenance('fallback')
        self.assertIn('使用者選 a', self.inbox_text())
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')
        self.assertFalse(dnd.needs_maintenance())

    def test_normal_maintenance_repairs_missing_accepted_trigger(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        (dnd.root() / 'deliver-queue' / rid).unlink()
        s = dnd.state(); s.update(enabled=False, mode='normal'); dnd.save(dnd.root() / 'state.json', s)
        self.assertTrue(dnd.needs_maintenance())
        dnd.maintenance('fallback')
        self.assertIn('使用者選 a', self.inbox_text())
        self.assertEqual(dnd.consume(SID, rid)['selection'], 'a')

    def test_fenced_and_quoted_reports_are_not_new_events(self):
        line = '🔴 [02:17] task（範例）｜舊→新｜下一步｜要你：立即處理'
        for wrapper in ('```text\n{}\n```', '~~~text\n{}\n~~~', '> {}', '> ```\n> {}\n> ```'):
            dnd.stop_reports(dict(session_id=SID, last_assistant_message=wrapper.format(line)))
        self.assertFalse(list((dnd.root() / 'outbox').glob('*.json')))
        body = line.replace('範例', '正文')
        dnd.stop_reports(dict(session_id=SID, last_assistant_message='```\n' + line + '\n```\n' + body + '\n~~~\n' + line + '\n~~~'))
        self.assertEqual([dnd.read(p)['text'] for p in (dnd.root() / 'outbox').glob('*.json')], [body + '\n~~~\n' + line + '\n~~~'])

    def test_lead_bold_options_full_or_half_colon_and_recommendation(self):
        for colon in ('：', ':'):
            for recommendation in ('** ← 建議', ' ← 建議**'):
                text = self.reply().splitlines()[0] + f'\n- **a{colon}先做離線驗證{recommendation}\n- **b{colon}等回終端機再安排**'
                parsed = dnd.report_options(text)
                self.assertIsNotNone(parsed)
                self.assertEqual(parsed['options'], [dict(key='a', label='先做離線驗證'), dict(key='b', label='等回終端機再安排')])
        req = self.issued(text)
        self.assertTrue(self.click(req, 'o1')[0])
        dnd.deliver()
        self.assertEqual(dnd.consume(SID, req['content']['req_id'])['selection'], 'b')

    def test_lead_bold_ambiguous_or_mixed_formats_remain_plain(self):
        good = self.reply().splitlines()[0] + '\n- **a：先做離線驗證** ← 建議\n- **b：等回終端機再安排**'
        for text in (good.replace('**b：', '**B：'), good.replace('**a：', '**aa：'), good.replace('**a：', '**1：'),
                     good.replace('- **b：等回終端機再安排**', 'b. 等回終端機再安排'),
                     good.replace('\n- **a', '\n說明\n- **a'), good.replace('** ← 建議', '** ← 建議 b'),
                     good.replace('b：等回終端機再安排**', 'b：等回終端機再安排** ← 建議')):
            with self.subTest(text=text): self.assertIsNone(dnd.report_options(text))


if __name__ == '__main__':
    unittest.main()
