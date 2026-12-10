"""離線驗證線別資料與既有清單一致。"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / 'task-order.py'
spec = importlib.util.spec_from_file_location('task_order_lanes', path)
order = importlib.util.module_from_spec(spec)
spec.loader.exec_module(order)
conf = order.load_conf()
issues = [
    {'id': 'a', 'title': 'A', 'status': 'in_progress', 'labels': [], 'metadata': {'lane': 'fix', 'sev': 2, 'urg': 2, 'cx': 'S', 'order_moved_at': '2026-12-07', 'order_moved_by': '主控'}},
    {'id': 'b', 'title': 'B', 'status': 'open', 'labels': [], 'metadata': {'lane': 'security', 'sev': 2, 'urg': 2, 'cx': 'S', 'order_moved_at': '2026-12-07', 'order_moved_by': '使用者'}},
    {'id': 'c', 'title': 'C', 'status': 'open', 'labels': [], 'metadata': {}},
]
args = SimpleNamespace(input='fixture', lead=None, lane=None, state=None, by_lane=True, top=None, json=False)
with patch.object(order, 'load', return_value=issues), contextlib.redirect_stdout(io.StringIO()) as output:
    order.cmd_list(args, conf)
lines = output.getvalue().splitlines()
with patch.object(order, 'load', return_value=issues), contextlib.redirect_stdout(io.StringIO()) as output:
    order.cmd_lanes(SimpleNamespace(input='fixture', json=True), conf)
data = json.loads(output.getvalue())
for lane, line in zip(data['lanes'], lines):
    assert line == '%s %s：在跑 %d／上限 %d，可開工 %d，還沒分類 %d' % (lane['lane'], lane['name'], lane['occupied'], lane['cap'], lane['ready'], lane['unclassified'])
assert [x['id'] for x in data['moved_by_others']] == ['a']
assert [order.moved_by_others(i) for i in issues] == [True, False, False]
assert next(x for x in data['rows'] if x['id'] == 'a')['occupied']
assert next(x for x in data['rows'] if x['id'] == 'c')['lane'] is None
expired = {'id': 'expired', 'title': 'Expired', 'status': 'open', 'labels': [], 'metadata': {'lane': 'fix', 'sev': 2, 'urg': 2, 'cx': 'S', 'now': '4：old', 'now_until': '2020-01-01T00:00:00+08:00'}}
active = {'id': 'active', 'title': 'Active', 'status': 'open', 'labels': [], 'metadata': {'lane': 'fix', 'sev': 2, 'urg': 2, 'cx': 'S', 'now': '4：new', 'now_until': '2099-01-01T00:00:00+08:00'}}
with patch.object(order, 'load', return_value=[expired, active]), contextlib.redirect_stdout(io.StringIO()) as output:
    order.cmd_lanes(SimpleNamespace(input='fixture', json=True), conf)
data = json.loads(output.getvalue())
assert {r['id']: r['now_active'] for r in data['rows']} == {'expired': False, 'active': True}
assert [r['id'] for r in data['now']] == ['active']
print('lanes json selftest 通過')
