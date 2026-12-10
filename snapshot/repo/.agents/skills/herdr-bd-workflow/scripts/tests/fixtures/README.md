---
title: 代理生命週期固定事件來源
type: reference
date: 2026-10-20
author: Codex EXEC
status: prepared
---

# 固定事件來源

本目錄的 payload 來自 Beads acme-arch-zrbw 的 2026-10-20 真實 scratch 實測：Claude Code 2.1.304、Codex 0.163.0。原始證據在主工作樹 `.cache/zrbw-harness/evidence/`，檔名沿用去掉 `-events.jsonl`。一般檔提取每行 `stdin`；cc-v2-rearm／cc-v2-compact 的來源有直接記 payload 的行，按原格式提取。

`<agent-id>.meta.json` 由該次已知 `SubagentStart.transcript_path` 的 rollout 第一行提取，只保留 session_meta 的 id、agent_path、parent_thread_id、session_id，不抄 prompt 或加密訊息。自測把 transcript_path 換成這份固定檔；負面案例在同一真實 payload 上修改必要欄位。夾具重播只證明離線行為，不能證明目前框架已載入 hook。

`cc-cron-tools.json` 來自本輪 `r1-evidence/cron-native-probe/` 的 Claude Code 2.1.304 真實 CronCreate／CronList／CronDelete 成功事件，只保留事件、session id、工具輸入與回應。原生單次 job 398750f1 建立後已立即刪除。測試依當次合成 session 改必要參數；不以重播代替真實排程驗收。
