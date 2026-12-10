#!/usr/bin/env bash
# 用途：主控掛在背景的即時告警接收。有這個 session 訂閱的未讀告警就印出並結束，結束內容就是叫醒主控的訊息。
# 用法：bash alert.sh <session uuid>（Claude Code 用 Bash run_in_background）
# 身分：呼叫者本人（execuser），只讀 .background-task/alerts 與 sessions；不改任何東西（ack 是另一個命令）。
# 成功條件：印出 [自動告警…] 開頭的內容；已有同 session 的 listen 在跑時印說明後結束。
set -Eeuo pipefail
[[ $# -eq 1 ]] || { printf '用法：bash alert.sh <session uuid>\n' >&2; exit 2; }
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec uv run --python 3.14 --no-project python "$dir/monitor.py" listen --session "$1"
