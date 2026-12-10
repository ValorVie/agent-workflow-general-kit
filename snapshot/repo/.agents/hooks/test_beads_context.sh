#!/usr/bin/env bash
# beads-context.sh 的自測：用假的 bd 與暫存狀態目錄，不碰真的 Beads 與 agy。
# 用法：bash .agents/hooks/test_beads_context.sh
set -u

here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$tmp/bin" "$tmp/state"
cat >"$tmp/bin/bd" <<'EOF'
#!/bin/sh
[ -n "${FAKE_BD_FAIL:-}" ] && exit 1
# 用 printf：dash 的 echo 會把 \n 展開成換行，JSON 就壞了。
printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"# Beads 工作脈絡\n測試"}}'
EOF
chmod +x "$tmp/bin/bd"

fail=0
run() { # run <stdin-json> [VAR=值 ...]
  local json=$1
  shift
  printf '%s' "$json" | env PATH="$tmp/bin:$PATH" BEADS_AGY_STATE_DIR="$tmp/state" "$@" sh "$here/beads-context.sh"
}
expect() { # expect <名稱> <inject|nothing> <實際輸出>
  local got=nothing
  case "$3" in *injectSteps*"Beads 工作脈絡"*) got=inject ;; esac
  [ "$3" = "{}" ] || [ "$got" = inject ] || got="非預期輸出：$3"
  if [ "$got" = "$2" ]; then
    echo "ok   $1"
  else
    echo "FAIL $1：預期 $2，得到 $got"
    fail=1
  fi
}
ev() { # ev <事件> <對話> [根對話] [invocationNum]
  printf '{"hookEventName":"%s","conversationId":"%s","rootConversationId":"%s","invocationNum":%s}' "$1" "$2" "${3:-$2}" "${4:-0}"
}

expect "全新對話一定帶" inject "$(run "$(ev SessionStart conv-a)")"
[ -f "$tmp/state/conv-a" ] || { echo "FAIL 帶入後要留狀態檔"; fail=1; }
expect "剛帶過，同一回合不再帶" nothing "$(run "$(ev PreInvocation conv-a)")"
expect "接續沒帶過的舊對話要帶" inject "$(run "$(ev PreInvocation conv-b)")"
expect "不是每回合第一次呼叫就不帶" nothing "$(run "$(ev PreInvocation conv-c conv-c 1)")"
touch -d '3 hours ago' "$tmp/state/conv-a"
expect "超過間隔再帶一次" inject "$(run "$(ev PreInvocation conv-a)")"
touch -d '10 minutes ago' "$tmp/state/conv-a"
expect "間隔內不帶" nothing "$(run "$(ev PreInvocation conv-a)")"
expect "間隔可以用變數調" inject "$(run "$(ev PreInvocation conv-a)" BEADS_AGY_REFRESH_MIN=5)"
expect "子代理的對話不帶" nothing "$(run "$(ev PreInvocation conv-sub conv-root)")"
expect "其他事件不帶" nothing "$(run "$(ev Stop conv-d)")"
expect "對話編號不合法不帶" nothing "$(run "$(ev SessionStart ../evil)")"
expect "輸入不是 JSON 不帶" nothing "$(run 'not json')"
expect "bd 失敗不帶" nothing "$(run "$(ev PreInvocation conv-e)" FAKE_BD_FAIL=1)"
[ ! -e "$tmp/state/conv-e" ] || { echo "FAIL bd 失敗時不該留狀態檔"; fail=1; }
touch -d '40 days ago' "$tmp/state/old-conv"
run "$(ev SessionStart conv-f)" >/dev/null
[ ! -e "$tmp/state/old-conv" ] || { echo "FAIL 超過保留天數的狀態檔要清掉"; fail=1; }
chmod 500 "$tmp/state"
expect "狀態寫不進去時每回合那一種不帶" nothing "$(run "$(ev PreInvocation conv-g)")"
expect "狀態寫不進去時全新對話照帶" inject "$(run "$(ev SessionStart conv-h)")"
chmod 700 "$tmp/state"

[ "$fail" -eq 0 ] && echo "全部通過" || echo "有失敗"
exit "$fail"
