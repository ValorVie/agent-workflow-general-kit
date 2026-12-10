#!/usr/bin/env python3
"""claude-hooks-adapter.py 的自測：假的專案設定與假的 hook，不碰真的 agy 與 Beads。

用法：uv run --python 3.14 --no-project python .agents/hooks/test_claude_hooks_adapter.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADAPTER = HERE / "claude-hooks-adapter.py"
failures = []


def fixture(name):
    return json.loads((HERE / "fixtures" / f"agy-{name}.json").read_text(encoding="utf-8"))


def check(name, condition, detail=""):
    print(("ok   " if condition else "FAIL ") + name + ("" if condition else f"：{detail}"))
    if not condition:
        failures.append(name)


class Repo:
    """暫存的假專案：settings.json 加幾支假 hook。"""

    def __init__(self, hooks):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / ".claude").mkdir()
        (self.root / "state").mkdir()
        (self.root / ".claude" / "settings.json").write_text(json.dumps({"hooks": hooks}), encoding="utf-8")

    def script(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)
        return f'"$CLAUDE_PROJECT_DIR/{name}"'

    def run(self, event, **extra):
        env = dict(os.environ, AGY_ADAPTER_REPO=str(self.root), AGY_ADAPTER_STATE_DIR=str(self.root / "state"), AGY_ADAPTER_HOOK_TIMEOUT="3")
        env.update(extra)
        done = subprocess.run([sys.executable, str(ADAPTER)], input=json.dumps(event), capture_output=True, text=True, env=env)
        return done.stdout.strip()


def group(command, matcher=""):
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}


DENY = """cat > "$CLAUDE_PROJECT_DIR/seen.json"
printf '%s' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"不准"}}'"""

# --- PreToolUse ---
repo = Repo({})
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [group(repo.script("deny.sh", DENY), "^Bash$")]}}))
out = repo.run(fixture("PreToolUse-run_command"))
check("執行命令被 hook 擋下時回拒絕與理由", json.loads(out or "{}") == {"decision": "deny", "reason": "不准"}, out)
seen = json.loads((repo.root / "seen.json").read_text())
check("hook 收到的是 Claude Code 的格式", seen.get("tool_name") == "Bash" and seen.get("tool_input", {}).get("command") == "echo probe-ok"
      and seen.get("hook_event_name") == "PreToolUse" and seen.get("session_id"), json.dumps(seen, ensure_ascii=False)[:200])
check("比對規則對不上的工具不跑 hook，而且什麼都不印", repo.run(fixture("PreToolUse-read_file")) == "")

repo = Repo({})
quiet = repo.script("quiet.sh", "cat >/dev/null")
allow = repo.script("allow.sh", """cat >/dev/null; printf '%s' '{"hookSpecificOutput":{"permissionDecision":"allow"}}'""")
exit2 = repo.script("exit2.sh", "cat >/dev/null; echo 用結束碼擋 >&2; exit 2")
slow = repo.script("slow.sh", "cat >/dev/null; sleep 10")
for name, command, expected in (("hook 沒意見時什麼都不印", quiet, ""), ("hook 回放行也什麼都不印", allow, ""), ("hook 逾時當成沒意見", slow, "")):
    repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [group(command, "^Bash$")]}}))
    out = repo.run(fixture("PreToolUse-run_command"))
    check(name, out == expected, out)
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [group(exit2, "^(Bash|Grep)$")]}}))
out = repo.run(fixture("PreToolUse-run_command"))
check("hook 用結束碼 2 擋下時回拒絕", json.loads(out or "{}") == {"decision": "deny", "reason": "用結束碼擋"}, out)
event = fixture("PreToolUse-run_command")
event["rootConversationId"] = "root-conv"
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [group(repo.script("deny.sh", DENY))]}}))
repo.run(event)
seen = json.loads((repo.root / "seen.json").read_text())
check("子代理的對話帶 agent_id，session 用根對話", seen.get("agent_id") == event["conversationId"] and seen.get("session_id") == "root-conv")

# --- Stop ---
repo = Repo({})
transcript = repo.root / "transcript_full.jsonl"
transcript.write_text("\n".join(json.dumps(row) for row in (
    {"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "This reply is in English."},
    {"source": "MODEL", "type": "PLANNER_RESPONSE", "content": None},
    {"source": "MODEL", "type": "GENERIC", "content": "tool output"})) + "\n")
block = repo.script("block.sh", """if grep -q 'last_assistant_message": "This reply is in English' ; then printf '%s' '{"decision":"block","reason":"請改用中文"}'; fi""")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"Stop": [group(block)]}}))
stop = dict(fixture("Stop"), transcriptPath=str(transcript))
out = repo.run(stop)
check("回合結束被 hook 擋下時要求繼續，並讀到最後一則有文字的回覆", json.loads(out) == {"decision": "continue", "reason": "請改用中文"}, out)
transcript.write_text(json.dumps({"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "中文回覆"}) + "\n")
check("回合結束沒被擋時回空物件", repo.run(stop) == "{}")

# --- PostToolUse 的訊息留到 PostInvocation 送 ---
repo = Repo({})
context = repo.script("context.sh", """cat >/dev/null; printf '%s' '{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":"記得重掛監看"}}'""")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"PostToolUse": [group(context, "^Bash$")]}}))
check("工具執行後的事件回空物件", repo.run(fixture("PostToolUse-run_command")) == "{}")
out = repo.run(fixture("PostInvocation"))
check("留下的訊息在下一個 PostInvocation 送出", json.loads(out) == {"injectSteps": [{"systemMessage": {"systemMessage": "記得重掛監看"}}]}, out)
check("送過就清掉", repo.run(fixture("PostInvocation")) == "{}")

# --- SessionStart 與 PreInvocation ---
repo = Repo({})
hello = repo.script("hello.sh", "cat >/dev/null; echo 開工提醒")
prompt = repo.script("prompt.sh", """cat > "$CLAUDE_PROJECT_DIR/seen.json"; printf '%s' '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"收件匣有新項目"}}'""")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {
    "SessionStart": [group("bd prime --hook-json"), group(hello)], "UserPromptSubmit": [group(prompt)]}}))
out = repo.run(fixture("SessionStart"))
check("開工的純文字輸出帶給模型，bd prime 不在這裡跑", json.loads(out) == {"injectSteps": [{"systemMessage": {"systemMessage": "開工提醒"}}]}, out)
out = repo.run(fixture("PreInvocation"))
seen = json.loads((repo.root / "seen.json").read_text())
check("每回合第一次呼叫模型對應到送出提問", json.loads(out)["injectSteps"][0]["systemMessage"]["systemMessage"] == "收件匣有新項目"
      and seen.get("hook_event_name") == "UserPromptSubmit" and seen.get("prompt"), out)
(repo.root / "seen.json").unlink()
later = dict(fixture("PreInvocation"), invocationNum=2)
check("同一回合後面的呼叫不跑 hook", repo.run(later) == "{}" and not (repo.root / "seen.json").exists())

# --- 審查 r1 的三項必修 ---
repo = Repo({})
deny = repo.script("deny.sh", DENY)
broken = repo.script("broken.sh", """cat >/dev/null; printf '%s' '{"hookSpecificOutput":"不是物件","decision":7}'""")
binary = repo.script("binary.sh", "cat >/dev/null; printf '\\377\\376\\000'")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [group(broken, "^Bash$"), group(deny, "^Bash$"), group(binary), group(slow := repo.script("slow.sh", "cat >/dev/null; sleep 10"))]}}))
out = repo.run(fixture("PreToolUse-run_command"))
check("同一批有 hook 輸出壞掉或逾時，另一支的拒絕照樣生效", json.loads(out or "{}") == {"decision": "deny", "reason": "不准"}, out)
check("逾時秒數設錯時用預設值，不會整支結束", repo.run(fixture("PreToolUse-read_file"), AGY_ADAPTER_HOOK_TIMEOUT="abc") in ("", '{"decision": "deny", "reason": "不准"}'))

repo = Repo({})
refuse = repo.script("refuse.sh", "cat >/dev/null; echo 這個提問不能送 >&2; exit 2")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [group(refuse)]}}))
out = json.loads(repo.run(fixture("PreInvocation")))
check("提問被 hook 擋下時不呼叫模型，並把理由顯示給使用者",
      out == {"injectSteps": [{"errorMessage": {"userMessage": "這個提問不能送"}}], "terminationBehavior": "terminate"}, json.dumps(out, ensure_ascii=False))

repo = Repo({})
transcript = repo.root / "transcript_full.jsonl"
rows = [{"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "first"},
        {"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "This reply is in English."}]
transcript.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
block = repo.script("block.sh", """if grep -q 'last_assistant_message": "This reply is in English' ; then printf '%s' '{"decision":"block","reason":"請改用中文"}'; fi""")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {"Stop": [group(block)]}}))
stop = dict(fixture("Stop"), transcriptPath=str(transcript))
check("正常結束而且這一輪有英文回覆時照樣要求繼續", json.loads(repo.run(stop)).get("decision") == "continue")
check("使用者取消時不檢查回覆、不要求繼續", repo.run(dict(stop, terminationReason="USER_CANCELED")) == "{}")
transcript.write_text("\n".join(json.dumps(row) for row in rows + [{"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "second"}]) + "\n")
check("這一輪還沒有回覆時不拿上一輪的回覆來檢查", repo.run(stop) == "{}")

# --- 接續舊對話：登記簿裡還沒有這個 agy 程序，就補跑一次 SessionStart ---
repo = Repo({})
record = repo.script("record.sh", "jq -r '[.hook_event_name, (.source // \"\")] | join(\":\")' >> \"$CLAUDE_PROJECT_DIR/events.log\"")
# 假的 session 登記：有 fail-once 旗標時第一次不寫，模擬登記暫時失敗。
register = repo.script("register.sh", '''payload=$(cat); runs="$CLAUDE_PROJECT_DIR/.background-task/runs"; mkdir -p "$runs"
if [ -e "$CLAUDE_PROJECT_DIR/fail-once" ]; then rm "$CLAUDE_PROJECT_DIR/fail-once"; exit 0; fi
sid=$(printf '%s' "$payload" | jq -r .session_id)
printf '{"ev":"session_start","harness_pid":%s}\\n' "$AGY_ADAPTER_PID" >> "$runs/$sid.jsonl"''')
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {
    "SessionStart": [group(record), group(register)], "UserPromptSubmit": [group(record)]}}))
log = repo.root / "events.log"


def events():
    seen = sorted(log.read_text().split()) if log.exists() else []
    log.unlink(missing_ok=True)
    return seen


turn = dict(fixture("PreInvocation"), initialNumSteps=5)
repo.run(fixture("SessionStart"), AGY_ADAPTER_PID="111")
repo.run(turn, AGY_ADAPTER_PID="111")
check("同一個程序的下一回合只跑送出提問", events() == ["SessionStart:startup", "UserPromptSubmit:"])
repo.run(turn, AGY_ADAPTER_PID="222")
check("換了程序接續對話時補跑開工", events() == ["SessionStart:resume", "UserPromptSubmit:"])
repo.run(turn, AGY_ADAPTER_PID="222")
check("登記成功後不再補跑", events() == ["UserPromptSubmit:"])
(repo.root / "fail-once").write_text("")
repo.run(turn, AGY_ADAPTER_PID="333")
first = events()
repo.run(turn, AGY_ADAPTER_PID="333")
second = events()
repo.run(turn, AGY_ADAPTER_PID="333")
check("補登記第一次沒成功，下一回合會再試，成功後才停", first == second == ["SessionStart:resume", "UserPromptSubmit:"] and events() == ["UserPromptSubmit:"], f"{first} {second}")

refuse = repo.script("refuse.sh", "cat >/dev/null; echo 這個提問不能送 >&2; exit 2")
repo.root.joinpath(".claude/settings.json").write_text(json.dumps({"hooks": {
    "SessionStart": [{"matcher": "", "hooks": True}, "不是物件"], "UserPromptSubmit": [group(refuse)]}}))
out = json.loads(repo.run(turn, AGY_ADAPTER_PID="444"))
check("補跑開工那一段的設定寫壞時，提問的檢查照樣生效", out.get("terminationBehavior") == "terminate", json.dumps(out, ensure_ascii=False))

# --- 壞掉的輸入 ---
repo = Repo({})
check("輸入不是合法事件時回空物件", repo.run({"hookEventName": "Unknown"}) == "{}")
for name in ("SessionStart", "PreInvocation", "PostInvocation", "Stop", "PostToolUse-run_command"):
    check(f"沒有任何 hook 設定時 {name} 回空物件", repo.run(fixture(name)) == "{}")
check("沒有任何 hook 設定時工具前事件什麼都不印", repo.run(fixture("PreToolUse-run_command")) == "")

print("全部通過" if not failures else f"有 {len(failures)} 項失敗")
sys.exit(1 if failures else 0)
