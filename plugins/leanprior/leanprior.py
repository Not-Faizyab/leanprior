#!/usr/bin/env python3
"""Search public Lean 4 projects for theorems that have already been formalised.

Reads source text only: it never builds or runs the projects it indexes, so a hit is a
lead to open and check, not a guarantee that the proof compiles.
"""
import argparse, bisect, json, os, re, sqlite3, sys, tarfile, unicodedata, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from itertools import accumulate

VERSION = "0.3.2"
SITE = "https://not-faizyab.github.io/leanprior"

DECL = re.compile(
    r"^[ \t]*(?:@\[[^\]\n]*\][ \t]*)*(?:(?:public|private|protected|noncomputable|nonrec|unsafe|partial)[ \t]+)*"
    r"(theorem|lemma|def|abbrev|structure|class|inductive)[ \t]+([^\s:({\[⦃]+)", re.M)
SORRY = re.compile(r"\b(?:sorry|admit)\b")
# Tag used by google-deepmind/formal-papers for results that rest on an assumed axiom.
ASSUMED = re.compile(r"@\[[^\]]*\bmegatheorem\w*")
ARXIV = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5})(?![\d.]\d)")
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
    """Yield (kind, name, line, statement, doc, unproved) for each declaration and module doc.

    A result counts as unproved when it contains sorry itself or is tagged as resting on an axiom.
    """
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
        tags = code[max(found[k - 1].end() if k else 0, m.start(1) - 300):m.start(1)].rpartition("\n\n")[2]
        yield (m[1], m[2].rstrip("."), line_of(m.start(2)), stmt, doc, bool(SORRY.search(body) or ASSUMED.search(tags)))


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
    old = new = False
    with tarfile.open(src, "r|gz") as tar:
        for m in tar:
            base = m.name.rpartition("/")[2]
            old, new = old or base == "leanpkg.toml", new or base in ("lean-toolchain", "lakefile.lean", "lakefile.toml")
            rel = m.name.partition("/")[2]
            if m.isfile() and rel.endswith(".lean") and m.size < 4_000_000 \
                    and not re.search(r"(^|/)(\.lake|lake-packages)/", rel):
                yield rel, tar.extractfile(m).read().decode("utf-8", "replace")
    if old and not new:
        raise ValueError("a Lean 3 project")


def rows_of(job, named_only=False):
    """Parse one source. With named_only, keep just the entries that the search site shows."""
    import hashlib
    name, src = job
    out = []
    for path, text in files_of(src):
        digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:24]
        rows = parse(text)
        if named_only:
            rows = [(k, n, line, "", d[:HEAD + 80], bad) for k, n, line, stmt, d, bad in rows
                    if d and k in ("theorem", "lemma", "module") and wanted(k, d, stmt)]
        out.append((digest, path, list(rows)))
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
    """Full-text query for all the words of text, taken whole ("McMillan") or split ("mulEquiv" as "mul Equiv")."""
    ways = [[t for t in re.findall(r"\w+", w) if t.lower() not in STOP] for w in dict.fromkeys((text, words(text)))]
    return " OR ".join("(" + " AND ".join(f'"{t}"' for t in way) + ")" for way in ways if way)


def fold(text):
    flat = unicodedata.normalize("NFKD", text)
    return " ".join(re.findall(r"\w+", "".join(c for c in flat if not unicodedata.combining(c)).lower()))


def plain(name):
    """Fold a theorem's name so that "Menger theorem" and "The Menger's theorem" agree."""
    return re.sub(r"^the ", "", re.sub(r"\bs (?=\w)", "", fold(name)))


def exact(title, doc):
    """True when a docstring's bold heading is the theorem's name and nothing more."""
    bold = re.match(r"\W*\*\*(.+?)\*\*", doc)
    return bool(bold) and plain(bold[1]) == plain(title)


def rank(title, doc):
    """How plainly a docstring states the theorem: 0 for "**Name.** ...", 1 for "**Name** in some form", 2 for
    "**Name (variant).**", 3 when the name does not open it."""
    if exact(title, doc):
        return 0 if re.match(r"\W*\*\*[^*]+?(?:[.:]\s*\*\*|\*\*\s*[.:])", doc) else 1
    return 2 if states(title, doc) else 3


def states(title, doc):
    """True when a docstring opens by naming the result, as in "**Frucht's theorem.** Every ..."."""
    bold = re.match(r"\W*\*\*(.+?)\*\*", doc)
    head = plain(bold[1] if bold else re.split(r"[.:]\s", doc)[0][:80])
    name = plain(title)
    return bool(name) and re.match(rf"(the |a |an )?((?!(?:by|using|from|via|see|cf|in|of|for|and|with) )\w+ )?{re.escape(name)}\b", head) is not None


def shard(word, count):
    """FNV-1a over UTF-8, reproduced in site/app.js."""
    h = 0x811C9DC5
    for b in word.encode():
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h % count


def tokens(text):
    return {t for t in fold(text).replace("_", " ").split() if t not in STOP and (len(t) > 1 or not t.isascii())}


HEAD = 170  # characters of a docstring shown on the site
NAMED = re.compile(r"\b[A-ZÀ-ŽŁŚŠ][\w'’–-]+(?:\s[\w'’–-]+){0,3}\s"
                   r"(?:[Tt]heorem|[Ll]emma|[Ii]nequality|[Cc]onjecture|[Ff]ormula|[Ii]dentity|[Cc]riterion|[Pp]rinciple|[Pp]roblem)\b")


def wanted(kind, doc, stmt):
    if kind == "module":  # a file introduction is worth showing only when its title names a result
        return doc.startswith("# ") and NAMED.search(doc[:120]) is not None
    return not is_private(stmt) and ("**" in doc[:HEAD] or NAMED.search(doc[:HEAD]) is not None)


def near(a, b, most):
    """Edit distance between two words, counting a swap of neighbours as one step, or most + 1 if larger."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    old, row = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        old2, old, row = old, row, [i]
        for j, y in enumerate(b, 1):
            best = min(old[j] + 1, row[j - 1] + 1, old[j - 1] + (x != y))
            if old2 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, old2[j - 2] + 1)
            row.append(best)
        if min(row) > most:
            return most + 1
    return row[-1]


def correct(word, vocabulary):
    """The commonest name that is closest to a misspelled word, or None. vocabulary maps names to counts."""
    most = 0 if len(word) < 4 else 1 if len(word) < 8 else 2
    # On a tie, swapped letters ("hanh" for "hahn") are likelier than a wrong one, then the commoner name wins.
    found = [(d, sorted(w) != sorted(word), -n, w) for w, n in vocabulary.items() if (d := near(word, w, most)) <= most]
    return min(found)[3] if found else None


class Site:
    """Search the published site, so that no local index is needed."""

    def __init__(self, url, keep=2000):
        self.url, self.cache, self.keep = url.rstrip("/"), {}, keep
        self.note = ""  # set when a search corrected a word

    def get(self, path):
        data = self.cache.get(path)  # threads share the cache, so never read back after storing
        if data is None:
            req = urllib.request.Request(f"{self.url}/{path}", headers={"User-Agent": "leanprior"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            if len(self.cache) >= self.keep:
                self.cache = {"meta.json": self.cache["meta.json"]} if "meta.json" in self.cache else {}
            self.cache[path] = data
        return data

    def names(self):
        try:
            return self.get("names.json")
        except OSError:
            return {}  # a site built before this file existed

    def match(self, text, want, ids_of, limit, reach):
        """Entry numbers for a query: those with exactly this name, then those with all of its words."""
        titled = ids_of("=" + plain(text))[:100]
        if len(titled) >= limit:
            return titled, titled
        return titled, titled + sorted(set.intersection(*(set(ids_of(t)) for t in want)) - set(titled))[:max(reach, limit)]

    def search(self, text, limit=10, reach=80):
        self.note, want = "", tokens(text)
        if not want:
            return []
        meta = self.get("meta.json")
        ids_of = lambda t: list(accumulate(self.get(f"t/{shard(t, meta['shards'])}.json").get(t, [])))
        titled, ids = self.match(text, want, ids_of, limit, reach)
        if not ids and tokens(words(text)) != want:  # a Lean name such as mulEquiv, rather than a person's such as McMillan
            text, want = words(text), tokens(words(text))
            titled, ids = self.match(text, want, ids_of, limit, reach)
        # Gentlest repair first: a missing apostrophe ("mengers"), then words that match nothing, then unknown names.
        trim = lambda t: t[:-1] if t.endswith("s") and ids_of(t[:-1]) else None
        for repair in (trim, lambda t: None if ids_of(t) else trim(t) or correct(t, self.names()),
                       lambda t: None if t in self.names() else trim(t) or correct(t, self.names())):
            # Someone else may have made the same slip, so a few matches do not prove that the spelling is right.
            if len(ids) >= (10 if repair is trim else 1):
                break
            fixed = {t: fix for t in want if (fix := repair(t))}
            if not fixed:
                continue
            other = " ".join(fixed.get(t, t) for t in fold(text).split())
            found = self.match(other, tokens(other), ids_of, limit, reach)
            if len(found[1]) > 5 * len(ids):
                (titled, ids), text, want = found, other, tokens(other)
                self.note = f"Showing results for: {text}"
                break
        blocks = sorted({i // meta["block"] for i in ids})
        with ThreadPoolExecutor(8) as pool:
            got = dict(zip(blocks, pool.map(lambda b: self.get(f"e/{b}.json"), blocks)))
        rows = [got[i // meta["block"]][i % meta["block"]] for i in ids]
        rows.sort(key=lambda r: (r[6], rank(text, r[1]), r[5] == "m", not want <= tokens(words(r[0]))))
        kinds, hits = {"t": "theorem", "l": "lemma", "m": "module"}, []
        for name, doc, path, repo, line, kind, bad in rows[:limit]:
            repo, ref, _ = meta["repos"][repo]
            hits.append({"name": name, "doc": doc, "path": path, "repo": repo, "line": line, "kind": kinds[kind],
                         "sorry": bool(bad), "url": link(repo, ref, path, line)})
        return hits


def entry_tokens(name, doc, path):
    """The words an entry can be found by: its name, its docstring and any arXiv number in its path."""
    return tokens(doc) | tokens(words(name)) | {t for n in ARXIV.findall(path) for t in tokens(n)}


def title_keys(doc):
    """Index keys for the name a docstring opens with: its whole bold heading, and any well-known name in it."""
    bold = re.match(r"\W*\*\*(.+?)\*\*", doc)
    return {"=" + plain(t) for t in (bold and bold[1], title_of(doc)) if t and 0 < len(plain(t).split()) <= 7}


def link(repo, ref, path, line):
    return f"https://github.com/{repo}/blob/{ref}/{urllib.parse.quote(path)}#L{line}"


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
    hits.sort(key=lambda h: (h["sorry"], is_private(h["stmt"]), h["kind"] not in ("theorem", "lemma"), rank(text, h["doc"])))
    hits = hits[:limit]
    for h in hits:
        h["sorry"] = bool(h["sorry"])
        h["url"] = link(h["repo"], h.pop("ref"), h["path"], h["line"])
    return hits


GENERIC = {"main", "key", "first", "second", "third", "general", "auxiliary", "helper", "basic", "fundamental",
           "strong", "weak", "local", "global", "final", "technical", "inequality", "identity", "formula", "criterion",
           "principle", "problem", "conjecture", "this", "corollary", "existence", "uniqueness", "product", "sum",
           "trace", "energy", "counting", "bridge", "uniform", "rank", "size", "upper", "lower", "bound", "exact",
           "scaling", "reduction", "recursion", "duality", "transfer", "stability", "convergence", "comparison"}

TOOL = {
    "name": "find_formalization",
    "title": "Find an existing Lean formalisation",
    "description": (
        "Check whether a named theorem has already been formalised in a public Lean 4 project, including "
        "projects outside Mathlib. Use this before starting to formalise a known result. Search by the "
        "theorem's usual name, such as 'Menger theorem' or 'Skolem Noether'. Every word must match, so try "
        "fewer words or another name if nothing is found. Results come from source text and are not compiled: "
        "open the link and read the statement before relying on one. No result does not prove absence."),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Theorem name or keywords, not a Lean type or a sentence"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 8}},
        "required": ["query"]},
    "annotations": {"title": "Find an existing Lean formalisation", "readOnlyHint": True,
                    "destructiveHint": False, "idempotentHint": True, "openWorldHint": True},
}


def report(hits, note=""):
    if not hits:
        return "No match in this index. That is not proof that nobody has done it."
    out = [note] if note else []
    for h in hits:
        out.append(f"{h['repo']}: {h['kind']} {h['name']}".rstrip() + ("  [not proved here: uses sorry or an assumed axiom]" if h["sorry"] else ""))
        if h["doc"]:
            out.append("    " + h["doc"][:220])
        out.append("    " + h["url"])
    return "\n".join(out)


def note_of(find):
    return getattr(getattr(find, "__self__", None), "note", "")


def answer(msg, find):
    """Reply to one Model Context Protocol message, or return None for a notification."""
    if not isinstance(msg, dict) or "id" not in msg:
        return None
    reply = {"jsonrpc": "2.0", "id": msg["id"]}
    method, params = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        known = ("2024-11-05", "2025-03-26", "2025-06-18")
        asked = params.get("protocolVersion")
        reply["result"] = {"protocolVersion": asked if asked in known else known[-1],
                           "capabilities": {"tools": {}}, "serverInfo": {"name": "leanprior", "version": VERSION}}
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": [TOOL]}
    elif method == "tools/call" and params.get("name") == TOOL["name"]:
        args = params.get("arguments") or {}
        try:
            text, bad = args["query"], False
            if not isinstance(text, str) or not tokens(words(text)):
                raise ValueError("query needs at least one distinctive word")
            hits = find(text, max(1, min(30, int(args.get("limit", 8)))))
            text = report(hits, note_of(find))
        except Exception as e:
            text, bad = f"Search failed: {e or type(e).__name__}", True
        reply["result"] = {"content": [{"type": "text", "text": text}], "isError": bad}
    else:
        reply["error"] = {"code": -32602 if method == "tools/call" else -32601, "message": "Unknown tool or method"}
    return reply


def title_of(doc):
    """The well-known name a docstring opens with, such as "Menger's theorem", or None."""
    bold = re.match(r"\W*\*\*(.+?)\*\*", doc)
    head = bold[1] if bold else re.split(r"[.:]\s", doc)[0][:80]
    m = NAMED.search(re.sub(r"^(?:The|A|An)\s+", "", head))
    return m[0] if m and m.start() == 0 and len(tokens(m[0]) - GENERIC) > 0 else None


def check(path, find, own=""):
    """Yield (file, line, name, title, hits elsewhere) for each well-known result a project states."""
    seen = set()
    for file, text in files_of(path):
        for kind, name, line, stmt, doc, bad in parse(text):
            title = title_of(doc) if kind in ("theorem", "lemma") else None
            if not title or fold(title) in seen:
                continue
            seen.add(fold(title))
            hits = [h for h in find(title, 30) if h["repo"].lower() != own.lower() and not h["sorry"]
                    and h["kind"] != "module" and states(title, h["doc"])]
            if hits:
                yield file, line, name, title, hits


def serve(find, lines, out):
    for line in lines:
        if not line.strip():
            continue
        try:
            reply = answer(json.loads(line), find)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        if reply:
            out.write(json.dumps(reply) + "\n")
            out.flush()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="leanprior", description=__doc__)
    ap.add_argument("--db", default=os.environ.get("LEANPRIOR_DB"),
                    help="use this local index instead of the published site")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="look for an existing formalisation")
    s.add_argument("text", nargs="+"); s.add_argument("-n", type=int, default=10)
    s.add_argument("--json", action="store_true")
    c = sub.add_parser("check", help="list well-known results in a Lean project that also exist elsewhere")
    c.add_argument("path"); c.add_argument("--repo", default="", help="its owner/name, to leave out of the results")
    sub.add_parser("mcp", help="serve the search to AI agents over the Model Context Protocol")
    a = sub.add_parser("add", help="add a local directory or .tar.gz to a local index")
    a.add_argument("repo", help="owner/name"); a.add_argument("source"); a.add_argument("--ref", default="HEAD")
    sub.add_parser("stats", help="describe a local index")
    o = ap.parse_args(argv)
    if o.cmd in ("add", "stats"):
        if not o.db:
            ap.error(f"{o.cmd} needs --db FILE")
        db = connect(o.db)
        if o.cmd == "add":
            print(add_repo(db, o.repo, o.ref, 0, rows_of((o.repo, o.source))), "entries added")
            db.commit()
        else:
            for t, label in (("repo", "repositories"), ("seen", "distinct files"), ("decl", "entries")):
                print(label, db.execute(f"SELECT count(*) FROM {t}").fetchone()[0])
        return 0
    if o.db:
        if not os.path.exists(o.db):
            ap.error(f"no index at {o.db}")
        db = connect(o.db)
        find = lambda text, n: search(db, text, n)
    else:
        find = Site(os.environ.get("LEANPRIOR_SITE", SITE)).search
    if o.cmd == "mcp":
        serve(find, sys.stdin, sys.stdout)
        return 0
    try:
        if o.cmd == "check":
            if not os.path.exists(o.path):
                ap.error(f"no such path: {o.path}")
            count = 0
            for file, line, name, title, hits in check(o.path, find, o.repo):
                count += 1
                print(f"{file}:{line}  {title} ({name})")
                for h in hits[:3]:
                    print(f"    {h['repo']}: {h['name']}  {h['url']}")
            print(f"{count} well-known results also have a match elsewhere. Read each statement: names can mislead.")
            return 0
        hits = find(" ".join(o.text), o.n)
    except OSError as e:
        print(f"leanprior: could not reach the search site ({e})", file=sys.stderr)
        return 2
    print(json.dumps(hits, ensure_ascii=False, indent=1) if o.json else report(hits, note_of(find)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
