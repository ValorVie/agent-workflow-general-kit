"""列出 kit 的快照裡引用了、但這個 kit 沒有收的來源專案路徑。只讀。

在通用版的根目錄執行：

  uv run --python 3.14 --no-project python tools/scan_missing_refs.py                 # 通用版
  uv run --python 3.14 --no-project python tools/scan_missing_refs.py --kit <ACME 層>   # ACME 層；通用版有的也算有收

用途是回答「工作流開始用到哪些 kit 沒有的東西」。每次同步之後跑一次，多出來的每一個路徑不是該在 INDEX.tsv 補一列並收進來，
就是該在那個 kit「沒有收的清單」寫明為什麼不收。通用版的檔引用到 ACME 層才有的路徑，多半是還沒處理的接點。

掃的是 snapshot/repo/ 裡的程式、設定與技能說明。docs/records/ 底下的過程紀錄與測試檔不掃，它們引用的多半是來源專案的歷史。
ponytail: 只認得以幾個固定目錄開頭的相對路徑，程式裡用變數組出來的路徑找不到。
"""
import collections
import pathlib
import re
import sys

GEN = pathlib.Path(__file__).resolve().parents[1]
if {"-h", "--help"} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
KIT = pathlib.Path(sys.argv[sys.argv.index("--kit") + 1]).resolve() if "--kit" in sys.argv else GEN
REPO = KIT / "snapshot/repo"
BASE = GEN / "snapshot/repo"
PAT = re.compile(r"(?<![\w./-])((?:tools|\.claude|\.agents|\.codex|\.beads|\.background-task|docs/agents|scripts|dev-docs)"
                 r"/[A-Za-z0-9_./-]*[A-Za-z0-9_-])")


def skipped(rel: str, name: str) -> bool:
    return (rel.startswith("docs/records/") or "/tests/" in rel or "/fixtures/" in rel
            or name.startswith("test_") or "selftest" in name)


def main() -> int:
    missing = collections.defaultdict(set)
    for p in sorted(REPO.rglob("*")):
        rel = str(p.relative_to(REPO))
        if not p.is_file() or skipped(rel, p.name):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for m in PAT.finditer(text):
            ref = m.group(1).rstrip(".")
            if (REPO / ref).exists() or (BASE / ref).exists():
                continue
            # 技能說明裡的 scripts/x 是相對於那個技能的根目錄
            if any((d / ref).exists() for d in p.parents if REPO in d.parents):
                continue
            missing[ref].add(rel)
    groups = collections.Counter()
    for ref in missing:
        parts = ref.split("/")
        groups["/".join(parts[:2]) if parts[0] in ("tools", "docs") else parts[0]] += 1
    print(f"快照引用了、但沒有收的路徑共 {len(missing)} 個。依開頭的目錄：")
    for key, n in groups.most_common():
        print(f"  {n:3d}  {key}")
    print()
    for ref in sorted(missing):
        who = sorted(missing[ref])
        print(f"{ref}\t<- {who[0]}" + (f" 等 {len(who)} 個檔" if len(who) > 1 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
