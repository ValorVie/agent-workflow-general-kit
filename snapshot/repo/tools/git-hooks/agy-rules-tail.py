#!/usr/bin/env python3
"""讓 agy（Antigravity CLI）讀到完整的 AGENTS.md。

agy 每個規則檔只讀前 24,000 bytes，超過的在行尾截掉；但它同一個目錄的 AGENTS.md
與 GEMINI.md 都會讀。所以 GEMINI.md 不再是另一份手寫的規則，而是由這支產生：
內容就是 AGENTS.md 被截掉的後段。兩個檔合起來是全文。

agy 是把 `@[標籤](路徑)` 引用展開之後才算 24,000 bytes。這支照原始位元組切，
所以 AGENTS.md 一旦用了這種引用就直接報錯，不產生也不放行。

用法（在 repo 根目錄，任何帳號，只讀寫 repo 內這兩個檔）：
  uv run --python 3.14 --no-project python tools/git-hooks/agy-rules-tail.py           檢查工作目錄
  uv run --python 3.14 --no-project python tools/git-hooks/agy-rules-tail.py --write   重新產生 GEMINI.md
  uv run --python 3.14 --no-project python tools/git-hooks/agy-rules-tail.py --staged  提交前檢查暫存區

結束碼：0 一致；42 要處理（對不上、後段放不下、用了不支援的引用）。其他結束碼代表
這支自己出錯，提交 hook 只提醒、不擋。
"""
import re
import subprocess
import sys
from pathlib import Path

LIMIT = 24_000  # agy 的每檔上限，出處 agy-customizations/docs/rules.md
SOURCE, TARGET = "AGENTS.md", "GEMINI.md"
NEEDS_ACTION = 42
INCLUDE = re.compile(rb"@\[[^\]\n]*\]\([^)\n]+\)")
HEADER = (
    "<!-- 這個檔由 tools/git-hooks/agy-rules-tail.py 產生，不要手改；改了 AGENTS.md 之後用同一支加 --write 重新產生。 -->\n"
    "<!-- agy（Antigravity CLI）每個規則檔只讀 24,000 bytes。這裡是 AGENTS.md 超過上限的後段，前段在 AGENTS.md。 -->\n\n"
).encode()
FIX = "AGENTS.md 與 GEMINI.md 對不上。請執行：uv run --python 3.14 --no-project python tools/git-hooks/agy-rules-tail.py --write，再把 GEMINI.md 一起提交。"


class Unsupported(Exception):
    """要人處理的情況，訊息直接給提交的人看。"""


def expected(source):
    """AGENTS.md 的內容 → GEMINI.md 應該有的內容。"""
    if INCLUDE.search(source):
        raise Unsupported("AGENTS.md 用了 @[標籤](路徑) 引用。agy 會先展開再截斷，這支算不出正確的後段；請把內容直接寫進 AGENTS.md。")
    if len(source) <= LIMIT:
        return HEADER
    cut = source.rfind(b"\n", 0, LIMIT)  # agy 在上限內最後一個換行截斷
    tail = HEADER + source[cut + 1:]
    if len(tail) > LIMIT:
        raise Unsupported(f"AGENTS.md 有 {len(source)} bytes，後段加上檔頭 {len(tail)} bytes 也超過 {LIMIT}；要先精簡 AGENTS.md。")
    return tail


def staged(name):
    """暫存區裡這個檔的內容；不在暫存區回 None。git 自己出錯就丟例外。"""
    listed = subprocess.run(["git", "ls-files", "--stage", "--", name], capture_output=True, check=True)
    if not listed.stdout.strip():
        return None
    return subprocess.run(["git", "show", f":{name}"], capture_output=True, check=True).stdout


def main(argv):
    try:
        if "--write" in argv:
            Path(TARGET).write_bytes(expected(Path(SOURCE).read_bytes()))
            print(f"已產生 {TARGET}（{Path(TARGET).stat().st_size} bytes）")
            return 0
        if "--staged" in argv:
            source, target = staged(SOURCE), staged(TARGET)
            if source is None and target is None:
                return 0
            if source is None:
                raise Unsupported("AGENTS.md 不在這次提交後的版本庫裡，GEMINI.md 卻還在。兩個檔要一起處理。")
        else:
            source = Path(SOURCE).read_bytes()
            target = Path(TARGET).read_bytes() if Path(TARGET).is_file() else None
        if expected(source) != (target or b""):
            raise Unsupported(FIX)
    except Unsupported as error:
        print(error, file=sys.stderr)
        return NEEDS_ACTION
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
