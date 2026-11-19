#!/bin/bash
# Key slice <i> of <n> of the teacher's clip inbox/part<PART>.mp4: frames [i*F/n, (i+1)*F/n), one worker per core, each running the
# project's own render/key_presenter.py --range a b (the laptop's parallel mode). Slice 0 also writes work/pres<PART>/meta.json
# the way the script's final pass does. Uploads the frames as <JOB>-key-sNN.tar.
set -euo pipefail
I=$1; N=$2
P=~/arts-reels/projects/$ID; V=$P/inbox/part$PART.mp4; D=$P/work/pres$PART
F=$(ffprobe -v error -count_packets -select_streams v:0 -show_entries stream=nb_read_packets -of csv=p=0 "$V")
A=$(( I * F / N )); B=$(( (I + 1) * F / N )); C=$(nproc)
echo "slice $I/$N: frames $A..$((B - 1)) of $F, $C workers"
T0=$SECONDS; pids=()
for k in $(seq 0 $((C - 1))); do
  a=$(( A + k * (B - A) / C )); b=$(( A + (k + 1) * (B - A) / C ))
  OMP_NUM_THREADS=1 python "$P/render/key_presenter.py" "$PART" --range $a $b & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
S=$((SECONDS - T0))
LIST=$(mktemp); miss=0
for n in $(seq $A $((B - 1))); do
  f=$(printf "projects/%s/work/pres%s/%05d.webp" "$ID" "$PART" "$n")
  [ -s ~/arts-reels/"$f" ] && echo "$f" >> "$LIST" || miss=$((miss + 1))
done
[ "$miss" = 0 ] || { echo "$miss frames missing"; exit 1; }
if [ "$I" = 0 ]; then
  python - "$P" "$PART" "$F" <<'EOF'
import importlib.util, json, sys
from pathlib import Path
P, part, F = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
sys.argv = sys.argv[:1]                                   # the script reads its arguments at import
s = importlib.util.spec_from_file_location("kp", P / "render" / "key_presenter.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
(P / "work" / f"pres{part}" / "meta.json").write_text(json.dumps({"fps": 25, "count": F, "w": m.W, "h": m.H, "x": m.X}))
EOF
  echo "projects/$ID/work/pres$PART/meta.json" >> "$LIST"
fi
OUT=$(printf "%s-key-s%02d" "$JOB" "$I")
tar -cf "$OUT.tar" -C ~/arts-reels -T "$LIST"
# "<name>\t<sha1>" per file: the laptop works out the pres<N> group hash from these without downloading the frames
(cd ~/arts-reels && tr '\n' '\0' < "$LIST" | xargs -0 sha1sum | awk '{print $2 "\t" $1}') > "$OUT.sha"
echo "slice $I: $((B - A)) frames in $S s = $(python -c "print(round($((B - A))/max($S,1),2))") frames/s on $C cores, $(du -h "$OUT.tar" | cut -f1)"
gh release upload "$REL" -R "$GITHUB_REPOSITORY" --clobber "$OUT.tar" "$OUT.sha"
echo "| key slice $I | $((B - A)) frames | $S s | $C cores |" >> "$GITHUB_STEP_SUMMARY"
