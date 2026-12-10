"""本機技能單向同步至 OpenViking；預設預覽，--apply 才寫遠端與基準。

本機為準：遠端不同的檔覆寫，遠端多出的檔刪除；本機缺少 SKILL.md 時停止。
--skill-dir 指定本機，--name／--target-uri 指定遠端，--remote-dir 供離線自測，
--baseline 指定紀錄，--backup-dir 指定遠端備份位置，--backup-keep 設保留份數（預設 5）。預覽不寫入。
套用前完整備份並核對遠端，套用後逐檔讀回；伺服器重排 SKILL.md 時比較內容，
不寫回本機。同步或讀回錯誤時停止、不更新基準。設定與憑證沿用 OpenViking CLI，不印金鑰。
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

USER_AGENT = "openviking-skill-sync/1"  # Cloudflare 會擋 Python 預設的 User-Agent（實測 403）
SECRETS = []  # 錯誤訊息印出前要遮掉的值


def redact(text):
    for s in SECRETS:
        text = text.replace(s, "<redacted>")
    return text


class SyncError(Exception):
    pass


class Busy(SyncError):
    """遠端回 409 而且標明可重試：路徑被別的操作鎖住，這次請求沒完成。"""


def busy(data):
    try:
        d = json.loads(data)["error"]["details"]
        return d.get("retryable") is True or d.get("conflict_type") == "path_busy"
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def retry_busy(fn, what, base):
    """fn 丟 Busy 就等一下重來；用完次數還是 Busy 就照常往外丟。"""
    for n in range(1, 9):
        try:
            return fn()
        except Busy:
            delay = base * min(2 ** (n - 1), 20)
            print(f"  遠端路徑忙碌（{what}），{delay:g} 秒後第 {n} 次重試", file=sys.stderr)
            time.sleep(delay)
    return fn()


def find_root():  # 和 background-task.py 的 find_root 同一規則，改一邊要改另一邊
    if os.environ.get("BACKGROUND_TASK_ROOT"):
        return Path(os.environ["BACKGROUND_TASK_ROOT"])
    here = Path.cwd()
    return next((d / ".background-task" for d in (here, *here.parents) if (d / ".background-task").is_dir()),
                here / ".background-task")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def synced(rel):
    parts = rel.split("/")  # 絕對路徑與空段（伺服器回的怪路徑）也不收，避免寫到技能目錄外
    return not any(p in ("", "__pycache__") or p.startswith(".") for p in parts) and not rel.endswith(".pyc")


def scan(root):
    """本機目錄裡要同步的檔與雜湊；目錄不存在回 None。"""
    if not root.is_dir():
        return None
    return {p.relative_to(root).as_posix(): sha(p.read_bytes())
            for p in sorted(root.rglob("*")) if p.is_file() and synced(p.relative_to(root).as_posix())}


def make_dirs(path):
    missing = [p for p in [path, *path.parents] if not p.exists()]
    path.mkdir(parents=True, exist_ok=True)
    for p in missing:
        p.chmod(0o2775)


def write_file(path, data, mode=None):
    """同目錄暫存檔再 rename，避免寫一半；新檔有 #! 給 775，其他 664，舊檔沿用原權限。"""
    make_dirs(path.parent)
    if mode is None:
        mode = path.stat().st_mode & 0o777 if path.exists() else (0o775 if data.startswith(b"#!") else 0o664)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    tmp.chmod(mode)
    os.replace(tmp, path)


def same_skill_md(a, b):
    """伺服器重排後是否仍是同一份：frontmatter 的折行接回去後逐行相同、正文去頭尾空白後相同。"""
    def parts(data):
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", data.decode("utf-8", "replace"), re.S)
        if not m:
            return None
        lines = []
        for ln in m.group(1).splitlines():
            if ln[:1] in (" ", "\t") and lines:
                lines[-1] += " " + ln.strip()
            else:
                lines.append(ln.rstrip())
        return lines, m.group(2).strip()
    pa = parts(a)
    return pa is not None and pa == parts(b)


class DirRemote:
    """用本機目錄模擬 OpenViking 上的一個技能（自測用）。"""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.ident = f"dir:{self.root}"

    def describe(self):
        return str(self.root)

    def files(self):
        return scan(self.root)

    def read(self, rel):
        return (self.root / rel).read_bytes()

    def install(self, payload):
        for rel, data in payload.items():
            write_file(self.root / rel, data)

    def delete(self, rel):
        (self.root / rel).unlink()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # urllib 轉址會帶著 Authorization 去別的主機；一律不跟，當錯誤
        return None


class HttpRemote:
    """OpenViking HTTP API：GET /api/v1/skills/{name} 列檔與 sha256、content/download 讀檔、
    resources/temp_upload＋POST /api/v1/skills 安裝、DELETE /api/v1/fs 刪單檔。
    read／delete 用的 uri 對照由 files() 建立，要先呼叫 files()。"""

    opener = urllib.request.build_opener(_NoRedirect)

    def __init__(self, name, target_uri):
        env = os.environ
        url = env.get("OPENVIKING_URL") or env.get("OPENVIKING_BASE_URL")
        key = env.get("OPENVIKING_API_KEY") or env.get("OPENVIKING_BEARER_TOKEN")
        account, user = env.get("OPENVIKING_ACCOUNT"), env.get("OPENVIKING_USER")
        conf = Path(env.get("OPENVIKING_CLI_CONFIG_FILE") or Path.home() / ".openviking" / "ovcli.conf")
        if not (url and key) and conf.is_file():
            try:
                c = json.loads(conf.read_text(encoding="utf-8"))
            except ValueError:
                raise SyncError(f"{conf} 不是 JSON")
            url, key = url or c.get("url"), key or c.get("api_key")
            account, user = account or c.get("account"), user or c.get("user")
        if not (url and key):
            raise SyncError("找不到 OpenViking 連線設定：設 OPENVIKING_URL＋OPENVIKING_API_KEY，或準備 ovcli.conf")
        retry = env.get("OPENVIKING_SYNC_RETRY_BASE", "1")
        if not re.fullmatch(r"\d+(\.\d+)?", retry) or float(retry) > 60:
            raise SyncError("OPENVIKING_SYNC_RETRY_BASE 要是 0～60 的秒數")
        self.retry_base = float(retry)
        SECRETS.append(key)
        self.base, self.name, self.target, self.uris = url.rstrip("/"), name, target_uri, {}
        self.headers = {"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT}
        self.headers.update({k: v for k, v in (("X-OpenViking-Account", account), ("X-OpenViking-User", user)) if v})
        self.ident = f"{self.base}|{account or ''}|{user or ''}|{target_uri or '~'}|{name}"
        self.root_uri = f"{target_uri or 'viking://user/<自己>/skills'}/{name}"

    def _call(self, method, path, query=None, body=None, ctype=None, allow=()):
        return retry_busy(lambda: self._once(method, path, query, body, ctype, allow), f"{method} {path}",
                          self.retry_base)

    def _once(self, method, path, query=None, body=None, ctype=None, allow=()):
        url = self.base + path + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {**self.headers, **({"Content-Type": ctype} if ctype else {})}
        try:
            with self.opener.open(urllib.request.Request(url, data=body, method=method, headers=headers),
                                  timeout=120) as r:
                status, data = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, data = e.code, e.read()
        except urllib.error.URLError as e:
            raise SyncError(f"{method} {path} 連不上：{e.reason}")
        if not (200 <= status < 300 or status in allow):
            err = Busy if status == 409 and busy(data) else SyncError
            raise err(f"{method} {path} 回 {status}：{redact(data.decode('utf-8', 'replace'))[:300]}")
        return status, data

    @staticmethod
    def _result(path, data):
        try:
            return json.loads(data)["result"]
        except (ValueError, KeyError, TypeError):
            raise SyncError(f"{path} 的回應不是預期的 JSON：{redact(data.decode('utf-8', 'replace'))[:200]}")

    def describe(self):
        return self.root_uri

    def files(self):
        query = {"include_files": "true", "include_integrity": "true"}
        if self.target:
            query["target_uri"] = self.target
        status, data = self._call("GET", f"/api/v1/skills/{urllib.parse.quote(self.name)}", query, allow=(404,))
        if status == 404:
            return None
        result = self._result("GET /api/v1/skills", data)
        self.root_uri = result.get("root_uri") or self.root_uri
        self.uris, out = {}, {}
        for f in result.get("files") or []:
            if f.get("is_dir") or not synced(f["path"]):
                continue
            self.uris[f["path"]] = f["uri"]
            out[f["path"]] = f.get("sha256") or sha(self.read(f["path"]))
        return out

    def read(self, rel):
        return self._call("GET", "/api/v1/content/download", {"uri": self.uris[rel]})[1]

    def install(self, payload):
        # 伺服器不論安裝成敗都會刪掉 temp 檔，所以忙碌時連上傳一起重來（兩步都用 _once，不疊兩層重試）；
        # 同一包重裝只是再覆蓋一次同名檔，結果相同
        retry_busy(lambda: self._install_once(payload), "安裝技能", self.retry_base)

    def _install_once(self, payload):
        name, buf = self.name, io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for rel, data in sorted(payload.items()):
                z.writestr(f"{name}/{rel}", data)
        boundary = uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}.zip"\r\n'
                f"Content-Type: application/zip\r\n\r\n").encode() + buf.getvalue() + f"\r\n--{boundary}--\r\n".encode()
        data = self._once("POST", "/api/v1/resources/temp_upload", body=body,
                          ctype=f"multipart/form-data; boundary={boundary}")[1]
        req = {"temp_file_id": (self._result("POST temp_upload", data) or {}).get("temp_file_id"), "wait": True}
        if not req["temp_file_id"]:
            raise SyncError("temp_upload 沒有回 temp_file_id")
        if self.target:
            req["target_uri"] = self.target
        self._once("POST", "/api/v1/skills", body=json.dumps(req).encode(), ctype="application/json")

    def delete(self, rel):
        self._call("DELETE", "/api/v1/fs", {"uri": self.uris[rel]})


def plan(local, remote):
    """以本機為準：遠端不同就覆寫，多出的檔刪除。"""
    return [("same" if local.get(rel) == remote.get(rel) else
             "push" if rel in local else "del-remote", rel, "")
            for rel in sorted(set(local) | set(remote))]


def apply(rows, skill_dir, remote, name, remote_files, backup_dir):
    """照計畫寫入；回傳寫進基準的雜湊。"""
    acts = {a for a, _, _ in rows}
    bdir = backup_dir / f"{name}-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}-{os.getpid()}"
    fetched = {}

    def fetch(rel):  # 下載並核對清單上的雜湊；同一輪只下載一次
        if rel not in fetched:
            data = remote.read(rel)
            if sha(data) != remote_files[rel]:
                raise SyncError(f"遠端 {rel} 下載內容和清單上的雜湊不同，停止（遠端在這期間被改過？）")
            fetched[rel] = data
        return fetched[rel]

    # 改遠端前備份遠端全部檔，不只會被改的：伺服器安裝時會重寫 SKILL.md，完整一份才能整包還原
    backed_up = bool(acts & {"push", "del-remote"} and remote_files)
    if backed_up:
        payload = {rel: fetch(rel) for rel in remote_files}
        ancestor = backup_dir
        while not ancestor.exists():
            ancestor = ancestor.parent
        needed = sum(len(data) + 4096 for data in payload.values())
        if shutil.disk_usage(ancestor).free < needed:
            raise SyncError("備份空間不足，停止")
        for rel, data in payload.items():
            write_file(bdir / "remote" / rel, data)
        write_file(bdir / "sync-backup.json", json.dumps({"name": name, "remote": remote.ident}).encode())
        print(f"  已備份遠端 {len(remote_files)} 檔 → {bdir / 'remote'}")
    if "push" in acts:
        remote.install({rel: (skill_dir / rel).read_bytes() for rel in scan(skill_dir)})
    for act, rel, _ in rows:
        if act == "del-remote":
            remote.delete(rel)
    want, got = scan(skill_dir) or {}, remote.files() or {}
    bad = []
    for rel in sorted(set(want) | set(got)):
        if want.get(rel) == got.get(rel):
            continue
        new = remote.read(rel) if rel == "SKILL.md" and rel in got and rel in want else None
        if new is not None and same_skill_md((skill_dir / rel).read_bytes(), new):
            print("  伺服器重排了 SKILL.md；內容相同，本機不變")
        else:
            bad.append(rel)
    if bad:
        hint = f"；遠端舊檔備份在 {bdir / 'remote'}" if backed_up else ""
        raise SyncError(f"讀回不符：{', '.join(bad)}。基準沒寫{hint}")
    return want, bdir if backed_up else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--name")
    ap.add_argument("--target-uri")
    ap.add_argument("--remote-dir")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--baseline")
    ap.add_argument("--backup-dir", default=".cache/openviking-sync")
    ap.add_argument("--backup-keep", type=int, default=5)
    a = ap.parse_args(argv)
    skill_dir = Path(a.skill_dir).absolute()
    name = a.name or skill_dir.name
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name) or a.backup_keep < 1:
        raise SyncError("技能名稱不合法或 --backup-keep 小於 1")
    if skill_dir.exists() and not skill_dir.is_dir():
        raise SyncError(f"{skill_dir} 不是目錄")
    md = skill_dir / "SKILL.md"
    if md.is_file():
        m = re.search(r"(?m)^name:\s*['\"]?([^'\"\s]+)", md.read_text(encoding="utf-8").split("\n---", 1)[0])
        if not m or m.group(1) != name:
            raise SyncError(f"SKILL.md 的 name（{m.group(1) if m else '沒有'}）和要同步的名稱 {name} 不同")
    remote = DirRemote(a.remote_dir) if a.remote_dir else HttpRemote(name, a.target_uri)
    local_files, remote_files = scan(skill_dir), remote.files()
    base_path = Path(a.baseline or find_root() / "skill-sync" / f"{name}.json").absolute()
    base, base_note = None, "沒有"
    if base_path.is_file():
        try:
            saved = json.loads(base_path.read_text(encoding="utf-8"))
            if saved.get("remote") == remote.ident:
                base, base_note = saved.get("files") or {}, f"上次同步 {saved.get('synced_at')}"
            else:
                base_note = f"記的是別的遠端（{saved.get('remote')}），當作沒有"
        except ValueError:
            base_note = "不是 JSON，當作沒有"
    print(f"技能 {name}")
    print(f"  本機  {skill_dir}（{'不存在' if local_files is None else f'{len(local_files)} 檔'}）")
    print(f"  遠端  {remote.describe()}（{'不存在' if remote_files is None else f'{len(remote_files)} 檔'}）")
    print(f"  基準  {base_path}（{base_note}）")
    local_files, remote_files = local_files or {}, remote_files or {}
    backup_files = dict(remote_files)
    if "SKILL.md" in local_files and "SKILL.md" in remote_files and local_files["SKILL.md"] != remote_files["SKILL.md"]:
        if same_skill_md(md.read_bytes(), remote.read("SKILL.md")):
            remote_files["SKILL.md"] = local_files["SKILL.md"]
    if not local_files or not md.is_file():
        raise SyncError("本機技能不存在或缺少 SKILL.md；停止，不能刪除遠端")
    rows = plan(local_files, remote_files)
    label = {"push": "推上去", "del-remote": "刪遠端", "same": "相同"}
    count = dict.fromkeys(label, 0)
    for act, rel, why in rows:
        count[act] += 1
        if act != "same":
            print(f"  {label[act]:<6} {rel}")
    summary = "、".join(f"{label[k]} {v}" for k, v in count.items())
    if not a.apply:
        print(f"預覽：{summary}。沒有加 --apply，什麼都沒寫")
        return 0
    backup_root = Path(a.backup_dir).absolute()
    final, current_backup = apply(rows, skill_dir, remote, name, backup_files, backup_root)
    write_file(base_path, (json.dumps({"name": name, "remote": remote.ident,
                                       "synced_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                       "files": final}, ensure_ascii=False, indent=1) + "\n").encode(), 0o664)
    if current_backup:
        pattern = re.compile(re.escape(name) + r"-\d{8}T\d{6}Z-\d+")
        backups = []
        for p in backup_root.iterdir():
            if not pattern.fullmatch(p.name) or p.is_symlink() or not p.is_dir():
                continue
            marker = p / "sync-backup.json"
            try:
                if not marker.is_symlink() and json.loads(marker.read_text()) == {"name": name, "remote": remote.ident}:
                    backups.append(p)
            except (OSError, ValueError):
                continue  # 舊備份或標記損壞時無法確認目標，不刪
        backups.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
        keep = [current_backup] + [p for p in backups if p != current_backup][:a.backup_keep - 1]
        for old in backups:
            if old not in keep:
                print(f"  清理超過保留上限的備份：{old}")
                shutil.rmtree(old)
    print(f"完成：{summary}；讀回逐檔核對通過，基準已更新 {base_path}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)  # 和 stderr 交錯時順序不亂（例如接 2>&1 | tail）
    try:
        sys.exit(main())
    except SyncError as e:
        print(f"錯誤：{redact(str(e))}", file=sys.stderr)
        sys.exit(1)
