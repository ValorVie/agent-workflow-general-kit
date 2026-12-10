#!/usr/bin/env bash
# codex-readback-exec.sh — 用實測過的唯讀讀回沙盒設定啟動 Codex 審查。
#
# 用途：讓 Codex（codex exec）能 SSH、查 DB、用 gcloud-ro 做唯讀讀回，但本機檔案系統
#       全部唯讀、只有指定的 scratchpad 目錄可寫、/home/execuser/sharedfs/secret-store 遮蔽、
#       不能要求跳出沙盒。設定值來自 2026-10-12 的 codex sandbox 實測（Codex CLI 0.162.1），
#       見 readonly-review-rules.md「Codex 沙盒補充」。
# 執行流程：預設只印出會執行的命令（preview）。加 --run 才真的啟動；啟動在前景，
#       呼叫端自行決定要不要放背景。最後一則訊息（報告）寫到 <輸出目錄>/<名稱>.last.md，
#       完整事件 log 寫到 <輸出目錄>/<名稱>.run.log。
# 實際異動：只寫 <輸出目錄> 下的兩個檔；Codex 在沙盒內也只能寫 <輸出目錄>。
# 相依：codex（0.162 以上，支援 permissions.* 設定）、bash 4、../read-model-role.sh。
# 用法：codex-readback-exec.sh <提示詞檔> <輸出目錄> <名稱> [--high] [--run]
#       模型與推理強度讀 ../models.conf 的 REVIEW；--high 改讀 REVIEW_HIGH。
# 成功條件：--run 時 codex 以 0 結束且 <名稱>.last.md 非空。
# 停止點：角色設定缺檔／缺鍵、提示詞檔不存在、輸出目錄不存在、名稱含 / 時結束。
# Rollback：沒有持久異動；要重跑就刪輸出檔再跑。
set -Eeuo pipefail

usage() {
  printf '用法：%s <提示詞檔> <輸出目錄> <名稱> [--high] [--run]\n' "${0##*/}" >&2
  exit 2
}

[ "$#" -ge 3 ] || usage
prompt_file="$1"
out_dir="$2"
name="$3"
shift 3
review_role=REVIEW
run=0
for arg in "$@"; do
  case "$arg" in
    --run) run=1 ;;
    --high) review_role=REVIEW_HIGH ;;
    *) usage ;;
  esac
done

script_dir=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
role_values=$(bash "$script_dir/../read-model-role.sh" "$review_role") || exit 2
mapfile -t role_values <<<"$role_values"
model=${role_values[0]}
effort=${role_values[1]}

[ -f "$prompt_file" ] || { printf '提示詞檔不存在：%s\n' "$prompt_file" >&2; exit 2; }
[ -d "$out_dir" ] || { printf '輸出目錄不存在：%s\n' "$out_dir" >&2; exit 2; }
case "$name" in */*|'') printf '名稱不能含 / 或為空\n' >&2; exit 2 ;; esac
case "$out_dir" in /*) ;; *) printf '輸出目錄要用絕對路徑\n' >&2; exit 2 ;; esac
command -v codex >/dev/null || { printf '找不到 codex\n' >&2; exit 2; }

fs_perm="{\":root\"=\"read\", \"$out_dir\"=\"write\", \"/home/execuser/sharedfs/secret-store\"=\"none\"}"
cmd=(codex exec
  -m "$model"
  -c "model_reasoning_effort=\"$effort\""
  -c 'approval_policy="never"'
  -c 'default_permissions="acme-readback"'
  -c "permissions.acme-readback.filesystem=$fs_perm"
  -c 'permissions.acme-readback.network.enabled=true'
  -c 'permissions.acme-readback.network.mode="full"'
  -C "$out_dir"
  --skip-git-repo-check
  -o "$out_dir/$name.last.md"
  -)

printf '將執行（stdin 餵入提示詞檔 %s）：\n' "$prompt_file"
printf '  %q' "${cmd[@]}"
printf '\n'

if [ "$run" -ne 1 ]; then
  printf '預覽模式，沒有啟動。加 --run 才執行。\n'
  exit 0
fi

"${cmd[@]}" <"$prompt_file" >"$out_dir/$name.run.log" 2>&1
rc=$?
if [ -s "$out_dir/$name.last.md" ]; then
  printf 'codex 結束碼 %d，報告：%s\n' "$rc" "$out_dir/$name.last.md"
else
  printf 'codex 結束碼 %d，但報告檔是空的：%s\n' "$rc" "$out_dir/$name.last.md" >&2
  [ "$rc" -eq 0 ] && rc=1
fi
exit "$rc"
