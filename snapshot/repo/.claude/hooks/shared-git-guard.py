"""Claude Bash guard for destructive Git operations in the shared worktree."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '.agents/skills/herdr-bd-workflow/scripts'))
from shell_segments import segments


def is_shared(target, hook_dir=Path(__file__).resolve().parent):
    try:
        common = subprocess.run(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], cwd=hook_dir, capture_output=True, text=True, check=True, timeout=1).stdout.strip()
        top = subprocess.run(['git', 'rev-parse', '--show-toplevel'], cwd=target, capture_output=True, text=True, check=True, timeout=1).stdout.strip()
        return Path(top).resolve() == Path(common).resolve().parent
    except (OSError, subprocess.SubprocessError) as error:
        print(f"git 探測失敗（{type(error).__name__}），本次放行。", file=sys.stderr)
        return False


def decide(command, cwd, shared):
    current = cwd
    for segment in segments(command):
        if not segment.certain:
            if not segment.words or segment.words[0] in ("git", "cd", "pushd"):
                print("git 命令拆解不確定，本段放行。", file=sys.stderr)
            current = None
            continue
        words = segment.words
        if words[0] == 'pushd':
            current = None
        if words[0] == 'cd':
            path = words[1] if len(words) == 2 else '-'
            current = os.path.normpath(os.path.join(current, path)) if current and path != '-' and '$' not in path and '`' not in path else None
        if words[0] != 'git' or not current:
            continue
        args, target = words[1:], current
        while args and args[0] == '-C' and len(args) > 1:
            path = args[1]
            if '$' in path or '`' in path:
                target = None
                break
            target = os.path.normpath(os.path.join(target, path))
            args = args[2:]
        if not target or not args or any(x.startswith(('--git-dir', '--work-tree')) for x in args):
            continue
        sub, rest = args[0], args[1:]
        blocked = (sub in ('pull', 'switch') or
                   sub in ('merge', 'rebase') and not any(x in rest for x in ('--abort', '--quit')) or
                   sub == 'stash' and (not rest or rest[0] not in ('list', 'show')) or
                   sub == 'checkout' and '--' not in rest)
        if blocked and shared(target):
            return sub, target
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get('tool_name') != 'Bash':
            return
        hit = decide(payload.get('tool_input', {}).get('command', ''), payload.get('cwd', ''), is_shared)
        if not hit:
            return
        sub, target = hit
        try:
            path = ROOT / '.background-task/shared-git-blocks.jsonl'
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as out:
                out.write(json.dumps(dict(at=datetime.datetime.now().astimezone().isoformat(), session=payload.get('session_id'), subcommand=sub, target=target), ensure_ascii=False) + '\n')
        except OSError as error:
            print(f'git 守門記錄失敗：{type(error).__name__}', file=sys.stderr)
        reason = (f'共用工作目錄不跑 git {sub}：可能動到其他 session 的修改。'
                  '合併請參考 docs/records/acme-arch-h0tq4/merge.sh；'
                  '換分支、rebase 或暫存請使用 worktree-create.py 開另一個工作樹。')
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': reason}}, ensure_ascii=False))
    except Exception as error:
        print(f'git 守門失敗（{type(error).__name__}），本次放行。', file=sys.stderr)

if __name__ == '__main__': main()
