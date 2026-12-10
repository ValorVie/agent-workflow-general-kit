"""列出快照的程式裡「拿中文字做判斷」的行。使用者不用中文時，這些地方要一起看。

在這個 repo 的根目錄執行，只讀檔、不改檔：

  uv run --python 3.14 --no-project python tools/scan_zh_logic.py            # 掃 snapshot/repo
  uv run --python 3.14 --no-project python tools/scan_zh_logic.py <目錄>

命中的行分兩種，要人看過才分得出來：
- 判斷的是代理或使用者寫的字，例如事件回報那一行、任務的留言。換了語言就對不上，而且不會報錯。
- 判斷的是程式自己寫出去的字，例如內部的分類名稱。換語言不受影響。
哪幾行屬於第一種，寫在 docs/11-adjustments.md 的「使用者不用中文時」。

ponytail: 只找「同一行有中文字串常值、又有比對動作」的行；中文放在變數裡再比對的找不到。
"""
from __future__ import annotations

import pathlib
import re
import sys

KIT = pathlib.Path(__file__).resolve().parents[1]
CJK = re.compile(r"[\u3400-\u9fff｜／：，。←]")
LITERAL = re.compile(r"""(?:[rbfu]{0,2})(?:'[^'\n]*'|"[^"\n]*")""")
COMPARE = re.compile(
    r"re\.(?:compile|search|match|fullmatch|findall|sub|split)\(|\.startswith\(|\.endswith\(|\.rsplit\(|\.split\("
    r"|\.removesuffix\(|\.removeprefix\(|\bin\b|==|!=|\.find\(|\.index\(|\.partition\(|\.replace\("
)
OUTPUT_ONLY = re.compile(r"\s*(print|return|raise|reason\s*=|message\s*=|parser\.|help=)")
STRONG = re.compile(r"re\.|startswith|endswith|rsplit|split\(|removesuffix")


def scan(root: pathlib.Path) -> list[tuple[str, int, str]]:
    rows = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in (".py", ".sh") or "/tests/" in str(p) or "/docs/records/" in str(p):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            s = line.strip()
            if s.startswith(("#", '"""', "'''")):
                continue
            if not any(CJK.search(lit) for lit in LITERAL.findall(line)) or not COMPARE.search(line):
                continue
            if OUTPUT_ONLY.match(line) and not STRONG.search(line):
                continue  # 只是輸出訊息
            rows.append((str(p.relative_to(root)), n, s[:170]))
    return rows


def main() -> int:
    if {"-h", "--help"} & set(sys.argv[1:]):
        print(__doc__)
        sys.exit(0)
    root = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else KIT / "snapshot/repo"
    rows = scan(root)
    for path, n, text in rows:
        print(f"{path}:{n}: {text}")
    print(f"共 {len(rows)} 行，{len({r[0] for r in rows})} 個檔", file=sys.stderr)
    return 0


if __name__ == "__main__":
    # 自我檢查：一行用中文字比對的要命中，一行只輸出中文訊息的不要命中
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        (pathlib.Path(d) / "a.py").write_text('if "觸發" in t:\n    pass\nprint("完成")\n', encoding="utf-8")
        assert [r[1] for r in scan(pathlib.Path(d))] == [1]
    sys.exit(main())
