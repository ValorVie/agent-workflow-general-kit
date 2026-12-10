"""核對兩個 kit 和來源提交、INDEX.tsv 是否一致。只回報，不改任何檔。

在通用版的根目錄執行，要 uv 與 Python 3.14：

  uv run --python 3.14 --no-project python tools/kit_check.py changes --source <來源 repo> [--to <提交>]
  uv run --python 3.14 --no-project python tools/kit_check.py verify --source <來源 repo>
  uv run --python 3.14 --no-project python tools/kit_check.py selftest

來源專案那一層預設是通用版旁邊的 agent-workflow-kit，可以用 --layer 指定別的位置。
通用版的內容與路徑都套過替換表，所以兩個命令都要給 --subst；沒給的話通用版的列對不回來源。

changes：來源從各 kit 上次同步的提交到 --to（預設來源的 HEAD）之間的變動，照 INDEX.tsv 的列分組。
         watch roots（tools/watch-roots.txt）底下沒有列涵蓋的路徑是新候選。永遠 exit 0，最後一行是摘要。
verify： snapshot/repo 的檔和來源提交相同、每個檔有列涵蓋、說明的大小與行號引用、敏感值。有問題 exit 1。

ponytail: 樣式只認「檔案」與「以 / 結尾的目錄」，不認萬用字元；一個路徑屬於樣式最長的那一列。
ponytail: 敏感值只做字面比對，換個寫法就找不到；它是提交前的最後一道，不取代收檔時逐檔看過。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import pathlib
import re
import subprocess
import sys

GEN = pathlib.Path(__file__).resolve().parents[1]
COLS = ["id", "item", "paths", "dest", "group", "form", "target", "reason", "basis", "updated"]
SECTION_COLS = ["source", "level", "heading", "dest", "group", "target", "note"]
DESTS = {"通用核心", "通用選用", "不收", "待定"}
LAYER_DEST = re.compile(r".+ 層")  # 來源專案那一層的去處，名稱是那個專案自己取的
FORMS = {"原樣", "改過的原樣", "規則", "對照", "相依", "無"}
COPIED = {"原樣", "改過的原樣"}
SHA = re.compile(r"^\|\s*來源提交\s*\|\s*`([0-9a-f]{40})`\s*\|", re.M)
LINE_REF = re.compile(r"第\s*\d[\d、～\-\s]*行")
HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
DOC_LIMIT = 24000
# 兩個 kit 都不能有的值
SECRETS = [
    ("private-key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("github-token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{50,}"),
    ("slack-token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    ("aws-key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("google-key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("discord-webhook", r"discord(?:app)?\.com/api/webhooks/\d+/[\w-]{20,}"),
    ("discord-token", r"\b[MNO][A-Za-z\d_-]{23,25}\.[\w-]{6}\.[\w-]{27,}"),
    # 前後只看 ASCII：\w 會把中文字也算成單字字元，信箱緊貼中文時就抓不到
    ("email", r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![A-Za-z0-9-])"),
]
# 不算信箱的網域結尾：保留給範例的網域、git 的遠端寫法、systemd 的單位名稱、行事曆編號
NOT_EMAIL = ("example.com", "example.org", "example.net", ".invalid", ".example", ".test", "github.com",
             ".service", ".timer", ".path", ".socket", ".target", "group.calendar.google.com")
# 通用版任何地方都不能有的類別，與通用版的 rules/、docs/、根目錄說明不能有的類別；類別定義在 hardcoded-patterns.tsv
GEN_ANYWHERE = ["discord-id", "drive-id", "calendar-id", "source-domain"]
GEN_TEXT = ["source-hosts", "source-ip", "source-storage", "github-org"]


def git(src, *args) -> bytes:
    return subprocess.run(["git", "-C", str(src), *args], capture_output=True, check=True).stdout


def read_tsv(path: pathlib.Path, cols: list[str]) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames != cols:
            sys.exit(f"{path} 的欄名不對：要 {cols}，讀到 {reader.fieldnames}")
        return list(reader)


def read_index(kit: pathlib.Path, name: str) -> list[dict]:
    rows = read_tsv(kit / "INDEX.tsv", COLS)
    for r in rows:
        r["kit"] = name
        bad = ((r["dest"] not in DESTS and not LAYER_DEST.fullmatch(r["dest"])) or r["form"] not in FORMS or not re.fullmatch(r"[A-Z]\d{2,3}", r["id"])
               or (r["dest"] == "通用選用") != bool(r["group"]) or not r["reason"] or not r["basis"])
        if bad:
            sys.exit(f"{kit}/INDEX.tsv 的 {r['id']} 這一列不合格式：{r['dest']}／{r['form']}／選用組「{r['group']}」")
    return rows


def all_rows(kits: dict) -> list[dict]:
    rows = [r for name, kit in kits.items() for r in read_index(kit, name)]
    ids = [r["id"] for r in rows]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        sys.exit(f"INDEX.tsv 的編號重複：{dup}")
    return rows


def patterns(row: dict) -> list[str]:
    """這一列在來源 repo 裡的樣式；home:、dep: 不是 repo 路徑，# 後面是節名，只給人看。"""
    out = []
    for raw in row["paths"].split(";"):
        p = raw.strip().split("#", 1)[0]
        if p and not p.startswith(("home:", "dep:")):
            out.append(p)
    return out


def covers(pattern: str, path: str) -> bool:
    return path == pattern or (pattern.endswith("/") and path.startswith(pattern))


def owners(path: str, rows: list[dict], fake=None) -> list[dict]:
    """樣式最長的那一列；同一個檔被好幾列用 # 分節時，全部回傳。path 是來源的路徑；通用版的列寫的是套過替換表的路徑，給 fake 才對得上。"""
    best, found = -1, []
    faked = fake(path) if fake else path
    for r in rows:
        for p in patterns(r):
            if covers(p, faked if r.get("kit") == "通用版" else path):
                if len(p) > best:
                    best, found = len(p), [r]
                elif len(p) == best and r not in found:
                    found.append(r)
    return found


def source_commit(kit: pathlib.Path) -> str | None:
    f = kit / "SOURCE.md"
    m = SHA.search(f.read_text(encoding="utf-8")) if f.exists() else None
    return m.group(1) if m else None


def tree(src, commit: str | None, specs: list[str]) -> dict[str, tuple[str, str]]:
    """提交裡 specs 底下的檔：路徑 → (mode, blob sha)。"""
    if not commit:
        return {}
    out = {}
    for entry in git(src, "ls-tree", "-r", "-z", commit, "--", *specs).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            mode, _type, sha = meta.decode().split()
            out[path.decode("utf-8")] = (mode, sha)
    return out


def watch_roots() -> list[str]:
    lines = (GEN / "tools/watch-roots.txt").read_text(encoding="utf-8").splitlines()
    return [x.strip() for x in lines if x.strip() and not x.startswith("#")]


def children(paths, prefix: str) -> set[str]:
    return {p[len(prefix):].split("/", 1)[0] for p in paths if p.startswith(prefix) and p != prefix}


def headings(text: str) -> list[tuple[str, str]]:
    out, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else HEADING.match(line)
        if m:
            out.append((str(len(m.group(1))), m.group(2)))
    return out


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def changes(a) -> int:
    kits = {"通用版": GEN, "來源層": a.layer}
    rows = all_rows(kits)
    new = a.to or git(a.source, "rev-parse", "HEAD").decode().strip()
    fake = faker(load_subst(a.subst))
    scoped = scope(a.source, rows, fake, watch_roots())
    t_new = scoped(new)
    prev = {name: source_commit(kit) for name, kit in kits.items()}
    t_prev = {name: scoped(prev[name]) for name in kits}
    own_new = {p: owners(p, rows, fake) for p in t_new}
    own_prev = {name: {p: owners(p, rows, fake) for p in t_prev[name]} for name in kits}
    print(f"NEW {new}")
    for name in kits:
        print(f"PREV {name} {prev[name] or '（沒有，全部算新的）'}")
    count = dict(A=0, M=0, D=0)
    fresh_children = 0
    for r in sorted(rows, key=lambda r: (r["kit"], r["id"])):
        if not patterns(r):
            continue
        now = {p for p, o in own_new.items() if r in o}
        before = {p for p, o in own_prev[r["kit"]].items() if r in o}
        if r["form"] in ("無", "相依"):
            for pat in patterns(r):
                if pat.endswith("/"):
                    seen = (lambda ps: {fake(p) for p in ps}) if r["kit"] == "通用版" else (lambda ps: ps)
                    added = sorted(children(seen(now), pat) - children(seen(before), pat))
                    if added:
                        fresh_children += len(added)
                        print(f"\n[{r['id']} {r['dest']} {r['form']}] {r['item']}：{pat} 底下新出現 {len(added)} 項，看一眼")
                        print("  " + "  ".join(added))
            continue
        lines = [("A", p) for p in sorted(now - before)] + [("D", p) for p in sorted(before - now)]
        lines += [("M", p) for p in sorted(now & before) if t_new[p][1] != t_prev[r["kit"]][p][1]]
        if lines:
            print(f"\n[{r['id']} {r['dest']} {r['form']}] {r['item']}")
            for status, p in lines:
                count[status] += 1
                print(f"  {status} {p}")
    fresh = sorted(p for p, o in own_new.items() if not o)
    print(f"\n新候選：{len(fresh)}")
    for p in fresh if a.all or len(fresh) <= 80 else fresh[:80]:
        print(f"  {p}")
    if len(fresh) > 80 and not a.all:
        print(f"  …還有 {len(fresh) - 80} 個，加 --all 全部列出")
    fake_new = {fake(q) for q in t_new}
    stale = sorted({(r["id"], p) for r in rows for p in patterns(r)
                    if not any(covers(p, q) for q in (fake_new if r["kit"] == "通用版" else t_new))})
    print(f"\n沒對到檔的樣式：{len(stale)}")
    for rid, p in stale:
        print(f"  {rid} {p}")
    new_h = gone_h = 0
    sections = read_tsv(GEN / "rules/SECTIONS.tsv", SECTION_COLS)
    back = {fake(p): p for p in t_new}
    for source in sorted({s["source"] for s in sections}):
        try:
            text = git(a.source, "show", f"{new}:{back.get(source, source)}").decode("utf-8")
            current = {(level, fake(heading)) for level, heading in headings(text)}
        except subprocess.CalledProcessError:
            current = set()
        known = {(s["level"], s["heading"]) for s in sections if s["source"] == source}
        for label, items in (("新的節", current - known), ("不見的節", known - current)):
            if items:
                print(f"\n{source} {label}：")
                for level, heading in sorted(items):
                    print(f"  {'#' * int(level)} {heading}")
        new_h, gone_h = new_h + len(current - known), gone_h + len(known - current)
    print(f"\n摘要：變動 {sum(count.values())} 個路徑（新增 {count['A']}、改動 {count['M']}、刪除 {count['D']}）；新候選 {len(fresh)}；"
          f"整區的列底下新出現 {fresh_children}；沒對到檔的樣式 {len(stale)}；新的節 {new_h}；不見的節 {gone_h}")
    return 0


def same_as_source(src, commit: str, rel: str, mine: bytes, sha: str, subst: list) -> bool:
    """kit 裡的檔和來源提交相同；有替換表時，比的是來源套過替換表之後的內容。"""
    if blob_sha(mine) == sha:
        return True
    return bool(subst) and substitute(git(src, "show", f"{commit}:{rel}"), subst) == mine


def is_text(data: bytes) -> bool:
    return b"\0" not in data[:8192]


def sensitive(kit: pathlib.Path, name: str) -> list[str]:
    cats = {}
    for line in (GEN / "tools/hardcoded-patterns.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            cid, pattern = line.split("\t")[:2]
            cats[cid] = pattern
    rules = [(k, re.compile(p), "all") for k, p in SECRETS]
    if name == "通用版":
        rules += [(k, re.compile(cats[k]), "all") for k in GEN_ANYWHERE]
        rules += [(k, re.compile(cats[k]), "text") for k in GEN_TEXT]
    for extra in read_tsv(kit / "sensitive-extra.tsv", ["kind", "pattern", "why"]):
        rules.append((extra["kind"], re.compile(extra["pattern"]), "all"))
    allow = [(x["kind"], re.compile(x["pattern"])) for x in read_tsv(kit / "sensitive-allow.tsv", ["kind", "pattern", "why"])]
    skip = {"tools/hardcoded-patterns.tsv", "sensitive-allow.tsv", "sensitive-extra.tsv", "tools/kit_check.py"}
    out = []
    for f in sorted(kit.rglob("*")):
        rel = f.relative_to(kit).as_posix()
        if not f.is_file() or f.is_symlink() or rel.startswith(".git/") or rel in skip or "__pycache__" in rel or rel.endswith(".lock"):
            continue
        data = f.read_bytes()
        if not is_text(data):
            continue
        text = data.decode("utf-8", errors="replace")
        prose = rel.startswith(("rules/", "docs/")) or ("/" not in rel and rel.endswith(".md"))
        for kind, rx, scope in rules:
            if scope == "text" and not prose:
                continue
            for m in rx.finditer(text):
                hit = m.group(0)
                if kind == "email" and hit.lower().endswith(NOT_EMAIL):
                    continue
                if any(k == kind and a.search(f"{rel}:{hit}") for k, a in allow):
                    continue
                line = text.count("\n", 0, m.start()) + 1
                out.append(f"{name}: 敏感值 {kind} {rel} 第 {line} 行 {hit[:60]}")
    return out


def faker(subst: list):
    """來源的路徑或標題 → 它在通用版裡的寫法。通用版整個 repo 都套替換表，路徑也是。"""
    cache: dict[str, str] = {}

    def fake(text: str) -> str:
        if text not in cache:
            out = text
            for rx, repl in subst:
                out = rx.sub(repl, out)
            cache[text] = out
        return cache[text]
    return fake


def scope(src, rows: list[dict], fake, roots: list[str]):
    """回傳一個函式：給提交，回那個提交裡有列涵蓋或落在監看位置的檔（鍵是來源的路徑）。"""
    gen = tuple(set(roots) | {p for r in rows if r["kit"] == "通用版" for p in patterns(r)})
    layer = tuple({p for r in rows if r["kit"] != "通用版" for p in patterns(r)})
    trees: dict = {}

    def scoped(commit):
        if commit not in trees:
            trees[commit] = {p: v for p, v in tree(src, commit, []).items()
                             if any(covers(s, fake(p)) for s in gen) or any(covers(s, p) for s in layer)}
        return trees[commit]
    return scoped


def load_subst(path) -> list:
    """替換表：進 kit 之前整個 kit 都換掉的值。表放在來源專案，不進 kit。"""
    if not path:
        return []
    out = []
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and not line.startswith("pattern\t"):
            pattern, repl = line.split("\t")[:2]
            out.append((re.compile(pattern), repl))
    return out


def substitute(data: bytes, subst: list) -> bytes:
    if not subst or not is_text(data):
        return data
    enc = "utf-8"
    try:
        text = data.decode(enc)
    except UnicodeDecodeError:
        enc = "latin-1"  # 有壞掉的位元組的文字檔：樣式都是 ASCII，逐位元組換再照原樣寫回
        text = data.decode(enc)
    for rx, repl in subst:
        text = rx.sub(repl, text)
    return text.encode(enc)


def verify(a) -> int:
    kits = {"通用版": GEN, "來源層": a.layer}
    subst = load_subst(a.subst)
    rows = all_rows(kits)
    commits = {name: source_commit(kit) for name, kit in kits.items()}
    if None in commits.values() or len(set(commits.values())) != 1:
        print(f"兩個 kit 的 SOURCE.md 來源提交要相同而且都有值：{commits}")
        return 1
    new = commits["通用版"]
    fake = faker(subst)
    t_new = scope(a.source, rows, fake, [])(new)
    back = {fake(p): p for p in t_new}
    problems = []
    all_subst = subst
    for name, kit in kits.items():
        # 替換表只套通用版：來源專案那一層的 repo 是私有的，放原值（使用者 2026-12-10 決定）
        subst = all_subst if name == "通用版" else []
        general = name == "通用版"
        snap = kit / "snapshot/repo"
        differs = {x["path"] for x in read_tsv(kit / "NOT-VERBATIM.tsv", ["path", "kind", "change", "why"])}
        have = set()
        for f in sorted(snap.rglob("*")) if snap.exists() else []:
            if not f.is_file() or f.is_symlink():
                continue
            rel = f.relative_to(snap).as_posix()
            have.add(rel)
            src_rel = back.get(rel) if general else (rel if rel in t_new else None)
            mine = [r for r in owners(src_rel or rel, rows, fake) if r["kit"] == name and r["form"] in COPIED]
            if not mine:
                problems.append(f"{name}: snapshot/repo/{rel} 沒有這個 kit 的列涵蓋，或那一列的形式不是原樣")
            if src_rel is None:
                problems.append(f"{name}: snapshot/repo/{rel} 在來源提交裡沒有")
            elif same_as_source(a.source, new, src_rel, f.read_bytes(), t_new[src_rel][1], subst) == (rel in differs):
                problems.append(f"{name}: snapshot/repo/{rel} " + ("列在 NOT-VERBATIM.tsv，內容卻和來源相同" if rel in differs else "和來源提交不同，也沒有列在 NOT-VERBATIM.tsv"))
        for rel in sorted(differs - have):
            problems.append(f"{name}: NOT-VERBATIM.tsv 列的 {rel} 不在 snapshot/repo")
        for src_rel, (mode, _sha) in sorted(t_new.items()):
            rel = fake(src_rel) if general else src_rel
            if mode != "120000" and rel not in have and any(r["kit"] == name and r["form"] in COPIED for r in owners(src_rel, rows, fake)):
                problems.append(f"{name}: 缺 snapshot/repo/{rel}")
        docs = [p for p in kit.glob("*.md")] + [p for d in ("docs", "rules") for p in (kit / d).rglob("*.md")]
        for doc in sorted(docs):
            rel = doc.relative_to(kit).as_posix()
            size = doc.stat().st_size
            if size > DOC_LIMIT:
                problems.append(f"{name}: {rel} 有 {size} bytes，超過 {DOC_LIMIT}")
            if not rel.startswith("rules/"):
                for m in LINE_REF.finditer(doc.read_text(encoding="utf-8")):
                    problems.append(f"{name}: {rel} 用行號引用「{m.group(0)}」，改成節名或函式名")
        problems += sensitive(kit, name)
        for f in sorted(kit.rglob("*")) if subst else []:
            rel = f.relative_to(kit).as_posix()
            if not f.is_file() or f.is_symlink() or rel.startswith(".git/") or "__pycache__" in rel:
                continue
            data = f.read_bytes()
            if substitute(data, subst) != data or (subst and fake(rel) != rel):
                problems.append(f"{name}: {rel} 還有替換表要換掉的值")
    for p in problems:
        print(p)
    print(f"\n來源提交 {new}；問題 {len(problems)} 個")
    return 1 if problems else 0


def selftest(_a) -> int:
    rows = [dict(id="A01", paths="tools/;dep:uv", form="無"), dict(id="A02", paths="tools/x/", form="原樣"),
            dict(id="A03", paths="CLAUDE.md#通用段", form="規則"), dict(id="A04", paths="CLAUDE.md#專案段;home:.config/x", form="規則")]
    assert [r["id"] for r in owners("tools/x/a.py", rows)] == ["A02"], "樣式最長的那一列要贏"
    assert [r["id"] for r in owners("tools/y/a.py", rows)] == ["A01"]
    assert [r["id"] for r in owners("CLAUDE.md", rows)] == ["A03", "A04"], "同一個檔分節的列要全部回傳"
    assert owners("docs/a.md", rows) == [] and patterns(rows[3]) == ["CLAUDE.md"]
    fk = faker([(re.compile("srcname"), "fakename")])
    two = [dict(id="B01", kit="通用版", paths="tools/fakename-x/", form="原樣"), dict(id="B02", kit="來源層", paths="tools/srcname-y/", form="原樣")]
    assert fk("tools/srcname-x/a.py") == "tools/fakename-x/a.py" and fk("tools/fakename-x/a.py") == "tools/fakename-x/a.py"
    assert [r["id"] for r in owners("tools/srcname-x/a.py", two, fk)] == ["B01"], "通用版的列寫的是換過的路徑"
    assert [r["id"] for r in owners("tools/srcname-y/a.py", two, fk)] == ["B02"] and owners("tools/srcname-x/a.py", two) == []
    assert children({"tools/x/a.py", "tools/y/b/c.py", "tools/z.sh"}, "tools/") == {"x", "y", "z.sh"}
    assert headings("# A\n```\n# not\n```\n## B  \n#### deep\n") == [("1", "A"), ("2", "B")]
    assert SHA.search("| 來源提交 | `" + "a" * 40 + "` |").group(1) == "a" * 40
    assert blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"
    email = re.compile(dict(SECRETS)["email"])
    assert email.search("寄到someone@gmail.com確認").group(0) == "someone@gmail.com", "信箱緊貼中文也要抓到"
    assert not email.search("x@10.0.0.1") and "a@example.invalid".endswith(NOT_EMAIL) and "tick@fallback.service".endswith(NOT_EMAIL)
    assert LINE_REF.search("`ask.py` 第 257～259 行") and not LINE_REF.search("第 3 節")
    print("selftest 通過")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="核對兩個 kit 和來源提交、INDEX.tsv 是否一致；只回報。")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("changes", changes), ("verify", verify), ("selftest", selftest)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        if name != "selftest":
            p.add_argument("--source", required=True, type=pathlib.Path, help="來源 repo 的路徑")
            p.add_argument("--layer", type=pathlib.Path, default=GEN.parent / "agent-workflow-kit", help="來源專案那一層的路徑")
            p.add_argument("--subst", type=pathlib.Path, help="替換表的路徑。通用版的內容與路徑都套過這張表：給了才對得回來源，並確認通用版裡沒有還沒換掉的值")
        if name == "changes":
            p.add_argument("--to", help="來源提交，預設來源的 HEAD")
            p.add_argument("--all", action="store_true", help="新候選全部列出")
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
