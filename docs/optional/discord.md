# 選用組：Discord 通知

目錄名 `discord`。啟用之後，主控的事件回報與要使用者決定的事可以送到 Discord，使用者在手機上按按鈕回答；不啟用時決策卡照樣能開、能回答，只是要回到終端機回。

`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。這一組的程式檔隨核心放在技能目錄，核心的 `ask-card-guard.py` 也會 import `dnd.py`；不啟用指的是不寫 `dnd.toml`、不放機器人的憑證、不裝機器人的排程單位。

## 多了什麼能力

啟用後多出下面幾件事。

| 能力 | 不啟用時 |
|---|---|
| 三種通知模式：一般、通知、勿擾，可以設到期時間 | 只有一般模式：主控在終端機回報 |
| 勿擾模式下，要使用者決定的事送到 Discord，每個選項一顆按鈕，也能輸入文字回覆；答案送回發起的 session | 在終端機回答決策卡，核心的 `K/scripts/ask.py` 照樣記錄 |
| 回覆結束時把事件回報行推到 Discord | 不推。核心的 hook 在沒有設定檔時當成沒開 |
| 告警 10 分鐘沒人處理就轉 Discord | 告警只留在主控的收件匣；這一項另外要選用組「排程與撈漏」 |
| 勿擾中的批准紀錄規則 | 不需要 |

細項在 `docs/02-capabilities.md` 的「Discord 通知」與「通知細項」，模式與按鈕的說明在 `K/references/dnd.md`。

## 要另外準備什麼

要使用者自己建一個 Discord 機器人，並在 Linux 上用 systemd 保管它的 token。

要使用者提供的，依據是 `K/references/dnd.md` 的「安裝前先預覽」與 `docs/03-components.md` 的「要人先準備的東西」：

1. 一個 Discord 機器人與它的 token。token 由使用者在終端機自己輸入並加密，代理不經手。
2. 一個私人的伺服器與一個頻道。機器人只開看頻道、發訊息、讀歷史訊息三個權限，不開特權 intent、管理員與 Mention Everyone。
3. 三個 ID：使用者的 user ID、伺服器的 guild ID、頻道的 channel ID，寫進 `dnd.toml` 的 `[discord]`。

要另外安裝的：

- systemd 256 以上。機器人的 token 用 `systemd-creds --user` 解密，使用者層級的解密要 256 以上，見 `docs/05-machine-linux.md` 的「Discord 機器人的憑證」。Mac 沒有對應的做法。
- discord.py 2.7.1。機器人的排程單位用 `uv run --locked --script` 執行 `K/scripts/dnd_bot.py`，版本鎖在 `K/scripts/dnd_bot.py.lock`；第一次啟動要連得上網路，或 uv 的快取裡已經有這個套件。
- `curl`。`K/scripts/monitor.py` 的 `send_discord()` 用它發送，見 `docs/03-components.md` 的「工具與版本」。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 要使用者自己建機器人、伺服器與頻道，並輸入 token；只有 Linux 能用。
2. **機器人、伺服器、頻道建好了沒有？三個 ID 是什麼？** 沒有這些不能裝。
3. **這個帳號是不是已經替別的專案裝過 Discord 機器人？** 憑證檔的位置固定，同一個帳號的兩個專案只能共用同一個機器人；機器人的單位名稱也固定，安裝程式遇到不是自己裝的同名單位會停。見 `docs/04-install-order.md` 的「一個帳號只能替一個專案裝排程」。
4. **勿擾模式下，哪些命令可以讓代理自己放行？** `K/templates/dnd.toml` 從 `token_credential` 到檔尾的 `[routing]`、`[policy]`、`[allowlist]`、`[exceptions]` 幾乎都是來源環境的值，要照新環境整份重寫，不能只填三個 ID。每一項要問使用者，見 `docs/11b-adjustments-optional.md` 的「通知模式」。
5. **要不要告警轉 Discord？** 那一支監控要選用組「排程與撈漏」也啟用。只要 Discord、不要排程時跳過這一項。
6. **使用者用不用中文？** 事件回報行、「← 建議」這類格式是用中文字判斷的，翻譯掉不會報錯，只是 Discord 上的按鈕不見。見 `docs/11-adjustments.md` 的「使用者不用中文時」。
7. **顯示的時區是什麼？** `K/scripts/dnd.py` 的 `display_time()` 固定用臺灣時區，要換就改程式。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J03 | 記憶裡的做法，3 條 | `rules/optional/discord/habits.md` |
| B13 | 通知模式、勿擾、Discord 機器人 | `K/scripts/dnd.py`、`K/scripts/dnd_policy.py`、`K/scripts/dnd_bot.py`、`K/scripts/dnd_bot.py.lock`、`K/scripts/install-dnd.sh`、`K/templates/dnd.toml`、`K/templates/herdr-dnd-bot.md`、`K/templates/systemd-dnd/`、`K/references/dnd.md` |
| H02 | 來源機器上機器人與送回決策的排程單位，只用來對照 | `snapshot/home/.config/systemd/user/` 的 `herdr-dnd-bot.service`、`herdr-dnd-deliver.path`、`herdr-dnd-deliver.service` |
| I07 | Discord 的機器人、伺服器與頻道 | 要人準備 |

### 規則

- `rules/optional/discord/habits.md`：記憶裡的做法 3 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/discord.md`，見 `rules/habits/README.md`。
- `rules/optional/discord/issue-tracker-dnd-approvals.md`：「勿擾中的批准紀錄」。啟用時接進 `./docs/agents/issue-tracker.md`，位置在「操作映射」底下，接法見 `docs/10-project-setup.md` 的「守則文件放哪裡」。
- 核心規則檔裡標了〔選用：Discord 通知〕的條：`rules/lead-guide/1-role-and-handover.md` 的「1. 主控的角色」裡勿擾開啟時主控仍要做什麼那一條。不啟用時拿掉。

### 設定檔與鍵

| 檔 | 做什麼 | 依據 |
|---|---|---|
| `./.background-task/dnd.toml` | 通知模式的設定。以 `K/templates/dnd.toml` 為底，`[discord]` 填三個 ID，其餘照新環境重寫，鍵名保留 | `docs/04-install-order.md` 的 P6；`docs/11b-adjustments-optional.md` 的「通知模式」 |
| `~/.config/herdr-dnd/discord-bot-token.cred` | 加密後的 token。目錄 0700、檔案 0600，不進 git | `K/references/dnd.md` 的「執行身分與檔案」「安裝前先預覽」 |
| `./.background-task/dnd/` | 模式狀態、請求、佇列與稽核，程式自己建 | `K/references/dnd.md` 的「執行身分與檔案」 |

憑證的名稱 `discord-bot-token` 在三個地方要一致：加密的命令、機器人的排程單位、`K/scripts/monitor.py` 的 `send_discord()`。

### 排程

- `install-dnd.sh` 裝三個使用者層級的單位：`herdr-dnd-bot.service`、`herdr-dnd-deliver.path`、`herdr-dnd-deliver.service`。先預覽，同意後加 `--apply --reviewed`；安裝時只啟用送回決策的 `.path`，不啟動機器人。回復先 `dnd.py off`，再 `install-dnd.sh --rollback --apply --reviewed`。見 `docs/04b-install-order-accounts-sessions.md` 的 A5。
- 告警轉 Discord：範本 `K/templates/monitors/alert-escalate.md`，放進 `./.background-task/monitors/` 後跑 `monitor.py apply`，見 04b 的 A6b。這一項屬於「排程與撈漏」的監看框架，見 `docs/optional/scheduling.md`。
- 切換模式是每個主控 session 的事，見 04b 的 L6 與 `K/references/dnd.md` 的「切換、查看、回一般」。
- 單位不要從 H02 複製，要在新機器重新產生，見 `docs/11-adjustments.md` 的「4. 不要複製、要重新產生的」。

### hook

不用另外加 hook。Claude Code 回覆結束時由核心的 `agent-runs.py hook` 推送事件行，裝了這一組才有作用，見 `docs/07-harness-claude-code.md` 的「17 條 hook」表的最後一列。這件事只在登記成 `claude-code` 的 session 做，見 `docs/21-harness-contract.md` 的「harness 的名稱寫死的地方」。Codex 沒有這條 hook，要手動執行 `dnd.py report-lines`，見 `docs/08-harness-codex.md` 的「其他差異」。

## 啟用後怎麼確認

照下面這些檢查列，不在這裡重寫：

- `docs/12-verify-checklist.md` 的「4. 排程」裡標了這一組的「通知模式」那一列：`dnd.py status`，不對時換成 `doctor`。
- 同一份的「2. 技能的自測」表下說明：11 組自測要用到 discord.py 2.7.1，而且帶 `--offline`，uv 的快取裡要先有這個套件。
- 同一份的「10. 走一輪」第 5 步：在 Discord 上確認訊息底下有選項按鈕，按一個，主控收到答案。

那兩份沒有寫成檢查列的，補在這裡：

| 檢查 | 命令 | 預期 | 依據 |
|---|---|---|---|
| 安裝前預覽 | `bash .agents/skills/herdr-bd-workflow/scripts/install-dnd.sh`，不加 `--apply` | 列出三個目標單位，不寫設定、不呼叫 `systemctl` | `K/references/dnd.md` 的「安裝前先預覽」 |
| 放行規則的自測 | `uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/tests/selftest-all.py --suite dnd-policy` | 「已知不過 0 組」「全部符合預期」 | 2026-12-10 在 `snapshot/repo/` 的暫存複本跑過一次，結果如左；`report-options`、`report-blocks`、`option-codes` 三組換掉 `--suite` 的值，結果相同 |

同一次在來源機器跑安裝前預覽，停在「既有未知 unit：herdr-dnd-deliver.service，不覆蓋」，因為那個帳號已經裝了來源專案的單位。這正是上面第 3 題說的情況；乾淨帳號上的預覽輸出沒有驗證。

## 已知的限制

- **一部分自測本來就不過。** `selftest-all.py` 的 `KNOWN_FAILURES` 裡有 `dnd`、`dnd-bot`、`discord-confirm`、`mode-notice`、`notify-modes`、`notify-fixes`、`text-reply`、`queue-fixes`、`delivery-fixes` 這幾組，來源專案各有任務在追。所以自測只能證明「和來源一樣」，不能證明這一組沒問題。參考結果見 `docs/12-verify-checklist.md` 的「2. 技能的自測」。
- **真實 Discord 的整套流程沒有在新環境驗證過。** 說明檔開頭寫「不代表已安裝、已啟用或已通過真實 Discord 驗收」，來源機器卻已經裝了，見 `docs/14b-known-issues-docs-unverified.md` 的「原始文件互相矛盾的地方」。
- **沒有設定檔時的行為是讀程式得到的。** 核心的 hook 讀不到狀態就當成沒開，沒有在缺 `dnd.toml` 的專案跑過，見 `docs/11b-adjustments-optional.md` 的「通知模式」。
- **一個帳號只能有一個機器人。** 見上面第 3 題。
- **單位檔的 `PATH` 是安裝當下的複本。** 工具升級後要重新產生，見 `docs/14-known-issues.md` 的「排程單位裡的 `PATH` 是從互動 shell 整段複製的」。
- **用中文字判斷。** 見 `docs/14-known-issues.md` 的「幾處程式用中文字判斷」。
- **和別組的關係。** 這一組自己不需要別的組；告警轉 Discord 與等待程式停擺的通知要選用組「排程與撈漏」。
- **寫死的值。** Codex 直接推送只准來源的執行帳號、時區、ssh 的預設帳號、唯讀命令的判斷都在程式裡，改法在 `docs/11b-adjustments-optional.md` 的「通知模式」；機器人與頻道名稱、憑證位置在 `docs/11-adjustments.md` 的「1. 新專案要先決定的值」；事件行與選項格式在「使用者不用中文時」。`selftest-all.py` 的 `MUTANTS` 引用 `dnd.py` 的原文，改程式時要一起改。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩上表的路徑。
