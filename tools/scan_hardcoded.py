"""列出 kit 裡寫死的值：路徑、帳號、主機名、編號這類換到新環境要調的字串。只讀，不寫任何檔。

在通用版的根目錄執行：

  uv run --python 3.14 --no-project python tools/scan_hardcoded.py                 # 通用版，只印統計
  uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list          # 逐筆印到標準輸出，Tab 分隔
  uv run --python 3.14 --no-project python tools/scan_hardcoded.py --kit <ACME 層>   # 掃 ACME 層，可以和 --list 一起用

要找哪些值寫在 tools/hardcoded-patterns.tsv；用 --kit 掃別的 kit 而它的根目錄有 hardcoded-patterns.tsv 時，改讀那一份。掃的範圍是那個 kit 的 snapshot/ 與 rules/ 的文字檔。
--list 的欄位是類別、檔案種類、路徑、行號、命中的字、那一行；只看某一類就接 grep，例如 `--list | grep -P '^home-path\t'`。
ponytail: 只做字面比對，同一個值換個寫法就找不到；要改程式邏輯的地方由人寫在 docs/11-adjustments.md。
"""
from __future__ import annotations

import collections
import csv
import pathlib
import re
import sys

GEN = pathlib.Path(__file__).resolve().parents[1]
KIT = pathlib.Path(sys.argv[sys.argv.index("--kit") + 1]).resolve() if "--kit" in sys.argv else GEN
SKIP_SUFFIX = (".lock",)  # 相依套件的雜湊清單，裡面的字串不是設定


def patterns():
    out = []
    own = KIT / "hardcoded-patterns.tsv"  # 來源專案那一層寫的是原值，樣式表自己帶一份
    table = own if KIT != GEN and own.exists() else GEN / "tools/hardcoded-patterns.tsv"
    for line in table.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            pid, pat, what, how = line.split("\t")
            out.append((pid, re.compile(pat), what, how))
    return out


KINDS = ("程式", "設定與範本", "測試", "文件")


def kind_of(rel: str) -> str:
    """照路徑把檔案分成四種。「程式」與「設定與範本」裡的值會影響行為；「測試」與「文件」多半只是例子。"""
    name = rel.rsplit("/", 1)[-1]
    if "/docs/records/" in rel:
        return "文件"  # 來源專案的過程紀錄與證據，不是要安裝的東西
    if "/tests/" in rel or name.startswith("test_") or "selftest" in name or name == "self-test.sh":
        return "測試"
    if rel.startswith("rules/") or name.endswith(".md"):
        if "/templates/" in rel or "/monitors/" in rel:
            return "設定與範本"
        return "文件"
    if name.endswith((".py", ".sh")) or rel.endswith(("tools/shims/bd", ".beads/hooks/pre-commit")) or "/.beads/hooks/" in rel:
        return "程式"
    return "設定與範本"


def main() -> int:
    if {"--help", "-h"} & set(sys.argv[1:]):
        print(__doc__)
        return 0
    listing = "--list" in sys.argv[1:]
    pats = patterns()
    rows = []
    for root in ("snapshot", "rules"):
        for p in sorted((KIT / root).rglob("*")):
            if not p.is_file() or p.name.endswith(SKIP_SUFFIX):
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            rel = str(p.relative_to(KIT))
            for n, line in enumerate(text.splitlines(), start=1):
                for pid, pat, _, _ in pats:
                    found = sorted({m.group(0) for m in pat.finditer(line)})
                    if found:
                        rows.append([pid, kind_of(rel), rel, str(n), " ".join(found), line.strip()[:160]])
    by_id = collections.defaultdict(list)
    for r in rows:
        by_id[r[0]].append(r)

    def per_kind(rs):
        c = collections.Counter(r[1] for r in rs)
        return [c.get(k, 0) for k in KINDS]

    if listing:
        w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        w.writerow(["id", "kind", "path", "line", "matched", "text"])
        w.writerows(rows)
        return 0
    print(f"共 {len(rows)} 筆，{len({r[2] for r in rows})} 個檔；" + "、".join(f"{k} {n}" for k, n in zip(KINDS, per_kind(rows))))
    for pid, _, what, _ in pats:
        rs = by_id[pid]
        print(f"  {pid:18s} {len(rs):5d} 筆 {len({r[2] for r in rs}):4d} 個檔  " + "／".join(str(n) for n in per_kind(rs)) + f"  {what}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
