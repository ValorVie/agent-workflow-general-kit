"""回報選項的離線契約；只用臨時登記簿與假互動。"""
import asyncio
import concurrent.futures
import copy
import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dnd
import dnd_bot as bot
import dnd_selftest as fixtures
from dnd_bot_selftest import Response
SID = fixtures.SID


class Options(unittest.TestCase):
    setUp = fixtures.Dnd.setUp

    def reply(self, color='🟡'):
        return color + ' [01:23] task-1（選路線）｜待決→待選｜下一步｜要你：選 a／b，建議 a\na. 先做離線驗證\nb. 等回終端機再安排'

    def issued(self, text=None):
        before = set((dnd.root() / 'requests').glob('*.json'))
        dnd.report_lines(SID, text or self.reply())
        paths = set((dnd.root() / 'requests').glob('*.json')) - before
        return dnd.request(next(iter(paths or before)).stem)

    def interaction(self, req):
        text = bot.render(req)
        components = bot.view(req).to_components()
        dnd.save(dnd.root() / 'posted' / (req['content']['req_id'] + '.json'), dict(status='posted', message_id='11',
                 text_sha256=bot.text_hash(text), components_sha256=bot.components_hash(components)))
        return SimpleNamespace(id=22, user=SimpleNamespace(id=123), guild_id=456, channel_id=789,
                 message=SimpleNamespace(id=11, content=text, components=components), response=Response())

    def click(self, req, action, interaction=None, at=None):
        interaction = interaction or self.interaction(req)
        result = asyncio.run(bot.click(interaction, bot.option_custom_id(req, action), self.c, at=at))
        return result, interaction

    def test_parse_unambiguous_options_before_or_after_report(self):
        for text in (self.reply(), '\n'.join(self.reply().splitlines()[1:] + self.reply().splitlines()[:1]),
                     self.reply().replace('a. ', '- a：').replace('b. ', '- b) ')):
            parsed = dnd.report_options(text)
            self.assertEqual([r['key'] for r in parsed['options']], ['a', 'b'])
            self.assertEqual(parsed['reply_sha256'], dnd.policy.digest(text))
            self.assertEqual(text.splitlines()[parsed['line_number'] - 1], self.reply().splitlines()[0])

    def test_uncertain_input_stays_plain_notification(self):
        malformed = [self.reply().replace('b. ', 'c. '), self.reply() + '\na. 重複',
                     self.reply().replace('選 a／b', '選 a 或 b'), self.reply().replace('建議 a', '建議 c'),
                     self.reply() + '\n' + self.reply(), self.reply() + '\n' + self.reply().splitlines()[0].replace('task-1', 'task-other'),
                     self.reply().replace('要你：選 a／b，建議 a', '要你：提供資料'), self.reply().splitlines()[0],
                     self.reply().replace('a. ', '| a | '), self.reply().replace('b. ', '> b. '),
                     self.reply().splitlines()[0] + '\n```\na. 舊內容\nb. 舊內容\n```']
        for index, text in enumerate(malformed):
            with self.subTest(text=text):
                self.assertIsNone(dnd.report_options(text))
                dnd.report_lines(SID, text.replace('task-1', f'task-{index}'))
        self.assertEqual(list((dnd.root() / 'requests').glob('*.json')), [])
        self.assertTrue(all(dnd.read(p)['kind'] == 'notification' for p in (dnd.root() / 'outbox').glob('*.json')))

    def test_view_labels_and_source_are_hash_bound(self):
        req = self.issued()
        self.assertEqual(sum(row.get('kind') == 'yellow' for row in dnd.rows('log')), 1)
        buttons = [b for row in bot.view(req).to_components() for b in row['components']]
        self.assertEqual([b['label'] for b in buttons], ['a（建議）', 'b', '回終端機再說', '輸入回覆'])
        self.assertEqual(len({b['custom_id'] for b in buttons}), 4)
        for field in ('options', 'reply_sha256', 'line_number'):
            changed = copy.deepcopy(req['content']); changed[field] = 'tampered'
            self.assertNotEqual(dnd.policy.digest(changed), req['content_sha256'])
        self.assertIn('a：先做離線驗證', bot.render(req))

    def test_option_reaches_inbox_and_consume_once(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0])
        self.assertEqual(dnd.deliver()['delivered'], 1)
        inbox = importlib.import_module('inbox')
        text = (inbox.folder(SID) / 'dnd.md').read_text()
        for value in (rid, req['content']['context'], 'a', '先做離線驗證', req['content']['reply_sha256']):
            self.assertIn(value, text)
        self.assertIn('第 1 行', text)
        result = dnd.consume(SID, rid)
        self.assertEqual(result['decision'], 'option')
        self.assertEqual(result['selection'], 'a')
        self.assertEqual(result['report']['line_number'], 1)
        self.assertFalse(self.click(req, 'o1')[0])
        with self.assertRaises(ValueError): dnd.consume(SID, rid)

    def test_terminal_records_no_selection_and_keeps_pending_question(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 't')[0])
        dnd.deliver()
        result = dnd.consume(SID, rid)
        self.assertEqual(result['decision'], 'terminal')
        self.assertIsNone(result['selection'])
        self.assertTrue((dnd.root() / 'backlog' / (rid + '.json')).exists())
        self.assertFalse(self.click(req, 'o0')[0])

    def test_expiry_rejects_choice_and_yellow_enters_backlog(self):
        req = self.issued(); rid = req['content']['req_id']
        expiry = dnd.runs.stamp(req['content']['expires_at'])
        self.assertFalse(self.click(req, 'o0', at=expiry)[0])
        dnd.expire_requests(at=expiry)
        self.assertEqual(dnd.read(dnd.root() / 'decided' / (rid + '.json'))['decision'], 'expire')
        self.assertTrue((dnd.root() / 'backlog' / (rid + '.json')).exists())

    def test_choice_identity_message_hash_components_and_action_are_checked(self):
        for failure in ('user', 'guild', 'channel', 'message', 'text', 'buttons', 'request', 'action', 'version'):
            with self.subTest(failure=failure):
                req = self.issued(self.reply().replace('task-1', 'task-' + failure)); interaction = self.interaction(req)
                action = 'o0'; path = dnd.root() / 'requests' / (req['content']['req_id'] + '.json')
                if failure == 'user': interaction.user.id = 999
                if failure == 'guild': interaction.guild_id = 999
                if failure == 'channel': interaction.channel_id = 999
                if failure == 'message': interaction.message.id = 999
                if failure == 'text': interaction.message.content += '改'
                if failure == 'buttons': interaction.message.components[0]['components'][0]['label'] = '改'
                if failure == 'request':
                    changed = copy.deepcopy(req); changed['content']['options'][0]['label'] = '改'; dnd.save(path, changed)
                if failure == 'action': action = 'o9'
                if failure == 'version':
                    self.assertFalse(asyncio.run(bot.click(interaction, bot.custom_id(req, 'a'), self.c)))
                else:
                    self.assertFalse(self.click(req, action, interaction)[0])
                self.assertFalse((dnd.root() / 'decided' / path.name).exists())

    def test_selection_tampering_cannot_be_committed_or_consumed(self):
        req = self.issued(); rid = req['content']['req_id']
        self.assertTrue(self.click(req, 'o0')[0]); dnd.deliver()
        decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
        decision.update(selection='b', selection_text=req['content']['options'][1]['label'])
        for path in (dnd.root() / 'decided' / (rid + '.json'), dnd.root() / 'items' / SID / (rid + '.json')): dnd.save(path, decision)
        self.assertFalse(dnd.committed(decision))
        with self.assertRaises(ValueError): dnd.consume(SID, rid)
        decision.update(decision='approve')
        self.assertFalse(dnd.committed(decision))
        # v1 舊稽核沒有 decision 欄位，也不能用來批准 v2 選項請求。
        legacy_audit = dict(event='accepted', req_id=rid, interaction_id=decision['interaction_id'],
                            message_id=decision['message_id'], content_sha256=decision['content_sha256'])
        with patch.object(dnd, 'rows', return_value=[legacy_audit]):
            self.assertFalse(dnd.committed(decision))

    def test_incomplete_issue_resumes_same_request_and_terminal_failure_stays_uncommitted(self):
        save = dnd.save
        def fail(path, value):
            if path.parent.name == 'outbox': raise OSError('synthetic outbox failure')
            return save(path, value)
        with patch.object(dnd, 'save', side_effect=fail):
            with self.assertRaises(OSError): dnd.report_lines(SID, self.reply())
        paths = list((dnd.root() / 'requests').glob('*.json')); self.assertEqual(len(paths), 1)
        dnd.report_lines(SID, self.reply())
        self.assertEqual(list((dnd.root() / 'requests').glob('*.json')), paths)
        self.assertTrue((dnd.root() / 'outbox' / (paths[0].stem + '.json')).exists())
        req = dnd.request(paths[0].stem)
        self.assertEqual(sum(row.get('kind') == 'yellow' for row in dnd.rows('log')), 1)
        with patch.object(bot, 'defer_request', side_effect=OSError('synthetic backlog failure')):
            self.assertFalse(self.click(req, 't')[0])
        decision = dnd.read(dnd.root() / 'decided' / paths[0].name)
        self.assertEqual(decision['commit_status'], 'needs_review')
        self.assertFalse(dnd.committed(decision))

    def test_worker_posts_options_and_dynamic_callback_preserves_choice(self):
        req = self.issued()
        message = SimpleNamespace(id=11, channel=SimpleNamespace(id=789))
        channel = SimpleNamespace(send=AsyncMock(return_value=message))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        buttons = channel.send.await_args.kwargs['view'].to_components()
        self.assertEqual(len(buttons[0]['components']), 4)
        interaction = self.interaction(req)
        value = bot.option_custom_id(req, 'o1')
        item = bot.discord.Button(buttons[0]['components'][1])
        async def callback():
            dynamic = await bot.OptionButton.from_custom_id(interaction, item, bot.OPTION_CUSTOM.fullmatch(value))
            self.assertEqual(dynamic.item.style, item.style)
            await dynamic.callback(interaction)
        with patch.object(bot, 'config', return_value=self.c): asyncio.run(callback())
        self.assertEqual(dnd.read(dnd.root() / 'decided' / (req['content']['req_id'] + '.json'))['selection'], 'b')

    def test_protocols_cannot_be_used_for_the_other_request_kind(self):
        req = dnd.request(dnd.ask(SID, self.data)['req_id'])
        interaction = self.interaction(req)
        self.assertFalse(self.click(req, 'o0', interaction)[0])
        self.assertFalse((dnd.root() / 'decided' / (req['content']['req_id'] + '.json')).exists())

    def test_restart_registers_all_dynamic_button_protocols(self):
        client = SimpleNamespace(add_dynamic_items=Mock(), worker=SimpleNamespace(start=Mock()), heartbeat=SimpleNamespace(start=Mock()))
        asyncio.run(bot.Bot.setup_hook(client))
        client.add_dynamic_items.assert_called_once_with(bot.DecisionButton, bot.OptionButton, bot.TextButton)

    def test_concurrent_options_only_accept_one_selection(self):
        req = self.issued()
        first, second = self.interaction(req), self.interaction(req)
        second.id = 23
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.click, req, action, interaction) for action, interaction in [('o0', first), ('o1', second)]]
            results = [future.result()[0] for future in futures]
        self.assertEqual(sum(results), 1)
        self.assertTrue(dnd.committed(dnd.read(dnd.root() / 'decided' / (req['content']['req_id'] + '.json'))))

    def test_choice_schema_does_not_accept_work_package_steps(self):
        req = self.issued(); path = dnd.root() / 'requests' / (req['content']['req_id'] + '.json')
        req['content']['steps'] = [dict(descriptor_sha256='0' * 64)]
        req['content_sha256'] = dnd.policy.digest(req['content']); dnd.save(path, req)
        with self.assertRaises(ValueError): dnd.request(path.stem)

    def test_malformed_request_shape_is_isolated_from_valid_expiry(self):
        bad_ids = ['raaaaaaaaaa', 'rbbbbbbbbbb']
        for rid, value in zip(bad_ids, [[], dict(content=[])]):
            dnd.save(dnd.root() / 'requests' / (rid + '.json'), value)
        req = self.issued()
        dnd.expire_requests(at=dnd.runs.stamp(req['content']['expires_at']))
        self.assertEqual(dnd.read(dnd.root() / 'decided' / (req['content']['req_id'] + '.json'))['decision'], 'expire')
        for rid in bad_ids:
            self.assertTrue((dnd.root() / 'requests' / (rid + '.json')).exists())
            self.assertFalse((dnd.root() / 'decided' / (rid + '.json')).exists())

    def test_closing_mode_while_waiting_for_lock_does_not_issue_options(self):
        with patch.object(dnd, 'enabled', side_effect=[True, False]):
            self.assertEqual(dnd.report_lines(SID, self.reply()), dict(notifications=0))
        self.assertEqual(list((dnd.root() / 'requests').glob('*.json')), [])

    def test_codex_options_keep_existing_sending_account_constraint(self):
        with patch.object(dnd.getpass, 'getuser', return_value='other-account'), patch.object(dnd.runs, 'sessions', return_value={SID: dict(harness='codex')}):
            with self.assertRaises(ValueError): dnd.report_lines(SID, self.reply())
        self.assertEqual(list((dnd.root() / 'requests').glob('*.json')), [])

    def test_sensitive_option_labels_survive_direct_and_forward_storage(self):
        for direct in (True, False):
            text = self.reply().replace('task-1', f'task-{direct}').replace('先做離線驗證', 'password=synthetic-option')
            with patch.object(dnd, 'source', return_value=('source', direct)):
                dnd.report_lines(SID, text)
            if direct:
                value = dnd.request(next((dnd.root() / 'requests').glob('*.json')).stem)['content']
            else:
                entry = dnd.read(next((dnd.root() / 'items' / SID).glob('*.json')))['data']
                self.assertEqual(entry['text'], text)
                value = entry['report_choice']
            self.assertEqual(value['options'][0]['label'], 'password=synthetic-option')

    def test_mode_matrix_and_choice_dedupe_include_options(self):
        dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='dnd', lead_session=SID, lead_name='lead'))
        req = self.issued()
        self.assertFalse((dnd.root() / 'outbox' / (req['content']['req_id'] + '.json')).exists())
        self.assertTrue((dnd.root() / 'backlog' / (req['content']['req_id'] + '.json')).exists())
        dnd.report_lines(SID, self.reply())
        self.assertEqual(len(list((dnd.root() / 'requests').glob('*.json'))), 1)
        self.issued(self.reply().replace('先做離線驗證', '先讀報告'))
        self.assertEqual(len(list((dnd.root() / 'requests').glob('*.json'))), 2)
        self.issued(self.reply('🔴'))
        red_ids = [dnd.request(p.stem)['content']['req_id'] for p in (dnd.root() / 'requests').glob('*.json') if dnd.request(p.stem)['content']['level'] == 'red']
        self.assertTrue(red_ids)
        self.assertTrue((dnd.root() / 'outbox' / (red_ids[0] + '.json')).exists())

    def test_twenty_three_options_and_two_controls_fit_and_twenty_four_is_plain(self):
        keys = list('abcdefghijklmnopqrstuvw')
        line = self.reply().splitlines()[0].replace('a／b', '／'.join(keys))
        text = line + '\n' + '\n'.join(key + '. 選項 ' + key for key in keys)
        req = self.issued(text)
        components = bot.view(req).to_components()
        self.assertEqual(len(components), 5)
        self.assertEqual(sum(len(row['components']) for row in components), 25)
        self.assertEqual([b['label'] for b in components[-1]['components']][-2:], ['回終端機再說', '輸入回覆'])
        overflow = text.replace('選 ' + '／'.join(keys), '選 ' + '／'.join(keys + ['x'])) + '\nx. 太多'
        self.assertIsNone(dnd.report_options(overflow))
        self.assertEqual(dnd.report_lines(SID, overflow)['notifications'], 1)
        entries = [dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual(sum(entry['kind'] == 'notification' and entry['text'] == overflow for entry in entries), 1)

    def test_long_option_labels_keep_full_result_without_oversized_message(self):
        req = self.issued(self.reply().splitlines()[0] + '\na. ' + '甲' * 600 + '\nb. ' + '乙' * 600)
        buttons = [button for row in bot.view(req).to_components() for button in row['components']]
        self.assertTrue(all(len(button['label']) <= 80 for button in buttons))
        accepted, interaction = self.click(req, 'o0')
        self.assertTrue(accepted)
        self.assertLessEqual(len(interaction.response.edited[0]['content']), 2000)
        self.assertEqual(len(dnd.read(dnd.root() / 'decided' / (req['content']['req_id'] + '.json'))['selection_text']), 600)


if __name__ == '__main__':
    unittest.main()
