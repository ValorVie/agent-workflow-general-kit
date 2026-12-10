#!/usr/bin/env bash
# disk-usage-snapshot.py 最小自測：假目錄樹拍兩次快照，diff 要看到長大的目錄、保留份數要生效、低空間門檻要印告警。
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
mkdir -p "$t/project/tools/lead-monitors" "$t/project/.agents/skills/herdr-bd-workflow/scripts"
cp "$here/disk-usage-snapshot.py" "$t/project/tools/lead-monitors/"
printf '%s\n' 'import sys; sys.exit(0)' > "$t/project/.agents/skills/herdr-bd-workflow/scripts/worktree-sweep.py"
py=(uv run -q --python 3.14 --no-project python -I "$t/project/tools/lead-monitors/disk-usage-snapshot.py")
mkdir -p "$t/root/a/b" "$t/snap"
export DISK_SNAP_DIR="$t/snap" DISK_SNAP_ROOT="$t/root" DISK_SNAP_KEEP=2 DISK_SNAP_MIN_FREE_G=0
out=$("${py[@]}" snapshot 2>/dev/null); [[ -z $out ]] || { echo "FAIL 門檻 0 不該告警：$out"; exit 1; }
sleep 61; head -c 3000000 /dev/zero > "$t/root/a/b/big"
"${py[@]}" snapshot 2>/dev/null >/dev/null
d=$("${py[@]}" diff --top 5); grep -q "/a/b$" <<<"$d" || { echo "FAIL diff 沒列出 a/b：$d"; exit 1; }
sleep 61; "${py[@]}" snapshot 2>/dev/null >/dev/null
files=("$t/snap"/du-*.tsv.gz); n=${#files[@]}; [[ $n -eq 2 ]] || { echo "FAIL 保留份數 $n≠2"; exit 1; }
out=$(DISK_SNAP_MIN_FREE_G=999999 "${py[@]}" snapshot 2>/dev/null); grep -q "門檻" <<<"$out" || { echo "FAIL 低空間沒告警"; exit 1; }
echo PASS
