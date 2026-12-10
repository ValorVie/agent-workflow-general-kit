# 選用組：行事曆同步

目錄名 `calendar-sync`。啟用之後，有日期的未結案任務每隔幾分鐘單向同步到三個 Google 行事曆，使用者打開行事曆就看得到安排；不啟用時要看安排就看任務系統或每日清單，核心不受影響。

`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。同步程式隨核心放在技能目錄；不啟用指的是不登記同步的監控、不裝它的排程、不放有真實行事曆編號的設定。

## 多了什麼能力

啟用後由排程定時把 Beads 的任務寫到三個行事曆。內容與規則讀自設計稿 `snapshot/repo/docs/records/acme-arch-zjoxa.2/design-calendar-sync-r1.md` 的「行事曆上放什麼」「不做的」：

| 行事曆 | 放什麼 |
|---|---|
| 要你做的 | 給使用者的決策卡與執行卡；帶等使用者標籤的任務；每天一筆「今天的安排」 |
| 到期日 | 其餘有到期日的任務 |
| 延後與等主控 | 延後中或等主控、而且有延後日的任務 |

- 事件都是整天的，不佔時段、不提醒。已結案任務的事件會被刪掉。
- 單向：行事曆只能看，改行事曆不會改回 Beads。
- 不啟用時沒有替代的同步；同樣的資訊在任務系統、`task-order.py` 的順序與每日清單裡都有。

## 要另外準備什麼

要一個 Google 帳號與 `gws` 這個命令列工具。

- `gws` 0.22.5，是 npm 全域安裝的套件 `@googleworkspace/cli`，所以也要 Node 與 npm，見 `docs/03-components.md` 的「工具與版本」。
- `gws` 的登入：OAuth 2.0，用自己在 Google Cloud 專案建的 OAuth 用戶端 `client_secret.json` 登入，至少要行事曆的範圍；用到的 API 要在那個專案啟用。權杖存在系統的金鑰圈。見 `docs/18-machine-records.md` 的「5. 對外連線」。
- 三個 Google 行事曆，由使用者自己在帳號裡建好。
- 選用組「排程與撈漏」：同步是用它的監看框架登記成排程的，見「已知的限制」。

要使用者提供的：

1. 在自己的機器登入 `gws`。登入要人自己做。
2. 三個行事曆的編號。
3. 要分享給誰看。同步程式沒有分享的入口，設計稿的「不做的」寫了怎麼用 `gws` 或行事曆的設定頁加。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 問的時候一起說：要先啟用「排程與撈漏」，而且要使用者自己登入 Google 帳號。
2. **三個行事曆建好了沒有？編號是什麼？** 寫進設定檔的 `calendars`。設定檔裡是佔位字，原樣留著不能用。
3. **`gws` 裝在哪裡？** 設定檔寫的是 `gws` 的絕對路徑，來源的路徑帶 Node 的版本號，Node 升級後要改。
4. **時區是什麼？** 同步沿用 `task-order.py` 的 UTC+8，見 `docs/11b-adjustments-optional.md` 的「行事曆同步」。
5. **同步多久一次？** 來源是每 2 分鐘，取自 `snapshot/home/.config/systemd/user/acme-mon-beads-calendar-sync.timer` 的 `OnCalendar`。寫進自己的監控登記檔。
6. **事件標題要不要去掉任務編號的前綴？** 去前綴的長度寫死，前綴不同時只影響顯示，見 `docs/11-adjustments.md` 的「任務編號的前綴」。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J08 | 記憶裡的做法，1 條 | `rules/optional/calendar-sync/habits.md` |
| B14 | 有日期的任務同步到 Google 行事曆：程式、設定、設計稿 | `K/scripts/beads-calendar-sync.py`、`snapshot/repo/tools/lead-monitors/beads-calendar-sync.json`、`snapshot/repo/docs/records/acme-arch-zjoxa.2/design-calendar-sync-r1.md` |
| H08 | 來源機器上同步的排程單位，只用來對照 | `snapshot/home/.config/systemd/user/acme-mon-beads-calendar-sync.service`、`snapshot/home/.config/systemd/user/acme-mon-beads-calendar-sync.timer` |
| I10 | `gws` | 另行安裝 |

### 規則

- `rules/optional/calendar-sync/habits.md`：記憶裡的做法 1 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/calendar-sync.md`，見 `rules/habits/README.md`。

這一組沒有別的規則檔；核心規則檔裡也沒有標〔選用：行事曆同步〕的條。

### 設定檔與鍵

`./tools/lead-monitors/beads-calendar-sync.json`，位置寫死在程式的 `DEFAULT_CONF`：

| 鍵 | 要改成 |
|---|---|
| `calendars` 底下 `user`、`due`、`wait` 的 `id` | 三個行事曆的編號，取代 `<CALENDAR_ID_USER>`、`<CALENDAR_ID_DUE>`、`<CALENDAR_ID_WAIT>` |
| `issues_repo` | 新專案的絕對路徑 |
| `state_dir` | 新專案的狀態目錄 |
| `gws` | `gws` 的絕對路徑 |

其餘的鍵，例如 `max_writes_per_run`、`run_budget_seconds`、`shrink_guard_ratio`，是保護用的上限，意思在設計稿。改法見 `docs/11b-adjustments-optional.md` 的「行事曆同步」與 `docs/11-adjustments.md` 的「2. 換字就能解決的」。

### 排程與 hook

- 照「排程與撈漏」的監看框架登記成一個長期監控：寫一份登記檔放進 `./.background-task/monitors/`，跑 `monitor.py apply`，同意後加 `--apply --reviewed`。見 `docs/04b-install-order-accounts-sessions.md` 的 A11。
- 快照裡沒有這個監控的登記範本，要自己寫，格式照 `K/templates/monitors/` 的兩份範本與 `K/SKILL.md` 的「長期監控與即時告警」。設計稿的「還原」提到來源登記檔的逾時是 `timeout: 1500`。
- 停用照設計稿「還原」一節的三步：停計時器、停正在跑的那一輪、`monitor.py retire`。
- 不用另外加 hook。

## 啟用後怎麼確認

照 `docs/12-verify-checklist.md` 的「9. 選用的功能」底下「行事曆同步」那一張表：自測、設定是新專案的、預覽。自測也在同一份的「2. 技能的自測」的整套自測裡。

另外補兩項，依據是設計稿的「驗收」：

| 檢查 | 做法 | 預期 |
|---|---|---|
| 改日期會跟著移 | 改一件測試任務的到期日，等下一輪 | 行事曆上的事件跟著移動；改回去也跟著回去 |
| 排程連續跑 | 裝好後連續跑一天 | 沒有失敗告警；狀態目錄裡狀態檔的 `last_full` 至少每小時更新一次 |

2026-12-10 在 `snapshot/repo/` 的暫存複本跑 `selftest-all.py --suite beads-calendar-sync`，結果是「已知不過 0 組」「全部符合預期」。真的寫進 Google 行事曆的部分，在新環境沒有驗證過。

## 已知的限制

- **要先啟用「排程與撈漏」。** 同步靠監看框架產生排程單位，見 `docs/optional/scheduling.md`。只啟用這一組時，只能手動跑 `beads-calendar-sync.py sync --apply`；這是讀程式的推論，沒有試過。
- **登記範本沒有收。** 見上一節。
- **停用的三步沒有實跑過**，寫在設計稿的「還原」。
- **撤除時可能多送一筆。** 撤除和正在跑的那一輪剛好撞上時，可能多送一筆內容正確的寫入；來源接受為殘餘風險，見設計稿的「還原」。
- **事件說明帶來源的主機名**，寫在程式的 `NOTE`，見 `docs/11b-adjustments-optional.md` 的「行事曆同步」。
- **`gws` 的路徑帶版本號。** Node 升級、舊目錄清掉後同步會找不到 `gws`。
- **和別組的關係。** 要「排程與撈漏」。
- **寫死的值。** 改法在 `docs/11b-adjustments-optional.md` 的「行事曆同步」、`docs/11-adjustments.md` 的「1. 新專案要先決定的值」「2. 換字就能解決的」「任務編號的前綴」。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩 `beads-calendar-sync`。
