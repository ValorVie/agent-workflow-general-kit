#!/usr/bin/env bash
# 背景監看一個 Herdr 代理（Codex 或 Claude），停手或異常就結束，讓 Claude Code 的 run_in_background 通知 Lead 接手。
#
# 用法（一律用 run_in_background 掛著，不要在前景輪詢）：
#   bash <技能目錄>/scripts/herdr-watch-agent.sh <pane 或代理名> [--stall-min 15] [--max-min 360] [--interval 10] [--save 畫面檔] [--log 心跳檔] [--session 主控編號]
#     --stall-min  「卡住」判定：正規化後的畫面沒變、而且代理底下的子程序 CPU 也沒增加，連續幾分鐘（預設 15）
#     --max-min    最長監看分鐘（預設 360），到了印 TIMEOUT
#     --interval   幾秒看一次狀態（預設 10；只讀本機 Herdr socket 與 ps，不花 token）
#     --save       結束前把最後 80 行畫面存檔
#     --start-grace 送出 prompt 後多久內要看到開始（預設 120 秒）；之前看到的 idle／done 是上一輪留下的，不算停手
#     --log        每次檢查追加一行心跳（時間、狀態、畫面是否變、CPU 增量、Hook failed 次數），事後可看它卡在哪
#
# 結束時印一行：WATCH <結果> pane=… status=… detail=… hook_failed=… at=HH:MM:SS
#   STOPPED        這輪工作開始後（看過 working，或 completion_seq 變了）狀態變 idle／done，畫面底部沒有錯誤字樣
#                  （多半是正常做完；仍要讀報告確認）。--start-grace 秒內都沒看到開始也會結束，detail=沒看到開始
#   STOPPED_ERROR  狀態變 idle／done，畫面底部 15 行有錯誤字樣（斷線、額度、context 用完、panic…；detail 是命中的字）
#   BLOCKED        出現問題或確認畫面，要 Lead 看畫面決定，不盲目回答
#   UNKNOWN        連續兩次 unknown（Herdr 判斷不出來；herdr agent wait 預設不會因此返回）
#   GONE           連續兩次查不到代理（程序結束或 pane 被關）
#   STALLED        仍是 working，但畫面（拿掉計時器與狀態列）與子程序 CPU 都 --stall-min 分鐘沒動
#   TIMEOUT        超過 --max-min
# 只讀：herdr agent get／read、herdr pane process-info、ps；不送鍵、不改代理狀態。
# 為什麼要正規化畫面：Codex／Claude 工作中會一直刷新「Working (12m 3s …)」計時器，直接比畫面永遠不會判卡住。
# 為什麼要看子程序 CPU：長時間跑 pytest 時畫面可能久久不變，子程序在吃 CPU 就不算卡住。
# 自測：bash <技能目錄>/scripts/tests/test-herdr-watch-agent.sh
set -u
P=${1:?用法：herdr-watch-agent.sh <pane> [--stall-min N] [--max-min N] [--interval 秒] [--save 檔] [--log 檔]}; shift
STALL_MIN=15; MAX_MIN=360; INT=10; SAVE=; LOG=; GRACE=120
SID=${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-${CODEX_COMPANION_SESSION_ID:-}}}
while [[ $# -gt 0 ]]; do
	case $1 in
		--stall-min) STALL_MIN=$2; shift 2 ;;
		--max-min) MAX_MIN=$2; shift 2 ;;
		--interval) INT=$2; shift 2 ;;
		--save) SAVE=$2; shift 2 ;;
		--log) LOG=$2; shift 2 ;;
		--start-grace) GRACE=$2; shift 2 ;;
		--session) SID=$2; shift 2 ;;
		*) echo "未知參數：$1" >&2; exit 2 ;;
	esac
done
if [[ -n $SAVE && ( -e $SAVE || -L $SAVE ) ]]; then
	save_header=
	if [[ ! -L $SAVE && -f $SAVE && -r $SAVE ]]; then
		IFS= read -r save_header <"$SAVE" || [[ -n $save_header ]]
	fi
	if [[ $save_header != '# herdr-watch screen'* ]]; then
		printf '%s\n' '--save 是畫面存檔，不要指向報告檔；目標須為不存在的路徑，或有畫面標記的可讀一般檔。' >&2
		exit 2
	fi
fi
STALL_SEC=${HERDR_WATCH_STALL_SEC:-$((STALL_MIN * 60))}; MAX_SEC=${HERDR_WATCH_MAX_SEC:-$((MAX_MIN * 60))}
HERDR=${HERDR_BIN:-herdr}
ERR_RE='stream (error|disconnected)|unexpected status|rate.?limit|usage limit|quota|context (window|length)|conversation interrupted|panicked|exceeded|Hook failed|API Error|Request timed out'
start=$SECONDS; last_act=$SECONDS; last_sum=; last_cpu=; miss=0; unk=0; hookf=0; seq0=; seen=0
session_recorded=0

screen() { "$HERDR" agent read "$P" --source "$1" --lines "$2" 2>/dev/null; }
norm_sum() {	# 拿掉計時器、轉圈字元、狀態列與提示列後再算雜湊
	screen visible 40 | perl -CSD -ne 'next if /esc to (interrupt|cancel)|for shortcuts|Ask Codex|weekly \d+% left|Context \d+% left|Tip:|Worked for|tokens/;
		s/\d+(?:ms|h|m|s)\b/T/g; s/[\x{2800}-\x{28FF}\x{2722}-\x{273D}\x{25D0}-\x{25D3}\x{00B7}]//g; print' | cksum
}
child_cpu() {	# 代理主程序底下所有子孫程序的累計 CPU 秒數（不含代理主程序本身，它會因刷新計時器一直吃一點 CPU）
	if [[ -n ${HERDR_WATCH_CPU_CMD:-} ]]; then eval "$HERDR_WATCH_CPU_CMD"; return; fi
	local root
	root=$("$HERDR" pane process-info --pane "$PANE_ID" 2>/dev/null | grep -o '"foreground_process_group_id":[0-9]*' | cut -d: -f2)
	[[ -n $root ]] || { echo 0; return; }
	# times 欄位只有 Linux procps 有；改用 POSIX 的 time，Linux 是 [DD-]HH:MM:SS、macOS 是 MM:SS.ss，換算成整數秒
	ps -A -o pid=,ppid=,time= | awk -v r="$root" '
		function secs(v,   d, n, a, i, s) {
			d = 0; i = index(v, "-")
			if (i) { d = substr(v, 1, i - 1); v = substr(v, i + 1) }
			n = split(v, a, ":"); s = 0
			for (i = 1; i <= n; i++) s = s * 60 + a[i]
			return d * 86400 + s
		}
		{pp[$1]=$2; t[$1]=secs($3)}
		END{for (p in pp){q=pp[p]; while (q!="" && q!=0 && q!=r) q=pp[q]; if (q==r) s+=t[p]} printf "%d\n", s}'
}
finish() {	# $1 結果 $2 狀態 $3 detail
	if [[ -n $SAVE ]]; then	# blocked 時 recent-unwrapped 可能是空的（10/16 實測），退回讀目前畫面
		local saved_screen
		saved_screen=$(screen recent-unwrapped 80)
		[[ -n $saved_screen ]] || saved_screen=$(screen visible 60)
		printf '# herdr-watch screen pane=%s at=%s\n%s\n' "$P" "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$saved_screen" >"$SAVE"
	fi
	if [[ $1 == STOPPED && -n $SID ]]; then
		uv run --python 3.14 --no-project python "$SCRIPT_DIR/background-task.py" pane-close-delivered "$PANE_ID" --session "$SID" --apply || :
	fi
	printf 'WATCH %s pane=%s status=%s detail=%s hook_failed=%s at=%s\n' "$1" "$P" "${2:--}" "${3:--}" "$hookf" "$(date +%H:%M:%S)"
	exit 0
}
PANE_ID=$P
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
while :; do
	if j=$("$HERDR" agent get "$P" 2>/dev/null); then
		s=$(grep -o '"agent_status":"[a-z]*"' <<<"$j" | head -1 | cut -d'"' -f4)
		pid=$(grep -o '"pane_id":"[^"]*"' <<<"$j" | head -1 | cut -d'"' -f4); [[ -n $pid ]] && PANE_ID=$pid
		seq=$(grep -o '"completion_seq":[0-9]*' <<<"$j" | head -1 | cut -d: -f2); [[ -z $seq0 ]] && seq0=${seq:-none}
		[[ -n $seq && $seq != "$seq0" ]] && seen=1
	else s=; fi
	if [[ -n $SID && -n $s && $session_recorded == 0 ]]; then
		recorded=$(uv run --python 3.14 --no-project python "$SCRIPT_DIR/background-task.py" pane-record-session "$PANE_ID" --session "$SID" --agent-stdin <<<"$j" 2>/dev/null) || recorded=
		[[ $recorded == SESSION_RECORDED ]] && session_recorded=1
	fi
	case $s in
		idle|done)
			if ((seen == 0)); then
				(( SECONDS - start >= GRACE )) && finish STOPPED "$s" "沒看到開始（監看前已做完，或 prompt 沒送到；讀畫面確認）"
				sleep "$INT"; continue
			fi
			tail15=$(screen recent-unwrapped 80 | tail -15); [[ -n $tail15 ]] || tail15=$(screen visible 40 | tail -15); hookf=$(grep -c 'Hook failed' <<<"$tail15")
			hit=$(grep -oiE "$ERR_RE" <<<"$tail15" | grep -v -i 'hook failed' | head -1)
			[[ -n $hit ]] && finish STOPPED_ERROR "$s" "$hit"
			finish STOPPED "$s" ;;
		blocked) finish BLOCKED "$s" ;;	# 問問題不論是不是這輪開始後都要人看
		unknown) miss=0; unk=$((unk + 1)); ((unk >= 2)) && finish UNKNOWN "$s" ;;
		working) miss=0; unk=0; seen=1 ;;
		*) miss=$((miss + 1)); ((miss >= 2)) && finish GONE "${s:-none}" ;;
	esac
	if [[ $s == working ]]; then
		sum=$(norm_sum); cpu=$(child_cpu); changed=0
		if [[ $sum != "$last_sum" ]]; then changed=1; fi
		if [[ -n $last_cpu ]] && (( cpu - last_cpu >= 2 )); then changed=1; fi
		((changed)) && last_act=$SECONDS
		hookf=$(screen visible 40 | grep -c 'Hook failed')
		[[ -n $LOG ]] && printf '%s status=%s changed=%s cpu=%s hook_failed=%s\n' "$(date +%H:%M:%S)" "$s" "$changed" "$cpu" "$hookf" >>"$LOG"
		last_sum=$sum; last_cpu=$cpu
		(( SECONDS - last_act >= STALL_SEC )) && finish STALLED "$s" "畫面與子程序 CPU $(( (SECONDS - last_act) / 60 )) 分鐘沒動"
	fi
	(( SECONDS - start >= MAX_SEC )) && finish TIMEOUT "${s:--}"
	sleep "$INT"
done
