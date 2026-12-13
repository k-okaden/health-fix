#!/bin/sh
# Mac で実行: 未署名ショートカットを生成して署名する。
# 署名には iCloud にサインインした Mac が必要。
set -eu
cd "$(dirname "$0")"
python3 build.py
for f in out/*.unsigned.shortcut; do
  name=$(basename "$f" .unsigned.shortcut)
  shortcuts sign --mode anyone --input "$f" --output "out/$name.shortcut"
  echo "signed: out/$name.shortcut"
done
echo "out/ の .shortcut を AirDrop で iPhone に送ってください。"
