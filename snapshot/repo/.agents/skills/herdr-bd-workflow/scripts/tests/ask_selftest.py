"""離線測試決策卡查重；不連真實 Beads。"""
import importlib.util
import pathlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
spec = importlib.util.spec_from_file_location('ask', pathlib.Path(__file__).parents[1] / 'ask.py')
ask = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ask)


class FakeBD:
    def __init__(self):
        self.rows = []
        self.comments = []
        self.deps = []
        self.calls = []
        self.fail_target = None

    def list_cards(self, label):
        return [row for row in self.rows if label in row['labels'] and row['status'] != 'closed']

    def create(self, title, description, metadata, label, pending=False):
        iid = 'lab-' + str(1 + sum(row['id'].startswith('lab-') for row in self.rows))
        self.rows.append({'id': iid, 'title': title, 'labels': ['done-first-pending' if pending else 'human', label],
                          'status': 'open', 'metadata': metadata, 'description': description})
        return iid

    def create_gate(self, title, description, metadata, label, due):
        self.create(title, description, metadata, label)
        self.rows[-1].update(issue_type='gate', blocks=metadata['source_task'], due=due,
                             dependents=[dict(id=metadata['source_task'], dependency_type='blocks')])
        return 'lab-1'

    def add_dep(self, issue_id, gate):
        self.deps.append((issue_id, gate))

    def show(self, issue_id):
        return next((row for row in self.rows if row['id'] == issue_id), {'id': issue_id, 'status': 'open'})

    def run(self, *args):
        self.calls.append(args)
        if args[0] == 'update':
            meta = self.show(args[1]).setdefault('metadata', {})
            if '--add-label' in args:
                self.show(args[1])['labels'].append(args[args.index('--add-label') + 1])
            if '--remove-label' in args:
                self.show(args[1])['labels'].remove(args[args.index('--remove-label') + 1])
            if '--metadata' in args:
                meta.update(json.loads(args[args.index('--metadata') + 1]))
            if '--unset-metadata' in args:
                meta.pop(args[args.index('--unset-metadata') + 1], None)
        elif args[:2] == ('human', 'respond'):
            self.comment(args[2], 'Response: ' + args[3])
            self.show(args[2])['status'] = 'closed'
            self.show(args[2])['close_reason'] = 'Responded'
        elif args[0] == 'close':
            self.show(args[1]).update(status='closed', close_reason=args[args.index('--reason') + 1])

    def comment(self, issue_id, text):
        if issue_id == self.fail_target:
            raise subprocess.CalledProcessError(1, ['bd'])
        self.comments.append((issue_id, text))

    def list_comments(self, issue_id):
        return [{'text': text} for iid, text in self.comments if iid == issue_id]


class TestAsk(unittest.TestCase):
    def test_m1_incomplete_done_first_is_not_a_human_card(self):
        for failed in ('comment', 'close'):
            bd = FakeBD()
            data = dict(title='t', background='b', options=['a'], recommended='a', action='decision',
                        source=['s1', 's2'], lead_session='session-1', fingerprint='x', done_first='A', revert='undo')
            if failed == 'comment':
                bd.fail_target = 's2'
            else:
                original = bd.run
                def run(*args):
                    if args[0] == 'close':
                        raise subprocess.CalledProcessError(1, ['bd'])
                    return original(*args)
                bd.run = run
            with self.subTest(failed=failed), self.assertRaisesRegex(ValueError, 'lab-1.*修'):
                ask.submit(bd, data, True)
            card = bd.rows[0]
            self.assertIn('done-first-pending', card['labels'])
            self.assertNotIn('human', card['labels'])
            with self.assertRaises(ValueError):
                ask.reply(bd, 'respond', 'lab-1', 'a', [], 'none', False, True)
            self.assertFalse(any(text.startswith('Response:') for _, text in bd.comments))

    def test_m2_codex_same_session_does_not_notify(self):
        for key in ('CLAUDE_CODE_SESSION_ID', 'CODEX_THREAD_ID', 'CODEX_COMPANION_SESSION_ID'):
            bd = FakeBD()
            bd.rows = [dict(id='card', title='題目', status='open', labels=['human'],
                            metadata={'ask': {'kind': 'decision'}, 'lead_session': 'codex-session-123'})]
            with self.subTest(key=key), mock.patch.dict(os.environ, {key: 'codex-session-123'}, clear=True), \
                 mock.patch.object(ask.inbox, 'write') as write:
                ask.reply(bd, 'respond', 'card', 'a', [], 'none', False, True)
                write.assert_not_called()

    def test_m3_resume_existing_response_notifies_once(self):
        bd = FakeBD()
        bd.rows = [dict(id='card', title='t', status='open', labels=['human'],
                        metadata={'lead_session': 'owner-session-1', 'ask': {'kind': 'decision'},
                                  'followup_pending': {'targets': ['a'], 'answer': 'yes'}}), dict(id='a', status='open')]
        bd.comment('card', 'Response: yes')
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': 'other-session-1'}, clear=True), \
             mock.patch.object(ask.inbox, 'write') as write:
            ask.reply(bd, 'respond', 'card', 'yes', ['a'], None, False, True)
            self.assertEqual(len(bd.list_comments('card')), 1)
            write.assert_called_once()

    def test_n2_due_abbreviation_is_respected(self):
        base = ['ask.py', '--title', 't', '--background', 'b', '--recommended', 'a',
                '--lead-session', 'session-123', '--fingerprint', 'test', '--option', 'a',
                '--action', 'execution', '--user-step', 'onsite', '--minutes', '10', '--du', '+2d']
        with mock.patch.object(sys, 'argv', base), mock.patch.object(ask, 'submit', return_value='preview') as submit, \
             mock.patch.object(ask.subprocess, 'run', return_value=mock.Mock(returncode=0, stderr='')):
            ask.main()
            self.assertEqual(submit.call_args.args[1]['due'], '+2d')
    def test_new_arguments(self):
        script = str(pathlib.Path(__file__).parents[1] / 'ask.py')
        base = [sys.executable, script, '--title', 't', '--background', 'b', '--recommended', 'a',
                '--lead-session', 'session-123', '--fingerprint', 'test', '--option', 'a']
        for extra, message in ((['--action', 'decision', '--user-step', 'nod'], '--user-step 只能配'),
                      (['--action', 'execution', '--user-step', 'onsite'], 'onsite 必須'),
                      (['--action', 'decision', '--done-first', 'A'], '--done-first 只能配'),
                      (['--action', 'execution', '--done-first', 'A', '--revert', 'undo'], '--done-first 只能配')):
            with self.subTest(extra=extra):
                p = subprocess.run(base + extra, capture_output=True, text=True)
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertIn(message, p.stderr)

    def test_onsite_cli_omits_due_and_default_stays(self):
        base = ['ask.py', '--title', 't', '--background', 'b', '--recommended', 'a',
                '--lead-session', 'session-123', '--fingerprint', 'test', '--option', 'a', '--action', 'execution']
        for extra, expected in [([], '+1d'), (['--user-step', 'onsite', '--minutes', '10'], None),
                                (['--user-step', 'onsite', '--minutes', '10', '--due', '+2d'], '+2d')]:
            with self.subTest(extra=extra), mock.patch.object(sys, 'argv', base + extra), \
                 mock.patch.object(ask, 'submit', return_value='preview') as submit, \
                 mock.patch.object(ask.subprocess, 'run', return_value=mock.Mock(returncode=0, stderr='')):
                ask.main()
                self.assertEqual(submit.call_args.args[1]['due'], expected)

    def test_onsite_without_due_and_done_first(self):
        bd = FakeBD()
        data = dict(title='題目', background='背景', options=['a'], recommended='a', action='execution',
                    source=['source'], lead_session='session-1', fingerprint='x', user_step='onsite', minutes=5, due=None)
        ask.submit(bd, data, True)
        self.assertIsNone(bd.rows[0]['due'])
        self.assertEqual(bd.rows[0]['metadata']['ask']['user_step'], 'onsite')
        self.assertEqual(bd.rows[0]['metadata']['ask']['minutes'], 5)
        data.update(action='decision', fingerprint='y', user_step=None, done_first='A', revert='改回')
        ask.submit(bd, data, True)
        card = bd.rows[-1]
        self.assertNotIn('issue_type', card)
        self.assertEqual(card['status'], 'closed')
        self.assertIn('主控決定', card['close_reason'])
        self.assertIn('done-first', card['labels'])
        self.assertIn('改回', card['description'])
        self.assertFalse(any(text.startswith('Response:') for _, text in bd.comments))
        self.assertTrue(any(iid == 'source' and '主控決定' in text for iid, text in bd.comments))
        data['fingerprint'] = 'x'
        with self.assertRaises(ValueError):
            ask.submit(bd, data, True)

    def test_respond_inbox(self):
        for owner, current, fail, count in [('owner-123', 'other-123', False, 1),
                                             ('owner-123', 'owner-123', False, 0),
                                             (None, 'other-123', False, 0),
                                             ('owner-123', 'other-123', True, 1)]:
            bd = FakeBD()
            bd.rows = [dict(id='card', title='題目', status='open', labels=['human'],
                            metadata={'ask': {'kind': 'decision'}, 'lead_session': owner})]
            with self.subTest(owner=owner, current=current, fail=fail), \
                 mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': current}), \
                 mock.patch.object(ask.inbox, 'write', side_effect=OSError('failed') if fail else None) as write:
                ask.reply(bd, 'respond', 'card', '原話', [], '無後續', False, True)
                self.assertEqual(write.call_count, count)
                self.assertEqual(bd.rows[0]['status'], 'closed')
    def test_source_without_start_can_ask(self):
        bd = FakeBD()
        data = dict(source=['no-start'], fingerprint='f', lead_session='owner', title='題目', background='背景',
                    options=['a'], recommended='a', action='decision')
        self.assertIn('預覽', ask.submit(bd, data, False))
        self.assertEqual(bd.rows, [])

    def test_pane_gate_same_status_as_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            herdr = pathlib.Path(tmp) / 'herdr'
            status_path = pathlib.Path(tmp) / 'status.json'
            herdr.write_text('#!/bin/sh\ncat "$TEST_HERDR_STATUS"\n')
            herdr.chmod(0o755)
            for key in ('wait_pane', 'gate_when'):
                bd = FakeBD(); bd.repo = tmp
                meta = {key: 'w1:p1' if key == 'wait_pane' else 'pane:w1:p1'}
                bd.rows.append(dict(id='source', status='open', labels=['waiting-lead'], metadata=meta,
                                    comments=[{'text': '觸發條件：交件已到'}]))
                data = dict(title='題目', background='背景', options=['a'], recommended='a', action='decision',
                            source=['source'], lead_session='owner', fingerprint='x')
                with mock.patch.dict(os.environ, HERDR_BIN=str(herdr), TEST_HERDR_STATUS=str(status_path)):
                    for status in ('working', None):
                        status_path.write_text(json.dumps({'result': {'agents': [{'pane_id': 'w1:p1', 'agent_status': status}]}}) if status else 'invalid')
                        self.assertIn('預覽', ask.submit(bd, data, False))
                    status_path.write_text(json.dumps({'result': {'agents': [{'pane_id': 'w1:p1', 'agent_status': 'done'}]}}))
                    with self.assertRaisesRegex(ValueError, '交件已到'):
                        ask.submit(bd, data, False)
                    data['ask_first'] = '先問使用者'
                    self.assertEqual(ask.submit(bd, data, True), 'lab-1')

    def test_triggered_source_requires_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            bd = FakeBD()
            bd.repo = tmp
            bd.rows.append(dict(id='source', status='open', labels=['waiting-lead'],
                                metadata={'gate_when': 'file:/'}, comments=[{'text': '觸發條件：交件已到'}]))
            data = dict(title='題目', background='背景', options=['a'], recommended='a',
                        action='decision', source=['source'], lead_session='owner', fingerprint='x')
            with self.assertRaisesRegex(ValueError, '交件已到'):
                ask.submit(bd, data, True)
            self.assertEqual(len(bd.rows), 1)
            data['ask_first'] = '先確認必要事實'
            ask.submit(bd, data, True)
            record = json.loads((pathlib.Path(tmp) / '.background-task/ask-card-blocks.jsonl').read_text())
            self.assertEqual(record['reason'], '先確認必要事實')

    def test_multiple_sources_and_reply(self):
        bd = FakeBD()
        data = dict(title='題目', background='背景', options=['a'], recommended='a',
                    action='decision', source=['lab-2', 'lab-3'], lead_session='owner', fingerprint='x')
        self.assertIn('lab-2, lab-3', ask.submit(bd, data, apply=False))
        self.assertEqual(bd.deps, [])
        ask.submit(bd, data, apply=True)
        self.assertEqual(bd.deps, [('lab-3', 'lab-1')])
        bd.rows[0]['dependents'] = [dict(id=x, dependency_type='blocks') for x in ('lab-2', 'lab-3')]
        bd.rows.extend([dict(id=x, status='open') for x in ('lab-2', 'lab-3')])
        ask.reply(bd, 'respond', 'lab-1', '原話', [], None, False, False)
        self.assertEqual(bd.calls, [])
        ask.reply(bd, 'respond', 'lab-1', '原話', [], None, False, True)
        self.assertEqual(bd.calls[1], ('human', 'respond', 'lab-1', '原話'))
        self.assertEqual(json.loads(bd.calls[-2][3])['followup'], ['lab-2', 'lab-3'])
        self.assertEqual(len(bd.list_comments('lab-2')) + len(bd.list_comments('lab-3')), 2)
        bd.rows[-1]['status'] = 'closed'
        with self.assertRaises(ValueError):
            ask.reply(bd, 'respond', 'lab-1', '原話', [], None, False, True)

    def test_existing_card_rejects_unblocked_source(self):
        bd = FakeBD()
        data = dict(title='題目', background='背景', options=['a'], recommended='a', action='decision',
                    source=['lab-2'], lead_session='owner', fingerprint='x')
        ask.submit(bd, data, True)
        data['source'].append('lab-3')
        for apply in (False, True):
            with self.assertRaisesRegex(ValueError, 'lab-1.*lab-3'):
                ask.submit(bd, data, apply)
        self.assertEqual(bd.comments, [])

    def test_second_comment_failure_can_resume_without_duplicate(self):
        bd = FakeBD()
        bd.rows = [dict(id='card', status='open', labels=['human'], metadata={'ask': '{"kind":"decision"}'}),
                   dict(id='a', status='open'), dict(id='b', status='open')]
        bd.fail_target = 'b'
        with self.assertRaises(subprocess.CalledProcessError):
            ask.reply(bd, 'respond', 'card', '原話', ['a', 'b'], None, False, True)
        self.assertEqual(bd.rows[0]['status'], 'closed')
        self.assertIn('followup_pending', bd.rows[0]['metadata'])
        bd.fail_target = None
        ask.reply(bd, 'followup', 'card', '', [], None, False, True)
        self.assertEqual([x[0] for x in bd.comments], ['card', 'a', 'b'])
        self.assertNotIn('followup_pending', bd.rows[0]['metadata'])
        self.assertEqual(bd.rows[0]['metadata']['followup'], ['a', 'b'])

    def test_open_pending_resume_with_or_without_recorded_response(self):
        for already_recorded in (False, True):
            bd = FakeBD()
            bd.rows = [dict(id='card', status='open', labels=['human'], metadata={'ask': {'kind': 'decision'},
                       'followup_pending': {'targets': ['a'], 'answer': '原話'}}), dict(id='a', status='open')]
            if already_recorded:
                bd.comment('card', 'Response: 原話')
            ask.reply(bd, 'respond', 'card', '原話', ['a'], None, False, True)
            self.assertEqual(len(bd.list_comments('card')), 1)
            self.assertEqual(len(bd.list_comments('a')), 1)
            self.assertNotIn('followup_pending', bd.rows[0]['metadata'])

    def test_dismissed_pending_can_clear_with_reason_without_forwarding(self):
        bd = FakeBD()
        bd.rows = [dict(id='card', status='closed', close_reason='Dismissed: 不採用', labels=['human'],
                        metadata={'ask': {'kind': 'decision'}, 'followup_pending': {'targets': ['a'], 'answer': '原話'}}),
                   dict(id='a', status='open')]
        ask.reply(bd, 'followup', 'card', '', [], '已略過', False, True)
        self.assertEqual(bd.rows[0]['metadata']['followup'], 'none: 已略過')
        self.assertNotIn('followup_pending', bd.rows[0]['metadata'])
        self.assertEqual(bd.list_comments('a'), [])

    def test_no_source_none_later_and_followup(self):
        bd = FakeBD()
        bd.rows = [dict(id='card', status='open', labels=['human'], metadata={'ask': {'kind': 'decision'}})]
        with self.assertRaises(ValueError):
            ask.reply(bd, 'respond', 'card', '原話', [], None, False, True)
        ask.reply(bd, 'respond', 'card', '原話', [], None, True, True)
        self.assertEqual(len(bd.calls), 1)
        bd.rows[0]['status'] = 'closed'
        ask.reply(bd, 'followup', 'card', '', [], '維持現狀', False, True)
        self.assertEqual(json.loads(bd.calls[-2][3])['followup'], 'none: 維持現狀')

    def test_followup_monitor_cases(self):
        base = {'status': 'closed', 'closed_at': '2026-11-18T00:00:00Z', 'labels': ['human'],
                'metadata': {'ask': {'kind': 'decision'}}, 'title': 'card'}
        rows = []
        for iid, followup in [('missing', None), ('exists', ['target']), ('none', 'none: 完成'), ('unknown', ['absent'])]:
            row = dict(base, id=iid, metadata=dict(base['metadata']))
            if followup is not None:
                row['metadata']['followup'] = followup
            rows.append(row)
        rows += [dict(base, id='old', closed_at='2026-11-15T00:00:00Z'),
                 dict(base, id='string', metadata={'ask': '{"kind":"decision"}'}),
                 dict(base, id='pending', metadata={'ask': {'kind': 'decision'}, 'followup_pending': {'targets': ['target'], 'answer': 'a'}}),
                 {'id': 'target', 'status': 'open', 'title': 'target', 'issue_type': 'task'}]
        with tempfile.TemporaryDirectory() as folder:
            file = pathlib.Path(folder) / 'issues.jsonl'
            file.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            env = dict(os.environ, FALLBACK_FOLLOWUP_START='2026-11-16T00:00:00+08:00')
            proc = subprocess.run([sys.executable, str(pathlib.Path(__file__).parents[1] / 'beads_waiting.py'),
                                   '--jsonl', str(file), '--scope-roots', 'missing exists none unknown old string pending target'],
                                  text=True, capture_output=True, env=env, check=True)
            self.assertIn('⚠ 已回卡未寫後續', proc.stdout)
            self.assertIn('⚠ 後續任務不存在', proc.stdout)
            self.assertTrue(any('string' in line and '已回卡未寫後續' in line for line in proc.stdout.splitlines()))
            self.assertTrue(any('pending' in line and '後續留言待補' in line for line in proc.stdout.splitlines()))
            for iid in ('exists', 'none', 'old'):
                self.assertFalse(any(iid in line for line in proc.stdout.splitlines() if line.startswith("⚠")))
            env['FALLBACK_FOLLOWUP_START'] = ''
            proc = subprocess.run(proc.args, text=True, capture_output=True, env=env, check=True)
            self.assertNotIn('⚠ 已回卡未寫後續', proc.stdout)
            self.assertNotIn('⚠ 後續任務不存在', proc.stdout)

    def test_same_fingerprint_creates_one_card_and_adds_comment(self):
        bd = FakeBD()
        data = dict(title='選哪個？', background='背景', options=['a：是', 'b：否'],
                    recommended='a', action='decision', source='lab-2',
                    lead_session='owner', fingerprint='payment:shop:order')
        self.assertEqual(ask.submit(bd, data, apply=True), 'lab-1')
        self.assertEqual(ask.submit(bd, data, apply=True), 'lab-1')
        self.assertEqual(len(bd.rows), 1)
        self.assertEqual(len(bd.comments), 1)
        self.assertEqual(bd.rows[0]['metadata']['source_task'], 'lab-2')
        self.assertEqual(bd.rows[0]['issue_type'], 'gate')
        self.assertEqual(bd.rows[0]['blocks'], 'lab-2')
        self.assertTrue(bd.rows[0]['due'])

    def test_dry_run_does_not_create_or_comment(self):
        bd = FakeBD()
        data = dict(title='題目', background='背景', options=['a'], recommended='a',
                    action='decision', source='lab-2', lead_session='owner', fingerprint='x')
        ask.submit(bd, data, apply=False)
        self.assertEqual(bd.rows, [])
        self.assertEqual(bd.comments, [])

    def test_no_source_creates_regular_task(self):
        bd = FakeBD()
        data = dict(title='提醒', background='背景', options=['a'], recommended='a',
                    action='execution', source='', lead_session='owner', fingerprint='no-source')
        ask.submit(bd, data, apply=True)
        self.assertNotIn('issue_type', bd.rows[0])

    def test_multiple_matching_cards_is_an_error(self):
        bd = FakeBD()
        label = ask.fingerprint_label('x')
        bd.rows = [{'id': '1', 'labels': [label], 'status': 'open'},
                   {'id': '2', 'labels': [label], 'status': 'open'}]
        data = dict(title='題目', background='背景', options=['a'], recommended='a',
                    action='decision', source='lab-2', lead_session='owner', fingerprint='x')
        with self.assertRaises(ValueError):
            ask.submit(bd, data, apply=True)
        self.assertEqual(bd.comments, [])


if __name__ == '__main__':
    unittest.main()
