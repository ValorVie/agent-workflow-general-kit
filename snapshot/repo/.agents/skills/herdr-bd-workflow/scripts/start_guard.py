"""派工入口的開工紀錄檢查；查詢錯誤時警告並放行。"""
import json
import re
import subprocess
import sys

TASK = r'acme-arch-[a-z0-9]+(?:\.[0-9]+)*'


def task_in(text):
    path = re.search(r'docs/records/(' + TASK + r')/', text)
    match = path or re.search(r'\b(' + TASK + r')\b', text)
    return match.group(1) if match else None


def marked_tasks(prompt):
    first = prompt.splitlines()[0] if prompt else ''
    match = re.fullmatch(r'lens-run:\s*(.+?)\s*', first)
    if not match:
        return []
    parts = match.group(1).split()
    return list(dict.fromkeys(parts)) if parts and all(re.fullmatch(TASK, p) for p in parts) else []


def dispatch_tasks(prompt):
    tasks = marked_tasks(prompt)
    if tasks:
        return tasks
    path = re.search(r'docs/records/(' + TASK + r')/', prompt)
    return [path.group(1)] if path else []


def check(task, repo=None):
    cmd = ['bd'] + (['-C', str(repo)] if repo else []) + ['--readonly', 'show', task, '--include-dependents', '--json']
    result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=8)
    rows = json.loads(result.stdout)
    if not isinstance(rows, list) or not rows:
        raise ValueError('任務讀取失敗')
    issue = rows[0]
    if issue.get('status') in ('closed', 'tombstone') or (issue.get('metadata') or {}).get('start_ok_at'):
        return True
    for child in issue.get('dependents') or []:
        if child.get('dependency_type') == 'parent-child' and child.get('status') not in ('closed', 'tombstone'):
            child_cmd = ['bd'] + (['-C', str(repo)] if repo else []) + ['--readonly', 'show', child['id'], '--json']
            child_rows = json.loads(subprocess.run(child_cmd, capture_output=True, text=True, check=True, timeout=8).stdout)
            if child_rows and child_rows[0].get('status') not in ('closed', 'tombstone') and (child_rows[0].get('metadata') or {}).get('start_ok_at'):
                return True
    return False


def safe_check(task, repo=None):
    try:
        return check(task, repo)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print('⚠ 開工紀錄檢查失敗（%s），本次放行。' % type(exc).__name__, file=sys.stderr)
        return True


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get('tool_name') not in ('Agent', 'Task'):
            return
        prompt = payload.get('tool_input', {}).get('prompt', '')
        marked = marked_tasks(prompt)
        for task in marked:
            if not safe_check(task, payload.get('cwd')):
                print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                      'permissionDecisionReason': task + ' 沒有開工紀錄，請先執行 task-order.py start'}}, ensure_ascii=False))
                return
        if not marked:
            tasks = dict.fromkeys(re.findall(r'docs/records/(' + TASK + r')/', prompt))
            missing = [task for task in tasks if not safe_check(task, payload.get('cwd'))]
            if missing:
                message = '\n'.join(
                    f'這則派工提到 {task} 的紀錄，那件任務還沒有開工紀錄。'
                    f'要開始做它，先執行 task-order.py start {task} 並在第一行寫 lens-run: {task}；'
                    '只是開工前的唯讀準備就不用。' for task in missing)
                print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                      'additionalContext': message}}, ensure_ascii=False))
    except Exception as exc:
        print('⚠ 開工守門失敗（%s），本次放行。' % type(exc).__name__, file=sys.stderr)


if __name__ == '__main__':
    main()
