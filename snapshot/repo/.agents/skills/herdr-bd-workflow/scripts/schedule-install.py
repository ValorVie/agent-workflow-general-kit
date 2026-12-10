"""只安裝本工具的 user timer；預設預覽，apply 必須同時 --reviewed。
不覆蓋既有未知 unit；manifest 記雜湊，漂移停止，rollback 先 disable --now 再刪自己的檔。
"""
import argparse
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
runs = importlib.import_module("agent-runs")
TIMERS = ["herdr-lead-fallback.timer", "herdr-lead-digest.timer"]


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def control(*args):
    return subprocess.run([os.environ.get("SYSTEMCTL_BIN", "systemctl"), "--user", *args], capture_output=True, text=True)


def check(*args):
    p = control(*args)
    if p.returncode:
        raise RuntimeError("systemctl " + " ".join(args) + f" exit={p.returncode}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--reviewed", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--set", choices=("timer", "dnd"), default="timer")
    ap.add_argument("--unit-dir", type=Path, default=Path.home() / ".config/systemd/user")
    a = ap.parse_args()
    if a.apply and not a.reviewed:
        ap.error("apply 必須同時 --reviewed")
    if not a.unit_dir.is_absolute():
        ap.error("unit-dir 必須絕對路徑")
    registry_root = importlib.import_module('dnd').registry_root() if a.set == 'dnd' else runs.root()
    project = registry_root.resolve().parent
    templates = Path(__file__).resolve().parent.parent / ("templates/systemd-dnd" if a.set == "dnd" else "templates/systemd")
    active = ["herdr-dnd-deliver.path"] if a.set == "dnd" else TIMERS
    replacements = {"@PROJECT_ROOT@": str(project), "@SCRIPT@": str(Path(__file__).with_name("lead-tick.sh").resolve()),
                    "@PATH@": os.environ.get("PATH", ""), "@HERDR_SOCKET_PATH@": os.environ.get("HERDR_SOCKET_PATH", ""),
                    "@DND_SCRIPT@": str(Path(__file__).with_name("dnd.py").resolve()),
                    "@BOT_SCRIPT@": str(Path(__file__).with_name("dnd_bot.py").resolve()),
                    "@CREDENTIAL@": str(Path.home() / ".config/herdr-dnd/discord-bot-token.cred")}
    # systemd 與 cron escaping 差異大；這裡只接受能逐字安全代入的值。
    if any(any(c in value for c in '\n\r\x00%"\\') for value in replacements.values()) or " " in str(project):
        raise ValueError("路徑／環境含不支援字元，停止")
    files = {}
    for p in templates.iterdir():
        text = p.read_text()
        for key, value in replacements.items():
            text = text.replace(key, value)
        files[p.name] = text
    manifest = registry_root / "install" / str(os.getuid()) / (a.set + ".json")
    record = json.loads(manifest.read_text()) if manifest.exists() else None
    registry = registry_root / "global/herdr-dnd-bot.md" if a.set == "dnd" else None
    registry_text = (templates.parent / "herdr-dnd-bot.md").read_text().replace("@PROJECT_ROOT@", str(project)) if registry else None
    if record and record["target"] != str(a.unit_dir):
        raise ValueError("manifest 目標不同，停止")
    if record and record.get('before') != 'absent':
        raise ValueError('安裝前態不明，停止')
    if a.unit_dir.is_symlink():
        raise ValueError("unit-dir 是 symlink，停止")
    desired = {name: sha(text) for name, text in files.items()}
    planned = record.get('planned_files', record['files']) if record else {}
    complete = record.get('complete', 'planned_files' not in record and planned == desired) if record else False
    registry_digest = record.get('planned_registry', record.get('registry')) if record else None
    if record:
        if registry_digest and (registry.is_symlink() or registry.exists() and sha(registry.read_text()) != registry_digest or complete and not a.rollback and not registry.is_file()):
            raise ValueError("勿擾全域登記漂移，停止")
        for name, digest in planned.items():
            if Path(name).name != name:
                raise ValueError('manifest unit 名稱不合法')
            p = a.unit_dir / name
            if p.is_symlink() or p.exists() and (not p.is_file() or sha(p.read_text()) != digest) or complete and not a.rollback and not p.is_file():
                raise ValueError(f"unit 狀態漂移：{name}，停止")
    elif a.rollback:
        print("沒有本工具的安裝紀錄，無需回復")
        return
    else:
        if registry and (registry.exists() or registry.is_symlink()):
            raise ValueError("既有未知勿擾全域登記，不覆蓋")
        for name in files:
            if (a.unit_dir / name).exists() or (a.unit_dir / name).is_symlink():
                raise ValueError(f"既有未知 unit：{name}，不覆蓋")
    action = "回復" if a.rollback else "安裝"
    print(f"{action}目標：{a.unit_dir}，帳號 uid={os.getuid()}；只處理 {', '.join(files)}")
    print("不改系統 unit、不改 hook、DB、服務與流量；檢查 journal 與 heartbeat；失敗依 manifest 回復。")
    if not a.apply:
        print("預覽，沒有異動；確認後加 --apply --reviewed")
        return
    if a.rollback:
        had_units = any((a.unit_dir / name).is_file() for name in planned)
        for timer in (["herdr-dnd-bot.service", "herdr-dnd-deliver.path"] if a.set == "dnd" else TIMERS):
            if record.get('reloaded', complete) and timer in planned and (a.unit_dir / timer).is_file():
                check("disable", "--now", timer)
        for name in planned:
            (a.unit_dir / name).unlink(missing_ok=True)
        if registry_digest:
            registry.unlink(missing_ok=True)
        if record.get('reloaded', complete) or had_units:
            check("daemon-reload")
        # 保留完成紀錄與雜湊，下一次安裝不把舊 manifest 當現役。
        runs.atomic(manifest.with_suffix(".rolled-back.json"), manifest.read_text())
        manifest.unlink()
        print("已回復；manifest 備份保留")
        return
    if record:
        if planned != desired or registry_digest != (sha(registry_text) if registry else None):
            raise ValueError("範本已變，請先依原 manifest 回復")
        if complete:
            for timer in active:
                check("is-enabled", timer)
                check("is-active", timer)
            print("已完成且狀態相符，無需異動")
            return
    for executable in ("uv", "herdr", "bd", "codex"):
        if not shutil.which(executable):
            raise ValueError(f"找不到相依命令：{executable}")
    # 初次安裝的前態為檔案不存在；拒絕覆蓋確保回復不破壞別人的設定。
    if not record:
        # 先記寫入意圖與不存在的前態；檔案成功、進度寫回失敗仍能驗證歸屬並回復。
        record = dict(target=str(a.unit_dir), files={}, planned_files=desired, planned_registry=sha(registry_text) if registry else None,
                      complete=False, reloaded=False, created=runs.now(), before="absent")
        a.unit_dir.mkdir(parents=True, exist_ok=True)
        runs.atomic(manifest, json.dumps(record))
    if registry and not record.get('registry'):
        if not registry.exists():
            runs.atomic(registry, registry_text)
        record["registry"] = sha(registry_text)
        runs.atomic(manifest, json.dumps(record))
    for name, text in files.items():
        if not (a.unit_dir / name).exists():
            runs.atomic(a.unit_dir / name, text)
        if record['files'].get(name) == sha(text):
            continue
        record['files'][name] = sha(text)
        runs.atomic(manifest, json.dumps(record))
    if not record.get('reloaded'):
        check("daemon-reload")
        record['reloaded'] = True
        runs.atomic(manifest, json.dumps(record))
    if a.set == "dnd":
        runs.mkdir(registry_root / "dnd/deliver-queue")
    for timer in active:
        check("enable", "--now", timer)
        check("is-active", timer)
    record['complete'] = True
    runs.atomic(manifest, json.dumps(record))
    print("安裝完成；尚需等下一輪 heartbeat／journal 驗證")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"停止：{error}；若已有 manifest，使用 --rollback --apply --reviewed 回復。", file=sys.stderr)
        sys.exit(1)
