# leanprior

**Has this theorem already been formalised in Lean?**

`leanprior` searches public Lean 4 projects, not only Mathlib, by theorem name and docstring.

**Search online: https://not-faizyab.github.io/leanprior/**

```
$ python3 leanprior.py search "Amitsur-Levitzki theorem"
TauCetiProject/TauCeti: theorem genericMatrices_standardPolynomial
    **The generic Amitsur–Levitzki theorem.** The standard polynomial `S_{2n}` vanishes on ...
```

Python 3.9+, no dependencies. Add `--json` for scripts and AI agents.

## What a result means

A hit is a lead to open and read. `leanprior` reads source text and never builds a project, so it
cannot tell you that a proof compiles or that the statement is the one you want. It marks
declarations that contain `sorry` themselves, but not ones that rely on an unfinished lemma.
No hit means only that nothing in the index matched.

## Build an index

```
python3 find_repos.py repos.json                     # find public Lean repositories
python3 build_index.py repos.json leanprior.db       # download and index them
python3 leanprior.py add owner/name path/to/project  # add a local project
python3 leanprior.py stats
```

To have a project indexed, add it to `include.txt`; to have yours left out, add it to `exclude.txt`.
Identical files are indexed once. Downloaded code is read, never run.

## Build the search site

```
python3 build_site.py public leanprior.db
```

The result is plain files with no server and no third-party scripts, so any static host works.
It holds named results and module introductions only; the local index holds every declaration.

## Tests

```
python3 -m unittest tests/test_leanprior.py
```

## Licence

The code is MIT licensed. Search results show short excerpts of docstrings, which belong to their
authors, with a link to each source.
