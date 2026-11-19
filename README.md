# reels-cloud

Renders a demo reel on GitHub's machines so the laptop stays free (for Flow, or the next reel).

```
python3 cloud/reelcloud.py render <ID> [--part 1] [--chunks 6] [--out DIR] [--keep]
```

- **Laptop:** packs the project (what the render reads, ~800 MB) and streams it into a release of this private repo. No temp file, no Chrome, no encoder.
- **Cloud:** `<chunks>` machines each render one time slice with the project's own `src/render.mjs --from --to`. One more machine joins the slices (stream copy) and runs the project's own `render/mix.py` and `render/append_end.py`.
- **Back:** `final/` (`<id>_part<N>.mp4`, `_end.mp4`, `stems/`, `cloud_timing.json`) is unpacked into the project, or into `--out`. The release is deleted so the footage does not stay online (`--keep` keeps it).

The page runs unchanged; only Chrome's path is swapped in the cloud copy of `render.mjs`. Linux differences: the 📸 badge uses Google's emoji (no Apple emoji on Linux); every other font is in `src/fonts`.

Free plan: 2,000 Actions minutes a month for private repos. Each job counts rounded up to the minute; the run prints how many it used.

| File | What it does |
|---|---|
| `reelcloud.py` | laptop command: pack + upload, start, watch, download, clean up |
| `.github/workflows/render.yml` | the slices (matrix) + the join job |
| `worker/setup.sh` | ffmpeg (static, libx264) + colour emoji font |
| `worker/fetch.sh` | unpacks the bundle into `~/arts-reels` (same layout as the laptop) |
| `worker/plan.mjs` | loads the page once: length, fps, sound cues |
| `worker/render_chunk.sh` | renders one slice, checks its frame count, uploads it |
| `worker/join.sh` | joins the slices, mix, end page, uploads `result.tar` |
