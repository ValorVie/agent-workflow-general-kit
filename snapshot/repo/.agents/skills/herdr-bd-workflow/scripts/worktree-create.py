#!/usr/bin/env python3
"""在 acme-arch 建立部分取出的工作樹。

由 acme-manager 的呼叫者執行；預設列出計畫，--apply 才新增分支及工作樹。
保留 docs/records/<任務>，其他紀錄與 docs/report 不取出；需要時回主目錄查。
失敗不自動刪除已建立的工作樹或分支；檢查 git worktree list 後由操作者處理。
"""
import argparse
from pathlib import Path
import re
import subprocess
import sys


def git(root, *args, input=None):
    subprocess.run(['git', *args], cwd=root, input=input, check=True)


def patterns(task):
    return f'/*\n!/docs/records/*\n/docs/records/{task}/\n!/docs/report/\n'.encode()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('path', type=Path)
    ap.add_argument('branch')
    ap.add_argument('task')
    ap.add_argument('--base', default='HEAD')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    if not re.fullmatch(r'acme-arch-[a-z0-9]+(?:\.[a-z0-9]+)*', args.task):
        ap.error('任務代號格式不正確')
    root = Path(__file__).resolve().parents[4]
    git(root, 'check-ref-format', '--branch', args.branch)
    git(root, 'rev-parse', '--verify', args.base + '^{commit}')
    args.path = args.path.absolute()
    if args.path.exists() or args.path.is_symlink():
        ap.error('目標路徑已存在')
    print(f'工作樹 {args.path}；新分支 {args.branch}；基底 {args.base}；保留紀錄 {args.task}')
    if not args.apply:
        return
    git(root, 'worktree', 'add', '--no-checkout', '-b', args.branch, str(args.path), args.base)
    git(args.path, 'sparse-checkout', 'set', '--no-cone', '--stdin', input=patterns(args.task))
    git(args.path, 'read-tree', '-mu', 'HEAD')

if __name__ == '__main__':
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        print('停止：' + str(exc), file=sys.stderr)
        sys.exit(1)
