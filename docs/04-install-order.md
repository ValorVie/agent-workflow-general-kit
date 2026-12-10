# 安裝順序

安裝分四層，照「機器、帳號、專案、主控 session」的順序做。這一頁列每一步做什麼、命令在哪、前提是什麼、怎麼回復。來源專案沒有一份從零開始的安裝步驟，這一頁是把散在各處的說明排成順序；來源沒有寫的步驟會標出來。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。表裡的「命令」欄寫的是命令在快照裡的出處；實際執行時，路徑換成新專案裡的位置。

## 核心與選用

核心的步驟不用問就裝；選用組先問使用者，要才裝。

核心的步驟是 M1、M3、M4、M5，P0、P1、P2 的登記簿與說明檔、P4、P7 的內嵌模式、P8、P9，用 Codex 時的 A9，以及 L1、L2、L5。主控工作流技能的目錄整個隨核心放，選用組的程式檔也在裡面，核心的程式會 import 其中幾支。所以選用指的是要不要啟用：不啟用的組不裝 systemd timer 或 cron、不寫那一組的設定檔、不啟動機器人、不把那一組的 hook 掛進設定檔。

下面的步驟、表格列與節標了 `〔選用：<組名>〕` 的，只在使用者要那一組時才做。開始安裝之前逐組問使用者要不要裝，一組問一次；每組的細節在 `docs/optional/<目錄名>.md`。

| 選用組 | 目錄名 | 多了什麼 | 要另外準備 |
|---|---|---|---|
| 排程與撈漏 | `scheduling` | 每 30 分鐘的檢查、每天兩份清單、主控叫醒、監看框架與告警、清理工作樹、執行紀錄封存、Beads 匯出檔每天提交。問的時候一起說「一個帳號只能替一個專案裝排程」 | systemd，只有 Linux 有 |
| Discord 通知 | `discord` | 三種通知模式、勿擾、決策從手機回答、告警轉 Discord | Discord 的機器人、伺服器與頻道 |
| 多個主控 | `multi-lead` | 角色表與名稱表、主控之間互動、顧問聯絡守門、重啟前各主控存檔 | 不用；只有一個主控時用不到 |
| 多帳號共用 | `shared-accounts` | 提交前補群組可讀、別的帳號經 sudo 執行 `bd`、任務系統規定的最後兩節 | 共用群組與 sudoers 規則，要管理者權限；兩個帳號共用同一個專案時才要 |
| Beads 伺服器 | `beads-server` | Beads 的伺服器模式 | Dolt |
| 行事曆同步 | `calendar-sync` | 有日期的任務同步到 Google 行事曆 | `gws` 與 Google 登入 |
| OpenViking 記憶 | `openviking` | 記憶的第三處、技能目錄同步到 OpenViking | OpenViking |
| agy | `agy` | 第三種 harness，只當工作代理 | agy |
| 任務總覽 | `overview-tui` | 啟動 beads-lens | beads-lens，另一個 repo |
| 文件檢查器 | `doc-checker` | ASD-STE100 本機檢查 | 標準 PDF 與檢查器 |
| 其他代理工具 | `agent-delegate` | 委派給另一個代理工具 | Prime Agent 0.7.1 以上；來源機器查不到這個工具 |

## 開始之前

- 先讀 `docs/03-components.md`，確認要人準備的東西有哪些已經備好。
- 先把 `docs/11-adjustments.md` 的「新專案要先決定的值」那張表的每個值一次問齊：專案路徑、帳號、任務編號的前綴、時區、主機名、要不要 Discord、有沒有 OpenViking、每個角色用哪個模型。上一節的選用組也在這時候一起問。
- 寫死的值在 P1a 換：檔案複製進新專案之後、跑自測與裝任何排程之前。排程單位會把安裝當下的專案路徑寫進去，所以一定要在第二層之二以前換完。`tools/scan_hardcoded.py --list` 逐筆列出快照裡寫死的值。
- 技能裡的安裝程式都是同一種用法：不加參數只預覽；加 `--apply --reviewed` 才寫入；加 `--rollback --apply --reviewed` 回復。它們把裝了哪些檔與雜湊記在 `.background-task/install/<帳號的 uid>/`，不會覆蓋不是自己裝的檔。出處是 `K/scripts/schedule-install.py` 檔頭的說明。
- 技能的腳本這樣找專案：有環境變數 `BACKGROUND_TASK_ROOT` 就用它；沒有的話，從目前的目錄往上找最近的 `.git`，用那個 git 專案根目錄的 `.background-task/`；在 git 的工作樹裡，用的是主工作目錄的 `.background-task/`。找不到 git 時，才往上找第一個有 `.background-task/` 的目錄。所以 P2 之後的命令都在新專案的目錄裡執行。出處是 `K/scripts/agent-runs.py` 的 `root()`。
- 來源專案把下面這些都定為要使用者另外同意才能做：安裝家目錄的排程、改各 harness 的全域設定、啟用 linger。出處是 `rules/optional/scheduling/agent-lifecycle-wake.md` 的「執行帳號與共用路徑」與「合併後安裝與回復」。
- 交辦的人打算在同一個帳號帶第二個專案時，現在就把下一節的限制告訴他，不要等第一個專案裝完才說。
- 用的 harness 不是 Claude Code、Codex、agy 時，先讀 `docs/21-harness-contract.md`。下面的步驟只寫了這三種的做法。M4、M5、P1、A9、A10、A12、A13、L3、L7 這幾步是照 harness 分開寫的，別的 harness 照那一頁決定怎麼接；主控的 harness 設定鍵 `FALLBACK_LEAD_HARNESS` 也照那一頁填。
- 使用者不用中文時，先讀 `docs/11-adjustments.md` 的「使用者不用中文時」：有幾處程式拿中文字判斷代理寫的內容，換了語言不會報錯。

## 一個帳號只能替一個專案裝排程

〔選用：排程與撈漏〕

定時檢查、每日清單、勿擾模式的排程單位名稱是固定的，內容卻寫著專案的路徑；安裝程式遇到已經存在、又不是自己裝的單位就會停。所以同一個 Linux 帳號已經替甲專案裝過之後，不能直接替乙專案再裝一組。

依據是 `K/scripts/schedule-install.py` 的 `TIMERS` 與 `main()`，以及 `K/templates/systemd/herdr-lead-tick@.service`。這是從程式讀出來的，沒有實測。同一個帳號帶第二個專案時還會撞到這些：

| 東西 | 寫死在哪 | 第二個專案會怎樣 |
|---|---|---|
| 長期監控的單位名稱 `acme-mon-<監控名稱>` | `K/scripts/monitor_systemd.py` 的 `PREFIX` | 同名的監控會撞名 |
| 〔選用：Beads 伺服器〕Beads 伺服器的單位名稱與通訊埠 13307 | `snapshot/repo/tools/beads-server/acme-beads-server.service` 的 `WorkingDirectory` 與 `ExecStart` | 單位同名；兩個伺服器搶同一個通訊埠 |
| 〔選用：Discord 通知〕Discord 憑證檔 `~/.config/herdr-dnd/discord-bot-token.cred` | `K/scripts/schedule-install.py` 的 `main()` 裡的 `@CREDENTIAL@` | 兩個專案只能共用同一個機器人 |

要在同一台機器帶兩個專案時，目前的做法只有兩種：每個專案用不同的帳號，或只讓其中一個專案有排程。第二個專案要用 Beads 的伺服器模式時，單位名稱與通訊埠都要另外取。

## 第一層：每台機器做一次

| 步驟 | 做什麼 | 命令在哪 | 前提與提醒 |
|---|---|---|---|
| M1 | 裝 uv 與 Python 3.14 | 來源沒有寫 | 系統內建的 Python 版本不夠新時不能代替 |
| M2 | 〔選用：Beads 伺服器〕要用 Beads 的伺服器模式時：裝 Dolt | `snapshot/repo/tools/beads-server/README.md` 的「2. 取得並核對 Dolt 2.6.1」 | 命令寫死來源帳號的家目錄與 Linux 的檔名；要比對官方公布的雜湊 |
| M3 | 裝 `bd` | 來源沒有寫 | 來源機器裝在 `~/.local/bin/bd` |
| M4 | 裝 Herdr、要用的 harness、jq、perl、curl、GNU 的 `timeout`；gh 選用 | 來源沒有寫 | 啟用選用組「排程與撈漏」時，只用 Claude Code 也要裝 Codex，否則 A3 會停；沒有 Codex 的環境見 `docs/08-harness-codex.md` 的「不用 Codex 時」 |
| M5 | 讓 Herdr 認得每個 harness | `herdr integration install <harness>`，查狀態用 `herdr integration status` | 來源的文件沒有寫這一步；命令名稱讀自 Herdr 0.9.5 的說明，`<harness>` 是 `claude`、`codex`、`antigravity-cli`。它會在各 harness 的家目錄設定裡加一條 hook，做之前先告知交辦的人。Herdr 支援的 harness 有 18 種，清單與不支援時的後果在 `docs/21-harness-contract.md` |
| M6 | 〔選用：多帳號共用〕多個帳號共用一個專案時：建共用群組、寫 sudoers 規則 | 規則內容在 `snapshot/repo/tools/shims/bd` 檔頭的「前置條件」註解；建群組與寫入的命令來源沒有寫 | 要管理者權限。單帳號的機器跳過 |
| M7 | 〔選用：排程與撈漏〕決定要不要啟用 linger | 查詢：`loginctl show-user "$USER" -p Linger`；啟用的命令來源沒有寫 | 由使用者決定，代理不自己啟用。沒有啟用時，登出後排程會停 |

Herdr 怎麼啟動，來源專案的文件沒有寫。讀得到的只有這些：不帶參數執行 `herdr` 會啟動或接上它的介面；在它管理的窗格裡，環境變數 `HERDR_ENV` 是 1，`HERDR_SOCKET_PATH` 有值。來源專案的主控與工作代理都跑在 Herdr 的窗格裡；派工與 A3 都靠這兩個環境變數，所以主控的 session 要從 Herdr 的窗格裡開。

## 第二層之一：每個帳號做一次，不需要專案

| 步驟 | 做什麼 | 命令在哪 | 前提與提醒 |
|---|---|---|---|
| A1 | 〔選用：多帳號共用〕多帳號時：讓 `bd` 走共用的轉接腳本 | 做法在 `rules/optional/shared-accounts/issue-tracker-accounts.md` 的「本機群組共用權限」一節；沒有逐字的命令 | 需要 M6。單帳號跳過 |
| A10 | 〔選用：OpenViking 記憶〕OpenViking 的連線設定，以及 Claude Code 與 Codex 的 OpenViking 外掛 | 連線設定的鍵名在 `K/scripts/sync-openviking.py` 的 `__init__()`。來源專案沒有記下當初怎麼裝。原廠安裝程式開頭的說明要自己到原廠看：「Install without prompts」一段是裝法與 `--harness` 參數，「What it writes」一段的 `claude`、`codex` 兩列是它對 Claude Code 與 Codex 各做什麼。來源在 2026-11-28 抄過一份，留在來源專案，通用版不收 | 沒有 OpenViking 就跳過，見 `docs/03-components.md`。安裝程式會連網、會改兩個 harness 的全域設定，要使用者同意；伺服器位址與金鑰由使用者自己輸入。沒有人照原廠說明重裝過 |

各 harness 自己的登入與外掛，見 `docs/07-harness-claude-code.md`、`docs/08-harness-codex.md`、`docs/09-harness-agy.md`。登入要人自己做。

## 第三層：每個專案做一次

細節與檔案對照在 `docs/10-project-setup.md`，這裡只列順序。

| 步驟 | 做什麼 | 命令在哪 |
|---|---|---|
| P0 | 確認新專案是 git 的工作目錄 | 沒有就停下來問。Codex 的 hook 用 `git rev-parse --show-toplevel` 找專案根目錄；技能的腳本也從 `.git` 找登記簿；Beads 的 git hook 與每天提交匯出檔也都靠 git。要不要有遠端由交辦的人決定 |
| P1 | 放技能、守則文件、各 harness 的專案設定、小工具。規則檔留到 P9 | `docs/10-project-setup.md` |
| P1a | 換掉寫死的值，先改程式裡的那幾處 | `docs/11-adjustments.md` |
| P1b | 任務順序：把 `task-order.conf` 裡線的名稱與比例改成自己的。任務要填線與三個分類才會排進名次，欄位在 `rules/issue-tracker.md` 的「三個分類與順序」一節 | 設計在 `INDEX.tsv` A23 列的第二份設計稿 `design-lanes-and-start-check-r1.md` |
| P2 | 建登記簿 `.background-task/`，目錄權限 2775、檔案 664；放說明檔。〔選用：排程與撈漏〕再放 `fallback.conf`；`K/SKILL.md` 寫的是一律放，只裝核心時可以不放，開工檢查讀不到它就用同時在跑的上限 10 | `K/SKILL.md` 的「裝到新專案」。沒有 `fallback.conf` 時，交件後自動關窗格照樣是開的：`K/scripts/background-task.py` 的 `pane_autoclose_enabled()` 只在 `PANE_AUTOCLOSE` 設成 0 時關 |
| P3 | 〔選用：排程與撈漏〕把定時檢查與每日清單的登記範本放進 `.background-task/global/`，換掉三個佔位字：`{PROJECT_ROOT}`、`{SKILL_DIR}` 換成絕對路徑，`{START}` 換成建立時間，格式是 `YYYY-MM-DD HH:MM` | 同上；`{START}` 的說明在兩份範本自己檔尾「安裝時把」開頭的那一段 |
| P4 | 在 `.gitignore` 排除登記簿，只留說明檔與 `fallback.conf` | 同上 |
| P5 | 〔選用：排程與撈漏〕建 `.background-task/monitors/` | 來源沒有寫命令；沒有這個目錄時長期監控的命令會直接停，出處是 `K/scripts/monitor.py` 的 `need_monitors_dir()` |
| P6 | 〔選用：Discord 通知〕要用勿擾模式時：以範本為底寫出 `.background-task/dnd.toml`。不是只填三個 ID：範本在 `[discord]` 的三個 ID 之後，從 `token_credential` 到檔尾的 `[routing]`、`[policy]`、`[allowlist]`、`[exceptions]` 幾乎都是來源環境的值，要照新環境整份重寫，見 `docs/11b-adjustments-optional.md` 的「通知模式」 | `K/templates/dnd.toml`、`K/references/dnd.md`。沒有 Discord 就跳過 |
| P7 | 初始化 Beads、決定用哪種模式、安裝 Beads 的 git hook、跑 `bd setup` | 見下一節。這一步要停下來問人 |
| P8 | 跑技能的自測 | `uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/tests/selftest-all.py`，整套跑，不挑 `--suite`。判定看結尾的數字與名單，不看結束碼；參考結果與失敗時怎麼看在 `docs/12-verify-checklist.md` 的「2. 技能的自測」 |
| P9 | 組規則檔 `AGENTS.md` 與 `CLAUDE.md`，量大小；記憶裡的做法照 `rules/habits/README.md` 放進 `./docs/agents/habits/`，規則檔只接它的索引 | `docs/10-project-setup.md` 的「規則檔怎麼組」。排在 P7 之後，因為 `bd setup` 會把 Beads 的段落寫進這兩個檔；先組好再跑產生器，手寫的內容和產生的段落容易重複。組的時候 `bd` 寫進去、帶 `BEGIN BEADS`／`END BEADS` 標記的段落留在原位不動，手寫的各段放在它前面；來源的兩份規則檔也是產生的段落在檔尾 |

## P7 的細節：Beads

這是整套流程的地基，也是來源文件寫得最少的一步。下面把讀得到的事實和沒有人驗證過的地方分開寫。

讀得到的事實，都讀自來源機器上 `bd` 1.3.4 的說明訊息，沒有在新專案執行過：

- `bd init -p <前綴>` 決定任務編號的前綴，不給就用目錄名。來源專案的編號是前綴加連字號、再加一段英數字，連字號是 `bd` 加的；後半句是從編號的樣子推的。
- 預設是內嵌模式：每個 `bd` 程序自己開資料庫，不需要另外的伺服器。
- 〔選用：Beads 伺服器〕加 `--server` 改連 Dolt 伺服器，連線用 `--server-host`、`--server-port`、`--server-user` 指定，預設是 `127.0.0.1`、`3307`、`root`；密碼放環境變數 `BEADS_DOLT_PASSWORD`。伺服器有兩種管法：不加 `--external` 時，說明訊息的用詞是 `bd` 自己「管理」的伺服器；加 `--external` 表示伺服器由外部管理，`bd` 跳過啟動它這一步。來源專案是後一種，伺服器由 A2 的排程單位啟動。
- 資料庫的名稱預設照前綴取。說明訊息的前言寫 `--database` 可以指定伺服器上已經存在的資料庫名稱；同一份說明的參數表卻把 `--database` 標成只適用另一種實驗中的模式。兩處說法不一致，沒有驗證。
- `bd init` 預設就會做兩件事：安裝 git hook，以及產生 `AGENTS.md` 與 Claude、Codex 的設定。`--skip-hooks`、`--skip-agents` 分別跳過這兩件。`--agents-profile` 的預設是 `minimal`，只寫一段指向 `bd prime` 的短說明。所以 P1 放好的設定檔要在 `bd init` 之前就留副本。
- 自動匯出預設是關的。開了之後，`bd` 在寫入的命令之後把任務匯出到 `.beads/issues.jsonl`，最多每 60 秒一次；開法是 `bd config set export.auto true`。來源專案是開的。這套流程要開：定時檢查讀的是這個檔，A7 每天提交的也是它。
- `--remote <網址>` 指定同步的遠端；說明寫的是從這個遠端複製、並存成設定的 `sync.remote`。不給這個參數時 `sync.remote` 是不是空的，沒有驗證，裝完讀回。
- `--non-interactive` 讓它不問問題。`--role` 只有 `maintainer` 與 `contributor` 兩個值，不問問題時預設是 `maintainer`；兩個角色的行為差在哪，說明訊息沒有寫。
- `--shared-server` 讓所有專案共用一個放在 `~/.beads/shared-server/` 的伺服器。來源專案沒有用這個模式，沒有人試過；同一台機器要帶好幾個專案時可以請交辦的人評估。
- `bd hooks install` 預設把 git hook 裝到 `.git/hooks/`，加 `--beads` 才裝到 `.beads/hooks/`；它用區段標記和既有的 hook 內容並存。來源專案的 git 設定 `core.hooksPath` 是 `.beads/hooks` 的絕對路徑；這個值是 `bd` 設的還是人設的，說明訊息與來源都沒有寫。裝完用 `git config --get core.hooksPath` 看；不是指到 `.beads/hooks` 時，用 git 自己的命令設：`git config core.hooksPath <專案的絕對路徑>/.beads/hooks`。
- `bd setup <名稱> --check` 查某個 harness 的整合有沒有裝好，只讀不寫。

〔選用：Beads 伺服器〕來源專案現在的連線設定在 `.beads/metadata.json`，這個檔沒有收。它的鍵與值：

| 鍵 | 來源的值 |
|---|---|
| `backend`、`database` | `dolt` |
| `dolt_mode` | `server` |
| `dolt_database` | 來源的前綴，連字號換成底線 |
| `dolt_server_host`、`dolt_server_port` | `127.0.0.1`、`13307` |

沒有人驗證過的：

- 新專案直接用 `--server` 初始化行不行，以及 `bd init` 和伺服器誰先誰後。加 `--external` 時 `bd` 不啟動伺服器，所以推論伺服器要先在跑；可是 A2 的單位把資料放在專案裡的 `.beads/dolt`，這個目錄在 `bd init` 之前不存在。不加 `--external`、讓 `bd` 自己管伺服器時，還需不需要 A2 的單位，也沒有人試過。來源專案是先用內嵌模式，後來用一次性的工具切過去的，那些工具沒有收。
- 內嵌模式下，主控、好幾個工作代理與排程同時呼叫 `bd` 會不會互相擋。來源專案改用伺服器的理由是讓資料庫「改由本機 Dolt 伺服器集中管理」，出處是 `snapshot/repo/tools/beads-server/README.md` 開頭的「Beads 伺服器切換與退回手冊」一節。
- `bd setup` 遇到已經有 Beads hook 的設定檔會不會重複加一條，見下面「`bd setup` 會動哪些檔」。

做法：到這一步停下來，把兩種模式與上面沒驗證的地方告訴交辦的人，由他決定。決定之後的順序：

1. 把 `.claude/settings.json`、`.codex/hooks.json` 與 `.agents/skills/beads/` 各留一份副本。
2. `bd init`。
3. `bd hooks install --beads`，讀回 `core.hooksPath`。
4. `bd config set export.auto true`。
5. 兩個 `bd setup <名稱> --check`，再跑兩個 `bd setup <名稱>`。
6. 和副本比對。
7. 把 `pre-commit` 尾端的兩段核心檢查加回：`codex-rules-limit.py` 與 `guard-tests.py`。`bd hooks install` 產生的 hook 沒有這兩段，少了也不會報錯。兩段的原樣在 `snapshot/repo/.beads/hooks/pre-commit` 的 Beads 區段標記之後；選用組另外要加的段與順序在 `addbacks/README.md`。之後每次重新產生 hook 都要再加一次。

每一個都先說會改什麼再做。

交辦的人指定要伺服器模式時照他的選擇做。但 `bd init` 和 A2 誰先誰後沒有現成的答案：把上面那一點講清楚，和他一起決定先試哪一種；試出結果之前不要裝任何排程。沒有指定時，單帳號的新專案先用內嵌模式把其餘步驟裝完、之後再處理伺服器模式，比較不容易卡住；這是建議，不是來源驗證過的做法。選內嵌模式時跳過 M2 與 A2。

一定不要做的：

- 不要複製 `snapshot/repo/.beads/config.yaml`。它的 `sync.remote` 指向來源專案的 GitHub repo。要參考的只有鍵名，見 `docs/10-project-setup.md`。
- 不要複製 `snapshot/repo/.beads/hooks/`，用 `bd hooks install` 重新產生。
- 用伺服器模式時，通訊埠不要和同一台機器上別的專案相同；初始化的參數和排程單位裡寫的要一致。

### 任務編號的長度

前綴後面那一段的長度不是固定的。來源專案的頂層任務編號，前綴後面有 3 個字元的，也有更長的。看起來是任務少的時候發短的編號，所以新專案一開始多半是 3 個字元；後半句是推論。決策卡的檢查寫死了至少 4 個字元，要跟著改，見 `docs/11-adjustments.md` 的「任務編號的前綴」。

### `bd setup` 會動哪些檔

下表讀自 `bd setup --help`，以及在來源專案執行 `bd setup claude --check`、`bd setup codex --check` 的輸出。

| 命令 | 它檢查、也就是它會寫的地方 |
|---|---|
| `bd setup claude` | `.claude/settings.json` 裡的 hook；`CLAUDE.md` 裡的 Beads 段落 |
| `bd setup codex` | `.agents/skills/beads/SKILL.md`；`.codex/hooks.json` 裡的 hook；`AGENTS.md` 裡的 Beads 段落 |

這和 P1 複製進來的檔重疊。讀得到的事實與做法：

- 在來源專案，`--check` 對 `.claude/settings.json`、`.codex/hooks.json` 與 `.agents/skills/beads/` 三項都回報已安裝。快照裡的就是這三份，所以新專案複製完之後先跑兩個 `--check`，預期只有規則檔那一項顯示沒有安裝。
- 接著跑 `bd setup claude` 與 `bd setup codex` 補規則檔的段落。它會不會在已經有 Beads hook 的設定檔裡再加一條，沒有人驗證過。跑之前把 `.claude/settings.json` 與 `.codex/hooks.json` 各留一份副本，跑完比對；多出重複的項目就拿掉一條，並把比對結果告訴交辦的人。
- 來源專案規則檔裡的 Beads 段落已經是舊版：`--check` 對 `CLAUDE.md` 與 `AGENTS.md` 都回報「已安裝但過期」。所以 `rules/project-rules/3-beads-generated.md` 只用來對照，不要手抄進新專案。
- 兩個產生器各寫一個檔：`bd setup claude` 只寫 `CLAUDE.md`，`bd setup codex` 只寫 `AGENTS.md`，兩段的文字不同。來源專案的兩份規則檔逐位元組相同，兩段在兩份裡都有；當初怎麼做成這樣，來源沒有寫。新專案建議各檔只留自己那一段，手寫的規則保持一致就好；要不要比照來源，由交辦的人決定。
- 規則檔用「`CLAUDE.md` 只寫一行引入 `AGENTS.md`」的寫法時，`bd setup claude` 仍會把段落寫進 `CLAUDE.md`，Claude Code 會讀到兩段 Beads 的說明：一段是引入的，一段是產生器寫的。說明訊息裡有一個適用 claude 的 `--stealth` 參數，意思沒有寫；有沒有只裝 hook、不寫規則檔的做法，要查 Beads 的官方說明或問交辦的人。

## 第二層之二與第四層

專案放好之後，接著做帳號層的排程與每個主控 session 的設定，步驟在 `docs/04b-install-order-accounts-sessions.md`。那一頁的步驟編號接著這一頁：A2～A13、L1～L7。
