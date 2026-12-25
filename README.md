# leanprior

**Has this theorem already been formalised in Lean?**

Before you spend a weekend proving something in Lean 4, check whether someone has done it. `leanprior` searches the
theorem names and docstrings of more than 5,000 public Lean projects, not only Mathlib.

**[Search online](https://not-faizyab.github.io/leanprior/)** · [Browse well-known theorems](https://not-faizyab.github.io/leanprior/theorems/) ·
[Theorems not found in Lean](https://not-faizyab.github.io/leanprior/theorems/not-found.html)

<a href="https://not-faizyab.github.io/leanprior/?q=Baranyai%27s%20theorem"><picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/search-dark.png">
<img src="docs/search-light.png" width="700" alt="A search for Baranyai's theorem lists matching Lean results, each with its description and project">
</picture></a>

It started when a theorem that Mathlib's own list shows as missing turned out to be proved in another public project.
The web searches I tried first had not found it.

- Forgives missing apostrophes and misspellings: "mengers theorem" and "Hanh Banach" both work.
- Finds research papers formalised in [formal-papers](https://github.com/google-deepmind/formal-papers) by arXiv number.
- No account, API key or tracking. The index is set to rebuild every day.

## Use it from an AI agent

`leanprior` is a Model Context Protocol server, so an agent can check for existing work before it
starts a proof.

In Claude Code, install the plugin, which includes the search and a skill that says when to use it. It needs only Python 3.9+:

```
claude plugin marketplace add Not-Faizyab/leanprior
claude plugin install leanprior@leanprior
```

Or add only the server, using [uv](https://docs.astral.sh/uv/):

```
claude mcp add leanprior -- uvx --from git+https://github.com/Not-Faizyab/leanprior leanprior mcp
```

For other clients, use the command `uvx` with the arguments
`--from git+https://github.com/Not-Faizyab/leanprior leanprior mcp`.

In Claude Desktop, download [leanprior.mcpb](https://github.com/Not-Faizyab/leanprior/releases/latest/download/leanprior.mcpb) and open it. It needs Python 3.9 or newer on your computer.

## Use it from the command line

```
$ uvx --from git+https://github.com/Not-Faizyab/leanprior leanprior search "Amitsur-Levitzki theorem"
TauCetiProject/TauCeti: theorem genericMatrices_standardPolynomial
    **The generic Amitsur–Levitzki theorem.** The standard polynomial `S_{2n}` vanishes on ...
```

To check a whole project, point it at the folder. It lists the well-known results stated there that also exist elsewhere:

```
$ uvx --from git+https://github.com/Not-Faizyab/leanprior leanprior check path/to/project --repo owner/name
```

Python 3.9+, no dependencies. Searches use the published site unless you pass `--db` with a local
index. Add `--json` for scripts.

## What a result means

A hit is a lead to open and read. `leanprior` reads source text and never builds a project, so it
cannot tell you that a proof compiles or that the statement is the one you want. It marks
declarations that contain `sorry` themselves or carry the `megatheorem` tag, which
[formal-papers](https://github.com/google-deepmind/formal-papers) uses for results that rest on an assumed axiom.
It cannot see when a result relies on an unfinished lemma or an axiom elsewhere.
No hit means only that nothing in the index matched.

## Build a local index

```
python3 find_repos.py repos.json                     # find public Lean repositories
python3 build_index.py repos.json leanprior.db       # download and index them
python3 leanprior.py --db leanprior.db add owner/name path/to/project  # add a local project
python3 leanprior.py --db leanprior.db stats
```

To have a project indexed, add it to `include.txt`; to have yours left out, add it to `exclude.txt`.
Identical files are indexed once. Downloaded code is read, never run.

## Build the search site

```
python3 build_site.py public leanprior.db
python3 build_pages.py public 1000.yaml              # optional: a page per well-known theorem
```

The result is plain files with no server and no third-party scripts, so any static host works.
It holds named results and module introductions only; the local index holds every declaration.

## Tests

```
python3 -m unittest tests/test_leanprior.py
```

## Privacy

Your search text is not sent anywhere: searches download public index files from GitHub Pages. See [PRIVACY.md](PRIVACY.md).

## Licence

The code is MIT licensed. Search results show short excerpts of docstrings, which belong to their
authors, with a link to each source.

<!-- mcp-name: io.github.Not-Faizyab/leanprior -->
