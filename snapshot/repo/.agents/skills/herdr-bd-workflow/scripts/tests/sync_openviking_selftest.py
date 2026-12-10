"""sync-openviking.py 自測：本機目錄當假遠端，再加一個本機假 HTTP 伺服器模擬 OpenViking API。不碰真的 OpenViking。
執行：uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/sync_openviking_selftest.py
"""
import hashlib
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import zipfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "sync-openviking.py"
KEY = "fake-key-7f3a9c"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tree(d):
    """含點檔的完整內容快照，用來證明某一步沒有寫入。"""
    d = Path(d)
    return {p.relative_to(d).as_posix(): sha(p.read_bytes()) for p in sorted(d.rglob("*")) if p.is_file()} if d.exists() else None


with tempfile.TemporaryDirectory() as tmp:
    T = Path(tmp)
    proj, remote, backup = T / "proj", T / "remote" / "demo", T / "backup"
    local = proj / "skills" / "demo"
    (proj / ".background-task").mkdir(parents=True)
    (local / "scripts").mkdir(parents=True)
    (local / "SKILL.md").write_text("---\nname: demo\ndescription: 測試用技能\n---\n\n# demo\n")
    (local / "scripts" / "a.sh").write_text("#!/bin/sh\necho a\n")
    (local / "scripts" / "a.sh").chmod(0o775)
    (local / "notes.md").write_text("v1\n")
    (local / ".hidden").write_text("本機點檔不同步\n")
    baseline = proj / ".background-task" / "skill-sync" / "demo.json"
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy") and not k.startswith("OPENVIKING_")}
    env.pop("BACKGROUND_TASK_ROOT", None)

    def run(*args, rc=0, skill=local, remote_dir=remote, extra_env=None):
        """stdout 與 stderr 接同一條管線，先後順序和使用者接 2>&1 時看到的一樣。"""
        cmd = [sys.executable, str(TOOL), "--skill-dir", str(skill), "--backup-dir", str(backup), *args]
        if remote_dir:
            cmd += ["--remote-dir", str(remote_dir)]
        p = subprocess.run(cmd, cwd=proj, env={**env, **(extra_env or {})}, text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
        out = p.stdout
        assert p.returncode == rc, (args, p.returncode, out)
        assert "Traceback" not in out, out
        return out

    def same_sides():
        lt, rt = tree(local), tree(remote)
        lt.pop(".hidden", None)
        rt.pop(".abstract.md", None)
        assert lt == rt, (lt, rt)
        assert json.loads(baseline.read_text())["files"] == lt, "基準要等於同步後兩邊的雜湊"

    # 第一次發布：預覽不寫任何東西
    out = run()
    assert sum(ln.startswith("  推上去") for ln in out.splitlines()) == 3 and "沒有加 --apply" in out, out
    assert not remote.exists() and not baseline.exists() and not backup.exists(), "預覽不得寫遠端、基準、備份"
    run("--apply")
    same_sides()
    assert ".hidden" not in tree(remote), "點檔不同步"

    # 沒有變化
    out = run()
    assert "推上去 0" in out and "相同 3" in out, out

    # 只有本機改過 → 推上去；預覽不動，apply 前先備份遠端舊檔
    (local / "notes.md").write_text("v2 本機\n")
    before = (tree(remote), baseline.read_bytes())
    assert "notes.md" in [ln.split()[1] for ln in run().splitlines() if ln.strip().startswith("推上去")]
    assert (tree(remote), baseline.read_bytes()) == before, "預覽不得寫遠端或基準"
    run("--apply")
    same_sides()
    backups = list(backup.glob("demo-*/remote/notes.md"))
    assert backups and backups[0].read_text() == "v1\n", "覆寫遠端前要備份遠端舊檔"

    # 遠端修改與新增只會依本機覆蓋或刪除；預覽不寫入任何一邊。
    (remote / "scripts" / "a.sh").write_text("遠端變更\n")
    (remote / "extra.md").write_text("多出的遠端檔\n")
    (remote / ".abstract.md").write_text("伺服器自己的摘要\n")
    before = (tree(local), tree(remote), baseline.read_bytes())
    preview = run()
    assert "推上去" in preview and "刪遠端" in preview, preview
    assert (tree(local), tree(remote), baseline.read_bytes()) == before
    run("--apply")
    assert tree(local) == before[0] and not (remote / "extra.md").exists()
    assert any(p.read_text() == "遠端變更\n" for p in backup.glob("demo-*/remote/scripts/a.sh"))
    same_sides()
    (local / "notes.md").write_text("本機版\n")
    (remote / "notes.md").write_text("遠端版\n")
    run("--apply")
    assert (remote / "notes.md").read_text() == "本機版\n"
    same_sides()
    assert "缺少 SKILL.md" in run("--apply", "--name", "demo", skill=T / "nope" / "demo", rc=1)
    assert (remote / "SKILL.md").exists()
    assert "name" in run("--name", "other", rc=1)

    # 成功後只保留最近五份備份，不能刪掉本次回復需要的備份。
    for n in range(6):
        (local / "notes.md").write_text("版本 %d\n" % n)
        run("--apply")
    kept = list(backup.glob("demo-*/remote/notes.md"))
    assert len(kept) == 5 and any(p.read_text() == "版本 4\n" for p in kept), kept

    remote2 = T / "other-remote" / "demo"
    shutil.copytree(remote, remote2)
    for n in range(6):
        (local / "notes.md").write_text("另一遠端 %d\n" % n)
        run("--apply", remote_dir=remote2)
    targets = [json.loads(p.read_text())["remote"] for p in backup.glob("demo-*/sync-backup.json")]
    assert targets.count("dir:" + str(remote.resolve())) == 5, targets
    assert targets.count("dir:" + str(remote2.resolve())) == 5, targets

    # 假 HTTP 伺服器：驗證金鑰與 User-Agent、multipart 上傳、伺服器重排 SKILL.md、刪單檔、點檔不同步、路徑忙碌 409
    store, uploads, seen = T / "ov", {}, []
    busy_plan = {}  # "GET skills"／"POST skills"／"DELETE" → 依序要回的 409 details；None＝這次照常處理

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def ok(self):
            seen.append((self.command, urllib.parse.urlparse(self.path).path))
            if self.headers.get("Authorization") != f"Bearer {KEY}" or "Python-urllib" in self.headers.get("User-Agent", ""):
                # 故意把收到的金鑰放進錯誤訊息，驗證工具印錯誤前會遮掉
                self.send(403, json.dumps({"status": "error", "got": self.headers.get("Authorization")}).encode())
                return False
            return True

        def conflict(self, kind):
            """照 busy_plan 回 409（形狀照真伺服器：error.details.conflict_type／retryable）。"""
            details = busy_plan[kind].pop(0) if busy_plan.get(kind) else None
            if details is not None:
                self.send(409, json.dumps({"status": "error", "error": {
                    "code": "CONFLICT", "message": "lock acquire timed out after 0ms", "details": details}}).encode())
            return details is not None

        def rel(self):
            return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))["uri"].split("/skills/", 1)[1]

        def do_GET(self):
            if not self.ok():
                return
            path = urllib.parse.urlparse(self.path).path
            if path.startswith("/api/v1/skills/"):
                if self.conflict("GET skills"):
                    return
                name = path.rsplit("/", 1)[1]
                d = store / name
                if not d.is_dir():
                    return self.send(404, b'{"status":"error"}')
                files = [{"path": p.relative_to(d).as_posix(), "uri": f"viking://user/u/skills/{name}/{p.relative_to(d).as_posix()}",
                          "is_dir": p.is_dir(), **({} if p.is_dir() else {"sha256": sha(p.read_bytes())})} for p in sorted(d.rglob("*"))]
                files.append({"path": "/abs/evil", "uri": "viking://x/abs/evil", "is_dir": False, "sha256": "0" * 64})  # 怪路徑要被略過
                return self.send(200, json.dumps({"status": "ok", "result": {"root_uri": f"viking://user/u/skills/{name}", "files": files}}).encode())
            self.send(200, (store / self.rel()).read_bytes(), "application/octet-stream")

        def do_POST(self):
            if not self.ok():
                return
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.startswith("/api/v1/resources/temp_upload"):
                uploads["t1"] = body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
                return self.send(200, b'{"status":"ok","result":{"temp_file_id":"t1"}}')
            tid = json.loads(body)["temp_file_id"]
            if self.conflict("POST skills"):
                uploads.pop(tid, None)  # 真伺服器安裝失敗也會刪 temp 檔
                return
            z = zipfile.ZipFile(io.BytesIO(uploads.pop(tid)))
            names = z.namelist()
            for n in names:
                data = z.read(n).rstrip() if n.endswith("/SKILL.md") else z.read(n)  # 伺服器會重排 SKILL.md
                (store / n).parent.mkdir(parents=True, exist_ok=True)
                (store / n).write_bytes(data)
            (store / names[0].split("/")[0] / ".abstract.md").write_text("auto\n")
            self.send(200, b'{"status":"ok","result":{}}')

        def do_DELETE(self):
            if self.ok() and not self.conflict("DELETE"):
                (store / self.rel()).unlink()
                self.send(200, b'{"status":"ok"}')

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        henv = {"OPENVIKING_URL": f"http://127.0.0.1:{srv.server_port}", "OPENVIKING_API_KEY": KEY,
                "BACKGROUND_TASK_ROOT": str(T / "hbg"), "OPENVIKING_SYNC_RETRY_BASE": "0"}
        hlocal = T / "hproj" / "demo"
        shutil.copytree(local, hlocal)
        assert "推上去" in run(skill=hlocal, remote_dir=None, extra_env=henv)
        assert not store.exists() and all(m != "POST" for m, _ in seen), "預覽不得呼叫寫入 API"
        original = tree(hlocal)
        out = run("--apply", skill=hlocal, remote_dir=None, extra_env=henv)
        assert "伺服器重排了 SKILL.md" in out and KEY not in out, out
        assert tree(hlocal) == original, "重排後本機不能變"
        (hlocal / "notes.md").unlink()
        out = run("--apply", skill=hlocal, remote_dir=None, extra_env=henv)
        assert "刪遠端" in out and not (store / "demo" / "notes.md").exists() and ("DELETE", "/api/v1/fs") in seen, out
        assert "/abs/evil" not in out and not Path("/abs/evil").exists(), "伺服器回的絕對路徑要略過"
        assert "相同" in run(skill=hlocal, remote_dir=None, extra_env=henv)
        hbase = T / "hbg" / "skill-sync" / "demo.json"
        hb = json.loads(hbase.read_text())
        assert hb["remote"].startswith("http://127.0.0.1") and ".abstract.md" not in hb["files"]

        # 遠端路徑忙碌：連續刪檔時第二個刪除、刪完馬上讀回、安裝都可能回可重試的 409；重試後要完成。
        # 安裝要連 temp_upload 一起重來（伺服器失敗也刪 temp 檔，沿用舊 id 會失敗）
        BUSY = {"conflict_type": "path_busy", "retryable": True}
        DEL = ("DELETE", "/api/v1/fs")
        UPLOAD = ("POST", "/api/v1/resources/temp_upload")
        for n in ("x1.md", "x2.md"):
            (hlocal / n).write_text(n + "\n")
        run("--apply", skill=hlocal, remote_dir=None, extra_env=henv)
        for n in ("x1.md", "x2.md"):
            (hlocal / n).unlink()
        (hlocal / "x3.md").write_text("x3\n")
        busy_plan.update({"GET skills": [None, BUSY, BUSY], "POST skills": [BUSY], "DELETE": [None, BUSY, BUSY]})
        uploads0 = seen.count(UPLOAD)
        out = run("--apply", skill=hlocal, remote_dir=None, extra_env=henv)
        assert out.count("遠端路徑忙碌") == 5 and not any(busy_plan.values()), out
        assert seen.count(UPLOAD) - uploads0 == 2, "安裝重試要重新上傳"
        assert [n for n in ("x1.md", "x2.md", "x3.md") if (store / "demo" / n).exists()] == ["x3.md"], out

        def first(key):
            return next(i for i, ln in enumerate(out.splitlines()) if key in ln)
        assert first("刪遠端") < first("遠端路徑忙碌") < first("完成"), "stdout 要逐行送出，和 stderr 的先後才對：\n" + out
        assert "相同" in run(skill=hlocal, remote_dir=None, extra_env=henv)

        # 一直忙碌：重試 8 次（共 9 次請求）後照常報錯，基準不動
        (hlocal / "x3.md").unlink()
        busy_plan["DELETE"] = [BUSY] * 9
        before, dels0 = hbase.read_bytes(), seen.count(DEL)
        out = run("--apply", skill=hlocal, remote_dir=None, extra_env=henv, rc=1)
        assert "第 8 次重試" in out and "第 9 次" not in out and "409" in out, out
        assert seen.count(DEL) - dels0 == 9 and not busy_plan["DELETE"], "要剛好送出 9 次刪除"
        assert hbase.read_bytes() == before and (store / "demo" / "x3.md").exists(), "失敗時不寫基準"
        # 不可重試的 409 不重試，照舊直接報錯
        busy_plan["DELETE"] = [{"conflict_type": "already_exists", "retryable": False}]
        dels0 = seen.count(DEL)
        out = run("--apply", skill=hlocal, remote_dir=None, extra_env=henv, rc=1)
        assert "重試" not in out and "409" in out and seen.count(DEL) - dels0 == 1, out
        assert "完成" in run("--apply", skill=hlocal, remote_dir=None, extra_env=henv)
        assert "OPENVIKING_SYNC_RETRY_BASE" in run(skill=hlocal, remote_dir=None,
                                                   extra_env={**henv, "OPENVIKING_SYNC_RETRY_BASE": "x"}, rc=1)
        wrong = run(skill=hlocal, remote_dir=None, extra_env={**henv, "OPENVIKING_API_KEY": "wrong-key"}, rc=1)
        assert "403" in wrong and "wrong-key" not in wrong, "錯誤訊息不能帶出金鑰"
    finally:
        srv.shutdown()
print("sync-openviking 自測通過")
