#!/usr/bin/env bash
# Codex 的 crontab 備援，預設預覽；只有 --apply --reviewed 寫使用者 crontab。
# 相依 uv、Python 3.14、crontab。紀錄／備份在 .background-task/install/<uid>/cron*，不印原表內容。
# 漂移／備份不符停止。回復：本命令 --rollback --apply --reviewed。
# timer 正常時備援自行略過；安裝前讀 docs/agents/agent-lifecycle.md，保留 stdout／stderr 稽核。
set -u
command -v uv >/dev/null 2>&1 || { printf '%s\n' '找不到 uv' >&2; exit 1; }
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 1
exec uv run --python 3.14 --no-project python "$script_dir/cron-install.py" "$@"
