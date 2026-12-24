#!/usr/bin/env python3
"""Add one page per well-known theorem to a built site, so that search engines can find the answers.

Usage: build_pages.py SITE_DIR 1000.yaml
The titles come from the 1000+ theorems project, as tracked in Mathlib's docs/1000.yaml.
"""
import collections, html, json, os, re, sys
import leanprior as L

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{about}">
<link rel="canonical" href="{url}">
<link rel="stylesheet" href="../style.css">
</head>
<body>
<main>
<p><a href="../">leanprior</a> / <a href="./">theorems</a></p>
<h1>{head}</h1>
{body}
<footer><p>Found automatically by name in the source text of public Lean 4 projects. Nothing is compiled,
and a result can be a special case or a different theorem with the same name, so read the statement first.
In a check of 50 random pages by description, 31 first results were the theorem itself, 12 a special case or
part of it, 3 unclear and 4 a different result. <a href="https://github.com/Not-Faizyab/leanprior/issues">Report a wrong match</a>.
Theorem titles come from the <a href="https://1000-plus.github.io/">1000+ theorems project</a>.</p></footer>
</main>
</body>
</html>
"""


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
    return re.sub(r"^the ", "", L.fold(re.sub(r"\s*\(.*?\)", "", title)))


def exact(title, doc):
    """True when the docstring's heading is the theorem's name and nothing more."""
    bold = re.match(r"\W*\*\*(.+?)\*\*", doc)
    return bool(bold) and re.sub(r"^the ", "", L.fold(bold[1])) == bare(title)


def blocked(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "wrong_matches.txt")):
    """Read the (theorem id, repository, declaration) triples that a person found to be a different result."""
    with open(path, encoding="utf-8") as f:
        return {tuple(l.split("#")[0].split()) for l in f if l.split("#")[0].strip()}


def named(site, title, limit=20, skip=()):
    """Results whose docstring opens with the title, plain statements first, at most four per project."""
    hits = [h for h in site.search(title, 200)
            if h["kind"] != "module" and not h["sorry"] and L.states(title, h["doc"]) and (h["repo"], h["name"]) not in skip]
    hits.sort(key=lambda h: not exact(title, h["doc"]))
    out, per = [], {}
    for h in hits:
        per[h["repo"]] = per.get(h["repo"], 0) + 1
        if per[h["repo"]] <= 4:
            out.append(h)
    return out[:limit]


def main(root, listing):
    esc = html.escape
    site = L.Site("file://" + os.path.abspath(root))
    base, folder = L.SITE + "/theorems/", os.path.join(root, "theorems")
    os.makedirs(folder, exist_ok=True)
    made, wrong, listed = [], blocked(), list(entries(listing))
    # A name used by two theorems on the list, or needing "(...)" to tell it apart, proves little by itself.
    names = collections.Counter(bare(t) for _, t, _ in listed)
    for qid, title, decls in listed:
        shared = "(" in title or names[bare(title)] > 1
        hits = [] if shared else named(site, title, skip={w[1:] for w in wrong if w[0] == qid})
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
                f'<li><a href="{esc(h["url"])}">{esc(h["name"])}</a><p>{esc(re.sub(r"(^|\s)#+\s", r"\1", h["doc"].replace("**", "")))}</p>'
                f'<div class="where">{esc(h["repo"])}</div></li>' for h in hits) + "</ul>\n"
        about = (f"{title} in Lean 4: " + (f"listed in Mathlib as {decls[0]}. " if decls else "")
                 + (f"{len(hits)} named result{'s' if len(hits) > 1 else ''} found in {', '.join(repos[:3])}." if hits else ""))
        with open(os.path.join(folder, file), "w", encoding="utf-8") as f:
            f.write(PAGE.format(title=esc(f"{title} in Lean 4 | leanprior"), about=esc(about.strip()),
                                url=base + file, head=esc(f"{title} in Lean"), body=body))
        made.append((title, file))
    made.sort(key=lambda m: L.fold(m[0]))
    listing_html = "<ul class=\"names\">" + "".join(f'<li><a href="{f}">{esc(t)}</a></li>' for t, f in made) + "</ul>"
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(PAGE.format(title="Well-known theorems in Lean 4 | leanprior", url=base, head="Well-known theorems in Lean",
                            about=f"Where {len(made)} well-known theorems appear in public Lean 4 projects.", body=listing_html))
    with open(os.path.join(root, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + "".join(f"<url><loc>{u}</loc></url>" for u in [L.SITE + "/", base] + [base + f for _, f in made]) + "</urlset>\n")
    print(len(made), "theorem pages")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
