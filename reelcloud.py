#!/usr/bin/env python3
"""reelcloud: render a reel part on GitHub's machines instead of this laptop.

    python3 cloud/reelcloud.py render <ID> [--part 1] [--chunks 6] [--out DIR] [--keep]

1. packs what the render needs (src, art, assets, audio, render, captions, inbox voice, End Screenshot, meta.json,
   flow clips + conformed frames, the keyed teacher work/pres*, tools/pyq_finish.py) and streams it, with no temp file,
   into a release of the private repo as bundle.tar;
2. starts the "render" workflow: <chunks> machines render one time slice each at once, one more joins them and runs
   the project's own mix.py + append_end.py;
3. downloads final/ (the <id>_part<N>.mp4, _end.mp4, stems) into the project, or into --out, and deletes the release
   (the teacher footage does not stay online) unless --keep.
The laptop only uploads and waits: no Chrome, no encoder. Needs `gh` logged in with the repo + workflow scopes.
"""
import argparse, http.client, json, os, subprocess, sys, tarfile, threading, time, urllib.parse
from pathlib import Path

ROOT = Path.home() / "arts-reels"
REPO = os.environ.get("REELCLOUD_REPO", "RajvirGautam/reels-cloud")
DROP = {"Output", "final", "Clip review", "Design frames", "HeyGen", "design", ".claude"}   # not read by the render


def gh(*a, check=True):
    r = subprocess.run(["gh", *a], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"gh {' '.join(a[:3])}: {r.stderr.strip()}")
    return r.stdout


def bundle_files(pid):
    P = ROOT / "projects" / pid
    out = []
    for f in sorted(P.rglob("*")):
        if not f.is_file() or f.name == ".DS_Store":
            continue
        rel = f.relative_to(P); top = rel.parts[0]
        if top in DROP:
            continue
        if top == "work" and not (len(rel.parts) > 2 and rel.parts[1].startswith("pres")):
            continue                                   # work/: only the keyed teacher frames
        if top == "flow" and not ((len(rel.parts) == 2 and f.suffix == ".mp4") or rel.parts[1] == "frames"):
            continue                                   # flow/: clips (their sound) + conformed frames
        out.append(f)
    out.append(ROOT / "tools" / "pyq_finish.py")       # imported by render/append_end.py
    return out


def write_tar(files, fobj):
    with tarfile.open(fileobj=fobj, mode="w|", format=tarfile.PAX_FORMAT, dereference=True) as t:
        for f in files:
            t.add(f, arcname=str(f.relative_to(ROOT)), recursive=False)


class Count:
    n = 0
    def write(self, b): self.n += len(b); return len(b)


def upload(upload_url, files, size, token):
    """Stream the tar into the release asset: tarfile writes into a pipe, this thread sends what comes out."""
    r, w = os.pipe()
    def produce():
        with os.fdopen(w, "wb", buffering=1 << 20) as wf:
            write_tar(files, wf)
    threading.Thread(target=produce, daemon=True).start()
    u = urllib.parse.urlparse(upload_url.split("{")[0] + "?name=bundle.tar")
    c = http.client.HTTPSConnection(u.netloc, timeout=900)
    c.putrequest("POST", f"{u.path}?{u.query}")
    for k, v in {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/x-tar", "Content-Length": str(size)}.items():
        c.putheader(k, v)
    c.endheaders()
    sent, t0, last = 0, time.time(), 0
    with os.fdopen(r, "rb") as rf:
        while chunk := rf.read(1 << 20):
            c.send(chunk); sent += len(chunk)
            if time.time() - last > 10:
                last = time.time(); el = last - t0
                print(f"  upload {sent / 1e6:.0f}/{size / 1e6:.0f} MB, {sent / 1e6 / max(el, .1):.1f} MB/s", flush=True)
    resp = c.getresponse(); body = resp.read()
    if resp.status >= 300 or sent != size:
        raise SystemExit(f"upload failed: HTTP {resp.status}, sent {sent} of {size}: {body[:300]!r}")
    return time.time() - t0


def find_run(tag, since):
    for _ in range(40):
        runs = json.loads(gh("run", "list", "-R", REPO, "-w", "render.yml", "-L", "20",
                             "--json", "databaseId,displayTitle,createdAt"))
        for r in runs:
            if r["displayTitle"] == f"render {tag}":
                return r["databaseId"]
        time.sleep(3)
    raise SystemExit("workflow run did not appear")


def ts(s):
    return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) if s else None


def watch(run):
    seen = None
    while True:
        jobs = json.loads(gh("api", f"repos/{REPO}/actions/runs/{run}/jobs?per_page=50"))["jobs"]
        st = json.loads(gh("run", "view", str(run), "-R", REPO, "--json", "status,conclusion"))
        line = " · ".join(f"{j['name'].replace('render ', 'slice ')}: {j['conclusion'] or j['status']}" for j in jobs)
        if line != seen:
            print(time.strftime("  %H:%M:%S ") + (line or st["status"]), flush=True); seen = line
        if st["status"] == "completed":
            return st["conclusion"], jobs
        time.sleep(15)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("render")
    r.add_argument("id"); r.add_argument("--part", default="1"); r.add_argument("--chunks", type=int, default=6)
    r.add_argument("--out", help="unpack final/ here instead of into the project")
    r.add_argument("--keep", action="store_true", help="keep the release (bundle + slices) online")
    a = ap.parse_args()

    P = ROOT / "projects" / a.id
    if not (P / "src" / "render.mjs").exists():
        raise SystemExit(f"no project at {P}")
    T = {"start": time.time()}
    files = bundle_files(a.id)
    cnt = Count(); write_tar(files, cnt); size = cnt.n
    print(f"{a.id} part {a.part}: {len(files)} files, {size / 1e6:.0f} MB to upload, {a.chunks} slices")

    tag = f"job-{a.id}-p{a.part}-{time.strftime('%Y%m%d-%H%M%S')}"
    rel = json.loads(gh("api", f"repos/{REPO}/releases", "-f", f"tag_name={tag}", "-f", f"name={tag}",
                        "-F", "prerelease=true", "-f", "body=reelcloud job (deleted after download)"))
    try:
        T["upload"] = upload(rel["upload_url"], files, size, gh("auth", "token").strip())
        print(f"  uploaded in {T['upload']:.0f} s")
        since = time.time()
        gh("workflow", "run", "render.yml", "-R", REPO, "-f", f"tag={tag}", "-f", f"project={a.id}",
           "-f", f"part={a.part}", "-f", f"chunks={json.dumps(list(range(a.chunks)))}")
        run = find_run(tag, since)
        print(f"  run https://github.com/{REPO}/actions/runs/{run}")
        concl, jobs = watch(run)
        T["cloud"] = time.time() - since
        if concl != "success":
            print(gh("run", "view", str(run), "-R", REPO, "--log-failed", check=False)[-4000:])
            raise SystemExit(f"cloud render {concl}")
        out = Path(a.out) if a.out else P
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        dl = subprocess.Popen(["gh", "release", "download", tag, "-R", REPO, "-p", "result.tar", "-O", "-"], stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", str(out)], stdin=dl.stdout, check=True); dl.wait()
        T["download"] = time.time() - t0
        T["total"] = time.time() - T["start"]
        rows = [(j["name"], ts(j["completed_at"]) - ts(j["started_at"])) for j in jobs if j["started_at"] and j["completed_at"]]
        bill = sum(-(-s // 60) for _, s in rows)
        print("\n| step | seconds |\n|---|---|")
        print(f"| upload ({size / 1e6:.0f} MB) | {T['upload']:.0f} |")
        print(f"| cloud (queue + {a.chunks} slices + join) | {T['cloud']:.0f} |")
        for n, s in rows:
            print(f"|   {n} | {s:.0f} |")
        print(f"| download | {T['download']:.0f} |\n| **total** | **{T['total']:.0f}** |")
        print(f"Actions minutes used (rounded up per job): {bill:.0f}")
        (out / "final").mkdir(exist_ok=True)
        (out / "final" / "cloud_timing.json").write_text(json.dumps({"tag": tag, "run": run, **T, "jobs": rows, "billable_min": bill}, indent=1))
        print(f"final/ -> {out / 'final'}")
    finally:
        if not a.keep:
            gh("release", "delete", tag, "-R", REPO, "--cleanup-tag", "-y", check=False)


if __name__ == "__main__":
    main()
