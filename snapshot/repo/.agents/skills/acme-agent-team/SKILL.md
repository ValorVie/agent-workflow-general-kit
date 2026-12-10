---
name: acme-agent-team
description: |
  ACME 多代理協作的安全與交付規則。只在使用者明確要求 agent team、multi-agent、子代理分工或平行代理時使用；它補上 ACME 的專案規則、共用工作樹、Beads、Git、批准與安全邊界。
---

# ACME Agent Team

這個 Skill 依模型協作指南補上 ACME 專案規則。使用者沒有明確要求
agent team、multi-agent、子代理分工或平行代理時，不要啟動它。

## 先讀派工角色與指南

開始前依序執行：

1. 先讀系統、使用者與專案規則；上層規則優先。
2. 讀 `docs/agents/model-collaboration-guide.md` 與 `docs/agents/models.conf`，依任務選
   EXEC／REVIEW／INVESTIGATE；依指南 1.2 分級，重級改派 REVIEW_HIGH。模型與推理強度只從設定檔讀取。
   Lead 指定最小必要分工、唯一寫入者、驗收、審查與停止條件，確認執行環境的模型與權限。
3. 再套用本 adapter 的 ACME 限制。它不得擴大檔案、工具、外部 mutation 或批准範圍，
   也不得放寬專案規則。

## Lead、Beads 與 Git

- Lead 保留範圍釐清、整合、批准與最終交付責任。
- Lead 獨占 Beads 與 Git 操作：搜尋、建立、認領、更新或關閉 Bead，以及 stage、
  commit、push、merge、rebase、checkout 都只能由 Lead 處理。
- 子代理不得把交接視為新授權，也不得操作 Beads 或 Git state。若需要 Bead、Git 或
  批准資訊，由 Lead 放進交接內容。
- `.beads/**` 的 owner、group、mode 與 ACL 不屬於 Lead 的可寫範圍。任何 Agent 都不得
  執行 `chmod`、`chown`、`setfacl` 或套用工具建議的 `0700`；存取失敗時只回報
  `stat`／ACL 證據並停止，由使用者決定是否調整。

## 共用工作樹

- 共用工作樹同一時間只能有一個寫入代理；同一檔案只指定一位寫入者。
- Lead 保留 `.beads/**`、共用 index、lockfile、根設定與 Git staging area 的寫入權。
- 其他代理只能處理交接列出的檔案與責任。發現未預期變更、重疊寫入或使用者既有變更
  時，立即停止並回報檔案與衝突範圍；不得覆寫、回復或清理。

## 審查與最後驗證

審查意見使用以下嚴重度：

- Blocking：違反需求、安全邊界、資料正確性或驗收未成立；不得進入交付。
- Important：原範圍內可明確修復的缺陷；修正後重新審查。
- Note：不影響本次交付的建議；記錄即可，不擴張範圍。

Reviewer 的結論不能取代 Lead 的最後驗證。Lead 必須自行核對實際 diff、允許範圍、
測試證據、批准狀態、Beads/Git 邊界與未預期工作樹變更，再決定是否交付。

## 停止並交回 Lead

遇到範圍外檔案、新設計決策、既有變更衝突、缺少必要證據或批准、未授權機密、DB／
正式環境／SHAREDFS／付費風險，或無法維持單一寫入者時，立即停止。不要自行改用其他
fallback、擴張授權或以自審代替必要驗證。
