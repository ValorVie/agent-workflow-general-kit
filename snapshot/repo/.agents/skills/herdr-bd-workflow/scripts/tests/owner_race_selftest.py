"""兩個 worktree 同時派工，假 Beads 的主控只能寫入一次。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TOOL = Path(__file__).resolve().parents[1] / 'background-task.py'
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp); repo = root / 'repo'; repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'base'], check=True)
    other = root / 'other'
    subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '--detach', '-q', str(other)], check=True)
    fake = root / 'bd'
    fake.write_text(f'''#!{sys.executable}
import json, os, sys, time
from pathlib import Path
p = Path(os.environ['BD_TEST_STATE'])
if sys.argv[1] == '--readonly':
    value = p.read_text() if p.exists() else '[{{"metadata":{{}}}}]'
    time.sleep(.3)
    print(value)
else:
    with (p.parent / 'writes').open('a') as log: log.write(sys.argv[4] + '\\n')
    p.write_text(json.dumps([{{'metadata': {{'lead_session': sys.argv[4].split('=', 1)[1]}}}}]))
''')
    fake.chmod(0o755)
    env = dict(os.environ, BD_BIN=str(fake), BD_TEST_STATE=str(root / 'state.json'), HERDR_BIN='/bin/false',
               BACKGROUND_TASK_ROOT=str(root / 'registry'))
    procs = [subprocess.Popen([sys.executable, str(TOOL), 'pane-add', 'w1:p1', '--save', 'screen', '--bead', 'test-race', '--session', sid],
                              cwd=directory, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for directory, sid in [(repo, 'owner-0001'), (other, 'owner-0002')]]
    outputs = [p.communicate(timeout=20) for p in procs]
    assert all(p.returncode == 0 for p in procs), outputs
    assert len((root / 'writes').read_text().splitlines()) == 1, outputs
    assert sum('不同' in err for out, err in outputs) == 1, outputs
    assert json.loads((root / 'state.json').read_text())[0]['metadata']['lead_session'] in ('owner-0001', 'owner-0002')
print('owner race PASS')
