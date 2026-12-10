#!/usr/bin/env bash
# herdr-agents-status.sh 參數檔測試：優先序（環境變數 > session scope.conf > repo fallback.conf）、
# 設定行不當 shell 執行、上限與可派段跟著參數走、bd export 新鮮快照與退回匯出檔。
# working 沒監看：只提醒本 session 登記，或未登記但有名稱的 pane；全部仍計入上限。
# 用假 herdr、假 bd，不碰真的 Herdr 與 .beads。
set -u
HERE=$(cd "$(dirname "$0")" && pwd); SCRIPT=${STATUS_TEST_SCRIPT:-$HERE/../herdr-agents-status.sh}
W=$(mktemp -d "${TMPDIR:-/tmp}/agents-status-conf.XXXXXX") || exit 1
[[ -d $W && $W == */agents-status-conf.* ]] || exit 1
trap 'rm -rf -- "$W"' EXIT
fail=0; pass() { printf 'ok   %s\n' "$1"; }; bad() { printf 'FAIL %s\n' "$1"; fail=1; }
cat >"$W/herdr" <<'H'
#!/usr/bin/env bash
case "$1 $2" in
"agent list")
    [[ ${FAKE_HERDR:-ok} == down ]] && exit 1
    if [[ ${FAKE_HERDR:-ok} == ownership ]]; then
        printf '%s' '{"result":{"agents":[{"pane_id":"w99:p1","agent":"codex","agent_status":"working","workspace_id":"w"},{"pane_id":"w99:p2","name":"named-lh67","agent":"codex","agent_status":"working","workspace_id":"w"},{"pane_id":"w99:p3","agent":"codex","agent_status":"working","workspace_id":"w"},{"pane_id":"w99:p4","name":"other-lh67","agent":"codex","agent_status":"working","workspace_id":"w"}]}}'
    else
        printf '%s' '{"result":{"agents":[{"pane_id":"w1:p1","agent":"codex","agent_status":"working","workspace_id":"w"},{"pane_id":"w1:p2","agent":"codex","agent_status":"working","workspace_id":"w"}]}}'
    fi
    [[ ${FAKE_HERDR:-ok} == partial ]] && exit 1
    : ;;
*) : ;;
esac
H
chmod +x "$W/herdr"
# 假 bd：只認 --readonly export -o <檔>，把匯出檔的 A 改名「A-新鮮」寫過去；FAKE_BD=fail 失敗、slow 睡過逾時
cat >"$W/bd" <<'B'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${FAKE_BD_LOG:?}"
case ${FAKE_BD:-ok} in fail) exit 1 ;; slow) sleep 5 ;; esac
[[ $1 == --readonly && $2 == export && $3 == -o && -n ${4:-} ]] || exit 2
sed 's/"title":"A"/"title":"A-新鮮"/' "${FAKE_BD_SRC:?}" >"$4"
B
chmod +x "$W/bd"
mkdir -p "$W/bg/sessions/test-status-0001" "$W/bg/runs"
printf '{"v":1,"ev":"session_start","ts":"%s","session_id":"test-status-0001","uid":%s}\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$(id -u)" >"$W/bg/runs/test-status-0001.jsonl"
# 第三行故意放 $(touch …)：只能被當字串讀，不能執行
# shellcheck disable=SC2016
printf '%s\n' "FALLBACK_WORKING_CAP=3   # 註解要去掉" 'FALLBACK_SCOPE_NAME=repo名' 'FALLBACK_SCOPE_ROOTS="$(touch '"$W"'/pwned) up"' >"$W/bg/fallback.conf"
printf '%s\n' 'FALLBACK_SCOPE_ROOTS="up"' "FALLBACK_SCOPE_NAME='升級'" >"$W/bg/sessions/test-status-0001/scope.conf"
printf '%s\n' '{"id":"up.a","title":"A","status":"open","labels":["agent-ready"],"metadata":{"contract_confirmed":"up.a@2026-10-17","lane":"fix","sev":2,"urg":2,"cx":"S"}}' \
	'{"id":"other.b","title":"B","status":"open","labels":["agent-ready"],"metadata":{"contract_confirmed":"other.b@2026-10-17"}}' >"$W/i.jsonl"
# 呼叫者環境裡的 FALLBACK_*／HERDR_ACTIVE_FILE 都清掉，結果才穩定
clear=(-u HERDR_ACTIVE_FILE); while IFS='=' read -r k _; do [[ $k == FALLBACK_* ]] && clear+=(-u "$k"); done < <(env)
# run 的參數是放在腳本前面的命令（例如 env K=V）；腳本自己的參數放 ARGS
ARGS=()
run() { env "${clear[@]}" HERDR_BIN="$W/herdr" HERDR_WORKSPACE_ID=w HERDR_PANE_ID=w:0 \
	CLAUDE_CODE_SESSION_ID=test-status-0001 BACKGROUND_TASK_ROOT="$W/bg" FALLBACK_BEADS_JSONL="$W/i.jsonl" \
	BD_BIN="$W/bd" FAKE_BD_LOG="$W/bd.log" FAKE_BD_SRC="$W/i.jsonl" "$@" bash "$SCRIPT" ${ARGS[@]+"${ARGS[@]}"} 2>&1; }
out=$(run)
if [[ $out == *"working＋blocked 2／上限 3"* ]]; then pass "repo 檔的上限生效並去掉行尾註解"; else bad "repo 檔的上限生效並去掉行尾註解"; fi
if [[ $out == *"升級 範圍可派 1 件"* && $out != *repo名* ]]; then pass "session scope.conf 蓋過 repo 名稱"; else bad "session scope.conf 蓋過 repo 名稱"; fi
if grep -qE '可派 P.* up\.a ' <<<"$out" && [[ $out != *other.b* ]]; then pass "只列範圍內任務"; else bad "只列範圍內任務"; fi
if [[ $out == *"還能再派 1 個"* ]]; then pass "還能再派 1 個"; else bad "還能再派 1 個"; fi
# 相對 Beads 路徑以登記簿上層的 repo 為準；預設登記簿也須從子目錄向上找。
mkdir -p "$W/tools/nested"
ln -s "$W/bg" "$W/.background-task"
out=$(cd "$W/tools/nested" && run env FALLBACK_FRESH_EXPORT=0 FALLBACK_BEADS_JSONL=i.jsonl)
if [[ $out == *"升級 範圍可派 1 件"* ]]; then pass "子目錄 cwd 的相對 Beads 路徑"; else bad "子目錄 cwd 的相對 Beads 路徑"; fi
out=$(cd "$W/tools/nested" && run env -u BACKGROUND_TASK_ROOT FALLBACK_FRESH_EXPORT=0 FALLBACK_BEADS_JSONL=i.jsonl)
if [[ $out == *"升級 範圍可派 1 件"* ]]; then pass "子目錄 cwd 向上找到預設登記簿"; else bad "子目錄 cwd 向上找到預設登記簿"; fi
out=$(run)
# bd export 新鮮快照：成功就用快照、暫存檔用完刪；失敗或逾時退回匯出檔並提示；關掉就不叫 bd
if [[ $out == *A-新鮮* && $out != *匯出檔可能過舊* ]] && ! compgen -G "$W/bg/bd-export.*" >/dev/null; then pass "bd export 成功就用快照、暫存檔刪掉"; else bad "bd export 成功就用快照、暫存檔刪掉"; fi
out=$(run env FAKE_BD=fail)
if [[ $out == *"匯出檔可能過舊"* && $out != *A-新鮮* && $out == *"可派 P"*" up.a "* ]]; then pass "bd export 失敗退回匯出檔並提示"; else bad "bd export 失敗退回匯出檔並提示"; fi
out=$(run env FAKE_BD=slow FALLBACK_EXPORT_TIMEOUT=1)
if [[ $out == *"超過 1 秒"* ]] && ! compgen -G "$W/bg/bd-export.*" >/dev/null; then pass "bd export 逾時退回、暫存檔刪掉"; else bad "bd export 逾時退回、暫存檔刪掉"; fi
before=$(wc -l <"$W/bd.log"); out=$(run env FALLBACK_FRESH_EXPORT=0)
if [[ $(wc -l <"$W/bd.log") == "$before" && $out != *A-新鮮* && $out != *匯出檔可能過舊* ]]; then pass "FALLBACK_FRESH_EXPORT=0 不叫 bd"; else bad "FALLBACK_FRESH_EXPORT=0 不叫 bd"; fi
if [[ ! -e $W/pwned ]]; then pass "設定行不當 shell 執行"; else bad "設定行不當 shell 執行"; fi
out=$(run env FALLBACK_WORKING_CAP=2)
if [[ $out == *"上限 2"* && $out != *"有空位可派"* ]]; then pass "環境變數優先、滿了就不列可派"; else bad "環境變數優先、滿了就不列可派"; fi
# CAP 不是整數（含算術展開注入）：不能執行、要退回 10 並提示
# shellcheck disable=SC2016
out=$(run env 'FALLBACK_WORKING_CAP=n[$(touch '"$W"'/pwned2)0]')
if [[ ! -e $W/pwned2 && $out == *"上限 10"* && $out == *"設定值錯誤"* ]]; then pass "CAP 不是整數不執行、退回 10"; else bad "CAP 不是整數不執行、退回 10"; fi
# 值有引號時保留引號內的 # 與前導空白不影響路徑
printf '%s\n' 'FALLBACK_SCOPE_ROOTS= "up"' 'FALLBACK_SCOPE_NAME="Sprint #3"' >"$W/bg/sessions/test-status-0001/scope.conf"
out=$(run)
if [[ $out == *"Sprint #3 範圍可派 1 件"* ]]; then pass "引號內的 # 不當註解、前導空白去掉"; else bad "引號內的 # 不當註解、前導空白去掉"; fi
# --digest：改印每日清單並存到本 session 目錄；FALLBACK_DIGEST_DIR 可改目錄
# 檔名日期用 glob 比對：跑的時候剛好跨午夜也不會誤判
ARGS=(--digest); out=$(run); ARGS=()
if compgen -G "$W/bg/sessions/test-status-0001/digest-*.md" >/dev/null && [[ $out == *"## 今天要做"* && $out == *"## 明天到期"* && $out != *"可派 P"* ]]; then pass "--digest 存到 session 目錄"; else bad "--digest 存到 session 目錄"; fi
ARGS=(--digest); out=$(run env FALLBACK_DIGEST_DIR="$W/dg"); ARGS=()
if compgen -G "$W/dg/digest-*.md" >/dev/null; then pass "FALLBACK_DIGEST_DIR 生效"; else bad "FALLBACK_DIGEST_DIR 生效"; fi
cat >"$W/timeout" <<'T'
#!/usr/bin/env bash
if [[ $1 == 60 && ${3:-} == */worktree-sweep.py ]]; then exit 124; fi
exec /usr/bin/timeout "$@"
T
chmod +x "$W/timeout"
ARGS=(--digest); out=$(run env PATH="$W:$PATH" FALLBACK_FRESH_EXPORT=0); ARGS=()
if [[ $out == *"工作樹檢查逾時，略過"* && $out == *"## 今天要做"* && $out == *"## 明天到期"* ]]; then pass "工作樹逾時仍產生清單"; else bad "工作樹逾時仍產生清單"; fi
rm "$W/timeout"
# wait_pane 獨立於 defer／等人閘門：存在不列、關閉與非 pane 格式每輪列；範圍外與結案不列。
printf '%s\n' \
    '{"id":"up.live","status":"deferred","defer_until":"2099-01-01T00:00:00Z","metadata":{"wait_pane":"w1:p1"}}' \
    '{"id":"up.gone","status":"deferred","defer_until":"2099-01-01T00:00:00Z","metadata":{"wait_pane":"w1:p99"}}' \
    '{"id":"up.invalid","status":"open","metadata":{"wait_pane":"subagent-ba-cron"}}' \
    '{"id":"up.closed","status":"closed","metadata":{"wait_pane":"w1:p99"}}' \
    '{"id":"other.gone","status":"open","metadata":{"wait_pane":"w1:p99"}}' >"$W/i.jsonl"
for round in 1 2; do
    out=$(run env FALLBACK_FRESH_EXPORT=0)
    if grep -qE '⚠ wait_pane 指向已關閉的 pane +up.gone .*w1:p99' <<<"$out" && \
       grep -qE '⚠ wait_pane 指向已關閉的 pane +up.invalid .*subagent-ba-cron' <<<"$out" && \
       ! grep -qE '⚠ wait_pane 指向已關閉的 pane +(up.live|up.closed|other.gone) ' <<<"$out"; then
        pass "wait_pane 存在不列、關閉與非 pane 格式第 $round 輪都列"
    else bad "wait_pane 存在／關閉／非 pane 格式第 $round 輪"; fi
done
for mode in down partial; do
    out=$(run env FALLBACK_FRESH_EXPORT=0 FAKE_HERDR="$mode")
    if [[ $(grep -cF 'Herdr 不可用，略過 wait_pane 檢查' <<<"$out") == 1 && $out != *'⚠ wait_pane 指向已關閉的 pane'* ]]; then
        pass "Herdr $mode 不誤報 wait_pane，只列一次略過"
    else bad "Herdr $mode 不可用時的 wait_pane 檢查"; fi
done
# 只用暫存登記簿與假 ps，四種歸屬都確定沒有監看，不受真實主機程序影響。
mkdir -p "$W/bg/sessions/other-status-0001"
printf 'w99:p3\n' >"$W/bg/sessions/test-status-0001/panes.tsv"
printf 'w99:p4\n' >"$W/bg/sessions/other-status-0001/panes.tsv"
printf '#!/usr/bin/env bash\nexit 0\n' >"$W/ps"; chmod +x "$W/ps"
out=$(run env FAKE_HERDR=ownership PATH="$W:$PATH" FALLBACK_FRESH_EXPORT=0 FALLBACK_WORKING_CAP=3)
if grep -qE '^ok +w99:p1 +- +codex +working +監看=no +派工中=no ' <<<"$out"; then pass "未登記無名稱 working → ok"; else bad "未登記無名稱 working → ok"; fi
if grep -qE '^⚠ 在跑沒監看 +w99:p2 +named-lh67 +codex +working +監看=no +派工中=no ' <<<"$out"; then pass "未登記有名稱 working → ⚠"; else bad "未登記有名稱 working → ⚠"; fi
if grep -qE '^⚠ 在跑沒監看 +w99:p3 +- +codex +working +監看=no +派工中=yes ' <<<"$out"; then pass "本 session 登記無名稱 working → ⚠"; else bad "本 session 登記無名稱 working → ⚠"; fi
if grep -qE '^ok +w99:p4 +other-lh67 +codex +working +監看=no +派工中=other ' <<<"$out"; then pass "別 session 登記有名稱 working → ok"; else bad "別 session 登記有名稱 working → ok"; fi
if [[ $out == *"⚠ 超過同時上限"*"working＋blocked 4／上限 3"* ]]; then pass "四種 working pane 全部計入同時上限"; else bad "四種 working pane 全部計入同時上限"; fi
rm "$W/bg/sessions/test-status-0001/scope.conf"; printf '%s\n' 'FALLBACK_WORKING_CAP=3' >"$W/bg/fallback.conf"
out=$(run)
if [[ $out != *可派* ]]; then pass "沒設範圍就不提示可派"; else bad "沒設範圍就不提示可派"; fi
exit $fail
