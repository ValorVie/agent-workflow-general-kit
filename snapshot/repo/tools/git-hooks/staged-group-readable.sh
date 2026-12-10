#!/usr/bin/env bash
# 用途：commit 前把暫存區的檔案與所在資料夾補成群組可讀，避免 600／700 的檔被 commit 後
#       讓同群組的另一個帳號跑 git 時 Permission denied。
# 身分：以呼叫 git commit 的人執行；只改自己擁有的檔案與資料夾（chmod g+r／g+rx）。
# 異動：只動 group 位；不碰 other、不改群組、不加 ACL；.beads/ 底下一律略過。
# 結果：有補的印到 stderr；補不了（擁有者不是自己）列出路徑與修正命令並 exit 1。
# Rollback：chmod g-r／g-rx 該路徑即可，git 不記錄 group 位，不影響 commit 內容。
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"
me="$(id -u)"
declare -A seen_dir=()
fails=()

fix() { # fix <path> <need: r|rx>
  local p="$1" need="$2" mode owner g want=4
  mode="$(stat -c %a "$p")"
  owner="$(stat -c %u "$p")"
  g=$(( (8#$mode >> 3) & 7 ))
  if [ "$need" = rx ]; then want=5; fi
  if [ $(( g & want )) -eq "$want" ]; then return 0; fi
  if [ "$owner" = "$me" ]; then
    chmod "g+$need" "$p"
    printf '已補群組可讀：%s\n' "$p" >&2
  else
    fails+=("$p（擁有者 $(stat -c %U "$p")）；請擁有者執行：chmod g+$need '$root/$p'")
  fi
}

while IFS= read -r -d '' f; do
  case "$f" in .beads/*) continue ;; esac
  if [ ! -L "$f" ] && [ -f "$f" ]; then fix "$f" r; fi
  d="$(dirname "$f")"
  while [ "$d" != "." ] && [ "$d" != "/" ]; do
    if [ -z "${seen_dir[$d]:-}" ]; then
      seen_dir[$d]=1
      fix "$d" rx
    fi
    d="$(dirname "$d")"
  done
done < <(git diff --cached --name-only -z --diff-filter=ACMR)

if [ "${#fails[@]}" -gt 0 ]; then
  printf '群組不可讀且不是你擁有，已擋下 commit：\n' >&2
  printf '  %s\n' "${fails[@]}" >&2
  exit 1
fi
