"""beads_waiting.py 接上 task-order.py 之後的行為：排隊中、延後沒寫理由、照順序派、每日清單第一段。
設計：docs/records/acme-arch-zjoxa/design-task-order-r1.md。不碰真的 .beads。
執行：uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/task_order_waiting_selftest.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "beads_waiting.py"
NOW = "2026-12-04T12:00:00+08:00"
FAR = "2026-12-20T09:00:00+08:00"


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)
    assert p.returncode == 0 and "Traceback" not in p.stderr, p.stderr
    return p.stdout


def t(id_, status="open", labels=(), comments=(), sev=None, urg=None, **kw):
    meta = {"milestone": "常態", "origin": kw.pop("origin", "自測"), **(kw.pop("metadata", None) or {})}
    if sev:
        meta.update(sev=str(sev), urg=str(urg), cx="S", lane='fix', cls_at="2026-12-04T00:00:00Z")
    return {"id": id_, "title": id_, "status": status, "issue_type": "task", "labels": ["proj:agents", *labels], "metadata": meta,
            "comments": [dict(zip(("text", "created_at"), c if isinstance(c, tuple) else (c, "2026-12-03T00:00:00Z"))) for c in comments],
            "created_at": "2026-12-01T00:00:00Z", **kw}


def flags(out):
    return {ln[16:].split()[0]: ln for ln in out.splitlines() if ln.startswith("⚠")}


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    ok = {"contract_confirmed": None}
    issues = [
        t("up.queued", sev=2, urg=2),                                      # 分類過、沒標籤 → 排隊中，不列
        t("up.held", sev=2, urg=2, dependencies=[{"depends_on_id": "up.queued", "type": "blocks"}]),  # 被擋著也算排隊中
        t("up.handed", sev=2, urg=2, comments=["交件，等 Lead 終審"]),      # 留言寫著在等人 → 照列，要補標籤
        # 審查 r2 F01：工作流規定的「觸發條件：…」也是在等人。最後一則照時間挑，不照清單裡的位置。
        # 留言刻意不含「交件」「等主控」這些原本就認得的字，只靠「觸發條件」。
        t("up.trig", sev=2, urg=2, comments=[("觸發條件：PR 合併後做完讀回", "2026-12-03T05:00:00Z"), ("開工", "2026-12-02T00:00:00Z")]),
        t("up.trigold", sev=2, urg=2, comments=[("已合併，照順序排", "2026-12-03T05:00:00Z"), ("觸發條件：PR 合併後做完讀回", "2026-12-02T00:00:00Z")]),
        t("up.raw"),                                                       # 沒分類 → 照列
        t("up.later", "deferred", defer_until=FAR),                        # 延後沒寫理由 → 算進那一行
        t("up.window", "deferred", defer_until=FAR, metadata={"wait_reason": "prod-window"}),   # 有理由 → 不算
        t("up.lo", labels=["agent-ready"], sev=1, urg=1, priority=0, metadata={"contract_confirmed": "up.lo@2026-12-04"}),
        t("up.hi", labels=["agent-ready"], sev=4, urg=3, priority=3, metadata={"contract_confirmed": "up.hi@2026-12-04", "order_moved_at":"2026-12-04T00:00:00Z", "order_moved_by":"主控", "order_reason":"調整"}),
        t("up.nocls", labels=["agent-ready"], priority=0, metadata={"contract_confirmed": "up.nocls@2026-12-04"}),
        t("up.asked", sev=1, urg=3, origin="使用者 12/01 要的", created_at="2026-11-01T00:00:00Z"),
        # 審查 r2 F02：沒分類、明天到期的 P3 會排進到期保底；可派的順序與還沒分類的件數不能因此變。
        t("up.p0", labels=["agent-ready"], priority=0, metadata={"contract_confirmed": "up.p0@2026-12-04"}),
        t("up.p3due", labels=["agent-ready"], priority=3, due_at="2026-12-05T09:00:00+08:00", metadata={"contract_confirmed": "up.p3due@2026-12-04", "due_source": "自測"}),
    ]
    j = tmp / "i.jsonl"
    j.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in issues), encoding="utf-8")
    base = ("--jsonl", str(j), "--now", NOW, "--scope-roots", "up", "--scope-name", "自測")
    out = run(*base, "--slots", "3")
    got = flags(out)
    assert "up.queued" not in got and "up.held" not in got and "up.asked" not in got and "up.trigold" not in got, out
    assert "狀態不明" in got["up.handed"] and "補標籤" in got["up.handed"], out
    assert "狀態不明" in got["up.trig"] and "補標籤" in got["up.trig"], out
    assert "狀態不明" in got["up.raw"] and "填三個分類" not in out, out     # 提示文字和接上順序之前相同
    assert "延後沒寫理由       1 件" in out, out
    lane_line = next(ln for ln in out.splitlines() if ln.startswith('  fix 還能開'))
    assert 'up.hi' in lane_line and 'up.lo' not in lane_line and 'up.nocls' not in lane_line, lane_line
    assert "照順序派" in out and "bd defer 暫不做" not in out, out
    # 每日清單：有分類才列第一段，照名次；列出來由是使用者的與還沒分類的件數
    d = run(*base, "--digest", "--digest-dir", str(tmp / "d"))
    sec = d.split("## 各線順序", 1)[1].split("\n## ", 1)[0]
    ids = [ln.split("`")[1] for ln in sec.splitlines() if ln.startswith("- ")]
    # 清單照名次列：到期保底那一件在最前面，這是顯示，不影響上面可派的順序
    assert ids[0] == "up.hi" and "up.raw" not in ids and len(ids) == 5, ids
    assert ids.index('up.hi') < ids.index('up.queued'), ids
    # 還沒分類的有 6 件：up.raw、up.later、up.window、up.nocls、up.p0，加上排進到期保底的 up.p3due
    assert "`up.asked`（2026-11-01 開）" in sec and "到期保底但沒分類：up.p3due" in sec, sec
    assert '還沒分類 6 件。' in sec, sec
    assert d.index('## 非使用者搬動') < d.index('立刻：') < d.index('## 各線順序'), d
    assert 'up.hi 主控：調整' in d.split('立刻：', 1)[0], d
    assert d.index("## 各線順序") < d.index("## 重要且卡住"), "放在最前面"
    urgent = t('up.urgent', sev=2, urg=2, labels=['agent-ready'], metadata={'contract_confirmed':'up.urgent@2026-12-04', 'now':'1：事故'})
    due = t('up.due', sev=2, urg=2, labels=['agent-ready'], due_at='2026-12-04T10:00:00+08:00', metadata={'contract_confirmed':'up.due@2026-12-04', 'due_source':'承諾'})
    empty_slots = tmp / 'zero.jsonl'
    empty_slots.write_text(''.join(json.dumps(i, ensure_ascii=False) + '\n' for i in [urgent, due]))
    zero = run('--jsonl', str(empty_slots), '--now', NOW, '--scope-roots', 'up', '--slots', '0')
    assert 'up.urgent' in zero and 'up.due' in zero, zero
    legacy = t('up.legacy', sev=2, urg=2, metadata={'now':'4：點名', 'now_at':'2026-12-04T09:00:00+08:00'})
    legacy_file = tmp / 'legacy.jsonl'
    legacy_file.write_text(json.dumps(legacy, ensure_ascii=False) + '\n')
    legacy_digest = run('--jsonl', str(legacy_file), '--now', NOW, '--scope-roots', 'up', '--digest')
    assert 'up.legacy' in legacy_digest and '到期 2026-12-04 23:59' in legacy_digest, legacy_digest
    # 沒有任何任務分類時不列這一段
    j2 = tmp / "n.jsonl"
    j2.write_text(json.dumps(t("up.raw")) + "\n", encoding="utf-8")
    assert "還沒分類 1 件" in run("--jsonl", str(j2), "--now", NOW, "--scope-roots", "up", "--digest", "--digest-dir", str(tmp / "d2"))
print("OK")
