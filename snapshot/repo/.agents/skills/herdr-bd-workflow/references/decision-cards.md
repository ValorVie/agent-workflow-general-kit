---
title: 決策卡格式與去重
type: reference
date: 2026-11-05
author: Codex
status: draft
---

# 決策卡格式與去重

主控要使用者決定、回答或執行時，先用 `ask.py` 開決策卡，回覆附開著的卡號。Stop hook（回合結束前的檢查）只檢查 Claude 主控回覆：正文有以 🟡 或 🔴 開頭的行（行首空白、清單、標題與粗體記號不影響判斷），就用 `bd --readonly human list --json` 核對卡號；引用與程式碼區塊不計。不需要使用者處理的事用 🟢。被擋時先開卡，再附卡號回覆。為避免誤用舊回覆，缺本輪回覆欄位時放行；查詢失敗、逾時或重試時也放行，因此不能取代主控自行確認。此檢查為正式規則，擋下的時間、session 與原因摘要寫在 `.background-task/ask-card-blocks.jsonl`，不記回覆全文。

有來源任務時，決策卡是帶 `human` 標籤的 Beads human 閘門，會擋住來源任務；它不是來源任務的子任務。回答後閘門關閉，來源任務解除阻擋；若來源任務有 `waiting-lead` 標籤，兜底會列出閘門已關。沒有來源任務的提醒仍建立獨立任務。

| 欄位 | 用途 |
| --- | --- |
| title | 使用者看得懂的一句問題 |
| description | 背景、選項與建議 |
| metadata `ask.kind` | `decision` 是決定；`execution` 是執行 |
| metadata `ask.question`、`ask.options`、`ask.recommended` | 問題、選項及建議 |
| metadata `source_task` | 來源任務編號 |
| metadata `lead_session` | 負責主控的完整 session 編號 |
| `fp:<sha256>` 標籤 | 對輸入指紋的 UTF-8 位元組計算 SHA-256，以辨識同一問題 |

在 acme-manager 以 execuser、於 Beads 專案目錄使用 `scripts/ask.py`。預設及 `--dry-run` 只查詢；同時指定 `--apply --reviewed` 才開卡或補留言。兩次輸入相同 `--fingerprint`，已存在一張未結 `human` 卡時只補留言；多張時停止，不自行選一張。相同 Git 工作區的 worktree 共用鎖；不同 clone 或其他直接呼叫 `bd` 的程式不受該鎖保護，並行開卡仍可能重複。

卡片把原因歸給某一方、要對方動手時，`--background` 開頭寫範圍、值的來源、規格出處三行，寫法見[主控守則](../../../../docs/agents/lead-guide.md#4-跟使用者互動)第 4 節；有一行填不出來，選項只能是「請核對」（使用者 2026-11-25 dxmw.5.11 檢討）。

有客戶代價的資安決策卡，`--background` 必寫客戶會看到什麼、會不會有金錢或資料上的損失；選項一定列出「先停用」受影響的入口。擋法會讓真使用者在主要流程的中途失敗時，先明確關閉入口並確認，再上擋法；影響說明以最後一次測試環境（lab）結果為準，結果改變就更新卡片。細節見專案自己的事件處理手冊。

有來源時重複填 `--source`，每個來源都會被閘門擋住；閘門的 `--due` 預設為 `+1d`，可依預期時間指定。閘門建立後若欄位更新失敗，工具會輸出閘門編號並停止；先檢查該閘門並修復或解除，不能直接重跑。事件監看依被擋任務的 `lead_session` 投遞，來源任務須先填好該欄位。

執行卡可加 `--user-step onsite` 或 `--user-step nod`；`onsite` 必須另填 `--minutes` 正整數，未填 `--due` 時閘門不設日期。決定卡符合已授權的先做再回報條件時，用 `--done-first A` 或 `--done-first B`，並以 `--revert` 寫改回方式。工具建立不擋來源的卡、記錄主控決定後結案；同指紋已有未結卡會停止。中途失敗留下 `done-first-pending`，依錯誤訊息讀回並修復，不能當成使用者待答卡或直接重跑。

`respond` 由其他 session 記錄時，會把卡號、標題、原話、記錄 session 與時間逐筆寫進卡的 `lead_session` 收件匣；同 session 或卡上沒有 `lead_session` 不寫。session 依序使用 `CLAUDE_CODE_SESSION_ID`、`CODEX_THREAD_ID`、`CODEX_COMPANION_SESSION_ID`，都沒有則記「未設定」。收件匣寫入失敗不影響回卡，錯誤印在 stderr，沒有自動補送；可用 `bd show` 查答案。收件匣逐筆列出，處理後執行各筆檔頭的 `ack` 命令。

```bash
uv run --python 3.14 --no-project python \
  .agents/skills/herdr-bd-workflow/scripts/ask.py \
  --title '要選哪個方案？' --background '原因與影響' \
  --option 'a：方案一' --option 'b：方案二' \
  --recommended 'a' --action decision \
  --source acme-arch-example --lead-session '<完整 session>' \
  --fingerprint 'example:decision' --dry-run
```

確認預覽後，以相同參數移除 `--dry-run` 並加 `--apply --reviewed`。以 `bd human list` 查卡；使用者在對話回答時由主控先預覽 `ask.py respond <卡號> --answer '<原話>'`，加 `--apply --reviewed` 才寫入。預設以被擋任務接後續；可重複填 `--then <任務號>`、用 `--none '<理由>'` 表示沒有後續，或以 `--later` 稍後補填。卡已結案時用 `ask.py followup <卡號> --then <任務號>` 或 `--none '<理由>'` 補填，同樣先預覽並以 `--apply --reviewed` 寫入。`respond` 會關閉這張卡，不能對來源任務執行。略過用 `bd human dismiss <卡號> '<原因>'`。`dnd_bot.py` 尚未接此格式；若日後接 Discord，應呼叫同一套 Beads 指令，不另存答案。

執行卡使用 `bd human respond <卡號> '<執行結果>'` 回覆。決定卡回覆後若留言未送完，先預覽 `ask.py followup <卡號>`，再加 `--apply --reviewed` 補送；工具會查既有留言，跳過已送出的原話。關卡前中斷時，先讀回卡片與留言，再以相同答案和後續參數重跑 `respond`；工具會辨認已寫入的回覆，避免重複。若不採用待處理答案，先用 `bd human dismiss <卡號> '<原因>'` 略過，再以 `ask.py followup <卡號> --none '<理由>'` 預覽並加 `--apply --reviewed` 清除待補資料。重用舊卡時若新增來源尚未被擋，工具會停止並列出卡號與來源，先補相依再重試。啟用時間須填實際切換時間與時區；設為當日零時會列出切換前當天已關的卡。

告警的輸入指紋由監看名稱加上幾個識別欄位組成，寫成 `<監看名稱>:<欄位一>:<欄位二>`。任一欄位無法辨識、缺值、查詢失敗或留言失敗時保留原告警。指紋格式改過之後，舊格式的指紋不會命中新格式，應重新確認事件。

`human-answers` 監看首次啟動只建立事件基準；之後重啟使用檢查點續讀。首次建立基準時，若舊事件已裁切，會取目前最後一筆並提示補查；已使用的檢查點落在保留範圍之外時則停止並由監看框架告警。事件紀錄屬於本機 Beads 副本與分支；切換副本或分支前需重新建立基準並補查未處理的回答。指定主控需已有 `scope.conf` 與掛著的 `alert.sh`；排程啟用與實際送達仍須另行驗證。
