"""UTF-8 離線自測：uv run --python 3.14 --no-project python scripts/tests/utf8_selftest.py。
只在暫存目錄寫假 Herdr／狀態輸出與 inbox，不碰實際登記簿、Beads 或 timer。
"""
import importlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
inbox = importlib.import_module("inbox")
runs = inbox.runs
SID = "test-utf8-0001"


def check_timer(root):
    fake = root / "status.sh"
    os.environ["FALLBACK_STATUS_BIN"] = str(fake)
    runs.atomic(runs.root() / "sessions" / SID / "scope.conf", "")
    runs.append(SID, "session_start", uid=os.getuid(), harness="claude-code")
    for stream in ("stdout", "stderr"):
        # 最後兩個位元組是被切半的「中」；stdout／stderr 都會被 subprocess 解碼。
        fake.write_text("printf '%s' '⚠ fake 中文'\nprintf '\\344\\270'" +
                        (" >&2" if stream == "stderr" else "") + "\n", encoding="utf-8")
        inbox.tick("fallback")
        health = json.loads(inbox.heartbeat().with_suffix(".json").read_text())
        assert health["status"] == "ok" and health["errors"] == [], health
        assert inbox.timer_ok(), "timer 心跳必須健康"
        body = (inbox.folder(SID) / "fallback.md").read_text(encoding="utf-8")
        assert "⚠ fake 中文" in body, "損壞輸出仍須寫入 inbox"
        if stream == "stdout":
            assert "\ufffd" in body, "被切半的中文字應換成替代字元"
        print(f"ok   timer {stream} 含被切半中文字：inbox 已寫、心跳 status=ok")


def check_status(root):
    fake = root / "herdr"
    fake.write_text("""#!/bin/bash
case "$1 $2" in
    'agent list') printf '%s\\n' '{"result":{"agents":[{"pane_id":"w99:p99","agent":"codex","agent_status":"working","name":"utf8"}]}}' ;;
    'agent read') printf '%s\\n' "$FAKE_PANE_LINE" ;;
    *) exit 2 ;;
esac
""", encoding="utf-8")
    fake.chmod(0o775)
    issues = root / "issues.jsonl"
    issues.write_text("", encoding="utf-8")
    env = dict(os.environ, HERDR_BIN=str(fake), FALLBACK_BEADS_JSONL=str(issues), FALLBACK_FRESH_EXPORT="0")
    for line in ("a" * 68 + "中文" + "字" * 20, "中" * 80, "a" * 80, "短句"):
        env["FAKE_PANE_LINE"] = line
        result = subprocess.run(["bash", str(SCRIPTS / "herdr-agents-status.sh"), "--session", SID],
                                env=env, capture_output=True, cwd=root)
        assert result.returncode == 0, result.stderr
        # 嚴格解碼；舊 cut 在混合文字與全中文兩例都會留下半個 UTF-8 字元。
        rows = result.stdout.decode("utf-8").splitlines()
        row = next(row for row in rows if "w99:p99" in row)
        assert row.endswith(" " + line[:70]), row
    print("ok   狀態腳本依字元截斷：混合文字／全中文／ASCII／短句皆為合法 UTF-8")


def main():
    previous = dict(os.environ)
    try:
        for key in tuple(os.environ):
            if key.startswith(("FALLBACK_", "HERDR_")):
                os.environ.pop(key)
        with tempfile.TemporaryDirectory(prefix="herdr-utf8-") as tmp:
            root = Path(tmp)
            root.chmod(0o2775)
            os.environ["BACKGROUND_TASK_ROOT"] = str(root / "bg")
            check_timer(root)
            check_status(root)
    finally:
        os.environ.clear()
        os.environ.update(previous)


if __name__ == "__main__":
    main()
