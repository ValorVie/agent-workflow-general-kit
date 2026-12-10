#!/usr/bin/env bash
# systemd／crontab 共用入口；只寫本 repo 登記簿 inbox，不改 Beads 或服務。
# 用法：lead-tick.sh --all --kind fallback|digest；相依 uv、Python 3.14、Herdr、bd。
# 成功：heartbeat 更新；失敗：非零退出、看 journal。回復：停用 timer；資料保留供查核。
set -u
command -v uv >/dev/null 2>&1 || { printf '%s\n' '找不到 uv' >&2; exit 1; }
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 1
exec uv run --python 3.14 --no-project python "$script_dir/inbox.py" tick "$@"
