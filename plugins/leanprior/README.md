# leanprior for Claude Code

Checks whether a theorem has already been formalised in Lean 4 before you spend time proving it. It searches theorem
names and docstrings across more than 2,200 public Lean projects, not only Mathlib.

## Install

```
/plugin install leanprior --marketplace Not-Faizyab/leanprior
```

It needs Python 3.9 or later, available as `python3`, and nothing else.

## What it adds

- **`find_formalization`**, a tool that looks up a theorem by its usual name.
- **`check-prior-formalization`**, a skill that tells Claude when to look and how to report what it finds.

## Examples

- "Has the Skolem–Noether theorem been proved in Lean?"
- "Before we formalise Baranyai's theorem, check whether someone already has."
- "Find existing Lean proofs of Frucht's theorem and compare their statements."

## What it runs and fetches

Claude Code starts `leanprior.py`, a single Python file in this folder that uses only the standard library. It
downloads public index files from `https://not-faizyab.github.io/leanprior/` over HTTPS and sends no other requests.
It writes nothing to disk and needs no account or key. See the [privacy statement](https://github.com/Not-Faizyab/leanprior/blob/main/PRIVACY.md).

## Limits

Nothing is compiled. A result can be a special case, a different theorem with the same name, or a proof that no longer
builds, so read the statement before relying on it. No result does not mean nobody has done it.

## Troubleshooting

- **The tool does not appear:** check that `python3 --version` prints 3.9 or later.
- **"Search failed":** check that you can open <https://not-faizyab.github.io/leanprior/>.
- **Anything else, including security problems:** [open an issue](https://github.com/Not-Faizyab/leanprior/issues).
