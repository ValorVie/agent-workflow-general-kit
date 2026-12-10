#!/usr/bin/env bash
# 用途：由 ctl-host-old 的 execuser systemd user 執行 Git，僅提交
# acme-arch/.beads/issues.jsonl。預設預覽；--apply --reviewed 才寫入 Git。
# 需要 Bash、Git、date、sleep；Git hooks 照常執行。訊息由 journal 保存。
# Git 操作進行中則跳過；index.lock 超過等待次數或 Git 失敗則停止。
# 不 push；回復請參照同目錄 README.md，勿刪除他人的 index.lock。
set -u

repo=/home/repo_owner_acct/acme-arch
issue_file=.beads/issues.jsonl
lock_retries=6
lock_interval=5
apply=0
reviewed=0
for arg in "$@"; do
    case "$arg" in
        --apply) apply=1 ;;
        --reviewed) reviewed=1 ;;
        *) printf '不支援的參數：%s\n' "$arg" >&2; exit 2 ;;
    esac
done
if (( apply != reviewed )); then
    printf '套用須同時指定 --apply 與 --reviewed。\n' >&2
    exit 2
fi
for cmd in git date sleep; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        printf '缺少命令：%s\n' "$cmd" >&2; exit 1
    fi
done
if ! cd "$repo"; then printf '讀不到目標工作樹：%s\n' "$repo" >&2; exit 1; fi
# 預覽及狀態檢查不讓 Git 自動更新 index。
export GIT_OPTIONAL_LOCKS=0
if ! top=$(git rev-parse --show-toplevel) || [[ "$top" != "$repo" ]]; then
    printf 'Git 工作樹不符：%s\n' "$repo" >&2; exit 1
fi
if ! git ls-files --error-unmatch -- "$issue_file" >/dev/null 2>&1; then
    printf '目標不是已追蹤檔案：%s\n' "$issue_file" >&2; exit 1
fi
if ! index=$(git rev-parse --git-path index); then exit 1; fi

in_progress() {
    local state path
    for state in MERGE_HEAD rebase-merge rebase-apply CHERRY_PICK_HEAD; do
        if ! path=$(git rev-parse --git-path "$state"); then return 2; fi
        if [[ -e "$path" ]]; then
            printf 'Git 操作進行中（%s），跳過。\n' "$state"
            return 0
        fi
    done
    return 1
}
check_operation() {
    local rc
    if in_progress; then return 1; else rc=$?; fi
    if (( rc != 1 )); then exit "$rc"; fi
    return 0
}
if ! check_operation; then exit 0; fi
if git diff --quiet HEAD -- "$issue_file"; then
    printf '沒有變更，不提交：%s\n' "$issue_file"
    exit 0
else
    rc=$?
    if (( rc != 1 )); then printf '無法檢查目標差異。\n' >&2; exit "$rc"; fi
fi
if (( ! apply )); then
    printf '預覽：將僅提交 %s；不寫入 Git、不 push。\n' "$repo/$issue_file"
    exit 0
fi
for (( attempt=0; attempt<lock_retries; attempt++ )); do
    if [[ ! -e "$index.lock" ]]; then break; fi
    printf 'index.lock 被占用，等待 %s 秒（%s/%s）。\n' "$lock_interval" "$((attempt + 1))" "$lock_retries"
    sleep "$lock_interval" || exit 1
 done
if [[ -e "$index.lock" ]]; then
    printf 'index.lock 仍被占用，停止；未刪除鎖。\n' >&2; exit 1
fi
if ! check_operation; then exit 0; fi
if ! today=$(date +%F); then exit 1; fi
if git commit --only -m "chore(beads): 每日自動提交 issues.jsonl 匯出（$today）" -- "$issue_file"; then
    if git diff --cached --quiet -- "$issue_file"; then
        :
    else
        rc=$?
        if (( rc == 1 )); then
            printf '提交已完成，但 %s 暫存內容與 HEAD 不一致；未自動修改，請人工檢查。\n' "$issue_file" >&2
        else
            printf '提交已完成，但無法檢查 %s 的暫存內容（狀態 %s）；請人工檢查。\n' "$issue_file" "$rc" >&2
        fi
        exit "$rc"
    fi
    printf '已提交 %s；未 push。\n' "$issue_file"
else
    rc=$?
    printf '提交失敗（狀態 %s）；請查看 Git 錯誤及 journal。\n' "$rc" >&2
    exit "$rc"
fi
