#!/usr/bin/env python3
"""List theorems marked as missing in Mathlib's docs/1000.yaml that have a named lead in the index.

A lead is a sorry-free theorem or lemma outside Mathlib whose docstring opens with the title. Leads still need a person to confirm that the statement is the right one.
"""
import re, sys
import leanprior as L


def missing(path):
    text = open(path, encoding="utf-8").read()
    for block in re.split(r"(?m)^(?=Q\w+:)", text)[1:]:
        if not re.search(r"(?m)^\s+(decl|decls|url|statement):", block):
            m = re.search(r"title:\s*(.*)", block)
            if m:
                yield m[1].strip().strip("'\"").replace("&ndash;", "–")


def leads(db, title):
    toks = re.findall(r"\w+", title)
    if len([t for t in toks if t.lower() not in L.STOP]) < 1:
        return []
    return db.execute("""SELECT repo, name, path, line, doc, stmt FROM decl WHERE decl MATCH ? AND sorry = 0
        AND kind IN ('theorem', 'lemma') AND repo NOT LIKE '%mathlib%' ORDER BY rank LIMIT 200""",
        ('doc : "%s"' % " ".join(toks),)).fetchall()


if __name__ == "__main__":
    db = L.connect(sys.argv[2])
    every = sorted(set(missing(sys.argv[1])))
    # "Hurwitz's theorem (number theory)" shares its name with other results: a name match proves little.
    titles = [t for t in every if "(" not in t]
    strong, weak = [], []
    for t in titles:
        rows = leads(db, t)
        named = [r for r in rows if L.states(t, r[4]) and not L.is_private(r[5])]
        if named:
            strong.append((t, named[0], len({r[0] for r in named})))
        elif rows:
            weak.append(t)
    print(f"{len(every)} titles marked missing in Mathlib's list, {len(titles)} with an unshared name")
    print(f"{len(strong)} have a sorry-free theorem elsewhere whose docstring opens with that title")
    print(f"{len(weak)} more are only mentioned")
    for t, r, n in strong:
        print(f"{t}\t{n}\t{r[0]}\t{r[1]}\t{r[2]}#L{r[3]}\t{r[4][:200]}")
