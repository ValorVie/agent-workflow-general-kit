# acme-arch-ww1od 主控核對與實測 r1（2026-12-03 13:0x）

## 核對
- 修正 r3（d50bb5e5～d8c2edd1）逐項對照 lead-decision-r2，6 項都有做；重跑自測通過。
- 主控核對時發現回歸：`process_watch_selftest.py` 的 `test_r3_adopt_validates_all_markers_before_moving` 失敗（adopt 取鎖時先建出目的 session 目錄）。主控自修 e339fdd2：目的目錄不存在就不鎖它，ponytail 註解寫明上限。修後通過。
- `dnd_bot` 系列自測在 `--no-project` 下缺 discord 套件而失敗，加 `--with discord.py==2.7.1` 重跑通過，與本案無關。

## 真實 pane 實測（acme-manager、execuser、Herdr 0.9.5、Codex gpt-6.1-terra high）
| # | 項目 | 結果 |
|---|---|---|
| 1 | 派工到自動關：pXR 交件提交（3c79784b）後，候選版監看 `PANE_CLOSED`，`agent-sessions.tsv` 有 dispatched、closed，登記移除 | 通過 |
| 2 | 同任務雙 pane：pXS 同任務、未交件，pXR 被關時沒被關 | 通過 |
| 3 | 接回原對話：新 pane `herdr agent start … -- resume 01a23a44-9ff6-…` 後問測試代號，session 檔回 ZEBRA-42 | 通過 |
| 4 | 未提交不關：pXS 完成檔未提交時 `PANE_KEPT`；Codex 尚未收到第一句話時沒有 session 編號，也照設計 `PANE_KEPT` | 通過 |
| 5 | 守門 hook：有已交件未關的 pXS 時，`herdr agent start` 被 deny 並列出關閉命令 | 通過 |
| 6 | 提交後 hook：pXS 交件提交（3998bfb8）後，hook 關掉 pXS；還在工作的 pXK 回 `not_idle_or_done` 不關 | 通過 |

## 合併
- ce7cfda9（merge pane-autoclose 到 master）；`.claude/settings.json` 共用工作目錄的本機外掛修改已套回、JSON 有效。
- 規範文件全案新增 20 行、刪除 7 行，淨增 13 行，已向使用者說明並請同意。
- 未做：Grok、agy（第二包）；合併後第一個工作天讀回。
