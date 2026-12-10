#!/usr/bin/env bash
# 只在新建的臨時 Git 儲存庫執行；不觸碰實際工作樹。
set -Eeuo pipefail
script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
test_dir=$(mktemp -d)
if [[ ! -d "$test_dir" || "$test_dir" != "${TMPDIR:-/tmp}"/* ]]; then
    printf '臨時目錄不符，停止。\n' >&2; exit 1
fi
trap 'rm -rf -- "$test_dir"' EXIT
repo=$test_dir/repo
mkdir -p "$repo/.beads" "$test_dir/hooks"
git -C "$repo" init -q
git -C "$repo" config user.name test
git -C "$repo" config user.email test@example.invalid
git -C "$repo" config core.hooksPath "$test_dir/hooks"
printf 'one\n' > "$repo/.beads/issues.jsonl"
printf 'original\n' > "$repo/other"
git -C "$repo" add -- .beads/issues.jsonl other
git -C "$repo" commit -qm baseline
# 複製腳本，只替換固定工作樹與等待值，讓同一段邏輯在臨時 repo 執行。
sed -e "s|^repo=/home/repo_owner_acct/acme-arch$|repo=$repo|" \
    -e 's/^lock_retries=6$/lock_retries=10/' \
    -e 's/^lock_interval=5$/lock_interval=0.05/' \
    "$script_dir/commit-issues-jsonl.sh" > "$test_dir/subject.sh"
run() { bash "$test_dir/subject.sh" "$@"; }
head_before=$(git -C "$repo" rev-parse HEAD)
run --apply --reviewed
[[ $(git -C "$repo" rev-parse HEAD) == "$head_before" ]]
printf 'two\n' > "$repo/.beads/issues.jsonl"
printf 'staged\n' > "$repo/other"
git -C "$repo" add -- other
printf 'unstaged\n' >> "$repo/other"
index_before=$(sha256sum "$repo/.git/index")
run
[[ $(git -C "$repo" rev-parse HEAD) == "$head_before" ]]
[[ $(sha256sum "$repo/.git/index") == "$index_before" ]]
# 預覽及套用旗標必須成對。
if run --apply; then printf '單獨 --apply 不應成功\n' >&2; exit 1; fi
# 模擬 hook 只改工作檔：提交仍成功，index 等於 HEAD。
cat > "$test_dir/hooks/pre-commit" <<'HOOK'
#!/usr/bin/env bash
printf 'hook-export\n' >> .beads/issues.jsonl
HOOK
chmod +x "$test_dir/hooks/pre-commit"
run --apply --reviewed
[[ $(git -C "$repo" diff-tree --no-commit-id --name-only -r HEAD) == '.beads/issues.jsonl' ]]
[[ $(git -C "$repo" show HEAD:.beads/issues.jsonl) == two ]]
[[ $(cat "$repo/.beads/issues.jsonl") == $'two\nhook-export' ]]
git -C "$repo" diff --cached --quiet -- .beads/issues.jsonl
[[ $(git -C "$repo" diff --cached --name-only -- other) == 'other' ]]
[[ $(git -C "$repo" show :other) == staged ]]
[[ $(cat "$repo/other") == $'staged\nunstaged' ]]

# 模擬 hook 改寫並暫存：提交已產生，但要偵測反向暫存並報錯。
printf 'three\n' > "$repo/.beads/issues.jsonl"
cat > "$test_dir/hooks/pre-commit" <<'HOOK'
#!/usr/bin/env bash
printf 'hook-export\n' >> .beads/issues.jsonl
git add -- .beads/issues.jsonl
HOOK
head_before=$(git -C "$repo" rev-parse HEAD)
if run --apply --reviewed > "$test_dir/mismatch.log" 2>&1; then
    printf 'hook 留下反向暫存時不應成功\n' >&2; exit 1
fi
grep -q '提交已完成' "$test_dir/mismatch.log"
[[ $(git -C "$repo" rev-parse HEAD) != "$head_before" ]]
[[ $(git -C "$repo" show HEAD:.beads/issues.jsonl) == $'three\nhook-export' ]]
[[ $(git -C "$repo" show :.beads/issues.jsonl) == three ]]
[[ $(cat "$repo/.beads/issues.jsonl") == $'three\nhook-export' ]]
[[ $(git -C "$repo" show :other) == staged ]]
[[ $(cat "$repo/other") == $'staged\nunstaged' ]]
# 下一次一般 commit 若 hook 沒更新 index，會把舊內容一起提交。
next_tree=$(git -C "$repo" write-tree)
[[ $(git -C "$repo" show "$next_tree:.beads/issues.jsonl") == three ]]
# 只在測試 repo 處理殘留，以便繼續其他測試；腳本本身不修復 index。
git -C "$repo" add -- .beads/issues.jsonl
printf '#!/usr/bin/env bash\nexit 0\n' > "$test_dir/hooks/pre-commit"
head_before=$(git -C "$repo" rev-parse HEAD)
run --apply --reviewed
[[ $(git -C "$repo" rev-parse HEAD) == "$head_before" ]]
printf 'three\n' > "$repo/.beads/issues.jsonl"
touch "$repo/.git/index.lock"
if run --apply --reviewed > "$test_dir/lock.log" 2>&1; then
    printf '鎖被占用時不應成功\n' >&2; exit 1
fi
[[ $(grep -c 'index.lock 被占用' "$test_dir/lock.log") == 10 ]]
[[ -e "$repo/.git/index.lock" ]]
[[ $(git -C "$repo" rev-parse HEAD) == "$head_before" ]]
rm -- "$repo/.git/index.lock"
touch "$repo/.git/index.lock"
( sleep 0.12; rm -- "$repo/.git/index.lock" ) &
unlock_pid=$!
if ! run --apply --reviewed > "$test_dir/unlock.log" 2>&1; then
    wait "$unlock_pid"
    cat "$test_dir/unlock.log" >&2
    exit 1
fi
wait "$unlock_pid"
grep -q 'index.lock 被占用' "$test_dir/unlock.log"
[[ $(git -C "$repo" rev-parse HEAD) != "$head_before" ]]
head_before=$(git -C "$repo" rev-parse HEAD)
printf 'four\n' > "$repo/.beads/issues.jsonl"
for state in MERGE_HEAD CHERRY_PICK_HEAD rebase-merge rebase-apply; do
    touch "$repo/.git/$state"
    run --apply --reviewed
    [[ $(git -C "$repo" rev-parse HEAD) == "$head_before" ]]
    rm -- "$repo/.git/$state"
done
printf '#!/usr/bin/env bash\nexit 1\n' > "$test_dir/hooks/pre-commit"
if run --apply --reviewed; then printf 'hook 失敗時不應成功\n' >&2; exit 1; fi
[[ $(git -C "$repo" rev-parse HEAD) == "$head_before" ]]
printf '自測通過：無變更、預覽、旗標、隔離提交、hook、鎖與操作中跳過。\n'
