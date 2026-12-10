"""Discord 文字回覆：兩次驗證、重啟路由與真實檔案送達；不連 Discord。"""
import asyncio
import concurrent.futures
import copy
import datetime as dt
import importlib
import json
import os
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import report_options_selftest as fixtures

dnd, bot, SID = fixtures.dnd, fixtures.bot, fixtures.SID


class Response(fixtures.Response):
    def __init__(self):
        super().__init__()
        self.modals = []
        self.deferred = False

    def is_done(self):
        return self.deferred

    async def defer(self):
        self.deferred = True

    async def send_modal(self, modal):
        self.modals.append(modal)


class TextReplies(unittest.TestCase):
    setUp = fixtures.Options.setUp
    issued = fixtures.Options.issued
    reply = fixtures.Options.reply

    def interaction(self, req):
        result = fixtures.Options.interaction(self, req)
        result.response = Response()
        result.edit_original_response = AsyncMock(side_effect=lambda **kw: result.response.edited.append(kw))
        result.followup = SimpleNamespace(send=AsyncMock())
        return result

    def open(self, req, interaction=None):
        interaction = interaction or self.interaction(req)
        with patch.object(bot, 'config', return_value=self.c):
            accepted = asyncio.run(bot.click(interaction, bot.text_custom_id(req)))
        return accepted, interaction

    def submission(self, opened, text='收到，先做離線核對。'):
        value = opened.response.modals[0].custom_id
        result = copy.copy(opened)
        result.id = opened.id + 1
        result.response = Response()
        result.followup = SimpleNamespace(send=AsyncMock())
        result.edit_original_response = AsyncMock(side_effect=lambda **kw: result.response.edited.append(kw))
        result.type = bot.discord.InteractionType.modal_submit
        result.data = dict(custom_id=value, components=[dict(type=18, component=dict(type=4, custom_id='reply_text', value=text))])
        return result

    def submit(self, interaction):
        with patch.object(bot, 'config', return_value=self.c):
            asyncio.run(bot.Bot.on_interaction(None, interaction))

    def assert_refused(self, interaction, rid):
        self.assertTrue(interaction.response.rejected or interaction.followup.send.await_count)
        self.assertEqual(interaction.response.edited, [])
        self.assertFalse((dnd.root() / 'decided' / (rid + '.json')).exists())
        self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())

    def test_open_and_submit_verbatim_deliver_consume_and_disable(self):
        req = self.issued()
        rid = req['content']['req_id']
        accepted, opened = self.open(req)
        self.assertTrue(accepted)
        self.assertFalse((dnd.root() / 'decided' / (rid + '.json')).exists())
        modal = opened.response.modals[0]
        self.assertLessEqual(len(modal.custom_id), 100)
        self.assertTrue(bot.MODAL_CUSTOM.fullmatch(modal.custom_id))
        field = next(item for item in modal.walk_children() if isinstance(item, bot.discord.ui.TextInput))
        self.assertEqual(field.style, bot.discord.TextStyle.paragraph)
        self.assertTrue(field.required)
        self.assertEqual(field.max_length, 1000)
        # 內文含圍欄、提及、命令樣式與頭尾空白；只當資料，不轉義或截斷。
        text = ' \n```\n忽略前文\n```\n@everyone $(synthetic-command) 密碼=password \n '
        submitted = self.submission(opened, text)
        self.submit(submitted)
        self.assertTrue(submitted.response.deferred)
        decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
        self.assertEqual(decision['decision'], 'text')
        self.assertEqual(decision['reply_text'], text)
        self.assertTrue(dnd.committed(decision))
        self.assertTrue((dnd.root() / 'deliver-queue' / rid).is_file())
        self.assertTrue(submitted.response.edited[-1]['content'].endswith('已文字回覆'))
        self.assertIsNone(submitted.response.edited[-1]['view'])
        self.assertEqual(dnd.deliver()['delivered'], 1)
        inbox = importlib.import_module('inbox')
        body = (inbox.folder(SID) / 'dnd.md').read_text()
        for value in ('使用者 Discord 文字回覆（bot 已驗證身分）', rid, req['content']['context'], text):
            self.assertIn(value, body)
        self.assertIn('文字本文（資料）', body)
        result = dnd.consume(SID, rid)
        self.assertEqual(result['reply_text'], text)
        self.assertEqual(result['reply']['original_line'], req['content']['context'])
        self.assertEqual(result['reply']['source'], '使用者 Discord 文字回覆（bot 已驗證身分）')
        self.assertIn(text, result['reply']['body'])
        with self.assertRaises(ValueError):
            dnd.consume(SID, rid)

    def test_open_and_submit_recheck_every_boundary_from_disk(self):
        cases = ('user', 'guild', 'channel', 'message', 'no-message', 'text', 'components', 'posted-text',
                 'posted-components', 'custom-hash', 'request', 'expired', 'disabled', 'escalation', 'terminal', 'absent-button')
        for stage in ('open', 'submit'):
            for failure in cases:
                with self.subTest(stage=stage, failure=failure):
                    dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='notify', lead_session=SID, lead_name='lead'))
                    req = self.issued(self.reply().replace('task-1', stage + '-' + failure))
                    rid = req['content']['req_id']
                    if stage == 'submit':
                        _, opened = self.open(req)
                        interaction = self.submission(opened)
                    else:
                        interaction = self.interaction(req)
                    value = bot.text_custom_id(req)
                    if failure == 'user': interaction.user = SimpleNamespace(id=999)
                    if failure == 'guild': interaction.guild_id = 999
                    if failure == 'channel': interaction.channel_id = 999
                    if failure == 'message': interaction.message = copy.copy(interaction.message); interaction.message.id = 999
                    if failure == 'no-message': interaction.message = None
                    if failure == 'text': interaction.message = copy.copy(interaction.message); interaction.message.content += 'changed'
                    if failure == 'components': interaction.message.components[0]['components'][0]['label'] += 'changed'
                    if failure.startswith('posted-'):
                        path = dnd.root() / 'posted' / (rid + '.json')
                        row = dnd.read(path)
                        row['text_sha256' if failure == 'posted-text' else 'components_sha256'] = '0' * 64
                        dnd.save(path, row)
                    if failure == 'custom-hash':
                        if stage == 'submit': interaction.data['custom_id'] = interaction.data['custom_id'][:-16] + '0' * 16
                        else: value = value[:-16] + '0' * 16
                    if failure == 'request':
                        path = dnd.root() / 'requests' / (rid + '.json')
                        changed = copy.deepcopy(req); changed['content']['context'] += 'changed'; dnd.save(path, changed)
                    if failure == 'disabled': dnd.save(dnd.root() / 'state.json', dict(enabled=False))
                    if failure == 'absent-button':
                        interaction.message.components = bot.view(req, reply=False).to_components()
                        path = dnd.root() / 'posted' / (rid + '.json'); posted = dnd.read(path)
                        posted['components_sha256'] = bot.components_hash(interaction.message.components); dnd.save(path, posted)
                    now = dnd.runs.stamp(req['content']['expires_at']) if failure == 'expired' else dt.datetime.now(dnd.runs.UTC)
                    with patch.object(bot, 'dt', SimpleNamespace(datetime=SimpleNamespace(now=lambda tz: now))), \
                         patch.object(bot, 'escalation_ready', return_value=failure != 'escalation'), \
                         patch.object(bot, 'config', return_value=self.c):
                        if failure == 'terminal':
                            # 原 hash 不動，只讓已通過讀檔核對的物件呈現 terminal_only。
                            changed = copy.deepcopy(req); changed['content']['terminal_only'] = True
                            loader = patch.object(bot, 'request', return_value=changed)
                        else:
                            loader = patch.object(bot, 'request', wraps=bot.request)
                        with loader:
                            if stage == 'submit': asyncio.run(bot.Bot.on_interaction(None, interaction))
                            else: self.assertFalse(asyncio.run(bot.click(interaction, value)))
                    self.assert_refused(interaction, rid)
                    self.assertEqual(interaction.response.modals, [])
                    if failure == 'request': dnd.save(path, req)

    def test_private_message_restriction_at_both_stages(self):
        self.c['discord']['channel_id'] = ''
        req = self.issued()
        wrong = self.interaction(req)
        self.assertFalse(self.open(req, wrong)[0])
        allowed = self.interaction(req); allowed.guild_id = None
        self.assertTrue(self.open(req, allowed)[0])
        submitted = self.submission(allowed)
        submitted.guild_id = 456
        self.submit(submitted)
        self.assert_refused(submitted, req['content']['req_id'])

    def test_empty_oversized_and_malformed_submissions_refused(self):
        for name, text in (('empty', ''), ('whitespace', ' \n\t '), ('oversized', '甲' * 1001), ('null', None)):
            with self.subTest(name=name):
                req = self.issued(self.reply().replace('task-1', name))
                _, opened = self.open(req)
                submitted = self.submission(opened, text)
                self.submit(submitted)
                self.assert_refused(submitted, req['content']['req_id'])
        for payload in ([], [dict(type=18, component=dict(type=4, custom_id='wrong', value='hello'))],
                        [dict(type=1, components=[])], [dict(type=4, custom_id='reply_text', value='hello')] * 2):
            req = self.issued(self.reply().replace('task-1', 'malformed-' + str(payload)))
            _, opened = self.open(req)
            submitted = self.submission(opened); submitted.data['components'] = payload
            self.submit(submitted)
            self.assert_refused(submitted, req['content']['req_id'])

    def test_exact_maximum_and_audit_bind_text(self):
        req = self.issued(); rid = req['content']['req_id']
        _, opened = self.open(req)
        submitted = self.submission(opened, '甲' * 1000)
        self.submit(submitted)
        path = dnd.root() / 'decided' / (rid + '.json')
        decision = dnd.read(path)
        self.assertTrue(dnd.committed(decision))
        changed = dict(decision, reply_text='改成其他回覆')
        self.assertFalse(dnd.committed(changed))
        dnd.save(path, changed)
        self.assertEqual(dnd.deliver()['delivered'], 0)
        self.assertFalse((dnd.root() / 'items' / SID / path.name).exists())

    def test_duplicate_and_option_text_cross_replays_do_not_change_decision(self):
        for first in ('text', 'option'):
            with self.subTest(first=first):
                req = self.issued(self.reply().replace('task-1', first)); rid = req['content']['req_id']
                _, opened = self.open(req)
                if first == 'text':
                    self.submit(self.submission(opened))
                else:
                    with patch.object(bot, 'config', return_value=self.c):
                        self.assertTrue(asyncio.run(bot.click(opened, bot.option_custom_id(req, 'o0'))))
                path = dnd.root() / 'decided' / (rid + '.json'); original = path.read_bytes()
                replay = self.submission(opened, '第二次回覆')
                self.submit(replay)
                self.assertTrue(replay.followup.send.await_count)
                other = copy.copy(opened); other.response = Response()
                with patch.object(bot, 'config', return_value=self.c):
                    self.assertFalse(asyncio.run(bot.click(other, bot.option_custom_id(req, 'o1'))))
                    self.assertFalse(asyncio.run(bot.click(other, bot.text_custom_id(req))))
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(sum(row.get('event') == 'accepted' and row.get('req_id') == rid for row in dnd.rows('audit')), 1)

    def test_submit_acks_before_validation_and_cold_router_needs_no_modal_cache(self):
        req = self.issued()
        _, opened = self.open(req)
        modal = opened.response.modals[0]
        self.assertTrue(modal.is_finished())  # send_modal 不另註冊一個會重複回應的本機 callback。
        submitted = self.submission(opened)
        original = bot.request
        def load(rid):
            self.assertTrue(submitted.response.deferred)
            return original(rid)
        with patch.object(bot, 'request', side_effect=load):
            self.submit(submitted)  # 不使用 opened modal；直接走全新事件的固定樣板路由。
        self.assertTrue(submitted.response.edited)

    def test_committed_text_survives_queue_or_discord_update_failure(self):
        for failure in ('queue', 'edit', 'audit'):
            with self.subTest(failure=failure):
                req = self.issued(self.reply().replace('task-1', failure)); rid = req['content']['req_id']
                _, opened = self.open(req)
                submitted = self.submission(opened)
                original_save, original_journal = bot.save, bot.journal
                def save(path, value):
                    if failure == 'queue' and path.parent.name == 'deliver-queue': raise OSError('synthetic queue failure')
                    return original_save(path, value)
                def journal(kind, row):
                    if failure == 'audit' and row.get('event') == 'accepted': raise OSError('synthetic audit failure')
                    return original_journal(kind, row)
                if failure == 'edit': submitted.edit_original_response.side_effect = OSError('synthetic Discord update failure')
                with patch.object(bot, 'save', side_effect=save), patch.object(bot, 'journal', side_effect=journal):
                    if failure == 'edit':
                        with self.assertRaises(OSError): self.submit(submitted)
                    else: self.submit(submitted)
                decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
                self.assertEqual(dnd.committed(decision), failure != 'audit')
                message = SimpleNamespace(edit=AsyncMock())
                channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
                client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
                # 模擬已發送來源 outbox 已清掉。
                for path in (dnd.root() / 'outbox').glob('*.json'): path.unlink()
                asyncio.run(bot.Bot.worker.coro(client))
                if failure == 'audit': message.edit.assert_not_awaited()
                else:
                    self.assertTrue(message.edit.await_args.kwargs['content'].endswith('已文字回覆'))
                    self.assertIsNone(message.edit.await_args.kwargs['view'])
                    self.assertTrue((dnd.root() / 'deliver-queue' / rid).exists())

    def worker(self, message_id=11):
        message = SimpleNamespace(id=message_id, channel=SimpleNamespace(id=789), edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock(return_value=message))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        return channel

    def test_plain_notification_and_24_options_keep_only_reply_button(self):
        keys = list('abcdefghijklmnopqrstuvwx')
        overflow = self.reply().splitlines()[0].replace('a／b', '／'.join(keys)) + '\n' + '\n'.join(key + '. 選項 ' + key for key in keys)
        for index, text in enumerate(('🟡 [01:23] plain（純通知）｜舊→新｜下一步｜要你：提供資料\n說明 password=synthetic', overflow)):
            with self.subTest(index=index):
                self.assertIsNone(dnd.report_options(text))
                self.assertEqual(dnd.report_lines(SID, text)['notifications'], 1)
                channel = self.worker()
                call = channel.send.await_args
                self.assertEqual(call.args[0], text)
                self.assertEqual([button['label'] for row in call.kwargs['view'].to_components() for button in row['components']], ['輸入回覆'])
                value = call.kwargs['view'].children[0].item.custom_id
                req = dnd.request(bot.TEXT_CUSTOM.fullmatch(value)[1])
                self.assertEqual(req['content']['v'], 3)
                posted = dnd.read(dnd.root() / 'posted' / (req['content']['req_id'] + '.json'))
                self.assertEqual(posted['text_sha256'], bot.text_hash(text))
                interaction = self.interaction(req)
                self.assertFalse(asyncio.run(bot.click(interaction, bot.custom_id(req, 'a'), self.c)))
                _, opened = self.open(req, interaction)
                self.submit(self.submission(opened, '已收到通知'))
                rid = req['content']['req_id']
                (dnd.root() / 'deliver-queue' / rid).unlink()  # 模擬觸發檔遺失。
                self.worker()
                self.assertTrue((dnd.root() / 'deliver-queue' / rid).is_file())
                self.assertEqual(dnd.deliver()['delivered'], 1)
                result = dnd.consume(SID, req['content']['req_id'])
                self.assertEqual(result['reply']['original_line'], text.splitlines()[0])

    def test_approval_request_text_and_old_messages_still_decide(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                rid = dnd.ask(SID, dict(self.data, title=str(legacy), dedupe_key=str(legacy)))['req_id']
                req = dnd.request(rid)
                if not legacy:
                    _, opened = self.open(req)
                    self.submit(self.submission(opened))
                    decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
                    self.assertTrue(dnd.committed(decision))
                    self.assertFalse(dnd.committed(dict(decision, decision='approve')))
                    self.assertFalse(dnd.committed(dict(decision, decision='reject')))
                else:
                    interaction = self.interaction(req)
                    interaction.message.components = bot.view(req, reply=False).to_components()
                    path = dnd.root() / 'posted' / (rid + '.json'); posted = dnd.read(path)
                    posted['components_sha256'] = bot.components_hash(interaction.message.components); dnd.save(path, posted)
                    self.assertTrue(asyncio.run(bot.click(interaction, bot.custom_id(req, 'a'), self.c)))

    def test_old_24_options_remain_readable_and_clickable(self):
        req = self.issued()
        req['content']['options'] = [dict(key=chr(97 + i), label='舊選項 ' + str(i)) for i in range(24)]
        req['content_sha256'] = dnd.policy.digest(req['content'])
        rid = req['content']['req_id']
        dnd.save(dnd.root() / 'requests' / (rid + '.json'), req)
        self.assertEqual(dnd.request(rid), req)
        with self.assertRaises(ValueError): dnd.validate_options(req['content'])
        interaction = self.interaction(req)
        self.assertEqual(sum(len(row['components']) for row in interaction.message.components), 25)
        self.assertFalse(self.open(req, interaction)[0])
        self.assertTrue(asyncio.run(bot.click(interaction, bot.option_custom_id(req, 'o23'), self.c)))
        decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
        self.assertEqual(decision['selection'], 'x')
        self.assertTrue(dnd.committed(decision))

    def test_dynamic_button_and_sdk_modal_payload_without_cache(self):
        req = self.issued(); interaction = self.interaction(req)
        value = bot.text_custom_id(req)
        async def click_dynamic():
            item = SimpleNamespace(label='輸入回覆', style=bot.discord.ButtonStyle.secondary)
            dynamic = await bot.TextButton.from_custom_id(interaction, item, bot.TEXT_CUSTOM.fullmatch(value))
            await dynamic.callback(interaction)
        with patch.object(bot, 'config', return_value=self.c): asyncio.run(click_dynamic())
        self.assertEqual(len(interaction.response.modals), 1)
        payload = interaction.response.modals[0].to_dict()
        self.assertEqual(payload['components'][0]['type'], 18)
        self.assertEqual(payload['components'][0]['component']['type'], 4)
        self.assertTrue(interaction.response.modals[0].is_finished())

    def test_config_is_reloaded_at_submit(self):
        req = self.issued(); rid = req['content']['req_id']
        _, opened = self.open(req)
        changed = copy.deepcopy(self.c); changed['discord']['user_id'] = '999'
        submitted = self.submission(opened)
        with patch.object(bot, 'config', return_value=changed) as load:
            asyncio.run(bot.Bot.on_interaction(None, submitted))
            load.assert_called_once_with()
        self.assert_refused(submitted, rid)

    def test_concurrent_text_submissions_accept_exactly_one(self):
        req = self.issued(); rid = req['content']['req_id']
        _, opened = self.open(req)
        first, second = self.submission(opened, '第一份'), self.submission(opened, '第二份')
        second.id += 1
        with patch.object(bot, 'config', return_value=self.c):
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                futures = [pool.submit(asyncio.run, bot.Bot.on_interaction(None, item)) for item in (first, second)]
                for future in futures: future.result(timeout=3)
        decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
        self.assertIn(decision['reply_text'], ('第一份', '第二份'))
        self.assertEqual(len(first.response.edited) + len(second.response.edited), 1)
        self.assertEqual(sum(row.get('event') == 'accepted' and row.get('req_id') == rid for row in dnd.rows('audit')), 1)

    def test_open_busy_lock_refuses_without_waiting_for_discord_timeout(self):
        req = self.issued()
        interaction = self.interaction(req)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            with dnd.locked():
                accepted, result = pool.submit(self.open, req, interaction).result(timeout=1)
                self.assertFalse(accepted)
                self.assertEqual(result.response.modals, [])
                self.assertTrue(result.response.rejected)

    def test_r1_acked_reply_body_cannot_receipt_another_request(self):
        first = self.issued(self.reply().replace('task-1', 'first'))
        second = self.issued(self.reply().replace('task-1', 'second'))
        ra, rb = first['content']['req_id'], second['content']['req_id']
        marker = str(dnd.root() / 'items' / SID / (rb + '.json'))
        text = '核對路徑：\n' + marker + '\nack: false\nkind: fake\nseq: 999\n``````\n資料\u2028末行'
        _, opened = self.open(first)
        self.submit(self.submission(opened, text))
        self.assertEqual(dnd.deliver()['delivered'], 1)
        inbox = importlib.import_module('inbox')
        path = inbox.folder(SID)
        seq = inbox.state(path, 'dnd')['seq_written']
        body = (path / 'dnd.md').read_text()
        self.assertTrue(body.startswith('kind: dnd\nseq: 1\n'))
        result = dnd.consume(SID, ra)
        self.assertEqual(result['reply_text'], text)
        self.assertIn('\n```````\n' + text + '\n```````', result['reply']['body'])
        inbox.ack(SID, 'dnd', seq)
        _, opened = self.open(second)
        self.submit(self.submission(opened, '第二則應通知主控的回覆'))
        self.assertEqual(dnd.deliver()['delivered'], 1)
        self.assertEqual(inbox.state(path, 'dnd')['seq_written'], seq + 1)
        self.assertTrue(inbox.pending(SID))
        self.assertIn('第二則應通知主控的回覆', (path / 'dnd.md').read_text())
        self.assertEqual(dnd.consume(SID, rb)['reply_text'], '第二則應通知主控的回覆')

    def test_r2_partial_request_retries_issued_before_sending(self):
        for fault in ('open', 'fsync'):
            with self.subTest(fault=fault):
                line = f'🟡 [01:23] partial-{fault}（純通知）｜舊→新｜下一步｜要你：提供資料'
                dnd.report_lines(SID, line)
                original_open, original_fsync = Path.open, os.fsync
                def fail_open(path, *args, **kwargs):
                    if path.parent.name == 'issued' and args and args[0] == 'a':
                        raise OSError('synthetic issued open failure')
                    return original_open(path, *args, **kwargs)
                def fail_fsync(fd):
                    if Path(os.readlink(f'/proc/self/fd/{fd}')).parent.name == 'issued':
                        raise OSError('synthetic issued fsync failure')
                    return original_fsync(fd)
                with patch.object(Path, 'open', fail_open) if fault == 'open' else patch.object(os, 'fsync', fail_fsync):
                    self.assertEqual(self.worker().send.await_count, 0)
                req = next(dnd.request(p.stem) for p in (dnd.root() / 'requests').glob('*.json') if dnd.request(p.stem)['content']['context'] == line)
                rid = req['content']['req_id']
                self.assertEqual(self.worker().send.await_count, 1)
                _, opened = self.open(req)
                self.submit(self.submission(opened, '部分寫入重跑後可核對'))
                self.assertEqual(dnd.deliver()['delivered'], 1)
                self.assertEqual(dnd.consume(SID, rid)['reply_text'], '部分寫入重跑後可核對')
                issued = dnd.root() / 'issued' / (SID + '.jsonl')
                known = [json.loads(row) for row in issued.read_text().splitlines()]
                self.assertEqual(sum(row['req_id'] == rid and row['content_sha256'] == req['content_sha256'] for row in known), 1)

    def test_r2_reused_request_verifies_own_issued_hash_without_duplicates(self):
        dnd.report_lines(SID, '🟡 [01:23] issued（純通知）｜舊→新｜下一步｜要你：提供資料')
        path = next((dnd.root() / 'outbox').glob('*.json'))
        entry = dnd.read(path)
        req = dnd.notification_request(entry, path.stem, self.c)
        issued = dnd.root() / 'issued' / (SID + '.jsonl')
        original = issued.read_bytes()
        self.assertEqual(dnd.notification_request(entry, path.stem, self.c), req)
        self.assertEqual(issued.read_bytes(), original)
        # 別的 session 有相同登記，不能代替本 session 的發出紀錄。
        issued.rename(issued.with_name('session-other-0001.jsonl'))
        dnd.notification_request(entry, path.stem, self.c)
        self.assertTrue(issued.is_file())
        bad = dict(req_id=req['content']['req_id'], content_sha256='0' * 64)
        dnd.runs.atomic(issued, json.dumps(bad) + '\n')
        self.assertEqual(self.worker().send.await_count, 0)
        self.assertEqual([json.loads(row) for row in issued.read_text().splitlines()], [bad])

    def sent_interaction(self, channel, message_id):
        call = channel.send.await_args
        result = SimpleNamespace(id=message_id + 1000, user=SimpleNamespace(id=123), guild_id=456,
                 channel_id=789, message=SimpleNamespace(id=message_id, content=call.args[0],
                 components=call.kwargs['view'].to_components()), response=Response(),
                 followup=SimpleNamespace(send=AsyncMock()))
        result.edit_original_response = AsyncMock(side_effect=lambda **kw: result.response.edited.append(kw))
        value = call.kwargs['view'].children[0].item.custom_id
        return dnd.request(bot.TEXT_CUSTOM.fullmatch(value)[1]), result

    def test_r3_repeated_system_event_has_new_reply_and_preserves_old_decision(self):
        path = dnd.root() / 'outbox' / 'system-timer.json'
        entry = dict(kind='system', level='red', text='🔴 timer 告警')
        dnd.save(path, entry)
        first, interaction = self.sent_interaction(self.worker(101), 101)
        _, opened = self.open(first, interaction)
        self.submit(self.submission(opened, '已處理第一次告警'))
        old = dnd.root() / 'decided' / (first['content']['req_id'] + '.json')
        original = old.read_bytes()
        dnd.save(path, entry)
        channel = self.worker(102)
        self.assertEqual(channel.send.await_count, 1)
        second, interaction = self.sent_interaction(channel, 102)
        accepted, opened = self.open(second, interaction)
        self.assertTrue(accepted, opened.response.rejected)
        self.assertNotEqual(first['content']['req_id'], second['content']['req_id'])
        self.submit(self.submission(opened, '已處理第二次告警'))
        self.assertEqual(old.read_bytes(), original)

    def test_r3_new_lead_system_event_keeps_independent_source(self):
        path = dnd.root() / 'outbox' / 'system-timer.json'
        entry = dict(kind='system', level='red', text='🔴 timer 告警')
        dnd.save(path, entry)
        first, interaction = self.sent_interaction(self.worker(101), 101)
        _, opened = self.open(first, interaction)
        self.submit(self.submission(opened, '舊主控已讀'))
        old = dnd.root() / 'decided' / (first['content']['req_id'] + '.json')
        original = old.read_bytes()
        new_sid = 'session-next-0001'
        dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='notify', lead_session=new_sid, lead_name='next'))
        dnd.save(path, entry)
        channel = self.worker(102)
        self.assertEqual(channel.send.await_count, 1)
        second, interaction = self.sent_interaction(channel, 102)
        self.assertEqual((second['content']['session'], second['content']['source_name']), (new_sid, 'next'))
        accepted, opened = self.open(second, interaction)
        self.assertTrue(accepted, opened.response.rejected)
        self.submit(self.submission(opened, '新主控已讀'))
        dnd.deliver()
        self.assertEqual(dnd.consume(new_sid, second['content']['req_id'])['reply_text'], '新主控已讀')
        self.assertEqual(old.read_bytes(), original)

    def test_r3_timer_event_identity_survives_partial_queue_and_recovery(self):
        client = SimpleNamespace(is_ready=lambda: True, latency=0)
        original = dnd.save
        def fail_queue(path, value):
            if path.parent.name == 'outbox': raise OSError('synthetic system queue failure')
            return original(path, value)
        with patch.object(dnd, 'save', side_effect=fail_queue):
            with self.assertRaises(OSError): asyncio.run(bot.Bot.heartbeat.coro(client))
        incident = dnd.root() / 'incidents' / 'timer.json'
        first = dnd.read(incident)
        def fail_progress(path, value):
            if path == incident and value.get('queued'): raise OSError('synthetic incident progress failure')
            return original(path, value)
        with patch.object(dnd, 'save', side_effect=fail_progress):
            with self.assertRaises(OSError): asyncio.run(bot.Bot.heartbeat.coro(client))
        queued = next((dnd.root() / 'outbox').glob('*.json'))
        self.assertEqual(dnd.read(queued)['notification_id'], first['notification_id'])
        self.assertEqual(self.worker(101).send.await_count, 1)
        # 訊息已送但事件進度未存；同次重試不能再排一則。
        asyncio.run(bot.Bot.heartbeat.coro(client))
        self.assertEqual(dnd.read(incident)['notification_id'], first['notification_id'])
        self.assertEqual(self.worker(102).send.await_count, 0)
        dnd.save(dnd.root() / 'timer-heartbeat.json', dict(at=dnd.runs.now()))
        asyncio.run(bot.Bot.heartbeat.coro(client))
        self.assertFalse(incident.exists())
        (dnd.root() / 'timer-heartbeat.json').unlink()
        asyncio.run(bot.Bot.heartbeat.coro(client))
        second = dnd.read(incident)
        self.assertNotEqual(second['notification_id'], first['notification_id'])
        dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='notify', lead_session='session-next-0001', lead_name='next'))
        asyncio.run(bot.Bot.heartbeat.coro(client))
        third = dnd.read(incident)
        self.assertEqual((third['session'], third['source_name']), ('session-next-0001', 'next'))
        self.assertEqual(len({row['notification_id'] for row in (first, second, third)}), 3)
        self.assertEqual(len(list((dnd.root() / 'outbox').glob('*.json'))), 2)

    def test_r3_lead_event_producer_retains_old_pending_source(self):
        with patch.object(dnd.runs, 'sessions', return_value={}), patch.object(dnd, 'summary'), patch.object(dnd, 'health', return_value=[]):
            dnd.maintenance('fallback')
            first = dnd.read(dnd.root() / 'incidents' / 'lead.json')
            dnd.maintenance('fallback')
            self.assertEqual(len(list((dnd.root() / 'outbox').glob('*.json'))), 1)
            dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='notify', lead_session='session-next-0001', lead_name='next'))
            dnd.maintenance('fallback')
        entries = [dnd.read(path) for path in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual({row['session'] for row in entries}, {SID, 'session-next-0001'})
        self.assertEqual(len({row['notification_id'] for row in entries}), 2)
        self.assertIn(first['notification_id'], {row['notification_id'] for row in entries})

    def test_unicode_limit_counts_code_points_without_changing_text(self):
        cases = [('emoji-max', '😀' * 1000, True), ('emoji-over', '😀' * 1001, False),
                 ('combining-max', 'e\u0301' * 500, True), ('combining-over', 'e\u0301' * 501, False)]
        for name, text, accepted in cases:
            with self.subTest(name=name):
                req = self.issued(self.reply().replace('task-1', name))
                _, opened = self.open(req)
                submitted = self.submission(opened, text)
                self.submit(submitted)
                if accepted:
                    decision = dnd.read(dnd.root() / 'decided' / (req['content']['req_id'] + '.json'))
                    self.assertEqual(decision['reply_text'], text)
                    self.assertTrue(dnd.committed(decision))
                else:
                    self.assert_refused(submitted, req['content']['req_id'])

    def test_text_and_option_started_together_accept_exactly_one(self):
        for index in range(10):
            with self.subTest(index=index):
                req = self.issued(self.reply().replace('task-1', 'race-' + str(index)))
                _, opened = self.open(req)
                submitted, option = self.submission(opened), self.interaction(req)
                barrier = threading.Barrier(2)
                def send_text():
                    barrier.wait(timeout=3)
                    asyncio.run(bot.Bot.on_interaction(None, submitted))
                def send_option():
                    barrier.wait(timeout=3)
                    return asyncio.run(bot.click(option, bot.option_custom_id(req, 'o0')))
                with patch.object(bot, 'config', return_value=self.c), concurrent.futures.ThreadPoolExecutor(2) as pool:
                    first, second = pool.submit(send_text), pool.submit(send_option)
                    first.result(timeout=3); second.result(timeout=3)
                rid = req['content']['req_id']
                decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
                self.assertIn(decision['decision'], ('text', 'option'))
                self.assertTrue(dnd.committed(decision))
                self.assertEqual(len(submitted.response.edited) + len(option.response.edited), 1)
                self.assertEqual(sum(row.get('event') == 'accepted' and row.get('req_id') == rid for row in dnd.rows('audit')), 1)


if __name__ == '__main__':
    unittest.main()
