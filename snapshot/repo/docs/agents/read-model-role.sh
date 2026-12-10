#!/usr/bin/env bash
# 用途：讀同目錄 models.conf 的一個角色，依序輸出模型、推理強度各一行。
# 用法：bash docs/agents/read-model-role.sh EXEC|REVIEW|INVESTIGATE|REVIEW_HIGH|SENSITIVE|SENSITIVE_REPORT|SENSITIVE_FALLBACK|EXEC_FALLBACK|REVIEW_FALLBACK|REVIEW_HIGH_FALLBACK
# 相依 Bash 4。只讀檔，不 source、不寫入；缺檔、缺鍵、重複或值格式錯誤回傳 2。
# 無異動，無須回復；只有兩個必要值皆有效才輸出。
set -euo pipefail
case "${1:-}" in EXEC|REVIEW|INVESTIGATE|REVIEW_HIGH|SENSITIVE|SENSITIVE_REPORT|SENSITIVE_FALLBACK|EXEC_FALLBACK|REVIEW_FALLBACK|REVIEW_HIGH_FALLBACK) role=$1 ;; *) exit 2 ;; esac
[[ $# == 1 ]] || exit 2
config=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/models.conf
[[ -f $config && -r $config ]] || { printf '角色設定無法讀取：%s\n' "$config" >&2; exit 2; }
model='' effort=''
value_pattern='^"([a-zA-Z0-9][a-zA-Z0-9._/-]*)"[[:space:]]*(#.*)?$'
while IFS= read -r line || [[ -n $line ]]; do
  [[ $line =~ ^[[:space:]]*([A-Z_]+)=(.*)$ ]] || continue
  key=${BASH_REMATCH[1]}; value=${BASH_REMATCH[2]%$'\r'}
  [[ $key == "MODEL_$role" || $key == "EFFORT_$role" ]] || continue
  if [[ ! $value =~ $value_pattern ]]; then
    printf '角色設定值格式錯誤：%s\n' "$key" >&2; exit 2
  fi
  value=${BASH_REMATCH[1]}
  if [[ $key == "MODEL_$role" && -z $model ]]; then model=$value
  elif [[ $key == "EFFORT_$role" && -z $effort ]]; then effort=$value
  else printf '角色設定鍵重複：%s\n' "$key" >&2; exit 2
  fi
done <"$config"
[[ -n $model && -n $effort ]] || { printf '角色缺少必要鍵：%s\n' "$role" >&2; exit 2; }
printf '%s\n%s\n' "$model" "$effort"
