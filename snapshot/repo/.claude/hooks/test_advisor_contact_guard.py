"""合成輸入自測：uv run --python 3.14 --no-project python .claude/hooks/test_advisor_contact_guard.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).with_name("advisor-contact-guard.py")
ROOT = Path(__file__).resolve().parents[2]
RULE = next(line for line in (ROOT / "docs/agents/lead-guide.md").read_text().splitlines()
            if line.startswith("- 顧問只在三種情境主動找"))


def run(to, message, sessions, project=ROOT):
    env = dict(os.environ, ADVISOR_GUARD_SESSIONS_DIR=str(sessions), CLAUDE_PROJECT_DIR=str(project))
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_input": {"to": to, "message": message}}),
                          capture_output=True, text=True, env=env, check=True)


def denied(result, rule=RULE):
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["permissionDecision"] == "deny"
    assert rule in output["permissionDecisionReason"]


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    for name in ("consultant", "advisor-b", "advisor-b [13e407]"):
        denied(run(name, "你好", path))
    socket = "uds:/run/user/1002/cc-socks/123.sock"
    session = path / "123.json"
    session.write_text('{"name":"consultant"}')
    denied(run(socket, "你好", path))
    session.write_text('{"name":"acme-base"}')
    assert not run(socket, "你好", path).stdout
    fallback = "uds:/tmp/cc-socks-1002/123.sock"
    session.write_text('{"name":"consultant"}')
    denied(run(fallback, "你好", path))
    session.write_text('{"name":"acme-base"}')
    assert not run(fallback, "你好", path).stdout
    for value in ("設計有問題", "反覆發生", "緊急", "使用者指定"):
        assert not run("consultant", f"聯絡情境：{value}", path).stdout
        assert not run("consultant", f" 聯絡情境：{value}（說明）\n內文", path).stdout
        assert not run("consultant", f"聯絡情境：{value} (說明)", path).stdout
    for message in ("聯絡情境：隨便", "你好\n聯絡情境：緊急", "", "聯絡情境：",
                    "聯絡情境：緊急程度低，例行知會", "聯絡情境：緊急 例行知會"):
        denied(run("consultant", message, path))
    for name in ("acme-base", "main"):
        assert not run(name, "你好", path).stdout
    session.unlink()
    assert not run(socket, "你好", path).stdout
    session.write_text("{壞資料")
    assert not run(socket, "你好", path).stdout
    (path / "docs/agents").mkdir(parents=True)
    (path / "docs/agents/lead-guide.md").write_text("沒有規則\n")
    denied(run("consultant", "你好", path, path), "lead-guide 找不到聯絡規則")
    assert not run("consultant", {"type": "shutdown"}, path).stdout
    error = subprocess.run([sys.executable, str(HOOK)], input="{", capture_output=True, text=True, check=True)
    assert not error.stdout and error.stderr
print("ok：名稱、兩種 socket、完整情境值、例外與放行條件")
