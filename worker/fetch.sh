#!/bin/bash
# Unpack the project bundle into ~/arts-reels, the same layout as the laptop (projects/<ID>/ + tools/pyq_finish.py),
# so the project's scripts find everything at the paths they expect. Chrome's path is swapped in a copy of render.mjs.
set -euo pipefail
T0=$SECONDS
mkdir -p ~/arts-reels
gh release download "$TAG" -R "$GITHUB_REPOSITORY" -p bundle.tar -O - | tar -x -C ~/arts-reels
R=~/arts-reels/projects/$ID/src/render.mjs
sed -i 's#"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"#process.env.CHROME#' "$R"
grep -q "process.env.CHROME" "$R" || { echo "render.mjs: Chrome path not found to replace"; exit 1; }
echo "fetch: $((SECONDS - T0)) s, $(du -sh ~/arts-reels | cut -f1)"
