# 總覽

這個 repo 是通用版；ACME 的專屬流程在另一個 ACME 層 repo。這套工作流讓一個人同時帶好幾個 AI 代理做事，而且做過的事、等誰決定、誰在跑，都查得到。這一頁說明它的組成、用到的名詞，以及這個 repo 的內容怎麼對應。

## 角色

工作分給兩種代理，人只做決定。

- **使用者**：定目標、批准範圍、回答要他決定的事。
- **主控**：使用者直接對話的那個代理 session，英文文件裡叫 Lead。它負責定範圍、取得批准、派工、整合結果與最後的審核。主控盡量不自己讀大量檔案或寫大段程式。
- **工作代理**：主控派出去的代理，做完就關掉。分四種角色，各用哪個模型寫在 `snapshot/repo/docs/agents/models.conf`：
  - EXEC：執行，寫程式或改設定。
  - REVIEW：獨立審查。
  - INVESTIGATE：唯讀調查。
  - REVIEW_HIGH：重要改動的高階審查。

同一台機器上可以同時有好幾個主控，各管一個範圍；這是「多個主控」選用組。

## 核心工具與記憶

Beads、Herdr、Claude Code 與 Codex 是核心元件。OpenViking 是選用的跨 session 記憶；不啟用時流程仍能運作。

| 工具 | 管什麼 | 沒有它會怎樣 |
|---|---|---|
| Beads，命令是 `bd` | 任務：每件工作的契約、狀態、等誰、依賴、留言 | 整套流程沒有地方記任務，不能用 |
| Herdr，命令是 `herdr` | 終端機的分頁與窗格，以及每個窗格裡代理的狀態 | 不能派工給另一個 harness 的代理，也看不到誰在跑 |
| Claude Code、Codex | 執行代理的工具 | 核心流程使用這兩種 harness；沒有 Codex 的替代做法尚未驗證 |
| OpenViking，選用 | 跨 session 的記憶與技能的遠端備份 | 記憶只剩 harness 自己的和 Beads 的，細節見 `docs/03-components.md` |

## 流程的骨架

主控的工作是一個循環。每一步靠哪個機制觸發，寫在 `docs/02-capabilities.md`。

1. **開工**：harness 啟動時，hook 自動把 Beads 的工作方式與任務脈絡帶進對話。hook 是 harness 在特定時機自動執行的命令。
2. **定契約**：需要追蹤的工作先查有沒有重複的任務，再寫一份七項的任務契約，交給使用者確認。確認之前不開工。
3. **分類與排名次**：每件任務填一條線與三個分類：嚴重度、緊急度、複雜度。名次由 `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/task-order.py` 照這些欄位與日期算出來，各線分開排。先後看名次，不看任務的優先度欄位。
4. **分級**：開工前把改動分成輕、中、重三級。輕級主控自己做；中級派工並審一輪；重級才用高階審查。
5. **派工**：先對任務跑開工檢查，過了才派；沒有開工紀錄的任務，派工的守門會擋。主控把簡報寫成檔案，再開工作代理。同一個 harness 內用子代理；跨 harness 用 Herdr 開一個窗格。派出去就掛背景監看。
6. **等與叫醒**：代理停手、卡住、要核准或出錯時，監看會叫醒主控。
7. **核對與整合**：主控對交件重新核對，不照單全收；審查通過才合併、提交、結案。交件提交之後，那個代理的窗格會自動關掉；代理的 session 編號留在任務的紀錄目錄，交件被退回時可以接回原來的 session。
8. **要人決定的事**：開成一張決策卡，並在回報裡附卡號。使用者回答後，主控接著做。
9. **停下等人**：停手時當下就在任務上掛標籤與閘門，寫明等誰、等什麼。閘門是一個條件，成立了才會再被提醒。
10. **撈漏掉的**：選用「排程與撈漏」時，排程每 30 分鐘做一次定期檢查，找沒人接的窗格、狀態對不上的任務、可以派的空位；每天 09:00 與 16:00 出一份清單。
11. **留紀錄**：簡報、交件、審查、主控的決定都寫進 `docs/records/<任務編號>/` 並跟著工作一起提交。

未結案的任務只能是六種狀態之一：在跑、等主控、等使用者、延後、可派、排隊中。啟用排程與撈漏後，對不上的會在每輪定期檢查列出。定義在 `snapshot/repo/.agents/skills/herdr-bd-workflow/SKILL.md` 的「任務的 6 種合法狀態」。

## 名詞

這裡是最常用的。讀 `snapshot/` 與 `rules/` 時會碰到的其他名詞，例如 `lens-run`、保險叫醒、等待程式、SENSITIVE 系列，在 `docs/15-glossary.md`。

| 名詞 | 意思 |
|---|---|
| harness | 執行代理的命令列工具。這裡是 Claude Code、Codex、agy |
| session | 一次代理對話。主控是一個長時間的 session |
| 窗格 | Herdr 裡的一個終端機，英文是 pane；一個分頁可以有好幾個窗格 |
| 任務契約 | 開工前寫的七項：目標、範圍、不做什麼、驗收、停止條件等。格式在 `rules/issue-tracker.md` |
| `agent-ready` | Beads 的標籤，表示契約已經由使用者確認、可以開工 |
| `waiting-lead`、`ready-for-human` | Beads 的標籤，分別表示在等主控、在等使用者 |
| 閘門 | 掛在任務上的條件，例如某個時間、某個窗格結束、某個可以用程式判斷的條件 |
| 線 | 任務的分組，各線分開排名次、各有同時在跑的上限。來源專案分六條，名稱寫在 `task-order.conf`，新專案換成自己的 |
| 開工檢查 | 派工前對任務執行 `task-order.py start`。它看這件任務在自己那條線是不是排在前面，以及那條線與全部同時在跑的數目滿了沒有；過了就在任務上記一筆開工紀錄 |
| 排隊中 | 任務的一種狀態：線與三個分類都填了，照名次等空位 |
| 決策卡 | 一件要使用者決定的事，開成一個小任務，列出選項與建議 |
| 定期檢查 | 排程定時做的檢查，找出沒被處理的東西並提醒主控 |
| 每日清單 | 每天兩次的摘要：今天要做的、在等使用者的、明天到期的 |
| 登記簿 | 專案裡的 `.background-task/` 目錄，登記背景監看、排程、每個 session 管的範圍 |
| inbox | 登記簿裡給每個主控的收件匣，排程與監看把提醒放在這裡 |
| 長期監控 | 排程定時跑的檢查腳本，有異常就寫一筆告警並叫醒主控 |
| 通知模式 | 一般、通知、勿擾三種。啟用「Discord 通知」時，勿擾可把要使用者決定的事推到 Discord，從手機回答 |
| 記憶寫三處 | 啟用 OpenViking 時，長期記憶寫進 harness 自己的記憶、Beads 與 OpenViking；沒有啟用時調整規則 |
| 技能 | 一包給代理看的說明與腳本，放在 `.agents/skills/<名稱>/`，需要時才載入 |

## 三層

安裝時照層次做，下層先裝。

| 層 | 內容 | 多久做一次 |
|---|---|---|
| 機器層 | 工具本身、家目錄裡各 harness 的設定、排程單位、Herdr 對各 harness 的整合 | 每台機器一次，有些是每個帳號一次 |
| 專案層 | 規則檔、目標專案的 docs/agents/ 守則、技能、hook 設定、Beads 的資料庫與設定、登記簿、小工具 | 每個專案一次 |
| session 層 | 每個主控的範圍設定、監看登記、交接檔 | 每個主控 session 一次 |

## 這個 repo 的內容怎麼對應

| 你要找的東西 | 在哪裡 |
|---|---|
| 這套工作流背後的概念、換工具時要守住什麼 | `docs/00-core-concepts.md`、`docs/00b-core-concepts-this-repo.md` |
| 主控的流程、派工、監看、決策卡、通知模式的完整說明 | `snapshot/repo/.agents/skills/herdr-bd-workflow/SKILL.md` 與同目錄的 `references/` |
| 上面那個技能的腳本、範本與自測 | 同目錄的 `scripts/`、`templates/`、`scripts/tests/` |
| 專案的規則檔，分節 | `rules/project-rules/` |
| 主控守則、任務系統、模型協作、腳本守則 | `rules/lead-guide/`、`rules/issue-tracker.md`、`rules/model-collaboration/`、`rules/script-rules.md` |
| 代理的登記與收件匣 | `rules/agent-lifecycle/`；排程叫醒是選用 |
| 派代理做唯讀審查的範本 | `rules/review-templates/` 與 `snapshot/repo/docs/agents/review-templates/` |
| 各 harness 的專案設定 | `snapshot/repo/.claude/`、`snapshot/repo/.codex/`，agy 的在 `snapshot/repo/.agents/hooks.json`、`snapshot/repo/.agents/hooks/`、`snapshot/repo/.agents/agents/` |
| 任務順序與開工檢查的程式、設定與設計 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/` 的 `task-order.py`、`task-order.conf`、`start_guard.py`；設計在 `snapshot/repo/docs/records/acme-arch-zjoxa/` 與 `snapshot/repo/docs/records/acme-arch-zjoxa.3/` |
| Beads 的專案設定與 git hook | `snapshot/repo/.beads/` |
| 排程單位的現況，選用 | `snapshot/home/.config/systemd/user/` |
| 監看框架，選用 | `snapshot/repo/tools/lead-monitors/` |
| 其他小工具 | `snapshot/repo/tools/` |
| agy 的設計、進度與實測結果，選用 | 調查紀錄留在來源專案，通用版不收；結論寫在 `docs/09-harness-agy.md` |
| 來源專案的固定流程，例如合併與部署 | ACME 層的固定流程文件 |
| 客服工單到技術的流程 | ACME 層的客服工單流程文件 |
| harness 要提供什麼、harness 以外有哪幾層 | `docs/16-outside-the-harness.md` |
| 來源機器上只記錄、沒有收原檔的設定 | `docs/18-machine-records.md` |
| 腳本和 harness 之間交換什麼、第四種 harness 怎麼接 | `docs/21-harness-contract.md` |
| 來源主控只寫在記憶裡、沒有寫進規則的工作習慣 | 通用的 200 條收在 `rules/habits/` 與各選用組的 `habits.md`；來源專案業務專屬的只列主題，在來源專案那一層 repo 的「只寫在記憶裡的工作習慣」一頁 |

這個技能檔超過部分 harness 單檔讀取上限時要分段讀。

## 目錄

兩個 kit 使用相同目錄；通用版先讀，ACME 層只補專案專屬內容。

| 路徑 | 內容 |
|---|---|
| `README.md` | 閱讀順序、核心與選用、安裝紀錄、更新 |
| `AGENTS.md`、`CLAUDE.md` | 在 kit repo 工作的規則 |
| `SOURCE.md`、`CHANGELOG.md` | 來源提交與同步變更 |
| `INDEX.tsv`、`NOT-VERBATIM.tsv` | 項目的去處與快照的改動 |
| `docs/` | 安裝代理的說明與選用組入口 |
| `rules/` | 目標環境的規則 |
| `snapshot/repo/` | 來源的程式、設定與範本 |
| `snapshot/home/` | 機器層的對照檔，不複製安裝 |
| `tools/` | 通用版的檢查工具 |
