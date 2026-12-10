"""提交後檢查本主控已交件的 pane。"""
import json
import re
import subprocess
import sys
from pathlib import Path
from importlib import import_module
commands = import_module("background-task").commands
git_commit = import_module("background-task").git_commit


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get('tool_name') != 'Bash':
            return
        command = payload.get('tool_input', {}).get('command', '')
        if not any(git_commit(segment) for segment in commands(command)):
            return
        session = payload.get('session_id', '')
        if not re.fullmatch(r'[0-9A-Za-z-]{8,64}', session):
            return
        tool = Path(__file__).with_name('background-task.py')
        subprocess.run([sys.executable, str(tool), 'pane-close-delivered', '--session', session, '--apply'], cwd=payload.get('cwd') or None, timeout=30, check=True)
    except Exception as error:
        print(f'⚠ 提交後 pane 檢查失敗：{type(error).__name__}', file=sys.stderr)


if __name__ == '__main__':
    main()
