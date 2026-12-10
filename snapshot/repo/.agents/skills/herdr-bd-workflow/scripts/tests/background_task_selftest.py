"""background-task.py 自測：假 herdr＋暫存登記簿，不碰真的 .background-task。
執行：uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/background_task_selftest.py
"""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "background-task.py"
FMT = "%Y-%m-%d %H:%M"


def run(env, *args, ok=True, expect=""):
    p = subprocess.run([sys.executable, str(TOOL), *args], env=env, capture_output=True, text=True)
    out = p.stdout + p.stderr
    assert (p.returncode == 0) == ok, (args, p.returncode, out)
    assert "Traceback" not in out, out
    assert expect in out, (args, expect, out)
    return out


def line_of(out, key):
    return next((ln for ln in out.splitlines() if key in ln), "")


def item(path, name, end, check, command="bash watch.sh --hours {remaining_hours}"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {name}\nkind: process\nstatus: active\nstart: 2026-10-17 10:35\nend: {end}\n"
                    f"running_check: {check}\ncommand: {command}\n---\n## 為什麼需要\n自測\n")


def sleeper(*argv0):
    # 結尾加「; :」讓 bash 不把 sleep 直接 exec 掉，argv 才會留在命令列給 pgrep 看
    return subprocess.Popen(["bash", "-c", "sleep 60; :", *argv0])


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    root = tmp / ".background-task"
    herdr = tmp / "herdr"
    herdr.write_text('#!/bin/sh\ncase "$3" in w9:p2) n=agent-b ;; *) n=agent-a ;; esac\n'
                     'printf \'{"result":{"agent":{"agent_status":"working","name":"%s"}}}\\n\' "$n"\n')
    herdr.chmod(0o755)
    fake_bd = tmp / 'bd'
    fake_bd.write_text('#!/bin/sh\nif [ "$1" = "--readonly" ]; then printf \'[{"metadata":{"lead_session":"fixture"}}]\'; fi\n')
    fake_bd.chmod(0o755)
    env = {**os.environ, "BD_BIN": str(fake_bd), "BACKGROUND_TASK_ROOT": str(root), "HERDR_BIN": str(herdr), "CLAUDE_CODE_SESSION_ID": "sess-new-0001"}
    stateful_bd = tmp / 'stateful-bd'
    stateful_bd.write_text('''#!/bin/sh
if [ "$1" = "--readonly" ]; then
  if [ -f "$BD_TEST_STATE" ]; then cat "$BD_TEST_STATE"; else printf '[{"metadata":{}}]'; fi
else
  owner=${4#lead_session=}
  printf '[{"metadata":{"lead_session":"%s"}}]' "$owner" > "$BD_TEST_STATE"
fi
''')
    stateful_bd.chmod(0o755)
    owner_env = dict(env, BD_BIN=str(stateful_bd), BD_TEST_STATE=str(tmp / 'owner.json'))
    run(owner_env, 'pane-add', 'w9:owner', '--save', 's.txt', '--bead', 'fixture-1')
    assert json.loads((tmp / 'owner.json').read_text())[0]['metadata']['lead_session'] == 'sess-new-0001'
    other_env = dict(owner_env, CLAUDE_CODE_SESSION_ID='sess-other-0001')
    assert '不同' in run(other_env, 'pane-add', 'w9:other', '--save', 's.txt', '--bead', 'fixture-1')
    assert json.loads((tmp / 'owner.json').read_text())[0]['metadata']['lead_session'] == 'sess-new-0001'
    run(owner_env, 'pane-rm', 'w9:owner')
    future = (dt.datetime.now() + dt.timedelta(hours=5, minutes=10)).strftime(FMT)
    past = (dt.datetime.now() - dt.timedelta(minutes=1)).strftime(FMT)
    marker = f"bgtask-selftest-{os.getpid()}"
    procs = [sleeper(marker), sleeper("herdr-watch-agent.sh", f"agent-b-{os.getpid()}")]
    try:
        sdir = root / "sessions" / "sess-new-0001"
        item(sdir / "alive.md", "alive", future, marker)
        item(sdir / "missing.md", "missing", future, "no-such-process-xyz")
        item(sdir / "expired.md", "expired", past, "no-such-process-xyz")
        item(sdir / "badend.md", "badend", "明天早上", "no-such-process-xyz")
        item(sdir / "noend.md", "noend", "", "no-such-process-xyz")
        run(env, "pane-add", "w9:p1", "--save", "s.txt", "--bead", "proj-x", "--note", "有\t分隔\n換行")
        assert oct((sdir / "panes.tsv").stat().st_mode & 0o777) == "0o664", "登記檔要群組可讀寫"
        assert len((sdir / "panes.tsv").read_text().splitlines()) == 2, "note 裡的 tab／換行不能弄壞 TSV"
        out = run(env, "list")
        assert "在跑（pid" in line_of(out, "alive"), out
        assert "沒在跑" in line_of(out, "missing") and "--hours 6" in out, "剩 5 小時 10 分要無條件進位成 6"
        assert "status: done" in (sdir / "expired.md").read_text() and "已過結束時間" in line_of(out, "expired")
        assert "不是" in line_of(out, "badend") and "沒寫 end" in line_of(out, "noend"), out
        hint = line_of(out, "w9:p1")
        assert "在跑沒監看" in hint, out
        assert Path(hint.split("bash ", 1)[1].split()[0]).is_file(), "提示的監看腳本路徑要真的存在"
        assert "expired" not in run(env, "list"), "done 的項目第二次不該再列"
        selfref = f"bgtask-selfref-{os.getpid()}"
        item(sdir / "selfref.md", "selfref", future, selfref)
        p = subprocess.run(["bash", "-c", f"{sys.executable} {TOOL} list; :", selfref], env=env, capture_output=True, text=True)
        assert "沒在跑" in line_of(p.stdout, "selfref"), "呼叫者自己的命令列含 pattern 不能算在跑"
        (sdir / "selfref.md").unlink()

        # 監看用代理名稱掛的也要認得
        env_b = {**env, "CLAUDE_CODE_SESSION_ID": "sess-name-0003"}
        run(env_b, "pane-add", "w9:p2", "--save", "s.txt", "--bead", "proj-y")
        herdr.write_text(herdr.read_text().replace("n=agent-b", f"n=agent-b-{os.getpid()}"))
        assert "有監看" in line_of(run(env_b, "list"), "w9:p2")
        empty = root / "sessions" / "sess-empty-0004"
        empty.mkdir(parents=True)
        (empty / "panes.tsv").write_text("# pane\tsave\tbead\tadded\tnote\n")
        others = line_of(run(env, "list"), "其他 session")
        assert "sess-name-0003" in others and "sess-empty-0004" not in others, "只列還有未完成登記的 session"

        # 全新 session 接手
        env2 = {**env, "CLAUDE_CODE_SESSION_ID": "sess-next-0002"}
        new = root / "sessions" / "sess-next-0002"
        item(new / "missing.md", "clash", future, "x")
        dnd = root / "dnd" / "state.json"
        dnd.parent.mkdir()
        state = {"enabled": True, "mode": "notify", "lead_session": "sess-new-0001",
                 "since": "2026-11-01T00:00:00Z", "until": "2026-12-01T00:00:00Z"}
        dnd.write_text(json.dumps(state))
        run(env2, "adopt", "--from", "sess-new-0001", ok=False, expect="什麼都沒搬")
        assert (sdir / "alive.md").exists() and not (sdir / "HANDOFF.md").exists(), "撞名時不能搬一半"
        assert json.loads(dnd.read_text()) == state
        (new / "missing.md").unlink()
        out = run(env2, "adopt", "--from", "sess-new-0001")
        assert json.loads(dnd.read_text()) == {**state, "lead_session": "sess-next-0002"}
        assert "勿擾" in out, out
        assert (new / "alive.md").exists() and (new / "missing.md").exists()
        assert (sdir / "expired.md").exists(), "done 的項目留在舊目錄"
        assert "w9:p1" in (new / "panes.tsv").read_text() and "w9:p1" not in (sdir / "panes.tsv").read_text()
        assert "sess-next-0002" in (sdir / "HANDOFF.md").read_text()
        run(env2, "adopt", "--from", "sess-new-0001", ok=False, expect="已交接過")
        run(env2, "adopt", "--from", "sess-next-0002", ok=False, expect="就是本 session")
        run(env2, "adopt", "--from", "../global", ok=False, expect="不合法")
        assert "已交接出去" in run(env, "list")

        # 別人的勿擾登記與不存在的狀態檔都不動。
        other = root / "sessions" / "sess-other-0003"
        other.mkdir()
        before = dnd.read_bytes()
        run(env2, "adopt", "--from", other.name)
        assert dnd.read_bytes() == before
        dnd.unlink()
        absent = root / "sessions" / "sess-absent-0004"
        absent.mkdir()
        run(env2, "adopt", "--from", absent.name)
        assert not dnd.exists()

        run(env2, "pane-rm", "w9:p1", expect="已刪")
        assert "w9:p1" not in (new / "panes.tsv").read_text()
        no_sid = {k: v for k, v in env.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_COMPANION_SESSION_ID")}
        run(no_sid, "list", ok=False, expect="--session")
        run(dict(no_sid, CODEX_THREAD_ID="sess-next-0002"), "list", expect="sess-next-0002")

        # 沒設 BACKGROUND_TASK_ROOT：從目前目錄往上找 .background-task
        proj = tmp / "proj"
        (proj / ".background-task").mkdir(parents=True)
        (proj / "sub" / "deep").mkdir(parents=True)
        no_root = {k: v for k, v in env.items() if k != "BACKGROUND_TASK_ROOT"}
        p = subprocess.run([sys.executable, str(TOOL), "pane-add", "w9:p3", "--save", "s.txt", "--bead", "proj-z"],
                           env=no_root, cwd=proj / "sub" / "deep", capture_output=True, text=True)
        assert p.returncode == 0, p.stderr
        assert "w9:p3" in (proj / ".background-task/sessions/sess-new-0001/panes.tsv").read_text(), "要寫進往上找到的登記簿"
        assert not (proj / "sub" / "deep" / ".background-task").exists(), "找得到就不能在目前目錄另建"
    finally:
        for p in procs:
            p.kill()
print("background-task 自測通過")
