"""巡檢分級與隔離確認。所有資料都在暫存目錄。"""
import contextlib
import datetime as dt
import io
import importlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
m = importlib.import_module('monitor')
T = dt.datetime(2026, 11, 1, 12, tzinfo=dt.timezone.utc)
A, B = 'sess-aaaa-0001', 'sess-bbbb-0002'

class Patrol(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {'BACKGROUND_TASK_ROOT': self.tmp.name})
        env.start(); self.addCleanup(env.stop)
        self.clock = [T]
        p = mock.patch.object(m, 'now', lambda: self.clock[0]); p.start(); self.addCleanup(p.stop)
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="*"\n')

    def scope(self, sid, contents):
        p = m.runs.root() / 'sessions' / sid / 'scope.conf'
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(contents)

    def test_repeat_settings_patterns_and_exception(self):
        rows = m.add_alerts('alpha', ['地址 1', '地址 2', '地址 3', '地址 4'])
        self.assertEqual(m.patrol_levels(A, rows), {})
        (m.runs.root() / 'fallback.conf').write_text('FALLBACK_ALERT_REPEAT_CAP=1\n')
        self.assertEqual(m.patrol_levels(A, rows), {})
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=3\n')
        self.assertEqual([m.patrol_levels(A, rows).get(r['seq'], False) for r in rows], [False, False, False, True])
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=1\nFALLBACK_ALERT_ALWAYS_WAKE="alpha"\n')
        self.assertFalse(any(m.patrol_levels(A, rows).values()))
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="地址"\n')
        self.assertTrue(all(m.patrol_levels(A, rows).values()))
        with mock.patch.object(m, 'alert_shape', side_effect=ValueError('failure')):
            self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=1\n')
            self.assertFalse(any(m.patrol_levels(A, rows).values()))

    def test_cap_zero_disables_patterns_and_patrol_ack_limits(self):
        rows = m.add_alerts('alpha', ['摘要一', '重要', '摘要二'])
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=0\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.assertEqual(m.patrol_levels(A, rows), {})
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        rendered = m.render(A, m.unread(A))
        self.assertIn('--patrol-through 3', rendered)
        self.assertIn('--seq 2', rendered)
        m.main(['ack', '--session', A, '--patrol-through', '2'])
        self.assertEqual([r['seq'] for r in m.unread(A)], [2, 3])
        self.assertEqual([r['seq'] for r in m.unread(B)], [1, 2, 3])

    def test_patrol_escalates_after_interval_and_grace(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\n')
        m.add_alerts('alpha', ['摘要'])
        with mock.patch.object(m, 'send_discord') as send:
            self.clock[0] += dt.timedelta(minutes=69)
            self.assertEqual(m.main(['escalate']), 0)
            send.assert_not_called()
            self.clock[0] += dt.timedelta(minutes=1)
            self.assertEqual(m.main(['escalate']), 0)
            send.assert_called_once()

    def test_listener_waits_until_patrol_due(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        m.add_alerts('alpha', ['摘要'])
        self.clock[0] += dt.timedelta(minutes=59, seconds=59)
        monotonic = [0.0]
        def sleep(seconds):
            monotonic[0] += seconds
            self.clock[0] += dt.timedelta(seconds=seconds)
        def number(key, kind=int):
            return {'FALLBACK_ALERT_QUIET_SEC': 2, 'FALLBACK_ALERT_MAX_WAIT_SEC': 8,
                    'FALLBACK_ALERT_ESCALATE_MIN': 10, 'FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS': 24}[key]
        out = io.StringIO()
        with mock.patch.object(m.time, 'monotonic', side_effect=lambda: monotonic[0]), mock.patch.object(m.time, 'sleep', side_effect=sleep), mock.patch.object(m, 'number', side_effect=number), contextlib.redirect_stdout(out):
            m.cmd_listen(SimpleNamespace(session=A, poll_sec=1, timeout=10))
        self.assertEqual(monotonic[0], 3)
        self.assertIn('巡檢 alpha', out.getvalue())

    def test_patrol_handoff_waits_until_due(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="beta"\n')
        m.add_alerts('alpha', ['摘要'])
        self.clock[0] += dt.timedelta(minutes=10)
        self.assertEqual(m.unread(B), [])
        self.clock[0] += dt.timedelta(minutes=59)
        self.assertEqual(m.unread(B), [])
        self.clock[0] += dt.timedelta(minutes=1)
        self.assertEqual([r['seq'] for r in m.unread(B)], [1])

    def test_earliest_patrol_interval_and_exception(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_MIN=90\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_MIN=30\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        row = m.add_alerts('alpha', ['摘要'])[0]
        self.assertEqual(m.handoff_starts([row])[1], T + dt.timedelta(minutes=30))
        with mock.patch.object(m, 'alert_shape', side_effect=ValueError('bad')):
            self.assertEqual(m.handoff_starts([row]).get(1, T), T)
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\n')
        self.assertEqual(m.handoff_starts([row]), {})

    def test_listener_cache_reuses_scope_and_classification_then_detects_edit(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="beta"\n')
        history = m.add_alerts('alpha', ['摘要'])
        state = m.listen_cache_open()
        self.assertGreaterEqual(state['fd'], 0)
        self.addCleanup(lambda: os.close(state['fd']) if state['fd'] >= 0 else None)
        with mock.patch.object(m, 'LISTEN_CACHE', state), mock.patch.object(m, 'patrol_levels', wraps=m.patrol_levels) as classify, mock.patch.object(m, 'patrol_settings', wraps=m.patrol_settings) as settings:
            m.listen_cache_check(state)
            self.assertTrue(m.patrol_view(history)[0][A][1])
            m.listen_cache_check(state)
            self.assertTrue(m.patrol_view(history)[0][A][1])
            self.assertEqual(classify.call_count, 1)
            self.assertEqual(settings.call_count, 0)
            (m.runs.root() / 'sessions' / A / 'other.txt').write_text('unrelated')
            m.listen_cache_check(state)
            self.assertTrue(m.patrol_view(history)[0][A][1])
            self.assertEqual(classify.call_count, 1)
            self.assertEqual(settings.call_count, 0)
            changed_history = history + [dict(seq=2, at=m.iso(T), source='alpha', text='摘要', discord_sent=False)]
            m.patrol_view(changed_history)
            self.assertEqual(classify.call_count, 2)
            m.patrol_view(changed_history)
            self.assertEqual(classify.call_count, 2)
            self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=0\n')
            m.listen_cache_check(state)
            self.assertEqual(m.patrol_view(history)[0], {})
            self.assertEqual(settings.call_count, 1)

    def test_listener_refreshes_scope_during_polling(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\n')
        m.add_alerts('alpha', ['摘要'])
        clock = [0.0]
        def sleep(seconds):
            clock[0] += seconds
            if clock[0] == 1:
                self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        def number(key, kind=int):
            return {'FALLBACK_ALERT_QUIET_SEC': 2, 'FALLBACK_ALERT_MAX_WAIT_SEC': 8,
                    'FALLBACK_ALERT_ESCALATE_MIN': 10, 'FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS': 24}[key]
        out = io.StringIO()
        with mock.patch.object(m.time, 'monotonic', side_effect=lambda: clock[0]), mock.patch.object(m.time, 'sleep', side_effect=sleep), mock.patch.object(m, 'number', side_effect=number), contextlib.redirect_stdout(out):
            m.cmd_listen(SimpleNamespace(session=A, poll_sec=1, timeout=5))
        self.assertIn('逾時，沒有新告警', out.getvalue())
        self.assertNotIn('#1 ', out.getvalue())

    def test_cache_detects_new_scope_in_existing_session(self):
        directory = m.runs.root() / 'sessions' / 'sess-cccc-0003'
        directory.mkdir(parents=True)
        state = m.listen_cache_open()
        self.assertGreaterEqual(state['fd'], 0)
        self.addCleanup(lambda: os.close(state['fd']) if state['fd'] >= 0 else None)
        (directory / 'scope.conf').write_text('FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=1\n')
        m.listen_cache_check(state)
        self.assertIn('sess-cccc-0003', state['configs'])

    def test_malformed_patrol_does_not_stop_listener(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要\n')
        m.add_alerts('alpha', ['摘要'])
        clock = [0.0]
        def sleep(seconds):
            clock[0] += seconds
        def number(key, kind=int):
            return {'FALLBACK_ALERT_QUIET_SEC': 2, 'FALLBACK_ALERT_MAX_WAIT_SEC': 8,
                    'FALLBACK_ALERT_ESCALATE_MIN': 10, 'FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS': 24}[key]
        out = io.StringIO()
        with mock.patch.object(m.time, 'monotonic', side_effect=lambda: clock[0]), mock.patch.object(m.time, 'sleep', side_effect=sleep), mock.patch.object(m, 'number', side_effect=number), contextlib.redirect_stdout(out):
            m.cmd_listen(SimpleNamespace(session=A, poll_sec=1, timeout=10))
        self.assertEqual(clock[0], 2)
        self.assertIn('#1 ', out.getvalue())

    def test_always_wake_overrides_pattern(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_ALWAYS_WAKE="example-watch-a"\nFALLBACK_ALERT_PATROL_PATTERNS="每日摘要"\n')
        row = m.add_alerts('example-watch-a', ['每日摘要'])[0]
        self.assertFalse(m.patrol_levels(A, [row]).get(row['seq'], False))

    def test_bad_configuration_is_isolated(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=0\nFALLBACK_ALERT_PATROL_MIN=oops\n')
        path = m.runs.root() / 'fallback.conf'
        path.write_text('FALLBACK_ALERT_ESCALATE_MIN=17\nFALLBACK_ALERT_PATROL_PATTERNS="摘要\n')
        row = m.add_alerts('alpha', ['摘要'])[0]
        self.assertEqual(m.number('FALLBACK_ALERT_ESCALATE_MIN'), 17)
        with mock.patch.dict(os.environ, {'FALLBACK_ALERT_PATROL_MIN': 'oops'}):
            self.assertNotIn('FALLBACK_ALERT_PATROL_MIN', m.inbox.conf(B))
        self.assertEqual(m.handoff_starts([row])[1], T + dt.timedelta(minutes=60))
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要\n')
        self.assertEqual([r['seq'] for r in m.unread(B)], [1])
        self.assertEqual(m.handoff_starts([row])[1], T + dt.timedelta(minutes=60))
        for key in ('FALLBACK_ALERT_REPEAT_CAP', 'FALLBACK_ALERT_PATROL_MIN', 'FALLBACK_ALERT_ALWAYS_WAKE', 'FALLBACK_ALERT_PATROL_PATTERNS'):
            self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\n' + key + '="未閉合\n')
            self.assertEqual([r['seq'] for r in m.unread(B)], [1])
            self.assertEqual(m.handoff_starts([row])[1], T + dt.timedelta(minutes=60))
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_MIN=oops\n')
        self.assertEqual(m.handoff_starts([row])[1], T + dt.timedelta(minutes=60))

    def test_bad_alert_does_not_discard_other_patrol_starts(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        valid = m.add_alerts('alpha', ['摘要'])[0]
        invalid = dict(seq=2, at='invalid', source='alpha', text='摘要')
        missing = dict(at=m.iso(T), source='alpha', text='摘要')
        self.assertEqual(m.handoff_starts([invalid, missing, valid]), {1: T + dt.timedelta(minutes=60)})

    def test_patrol_confirmation_after_handoff_is_session_only(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="alpha"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        self.scope(B, 'FALLBACK_ALERT_SOURCES="alpha"\n')
        m.add_alerts('alpha', ['摘要'])
        self.clock[0] += dt.timedelta(minutes=71)
        self.assertEqual([r['seq'] for r in m.unread(B)], [1])
        m.main(['ack', '--session', A, '--patrol-through', '1'])
        self.assertTrue(m.rows(m.alerts_dir() / 'acks.jsonl')[-1].get('patrol'))
        self.assertEqual([r['seq'] for r in m.unread(B)], [1])
        with mock.patch.object(m, 'send_discord') as send:
            self.assertEqual(m.main(['escalate']), 0)
            send.assert_not_called()

    def test_patrol_ack_shared_subscription(self):
        self.scope(A, 'FALLBACK_ALERT_SOURCES="*"\nFALLBACK_ALERT_REPEAT_CAP=3\nFALLBACK_ALERT_PATROL_PATTERNS="摘要"\n')
        m.add_alerts('alpha', ['摘要'])
        self.clock[0] += dt.timedelta(minutes=61)
        m.main(['ack', '--session', A, '--patrol-through', '1'])
        self.assertEqual(m.unread(A), [])
        self.assertEqual([r['seq'] for r in m.unread(B)], [1])

if __name__ == '__main__':
    unittest.main()
