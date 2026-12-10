"""Claude 主控 Stop 回覆檢查與合併監看程式提醒；個別檢查失敗時放行。"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from dnd import invalid_event_times, report_body

CARD = re.compile(r'(?<![\w-])acme-arch-[a-z0-9]{4,}(?![\w.-])')
LIGHTS = ('🟡', '🔴')  # 要使用者決定、執行或緊急處理
MONITOR = '.agents/skills/herdr-bd-workflow/scripts/monitor.py'
STOP_TIMEOUT_SECONDS = 2.5
OPERATOR_CLEANUP_SECONDS = 0.1


def stop(payload):
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    if payload.get('agent_id') or payload.get('stop_hook_active'):
        return
    # ponytail: transcript 可能尚未寫入本輪；缺官方本輪文字就放行，不猜舊資料。
    text = payload.get('last_assistant_message')
    if not isinstance(text, str):
        return
    reasons = []
    try:
        now = dt.datetime.now()
        wrong_times = invalid_event_times(text, now)
        if wrong_times:
            current = now.strftime('%H:%M')
            record_block(payload, 'event-time', now=current, lines=wrong_times)
            reasons.extend(
                f"第 {hit['line_number']} 行的事件時間 [{hit['time']}] 和現在 {current} 差 {hit['difference']} 分鐘。"
                for hit in wrong_times
            )
            reasons.append("先跑 `date '+%H:%M'`，把事件行改成印出來的時間再回一次。")
    except Exception as error:
        warn('事件行時間', type(error).__name__)

    remaining = deadline - time.monotonic()
    if remaining > OPERATOR_CLEANUP_SECONDS:
        try:
            root = Path(os.environ['CLAUDE_PROJECT_DIR'])
            # 讓 timeout 先結束整組子程序，外層的 Python 逾時留作兜底。
            duration = f'{remaining - OPERATOR_CLEANUP_SECONDS:.6f}s'
            checked = subprocess.run(
                ['timeout', '-k', '0.05s', duration, 'uv', 'run', '--python', '3.14',
                 '--no-project', 'python', str(root / 'tools/git-hooks/operator-login-check.py'),
                 '--response', str(root)],
                input=text, text=True, capture_output=True, timeout=remaining,
            )
            if checked.returncode == 42:
                reasons.append(checked.stderr.strip())
            elif checked.returncode:
                warn('operator-login-check', f'結束碼 {checked.returncode}')
        except Exception as error:
            warn('operator-login-check', type(error).__name__)

    if time.monotonic() < deadline:
        try:
            if missing_card(text, deadline):
                record_block(payload, 'ask-card', reason='漏附開著的決策卡')
                reasons.append('先用 ask.py 開卡，回覆附卡號。')
        except Exception as error:
            warn('決策卡', type(error).__name__)

    if reasons:
        print(json.dumps(dict(decision='block', reason='\n\n'.join(reasons)), ensure_ascii=False))


def missing_card(text, deadline):
    # ponytail: 去掉行首空白、清單、標題與粗體記號再看燈號；不解析句意。
    if not any(line.lstrip(' \t-*+_#.)0123456789').startswith(LIGHTS)
               for _, line in report_body(text)):
        return False
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return False
    result = subprocess.run(['bd', '--readonly', 'human', 'list', '--json'],
                            cwd=os.environ['CLAUDE_PROJECT_DIR'], capture_output=True,
                            text=True, check=True, timeout=remaining)
    cards = json.loads(result.stdout)
    if not isinstance(cards, list):
        raise ValueError('invalid card list')
    open_cards = {card['id'] for card in cards if card['status'] == 'open'}
    return not (set(CARD.findall(text)) & open_cards)


def record_block(payload, name, **fields):
    directory = Path(os.environ['CLAUDE_PROJECT_DIR']) / '.background-task'
    directory.mkdir(exist_ok=True)
    record = dict(at=dt.datetime.now(dt.timezone.utc).isoformat(),
                  session=str(payload.get('session_id', ''))[:128], **fields)
    with (directory / f'{name}-blocks.jsonl').open('a', encoding='utf-8') as log:
        log.write(json.dumps(record, ensure_ascii=False) + '\n')


def warn(check, detail):
    print(f'警告：{check}檢查失敗，放行（{detail}）', file=sys.stderr)


def merge_notice(payload):
    if payload.get('agent_id') or payload.get('tool_name') != 'Bash':
        return
    command = payload.get('tool_input', {}).get('command', '')
    args = shlex.split(command)
    # ponytail: 只辨識直接執行的 git [-C repo] merge；複合 shell 命令無法證實結果。
    if not args or args[0] != 'git' or any(x in command for x in ';|&\n`$'):
        return
    index = 1
    while index + 1 < len(args) and args[index] == '-C':
        index += 2
    if len(args) <= index + 1 or args[index] != 'merge':
        return
    response = payload.get('tool_response', {})
    stdout = response.get('stdout', '')
    if response.get('interrupted') or response.get('is_error') or response.get('exitCode', 0) != 0:
        return
    if not re.search(r'(?m)^(?:Fast-forward|Merge made by .+)', stdout):
        return
    result = subprocess.run(args[:index] + ['diff', '--quiet', 'ORIG_HEAD', 'HEAD', '--', MONITOR],
                            cwd=payload['cwd'], timeout=2, capture_output=True)
    if result.returncode == 1:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse',
              'additionalContext': '重掛 alert.sh，並 SendMessage 通知其他主控重掛。'}}, ensure_ascii=False))


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get('hook_event_name') == 'Stop':
            stop(payload)
        elif payload.get('hook_event_name') == 'PostToolUse':
            merge_notice(payload)
    except Exception:
        pass  # 錯誤一律放行，不輸出回覆或憑證。


if __name__ == '__main__':
    main()
