#!/bin/bash
# Join the slices (stream copy), then the project's own render/mix.py (voice + effects -> final/<id>_part<N>.mp4 + stems) and
# render/append_end.py (the answer-sheet end page -> _end.mp4). Uploads <JOB>-result.tar holding only what the laptop keeps:
# the _end.mp4 (or the part's mp4 when it has no end page) and stems/.
set -euo pipefail
P=~/arts-reels/projects/$ID
LOW=$(echo "$ID" | tr '[:upper:]' '[:lower:]')
mkdir -p slices "$P/work" "$P/final"
gh release download "$REL" -R "$GITHUB_REPOSITORY" -D slices -p "$JOB-chunk_*.mp4" -p "$JOB-plan.json" -p "$JOB-sfx.json"
cp "slices/$JOB-sfx.json" "$P/work/sfx${PART}.json"
DUR=$(python3 -c "import json; print(repr(json.load(open('slices/$JOB-plan.json'))['dur']))")
WANT=$(python3 -c "import json; print(json.load(open('slices/$JOB-plan.json'))['frames'])")
ls slices/"$JOB"-chunk_*.mp4 | sort | sed "s#^#file '$PWD/#; s#\$#'#" > slices/list.txt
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
cd "$P"
KEEP="final/${LOW}_part${PART}_end.mp4"; [ -f "$KEEP" ] || KEEP="final/${LOW}_part${PART}.mp4"
tar -cf "$GITHUB_WORKSPACE/$JOB-result.tar" "$KEEP" final/stems
ls -la "$KEEP" final/stems
gh release upload "$REL" -R "$GITHUB_REPOSITORY" --clobber "$GITHUB_WORKSPACE/$JOB-result.tar"
