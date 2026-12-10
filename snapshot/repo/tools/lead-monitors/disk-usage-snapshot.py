"""acme-manager 根磁碟每晚用量快照與差異（唯讀量測，只寫自己的快照目錄）。

用法（acme-manager／execuser）：
  python3.14 -I disk-usage-snapshot.py snapshot        # 排程用：存快照、清舊份、可用空間低於門檻印一行告警
  python3.14 -I disk-usage-snapshot.py diff [舊檔 新檔] [--top N]   # 問「容量用在哪」時：比最近兩份
  python3.14 -I disk-usage-snapshot.py top [--top N]   # 最新一份的大目錄

監控介面（monitor.py）：stdout 每行＝一則告警；結束碼 0＝正常跑完。摘要印 stderr。
ponytail: 以 execuser 跑 du，root 才讀得到的 /var/lib/docker、/root、sharedfs 快取量不到（11/11 實測合計約 4G，可忽略）；
要涵蓋就改由 root timer 跑同一支。du 掃 1,100 萬項約 15～30 分鐘，所以只在夜間跑、問的時候讀快照。
"""
import argparse, datetime, glob, gzip, os, shutil, subprocess, sys
from pathlib import Path

DIR = os.environ.get("DISK_SNAP_DIR", "/home/repo_owner_acct/acme-arch/.cache/lead-monitors/disk-usage-snapshot")
ROOT = os.environ.get("DISK_SNAP_ROOT", "/")
DEPTH = int(os.environ.get("DISK_SNAP_DEPTH", "4"))
KEEP = int(os.environ.get("DISK_SNAP_KEEP", "14"))
MIN_FREE_G = int(os.environ.get("DISK_SNAP_MIN_FREE_G", "50"))


def load(path: str) -> dict[str, int]:
    out = {}
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            kb, _, p = line.rstrip("\n").partition("\t")
            if kb.isdigit():
                out[p] = int(kb)
    return out


def snaps() -> list[str]:
    return sorted(glob.glob(os.path.join(DIR, "du-*.tsv.gz")))


def gib(kb: int) -> str:
    return f"{kb / 1048576:.1f}"


def snapshot() -> int:
    os.makedirs(DIR, exist_ok=True)
    free_g = shutil.disk_usage(ROOT).free // 2**30
    if free_g < 2:  # 快照本身約數 MB；空間幾乎沒了就只告警不寫
        print(f"acme-manager 根磁碟只剩 {free_g}G，快照略過")
        return 0
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    tmp = os.path.join(DIR, f".du-{stamp}.tmp")
    cmd = ["nice", "-n", "19", "ionice", "-c3", "du", "-xk", f"--max-depth={DEPTH}", ROOT]
    with gzip.open(tmp, "wt", encoding="utf-8") as fh, subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace") as r:
        for line in r.stdout:  # du 直接寫 fd 會繞過 gzip，所以經 Python 轉寫
            fh.write(line)
    if r.returncode not in (0, 1):  # 1＝有讀不到的目錄（非 root 正常）
        os.unlink(tmp)
        print(f"du 失敗 rc={r.returncode}", file=sys.stderr)
        return 1
    os.replace(tmp, os.path.join(DIR, f"du-{stamp}.tsv.gz"))
    for old in snaps()[:-KEEP]:
        os.unlink(old)
    sweep = Path(__file__).resolve().parents[2] / ".agents/skills/herdr-bd-workflow/scripts/worktree-sweep.py"
    env = dict(os.environ, DISK_SNAP_DIR=DIR)
    try:
        result = subprocess.run(["nice", "-n", "19", "ionice", "-c3", sys.executable, "-I", str(sweep), "--snapshot"], env=env, timeout=3600, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"工作樹快照失敗：{type(exc).__name__}")
        return 1
    if result.returncode:
        return result.returncode
    print(f"snapshot ok free={free_g}G keep={KEEP}", file=sys.stderr)
    if free_g < MIN_FREE_G:
        print(f"acme-manager 根磁碟剩 {free_g}G（門檻 {MIN_FREE_G}G）：python3.14 -I {os.path.abspath(__file__)} diff 看哪裡長了")
    return 0


def diff(old: str, new: str, top: int) -> None:
    a, b = load(old), load(new)
    rows = [(b.get(p, 0) - a.get(p, 0), p) for p in set(a) | set(b)]
    rows = [r for r in rows if r[0] != 0]
    # 只列「自己的變化不是全由單一子目錄造成」的路徑會太複雜；ponytail: 直接列深度 ≥2 的前 N 名，上層一起看。
    rows.sort(reverse=True)
    print(f"{os.path.basename(old)} → {os.path.basename(new)}（GiB，正＝變大）")
    for d, p in rows[:top]:
        print(f"{'+' if d > 0 else ''}{gib(d)}\t{gib(b.get(p, 0))}\t{p}")
    print("--- 變小最多")
    for d, p in sorted(rows)[:min(10, top)]:
        print(f"{gib(d)}\t{gib(b.get(p, 0))}\t{p}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["snapshot", "diff", "top"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--top", type=int, default=30)
    a = ap.parse_args()
    if a.cmd == "snapshot":
        return snapshot()
    s = a.files or snaps()
    if a.cmd == "top":
        if not s:
            sys.exit("還沒有快照")
        data = load(s[-1])
        print(os.path.basename(s[-1]))
        for p, kb in sorted(data.items(), key=lambda x: -x[1])[:a.top]:
            print(f"{gib(kb)}\t{p}")
        return 0
    if len(s) < 2:
        sys.exit("快照不到兩份，還不能比")
    diff(s[-2], s[-1], a.top)
    return 0


if __name__ == "__main__":
    sys.exit(main())
