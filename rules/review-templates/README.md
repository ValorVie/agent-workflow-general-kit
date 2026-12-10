<!-- 來源：docs/agents/review-templates/README.md，「限制」以外；移除來源專案稽核工具、範例與監看步驟，範本與規則路徑改通用版。 -->

# 審查範本：派代理做唯讀審查的固定流程

這個目錄給主 session 用。要派一個或多個代理（Claude 工作代理、Codex）審查計畫、手冊、工具，並到正式主機、資料庫或雲端平台做唯讀讀回時，照這裡的流程組提示詞、啟動、監看、終審。

## 檔案

| 檔案 | 用途 |
|---|---|
| `readonly-review-rules.md` | 共同規則：審查尺度、唯讀邊界、報告格式、終審方式。所有審查者先讀。 |
| `codex-readback-exec.sh` | Codex 啟動包裝：套用實測過的唯讀讀回沙盒設定（本機唯讀、scratchpad 可寫、開網路、不可跳出沙盒）。預設從 `../models.conf` 讀 REVIEW，`--high` 改讀 REVIEW_HIGH；只印命令，`--run` 才執行。 |
| `reader-protocol.md` | 文件產出的讀者審讀規約：兩種讀者身分、四問 0／1／2 分、錯述抽查、空話、第一次想放棄的位置。給沒有上下文的獨立裁判（REVIEW，符合模型協作指南條件時用 REVIEW_HIGH）用。 |
| `blind-docs.sh` | 比較多個模型的文件產出前，把各份複製成匿名 A／B／C 並去掉模型名；對照表在 `blind/key.txt`，評完才看。參數是試點目錄。 |

## 流程

1. **契約**：先依 `rules/issue-tracker.md` 開 Beads 任務契約並取得使用者確認。審查任務的交付是「報告＋處理清單」，不修。
2. **組提示詞**：複製 `<簡報範本>` 一份到 scratchpad，改 `task-addendum.md`（任務 id、已知事實、報告路徑）與各 `brief-*.md`。提示詞只要三句：先讀 `readonly-review-rules.md`，再讀 `task-addendum.md`，再讀自己的 `brief-*.md`，照裡面做。不要把規則貼進提示詞，讓代理讀檔，規則改了所有人同步。
3. **派代理**：Claude 代理用 Agent 工具，依線別或面向分工，每個代理一份簡報；Codex 用 `codex-readback-exec.sh`，每輪一份提示詞檔。兩邊審同一範圍時各自獨立，不互看。
4. **終審**：原始輸出存 scratchpad；主 session 逐項對照兩邊，對不上的親自讀回；每項標多方一致／只有一方／主 session 否決；合成報告放 `docs/report/<專案>/`，處理清單每項預設「待討論」。
5. **收尾**：報告 commit、Beads 留言與關閉；若規則或邊界在這次有新發現（新的沙盒限制、新的白名單），更新 `readonly-review-rules.md` 並寫實測日期。

