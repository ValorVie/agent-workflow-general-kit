"""檢查說明文件裡用反引號引用的路徑是否存在。只讀，不改檔。

在通用版的根目錄執行：
  uv run --python 3.14 --no-project python tools/check_doc_refs.py                 # 檢查通用版
  uv run --python 3.14 --no-project python tools/check_doc_refs.py --kit <ACME 層>   # 檢查 ACME 層

認得的寫法：
- kit 裡的路徑：snapshot/、rules/、docs/、tools/ 開頭，或根目錄的 README.md、INDEX.tsv 這幾個檔。
- K/ 開頭：主控工作流技能的目錄 snapshot/repo/.agents/skills/herdr-bd-workflow/ 的簡寫。
- GEN/ 開頭：ACME 層的文件指通用版裡的路徑時用。
- 來源專案的相對路徑：快照裡有這個檔時。只寫檔名：快照裡同名的檔只有一個時。
ACME 層的文件引用的路徑先在 ACME 層找，找不到再到通用版找。文件裡寫的「目標專案的位置」在快照裡沒有對應的檔，不檢查。
ponytail: 只看反引號裡長得像路徑的字；用變數或省略號寫的路徑不檢查。行號引用由 kit_check.py verify 擋。
"""
import functools
import pathlib
import re
import sys

GEN = pathlib.Path(__file__).resolve().parents[1]
K = "snapshot/repo/.agents/skills/herdr-bd-workflow/"
ROOT_FILES = {"README.md", "AGENTS.md", "CLAUDE.md", "SOURCE.md", "INDEX.tsv", "NOT-VERBATIM.tsv", "CHANGELOG.md"}
TICK = re.compile(r"`([^`\n]+)`")


def doc_files(kit: pathlib.Path) -> list[pathlib.Path]:
    return [p for p in (kit / "README.md", kit / "AGENTS.md", kit / "CHANGELOG.md") if p.exists()] + sorted((kit / "docs").rglob("*.md"))


@functools.cache
def basenames(roots: tuple) -> dict:
    out: dict[str, list[pathlib.Path]] = {}
    for root in roots:
        for p in (root / "snapshot").rglob("*"):
            if p.is_file():
                out.setdefault(p.name, []).append(p)
    return out


def resolve(ref: str, roots: tuple):
    """回傳這個引用可能對到的檔；None 表示它不是這個 kit 的路徑，不檢查。"""
    ref = ref.rstrip("/")
    if not ref or any(c in ref for c in " <>*…{}$|\\") or "://" in ref or ref.startswith(("/", "~")) or ".." in ref.split("/"):
        return None
    if ref.startswith("GEN/"):
        return [GEN / ref[4:]]
    if ref.startswith("K/"):
        return [root / K / ref[2:] for root in roots]
    if ref.startswith(("snapshot/", "rules/", "docs/", "tools/")) or ref in ROOT_FILES:
        head = ref.split("/")[0]
        if head == "tools" and not (GEN / ref).exists() and any((root / "snapshot/repo" / ref).exists() for root in roots):
            return [root / "snapshot/repo" / ref for root in roots]  # 來源專案自己的 tools/ 底下的檔
        return [root / ref for root in roots] + ([GEN / ref] if head == "tools" else [])
    hits = [root / "snapshot/repo" / ref for root in roots if (root / "snapshot/repo" / ref).exists()]
    if hits:
        return hits
    if "/" not in ref and "." in ref:
        same = basenames(roots).get(ref, [])
        return same if len(same) == 1 else None
    return None


def main() -> int:
    if {"-h", "--help"} & set(sys.argv[1:]):
        print(__doc__)
        sys.exit(0)
    kit = pathlib.Path(sys.argv[sys.argv.index("--kit") + 1]).resolve() if "--kit" in sys.argv else GEN
    roots = (kit,) if kit == GEN else (kit, GEN)
    bad = checked = 0
    docs = doc_files(kit)
    for doc in docs:
        for n, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), start=1):
            for m in TICK.finditer(line):
                targets = resolve(m.group(1), roots)
                if targets is None:
                    continue
                checked += 1
                if not any(t.exists() for t in targets):
                    print(f"{doc.relative_to(kit)}:{n}: 找不到 {m.group(1)}")
                    bad += 1
    print(f"檢查 {len(docs)} 份文件、{checked} 個路徑；問題 {bad} 個")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
