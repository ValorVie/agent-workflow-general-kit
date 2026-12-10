#!/usr/bin/env python3
"""codex-rules-limit.py 的自測。

三段：判斷本身；提交 hook 裡接這支檢查的那一行，在拋棄式 repo 實際提交與合併的結果；
把程式與那一行故意改壞之後，前兩段要失敗。

用法：uv run --python 3.14 --no-project python tools/git-hooks/tests/test_codex_rules_limit.py
需要 git、uv、timeout；只寫系統暫存目錄。
"""
import contextlib
import os
import subprocess
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = (ROOT / "tools/git-hooks/codex-rules-limit.py").read_text(encoding="utf-8")
HOOK_LINES = [line for line in (ROOT / ".beads/hooks/pre-commit").read_text(encoding="utf-8").splitlines() if "codex-rules-limit.py" in line]
KEYWORDS = ("多 200 bytes", "多 500 bytes", "提醒", "讀不懂", "警告")  # 提交時印出的訊息屬於哪一種，照這個順序認第一個


def load(source):
    """把一份原始碼載成模組，原版與改壞的版本都用這個載。"""
    module = types.ModuleType("codex_rules_limit")
    exec(compile(source, "codex-rules-limit.py", "exec"), module.__dict__)
    return module


def check_logic(m):
    assert m.DEFAULT_LIMIT == 32_768, "Codex 沒寫這個鍵時的值，0.174.0 實測"
    assert m.configured_limit(None) is None, "沒有設定檔"
    assert m.configured_limit(b"[features]\nhooks = true\n") is None, "設定檔沒寫這個鍵"
    assert m.configured_limit(b"project_doc_max_bytes = 65536\n[features]\n") == 65536
    assert m.configured_limit(b"project_doc_max_bytes = 0\n") == 0, "0 是合法的值：Codex 完全不讀"
    assert m.configured_limit(b"[profiles.x]\nproject_doc_max_bytes = 1\n") is None, "只認最上層的鍵"
    for bad in (b'project_doc_max_bytes = "65536"\n', b"project_doc_max_bytes = -1\n", b"project_doc_max_bytes = true\n", b"project_doc_max_bytes = 65536.0\n", b"project_doc_max_bytes =\n"):
        try:
            m.configured_limit(bad)
        except ValueError as error:
            assert "65536" not in str(error), "診斷不印出填錯的值"
        else:
            raise AssertionError(f"Codex 自己會報錯的值，這裡要丟例外，讓 hook 說明原因並放行：{bad!r}")

    assert m.verdict(500, 1000) == (False, None), "一半：放行、不出聲"
    assert m.verdict(899, 1000) == (False, None), "差 1 byte 到九成：不出聲"
    for size in (900, 1000):  # 剛好九成、剛好等於上限：Codex 讀得完，只提醒
        blocked, message = m.verdict(size, 1000)
        assert blocked is False and message and message.startswith("提醒") and f"還剩 {1000 - size:,} bytes" in message, size
    blocked, message = m.verdict(1001, 1000)
    assert blocked is True and "1,001" in message and "多 1 bytes" in message and "先精簡" in message, "多 1 byte 就擋，訊息寫出多多少"
    blocked, message = m.verdict(40_000, None)
    assert blocked is True and "32,768" in message and "沒有 project_doc_max_bytes 這一行" in message, "設定檔沒寫時用預設值，訊息要說少了那一行"
    assert m.verdict(32_768, None)[0] is False, "設定檔沒寫時，剛好等於預設值不擋"
    assert m.verdict(0, 0) == (False, None), "空檔不擋也不提醒"
    assert m.verdict(1, 0)[0] is True, "上限 0 時 Codex 完全不讀，有內容就擋"


def git(repo, *args, check=True):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check, env=env)


@contextlib.contextmanager
def sandbox(hook_line, script_source):
    """拋棄式 repo：照實際的目錄配置裝上 hook 那一行與檢查程式。給出 (寫檔並暫存, 改上限, 提交) 三個函式。"""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        for folder in (".beads/hooks", "tools/git-hooks", ".codex"):
            (repo / folder).mkdir(parents=True)
        hook = repo / ".beads/hooks/pre-commit"
        old_umask = os.umask(0o022)
        try:
            fd = os.open(hook, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o755)
        finally:
            os.umask(old_umask)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("#!/usr/bin/env sh\n" + hook_line + "\n")
        (repo / "tools/git-hooks/codex-rules-limit.py").write_text(script_source, encoding="utf-8")
        git(repo, "init", "-q")
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("core.hooksPath", str(hook.parent))):
            git(repo, "config", key, value)

        def put(name, content):
            (repo / name).write_bytes(content)
            git(repo, "add", "--", name)

        def limit(value, stage=True):
            (repo / ".codex/config.toml").write_text(value if isinstance(value, str) else f"project_doc_max_bytes = {value}\n")
            if stage:
                git(repo, "add", "--", ".codex/config.toml")

        def commit(*extra):
            done = git(repo, "commit", "-q", "-m", "t", *extra, check=False)
            return done.returncode == 0, next((word for word in KEYWORDS if word in done.stderr), "")

        yield repo, put, limit, commit


def scenario(hook_line, script_source):
    """一般提交：回傳九次提交各自的 (有沒有提交成功, 訊息種類)。"""
    with sandbox(hook_line, script_source) as (repo, put, limit, commit):
        seen = []
        put("AGENTS.md", b"x" * 1000)
        limit(500)
        limit(2000, stage=False)  # 工作目錄沒超過，但要提交的暫存區超過
        seen.append(commit())
        limit(2000)
        seen.append(commit())
        limit(1100)
        seen.append(commit())
        limit(500, stage=False)  # 只改設定檔，而且用帶路徑的提交
        seen.append(commit("--", ".codex/config.toml"))
        limit(500)
        # 準備：不經檢查就把超過上限的狀態提交進去。hook 被改壞的對照裡，上一次提交會成功、這裡沒有東西可提交，所以帶 --allow-empty
        assert commit("--no-verify", "--allow-empty")[0]
        put("other.txt", b"x")
        seen.append(commit())
        put("other2.txt", b"x")
        seen.append(commit())
        limit("project_doc_max_bytes =\n")
        seen.append(commit())
        limit(1000)
        seen.append(commit())
        put("AGENTS.md", "規".encode() * 400)  # 400 個字、1,200 bytes
        seen.append(commit())
        return seen


EXPECTED = [
    (False, "多 500 bytes"),  # 超過：擋下，訊息寫出超過多少；看的是暫存區、不是工作目錄
    (True, ""),  # 大小正常：放行、不出聲
    (True, "提醒"),  # 到九成：放行、有提醒
    (False, "多 500 bytes"),  # 只把上限改小、帶路徑提交：一樣擋
    (True, "多 500 bytes"),  # 上一個提交沒經過檢查就超過了：這次提交不相干，不擋，但要出聲
    (True, ""),  # 再下一次不相干的提交：不再出聲
    (True, "讀不懂"),  # 設定檔讀不懂：放行，而且說得出原因
    (True, "提醒"),  # 把設定檔改回來：1,000／1,000，放行、有提醒
    (False, "多 200 bytes"),  # 算的是位元組，不是字數
]


def merge_scenario(hook_line, script_source):
    """兩個各自沒超過的提交由 git merge 自動合起來之後超過；合併不跑 pre-commit。回傳合併後三次提交的結果。"""
    with sandbox(hook_line, script_source) as (repo, put, limit, commit):
        put("AGENTS.md", b"x" * 1000)
        limit(3000)
        assert commit()[0]
        main = git(repo, "branch", "--show-current").stdout.strip()
        git(repo, "branch", "grow")
        limit(1500)  # 主線把上限改小，1,000 沒超過
        assert commit()[0]
        git(repo, "checkout", "-q", "grow")
        put("AGENTS.md", b"x" * 2000)  # 分支把規則檔加長，2,000 沒超過 3,000
        assert commit()[0]
        git(repo, "checkout", "-q", main)
        git(repo, "merge", "-q", "--no-ff", "--no-edit", "grow")
        seen = []
        put("a.txt", b"x")
        seen.append(commit())
        put("b.txt", b"x")
        seen.append(commit())
        put("AGENTS.md", b"x" * 2001)
        seen.append(commit())
        return seen


MERGE_EXPECTED = [
    (True, "多 500 bytes"),  # 合併後第一次提交：不擋，但要出聲
    (True, ""),  # 再下一次：不出聲
    (False, ""),  # 動到規則檔：擋
]


def mutate(text, old, new):
    assert text.count(old) == 1, f"對照要改的那一段要剛好出現一次，現在 {text.count(old)} 次：{old!r}"
    return text.replace(old, new)


check_logic(load(SCRIPT))
for old, new in (
    ("if size > limit:", "if size >= limit:"),
    ("if size > limit:", "if size > limit + 1:"),
    ("WARN_TENTHS = 9", "WARN_TENTHS = 10"),
    ("DEFAULT_LIMIT = 32_768", "DEFAULT_LIMIT = 65_536"),
    ("DEFAULT_LIMIT if configured is None else configured", "configured or DEFAULT_LIMIT"),
    ("if size and size * 10", "if size * 10"),
    ("(type(value) is not int or value < 0)", "(type(value) is not int)"),
    ("type(value) is not int or", "not isinstance(value, int) or"),
    (".get(KEY) if config", ".get('profiles', {}).get('x', {}).get(KEY) if config"),
    ('不是 0 以上的整數")', '不是 0 以上的整數：{value!r}")'),
):
    try:
        check_logic(load(mutate(SCRIPT, old, new)))
    except (AssertionError, ZeroDivisionError):  # 除以零是拿掉空檔條件那一組
        continue
    raise AssertionError(f"把 {old!r} 改成 {new!r} 之後，判斷的自測沒有失敗")

assert len(HOOK_LINES) == 1, "提交 hook 裡要剛好有一行接這支檢查"
HOOK = HOOK_LINES[0]
assert scenario(HOOK, SCRIPT) == EXPECTED
assert merge_scenario(HOOK, SCRIPT) == MERGE_EXPECTED
for text, old, new in (
    (HOOK, "-eq 42 ]; then printf", "-eq 43 ]; then printf"),
    (HOOK, "git diff --cached --name-only --no-renames -- AGENTS.md .codex/config.toml;", "git diff --cached --name-only --no-renames -- AGENTS.md;"),
    (HOOK, " git diff --name-only --no-renames HEAD^ HEAD -- AGENTS.md .codex/config.toml;", ""),
    (HOOK, r'''放行。%s\n' "$(printf '%s\n' "$_codex_rules_output" | tail -n 1)" >&2''', r"放行。\n' >&2"),
    (SCRIPT, 'read = staged if "--staged" in argv else working', "read = working"),
    (SCRIPT, "return 2", "return NEEDS_ACTION"),
    (SCRIPT, ".returncode == 0:", ".returncode == 99:"),
    (SCRIPT, ".returncode == 0:", ".returncode != 99:"),
    (SCRIPT, "        if blocked:\n", "        if False:\n"),
    (SCRIPT, "verdict(len(source), configured_limit(config))", "verdict(len(source.decode()), configured_limit(config))"),
):
    broken = mutate(text, old, new)
    pair = (broken, SCRIPT) if text is HOOK else (HOOK, broken)
    assert scenario(*pair) != EXPECTED or merge_scenario(*pair) != MERGE_EXPECTED, f"把 {old!r} 改成 {new!r} 之後，實際提交的結果沒有變"
print("全部通過")
