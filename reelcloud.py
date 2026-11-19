#!/usr/bin/env python3
"""reelcloud: run a reel's heavy steps on GitHub's machines (private repo RajvirGautam/reels-cloud), not on this laptop.

    python3 cloud/reelcloud.py push   <ID>                                upload what changed (early, in the background)
    python3 cloud/reelcloud.py key    <ID> [--part 1] [--slices 12] [--force] [--out DIR]
    python3 cloud/reelcloud.py render <ID> [--part 1] [--slices 12] [--out DIR]
    python3 cloud/reelcloud.py clean  <ID>                                delete the project's files online (after delivery)

The project lives online as bundles on the release proj-<ID>, one per group, named <group>-<content hash>.tar:
    static  src/node_modules, src/fonts, art/, assets/, audio/          code   everything else the page and scripts read
    frames  flow/frames/ (conformed clips)    clips  flow/*.mp4 (their sound)    inbox  the HeyGen voice + clip
    pres<N> work/pres<N>/ (the keyed teacher; a cloud keying run leaves it online as <group>-<hash>-sNN.tar slices)
push uploads only groups whose content changed, so after an early push a render uploads just the code (a few MB).
key: 12 machines key one slice each, the frames come back into work/pres<N>/.
render: 12 machines render one time slice each, one joins them + mix.py + append_end.py; final/<id>_part<N>_end.mp4 and
final/stems/ come back. Each run deletes its own files online after downloading; `clean` removes the project's bundles.
Needs `gh` logged in with the repo + workflow scopes.
"""
import argparse, fcntl, hashlib, http.client, json, os, re, shutil, subprocess, sys, tarfile, threading, time, urllib.parse
from contextlib import contextmanager
from pathlib import Path

ROOT = Path.home() / "arts-reels"
HERE = Path(__file__).resolve().parent
REPO = os.environ.get("REELCLOUD_REPO", "RajvirGautam/reels-cloud")
DROP = {"Output", "final", "Clip review", "Design frames", "HeyGen", "design", ".claude"}   # not read by key or render
GROUP_RE = r"(static|code|frames|clips|inbox|pres\d+)"


# ------------------------------------------------------------------ helpers
def gh(*a, check=True):
    r = subprocess.run(["gh", *a], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"gh {' '.join(a[:3])}: {r.stderr.strip()}")
    return r.stdout


def say(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def group_of(rel):
    parts, top = rel.parts, rel.parts[0]
    if top in DROP or rel.name == ".DS_Store":
        return None
    if top == "src" and len(parts) > 2 and parts[1] in ("node_modules", "fonts"):
        return "static"
    if top in ("art", "assets", "audio"):
        return "static"
    if top == "flow":
        if len(parts) > 2 and parts[1] == "frames":
            return "frames"
        return "clips" if len(parts) == 2 and rel.suffix == ".mp4" else None
    if top == "inbox":
        return "inbox"
    if top == "work":
        return parts[1] if len(parts) > 2 and re.fullmatch(r"pres\d+", parts[1]) else None
    return "code"


def groups(pid):
    P = ROOT / "projects" / pid
    out = {}
    for f in sorted(P.rglob("*")):
        if f.is_file():
            g = group_of(f.relative_to(P))
            if g:
                out.setdefault(g, []).append(f)
    out.setdefault("code", []).append(ROOT / "tools" / "pyq_finish.py")      # imported by render/append_end.py
    return out


CACHE = HERE / ".hashcache.json"


def ghash(g, files):
    """Content hash of a group (paths + bytes). Cached by (path, size, mtime) so a big unchanged group is not re-read."""
    files = sorted(files, key=lambda f: str(f.relative_to(ROOT)))
    fp = hashlib.sha1("".join(f"{f.relative_to(ROOT)}\t{f.stat().st_size}\t{f.stat().st_mtime_ns}\n" for f in files).encode()).hexdigest()
    try:
        cache = json.loads(CACHE.read_text())
    except Exception:
        cache = {}
    if cache.get(fp):
        return cache[fp]
    h = hashlib.sha1()
    for f in files:
        h.update(str(f.relative_to(ROOT)).encode() + b"\0")
        with open(f, "rb") as fh:
            while b := fh.read(1 << 20):
                h.update(b)
        h.update(b"\0")
    cache[fp] = h.hexdigest()[:12]
    CACHE.write_text(json.dumps(dict(list(cache.items())[-400:])))
    return cache[fp]


def write_tar(files, fobj):
    with tarfile.open(fileobj=fobj, mode="w|", format=tarfile.PAX_FORMAT, dereference=True) as t:
        for f in files:
            t.add(f, arcname=str(f.relative_to(ROOT)), recursive=False)


class Count:
    n = 0
    def write(self, b): self.n += len(b); return len(b)


def release(pid, create=True):
    tag = f"proj-{pid}"
    r = subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{tag}"], capture_output=True, text=True)
    if r.returncode == 0:
        return json.loads(r.stdout)
    if not create:
        return None
    return json.loads(gh("api", f"repos/{REPO}/releases", "-f", f"tag_name={tag}", "-f", f"name={tag}", "-F", "prerelease=true",
                         "-f", "body=reelcloud: this project's bundles (deleted by `reelcloud.py clean` after delivery)"))


def assets(rel):
    out = gh("api", "--paginate", f"repos/{REPO}/releases/{rel['id']}/assets?per_page=100", "--jq", ".[]")
    return [json.loads(l) for l in out.splitlines() if l.strip()]


def delete_asset(a):
    gh("api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{a['id']}", check=False)


def upload(rel, name, files):
    """Stream a tar of `files` into the release as `name`: tarfile writes into a pipe, this thread sends what comes out."""
    cnt = Count(); write_tar(files, cnt); size = cnt.n
    r, w = os.pipe()
    def produce():
        with os.fdopen(w, "wb", buffering=1 << 20) as wf:
            write_tar(files, wf)
    threading.Thread(target=produce, daemon=True).start()
    u = urllib.parse.urlparse(rel["upload_url"].split("{")[0] + "?" + urllib.parse.urlencode({"name": name}))
    c = http.client.HTTPSConnection(u.netloc, timeout=900)
    c.putrequest("POST", f"{u.path}?{u.query}")
    for k, v in {"Authorization": f"Bearer {gh('auth', 'token').strip()}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/x-tar", "Content-Length": str(size)}.items():
        c.putheader(k, v)
    c.endheaders()
    sent, t0, last = 0, time.time(), time.time()
    with os.fdopen(r, "rb") as rf:
        while chunk := rf.read(1 << 20):
            c.send(chunk); sent += len(chunk)
            if time.time() - last > 15:
                last = time.time()
                say(f"  {name}: {sent / 1e6:.0f}/{size / 1e6:.0f} MB, {sent / 1e6 / (last - t0):.1f} MB/s")
    resp = c.getresponse(); body = resp.read()
    if resp.status >= 300 or sent != size:
        raise SystemExit(f"upload {name} failed: HTTP {resp.status}, sent {sent} of {size}: {body[:300]!r}")
    return size, time.time() - t0


@contextmanager
def lock(pid):
    """One push at a time per project (a background push and a render's push would otherwise upload the same group twice)."""
    d = HERE / ".locks"; d.mkdir(exist_ok=True)
    with open(d / f"{pid}.lock", "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            say("waiting for another push of", pid); fcntl.flock(fh, fcntl.LOCK_EX)
        yield


# ------------------------------------------------------------------ push
def push(pid, only=None):
    """Upload every group whose content changed; replace (delete) its older bundles online. Returns (MB sent, seconds)."""
    with lock(pid):
        rel = release(pid); have = assets(rel)
        sent, t0 = 0, time.time()
        for g, files in groups(pid).items():
            if only and not re.fullmatch(only, g):
                continue
            h = ghash(g, files)
            mine = [a for a in have if re.fullmatch(rf"{g}-[0-9a-f]{{12}}(-s\d+)?\.tar", a["name"])]
            if any(a["name"].startswith(f"{g}-{h}") and a["state"] == "uploaded" for a in mine):
                say(f"  {g}: unchanged ({len(files)} files)")
                continue
            size, s = upload(rel, f"{g}-{h}.tar", files)
            sent += size
            say(f"  {g}: uploaded {size / 1e6:.1f} MB in {s:.0f} s")
            for a in mine:
                delete_asset(a)
        return sent / 1e6, time.time() - t0


# ------------------------------------------------------------------ workflow runs
def ts(s):
    return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) if s else None


def dispatch(wf, pid, part, job, slices):
    gh("workflow", "run", wf, "-R", REPO, "-f", f"project={pid}", "-f", f"part={part}", "-f", f"job={job}",
       "-f", f"slices={json.dumps(list(range(slices)))}")
    title = f"{wf.split('.')[0]} {job}"
    for _ in range(60):
        for r in json.loads(gh("run", "list", "-R", REPO, "-w", wf, "-L", "20", "--json", "databaseId,displayTitle")):
            if r["displayTitle"] == title:
                say(f"  run https://github.com/{REPO}/actions/runs/{r['databaseId']}")
                return r["databaseId"]
        time.sleep(3)
    raise SystemExit("workflow run did not appear")


def watch(run):
    seen = None
    while True:
        jobs = json.loads(gh("api", f"repos/{REPO}/actions/runs/{run}/jobs?per_page=50"))["jobs"]
        st = json.loads(gh("run", "view", str(run), "-R", REPO, "--json", "status,conclusion"))
        cnt = {}
        for j in jobs:
            k = j["conclusion"] or j["status"]; cnt[k] = cnt.get(k, 0) + 1
        line = ", ".join(f"{v} {k}" for k, v in sorted(cnt.items())) or st["status"]
        if line != seen:
            say(f"  jobs: {line}"); seen = line
        if st["status"] == "completed":
            if st["conclusion"] != "success":
                print(gh("run", "view", str(run), "-R", REPO, "--log-failed", check=False)[-4000:])
                raise SystemExit(f"cloud run {st['conclusion']}")
            return [(j["name"], ts(j["completed_at"]) - ts(j["started_at"])) for j in jobs if j["started_at"] and j["completed_at"]]
        time.sleep(15)


def fetch(rel, names, dest):
    """Download release assets straight into tar -x (no temp file). Waits while the disk could not take them + 600 MB to spare
    (the laptop's disk runs nearly full and a render on it needs room)."""
    dest.mkdir(parents=True, exist_ok=True)
    need = sum(x["size"] for x in assets(rel) if x["name"] in names) + 600e6
    while (free := shutil.disk_usage(dest).free) < need:
        say(f"  waiting for disk space: {free / 1e9:.2f} GB free, need {need / 1e9:.2f} GB"); time.sleep(60)
    t0 = time.time()
    for n in names:
        dl = subprocess.Popen(["gh", "release", "download", rel["tag_name"], "-R", REPO, "-p", n, "-O", "-"], stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", str(dest)], stdin=dl.stdout, check=True)
        if dl.wait():
            raise SystemExit(f"download {n} failed")
    return time.time() - t0


def report(T, rows, what):
    bill = sum(-(-s // 60) for _, s in rows)
    slow = max((s for n, s in rows if n.startswith(what)), default=0)
    print(f"\n| step | seconds |\n|---|---|")
    for k in ("push", "cloud", "download"):
        if k in T:
            print(f"| {k}{' (' + format(T['push_mb'], '.1f') + ' MB)' if k == 'push' else ''} | {T[k]:.0f} |")
    print(f"|   slowest {what} slice | {slow:.0f} |")
    for n, s in rows:
        if not n.startswith(what):
            print(f"|   {n} | {s:.0f} |")
    print(f"| **total** | **{T['total']:.0f}** |\nActions minutes used (rounded up per job): {bill:.0f}")
    return bill


def stamp():
    return time.strftime("%m%d-%H%M%S")


# ------------------------------------------------------------------ commands
def cmd_key(a):
    P = ROOT / "projects" / a.id
    pres = P / "work" / f"pres{a.part}"
    if not a.out and pres.exists() and any(pres.glob("*.webp")) and not a.force:
        raise SystemExit(f"{pres} already has frames (--force to key again and overwrite)")
    if not (P / "inbox" / f"part{a.part}.mp4").exists():
        raise SystemExit(f"no inbox/part{a.part}.mp4")
    T = {"start": time.time()}
    say(f"{a.id} part {a.part}: key on {a.slices} machines")
    T["push_mb"], T["push"] = push(a.id, only="inbox|code")
    job = f"k{a.part}-{stamp()}"
    t0 = time.time(); run = dispatch("key.yml", a.id, a.part, job, a.slices)
    rel = release(a.id)
    try:
        rows = watch(run); T["cloud"] = time.time() - t0
        names = sorted(x["name"] for x in assets(rel) if re.fullmatch(rf"{job}-key-s\d+\.tar", x["name"]))
        if len(names) != a.slices:
            raise SystemExit(f"{len(names)} of {a.slices} slices online")
        dest = Path(a.out) if a.out else ROOT
        T["download"] = fetch(rel, names, dest)
        kp = dest / "projects" / a.id / "work" / f"pres{a.part}" if a.out else pres
        meta = json.loads((kp / "meta.json").read_text()); n = len(list(kp.glob("*.webp")))
        say(f"  {n} frames in {kp} (meta count {meta['count']})")
        if n < meta["count"]:
            raise SystemExit("frames missing")
        if not a.out:                                          # keep them online as the pres<N> group: the render needs no upload
            g = f"pres{a.part}"; h = ghash(g, groups(a.id)[g])
            for x in assets(rel):
                if re.fullmatch(rf"{g}-[0-9a-f]{{12}}(-s\d+)?\.tar", x["name"]):
                    delete_asset(x)
            for x in assets(rel):
                m = re.fullmatch(rf"{job}-key-(s\d+)\.tar", x["name"])
                if m:
                    gh("api", "-X", "PATCH", f"repos/{REPO}/releases/assets/{x['id']}", "-f", f"name={g}-{h}-{m[1]}.tar")
            names = []
    finally:
        for x in assets(rel):
            if x["name"].startswith(job + "-"):
                delete_asset(x)
    T["total"] = time.time() - T["start"]
    report(T, rows, "key")


def cmd_render(a):
    P = ROOT / "projects" / a.id
    if not (P / "src" / "render.mjs").exists():
        raise SystemExit(f"no project at {P}")
    T = {"start": time.time()}
    say(f"{a.id} part {a.part}: render on {a.slices} machines")
    T["push_mb"], T["push"] = push(a.id)
    job = f"r{a.part}-{stamp()}"
    t0 = time.time(); run = dispatch("render.yml", a.id, a.part, job, a.slices)
    rel = release(a.id)
    try:
        rows = watch(run); T["cloud"] = time.time() - t0
        dest = Path(a.out) if a.out else P
        T["download"] = fetch(rel, [f"{job}-result.tar"], dest)
    finally:
        for x in assets(rel):
            if x["name"].startswith(job + "-"):
                delete_asset(x)
    T["total"] = time.time() - T["start"]
    bill = report(T, rows, "render")
    (dest / "final" / "cloud_timing.json").write_text(json.dumps({"job": job, "run": run, **T, "jobs": rows, "billable_min": bill}, indent=1))
    say(f"final/ -> {dest / 'final'}")


def cmd_push(a):
    mb, s = push(a.id)
    say(f"pushed {mb:.1f} MB in {s:.0f} s")


def cmd_clean(a):
    rel = release(a.id, create=False)
    if rel:
        gh("release", "delete", rel["tag_name"], "-R", REPO, "--cleanup-tag", "-y")
        say(f"deleted {rel['tag_name']}")
    else:
        say("nothing online for", a.id)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name in ("push", "clean"):
        sp.add_parser(name).add_argument("id")
    for name in ("key", "render"):
        p = sp.add_parser(name); p.add_argument("id"); p.add_argument("--part", default="1")
        p.add_argument("--slices", type=int, default=12); p.add_argument("--out", help="unpack here instead of into the project")
        if name == "key":
            p.add_argument("--force", action="store_true")
    a = ap.parse_args()
    {"push": cmd_push, "clean": cmd_clean, "key": cmd_key, "render": cmd_render}[a.cmd](a)


if __name__ == "__main__":
    main()
