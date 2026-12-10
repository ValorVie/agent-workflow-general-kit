#!/usr/bin/env bash
# 把多個模型的文件產出複製成匿名副本 A／B／C，對照表只寫進 key.txt，評讀完才看。
# 用法：bash blind-docs.sh <試點目錄>
#   <試點目錄>/worktrees/<模型名>/ 要先有各模型的產出；重跑會先清掉舊的 <試點目錄>/blind/。
#   模型名與要複製的項目在下方兩行改。權限：只靠「不去讀 key.txt」封存，不用 chmod 600（使用者要能打開）。
set -euo pipefail
P="${1:?用法：bash blind-docs.sh <試點目錄>}"
W="$P/worktrees"
B="$P/blind"
rm -rf "$B"; mkdir -p "$B"
mapfile -t order < <(printf '%s\n' fable opus codex | shuf)
labels=(A B C)
: > "$B/key.txt"
for i in 0 1 2; do
  m="${order[$i]}"; l="${labels[$i]}"
  mkdir -p "$B/$l"
  for item in CONTEXT.md docs/codebase docs/guide .tours; do
    [ -e "$W/$m/$item" ] && { mkdir -p "$B/$l/$(dirname "$item")"; cp -r "$W/$m/$item" "$B/$l/$item"; }
  done
  # 去掉檔案內容裡的模型名稱與分支名，避免洩漏身分
  find "$B/$l" -type f \( -name '*.md' -o -name '*.tour' \) -exec sed -i -E 's/docs-pilot-(fable|opus|codex)-[0-9]{8}/docs-pilot-X/g; s/\b(Fable|fable|Opus|opus|Codex|codex|gpt-6\.1-sol|Claude|claude)\b/模型X/g' {} +
  printf '%s=%s\n' "$l" "$m" >> "$B/key.txt"
done
chmod -R g+rwX "$B"
echo "blind copies ready: $B/{A,B,C}; key in $B/key.txt (評讀前不要讀它)"
