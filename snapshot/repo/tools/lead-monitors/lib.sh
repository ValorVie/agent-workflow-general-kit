# shellcheck shell=bash disable=SC2034  # LM_PY、LM_HOSTS 給 source 這支的監控腳本用
# 長期監控共用函式，只能被 source；不改呼叫端的 shell options。
# 監控介面：stdout 每個非空行＝一則告警；結束碼 0＝正常跑完；非 0＝監控自己失敗。摘要與除錯印 stderr。
# 身分：由 systemd 使用者層跑；要讀遠端主機時用 ssh 登入唯讀用的帳號，只跑唯讀命令。
LM_ROOT=${LEAD_MON_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}  # LEAD_MON_ROOT：在 worktree 試跑時指向放 .cache 的主工作目錄
LM_PY=${LEAD_MON_PYTHON:-/home/execuser/.local/share/uv/python/cpython-3.14-linux-x86_64-gnu/bin/python3.14}
LM_HOSTS=${LEAD_MON_HOSTS:-}

# 狀態檔目錄（可重建，撤除監控時一併清掉）
lm_state_dir() {
  local d="${LEAD_MON_STATE_ROOT:-$LM_ROOT/.cache/lead-monitors}/$1"
  mkdir -p "$d" && printf '%s' "$d"
}
lm_ssh() { timeout "${LM_SSH_TIMEOUT:-60}" "${LEAD_MON_SSH:-ssh}" -o BatchMode=yes -o ConnectTimeout=10 "$@"; }
lm_ts() { date +%H:%M; }
# 多行輸出併成一行告警（一則異常一則告警；行與行之間用「｜」接）
lm_join() { awk 'NR > 1 { printf "｜" } { printf "%s", $0 } END { if (NR) print "" }'; }
# 計數器：連續幾次才報。bump 印出新值；reset 歸零。
lm_streak_bump() { local n; n=$(cat "$1" 2>/dev/null || true); n=$(( ${n:-0} + 1 )); printf '%s\n' "$n" > "$1"; printf '%s' "$n"; }
lm_streak_reset() { printf '0\n' > "$1"; }
# 第一次跑時從舊監看的狀態檔接續（新舊並行比對用）；複製到一半被截斷的最後一行丟掉。
lm_seed() { # lm_seed <新檔> <舊檔>
  [ -e "$1" ] && return 0
  [ -r "$2" ] || return 1
  cp "$2" "$1" && { [ -z "$(tail -c1 "$1")" ] || sed -i '$d' "$1"; }
}
