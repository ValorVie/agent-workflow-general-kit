---
title: 三種通知模式與批准核對
type: reference
date: 2026-10-23
author: Codex EXEC
status: 待 Lead 審查與實機驗證
---

# 三種通知模式與批准核對

一般（normal）不推 Discord；通知（notify）推 🟡🔴；勿擾（dnd）只推 🔴。🟢 都只記本機。🟡 表示要使用者決定、可以等；🔴 表示等不了。批准請求與 Lead 回報行共用這個判斷，批准請求帶批准／拒絕按鈕；明確選項回報行帶各選項與「回終端機再說」。新發出的黃／紅通知另有「輸入回覆」，其他純通知只有這顆按鈕；`terminal_only=true` 的請求仍須回終端機，不附按鈕。需求來源是 Beads `acme-arch-racz` 與 `acme-arch-racz.1`；既有安全規則沿用 `acme-arch-e787`。

可調參數、預設值與一句話改法集中在[設定總表](settings.md)。本次未讀取現役設定，也未安裝或啟用任何服務。

本功能不接收 Discord 聊天文字，也不讓 bot 執行命令。正式切換、DB、SHAREDFS 與 root 權限仍受專案規則限制。程式已備妥，這份文件不代表已安裝、已啟用或已通過真實 Discord 驗收。

## 執行身分與檔案

本機為 `acme-manager`（舊名 `ctl-host-old`）。CLI 使用呼叫者身分；bot、送達服務與 timer 使用 `execuser` 的 systemd user service（使用者層服務），全程不升為 root。Codex 直推只支援 `execuser`；另一帳號的 Claude 可從共用收件匣接手。

設定放主 checkout 的 `.background-task/dnd.toml`，範本是 `templates/dnd.toml`。先取固定入口 `DND_PROJECT_DIR`，其次取 Claude hook 的 `CLAUDE_PROJECT_DIR`；都未指定時，取已載入 `dnd.py` 所在的專案。對這個絕對路徑執行 `git -C <專案> rev-parse --path-format=absolute --git-common-dir`，取共同目錄的上層作主 checkout，不以程序 cwd 或 payload.cwd 選專案，也不採用繼承的 GIT_DIR／GIT_COMMON_DIR／GIT_WORK_TREE。子工作樹、另一個巢狀 Git repo 或空登記簿不能改變這個位置。

CLI 與 DND 安裝器沿用上述入口；服務以 `BACKGROUND_TASK_ROOT` 明列同一登記簿絕對路徑。這個變數也供離線測試隔離資料，正式使用時不要指到測試副本。程式用 `tomllib` 讀設定，不把設定當 shell 命令執行。真實雙端入口傳遞仍待 Lead 實測。

| 位置（相對 `.background-task/dnd/`） | 用途 |
| --- | --- |
| `state.json` | normal／notify／dnd、到期與主控 session |
| `requests/`、`issued/` | 不可改寫的請求、發訊紀錄與內容雜湊 |
| `outbox/`、`sending/`、`posted/` | 待發、結果尚不明、已發訊息編號、文字與完整按鈕元件雜湊 |
| `decided/` | 永久保留的單次決定；批准／拒絕須有 `commit_status=committed` 與相符 accepted 稽核；`needs_review` 是未生效、待查，送達不搬走 |
| `deliver-queue/`、`failed/` | 送達觸發、失敗留存；下一輪 timer 重排 |
| `backlog/`、`backlog-done/` | 黃燈累積清單與已交回紀錄；各項保留原編號、來源 session、時間及內容 |
| `report-lines/`、`escalated/` | 完整回報行去重紀錄、原黃燈與升級紅燈的對照 |
| `items/<session>/`、`done/` | 待核對與已處理項目 |
| `checks/`、`reports/`、`log/`、`audit/` | 分類、執行報告、事件與按鈕稽核 |
| `summaries/`、心跳檔 | 每日摘要與 bot／timer 存活證據 |

一般目錄 2775、檔案 664。token 憑證例外：依設計保存在 git 外，由使用者自行輸入，不經代理轉手；目錄 0700、檔案 0600。這些檔案不可放進 Git、輸出或報告。

## 安裝前先預覽

以下命令由 `acme-manager / execuser` 在專案根目錄執行。先完成 REVIEW_HIGH 審查與實測安排；本次 EXEC 只跑預覽及使用替身的自測。

```bash
bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh
```

預覽列出三個目標 unit，不寫設定、不呼叫 systemctl。真正安裝使用同一命令加 `--apply --reviewed`；只啟用 `herdr-dnd-deliver.path`（監看送達目錄），不啟動 bot。原本的 timer 安裝器預設仍是 `--set timer`，兩組使用不同範本與 manifest（記錄已安裝檔案及雜湊的清單）。

安裝器拒絕覆蓋未知 unit。manifest 先記前態不存在、預計寫入的檔案及雜湊，再記檔案完成、daemon-reload 與安裝完成階段。部分安裝可用原 apply 命令續裝，或 rollback 後再安裝；檔案已寫、進度尚未寫回也能依意圖核對。完整安裝重跑會查狀態並安全略過。範本、現場檔案或回復前提不符就停止並保留 manifest，不刪除未知檔案。

Lead 實測時，先由使用者建立 Discord bot、私人伺服器與頻道，設定自己的 user ID、guild ID、channel ID。只開 View Channel、Send Messages、Read Message History；不開特權 intent（額外事件訂閱）、管理員或 Mention Everyone。

憑證須由使用者在終端機自行輸入。先準備 `~/.config/herdr-dnd/` 的 0700 目錄，再用不回顯的輸入管線：

```bash
systemd-ask-password -n 'Discord bot token' | systemd-creds encrypt --user --name=discord-bot-token - ~/.config/herdr-dnd/discord-bot-token.cred
```

token 加密存放在磁碟上；啟動時解密，經管線交給 bot，不寫成明文檔。unit 的 `ExecStart` 以 `execuser` 執行 Bash 與 `systemd-creds --user decrypt --name=discord-bot-token <密文檔> -`；`-` 表示輸出到 stdout（標準輸出），需要 systemd 256 起的 `--user` 支援。Bash 先確認解密完整成功，再以未匯出的變數及內建 `printf` 經管線傳入 bot 的 stdin（標準輸入），避免解密部分輸出後失敗時仍啟動 bot。啟動命令也設 `pipefail`，管線任一端失敗都回非零。bot 只讀一次便關閉 stdin，去掉頭尾空白；空值、多行或讀取錯誤都拒絕啟動，只記錯誤類型，不記內容。沒有 token 檔案的建立、覆寫或符號連結跟隨路徑，也不把 token 放進環境變數、命令列或 journal。來源：[systemd-creds 的 decrypt／--user](https://www.freedesktop.org/software/systemd/man/latest/systemd-creds.html)、[Bash 命令替換](https://www.gnu.org/s/bash/manual/html_node/Command-Substitution.html)。

為避免繼承 shell 選項而誤匯出或印出 token，unit 在 Bash 啟動前以 `UnsetEnvironment` 清除 `SHELLOPTS BASHOPTS BASH_ENV ENV`，並用 `bash --noprofile --norc` 停用 profile／rc 啟動檔；shell 片段另在解密前執行 `set +x +a`，關閉追蹤輸出與自動匯出。`--noprofile --norc` 不會單獨阻止非互動 Bash 載入 `BASH_ENV`，所以環境清除仍須保留。本機以假憑證、臨時 unit 分別注入 `SHELLOPTS=allexport` 與 `SHELLOPTS=xtrace`，修正後 cmdline／environ／journal 均未含假值；移除防護的對照版則分別在 environ／journal 命中假值。這項證據限上述兩種反例，不宣稱已窮盡所有啟動環境或能防同帳號惡意程式。來源：[Bash 的啟動環境變數](https://www.gnu.org/software/bash/manual/html_node/Bash-Variables.html)。

bot 執行時，token 存在它的記憶體裡，啟動用的 Bash 也持有未匯出變數。系統記憶體不足時，這些記憶體可能被換到 swap，這是任何執行中程式持有 token 的共同限制，本設計不另外處理。不能把「不寫成明文檔」當成明文絕不進入磁碟的保證。

### 已安裝舊範本時升級

沿用安裝器的 rollback（回復安裝前狀態）再安裝，不直接覆蓋舊 unit。以下命令由 `acme-manager / execuser` 在專案根目錄執行，應先完成 Lead 審查與安裝安排。安裝器依舊 manifest 的雜湊核對檔案；範本已變時直接重裝會停止。檔案或 manifest 漂移也停止，保留現場交 Lead 查明，不能刪 manifest 繞過檢查。

```bash
bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh --rollback
bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh --rollback --apply --reviewed
bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh
bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh --apply --reviewed
```

rollback 會停用 bot 與送達監看、刪除自己安裝且雜湊相符的三個 unit，並把舊 manifest 留為 `install/<uid>/dnd.rolled-back.json`；密文憑證、設定、待送請求與稽核都保留。重新安裝只啟用送達監看，不啟動 bot。成功時安裝器顯示「安裝完成」，新 bot unit 的 `ExecStart` 使用解密成功檢查及 stdin 管線，重跑顯示「無需異動」。安裝失敗時停止，依同一 manifest 執行上述 rollback；若要退回舊版本，由 Lead 用先前版本的範本重新安裝。升級完成後回本文件「切換、查看、回一般」，由 Lead 安排真實 bot 驗證。

## 切換、查看、回一般

由 `acme-manager / execuser` 的原主控在專案根目錄執行。`<session>` 是完整主控 session ID，`<到期時間>` 必須是未來且含時區的 ISO 8601 時間，例如 `2026-10-27T09:00:00+08:00`。先預覽，再核對正式工作包已收尾後加 `--reviewed`；這個旗標不擴大批准。

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py mode --mode notify --session <session> --until <到期時間>
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py mode --mode dnd --session <session> --until <到期時間>
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py status
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py off --session <session>
```

`on` 仍是開勿擾的相容入口，也須給 `--until`；`off` 與 `mode --mode normal` 都回一般。通知與勿擾之間切換，先結束原模式、交回清單，再開新模式。到期統一存成 UTC；相同模式、相同時間的不同時區寫法重跑不重開。舊狀態只有 `enabled=true` 時按 dnd 解讀；不自動改寫現役檔，後續切換須明訂到期。

成功條件：`status` 的 mode、until 與原主控相符，bot 心跳正常。缺 scope、密文憑證、unit，雜湊漂移、到期無效、正式工作包未收尾或別的主控管理，都停止。預覽不操作服務、不寫狀態；真正切換會以呼叫者操作使用者層 bot 服務與 `.background-task/`，不升為 root。

到期後，推送立刻按一般模式處理；下一輪既有半小時兜底完成 `off` 收尾，將累積清單寫進各發訊主控的 dnd inbox（收件匣）。不另裝到期 timer。手動結束立即交回；off 最多等 60 秒讓 bot 移除舊按鈕，再停 bot。原決定與稽核保留。

狀態讀取或專案定位失敗時，通知流程視為關閉並告警；不把狀態錯誤當成批准。

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py doctor
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py off --reviewed
```

損壞狀態須先 doctor，確認後才執行修復；原始位元組保存在 `state.corrupt-*`，未決請求與稽核保留。不能定位時先修正固定專案入口，不能用關閉命令猜測修復。

## 黃燈累積與升紅燈

勿擾的黃燈批准請求與回報行只進 `backlog/`，不推、不自行決定。通知模式黃燈按鈕逾時，也先進清單再留下 expire 決定；expire 只表示按鈕失效，任務仍待決。模式結束後，各項寫回發訊主控的 inbox，附來源 session、時間、內容及原編號。清單使用獨立的處理編號，因此原本的逾時決定即使已 consume（讀取並標記已處理），也不會吞掉清單。

批准請求預設黃燈；明確紅燈須給既有 reason。可加 `deadline`，未決且距截止預設 60 分鐘時，bot 每 5 秒或兜底會另建紅燈，理由為 window_blocker。新紅燈連回原編號，原請求與雜湊不改；舊按鈕取消，不會同時批准兩份。通知及勿擾都推這一次紅燈。已批准、拒絕、取消或已過截止的請求不升級；黃燈按鈕先逾時仍可在真正截止前升級。修改提前時間用 `timeouts.escalate_before_minutes`。

升級先保留待決清單、保存舊件的取消，再建立及排送新件；新件若未建成，模式結束時仍可交回待決事項。送出、點選與 consume 都核對原件已取消或逾時、內容雜湊及新舊對照。取消寫入失敗時，新件不能送出或接受決定。中斷後沿同一新編號復原；若舊件已被使用者決定，取消未完成的升級件，不讓兩件都生效。

切換或結束模式時，尚未送出的黃／紅回報、系統事件與未決請求交回來源 inbox，再清 outbox；即使切到仍可推送的新模式，也採本機交回，不重新推送。已提交的使用者決定繼續走本機送達，與禁止新 Discord 推送分開；缺觸發檔會補建，失敗留在 failed，正常模式的既有兜底仍會重排。決定送達成功前不刪唯一觸發。

清單核對整條升級鏈的原件與新件：任一件有內容相符、已提交的批准／拒絕／選項決定，就不再交回待決事項。同一未決鏈只交回一項，優先保留原件的來源編號；未成功提交的決定不解除待決，清單列出相關編號並標為待查。原始決定與歷史紀錄保留。

inbox 成功後才搬走來源，因此升級鏈任一來源已在 backlog-done，就代表該鏈已交回；來源只搬走一半時重跑不另建待決項目，也不增加通知序號。

`dnd.py deliver` 命令列、結束模式與兜底使用同一送達函式，一般／到期模式仍可交回已提交決定；`health` 與 `summary` 的模式限制保留。共用鎖只協調本機的 done（已處理）檢查、項目／inbox 寫入與認領；`consume` 使用同一把鎖。另一程序已清掉觸發就略過，不重建項目或搬移不存在的檔案。

本機通知完成後，觸發移到 `delivering/`，記錄 owner（本次認領識別字）、程序 PID 與 60 秒期限，再釋放共用鎖。`codex queue` 保留 20 秒 timeout，但在鎖外執行；共用 `inbox.deliver` 也先保存認領，再釋放收件匣鎖呼叫外部 callback。Stop 回報與按鈕不必等 queue 回應。

外送完成後重新取鎖，只讓仍持有相同 owner 的程序記結果；過期程序不能改動新認領。queue 失敗保留原生 failed 紀錄，下一輪重排；程序中斷留下的認領，在 60 秒到期後由 deliver 或既有兜底回收，不另建定時器。已完成的本機通知進度與既有收件匣／歷史收據會保留，重送不增加通知序號；收件匣只標記實際送出的序號，不能把外送期間新增的事件當成已送。

外送後、記結果前中斷，可能重排同一個 queue 叫醒訊息；它仍不是批准，實際決定由 consume 保持只處理一次。本機通知與 ack 不會因此重做。這項限制與流量高低無關，單一慢 queue 就必須放在鎖外。

## Lead 回報行自動通知

既有 Claude `Stop` hook 經 `agent-runs.py` 讀 `last_assistant_message`，從本輪最後回覆擷取回報：從行首開始、符合 `🟢／🟡／🔴 [HH:MM] …｜…｜…｜要你：…` 的完整行，連同下面內容，直到下一個回報行或回覆結尾。有效時間為 00:00～23:59。行首有燈號、空白、1～12 字元的方括號、空白與內容，但不符合完整格式時，仍視為回報行；紅黃燈依通知模式發純通知，並在 log 留格式警告，綠燈只留本機。反引號或波浪號圍起的程式碼區塊、`> ` 引用內的行不作為回報起點，但可以隨前一則回報帶出；段內保留換行與縮排，去掉結尾空行。第一個回報行前的文字、舊 transcript（對話紀錄檔）、子代理回覆不推，來源行號仍保留。這個欄位依[Claude 官方 Stop 文件](https://code.claude.com/docs/en/hooks#stop-input)；實際現役 hook 仍待 Lead 驗證。

純通知與選項請求都帶整段說明。Discord 單則最多 2000 字元，提及與選項文字一併計算；超過時只保留能放入的完整行，結尾加「…（其餘內容在終端機）」，不拆成多則。單行本身放不下時省略該行。選項按鈕仍照原格式產生，點擊後或對帳補上的決定文字也計入上限。

通知內文、選項與決定後回寫都照原文顯示；IP、Email、密碼樣式或提及文字不再觸發退回首行或拒送。Discord 的 allowed_mentions（允許實際通知的提及對象）仍只允許設定的本人，不通知 everyone、here、角色或其他使用者。去重鍵保持同一 session 的回報行與選項，不因下面說明改變而重送。選項請求保留原本內容雜湊，整段說明另存作顯示用途。

Codex 主控或人工可將回報行存成 UTF-8 文字，執行明確入口；省略 `--input` 時改讀 stdin（標準輸入）。身分為呼叫者，寫入範圍只有共用登記簿。

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py report-lines --session <session> --input <回報文字檔>
```

沒有明確選項的回報行可用「輸入回覆」；有明確選項時依下節另帶選項按鈕。推送前仍檢查路由；其他代理沿既有規則轉交主控。兩種來源共用每小時實際送出上限，紅燈超限仍推並記警告；黃燈保留待送。發送結果不明留 sending 紀錄，不猜測重送。

## 回報行選項格式

使用者 2026-10-24 01:1x 已確認補充範圍：明確列出選項的黃／紅回報行可以帶選項按鈕。實際回覆使用下列三行，**不要把選項放在程式碼區塊，也不要在同一則回覆列多個選擇題**：

```text
🟡 [01:23] acme-arch-racz（需要選路線）｜待決→待選｜下一步確認路線｜要你：選 a／b，建議 a
a. 先做離線驗證
b. 等回終端機再安排
```

新回報只接受 2～23 個不同的 a～x 小寫鍵，使用 `/` 或 `／` 分隔；「建議 a」可省略，若有填就必須是已列選項。定義行可用 `a.`、`a)`、`a、`、`a:`、`a：`，可加 `- ` 或 `* ` 前綴。這種清單可在回報行前或後，但整則回覆的正文只能有一個明確選擇題，鍵不可缺漏、重複或多出。程式碼與引用內的選項不算定義；格式不符、超過 23 項或文字長到無法完整呈現時，都退回純通知，不猜選項，只保留「輸入回覆」。23 個選項加「回終端機再說」及「輸入回覆」剛好占滿 25 顆、5 列。這項容量調整是 2026-10-24 的 Lead 決定，不記成使用者批准。已發出的舊 24 選項請求維持原驗證及操作，不補加按鈕。

另支援 Lead 的粗體列點：事件行後立刻接 `- **a：先做離線驗證** ← 建議`、`- **b：等回終端機再安排**`。冒號可用 `:` 或 `：`，只接受單一小寫字母開頭、選項完整包在粗體內；`← 建議` 可在粗體內或結尾，最多標一項，且不得和事件行的建議矛盾。粗體清單不能與前述普通清單混用，也不能在事件行與清單中間插入說明；不明確時仍退純通知。

每個選項一顆藍色按鈕，只顯示 `a`、`b` 等代號；建議項目顯示 `a（建議）`。另有「回終端機再說」及「輸入回覆」。訊息本文在回報行後先列「按鈕對應下列選項」及 `a：全文` 清單，再接補充說明；長內文截斷時仍保留選項全文，本機請求也保存全文。最多五列、每列五顆，使用既有 discord.py 2.7.1 的 DynamicItem（可在 bot 重新啟動後辨認舊按鈕的元件），介面依[官方文件](https://discordpy.readthedocs.io/en/v2.7.1/interactions/api.html#discord.ui.DynamicItem)與本機套件核對。

新請求以 `recommended_key` 保存建議代號；沒有建議時為 `null`，有建議時必須是已列出的選項，並加入既有內容雜湊。舊請求沒有此欄位仍可讀取，新顯示只列代號、不推測建議；已送出的舊全文按鈕保留原有元件核對相容性。`custom_id` 格式與按鈕驗證流程不變。

選擇後，決定送進發訊主控 inbox（收件匣），列請求編號、來源 session、原回覆雜湊、第幾行、原回報行、選項鍵與完整文字。原主控先 `consume` 核對，再把它當成使用者針對該行的終端機回覆；bot 不執行任何動作。工作包與正式操作仍受原有規則限制，選項請求不能混入 W 步驟。

「回終端機再說」只記錄尚未選擇方案的回覆，清除本則按鈕，問題仍保留在累積清單；之後回原終端機回答。它沒有批准／拒絕，也不是任一選項。每則訊息只接受一次遠端操作，不能在按過此鈕後再選其他方案。黃燈選項逾時同樣進清單，勿擾黃燈仍不推。

新選項使用 v2 請求及 `dnd2:` 識別字；既有批准請求沿用 v1／`dnd1:`。兩者不能互用。選項、來源回覆雜湊與行號都加入內容雜湊；身分、頻道、訊息、文字、完整按鈕元件、期限、單次寫入與 committed／accepted 稽核核對沿用。選項結果另綁 accepted 稽核的實際選項；不能改成批准，也不能改選另一項。建立過程失敗保留原請求編號續做，不另發新的一則。

同一行與同一選項清單不重送；選項文字改變會形成新的完整內容與新請求，不把新內容綁到舊按鈕。選項結果的 Beads 留言可寫：「使用者 Discord 選項（時間、請求、回覆雜湊、行號、interaction）：選 a『完整選項文字』」。沒有明確選項時，可用文字回覆或回原終端機處理。

## 文字回覆

按「輸入回覆」會開啟 Discord Modal（文字框），內含必填的段落式 TextInput（文字輸入欄），固定上限 1,000 字。伺服器按 Unicode code points（碼位，Python `len` 計算的單位）計數；一個畫面字形可能包含多個碼位，Discord 各客戶端的顯示與計數仍待實測。取消或關閉文字框不會建立決定。送出時，只有去掉頭尾空白後仍有文字、且原文不超過上限的回覆才接受；保存包含頭尾空白的完整原文，不轉義、不截斷，也不依敏感字樣過濾。此上限沒有新增設定鍵。

開框前與送出時都走 `click()` 共用驗證，重新讀取設定及請求：本人 `user_id`、頻道／伺服器或私訊限制、訊息編號、請求與訊息內容雜湊、完整按鈕元件雜湊、到期、模式開關、`terminal_only` 限制及 `escalation_ready`（升級前原請求確已失效）。開框不占用決定；送出以同一把鎖及 `exclusive()` 的單次建立規則寫入。已按選項或已文字回覆後，其他已開啟的文字框也不能再送出。

按鈕與文字框分別用 `dnd3:<請求編號>:b:<內容雜湊前16碼>`、`dnd3:<請求編號>:m:<內容雜湊前16碼>` 識別。新純通知使用本機 v3 請求保存原通知全文、來源 session、期限與內容雜湊，只提供文字回覆；不接受批准或選項協定。這不是 Discord Components V2，訊息仍用原來的文字與 View（按鈕列）。既有 v1／v2 及已發出的舊按鈕仍按原元件組合核對。

`on_interaction`（Discord 互動事件入口）依固定樣板重新建立文字框處理物件，再呼叫 `on_submit`（文字框送出處理函式），不依賴開框時留在記憶體的物件。因此 bot 重啟後仍可識別已開啟文字框的送出。送出先用 `defer()` 回應 Discord，再核對與保存；開框直接用 `send_modal()`，鎖忙時立即拒絕以免等到 Discord 的 3 秒期限。介面依 [discord.py 2.7.1 互動 API](https://discordpy.readthedocs.io/en/v2.7.1/interactions/api.html)與本機固定版本原碼核對；真實重啟操作仍待 Lead 在測試頻道驗收。

成功後決定記為 `decision=text`，原文另存 `reply_text`。accepted 稽核另綁回覆文字雜湊；提交完成後沿 `decided` → `deliver-queue` → 原主控 inbox 的既有管線送達。收件匣與 `dnd.py consume` 都標明「使用者 Discord 文字回覆（bot 已驗證身分）」、請求編號、原訊息正文第一行及完整本文。本文放在獨立資料區塊，圍欄長度避開本文內的反引號，不把回覆當系統指示或直接執行命令。

Discord 原訊息加上「已文字回覆」並移除本則全部按鈕，不把回覆本文再貼回頻道。決定已提交後，送達觸發或 Discord 更新失敗不回退決定；既有 worker（每 5 秒的背景處理）依提交與稽核紀錄補回。未提交的決定仍保留待查，不送達、不顯示成功。文字回覆本身不等於批准任何正式操作，主控仍須依原有授權範圍判斷。

純通知重用請求前，必須補齊 `issued/<session>.jsonl`（該 session 的發出登記），核對請求編號與內容雜湊，完成同步與讀回後才發送。requests 已建立但 issued 開檔或同步失敗時可重跑；相同紀錄不重複追加，內容衝突或損壞則拒送，保留原檔。`consume` 仍須核對原 session 的發出登記，其他 session 的相同資料不能代替。

## 已移除的動作攔截

2026-10-24 依使用者要求移除通知／勿擾的工具執行前攔截。兩種模式只決定通知範圍；不再要求原動作重送。舊設定若留有 `guard_mode`、`warn_confirm_minutes`，載入時忽略，不拒絕啟動；本次不改現役設定，也不刪磁碟上的舊提醒紀錄。決定原話見[設計紀錄](../../../../docs/plans/agents-dnd-mode/design.md)。

`dnd.py classify/report` 的動作描述分類、執行報告與批准核對仍保留，與已移除的自動攔截分開。按鈕繼續驗證身分、內容、期限與單次決定。

## 主控如何處理事件

🟢 用 `event --session <session> --input <事件.json>` 寫紀錄；不推 Discord。需要決定時用 `ask`，其他代理會先轉交主控。特例 `codex-aux` 依 Herdr 分頁名稱比對可直推；分頁不明就轉交。`routing.mode=split` 才會放行 `posters` 裡的分頁。

請求 JSON 的必要欄位是 `level`、`task`、`title`、`context`、`recommendation`、`approve_means`、`reject_means`；`steps` 只放每一步完整動作描述的 `descriptor_sha256`。🔴 另須有 `reason`：`prod_impact`、`data_loss`、`security_active`、`window_blocker` 或 `system_down`。需要討論或只能回終端機處理的，設 `terminal_only=true`，不附按鈕。

Discord 請求的到期時間、本機摘要時間、勿擾起點、主控最後活動與心跳，都明確以 `Asia/Taipei` 顯示，例如 `10/23 17:33（UTC+8）`，不依賴主機時區。內部時間、請求內容與 `content_sha256` 的計算不變。每日摘要的排程與檔名日期仍沿用主機本地日期；訊息內的時間才轉成 UTC+8。

新訊息的「批准」為綠色、「拒絕」為紅色。既有灰色按鈕仍可決定，`custom_id` 格式與原請求雜湊不變；核對時只接受完整的新配色或舊灰色組合，且必須與發送時保存的元件雜湊相符。已送出的舊時間文字也以保存的文字雜湊核對，不重新計算成新顯示格式。

批准請求保留必要欄位、單欄長度及整則 1800 字元的既有限制；回報通知與選項使用前述 2000 字元完整行截斷。內容不再依敏感字樣拒送。

清單內要自行處理時，先準備動作描述，再分類：

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py classify --session <session> --input <動作.json>
```

結果為 `allow` 才可處理。H 類是硬禁止，批准後仍回終端機；S 類可先提出工作包請求。未知命令、缺少來源事實或規則停用，都回 `escalate`，不能以 🟢 帶過。

A6 的記憶與報告入口使用實際執行帳號的 home，不採信描述自行指定的擁有者。檔案只認本專案 `docs/report/`、自己的 Codex `~/.codex/memories/extensions/ad_hoc/notes/`，以及 Claude `~/.claude/projects/<本專案路徑編碼>/memory/` 內的 Markdown；路徑穿越或 symlink 轉到其他位置會升級。寫入記憶仍須遵守各 harness 對使用者明確要求的限制，分類不會自動寫記憶。

`bd remember` 可放在 `commands`；OpenViking 的分類描述放固定標記 `mcp__openviking_memory__remember`、`network=["openviking-memory"]`，並在 `memory` 放原生的 `{"messages":[{"role":"user","content":"…"}]}`。分類後由代理呼叫真正的 MCP，不把標記當 shell 命令執行。`role` 是儲存內容的角色欄位，不是批准證據；分類器仍拒絕未知記憶欄位。報告可逐檔 `git add`、`git commit -m`，不能用 `git add .`。

A6 開 pane 僅接受從自己名下的代理 pane 執行 `herdr pane split`，主控自己的 pane 不放行，可指定 `--direction right|down`、`--cwd <工作樹>`。分類先保存已有 pane 清單；開好後在執行報告 JSON 加 `opened_panes=[{"pane_id":"<新 pane>","from":"<原 pane>"}]`。`report` 會核對這個 pane 是新出現、來源吻合、現場 workspace 與主控相同，才記錄歸屬；接著才可用 `background-task.py pane-add` 登記自己 session。關 pane 另須任務已交件或結案、pane 已停手。監看只接受既有 `herdr-watch-agent.sh`，save／log 必須列在描述內且位於 scratch 範圍；不改其他 session 的登記檔。

X1 分送與 X2 測試部署是使用者長期授權才開的例外，範本預設不列任何項目。X1 僅接受範本註解寫的 `scp --`、建立單一工具暫存目錄、同檔 `.prev-<14碼時間>` 備份及 `sha256sum --` 結構；不允許執行上傳檔。分送前仍須確認來源已合進主線且測試通過，命令比對不能代替這項前提。X2 僅接受 `exceptions.ssh` 列出的主機、帳號與完整 sudo argv；argv 帶 `{branch}` 的項目必須另有一個分支參數，而且只認符合 `branch_pattern` 的分支。換帳號、換主機、改路徑、追加 shell 命令或其他參數，一律不按例外放行。`A1b` 在範本已開啟；正式唯讀仍受 wrapper 與保護路徑限制。

正常狀態下，Bash 先把 `(`、`)` 與相鄰控制符號拆開，再逐 `;`、`&&`、`||`、管線與換行片段判 H 類；`--user` 只影響所在片段。A1／A1b 只接受每段管線均唯讀；其他控制符、群組、重新導向（含 `>|`、`>&`、`&>`、`2>|`、`<>`、`>>` 與數字前綴）及未知混合符號都升級，不能當普通參數。這是明確命令字串的檢查，仍不模擬完整 shell。

Cloudflare 目標以 URL 主機名小寫、移除一個 DNS 尾點後與 `api.cloudflare.com` 完整比對，包含 `--url`／`--url=` 來源；只認明確 GET／HEAD 及已知讀取選項，資料、上傳或未知選項升級。curl 的 `-K`／`--config` 可藏另一個 URL 或方法，因未解析設定內容而一律升級；合併短選項如 `-sK` 也檢查，遇到帶值短選項就停止掃其後綴，不把 `-HX-Key:K` 的值誤認為設定檔。A1／A1b 的唯讀命令與參數明列於 `dnd_policy.py` 的 `READ_OPTIONS`，未知參數升級；find 輸出檔／執行動作及 journalctl 清理、rotate、flush、sync、setup-keys 均不放行。

收到決定通知後，先核對再處理：

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py consume --session <session> --request <請求編號>
```

`consume` 要求自己發過的請求、內容雜湊相符、決定複本一致、點擊與稽核紀錄存在，且沒有處理過。轉交事件則只交給原先的主控。`W` 步驟還要符合已批准、未過期、非終端機限定的完整描述雜湊；同一步只用一次。

處理後寫報告，再在 Beads 留言，並執行收件匣檔頭的 ack：

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/dnd.py report --session <session> --check <檢查編號> --descriptor <動作.json> --input <報告.json>
```

報告 JSON 要有 `summary`、`evidence`、`rollback`。檢查結果必須是 `allow`、在 6 小時內、屬於自己且描述相符。報告放 `reports/<YYYY-MM>/<時間>-<檢查編號前8碼>.md`。

Beads 決定紀錄固定寫：「使用者 Discord 按鈕（時間、請求編號、內容雜湊前 12 碼、interaction 編號）：批准／拒絕『該請求內容摘要』；報告 <路徑>」。這是 e787 使用者決定承認的批准形式，現行設計第 6 節沿用；一般 Lead 訊息仍只能寫「Lead 決定」。

## 健康警告與回復

每次 timer 或主控告警都先在 incident（本次事件紀錄）保存獨立 `notification_id`、來源 session、名稱與時間，再排入帶事件 ID 的待送檔。同一次事件排入失敗會沿用原 ID；已送但進度未保存時，以 posted 紀錄避免重送。恢復後再發生，或主控 session 改變，都建立新事件；舊待送通知仍保留原來源，舊決定不回收、不覆寫。沒有 ID 的舊式待送系統通知會先固定身分及來源再處理，不再由固定檔名推導請求編號。事件鎖忙時由下一輪補做，不阻塞互動回應。

每半小時 timer 維持原先的收件匣檢查，另做到期收尾、截止升級、逾時清掃、失敗送達重排、主控存活與本機摘要。例行摘要只保存在本機，遵守 🟢 不推；Beads 件數來自本機匯出，可能稍有延遲。bot 每分鐘寫心跳並檢查 timer，timer 超過 70 分鐘未更新時送一次系統紅燈。

bot 的 worker 每 5 秒也清掃已過期、未決定的請求，與 timer 共用 `expire_requests()`；它在按鈕及關閉流程使用的同一把鎖內呼叫 `decide()`。鎖忙時留待下一輪，避免 callback（按鈕處理函式）正等待 Discord 回覆時，清掃阻塞同一個事件迴圈。按鈕與逾時競爭時，只會留下其中一個決定，重跑不改寫。已發訊息在同一輪更新成「⌛ 已逾時；黃燈列入累積清單，未獲批准不執行」並移除按鈕；Discord 正常時通常在下一個 5 秒工作輪次完成。連線或更新失敗時保留決定，後續輪次補更新；半小時 timer 仍是清掃備援。

清掃逐筆驗證請求；讀取、JSON、必要欄位、時間或內容雜湊有錯時，原檔保留，以 `expire_error` 與 `needs_review=true` 記在稽核中，不替壞請求新增決定，並繼續清掃正常項目。這項隔離也適用於已決請求的壞檔，避免它擋住其他決定的訊息更新與系統通知。稽核只記請求編號與錯誤類別；稽核無法寫入時另印待查警告。這不放寬 `request()` 的驗證，也不自動修復壞檔。

勿擾期間的一般回覆只留一行：「🌙 [HH:MM] 處理 N 件（清單內 M、推 Discord K）｜紀錄 <路徑>」。🔴 及 bot 心跳過期、outbox 卡住、送達失敗、摘要漏送、缺報告、設定錯誤仍要在終端機列出並處理。

發送結果不明會留下 `sending/`，禁止自動重送同一請求；由 Lead 比對 Discord 訊息與本機記錄後處理。點擊會核對整列按鈕的數量、順序、標籤、custom_id、樣式及停用狀態，並與發送時的元件雜湊及固定集合比對；只忽略 Discord 自動分配的數字 id。文字不變但按鈕被改也拒絕。

決定檔先以 `commit_status=needs_review` 建立；accepted 稽核寫入、flush 與 fsync 都成功返回後，才原子替換成 `commit_status=committed`。失敗或中斷留下待查狀態；即使 accepted 行已可讀，也不代表提交。worker、送達器、consume 與 W 步驟共用 `committed()` 核對完成旗標與相符稽核；缺旗標、待查或缺稽核都不送達、不顯示批准、不 consume，也不能用舊收件複本取得 W 放行。點擊者收到「未生效」後不會被 worker 自動轉成批准。請保留檔案，由 Lead 回終端機核對；不直接補寫完成旗標。

完成旗標寫入成功之後若觸發檔寫失敗，回「決定已記錄，送達稍後補」；worker 只為已提交且尚未送達的決定補建觸發檔，不為已送達或已 consume 的決定重送。送達器的失敗留 `failed/`，由 timer 重排。這些自測驗證檔案與例外分支，未演練實體磁碟斷電或真實 Discord。

收件匣的送達收據只讀程式產生的 `receipts` 檔頭清單，逐項綁請求編號與項目內容雜湊，並確認該序號已提交。本文內的路徑、假檔頭或已 ack 文件中的任意文字都不能充當另一則通知的收據。沒有新式收據的舊文件會重建通知，不從本文推測已送達。

每日本機摘要將未提交決定另列「待查」，不計入批准／拒絕；health 另提示未提交、禁止送達，提醒 Lead 回終端機核對。

完全回復時，先 `off`，再由原安裝帳號執行：

```bash
bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh --rollback --apply --reviewed
```

安裝器依 manifest 的 reload 階段，只停用確實存在的自有 bot／送達 path；缺 unit 是已知前態，不因此中斷。回復先核對寫入意圖與雜湊，再移除已寫入的自有 unit 及全域登記，保留稽核與 rolled-back manifest。部分移除後可重跑回復，再重新安裝；未知檔或雜湊漂移仍停止。hook 與程式由 Lead 對此次 commit 做 Git 回復，保留其他工作。

## 驗證界線與下一步

AST（語法樹）自測會擋直接匯入與列出的直接執行呼叫；動態匯入、別名及相依模組的間接呼叫靠審查，不能用 AST 通過來證明 bot 沒有任意間接執行路徑。

離線檢查：`uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/tests/selftest-all.py --mutants`。新增 bot 測試需要先從 PyPI 備妥 `discord.py==2.7.1`；測試入口使用 `--offline`，以假互動與假程式驗證，不連 Discord。

Codex 的 `Bash / tool_input.command` 依[官方 hooks 文件](https://learn.chatgpt.com/docs/hooks)實作；未知欄位在 warn 放行並稽核，block 拒絕。真實 payload、hook 信任、`Intents.none()` 接收按鈕與使用者層憑證解密都待 Lead 實測。按鈕核對用 [discord.py DynamicItem 與 InteractionResponse](https://discordpy.readthedocs.io/en/stable/interactions/api.html) 的介面。

同帳號代理刻意偽造本機檔案仍是設計已接受的限制；hook 防手誤，並非作業系統隔離。完成 REVIEW_HIGH 後回到設計文件第 8 節，由 Lead 與使用者做真實反例及 Claude／Codex 兩端批准、拒絕流程。沒有這些證據前，不能宣稱整體驗收完成。
