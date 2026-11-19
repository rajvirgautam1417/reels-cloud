#!/bin/bash
# Join the slices (stream copy), then the project's own render/mix.py (voice + effects -> final/<id>_part<N>.mp4 + stems)
# and render/append_end.py (the answer-sheet end page -> _end.mp4). Uploads result.tar (final/) to the release.
set -euo pipefail
P=~/arts-reels/projects/$ID
LOW=$(echo "$ID" | tr '[:upper:]' '[:lower:]')
mkdir -p slices "$P/work" "$P/final"
gh release download "$TAG" -R "$GITHUB_REPOSITORY" -D slices -p 'chunk_*.mp4' -p plan.json -p sfx.json
cp slices/sfx.json "$P/work/sfx${PART}.json"
DUR=$(python3 -c "import json; print(repr(json.load(open('slices/plan.json'))['dur']))")
WANT=$(python3 -c "import json; print(json.load(open('slices/plan.json'))['frames'])")
ls slices/chunk_*.mp4 | sort | sed "s#^#file '$PWD/#; s#\$#'#" > slices/list.txt
T0=$SECONDS
ffmpeg -v error -y -f concat -safe 0 -i slices/list.txt -c copy "$P/work/_silent${PART}.mp4"
GOT=$(ffprobe -v error -count_packets -select_streams v -show_entries stream=nb_read_packets -of csv=p=0 "$P/work/_silent${PART}.mp4")
echo "joined: $GOT frames (want $WANT) in $((SECONDS - T0)) s"
[ "$GOT" = "$WANT" ] || exit 1
T0=$SECONDS
python3 "$P/render/mix.py" "$PART" "$P/work/_silent${PART}.mp4" "$P/final/${LOW}_part${PART}.mp4" "$DUR"
echo "mix: $((SECONDS - T0)) s"
T0=$SECONDS
if [ -d "$P/End Screenshot" ] && [ -f "$P/render/append_end.py" ]; then python3 "$P/render/append_end.py"; fi
echo "end page: $((SECONDS - T0)) s"
tar -cf result.tar -C "$P" final
ls -la "$P/final" "$P/final/stems"
gh release upload "$TAG" -R "$GITHUB_REPOSITORY" --clobber result.tar
