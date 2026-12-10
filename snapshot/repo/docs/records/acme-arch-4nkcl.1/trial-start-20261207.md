# 試行開始（12/07 14:09）

- 使用者決定：12/07 選 `acme-arch-v6j4w` a（最短間隔 30 分、保溫 55 分），先在一個主控試行兩個上班日。
- 程式：worktree 分支 `a82e5a90`（REVIEW r1 NEEDS_FIX → r3 修 M1～M5、N1、N3 → r4 修手動程序接手判斷），Lead 核對 `waiter_review_selftest.py` 15 項連跑兩次通過；以 merge-tree 合進 master `0fa0975f`。
- 安裝：
  - `.claude/settings.json` 的 SessionStart、Stop 各加一段 `inbox-wait.py`（asyncRewake、timeout 86400），其他 hook 不動；備份在 scratchpad `settings.json.bak-4nkcl`。這個檔另有別人未提交的修改，這次不 commit 它。
  - 只有本主控 session `d8d86177` 的 `scope.conf` 加 `FALLBACK_WAKE_MIN_GAP_MIN=30`、`FALLBACK_KEEPWARM_MIN=55`，舊的 `FALLBACK_CLAUDE_DELIVERY=cron` 照舊並行；備份 `scope.conf.prev-*`。其他主控沒有新鍵，hook 觸發也不啟動（M1）。
  - 外部檢查隨 30 分鐘的 inbox.py tick（master 版）跑。
- 回復：刪掉 settings.json 那兩段、拿掉 scope.conf 兩行；程式可留在 master（沒選入的 session 不受影響）。
- 試行看什麼：從寫入到接收的總時間、符合最短間隔後的反應時間、保溫次數與每次請求數、有沒有漏接或重複叫醒、Discord 外部檢查有沒有誤報。12/10（Thursday）09:00 主控讀回，再決定要不要刪舊叫醒鏈。
- 殘餘風險（Lead 接受）：N2 Discord 回應逾時可能重送、兩次 tick 之間恢復又停擺可能認不出新事件。
