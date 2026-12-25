#!/usr/bin/env python3
"""List public Lean repositories to index: the most starred, the recently updated, and those about one theorem.

Usage: find_repos.py OUTPUT.json [DAYS]    Set GITHUB_TOKEN for a higher rate limit.
"""
import datetime, json, os, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def ask(query, page=1, tries=3, language="language:Lean"):
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": f"{language} fork:false {query}".strip(), "sort": "stars", "per_page": 100, "page": page})
    head = {"User-Agent": "leanprior"}
    if os.environ.get("GITHUB_TOKEN"):
        head["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    for left in reversed(range(tries)):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=30) as r:
                return json.load(r)["items"]
        except urllib.error.HTTPError as e:
            if e.code == 422 and query.startswith("repo:"):
                print("not found, skipped:", query[5:])
                return []
            if e.code not in (403, 429, 500, 502, 503, 504) or not left:
                raise
            time.sleep(61)
        except (urllib.error.URLError, TimeoutError):
            if not left:
                raise
            time.sleep(10)


def main(out, days=14):
    with open(os.path.join(HERE, "exclude.txt")) as f:
        skip = {l.strip().lower() for l in f if l.strip() and not l.startswith("#")}
    with open(os.path.join(HERE, "include.txt")) as f:
        keep = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    today, found = datetime.date.today(), {}

    def add(r):
        if r["full_name"].lower() not in skip:
            found[r["full_name"]] = {"name": r["full_name"], "branch": r["default_branch"], "stars": r["stargazers_count"]}

    jobs = [("stars:>0", p) for p in range(1, 11)]
    # Projects devoted to one result are often new and unstarred, and are the ones people overlook.
    jobs += [("theorem in:name", p) for p in range(1, 7)] + [("theorem in:description", p) for p in range(1, 11)]
    jobs += [("conjecture in:name", p) for p in range(1, 9)] + [("formalization in:name", p) for p in range(1, 8)]
    jobs += [("lemma in:name", p) for p in range(1, 3)] + [(f"user:{u}", p) for u in ("TuriMath", "jpbald93") for p in (1, 2)]
    jobs += [(f"stars:<6 size:200..20000 pushed:{today - datetime.timedelta(d)}", 1) for d in range(1, days + 1)]
    jobs += [("user:google-deepmind formal-papers in:name", 1)]  # research papers, filed by arXiv number
    jobs += [(f"repo:{k}", 1) for k in keep]
    for query, page in jobs:
        for r in ask(query, page):
            add(r)
    # GitHub sometimes labels a Lean project by its scripts, so also look at what projects say about themselves.
    for query, pages in (("theorem lean 4 in:name,description", 5), ("machine-checked lean in:description", 3), ("user:TuriMath", 2)):
        for page in range(1, pages + 1):
            for r in ask(query, page, language="-language:Lean"):
                add(r)
    for k in keep:
        if k in found:
            found[k]["required"] = True
    with open(out, "w") as f:
        json.dump(list(found.values()), f, indent=0)
    print(len(found), "repositories")


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:]))
