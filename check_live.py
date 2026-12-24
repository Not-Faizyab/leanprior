#!/usr/bin/env python3
"""Fail if the published site is missing results that it must have. Run after deploying."""
import sys, time
import leanprior as L

MUST = [("Amitsur-Levitzki theorem", "TauCetiProject/TauCeti"), ("Frucht's theorem", "TauCetiProject/TauCeti"),
        ("Baranyai's theorem", "jpbald93/baranyai")]


def problems(url):
    site = L.Site(url)
    for query, repo in MUST:
        if repo not in {h["repo"] for h in site.search(query, 30)}:
            yield f"{query}: nothing from {repo}"


if __name__ == "__main__":
    for left in reversed(range(10)):  # the content network can take a few minutes to update
        try:
            bad = list(problems(L.SITE))
        except (OSError, KeyError, IndexError) as e:
            bad = [repr(e)]
        if not bad or not left:
            break
        time.sleep(45)
    print("\n".join(bad) or "live site is complete")
    sys.exit(bool(bad))
