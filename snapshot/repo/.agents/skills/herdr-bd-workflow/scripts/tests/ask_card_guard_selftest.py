"""離線驗證決策卡 Stop 與合併提醒。"""
import datetime
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dnd

SCRIPT = Path(__file__).resolve().parents[1] / 'ask-card-guard.py'
MONITOR = '.agents/skills/herdr-bd-workflow/scripts/monitor.py'
OPERATOR = Path('tools/git-hooks/operator-login-check.py')
COMMAND_CARD = '請貼上執行。\n```bash\nset -e\nprintf ok\n```'


def stamp(offset=0):
    return (datetime.datetime.now() + datetime.timedelta(minutes=offset)).strftime('%H:%M')


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        bd = self.bin / 'bd'
        bd.write_text('#!/bin/sh\ncase "$FAKE_BD" in\n fail) exit 1;;\n slow) exec /bin/sleep 5;;\n *) printf "%s" "$FAKE_BD";;\nesac\n')
        bd.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        CLAUDE_PROJECT_DIR=str(self.root), FAKE_BD='[]')
        self.operator = self.root / OPERATOR
        self.operator.parent.mkdir(parents=True)
        # selftest-all 的變異副本只含技能，使用同一組 CLI 契約的替身。
        self.operator.write_text("import sys\nif 'set -e' in sys.stdin.read():\n    print('STRICT', file=sys.stderr)\n    sys.exit(42)\n")
        self.payload = dict(hook_event_name='Stop', session_id='test-session',
                            last_assistant_message=f'🟡 [{stamp()}] 任務｜舊→新｜下一步｜要你：決定\na：同意')

    def run_hook(self, payload=None, *, timeout=4):
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload or self.payload),
                              text=True, capture_output=True, env=self.env, timeout=timeout)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.stderr = proc.stderr
        return json.loads(proc.stdout) if proc.stdout else None

    def test_event_time_recorded_and_boundaries(self):
        now = datetime.datetime(2026, 12, 9, 10, 14)

        def check(text):
            return dnd.invalid_event_times(text, now)

        self.assertEqual([hit['difference'] for hit in check('🟢 [10:43] 任務')], [29])
        earlier = dnd.invalid_event_times('🟡 [17:00] 任務', now.replace(hour=17, minute=38))
        self.assertEqual([hit['difference'] for hit in earlier], [38])
        for stamp in ("10:13", "10:14", "10:11", "10:17", "13:2x"):
            self.assertFalse(check(f"🟢 [{stamp}] 任務"), stamp)
        self.assertFalse(dnd.invalid_event_times("🟢 [23:59] 任務", now.replace(hour=0, minute=1)))
        self.assertFalse(check("> 🟢 [10:43] 引用\n```\n🟢 [10:43] 程式\n```"))
        self.assertEqual(len(check("- 🟢 [10:43] 一\n# 🟡 [11:00] 二")), 2)

    def test_event_time_blocks_without_other_checks(self):
        past = stamp(-30)
        self.payload['last_assistant_message'] = f'🟢 [{past}] 私有回覆測試字串'
        response = self.run_hook()
        self.assertIsNotNone(response)
        self.assertEqual(response['decision'], 'block')
        self.assertIn(f'[{past}]', response['reason'])
        self.assertIn("date '+%H:%M'", response['reason'])
        log = self.root / '.background-task' / 'event-time-blocks.jsonl'
        record, = map(json.loads, log.read_text().splitlines())
        self.assertEqual(record['session'], 'test-session')
        self.assertIn(record['now'], {stamp(), stamp(-1)})
        self.assertEqual(record['lines'][0]['time'], past)
        self.assertIn(record['lines'][0]['difference'], {30, 31})
        self.assertNotIn('私有回覆測試字串', log.read_text())
        self.payload['stop_hook_active'] = True
        self.assertIsNone(self.run_hook())
        self.assertEqual(len(log.read_text().splitlines()), 1)

    def test_all_reasons_in_one_decision(self):
        source = next((parent / OPERATOR for parent in SCRIPT.parents if (parent / OPERATOR).is_file()), None)
        if source:
            shutil.copyfile(source, self.operator)
        past, future = stamp(-30), stamp(30)
        self.payload['last_assistant_message'] = f'🟡 [{past}] 待決\n🟢 [{future}] 完成\n\n' + COMMAND_CARD
        response = self.run_hook()
        self.assertEqual(response['decision'], 'block')
        reason = response['reason']
        for expected in (f'[{past}]', f'[{future}]', 'ask.py', 'STRICT'):
            self.assertIn(expected, reason)
        log = self.root / '.background-task' / 'event-time-blocks.jsonl'
        record, = map(json.loads, log.read_text().splitlines())
        self.assertEqual([row['time'] for row in record['lines']], [past, future])
        self.payload['last_assistant_message'] = COMMAND_CARD
        self.assertIn('STRICT', self.run_hook()['reason'])

    def test_other_checks_fail_without_losing_event_time(self):
        self.payload['last_assistant_message'] = f'🟡 [{stamp(-30)}] 待決'
        for response in ('fail', 'invalid json', 'slow'):
            with self.subTest(bd=response):
                self.env['FAKE_BD'] = response
                self.assertIn("date '+%H:%M'", self.run_hook(timeout=3)['reason'])
                self.assertIn('決策卡', self.stderr)
        self.operator.write_text('import time\ntime.sleep(5)\n')
        self.assertIn("date '+%H:%M'", self.run_hook(timeout=3)['reason'])
        self.assertIn('operator-login-check', self.stderr)
        self.env['FAKE_BD'] = '[]'
        self.operator.write_text('raise SystemExit(1)\n')
        self.assertIn('ask.py', self.run_hook()['reason'])

    def test_operator_and_card_share_deadline(self):
        self.payload['last_assistant_message'] = f'🟡 [{stamp(-30)}] 待決'
        self.operator.write_text('import time\ntime.sleep(1.25)\n')
        self.env['FAKE_BD'] = 'slow'
        self.assertIn("date '+%H:%M'", self.run_hook(timeout=3)['reason'])
        self.assertIn('決策卡', self.stderr)

    def test_event_record_error_preserves_other_reason(self):
        log = self.root / '.background-task' / 'event-time-blocks.jsonl'
        log.mkdir(parents=True)
        self.payload['last_assistant_message'] = f'🟡 [{stamp(-30)}] 待決'
        reason = self.run_hook()['reason']
        self.assertIn('ask.py', reason)
        self.assertNotIn('date', reason)
        self.assertIn('事件行時間', self.stderr)

    def test_missing_open_closed_and_boundaries(self):
        self.assertEqual(self.run_hook()['decision'], 'block')
        records = (self.root / '.background-task' / 'ask-card-blocks.jsonl').read_text().splitlines()
        self.assertEqual(json.loads(records[0])['session'], 'test-session')
        self.assertNotIn('任務', records[0])
        self.payload['last_assistant_message'] += ' acme-arch-ab12'
        self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-ab12', status='open')])
        self.assertIsNone(self.run_hook())
        self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-ab12', status='closed')])
        self.assertEqual(self.run_hook()['decision'], 'block')
        self.env['FAKE_BD'] = '[]'
        self.assertEqual(self.run_hook()['decision'], 'block')
        self.payload['stop_hook_active'] = True
        self.assertIsNone(self.run_hook())
        self.payload['stop_hook_active'] = False
        self.payload['agent_id'] = 'child'
        self.assertIsNone(self.run_hook())
        self.payload.pop('agent_id')
        self.payload['last_assistant_message'] = '普通回覆\na：選項'
        self.assertIsNone(self.run_hook())
        self.env['FAKE_BD'] = '[]'
        self.payload['last_assistant_message'] = '🟡 事件｜要你：請執行'
        self.assertEqual(self.run_hook()['decision'], 'block')

    def test_five_char_card_id(self):
        # bd 任務編號長到 5 碼以上（例：acme-arch-0do8h），開著的卡也要被認得
        self.payload['last_assistant_message'] = f'🟡 [{stamp()}] 任務｜要你：決定（卡 acme-arch-0do8h）'
        self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-0do8h', status='open')])
        self.assertIsNone(self.run_hook())
        self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-0do8h', status='closed')])
        self.assertEqual(self.run_hook()['decision'], 'block')
        self.payload['last_assistant_message'] = f'🟡 [{stamp()}] 任務｜要你：決定（子任務 acme-arch-0do8h.1 不是卡）'
        self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-0do8h', status='open')])
        self.assertEqual(self.run_hook()['decision'], 'block')

    def test_failure_timeout_and_stale_transcript(self):
        self.env['FAKE_BD'] = 'fail'
        self.assertIsNone(self.run_hook())
        self.env['FAKE_BD'] = 'slow'
        self.assertIsNone(self.run_hook())
        self.env['FAKE_BD'] = '[]'
        transcript = self.root / 'history.jsonl'
        transcript.write_text(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': self.payload['last_assistant_message']}]}}))
        self.payload.pop('last_assistant_message')
        self.payload['transcript_path'] = str(transcript)
        self.assertIsNone(self.run_hook())

    def test_review_counterexamples(self):
        allowed = [
            '僅轉述別人的原話：\n> 🟡 [10:00] 任務｜要你：決定\n> a：同意',
            '昨天已處理：\n> 🟡 [10:00] 任務｜要你：執行',
            '格式範例：\n```text\n🟡 [10:00] 任務｜要你：決定\na：同意\n```',
            '🟢 [10:00] 任務｜進行中｜繼續調查｜要你：不用',
            '一般回覆，沒有燈號',
        ]
        for text in allowed:
            for with_card in (False, True):
                with self.subTest(text=text, with_card=with_card):
                    self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-ab12', status='open')]) if with_card else '[]'
                    self.payload['last_assistant_message'] = text.replace('[10:00]', f'[{stamp()}]') + (' acme-arch-ab12' if with_card else '')
                    self.assertIsNone(self.run_hook())
        blocked = [
            '🟡 [10:00] 任務｜待決｜等回覆｜要你：決定\na：同意',
            '🟡 [10:00] 任務｜進行中｜繼續調查｜要你：無',
            '🟡 [10:00] 任務｜暫緩｜等我查完｜要你：暫時不要執行',
            '🟡 [10:00] 任務｜待決｜等回覆｜要你：a／b\n\na：同意\nb：拒絕',
            '🟡 [10:00] 任務｜待決｜等回覆｜要你：a／b\n\n兩案影響如下。\n\n選項：\na：同意\nb：拒絕',
            '🟡 [10:00] 任務｜待決｜等回覆｜要你：不用急著決定，請明天回答 a／b\na：同意\nb：拒絕',
            '🟡 [10:00] 任務｜待決｜等回覆｜要你：暫時不要部署，先選 a／b\na：同意\nb：拒絕',
            '🔴 [10:00] 緊急事件｜要你：馬上處理',
            ' 🟡 [10:00] 任務｜要你：決定',
            '   🟡 [10:00] 任務｜要你：決定',
            '- 🟡 [10:00] 任務｜要你：決定',
            '**🟡 [10:00] 任務**｜要你：決定',
            '- **🟡 [10:00] 任務**｜要你：決定',
            '1. 🔴 [10:00] 緊急｜要你：處理',
            '## 🔴 [10:00] 緊急',
        ]
        for text in blocked:
            with self.subTest(text=text):
                self.env['FAKE_BD'] = '[]'
                self.payload['last_assistant_message'] = text.replace('[10:00]', f'[{stamp()}]')
                self.assertEqual(self.run_hook()['decision'], 'block')
                self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-ab12', status='open')])
                self.payload['last_assistant_message'] += '\nacme-arch-ab12'
                self.assertIsNone(self.run_hook())
        for separator in ('.', ')', '、', '：', ':', '(同意)', '（同意）'):
            with self.subTest(separator=separator):
                text = f'🟡 [{stamp()}] 任務｜待決｜等回覆｜要你：a／b\na{separator} 同意\nb{separator} 拒絕'
                self.payload['last_assistant_message'] = text.replace('[10:00]', f'[{stamp()}]')
                self.env['FAKE_BD'] = '[]'
                self.assertEqual(self.run_hook()['decision'], 'block')
                self.payload['last_assistant_message'] += ' acme-arch-ab12'
                self.env['FAKE_BD'] = json.dumps([dict(id='acme-arch-ab12', status='open')])
                self.assertIsNone(self.run_hook())

    def test_merge_monitor(self):
        def git(*args):
            return subprocess.run(['git', '-C', str(self.root), *args], capture_output=True, text=True, check=True).stdout
        git('init', '-q')
        git('config', 'user.email', 'test@example.invalid')
        git('config', 'user.name', 'test')
        file = self.root / MONITOR
        file.parent.mkdir(parents=True)
        file.write_text('old')
        git('add', '.')
        git('commit', '-qm', 'base')
        git('checkout', '-qb', 'change')
        file.write_text('new')
        git('commit', '-qam', 'change')
        git('checkout', '-q', '-')
        output = git('merge', 'change')
        payload = dict(hook_event_name='PostToolUse', tool_name='Bash', cwd=str(self.root),
                       tool_input=dict(command='git merge change'), tool_response=dict(stdout=output, stderr='', interrupted=False))
        self.assertIn('重掛 alert.sh', self.run_hook(payload)['hookSpecificOutput']['additionalContext'])
        payload['tool_response']['stdout'] = 'Already up to date.\n'
        self.assertIsNone(self.run_hook(payload))
        git('checkout', '-qb', 'unrelated')
        (self.root / 'other').write_text('x')
        git('add', 'other')
        git('commit', '-qm', 'other')
        git('checkout', '-q', '-')
        payload['tool_input']['command'] = 'git merge unrelated'
        payload['tool_response']['stdout'] = git('merge', 'unrelated')
        self.assertIsNone(self.run_hook(payload))

        git('checkout', '-qb', 'change-again')
        file.write_text('newer')
        git('commit', '-qam', 'change again')
        git('checkout', '-q', '-')
        payload['cwd'] = str(self.root.parent)
        payload['tool_input']['command'] = shlex.join(['git', '-C', str(self.root), 'merge', 'change-again'])
        payload['tool_response']['stdout'] = git('merge', 'change-again')
        self.assertIn('重掛 alert.sh', self.run_hook(payload)['hookSpecificOutput']['additionalContext'])
        git('checkout', '-qb', 'unrelated-again')
        (self.root / 'other').write_text('y')
        git('commit', '-qam', 'other again')
        git('checkout', '-q', '-')
        payload['tool_input']['command'] = shlex.join(['git', '-C', str(self.root), 'merge', 'unrelated-again'])
        payload['tool_response']['stdout'] = git('merge', 'unrelated-again')
        self.assertIsNone(self.run_hook(payload))


if __name__ == '__main__':
    unittest.main()
