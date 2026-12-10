#!/usr/bin/env bash
# user timer 安裝／回復：預設預覽；--apply --reviewed 才寫使用者全域設定。
# 相依 uv、Python 3.14、systemctl --user；上線前讀 docs/agents/agent-lifecycle.md。
# 未知既有 unit 或 SHA 漂移立即停止。回復：本命令 --rollback --apply --reviewed。
# 紀錄在 .background-task/install/<uid>/timer.json；執行與錯誤寫 stdout／stderr，適合 tee 留存。
set -u
command -v uv >/dev/null 2>&1 || { printf '%s\n' '找不到 uv' >&2; exit 1; }
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 1
exec uv run --python 3.14 --no-project python "$script_dir/schedule-install.py" "$@"
