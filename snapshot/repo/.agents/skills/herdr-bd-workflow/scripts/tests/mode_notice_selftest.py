"""模式切換通知：只使用暫存狀態和假 Discord，不連外。"""
import asyncio
import datetime as dt
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import dnd_selftest as fixtures
import dnd_bot as bot

dnd, SID = fixtures.dnd, fixtures.SID


class ModeNotice(unittest.TestCase):
    setUp = fixtures.Dnd.setUp

    def prepare(self):
        dnd.save(dnd.root() / 'state.json', dict(enabled=False))
        dnd.runs.atomic(dnd.runs.root() / 'sessions' / SID / 'scope.conf', '')
        credential = self.base / 'test.cred'; credential.write_text('synthetic')
        self.c['discord']['token_credential'] = str(credential)
        units = self.base / 'units'; units.mkdir(exist_ok=True)
        names = ['herdr-dnd-bot.service', 'herdr-dnd-deliver.path', 'herdr-dnd-deliver.service']
        files = {}
        for name in names:
            (units / name).write_text('test')
            files[name] = dnd.policy.hashlib.sha256(b'test').hexdigest()
        dnd.save(dnd.runs.root() / 'install' / str(os.getuid()) / 'dnd.json', dict(target=str(units), files=files))

    def on(self, mode, reason='測試原因'):
        args = SimpleNamespace(session=SID, mode=mode, until='2099-10-27T09:00:00+08:00', reviewed=True, reason=reason)
        response = lambda argv, **kw: SimpleNamespace(stdout='[]' if argv[0] == 'bd' else '{"result":{"agents":[]}}', returncode=0)
        with patch.object(dnd.subprocess, 'run', side_effect=response), patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True, create=True):
            return dnd.turn_on(args)

    def off(self):
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True, create=True):
            return dnd.turn_off(SimpleNamespace(session=SID))

    def drain(self):
        channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=11, channel=SimpleNamespace(id=789))))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        asyncio.run(bot.Bot.worker.coro(client))
        return [x.args[0] for x in channel.send.await_args_list]

    def check_one(self, old, new, reason):
        messages = self.drain()
        self.assertEqual(len(messages), 1, messages)
        for part in (old, new, SID[:8], 'UTC+8', reason):
            self.assertIn(part, messages[0])

    def test_open_notify(self):
        self.prepare(); self.on('notify'); self.check_one('一般', '通知', '測試原因')

    def test_open_dnd(self):
        self.prepare(); self.on('dnd'); self.check_one('一般', '勿擾', '測試原因')

    def test_missing_and_manual_reasons_are_visible(self):
        self.prepare(); self.on('notify', ''); self.check_one('一般', '通知', '未提供')
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True):
            dnd.turn_off(SimpleNamespace(session=SID, reason='工作完成'))
        self.check_one('通知', '一般', '工作完成')

    def test_manual_off(self):
        self.prepare(); self.on('notify'); self.drain()
        self.off(); self.check_one('通知', '一般', '手動')

    def test_switch(self):
        self.prepare(); self.on('notify'); self.drain()
        self.on('dnd', '互切原因'); self.check_one('通知', '勿擾', '互切原因')

    def test_expiry_restart_and_fallback(self):
        self.prepare(); self.on('notify'); self.drain()
        s = dnd.state(); s['until'] = '2000-01-01T01:00:00+08:00'; dnd.save(dnd.root() / 'state.json', s)
        asyncio.run(bot.Bot.heartbeat.coro(SimpleNamespace()))
        self.check_one('通知', '一般', '到期')
        asyncio.run(bot.Bot.heartbeat.coro(SimpleNamespace()))
        self.assertEqual(self.drain(), [])
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True, create=True):
            dnd.maintenance('fallback')
        self.assertEqual(self.drain(), [])

    def test_expiry_fallback_without_bot_then_restart(self):
        self.prepare(); self.on('dnd'); self.drain()
        s = dnd.state(); s['until'] = '2000-01-01T01:00:00+08:00'; dnd.save(dnd.root() / 'state.json', s)
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True, create=True):
            dnd.maintenance('fallback')
        self.check_one('勿擾', '一般', '到期')
        asyncio.run(bot.Bot.heartbeat.coro(SimpleNamespace()))
        self.assertEqual(self.drain(), [])

    def test_fallback_starts_stopped_bot_and_posts_before_stop(self):
        self.prepare(); self.on('dnd'); self.drain()
        s = dnd.state(); s['until'] = '2000-01-01T01:00:00+08:00'; dnd.save(dnd.root() / 'state.json', s)
        self.notice_wait.stop()
        actions, sent = [], []
        real_wait = dnd.wait_mode_notice
        def fast_wait(rid):
            with patch.object(dnd.time, 'monotonic', side_effect=[0, 0, 61]), patch.object(dnd.time, 'sleep'):
                return real_wait(rid)
        def control(*args):
            actions.append(args[0])
            if args[0] == 'start':
                sent.extend(self.drain())
            if args[0] == 'disable':
                self.assertEqual(len(sent), 1)
                self.assertIn('到期自動回一般', sent[0])
        with patch.object(dnd, 'control', side_effect=control), patch.object(dnd, 'wait_mode_notice', side_effect=fast_wait):
            dnd.maintenance('fallback')
        self.assertEqual(actions, ['start', 'disable'])
        asyncio.run(bot.Bot.heartbeat.coro(SimpleNamespace()))
        self.assertEqual(self.drain(), [])

    def test_off_waits_for_post_before_stop_and_timeout_preserves_state(self):
        self.prepare(); self.on('notify'); self.drain()
        calls = []
        def control(*args):
            calls.append(args[0])
            if args[0] == 'start':
                sent = self.drain()
                self.assertEqual(len(sent), 1)
            if args[0] == 'disable':
                self.assertEqual(calls, ['start', 'disable'])
        self.notice_wait.stop()
        real_wait = dnd.wait_mode_notice
        def fast_wait(rid):
            with patch.object(dnd.time, 'monotonic', side_effect=[0, 0, 61]), patch.object(dnd.time, 'sleep'):
                return real_wait(rid)
        with patch.object(dnd, 'control', side_effect=control), patch.object(dnd, 'wait_mode_notice', side_effect=fast_wait):
            dnd.turn_off(SimpleNamespace(session=SID))
        self.assertEqual(calls, ['start', 'disable'])

        self.on('notify'); self.drain()
        with patch.object(dnd, 'control') as control, patch.object(dnd, 'wait_mode_notice', return_value=False):
            with self.assertRaises(RuntimeError):
                dnd.turn_off(SimpleNamespace(session=SID))
        self.assertEqual(dnd.mode(), 'notify')
        self.assertEqual([call.args[0] for call in control.call_args_list], ['start'])
        self.assertEqual(len(self.drain()), 1)
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', side_effect=fast_wait):
            dnd.turn_off(SimpleNamespace(session=SID))
        self.assertEqual(self.drain(), [])

    def test_start_queue_failure_is_recovered_by_heartbeat(self):
        self.prepare()
        with patch.object(dnd, 'system_event', return_value=None):
            self.on('notify')
        self.assertEqual(self.drain(), [])
        client = SimpleNamespace(is_ready=lambda: False, latency=None)
        asyncio.run(bot.Bot.heartbeat.coro(client))
        # timer 告警不屬於這次模式通知。
        entries = [dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual(sum(bool(e.get('mode_change')) for e in entries), 1)
        self.assertIn('新模式：通知', next(e['text'] for e in entries if e.get('mode_change')))

    def test_reopen_before_expiry_heartbeat_preserves_both_events(self):
        self.prepare(); self.on('notify'); self.drain()
        s = dnd.state(); s['until'] = '2000-01-01T01:00:00+08:00'; dnd.save(dnd.root() / 'state.json', s)
        self.on('dnd', '重新開啟')
        messages = self.drain()
        self.assertEqual(len(messages), 2)
        self.assertEqual(sum('到期自動回一般' in text for text in messages), 1)
        self.assertEqual(sum('重新開啟' in text and '舊模式：一般' in text for text in messages), 1)

    def test_manual_off_crosses_deadline_with_only_first_reason(self):
        self.prepare(); self.on('notify'); self.drain(); self.notice_wait.stop()
        deadline = dnd.runs.stamp(dnd.state()['until'])
        clock = [deadline - dt.timedelta(seconds=1)]
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return clock[0].astimezone(tz) if tz else clock[0].replace(tzinfo=None)
        sent = []
        real_wait = dnd.wait_mode_notice
        def fast_wait(rid):
            with patch.object(dnd.time, 'monotonic', side_effect=[0, 0, 61]), patch.object(dnd.time, 'sleep'):
                return real_wait(rid)
        def control(*args):
            if args[0] == 'start':
                clock[0] = deadline + dt.timedelta(seconds=1)
                asyncio.run(bot.Bot.heartbeat.coro(SimpleNamespace()))
                sent.extend(self.drain())
        with patch.object(dt, 'datetime', Clock), patch.object(dnd, 'control', side_effect=control), patch.object(dnd, 'wait_mode_notice', side_effect=fast_wait):
            dnd.turn_off(SimpleNamespace(session=SID, reason='工作完成'))
        self.assertEqual(len(sent), 1)
        self.assertIn('手動關閉', sent[0])
        self.assertNotIn('到期自動回一般', sent[0])

    def test_manual_timeout_then_expiry_fallback_reuses_first_event(self):
        self.prepare(); self.on('notify'); self.drain()
        deadline = dnd.runs.stamp(dnd.state()['until'])
        clock = [deadline - dt.timedelta(seconds=1)]
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return clock[0].astimezone(tz) if tz else clock[0].replace(tzinfo=None)
        sent = []
        with patch.object(dt, 'datetime', Clock), patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=False):
            with self.assertRaises(RuntimeError):
                dnd.turn_off(SimpleNamespace(session=SID, reason='工作完成'))
        clock[0] = deadline + dt.timedelta(seconds=1)
        def control(*args):
            if args[0] == 'start': sent.extend(self.drain())
        with patch.object(dt, 'datetime', Clock), patch.object(dnd, 'control', side_effect=control), patch.object(dnd, 'wait_mode_notice', return_value=True):
            asyncio.run(bot.Bot.heartbeat.coro(SimpleNamespace()))
            dnd.maintenance('fallback')
        self.assertEqual(len(sent), 1)
        self.assertIn('手動關閉', sent[0])
        self.assertEqual(self.drain(), [])

    def test_long_reason_fits_with_mention_and_keeps_five_fields(self):
        self.prepare(); self.c['discord']['mention_levels'] = ['red']
        self.on('notify', '😀' * 2000)
        entry = next(dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json'))
        self.assertLessEqual(len((f'<@{self.c["discord"]["user_id"]}>\n' + entry['text']).encode('utf-16-le')) // 2, 2000)
        text = self.drain()[0]
        for field in ('新模式：通知', '舊模式：一般', '主控：', '到期：', 'UTC+8', '原因：'):
            self.assertIn(field, text)
        self.assertIn('😀', text)
        self.assertLessEqual(len(text.encode('utf-16-le')) // 2, 2000)

    def test_definite_400_reject_allows_corrected_same_event_and_off(self):
        self.prepare(); self.on('notify')
        path = next((dnd.root() / 'outbox').glob('*.json'))
        entry = dnd.read(path); rid = entry['notification_id']
        rejected = bot.discord.HTTPException(SimpleNamespace(status=400, reason='Bad Request'), {'code': 50035, 'message': 'Invalid Form Body'})
        channel = SimpleNamespace(send=AsyncMock(side_effect=[rejected, SimpleNamespace(id=11, channel=SimpleNamespace(id=789))]))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertFalse((dnd.root() / 'sending' / path.name).exists())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(channel.send.await_count, 1, '相同遭拒內容不能無限重送')
        entry['text'] += '（已修正）'; dnd.save(path, entry)
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(channel.send.await_count, 2)
        self.assertEqual(dnd.read(dnd.root() / 'posted' / (rid + '.json'))['status'], 'posted')
        with patch.object(dnd, 'control'), patch.object(dnd, 'wait_mode_notice', return_value=True):
            dnd.turn_off(SimpleNamespace(session=SID))
        self.assertFalse(dnd.state()['enabled'])

    def test_unknown_500_failure_never_clears_sending_or_resends(self):
        self.prepare(); self.on('notify', '長' * 2000)
        path = next((dnd.root() / 'outbox').glob('*.json'))
        unknown = bot.discord.HTTPException(SimpleNamespace(status=500, reason='Server Error'), {'code': 0, 'message': 'uncertain'})
        channel = SimpleNamespace(send=AsyncMock(side_effect=unknown))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertTrue((dnd.root() / 'sending' / path.name).exists())
        entry = dnd.read(path); entry['text'] += '（已修正）'; dnd.save(path, entry)
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(channel.send.await_count, 1)
        self.assertLessEqual(len(entry['text']), 2000)

    def test_rejection_cleanup_failure_recovers_without_resending_same_payload(self):
        self.prepare(); self.on('notify')
        path = next((dnd.root() / 'outbox').glob('*.json'))
        sending = dnd.root() / 'sending' / path.name
        rejected = bot.discord.HTTPException(SimpleNamespace(status=400, reason='Bad Request'), {'code': 50035, 'message': 'Invalid Form Body'})
        channel = SimpleNamespace(send=AsyncMock(side_effect=[rejected, SimpleNamespace(id=11, channel=SimpleNamespace(id=789))]))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        unlink = type(sending).unlink
        def fail_once(target, *args, **kwargs):
            if target == sending:
                raise OSError('synthetic failure after rejection record')
            return unlink(target, *args, **kwargs)
        with patch.object(type(sending), 'unlink', fail_once):
            asyncio.run(bot.Bot.worker.coro(client))
        self.assertTrue(sending.exists())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertFalse(sending.exists())
        self.assertEqual(channel.send.await_count, 1)
        entry = dnd.read(path); entry['text'] += '（已修正）'; dnd.save(path, entry)
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(channel.send.await_count, 2)
        self.assertEqual(dnd.read(dnd.root() / 'posted' / (entry['notification_id'] + '.json'))['status'], 'posted')

    def test_oversized_fixed_fields_fail_before_mode_change(self):
        self.prepare()
        args = SimpleNamespace(session=SID, mode='notify', until='2099-10-27T09:00:00+08:00', reviewed=True, reason='原因')
        response = lambda argv, **kw: SimpleNamespace(stdout='[]' if argv[0] == 'bd' else '{"result":{"agents":[]}}', returncode=0)
        with patch.object(dnd.subprocess, 'run', side_effect=response), patch.object(dnd.runs, 'sessions', return_value={SID: {'lead_name': '主' * 3000}}), patch.object(dnd, 'control') as control:
            with self.assertRaises(ValueError):
                dnd.turn_on(args)
        control.assert_not_called()
        self.assertFalse(dnd.state()['enabled'])

    def test_permission_rejection_can_recover_but_timeout_is_unknown(self):
        for status, definitive in ((403, True), (408, False)):
            with self.subTest(status=status):
                case = ModeNotice(); case.setUp()
                try:
                    case.prepare(); case.on('notify')
                    path = next((dnd.root() / 'outbox').glob('*.json'))
                    error = bot.discord.HTTPException(SimpleNamespace(status=status, reason='synthetic'), {'code': 0, 'message': 'synthetic'})
                    channel = SimpleNamespace(send=AsyncMock(side_effect=[error, SimpleNamespace(id=11, channel=SimpleNamespace(id=789))]))
                    client = SimpleNamespace(settings=case.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
                    asyncio.run(bot.Bot.worker.coro(client))
                    self.assertEqual((dnd.root() / 'sending' / path.name).exists(), not definitive)
                    asyncio.run(bot.Bot.worker.coro(client))
                    self.assertEqual(channel.send.await_count, 1)
                    if definitive:
                        rejected = dnd.root() / 'rejected' / path.name
                        record = dnd.read(rejected); record['at'] = '2000-01-01T00:00:00+00:00'; dnd.save(rejected, record)
                    asyncio.run(bot.Bot.worker.coro(client))
                    self.assertEqual(channel.send.await_count, 2 if definitive else 1)
                finally:
                    case.doCleanups()


if __name__ == '__main__':
    unittest.main()
