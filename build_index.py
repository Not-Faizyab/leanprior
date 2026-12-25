#!/usr/bin/env python3
"""Download repositories as source archives and index them. Nothing downloaded is executed.

Usage: build_index.py REPOS.json INDEX.db [SECONDS] [--named-only] [--part=0/4]
--named-only keeps just what the search site shows, which needs far less memory and disk.
--part=I/N handles every Nth repository starting at I, so that several machines can share the work.
"""
import json, os, signal, sys, tempfile, time, urllib.error, urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
import leanprior as L

LIMIT = 700_000_000  # compressed bytes per repository
SECONDS = 900       # download and parsing time per repository


def too_slow(*_):
    raise TimeoutError(f"took longer than {SECONDS} s")


def fetch(repo, named_only=False):
    signal.signal(signal.SIGALRM, too_slow)
    signal.alarm(SECONDS)
    try:
        return download(repo, named_only)
    except Exception as e:  # some errors cannot be passed between processes
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    finally:
        signal.alarm(0)


def reach(request, tries=4):
    """Open a URL, trying again when the server is briefly unavailable."""
    for left in reversed(range(tries)):
        try:
            return urllib.request.urlopen(request, timeout=40)
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429 or not left:
                raise
        except (urllib.error.URLError, TimeoutError):
            if not left:
                raise
        time.sleep(5 * (tries - left))


def download(repo, named_only):
    name, branch = repo["name"], repo["branch"]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "src.tar.gz")
        req = urllib.request.Request(f"https://codeload.github.com/{name}/tar.gz/refs/heads/{branch}",
                                     headers={"User-Agent": "lean-index"})
        with reach(req) as r, open(path, "wb") as f:
            size = 0
            while chunk := r.read(1 << 18):
                size += len(chunk)
                if size > LIMIT:
                    raise ValueError("archive too large")
                f.write(chunk)
        return L.rows_of((name, path), named_only)


def main(listing, out, seconds, named_only=False, part="0/1"):
    with open(listing) as f:
        repos = json.load(f)
    which, parts = map(int, part.split("/"))
    repos = repos[which::parts]
    db = L.connect(out)
    done = {r[0] for r in db.execute("SELECT name FROM repo")}
    todo = sorted((r for r in repos if r["name"] not in done), key=lambda r: not r.get("required"))
    start, ok, bad = time.time(), 0, []
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        jobs = {pool.submit(fetch, r, named_only): r for r in todo}
        for j in as_completed(jobs):
            r = jobs[j]
            try:
                L.add_repo(db, r["name"], r["branch"], r["stars"], j.result()); ok += 1
            except Exception as e:
                bad.append((r["name"], repr(e)[:90]))
            if ok % 20 == 0:
                db.commit(); print(ok, len(bad), int(time.time() - start), flush=True)
            if time.time() - start > seconds:
                pool.shutdown(wait=False, cancel_futures=True); break
    db.commit()
    print("indexed", ok, "failed", len(bad))
    for name, why in bad:
        print("  failed:", name, why)
    have = {r[0] for r in db.execute("SELECT name FROM repo")}
    lost = [r["name"] for r in repos if r.get("required") and r["name"] not in have]
    if lost:
        sys.exit("required repositories are missing from the index: " + ", ".join(lost))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = dict(a[2:].partition("=")[::2] for a in sys.argv[1:] if a.startswith("--"))
    main(args[0], args[1], float(args[2]) if len(args) > 2 else 1e9, "named-only" in flags, flags.get("part", "0/1"))
