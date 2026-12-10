"""每次執行一次：以 Beads 事件喚醒回答決策卡的負責主控。"""
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
REPO = Path(os.environ.get('LEAD_MON_ROOT', str(ROOT))).resolve()
sys.path.insert(0, str(ROOT / '.agents/skills/herdr-bd-workflow/scripts'))
monitor = importlib.import_module('monitor')
DEADLINE = time.monotonic() + 20


def process_event(event, comments, emit, generation, dependents=None):
    issue = event.get('issue') or {}
    reason = issue.get('close_reason', '')
    if event.get('op') != 'close':
        return
    if issue.get('issue_type') == 'gate':
        if dependents is None:
            raise ValueError('閘門缺少被擋任務查詢')
        if reason == 'Responded':
            responses = [c.get('text', '') for c in comments(event['issue_id']) if c.get('text', '').startswith('Response: ')]
            if not responses:
                raise ValueError('找不到決策卡回答：' + event['issue_id'])
            reason = responses[-1].removeprefix('Response: ')
        rows = dependents(event['issue_id'])
        for row in rows:
            owner = (row.get('metadata') or {}).get('lead_session')
            fallback = not owner
            if fallback:
                owner = (issue.get('metadata') or {}).get('lead_session')
            if not owner:
                raise ValueError('被擋任務缺 lead_session：' + row['id'])
            text = ' '.join(f"閘門 {event['issue_id']} 已關閉｜來源 {row['id']}｜{reason}".split())
            if fallback:
                text += '（被擋任務缺 lead_session，改送決策卡主控）'
            emit(owner, text, f"gate-close:{generation}:{event['seq']}:{row['id']}")
        return
    if 'human' not in issue.get('labels', []):
        return
    if not (reason == 'Responded' or reason.startswith('Dismissed')):
        return
    meta = issue.get('metadata') or {}
    owner, source = meta.get('lead_session'), meta.get('source_task')
    if not owner:
        raise ValueError('決策卡缺 lead_session：' + event['issue_id'])
    if reason == 'Responded':
        responses = [c.get('text', '') for c in comments(event['issue_id']) if c.get('text', '').startswith('Response: ')]
        if not responses:
            raise ValueError('找不到決策卡回答：' + event['issue_id'])
        answer = responses[-1].removeprefix('Response: ')
    else:
        answer = reason
    text = ' '.join(f"決策卡 {event['issue_id']}｜來源 {source}｜回答 {answer}".split())
    emit(owner, text, f"human-answer:{generation}:{event['seq']}")


def bd(*args):
    remaining = DEADLINE - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('事件監看超過時間預算')
    p = subprocess.run(['bd', '--readonly', *args], cwd=REPO, capture_output=True, text=True, check=True, timeout=min(8, remaining))
    if 'events journal is disabled' in p.stderr:
        raise ValueError('Beads 事件紀錄未啟用')
    return p.stdout


def read_events(since, limit=None):
    args = ['events', 'tail', '--since', str(since), '--json']
    if limit is not None:
        args += ['--limit', str(limit)]
    lines = bd(*args).splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def initial_events():
    try:
        return read_events(0), False
    except subprocess.CalledProcessError as exc:
        try:
            error = json.loads(exc.stdout)
        except (TypeError, ValueError):
            raise exc
        head = error.get('head')
        if error.get('code') != 'events_journal_truncated' or not isinstance(head, int) or head < 1:
            raise exc
        rows = read_events(head - 1, 1)
        if len(rows) != 1 or rows[0].get('seq') != head:
            raise ValueError('無法取得事件基準')
        return rows, True


def event_hash(event):
    data = json.dumps(event, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(data.encode()).hexdigest()


def checkpoint_matches(state, events):
    return len(events) == 1 and events[0].get('seq') == state['seq'] and event_hash(events[0]) == state.get('event_hash')


def baseline(replica, events):
    last = events[-1] if events else None
    return {'replica': replica, 'generation': str(uuid.uuid4()),
            'seq': last['seq'] if last else 0, 'event_hash': event_hash(last) if last else ''}


def save(path, state):
    fd, tmp = tempfile.mkstemp(prefix='.checkpoint-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    state_dir = Path(os.environ.get('LEAD_MON_STATE_ROOT', str(REPO / '.cache/lead-monitors'))) / 'human-answers'
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / 'checkpoint.json'
    with (state_dir / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        info = json.loads(bd('info', '--json'))
        database_path = info.get('database_path')
        if not database_path:
            raise ValueError('bd info 缺 database_path')
        replica = hashlib.sha256((str(REPO) + '\0' + database_path).encode()).hexdigest()
        state = json.loads(path.read_text()) if path.exists() else None
        if not state or state['replica'] != replica:
            events, truncated = initial_events()
            changed = bool(state)
            state = baseline(replica, events)
            save(path, state)
            if changed or truncated:
                print('Beads 副本變更或舊事件已裁切，事件基準已建立，需補查未處理回答')
            return
        seq = state['seq']
        if seq and not checkpoint_matches(state, read_events(seq - 1, 1)):
            events, _ = initial_events()
            state = baseline(replica, events)
            save(path, state)
            print('事件序號倒退或內容變更，已重設基準，需補查未處理回答')
            return
        for event in read_events(seq):
            if not isinstance(event.get('seq'), int) or event['seq'] <= state['seq']:
                raise ValueError('事件序號不遞增')
            def comments(issue_id):
                rows = json.loads(bd('comments', issue_id, '--json'))
                if not isinstance(rows, list):
                    raise ValueError('留言不是清單')
                return rows
            def emit(owner, text, key):
                monitor.add_alerts('human-answers', [text], target_session=owner, event_key=key)
            def dependents(issue_id):
                rows = json.loads(bd('dep', 'list', issue_id, '--direction=up', '--type=blocks', '--json'))
                if rows is None:
                    return []
                if not isinstance(rows, list):
                    raise ValueError('被擋任務不是清單')
                return rows
            process_event(event, comments, emit, state['generation'], dependents)
            state['seq'] = event['seq']
            state['event_hash'] = event_hash(event)
            save(path, state)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print('決策卡事件監看失敗：' + type(exc).__name__ + ' ' + str(exc)[:300], file=sys.stderr)
        sys.exit(1)
