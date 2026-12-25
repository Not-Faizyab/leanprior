#!/usr/bin/env python3
"""Turn an index into a static search site: plain files, no server, no third-party scripts.

Layout: t/<shard>.json maps a word to entry ids; e/<block>.json holds the entries themselves.
Only named results and module introductions are included, which keeps the site small.

Usage: build_site.py OUTPUT_DIR INDEX.db [MORE.db ...]
"""
import collections, datetime, json, os, re, shutil, sys
import leanprior as L

SHARDS, BLOCK, HEAD = 4096, 128, L.HEAD
BUDGET = 800_000_000  # GitHub Pages allows 1 GB, and the site must be able to grow between checks
HERE = os.path.dirname(os.path.abspath(__file__))


def shorten(text, size):
    return text if len(text) <= size else text[:size].rsplit(" ", 1)[0] + " …"


def weight(rows):
    """Estimated size of the finished site in bytes: the entries, plus a third for the word index."""
    return round(1.33 * sum(len(r[0].encode()) + len(r[1].encode()) + len(r[2].encode()) + 28 for r in rows))


def fit(rows, budget=BUDGET):
    """Shorten excerpts until the site fits its host, results without a bold name first. Never drops a result."""
    for minor, size in ((True, 110), (True, 80), (False, 130), (False, 100), (False, 70)):
        if weight(rows) <= budget:
            break
        for r in rows:
            if not minor or "**" not in r[1]:
                r[1] = shorten(r[1], size)
        print(f"over the size budget: {'minor' if minor else 'all'} excerpts cut to {size} characters")
    return rows


def main(dbfiles, out):
    if os.path.isdir(out) and not os.path.exists(os.path.join(out, "meta.json")):
        sys.exit(f"{out} exists and is not a leanprior site; refusing to replace it")
    repos, rows, seen = [], [], set()
    for f in dbfiles:
        db = L.connect(f)
        rid = {}
        for r in db.execute("SELECT name, ref, stars FROM repo ORDER BY name"):
            rid[r[0]] = len(repos); repos.append(r)
        for name, doc, path, repo, line, kind, bad, stmt in db.execute(
                "SELECT name, doc, path, repo, line, kind, sorry, stmt FROM decl "
                "WHERE kind IN ('theorem','lemma','module') AND doc != ''"):
            if not L.wanted(kind, doc, stmt):
                continue
            size = 120 if kind == "module" else HEAD  # file introductions need only their title
            head = shorten(doc, size)
            key = hash((name, head, os.path.basename(path)))
            if key not in seen:
                seen.add(key)
                rows.append([name, head, path, rid[repo], line, kind[0], bad])
    # Best entries first, because a search looks at only the first few hundred matches. Entries with the same
    # name sit next to each other, so that a search for a theorem needs only one or two files.
    def order(r):
        bold = re.match(r"\W*\*\*(.+?)\*\*", r[1])
        return (r[6], r[5] == "m", not bold, L.plain(L.title_of(r[1]) or (bold and bold[1]) or ""), -repos[r[3]][2])
    rows.sort(key=order)
    fit(rows)
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(os.path.join(HERE, "site"), out)
    os.makedirs(f"{out}/t"); os.makedirs(f"{out}/e")
    index = [{} for _ in range(SHARDS)]
    for n, r in enumerate(rows):
        for t in L.entry_tokens(r[0], r[1], r[2]) | (L.title_keys(r[1]) if r[5] != "m" else set()):
            index[L.shard(t, SHARDS)].setdefault(t, []).append(n)
    # Names seen in theorem titles, with counts, for correcting misspelled searches.
    names = collections.Counter(t for r in rows if r[5] != "m" for t in L.tokens(L.title_of(r[1]) or "") if len(t) > 3)
    write(f"{out}/names.json", {w: n for w, n in names.most_common(20000) if n > 1 and w.isalpha()})
    for i in range(0, len(rows), BLOCK):
        write(f"{out}/e/{i // BLOCK}.json", rows[i:i + BLOCK])
    for i, words in enumerate(index):
        write(f"{out}/t/{i}.json", {w: [ids[0]] + [b - a for a, b in zip(ids, ids[1:])] for w, ids in words.items()})
    write(f"{out}/meta.json", {"repos": repos, "entries": len(rows), "shards": SHARDS, "block": BLOCK,
                               "built": datetime.date.today().isoformat()})
    print(len(rows), "entries from", len(repos), "repositories")


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[2:], sys.argv[1])
