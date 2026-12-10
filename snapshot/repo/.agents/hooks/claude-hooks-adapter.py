#!/usr/bin/env python3
"""讓 agy（Antigravity CLI）執行這個專案替 Claude Code 設定的 hook。

由 .agents/hooks.json 呼叫。agy 從 stdin 送事件 JSON；這支把它轉成 Claude Code
的事件格式，執行 .claude/settings.json（與 settings.local.json）裡對得上的命令型
hook，再把結果轉回 agy 的格式印到 stdout。Claude Code 之後在同樣這幾種事件新增的
命令型 hook 會自動套用，不用在 agy 這邊另外登記。

事件對照（2026-12-04 在 agy 1.5.23 用探測 hook 實測）：
  SessionStart              → SessionStart（source=startup）
  PreInvocation（每回合第一次呼叫模型）→ UserPromptSubmit；agy 接續舊對話不會發
                              SessionStart，所以 session 登記簿裡還沒有這個 agy
                              程序時，補跑一次 SessionStart（source=resume）
  PreToolUse / PostToolUse  → 同名；工具名稱照 TOOLS 對照
  Stop                      → Stop；最後一則回覆從對話紀錄檔讀，只看這一輪
  PostInvocation            → 沒有對應事件，用來送出 PostToolUse 留下的訊息
agy 沒有 SessionEnd、子代理與壓縮事件，那幾種 Claude Code hook 在 agy 不會跑。

和 Claude Code 不一樣的三處：
  - PreToolUse 沒有意見時什麼都不印。印 {} 會被 agy 當成拒絕；回 allow 會跳過
    使用者自己的權限詢問，所以 Claude hook 回 allow 也當成沒有意見。
  - agy 的 PostToolUse 不能帶訊息給模型，先存起來，下一個 PostInvocation 送出。
  - `bd prime --hook-json` 不在這裡跑，由 beads-context.sh 處理接續對話與定時重帶。

執行身分是開 agy 的使用者。這支自己只寫 STATE_DIR；被呼叫的 hook 做什麼照它們
原本的行為。每支 hook 各自出錯只當成那一支沒有意見，其他 hook 的拒絕照樣生效；
轉接層自己出錯就放行，錯誤記在 STATE_DIR/errors.log，不擋 agy。

用法：uv run --python 3.14 --no-project python claude-hooks-adapter.py < 事件.json
"""
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(os.environ.get("AGY_ADAPTER_REPO") or Path(__file__).resolve().parents[2])
SETTINGS = (".claude/settings.json", ".claude/settings.local.json")
STATE_DIR = Path(os.environ.get("AGY_ADAPTER_STATE_DIR") or Path.home() / ".cache" / "agy-claude-hooks")
DEFAULT_HOOK_TIMEOUT = 20  # 秒；可用 AGY_ADAPTER_HOOK_TIMEOUT 調。agy 自己的上限設在 hooks.json
STATE_KEEP_DAYS = 30
SKIP_COMMANDS = ("bd prime --hook-json",)  # 整條命令相同才跳過，由 beads-context.sh 處理

# agy 工具 → (Claude Code 工具名稱, {agy 參數: Claude 參數})
TOOLS = {
    "run_command": ("Bash", {"CommandLine": "command"}),
    "read_file": ("Read", {"Path": "file_path"}),
    "write_file": ("Write", {"Path": "file_path", "Content": "content"}),
    "edit_file": ("Edit", {"Path": "file_path", "Target": "old_string", "Replacement": "new_string"}),
    "search_web": ("WebSearch", {"query": "query"}),
}
SAFE_ID = re.compile(r"^[A-Za-z0-9-]+$")
NOTHING = ("", "", "")  # 一支 hook 沒有意見：(決定, 理由, 要帶給模型的文字)


def hook_timeout():
    try:
        return max(1, int(os.environ.get("AGY_ADAPTER_HOOK_TIMEOUT", DEFAULT_HOOK_TIMEOUT)))
    except ValueError:
        return DEFAULT_HOOK_TIMEOUT


def last_reply(transcript_path):
    """對話紀錄檔裡這一輪最後一則有文字的模型回覆；這一輪還沒有文字就回空字串。"""
    if not transcript_path:
        return ""
    path = Path(transcript_path)
    full = path.with_name("transcript_full.jsonl")  # transcript.jsonl 的內容會被截短
    if path.name == "transcript.jsonl" and full.is_file():
        path = full
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            step = json.loads(line)
        except ValueError:
            continue
        if not isinstance(step, dict):
            continue
        if step.get("type") == "USER_INPUT":  # 再往前就是上一輪的回覆，不能拿來檢查
            return ""
        content = step.get("content")
        if step.get("source") == "MODEL" and step.get("type") == "PLANNER_RESPONSE" and isinstance(content, str) and content.strip():
            return content
    return ""


def agy_pid():
    """往上找 agy 程序；找不到回 None。"""
    pid = os.getppid()
    for _ in range(12):
        try:
            name = Path(os.fsdecode(Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0])).name
            if name == "agy":
                return pid
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return None
        if pid <= 1:
            return None
    return None


def pending_file(conv):
    return STATE_DIR / f"{conv}.pending" if SAFE_ID.match(conv or "") else None


def current_pid():
    override = os.environ.get("AGY_ADAPTER_PID", "")  # 只給自測用
    return int(override) if override.isdigit() else agy_pid()


def registered(session, pid):
    """session 登記簿（agent-runs.py 寫的）裡，這筆 session 有沒有這個 agy 程序的開工紀錄。"""
    root = Path(os.environ.get("BACKGROUND_TASK_ROOT") or REPO / ".background-task")
    try:
        lines = (root / "runs" / f"{session}.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("ev") == "session_start" and row.get("harness_pid") == pid:
            return True
    return False


def needs_resume(session):
    """接續舊對話而且這個 agy 程序還沒登記過，就要補跑開工。登記沒成功下一回合會再試。"""
    pid = current_pid()
    return bool(pid) and bool(SAFE_ID.match(session or "")) and not registered(session, pid)


def to_claude(agy):
    """把 agy 事件轉成一到兩筆 Claude Code 的 hook 輸入；沒有對應事件時回空清單。"""
    event = agy.get("hookEventName")
    conv = agy.get("conversationId") or ""
    root = agy.get("rootConversationId") or conv
    base = {
        "session_id": root,
        "transcript_path": agy.get("transcriptPath") or "",
        "cwd": agy.get("cwd") or str(REPO),
    }
    if root != conv:
        base["agent_id"] = conv  # 子代理的對話；Claude Code 的 hook 用這個欄位跳過子代理
    if event == "SessionStart":
        return [dict(base, hook_event_name="SessionStart", source="startup")]
    if event == "PreInvocation":
        if agy.get("invocationNum", 0) != 0:
            return []
        prompt = dict(base, hook_event_name="UserPromptSubmit", prompt=agy.get("lastUserInput") or "")
        if root == conv and agy.get("initialNumSteps", 0) > 1 and needs_resume(root):
            return [prompt, dict(base, hook_event_name="SessionStart", source="resume")]
        return [prompt]
    if event in ("PreToolUse", "PostToolUse"):
        call = agy.get("toolCall") or {}
        args = call.get("args") if isinstance(call.get("args"), dict) else {}
        name, mapping = TOOLS.get(call.get("name"), (call.get("name") or "", {}))
        tool_input = dict(args)
        tool_input.update({claude: args[key] for key, claude in mapping.items() if key in args})
        payload = dict(base, hook_event_name=event, tool_name=name, tool_input=tool_input, tool_use_id=call.get("id") or "")
        if event == "PostToolUse":
            payload["tool_response"] = {"stdout": agy.get("result") or "", "stderr": agy.get("error") or ""}
        return [payload]
    if event == "Stop":
        normal = agy.get("terminationReason") == "NO_TOOL_CALL"  # 取消、出錯、達上限時不檢查回覆內容
        return [dict(base, hook_event_name="Stop", stop_hook_active=bool(agy.get("continuationActive")),
                     last_assistant_message=last_reply(agy.get("transcriptPath")) if normal else "")]
    return []


def matching_commands(payload):
    """settings 檔裡對得上這個事件的命令型 hook，照設定檔順序。"""
    event = payload["hook_event_name"]
    target = payload.get("tool_name") or payload.get("source") or ""
    limit = hook_timeout()
    commands = []
    for name in SETTINGS:
        try:
            groups = json.loads((REPO / name).read_text(encoding="utf-8")).get("hooks", {}).get(event, [])
        except (OSError, ValueError, AttributeError):
            continue
        for group in groups if isinstance(groups, list) else []:
            if not isinstance(group, dict):
                continue
            matcher = group.get("matcher") or ""
            try:
                if matcher not in ("", "*") and not re.search(matcher, target):
                    continue
            except (re.error, TypeError):
                continue
            for hook in group.get("hooks") if isinstance(group.get("hooks"), list) else []:
                command = hook.get("command") if isinstance(hook, dict) else None
                if isinstance(command, str) and command.strip() and hook.get("type", "command") == "command" and command.strip() not in SKIP_COMMANDS:
                    try:
                        seconds = min(int(hook.get("timeout") or limit), limit)
                    except (TypeError, ValueError):
                        seconds = limit
                    commands.append((command, seconds))
    return commands


def text(value):
    return value if isinstance(value, str) else ""


def interpret(event, code, stdout, stderr):
    """照 Claude Code 的規則讀一支 hook 的結果。"""
    if code == 2:
        return "block", stderr.strip(), ""
    if code != 0:
        return NOTHING
    try:
        out = json.loads(stdout)
    except ValueError:
        # SessionStart 與 UserPromptSubmit 的純文字輸出，Claude Code 會當成脈絡。
        return "", "", stdout.strip() if event in ("SessionStart", "UserPromptSubmit") else ""
    if not isinstance(out, dict):
        return NOTHING
    specific = out.get("hookSpecificOutput") if isinstance(out.get("hookSpecificOutput"), dict) else {}
    decision = text(specific.get("permissionDecision")) or text(out.get("decision"))
    if decision in ("deny", "block"):
        decision = "block"
    elif decision != "ask":
        decision = ""
    return decision, text(specific.get("permissionDecisionReason")) or text(out.get("reason")), text(specific.get("additionalContext"))


def run_hook(command, timeout, payload):
    """跑一支 hook 並讀結果。這一支怎麼壞都只算它沒有意見，不影響同一批的其他 hook。"""
    try:
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(REPO), ACME_HOOK_HARNESS="agy")
        done = subprocess.run(["sh", "-c", command], input=json.dumps(payload, ensure_ascii=False), capture_output=True,
                              text=True, errors="replace", timeout=timeout, cwd=str(REPO), env=env)
        return interpret(payload["hook_event_name"], done.returncode, done.stdout, done.stderr)
    except Exception as error:  # 逾時、啟動失敗、輸出讀不了
        log_error(error)
        return NOTHING


def inject(texts):
    return {"injectSteps": [{"systemMessage": {"systemMessage": item}} for item in texts]}


def handle(agy):
    """回要印給 agy 的物件；None 代表什麼都不印。"""
    event = agy.get("hookEventName")
    neutral = None if event == "PreToolUse" else {}
    pending = pending_file(agy.get("conversationId"))
    if event == "PostInvocation":
        if not pending or not pending.is_file():
            return {}
        texts = [item for item in pending.read_text(encoding="utf-8").split("\x1e") if item.strip()]
        pending.unlink(missing_ok=True)
        return inject(texts) if texts else {}
    jobs = []
    for payload in to_claude(agy):  # 提問的檢查排前面；任一筆準備出錯只略過那一筆
        try:
            jobs += [(command, seconds, payload) for command, seconds in matching_commands(payload)]
        except Exception as error:
            log_error(error)
    if not jobs:
        return neutral
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        parsed = list(pool.map(lambda job: run_hook(*job), jobs))
    # 補跑的 SessionStart 不能擋提問，只取它帶的文字。
    decisive = [result for result, job in zip(parsed, jobs) if not (event == "PreInvocation" and job[2]["hook_event_name"] == "SessionStart")]
    blocks = [reason or "被專案的 hook 擋下" for decision, reason, _ in decisive if decision == "block"]
    asks = [reason for decision, reason, _ in decisive if decision == "ask"]
    contexts = [context for _, _, context in parsed if context]
    if event == "PreToolUse":
        if blocks:
            return {"decision": "deny", "reason": "\n".join(blocks)}
        if asks:
            return {"decision": "ask", "reason": "\n".join(filter(None, asks))}
        return None
    if event == "Stop":
        if blocks and agy.get("terminationReason") == "NO_TOOL_CALL":
            return {"decision": "continue", "reason": "\n".join(blocks)}
        return {}
    if event == "PostToolUse":
        if contexts and pending:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            with pending.open("a", encoding="utf-8") as out_file:
                out_file.write("\x1e".join(contexts) + "\x1e")
        return {}
    if event == "PreInvocation" and blocks:
        # 提問被 hook 擋下：不呼叫模型，把理由顯示給使用者。
        return {"injectSteps": [{"errorMessage": {"userMessage": "\n".join(blocks)}}], "terminationBehavior": "terminate"}
    # SessionStart 不能擋，被擋的理由也當成文字帶給模型。
    return inject(contexts + blocks) if contexts or blocks else {}


def log_error(error):
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with (STATE_DIR / "errors.log").open("a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {type(error).__name__}: {error}\n")
    except OSError:
        pass


def prune():
    try:
        cutoff = time.time() - STATE_KEEP_DAYS * 86400
        for path in STATE_DIR.glob("*.pending"):
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
    except OSError:
        pass


def main():
    event = ""
    try:
        agy = json.load(sys.stdin)
        event = agy.get("hookEventName") or ""
        out = handle(agy)
        if event == "SessionStart":
            prune()
    except Exception as error:  # 轉接層自己出錯一律放行，不能讓 agy 卡住
        log_error(error)
        out = None if event == "PreToolUse" else {}
    if out is not None:
        print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
