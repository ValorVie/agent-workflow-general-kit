"""bot 假互動、並行點擊與 AST 邊界；不建立 Client、不連 Discord。"""
import ast
import asyncio
import concurrent.futures
import copy
import datetime as dt
import fcntl
import json
import io
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dnd_selftest import Dnd, SID
import dnd
import dnd_bot as bot


class TokenTest(unittest.TestCase):
    def test_stdin_read_once_closed_before_start(self):
        stream = io.StringIO('  synthetic-stdin-token \n')
        with patch.object(stream, 'read', wraps=stream.read) as read, patch('builtins.open', return_value=stream) as stdin, patch.object(bot, 'Bot') as factory:
            def start(token, **kwargs):
                self.assertTrue(stream.closed)
                self.assertEqual(token, 'synthetic-stdin-token')
                self.assertEqual(kwargs, {'log_handler': None})
            factory.return_value.run.side_effect = start
            self.assertEqual(bot.main(), 0)
            stdin.assert_called_once_with(0, encoding='utf-8')
            read.assert_called_once_with()
            factory.return_value.run.assert_called_once()
        self.assertTrue(stream.closed)

    def test_stdin_descriptor_closed_in_real_process(self):
        bootstrap = '''import os, sys
from types import SimpleNamespace
import dnd_bot as bot
def start(*args, **kwargs):
    try:
        os.fstat(0)
    except OSError:
        print('STARTED')
    else:
        raise AssertionError('stdin descriptor still open')
bot.Bot = lambda: SimpleNamespace(run=start)
sys.exit(bot.main())
'''
        p = subprocess.run([sys.executable, '-c', bootstrap], input='synthetic-stdin-token', cwd=Path(bot.__file__).parent, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), 'STARTED')

    def test_invalid_stdin_exits_without_contents(self):
        # 即使驗證被改壞，也只進替身，不能連上 Discord。
        bootstrap = '''import builtins, io, sys
from types import SimpleNamespace
from unittest.mock import Mock
import dnd_bot as bot
if sys.argv[1] == 'error':
    message = sys.stdin.read()
    stream = io.StringIO()
    stream.read = Mock(side_effect=OSError(message))
    builtins.open = Mock(return_value=stream)
bot.Bot = lambda: SimpleNamespace(run=lambda *args, **kwargs: print('STARTED'))
sys.exit(bot.main())
'''
        for case, value in [('empty', ''), ('spaces', ' \t\n'), ('multi', 'private-first\nprivate-second'), ('cr', 'private-first\rprivate-second'), ('error', 'private-read-error')]:
            with self.subTest(case=case):
                p = subprocess.run([sys.executable, '-c', bootstrap, case], input=value, cwd=Path(bot.__file__).parent, capture_output=True, text=True)
                self.assertEqual(p.returncode, 1)
                self.assertNotIn('STARTED', p.stdout + p.stderr)
                for secret in value.splitlines():
                    if secret.strip():
                        self.assertNotIn(secret, p.stdout + p.stderr)


class Response:
    def __init__(self):
        self.rejected = []
        self.edited = []

    def is_done(self):
        return False

    async def send_message(self, text, **kwargs):
        assert kwargs["ephemeral"]
        self.rejected.append(text)

    async def edit_message(self, **kwargs):
        self.edited.append(kwargs)


class BotTest(Dnd):
    def interaction(self, rid):
        req = dnd.request(rid)
        text = bot.render(req)
        components = [dict(type=1, components=[dict(type=2, style=2, label=label, custom_id=bot.custom_id(req, action))
                                               for action, label in [('a', '批准'), ('r', '拒絕')]])]
        posted = dict(status="posted", message_id="11", text_sha256=bot.text_hash(text))
        posted['components_sha256'] = bot.components_hash(components)
        dnd.save(dnd.root() / "posted" / (rid + ".json"), posted)
        return SimpleNamespace(id=22, user=SimpleNamespace(id=123), guild_id=456, channel_id=789,
                               message=SimpleNamespace(id=11, content=text, components=components), response=Response())

    def test_coloured_buttons_and_legacy_dynamic_items(self):
        for legacy in (False, True):
            for action in ('a', 'r'):
                with self.subTest(legacy=legacy, action=action):
                    rid = self.asked(title=f'{legacy}-{action}', dedupe_key=f'{legacy}-{action}')
                    req = dnd.request(rid)
                    interaction = self.interaction(rid)
                    if not legacy:
                        buttons = bot.view(req).to_components()
                        self.assertEqual([b['style'] for b in buttons[0]['components']], [3, 4, 2])
                        interaction.message.components = buttons
                    else:
                        expiry = req['content']['expires_at']
                        interaction.message.content = interaction.message.content.replace(dnd.display_time(expiry), expiry)
                    path = dnd.root() / 'posted' / (rid + '.json')
                    posted = dnd.read(path)
                    posted.update(text_sha256=bot.text_hash(interaction.message.content),
                                  components_sha256=bot.components_hash(interaction.message.components))
                    dnd.save(path, posted)
                    value = bot.custom_id(req, action)
                    item = bot.discord.Button(interaction.message.components[0]['components'][0 if action == 'a' else 1])
                    async def callback():
                        dynamic = await bot.DecisionButton.from_custom_id(interaction, item, bot.CUSTOM.fullmatch(value))
                        self.assertEqual(dynamic.item.custom_id, value)
                        self.assertEqual(dynamic.item.style, item.style)
                        await dynamic.callback(interaction)
                    with patch.object(bot, 'config', return_value=self.c):
                        asyncio.run(callback())
                    self.assertEqual(interaction.response.rejected, [])
                    decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
                    self.assertEqual(decision['decision'], 'approve' if action == 'a' else 'reject')
                    self.assertTrue(dnd.committed(decision))

    def test_worker_expires_and_removes_buttons_without_timer(self):
        at = dt.datetime.now(dnd.runs.UTC) - dt.timedelta(days=1)
        rid = dnd.ask(SID, self.data, at=at)['req_id']
        future = self.asked(title='future', dedupe_key='future')
        self.interaction(rid)
        self.interaction(future)
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        self.assertEqual(bot.Bot.worker.seconds, 5)
        original_decide = dnd.decide
        def decide(*args, **kwargs):
            with (dnd.root() / '.lock').open('a') as probe:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return original_decide(*args, **kwargs)
        with patch.object(dnd, 'decide', side_effect=decide) as deciding:
            for _ in range(2):
                asyncio.run(bot.Bot.worker.coro(client))
            deciding.assert_called_once_with(rid, 'expire', enqueue=True)
        decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
        self.assertEqual(decision['decision'], 'expire')
        self.assertTrue((dnd.root() / 'deliver-queue' / rid).is_file())
        self.assertFalse((dnd.root() / 'decided' / (future + '.json')).exists())
        message.edit.assert_awaited_once()
        self.assertIn('⌛ 已逾時；黃燈列入累積清單', message.edit.await_args.kwargs['content'])
        self.assertTrue((dnd.root() / 'backlog' / (rid + '.json')).exists())
        self.assertIsNone(message.edit.await_args.kwargs['view'])
        channel.send.assert_not_awaited()

    def test_8o1g_notification_expiry_does_not_reach_inbox(self):
        at = dt.datetime.now(dnd.runs.UTC) - dt.timedelta(days=1)
        rid = 'raaaaaaaaaa'
        dnd.issue_request(rid, SID, 'lead', self.data, self.c, at, notification=True)
        dnd.save(dnd.root() / 'posted' / (rid + '.json'), dict(status='posted', message_id='11'))
        dnd.expire_requests()
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(dnd.deliver()['delivered'], 0)
        self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
        self.assertFalse((dnd.root() / 'items' / SID / (rid + '.json')).exists())
        import inbox
        self.assertFalse((inbox.folder(SID) / 'dnd.md').exists())
        self.assertTrue(dnd.read(dnd.root() / 'posted' / (rid + '.json')).get('updated_at'))
        message.edit.assert_awaited_once()
        channel.send.assert_not_awaited()

    def test_8o1g_expiry_worker_and_delivery(self):
        at = dt.datetime.now(dnd.runs.UTC) - dt.timedelta(days=1)
        approval = dnd.ask(SID, self.data, at=at)['req_id']
        line = '🟡 [01:23] task-1（選路線）｜待決→待選｜下一步｜要你：選 a／b，建議 a'
        choice = dnd.report_options(line + '\na. 先做離線驗證\nb. 等回終端機再安排')
        option, notice = 'rcccccccccc', 'raaaaaaaaaa'
        dnd.issue_request(option, SID, 'lead', dict(self.data, context=line), self.c, at, choice=choice)
        dnd.issue_request(notice, SID, 'lead', self.data, self.c, at, notification=True)
        for rid in (approval, option, notice):
            dnd.save(dnd.root() / 'posted' / (rid + '.json'), dict(status='posted', message_id='11'))
        dnd.expire_requests()
        for rid in (approval, option):
            (dnd.root() / 'deliver-queue' / rid).unlink()  # 模擬觸發檔遺失，驗證補送。
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertEqual(message.edit.await_count, 3)
        self.assertTrue(dnd.read(dnd.root() / 'posted' / (notice + '.json')).get('updated_at'))
        self.assertFalse((dnd.root() / 'deliver-queue' / notice).exists())
        for rid in (approval, option):
            self.assertTrue((dnd.root() / 'deliver-queue' / rid).is_file())
        with patch.object(dnd.runs, 'sessions', return_value={}):
            self.assertEqual(dnd.deliver()['delivered'], 2)
        for rid in (approval, option):
            self.assertTrue((dnd.root() / 'items' / SID / (rid + '.json')).is_file())
        self.assertFalse((dnd.root() / 'items' / SID / (notice + '.json')).exists())
        import inbox
        self.assertNotIn(notice, (inbox.folder(SID) / 'dnd.md').read_text())
        channel.send.assert_not_awaited()

    def test_expiry_and_click_race_decides_once(self):
        for action in ('a', 'r'):
            with self.subTest(action=action):
                rid = self.asked(title=action, dedupe_key=action)
                interaction = self.interaction(rid)
                req = dnd.request(rid)
                expiry = dnd.runs.stamp(req['content']['expires_at'])
                barrier = threading.Barrier(2)
                def expire():
                    barrier.wait(timeout=5)
                    dnd.expire_requests(at=expiry)
                def click():
                    barrier.wait(timeout=5)
                    return self.run_click(interaction, bot.custom_id(req, action), at=expiry - dt.timedelta(seconds=1))
                with concurrent.futures.ThreadPoolExecutor(2) as pool:
                    expiring = pool.submit(expire)
                    clicking = pool.submit(click)
                    expiring.result(timeout=10)
                    accepted = clicking.result(timeout=10)
                path = dnd.root() / 'decided' / (rid + '.json')
                original = path.read_bytes()
                decision = dnd.read(path)
                self.assertEqual(decision['decision'], ('approve' if action == 'a' else 'reject') if accepted else 'expire')
                self.assertTrue(dnd.committed(decision))
                self.assertEqual(sum(r.get('event') == 'accepted' and r.get('req_id') == rid for r in dnd.rows('audit')), int(accepted))
                with patch.object(dnd.runs, 'sessions', return_value={}):
                    dnd.maintenance('fallback', at=expiry)
                dnd.expire_requests(at=expiry)
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse(self.run_click(interaction, bot.custom_id(req, action), at=expiry))

    def test_expiry_skips_busy_button_lock_and_retries(self):
        rid = self.asked()
        expiry = dnd.runs.stamp(dnd.request(rid)['content']['expires_at'])
        path = dnd.root() / 'decided' / (rid + '.json')
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            with dnd.locked():
                # bot 與 callback 共用事件迴圈；清掃不能等 callback 的網路回覆解鎖。
                pool.submit(dnd.expire_requests, at=expiry).result(timeout=1)
                self.assertFalse(path.exists())
        dnd.expire_requests(at=expiry)
        self.assertEqual(dnd.read(path)['decision'], 'expire')

    def test_r1_bad_decided_request_does_not_block_worker(self):
        bad = self.asked(title='bad', dedupe_key='bad')
        dnd.decide(bad, 'expire')
        good = self.asked(title='good', dedupe_key='good')
        self.interaction(good)
        dnd.decide(good, 'expire')
        pending = dnd.ask(SID, dict(self.data, title='pending', dedupe_key='pending'),
                          at=dt.datetime.now(dnd.runs.UTC) - dt.timedelta(days=1))['req_id']
        path = dnd.root() / 'requests' / (bad + '.json')
        corrupt = dnd.read(path)
        corrupt['content']['title'] = 'changed without updating hash'
        dnd.save(path, corrupt)
        original = path.read_bytes()
        original_decision = (dnd.root() / 'decided' / path.name).read_bytes()
        dnd.save(dnd.root() / 'outbox' / 'system-probe.json', dict(kind='system', level='red', text='合成通知'))
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        client.destination.assert_awaited_once()
        message.edit.assert_awaited_once()
        channel.send.assert_awaited_once()
        self.assertIn('已逾時', message.edit.await_args.kwargs['content'])
        self.assertEqual(dnd.read(dnd.root() / 'decided' / (pending + '.json'))['decision'], 'expire')
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual((dnd.root() / 'decided' / path.name).read_bytes(), original_decision)
        self.assertTrue(any(r.get('event') == 'expire_error' and r.get('req_id') == bad and r.get('needs_review')
                            for r in dnd.rows('audit')))
        with self.assertRaises(ValueError):
            dnd.request(bad)

    def test_r1_bad_pending_requests_are_preserved_without_decisions(self):
        cases = ('hash', 'json', 'shape', 'expiry', 'read')
        ids = {failure: self.asked(title=failure, dedupe_key=failure) for failure in cases}
        original_request = dnd.request
        for failure in cases:
            with self.subTest(failure=failure):
                rid = ids[failure]
                path = dnd.root() / 'requests' / (rid + '.json')
                req = dnd.request(rid)
                if failure == 'hash':
                    req['content']['title'] = 'changed without hash'
                    dnd.save(path, req)
                elif failure == 'json':
                    path.write_text('{')
                elif failure == 'shape':
                    dnd.save(path, {})
                elif failure == 'expiry':
                    req['content']['expires_at'] = 'invalid'
                    req['content_sha256'] = dnd.policy.digest(req['content'])
                    dnd.save(path, req)
                original = path.read_bytes()
                def load(value):
                    if failure == 'read' and value == rid:
                        raise PermissionError('synthetic unreadable request')
                    return original_request(value)
                with patch.object(dnd, 'request', side_effect=load):
                    dnd.expire_requests()
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse((dnd.root() / 'decided' / path.name).exists())
                self.assertTrue(any(r.get('event') == 'expire_error' and r.get('req_id') == rid and r.get('needs_review')
                                    for r in dnd.rows('audit')))

    def test_f1_changed_button_components_rejected(self):
        for failure in ('label', 'swap', 'remove', 'duplicate', 'style', 'disabled', 'emoji', 'posted'):
            with self.subTest(failure=failure):
                rid = self.asked(title=failure, dedupe_key=failure)
                interaction = self.interaction(rid)
                value = bot.custom_id(dnd.request(rid), 'a')
                buttons = interaction.message.components[0]['components']
                if failure == 'label': buttons[0]['label'] = '拒絕'
                if failure == 'swap': buttons[0]['custom_id'], buttons[1]['custom_id'] = buttons[1]['custom_id'], buttons[0]['custom_id']
                if failure == 'remove': buttons.pop()
                if failure == 'duplicate': buttons.append(copy.deepcopy(buttons[0]))
                if failure == 'style': buttons[0]['style'] = 5
                if failure == 'disabled': buttons[0]['disabled'] = True
                if failure == 'emoji': buttons[0]['emoji'] = dict(name='✅')
                if failure == 'posted':
                    path = dnd.root() / 'posted' / (rid + '.json')
                    old = dnd.read(path); old.pop('components_sha256', None); dnd.save(path, old)
                async def callback():
                    button = await bot.DecisionButton.from_custom_id(interaction, SimpleNamespace(label=buttons[0]['label'], style=bot.discord.ButtonStyle.secondary), bot.CUSTOM.fullmatch(value))
                    await button.callback(interaction)
                with patch.object(bot, 'config', return_value=self.c):
                    asyncio.run(callback())
                self.assertTrue(interaction.response.rejected)
                self.assertFalse((dnd.root() / 'decided' / (rid + '.json')).exists())

    def run_click(self, interaction, value, **kwargs):
        return asyncio.run(bot.click(interaction, value, c=self.c, **kwargs))

    def test_fake_interaction_rejects(self):
        variants = ("user", "guild", "channel", "message", "expired", "hash", "request", "text", "disabled", "disk", "custom")
        for failure in variants:
            with self.subTest(failure=failure):
                rid = self.asked(title=failure, dedupe_key=failure)
                interaction = self.interaction(rid)
                value = bot.custom_id(dnd.request(rid), "a")
                options = {}
                if failure == "user": interaction.user.id = 999
                if failure == "guild": interaction.guild_id = 999
                if failure == "channel": interaction.channel_id = 999
                if failure == "message": interaction.message.id = 999
                if failure == "expired": options["at"] = dt.datetime.now(dnd.runs.UTC) + dt.timedelta(days=1)
                if failure == "hash": value = value[:-16] + "0" * 16
                if failure == "request":
                    path = dnd.root() / "requests" / (rid + ".json"); old = dnd.read(path); changed = json.loads(json.dumps(old)); changed["content"]["title"] += "x"; dnd.save(path, changed)
                if failure == "text": interaction.message.content += "x"
                if failure == "disabled": dnd.save(dnd.root() / "state.json", dict(enabled=False))
                if failure == "custom": value = "invalid"
                with patch.object(bot, "exclusive", side_effect=OSError("disk full")) if failure == "disk" else patch.object(bot, "exclusive", wraps=bot.exclusive):
                    self.assertFalse(self.run_click(interaction, value, **options))
                self.assertFalse((dnd.root() / "decided" / (rid + ".json")).exists())
                self.assertEqual(interaction.response.edited, [])
                self.assertTrue(interaction.response.rejected)
                if failure == "request": dnd.save(path, old)
                if failure == "disabled": dnd.save(dnd.root() / "state.json", dict(enabled=True, lead_session=SID, lead_name="lead"))

    def test_accept_replay_and_race(self):
        rid = self.asked()
        interaction = self.interaction(rid)
        interaction.message.components = [bot.discord.ActionRow(row) for row in interaction.message.components]
        value = bot.custom_id(dnd.request(rid), "a")
        self.assertLessEqual(len(value), 100)
        self.assertTrue(self.run_click(interaction, value))
        self.assertIsNone(interaction.response.edited[0]["view"])
        self.assertFalse(self.run_click(interaction, value))
        self.assertEqual(len([r for r in dnd.rows("audit") if r["event"] == "accepted"]), 1)
        other = self.asked(title="race", dedupe_key="race")
        first = self.interaction(other); second = self.interaction(other)
        value = bot.custom_id(dnd.request(other), "r")
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda i: self.run_click(i, value), [first, second]))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(dnd.read(dnd.root() / "decided" / (other + ".json"))["decision"], "reject")

    def test_f7_committed_decision_rebuilds_queue_only_with_audit(self):
        for failure in ('queue', 'audit'):
            with self.subTest(failure=failure):
                rid = self.asked(title=failure, dedupe_key=failure)
                interaction = self.interaction(rid)
                original_save, original_journal = bot.save, bot.journal
                def save(path, value):
                    if failure == 'queue' and path.parent.name == 'deliver-queue':
                        raise OSError('synthetic queue failure')
                    return original_save(path, value)
                def journal(kind, value):
                    if failure == 'audit' and value.get('event') == 'accepted':
                        raise OSError('synthetic audit failure')
                    return original_journal(kind, value)
                with patch.object(bot, 'save', side_effect=save), patch.object(bot, 'journal', side_effect=journal):
                    accepted = self.run_click(interaction, bot.custom_id(dnd.request(rid), 'a'))
                self.assertTrue((dnd.root() / 'decided' / (rid + '.json')).exists())
                self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
                self.assertEqual(accepted, failure == 'queue')
                if failure == 'queue':
                    self.assertIn('已記錄', interaction.response.rejected[-1])
                    self.assertNotIn('未生效', interaction.response.rejected[-1])
                message = SimpleNamespace(edit=AsyncMock())
                channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
                client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
                asyncio.run(bot.Bot.worker.coro(client))
                if failure == 'queue':
                    self.assertTrue((dnd.root() / 'deliver-queue' / rid).exists())
                    self.assertIn('已批准', message.edit.await_args.kwargs['content'])
                    with patch.object(dnd.runs, 'sessions', return_value={}):
                        self.assertEqual(dnd.deliver()['delivered'], 1)
                    asyncio.run(bot.Bot.worker.coro(client))
                    self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
                    self.assertEqual(dnd.consume(SID, rid)['decision'], 'approve')
                else:
                    self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
                    message.edit.assert_not_awaited()

    def test_n4_audit_flush_without_fsync_never_commits(self):
        for action in ('a', 'r'):
            with self.subTest(action=action):
                rid = self.asked(title=action, dedupe_key=action)
                interaction = self.interaction(rid)
                real_sync = os.fsync
                failures = []
                def sync(fd):
                    path = Path(os.readlink('/proc/self/fd/' + str(fd)))
                    if path.is_relative_to(dnd.root() / 'audit'):
                        failures.append(path)
                        raise OSError('synthetic failure after audit flush')
                    return real_sync(fd)
                with patch.object(dnd.os, 'fsync', side_effect=sync):
                    self.assertFalse(self.run_click(interaction, bot.custom_id(dnd.request(rid), action)))
                self.assertTrue(failures)
                self.assertTrue(any(row.get('event') == 'accepted' and row.get('req_id') == rid for row in dnd.rows('audit')))
                self.assertIn('未生效', interaction.response.rejected[-1])
                message = SimpleNamespace(edit=AsyncMock())
                channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
                client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
                asyncio.run(bot.Bot.worker.coro(client))
                self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
                message.edit.assert_not_awaited()
                with patch.object(dnd.runs, 'sessions', return_value={}):
                    self.assertEqual(dnd.deliver()['delivered'], 0)
                decision = dnd.read(dnd.root() / 'decided' / (rid + '.json'))
                self.assertEqual(decision.get('commit_status'), 'needs_review')
                # Even a stale/copied item or trigger must not activate this decision.
                dnd.save(dnd.root() / 'items' / SID / (rid + '.json'), decision)
                with self.assertRaises(ValueError):
                    dnd.consume(SID, rid)
                dnd.save(dnd.root() / 'deliver-queue' / rid, {})
                with patch.object(dnd.runs, 'sessions', return_value={}):
                    self.assertEqual(dnd.deliver()['delivered'], 0)
                self.assertFalse((dnd.root() / 'items' / SID / 'done' / (rid + '.json')).exists())
        with patch.object(dnd.runs, 'sessions', return_value={}):
            text = dnd.summary()['text']
        self.assertIn('批准 0、拒絕 0', text)
        self.assertIn('待查 2', text)
        self.assertTrue(any('未提交' in line for line in dnd.health()))

    def test_n4_missing_or_failed_commit_marker_is_not_delivery_proof(self):
        rid = self.asked()
        interaction = self.interaction(rid)
        original_save = bot.save
        def save(path, value):
            if path.parent.name == 'decided':
                raise OSError('synthetic commit marker write failure')
            return original_save(path, value)
        with patch.object(bot, 'save', side_effect=save):
            self.assertFalse(self.run_click(interaction, bot.custom_id(dnd.request(rid), 'a')))
        path = dnd.root() / 'decided' / (rid + '.json')
        decision = dnd.read(path)
        self.assertEqual(decision['commit_status'], 'needs_review')
        self.assertTrue(any(row.get('event') == 'accepted' for row in dnd.rows('audit')))
        for status in ('needs_review', None):
            if status is None:
                decision.pop('commit_status')
                dnd.save(path, decision)
            message = SimpleNamespace(edit=AsyncMock())
            channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message), send=AsyncMock())
            client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
            asyncio.run(bot.Bot.worker.coro(client))
            message.edit.assert_not_awaited()
            self.assertFalse((dnd.root() / 'deliver-queue' / rid).exists())
            dnd.save(dnd.root() / 'items' / SID / (rid + '.json'), decision)
            with self.assertRaises(ValueError):
                dnd.consume(SID, rid)

    def test_bot_ast_no_execution(self):
        tree = ast.parse(Path(bot.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.assertFalse({a.name.split(".")[0] for a in node.names} & {"subprocess", "pty"})
            if isinstance(node, ast.ImportFrom):
                self.assertNotIn((node.module or "").split(".")[0], {"subprocess", "pty"})
                if node.module == "os":
                    self.assertFalse({a.name for a in node.names} & {"system", "popen", "spawn", "execv", "execve"})
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name): self.assertNotIn(node.func.id, {"eval", "exec", "compile", "__import__"})
                if isinstance(node.func, ast.Attribute): self.assertFalse(node.func.attr in {"system", "popen"} or node.func.attr.startswith(("exec", "spawn")))
        self.assertEqual(bot.discord.Intents.none().value, 0)

    def test_worker_does_not_block_red_after_unknown_send(self):
        self.c["discord"]["mention_levels"] = ["red"]
        first = self.asked()
        second = self.asked(level="red", reason="system_down", dedupe_key="red")
        foreign = self.asked(title="foreign", dedupe_key="foreign")
        path = dnd.root() / "requests" / (foreign + ".json")
        req = dnd.request(foreign)
        req["content"].update(session="session-other-0001", source_name="unknown")
        req["content_sha256"] = dnd.policy.digest(req["content"])
        dnd.save(path, req)
        dnd.save(dnd.root() / "sending" / (first + ".json"), dict(at=dnd.runs.now()))
        dnd.save(dnd.root() / "outbox" / "system-alert.json", dict(kind="system", level="red", text="🔴 勿擾系統異常"))
        message = SimpleNamespace(id=11, channel=SimpleNamespace(id=789))
        channel = SimpleNamespace(send=AsyncMock(return_value=message))
        client = SimpleNamespace(settings=self.c, destination=AsyncMock(return_value=channel), wait_until_ready=AsyncMock())
        asyncio.run(bot.Bot.worker.coro(client))
        self.assertFalse((dnd.root() / "posted" / (first + ".json")).exists())
        self.assertTrue((dnd.root() / "posted" / (second + ".json")).exists())
        posted = dnd.read(dnd.root() / 'posted' / (second + '.json'))
        sent_view = next(call.kwargs['view'] for call in channel.send.await_args_list if call.kwargs.get('view'))
        self.assertEqual(posted['components_sha256'], bot.components_hash(sent_view.to_components()))
        self.assertFalse((dnd.root() / "posted" / (foreign + ".json")).exists())
        self.assertTrue((dnd.root() / "outbox" / (first + ".json")).exists())
        self.assertFalse((dnd.root() / "outbox" / (second + ".json")).exists())
        self.assertEqual(channel.send.await_count, 2)
        self.assertTrue(all(call.args[0].startswith("<@123>\n") for call in channel.send.await_args_list))


if __name__ == "__main__":
    unittest.main()
