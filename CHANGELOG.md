# 變更紀錄

新的在最上面。來源提交就是版本：拿目標專案安裝紀錄 `./docs/agents/workflow-kit-install.md` 記的來源提交，找出它之後的每一筆，照「已經照這個 kit 裝過的環境要做的事」逐筆做。條目前面的〔〕寫去處；通用選用寫組名。

## 2026-12-11　來源 8cef9ac6..8cef9ac6

這一筆只改說明，來源提交和上一筆相同。

### 新增

- 〔通用核心〕`docs/00-core-concepts.md`：這套工作流背後的 12 項概念，和用哪一種工具無關。內容是放手的判定、擋錯的層次、驗證、環境與文字、順序。
- 〔通用核心〕`docs/00b-core-concepts-this-repo.md`：一張表列出這個 repo 用什麼守住每一項、換成別的工具時要守住什麼；另一節列出這個 repo 給不了的。

### 改動

- 〔通用核心〕`README.md`：開頭加一段指到上面兩頁，「讀的順序」把第一頁排在第 2、第二頁接在總覽後面，「核心」與「相依的東西」各補一句。`AGENTS.md` 的「你多半是被叫來做哪一種事」加第 6 種：只要概念、不用這裡的工具；「安裝時要守的事」加一條：裝完告訴交辦的人還缺什麼。`docs/01-overview.md` 的對應表與 `docs/16-outside-the-harness.md` 的開頭各加一處指標。

### 拿掉

- 沒有。

### 已經照這個 kit 裝過的環境要做的事

- 程式與設定不用動。照 `docs/00b-core-concepts-this-repo.md` 的「這個 repo 給不了的」，把適用於目標專案的幾項回報給交辦的人一次；新裝的環境在安裝收尾時就會做這一步。要判斷某一類工作能不能放手，或想換掉其中一個工具時，讀新的兩頁。

### 這次沒有驗證的

- 對照表「換工具時要守住的」那一欄，沒有人照著它換過工具。

## 2026-12-10　來源 90b16a6e..8cef9ac6

### 新增

- 沒有。

### 改動

- 〔排程與撈漏〕定時檢查 `K/scripts/herdr-agents-status.sh`：產生每日清單時，目標專案有 `./tools/ticket-flow/ticket_flow.py` 才呼叫它的 `digest`，把結果附在清單後面，逾時 60 秒；失敗時清單多一段「⚠ 工單狀態摘要失敗」，後面接那支程式的輸出。這支程式屬於來源專案那一層，通用版沒有它，沒有時這一段不會執行。寫法和同一段呼叫 `./tools/merge-deploy/queue_health.py` 的方式相同，只差逾時的秒數與參數。
- 〔通用核心〕`README.md` 不再寫來源提交的編號與「第一版」，只指到 `SOURCE.md` 與這份紀錄；`docs/14b-known-issues-docs-unverified.md` 沒有收的清單，開頭的個數從 39 更正為 38，表的各列加起來本來就是 38，檔頭寫明「這一版」指 `SOURCE.md` 記的提交。
- 〔排程與撈漏〕`docs/11b-adjustments-optional.md` 的「連動」補一句：定時檢查出每日清單的那一段另有兩個呼叫，檔案存在才執行，只裝通用版時不用處理。

### 拿掉

- 沒有。

### 已經照這個 kit 裝過的環境要做的事

- 啟用了「排程與撈漏」的環境：把 `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh` 換成這一版。沒有啟用的不用動。

### 這次沒有驗證的

- 新的那一段沒有在目標專案實際跑過。

## 2026-12-10　來源 第一版..90b16a6e

通用版的第一版。在這之前只有一個 kit `agent-workflow-kit`，上一次對到來源提交 `70c30eab`（2026-12-08）；這次把它拆成通用版與來源專案那一層。下面的「新增」與「改動」是和那個舊 kit 比。

### 新增

- 〔通用核心〕核心與選用的分法：每個項目的去處與理由在 `INDEX.tsv`；11 個選用組各有入口 `docs/optional/<目錄名>.md`。
- 〔通用核心〕開工時載入的契約步驟 `rules/beads-prime.md`，放回目標專案時是 `./.beads/PRIME.md`：每個 session 開工都會讀到；舊 kit 漏收。
- 〔通用核心〕共用工作目錄的 git 守門 `.claude/hooks/shared-git-guard.py` 與測試：擋在共用工作目錄跑 merge、rebase、換分支這類命令。擋下時的提示指到來源專案才有的一支合併腳本，見 `docs/14b-known-issues-docs-unverified.md`。
- 〔通用核心〕記憶索引守門 `.claude/hooks/memory-index-guard.py` 與測試：記憶索引每則的長度上限。
- 〔通用核心〕守門程式的測試在提交前執行：`tools/git-hooks/guard-tests.py`、對照表 `guard-tests.tsv`，掛在 `pre-commit` 尾端。
- 〔通用核心〕Codex 規則檔長度檢查 `tools/git-hooks/codex-rules-limit.py`，掛在 `pre-commit` 尾端。
- 〔通用核心〕命令拆解的共用模組 `K/scripts/shell_segments.py`、自測環境 `selftest_env.py`、已知不過的基準 `tests/known-failure-baselines.json`。
- 〔通用核心〕工程用詞表 `rules/engineering-terms.md`。
- 〔通用核心〕`addbacks/`：通用版為了讓核心單獨能用而拿掉的段落，啟用選用組時照 patch 加回。
- 〔通用核心〕檢查工具 `tools/kit_check.py`；`tools/scan_hardcoded.py` 加 `--list`，逐筆印到標準輸出。

- 〔通用核心〕記憶裡的做法 `rules/habits/`：來源專案只寫在記憶裡、規則與技能沒有條文的做法 174 條，分 10 個主題，另有 26 條在 8 個選用組的 `rules/optional/<目錄名>/habits.md`。不每輪載入，規則檔只放索引。舊 kit 只列了主題。

### 改動

- 〔通用核心〕規則從「逐字節錄並照行號切」改成「從原文刪改」：拿掉來源專案自己的節與事例，其餘照原句。每一節的去處在 `rules/SECTIONS.tsv`。
- 〔通用核心〕說明文件不再用行號引用，改用節名、函式名或設定鍵。
- 〔通用核心〕規則與記憶裡的做法不放使用者的原話，只留「使用者 日期」。使用者 2026-12-10 決定。
- 〔通用核心〕事件回報的時間檢查：決策卡守門 `K/scripts/ask-card-guard.py` 多檢查事件行的時間和時鐘差多少；被擋下重寫的事件行不重複轉送。
- 〔通用核心〕派工守門 `K/scripts/herdr-watch-guard.py`：不准分割主控自己的窗格；命令的拆法改用 `shell_segments.py`。
- 〔通用核心〕開工檢查 `K/scripts/start_guard.py`：沒有標記的派工也檢查，認提示裡的紀錄目錄路徑；任務缺開工紀錄時只提醒、不擋。
- 〔通用核心〕整套自測 `K/scripts/tests/selftest-all.py`：66 組，執行時清掉環境變數；結尾分開列通過、已知不過、不如預期。參考結果在 `docs/12-verify-checklist.md`。
- 〔通用核心〕專案設定檔 `snapshot/repo/.claude/settings.json` 只掛核心的 hook，共 17 條。
- 〔Discord 通知〕勿擾的開窗規則 `K/scripts/dnd_policy.py`：分割主控的窗格從放行改成升級。
- 〔排程與撈漏〕監看框架 `K/scripts/monitor_systemd.py` 的 `install()`：清理工作樹的排程單位多寫三個環境變數，見 `docs/19-worktree-cleanup.md`。
- 〔排程與撈漏〕`K/scripts/claude-wake.py`：收件匣裡的決策卡讀不到時不中斷，印出錯誤後繼續處理其餘項目。

### 拿掉

- 〔agy〕來源專案調查 agy 的紀錄整個目錄：設計、進度、實測結果與擷取的原始紀錄，公開的 repo 不放。結論寫在 `docs/09-harness-agy.md`，理由在 `docs/13-not-included.md` 的「agy 的調查紀錄」。
- 〔排程與撈漏〕監看框架的說明檔、告警去重與只記統計的告警兩支程式與它們的測試、叫醒問題的根因分析：內容綁來源專案的業務，放到來源專案那一層。
- 來源專案自己的流程移到另一個 repo `agent-workflow-kit`：客服工單、合併與部署、命令單的執行身分檢查、共用儲存的列舉守門，以及主控守則、任務系統、模型協作指南裡講這些的條文。
- 舊 kit 的 `MANIFEST.tsv`、`HARDCODED.tsv`、寫死值的統計頁，以及照行號切規則、重對行號、產生快照的三支工具。快照的對照改由 `kit_check.py verify` 直接和來源提交比；寫死的值改成當場列出。
- 通用版快照裡屬於選用組的四段：`pre-commit` 尾端的群組可讀與 agy 兩段、`post-merge` 尾端的 agy 提醒、設定檔裡顧問聯絡守門那一條 hook。記在 `NOT-VERBATIM.tsv`，原樣在 `addbacks/`。
- 〔Discord 通知〕勿擾範本 `snapshot/repo/.agents/skills/herdr-bd-workflow/templates/dnd.toml` 裡來源的正式主機、受保護路徑、唯讀包裝命令、可以推的 PR 與兩組例外：改成佔位字或空的，格式寫在註解。同一個技能講這幾個設定的兩份參考文件與勿擾政策的自測跟著改。另外拿掉技能鎖定檔裡一個和工作流無關的條目，記在 `NOT-VERBATIM.tsv`。排程單位檔的 `PATH` 換成簡短的例子；那幾個檔是機器上的紀錄，不在來源的 repo 裡，說明在 `docs/05-machine-linux.md`。
- 快照裡的使用者原話：技能文件、定時檢查的參數檔、模型設定檔、監看登記與四份設計紀錄共 14 處，換成一句做法或轉述，只留「使用者 日期」。`snapshot/repo/tools/lead-monitors/lib.sh` 的 `LM_HOSTS` 預設改成空的，註解不再寫主機與登入方式。模型設定檔的註解、模型協作規則與詞彙表拿掉一個模型的名稱。另有兩處不帶引號的寫法也換成轉述：行事曆同步設計稿一個條目的開頭、定時檢查程式的一句註解；模型觀察規則兩個條目的開頭改成做法句。

### 已經照這個 kit 裝過的環境要做的事

還沒有照通用版裝過的環境。照舊 kit（來源提交 `70c30eab` 或更早）裝過的環境，要跟上這一版時做下面幾件：

- 建安裝紀錄 `./docs/agents/workflow-kit-install.md`：對照 `README.md` 的「選用組」，把目前實際在用的組填進去；來源提交先填舊 kit 的那一個，做完下面幾項再改成 `90b16a6e`。
- 比對並更新主控工作流技能的目錄 `./.agents/skills/herdr-bd-workflow/`；目標專案改過的寫死值照 `docs/11-adjustments.md` 重新套一次。
- 加兩支 hook 腳本與測試：`shared-git-guard.py`、`memory-index-guard.py`，並照 `docs/07-harness-claude-code.md` 掛進設定檔。
- `pre-commit` 尾端加兩段：`codex-rules-limit.py` 與 `guard-tests.py`；放 `tools/git-hooks/guard-tests.tsv`。
- 放 `./.beads/PRIME.md`，素材是 `rules/beads-prime.md`，內容照目標專案的任務系統規定調整。
- 規則檔照 `rules/SECTIONS.tsv` 的 `note` 欄看每一節和上一版的差別；目標專案自己那一段不動。
- 沒有啟用 agy 的環境，拿掉 `pre-commit` 與 `post-merge` 尾端的 agy 兩段。

### 換成假值的

- 來源專案的名稱在整個 repo 換成假名，內容與路徑都換。換的是這幾類：品牌、公司的 GitHub 組織、主機與帳號、專案與 repo、內部代號、位址。這個 repo 是公開的，使用者 2026-12-10 決定。對照見 `README.md` 開頭與 `docs/11-adjustments.md` 的「1. 新專案要先決定的值」。已經照舊版裝過的環境不用做任何事；拿 kit 的檔和目標專案比對時，這些名字的差別不算不同。

### 這次沒有驗證的

- 沒有在乾淨的機器或新專案實際照這一版裝過。
- 整套自測只在來源機器、只放了通用版快照的新 repo 跑過一次：通過 45、已知不過 19、不如預期 2。別的機器與沒有 uv 快取的環境沒有量過。
- 所有 hook 的行為是讀程式得到的，沒有在新專案實際觸發。
- `addbacks/` 的 patch 只驗證過套得上、套完和來源相同；加回之後的實際執行沒有驗證。
- 沒有 Codex 時的改法、Beads 的初始化步驟、`bd setup` 和複製進來的檔怎麼並存，都沒有人驗證過。
- 記憶裡的做法沒有人在新專案照著用過；哪幾條換了專案不適用，要用過才知道。
- 完整的清單在 `docs/14b-known-issues-docs-unverified.md` 的「這次同步沒有驗證的」。
