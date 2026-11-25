#!/bin/bash
# fetch.sh <group regex> ... : download the project's current bundles (<group>-<hash>.tar, or <group>-<hash>-sNN.tar when a cloud
# keying run made them in slices) from the release proj-<ID> and unpack them into ~/arts-reels, the laptop's layout
# (projects/<ID>/... + tools/pyq_finish.py). If src/ came with them, Chrome's path is swapped in render.mjs.
set -euo pipefail
T0=$SECONDS
mkdir -p ~/arts-reels
NAMES=$(gh release view "$REL" -R "$GITHUB_REPOSITORY" --json assets --jq '.assets[] | select(.state=="uploaded") | .name')
for g in "$@"; do
  M=$(echo "$NAMES" | grep -E "^(${g})-[0-9a-f]{12}(-s[0-9]+)?\.tar$" || true)
  [ -n "$M" ] || { echo "no '$g' bundle on $REL (run reelcloud.py push)"; exit 1; }
  for n in $M; do gh release download "$REL" -R "$GITHUB_REPOSITORY" -p "$n" -O - | tar -x -C ~/arts-reels; done
done
R=~/arts-reels/projects/$ID/src/render.mjs
if [ -f "$R" ]; then
  sed -i 's#"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"#process.env.CHROME#' "$R"
  grep -q "process.env.CHROME" "$R" || { echo "render.mjs: Chrome path not found to replace"; exit 1; }
fi
E=~/arts-reels/projects/$ID/src/engine.js
if [ -n "${RENDER_FPS:-}" ] && [ -f "$E" ]; then          # user 2026-11-25: render at 30 fps, not 50 (the page's own FPS constant)
  sed -i -E "s/^const FPS = [0-9]+,/const FPS = ${RENDER_FPS},/" "$E"
  grep -q "^const FPS = ${RENDER_FPS}," "$E" || { echo "engine.js: FPS constant not found to set ${RENDER_FPS}"; exit 1; }
  echo "engine.js: FPS = ${RENDER_FPS}"
fi
echo "fetch $*: $((SECONDS - T0)) s, $(du -sh ~/arts-reels | cut -f1)"
