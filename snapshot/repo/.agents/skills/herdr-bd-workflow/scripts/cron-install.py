"""Codex 無 timer 時的使用者 crontab 備援；預設預覽，apply／rollback 都要 --reviewed。
保留原 crontab 的私有群組備份與 SHA；整份狀態漂移就停，不覆蓋新修改。
"""
import argparse
import hashlib
import importlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
runs = importlib.import_module("agent-runs")


def crontab(*args, text=None):
    return subprocess.run([os.environ.get("CRONTAB_BIN", "crontab"), *args], input=text, capture_output=True, text=True,
                          env=dict(os.environ, LC_ALL="C"))


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--reviewed", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    a = ap.parse_args()
    if a.apply and not a.reviewed:
        ap.error("apply 必須同時 --reviewed")
    result = crontab("-l")
    absent = result.returncode == 1 and "no crontab for" in result.stderr
    if result.returncode and not absent:
        raise RuntimeError("無法讀取 crontab，停止")
    current = "" if absent else result.stdout
    manifest = runs.root() / "install" / str(os.getuid()) / "cron.json"
    backup = runs.root() / "install" / str(os.getuid()) / "cron-before.txt"
    record = json.loads(manifest.read_text()) if manifest.exists() else None
    if record and sha(current) != record["installed_sha"]:
        raise ValueError("crontab 狀態漂移，停止")
    if a.rollback and not record:
        print("沒有本工具安裝紀錄，無需回復")
        return
    project = runs.root().resolve().parent
    script = Path(__file__).with_name("lead-tick.sh").resolve()
    env = ["env", "PATH=" + os.environ.get("PATH", ""), "HERDR_SOCKET_PATH=" + os.environ.get("HERDR_SOCKET_PATH", "")]
    if any(c in str(project) + shlex.join(env + [str(script)]) for c in "\n\r%"):
        raise ValueError("路徑／環境含 cron 特殊字元，停止")
    command = f"cd {shlex.quote(str(project))} && {shlex.join(env + ['bash', str(script), '--backup', '--all'])}"
    block = f"# BEGIN herdr-lead-tick\n14,44 * * * * {command} --kind fallback\n0 9 * * * {command} --kind digest\n# END herdr-lead-tick\n"
    if not record and "# BEGIN herdr-lead-tick" in current:
        raise ValueError("已有未知同名 block，停止")
    print(f"{'回復' if a.rollback else '安裝'}使用者 crontab，uid={os.getuid()}；只新增 2 行 lead-tick，timer 正常時備援略過。")
    print("不改 timer、hook、DB 或服務；備份與雜湊在 .background-task/install/；漂移停止。")
    if not a.apply:
        print("預覽，沒有異動；確認後加 --apply --reviewed")
        return
    if a.rollback:
        previous = backup.read_text()
        if sha(previous) != record["before_sha"]:
            raise ValueError("備份不符，停止")
        result = crontab("-r") if record["before_absent"] else crontab("-", text=previous)
        if result.returncode:
            raise RuntimeError("crontab 回復失敗，保留備份")
        runs.atomic(manifest.with_suffix(".rolled-back.json"), manifest.read_text())
        manifest.unlink()
        print("已回復；備份保留")
        return
    if record:
        print("已完成且狀態相符，無需異動")
        return
    installed = current + ("\n" if current and not current.endswith("\n") else "") + block
    runs.atomic(backup, current)
    runs.atomic(manifest, json.dumps(dict(before_sha=sha(current), before_absent=absent, installed_sha=sha(installed))))
    result = crontab("-", text=installed)
    if result.returncode:
        raise RuntimeError("crontab 安裝回應失敗；保留備份，人工讀回，勿重試")
    if crontab("-l").stdout != installed:
        raise RuntimeError("crontab 讀回不符，停止")
    print("已安裝備援；檢查 inbox/.cron-heartbeat")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"停止：{error}", file=sys.stderr)
        sys.exit(1)
