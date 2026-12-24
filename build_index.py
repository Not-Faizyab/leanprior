#!/usr/bin/env python3
"""Download repositories as source archives and index them. Nothing downloaded is executed."""
import json, os, signal, sys, tempfile, time, urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
import leanprior as L

LIMIT = 600_000_000  # compressed bytes per repository
SECONDS = 500       # download and parsing time per repository


def too_slow(*_):
    raise TimeoutError(f"took longer than {SECONDS} s")


def fetch(repo):
    signal.signal(signal.SIGALRM, too_slow)
    signal.alarm(SECONDS)
    try:
        return download(repo)
    except Exception as e:  # some errors cannot be passed between processes
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    finally:
        signal.alarm(0)


def download(repo):
    name, branch = repo["name"], repo["branch"]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "src.tar.gz")
        req = urllib.request.Request(f"https://codeload.github.com/{name}/tar.gz/refs/heads/{branch}",
                                     headers={"User-Agent": "lean-index"})
        with urllib.request.urlopen(req, timeout=40) as r, open(path, "wb") as f:
            size = 0
            while chunk := r.read(1 << 18):
                size += len(chunk)
                if size > LIMIT:
                    raise ValueError("archive too large")
                f.write(chunk)
        return L.rows_of((name, path))


def main(listing, out, seconds):
    repos = json.load(open(listing))
    db = L.connect(out)
    done = {r[0] for r in db.execute("SELECT name FROM repo")}
    todo = sorted((r for r in repos if r["name"] not in done), key=lambda r: not r.get("required"))
    start, ok, bad = time.time(), 0, []
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        jobs = {pool.submit(fetch, r): r for r in todo}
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
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1e9)
