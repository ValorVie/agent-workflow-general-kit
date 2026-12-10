"""線別、到期來源與自由搬動的離線驗證。"""
import datetime as dt
import importlib.util
import io
import contextlib
import sys
import tempfile
import threading
import time
import os
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

path = Path(__file__).resolve().parents[1] / 'task-order.py'
spec = importlib.util.spec_from_file_location('task_order', path)
order = importlib.util.module_from_spec(spec)
spec.loader.exec_module(order)
now = dt.datetime(2026, 12, 7, 12, tzinfo=order.TZ)

def issue(name, **meta):
    return {'id': name, 'title': name, 'status': 'open', 'created_at': '2026-12-07T00:00:00Z',
            'metadata': {'sev': '2', 'urg': '2', 'cx': 'S', 'lane': 'fix', **meta}, 'labels': []}

conf = order.load_conf()
conf['SLOTS'] = 10
legacy = issue('legacy', now='4：點名', now_at='2026-12-07T19:07:28+08:00')
assert order.active_now(legacy, dt.datetime(2026, 12, 7, 23, 59, tzinfo=order.TZ))
assert not order.active_now(legacy, dt.datetime(2026, 12, 8, 0, 0, tzinfo=order.TZ))
old_large = issue('started', cx='L', start_ok_at='ok')
assert order.start_check('started', [old_large], now, conf)[0]
blocked_large = issue('large', lane='security', cx='L')
normal = issue('normal')
stats_rows = order.rank([blocked_large, normal], now, conf)
assert order.lane_stats([blocked_large, normal], stats_rows, conf)['security']['ready'] == 0
reserved = issue('reserved', start_ok_at='ok')
conf['SLOTS'] = 1
assert not order.start_check('normal', [reserved, normal], now, conf)[0]
assert order.start_check('reserved', [reserved, normal], now, conf)[0]
parked = dict(issue('parked', start_ok_at='ok', wait_reason='blocked: 等合併'), status='deferred', defer_until='2026-12-11T01:00:00Z')
waiting = dict(issue('waiting', start_ok_at='ok'), labels=['ready-for-human'])
assert order.start_check('normal', [parked, waiting, normal], now, conf)[0]  # 延後或等人的開工紀錄不占位
expired = dict(issue('expired', start_ok_at='ok'), status='deferred', defer_until='2026-12-07T01:00:00Z')
assert not order.start_check('normal', [expired, normal], now, conf)[0]  # 延後到期回到排隊（status 仍是 deferred）的開工紀錄照樣占位
conf['SLOTS'] = 10
unassigned = dict(issue('human', lane=None), labels=['ready-for-human'])
args = SimpleNamespace(input='fixture', lead=None, lane=None, state='等使用者', by_lane=True, top=5, json=True)
with patch.object(order, 'load', return_value=[unassigned]), contextlib.redirect_stdout(io.StringIO()) as output:
    order.cmd_list(args, conf)
assert __import__('json').loads(output.getvalue())[0]['id'] == 'human'
a, b = issue('a', now='1：事實'), issue('b', now='1：事實', order_before='a', order_moved_at='1')
assert [r['id'] for r in order.rank([a, b], now, conf)] == ['b', 'a']
x = issue('x', order_before='a', order_moved_at='1')
assert [r['id'] for r in order.rank([a, x], now, conf)] == ['x', 'a']
args = SimpleNamespace(task='p', before='c', after=None, until=None, by='測試', reason='測試')
parent = issue('p'); child = issue('c')
child['dependencies'] = [{'type': 'parent-child', 'depends_on_id': 'p'}]
with patch.object(order, 'load', return_value=[parent, child]), patch.object(order, 'bd_set') as write:
    try:
        order.cmd_move(args, conf)
        raise AssertionError('總覽不能搬')
    except SystemExit as exc:
        assert '總覽' in str(exc)
    args.task, args.before = 'c', 'p'
    try:
        order.cmd_move(args, conf)
        raise AssertionError('總覽不能作基準')
    except SystemExit as exc:
        assert '總覽' in str(exc)
    write.assert_not_called()
recent = issue('recent', order_moved_at=order.stamp(), order_moved_by='主控', order_reason='調整原因')
with patch.object(order, 'load', return_value=[recent]), contextlib.redirect_stdout(io.StringIO()) as output:
    order.cmd_changes(SimpleNamespace(days=3, input=None), conf)
assert '主控' in output.getvalue() and '調整原因' in output.getvalue()
missing = issue('m', cx=None)
missing['due_at'] = '2026-12-07T00:00:00Z'
assert order.rank([missing], now, conf)[0]['seg'] == 4
missing['metadata']['due_source'] = '承諾'
assert order.rank([missing], now, conf)[0]['seg'] == 1
assert not order.start_check('m', [missing], now, conf)[0]
old_unassigned = issue('old', lane=None, sev='4', cls_at='2026-11-01T00:00:00Z')
assert order.rank([old_unassigned], now, conf)[0]['seg'] == 4
assert order.start_check('absent', [], now, conf)[0] is False
parent, child = issue('p'), issue('c')
child['dependencies'] = [{'type': 'parent-child', 'depends_on_id': 'p'}]
assert not order.start_check('p', [parent, child], now, conf)[0]
assert order.start_check('c', [parent, child], now, conf)[0]
assert not order.start_check('a', [issue('a', lane=None)], now, conf)[0]
assert not order.start_check('a', [issue('a', cx='L')], now, conf)[0]
assert order.start_check('a', [issue('a', cx='L', cx_approved='yes')], now, conf)[0]
assert not order.start_check('a', [dict(issue('a'), labels=['waiting-lead'])], now, conf)[0]
assert order.start_check('a', [dict(issue('a', start_ok_at='yes'), labels=['waiting-lead'])], now, conf)[0]
lots = [issue(str(i), sev='4', urg='4') for i in range(4)]
lots[-1]['metadata'].update(sev='1', urg='1')
assert not order.start_check('3', lots, now, conf)[0]
assert order.start_check('0', lots, now, conf)[0]
running = [dict(issue('running'+str(i)), status='in_progress') for i in range(2)]
other = [issue('security', lane='security')]
conf['SLOTS'] = 2
assert not order.start_check('a', running + other + [issue('a')], now, conf)[0]
assert order.start_check('a', running + other + [issue('a', now='4：使用者', now_until='2026-12-07T23:59:59+08:00')], now, conf)[0]
assert order.rank([issue('a', now='4：使用者', now_until='2026-12-06T23:59:59+08:00')], now, conf)[0]['seg'] != 0
five = [issue(name, lane=name) for name in order.lanes(conf)[:5]]
conf['SLOTS'] = 10
rows = order.rank(five, now, conf); stats = order.lane_stats(five, rows, conf)
assert all(x['cap'] == 2 for x in stats.values() if x['ready'])
conf['LANE_W_fix'] = 2
rows = order.rank(five, now, conf); stats = order.lane_stats(five, rows, conf)
assert stats['fix']['cap'] == 4 and stats['feature']['cap'] == 2
conf.pop('LANE_W_fix')

sys.path.insert(0, str(path.parent))
import start_guard
assert start_guard.task_in('acme-arch-old docs/records/acme-arch-new.1/report.md') == 'acme-arch-new.1'
assert start_guard.marked_tasks('lens-run: acme-arch-a acme-arch-b.1\nacme-arch-c') == ['acme-arch-a', 'acme-arch-b.1']
assert start_guard.dispatch_tasks('只確認 acme-arch-a 是否歸哪條線') == []
assert start_guard.dispatch_tasks('lens-run: acme-arch-a acme-arch-b.1\n正文參考 acme-arch-c') == ['acme-arch-a', 'acme-arch-b.1']
assert start_guard.dispatch_tasks('讀 docs/records/acme-arch-a/brief.md；參考 acme-arch-b') == ['acme-arch-a']
assert start_guard.task_in('沒有任務號') is None
def result(issue):
    return type('Result', (), {'stdout': __import__('json').dumps([issue])})()
with patch.object(start_guard.subprocess, 'run', return_value=result({'status': 'open', 'metadata': {'start_ok_at': 'ok'}})):
    assert start_guard.safe_check('acme-arch-a')
with patch.object(start_guard.subprocess, 'run', return_value=result({'status': 'closed'})):
    assert start_guard.safe_check('acme-arch-a')
with patch.object(start_guard.subprocess, 'run', return_value=result({'status': 'open', 'metadata': {}})):
    assert not start_guard.safe_check('acme-arch-a')
with patch.object(start_guard.subprocess, 'run', side_effect=OSError()), contextlib.redirect_stderr(io.StringIO()) as warning:
    assert start_guard.safe_check('acme-arch-a') and '放行' in warning.getvalue()
with patch.object(start_guard.subprocess, 'run', return_value=result({'status': 'open', 'metadata': {'start_ok_at': 'ok'}})):
    for kind in ('Agent', 'Task'):
        payload = {'tool_name': kind, 'tool_input': {'prompt': 'lens-run: acme-arch-a\n審查'}}
        with patch.object(sys, 'stdin', io.StringIO(__import__('json').dumps(payload))), contextlib.redirect_stdout(io.StringIO()) as output:
            start_guard.main()
        assert not output.getvalue()
        payload['tool_input']['prompt'] = '沒有任務號'
        with patch.object(sys, 'stdin', io.StringIO(__import__('json').dumps(payload))), contextlib.redirect_stdout(io.StringIO()) as output:
            start_guard.main()
        assert not output.getvalue()
with patch.object(start_guard, 'safe_check', side_effect=lambda task, repo: task == 'acme-arch-a'), \
     patch.object(sys, 'stdin', io.StringIO(__import__('json').dumps({'tool_name':'Agent', 'tool_input':{'prompt':'lens-run: acme-arch-a acme-arch-b.1'}}))), \
     contextlib.redirect_stdout(io.StringIO()) as output:
    start_guard.main()
assert 'acme-arch-b.1' in output.getvalue() and 'deny' in output.getvalue()

# 沒有標記但引用紀錄的派工，只在未開工時提醒。
prompts = __import__('json').loads((Path(__file__).parent / 'fixtures/agent_dispatch_prompts.json').read_text())
assert len(prompts) == 3
for prompt in prompts:
    for started in (False, True):
        with patch.object(start_guard, 'safe_check', return_value=started) as checked, \
             patch.object(sys, 'stdin', io.StringIO(__import__('json').dumps({'tool_name': 'Agent', 'tool_input': {'prompt': prompt}}))), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            start_guard.main()
        checked.assert_called_once_with('acme-arch-0z17o', None)
        if started:
            assert not output.getvalue()
        else:
            value = __import__('json').loads(output.getvalue())['hookSpecificOutput']
            assert 'additionalContext' in value and 'task-order.py start acme-arch-0z17o' in value['additionalContext']
            assert 'permissionDecision' not in value
with patch.object(start_guard, 'safe_check', return_value=True) as checked, \
     patch.object(sys, 'stdin', io.StringIO(__import__('json').dumps({'tool_name': 'Agent', 'tool_input': {'prompt': 'lens-run: acme-arch-a\ndocs/records/acme-arch-b/brief.md'}}))), \
     contextlib.redirect_stdout(io.StringIO()):
    start_guard.main()
checked.assert_called_once_with('acme-arch-a', None)

prompt = '參考 docs/records/acme-arch-a/report.md，再做 docs/records/acme-arch-b/brief.md；重複 docs/records/acme-arch-b/evidence.md'
with patch.object(start_guard, 'safe_check', side_effect=lambda task, repo: task == 'acme-arch-a') as checked, \
     patch.object(sys, 'stdin', io.StringIO(__import__('json').dumps({'tool_name': 'Agent', 'tool_input': {'prompt': prompt}}))), \
     contextlib.redirect_stdout(io.StringIO()) as output:
    start_guard.main()
assert [call.args[0] for call in checked.call_args_list] == ['acme-arch-a', 'acme-arch-b']
warning = __import__('json').loads(output.getvalue())['hookSpecificOutput']['additionalContext']
assert 'acme-arch-b' in warning and 'acme-arch-a' not in warning

# 兩位呼叫者共用同一把鎖；第一筆寫入後，第二筆重新讀回並被占位擋住。
with tempfile.TemporaryDirectory() as tmp:
    items = [issue('one'), issue('two')]
    c = dict(conf, SLOTS=1)
    def write(task, pairs, **kwargs):
        time.sleep(0.05)
        next(i for i in items if i['id'] == task)['metadata'].update(pairs)
    outcomes = []
    def attempt(task):
        try:
            order.cmd_start(SimpleNamespace(task=task, input=None, dry_run=False, by='自測'), c)
            outcomes.append((task, True))
        except SystemExit:
            outcomes.append((task, False))
    with patch.dict(os.environ, BACKGROUND_TASK_ROOT=tmp), patch.object(order, 'load', side_effect=lambda _: items), patch.object(order, 'bd_set', side_effect=write):
        threads = [threading.Thread(target=attempt, args=(task,)) for task in ('one', 'two')]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
    assert sorted(ok for _, ok in outcomes) == [False, True], outcomes
    import json
    logs = [json.loads(line) for line in (Path(tmp) / 'task-order-start.jsonl').read_text().splitlines()]
    assert sorted(row['ok'] for row in logs) == [False, True], logs
with tempfile.TemporaryDirectory() as tmp:
    with patch.object(order, 'load', return_value=[issue('write-fail')]), patch.object(order, 'bd_set', side_effect=SystemExit('寫入失敗')), contextlib.redirect_stdout(io.StringIO()) as output:
        try:
            order.start_locked(SimpleNamespace(task='write-fail', input=None, by='自測'), conf, tmp)
        except SystemExit:
            pass
    assert '可以開工' not in output.getvalue()
    assert not json.loads((Path(tmp) / 'task-order-start.jsonl').read_text())['ok']
print('lanes_start_selftest OK')
