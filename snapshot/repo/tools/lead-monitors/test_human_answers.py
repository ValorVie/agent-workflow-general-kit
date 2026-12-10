"""決策卡事件與投遞：離線測試。"""
import importlib.util
from pathlib import Path
import unittest
import subprocess
from unittest import mock

spec = importlib.util.spec_from_file_location('human_answers', Path(__file__).with_name('human_answers.py'))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class TestAnswers(unittest.TestCase):
    def test_gate_close_targets_blocked_task_not_gate_owner(self):
        delivered = []
        row = {'seq': 10, 'op': 'close', 'issue_id': 'gate-1',
               'issue': {'issue_type': 'gate', 'close_reason': 'timer expired',
                         'metadata': {'lead_session': 'wrong'}}}
        mod.process_event(row, lambda _: [], lambda *args: delivered.append(args), 'clone',
                          lambda _: [{'id': 'source-1', 'metadata': {'lead_session': 'right'}}])
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0][0], 'right')
        self.assertIn('source-1', delivered[0][1])
        self.assertIn('clone:10', delivered[0][2])

    def test_gate_respond_contains_answer_and_stable_event_key(self):
        row = {'seq': 11, 'op': 'close', 'issue_id': 'gate-2',
               'issue': {'issue_type': 'gate', 'labels': ['human'], 'close_reason': 'Responded'}}
        delivered = []
        for _ in range(2):
            mod.process_event(row, lambda _: [{'text': 'Response: 選 a'}],
                              lambda *args: delivered.append(args), 'clone',
                              lambda _: [{'id': 'source', 'metadata': {'lead_session': 'owner'}}])
        self.assertIn('選 a', delivered[0][1])
        self.assertEqual(delivered[0][2], delivered[1][2])

    def test_gate_without_owner_stops(self):
        row = {'seq': 12, 'op': 'close', 'issue_id': 'gate-3', 'issue': {'issue_type': 'gate'}}
        with self.assertRaises(ValueError):
            mod.process_event(row, lambda _: [], lambda *args: None, 'clone', lambda _: [{'id': 'source'}])

    def test_gate_falls_back_to_gate_owner(self):
        event = {'seq': 12, 'op': 'close', 'issue_id': 'gate-3',
                 'issue': {'issue_type': 'gate', 'close_reason': 'done',
                           'metadata': {'lead_session': 'gate-owner'}}}
        delivered = []
        mod.process_event(event, lambda _: [], lambda *args: delivered.append(args), 'clone',
                          lambda _: [{'id': 'source'}])
        self.assertEqual(delivered, [('gate-owner', '閘門 gate-3 已關閉｜來源 source｜done（被擋任務缺 lead_session，改送決策卡主控）',
                                      'gate-close:clone:12:source')])

    def test_response_and_dismissal(self):
        delivered = []
        events = [
            {'seq': 3, 'op': 'close', 'issue_id': 'lab-1', 'issue': {'labels': ['human'], 'close_reason': 'Responded', 'metadata': {'lead_session': 'owner-id', 'source_task': 'lab-parent'}}},
            {'seq': 4, 'op': 'close', 'issue_id': 'lab-2', 'issue': {'labels': ['human'], 'close_reason': 'Dismissed', 'metadata': {'lead_session': 'owner-id', 'source_task': 'lab-parent'}}},
            {'seq': 5, 'op': 'close', 'issue_id': 'lab-3', 'issue': {'labels': [], 'close_reason': 'Responded'}},
        ]
        for row in events:
            mod.process_event(row, lambda _: [{'text': 'Response: a'}], lambda *args: delivered.append(args), 'clone')
        self.assertEqual(len(delivered), 2)
        self.assertEqual(delivered[0][0], 'owner-id')
        self.assertIn('a', delivered[0][1])
        self.assertIn('lab-parent', delivered[0][1])
        self.assertIn('Dismissed', delivered[1][1])

    def test_missing_response_or_owner_is_error(self):
        row = {'seq': 1, 'op': 'close', 'issue_id': 'lab-1', 'issue': {'labels': ['human'], 'close_reason': 'Responded', 'metadata': {'lead_session': 'owner-id', 'source_task': 'lab-parent'}}}
        with self.assertRaises(ValueError):
            mod.process_event(row, lambda _: [], lambda *a: None, 'clone')
        row['issue']['metadata']['lead_session'] = ''
        with self.assertRaises(ValueError):
            mod.process_event(row, lambda _: [], lambda *a: None, 'clone')


class TestCheckpoint(unittest.TestCase):
    def test_same_sequence_different_event_requires_new_baseline(self):
        original = {'seq': 5, 'op': 'create', 'issue_id': 'lab-a'}
        other = {'seq': 5, 'op': 'create', 'issue_id': 'lab-b'}
        state = {'seq': 5, 'event_hash': mod.event_hash(original)}
        self.assertTrue(mod.checkpoint_matches(state, [original]))
        self.assertFalse(mod.checkpoint_matches(state, [other]))
        self.assertFalse(mod.checkpoint_matches(state, []))

    def test_initial_baseline_uses_head_after_retention(self):
        error = subprocess.CalledProcessError(1, ['bd'], output='{"code":"events_journal_truncated","floor":5,"head":13}')
        event = '{"seq":13,"op":"create","issue_id":"lab-x"}\n'
        with mock.patch.object(mod, 'bd', side_effect=[error, event]):
            events, truncated = mod.initial_events()
        self.assertTrue(truncated)
        self.assertEqual(events[0]['seq'], 13)


if __name__ == '__main__':
    unittest.main()
