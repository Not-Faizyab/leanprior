---
name: check-prior-formalization
description: Check whether a named theorem already has a Lean 4 formalisation outside Mathlib. Use before starting to formalise a known theorem, or when asked whether a result has been proved in Lean.
---

1. Search the project's own dependencies first, Mathlib included.
2. Call `find_formalization` with the theorem's usual name. If nothing matches, try fewer words and any other names it goes by.
3. Open the most promising links and read the statements. A result can be a special case, a different theorem with the same name, or a proof that no longer compiles.
4. Tell the user what you found, with links, and how each statement differs from what they want. If you found nothing, say that the search covers named results in the indexed projects only.
