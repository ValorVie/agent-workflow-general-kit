#!/usr/bin/env python3
"""建立 Beads 決策卡；預設預覽，--apply --reviewed 才寫入。"""
import argparse
import fcntl
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
from datetime import datetime, timezone
from types import SimpleNamespace
import beads_waiting
import inbox


def fingerprint_label(value):
    return 'fp:' + hashlib.sha256(value.encode('utf-8')).hexdigest()


def ask_metadata(meta):
    value = meta.get('ask') or {}
    return json.loads(value) if isinstance(value, str) else value


class BD:
    def __init__(self, repo):
        self.repo = str(repo)

    def run(self, *args):
        result = subprocess.run(['bd', '-C', self.repo, *args], capture_output=True, text=True, check=True)
        return result.stdout

    def list_cards(self, label):
        rows = json.loads(self.run('--readonly', 'list', '--all', '--include-infra', '--include-gates',
                                   '--include-ephemeral', '--limit', '0', '--flat',
                                   '--label', label, '--json'))
        if not isinstance(rows, list):
            raise ValueError('bd list 沒有回傳清單')
        return [row for row in rows if row.get('status') not in ('closed', 'tombstone')
                and any(x in row.get('labels', []) for x in ('human', 'done-first-pending'))]

    def create(self, title, description, metadata, label, pending=False):
        result = self.run('create', title, '--description', description, '--type', 'task',
                          '--labels', ('done-first-pending,' if pending else 'human,') + label,
                          '--metadata', json.dumps(metadata, ensure_ascii=False), '--silent').strip()
        if not result or '\n' in result:
            raise ValueError('bd create 沒有回傳單一任務編號')
        return result

    def create_gate(self, title, description, metadata, label, due):
        result = json.loads(self.run('gate', 'create', '--type=human', '--blocks',
                                     metadata['source_task'], '--title', title, '--json'))
        issue_id = result.get('id')
        if not issue_id:
            raise ValueError('gate create 沒有回傳任務編號，請查明是否已建立閘門')
        try:
            args = ['update', issue_id, '--description', description, '--add-label', 'human',
                    '--add-label', label, '--metadata', json.dumps(metadata, ensure_ascii=False)]
            if due is not None:
                args += ['--due', due]
            self.run(*args)
        except subprocess.CalledProcessError as exc:
            raise ValueError(f'閘門 {issue_id} 已建立但設定失敗，請先修復或解除後再重試') from exc
        return issue_id

    def show(self, issue_id):
        return json.loads(self.run('--readonly', 'show', issue_id, '--include-dependents', '--json'))[0]

    def add_dep(self, issue_id, gate):
        self.run('dep', 'add', issue_id, gate)

    def comment(self, issue_id, text):
        self.run('comments', 'add', issue_id, text)

    def list_comments(self, issue_id):
        return json.loads(self.run('--readonly', 'comments', issue_id, '--json'))


def submit(bd, data, apply):
    sources = data['source'] if isinstance(data['source'], list) else ([data['source']] if data['source'] else [])
    sources = list(dict.fromkeys(x for x in sources if x))
    for source in sources:
        issue = bd.show(source)
        if issue.get('status') in ('closed', 'tombstone') or 'waiting-lead' not in issue.get('labels', []):
            continue
        issues = [issue] + [bd.show(iid) for iid in beads_waiting.blockers(issue)]
        by_id = {item['id']: item for item in issues}
        pane_status = beads_waiting.read_pane_status() if any(
            (item.get('metadata') or {}).get('wait_pane') or 'pane:' in str((item.get('metadata') or {}).get('gate_when') or '')
            for item in issues) else None
        ctx = SimpleNamespace(now=datetime.now(timezone.utc), by_id=by_id,
                              status_of={iid: item.get('status') for iid, item in by_id.items()},
                              conds={}, pane_status=pane_status, repo=getattr(bd, 'repo', '.'), git={})
        flag, reason = beads_waiting.classify(dict(issue, due_at=None), ctx)
        if flag == '⚠ 等Lead 已觸發':
            override = str(data.get('ask_first') or '').strip()
            if not override:
                raise ValueError(source + ' 等 Lead 已觸發：' + reason + '；先處理交件，或用 --ask-first 說明')
            if apply:
                directory = pathlib.Path(bd.repo) / '.background-task'
                directory.mkdir(exist_ok=True)
                with (directory / 'ask-card-blocks.jsonl').open('a', encoding='utf-8') as log:
                    log.write(json.dumps({'at': datetime.now(timezone.utc).isoformat(), 'source': source,
                                          'reason': override}, ensure_ascii=False) + '\n')
    label = fingerprint_label(data['fingerprint'])
    rows = bd.list_cards(label)
    if len(rows) > 1:
        raise ValueError('同指紋有多張未結卡，請先處理重複卡')
    if rows:
        if data.get('done_first'):
            raise ValueError('同指紋已有開著的卡，不能先做再回報')
        issue_id = rows[0]['id']
        card = bd.show(issue_id)
        blocked = {x['id'] for x in card.get('dependents', []) if x.get('dependency_type') == 'blocks'}
        missing = [source for source in sources if source not in blocked]
        if missing:
            raise ValueError('既有卡 ' + issue_id + ' 未擋住來源：' + ', '.join(missing) + '；請先補相依再重試')
        if apply:
            bd.comment(issue_id, '再次提出：' + data['background'])
        return issue_id
    metadata = {'lead_session': data['lead_session'], 'source_task': sources[0] if sources else '', 'fingerprint': label,
                'ask': {'question': data['title'], 'kind': data['action'],
                        'options': data['options'], 'recommended': data['recommended']}}
    if data.get('user_step'):
        metadata['ask']['user_step'] = data['user_step']
    if data.get('minutes') is not None:
        metadata['ask']['minutes'] = data['minutes']
    description = '背景：' + data['background'] + '\n選項：\n' + '\n'.join(data['options']) + '\n建議：' + data['recommended']
    if data.get('done_first'):
        metadata['ask'].update(done_first=data['done_first'], revert=data['revert'])
        metadata['source_tasks'] = sources
        description += '\n改回：' + data['revert']
    if not apply:
        return '預覽：將建立 ' + label + '；阻擋：' + (', '.join(sources) if sources and not data.get('done_first') else '無')
    if data.get('done_first'):
        issue_id = bd.create(data['title'], description, metadata, label, pending=True)
        try:
            bd.run('update', issue_id, '--add-label', 'done-first')
            for source in sources:
                bd.comment(source, f'主控決定（照建議先做）：{issue_id}；類別 {data["done_first"]}；建議：{data["recommended"]}；改回：{data["revert"]}')
            bd.run('close', issue_id, '--reason', f'主控決定：照建議先做；類別 {data["done_first"]}；依據：{data["background"]}')
            bd.run('update', issue_id, '--add-label', 'human', '--remove-label', 'done-first-pending')
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError(f'卡 {issue_id} 未完成，請修復：讀回卡與來源留言，補齊缺漏後關卡並加 human、移除 done-first-pending，勿直接重跑') from exc
        return issue_id
    if sources:
        issue_id = bd.create_gate(data['title'], description, metadata, label, data.get('due', '+1d'))
        for source in sources[1:]:
            try:
                bd.add_dep(source, issue_id)
            except subprocess.CalledProcessError as exc:
                raise ValueError(f'閘門 {issue_id} 已建立，新增來源 {source} 失敗；請修復後再處理') from exc
        return issue_id
    return bd.create(data['title'], description, metadata, label)


def finish_followup(bd, card_id, value):
    bd.run('update', card_id, '--metadata', json.dumps({'followup': value}, ensure_ascii=False))
    bd.run('update', card_id, '--unset-metadata', 'followup_pending')


def send_followup(bd, card_id, targets, answer):
    message = '決策卡 ' + card_id + ' 已回：' + answer
    for target in targets:
        if not any(c.get('text') == message for c in bd.list_comments(target)):
            bd.comment(target, message)
    finish_followup(bd, card_id, targets)


def notify_owner(card, card_id, answer):
    owner = (card.get('metadata') or {}).get('lead_session')
    try:
        current = inbox.runs.session()
    except ValueError:
        current = ''
    if owner and owner != current:
        try:
            inbox.write(owner, 'card', f'卡號：{card_id}；標題：{card.get("title", "")}；使用者原話：{answer}；記錄 session：{current or "未設定"}；時間：{datetime.now(timezone.utc).isoformat()}', card_id=card_id)
        except (OSError, ValueError) as exc:
            print(f'收件匣通知沒寫成：{card_id} {exc}', file=sys.stderr)


def reply(bd, command, card_id, answer, then, none, later, apply):
    card = bd.show(card_id)
    metadata = dict(card.get('metadata') or {})
    if 'human' not in card.get('labels', []) or ask_metadata(metadata).get('kind') != 'decision':
        raise ValueError('這不是決定卡')
    if command == 'respond' and card.get('status') == 'closed':
        raise ValueError('卡已結案；請用 followup 補填')
    if command == 'followup' and card.get('status') != 'closed':
        raise ValueError('卡還沒結案')
    pending = metadata.get('followup_pending')
    if pending and command == 'followup':
        if card.get('close_reason') != 'Responded':
            if then or none is None or not none.strip():
                raise ValueError('卡並非回覆結案；請以 --none 填入略過理由')
            print('將清除未採用的待補回覆：' + card_id)
            if apply:
                finish_followup(bd, card_id, 'none: ' + none.strip())
            return
        if then or none is not None or later:
            raise ValueError('有待補留言；請不帶後續選項重跑 followup')
        targets, answer = pending['targets'], pending['answer']
        if not any(c.get('text') == 'Response: ' + answer for c in bd.list_comments(card_id)):
            raise ValueError('卡上沒有對應的正式回覆，請先查明')
        print('將補送留言：' + card_id + '；後續：' + str(targets))
        if apply:
            send_followup(bd, card_id, targets, answer)
        return
    if pending and command == 'respond':
        if answer != pending['answer'] or none is not None or later or (then and list(dict.fromkeys(then)) != pending['targets']):
            raise ValueError('待處理的答案或後續與輸入不同；請先查明')
        responses = [c.get('text') for c in bd.list_comments(card_id) if (c.get('text') or '').startswith('Response: ')]
        if any(text != 'Response: ' + answer for text in responses) or len(responses) > 1:
            raise ValueError('卡上已有不同或重複回覆，請先查明')
        print('將續回卡：' + card_id + '；後續：' + str(pending['targets']))
        if apply:
            if responses:
                bd.run('close', card_id, '--reason', 'Responded')
            else:
                bd.run('human', 'respond', card_id, answer)
            notify_owner(card, card_id, answer)
            send_followup(bd, card_id, pending['targets'], answer)
        return
    if sum((bool(then), none is not None, later)) > 1:
        raise ValueError('--then、--none、--later 不能混用')
    if none is not None and not none.strip():
        raise ValueError('理由不可空白')
    if command == 'respond' and not answer.strip():
        raise ValueError('答案不可空白')
    targets = list(dict.fromkeys(then or ([x['id'] for x in card.get('dependents', []) if x.get('dependency_type') == 'blocks'] if none is None and not later else [])))
    if not targets and none is None and not later:
        raise ValueError('沒有後續任務；請用 --then、--none 或 --later')
    for target in targets:
        if target == card_id or bd.show(target).get('status') in ('closed', 'tombstone'):
            raise ValueError('後續任務不存在或已結案：' + target)
    value = targets if targets else ('none: ' + none.strip() if none is not None else None)
    print(('將回卡' if command == 'respond' else '將補填') + '：' + card_id + '；後續：' + str(value or '稍後補填'))
    if not apply:
        return
    if command == 'respond':
        if targets:
            metadata['followup_pending'] = {'targets': targets, 'answer': answer}
            bd.run('update', card_id, '--metadata', json.dumps(metadata, ensure_ascii=False))
        bd.run('human', 'respond', card_id, answer)
        notify_owner(card, card_id, answer)
    if value is not None:
        if command == 'respond' and targets:
            send_followup(bd, card_id, targets, answer)
        else:
            finish_followup(bd, card_id, value)
    print('後續掛在：' + str(value or '稍後補填') + '。這個答案還改到別的任務線或別的主控嗎？有就加 --then。')


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('respond', 'followup'):
        parser = argparse.ArgumentParser(description='回覆決策卡或補填後續')
        parser.add_argument('command', choices=('respond', 'followup'))
        parser.add_argument('card')
        parser.add_argument('--repo', default='.')
        parser.add_argument('--answer', default='')
        parser.add_argument('--then', action='append', default=[])
        parser.add_argument('--none')
        parser.add_argument('--later', action='store_true')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--reviewed', action='store_true')
        args = parser.parse_args()
        if args.apply != args.reviewed or (args.command == 'followup' and (args.later or args.answer)):
            parser.error('寫入需 --apply --reviewed；followup 不接受 --later 或 --answer')
        reply(BD(pathlib.Path(args.repo).resolve()), args.command, args.card, args.answer, args.then, args.none, args.later, args.apply)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='.', help='Beads 專案目錄')
    for name in ('title', 'background', 'recommended', 'lead-session', 'fingerprint'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--source', action='append', default=[])
    parser.add_argument('--ask-first', help='先問使用者的理由')
    parser.add_argument('--due', default=None, help='閘門預計時間，預設 +1d；onsite 預設不設')
    parser.add_argument('--user-step', choices=('onsite', 'nod'))
    parser.add_argument('--minutes', type=int)
    parser.add_argument('--done-first', choices=('A', 'B'))
    parser.add_argument('--revert')
    parser.add_argument('--option', action='append', required=True)
    parser.add_argument('--action', choices=('decision', 'execution'), required=True)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--reviewed', action='store_true')
    args = parser.parse_args()
    if args.user_step and args.action != 'execution':
        parser.error('--user-step 只能配 execution')
    if args.minutes is not None and args.minutes <= 0:
        parser.error('--minutes 必須大於零')
    if args.user_step == 'onsite' and args.minutes is None:
        parser.error('onsite 必須指定 --minutes')
    if args.done_first and (args.action != 'decision' or not args.revert or not args.revert.strip()):
        parser.error('--done-first 只能配 decision 且必須指定 --revert')
    if args.revert is not None and not args.done_first:
        parser.error('--revert 只能配 --done-first')
    if args.dry_run and (args.apply or args.reviewed) or args.apply != args.reviewed:
        parser.error('實際寫入需同時指定 --apply --reviewed；預覽不可混用')
    data = vars(args).copy()
    if data['due'] is None and args.user_step != 'onsite':
        data['due'] = '+1d'
    data['options'] = data.pop('option')
    if any(not str(data[k] or '').strip() for k in ('title', 'background', 'recommended', 'lead_session', 'fingerprint')) or (data['due'] is not None and not data['due'].strip()):
        parser.error('欄位不可空白')
    if not re.fullmatch(r'[A-Za-z0-9-]{8,64}', data['lead_session']):
        parser.error('lead-session 格式不合法')
    if any(not value.strip() for value in data['options']):
        parser.error('選項不可空白')
    if args.ask_first is not None and not args.ask_first.strip():
        parser.error('--ask-first 理由不可空白')
    repo = pathlib.Path(args.repo).resolve()
    if args.action == 'execution':
        try:
            check = subprocess.run(['timeout', '-k', '1s', '10s', 'uv', 'run', '--python', '3.14', '--no-project', 'python', str(repo / 'tools/git-hooks/operator-login-check.py'), '--card', str(repo)], input='\n'.join([args.title, args.background, args.recommended, *args.option]), text=True, capture_output=True, timeout=12)
            if check.returncode == 42:
                print(check.stderr, file=sys.stderr, end='')
                sys.exit(1)
            if check.returncode:
                print('警告：operator-login-check 無法執行，放行', file=sys.stderr)
            elif check.stderr:
                print(check.stderr, file=sys.stderr, end='')
        except (OSError, subprocess.TimeoutExpired):
            print('警告：operator-login-check 無法執行或逾時，放行', file=sys.stderr)
    if not args.apply:
        print(submit(BD(repo), data, False))
        return
    # 共用 Git 目錄讓同一工作區的各 worktree 共用鎖；不同 clone 不受此鎖保護。
    common = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                            capture_output=True, text=True, check=True).stdout.strip()
    lock_dir = pathlib.Path(common) / 'decision-card-locks'
    lock_dir.mkdir(exist_ok=True)
    with (lock_dir / fingerprint_label(data['fingerprint']).replace(':', '-')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(submit(BD(repo), data, args.apply))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        print('停止：命令執行失敗' if isinstance(exc, subprocess.CalledProcessError) else f'停止：{exc}', file=sys.stderr)
        sys.exit(1)
