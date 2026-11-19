# reels-cloud

Runs a demo reel's two heaviest steps, **keying the teacher** and the **render**, on GitHub's machines, so the laptop stays free for Flow, the page, or the next reel.

```
python3 cloud/reelcloud.py push   <ID>                      # upload what changed: start it early, in the background
python3 cloud/reelcloud.py key    <ID> [--part 1] [--slices 12] [--force]
python3 cloud/reelcloud.py render <ID> [--part 1] [--slices 12]
python3 cloud/reelcloud.py pull   <ID> [--part 1]             # bring keyed frames down that were left online (no disk room)
python3 cloud/reelcloud.py clean  <ID>                      # after delivery: delete the project's files online
```

## When to run what in a reel

1. HeyGen clip in `inbox/` → `reelcloud.py key <ID>` (~3 min, laptop idle). The frames come back into `work/pres<N>/` and stay online for the render.
2. Clips conformed into `flow/frames/` → `reelcloud.py push <ID>` in the background while the page is built (~400 MB; uploads once).
3. Page done, gap check 0 → `reelcloud.py render <ID>` (~7 min). It uploads only the code (~2 MB) and brings back `final/<id>_part<N>_end.mp4` + `final/stems/`. Then make the delivery copy as usual.
4. After each round of review notes, `render` again: only the changed code goes up.
5. Delivered → `reelcloud.py clean <ID>`.

## How it works

The project lives online as bundles on the release `proj-<ID>` of this private repo, one per group, named `<group>-<content hash>.tar`:

| group | contents | used by |
|---|---|---|
| `static` | `src/node_modules`, `src/fonts`, `art/`, `assets/`, `audio/` | render, join |
| `code` | everything else the page and scripts read (`src/`, `render/`, `captions/`, `meta.json`, `End Screenshot/`, `tools/pyq_finish.py`) | all |
| `frames` | `flow/frames/` (conformed clips) | render |
| `clips` | `flow/*.mp4` (their sound) | join |
| `inbox` | the HeyGen voice + clip | key, join |
| `pres<N>` | `work/pres<N>/` (keyed teacher); a cloud keying run leaves it as `-sNN` slices | render |

`push` hashes each group's content and uploads only groups that changed, streamed with no temp file. `key` and `render` start a workflow. Each slice machine runs the project's own scripts (`render/key_presenter.py --range`, `src/render.mjs --from --to`), and the join machine runs the project's own `render/mix.py` and `render/append_end.py`. Each run deletes its own files online after downloading. Downloads wait while the disk has less than the download size + 600 MB free (`REELCLOUD_MARGIN_GB` changes the 0.6; `REELCLOUD_NOWAIT=1` skips instead, and `pull` fetches later). Projects may sit one folder down (`projects/Already Keyed/<ID>`): bundle names always read `projects/<ID>/…`, and each key slice sends `<name>\t<sha1>` lines so the laptop knows the keyed frames' hash without downloading them.

Linux differences: the 📸 badge uses Google's emoji; numpy/OpenCV are pinned to the laptop's `.venv` versions. Measured on POL-C7-2M-04 (2026-11-19): render SSIM 0.988 against the laptop render, same frame count and loudness; keyed matte within 0.06/255, colour within 1.6/255, slice boundaries frame-exact.

## Cost

Free plan: 2,000 Actions minutes a month for private repos. Each job counts rounded up to the minute; every run prints its total. Measured: key 22 min, render 55 min (12 slices).

| File | What it does |
|---|---|
| `reelcloud.py` | laptop command |
| `.github/workflows/key.yml`, `render.yml` | the slice machines (+ join for render) |
| `worker/setup.sh` | ffmpeg (static, libx264), emoji font |
| `worker/fetch.sh` | downloads the groups a job needs into `~/arts-reels` (laptop layout) |
| `worker/key_slice.sh` | keys one slice, one worker per core, writes `meta.json` (slice 0) |
| `worker/plan.mjs`, `render_chunk.sh` | page length + sound cues; renders one slice, checks its frame count |
| `worker/join.sh` | joins the slices, mix, end page, uploads the result |
