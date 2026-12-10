"""Claude PreToolUse：寫記憶索引 MEMORY.md 時，檢查每則提示語的長度。

uv run --python 3.14 --no-project python <本檔>，stdin 為 hook JSON。
超過上限時輸出 deny JSON；沒超過但有要提醒的事時輸出 additionalContext；其他情況無輸出。
一律 exit 0，內部錯誤放行並寫 stderr。

使用者 2026-12-08 17:0x 回決策卡 acme-arch-v7l9g 選 a：
「每則提示語上限 60 字，超過就擋下並提示把細節寫進記憶檔；索引總量超過 17,500 字元只提示」。
起因：索引五個多星期縮了五次（acme-arch-evvpz）。被糾正時規則被接在索引那一行的後面，
縮短之後再犯一次又被接回去；每次開工都載入的索引因此一直長到讀取上限。

判斷：
- 只看 Write、Edit 兩個工具，而且目標是 Claude Code 記憶目錄的索引：
  路徑結尾是 /.claude/projects/<專案>/memory/MEMORY.md。其他檔一律不管。
- 先算出寫入後的整份內容。Write 用 content；Edit 把 old_string 換成 new_string，replace_all 時全部換。
  old_string 找不到，或出現不只一處又沒有 replace_all，就放行，讓 Edit 工具自己報錯。
  Edit 的取代文字是空字串、要刪的文字不以換行結尾、檔案裡它後面緊接換行時，工具會連那個換行一起刪，
  replace_all 時只換後面有換行的那幾處（2026-12-08 在暫存檔實測，acme-arch-evvpz.4）；這裡照同樣的規則算。
  換行一律當成 LF 來算：讀檔時已經轉過，工具送來的字串可能還帶 CRLF。
- 寫入後超過上限的條目裡，只擋這次新增或改過提示語的。原本就超過、這次沒碰的不擋，免得卡住不相干的修改。
  「沒碰」是指寫入前就有同一個檔名、同一段提示語的那一則；同一個檔名出現幾次就算幾則。
- 沒被擋時提醒三件事，只提示不擋：這次有新增條目；索引總量超過門檻；有記憶檔的到期日已過。
  到期日寫在記憶檔 frontmatter 的 `expires: YYYY-MM-DD`，選填；只看索引有列到的記憶檔。
- 條目的寫法是以「- 」開頭的行裡的 `[標題](檔名.md) — 提示語`，同一行可以有幾則，用「 ｜ 」隔開；
  「 ｜ 」後面接的不是完整的 `[標題](檔名.md) —`，就還是前一則的提示語。字數用 Python 的 len，頭尾空白不算。
- 上限與門檻是使用者定的數字，只寫在下面兩個常數，不讀環境變數。

ponytail: 只看得到用 Write／Edit 工具寫索引；用程式或 shell 直接改檔看不到
（記憶 agent-guard-hooks-block-common-forms）。要全擋得改成記憶目錄的寫入一律經過同一支工具。
"""
import collections
import datetime
import json
import os
import re
import sys
from pathlib import Path

CAP = 60              # 每則提示語上限，字元
WARN_CHARS = 17500    # 索引總量的提示門檻，字元
FRONTMATTER_MAX = 4000  # 找到期日時每個記憶檔只讀開頭這麼多字元
LIST_MAX = 5            # 訊息裡最多列幾則
INDEX = re.compile(r"/\.claude/projects/[^/]+/memory/MEMORY\.md$")
HEAD = re.compile(r"(?:^| ｜ )\[([^\]]+)\]\(([^)]+\.md)\)\s*—")  # 一則的開頭；不吃後面的空白，免得吃掉下一則的「 ｜ 」
FRONT = re.compile(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", re.S)     # 開頭與收尾都是獨立一行的 ---
EXPIRES = re.compile(r"^\s*expires:\s*[\"']?(\d{4}-\d{2}-\d{2})", re.M)
RULE_HINT = "寫進規範文件並請使用者確認"
LOOKUP_HINT = "查詢用的事實加在同目錄的 lookup-index.md"


def lf(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def entries(text):
    """回傳 [(檔名, 標題, 提示語)]，每出現一次算一則。"""
    out = []
    for line in text.split("\n"):
        if not line.startswith("- "):
            continue
        body = line[2:]
        heads = list(HEAD.finditer(body))
        for head, following in zip(heads, heads[1:] + [None]):
            end = following.start() if following else len(body)
            out.append((head.group(2), head.group(1), body[head.end():end].strip()))
    return out


def result_text(tool, tool_input, current):
    """寫入後的整份內容，換行是 LF；算不出來（交給工具自己報錯）回傳 None。"""
    if tool == "Write":
        content = tool_input.get("content")
        return lf(content) if isinstance(content, str) else None
    old, new = tool_input.get("old_string"), tool_input.get("new_string")
    if not isinstance(old, str) or not isinstance(new, str) or not old:
        return None
    old, new = lf(old), lf(new)
    replace_all = bool(tool_input.get("replace_all"))
    count = current.count(old)
    if count == 0 or (count > 1 and not replace_all):
        return None
    if new == "" and not old.endswith("\n") and old + "\n" in current:  # 工具刪除時連後面緊接的換行一起刪
        old += "\n"
    return current.replace(old, new, -1 if replace_all else 1)


def expired(mem, titles, today):
    """titles 是 {檔名: 標題}。回傳 frontmatter 的 expires 早於今天的。"""
    out = []
    for name, title in titles.items():
        try:
            with open(mem / name, encoding="utf-8") as f:
                head = f.read(FRONTMATTER_MAX)
        except (OSError, UnicodeDecodeError):
            continue
        front = FRONT.match(head)  # 沒有 frontmatter，或開頭這一段裡沒有收尾，就不看
        m = front and EXPIRES.search(front.group(1))
        if m and m.group(1) < today:
            out.append("%s（%s）" % (title, m.group(1)))
    return out


def listing(items):
    text = "、".join(items[:LIST_MAX])
    if len(items) > LIST_MAX:
        text += "，另有 %d 則" % (len(items) - LIST_MAX)
    return text


def check(event, today):
    tool, tool_input = event.get("tool_name"), event.get("tool_input") or {}
    path = tool_input.get("file_path")
    if tool not in ("Write", "Edit") or not isinstance(path, str):
        return None
    path = os.path.normpath(path)
    if not INDEX.search(path):
        return None
    index = Path(path)
    try:
        current = index.read_text(encoding="utf-8")  # 文字模式讀檔，CRLF 已經轉成 LF
    except (FileNotFoundError, IsADirectoryError):
        current = ""
    after = result_text(tool, tool_input, current)
    if after is None:
        return None
    before_entries, after_entries = entries(current), entries(after)
    untouched = collections.Counter((name, hook) for name, _, hook in before_entries)
    over = []
    for name, title, hook in after_entries:
        if len(hook) <= CAP:
            continue
        if untouched[(name, hook)]:  # 寫入前就有這一則；用掉一次，照抄多出來的那一則照樣擋
            untouched[(name, hook)] -= 1
        else:
            over.append("%s（%d 字）" % (title, len(hook)))
    if over:
        glued = ("這次是刪除：Edit 的取代文字是空字串時，會連後面緊接的換行一起刪，兩則會黏成一行；"
                 "把那個換行寫進 old_string 與 new_string 再試。" if tool == "Edit" and tool_input.get("new_string") == "" else "")
        return {"permissionDecision": "deny", "permissionDecisionReason": glued + (
            "記憶索引每則提示語上限 %d 字（使用者 2026-12-08，acme-arch-v7l9g）。這次超過的：%s。"
            "細節寫進記憶檔，索引只留「什麼時候讀這一則」。先分清楚這是筆記還是規則："
            "同一件事第二次被糾正，就%s，不是加長索引；%s。" % (CAP, listing(over), RULE_HINT, LOOKUP_HINT))}
    notes = []
    known = {name for name, _, _ in before_entries}
    added = [title for name, title, _ in after_entries if name not in known]
    if added:
        notes.append("這次新增 %d 則（%s）。先確認是筆記還是規則：做事的規則%s；%s，不加進 MEMORY.md。"
                     % (len(added), listing(added), RULE_HINT, LOOKUP_HINT))
    if len(after) > WARN_CHARS:
        notes.append("索引寫入後 %d 字元，超過 %d。把查詢用的條目移到 lookup-index.md，或併進既有條目。" % (len(after), WARN_CHARS))
    late = expired(index.parent, {name: title for name, title, _ in after_entries}, today)
    if late:
        notes.append("這些記憶檔的到期日已過：%s。列給使用者決定要不要從索引拿掉。" % listing(late))
    return {"additionalContext": "[memory-index-guard] " + " ".join(notes)} if notes else None


def main():
    try:
        out = check(json.load(sys.stdin), datetime.date.today().isoformat())
        if out:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"} | out}, ensure_ascii=False))
    except Exception as error:  # 守門壞了不能卡住所有寫入
        print(f"memory-index-guard: {type(error).__name__}: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
