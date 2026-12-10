---
name: think-max
description: 只有使用者能叫。這一輪用 max 強度處理指令後面接的題目。適合 xhigh 試過仍沒解、值得等、說得出怎樣算解決的難題。max 比 xhigh 慢又貴，多數工作只好一點，還容易想過頭。
compatibility: 只在 Claude Code 有效。其他 harness 不認 effort 與 disable-model-invocation 欄位。
disable-model-invocation: true
effort: max
---

# Think Max

這一輪的推理強度現在是 ${CLAUDE_EFFORT}，由使用者指定，下一輪自動回到原本的設定。

題目：$ARGUMENTS

題目是空的就接著做目前這件事。

- 動手前先寫下怎樣算解決：一個看得到的檢查，例如測試、讀回，或和原始資料對得上。題目裡已經寫了就照題目的。
- 已經通過檢查的結果照舊保留，只有新證據才能推翻它。
- 這一輪保持在 max：不叫 `think-deeper`，它會把強度降成 xhigh。
- 檢查通過就收尾並回報。仍沒解就回報試過什麼、卡在哪、還缺什麼。
