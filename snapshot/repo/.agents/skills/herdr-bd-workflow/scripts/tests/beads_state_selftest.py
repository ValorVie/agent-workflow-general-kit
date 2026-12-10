"""beads_waiting.py 狀態機自測：第 1～4 條新檢查、gate_when、state_ack、每日清單。
夾具重現 2026-10-17 漏掉的 7 件當時的匯出檔形狀（id 用假的），加上不該列的正常任務。
不碰真的 .beads；merged: 條件用暫存 git repo。
執行：uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/beads_state_selftest.py
"""
import json
import importlib
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

TOOL = Path(__file__).resolve().parents[1] / "beads_waiting.py"
NOW = "2026-10-17T23:40:00+08:00"
PAST, SOON, LATER, TOMORROW, FAR = ("2026-10-17T16:30:00+08:00", "2026-10-17T23:50:00+08:00", "2026-10-18T04:00:00Z",
                                    "2026-10-18T10:00:00+08:00", "2026-11-01T09:00:00+08:00")
R = "up"  # 範圍根任務

sys.path.insert(0, str(TOOL.parent))
waiting = importlib.import_module("beads_waiting")
ctx = SimpleNamespace(pane_beads=[], pane_status={"w1:p1": "working"})
waiting_issue = {"id": "up.wait", "labels": ["waiting-lead"], "metadata": {"wait_pane": "w1:p1"}}
assert not waiting.is_running(waiting_issue, ctx), "等別人的 pane 不代表這件在跑"
ctx.pane_beads = [("w1:p1", "up.wait")]
assert waiting.is_running(waiting_issue, ctx), "自己的 pane 在跑仍要認得"


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)
    assert p.returncode == 0 and "Traceback" not in p.stderr, p.stderr
    return p.stdout


def flags(out):
    return {ln[16:].split()[0]: ln[:16].strip() for ln in out.splitlines()
            if ln.startswith("⚠") and not ln.startswith("⚠ 匯出檔壞行")}


def c(text, at="2026-10-17T12:00:00Z"):
    return {"text": text, "created_at": at}


def t(id_, status="open", labels=(), comments=(), **kw):
    metadata = {"milestone": "常態", "origin": "狀態機自測", **(kw.pop("metadata", None) or {})}
    return {"id": id_, "title": id_, "status": status, "issue_type": "task", "labels": ["proj:agents", *labels],
            "metadata": metadata, "comments": list(comments), "created_at": "2026-10-10T00:00:00Z", **kw}


def dep(target, kind="blocks"):
    return {"depends_on_id": target, "type": kind}


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    repo = tmp / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "master")
    git(repo, "commit", "-q", "--allow-empty", "-m", "a")
    merged = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "side")
    git(repo, "commit", "-q", "--allow-empty", "-m", "b")
    unmerged = git(repo, "rev-parse", "HEAD")
    report = tmp / "rebase-report.md"
    report.write_text("x")
    gate = lambda id_, cond=None, **kw: {"id": id_, "title": "里程碑", "status": "open", "issue_type": "gate",
                                         "due_at": LATER, "metadata": {"gate_when": cond} if cond else None, **kw}
    WL = ("agent-ready", "waiting-lead")
    issues = [
        t(R, issue_type="epic"),
        # --- 10/17 漏掉的 7 件 ---
        gate("g-4n9d", "file:" + str(report)),                                  # 報告檔已存在 → 條件成立
        gate("g-mqm1", "merged:%s@master" % merged),                            # 被審 commit 已併入 → 條件成立
        t(R + ".34", "in_progress", WL, [c("觸發條件：mqm1 複審完、w4:p1H 停手")],  # 等 mqm1＋已停 pane → 浮出
          dependencies=[dep("g-mqm1")], metadata={"wait_pane": "w1:p6"}),
        t(R + ".34.1", "deferred", ["ready-for-human"], defer_until=FAR),        # 讓 .34 成為總覽型
        t(R + ".27", "in_progress", WL, [c("觸發條件：Lead 讀完 rebase 報告")], dependencies=[dep("g-4n9d")]),
        t(R + ".35.1", "closed", ["agent-ready"], [c("Lead 21:1x：10/19 使用者套用第 0 項的時候把這個測試目錄一起列進去，"
                                                      "本輪 fy65 驗證以 b6b8 進行。", "2026-10-17T12:12:35Z")],
          closed_at="2026-10-17T09:15:33Z", dependencies=[dep(R + ".35", "parent-child")],
          close_reason="第1-6步完成；已批准的例外與還不知道原因的項目均保留，下一步由Lead做M70。"),
        {"id": "g-fy65", "title": "里程碑", "status": "closed", "issue_type": "gate",  # 結案後才建的里程碑卡：不算後續
         "created_at": "2026-10-17T11:02:34Z"},
        t(R + ".35.9", "closed", [], [c("側邊代理提醒：某個流程被導回上一頁一次，"
                                        "單跑 6 次沒重現，根因仍未知，M70 P1 再看。", "2026-10-17T09:20:00Z")],
          closed_at="2026-10-17T09:30:00Z", close_reason="十案測試完成"),
        t(R + ".28.3", "in_progress", ("agent-ready", "waiting-lead"),              # SMTP：寫交使用者決定卻是 waiting-lead
          [c("Lead 10/17：第三段（另一項單獨的驗證）暫停。…SMTP 是否另驗交使用者決定。煙霧測試改成重跑到完成（w4:p1R）。",
             "2026-10-17T12:39:58Z")], metadata={"wait_pane": "w1:p5", "contract_confirmed": R + ".28.3@2026-10-17"}),
        t(R + ".c14", "open", ["stack2"], [c("現場修改查核：有 31 行排程還用舊版執行。", "2026-10-16T21:30:16Z")],
          dependencies=[dep("done-1")]),                                          # 沒標籤沒延後 → 狀態不明
        t(R + ".c15", "open", ["stack2"], [c("Lead 唯讀比對（P0，擋第二個時段）：只差兩檔。", "2026-10-16T20:57:30Z")]),
        t("done-1", "closed", closed_at="2026-09-01T00:00:00Z"),
        # --- 不該列的正常任務 ---
        t(R + ".run", "in_progress"),                                            # panes.tsv 登記、pane working → 在跑
        t(R + ".wait", "in_progress", WL, [c("觸發條件：M70 跑完")], dependencies=[dep("g-open")]),
        gate("g-open"),                                                          # 沒寫條件、未到預計 → 不列
        gate("g-nofile", "file:" + str(tmp / "missing.md")),                     # 條件未成立 → 不列
        gate("g-side", "merged:%s@master" % unmerged),                           # 沒併入 → 不列
        t(R + ".later", "deferred", [], defer_until=FAR),                         # 延後未到 → 不列
        t(R + ".ok", "open", ["agent-ready"], metadata={"contract_confirmed": R + ".ok@2026-10-17"}),  # 可派
        t(R + ".parent", "open"), t(R + ".parent.1", "open", ["waiting-lead"], [c("觸發條件：x")], defer_until=FAR),
        t(R + ".decl", "in_progress", WL, [c("觸發條件：M70 解除後 Lead 擬診斷契約交使用者確認。")],
          dependencies=[dep("g-open")]),                                         # 宣告等主控，使用者是之後的步驟
        t(R + ".asklater", "deferred", [], [c("10/20 一起問使用者決定窗的日期")], defer_until=FAR),
        t(R + ".acked", "open", [], metadata={"state_ack": "2026-10-17:使用者定不設到期"}),  # 狀態不明不接受 ack → 照列
        t(R + ".ack-old", "open", ["agent-ready"], [c("交件，等 Lead 終審", "2026-10-17T15:00:00Z")],
          metadata={"contract_confirmed": R + ".ack-old@2026-10-17", "state_ack": "2026-10-17T23:30:理由"}),
        t(R + ".cond-wait", "in_progress", ["waiting-lead"], [c("觸發條件：報告出來")],
          metadata={"gate_when": "file:" + str(tmp / "missing.md")}),              # 自己的條件未成立 → 不列
        t(R + ".dfrom", "closed", [], [c("下一步：補文件")], closed_at="2026-10-17T10:00:00Z"),
        t("new-1", "open", ["agent-ready"], dependencies=[dep(R + ".dfrom", "discovered-from")]),  # 指回來的後續
        t(R + ".named", "closed", [], [c("後續：new-1 接手")], closed_at="2026-10-17T10:00:00Z"),  # 留言寫了後續 id
        t(R + ".old", "closed", [], [c("下一步：補文件")], closed_at="2026-10-05T10:00:00Z"),   # 超過 7 天
        t(R + ".plain", "closed", [], [c("完成，全部通過")], closed_at="2026-10-17T10:00:00Z"),
        t(R + ".cack", "closed", [], [c("下一步：補文件", "2026-10-17T09:00:00Z")], closed_at="2026-10-17T10:00:00Z",
          metadata={"state_ack": "2026-10-17:不用後續"}),
        t("other.x", "open"),                                                    # 範圍外 → 不做狀態檢查
        # --- 其他該列的 ---
        t(R + ".dd", "deferred", ["agent-ready"], metadata={"contract_confirmed": R + ".dd@2026-10-17"}),  # 沒日期
        t(R + ".inh", "open", ["agent-ready"], dependencies=[dep(R + ".wait")]),    # 繼承標籤、被擋（不是可派）
        t(R + ".handed", "open", [], [c("交件，等 Lead 終審", "2026-10-10T00:00:00Z")]),  # 等 Lead 卻沒標籤
        t(R + ".ask", "open", [], [c("保留或退役兩條路徑等使用者決定。")]),
        t(R + ".ack-new", "open", [], [c("交件，等 Lead 終審", "2026-10-17T15:00:00Z")],
          metadata={"state_ack": "2026-10-16:舊的"}),                             # ack 比留言舊 → 照列
        t(R + ".parentonly", "closed", [], [c("下一步見 up.parent")], closed_at="2026-10-17T10:00:00Z",
          dependencies=[dep(R + ".parent", "parent-child")]),
        t(R + ".cond-met", "in_progress", ["waiting-lead"], [c("觸發條件：報告出來")],
          metadata={"gate_when": "file:" + str(report)}),
        gate("g-bad1", "merged:xyz@master"), gate("g-bad2", "file:relative.md"), gate("g-bad3", "soon:1"),
        gate("g-bad4", "merged:%s@master" % ("0" * 40)),
        {"id": R + ".broken", "status": "open", "dependencies": "oops", "comments": "x"},  # 壞欄位不能讓整段消失
        t(R + ".badack", "open", [], metadata={"state_ack": "2026-02-30:日期不存在"}),  # 壞 ack 不能默默消掉
        t(R + ".futack", "open", ["agent-ready"], [c("交件，等 Lead 終審", "2026-10-17T15:00:00Z")],  # 未來日期 ack
          metadata={"contract_confirmed": R + ".futack@2026-10-17", "state_ack": "2099-01-01:永久靜音"}),
        t(R + ".cfut", "closed", [], [c("下一步：補文件")], closed_at="2026-10-17T10:00:00Z",
          metadata={"state_ack": "2026-10-18T09:00:理由"}),                      # 結案的未來 ack 也不生效
        # 在跑優先（R1，不限範圍）：在跑的不列到期重看、沒標籤；給使用者的照列
        t("o.run-due", "in_progress", defer_until=PAST),                          # panes.tsv 在跑 → 不列
        t("o.due", "in_progress", defer_until=PAST),                              # 沒在跑 → 到期重看
        t("o.run-nolabel", "in_progress", comments=[c("交件，等 Lead 放行")]),     # 在跑 → 不列沒標籤
        t("o.nolabel", "in_progress", comments=[c("交件，等 Lead 放行")]),         # 沒在跑 → 沒標籤
        t("o.run-ask", "deferred", ["ready-for-human"], defer_until=PAST),       # 在跑也照列到期再問
    ]
    want = {
        "g-4n9d": "⚠ 閘門條件已成立", "g-mqm1": "⚠ 閘門條件已成立", R + ".34": "⚠ 等Lead 已觸發",
        R + ".27": "⚠ 等Lead 已觸發", R + ".c14": "⚠ 狀態不明", R + ".c15": "⚠ 狀態不明",
        R + ".dd": "⚠ 狀態不明", R + ".inh": "⚠ 狀態不明", R + ".handed": "⚠ 狀態不明",
        R + ".ask": "⚠ 狀態不明", R + ".ack-new": "⚠ 狀態不明", R + ".badack": "⚠ 狀態不明",
        R + ".cond-met": "⚠ 等Lead 已觸發", "g-bad1": "⚠ 解析失敗", "g-bad2": "⚠ 解析失敗",
        "g-bad3": "⚠ 解析失敗", "g-bad4": "⚠ 解析失敗", R + ".broken": "⚠ 解析失敗",
        R + ".acked": "⚠ 狀態不明", "o.due": "⚠ 到期重看", "o.run-ask": "⚠ 到期再問",
    }
    agents = {"result": {"agents": [{"pane_id": "w1:p1", "agent_status": "working"},
                                    {"pane_id": "w1:p2", "agent_status": "working"},
                                    {"pane_id": "w1:p3", "agent_status": "blocked"},
                                    {"pane_id": "w1:p4", "agent_status": "working"},
                                    {"pane_id": "w1:p5", "agent_status": "working"},
                                    {"pane_id": "w1:p6", "agent_status": "done"}]}}
    j, a, busy = tmp / "i.jsonl", tmp / "a.json", tmp / "panes.tsv"
    j.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in issues) + "[1]\n", encoding="utf-8")
    a.write_text(json.dumps(agents), encoding="utf-8")
    busy.write_text("# pane\tsave\tbead\nw1:p1\tx.log\t%s.run\nw1:p2\tx\to.run-due\nw1:p3\tx\to.run-nolabel\n"
                    "w1:p4\tx\to.run-ask\n" % R, encoding="utf-8")
    base = ["--jsonl", str(j), "--agents", str(a), "--now", NOW, "--scope-roots", R, "--busy", str(busy), "--repo", str(repo)]
    out = run(*base)
    got = flags(out)
    assert got == want, ("\n多列：%s\n漏列：%s" % (sorted(set(got.items()) - set(want.items())),
                                               sorted(set(want.items()) - set(got.items()))), out)
    assert "⚠ 匯出檔壞行" in out, out                                          # 不是物件的一行
    line = lambda key: next(ln for ln in out.splitlines() if f" {key} " in ln)
    assert "g-mqm1 條件已成立" in line(R + ".34"), line(R + ".34")             # 等它的任務說明是哪張卡
    assert "deferred 沒有重看日期" in line(R + ".dd") and "沒有自己 id 的確認紀錄" in line(R + ".inh")
    assert "沒有 waiting-lead" in line(R + ".c14")
    assert "git 查不到" in line("g-bad4") and "絕對路徑" in line("g-bad2")
    assert any(ln.startswith("略過") and "在跑，略過到期重看" in ln for ln in run(*base, "--all").splitlines()), "--all 說明在跑"
    # 讀不到 Herdr：登記在 panes.tsv 的當在跑（不誤報），pane 閘門照舊不開
    out = run(*[x for x in base if x not in ("--agents", str(a))])
    got = flags(out)
    assert R + ".run" not in got and R + ".34" not in got, out
    # 沒設範圍：第 1、3、4 條都不做，閘門條件照做
    got = flags(run("--jsonl", str(j), "--agents", str(a), "--now", NOW, "--repo", str(repo)))
    assert not {k for k, v in got.items() if v in ("⚠ 狀態不明", "⚠ 留言與標籤不符", "⚠ 結案留下一步")}, got
    assert got["g-4n9d"] == "⚠ 閘門條件已成立", got
    # 每日清單：今天要做（主控欠的 ⚠、今天稍後到期）、在等使用者、明天到期；使用者延後的不提
    dj = tmp / "d.jsonl"
    dj.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in [
        gate("g-4n9d", "file:" + str(report)),
        t("h-now", "open", ["ready-for-human"], [c("要使用者：選 a 或 b")]),
        t("h-due", "deferred", ["ready-for-human"], defer_until="2026-10-17T09:00:00+08:00"),  # 到期再問
        t("h-far", "deferred", ["ready-for-human"], defer_until=FAR),
        t("h-tmr", "deferred", ["ready-for-human"], defer_until=TOMORROW),
        t("w-soon", "in_progress", ["waiting-lead"], [c("觸發條件：23:50")], defer_until=SOON),
        t("d-tmr", "deferred", [], defer_until=TOMORROW),
        t("o-late", "open", [], due_at="2026-10-17T00:00:00Z"),
        t(R + ".in", "deferred", [], defer_until=TOMORROW, dependencies=[dep("g-tm")]),  # 範圍內
        gate("g-tm", due_at=TOMORROW),                                             # 擋範圍內任務的卡不算範圍外
        t("ack-new", "closed", [], metadata={"state_ack": "2026-10-16:不用後續"}, closed_at="2026-10-16T00:00:00Z"),
        t("ack-old", "closed", [], metadata={"state_ack": "2026-10-01:太舊"}, closed_at="2026-10-01T00:00:00Z"),
        t("ack-fut", "open", [], metadata={"state_ack": "2099-01-01:未來"}),
    ]) + "{壞行\n", encoding="utf-8")
    ddir = tmp / "digest"
    out = run("--jsonl", str(dj), "--now", NOW, "--repo", str(repo), "--digest", "--digest-dir", str(ddir))
    f = ddir / "digest-20261017-2340.md"
    text = f.read_text(encoding="utf-8")
    assert text in out and stat.S_IMODE(f.stat().st_mode) == 0o664, (out, oct(f.stat().st_mode))
    sec = {s.split("\n", 1)[0].split("（")[0]: s for s in text.split("\n## ")[1:]}
    assert set(sec) == {"非使用者搬動", "各線順序", "重要且卡住", "今天要做", "在等使用者", "明天到期"}, sec.keys()
    assert "g-4n9d" in sec["今天要做"] and "23:50 `w-soon`" in sec["今天要做"] and "匯出檔壞行" in sec["今天要做"], text
    assert all(k in sec["在等使用者"] for k in ("h-now", "h-due", "o-late")), text
    assert "`h-tmr`" in sec["明天到期"] and "`d-tmr`" in sec["明天到期"] and "10/18 10:00" in sec["明天到期"], text
    assert "h-far" not in text and "h-now" not in sec["今天要做"], text
    assert "⚠ 等使用者" not in run("--jsonl", str(dj), "--now", NOW, "--digest").split("## 在等使用者")[0]
    assert "範圍外" not in text, "沒設範圍不標"
    scoped = run("--jsonl", str(dj), "--now", NOW, "--digest", "--scope-roots", R)
    far = lambda key: next(ln for ln in scoped.splitlines() if f"`{key}`" in ln).endswith("（範圍外，只提醒）")
    assert far("d-tmr") and far("h-now") and not far(R + ".in") and not far("g-tm"), scoped

print("OK")
