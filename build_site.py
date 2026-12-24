#!/usr/bin/env python3
"""Turn an index into a static search site: plain files, no server, no third-party scripts.

Layout: t/<shard>.json maps a word to entry ids; e/<block>.json holds the entries themselves.
Only named results and module introductions are included, which keeps the site small.

Usage: build_site.py OUTPUT_DIR INDEX.db [MORE.db ...]
"""
import datetime, json, os, re, shutil, sys
import leanprior as L

SHARDS, BLOCK, HEAD = 4096, 128, 220
HERE = os.path.dirname(os.path.abspath(__file__))


def shard(word):
    """FNV-1a over UTF-8, reproduced in site/app.js."""
    h = 0x811C9DC5
    for b in word.encode():
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h % SHARDS


def tokens(text):
    return {t for t in L.fold(text).replace("_", " ").split() if t not in L.STOP and (len(t) > 1 or not t.isascii())}


NAMED = re.compile(r"\b[A-ZÀ-ŽŁŚŠ][\w'’–-]+(?:\s[\w'’–-]+){0,3}\s"
                   r"(?:[Tt]heorem|[Ll]emma|[Ii]nequality|[Cc]onjecture|[Ff]ormula|[Ii]dentity|[Cc]riterion|[Pp]rinciple|[Pp]roblem)\b")


def wanted(kind, doc, stmt):
    if kind == "module":
        return doc.startswith("# ")
    return not L.is_private(stmt) and ("**" in doc[:HEAD] or NAMED.search(doc[:HEAD]) is not None)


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
            if not wanted(kind, doc, stmt):
                continue
            head = doc if len(doc) <= HEAD else doc[:HEAD].rsplit(" ", 1)[0] + " …"
            key = hash((name, head, os.path.basename(path)))
            if key not in seen:
                seen.add(key)
                rows.append([name, head, path, rid[repo], line, kind[0], bad])
    # Best entries first: the page looks at only the first few hundred matches.
    rows.sort(key=lambda r: (r[6], r[5] == "m", not r[1].startswith("**"), "**" not in r[1], -repos[r[3]][2]))
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(os.path.join(HERE, "site"), out)
    os.makedirs(f"{out}/t"); os.makedirs(f"{out}/e")
    index = [{} for _ in range(SHARDS)]
    for n, r in enumerate(rows):
        for t in tokens(r[1]) | tokens(L.words(r[0])):
            index[shard(t)].setdefault(t, []).append(n)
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
