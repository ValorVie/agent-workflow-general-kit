"""beads_waiting.py 自測：假 issues.jsonl＋假 herdr agent list，固定 --now，不碰真的 .beads。
執行：uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/beads_waiting_selftest.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "beads_waiting.py"
NOW = "2026-10-17T12:00:00Z"
PAST, FUTURE = "2026-10-17T11:00:00Z", "2026-10-18T00:00:00Z"
TRIG = [{"text": "觸發條件：X 做完", "created_at": "2026-10-17T10:00:00Z"}]


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)
    assert p.returncode == 0 and "Traceback" not in p.stderr, p.stderr
    return p.stdout


def flags(out):
    return {ln[16:].split()[0]: ln[:16].strip() for ln in out.splitlines() if ln.startswith('⚠') and not ln.startswith("⚠ 匯出檔壞行")}


def wl(id_, labels=("waiting-lead",), **kw):
    return {"id": id_, "title": id_, "status": "in_progress", "labels": list(labels), "comments": TRIG, **kw}


def blocks(target):
    return {"dependencies": [{"issue_id": "x", "depends_on_id": target, "type": "blocks"}]}


issues = [
    wl("t-future", defer_until=FUTURE),                          # 時間沒到 → 不列
    wl("t-future-file", defer_until=FUTURE, metadata={"gate_when": "file:/"}),
    wl("t-due", defer_until=PAST),                               # 時間到 → 已觸發
    wl("t-naive", defer_until="2026-10-17T11:00:00"),            # 沒時區也能比 → 已觸發
    wl("b-open", **blocks("g-open")),                            # 閘門沒關 → 不列
    wl("b-closed", **blocks("g-closed")),                        # 閘門已關 → 已觸發
    wl("b-missing", **blocks("g-gone")),                         # 閘門不存在 → 缺閘門
    wl("p-busy", metadata={"wait_pane": "w1:p1"}),                 # pane 在跑 → 不列
    wl("p-idle", metadata={"wait_pane": "w1:p2"}),                 # pane 停了 → 已觸發
    wl("mix", defer_until=PAST, **blocks("g-open")),             # 時間到但閘門沒關 → 不列
    wl("late", due_at=PAST, **blocks("g-open")),                 # 閘門沒關但逾期 → 逾期（每輪列）
    wl("late-deferred", due_at=PAST, defer_until=FUTURE),        # 逾期可延後，但獨立列截止前延後
    wl("both", labels=("waiting-lead", "ready-for-human"), **blocks("g-open")),  # 也在等使用者 → 等使用者
    wl("nogate"),                                                # 沒閘門 → 缺閘門
    {"id": "g-open", "title": "里程碑", "status": "open", "issue_type": "gate", "due_at": FUTURE},
    {"id": "g-late", "title": "里程碑", "status": "open", "issue_type": "gate", "due_at": "2026-10-17T00:00:00Z"},
    {"id": "g-nodue", "title": "里程碑", "status": "open", "issue_type": "gate"},
    {"id": "g-closed", "title": "里程碑", "status": "closed", "issue_type": "gate"},
    {"id": "h-wait", "title": "h", "status": "open", "labels": ["ready-for-human"]},       # 等使用者沒延後 → 每輪列
    {"id": "h-later", "title": "h", "status": "deferred", "labels": ["ready-for-human"], "defer_until": FUTURE},
    {"id": "h-due", "title": "h", "status": "deferred", "labels": ["ready-for-human"], "defer_until": PAST},
    {"id": "d-due", "title": "d", "status": "deferred", "defer_until": PAST},
    {"id": "o-late", "title": "o", "status": "open", "due_at": "2026-10-17T00:00:00Z"},     # 逾期 → 列
    {"id": "o-soon", "title": "o", "status": "open", "due_at": FUTURE},                     # 還沒到期 → 不列
    {"id": "nolabel", "title": "n", "status": "in_progress",
     "comments": [{"text": "交件，等 Lead 放行", "created_at": "2026-10-17T09:00:00Z"}]},
    {"id": "broken", "title": None, "status": "in_progress", "labels": ["waiting-lead"],
     "comments": [{"text": None}], "metadata": {"wait_pane": 7}},                           # 壞欄位不能 traceback
]
want = {
    "t-due": "⚠ 等Lead 已觸發", "t-naive": "⚠ 等Lead 已觸發", "b-closed": "⚠ 等Lead 已觸發",
    "p-idle": "⚠ 等Lead 已觸發", "b-missing": "⚠ 等Lead 缺閘門", "nogate": "⚠ 等Lead 缺閘門",
    "late": "⚠ 逾期", "o-late": "⚠ 逾期", "both": "⚠ 等使用者", "h-wait": "⚠ 等使用者",
    "h-due": "⚠ 到期再問", "d-due": "⚠ 到期重看", "g-late": "⚠ 閘門逾期", "g-nodue": "⚠ 閘門缺預計",
    "broken": "⚠ 等Lead 已觸發",
    "late-deferred": "⚠ 截止前延後",
    "t-future-file": "⚠ 等Lead 已觸發",
}
agents = {"result": {"agents": [{"pane_id": "w1:p1", "agent_status": "working"}, {"pane_id": "w1:p2", "agent_status": "done"}]}}

with tempfile.TemporaryDirectory() as tmp:
    ranked = [wl('older', metadata={'gate_when': 'file:/'}, comments=[{'text': '觸發條件：舊', 'created_at': '2026-10-03T10:00:00Z'}]),
              wl('newer', metadata={'gate_when': 'file:/'}, comments=[{'text': '觸發條件：新', 'created_at': '2026-10-16T10:00:00Z'}]),
              wl('milestone-work', metadata={'gate_when': 'file:/'}, comments=[{'text': '觸發條件：里程碑', 'created_at': '2026-10-16T10:00:00Z'}]),
              {'id': 'milestone', 'status': 'open', 'issue_type': 'gate', 'due_at': FUTURE, **blocks('milestone-work')}]
    rankfile = Path(tmp, 'rank.jsonl')
    rankfile.write_text(''.join(json.dumps(x) + '\n' for x in ranked))
    result = [line for line in run('--jsonl', str(rankfile), '--now', NOW).splitlines() if line.startswith('⚠ 等Lead 已觸發')]
    assert [line[16:].split()[0] for line in result] == ['milestone-work', 'older', 'newer'], result
    assert all('已等 ' in line for line in result), result
    j, a = Path(tmp, "i.jsonl"), Path(tmp, "a.json")
    j.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in issues) + "{壞行\n", encoding="utf-8")
    a.write_text(json.dumps(agents), encoding="utf-8")
    out = run("--jsonl", str(j), "--agents", str(a), "--now", NOW)
    assert flags(out) == want, (flags(out), want)
    assert "⚠ 匯出檔壞行" in out, out
    # --all 另列略過原因
    out_all = run("--jsonl", str(j), "--agents", str(a), "--now", NOW, "--all")
    for key, why in [("t-future", "延後到"), ("b-open", "等 g-open 結案"), ("p-busy", "等 pane w1:p1"),
                     ("mix", "等 g-open"), ("late-deferred", "延後到")]:
        line = next(ln for ln in out_all.splitlines() if ln.startswith("略過") and f" {key} " in ln)
        assert line.startswith("略過") and why in line, line
    # 讀不到 herdr（沒給 --agents）→ pane 閘門都不開，其他照舊
    no_pane = {k: v for k, v in want.items() if k not in ("p-idle", "broken")}
    assert flags(run("--jsonl", str(j), "--now", NOW)) == no_pane

    # 可派段：範圍內、agent-ready、沒在等人、沒被擋、不是傘狀、沒人在做
    def r(id_, **kw):
        return {"id": id_, "title": id_, "status": "open", "labels": ["agent-ready"],
                "metadata": {"contract_confirmed": id_ + "@2026-10-17"}, **kw}
    rj, busy = Path(tmp, "r.jsonl"), Path(tmp, "panes.tsv")
    rissues = [
        r("up.ok"),                                                   # 可派
        r("up.ip", status="in_progress", priority=0),                 # 進行中但沒人做 → 可派
        r("up.noready", labels=[]),                                   # 沒有可派標籤 → 不派
        r("up.wait", labels=["agent-ready", "waiting-lead"]),         # 等 Lead → 不派
        r("up.human", labels=["agent-ready", "ready-for-human"]),     # 等使用者 → 不派
        r("up.defer", defer_until=FUTURE),                            # 延後 → 不派
        r("up.blocked", **blocks("up.ok")),                           # 被擋 → 不派
        r("up.parent"), r("up.parent.1"),                             # 傘狀不派，子任務可派
        r("up.busy"),                                                 # panes.tsv 已有 pane 在做 → 不派
        r("up.gate", issue_type="gate"), r("up.epic", issue_type="epic"),
        r("up.closed", status="closed"),
        r("other.ok"),                                                # 範圍外 → 不派
        r("upx.ok"),                                                  # 只是前綴相同（不是 up 底下）→ 範圍外
        r("up.inherit", metadata={}),                                 # 標籤繼承來、沒確認紀錄 → 不派、列未確認
        r("up.pmeta", metadata={"contract_confirmed": "up@2026-10-17"}),  # 紀錄是上層 id（繼承）→ 不派、列未確認
    ]
    rj.write_text("".join(json.dumps(i) + "\n" for i in rissues), encoding="utf-8")
    busy.write_text("# pane\tsave\tbead\nw:9\tx.log\tup.busy\n", encoding="utf-8")
    base = ("--jsonl", str(rj), "--now", NOW, "--scope-roots", "up", "--scope-name", "升級", "--busy", str(busy))
    out = run(*base, "--slots", "2")
    got = [ln.split()[2] for ln in out.splitlines() if ln.startswith("  可派")]
    assert not got, out  # 舊資料沒有線別與分類，不可派
    assert "⚠ 有空位可派" not in out and "升級 範圍沒有可派任務" in out, out
    unconf = sorted(ln.split()[2] for ln in out.splitlines() if ln.startswith("⚠ 契約未確認"))
    assert unconf == ["up.inherit", "up.pmeta"], out
    zero = run(*base, "--slots", "0")
    assert '⚠ 有空位可派' not in zero and not any(ln.startswith('  可派') for ln in zero.splitlines()), zero
    assert "可派" not in run("--jsonl", str(rj), "--now", NOW, "--slots", "5"), "沒設範圍不列"
    # 「!id」排除：up.parent 交給別的 session，自己與子任務都算範圍外
    ex = run("--jsonl", str(rj), "--now", NOW, "--scope-roots", "up !up.parent", "--busy", str(busy), "--slots", "5")
    got_ex = sorted(ln.split()[2] for ln in ex.splitlines() if ln.startswith("  可派"))
    assert not got_ex, ex
    # 補齊線別與分類後，恢復驗證可派順序與範圍排除。
    def ready(iid, sev):
        return r(iid, metadata={'contract_confirmed': iid + '@2026-10-17', 'lane': 'fix', 'sev': sev, 'urg': 2, 'cx': 'S'})
    rj.write_text(''.join(json.dumps(x) + '\n' for x in [ready('up.low', 1), ready('up.high', 4), ready('up.parent.1', 3)]))
    eligible = run(*base, '--slots', '3')
    ids = [ln.split()[2] for ln in eligible.splitlines() if ln.startswith('  可派')]
    assert ids == ['up.high', 'up.parent.1', 'up.low'], eligible
    excluded = run('--jsonl', str(rj), '--now', NOW, '--scope-roots', 'up !up.parent', '--slots', '3')
    ids = [ln.split()[2] for ln in excluded.splitlines() if ln.startswith('  可派')]
    assert ids == ['up.high', 'up.low'], excluded
    rj.write_text(json.dumps(r("up.wait2", labels=["waiting-lead"])) + "\n", encoding="utf-8")
    assert "升級 範圍沒有可派任務" in run(*base, "--slots", "3"), "範圍內沒任務要說一聲"
    # 專案欄位獨立提醒：不擋等人／可派等判斷，也不接受 state_ack。
    def project(id_, **kw):
        return {"id": id_, "title": id_, "status": "open", "issue_type": "task",
                "labels": ["proj:stack2", "agent-ready"],
                "metadata": {"milestone": "Bb/前", "origin": "欄位自測",
                             "contract_confirmed": id_ + "@2026-10-17"}, **kw}

    pj = Path(tmp, "project.jsonl")
    pissues = [
        project("p.ok"),
        project("p.routine", metadata={"milestone": "常態", "origin": "常態工作"}),
        project("p.project", labels=["agent-ready"]),
        project("p.milestone", metadata={"origin": "只有來由"}),
        project("p.origin", metadata={"milestone": "Bb/前"}),
        project("p.bad", metadata={"milestone": "Bb", "origin": "格式錯誤"}),
        project("p.all", labels=[], metadata={}),
        project("p.ack", labels=[], metadata={"state_ack": "2026-10-17:已確認"}),
        project("p.closed", status="closed", labels=[], metadata={}),
        project("p.gate", issue_type="gate", labels=[], metadata={}),
        project("other.out", labels=[], metadata={}),
        project("px.out", labels=[], metadata={}),
        project("p.excluded", labels=[], metadata={}),
        project("p.excluded.child", labels=[], metadata={}),
        project("p.wait", labels=["ready-for-human"], metadata={}),
        project("p.defer", labels=[], metadata={}, defer_until=FUTURE),
        project("p.running", labels=[], metadata={"wait_pane": "w1:p1"}),
        project("p.dispatch", labels=["agent-ready"], metadata={'milestone':'Bb/前', 'origin':'欄位自測', 'contract_confirmed':'p.dispatch@2026-10-17', 'lane':'fix', 'sev':2, 'urg':2, 'cx':'S'}),
        project("p.feature", issue_type="feature", labels=[], metadata={}),
        project("p.bug", issue_type="bug", labels=[], metadata={}),
        project("p.epic", issue_type="epic", labels=[], metadata={}),
    ]
    for n, milestone in enumerate(("DN-01a/內", "D′/後", "自訂節點/前")):
        pissues.append(project("p.valid%d" % n, metadata={"milestone": milestone, "origin": "合法節點"}))
    for n, milestone in enumerate(("", "Bb/旁", "/前", "Bb/前/後", "Bb/前\n", 7)):
        pissues.append(project("p.invalid%d" % n, metadata={"milestone": milestone, "origin": "非法節點"}))
    pj.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in pissues), encoding="utf-8")
    pbase = ("--jsonl", str(pj), "--now", NOW, "--scope-roots", "p !p.excluded", "--agents", str(a))
    out = run(*pbase, "--slots", "1")
    plines = [ln for ln in out.splitlines() if ln.startswith("⚠ 缺專案欄位")]
    got = {ln[16:].split()[0]: ln for ln in plines}
    expected = {"p.project": ["proj:"], "p.milestone": ["milestone"], "p.origin": ["origin"],
                "p.bad": ["milestone（格式錯誤）"], "p.all": ["proj:", "milestone", "origin"],
                "p.ack": ["proj:", "milestone", "origin"], "p.wait": ["proj:", "milestone", "origin"],
                "p.defer": ["proj:", "milestone", "origin"], "p.running": ["proj:", "milestone", "origin"],
                "p.dispatch": ["proj:"], "p.feature": ["proj:", "milestone", "origin"],
                "p.bug": ["proj:", "milestone", "origin"],
                "p.epic": ["proj:", "milestone", "origin"]}
    expected.update({"p.invalid%d" % n: ["milestone" if n == 0 else "milestone（格式錯誤）"] for n in range(6)})
    assert set(got) == set(expected) and len(plines) == len(expected), (got, expected, out)
    hint = "補現有任務：bd update <id> --add-label proj:… --set-metadata milestone=… --set-metadata origin=…"
    for iid, missing in expected.items():
        why = got[iid].split("缺：", 1)[1].split("；", 1)[0]
        assert why.split("、") == missing and hint in got[iid], got[iid]
    assert any(ln.startswith("⚠ 等使用者") and " p.wait " in ln for ln in out.splitlines()), out
    assert any(ln.startswith("  可派") and " p.dispatch " in ln for ln in out.splitlines()), out
    assert "⚠ 缺專案欄位" not in run("--jsonl", str(pj), "--now", NOW), "沒設範圍不檢查"
    digest = run(*pbase, "--digest")
    assert "⚠ 缺專案欄位" not in digest, digest

    # 截止前 24 小時的延後提醒不受 scope、state_ack、等待閘門或目前時間隱藏。
    def deadline(id_, **kw):
        return project(id_, **{"due_at": "2026-10-18T12:00:00Z",
                               "defer_until": "2026-10-17T12:00:01Z", **kw})

    dj = Path(tmp, "deadline.jsonl")
    dissues = [
        deadline("d.late"),
        deadline("d.equal", defer_until="2026-10-17T12:00:00Z"),
        deadline("d.early", defer_until="2026-10-17T11:59:59Z"),
        deadline("d.at-due", defer_until="2026-10-18T12:00:00Z"),
        deadline("d.after-due", defer_until="2026-10-18T12:00:01Z"),
        deadline("d.ack", metadata={"state_ack": "2026-10-17:已確認"}),
        deadline("d.wait", labels=["waiting-lead"], metadata={"wait_pane": "w1:p1"}),
        deadline("d.human", labels=["ready-for-human"]),
        deadline("d.running", metadata={"wait_pane": "w1:p1"}),
        deadline("d.tz-equal", defer_until="2026-10-17T20:00:00+08:00"),
        deadline("d.tz-late", defer_until="2026-10-17T20:00:01+08:00"),
        deadline("d.naive", defer_until="2026-10-17T12:00:01"),
        deadline("d.no-due", due_at=None),
        deadline("d.no-defer", defer_until=None),
        deadline("d.closed", status="closed"),
        deadline("other.deadline"),
    ]
    dj.write_text("".join(json.dumps(i) + "\n" for i in dissues), encoding="utf-8")
    dbase = ("--jsonl", str(dj), "--agents", str(a))
    expected = {"d.late", "d.at-due", "d.after-due", "d.ack", "d.wait", "d.human", "d.running",
                "d.tz-late", "d.naive", "other.deadline"}
    for now in (NOW, "2026-10-19T12:00:00Z"):
        out = run(*dbase, "--now", now, "--scope-roots", "d")
        dlines = [ln for ln in out.splitlines() if ln.startswith("⚠ 截止前延後")]
        assert {ln[16:].split()[0] for ln in dlines} == expected and len(dlines) == len(expected), out
        assert all("最晚完成" in ln and "截止前 24 小時" in ln for ln in dlines), dlines
    assert sum(ln.startswith("⚠ 截止前延後") for ln in run(*dbase, "--now", NOW).splitlines()) == len(expected)
    assert run(*dbase, "--now", NOW, "--digest").count("⚠ 截止前延後") == len(expected)
    # 每日清單置頂「重要且卡住」：自己的 P0／P1 延後已過、deferred 沒日期、期限已過；P2、closed、範圍外不列。
    def top(id_, **kw):
        return {"id": id_, "title": id_, "status": "open", "priority": 1, "updated_at": "2026-10-10T00:00:00Z", **kw}

    tj = Path(tmp, "top.jsonl")
    tissues = [
        top("t.defer", defer_until=PAST), top("t.nodate", status="deferred", priority=0),
        top("t.due", due_at="2026-10-17T00:00:00Z", updated_at="2026-10-01T00:00:00Z"),
        top("t.p2", priority=2, defer_until=PAST), top("t.closed", status="closed", defer_until=PAST),
        top("t.future", defer_until=FUTURE), top("t.plain"), top("x.out", defer_until=PAST),
    ]
    tj.write_text("".join(json.dumps(i) + "\n" for i in tissues), encoding="utf-8")
    tbase = ("--jsonl", str(tj), "--now", NOW, "--scope-roots", "t", "--digest")
    section = run(*tbase).split("## 重要且卡住", 1)[1].split("\n## ", 1)[0]
    tops = [ln.split("`")[1] for ln in section.splitlines() if ln.startswith("- ") and "`" in ln]
    assert tops == ["t.nodate", "t.due", "t.defer"], section          # P0 先；同級舊的先
    assert section.startswith("（3）") and "P0 `t.nodate`" in section and "延後沒有日期" in section, section
    assert "延後到 " + PAST + " 已過" in section and "期限 2026-10-17T00:00:00Z 已過" in section, section
    assert run(*tbase).index("## 重要且卡住") < run(*tbase).index("## 今天要做"), "置頂"
    capped = subprocess.run([sys.executable, str(TOOL), *tbase], capture_output=True, text=True,
                            env={**os.environ, "FALLBACK_TOP_LIMIT": "2"}).stdout
    cap = capped.split("## 重要且卡住", 1)[1].split("\n## ", 1)[0]
    assert cap.startswith("（3）") and "`t.defer`" not in cap and "- 另有 1 件，見下面各段" in cap, cap
    tj.write_text(json.dumps(top("t.p2", priority=2)) + "\n", encoding="utf-8")
    assert "## 重要且卡住（0）\n\n- （沒有）" in run(*tbase), "沒有要寫沒有"
print("OK")
