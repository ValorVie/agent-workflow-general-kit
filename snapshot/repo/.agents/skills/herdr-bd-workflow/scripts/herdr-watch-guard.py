"""Claude PreToolUse：送 Herdr prompt 前確認背景監看；Herdr 開 Claude 代理只准 SENSITIVE_REPORT。

uv run --python 3.14 --no-project python <本檔>，stdin 為 hook JSON。
以 Claude 呼叫者身分查 herdr agent get／ps 與專案 docs/agents/models.conf；擋下時記錄類別與目標，不記命令或提示詞。
缺監看或粗檢查命中 Claude start 且沒有允許模型時輸出 deny JSON。
INVESTIGATE 與 FALLBACK 用 Agent 工具子代理；`# herdr-claude: lead` 只豁免模型檢查。
專案沒有 models.conf 時不檢查 Claude；讀取失敗時 Claude start 會被擋，其他命令仍檢查監看。
非目標命令無輸出；其他內部錯誤 stderr 警告並放行。皆 exit 0。
"""
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
import start_guard
from shell_segments import segments as split_segments
import datetime

ROLE_CONFIG = "docs/agents/models.conf"
LEAD_MARK = "# herdr-claude: lead"


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                     "permissionDecision": "deny", "permissionDecisionReason": reason}}, ensure_ascii=False))


def watch_block_log(payload, check, target):
    try:
        root = Path(os.environ.get('CLAUDE_PROJECT_DIR') or payload.get('cwd') or os.getcwd())
        path = root / '.background-task/watch-guard-blocks.jsonl'
        path.parent.mkdir(parents=True, exist_ok=True)
        target = target if isinstance(target, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', target) else None
        session = payload.get('session_id', '')
        session = session if isinstance(session, str) and re.fullmatch(r'[A-Za-z0-9-]{1,64}', session) else None
        row = dict(at=datetime.datetime.now().astimezone().isoformat(), session=session, check=check, target=target)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    except Exception as error:
        print(f'⚠ 監看守門紀錄失敗（{type(error).__name__}）', file=sys.stderr)


def dispatch_pane(segment):
    """只使用命令中現成的 pane，不為紀錄發出查詢。"""
    if len(segment) < 4:
        return None
    value = segment[3] if segment[2] == 'prompt' else None
    if segment[2] == 'start':
        for index, word in enumerate(segment[3:], 3):
            if word == '--pane' and index + 1 < len(segment):
                value = segment[index + 1]; break
            if word.startswith('--pane='):
                value = word.partition('=')[2]; break
    return value if value and re.fullmatch(r'w[A-Za-z0-9]+:p[A-Za-z0-9]+', value) else None


def claude_start_reason(starts, command, project):
    """檢查拆出來的 Claude 啟動段；保留主控註解例外。"""
    if LEAD_MARK in command:
        return None
    # ponytail: 變數不展開；要判斷動態值須在實際啟動入口檢查。
    claude = [s for s in starts if s[2] == 'start' and
              ('--kind=claude' in s or any(s[i:i+2] == ['--kind', 'claude'] for i in range(len(s)-1)))]
    if not claude:
        return None
    config = Path(project) / ROLE_CONFIG
    try:
        if not config.is_file():
            return None
        config_text = config.read_text(encoding="utf-8")
    except Exception as error:
        return f"讀不到 models.conf（{type(error).__name__}），無法確認 Claude 啟動模型；請檢查設定檔。"
    match = re.search(r'^\s*MODEL_SENSITIVE_REPORT="([^"]+)"', config_text, re.M)
    allowed = match.group(1) if match else None
    if all((allowed and any(allowed in word for word in segment)) or
           any('MODEL_SENSITIVE_REPORT' in word for word in segment) for segment in claude):
        return None
    return (f"Herdr 只開 Codex 與 SENSITIVE_REPORT（--model {allowed or '設定未找到'}）。"
            "INVESTIGATE 與 EXEC／REVIEW／REVIEW_HIGH 的 FALLBACK 一律用 Agent 工具子代理"
            "（model 取 opus／sonnet、effort 照 models.conf；使用者 2026-10-30、10-31）。"
            f"要另開獨立主控 session，在命令尾加註解 `{LEAD_MARK}`。")


def output(command, timeout=2):
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=timeout).stdout


def watched_targets(timeout=2, table=None):
    targets = set()
    for line in (output(["ps", "-A", "-ww", "-o", "args="], timeout=timeout) if table is None else table).splitlines():
        try:
            args = shlex.split(line)
        except ValueError:  # 無關程序的命令列未必是合法 shell 文字。
            continue
        if args and Path(args[0]).name in ("bash", "sh"):
            args = args[1:]
        if len(args) >= 2 and Path(args[0]).name == "herdr-watch-agent.sh":
            targets.add(args[1])
    return targets


def split_target(command, own_pane, fallback_tab, get_tab):
    if not own_pane:
        return None
    for segment in split_segments(command):
        if not segment.certain:
            if not segment.words or segment.words[:3] == ["herdr", "pane", "split"]:
                print("開窗命令拆解不確定，本段放行。", file=sys.stderr)
            continue
        words = segment.words
        if words[:3] != ["herdr", "pane", "split"]:
            continue
        args = words[3:]
        target = None
        current = False
        i = 0
        while i < len(args):
            arg = args[i]
            flag, equals, value = arg.partition("=")
            if flag in ("--pane", "--direction", "--ratio", "--cwd", "--env", "--right-click"):
                if not equals:
                    i += 1
                    if i >= len(args): break
                    value = args[i]
                if flag == "--pane": target = value
            elif arg in ("--current", "--focus", "--no-focus"):
                current |= arg == "--current"
            elif arg.startswith("-"):
                break
            elif target is None:
                target = arg
            else:
                break
            i += 1
        if i < len(args):
            continue
        target = own_pane if current or not target else target
        if target == own_pane:
            return target
        own_tab = get_tab(own_pane) or fallback_tab
        if own_tab and get_tab(target) == own_tab:
            return target
    return None


def pane_tab(pane):
    try:
        return json.loads(output(["herdr", "pane", "get", pane]))["result"]["pane"]["tab_id"]
    except Exception as error:
        print(f"開窗探測失敗（{type(error).__name__}），本次放行。", file=sys.stderr)
        return None


def split_block_log(payload, target):
    try:
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
        path = root / ".background-task/pane-split-blocks.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(at=datetime.datetime.now().astimezone().isoformat(), session=payload.get("session_id"), target=target), ensure_ascii=False) + "\n")
    except OSError as error:
        print(f"⚠ 開窗紀錄失敗（{type(error).__name__}）", file=sys.stderr)


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") != "Bash":
            return
        command = payload.get("tool_input", {}).get("command", "")
        if "herdr" not in command:
            return
        target = split_target(command, os.environ.get("HERDR_PANE_ID"), os.environ.get("HERDR_TAB_ID"), pane_tab)
        if target:
            split_block_log(payload, target)
            deny("不要分割主控自己的分頁。代理窗開在新的分頁：herdr tab create --no-focus --label <任務>-<角色> --cwd <工作樹>；讀回新 pane 後再 herdr agent start。")
            return
        # ponytail: 只拆 shell 字詞與分隔符，不展開變數或巢狀 shell；需要時再用 shell parser。
        segments = [segment.words for segment in split_segments(command)]
        starts = [s for s in segments if len(s) >= 3 and Path(s[0]).name == "herdr" and s[1:3] in (["agent", "start"], ["agent", "prompt"])]
        for segment in starts:
            if segment[2] == 'prompt':
                for task in start_guard.dispatch_tasks(' '.join(segment[4:])):
                    if not start_guard.safe_check(task, payload.get('cwd')):
                        watch_block_log(payload, 'start-record', dispatch_pane(segment))
                        deny(task + ' 沒有開工紀錄，請先執行 task-order.py start')
                        return
        try:
            reason = claude_start_reason(starts, command, os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
        except Exception as error:
            # 新檢查出錯不能讓原本的監看檢查跟著跳過。
            print(f"⚠ Claude 模型檢查失敗（{type(error).__name__}），繼續檢查監看。", file=sys.stderr)
            reason = None
        if reason:
            watch_block_log(payload, 'model', next((dispatch_pane(s) for s in starts if s[2] == 'start'), None))
            deny(reason)
            return
        dispatch = bool(starts)
        sid = payload.get("session_id", "")
        if dispatch and re.fullmatch(r"[0-9A-Za-z-]{8,64}", sid):
            try:
                tool = Path(__file__).with_name("background-task.py")
                result = subprocess.run([sys.executable, str(tool), "pane-close-delivered", "--session", sid], cwd=payload.get("cwd") or None, capture_output=True, text=True, timeout=8, check=True)
                ready = [line for line in result.stdout.splitlines() if line.startswith("PANE_READY ")]
                if ready:
                    instructions = []
                    for line in ready:
                        parts = dict(part.split("=", 1) for part in shlex.split(line)[1:] if "=" in part)
                        instructions.append(f"pane {parts['pane']} 任務 {parts['bead']} 已交件：uv run --python 3.14 --no-project python {shlex.quote(str(tool))} pane-close-delivered {shlex.quote(parts['pane'])} --session {shlex.quote(sid)} --apply")
                    watch_block_log(payload, 'delivered', parts.get('pane'))
                    deny("；".join(instructions)); return
            except Exception as error:
                print(f"⚠ 已交件 pane 檢查失敗（{type(error).__name__}），繼續檢查。", file=sys.stderr)
        targets = list(dict.fromkeys(s[3] for s in starts if len(s) >= 4 and s[2] == "prompt"))
        if not targets:
            return
        watchers, missing = watched_targets(), []
        for target in targets:
            pane = json.loads(output(["herdr", "agent", "get", target]))["result"]["agent"]["pane_id"]
            if not isinstance(pane, str) or not pane:
                raise ValueError("pane_id")
            if pane not in watchers and target not in watchers:
                missing.append(pane)
        if missing:
            for pane in missing:
                watch_block_log(payload, 'watch', pane)
            reason = "；".join(
                f"先用背景執行掛 herdr-watch-agent.sh {shlex.quote(pane)} --stall-min 15 "
                "--max-min <分鐘> --save .cache/watch-screens/<名稱>.txt，再送 prompt"
                for pane in missing)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                             "permissionDecision": "deny", "permissionDecisionReason": reason}}, ensure_ascii=False))
    except Exception as error:
        # 不印原始 JSON、命令或子程序輸出，避免 prompt／程序參數進入診斷紀錄。
        print(f"⚠ Herdr 監看檢查失敗（{type(error).__name__}），本次放行。", file=sys.stderr)


if __name__ == "__main__":
    main()
