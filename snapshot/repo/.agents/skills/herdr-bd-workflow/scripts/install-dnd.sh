#!/usr/bin/env bash
# 呼叫者（acme-manager（舊名 ctl-host-old）／execuser）→ Python，同一身分，不 ssh、不 sudo。
# Python 3.14、uv、systemctl；只寫自己的 user unit 目錄與 install/<uid>/dnd.json。
# 預設 preview；--apply --reviewed 才安裝／啟用 deliver.path，不啟動 bot。
# 自測涵蓋首次、重跑 no-op、漂移停止、rollback；--rollback --apply --reviewed 回復。
# 日誌在 stdout/stderr 與 manifest；成功後仍需由 Lead 驗 journal／實際送達。
set -e
command -v uv >/dev/null
dnd_script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec uv run --python 3.14 --no-project python "$dnd_script_dir/schedule-install.py" --set dnd "$@"
