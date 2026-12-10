# 選用組：OpenViking 記憶

目錄名 `openviking`。啟用之後，代理的記憶多存一處到 OpenViking 伺服器，各 harness 的外掛在每則提示附上相關的記憶摘要，技能目錄也能單向同步上去；不啟用時記憶寫兩處，任務、派工、監看與排程都不受影響。

`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。同步程式隨核心放在技能目錄；不啟用指的是不寫 OpenViking 的連線設定、不裝外掛、不跑同步。

## 多了什麼能力

啟用後多出下面三件事。依據是 `docs/03-components.md` 的「沒有 OpenViking 時」。

| 能力 | 不啟用時 |
|---|---|
| 規則裡「記憶寫三處」的第三處：harness 自己的記憶、Beads 的記憶、OpenViking | 剩兩處：harness 自己的記憶與 `bd remember` |
| Claude Code 與 Codex 的 OpenViking 外掛：每則提示自動附上相關的記憶摘要 | 自己用 `bd memories <關鍵詞>` 查 |
| `K/scripts/sync-openviking.py`：把本機的技能目錄單向同步到 OpenViking，預設只預覽，`--apply` 才寫 | 不同步；這支找不到連線設定會直接停 |

## 要另外準備什麼

要一台 OpenViking 伺服器，以及它的位址與金鑰。

- OpenViking 伺服器。這個 kit 沒有寫怎麼架。
- 連線設定的兩個檔，鍵名讀自 `docs/03-components.md` 的「沒有 OpenViking 時」：
  - `~/.openviking/ovcli.conf`，JSON，鍵名 `account`、`api_key`、`plugin`、`url`、`user`。
  - `~/.openviking/personal.env`，環境變數，鍵名 `OPENVIKING_CREDENTIAL_SOURCE`、`OPENVIKING_URL`、`OPENVIKING_ENDPOINT`、`OPENVIKING_API_KEY`、`OPENVIKING_ACCOUNT`、`OPENVIKING_USER`。
  - 同步程式讀環境變數 `OPENVIKING_URL` 或 `OPENVIKING_BASE_URL`、`OPENVIKING_API_KEY` 或 `OPENVIKING_BEARER_TOKEN`，見 `K/scripts/sync-openviking.py` 裡讀連線設定的 `__init__()`。
- 各 harness 的外掛，見 `docs/03-components.md` 的「相依的 repo 與技能」：
  - Claude Code：`openviking-memory`，來源機器是 0.7.32，外掛來源是本機目錄 `~/.openviking/marketplaces/openviking-claude`，見 `docs/07-harness-claude-code.md` 的「外掛」。
  - Codex：從 OpenViking 的 GitHub repo 取 `examples/codex-memory-plugin`，設定段見 `docs/08-harness-codex.md` 的「家目錄的設定」。
  - agy：原廠安裝程式加 `--harness antigravity`，見 `docs/09-harness-agy.md` 的「家目錄的設定」。這一項另外要選用組「agy」。
- 原廠安裝程式開頭的說明要自己到原廠看：「Install without prompts」一段是裝法與 `--harness` 參數，「What it writes」一段寫它對各 harness 做什麼。來源專案當時擷取的那一份屬於原始紀錄，這個 repo 沒有收，見 `docs/13-not-included.md` 的「agy 的調查紀錄」。

要使用者提供的：

1. OpenViking 伺服器的位址。
2. 金鑰。由使用者自己輸入，代理不經手。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 問的時候一起說：安裝程式會連網，會改 Claude Code 與 Codex 的全域設定，見 `docs/04-install-order.md` 的 A10。
2. **伺服器的位址與金鑰？** 使用者自己輸入。
3. **要裝哪幾個 harness 的外掛？** 每多一個就多改一個 harness 的全域設定。
4. **要不要把技能目錄同步到 OpenViking？** 要的話問同步哪個技能、遠端用什麼名稱或位置（`--name`、`--target-uri`）。同步以本機為準，遠端多出的檔會被刪掉，見 `K/references/general.md` 的「sync-openviking.py」。
5. **規則裡的「記憶寫三處」要不要保留？** 不啟用時要改成兩處，否則代理每次都會嘗試寫入而失敗；啟用時保留。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J06 | 記憶裡的做法，3 條 | `rules/optional/openviking/habits.md` |
| B15 | 技能目錄同步到 OpenViking | `K/scripts/sync-openviking.py` |
| I08 | OpenViking | 另行安裝 |

### 規則

- `rules/optional/openviking/habits.md`：記憶裡的做法 3 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/openviking.md`，見 `rules/habits/README.md`。
- 核心規則檔裡提到 OpenViking 的地方沒有標〔選用：OpenViking 記憶〕，位置列在 `docs/03-components.md` 的「沒有 OpenViking 時」：`rules/project-rules/3-beads-generated.md` 的「Rules」，`rules/lead-guide/1-role-and-handover.md` 的「主控守則：怎麼當好主控」與「上任、接手或對話被壓縮之後」，`rules/lead-guide/3-working-with-others.md` 的「被糾正時」，`rules/model-collaboration/1-roles-tiers-models.md` 的「agy 的角色、聯絡與記憶」。啟用時照原樣留；不啟用時照那一節改。
- 前兩處在 `bd setup` 產生的區塊裡；重跑 `bd setup` 之後要讀回那一句還在不在，見 `docs/14-known-issues.md` 的「規則檔裡有兩段內容重複的 Beads 說明」。

### 設定檔與鍵

| 位置 | 內容 | 依據 |
|---|---|---|
| `~/.openviking/ovcli.conf`、`~/.openviking/personal.env` | 連線設定，鍵名見上一節 | `docs/18-machine-records.md` 的「3. 其他家目錄設定」 |
| Claude Code 的家目錄設定 | 外掛的來源與開關 | `docs/07-harness-claude-code.md` 的「外掛」與「家目錄的設定」 |
| `~/.codex/config.toml` 的 `[mcp_servers]`、`[marketplaces]`、`[plugins]` | Codex 的外掛 | `docs/08-harness-codex.md` 的「家目錄的設定」 |
| `./.background-task/skill-sync/<名稱>.json` | 同步程式的基準，記上次同步時每個檔的雜湊 | `K/references/general.md` 的「sync-openviking.py」 |
| `./.cache/openviking-sync/` | 同步程式的遠端備份，預設留 5 份 | `K/scripts/sync-openviking.py` 的 `--backup-dir`、`--backup-keep` |

### 排程與 hook

- 這一組沒有排程。
- 不用在專案設定加 hook。外掛自己的 hook 由外掛安裝，不在這個 kit 裡。

## 啟用後怎麼確認

`docs/12-verify-checklist.md` 與 `docs/12b-verify-claude-code-hooks.md` 沒有這一組的檢查列，只在 12 的「9. 選用的功能」與「沒有現成檢查方法的」寫了沒有收。補在這裡：

| 檢查 | 命令或做法 | 預期 | 依據 |
|---|---|---|---|
| 同步程式的自測 | `uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/tests/selftest-all.py --suite sync-openviking` | 「已知不過 0 組」「全部符合預期」 | 2026-12-10 在 `snapshot/repo/` 的暫存複本跑過一次，結果如左；它用 `--remote-dir` 離線測，不連伺服器 |
| 同步的預覽 | `uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/sync-openviking.py`，不加 `--apply` | 列出本機與遠端的差異，不寫任何東西，結束碼 0 | `K/references/general.md` 的「sync-openviking.py」；在新環境沒有跑過 |
| 外掛帶入記憶 | 開一個新的 Claude Code session 說一句話 | 提示附上相關的記憶摘要 | `docs/07-harness-claude-code.md` 的「外掛」；怎麼從畫面確認，來源沒有寫 |

## 已知的限制

- **安裝的做法沒有人照著重裝過。** 來源專案沒有記下當初怎麼裝；原廠安裝程式的說明要讀哪兩段，見 `docs/04-install-order.md` 的 A10。
- **兩個連線設定檔誰優先，來源沒有寫。**
- **agy 版的外掛功能比 Claude Code 版少**，例如壓縮前保存、session 結束的處理，見 `docs/09-harness-agy.md` 的「補不起來的」。
- **同步會刪遠端的檔。** 以本機為準，遠端多出的檔刪除；`--apply` 前會先備份並核對，失敗時用備份還原。
- **和別組的關係。** 不需要別的組；裝 agy 版的外掛要選用組「agy」。
- **寫死的值。** `scan_hardcoded.py` 在這一組的檔沒有列出寫死的值；同步程式的 `USER_AGENT` 與預設的備份目錄都不是來源環境的值。規則裡的「寫三處」怎麼改見上面「規則」。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩 `sync-openviking`。
