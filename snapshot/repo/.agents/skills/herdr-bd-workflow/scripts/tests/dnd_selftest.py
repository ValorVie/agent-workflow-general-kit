"""勿擾檔案流程；登記簿限定暫存目錄，外部程式全部替身。"""
import copy
import datetime as dt
import importlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dnd
from dnd_policy_selftest import CONFIG, descriptor
SID = "session-test-0001"
OTHER = "session-other-0001"


class Dnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.base.chmod(0o2775)
        self.env = patch.dict(os.environ, BACKGROUND_TASK_ROOT=str(self.base / "registry"))
        self.env.start(); self.addCleanup(self.env.stop)
        self.c = copy.deepcopy(CONFIG)
        self.c.update(discord=dict(user_id="123", guild_id="456", channel_id="789"),
                      routing=dict(mode="single", direct_push=[dict(name="codex-aux", herdr_tab="codex-aux*")], posters=[]),
                      timeouts=dict(yellow_minutes=240, red_minutes=60, on_expire="reject"),
                      summary=dict(time="09:00", missed_after_minutes=15, include_titles=False),
                      limits=dict(max_messages_per_hour=20, dedupe_hours=6, max_field_chars=600))
        self.conf = patch.object(dnd, "config", return_value=self.c)
        self.conf.start(); self.addCleanup(self.conf.stop)
        self.notice_wait = patch.object(dnd, 'wait_mode_notice', return_value=True)
        self.notice_wait.start(); self.addCleanup(self.notice_wait.stop)
        dnd.save(dnd.root() / "state.json", dict(enabled=True, mode='notify', lead_session=SID, lead_name="lead"))
        self.data = dict(level="yellow", task="task-1", title="確認工作", context="本機準備已完成", recommendation="執行一個本機步驟",
                         approve_means="依所列步驟處理", reject_means="維持現狀", steps=[])

    def asked(self, **changes):
        return dnd.ask(SID, dict(self.data, **changes))["req_id"]

    def decision(self, rid, decision="approve"):
        dnd.save(dnd.root() / "posted" / (rid + ".json"), dict(message_id="11"))
        self.assertTrue(dnd.decide(rid, decision, interaction_id="22", message_id="11"))
        d = dnd.read(dnd.root() / "decided" / (rid + ".json"))
        dnd.journal("audit", dict(event="accepted", req_id=rid, interaction_id="22", message_id="11", content_sha256=d["content_sha256"]))
        d['commit_status'] = 'committed'
        dnd.save(dnd.root() / 'decided' / (rid + '.json'), d)
        dnd.save(dnd.root() / "items" / SID / (rid + ".json"), d)
        return d

    def test_request_hash_dedupe_limit(self):
        rid = self.asked()
        self.assertEqual(dnd.ask(SID, self.data)["deduplicated"], rid)
        req = dnd.request(rid)
        for key in dnd.CONTENT_KEYS:
            changed = copy.deepcopy(req["content"])
            changed[key] = "changed"
            self.assertNotEqual(dnd.policy.digest(changed), req["content_sha256"])
        self.c["limits"]["max_messages_per_hour"] = 1
        self.assertIn('req_id', dnd.ask(SID, dict(self.data, title="不同內容", dedupe_key="new")))
        red = dict(self.data, level="red", reason="system_down")
        self.assertIn("req_id", dnd.ask(SID, red))
        self.assertIn("req_id", dnd.ask(SID, red))

    def test_discord_times_use_taipei_without_changing_request(self):
        at = dt.datetime(2026, 10, 23, 15, 55, tzinfo=dnd.runs.UTC)
        self.c["timeouts"]["yellow_minutes"] = 1
        rid = dnd.ask(SID, self.data, at=at)["req_id"]
        path = dnd.root() / "requests" / (rid + ".json")
        original = path.read_bytes()
        req = dnd.request(rid)
        with patch.dict(os.environ, TZ="America/New_York"):
            time.tzset()
            try:
                self.assertIn("到期 10/23 23:56（UTC+8）", dnd.message_text(req))
                dnd.save(dnd.root() / "state.json", dict(enabled=True, lead_session=SID, since=at.isoformat()))
                dnd.save(dnd.root() / "bot-heartbeat.json", dict(at=at.isoformat(), connected=True))
                dnd.save(dnd.root() / "timer-heartbeat.json", dict(at=at.isoformat()))
                row = dict(active=True, last_activity=at.isoformat())
                with patch.object(dnd.runs, "sessions", return_value={SID: row}), patch.object(dnd.runs, "alive", return_value=True):
                    text = dnd.summary(at=at + dt.timedelta(minutes=10))["text"]
                self.assertIn("每日摘要 10/24 00:05（UTC+8）", text)
                self.assertIn("10/23 23:55（UTC+8） 起", text)
                self.assertIn("最後活動 10/23 23:55（UTC+8）", text)
                self.assertIn("bot 心跳 10/23 23:55（UTC+8）｜timer 心跳 10/23 23:55（UTC+8）", text)
                self.assertNotIn(at.isoformat(), text)
                self.assertTrue((dnd.root() / "summaries" / "20261023.json").is_file())
            finally:
                # patch.dict 還原環境之後才刷新 libc 的本地時區。
                self.addCleanup(time.tzset)
        time.tzset()
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(dnd.policy.digest(req["content"]), req["content_sha256"])

    def test_routing(self):
        self.assertTrue(dnd.source(SID, self.c)[1])
        self.assertTrue(dnd.route_allowed(dict(session=SID, source_name="lead"), self.c))
        self.assertTrue(dnd.route_allowed(dict(session=OTHER, source_name="codex-aux"), self.c))
        self.assertFalse(dnd.route_allowed(dict(session=OTHER, source_name="unknown"), self.c))
        with patch.dict(os.environ, HERDR_PANE_ID=""):
            forwarded = dnd.ask(OTHER, self.data)
            self.assertEqual(forwarded["forwarded_to"], SID)
            self.assertEqual(dnd.consume(SID, forwarded["req_id"])["origin_session"], OTHER)
        agent = dict(returncode=0, stdout=json.dumps(dict(result=dict(agent=dict(tab_id="tab1")))))
        tabs = dict(returncode=0, stdout=json.dumps(dict(result=dict(tabs=[dict(tab_id="tab1", label="codex-aux-auto")]))))
        from types import SimpleNamespace
        with patch.dict(os.environ, HERDR_PANE_ID="w1:p2"), patch.object(dnd.subprocess, "run", side_effect=[SimpleNamespace(**agent), SimpleNamespace(**tabs)]):
            self.assertEqual(dnd.source(OTHER, self.c), ("codex-aux", True))
        self.c["routing"].update(mode="split", posters=["codex-aux-auto"], direct_push=[])
        self.assertTrue(dnd.route_allowed(dict(session=OTHER, source_name="codex-aux-auto"), self.c))
        with patch.dict(os.environ, HERDR_PANE_ID="w1:p2"), patch.object(dnd.subprocess, "run", side_effect=[SimpleNamespace(**agent), SimpleNamespace(**tabs)]):
            self.assertEqual(dnd.source(OTHER, self.c), ("codex-aux-auto", True))

    def test_loose_report_lines_are_logged_routed_and_split(self):
        yellow = '🟡 [10:20] 待決｜下一步｜要你：選 a／b'
        red = '🔴 [10:2x] 緊急｜舊→新｜下一步｜要你：處理'
        green = '🟢 [10:21] 已完成'
        text = yellow + '\na. 先做\nb. 再做\n' + red + '\n補充\n' + green
        with patch.object(dnd, 'source', return_value=('lead', True)):
            self.assertEqual(dnd.report_lines(SID, text), dict(notifications=2))
            self.assertEqual(dnd.report_lines(SID, text), dict(notifications=0))
        entries = [dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual({e['text'] for e in entries}, {yellow + '\na. 先做\nb. 再做', red + '\n補充'})
        self.assertTrue(all(e['kind'] == 'notification' and 'report_choice' not in e for e in entries))
        warnings = [row for row in dnd.rows('log') if row.get('event') == 'report-line-format-warning']
        self.assertEqual(len(warnings), 3)
        self.assertEqual({row['kind'] for row in warnings}, {'yellow', 'red', 'green'})
        self.assertEqual({row['session'] for row in warnings}, {SID})
        self.assertTrue(all(len(row['line_sha256']) == 64 for row in warnings))
        self.assertIn('segments', next(row for row in warnings if row['kind'] == 'yellow')['missing'])
        self.assertIn('time', next(row for row in warnings if row['kind'] == 'red')['missing'])

    def test_stop_reports_suppresses_out_of_time_green_and_yellow_only(self):
        valid = '🟡 [10:00] 現在'
        green = '🟢 [10:10] 過時綠燈'
        yellow = '🟡 [09:55] 過時選項｜舊→新｜下一步｜要你：選 a／b'
        red = '🔴 [09:50] 緊急'
        edge = '🟡 [10:04] 相差四分鐘'
        payload = dict(session_id=SID, last_assistant_message='\n'.join([
            valid, '仍應轉送的續文', green, '過時綠燈的續文',
            yellow, 'a. 先做', 'b. 再做', red, edge,
        ]))
        with patch.object(dnd, 'source', return_value=('other', False)), patch.object(dnd, 'notify'), \
                patch.object(dnd, 'dt', wraps=dt) as clock:
            clock.datetime.now.return_value = dt.datetime(2026, 12, 9, 10, 0)
            dnd.stop_reports(payload)
            items = dnd.root() / 'items' / SID
            texts = {dnd.read(p)['data']['text'] for p in items.glob('*.json')}
            self.assertEqual(texts, {valid + '\n仍應轉送的續文', red, edge})
            rows = [row for row in dnd.rows('log') if row['event'] == 'report-line-suppressed']
            self.assertEqual([(row['line_number'], row['difference']) for row in rows], [(3, 10), (5, 5)])
            self.assertTrue(all(row['session'] == SID and row['now'] == '10:00' for row in rows))
            self.assertFalse(any('過時' in json.dumps(row, ensure_ascii=False) for row in rows))

            dnd.stop_reports(dict(payload, stop_hook_active=True))
            texts = {dnd.read(p)['data']['text'] for p in items.glob('*.json')}
            self.assertIn(green + '\n過時綠燈的續文', texts)
            self.assertIn(yellow + '\na. 先做\nb. 再做', texts)
            self.assertEqual(len([r for r in dnd.rows('log') if r['event'] == 'report-line-suppressed']), 2)

    def test_stop_reports_time_check_error_forwards(self):
        line = '🔴 [09:50] 緊急'
        with patch.object(dnd, 'source', return_value=('lead', True)), \
                patch.object(dnd, 'invalid_event_times', side_effect=RuntimeError('私有回覆測試字串')), \
                redirect_stderr(io.StringIO()) as stderr:
            dnd.stop_reports(dict(session_id=SID, last_assistant_message=line))
        entries = [dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual([entry['text'] for entry in entries], [line])
        self.assertIn('RuntimeError', stderr.getvalue())
        self.assertNotIn('私有回覆測試字串', stderr.getvalue())

    def test_stop_reports_suppression_log_error_forwards(self):
        line = '🟡 [09:50] 待決'
        journal = dnd.journal

        def journal_with_error(kind, row):
            if row['event'] == 'report-line-suppressed':
                raise OSError('私有回覆測試字串')
            journal(kind, row)

        with patch.object(dnd, 'source', return_value=('lead', True)), \
                patch.object(dnd, 'dt', wraps=dt) as clock, \
                patch.object(dnd, 'journal', side_effect=journal_with_error), \
                redirect_stderr(io.StringIO()) as stderr:
            clock.datetime.now.return_value = dt.datetime(2026, 12, 9, 10, 0)
            dnd.stop_reports(dict(session_id=SID, last_assistant_message=line))
        entries = [dnd.read(p) for p in (dnd.root() / 'outbox').glob('*.json')]
        self.assertEqual([entry['text'] for entry in entries], [line])
        self.assertIn('OSError', stderr.getvalue())
        self.assertNotIn('私有回覆測試字串', stderr.getvalue())

    def test_loose_report_ignores_quotes_and_fences_and_forwards(self):
        line = '🟡 [10:2x] 轉交｜下一步'
        ignored = '> 🟡 [10:2x] 引用\n```\n🔴 [10:2x] 程式碼\n```\n'
        with patch.object(dnd, 'source', return_value=('other', False)), patch.object(dnd, 'notify'):
            self.assertEqual(dnd.report_lines(OTHER, ignored + line), dict(notifications=0))
        items = [dnd.read(p) for p in (dnd.root() / 'items' / SID).glob('*.json')]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['data']['text'], line)
        self.assertEqual(items[0]['origin_session'], OTHER)
        self.assertFalse(list((dnd.root() / 'outbox').glob('*.json')))
        self.assertEqual(len([r for r in dnd.rows('log') if r.get('event') == 'report-line-format-warning']), 1)

    def test_strict_report_still_has_option_buttons(self):
        line = '🟡 [10:20] 待決｜舊→新｜下一步｜要你：選 a／b'
        with patch.object(dnd, 'source', return_value=('lead', True)):
            dnd.report_lines(SID, line + '\na. 先做\nb. 再做')
        requests = [dnd.read(p) for p in (dnd.root() / 'requests').glob('*.json')]
        self.assertEqual(len(requests), 1)
        self.assertEqual([o['key'] for o in requests[0]['content']['options']], ['a', 'b'])
        self.assertFalse([r for r in dnd.rows('log') if r.get('event') == 'report-line-format-warning'])

    def test_loose_report_limits_and_dnd_defer(self):
        invalid = '\n'.join(['🟡 [] 空', '🟡 [1234567890123] 太長', '🟡 [10:20]', ' 🟡 [10:20] 縮排'])
        with patch.object(dnd, 'source', return_value=('lead', True)):
            self.assertEqual(dnd.report_lines(SID, invalid), dict(notifications=0))
            dnd.save(dnd.root() / 'state.json', dict(enabled=True, mode='dnd', lead_session=SID, lead_name='lead'))
            self.assertEqual(dnd.report_lines(SID, '🟡 [x] 待決'), dict(notifications=0))
        self.assertEqual(len(list((dnd.root() / 'backlog').glob('*.json'))), 1)
        self.assertEqual(len([r for r in dnd.rows('log') if r.get('event') == 'report-line-format-warning']), 1)

    def test_required_fields(self):
        for change in [dict(context=""), dict(level="red", reason="other"), dict(steps=[{"command": "touch x"}])]:
            with self.assertRaises(ValueError):
                self.asked(**change)

    def test_obsolete_guard_settings_are_ignored_by_config_and_requests(self):
        self.conf.stop()
        template = Path(dnd.__file__).resolve().parent.parent / 'templates/dnd.toml'
        text = template.read_text().replace('user_id = ""', 'user_id = "123"').replace('guild_id = ""', 'guild_id = "456"')
        path = dnd.registry_root() / 'dnd.toml'
        path.write_text(text)
        baseline = dnd.config()
        for mode, minutes in [('block', '10'), ('unused-legacy-value', '-1'), ('42', '"unused"')]:
            legacy = f'guard_mode = "{mode}"\nwarn_confirm_minutes = {minutes}\n'
            path.write_text(legacy + text)
            loaded = dnd.config()
            self.assertEqual({k: v for k, v in loaded.items() if k not in {'guard_mode', 'warn_confirm_minutes'}}, baseline)
            self.assertIn('req_id', dnd.ask(SID, dict(self.data, title=mode)))

    def test_consume_proof_and_once(self):
        rid = self.asked()
        self.decision(rid)
        self.assertEqual(dnd.consume(SID, rid)["decision"], "approve")
        with self.assertRaises(ValueError):
            dnd.consume(SID, rid)
        self.assertFalse(dnd.decide(rid, "reject"))
        self.assertTrue((dnd.root() / "decided" / (rid + ".json")).exists())

    def test_consume_rejects_missing_evidence(self):
        for failure in ("issued", "hash", "interaction", "audit", "session", "copy", "commit_status"):
            with self.subTest(failure=failure):
                rid = self.asked(title=failure, dedupe_key=failure)
                value = self.decision(rid)
                if failure == "issued":
                    (dnd.root() / "issued" / (SID + ".jsonl")).unlink()
                elif failure == "hash":
                    reqpath = dnd.root() / "requests" / (rid + ".json")
                    original = dnd.read(reqpath)
                    req = copy.deepcopy(original); req["content"]["title"] += "x"; dnd.save(reqpath, req)
                elif failure == "interaction":
                    value.pop("interaction_id"); dnd.save(dnd.root() / "decided" / (rid + ".json"), value)
                    dnd.save(dnd.root() / "items" / SID / (rid + ".json"), value)
                elif failure == "audit":
                    for p in (dnd.root() / "audit").glob("*"): p.unlink()
                elif failure == "session":
                    other = dnd.root() / "items" / OTHER / (rid + ".json")
                    dnd.save(other, value)
                elif failure == "copy":
                    tampered = dict(value, decision="reject")
                    dnd.save(dnd.root() / "items" / SID / (rid + ".json"), tampered)
                elif failure == 'commit_status':
                    value.pop('commit_status')
                    dnd.save(dnd.root() / 'decided' / (rid + '.json'), value)
                    dnd.save(dnd.root() / 'items' / SID / (rid + '.json'), value)
                with self.assertRaises(ValueError):
                    dnd.consume(OTHER if failure == "session" else SID, rid)
                if failure == "hash":
                    dnd.save(reqpath, original)

    def test_report_checks(self):
        desc = descriptor()
        desc["session"] = SID
        check = dict(check_id="c-test", at=dnd.runs.now(), session=SID, result="allow", rule="A1", descriptor_sha256=dnd.policy.digest(desc))
        data = dict(summary="已讀回", evidence="結果相符", rollback="沒有異動")
        with self.assertRaises(ValueError): dnd.report(SID, "missing", desc, data)
        dnd.journal("checks", check)
        for key, value in [("result", "escalate"), ("session", OTHER), ("descriptor_sha256", "bad"), ("at", "2000-01-01T00:00:00+00:00")]:
            with patch.object(dnd, "rows", return_value=[dict(check, **{key: value})]):
                with self.assertRaises(ValueError): dnd.report(SID, "c-test", desc, data)
        self.assertTrue(Path(dnd.report(SID, "c-test", desc, data)).exists())
        with self.assertRaises(ValueError): dnd.report(SID, "c-test", desc, data)

    def test_delivery_codex_failure_and_retry(self):
        rid = self.asked()
        self.decision(rid)
        fake = self.base / "codex"
        fake.write_text("#!/bin/sh\nexit 1\n"); fake.chmod(0o775)
        registry = {SID: dict(harness="codex", active=True)}
        with patch.object(dnd.runs, "sessions", return_value=registry), patch.dict(os.environ, CODEX_BIN=str(fake), DND_QUEUE_LOG=str(self.base / "queue.log")):
            self.assertEqual(dnd.deliver()["failed"], [rid])
            self.assertFalse((dnd.root() / "deliver-queue" / rid).exists())
            self.assertTrue((dnd.root() / "failed" / rid).exists())
            self.assertTrue((dnd.root() / "decided" / (rid + ".json")).exists())
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$DND_QUEUE_LOG"\n')
            (dnd.root() / "failed" / rid).rename(dnd.root() / "deliver-queue" / rid)
            self.assertEqual(dnd.deliver()["delivered"], 1)
            self.assertFalse((dnd.root() / "deliver-queue" / rid).exists())
            self.assertTrue((dnd.root() / "inbox").exists() is False)
            message = (self.base / "queue.log").read_text()
            self.assertIn("[自動排程，不是使用者訊息]", message)
            self.assertNotIn(self.data["context"], message)
            self.assertTrue((dnd.runs.root() / "inbox" / SID / "dnd.md").exists())
            self.assertEqual(dnd.consume(SID, rid)["decision"], "approve")
        self.assertFalse(dnd.decide(rid, "reject"))

    def test_installer_preview_apply_repeat_drift_rollback(self):
        script = Path(dnd.__file__).with_name("schedule-install.py")
        target = self.base / "units"
        ctl = self.base / "systemctl"
        ctl.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$DND_CTL_LOG"\n'); ctl.chmod(0o775)
        env = dict(os.environ, SYSTEMCTL_BIN=str(ctl), DND_CTL_LOG=str(self.base / "ctl.log"))
        def run(*extra, ok=True):
            p = subprocess.run([sys.executable, str(script), "--set", "dnd", "--unit-dir", str(target), *extra], env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode == 0, ok, p.stderr)
            return p.stdout
        run()
        self.assertFalse(target.exists())
        self.assertFalse((self.base / "ctl.log").exists())
        run("--apply", ok=False)
        run("--apply", "--reviewed")
        self.assertEqual(len(list(target.iterdir())), 3)
        self.assertIn("無需異動", run("--apply", "--reviewed"))
        unit = target / "herdr-dnd-bot.service"
        original = unit.read_text(); unit.write_text("drift")
        run("--rollback", "--apply", "--reviewed", ok=False)
        self.assertEqual(unit.read_text(), "drift")
        unit.write_text(original)
        run("--rollback", "--apply", "--reviewed")
        self.assertEqual(list(target.iterdir()), [])
        log = (self.base / "ctl.log").read_text()
        self.assertNotIn("enable\n--now\nherdr-dnd-bot.service", log)
        self.assertIn("herdr-dnd-deliver.path", log)

    def test_f5_worktrees_share_canonical_dnd_state(self):
        project, child = self.base / 'project', self.base / 'child'
        project.mkdir()
        def git(*args):
            subprocess.run(['git', '-C', str(project), '-c', 'core.hooksPath=/dev/null', *args], check=True, capture_output=True)
        git('init')
        git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '--allow-empty', '-m', 'fixture')
        git('worktree', 'add', '--detach', str(child))
        registry = project / '.background-task'
        dnd.save(registry / 'dnd/state.json', dict(enabled=True))
        (child / '.background-task').mkdir()
        nested = child / 'nested'
        nested.mkdir()
        template = Path(dnd.__file__).resolve().parent.parent / 'templates/dnd.toml'
        text = template.read_text().replace('user_id = ""', 'user_id = "123"').replace('guild_id = ""', 'guild_id = "456"')
        (registry / 'dnd.toml').write_text(text)
        env = dict(os.environ, BACKGROUND_TASK_ROOT='', DND_PROJECT_DIR='', CLAUDE_PROJECT_DIR=str(project))
        for cwd in (project, child, nested):
            with self.subTest(cwd=cwd), patch.dict(os.environ, env), chdir(cwd):
                self.assertEqual(dnd.root(), registry / 'dnd')
                self.assertTrue(dnd.enabled())
        install = importlib.import_module('schedule-install')
        units = self.base / 'units'
        argv = ['schedule-install.py', '--set', 'dnd', '--unit-dir', str(units), '--apply', '--reviewed']
        with patch.dict(os.environ, env), chdir(child), patch.object(sys, 'argv', argv), \
             patch.object(install.shutil, 'which', return_value='/synthetic-tool'), patch.object(install, 'check'), redirect_stdout(io.StringIO()):
            install.main()
        self.assertTrue((registry / 'install' / str(os.getuid()) / 'dnd.json').is_file())
        for name in ('herdr-dnd-bot.service', 'herdr-dnd-deliver.service'):
            self.assertIn('BACKGROUND_TASK_ROOT=' + str(registry), (units / name).read_text())
        self.assertFalse((child / '.background-task/dnd').exists())

    def test_n3_trusted_project_ignores_foreign_process_cwd(self):
        project = self.base / 'project'
        dependency, outside = project / 'dependency', self.base / 'outside'
        for path in (project, dependency, outside):
            path.mkdir(parents=True, exist_ok=True)
        for path in (project, dependency):
            subprocess.run(['git', '-C', str(path), 'init'], check=True, capture_output=True)
        registry = project / '.background-task'
        env = dict(os.environ, BACKGROUND_TASK_ROOT='', DND_PROJECT_DIR='', CLAUDE_PROJECT_DIR=str(project),
                   GIT_CEILING_DIRECTORIES=str(self.base))
        for active in (True, False):
            dnd.save(registry / 'dnd/state.json', dict(enabled=active))
            for anchor in ('CLAUDE_PROJECT_DIR', 'DND_PROJECT_DIR'):
                selected = dict(env, CLAUDE_PROJECT_DIR='', **{anchor: str(project)}) if anchor != 'CLAUDE_PROJECT_DIR' else env
                for cwd in (project, dependency, outside):
                    with self.subTest(active=active, anchor=anchor, cwd=cwd), patch.dict(os.environ, selected), chdir(cwd):
                        # 每個 cwd 都重查 git，快取不能遮住「改用程序 cwd」的錯。
                        dnd._git_registry.cache_clear()
                        self.assertEqual(dnd.registry_root(), registry)
                        self.assertEqual(dnd.enabled(), active)
        # No harness variable: the loaded module's project is the fixed entry.
        module = project / '.agents/skills/herdr-bd-workflow/scripts/dnd.py'
        with patch.dict(os.environ, dict(env, CLAUDE_PROJECT_DIR='')), patch.object(dnd, '__file__', str(module)), chdir(dependency):
            self.assertEqual(dnd.registry_root(), registry)
        with patch.dict(os.environ, dict(env, GIT_DIR=str(dependency / '.git'))), chdir(dependency):
            dnd._git_registry.cache_clear()
            self.assertEqual(dnd.registry_root(), registry)

    def test_n3_location_failure_warns_once_and_fails_open(self):
        env = dict(BACKGROUND_TASK_ROOT='', DND_PROJECT_DIR=str(self.base / 'missing'))
        err = io.StringIO()
        with patch.dict(os.environ, env), patch.object(dnd, '_state_warned', False), redirect_stderr(err):
            for _ in range(3):
                self.assertFalse(dnd.enabled())
        self.assertEqual(len(err.getvalue().splitlines()), 1)
        self.assertIn('專案定位失敗', err.getvalue())
        self.assertNotIn('狀態損壞', err.getvalue())
        out = io.StringIO()
        with patch.dict(os.environ, env), patch.object(sys, 'argv', ['dnd.py', 'doctor']), redirect_stdout(out):
            dnd.main()
        self.assertFalse(json.loads(out.getvalue()).get('location_ok', True))
        self.assertNotIn('off --reviewed', out.getvalue())
        from types import SimpleNamespace
        with patch.dict(os.environ, env), patch.object(dnd, 'control') as control:
            with self.assertRaises(dnd.ProjectLocationError):
                dnd.turn_off(SimpleNamespace(reviewed=True))
            control.assert_not_called()

    def test_f6_damaged_state_fails_open_and_keeps_legacy_flow(self):
        for raw in ('{broken', '[]', '{"enabled":"yes"}'):
            (dnd.root() / 'state.json').write_text(raw)
            err = io.StringIO()
            with patch.object(dnd, '_state_warned', False), redirect_stderr(err):
                self.assertFalse(dnd.enabled())
                self.assertFalse(dnd.enabled())
            self.assertEqual(len(err.getvalue().splitlines()), 1)
            self.assertIn('doctor', err.getvalue())
            with redirect_stderr(io.StringIO()):
                self.assertFalse(dnd.enabled())
                inbox = importlib.import_module('inbox')
                with patch.object(inbox, 'selected_sessions', return_value=({}, [])), patch.object(dnd, 'maintenance') as maintenance:
                    inbox.tick('fallback')
                    maintenance.assert_not_called()
                wake = importlib.import_module('claude-wake')
                self.assertEqual(wake.next_wake(SID, dt.datetime.now(dnd.runs.UTC), force_running=True)['reason'], 'running')

    def test_f6_doctor_and_off_repair_preserve_bad_state(self):
        from types import SimpleNamespace
        path = dnd.root() / 'state.json'
        path.write_text('{broken')
        out = io.StringIO()
        with patch.object(sys, 'argv', ['dnd.py', 'doctor']), redirect_stdout(out):
            dnd.main()
        self.assertFalse(json.loads(out.getvalue())['state_ok'])
        with patch.object(dnd, 'control') as control:
            with self.assertRaises(ValueError):
                dnd.turn_off(SimpleNamespace(session=SID, reviewed=False))
            result = dnd.turn_off(SimpleNamespace(session=SID, reviewed=True))
            control.assert_called_once_with('disable', '--now', 'herdr-dnd-bot.service')
        self.assertFalse(result['enabled'])
        self.assertEqual(Path(result['backup']).read_text(), '{broken')
        self.assertFalse(dnd.enabled())

    def test_f6_absent_and_false_state_leave_legacy_paths_active(self):
        inbox = importlib.import_module('inbox')
        wake = importlib.import_module('claude-wake')
        install = importlib.import_module('schedule-install')
        state = dnd.root() / 'state.json'
        for value in (None, False):
            if value is None: state.unlink(missing_ok=True)
            else: dnd.save(state, dict(enabled=False))
            before = state.read_bytes() if state.exists() else None
            with patch.object(dnd, 'maintenance') as maintenance, patch.object(inbox, 'selected_sessions', return_value=({}, [])):
                inbox.tick('fallback'); maintenance.assert_not_called()
            self.assertEqual(wake.next_wake(SID, dt.datetime.now(dnd.runs.UTC), force_running=True)['reason'], 'running')
            with patch.object(dnd.subprocess, 'run') as external:
                self.assertEqual(dnd.deliver(), dict(delivered=0)); external.assert_not_called()
            target = self.base / 'preview-off-units'
            with patch.object(sys, 'argv', ['schedule-install.py', '--set', 'dnd', '--unit-dir', str(target)]), patch.object(install, 'control') as control, redirect_stdout(io.StringIO()):
                install.main(); control.assert_not_called()
            self.assertFalse(target.exists())
            self.assertEqual(state.read_bytes() if state.exists() else None, before)

    def test_maintenance_expiry_retry_and_daily_empty_summary(self):
        rid = self.asked()
        req = dnd.request(rid)
        at = dnd.runs.stamp(req["content"]["expires_at"]) + dt.timedelta(minutes=1)
        with patch.object(dnd.runs, "sessions", return_value={SID: dict(active=True, harness="claude-code")}):
            dnd.maintenance("fallback", at=at)
            self.assertEqual(dnd.read(dnd.root() / "decided" / (rid + ".json"))["decision"], "expire")
            self.assertFalse(dnd.decide(rid, "approve"))
            self.assertTrue(any("bot" in line for line in dnd.health(at=at)))
            dnd.runs.mkdir(dnd.root() / "failed")
            (dnd.root() / "deliver-queue" / rid).rename(dnd.root() / "failed" / rid)
            dnd.maintenance("fallback", at=at)
            self.assertTrue((dnd.root() / "deliver-queue" / rid).exists())
            self.assertFalse((dnd.root() / "failed" / rid).exists())
            value = dnd.summary(at=at)
            self.assertIn("每日摘要", value["text"])
            self.assertEqual(value, dnd.summary(at=at))
            self.assertIsNone(value["sent_at"])
        dnd.save(dnd.root() / "state.json", dict(enabled=False))
        self.assertEqual(dnd.maintenance("digest"), [])
        self.assertEqual(dnd.health(), [])
        self.assertIsNone(dnd.summary())

    def test_8o1g_notification_expiry_does_not_enqueue(self):
        at = dt.datetime.now(dnd.runs.UTC)
        ids = []
        for rid, level in (("raaaaaaaaaa", "yellow"), ("rbbbbbbbbbb", "red")):
            data = dict(self.data, level=level)
            dnd.issue_request(rid, SID, "lead", data, self.c, at, notification=True)
            ids.append(rid)
        approval = self.asked()
        line = '🟡 [01:23] task-1（選路線）｜待決→待選｜下一步｜要你：選 a／b，建議 a'
        choice = dnd.report_options(line + '\na. 先做離線驗證\nb. 等回終端機再安排')
        option = "rcccccccccc"
        dnd.issue_request(option, SID, "lead", dict(self.data, context=line), self.c, at, choice=choice)
        dnd.expire_requests(at=at + dt.timedelta(hours=5))
        for rid in ids:
            self.assertEqual(dnd.read(dnd.root() / "decided" / (rid + ".json"))["decision"], "expire")
            self.assertFalse((dnd.root() / "deliver-queue" / rid).exists())
        self.assertTrue((dnd.root() / "backlog" / (ids[0] + ".json")).exists())
        self.assertFalse((dnd.root() / "backlog" / (ids[1] + ".json")).exists())
        self.assertEqual(dnd.read(dnd.root() / "decided" / (approval + ".json"))["decision"], "expire")
        self.assertTrue((dnd.root() / "deliver-queue" / approval).exists())
        self.assertEqual(dnd.read(dnd.root() / "decided" / (option + ".json"))["decision"], "expire")
        self.assertTrue((dnd.root() / "deliver-queue" / option).exists())

    def test_8o1g_reconciliation_matches_each_decision(self):
        at = dt.datetime.now(dnd.runs.UTC)
        for rid in ("raaaaaaaaaa", "rbbbbbbbbbb"):
            dnd.save(dnd.root() / "decided" / (rid + ".json"), dict(req_id=rid, decision="expire", at=at.isoformat()))
            dnd.save(dnd.root() / "posted" / (rid + ".json"), dict(updated_at=at.isoformat()))
        dnd.save(dnd.root() / "posted" / "unrelated.json", dict(updated_at=at.isoformat()))
        self.assertFalse(any("勿擾對帳" in w for w in dnd.health(at=at)))
        dnd.save(dnd.root() / "posted" / "rbbbbbbbbbb.json", {})
        warnings = [w for w in dnd.health(at=at) if "勿擾對帳" in w]
        self.assertEqual(len(warnings), 1)
        self.assertIn("尚待更新 1 則", warnings[0])
        text = dnd.summary(at=at)["text"]
        self.assertIn("決定 2 筆、Discord 更新 1 則", text)
        (dnd.root() / "posted" / "rbbbbbbbbbb.json").unlink()
        self.assertTrue(any("勿擾對帳" in w for w in dnd.health(at=at)))

    def test_off_cancels_pending_and_preserves_decision(self):
        from types import SimpleNamespace
        rid = self.asked()
        with patch.object(dnd, "control") as control:
            result = dnd.turn_off(SimpleNamespace(session=SID))
            self.assertFalse(result["enabled"])
            self.assertEqual([call.args for call in control.call_args_list], [
                ('start', 'herdr-dnd-bot.service'), ('disable', '--now', 'herdr-dnd-bot.service')])
        self.assertEqual(dnd.read(dnd.root() / "decided" / (rid + ".json"))["decision"], "cancel")
        self.assertEqual(dnd.pending_requests(), [])
        self.assertEqual(list((dnd.root() / "deliver-queue").glob("*")), [])

    def test_empty_daily_summary_is_local(self):
        value = dnd.summary()
        self.assertIn("🟢 0 件", value["text"])
        self.assertTrue((dnd.root() / "summaries" / (value["day"] + ".json")).exists())
        self.assertFalse((dnd.root() / "outbox" / ("summary-" + value["day"] + ".json")).exists())

    def test_on_preflight_no_service_until_reviewed(self):
        from types import SimpleNamespace
        dnd.save(dnd.root() / "state.json", dict(enabled=False))
        scope = dnd.runs.root() / "sessions" / SID / "scope.conf"
        dnd.runs.atomic(scope, "")
        credential = self.base / "token.cred"; credential.write_text("test-not-a-token")
        self.c["discord"]["token_credential"] = str(credential)
        units = self.base / "units"; units.mkdir()
        files = {}
        for name in ["herdr-dnd-bot.service", "herdr-dnd-deliver.path", "herdr-dnd-deliver.service"]:
            (units / name).write_text("test")
            files[name] = dnd.policy.hashlib.sha256(b"test").hexdigest()
        dnd.save(dnd.runs.root() / "install" / str(os.getuid()) / "dnd.json", dict(target=str(units), files=files))
        args = SimpleNamespace(session=SID, until=(dt.datetime.now(dnd.runs.UTC) + dt.timedelta(hours=8)).isoformat(), reviewed=False, reason="test")
        response = lambda command, **kw: SimpleNamespace(stdout="[]" if command[0] == "bd" else '{"result":{"agents":[]}}', returncode=0)
        with patch.object(dnd.subprocess, "run", side_effect=response), patch.object(dnd, "control") as control:
            self.assertTrue(dnd.turn_on(args)["preview"])
            control.assert_not_called()
            self.assertFalse(dnd.enabled())
            (units / "herdr-dnd-bot.service").write_text("drift")
            with self.assertRaises(ValueError): dnd.turn_on(args)
            (units / "herdr-dnd-bot.service").write_text("test")
            args.reviewed = True
            dnd.turn_on(args)
            self.assertTrue(dnd.enabled())
            control.assert_called_once_with("enable", "--now", "herdr-dnd-bot.service")

    def test_wake_for_pending_request_and_earliest_expiry(self):
        wake = importlib.import_module("claude-wake")
        at = dt.datetime(2026, 10, 20, 22, 20, tzinfo=dnd.runs.UTC)
        self.c["timeouts"]["yellow_minutes"] = 1
        rid = dnd.ask(SID, self.data, at=at)["req_id"]
        expiry = dnd.runs.stamp(dnd.request(rid)["content"]["expires_at"])
        plan = wake.next_wake(SID, at)
        self.assertEqual(plan["reason"], "dnd-expiry")
        self.assertEqual(dnd.runs.stamp(plan["timer_at"]), wake.fallback_after(expiry))
        self.assertEqual(dnd.runs.stamp(plan["at"]), at.replace(minute=46))

    def test_classify_uses_beads_and_w_once(self):
        from types import SimpleNamespace
        desc = descriptor("A2", commands=["git add one.py"], writes=["/repo/one.py"])
        desc["session"] = SID
        issue = dict(id="task-1", metadata=dict(contract_confirmed="task-1@today", lead_session=SID), labels=["agent-ready"])
        response = SimpleNamespace(stdout=json.dumps([issue]), returncode=0)
        with patch.object(dnd.subprocess, "run", return_value=response), patch.object(dnd.socket, "gethostname", return_value="lab"), patch.object(dnd.getpass, "getuser", return_value="tester"):
            self.assertEqual(dnd.classify(SID, desc)["result"], "allow")
            issue["id"] = "other"
            response.stdout = json.dumps([issue])
            with self.assertRaises(ValueError): dnd.classify(SID, desc)
            issue["id"] = "task-1"
            issue["metadata"]["contract_confirmed"] = "parent@today"
            response.stdout = json.dumps([issue])
            self.assertEqual(dnd.classify(SID, desc)["result"], "escalate")
            desc["rule"] = "W"
            rid = self.asked(steps=[dict(descriptor_sha256=dnd.policy.digest(desc))])
            decided = self.decision(rid); dnd.consume(SID, rid)
            canonical = dnd.root() / 'decided' / (rid + '.json')
            done = dnd.root() / 'items' / SID / 'done' / (rid + '.json')
            for path in (canonical, done):
                dnd.save(path, dict(decided, commit_status='needs_review'))
            self.assertEqual(dnd.classify(SID, desc)['result'], 'escalate')
            for path in (canonical, done):
                dnd.save(path, decided)
            self.assertEqual(dnd.classify(SID, desc)["result"], "allow")
            self.assertEqual(dnd.classify(SID, desc)["result"], "escalate")

    def test_a6_runtime_records_and_own_panes(self):
        from types import SimpleNamespace
        issue = dict(id="task-1", metadata=dict(contract_confirmed="task-1@today", lead_session=SID), labels=["waiting-lead"])
        registry = {SID: dict(lead_pane="w1:p1", workspace="w1", active=True)}
        actual_workspace = ["w1"]
        def response(argv, **kwargs):
            if argv[:2] == ["bd", "show"]:
                value = [issue]
            elif argv[:3] == ["herdr", "agent", "list"]:
                value = dict(result=dict(agents=[dict(pane_id="w1:p1", agent_status="idle"), dict(pane_id="w1:p4", agent_status="idle"), dict(pane_id="w1:p5", agent_status="idle")]))
            elif argv[:3] == ["herdr", "pane", "get"]:
                value = dict(result=dict(pane=dict(pane_id=argv[3], workspace_id=actual_workspace[0])))
            elif argv[:3] == ["herdr", "pane", "list"]:
                value = dict(result=dict(panes=[dict(pane_id="w1:p1"), dict(pane_id="w1:p2")]))
            else:
                raise AssertionError("不應執行描述命令：" + str(argv[:3]))
            return SimpleNamespace(stdout=json.dumps(value), returncode=0)
        def desc(commands=None, writes=None, **fields):
            value = descriptor("A6", commands=commands or [], writes=writes or [])
            value.update(session=SID, **fields)
            return value
        script = str(Path(dnd.__file__).parent)
        note = str(self.base / "home/.codex/memories/extensions/ad_hoc/notes/20261023-note.md")
        self.c["policy"]["worktree_roots"] = [str(self.base)]
        self.c["policy"]["governance_paths"] += [".codex/**", ".claude/**"]
        dnd.runs.atomic(dnd.runs.root() / "sessions" / SID / "panes.tsv", "w1:p1\t\ttask-1\nw1:p4\t\ttask-1\nw1:p5\t\ttask-2\n")
        with patch.object(dnd.subprocess, "run", side_effect=response), patch.object(dnd.socket, "gethostname", return_value="lab"), patch.object(dnd.getpass, "getuser", return_value="tester"), patch.object(dnd.pwd, "getpwuid", return_value=SimpleNamespace(pw_dir=str(self.base / "home"))), patch.object(dnd.runs, "sessions", return_value=registry):
            records = [desc(writes=[note]), desc(["bd remember --key sample 已確認的偏好"]),
                       desc(["mcp__openviking_memory__remember"], network=["openviking-memory"], memory=dict(messages=[dict(role="user", content="記住已確認的偏好 $literal")])),
                       desc(["git add docs/report/example.md", "git commit -m report"], ["docs/report/example.md"])]
            for value in records:
                self.assertEqual(dnd.classify(SID, value)["result"], "allow", value)
            for value in [desc(writes=[str(self.base / "home/.codex/config.md")]),
                          desc(writes=["/outside/note.md"]),
                          desc(["mcp__openviking_memory__remember"], network=["openviking-memory"], memory=dict(messages=[])),
                          desc(["git add ."], ["docs/report/example.md"]), desc(writes=["docs/agents/rules.md"])]:
                self.assertEqual(dnd.classify(SID, value)["result"], "escalate", value)
            self.assertEqual(dnd.classify(SID, desc(["herdr pane split w1:p1"]))["result"], "escalate")
            opened = desc(["herdr pane split --direction down w1:p4"])
            check = dnd.classify(SID, opened)
            self.assertEqual(check["result"], "allow")
            for command in ["herdr pane close w1:p4", "herdr agent get w1:p1",
                            shlex.join(["bash", script + "/herdr-watch-agent.sh", "w1:p1", "--max-min", "10", "--save", str(self.base / ".cache/screen.txt")])]:
                value = desc([command], [str(self.base / ".cache/screen.txt")] if command.startswith("bash") else [])
                self.assertEqual(dnd.classify(SID, value)["result"], "allow", command)
            for command in ["herdr pane close w1:p1", "herdr pane close w1:p2", "herdr pane close w1:p5", "herdr pane split w1:p2", "herdr pane split --env X=Y w1:p1"]:
                self.assertEqual(dnd.classify(SID, desc([command]))["result"], "escalate")
            data = dict(summary="開自己的子 pane", evidence="已讀回 workspace", rollback="關閉該 pane", opened_panes=[dict(pane_id="w1:p3", **{"from": "w1:p4"})])
            actual_workspace[0] = "other"
            with self.assertRaises(ValueError): dnd.report(SID, check["check_id"], opened, data)
            actual_workspace[0] = "w1"
            data["opened_panes"][0]["pane_id"] = "w1:p2"
            with self.assertRaises(ValueError): dnd.report(SID, check["check_id"], opened, data)
            data["opened_panes"][0]["pane_id"] = "w1:p3"
            dnd.report(SID, check["check_id"], opened, data)
            add = ["uv", "run", "--python", "3.14", "--no-project", "python", script + "/background-task.py", "pane-add", "w1:p3", "--session", SID, "--bead", "task-1"]
            value = desc([shlex.join(add)], [str(dnd.runs.root() / "sessions" / SID / "panes.tsv")])
            self.assertEqual(dnd.classify(SID, value)["result"], "allow")
            remove = add[:7] + ["pane-rm", "w1:p3", "--session", SID]
            self.assertEqual(dnd.classify(SID, desc([shlex.join(remove)]))["result"], "allow")
            self.assertEqual(dnd.classify(SID, desc([shlex.join(remove[:-2])]))["result"], "escalate")
            value["commands"] = [shlex.join(add).replace(SID, OTHER)]
            self.assertEqual(dnd.classify(SID, value)["result"], "escalate")


if __name__ == "__main__":
    unittest.main()
