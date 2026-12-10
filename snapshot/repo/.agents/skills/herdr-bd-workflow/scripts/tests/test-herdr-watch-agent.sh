#!/usr/bin/env bash
# herdr-watch-agent.sh 自測：假的 herdr（讀狀態檔、畫面檔）驗證監看判定與畫面存檔。不碰真的 Herdr。
set -u
# timeout 是 GNU coreutils，macOS 沒有；改用 perl 的 alarm（逾時回非 0）
command -v timeout >/dev/null 2>&1 || timeout() { perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; }
D=$(cd "$(dirname "$0")/.." && pwd); W=$D/herdr-watch-agent.sh
T=$(mktemp -d); chmod 2775 "$T"; trap 'rm -rf "$T"' EXIT
cat >"$T/herdr" <<'H'
#!/usr/bin/env bash
F=$FAKE
printf '%s %s\n' "$1" "$2" >>"$F/calls"
case "$1 $2" in
	"agent get")
		if [[ -f $F/delay_get ]]; then rm -f "$F/delay_get"; sleep 1.2; fi
		if [[ -f $F/getfail ]]; then n=$(cat "$F/getfail"); if (( n > 0 )); then echo $((n - 1)) >"$F/getfail"; exit 1; fi; fi
		if [[ -f $F/statusseq ]]; then head -1 "$F/statusseq" >"$F/status"; (( $(wc -l <"$F/statusseq") > 1 )) && { tail -n +2 "$F/statusseq" >"$F/statusseq.t" && mv "$F/statusseq.t" "$F/statusseq"; }; fi
		[[ -f $F/status ]] || exit 1
		if [[ -f $F/seqseq ]]; then head -1 "$F/seqseq" >"$F/seq"; (( $(wc -l <"$F/seqseq") > 1 )) && { tail -n +2 "$F/seqseq" >"$F/seqseq.t" && mv "$F/seqseq.t" "$F/seqseq"; }; fi
		q=$(cat "$F/seq" 2>/dev/null || echo 7)
		printf '{"result":{"agent":{"agent_status":"%s","pane_id":"w9:p9","completion_seq":%s}}}\n' "$(cat "$F/status")" "$q" ;;
	"agent read")
		if [[ -f $F/empty_recent && ${5:-} == recent-unwrapped ]]; then exit 0; fi
		n=$(cat "$F/tick" 2>/dev/null || echo 0); echo $((n + 1)) >"$F/tick"
		if [[ -f $F/timer ]]; then printf '• Working (%sm %ss • esc to interrupt)\n' "$n" "$n"; fi
		cat "$F/screen" 2>/dev/null; [[ -f $F/grow ]] && echo "test line $n" ;;
	"pane process-info") echo '{"result":{"process_info":{"foreground_process_group_id":1}}}' ;;
esac
H
chmod +x "$T/herdr"
export HERDR_BIN=$T/herdr FAKE=$T HERDR_WATCH_STALL_SEC=10 HERDR_WATCH_MAX_SEC=12 BACKGROUND_TASK_ROOT=$T/registry
unset CLAUDE_CODE_SESSION_ID CODEX_THREAD_ID CODEX_COMPANION_SESSION_ID
fail=0
reset() { rm -f "$T/status" "$T/statusseq" "$T/seq" "$T/seqseq" "$T/getfail" "$T/tick" "$T/timer" "$T/screen" "$T/cpu" "$T/grow" "$T/calls" "$T/empty_recent" "$T/delay_get"; echo "some output" >"$T/screen"; }
run() {	# $1 期望結果 $2 說明 $3 期望 detail 含的字（可空） 其餘＝額外參數
	local want=$1 desc=$2 det=${3:-} out err; shift 3 2>/dev/null || shift $#
	out=$(timeout 40 bash "$W" p1 --interval 0.2 --start-grace 1 --log "$T/hb.log" "$@" 2>"$T/err"); err=$(cat "$T/err")
	set -- "$want" "$desc"
	case $out in "WATCH $1 "*) ;; *) echo "FAIL $1 — ${2}：實得 ${out:-（沒有輸出）}"; fail=1; return;; esac
	if [[ -n $det && $out != *"$det"* ]]; then echo "FAIL $1 — ${2}：detail 應含「${det}」，實得 $out"; fail=1; return; fi
	if [[ -n $err ]]; then echo "FAIL $1 — ${2}：有錯誤輸出 ${err:0:120}"; fail=1; else echo "ok   $1 — $2"; fi; }
reject_save() {
	local path=$1 desc=$2 out rc
	out=$(timeout 5 bash "$W" p1 --start-grace 0 --save "$path" 2>"$T/err"); rc=$?
	if [[ $rc == 2 && -z $out && ! -e $T/calls && $(cat "$T/err") == *'--save 是畫面存檔，不要指向報告檔'* ]]; then
		echo "ok   SAVE — $desc"
	else echo "FAIL SAVE — ${desc}：exit=${rc}，應在監看前拒絕"; fail=1; fi
}
check_screen() {
	if [[ $(head -1 "$1") == '# herdr-watch screen pane=p1 at='* && $(tail -n +2 "$1") == 'some output' ]]; then
		echo "ok   SAVE — $2"
	else echo "FAIL SAVE — ${2}：缺少標記或畫面內容錯誤"; fail=1; fi
}
# 所有 --save 反例只用暫存檔和假的 Herdr，不碰真實 pane 或報告。
reset; echo blocked >"$T/status"; printf '# 實作報告\n必須保留\n' >"$T/report.md"
before=$(sha256sum "$T/report.md"); reject_save "$T/report.md" "既有非標記檔拒絕"
if [[ $(sha256sum "$T/report.md") == "$before" ]]; then echo 'ok   SAVE — 報告 SHA 不變'; else echo 'FAIL SAVE — 報告被覆蓋'; fail=1; fi
reset; echo blocked >"$T/status"; printf '# herdr-watch screen pane=old\nold screen\n' >"$T/screen.txt"
run BLOCKED "既有標記檔允許覆蓋" '' --save "$T/screen.txt"; check_screen "$T/screen.txt" "覆蓋後仍有標記"
reset; echo blocked >"$T/status"; run BLOCKED "不存在的畫面檔允許建立" '' --save "$T/new-screen.txt"
check_screen "$T/new-screen.txt" "新檔有標記"
reset; echo blocked >"$T/status"; ln -s "$T/screen.txt" "$T/screen-link"
before=$(sha256sum "$T/screen.txt"); reject_save "$T/screen-link" "symlink 拒絕"
if [[ -L $T/screen-link && $(sha256sum "$T/screen.txt") == "$before" ]]; then echo 'ok   SAVE — symlink 與目標不變'; else echo 'FAIL SAVE — symlink 目標被覆蓋'; fail=1; fi
reset; echo blocked >"$T/status"; ln -s "$T/missing-target" "$T/broken-link"
reject_save "$T/broken-link" "失效 symlink 拒絕"
if [[ -L $T/broken-link && ! -e $T/missing-target ]]; then echo 'ok   SAVE — 未建立 symlink 目標'; else echo 'FAIL SAVE — 失效 symlink 被寫入'; fail=1; fi
reset; echo blocked >"$T/status"; mkdir "$T/save-dir"; reject_save "$T/save-dir" "目錄拒絕"
reset; echo blocked >"$T/status"; printf '# herdr-watch screen\n' >"$T/unreadable.txt"; before=$(sha256sum "$T/unreadable.txt")
chmod 000 "$T/unreadable.txt"; reject_save "$T/unreadable.txt" "不可讀檔拒絕"; chmod 664 "$T/unreadable.txt"
if [[ $(sha256sum "$T/unreadable.txt") == "$before" ]]; then echo 'ok   SAVE — 不可讀檔 SHA 不變'; else echo 'FAIL SAVE — 不可讀檔被覆蓋'; fail=1; fi
reset; echo blocked >"$T/status"; printf '# herdr-watch screen' >"$T/no-newline.txt"
run BLOCKED "標記末尾無換行仍可覆蓋" '' --save "$T/no-newline.txt"; check_screen "$T/no-newline.txt" "無換行標記可辨認"
reset; echo blocked >"$T/status"; touch "$T/empty_recent"
run BLOCKED "近期畫面空白仍退回目前畫面" '' --save "$T/fallback.txt"; check_screen "$T/fallback.txt" "標記不影響畫面退回"
# 假 CPU 命令要原樣交給監看腳本 eval，故意不在這裡展開
# shellcheck disable=SC2016
export HERDR_WATCH_CPU_CMD='cat "$FAKE/cpu" 2>/dev/null || echo 0'
reset; printf 'working\nworking\ndone\n' >"$T/statusseq"; run STOPPED "看過 working 後停手" "detail=-"
reset; printf 'working\nworking\ndone\n' >"$T/statusseq"
cat >"$T/uv" <<'UV'
#!/usr/bin/env bash
if [[ " $* " == *' pane-record-session '* ]]; then
	cat >"$FAKE/record-input"
	printf 'record\n' >>"$FAKE/record-calls"
	printf 'SESSION_RECORDED\n'
fi
UV
chmod +x "$T/uv"
PATH="$T:$PATH" run STOPPED "重用回應且只記一次" "detail=-" --session session-1234
if [[ $(wc -l <"$T/record-calls") == 1 ]] && grep -q '"agent_status":"working"' "$T/record-input"; then
	echo 'ok   SESSION — 只記一次並收到既有回應'
else echo 'FAIL SESSION — 次數或回應錯誤'; fail=1; fi
# 此案例須讀回兩次；固定模擬首次啟動 1.2 秒，給 5 秒測試寬限，監看程式不變。
reset; echo "done" >"$T/status"; printf '7\n8\n' >"$T/seqseq"; touch "$T/delay_get"; run STOPPED "沒看到 working 但 completion_seq 變了" "detail=-" --start-grace 5
reset; echo "done" >"$T/status"; run STOPPED "一直是上一輪的 done：等寬限後回報沒看到開始" "沒看到開始"
reset; printf 'working\nidle\n' >"$T/statusseq"; printf 'report written\n■ stream disconnected before completion\n' >"$T/screen"; run STOPPED_ERROR "出錯退回輸入列"
reset; echo blocked >"$T/status"; run BLOCKED "跳出確認畫面"
reset; echo unknown >"$T/status"; run UNKNOWN "連續兩次 unknown"
reset; printf 'working\ndone\n' >"$T/statusseq"; echo 1 >"$T/getfail"; run STOPPED "查狀態失敗一次不算消失" "detail=-"
reset; run GONE "連續查不到代理"
reset; echo working >"$T/status"; touch "$T/timer"; HERDR_WATCH_STALL_SEC=1 run STALLED "計時器在跳但內容與 CPU 沒動"
reset; echo working >"$T/status"; touch "$T/timer"
# shellcheck disable=SC2016
HERDR_WATCH_CPU_CMD='n=$(cat "$FAKE/cpu" 2>/dev/null || echo 0); echo $((n + 5)) >"$FAKE/cpu"; echo $((n + 5))' run TIMEOUT "子程序在吃 CPU 不算卡住"
reset; echo working >"$T/status"; touch "$T/timer" "$T/grow"; run TIMEOUT "畫面內容在變不算卡住"
if [[ -s $T/hb.log ]]; then echo "ok   心跳檔有 $(wc -l <"$T/hb.log") 行"; else echo "FAIL 心跳檔是空的"; fail=1; fi
if [[ $fail == 0 ]]; then echo "ALL PASS"; else echo "有失敗"; exit 1; fi
