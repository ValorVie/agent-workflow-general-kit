# 選用組：任務總覽

目錄名 `overview-tui`。啟用之後，在終端機用 beads-lens 一頁看任務總覽；不啟用時用每日清單與 `bd` 的命令看同樣的資訊，技能的腳本都不呼叫 beads-lens，核心照樣運作。

## 多了什麼能力

啟用後多一個唯讀的終端機介面。

- `snapshot/repo/tools/ops-overview/charm.sh` 是啟動它的一行命令，檔頭的說明寫它是唯讀、按 `q` 離開，命令列參數原樣傳給 beads-lens。
- beads-lens 讀專案根目錄的 `.beads-lens.json`；已知的鍵 `task_order` 讓它執行 `task-order.py lanes --json` 取得任務的順序，見 `docs/03-components.md` 的「相依的 repo 與技能」。
- 代理不能操作互動畫面；規則寫的是改用 `--snapshot` 印一頁，或用 `--json` 輸出資料，見 `rules/lead-guide/1-role-and-handover.md` 的「2. 上任、接手或對話被壓縮之後」。
- 不啟用時的替代：每日清單 `bash .agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh --digest`；被擋的任務用 `bd blocked`，見 `rules/lead-guide/2-self-checks.md` 的「3.1 有沒有事情停著沒推」。

## 要另外準備什麼

要另外裝 beads-lens，它是另一個 repo，這個 kit 沒有收。

- beads-lens 的執行檔。來源機器放在家目錄的 `~/beads-lens/beads-lens`，不在 `PATH` 上；版本與下載來源沒有記錄，見 `docs/03-components.md` 的「相依的 repo 與技能」與 `docs/13-not-included.md`。
- `./.beads-lens.json`，beads-lens 的專案設定。來源的那一份大半是來源專案各 session 的對照，沒有收；除了 `task_order` 以外的鍵名沒有記錄。

要使用者提供的：beads-lens 裝在哪裡。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 問的時候一起說：beads-lens 要另外取得，這個 kit 只有啟動它的一行命令。
2. **beads-lens 裝在哪裡？** 寫進 `./tools/ops-overview/charm.sh` 的 `exec` 那一行，也寫進規則裡的 `<beads-lens 的安裝目錄>` 佔位字。
3. **要不要寫 `./.beads-lens.json`？** 要讓 beads-lens 照任務順序排時才寫，至少有 `task_order`。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| G15 | 啟動任務總覽的一行命令 | `snapshot/repo/tools/ops-overview/charm.sh` |
| I12 | beads-lens | 另一個 repo，另行安裝 |

### 規則

- 這一組沒有規則檔，`rules/optional/` 底下沒有它的目錄；核心規則檔裡也沒有標〔選用：任務總覽〕的條。
- 核心規則有幾處提到 beads-lens，都是「或用」的替代做法，不啟用時不影響：`rules/lead-guide/1-role-and-handover.md` 的「2. 上任、接手或對話被壓縮之後」、`rules/lead-guide/2-self-checks.md` 的「3.1 有沒有事情停著沒推」、`rules/agent-lifecycle/1-registry-and-inbox.md` 說 `agent-runs.py list --json` 是 beads-lens 的讀取介面、`rules/model-collaboration/2-briefs-review-evidence.md` 的介面類任務要附截圖那一條。第一處的 `<beads-lens 的安裝目錄>` 是佔位字，見 `docs/11-adjustments.md` 的「5. 規則文件裡來源專案的內容」。

### 要放的檔與設定

| 位置 | 要改的 | 依據 |
|---|---|---|
| `./tools/ops-overview/charm.sh` | `exec` 那一行的 beads-lens 位置與專案路徑 | `docs/11-adjustments.md` 的「小工具」 |
| `./.beads-lens.json` | 第 3 題 | `docs/03-components.md` 的「相依的 repo 與技能」 |

### 排程與 hook

都沒有。

## 啟用後怎麼確認

`docs/12-verify-checklist.md` 與 `docs/12b-verify-claude-code-hooks.md` 沒有這一組的檢查列，只在 12 的「9. 選用的功能」與「沒有現成檢查方法的」寫了沒有收。補在這裡，都沒有在新環境驗證過：

| 檢查 | 命令或做法 | 預期 | 依據 |
|---|---|---|---|
| 執行檔在 | `test -x <beads-lens 的路徑> && echo ok` | 印 `ok` | `charm.sh` 用 `exec` 直接執行它 |
| 任務順序的介面 | `uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/task-order.py lanes --json` | 印出 JSON，結束碼 0 | beads-lens 讀 `task_order` 時執行的就是這個命令；`task-order.py` 的 `lanes` 子命令要求 `--json` |
| 介面打得開 | 使用者在終端機執行 `bash tools/ops-overview/charm.sh` | 出現任務總覽，按 `q` 離開 | `charm.sh` 檔頭的說明 |

## 已知的限制

- **beads-lens 的版本與來源沒有記錄。** 來源機器上的位置以外，這個 kit 不知道怎麼取得它。
- **`.beads-lens.json` 沒有收，鍵名大半沒有記錄。**
- **規則裡 `lens-run` 這個標記的名字來自任務總覽**，但它是核心的機制，不啟用這一組也要寫，見 `docs/15-glossary.md`。
- **和別組的關係。** 不需要別的組。
- **寫死的值。** `charm.sh` 寫死 beads-lens 的位置與來源專案的路徑，見 `docs/11-adjustments.md` 的「小工具」。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩 `ops-overview`。
