# 名詞表

讀 `snapshot/` 與 `rules/` 時會碰到、`docs/01-overview.md` 的名詞表沒有列的名詞都在這裡。每一項寫意思、出處，以及新專案要不要理它。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 流程裡的名詞

| 名詞 | 意思 | 出處 |
|---|---|---|
| `lens-run` | 寫在子代理提示第一行的標記，格式是 `lens-run: <任務編號>`，沒有對應任務時寫 `lens-run: none`。登記代理的程式讀這一行，把子代理連到任務，定期檢查才知道哪件任務有代理在跑。名字來自任務總覽介面 beads-lens。 | `K/scripts/agent-runs.py` 的 `claude_marker()` |
| `lr_` 開頭的標記 | Codex 的子代理用的同一種標記。Codex 的任務內容讀不到，所以標記改放在子代理的名稱裡，例如 `lr_abcd_1__probe`：`lr_` 後面是去掉前綴、把點換成底線的任務編號；`lr_none` 表示沒有對應任務。 | `rules/agent-lifecycle/1-registry-and-inbox.md` 的「登記與對應任務」一節；`K/scripts/agent-runs.py` 的 `codex_marker()` |
| 事件行 | 主控給使用者的回報，每件事一行，開頭是燈號與時間。🟢 不用使用者做；🟡 要使用者決定或執行；🔴 緊急。回覆結束的 hook 會擷取這種行，啟用 Discord 通知時可推到 Discord。 | `rules/project-rules/2-workflow.md` 的「工作流覆寫」一節 |
| 有範圍設定的 session | 登記簿裡有 `sessions/<session 編號>/scope.conf` 的 session。只有這種 session 會收到提醒、被算進定期檢查。原文有時寫成 opt-in session。 | `K/SKILL.md` 的「6. 上限與「有空位可派」」一節；「已知限制」一節 |
| 工作包 | 授權的單位：一次說清楚結果、範圍、驗收與回復條件，獲准後連續做完，中途不逐步請示。 | `rules/project-rules/2-workflow.md` 的「工作包授權與停止條件（2026-09-09 使用者確認）」一節 |
| 產生物 | 工具或安裝程式在來源機器上產生的檔。快照收了它們只是用來對照，新機器要用同一個工具重新產生。`snapshot/home/` 底下的都算。 | `docs/11-adjustments.md` 第 4 節 |
| Agent 工具子代理 | Claude Code 在自己的 session 裡開的子代理，不經 Herdr。唯讀調查的角色用這種方式派。 | `K/SKILL.md` 的「2. 派工（Herdr 只派 Codex 與 SENSITIVE 系列）」一節 |
| ack | 主控處理完收件匣的一個項目之後，執行項目檔頭寫的那行命令，把它標成已處理。一般提醒依種類去重；決策卡回答逐筆保留，各筆檔頭都寫著 ack 的命令。 | `rules/agent-lifecycle/1-registry-and-inbox.md` 的「inbox 如何送達與完成」一節；`K/scripts/inbox-wait.py` 的 `manual_wait()` 內的 `send()` |
| `watch_uid` | 監看識別碼。登記背景程序時產生，掛監看的命令尾端要原樣保留 `# watch-uid=…` 這個標記，登記簿靠它對應。 | `K/SKILL.md` 的「8. 登記簿與「載入背景監控」」一節 |
| 里程碑卡、`bd gate` | 一張代表「某件事發生了沒有」的閘門卡，好幾件任務可以共用同一張。用 `bd gate create` 建立，事情發生後用 `bd gate resolve` 解除。 | `K/SKILL.md` 的「4. 停下等人：標籤、觸發條件、閘門」一節 |
| `gate_when` | 寫在任務 metadata 裡的一個條件，例如某個 PR 合併了。定期檢查自己判斷它成立了沒有，成立就提醒主控解除閘門。 | `K/SKILL.md` 的「4. 停下等人：標籤、觸發條件、閘門」一節 |
| 三個分類 | 任務的三個附加欄位：`sev` 是嚴重度，`urg` 是緊急度，`cx` 是複雜度。另有 `lane` 記這件任務屬於哪一條線。 | `rules/issue-tracker.md` 的「三個分類與順序」一節 |
| 名次 | 任務在自己那條線裡的先後。由 `task-order.py` 照三個分類與日期每次現算，不存檔；手動搬動要寫理由。 | `K/scripts/task-order.py`；設計在 `snapshot/repo/docs/records/acme-arch-zjoxa/design-task-order-r1.md` |
| `now` | 使用者當天要的事。用 `task-order.py now` 記在任務上，這件任務就排到最前面。 | `K/scripts/task-order.py` 的 `cmd_now()` |
| 開工紀錄 | 開工檢查通過時寫在任務上的 `start_ok_at`。派工的守門看的就是這個欄位。 | `K/scripts/task-order.py` 的 `start_locked()` |
| 接回 | 交件被退回時，用代理原來的 session 編號重開同一個 session，不用重講背景。編號記在任務紀錄目錄的 `agent-sessions.tsv`。 | `K/references/harness.md` 的「代理 session 與接回」一節 |
| `PANE_KEPT` | 交件後自動關窗格沒有關成時印的結果行，後面帶原因。設定 `PANE_AUTOCLOSE=0` 可以停用自動關閉。 | `K/scripts/background-task.py` 的 `cmd_pane_close_delivered()` 與其內的 `kept()` |
| `meeting` 標籤 | 任務裡有事要拿到會議上談時加的標籤；`meeting:<對象>` 寫要和誰談。 | `rules/triage-labels.md` 的「要在會議上談的標籤」一節 |
| 工作樹 | git 的 worktree：同一個 repo 另外取出一份到別的目錄，各自在不同的分支上工作。程式與工具的修改在工作樹做，審過才合進主線。文件裡兩種寫法都有。 | `rules/lead-guide/3-working-with-others.md` 的「5. 跟代理互動」一節 |
| 部分取出 | 新開的工作樹只取出需要的目錄，不取出整個 repo，省磁碟空間。git 的說法是 sparse checkout。 | `K/scripts/worktree-create.py` |
| `hookSpecificOutput`、`permissionDecision` | Claude Code 的 hook 回傳格式裡的兩個鍵：前者包住要帶給模型的文字或對工具的決定，後者的值是擋下或放行。 | `docs/21-harness-contract.md` 的「輸出」 |
| 線別 | 任務屬於哪一條線，記在 metadata 的 `lane`。來源有六條：`fix`、`feature`、`product`、`security`、`infra`、`tooling`。每條線各自排名次，各有同時在跑的上限。 | `rules/issue-tracker.md` 的「建立任務時必填：專案、節點與來由」一節 |
| 排隊中 | 未結案任務六種狀態的其中一種：線別與三個分類都填了，照那條線的名次等空位。 | `rules/project-rules/2-workflow.md` 的「工作流覆寫」一節 |
| 開工檢查 | 開工或派工前執行的 `task-order.py start <任務>`。三件事都過才寫開工紀錄：任務分類了、名次沒有被前面的擋住、那條線與總空位都還沒滿。 | `K/scripts/task-order.py` 的 `start_check()` 與 `cmd_start()` |
| 交件完成檔 | 工作代理交件時在任務紀錄目錄寫的 `.done` 結尾的檔，例如 `report.done`。可只寫 `pane=` 一行，此時報告與完成檔要同名；不同名時另寫 `report=`。主控的監看看到它就知道交件了；自動關窗格要它和報告都已經提交才關。 | `rules/model-collaboration/2-briefs-review-evidence.md` 的「3.1 簡報寫成檔案，提示詞只指向檔案」一節；`K/scripts/background-task.py` 的 `cmd_pane_close_delivered()` 內的 `kept()` |
| 放行規則 | Codex 的 `~/.codex/rules/` 底下的檔。寫在裡面的命令可以在沙盒外執行，不用每次問。 | `docs/08-harness-codex.md` |
| 自動審核 | Codex 的 `approvals_reviewer = auto_review`。要核准的動作先交給另一個模型照 `[auto_review]` 的 `policy` 文字判斷，不是每次問人。 | `docs/08-harness-codex.md`；`docs/18-machine-records.md` 第 2 節 |
| `.skill-lock.json`、`npx-skills.yaml` | 兩份技能來源清單。前者記家目錄層級裝了哪些技能、各從哪個 repo 來；後者是 ai-dev 照著執行 `npx skills add` 的清單。 | `docs/03-components.md`；`snapshot/home/.agents/.skill-lock.json`、`snapshot/home/.config/ai-dev/npx-skills.yaml` |
| 本機代理 | 來源機器的 shell 設了大寫的 `HTTP_PROXY` 等三個變數，指向本機的一個代理。認得這些變數的工具對外都經過它；新機器不需要就不設。 | `docs/18-machine-records.md` 第 5 節 |
| zsh 安全 | 來源控制主機的互動 shell 是 zsh，這個詞指給人貼的命令在 zsh 也要能跑。 | `rules/script-rules.md` 的「執行腳本設計與驗證原則」一節 |

## 模型與角色

角色與模型的對應都在 `snapshot/repo/docs/agents/models.conf`。四個基本角色在 `docs/01-overview.md`；下面是那份設定裡其他的名字。

| 名詞 | 意思 | 新專案怎麼處理 |
|---|---|---|
| `_FALLBACK` 結尾的鍵 | 某個角色的備援模型，例如 `MODEL_REVIEW_FALLBACK` | 照新環境用得到的模型填 |
| SENSITIVE 系列 | `SENSITIVE`、`SENSITIVE_REPORT`、`SENSITIVE_FALLBACK` 三個角色。做資安類工作時模型可能拒答；被擋時照這個順序換下一級模型重跑 | 不做這類工作的專案用不到，可以整段拿掉。拿掉之前先讀 `docs/11-adjustments.md` 的「派工前的檢查」：`models.conf` 裡沒有 `MODEL_SENSITIVE_REPORT` 時，在 Herdr 裡開 Claude 當工作代理的命令都會被擋。留著的話要確認三個模型在新環境都用得到 |
| Fable、Grok、terra、sol、luna、astra | 模型的名字或暱稱，分屬三家供應商。Fable 是來源專案試用過、後來換回去的模型 | 換成新環境用得到的模型 |
| `daybreak`、`-c daybreak=false` | Codex 的一個設定。來源專案規定，非 SENSITIVE 的角色開 Codex 時一律加 `-c daybreak=false`；不加的話，別的視窗改過全域設定之後，有的模型只回一句無法確認支援就停住。出處是 `rules/model-observations-format.md` 的「7.5 Codex 共同注意事項（harness 層）」一節 | 用 Codex 當工作代理時照做 |
| REVIEW_HIGH 的「A／B／C 條件」 | `models.conf` 的 REVIEW_HIGH 註解裡的舊說法。來源專案 2026-11-26 改用輕、中、重三級，重級才派 REVIEW_HIGH。A、B、C 各是什麼，快照裡已經沒有定義；`rules/` 有幾處還寫著「A 條件」，指的是資安範圍 | 以 `rules/model-collaboration/1-roles-tiers-models.md` 第 1.2 節的三級為準 |

## 第三方的技能

`rules/project-rules/2-workflow.md` 提到三套別人維護的技能。它們都沒有收；沒有裝的專案把提到它們的規則拿掉，位置在 `docs/10-project-setup.md`。

| 名詞 | 是什麼 |
|---|---|
| Matt skills | 來源是 `mattpocock/skills` 的一組技能，48 個第三方技能裡有 24 個是它的。來源專案未指定流程時預設從這一組挑 |
| Superpowers | 另一套高階流程的技能，來源專案只在使用者指定時才用 |
| OpenSpec | 寫規格用的命令列工具與它產生的技能，同樣只在使用者指定時才用 |

## 佔位字

範本裡要換掉的字有大括號與 `@` 兩種寫法，依出現的位置分三種處理方式。

| 寫法 | 出現在 | 誰來換 |
|---|---|---|
| `{SKILL_DIR}`、`{PROJECT_ROOT}`、`{START}` | `K/templates/` 的 `herdr-fallback-check.md`、`herdr-daily-digest.md`；`background-task-README.md` 只有 `{SKILL_DIR}` | 複製到登記簿時手動換。前兩個換成絕對路徑；`{START}` 換成建立時間，格式是 `YYYY-MM-DD HH:MM` |
| `@PROJECT_ROOT@`、`@PATH@`、`@SCRIPT@`、`@HERDR_SOCKET_PATH@`、`@DND_SCRIPT@`、`@BOT_SCRIPT@`、`@CREDENTIAL@` | `K/templates/systemd/` 與 `systemd-dnd/` 的排程單位範本；`herdr-dnd-bot.md` 裡的 `@PROJECT_ROOT@` | 安裝程式自動換，不要手動改。出處是 `K/scripts/schedule-install.py` 的 `main()` |
| `@PYTHON@`、`@SKILL@`、`@PROJECT_ROOT@` | `K/templates/monitors/` 的兩份登記範本 | 手動換。`@PYTHON@` 是 uv 管理的 Python 3.14 的絕對路徑，`@SKILL@` 是技能目錄的絕對路徑 |



## 排程與撈漏

〔選用：排程與撈漏〕

| 名詞 | 意思 | 出處 |
|---|---|---|
| 定時檢查 | 排程每 30 分鐘跑一次的檢查，把停手沒人接的代理、在跑卻沒有監看的代理、狀態不明的任務這類漏接的事寫進主控的收件匣。規則與技能的原文叫「兜底檢查」，兩個詞指同一件事。 | `K/SKILL.md`；`rules/lead-guide/2-self-checks.md` 的 3.3 |
| 單次叫醒 | 主控是 Claude Code 時，自己排的下一次醒來時間。每次只排一個，醒來處理完再排下一個。來源專案正在試行用等待程式取代它，見下面「等待程式」那一列。 | `K/references/wake-and-cost.md` |
| 保險叫醒 | 另一個重複執行的排程，只檢查單次叫醒有沒有漏排，有漏才補排，自己不讀收件匣。文件裡的「補漏排」指的就是這件事。來源專案現在關著。 | `K/references/wake-and-cost.md` 的「哪些事情會叫醒主控」一節 |
| 載入背景監控 | 使用者對主控說的一句話。主控聽到才建立範圍設定、排叫醒、掛回監看。一般的 session 不會自動做這些事。 | `K/SKILL.md` 的「8. 登記簿與「載入背景監控」」一節 |
| linger | systemd 的設定，讓使用者層級的排程在登出後繼續跑。 | `docs/03-components.md` |
| `CronCreate` | Claude Code 內建的排程工具。主控是 Claude Code 時用它排單次叫醒；排的東西只活在那個 session 裡，重啟就消失。 | `K/SKILL.md` 的「8. 登記簿與「載入背景監控」」一節；`snapshot/repo/.agents/skills/lead-restart-broadcast/SKILL.md` 的「四、交接檔」一節 |
| scratch 煙霧 | 來源沒有解釋。從上下文看，是先在一個臨時的目錄做一次最小的試跑，再到正式的專案驗收；這是推論。 | `rules/optional/scheduling/agent-lifecycle-wake.md` 的「合併後安裝與回復」一節 |
| S9 修訂 | 來源專案一份設計稿裡的編號，設計稿沒有收。讀到可以略過。 | `rules/optional/scheduling/agent-lifecycle-wake.md` 的「Claude 單次叫醒」一節 |
| 等待程式 | Claude Code 主控被叫醒的另一種做法，試行中。帶 `asyncRewake` 的 hook 在開工與回覆結束時啟動它。它在背景定時看收件匣，預設每 20 秒一次：有到期的項目、而且距離啟動夠久，就結束並叫醒 session。原文有時寫 waiter。 | `K/scripts/inbox-wait.py` 的 `receives()`、`decision()` 與 `main()` |
| 保溫 | 等待程式在沒有到期項目時，隔一段時間送一個很短的回合，讓 harness 的快取不過期，下次真的被叫醒時不用重新載入整份對話。同一段閒置最多保溫 36 小時。 | `K/scripts/inbox-wait.py` 的 `decision()`；設計在 `snapshot/repo/docs/records/acme-arch-4nkcl/design-wake-hybrid-20261207.md` |
| `asyncRewake` | Claude Code 的 hook 設定。帶這個設定的 hook 在背景執行；它以結束碼 2 結束時，harness 把它的輸出當成新訊息，叫醒閒置的 session。 | `snapshot/repo/docs/records/acme-arch-4nkcl/design-wake-hybrid-20261207.md` 的「設計」一節 |
| 巡檢 | 告警的一種分級。同一個來源、同一種樣式的告警在 60 分鐘內到了上限，之後的改成巡檢：不叫醒主控，晚一點一起看。預設關著。 | `K/references/settings.md` 的「長期監控與告警」一節 |
| 單次叫醒鏈 | 「單次叫醒」一輪接一輪排下去的整條鏈。有一輪沒排下一次，鏈就斷了。 | 同「單次叫醒」 |
| 部署金鑰、備份分支 | 清理 worktree 時，沒合併又久沒動的分支先推到遠端的 `archive/worktree/` 底下再刪，這種分支叫備份分支。推送用每個 repo 專用的部署金鑰，路徑經環境變數帶入。 | `K/scripts/worktree_simple.py` 的設定常數及 `remote()` |

## Discord 通知

〔選用：Discord 通知〕

| 名詞 | 意思 | 出處 |
|---|---|---|
| A1～A6、W | `dnd.toml` 裡 `[allowlist]` 與 `[exceptions]` 用的代號，是勿擾模式下的命令類別。A1～A6 符合條件就不問人直接放行，例如 A1 是只讀的命令、A1b 是對正式主機與雲端的只讀查詢、A3 是改自己名下的任務、A4 是派工；W 是使用者已經逐項批准過的工作包步驟。 | `K/scripts/dnd_policy.py` 的 `classify()` |
| H 類、S 類 | 勿擾模式替命令分的類。H 類是硬禁止：就算使用者在 Discord 按了批准，仍然要回到終端機處理。S 類可以先提出工作包的請求。 | `K/references/dnd.md` 的「主控如何處理事件」一節 |

## agy

〔選用：agy〕

| 名詞 | 意思 | 出處 |
|---|---|---|
| 轉接程式 | 讓 agy 執行 Claude Code 專案 hook 的那支程式。它把 agy 的事件轉成 Claude Code 的格式，執行對得上的 hook，再把結果轉回去。 | `snapshot/repo/.agents/hooks/claude-hooks-adapter.py` |
| `PreInvocation`、`PostInvocation` | agy 才有的兩個 hook 事件：每回合第一次呼叫模型之前、之後。轉接程式把前者當成 Claude Code 的 `UserPromptSubmit`。 | `snapshot/repo/.agents/hooks/claude-hooks-adapter.py` 檔案說明中的「事件對照」 |
| `GEMINI.md` 的後段 | agy 讀規則檔有長度上限。來源的做法是讓 `GEMINI.md` 只放 `AGENTS.md` 被截掉的後半，由程式產生，兩個檔接起來才是全文。 | `docs/09-harness-agy.md` 的「規則檔」 |

## 行事曆同步

〔選用：行事曆同步〕

| 名詞 | 意思 | 出處 |
|---|---|---|
| `gws` | Google Workspace 的命令列工具。行事曆同步用它；登入是 OAuth，權杖存在系統的金鑰圈。 | `docs/03-components.md`；`docs/18-machine-records.md` 第 5 節 |

## 任務總覽

〔選用：任務總覽〕

| 名詞 | 意思 | 出處 |
|---|---|---|
| beads-lens | 看任務總覽的介面，是另一個獨立的 repo，沒有收。技能的腳本都不呼叫它，沒有它主控的流程照樣運作。 | 快照裡只有 `snapshot/repo/tools/ops-overview/charm.sh` 這一行啟動命令提到它 |
