"""memory-index-guard 自測：uv run --python 3.14 --no-project python .claude/hooks/test_memory_index_guard.py
只把 hook JSON 餵給守門程式，不呼叫任何工具。索引與記憶檔建在暫存目錄，跑完就刪；不碰真的記憶目錄。"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).with_name("memory-index-guard.py")
H60 = "六" * 60
H61 = "六" * 61
LEGACY = "舊" * 80
LEGACY_LINE = "- [舊的長條目](legacy.md) — " + LEGACY
INDEX_TEXT = "\n".join([
    "# Memory Index",
    "",
    "- [甲](a.md) — 短的提示語",
    "- [乙](b.md) — 第二則 ｜ [丙](c.md) — 同一行的第二則",
    LEGACY_LINE,
    "",
])
passed = 0


def run(event, env=None):
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event),
                          capture_output=True, text=True, timeout=10, env=os.environ | (env or {}))
    assert proc.returncode == 0 and not proc.stderr, proc.stderr  # 守門程式出錯會寫 stderr 再放行，不能當成通過
    return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else None


def ok(name, cond):
    global passed
    assert cond, name
    passed += 1


def denied(out):
    return bool(out) and out.get("permissionDecision") == "deny"


def allowed(out):
    return not out or "permissionDecision" not in out


def ctx(out):
    return (out or {}).get("additionalContext", "")


def edit(path, old, new, **extra):
    return {"tool_name": "Edit", "tool_input": {"file_path": str(path), "old_string": old, "new_string": new} | extra}


def write(path, content):
    return {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": content}}


with tempfile.TemporaryDirectory() as tmp:
    mem = Path(tmp) / ".claude" / "projects" / "demo" / "memory"
    mem.mkdir(parents=True)
    index = mem / "MEMORY.md"
    index.write_text(INDEX_TEXT, encoding="utf-8")
    for name, front in (("a.md", "---\nname: a\nmetadata:\n  type: project\n  expires: 2026-01-01\n---\n內文"),
                        ("b.md", "---\nname: b\nmetadata:\n  expires: 2099-12-31\n---\n內文"),
                        ("c.md", "沒有 frontmatter，內文剛好寫到 expires: 2020-01-01"),
                        ("d.md", "---\nname: d\ndescription: 專案 --- 提醒\nexpires: 2000-01-01\n---\n內文"),
                        ("legacy.md", "---\nname: legacy\n---\n內文\n\nexpires: 2020-01-01 寫在內文不算")):
        (mem / name).write_text(front, encoding="utf-8")
    tail = LEGACY_LINE

    # 新增條目
    out = run(edit(index, tail, tail + "\n- [新的](new.md) — " + H60))
    ok("60 字的新條目放行", out is not None and "permissionDecision" not in out)
    ok("新增時提醒分清楚筆記還是規則", "新增 1 則（新的）" in out["additionalContext"] and "lookup-index.md" in out["additionalContext"])
    ok("輸出標明事件", out["hookEventName"] == "PreToolUse")
    out = run(edit(index, tail, tail + "\n- [新的](new.md) — " + H61))
    ok("61 字的新條目擋下", out["permissionDecision"] == "deny")
    ok("理由寫出是哪一則與字數", "新的（61 字）" in out["permissionDecisionReason"] and "上限 60 字" in out["permissionDecisionReason"])
    ok("理由提到規範文件與第二層清單", "規範文件" in out["permissionDecisionReason"] and "lookup-index.md" in out["permissionDecisionReason"])
    ok("提示語頭尾的空白不算字數", allowed(run(edit(index, tail, tail + "\n- [新的](new.md) —   " + H60 + "  "))))

    # 改既有條目
    out = run(edit(index, "短的提示語", H61))
    ok("把既有條目加長到 61 字擋下", out["permissionDecision"] == "deny" and "甲（61 字）" in out["permissionDecisionReason"])
    out = run(edit(index, "短的提示語", H60))
    ok("把既有條目改成 60 字放行", "permissionDecision" not in out)
    out = run(edit(index, "— 第二則 ｜", "— 第二則改過 ｜"))
    ok("原本就超過的條目沒碰，不相干的修改放行", "permissionDecision" not in out)
    ok("沒有新增就不提新增", "新增" not in out["additionalContext"])
    out = run(edit(index, LEGACY, "舊" * 70))
    ok("原本超過的條目這次改了但還是超過，擋下", out["permissionDecision"] == "deny")
    out = run(edit(index, LEGACY, "舊" * 40))
    ok("原本超過的條目縮到上限內放行", "permissionDecision" not in out)
    out = run(edit(index, "同一行的第二則", H61))
    ok("同一行第二則超過也擋下", out["permissionDecision"] == "deny" and "丙（61 字）" in out["permissionDecisionReason"])
    ok("只改舊的長條目的標題、提示語不動，放行", allowed(run(edit(index, "[舊的長條目]", "[換了標題]"))))

    # Write 整份
    out = run(write(index, INDEX_TEXT + "- [新的](new.md) — " + H61 + "\n"))
    ok("Write 帶 61 字的新條目擋下", out["permissionDecision"] == "deny")
    out = run(write(index, INDEX_TEXT + "- [新的](new.md) — 短\n"))
    ok("Write 帶短的新條目放行並提醒", "permissionDecision" not in out and "新增 1 則" in out["additionalContext"])
    ok("原樣 Write 放行，80 字的舊條目沒碰", allowed(run(write(index, INDEX_TEXT))))
    fresh = mem.parent.parent / "other" / "memory" / "MEMORY.md"
    out = run(write(fresh, "- [第一則](x.md) — " + H61 + "\n"))
    ok("索引檔還不存在時 Write 超過也擋下", out["permissionDecision"] == "deny")

    # CRLF：工具送來的字串帶 CRLF 時，行尾的 \r 不算進提示語，也不讓沒改的舊條目變成「改過」
    crlf = INDEX_TEXT.replace("\n", "\r\n")
    index.write_bytes(crlf.encode("utf-8"))
    ok("CRLF 索引原樣 Write 放行", allowed(run(write(index, crlf))))
    ok("CRLF 的 60 字新條目放行", allowed(run(write(index, crlf + "- [新的](new.md) — " + H60 + "\r\n"))))
    out = run(write(index, crlf + "- [新的](new.md) — " + H61 + "\r\n"))
    ok("CRLF 的 61 字新條目擋下，字數照 61 算", denied(out) and "新的（61 字）" in out["permissionDecisionReason"])
    ok("CRLF 索引、old_string 帶 CRLF 跨行改到 61 字也擋下", denied(run(edit(index, "短的提示語\r\n- [乙]", H61 + "\r\n- [乙]"))))
    index.write_text(INDEX_TEXT, encoding="utf-8")

    # 同一個檔名出現不只一次、提示語裡有「 ｜ [」：每一則都看，提示語不會被切短
    out = run(write(index, INDEX_TEXT + "- [長的](dup.md) — " + H61 + "\n- [短的](dup.md) — 短\n"))
    ok("兩則連到同一檔、前一則 61 字，擋下", denied(out) and "長的（61 字）" in out["permissionDecisionReason"])
    index.write_text(INDEX_TEXT + "- [丁](dup.md) — 短一 ｜ [戊](dup.md) — 短二\n", encoding="utf-8")
    ok("同檔名的第一則改到 61 字、第二則不動，擋下", denied(run(edit(index, "短一", H61))))
    index.write_text(INDEX_TEXT, encoding="utf-8")
    out = run(write(index, INDEX_TEXT + "- [新的](new.md) — 短 ｜ [提示] " + H61 + "\n"))
    ok("「 ｜ [文字]」後面不是完整的一則，整段算同一則的字數", denied(out) and "新的（" in out["permissionDecisionReason"])
    ok("把 80 字的舊條目照抄成第二則，多出來的那則擋下", denied(run(write(index, INDEX_TEXT + LEGACY_LINE + "\n"))))
    empty_first = INDEX_TEXT + "- [空的](e.md) —  ｜ [後面](f.md) — "
    ok("前一則提示語是空的，後一則 60 字照樣放行", allowed(run(write(index, empty_first + H60 + "\n"))))
    out = run(write(index, empty_first + H61 + "\n"))
    ok("前一則提示語是空的，後一則 61 字擋下並指到後一則", denied(out) and "後面（61 字）" in out["permissionDecisionReason"])

    # Edit 算不出結果時交給工具自己報錯
    ok("old_string 找不到就放行", run(edit(index, "檔案裡沒有這一段", H61)) is None)
    ok("old_string 不只一處又沒 replace_all 就放行", run(edit(index, "](", H61 + "](")) is None)
    out = run(edit(index, "第二則", H61, replace_all=True))
    ok("replace_all 換出超過的也擋下", out["permissionDecision"] == "deny")

    # Edit 取代成空字串：工具會連後面緊接的換行一起刪（2026-12-08 實測），兩則黏成一行要擋下
    out = run(edit(index, " ｜ [丙](c.md) — 同一行的第二則", ""))
    ok("刪掉行尾的後半則、沒帶換行，兩行會黏在一起，擋下並說明", denied(out) and "換行" in out["permissionDecisionReason"])
    ok("同一個刪除把換行寫進兩邊就放行", allowed(run(edit(index, " ｜ [丙](c.md) — 同一行的第二則\n", "\n"))))
    ok("刪掉行中間的一段、後面不是換行，不受影響", allowed(run(edit(index, "短的", ""))))
    ok("整行連換行一起刪，不受影響", allowed(run(edit(index, "- [甲](a.md) — 短的提示語\n", ""))))
    index.write_text("- [x](x.md) — 一 尾\n- [y](y.md) — 二 尾\n- [z](z.md) — " + "三" * 50 + "\n", encoding="utf-8")
    ok("replace_all 的刪除同樣把後面有換行的幾處黏起來，擋下", denied(run(edit(index, " 尾", "", replace_all=True))))
    index.write_text(INDEX_TEXT, encoding="utf-8")

    # 不是記憶索引的不管
    ok("別的目錄的 MEMORY.md 不管", run(write(Path(tmp) / "docs" / "MEMORY.md", "- [x](x.md) — " + H61)) is None)
    ok("記憶目錄裡別的檔不管", run(write(mem / "lookup-index.md", "- [x](x.md) — " + H61)) is None)
    ok("別的工具不管", run({"tool_name": "Bash", "tool_input": {"command": "echo " + str(index)}}) is None)
    out = run(write(str(mem) + "/../memory/MEMORY.md", INDEX_TEXT + "- [新的](new.md) — " + H61 + "\n"))
    ok("路徑裡有 .. 也認得出是索引", out["permissionDecision"] == "deny")

    # 只提示的兩件事
    pad = "填" * (17500 - len(INDEX_TEXT))
    ok("寫入後剛好 17,500 字元不提示總量", "超過 17500" not in ctx(run(write(index, INDEX_TEXT + pad))))
    out = run(write(index, INDEX_TEXT + pad + "填"))
    ok("寫入後 17,501 字元只提示不擋", allowed(out) and "17501 字元，超過 17500" in ctx(out))
    out = run(edit(index, "— 第二則 ｜", "— 第二則改過 ｜"))
    ok("到期日已過的列出來", "甲（2026-01-01）" in out["additionalContext"])
    ok("還沒到期的、沒有 frontmatter 的、寫在內文的都不列", all(s not in out["additionalContext"] for s in ("乙", "丙", "舊的長條目", "2099", "2020")))
    out = run(edit(index, tail, tail + "\n- [丁](d.md) — 短"))
    ok("frontmatter 的值裡有 --- 也讀得到後面的到期日", "丁（2000-01-01）" in ctx(out))
    index.write_text(INDEX_TEXT.replace("- [甲](a.md) — 短的提示語\n", ""), encoding="utf-8")
    ok("沒有要提醒的事就不輸出", run(edit(index, "— 第二則 ｜", "— 第二則改過 ｜")) is None)
    index.write_text(INDEX_TEXT, encoding="utf-8")

    # 上限與門檻是使用者定的數字，環境變數改不了
    env = {"MEMORY_INDEX_HOOK_CAP": "1000", "MEMORY_INDEX_WARN_CHARS": "1"}
    ok("環境變數改不了每則上限", denied(run(edit(index, tail, tail + "\n- [新的](new.md) — " + H61), env)))
    ok("環境變數改不了總量門檻", "字元，超過" not in ctx(run(edit(index, "— 第二則 ｜", "— 第二則改過 ｜"), env)))

    # 壞輸入不能卡住寫入
    proc = subprocess.run([sys.executable, str(HOOK)], input="不是 JSON", capture_output=True, text=True, timeout=10)
    ok("壞輸入時結束碼 0、不輸出決定、錯誤寫到 stderr", proc.returncode == 0 and not proc.stdout.strip() and "memory-index-guard" in proc.stderr)
    ok("缺欄位時放行", run({"tool_name": "Edit", "tool_input": {"file_path": str(index)}}) is None)

print("memory-index-guard 自測：%d 項通過" % passed)
