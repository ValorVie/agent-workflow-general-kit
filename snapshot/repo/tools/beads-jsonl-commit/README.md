# 每日提交 Beads 匯出檔

此工具準備在 `ctl-host-old` 由 `execuser` 的 systemd user（使用者層級服務管理程式）每天 09:00 只提交 acme-arch 的 `.beads/issues.jsonl`。目前只是候選工具；完成審查、合併及 Lead 安裝後才會排程。本次交付不安裝、不啟動 timer（計時排程），也不 push。

## 執行方式與停止條件

systemd user 以 `execuser` 執行 service（服務），service 先確認 `/home/execuser/.local/bin/bd` 可執行，再以同一帳號執行 Git。Git 使用 acme-arch 的既有 hooks（提交前後自動執行的程序）；hook 可能重新匯出檔案。需要 Bash、Git、date、sleep、systemd user 和能存取工作樹與 Git 的 `execuser` 帳號。時間使用主機時區；`Persistent=true` 讓錯過的時間在 timer 下次啟動時補跑，但 user manager 必須正在運作，是否需要 linger（登出後維持使用者服務）由安裝者確認。

預覽不寫入 Git，且不執行 hook：

```bash
/home/repo_owner_acct/acme-arch/tools/beads-jsonl-commit/commit-issues-jsonl.sh
```

有變更才提交；沒有變更、merge、rebase 或 cherry-pick 進行中就不提交。`index.lock` 被占用時最多等待 6 次、每次 5 秒，仍被占用就以非零狀態停止，不移除鎖。提交失敗也以非零狀態停止並保留 Git 錯誤；確認原因後再處理，勿刪除其他程序的鎖。等待後及提交之間仍可能有其他程序取得鎖，此時 Git 會報錯，本次停止，等下次排程或人工排查。

`git commit --only` 只提交目標路徑，其他檔案已暫存的內容保留。此流程依賴 Beads 的 `export.git-add` 為 `false`；改成 `true` 前先修改並驗證提交流程。專案設定未明設此值、同版 Beads 的預設值為 `false`，但仍須確認 systemd 執行環境沒有覆寫。

提交成功後，腳本會比較 JSONL 的暫存內容與 HEAD。若不相同或檢查失敗，腳本以非零狀態結束並記錄「提交已完成」；提交已存在，但可能留下舊版暫存內容，下一次一般提交可能夾帶它。先檢查 journal、HEAD 與暫存區，再由人決定如何處理；腳本不自動更動暫存區，不能盲目覆蓋或清空他人的暫存內容。這項檢查是提交後的當下結果，不能防止其他程序之後改動。預覽不代表之後套用時內容不會變動。此工具不另備份 Git 工作樹；提交前的 Git HEAD 提供歷史還原參考，不保證找回尚未提交、已被其他程序覆寫的內容。

## 審查合併後安裝

以下由 Lead 在 `ctl-host-old` 以 `execuser` 執行，並先確認候選內容已合併到主工作樹、user manager 可連線，以及預覽結果可接受。如果同名 unit 已存在，先停下比對，不覆蓋既有設定。安裝兩份 unit 到使用者設定目錄會改變排程；此步驟不屬於本次執行交付。

```bash
systemctl --user show-environment
/home/repo_owner_acct/acme-arch/tools/beads-jsonl-commit/commit-issues-jsonl.sh
test ! -e /home/execuser/.config/systemd/user/acme-beads-jsonl-commit.service &&
test ! -e /home/execuser/.config/systemd/user/acme-beads-jsonl-commit.timer &&
install -D -m 0644 /home/repo_owner_acct/acme-arch/tools/beads-jsonl-commit/acme-beads-jsonl-commit.service /home/execuser/.config/systemd/user/acme-beads-jsonl-commit.service &&
install -D -m 0644 /home/repo_owner_acct/acme-arch/tools/beads-jsonl-commit/acme-beads-jsonl-commit.timer /home/execuser/.config/systemd/user/acme-beads-jsonl-commit.timer &&
systemctl --user daemon-reload &&
systemctl --user enable --now acme-beads-jsonl-commit.timer
```

安裝中途失敗就停止，先檢查已建立的檔案及 timer 狀態，不直接重跑覆蓋。安裝後檢查實際載入檔案、下次執行時間與 journal（systemd 日誌）：

```bash
systemctl --user cat acme-beads-jsonl-commit.service acme-beads-jsonl-commit.timer
systemctl --user list-timers --all acme-beads-jsonl-commit.timer
journalctl --user -u acme-beads-jsonl-commit.service --since today
```

排程顯示下次時間不代表 Git 已成功提交。需要驗證實際執行時，先確認主工作樹及暫存內容，再由 Lead 決定是否手動執行 `systemctl --user start acme-beads-jsonl-commit.service`；這會真實提交，不是預覽。核對 journal、Git 最新提交的路徑及原有暫存內容。

## 停用與回復

在 `ctl-host-old` 以 `execuser` 執行 `systemctl --user disable --now acme-beads-jsonl-commit.timer` 停止未來排程，再確認 `acme-beads-jsonl-commit.service` 沒有正在執行。確認安裝檔與 repo 內兩個 unit 內容相同後，才移除 `/home/execuser/.config/systemd/user/acme-beads-jsonl-commit.service` 及 `/home/execuser/.config/systemd/user/acme-beads-jsonl-commit.timer`，執行 `systemctl --user daemon-reload` 並讀回 timer 狀態。內容不同、服務仍在執行或讀不到狀態時停下，不刪檔。停用不會撤銷已完成的 Git commit；若需回復內容，先檢查 HEAD、工作樹與暫存區，再決定個別回復方式，不執行破壞性 reset。

## 開發測試

在候選工作樹執行 `bash tools/beads-jsonl-commit/self-test.sh`。測試只使用臨時 Git 儲存庫及測試 hook，不驗證現場 Beads hook、systemd user 或實際排程。
