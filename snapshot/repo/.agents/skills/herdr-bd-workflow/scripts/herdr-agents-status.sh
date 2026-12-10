#!/usr/bin/env bash
# 一次看完 Herdr 上各代理的狀態，標出需要接手的（兜底檢查用；建議每 30 分鐘由主 session 的排程叫一次）。只讀。
# 用法：bash herdr-agents-status.sh [--all] [--digest] [--session ID] [workspace]
# 身分：acme-manager（舊名 ctl-host-old） 上呼叫者本人（execuser／repo_owner_acct）；無 ssh、sudo 或降權。
# 讀技能程式、Beads 唯讀匯出與本 session 設定；只寫暫存快照／--digest 檔，沿用 devgroup 共用權限。
#   --all：Beads 段連閘門沒開而略過的任務也列（附原因）；兜底檢查不用。
#   --digest：Beads 段改印每日清單（今天要做、在等使用者、明天到期），另存
#     $FALLBACK_DIGEST_DIR/digest-YYYYMMDD.md（預設本 session 的 .background-task/sessions/<uuid>/）。
#   workspace 預設＝目前所在的 $HERDR_WORKSPACE_ID；沒有就列全部。呼叫者自己的 pane（$HERDR_PANE_ID）不列。
# 每個 codex／claude pane 一列：標記、pane、名稱、狀態、有沒有 herdr-watch-agent.sh 在監看、是否在「派工中」清單、最後一行畫面。
#   ⚠ 停手沒人接：狀態 idle／done／blocked、沒有監看，而且在派工中清單 → 該讀畫面與報告接手
#   ⚠ 在跑沒監看：working 沒監看，且本 session 登記或未登記但有名稱 → 用 run_in_background 重掛 herdr-watch-agent.sh
#   別 session 登記、未登記且無名稱的 working pane 只列 ok；working＋blocked 上限計數仍包含這些 pane。
#   ⚠ unknown：Herdr 判斷不出狀態 → 讀畫面
# 派工中清單：$HERDR_ACTIVE_FILE；沒設時用本 session 的 ./.background-task/sessions/<session uuid>/panes.tsv
#   （從目前目錄向上找 repo 根；uuid 取 $CLAUDE_CODE_SESSION_ID，再退 $CODEX_COMPANION_SESSION_ID）。
#   每行第一欄是 pane id（舊的一行一個 id 也相容）；派工時用同目錄的 background-task.py pane-add 登記、收尾 pane-rm。
#   不在清單的閒置 pane（審查完待命的）只列 ok；登記在別的 session 的 pane 標 派工中=other，只回報、不接手。
# 參數（給其他 repo／系統沿用，各自設值）：優先序 環境變數 > 本 session 的 sessions/<uuid>/scope.conf
#   > repo 的 .background-task/fallback.conf > 內建預設。檔案只認 FALLBACK_*=值 的行，不當 shell 執行。
#   FALLBACK_WORKING_CAP=10          同時在跑（working＋blocked，不含自己）的上限
#   FALLBACK_AGENT_KINDS="codex claude"  要列的代理種類
#   FALLBACK_BEADS_JSONL=.beads/issues.jsonl  相對路徑以登記簿上層的 repo 根為準
#   FALLBACK_FRESH_EXPORT=1          先 bd export 取當下快照（bd 自動匯出有節流，匯出檔常少最後幾筆寫入）；0＝直接讀匯出檔
#   FALLBACK_EXPORT_TIMEOUT=60       bd export 最多等幾秒；失敗或逾時退回匯出檔並列「⚠ 匯出檔可能過舊」
#   FALLBACK_DIGEST_DIR=             每日清單存哪個目錄；空＝本 session 的 sessions/<uuid>/
#   FALLBACK_DISPATCH_LABEL=agent-ready  可派任務要有的標籤（契約已確認）
#   FALLBACK_SCOPE_ROOTS="id id"     本 session 負責的 Beads 根任務；空＝不提示可派任務（只回報、不派範圍外的）
#                                    「!id」排除該任務與其子任務（交給別的 session 主控的分支）
#   FALLBACK_SCOPE_NAME=名稱          可派段顯示的範圍名稱
#   FALLBACK_UNOWNED=yes            本 session 轉告沒人負責的任務；全都沒開時各主控都列
# 任務 metadata lead_session（完整 session id）優先於範圍；歸別的活動主控時 Beads 段一律不列。
# 相依：herdr、ps、timeout 或 perl、python3（有 uv 時用 uv python find 3.14 找到的直譯器）；bd（新鮮快照用，$BD_BIN 可換）。
set -u
ALL=(); DIGEST=(); SESSION_ARG=""
while [[ ${1:-} == --all || ${1:-} == --digest || ${1:-} == --session ]]; do
	if [[ $1 == --all ]]; then ALL=(--all)
	elif [[ $1 == --digest ]]; then DIGEST=(--digest)
	else [[ -n ${2:-} ]] || exit 2; SESSION_ARG=$2; shift; fi
	shift
done
WS=${1:-${HERDR_WORKSPACE_ID:-}}; HERDR=${HERDR_BIN:-herdr}; SELF=${HERDR_PANE_ID:-}
SID=${SESSION_ARG:-${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-${CODEX_COMPANION_SESSION_ID:-}}}}
PY=(python3); command -v uv >/dev/null 2>&1 && py=$(uv python find 3.14 2>/dev/null) && PY=("$py")
BG=$("${PY[@]}" -c 'import importlib,sys; sys.path.insert(0, sys.argv[1]); print(importlib.import_module("agent-runs").root().resolve())' "$(dirname "$(readlink -f "$0")")") || exit 1
ACTIVE=${HERDR_ACTIVE_FILE:-$BG/sessions/${SID:-none}/panes.tsv}
load_conf() {
	local f=$1 k v
	[[ -f $f ]] || return 0
	while IFS= read -r line || [[ -n $line ]]; do
		[[ $line =~ ^[[:space:]]*(FALLBACK_[A-Z_]+)=(.*)$ ]] || continue
		k=${BASH_REMATCH[1]}; v=${BASH_REMATCH[2]%$'\r'}; v=${v#"${v%%[![:space:]]*}"}
		if [[ $v =~ ^\"([^\"]*)\" || $v =~ ^\'([^\']*)\' ]]; then v=${BASH_REMATCH[1]}
		else v=${v%%[[:space:]]#*}; v=${v%"${v##*[![:space:]]}"}; fi
		[[ -z ${!k+x} ]] && printf -v "$k" '%s' "$v"
	done <"$f"
}
load_conf "$BG/sessions/${SID:-none}/scope.conf"; load_conf "$BG/fallback.conf"
# timeout 是 GNU coreutils，macOS 用 perl；工單查詢逾時不擋其餘清單。
run_timeout() { if command -v timeout >/dev/null 2>&1; then timeout "$@"; else perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; fi; }
if [[ ${FALLBACK_TICKET_ISSUES:-0} == 1 && ${#DIGEST[@]} == 0 ]]; then
	run_timeout 60 "${PY[@]}" "$(dirname "$(readlink -f "$0")")/ticket_issues.py" --root "$BG" || printf '%s\n' '⚠ 工單 issue 查詢失敗'
fi
CAP=${FALLBACK_WORKING_CAP:-10}; KINDS=${FALLBACK_AGENT_KINDS:-codex claude}
# 數字參數先驗證：CAP 會進算術，不驗證會被當 shell 展開執行；壞值退回預設並提示
[[ $CAP =~ ^[0-9]+$ ]] || { echo "⚠ 設定值錯誤        FALLBACK_WORKING_CAP 不是整數，改用 10"; CAP=10; }
# 每日清單存檔目錄：沒設又找不到 session uuid 就只印不存（不寫到 sessions/none）
DDIR=${FALLBACK_DIGEST_DIR:-}; [[ -z $DDIR && -n $SID ]] && DDIR=$BG/sessions/$SID
(( ${#DIGEST[@]} )) && [[ -n $DDIR ]] && DIGEST+=(--digest-dir "$DDIR")
JSONL=${FALLBACK_BEADS_JSONL:-.beads/issues.jsonl}
[[ $JSONL == /* ]] || JSONL=$(dirname "$BG")/$JSONL
ETO=${FALLBACK_EXPORT_TIMEOUT:-60}
[[ $ETO =~ ^[0-9]+$ ]] || { echo "⚠ 設定值錯誤        FALLBACK_EXPORT_TIMEOUT 不是整數，改用 60"; ETO=60; }
# pgrep -af 只有 Linux 會印命令列，macOS 的 -a 是「含祖先程序」只印 PID；ps 加 -ww 避免 COLUMNS 截斷。
# shellcheck disable=SC2009 # 跨 macOS／Linux 取得命令列，不能改用 pgrep -af。
watchers=$(ps -A -ww -o pid=,args= 2>/dev/null | grep 'herdr-watch-agent\.sh' || true)
[[ -z ${HERDR_ACTIVE_FILE:-} && -z $SID ]] && echo "（找不到 session uuid：派工中清單讀不到，登記的 pane 只會標 other，不會標停手沒人接）" >&2
mine=""; [[ -f $ACTIVE ]] && mine=$(cut -f1 "$ACTIVE")
agents_json=$(mktemp "$BG/agents.XXXXXX" 2>/dev/null || mktemp) || exit 1
runs_json=""; snap=""; trap 'rm -f "$agents_json" ${snap:+"$snap"} ${runs_json:+"$runs_json"}' EXIT
chmod 664 "$agents_json" || exit 1
if ! "$HERDR" agent list >"$agents_json" 2>/dev/null; then : >"$agents_json"; fi
others=""; busy=(); [[ -f $ACTIVE ]] && busy+=("$ACTIVE")
for f in "$BG"/sessions/*/panes.tsv; do
	[[ -f $f && $f != "$ACTIVE" ]] || continue
	others+=$(cut -f1 "$f")$'\n'; busy+=("$f")
done
rows=$("${PY[@]}" -c '
import json,sys
ws,self_,kinds=sys.argv[1],sys.argv[2],sys.argv[3].split()
for a in json.load(sys.stdin)["result"]["agents"]:
    if a.get("agent") in kinds and (not ws or a.get("workspace_id")==ws) and a["pane_id"]!=self_:
        print(a["pane_id"], a.get("name") or "-", a.get("agent"), a.get("agent_status","?"))
' "$WS" "$SELF" "$KINDS" <"$agents_json" 2>/dev/null) && n=$(grep -cE ' (working|blocked)$' <<<"$rows" || true) || n="?"
[[ -n $rows ]] && while read -r p name kind s; do
	w=no; grep -qE "herdr-watch-agent\.sh ($p|$name)( |$)" <<<"$watchers" && w=yes
	act=no
	if grep -qxF -- "$p" <<<"$mine"; then act=yes; elif grep -qxF -- "$p" <<<"$others"; then act=other; fi
	last=$("$HERDR" agent read "$p" --source visible --lines 40 2>/dev/null | grep -vE '^\s*$|for shortcuts|Ask Codex|% left|Tip:|esc to (interrupt|cancel)|f2 to view|^\s*[>›❯]\s*$' | tail -1 | "${PY[@]}" -c 'import sys; print(sys.stdin.read()[:70], end="")')
	flag=ok
	case $s in
		idle|done|blocked) [[ $w == no && $act == yes ]] && flag="⚠ 停手沒人接" ;;
		working) [[ $w == no && ( $act == yes || ( $act == no && $name != - ) ) ]] && flag="⚠ 在跑沒監看" ;;
		unknown) flag="⚠ unknown" ;;
	esac
	printf '%-16s %-7s %-24s %-6s %-8s 監看=%-3s 派工中=%-5s %s\n' "$flag" "$p" "$name" "$kind" "$s" "$w" "$act" "${last# }"
done <<<"$rows"
# 只有本 session 有 scope.conf 才算子代理；沒有新登記時保持舊輸出。
if [[ -n $SID && -f $BG/sessions/$SID/scope.conf && $SID =~ ^[A-Za-z0-9-]{8,64}$ ]]; then
	runs_json=$(mktemp "$BG/runs.XXXXXX") || exit 1
	chmod 664 "$runs_json" || exit 1
	STALE=${FALLBACK_RUN_STALE_HOURS:-6}
	[[ $STALE =~ ^[0-9]+([.][0-9]+)?$ ]] || { printf '%s\n' '⚠ 設定值錯誤 FALLBACK_RUN_STALE_HOURS 改用 6'; STALE=6; }
	if "${PY[@]}" "$(dirname "$(readlink -f "$0")")/agent-runs.py" fallback --session "$SID" --stale-hours "$STALE" --issues "$JSONL" >"$runs_json"; then
		sub_n=$("${PY[@]}" -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["running_count"])' "$runs_json")
		"${PY[@]}" -c 'import json,sys; [print(w) for w in json.load(open(sys.argv[1]))["warnings"]]' "$runs_json"
		[[ $n =~ ^[0-9]+$ ]] && n=$((n + sub_n))
	else printf '%s\n' '⚠ 子代理登記簿讀取失敗'; fi
fi
# 同時在跑的代理上限（不含呼叫者自己）；讀不到 Herdr 時 n＝?、空位 0，不會提示可派
slots=0
if [[ $n =~ ^[0-9]+$ ]] && (( n > CAP )); then echo "⚠ 超過同時上限      working＋blocked ${n}／上限 ${CAP}：不再派新工，等收官"
else echo "同時在跑            working＋blocked ${n}／上限 ${CAP}"; [[ $n =~ ^[0-9]+$ ]] && slots=$((CAP - n)); fi
# Beads 裡在等人的任務：beads_waiting.py 讀 .beads/issues.jsonl 匯出檔（不逐件呼叫 bd：Dolt 忙時一件要上分鐘），
#   waiting-lead 的閘門（時間 defer_until、blocks 依賴、metadata wait_pane、gate_when 條件）都開了才列；規則見該檔開頭。
#   匯出檔可能落後幾分鐘。設了 FALLBACK_SCOPE_ROOTS 才做範圍內的狀態檢查（狀態不明）
#   與可派提示；範圍外的不提示（本 session 只做自己的範圍）。
#   wait_pane 無效或不在完整 agent list 時每輪列出；Herdr 失敗由共用 helper 只列一次略過。
# 新鮮快照：bd export（唯讀）寫到登記簿底下的暫存檔，用完刪；不寫 .beads/、不動它的權限。
#   失敗或逾時就退回匯出檔，並列出匯出檔的時間，讓人知道結果可能落後。
src=$JSONL
if [[ -f $JSONL && ${FALLBACK_FRESH_EXPORT:-1} == 1 ]]; then
	snap=$(mktemp "$BG/bd-export.XXXXXX" 2>/dev/null || mktemp)
	chmod 664 "$snap" || exit 1
	if run_timeout "$ETO" "${BD_BIN:-bd}" --readonly export -o "$snap" >/dev/null 2>&1 && [[ -s $snap ]]; then src=$snap
	else echo "⚠ 匯出檔可能過舊    bd export 失敗或超過 ${ETO} 秒，改讀 ${JSONL}（$(date -r "$JSONL" '+%m/%d %H:%M:%S')）"; fi
fi
SWEEP=()
if (( ${#DIGEST[@]} )); then
	sweep_script=$(dirname "$(readlink -f "$0")")/worktree-sweep.py
	if sweep=$(cd "$(dirname "$BG")" && run_timeout 60 "${PY[@]}" "$sweep_script" --digest 2>&1); then :
	else
		rc=$?
		if [[ $rc == 124 || $rc == 142 ]]; then sweep="⚠ 工作樹檢查逾時，略過"
		else sweep="⚠ 工作樹檢查失敗：$sweep"; fi
	fi
	queue_script=$(dirname "$BG")/tools/merge-deploy/queue_health.py
	if [[ -f $queue_script ]]; then
		if queue_result=$(run_timeout 120 "${PY[@]}" "$queue_script" 2>&1); then :
		else queue_result="⚠ PR 清單檢查失敗：$queue_result"; fi
		[[ -n $queue_result ]] && sweep+=$'\n'"$queue_result"
	fi
	ticket_script=$(dirname "$BG")/tools/ticket-flow/ticket_flow.py
	if [[ -f $ticket_script ]]; then
		if ticket_result=$(run_timeout 60 "${PY[@]}" "$ticket_script" digest 2>&1); then :
		else ticket_result="⚠ 工單狀態摘要失敗：$ticket_result"; fi
		[[ -n $ticket_result ]] && sweep+=$'\n'"$ticket_result"
	fi
	[[ -n $sweep ]] && SWEEP=(--digest-extra "$sweep")
fi
[[ -f $JSONL ]] && "${PY[@]}" "$(dirname "$(readlink -f "$0")")/beads_waiting.py" --jsonl "$src" --agents "$agents_json" \
	--session "$SID" \
	--dispatch-label "${FALLBACK_DISPATCH_LABEL:-agent-ready}" \
	--scope-roots "${FALLBACK_SCOPE_ROOTS:-}" --scope-name "${FALLBACK_SCOPE_NAME:-}" --slots "$slots" --runs "$runs_json" \
	${ALL[@]+"${ALL[@]}"} ${DIGEST[@]+"${DIGEST[@]}"} ${SWEEP[@]+"${SWEEP[@]}"} --busy ${busy[@]+"${busy[@]}"}
