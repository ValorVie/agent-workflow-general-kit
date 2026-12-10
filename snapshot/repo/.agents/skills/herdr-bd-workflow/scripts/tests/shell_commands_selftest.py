"""只辨識命令位置，文字參數不算執行。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from importlib import import_module
commands = import_module("background-task").commands
git_commit = import_module("background-task").git_commit

assert any(map(git_commit, commands('git -C "/tmp/x y" -c a=b commit -m hi')))
assert not any(map(git_commit, commands("printf '%s\\n' 'git commit'")))
assert not any(s[:3] == ['herdr', 'agent', 'start'] for s in commands('echo herdr agent start'))
assert any(s[:3] == ['herdr', 'agent', 'start'] for s in commands('echo ok && herdr agent start x'))
print('shell commands selftest PASS')
