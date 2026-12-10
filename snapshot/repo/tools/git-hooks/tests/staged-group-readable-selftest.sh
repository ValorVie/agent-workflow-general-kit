#!/usr/bin/env bash
# 自我檢查 staged-group-readable.sh：在臨時 repo 內驗證。
# 未涵蓋：「擁有者不是自己」的失敗路徑（沒有 sudo 無法造出他人擁有的檔），見交件報告。
set -euo pipefail
script="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/staged-group-readable.sh"
tmp="$(mktemp -d)"
if [ -z "$tmp" ] || [ ! -d "$tmp" ]; then exit 1; fi
trap 'rm -rf -- "$tmp"' EXIT
chmod 775 "$tmp"
cd "$tmp"
git init -q .
gmode() { stat -c %a "$1"; }
ok() { printf 'ok   %s\n' "$1"; }
ng() { printf 'FAIL %s\n' "$1" >&2; exit 1; }

# 無私有檔：安靜 exit 0
echo a > plain.txt; chmod 664 plain.txt; git add plain.txt
out="$("$script" 2>&1)" || ng "無私有檔應 exit 0"
[ -z "$out" ] || ng "無私有檔應安靜"
ok "無私有檔 exit 0 且安靜"

mkdir -p priv .beads "sp ace"
echo b > priv/f.txt; chmod 600 priv/f.txt; chmod 700 priv
(umask 077; echo c > .beads/x)
echo d > "sp ace/a b.txt"; chmod 600 "sp ace/a b.txt"; chmod 700 "sp ace"
ln -s priv/f.txt link
git add priv .beads "sp ace" link
"$script" 2>err.txt || ng "有私有檔時不應失敗"
[ "$(gmode priv/f.txt)" = 640 ] || ng "600 檔未補 g+r：$(gmode priv/f.txt)"
ok "600 檔被補"
[ "$(gmode priv)" = 750 ] || ng "700 資料夾未補：$(gmode priv)"
ok "700 資料夾被補"
[ "$(gmode .beads/x)" = 600 ] || ng ".beads 被動到"
ok ".beads 未被動"
[ "$(gmode "sp ace/a b.txt")" = 640 ] || ng "含空白檔名未處理"
ok "含空白檔名正確處理"
grep -q 'priv/f.txt' err.txt || ng "stderr 缺補檔訊息"
ok "stderr 有補檔訊息；符號連結無報錯"
if "$script" 2>&1 | grep -q .; then ng "重跑應安靜"; fi
ok "重跑等冪、安靜"
