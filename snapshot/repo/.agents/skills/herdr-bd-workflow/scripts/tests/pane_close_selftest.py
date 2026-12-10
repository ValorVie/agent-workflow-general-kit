"""交件關閉測試：只用暫存 Git repo 和假 herdr。"""
import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / 'background-task.py'
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / 'repo'
    repo.mkdir()
    def git(*args):
        subprocess.run(['git', '-C', str(repo), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    git('init')
    git('config', 'user.email', 'test@example.invalid')
    git('config', 'user.name', 'Test')
    folder = repo / 'docs/records/test-1'
    folder.mkdir(parents=True)
    report = folder / 'report.md'
    report.write_text('report\n')
    now = dt.datetime.now().astimezone()
    done = folder / 'report.done'
    done.write_text(f'status=done\nreport=docs/records/test-1/report.md\ntime={now.isoformat(timespec="seconds")}\npane=w9:p1\n')
    (folder / 'a-old.done').write_text('')
    (folder / 'b-invalid.done').write_text('pane=w9:p1\ntime=invalid\n')
    git('add', '.')
    git('commit', '-m', 'delivery')
    registry = root / 'registry/sessions/session-1234/panes.tsv'
    registry.parent.mkdir(parents=True)
    def register(bead='test-1', added=None):
        registry.write_text('# pane\tsave\tbead\tadded\tnote\nw9:p1\tscreen\t' + bead + '\t' + (added or (now - dt.timedelta(minutes=2)).isoformat(timespec='seconds')) + '\t\n')
    data = root / 'agent.json'
    agent = dict(pane_id='w9:p1', name='test', agent='codex', agent_status='idle', cwd=str(repo), agent_session={'value': 'session-5678'})
    data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    fake = root / 'herdr'
    fake.write_text('#!/bin/sh\ncase "$1 $2" in\n  "agent get") printf \'get\\n\' >> "$FAKE_GET"; [ -f "$FAKE_GONE" ] && exit 1; cat "$FAKE_DATA";;\n  "pane list") printf \'{"result":{"panes":[]}}\\n\';;\n  "pane close") [ -f "$FAKE_FAIL" ] && exit 9; printf "%s\\n" "$*" >> "$FAKE_CLOSE";;\nesac\n')
    fake.chmod(0o755)
    env = {**os.environ, 'BACKGROUND_TASK_ROOT': str(root / 'registry'), 'HERDR_BIN': str(fake), 'FAKE_DATA': str(data), 'FAKE_CLOSE': str(root / 'closed'), 'FAKE_GONE': str(root / 'gone'), 'FAKE_FAIL': str(root / 'fail'), 'FAKE_GET': str(root / 'gets')}
    def run(*args):
        p = subprocess.run([sys.executable, str(TOOL), 'pane-close-delivered', '--session', 'session-1234', *args], cwd=repo, env=env, text=True, capture_output=True, check=True)
        return p.stdout
    register()
    agent['agent'] = 'grok'; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    result = subprocess.run([sys.executable, str(TOOL), 'pane-record-session', 'w9:p1', '--session', 'session-1234'], cwd=repo, env=env, text=True, capture_output=True, check=True)
    assert 'SESSION_RECORDED' in result.stdout and '\tgrok\tsession-5678\t' in (folder / 'agent-sessions.tsv').read_text()
    assert 'resume=\'-r session-5678\'' in run('w9:p1')
    assert 'PANE_CLOSED' in run('w9:p1', '--apply')
    assert '\tclosed\t' in (folder / 'agent-sessions.tsv').read_text()
    assert 'w9:p1' not in registry.read_text()
    (root / 'closed').unlink()
    register()
    (folder / 'agent-sessions.tsv').unlink()
    agent['agent'] = 'agy'; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    assert "resume='--conversation session-5678'" in run('w9:p1')
    assert 'PANE_CLOSED' in run('w9:p1', '--apply')
    (root / 'closed').unlink()
    register()
    (folder / 'agent-sessions.tsv').unlink()
    agent['agent'] = 'codex'; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    other = root / 'registry/sessions/other-1234/panes.tsv'
    other.parent.mkdir(parents=True)
    other.write_text(registry.read_text().replace('w9:p1', 'w9:p2'))
    assert 'not_registered' in run('w9:p2', '--apply')
    assert 'w9:p2' in other.read_text()
    (root / 'gone').touch()
    assert 'PANE_GONE' in run('w9:p1', '--apply')
    assert 'w9:p1' not in registry.read_text()
    (root / 'gone').unlink()
    register()
    env['PANE_AUTOCLOSE'] = '0'
    assert run('--apply') == ''
    assert not (root / 'closed').exists()
    del env['PANE_AUTOCLOSE']
    for _ in range(2):
        subprocess.run([sys.executable, str(TOOL), 'pane-record-session', 'w9:p1', '--session', 'session-1234'], cwd=repo, env=env, check=True)
    assert (folder / 'agent-sessions.tsv').read_text().count('\tdispatched\t') == 1
    (root / 'gone').touch()
    result = subprocess.run([sys.executable, str(TOOL), 'pane-record-session', 'w9:p1', '--session', 'session-1234', '--agent-stdin'], input=data.read_text(), cwd=repo, env=env, text=True, capture_output=True, check=True)
    assert 'SESSION_RECORDED' in result.stdout
    (root / 'gone').unlink()
    assert 'PANE_READY' in run('w9:p1')
    # 在最後核對前持鎖，模擬先刪除或重登；舊快照不得關掉新的登記。
    for replacement in ('', 'w9:p1\tnew-screen\ttest-1\t' + now.isoformat(timespec='seconds') + '\tnew\n'):
        register()
        getlog = root / 'gets'
        getlog.write_text('')
        with registry.with_name('panes.tsv.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            proc = subprocess.Popen([sys.executable, str(TOOL), 'pane-close-delivered', 'w9:p1', '--session', 'session-1234', '--apply'], cwd=repo, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            deadline = time.monotonic() + 10
            while not getlog.read_text() and time.monotonic() < deadline:
                time.sleep(.01)
            assert getlog.read_text()
            time.sleep(.2)
            registry.write_text('# pane\tsave\tbead\tadded\tnote\n' + replacement)
            fcntl.flock(lock, fcntl.LOCK_UN)
        out, err = proc.communicate(timeout=10)
        assert proc.returncode == 0 and 'changed_before_close' in out, (out, err)
        assert not (root / 'closed').exists()
    register()
    registry.write_text(registry.read_text() + registry.read_text().splitlines()[1].replace('w9:p1', 'w9:p2') + '\n')
    agent['pane_id'] = 'w9:p2'; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    assert 'no_matching_done' in run('w9:p2', '--apply')
    assert not (root / 'closed').exists()
    guard = TOOL.with_name('herdr-watch-guard.py')
    payload = {'tool_name': 'Bash', 'tool_input': {'command': 'herdr agent start test'}, 'session_id': 'session-1234', 'cwd': str(repo)}
    registry.write_text(registry.read_text().replace('w9:p1\t', 'w9:p3\t'))
    result = subprocess.run([sys.executable, str(guard)], input=json.dumps(payload), text=True, env=env, capture_output=True, check=True)
    assert 'permissionDecision' not in result.stdout
    agent['pane_id'] = 'w9:p1'; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    register()
    register(added=now.strftime('%Y-%m-%d %H:%M'))
    assert 'no_committed_recent_delivery' in run('--apply')
    register()
    (root / 'registry/fallback.conf').write_text('PANE_AUTOCLOSE=0\n')
    assert run('--apply') == ''
    (root / 'registry/fallback.conf').unlink()
    assert not (root / 'closed').exists()
    assert 'not_registered' in run('w9:p2', '--apply')
    register('')
    assert 'missing_bead' in run('--apply')
    register(added=(now + dt.timedelta(minutes=1)).isoformat())
    assert 'no_committed_recent_delivery' in run('--apply')
    register()
    agent['agent_session'] = {'value': 'session-1234'}; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    assert 'own_session' in run('--apply')
    agent['agent_session'] = {'value': 'session-5678'}
    agent['agent_status'] = 'blocked'; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    assert 'not_idle_or_done' in run('--apply')
    agent['agent_status'] = 'idle'; agent['agent_session'] = {}; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    assert 'missing_session' in run('--apply')
    agent['agent_session'] = {'value': 'session-5678'}; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    done.rename(folder / 'report.notdone')
    assert 'no_committed_recent_delivery' in run('--apply')
    (folder / 'report.notdone').rename(done)
    report.write_text('modified\n')
    assert 'no_committed_recent_delivery' in run('--apply')
    report.write_text('report\n')
    (root / 'fail').touch()
    assert 'close_failed' in run('w9:p1', '--apply')
    assert '\tclosed\t' not in (folder / 'agent-sessions.tsv').read_text()
    assert 'w9:p1' in registry.read_text()
    (root / 'fail').unlink()
    hook = TOOL.with_name('pane-commit-hook.py')
    guard = TOOL.with_name('herdr-watch-guard.py')
    payload = {'tool_name': 'Bash', 'tool_input': {'command': 'herdr agent start test --kind codex'}, 'session_id': 'session-1234', 'cwd': str(repo)}
    result = subprocess.run([sys.executable, str(guard)], input=json.dumps(payload), text=True, env=env, capture_output=True, check=True)
    assert 'permissionDecision' in result.stdout and 'w9:p1' in result.stdout, result.stdout
    payload['tool_input']['command'] = 'echo herdr agent start'
    result = subprocess.run([sys.executable, str(guard)], input=json.dumps(payload), text=True, env=env, capture_output=True, check=True)
    assert 'permissionDecision' not in result.stdout
    env['PANE_AUTOCLOSE'] = '0'
    payload['tool_input']['command'] = 'git commit -m test'
    subprocess.run([sys.executable, str(hook)], input=json.dumps(payload), text=True, env=env, capture_output=True, check=True)
    assert not (root / 'closed').exists()
    del env['PANE_AUTOCLOSE']
    payload['tool_input']['command'] = "printf '%s\\n' 'git commit'"
    subprocess.run([sys.executable, str(hook)], input=json.dumps(payload), text=True, env=env, capture_output=True, check=True)
    assert not (root / 'closed').exists()
    payload['tool_input']['command'] = 'git -C "/tmp/x y" commit -m test'
    result = subprocess.run([sys.executable, str(hook)], input=json.dumps(payload), text=True, env=env, capture_output=True, check=True)
    assert 'PANE_CLOSED' in result.stdout, result.stdout + result.stderr
    assert 'w9:p1' not in registry.read_text()
    assert (root / 'closed').read_text().strip() == 'pane close w9:p1'
    assert '\tclosed\t' in (folder / 'agent-sessions.tsv').read_text()
    register()
    watcher = TOOL.with_name('herdr-watch-agent.sh')
    result = subprocess.run(['bash', str(watcher), 'w9:p1', '--session', 'session-1234', '--start-grace', '0', '--interval', '1'], cwd=repo, env=env, text=True, capture_output=True, timeout=20, check=True)
    assert 'PANE_CLOSED' in result.stdout and 'WATCH STOPPED' in result.stdout, result.stdout + result.stderr
    assert 'w9:p1' not in registry.read_text()

    # 完成檔只寫 pane=（技能第 7 節要求的寫法）：時間取寫入與最後一次提交較早的，報告取同名的 .md
    folder2 = repo / 'docs/records/test-2'
    folder2.mkdir()
    review, review_done, marker = folder2 / 'review-r1.md', folder2 / 'review-r1.done', folder2 / 'stop1.done'
    review.write_text('review\n')
    review_done.write_text('pane=w9:p5\n')
    marker.write_text('pane=w9:p6\n')
    git('add', '.')
    git('commit', '-m', 'review delivery')
    def register2(minutes, pane='w9:p5', bead='test-2'):  # 登記時間＝現在加幾分鐘
        added = (dt.datetime.now().astimezone() + dt.timedelta(minutes=minutes)).isoformat(timespec='seconds')
        registry.write_text(f'# pane\tsave\tbead\tadded\tnote\n{pane}\tscreen\t{bead}\t{added}\t\n')
        agent['pane_id'] = pane; data.write_text(json.dumps({'result': {'agent': agent}}, separators=(',', ':')))
    def written(minutes):  # 把完成檔的寫入時間設成現在加幾分鐘，內容不變
        stamp = time.time() + minutes * 60
        os.utime(review_done, (stamp, stamp))
    def rewrite(text):
        review_done.write_text(text)
        git('commit', '-am', 'rewrite done')
    register2(-2)
    assert 'PANE_READY pane=w9:p5 bead=test-2' in run('w9:p5')
    register2(1)  # 寫入與提交都早於登記：上一輪留下的
    assert 'no_committed_recent_delivery' in run('w9:p5')
    register2(-5); written(-10)  # 上一輪寫的，這個 pane 重新登記之後才提交
    assert 'no_committed_recent_delivery' in run('w9:p5')
    register2(1); written(2)  # 登記之前就提交了，檔案事後被碰過
    assert 'no_committed_recent_delivery' in run('w9:p5')
    written(0); register2(-2)
    review.write_text('modified\n')  # 同名報告有未提交的改動
    assert 'no_committed_recent_delivery' in run('w9:p5')
    review.write_text('review\n')
    register2(-2, 'w9:p6')  # 中途停手的記號檔，沒有同名報告
    assert 'no_committed_recent_delivery' in run('w9:p6')
    register2(-5)
    rewrite('time=' + (dt.datetime.now().astimezone() - dt.timedelta(minutes=10)).isoformat(timespec='seconds') + '\npane=w9:p5\n')
    assert 'no_committed_recent_delivery' in run('w9:p5')  # 有寫 time= 就照它，不改看檔案時間
    rewrite('time=' + dt.datetime.now().astimezone().isoformat(timespec='seconds') + '\npane=w9:p5\n')  # 只缺 report=
    assert 'PANE_READY' in run('w9:p5')
    rewrite('report=docs/records/test-2/review-r1.md\npane=w9:p5\n')  # 只缺 time=
    assert 'PANE_READY' in run('w9:p5')
    rewrite('report=docs/records/test-2/missing.md\npane=w9:p5\n')
    assert 'no_committed_recent_delivery' in run('w9:p5')  # 有寫 report= 就照它，不改找同名的
    rewrite('pane=w9:p5\n')
    (root / 'closed').unlink()
    assert 'PANE_CLOSED pane=w9:p5' in run('w9:p5', '--apply')
    assert (root / 'closed').read_text().strip() == 'pane close w9:p5'
    assert 'w9:p5' not in registry.read_text()
    assert '\tclosed\t' in (folder2 / 'agent-sessions.tsv').read_text() and 'docs/records/test-2/review-r1.done' in (folder2 / 'agent-sessions.tsv').read_text()

    # 一行完成檔的同名報告也要是這一輪的：本身是一般檔案，寫入與提交都晚於登記
    previous = dt.datetime.now().astimezone() - dt.timedelta(minutes=10)  # 上一輪
    def git_at(when, *args, cwd=repo):  # 用指定的時間提交
        stamp = when.isoformat()
        subprocess.run(['git', '-C', str(cwd), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, 'GIT_AUTHOR_DATE': stamp, 'GIT_COMMITTER_DATE': stamp})
    def aged(*paths):  # 把寫入時間設成上一輪
        for path in paths:
            os.utime(path, (previous.timestamp(), previous.timestamp()))
    folder3 = repo / 'docs/records/test-3'
    folder3.mkdir()
    report3, done3 = folder3 / 'review-r1.md', folder3 / 'review-r1.done'
    report3.write_text('previous round\n'); aged(report3)
    git('add', '.'); git_at(previous, 'commit', '-m', 'previous round report')
    done3.write_text('pane=w9:p7\n')
    git('add', '.'); git('commit', '-m', 'done only')
    register2(-5, 'w9:p7', 'test-3')
    assert 'no_committed_recent_delivery' in run('w9:p7')  # 報告是上一輪寫入並提交的，這一輪只有完成檔
    os.utime(report3)  # 報告事後被碰過，提交還是上一輪的
    assert 'no_committed_recent_delivery' in run('w9:p7')
    report3.write_text('this round\n'); git('commit', '-am', 'report'); aged(report3)  # 這一輪才提交，寫入時間是上一輪的
    assert 'no_committed_recent_delivery' in run('w9:p7')
    os.utime(report3)
    assert 'PANE_READY pane=w9:p7' in run('w9:p7')
    done3.write_text('pane=w9:p7\nnote=edited\n')  # 完成檔本身有沒提交的改動
    assert 'no_committed_recent_delivery' in run('w9:p7')
    done3.write_text('pane=w9:p7\n')
    assert 'PANE_READY' in run('w9:p7')
    report3.unlink(); (folder3 / 'archive.md').write_text('archive\n'); report3.symlink_to('archive.md')
    git('add', '-A'); git('commit', '-m', 'report is a link')  # 同名 .md 是連結，連結和它指到的檔都是這一輪提交的
    assert 'no_committed_recent_delivery' in run('w9:p7')
    report3.unlink(); report3.mkdir(); (report3 / 'part.md').write_text('part\n')
    git('add', '-A'); git('commit', '-m', 'report is a directory')
    assert 'no_committed_recent_delivery' in run('w9:p7')

    # 同一份交件在代理的工作樹是上一輪提交的，主工作樹之後才用 cherry-pick 帶進來：那一份的寫入與提交時間都是新的
    tree = root / 'agent-tree'
    git('worktree', 'add', '-b', 'agent', str(tree))
    folder4 = tree / 'docs/records/test-4'
    folder4.mkdir(parents=True)
    (folder4 / 'review-r1.md').write_text('previous round\n'); (folder4 / 'review-r1.done').write_text('pane=w9:p8\n')
    aged(folder4 / 'review-r1.md', folder4 / 'review-r1.done')
    git_at(previous, 'add', '.', cwd=tree); git_at(previous, 'commit', '-m', 'previous round delivery', cwd=tree)
    git('cherry-pick', 'agent')
    agent['cwd'] = str(tree)
    register2(-5, 'w9:p8', 'test-4')
    assert 'no_committed_recent_delivery' in run('w9:p8')
    agent['cwd'] = str(repo)
    register2(-5, 'w9:p8', 'test-4')
    assert 'PANE_READY' in run('w9:p8')  # 對照：只看得到主工作樹這一份時分不出來，這是已知上限
    (folder4 / 'review-r2.md').write_text('this round\n'); (folder4 / 'review-r2.done').write_text('pane=w9:p8\n')
    this_round = dt.datetime.now().astimezone()
    git_at(this_round, 'add', '.', cwd=tree); git_at(this_round, 'commit', '-m', 'this round delivery', cwd=tree)
    git('cherry-pick', 'agent')
    agent['cwd'] = str(tree)
    register2(-5, 'w9:p8', 'test-4')
    assert 'PANE_CLOSED pane=w9:p8' in run('w9:p8', '--apply')  # 這一輪的交件兩邊都是新的；上一輪那一份略過
    assert 'docs/records/test-4/review-r2.done' in (folder4 / 'agent-sessions.tsv').read_text()

    # 代理工作樹那一份還沒提交、主工作樹同一份已提交：兩個斷言只差代理工作樹那一份的寫入時間
    folder5, main5 = tree / 'docs/records/test-5', repo / 'docs/records/test-5'
    folder5.mkdir(parents=True); main5.mkdir(parents=True)
    (folder5 / 'review-r1.done').write_text('pane=w9:p9\n')
    (main5 / 'review-r1.md').write_text('report\n'); (main5 / 'review-r1.done').write_text('pane=w9:p9\n')
    git('add', '.'); git('commit', '-m', 'lead commits the copy')
    register2(-5, 'w9:p9', 'test-5')
    assert 'PANE_READY pane=w9:p9' in run('w9:p9')  # 還沒提交不等於舊，不擋另一邊
    aged(folder5 / 'review-r1.done')
    assert 'no_committed_recent_delivery' in run('w9:p9')  # 寫入時間是上一輪的：沒提交也算舊

print('pane close selftest PASS')
