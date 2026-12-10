#!/bin/sh
# agy（Antigravity CLI）把 Beads 工作脈絡帶進對話，時機向 Claude Code 看齊。
#
# Claude Code 在啟動、接續、清除、壓縮後都會帶入。agy 的 SessionStart 只在全新
# 對話觸發，接續舊對話不觸發，也沒有壓縮事件（2026-12-04 在 agy 1.5.23 實測）。
# 所以這支接兩個事件：
#   SessionStart   全新對話，一定帶。
#   PreInvocation  每回合第一次呼叫模型時：這筆對話沒帶過，或距離上次超過
#                  REFRESH_MIN 分鐘，就再帶一次。
#
# 由 .agents/hooks.json 呼叫：agy 從 stdin 送事件 JSON，這支從 stdout 回 JSON。
# 目標 shell 是 POSIX sh；需要 jq 與 bd。執行身分是開 agy 的那個使用者。
# 只讀 Beads，只寫自己的狀態目錄。任何一步失敗都回 {}，不擋 agy。
#
# ponytail: agy 沒有壓縮事件，用「超過 REFRESH_MIN 分鐘就再帶一次」近似。
# 上限：壓縮之後最多 REFRESH_MIN 分鐘看不到 Beads 脈絡。agy 有壓縮事件後改接事件。

REFRESH_MIN=${BEADS_AGY_REFRESH_MIN:-120}
STATE_DIR=${BEADS_AGY_STATE_DIR:-$HOME/.cache/beads-agy-context}
STATE_KEEP_DAYS=30

nothing() {
  echo '{}'
  exit 0
}

input=$(cat)
{
  read -r event
  read -r conv
  read -r root
  read -r inv
} <<EOF
$(printf '%s' "$input" | jq -r '.hookEventName // "", .conversationId // "", .rootConversationId // "", (.invocationNum // 0)' 2>/dev/null)
EOF

# 對話編號會拿來當檔名，只收英數與連字號。
case "$conv" in
  '' | *[!A-Za-z0-9-]*) nothing ;;
esac
# 子代理的對話不帶，Claude Code 也不會帶給子代理。
if [ -n "$root" ] && [ "$root" != "$conv" ]; then
  nothing
fi

state="$STATE_DIR/$conv"
case "$event" in
  SessionStart) ;;
  PreInvocation)
    [ "$inv" = "0" ] || nothing
    if [ -n "$(find "$state" -mmin "-$REFRESH_MIN" 2>/dev/null)" ]; then
      nothing
    fi
    ;;
  *) nothing ;;
esac

out=$(bd prime --hook-json 2>/dev/null |
  jq -c '.hookSpecificOutput.additionalContext | select(type == "string" and length > 0) | {injectSteps:[{systemMessage:{systemMessage:.}}]}' 2>/dev/null)
[ -n "$out" ] || nothing

# 狀態寫不進去時，PreInvocation 不帶，免得每一回合都重複帶。
# 用 touch，不用「: >檔案」：sh 對特殊內建命令的轉向失敗會直接結束整支腳本。
if ! { mkdir -p "$STATE_DIR" && touch "$state"; } 2>/dev/null; then
  [ "$event" = "SessionStart" ] || nothing
fi
find "$STATE_DIR" -type f -mtime "+$STATE_KEEP_DAYS" -delete 2>/dev/null

printf '%s\n' "$out"
