# 選用組：多帳號共用

目錄名 `shared-accounts`。兩個以上的 Linux 帳號共用同一個專案目錄與同一個 Beads 資料庫時才用；單帳號的機器不啟用，核心的流程不少任何東西。

## 多了什麼能力

啟用後，兩個帳號都能用同一份任務資料，不會因為檔案權限互相擋住。

| 能力 | 做法 | 不啟用時 |
|---|---|---|
| `bd` 一律由同一個帳號執行 | 轉接腳本 `./tools/shims/bd`：擁有者自己執行時直接跑實體檔，其他帳號經 `sudo -n -u` 換成擁有者執行 | 單帳號不需要 |
| 提交前把要提交的檔補成群組可讀 | Beads 的 `pre-commit` 尾端呼叫 `./tools/git-hooks/staged-group-readable.sh` | 單帳號不需要 |
| 規則：群組共用的權限、為什麼只能有一個執行帳號、任何代理都不能改 `.beads` 的權限 | 守則與規則檔各一處 | 單帳號照 `bd` 自己的權限建議 |

為什麼要收斂到一個帳號：Dolt 與 `bd` 自己建立的檔是 0600、擁有者是當下執行的帳號，兩個帳號輪流用時，後寫的人獨佔，另一個人就讀不到。完整說明在 `rules/optional/shared-accounts/issue-tracker-accounts.md` 的「單一執行帳號」。

## 要另外準備什麼

不用外部服務，要的是機器的管理者權限。

- 第二個 Linux 帳號，以及兩個帳號都加入的共用群組。
- 一條 sudoers 規則：讓其他帳號不輸入密碼、以擁有者的身分執行 `bd` 的實體檔。規則內容的形狀在 `snapshot/repo/tools/shims/bd` 檔頭「前置條件」那段註解。建群組與寫入 sudoers 的命令，來源沒有寫，見 `docs/04-install-order.md` 的 M6。
- 管理者權限只有使用者本人有；代理準備好命令，由使用者執行。

要使用者提供的：

1. 哪一個帳號擁有 `bd` 與 Beads 的資料。
2. 其他帳號的名稱。
3. 共用群組的名稱。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 只有一個帳號用這個專案時不用。
2. **哪一個帳號擁有 `bd`？** 這個帳號寫進轉接腳本的 `BD_OWNER`，`bd` 的實體檔位置寫進 `BD_REAL`。
3. **其他帳號叫什麼？群組叫什麼？** 寫進 sudoers 規則與規則檔的佔位字 `<帳號一>`、`<帳號二>`、`<群組>`。
4. **誰來建群組、寫 sudoers？** 要管理者權限，通常是使用者本人。
5. **每個帳號的 `PATH` 怎麼排？** 轉接腳本要排在真正的 `bd` 前面；這是每個帳號各自的設定。擁有者帳號要不要也走轉接腳本，見「已知的限制」。
6. **有沒有啟用選用組「排程與撈漏」？** 有的話每個帳號各裝自己的定時檢查，排程靠帳號的 uid 分辨該送給誰，見 `docs/04b-install-order-accounts-sessions.md` 的 A3 之後那一段。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J05 | 記憶裡的做法，2 條 | `rules/optional/shared-accounts/habits.md` |
| A09 | 任務系統規定的最後兩節：本機群組共用權限、單一執行帳號 | `rules/optional/shared-accounts/issue-tracker-accounts.md` |
| F03 | 提交前把檔補成群組可讀，與它的自測 | `snapshot/repo/tools/git-hooks/staged-group-readable.sh`、`snapshot/repo/tools/git-hooks/tests/staged-group-readable-selftest.sh` |
| G08 | 別的帳號經 sudo 執行 `bd` | `snapshot/repo/tools/shims/` |

### 規則

- `rules/optional/shared-accounts/habits.md`：記憶裡的做法 2 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/shared-accounts.md`，見 `rules/habits/README.md`。
- `rules/optional/shared-accounts/issue-tracker-accounts.md`：接在 `./docs/agents/issue-tracker.md` 的最後，見 `docs/10-project-setup.md` 的「守則文件放哪裡」。佔位字換成第 2、3 題的答案。
- 核心規則檔裡標了〔選用：多帳號共用〕的條：`rules/project-rules/2-workflow.md` 的「工作流覆寫」裡任何代理都不得改 `.beads` 權限那一條。只有啟用這一組時才留；單帳號的專案拿掉，否則和 `bd` 自己的建議互相矛盾，見 `docs/10-project-setup.md` 的「規則裡要換掉的內容」。

### 要放的檔與設定

| 位置 | 要改的 | 依據 |
|---|---|---|
| `./tools/shims/bd` | `BD_OWNER`、`BD_REAL`，以及變數 `warning` 那一句權限警告裡的專案路徑 | `snapshot/repo/tools/shims/bd` 本身；`docs/11-adjustments.md` 的「小工具」只寫了什麼時候要放 |
| `./tools/git-hooks/staged-group-readable.sh` 與它的自測 | 不用改 | `docs/10-project-setup.md` 的「檔案對照」 |
| sudoers 規則，例如 `/etc/sudoers.d/` 底下一個檔 | 照轉接腳本檔頭的形狀換成自己的帳號與路徑 | 同上的轉接腳本 |
| 每個帳號的 shell 設定 | 把 `./tools/shims` 排在 `PATH` 的前面 | 規則檔的「本機群組共用權限」 |
| 登記簿 `./.background-task/` | 目錄 2775、檔案 664。這是核心本來就要的權限 | `docs/04-install-order.md` 的 P2 |

### hook

通用版的 `snapshot/repo/.beads/hooks/pre-commit` 拿掉了呼叫補群組可讀的那一段，記在 `NOT-VERBATIM.tsv` 的 `.beads/hooks/pre-commit` 那一列。啟用時在新專案的 `./.beads/hooks/pre-commit` 加回；來源的位置是 `# --- END BEADS INTEGRATION` 那一行之後的第一段，在 `codex-rules-limit.py` 那一段之前。來源的兩行是：

```bash
_acme_group_readable="$(dirname "$0")/../../tools/git-hooks/staged-group-readable.sh"
if [ -x "$_acme_group_readable" ]; then "$_acme_group_readable" || exit $?; fi
```

`bd hooks install` 重新產生 hook 之後要再加一次，見 `docs/10-project-setup.md` 的「Beads」。

## 啟用後怎麼確認

- `docs/12-verify-checklist.md` 的「3. 任務系統與登記簿」裡標了這一組的那一列：`type -a bd`，第一個要是 `tools/shims/bd`。

那份清單沒有寫成檢查列的，補在這裡：

| 檢查 | 命令 | 預期 | 依據 |
|---|---|---|---|
| 補群組可讀的自測 | 在新專案的根目錄執行 `bash tools/git-hooks/tests/staged-group-readable-selftest.sh` | 七行 `ok` 開頭，結束碼 0 | 2026-12-10 在 `snapshot/repo/` 的暫存複本跑過一次，印出七行 `ok`，結束碼 0 |
| 提交時會跑那支自測 | 讀 `./tools/git-hooks/guard-tests.tsv` | 有 `tools/git-hooks/staged-group-readable.sh` 開頭的列，命令是上一列的自測 | `snapshot/repo/tools/git-hooks/guard-tests.tsv` |
| 其他帳號能不輸入密碼換成擁有者 | 用其他帳號執行 `sudo -n -u <擁有者> <BD_REAL 的路徑> --version` | 印出版本，沒有要密碼 | 轉接腳本用的是同一個 `sudo -n -u`；這一列是讀程式推的，沒有實測 |
| 其他帳號跑 `bd` 正常 | 用其他帳號執行 `bd --readonly where --json` | 路徑是新專案的 `.beads`，沒有 permission denied | 同上，沒有實測 |

`docs/12-verify-checklist.md` 的「沒有現成檢查方法的」也寫了：共用群組與 sudoers 的設定是否正確，沒有現成的檢查方法。上表後兩列只能看出能不能用，不能看出規則有沒有放得太寬。

## 已知的限制

- **補群組可讀的自測沒有涵蓋擁有者不是自己的情況。** 沒有 sudo 造不出別人擁有的檔，寫在那支自測的檔頭。
- **擁有者帳號的 `PATH` 和規則不一致。** 規則說擁有者在 shell 設定把轉接腳本排在前面；來源機器的擁有者其實直接跑實體檔，每次印出 0770 的警告，功能沒有差別。見 `docs/05-machine-linux.md` 的「多個帳號共用同一個專案」。
- **規則裡有兩句互相牴觸。** 「任何帳號的 `~/.local/bin` 不能留 `bd` 的實體檔」和轉接腳本的 `BD_REAL` 指的正是擁有者那個位置。照轉接腳本實際的寫法為準，見 `docs/14b-known-issues-docs-unverified.md` 的「原始文件互相矛盾的地方」。
- **不要照 `bd` 的建議把 `.beads/` 改成 0700。** 另一個帳號會讀不到，見 `docs/14b-known-issues-docs-unverified.md` 的「多個帳號共用時的提醒」。
- **群組與權限的細節寫在別組的規則檔。** `docs/05-machine-linux.md` 的「多個帳號共用同一個專案」把共用群組的出處指到 `rules/optional/scheduling/agent-lifecycle-wake.md` 的「執行帳號與共用路徑」。沒有啟用排程那一組時，那份規則不會放進新專案，要回 kit 讀。
- **和別組的關係。** 不需要別的組；有啟用「排程與撈漏」時，每個帳號各裝一份定時檢查。
- **寫死的值。** 轉接腳本的帳號、實體檔路徑與警告字串寫在 `snapshot/repo/tools/shims/bd` 的 `BD_OWNER`、`BD_REAL`、`warning` 三個變數；第二個帳號的名稱見同一份「1. 新專案要先決定的值」的 `second-account`。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩 `tools/shims/`。
