# 清理工作樹時的備份推送

〔選用：排程與撈漏〕

這一頁講清理工作樹的排程怎麼把沒合併的工作樹先推到遠端備份、讀回之後再刪，要準備哪些設定與金鑰，以及沒有設定時會怎樣。清理排程其他設定鍵的意思在 `docs/11-adjustments.md` 的「清理 worktree」。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 用途

技能的 `K/scripts/worktree-sweep.py` 每天清理工作樹。`K/scripts/worktree-sweep.py` 的檔頭說明寫規則：已合併、閒置 24 小時就刪；沒合併、閒置 7 天，先推到 GitHub 的 archive 分支並讀回，再刪。推送的部分由 `K/scripts/worktree_simple.py` 執行。

## 設定與金鑰

- 設定檔 `snapshot/repo/tools/lead-monitors/worktree-sweep.json` 的 `push_by_repo`：每個 repo 一筆，寫推送目標 `target`、金鑰路徑所在的環境變數名 `key_env` 與 `known_hosts_env`，以及開關 `enabled`。
- `K/scripts/worktree_simple.py` 的 `remote()` 從這兩個環境變數讀金鑰與主機驗證檔的路徑，用它們組 `GIT_SSH_COMMAND` 推送；缺任何一樣就不推。
- 環境變數由排程單位提供。`K/scripts/monitor_systemd.py` 的 `install()` 在單位名稱是 `worktree-sweep` 時，把三個變數寫進單位檔：主控工作流所在 repo 的 `ACME_ARCHIVE_KEY`、第二個 repo 的金鑰變數，以及兩個 repo 共用的 `ACME_ARCHIVE_KNOWN_HOSTS`，值是來源機器上的金鑰路徑。登記範本 `snapshot/repo/tools/lead-monitors/monitors/worktree-sweep.md` 也在命令前設了同樣三個。
- 金鑰是每個 repo 各一把的部署金鑰，放在來源機器的憑證目錄。來源機器上的檔名是來源專案的內容，記在 ACME 層的機器紀錄；這裡只要知道每個 repo 要一把，外加一個主機驗證檔。

## 不能直接用的原因

- 推送目標是來源專案的兩個 GitHub repo，寫在設定檔。
- `K/scripts/worktree-sweep.py` 的 `apply()` 拿來源專案的絕對路徑判斷「這是不是主控工作流所在的 repo」。是的話，沒有 `enabled` 也照樣推；其他 repo 要在 `push_by_repo` 寫 `"enabled": true` 才推。新專案的路徑不同，判斷永遠不成立，所以自己的 repo 也要寫 `enabled`，或改這一處。
- 確認主線時，`K/scripts/worktree-sweep.py` 的 `app_token()` 與 `fetch_upstream()` 只對來源專案的 GitHub 組織取 GitHub App 權杖。

## 沒有設定時會怎樣

從程式看，下面三種情況都是推送失敗、工作樹保留，清理紀錄寫一行「備份推送未完成，等待推送設定或金鑰確認」，出處是 `K/scripts/worktree-sweep.py` 的 `apply()`。這一段是讀程式得到的，沒有在新專案實際跑過。

- `push_by_repo` 沒有這個 repo：程式拿到空的設定，找不到金鑰。
- 有設定但 `enabled` 不是 `true`，而且不是 `K/scripts/worktree-sweep.py` 的 `apply()` 認得的那個路徑。
- 環境變數沒設，或檔案不在。

例外是主控工作流所在的那個 repo 缺環境變數或檔案時：工作樹一樣保留，但紀錄寫的原因是 `K/scripts/worktree_simple.py` 的 `remote()` 報的「未設定專用推送金鑰或主機驗證檔」。

新專案有第二個 repo 時，記得把它的金鑰變數也寫進 `install()` 與登記的命令。2026-12-08 的舊快照在這裡對不上：設定檔讀第二個 repo 的變數，單位檔與登記範本卻沒有設；現在的快照三處都有了。

## 在另一個專案做同樣的事

要決定的是：沒合併的工作樹要不要先備份再刪、備份推到哪裡、用哪把金鑰。不要備份就不寫 `push_by_repo`，沒合併的工作樹會一直留著，每日清單列出來由人處理。要備份就替每個 repo 建一把只能推送的部署金鑰，在設定檔寫好目標與 `enabled`，並在排程單位提供環境變數；`monitor_systemd.py` 的 `install()` 那三個變數要換成新的變數與路徑。設定檔其他鍵的意思在 `docs/11-adjustments.md` 的「清理 worktree」。
