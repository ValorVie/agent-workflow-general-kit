# 選用組：Beads 伺服器

目錄名 `beads-server`。啟用之後，Beads 的資料庫改由一個常駐的 Dolt 伺服器管理；不啟用時 `bd` 用預設的內嵌模式，每個 `bd` 程序自己開資料庫，核心的流程照樣運作。

## 多了什麼能力

啟用後只多一件事：任務資料庫集中由一個伺服器管理。

- 來源專案寫的理由是讓原本由每個 `bd` 程序自己開啟的資料庫改成集中管理，出處是 `snapshot/repo/tools/beads-server/README.md` 開頭、第一個二級標題之前的說明。
- 「好幾個代理同時執行 `bd` 時不會互相擋」是從那句話推的；內嵌模式下會不會互相擋，也沒有人驗證過。見 `docs/05-machine-linux.md` 的「Beads 的伺服器模式」與 `docs/04-install-order.md` 的「P7 的細節：Beads」。
- 不啟用時沒有要替代的動作：內嵌模式不需要伺服器。

## 要另外準備什麼

要另外裝 Dolt，並用 systemd 讓伺服器常駐。

- Dolt 2.6.1。安裝步驟在 `snapshot/repo/tools/beads-server/README.md` 的「2. 取得並核對 Dolt 2.6.1」，寫的是 Linux 的檔名，要比對官方公布的雜湊；命令寫死來源帳號的家目錄，見 `docs/04-install-order.md` 的 M2。
- 同一份說明的「操作身分與前置條件」列的其他相依：`bd` 1.3.1、Git、`getfacl`、`setfacl`、`cp`、`du`、`systemctl`、`uv` 與 Python 3.14。這是寫說明當時的版本；來源機器後來的 `bd` 是 1.3.4，見 `docs/14-known-issues.md` 的「註解與文件已經過期」。
- systemd 的使用者層級，只有 Linux 有。
- 一個沒有別的程式在用的本機通訊埠。

要使用者提供的：

1. 伺服器的通訊埠。
2. 伺服器上的資料庫名稱。
3. 要不要用密碼；有的話放環境變數 `BEADS_DOLT_PASSWORD`，見 `docs/04-install-order.md` 的「P7 的細節：Beads」。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 問的時候一起說：新專案直接用伺服器模式行不行、`bd init` 和伺服器誰先誰後，沒有人驗證過。沒有指定時，建議先用內嵌模式把其餘步驟裝完，之後再處理伺服器模式；這是 `docs/04-install-order.md` 的「P7 的細節：Beads」裡的建議，不是驗證過的做法。
2. **伺服器由誰管？** 加 `--external` 表示伺服器由外部管理，`bd` 不啟動它，這時要裝排程單位；不加時由 `bd` 自己管，還要不要排程單位沒有人試過。來源專案是由外部管理。
3. **通訊埠與資料庫名稱用什麼？** 同一台機器上別的專案用過的通訊埠不能再用，初始化的參數和排程單位裡寫的要一致。
4. **哪一個帳號擁有 Beads 的資料？** 排程單位只在那個帳號裝，見 `docs/04b-install-order-accounts-sessions.md` 的 A2。多個帳號共用同一個專案時，另見 `docs/optional/shared-accounts.md`。
5. **這個帳號是不是已經替別的專案裝過 Beads 伺服器？** 單位名稱與通訊埠都要另外取，見 `docs/04-install-order.md` 的「一個帳號只能替一個專案裝排程」。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| G07 | Beads 的伺服器模式：說明與排程單位的範本 | `snapshot/repo/tools/beads-server/README.md`、`snapshot/repo/tools/beads-server/acme-beads-server.service` |
| H03 | 來源機器上的伺服器單位，只用來對照 | `snapshot/home/.config/systemd/user/acme-beads-server.service` |
| I09 | Dolt | 另行安裝 |

### 規則

這一組沒有規則檔，`rules/optional/` 底下沒有它的目錄；核心規則檔裡也沒有標〔選用：Beads 伺服器〕的條。

### 設定檔與鍵

| 位置 | 內容 | 依據 |
|---|---|---|
| `./.beads/metadata.json` | 連線的模式、主機與通訊埠。來源用的鍵是 `backend`、`database`、`dolt_mode`、`dolt_database`、`dolt_server_host`、`dolt_server_port`；這個檔沒有收，由 `bd init` 產生 | `docs/04-install-order.md` 的「P7 的細節：Beads」 |
| `./tools/beads-server/` | 說明與排程單位的範本 | `docs/10-project-setup.md` 的「檔案對照」 |
| 排程單位，放在 `~/.config/systemd/user/` | 範本的 `WorkingDirectory` 與 `ExecStart` 寫死來源專案的路徑與通訊埠，要換；資料放在專案的 `.beads/dolt` | `docs/05-machine-linux.md` 的「Beads 的伺服器模式」 |

說明檔有 33,872 bytes，大部分在講怎麼從舊模式切換過來，新專案用不到。要讀的是「操作身分與前置條件」的概要、「2. 取得並核對 Dolt 2.6.1」、「3. 預覽與準備狀態目錄、服務」的後段。切換與退回的工具沒有收，見 `docs/14b-known-issues-docs-unverified.md` 的「引用到沒有收的檔」。

### 排程與 hook

- 伺服器由外部管理時，照說明檔「3. 預覽與準備狀態目錄、服務」裝排程單位，見 `docs/04b-install-order-accounts-sessions.md` 的 A2。停用這個單位的步驟來源沒有寫。
- 不用另外加 hook。

## 啟用後怎麼確認

照 `docs/12-verify-checklist.md` 的「3. 任務系統與登記簿」裡標了這一組的兩列：

- 連線設定：`bd --readonly dolt show --json`，並讀 `./.beads/metadata.json`；後端是 dolt，`dolt_mode` 是 `server`，通訊埠是自己選的。
- 伺服器在跑：`systemctl --user is-active` 與 `is-enabled` 加單位名稱，預期 `active`、`enabled`。

另外，同一節的「Beads 指向這個專案」與「匯出檔有在更新」兩列是核心的檢查，換成伺服器模式後要再做一次。這一點是建議：來源的說明檔「正式切換後驗收」一節做的就是這幾項，見 `snapshot/repo/tools/beads-server/README.md`。

## 已知的限制

- **初始化的順序沒有答案。** `bd init` 和伺服器誰先誰後、新專案直接用 `--server` 行不行，都沒有人驗證過，見 `docs/14-known-issues.md` 的「Beads 的初始化沒有人驗證過」。試出結果之前不要裝排程。
- **`--database` 的說明前後不一致。** 說明訊息的前言說能指定已經存在的資料庫，參數表卻標成只適用另一種實驗中的模式，見 `docs/04-install-order.md` 的「P7 的細節：Beads」。
- **範本與說明已經過期。** 範本開頭寫「草稿，尚未安裝」，說明寫的 `bd` 版本是 1.3.1，見 `docs/14-known-issues.md` 的「註解與文件已經過期」。
- **一個帳號只能有一個同名的伺服器單位。** 單位名稱與通訊埠寫死在範本裡。
- **`--shared-server` 沒有人試過。** 同一台機器要帶好幾個專案時可以評估，見 `docs/04-install-order.md` 的「P7 的細節：Beads」。
- **只有 Linux。** 單位是 systemd 的使用者層級。
- **和別組的關係。** 不需要別的組。多個帳號共用同一個專案時，伺服器只在擁有資料的那個帳號跑。
- **寫死的值。** 通訊埠與資料庫名稱見 `docs/11-adjustments.md` 的「1. 新專案要先決定的值」，單位名稱的前綴是同一節的「排程單位名稱的前綴」。說明檔的命令寫死來源帳號的家目錄與 Linux 的檔名。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩 `tools/beads-server/` 與 `acme-beads-server`。
