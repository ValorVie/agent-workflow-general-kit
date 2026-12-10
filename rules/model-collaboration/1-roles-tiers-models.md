<!--
來源：docs/agents/model-collaboration-guide.md（來源提交 90b16a6e）的檔頭、第 1 節（1.5 除外）、第 2 節。1.5 在 rules/optional/agy/model-collaboration-agy.md；第 3 到 6 節在 rules/model-collaboration/2-briefs-review-evidence.md。
和來源不同的地方：
- 檔頭拿掉來源專案的共用儲存與另一套代理實例的派工設定。
- 1.2 標題、1.4 的使用者決定拿掉決策卡的任務編號；1.2 分級表輕級的例子拿掉來源環境的字；1.4 拿掉共用儲存與使用者決定後面括號裡的理由，敏感度排序拿掉兩個模型名。
- 指到別的規則檔的路徑改成通用版的檔名；主控守則第 4 節在 rules/lead-guide/3-working-with-others.md。
- 第 2 節：累積的觀察不收。拿掉樣本數那一句與 2026-10-15 佐證的前三條（都是來源專案的事件）；「反例」那一條拿掉事件、留規則。個別觀察的指標改成只指 Codex 共同注意事項，在 rules/model-observations-format.md 7.5。
-->

# 模型協作指南：派工角色、審查與交接

這份文件給 Lead 與執行代理看：依任務選角色，從 [models.conf](models.conf) 讀模型與推理強度，再寫明交付、邊界與驗收。Lead 保留範圍、批准、整合與終審責任。簡單問答、單次唯讀查值與可直接驗證的小修改直接做。

本指南不設定主 session 的模型，不增加正式環境、DB、服務、流量或 push 權限。

## 1. 現行派工角色（使用者 2026-10-18 決定）

### 1.1 模型只在一處設定

| 角色 | 用途 | 啟動方式 | 設定鍵 |
| --- | --- | --- | --- |
| Lead | 規劃、範圍、授權判斷、整合與終審 | 使用者選擇的主 session | 不放在 models.conf |
| EXEC | 規格已定的實作、補測試、照書面程序長跑、數字核對 | Herdr Codex | MODEL_EXEC／EFFORT_EXEC |
| REVIEW | diff、文件與變更包的獨立審查 | Herdr Codex；需要現場唯讀讀回時用審查包裝腳本 | MODEL_REVIEW／EFFORT_REVIEW |
| INVESTIGATE | 範圍不清的調查、根因、判斷、適合 Claude 的實作，以及從需求面審 EXEC 的成果 | Agent 工具子代理 | MODEL_INVESTIGATE／EFFORT_INVESTIGATE |
| REVIEW_HIGH | 重級的審查（見 1.2） | Herdr Codex | MODEL_REVIEW_HIGH／EFFORT_REVIEW_HIGH |
| SENSITIVE | 和 INVESTIGATE 同一個模型。2026-11-24 起不再是被擋時的改派對象；鍵留給還寫著 SENSITIVE 的簡報與工具（見 1.4） | Agent 工具子代理 | MODEL_SENSITIVE／EFFORT_SENSITIVE |
| SENSITIVE_REPORT | 日常、調查、報告因資安內容被擋時的第二級：INVESTIGATE 被擋才換它，做同一份工作。一般任務的報告照原角色寫，不用它（見 1.4） | Herdr Claude：`claude --model <MODEL_SENSITIVE_REPORT>` | MODEL_SENSITIVE_REPORT／EFFORT_SENSITIVE_REPORT |
| SENSITIVE_FALLBACK | 三條換人順序共用的最後一級：前一級也被擋時用，做同一份工作（見 1.4） | Herdr pane 跑 `grok -m <MODEL_SENSITIVE_FALLBACK> --effort <EFFORT_SENSITIVE_FALLBACK>` | MODEL_SENSITIVE_FALLBACK／EFFORT_SENSITIVE_FALLBACK |
| EXEC_FALLBACK／REVIEW_FALLBACK／REVIEW_HIGH_FALLBACK | Codex 週額度用到 0 時（畫面底部顯示額度用完、或 `weekly 0%`），EXEC、REVIEW、REVIEW_HIGH 改用這三個 Claude 模型做同一份工作；目標、範圍、驗收、權限與簡報都不變（使用者 2026-10-31）。**使用者 2026-11-04 更正**：額度用完時預設先發 🟡 事件行（轉 Discord）通知使用者，處理方式等使用者指引，不自動改派；只有使用者當次說可以改派才用這三個 FALLBACK | 主控（Claude）派時一律用 Agent 工具內建子代理（`model` 取 sonnet／opus、`effort` 照設定），不開 Herdr pane；只有另開一個獨立的 Claude session（例如另一個主控）才走 Herdr（使用者 2026-10-31） | MODEL_<角色>_FALLBACK／EFFORT_<角色>_FALLBACK（`bash docs/agents/read-model-role.sh EXEC_FALLBACK` 等） |

改模型只改 `models.conf`；設定檔是資料，不能 source。每行固定 `KEY="值"`：鍵前可留空白、行尾可加註解，也支援 CRLF；等號後須緊接雙引號。單引號、未加引號或等號後空白會被拒絕，不沿用 fallback.conf 的寬鬆格式。缺檔、缺必要鍵或值不明時停止派工。`MODEL_REVIEW` 與 `MODEL_EXEC` 相同時，EXEC 的實作除 Lead 終審，必要時另派 INVESTIGATE，避免同模型的共同盲點。

Claude Code 的 `.claude/agents/standard-builder.md` 與 `reviewer.md` 只提供行為及工具邊界，不解析模型設定。使用這兩份行為模板時，Lead 從 INVESTIGATE 的設定鍵取值，在 Agent 工具明確指定模型與強度。REVIEW／REVIEW_HIGH 走 Herdr Codex；不能把 Claude 的 reviewer 名稱當成 REVIEW 模型已成立的證據。未列入本表的原生角色設定不作現行派工入口。保留但未改為動態讀設定的檔案包括 `.codex/agents/{light-worker,standard-builder,reviewer}.toml`；本次不修改它們，不能宣稱整個 repo 只在 models.conf 留有固定模型。

### 1.2 分級：決定形式與審查（使用者 2026-11-26 採用）

開工先分級。分級只問這一次改動的三件事，決定形式的上限；輕級不進派工與審查。

- 錯了多久看得出來？
- 看出來之後多久改得回去？
- 改回去之後，有沒有收不回來的東西？例如資料、錢、已經寄出去的通知。

| 級 | 判定 | 形式的上限 | 例子 |
| --- | --- | --- | --- |
| 輕 | 馬上看得出來、幾分鐘內改得回去、不留東西 | 主控自己寫：位置、整步命令、改回一行。改前留一份複本，改後主控從外面讀回一次。不寫腳本、不派 EXEC、不送審 | 目錄權限、對照表加一列、設定改一行、VM 改機型 |
| 中 | 改得回去，但會重複用、跨多台、或步驟多到手貼會漏 | 可以派 EXEC 做工具或命令卡。REVIEW 審一輪，之後由主控核對 | 部署更新工具、監看腳本 |
| 重 | 改不回去，或錯了不會馬上看到而且會累積 | 高階審查（REVIEW_HIGH），最多三輪 | 資料庫升級、簽章驗證的程式、刪資料、對外寄送 |

- 三題有一題答不出來，先唯讀去查，不直接升一級。
- 資安範圍（舊稱 A 條件）裡改判斷邏輯的程式算重級：登入、驗證與存取控制的判斷邏輯；session、cookie、加密金鑰；外部回呼與簽章驗證；外部輸入進 SQL、shell 或檔案路徑；帳密處理；sudo 包裝與權限；新的對外入口。只碰到這些範圍、沒有改判斷邏輯的，照上面三題分級。重級派 REVIEW_HIGH，在 Beads 留言「重級：一句理由」。同一變更包只派一次 REVIEW_HIGH，之後的差異複審回 REVIEW。
- 使用者的批准照舊：正式機變更、資料庫寫入仍由使用者批准或執行。分級管的是我們自己做多少。
- 輕級寫錯靠使用者貼回的輸出、主控從外面的讀回、改回一行來發現。
- 輪數上限、必修要附的證據與交卡前的走查，見[審查規則](rules/review-templates/readonly-review-rules.md)與[主控守則](rules/lead-guide/3-working-with-others.md)第 4 節。

EXEC 執行的成果預設交 REVIEW 審，特別重要的再交 REVIEW_HIGH（使用者 2026-10-27）。「特別重要」現在由上表的重級定義。

### 1.4 資安內容被擋時照順序換人（使用者 2026-10-21、2026-11-24）

資安工作先照原角色派，不預先改派專用模型（使用者 2026-11-24）。EXEC、REVIEW、REVIEW_HIGH 或 INVESTIGATE 因內容涉及資安而拒答、被安全政策擋下，或只給空泛回覆時，Lead 照下面「被擋時的換人順序」換下一級重跑同一個任務：目標、範圍與驗收都不變，也不自行縮小範圍，簡報照下面的規則改寫成防禦性目標。換人不取代 1.2 的分級，重級仍先派 REVIEW_HIGH，被擋才換。重跑時在 Beads 留言「改用 <新角色>：<原角色>被擋」，原 pane 的拒答畫面存到簡報目錄。正式環境、DB 與 push 的權限不因換角色而改變。

換人後的操作方式（使用者 2026-10-21）。下面各條寫「SENSITIVE」的地方，是 2026-11-24 以前專用模型時期的寫法，現在指換人後接手的那一級。「只交資料、不寫報告」已由使用者 2026-11-24 的話取代：報告由接手的那一級自己寫。「Lead 不讀它的畫面與過程內容」使用者 2026-12-03 選 a 拿掉：

- **簡報只寫防禦性目標**：寫要保護什麼、要確認或關閉哪些弱點、怎麼修補、怎麼驗證防護有效，例如「確認正式機是否受影響、列出需要修補的位置、驗證修補後已防住」。不寫攻擊步驟、利用方式或逆向分析的要求。
- **被擋時的換人順序**（使用者 2026-11-24）：一次換一級，模型與強度一律讀 `models.conf`，換人時目標、範圍、驗收與權限都不變。日常、調查、報告：INVESTIGATE → SENSITIVE_REPORT → SENSITIVE_FALLBACK。寫程式：EXEC → EXEC_FALLBACK → SENSITIVE_FALLBACK。審查：REVIEW 或 REVIEW_HIGH → 對應的 FALLBACK → SENSITIVE_FALLBACK。高階困難或使用者指定的資安工作交顧問，不設可派的鍵。這個順序只管「被擋」，不必先問使用者；Codex 額度用完要不要改用 FALLBACK，仍照 1.1 先通知使用者、等指引。各模型的敏感度（越前面越容易被擋）：Astra = Fable = Sol 6.1 > Opus 5.5 = Opus 4.8 > Grok 4.7（使用者 2026-11-24）。2026-11-24 以前的順序是任何角色被擋就改派 SENSITIVE，報告改派 SENSITIVE_REPORT（Opus 4.8），都被擋再派 SENSITIVE_FALLBACK（使用者 2026-10-26、2026-11-09）。
- **給大方向與方法論，讓它填空**（使用者 2026-10-26）：Lead 是較強的模型，負責定方向；簡報寫目標、要回答的問題、交件格式與邊界，再視需要附調查、執行或規劃的方法論（例如「先定母集合→分層篩選→逐筆分類確實／無變化／無法判斷→算出總數與上下限」）。具體的漏洞機制、繞過條件與敏感細節不寫進簡報，讓 SENSITIVE 自己從資料與程式碼補齊；Lead 不提敏感訊息也能主控它。Lead 自己的回覆或派工被安全分類器擋下時，也先改寫成這種大方向＋方法論再派，不在簡報或回覆裡重述機制。
- **資料檔用防禦性用詞**：簡報寫明報告用「影響範圍、受影響位置、風險等級、修補方式、驗證結果」描述。不寫能直接重現攻擊的步驟或利用程式碼；要證明問題存在時，只寫判斷依據，例如版本、設定、程式位置。
- **它要問問題時不在畫面上問**：簡報寫明遇到問題或需要決定時，用防禦性用詞寫進報告檔再停手。

## 2. 各模型的觀察特性

10/27 起每次交件的逐筆紀錄、退回原因分類與回測，記在 `rules/model-observations-format.md`；這一節保留 10/26 以前的觀察，回測確認過的傾向再搬進來。

只寫實際發生過、有日期的事；沒有證據的不寫。結論會隨證據更新。

### 2.0 先看公司，再看強弱（使用者 2026-10-15 定）

派工先依「任務類型適合哪一家的特性」選公司，再依難度選同一家裡的強弱。同一家的模型特性差不多，差別主要在強弱：Fable 比 Opus 強，astra 與 sol 在本專案依角色分工（審查、執行）。

| | GPT 家（sol、astra） | Claude 家（Fable、Opus） |
|---|---|---|
| 長處 | 保守、嚴謹、愛寫測試；守規則；遇到不確定會停下問 | 聰明、有創意、思考面廣；會發現簡報沒想到的問題；中途事實變了能跟著轉 |
| 短處 | 不太會變通：簡報前提錯了也照做，或停下等人 | 細節偶爾不足：漏同類的第二個點、寫錯識別碼、越過邊界 |
| 用在 | 規格已定、要做到滴水不漏的事 | 範圍還不清楚、要判斷與發現的事 |

- 反例要記住：GPT 不等於不會用奇招。所以給 GPT 的簡報仍要寫死禁用手法與範圍。

這也說明「Claude 寫、astra 審」為什麼有效：GPT 的嚴謹正好補 Claude 的細節盲點。反過來，sol 交出的東西，終審要看的是「它是不是死守簡報、卻沒處理到真正的問題」。

2026-10-16 的成本觀察：約 1,200 檔、2 萬行差異的盤查，原本派五個 astra，25 分鐘用掉週額度約 5%（含它自己開的子代理），後來改派 sol。使用者說明是量太大、astra 審查不符成本效益，並非所有審查都派 sol。這是當時的觀察，現行審查依第 1 節的角色與升級條件。

### 2.1～2.5 個別觀察

Codex 共同注意事項（harness 層：開窗、啟動命令、daybreak、斷線重開）在 [model-observations-format.md](rules/model-observations-format.md) 7.5。
