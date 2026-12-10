"""試行審查的隔離行為與中斷時序。"""
import datetime as dt
import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
inbox = importlib.import_module('inbox')
runs = inbox.runs
waiter = importlib.import_module('inbox-wait')
SID = 'test-review-0001'


class Review(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {'BACKGROUND_TASK_ROOT': self.tmp.name}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        runs.root.cache_clear()
        self.addCleanup(runs.root.cache_clear)
        self.scope = runs.root() / 'sessions' / SID / 'scope.conf'
        runs.atomic(self.scope, 'FALLBACK_WAKE_MIN_GAP_MIN=0\nFALLBACK_KEEPWARM_MIN=\n')

    def test_m1_auto_requires_scope_opt_in_at_start_and_while_waiting(self):
        runs.atomic(self.scope, 'FALLBACK_LEAD_HARNESS=claude-code\n')
        inbox.write(SID, 'fallback', '⚠ no opt-in')
        with mock.patch.object(inbox, 'hook_generation', side_effect=OSError('must not start')):
            self.assertEqual(waiter.wait(SID, .01, automatic=True), 0)
        self.assertEqual(inbox.state(inbox.folder(SID), 'fallback')['seq_delivered'], 0)
        self.assertFalse((inbox.folder(SID) / 'waiter.heartbeat').exists())
        self.assertFalse((inbox.folder(SID) / 'waiter.owner').exists())
        runs.atomic(self.scope, 'FALLBACK_WAKE_MIN_GAP_MIN=30\nFALLBACK_KEEPWARM_MIN=\n')
        calls = []
        def remove_opt_in(_):
            calls.append(1)
            if len(calls) > 1:
                raise AssertionError('移除選入設定後仍等待')
            runs.atomic(self.scope, 'FALLBACK_LEAD_HARNESS=claude-code\n')
        with mock.patch.object(waiter.time, 'sleep', side_effect=remove_opt_in):
            self.assertEqual(waiter.wait(SID, .01, automatic=True), 0)
        self.assertEqual(inbox.state(inbox.folder(SID), 'fallback')['seq_delivered'], 0)
        self.scope.unlink()
        with mock.patch.object(inbox, 'eligible', return_value=True), mock.patch.object(waiter.time, 'sleep', side_effect=RuntimeError('manual still running')):
            with self.assertRaisesRegex(RuntimeError, 'manual still running'):
                waiter.wait(SID, .01, automatic=False)

    def test_m1_manual_session_and_dnd_only_keep_stdout_contract(self):
        self.scope.unlink()
        dnd = importlib.import_module('dnd')
        runs.atomic(dnd.root() / 'items' / SID / 'test.json', '{}')
        inbox.write(SID, 'dnd', 'manual dnd test')
        proc = __import__('subprocess').run([sys.executable, waiter.__file__, '--session', SID, '--poll-seconds', '.01'], capture_output=True, text=True, timeout=3)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('manual dnd test', proc.stdout)
        self.assertIn('需要加速時才重掛等待程式', proc.stdout)
        self.assertEqual(inbox.state(inbox.folder(SID), 'dnd')['seq_delivered'], 0)

    def test_m2_alarm_failure_does_not_poison_old_timer_health(self):
        wake = importlib.import_module('claude-wake')
        dnd = importlib.import_module('dnd')
        bg = importlib.import_module('background-task')
        row = {'active': True, 'harness': 'claude-code'}
        selected = {SID: (row, {})}
        def run(args, **kwargs):
            return mock.Mock(stdout='{"result":{"agents":[]}}' if args[0] == 'herdr' else '⚠ test', returncode=0)
        with mock.patch.object(inbox, 'selected_sessions', return_value=(selected, [])), \
             mock.patch.object(runs, 'sessions', return_value={SID: row}), \
             mock.patch.object(runs, 'alive', return_value=True), \
             mock.patch.object(inbox.subprocess, 'run', side_effect=run), \
             mock.patch.object(inbox, 'check_waiter', side_effect=RuntimeError('notify failed')) as check, \
             mock.patch.object(inbox, 'lead_names', return_value={SID: 'test'}), \
             mock.patch.object(dnd, 'needs_maintenance', return_value=False), \
             mock.patch.object(dnd, 'enabled', return_value=False), \
             mock.patch.object(bg, 'process_warnings', return_value=''):
            inbox.tick('fallback')
            self.assertIn('waiter-check', (inbox.folder(SID) / 'waiter.check-errors.json').read_text())
            self.assertEqual(json.loads(inbox.heartbeat().with_suffix('.json').read_text())['status'], 'ok')
            self.assertTrue(wake.timer_finished(SID, '2000-01-01T00:00:00+00:00'))
            self.assertTrue(inbox.pending(SID, due_only=True))
            data = {'job_id': 'test-job', 'token': 'test-token', 'identity': wake.identity(SID),
                    'timer_at': '2000-01-01T00:00:00+00:00', 'reason': 'test', 'nominal': '2000-01-01T00:00:00+00:00'}
            with mock.patch.object(wake, 'enabled', return_value=True), mock.patch.object(wake, 'load', return_value=data), \
                 mock.patch.object(wake, 'save'), mock.patch.object(wake, 'reminder', return_value=''), \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                wake.tick(SID, 'test-token')
            self.assertIn('⚠ test', output.getvalue())
            check.side_effect = None
            inbox.tick('fallback')
            self.assertFalse((inbox.folder(SID) / 'waiter.check-errors.json').exists())
        health = json.loads(inbox.heartbeat().with_suffix('.json').read_text())
        self.assertEqual(health['status'], 'ok')
        self.assertTrue(wake.timer_finished(SID, '2000-01-01T00:00:00+00:00'))

    def test_m3_idle_since_session_start_before_first_stop(self):
        now = dt.datetime.now(runs.UTC)
        row = {'ts': (now - dt.timedelta(minutes=11)).isoformat()}
        monitor = mock.Mock()
        orig = importlib.import_module
        with mock.patch('importlib.import_module', side_effect=lambda x: monitor if x == 'monitor' else orig(x)):
            inbox.check_waiter(SID, 'test', row, {'agent_status': 'idle'}, now)
        self.assertEqual(monitor.send_discord.call_count, 1)

    def test_m4_delayed_old_hook_cannot_override_cancel_or_new_hook(self):
        started = threading.Event()
        release = threading.Event()
        result = []
        real_register = inbox.register_waiter
        def delay_registration(sid, generation, owner):
            if generation == 10:
                started.set()
                self.assertTrue(release.wait(3))
            return real_register(sid, generation, owner)
        def old_hook():
            result.append(waiter.wait(SID, .01, automatic=True, generation=10))
        with mock.patch.object(inbox, 'register_waiter', side_effect=delay_registration):
            t = threading.Thread(target=old_hook, daemon=True)
            t.start()
            self.assertTrue(started.wait(3))
            inbox.cancel_waiter(SID, generation=20)
            release.set(); t.join(3)
            self.assertFalse(t.is_alive())
            self.assertEqual(result, [0])
            self.assertEqual(inbox.waiter_owner(SID), 'cancelled')
            started.clear(); release.clear(); result.clear()
            t = threading.Thread(target=old_hook, daemon=True)
            t.start()
            self.assertTrue(started.wait(3))
            self.assertTrue(inbox.register_waiter(SID, 30, 'new'))
            release.set(); t.join(3)
            self.assertFalse(t.is_alive())
            self.assertEqual(result, [0])
            self.assertFalse(inbox.register_waiter(SID, 15, 'late'))
            self.assertEqual(inbox.waiter_owner(SID), 'new')
            inbox.cancel_waiter(SID, generation=40)
            self.assertFalse(inbox.register_waiter(SID, 40, 'same-tick'))
            self.assertEqual(inbox.waiter_owner(SID), 'cancelled')

    def test_m4_generation_uses_hook_parent_not_delayed_python(self):
        def fake_stat(path, *args, **kwargs):
            pid = int(str(path).split('/')[2])
            parent, start = {100: (90, 30), 90: (80, 20), 80: (70, 10)}[pid]
            fields = ['S', str(parent)] + ['0'] * 17 + [str(start)]
            return 'x) ' + ' '.join(fields)
        def fake_cmd(path):
            pid = int(str(path).split('/')[2])
            return {90: b'uv\0', 80: b'sh\0', 70: b'/usr/bin/claude\0'}[pid]
        with mock.patch.object(inbox.os, 'getpid', return_value=100), mock.patch.object(inbox.os, 'sysconf', return_value=100), \
             mock.patch.object(Path, 'read_text', fake_stat), mock.patch.object(Path, 'read_bytes', fake_cmd):
            self.assertEqual(inbox.hook_generation(), (10, 80))

    def test_m4_same_tick_and_pid_wrap(self):
        pid_max = int(Path('/proc/sys/kernel/pid_max').read_text())
        self.assertTrue(inbox.register_waiter(SID, (100, pid_max - 1), 'old'))
        self.assertTrue(inbox.register_waiter(SID, (100, 2), 'new'))
        self.assertFalse(inbox.register_waiter(SID, (100, pid_max - 1), 'late'))
        self.assertEqual(inbox.waiter_owner(SID), 'new')

    def test_m4_manual_uses_its_start_not_old_claude_shell(self):
        tick = int(Path(f'/proc/{os.getpid()}/stat').read_text().rsplit(')', 1)[1].split()[19])
        self.assertTrue(inbox.register_waiter(SID, (tick - 1, 1), 'previous-hook'))
        with mock.patch.object(inbox, 'hook_generation', return_value=(tick - 2, 1)), \
             mock.patch.object(inbox, 'timer_ok', return_value=True), \
             mock.patch.object(waiter.time, 'sleep', side_effect=RuntimeError('manual registered')):
            with self.assertRaisesRegex(RuntimeError, 'manual registered'):
                waiter.manual_wait(SID, .01)
        self.assertNotEqual(inbox.waiter_owner(SID), 'previous-hook')

    def test_m4_automatic_takes_over_manual_waiter(self):
        runs.atomic(inbox.heartbeat(), runs.now())
        fake_claude = Path(self.tmp.name) / 'claude'
        fake_claude.symlink_to(sys.executable)
        # 讓手動工具與 Stop hook 分別成為 Claude 的子程序，不借用執行測試的 shell。
        code = '''\
import json, pathlib, subprocess, sys, time
python, script, sid, owner = sys.argv[1:]
manual = subprocess.Popen([python, script, '--session', sid, '--poll-seconds', '.05'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
automatic = None
try:
    deadline = time.monotonic() + 3
    while not pathlib.Path(owner).exists() and time.monotonic() < deadline:
        time.sleep(.01)
    assert pathlib.Path(owner).exists(), 'manual did not register'
    automatic = subprocess.Popen([python, script, '--poll-seconds', '.05'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    automatic.stdin.write(json.dumps({'session_id': sid, 'hook_event_name': 'Stop'})); automatic.stdin.close(); automatic.stdin = None
    out, err = manual.communicate(timeout=3)
    assert manual.returncode == 0, (out, err)
    assert automatic.poll() is None, automatic.communicate()
finally:
    for process in (manual, automatic):
        if process and process.poll() is None:
            process.terminate()
        if process:
            process.communicate(timeout=3)
'''
        proc = subprocess.run([str(fake_claude), '-c', code, sys.executable, waiter.__file__, SID, str(inbox.folder(SID) / 'waiter.owner')], capture_output=True, text=True, timeout=12)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_m4_delayed_manual_does_not_override_new_hook(self):
        ready, release = threading.Event(), threading.Event()
        results = []
        real_register = inbox.register_waiter
        def delayed(sid, generation, owner):
            ready.set()
            if not release.wait(3):
                raise RuntimeError('test timeout')
            return real_register(sid, generation, owner)
        def old_manual():
            results.append(waiter.manual_wait(SID, .01))
        with mock.patch.object(inbox, 'process_generation', return_value=10), mock.patch.object(inbox, 'register_waiter', side_effect=delayed):
            t = threading.Thread(target=old_manual, daemon=True); t.start()
            self.assertTrue(ready.wait(3))
            inbox.cancel_waiter(SID, generation=20)
            self.assertTrue(real_register(SID, 30, 'new'))
            release.set(); t.join(3)
            self.assertFalse(t.is_alive())
        self.assertEqual(results, [0])
        self.assertEqual(inbox.waiter_owner(SID), 'new')

    def test_m5_interrupted_after_stderr_does_not_confirm_delivery(self):
        inbox.write(SID, 'fallback', '⚠ pending')
        real_deliver = inbox.deliver
        def interrupted(*args, **kwargs):
            real_deliver(*args, **kwargs)
            raise SystemExit('terminated before hook exit')
        with mock.patch.object(inbox, 'deliver', side_effect=interrupted):
            with self.assertRaises(SystemExit):
                waiter.wait(SID, .01, automatic=True)
        state = inbox.state(inbox.folder(SID), 'fallback')
        self.assertEqual(state['seq_delivered'], 0)
        self.assertEqual(len(inbox.pending(SID, due_only=True)), 1)
        state['pending_since'] = (dt.datetime.now(runs.UTC) - dt.timedelta(minutes=46)).isoformat()
        inbox.save(inbox.folder(SID), 'fallback', state)
        monitor = mock.Mock(); orig = importlib.import_module
        with mock.patch('importlib.import_module', side_effect=lambda x: monitor if x == 'monitor' else orig(x)):
            inbox.check_waiter(SID, 'test', {}, None)
        self.assertEqual(monitor.send_discord.call_count, 1)
        self.assertIn('未確認送達', monitor.send_discord.call_args.args[0])
        inbox.ack(SID, 'fallback', 1)
        self.assertEqual(inbox.state(inbox.folder(SID), 'fallback')['seq_delivered'], 1)
        self.assertEqual(inbox.pending(SID, due_only=True), [])

    def test_m5_unconfirmed_delivery_does_not_spin_with_zero_gap(self):
        inbox.write(SID, 'fallback', '⚠ pending')
        data = inbox.state(inbox.folder(SID), 'fallback')
        data.update(waiter_attempt_seq=1, waiter_attempt_at=runs.now())
        inbox.save(inbox.folder(SID), 'fallback', data)
        with mock.patch.object(waiter.time, 'sleep', side_effect=RuntimeError('waiting for retry')):
            with self.assertRaisesRegex(RuntimeError, 'waiting for retry'):
                waiter.wait(SID, .01, automatic=True, generation=1)
        data['waiter_attempt_at'] = (dt.datetime.now(runs.UTC) - dt.timedelta(minutes=31)).isoformat()
        inbox.save(inbox.folder(SID), 'fallback', data)
        self.assertEqual(waiter.wait(SID, .01, automatic=True, generation=2), 2)
        self.assertEqual(inbox.state(inbox.folder(SID), 'fallback')['seq_delivered'], 0)

    def test_m5_kill_after_output_before_exit_two(self):
        inbox.write(SID, 'fallback', '⚠ kill replay')
        code = '''import importlib, os, signal, sys
sys.path.insert(0, sys.argv[1])
w = importlib.import_module("inbox-wait")
real = w.inbox.deliver
def kill_after_output(*args, **kwargs):
    real(*args, **kwargs)
    os.kill(os.getpid(), signal.SIGKILL)
w.inbox.deliver = kill_after_output
w.wait(sys.argv[2], .01, automatic=True, generation=1)
'''
        proc = subprocess.run([sys.executable, '-c', code, str(Path(waiter.__file__).parent), SID], capture_output=True, text=True, timeout=3)
        self.assertEqual(proc.returncode, -9)
        self.assertIn('kill replay', proc.stderr)
        self.assertEqual(inbox.state(inbox.folder(SID), 'fallback')['seq_delivered'], 0)
        self.assertEqual(len(inbox.pending(SID, due_only=True)), 1)

    def test_n1_two_faults_one_notification(self):
        now = dt.datetime.now(runs.UTC)
        row = {'last_stop': (now - dt.timedelta(minutes=11)).isoformat()}
        inbox.write(SID, 'fallback', '⚠ due')
        data = inbox.state(inbox.folder(SID), 'fallback')
        data['pending_since'] = (now - dt.timedelta(minutes=46)).isoformat()
        inbox.save(inbox.folder(SID), 'fallback', data)
        runs.atomic(inbox.folder(SID) / 'waiter.heartbeat', (now - dt.timedelta(minutes=4)).isoformat())
        monitor = mock.Mock(); orig = importlib.import_module
        with mock.patch('importlib.import_module', side_effect=lambda x: monitor if x == 'monitor' else orig(x)):
            inbox.check_waiter(SID, 'test', row, {'agent_status': 'idle'}, now)
        self.assertEqual(monitor.send_discord.call_count, 1)
        message = monitor.send_discord.call_args.args[0]
        self.assertIn('存活', message); self.assertIn('未確認送達', message)

    def test_n3_upper_bound_and_no_unused_started_file(self):
        self.assertEqual(waiter.minutes({'FALLBACK_KEEPWARM_MIN': '1430'}, 'FALLBACK_KEEPWARM_MIN', 55, True), 1430)
        with self.assertRaises(ValueError):
            waiter.minutes({'FALLBACK_KEEPWARM_MIN': '1440'}, 'FALLBACK_KEEPWARM_MIN', 55, True)
        with mock.patch.object(waiter.time, 'sleep', side_effect=RuntimeError('stop test')):
            with self.assertRaises(RuntimeError):
                waiter.wait(SID, .01, automatic=True)
        self.assertFalse((inbox.folder(SID) / 'waiter.started').exists())


if __name__ == '__main__':
    unittest.main()
