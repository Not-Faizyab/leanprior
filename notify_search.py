#!/usr/bin/env python3
"""Tell IndexNow search engines (Bing and others) about pages that are new since the last deployment.

Usage: notify_search.py collect NEW_SITEMAP NEW_URLS.json    before deploying
       notify_search.py send NEW_URLS.json                   after deploying
"""
import json, re, sys, urllib.error, urllib.request
import leanprior as L

KEY = "7c1f0e5b9a3d4826b0e4d95f61c2a7e8"  # not a secret: IndexNow requires it to be published


def main(mode, *args):
    if mode == "collect":
        with open(args[0], encoding="utf-8") as f:
            new = re.findall(r"<loc>(.*?)</loc>", f.read())
        try:
            with urllib.request.urlopen(L.SITE + "/sitemap.xml", timeout=30) as r:
                old = set(re.findall(r"<loc>(.*?)</loc>", r.read().decode()))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            old = set()
        with open(args[1], "w") as f:
            json.dump([u for u in new if u not in old], f)
        return
    with open(args[0]) as f:
        urls = json.load(f)
    if not urls:
        print("no new pages")
        return
    body = json.dumps({"host": L.SITE.split("/")[2], "key": KEY, "keyLocation": f"{L.SITE}/{KEY}.txt",
                       "urlList": urls[:10000]}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", body, {"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("submitted", len(urls), "pages, status", r.status)


if __name__ == "__main__":
    main(*sys.argv[1:])
