#!/usr/bin/env python3
"""Search public Lean 4 projects for theorems that have already been formalised.

Reads source text only: it never builds or runs the projects it indexes, so a hit is a
lead to open and check, not a guarantee that the proof compiles.
"""
import argparse, bisect, json, os, re, sqlite3, sys, tarfile, unicodedata

DECL = re.compile(
    r"^[ \t]*(?:@\[[^\]\n]*\][ \t]*)*(?:(?:public|private|protected|noncomputable|nonrec|unsafe|partial)[ \t]+)*"
    r"(theorem|lemma|def|abbrev|structure|class|inductive)[ \t]+([^\s:({\[⦃]+)", re.M)
SORRY = re.compile(r"\b(?:sorry|admit)\b")
STOP = {"the", "a", "an", "of", "and", "for", "on", "in", "s", "theorem", "theorems", "lemma"}


TOKEN = re.compile(r"""--[^\n]*|/-|'(?:\\.|[^\\'\n])'|"(?:\\.|[^"\\])*(?:"|\Z)""", re.S)
EDGE = re.compile(r"/-|-/")


def mask(text):
    """Blank comments and strings (same length). Returns (code, [(start, end, kind)])."""
    out, notes, i = [], [], 0
    while m := TOKEN.search(text, i):
        out.append(text[i:m.start()])
        j = m.end()
        if m[0] == "/-":
            depth = 1
            while depth and (e := EDGE.search(text, j)):
                depth += 1 if e[0] == "/-" else -1
                j = e.end()
            if depth:
                j = len(text)
            kind = {"-": "doc", "!": "module"}.get(text[m.end():m.end() + 1], "block")
            notes.append((m.start(), j, kind))
        out.append(re.sub(r"[^\n]", " ", text[m.start():j]))
        i = j
    out.append(text[i:])
    return "".join(out), notes


def clean(comment):
    return re.sub(r"\s+", " ", re.sub(r"^/-[-!]?|-/$", "", comment)).strip()


def parse(text):
    """Yield (kind, name, line, statement, doc, has_sorry) for each declaration and module doc."""
    code, notes = mask(text)
    breaks = [m.start() for m in re.finditer("\n", text)]
    line_of = lambda pos: bisect.bisect_left(breaks, pos) + 1
    for a, b, kind in notes:
        if kind == "module":
            yield "module", "", line_of(a), "", clean(text[a:b])[:2000], False
    docs = {b: clean(text[a:b]) for a, b, kind in notes if kind == "doc"}
    ends = sorted(docs)
    found = list(DECL.finditer(code))
    for k, m in enumerate(found):
        stop = found[k + 1].start() if k + 1 < len(found) else len(code)
        body = code[m.start():stop]
        cut = re.search(r":=|\bwhere\b|\n[ \t]*\|", body)
        stmt = re.sub(r"\s+", " ", body[:cut.start()] if cut else body).strip()[:600]
        doc = ""
        at = bisect.bisect_right(ends, m.start())
        prev = ends[at - 1:at]
        # The comment must come after the previous declaration; this also keeps huge files linear.
        if prev and (k == 0 or prev[0] > found[k - 1].start()):
            between = re.sub(r"@\[[^\]]*\]|\b(?:omit|open|set_option|variable)\b[^\n]*", "", code[prev[0]:m.start()])
            if not between.strip():
                doc = docs[prev[0]][:1000]
        yield (m[1], m[2], line_of(m.start(2)), stmt, doc, bool(SORRY.search(body)))


def connect(path):
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS repo(name TEXT PRIMARY KEY, ref TEXT, stars INT);
      CREATE TABLE IF NOT EXISTS seen(hash TEXT PRIMARY KEY);
      CREATE VIRTUAL TABLE IF NOT EXISTS decl USING fts5(
        name, words, doc, stmt, path, repo UNINDEXED, line UNINDEXED, kind UNINDEXED,
        sorry UNINDEXED, tokenize="unicode61 remove_diacritics 2");""")
    return db


def words(name):
    return re.sub(r"[._']+", " ", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name))


def files_of(src):
    """Yield (relative path, text) from a directory or a .tar.gz, without extracting it."""
    if os.path.isdir(src):
        for root, dirs, names in os.walk(src):
            dirs[:] = [d for d in dirs if d not in (".lake", ".git", "lake-packages", "build")]
            for f in names:
                full = os.path.join(root, f)
                if f.endswith(".lean") and not os.path.islink(full):
                    with open(full, encoding="utf-8", errors="replace") as fh:
                        yield os.path.relpath(full, src), fh.read()
        return
    with tarfile.open(src, "r|gz") as tar:
        for m in tar:
            rel = m.name.partition("/")[2]
            if m.isfile() and rel.endswith(".lean") and m.size < 4_000_000 \
                    and not re.search(r"(^|/)(\.lake|lake-packages)/", rel):
                yield rel, tar.extractfile(m).read().decode("utf-8", "replace")


def rows_of(job):
    import hashlib
    name, src = job
    out = []
    for path, text in files_of(src):
        digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:24]
        out.append((digest, path, list(parse(text))))
    return out


def add_repo(db, name, ref, stars, parsed):
    """Store one repository, skipping files already indexed from an earlier one."""
    db.execute("INSERT OR REPLACE INTO repo VALUES(?,?,?)", (name, ref, stars))
    count = 0
    for digest, path, rows in parsed:
        if db.execute("INSERT OR IGNORE INTO seen VALUES(?)", (digest,)).rowcount == 0:
            continue
        db.executemany("INSERT INTO decl VALUES(?,?,?,?,?,?,?,?,?)", [
            (n, words(n), d, s, path, name, line, k, int(bad)) for k, n, line, s, d, bad in rows])
        count += len(rows)
    return count


def query(text):
    toks = [t for t in re.findall(r"\w+", words(text)) if t.lower() not in STOP]
    return " AND ".join(f'"{t}"' for t in toks)


def fold(text):
    flat = unicodedata.normalize("NFKD", text)
    return " ".join(re.findall(r"\w+", "".join(c for c in flat if not unicodedata.combining(c)).lower()))


def states(title, doc):
    """True when a docstring opens by naming the result, as in "**Frucht's theorem.** Every ..."."""
    bold = re.match(r"\W*\*\*(.+?)\*\*", doc)
    head = fold(bold[1] if bold else re.split(r"[.:]\s", doc)[0][:80])
    name = re.sub(r"^the ", "", fold(title))
    return bool(name) and re.match(rf"(the |a |an )?(\w+ )?{re.escape(name)}\b", head) is not None


def is_private(stmt):
    return re.match(r"(@\[[^\]]*\] ?|\w+ )*?private\b", stmt.split(":")[0]) is not None


def search(db, text, limit=10):
    q = query(text)
    if not q:
        return []
    cur = db.execute("""SELECT d.name, d.doc, d.stmt, d.path, d.repo, d.line, d.kind, d.sorry, r.ref
        FROM decl d JOIN repo r ON r.name = d.repo WHERE decl MATCH ?
        ORDER BY bm25(decl, 6, 6, 4, 1, 3)
          + CASE d.kind WHEN 'theorem' THEN -3 WHEN 'lemma' THEN -2 WHEN 'module' THEN -2 ELSE 0 END
          + d.sorry * 4 LIMIT ?""", (q, max(200, limit)))
    keys = [c[0] for c in cur.description]
    hits = [dict(zip(keys, r)) for r in cur]
    hits.sort(key=lambda h: (h["sorry"], is_private(h["stmt"]), h["kind"] not in ("theorem", "lemma") or not states(text, h["doc"])))
    hits = hits[:limit]
    for h in hits:
        h["sorry"] = bool(h["sorry"])
        h["url"] = f"https://github.com/{h['repo']}/blob/{h.pop('ref')}/{h['path']}#L{h['line']}"
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(prog="leanprior", description=__doc__)
    ap.add_argument("--db", default=os.environ.get("LEANPRIOR_DB", "leanprior.db"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="look for an existing formalisation")
    s.add_argument("text", nargs="+"); s.add_argument("-n", type=int, default=10)
    s.add_argument("--json", action="store_true")
    a = sub.add_parser("add", help="index a local directory or .tar.gz")
    a.add_argument("repo", help="owner/name"); a.add_argument("source"); a.add_argument("--ref", default="HEAD")
    sub.add_parser("stats")
    o = ap.parse_args(argv)
    if o.cmd == "search" and not os.path.exists(o.db):
        ap.error(f"no index at {o.db}")
    db = connect(o.db)
    if o.cmd == "add":
        print(add_repo(db, o.repo, o.ref, 0, rows_of((o.repo, o.source))), "entries added"); db.commit()
    elif o.cmd == "stats":
        for t in ("repo", "seen", "decl"):
            print({"repo": "repositories", "seen": "distinct files", "decl": "entries"}[t],
                  db.execute(f"SELECT count(*) FROM {t}").fetchone()[0])
    else:
        hits = search(db, " ".join(o.text), o.n)
        if o.json:
            print(json.dumps(hits, ensure_ascii=False, indent=1))
        elif not hits:
            print("No match in this index. That is not proof that nobody has done it.")
        else:
            for h in hits:
                print(f"{h['repo']}: {h['kind']} {h['name']}" + ("  [contains sorry]" if h["sorry"] else ""))
                if h["doc"]: print("   ", h["doc"][:160])
                print("   ", h["url"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
