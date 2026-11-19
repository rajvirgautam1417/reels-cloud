#!/bin/bash
# Render slice <i> of <n>: frames [i*N/n, (i+1)*N/n) through the project's own render.mjs --from/--to (its partial-render mode),
# then upload it to the release as <JOB>-chunk_NN.mp4. Slice 0 also uploads <JOB>-plan.json + <JOB>-sfx.json for the join job.
set -euo pipefail
I=$1; N=$2
P=~/arts-reels/projects/$ID
PLAN=$(node "$GITHUB_WORKSPACE/worker/plan.mjs" "$P" "$PART")
echo "plan: $PLAN"
read -r FROM TO NF < <(python3 -c "
import json,sys; p=json.loads(sys.argv[1]); i,n=int(sys.argv[2]),int(sys.argv[3]); F,fps=p['frames'],p['fps']
a,b=round(i*F/n),round((i+1)*F/n)
print(f'{a/fps:.6f}', (f'{b/fps:.6f}' if i<n-1 else repr(p['dur'])), b-a)" "$PLAN" "$I" "$N")
echo "slice $I/$N: $FROM s -> $TO s ($NF frames)"
T0=$SECONDS
(cd "$P/src" && node render.mjs "$PART" --from "$FROM" --to "$TO")
S=$((SECONDS - T0))
OUT=$(printf "%s-chunk_%02d.mp4" "$JOB" "$I")
mv "$P/work/_silent${PART}_clip.mp4" "$OUT"
GOT=$(ffprobe -v error -count_packets -select_streams v -show_entries stream=nb_read_packets -of csv=p=0 "$OUT")
echo "slice $I: $GOT frames in $S s = $(python3 -c "print(round($GOT/max($S,1),1))") frames/s on $(nproc) cores"
[ "$GOT" = "$NF" ] || { echo "frame count $GOT, expected $NF"; exit 1; }
FILES=("$OUT")
if [ "$I" = 0 ]; then echo "$PLAN" > "$JOB-plan.json"; cp "$P/work/sfx${PART}.json" "$JOB-sfx.json"; FILES+=("$JOB-plan.json" "$JOB-sfx.json"); fi
gh release upload "$REL" -R "$GITHUB_REPOSITORY" --clobber "${FILES[@]}"
echo "| render slice $I | $GOT frames | $S s | $(nproc) cores |" >> "$GITHUB_STEP_SUMMARY"
