#!/usr/bin/env python3
"""Add one page per well-known theorem to a built site, so that search engines can find the answers.

Usage: build_pages.py SITE_DIR 1000.yaml
The titles come from the 1000+ theorems project, as tracked in Mathlib's docs/1000.yaml.
"""
import collections, html, json, os, re, sys
import leanprior as L

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{about}">
<link rel="canonical" href="{url}">
<link rel="icon" href="../icon.svg" type="image/svg+xml">
<meta property="og:type" content="website">
<meta property="og:site_name" content="leanprior">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{about}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="https://not-faizyab.github.io/leanprior/card.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="A search box asking whether a theorem has been formalised in Lean">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="../style.css">
</head>
<body>
<main>
<p><a href="../">leanprior</a> / <a href="./">theorems</a></p>
<h1>{head}</h1>
{body}
<footer><p>Found automatically by name in the source text of public Lean 4 projects. Nothing is compiled,
and a result can be a special case, a simplified statement under a famous name, or a different theorem with the same name,
so read the statement first.
"Description checked" means that it was read, with AI help, and is about this theorem, possibly a special case or
one part of it. The other results have not been read. <a href="https://github.com/Not-Faizyab/leanprior/issues">Report a wrong match</a>.
Theorem titles come from the <a href="https://1000-plus.github.io/">1000+ theorems project</a>.</p></footer>
</main>
</body>
</html>
"""


GAP = """<p>These well-known theorems are on Mathlib's list without a Lean proof, and leanprior finds no result that
mentions them by name in {repos:,} public projects. They may be good candidates to formalise.</p>
<p><strong>This is not proof that nobody has done them.</strong> A proof can be private, very new, or written without the
theorem's name. Ask on the <a href="https://leanprover.zulipchat.com/">Lean Zulip chat</a> before you start. Some are
physics or economics results that would first need precise definitions.</p>
"""


def names_only(title):
    """The people in a title: "Kutta–Joukowski theorem" gives "Kutta Joukowski"."""
    found = [w for w in re.findall(r"[^\s–—-]+", title) if w[:1].isupper() and w.lower() not in ("theorem", "decomposition")]
    return " ".join(re.sub(r"['’]s?$", "", w) for w in found)


def gaps(site, listed):
    """Titles from no_result.txt that still have no Mathlib entry and no result mentioning the names."""
    with open(os.path.join(HERE, "no_result.txt"), encoding="utf-8") as f:
        checked = {line.split()[0] for line in f if line.strip() and not line.startswith("#")}
    for qid, title, decls in listed:
        if qid in checked and not decls:
            hits = site.search(names_only(title), 1)
            if not hits or site.note:  # a corrected spelling is a different name
                yield title


def entries(path):
    """Yield (id, title, Mathlib declarations) for each theorem in 1000.yaml."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for block in re.split(r"(?m)^(?=Q\w+:)", text)[1:]:
        title = re.search(r"(?m)^\s+title:\s*(.+)$", block)
        if title:
            decls = re.findall(r"(?m)^\s+decl:\s*(\S+)", block)
            many = re.search(r"(?m)^\s+decls:[ ]*\n((?:[ ]+-[ ]+\S+[ ]*\n)+)", block)
            if many:
                decls += re.findall(r"-\s+(\S+)", many[1])
            name = html.unescape(title[1].strip().strip("'\""))
            yield block.split(":")[0], name, decls


def slug(qid, title):
    plain = L.fold(title).encode("ascii", "ignore").decode()
    return "-".join(re.findall(r"[a-z0-9]+", plain.replace(" s ", "s "))[:9] + [qid.lower()])


def bare(title):
    return L.plain(re.sub(r"\s*\(.*?\)", "", title))


def choices(path=os.path.join(HERE, "page_choices.txt")):
    """Read page_choices.txt into {"only": {id: {(repo, name)}}, "not": {id: {(repo, name)}}, "none": {id}}."""
    out = {"only": {}, "not": {}, "none": set()}
    with open(path, encoding="utf-8") as f:
        for line in f:
            word = line.split("#")[0].split()
            if len(word) == 4 and word[0] in ("only", "not"):
                out[word[0]].setdefault(word[1], set()).add((word[2], word[3]))
            elif len(word) == 2 and word[0] == "none":
                out["none"].add(word[1])
            elif word:
                raise ValueError(f"cannot read this line of {path}: {line!r}")
    return out


def reviewed():
    """Read reviewed.txt into {theorem id: {(repository, declaration)}}."""
    out = {}
    with open(os.path.join(HERE, "reviewed.txt"), encoding="utf-8") as f:
        for line in f:
            word = line.split("#")[0].split()
            if len(word) == 3:
                out.setdefault(word[0], set()).add((word[1], word[2]))
    return out


def named(site, title, limit=20, only=None, skip=(), good=()):
    """Results whose docstring opens with the title: checked ones, then plain statements, at most four per project."""
    hits = [h for h in site.search(title, 10**6, reach=10**6)
            if h["kind"] != "module" and not h["sorry"] and L.states(title, h["doc"]) and (h["repo"], h["name"]) not in skip
            and (only is None or (h["repo"], h["name"]) in only)]
    hits.sort(key=lambda h: ((h["repo"], h["name"]) not in good, L.rank(title, h["doc"])))
    out, per = [], {}
    for h in hits:
        per[h["repo"]] = per.get(h["repo"], 0) + 1
        if per[h["repo"]] <= 4:
            out.append(h)
    return out[:limit]


def readable(doc):
    """Drop the Markdown marks that would show up as noise."""
    return re.sub(r"(^|\s)#+\s", r"\1", doc.replace("**", ""))


def main(root, listing):
    esc = html.escape
    site = L.Site("file://" + os.path.abspath(root))
    base, folder = L.SITE + "/theorems/", os.path.join(root, "theorems")
    os.makedirs(folder, exist_ok=True)
    made, chosen, read, listed = [], choices(), reviewed(), list(entries(listing))
    # A name used by two theorems on the list, or needing "(...)" to tell it apart, proves little by itself.
    names = collections.Counter(bare(t) for _, t, _ in listed)
    for qid, title, decls in listed:
        shared = "(" in title or names[bare(title)] > 1 or qid in chosen["none"]
        good = read.get(qid, set()) | chosen["only"].get(qid, set())
        hits = [] if shared else named(site, title, only=chosen["only"].get(qid), skip=chosen["not"].get(qid, ()), good=good)
        if not hits and not decls:
            continue
        file = slug(qid, title) + ".html"
        repos = sorted({h["repo"] for h in hits})
        body = ""
        if decls:
            body += "<h2>In Mathlib</h2>\n<ul>" + "".join(
                f'<li><a href="https://leanprover-community.github.io/mathlib4_docs/find/?pattern={esc(d)}#doc">{esc(d)}</a></li>'
                for d in decls) + "</ul>\n"
        if hits:
            body += "<h2>Results with this name in public projects</h2>\n<ul>" + "".join(
                f'<li><a href="{esc(h["url"])}">{esc(h["name"])}</a><p>{esc(readable(h["doc"]))}</p>'
                f'<div class="where">{esc(h["repo"])}{", description checked" if (h["repo"], h["name"]) in good else ""}</div></li>'
                for h in hits) + "</ul>\n"
        about = (f"{title} in Lean 4: " + (f"listed in Mathlib as {decls[0]}. " if decls else "")
                 + (f"{len(hits)} named result{'s' if len(hits) > 1 else ''} found in {', '.join(repos[:3])}." if hits else ""))
        with open(os.path.join(folder, file), "w", encoding="utf-8") as f:
            f.write(PAGE.format(title=esc(f"{title} in Lean 4 | leanprior"), about=esc(about.strip()),
                                url=base + file, head=esc(f"{title} in Lean"), body=body))
        made.append((title, file))
    made.sort(key=lambda m: L.fold(m[0]))
    missing = sorted(gaps(site, listed), key=L.fold)
    with open(os.path.join(folder, "not-found.html"), "w", encoding="utf-8") as f:
        f.write(PAGE.format(
            title="Theorems with no Lean 4 proof found | leanprior", url=base + "not-found.html", head="Well-known theorems not found in Lean",
            about=f"{len(missing)} well-known theorems for which leanprior finds no Lean 4 proof in public projects.",
            body=GAP.format(repos=len(site.get("meta.json")["repos"])) + "<ul class=\"names\">" + "".join(f"<li>{esc(t)}</li>" for t in missing) + "</ul>"))
    listing_html = "<p><a href=\"not-found.html\">Well-known theorems with no Lean proof found</a></p>\n<ul class=\"names\">" + "".join(f'<li><a href="{f}">{esc(t)}</a></li>' for t, f in made) + "</ul>"
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(PAGE.format(title="Well-known theorems in Lean 4 | leanprior", url=base, head="Well-known theorems in Lean",
                            about=f"Where {len(made)} well-known theorems appear in public Lean 4 projects.", body=listing_html))
    with open(os.path.join(root, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + "".join(f"<url><loc>{u}</loc></url>" for u in [L.SITE + "/", base, base + "not-found.html"] + [base + f for _, f in made]) + "</urlset>\n")
    print(len(made), "theorem pages,", len(missing), "theorems not found")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
