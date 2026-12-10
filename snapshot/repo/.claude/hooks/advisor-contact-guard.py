"""SendMessage 顧問聯絡提醒；stdin 為 PreToolUse JSON，內部錯誤時放行。"""
import json
import os
import re
import sys
from pathlib import Path

# 角色名稱的真相來源：docs/agents/lead-guide.md 第 6 節「角色目前的名稱」。
ADVISORS = {"consultant", "advisor-b"}
SITUATIONS = ("設計有問題", "反覆發生", "緊急", "使用者指定")
RULE_PREFIX = "- 顧問只在三種情境主動找"


def advisor(to):
    if not isinstance(to, str):
        return None
    name = re.sub(r" \[[^\]]+\]$", "", to)
    if name in ADVISORS:
        return name
    match = re.fullmatch(r"uds:(?:/run/user/\d+/cc-socks|/tmp/cc-socks-\d+)/(\d+)\.sock", to)
    if not match:
        return None
    sessions = Path(os.environ.get("ADVISOR_GUARD_SESSIONS_DIR", str(Path.home() / ".claude/sessions")))
    try:
        name = json.loads((sessions / f"{match[1]}.json").read_text()).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    return name if name in ADVISORS else None


def main():
    try:
        event = json.load(sys.stdin)
        data = event.get("tool_input") or {}
        message = data.get("message")
        if not isinstance(message, str):
            return
        name = advisor(data.get("to"))
        first = message.split("\n", 1)[0].strip()
        valid = any(re.fullmatch(rf"聯絡情境：{re.escape(value)}\s*(?:[（(].*)?", first) for value in SITUATIONS)
        if not name or valid:
            return
        project = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parents[2]))
        try:
            lines = (project / "docs/agents/lead-guide.md").read_text().splitlines()
            rule = next((line for line in lines if line.startswith(RULE_PREFIX)), None)
        except OSError:
            rule = None
        rule = rule or "lead-guide 找不到聯絡規則，請人工讀 docs/agents/lead-guide.md 搜尋『顧問只在三種情境』"
        reason = f"收件人：{name}。\n{rule}\n請在第一行寫「聯絡情境：」並填入：{'、'.join(SITUATIONS)}。"
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                "permissionDecisionReason": reason}}, ensure_ascii=False))
    except Exception as error:
        print(f"advisor-contact-guard: {type(error).__name__}: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
