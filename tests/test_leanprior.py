import io, json, os, pathlib, sys, tarfile, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_pages
import build_site
import leanprior as L

SRC = '''/-! # The Erdős–Example theorem -/
namespace Foo
/-- **Erdős–Example theorem**: says /- nested -/ things. -/
@[simp] public theorem erdos_example (n : ℕ) :
    n = n := by
  -- sorry, this comment is not a gap
  rfl
theorem unfinished : 1 = 1 := by sorry
/- theorem commentedOut : False := sorry -/
def c := '"'
def s := "theorem inString : x"
theorem last' : True := trivial
'''

class T(unittest.TestCase):
    def rows(self): return {r[1]: r for r in L.parse(SRC)}
    def test_names(self):
        self.assertEqual(set(self.rows()), {"", "erdos_example", "unfinished", "c", "s", "last'"})
    def test_sorry(self):
        r = self.rows()
        self.assertFalse(r["erdos_example"][5]); self.assertTrue(r["unfinished"][5]); self.assertFalse(r["last'"][5])
    def test_doc_and_line(self):
        r = self.rows()["erdos_example"]
        self.assertIn("Erdős–Example", r[4]); self.assertEqual(SRC.split("\n")[r[2] - 1].count("erdos_example"), 1)
        self.assertEqual(self.rows()["last'"][4], "")
    def test_search(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "A.lean"), "w", encoding="utf-8") as f:
                f.write(SRC)
            db = L.connect(":memory:")
            self.assertEqual(L.add_repo(db, "a/b", "main", 0, L.rows_of(("a/b", d))), 6)
            self.assertEqual(L.add_repo(db, "fork/b", "main", 0, L.rows_of(("fork/b", d))), 0)
            h = L.search(db, "Erdos-Example theorem")
            self.assertEqual(h[0]["name"], "erdos_example"); self.assertTrue(h[0]["url"].endswith("/A.lean#L4"))
            self.assertEqual(L.search(db, "nothing here"), []); self.assertEqual(L.search(db, '"the"'), [])
    def test_states(self):
        self.assertTrue(L.states("Erdos–Example theorem", "**Erdős–Example theorem.** All n."))
        self.assertTrue(L.states("Menger's theorem", "**Menger's theorem for paths.** x"))
        self.assertTrue(L.states("Menger theorem", "**The Menger's theorem for paths.** x"))
        self.assertTrue(L.exact("menger theorem", "**Menger's theorem.** x"))
        self.assertFalse(L.states("Chow's theorem", "By Chow's theorem, the two subspaces agree."))
        self.assertTrue(L.states("Kantorovich theorem", "**Newton Kantorovich theorem** (1)."))
        self.assertFalse(L.states("Darboux's theorem", "`f` decreases: by Darboux's theorem it has a sign"))
        self.assertFalse(L.states("Zariski's main theorem", "**Quasi-affine schemes**, from Zariski's main theorem."))
    def test_assumed_axioms(self):
        src = ("/-- **Big theorem.** -/\n@[megatheorem \"ref\"]\npublic theorem big : P :=\n  big_axiom\n\n"
               "@[megatheorem_corollary] theorem cor : Q := big.q\n\n@[simp] theorem fine : R := rfl\n"
               "/-- Cites the megatheorem `big`. -/\ntheorem alsoFine : S := rfl\n")
        self.assertEqual({r[1]: r[5] for r in L.parse(src)}, {"big": True, "cor": True, "fine": False, "alsoFine": False})

    def test_check(self):
        self.assertEqual(L.title_of("**The Menger theorem.** x"), "Menger theorem")
        self.assertIsNone(L.title_of("**Main theorem.** x")); self.assertIsNone(L.title_of("Auxiliary lemma. x"))
        self.assertIsNone(L.title_of("A step towards Menger's theorem."))
        hit = {"repo": "c/d", "name": "x", "kind": "theorem", "sorry": False, "doc": "**Erdős–Example theorem.**", "url": "u"}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "A.lean"), "w", encoding="utf-8") as f:
                f.write(SRC)
            found = list(L.check(d, lambda q, n: [hit, dict(hit, repo="A/B")], "a/b"))
        self.assertEqual([(f[2], f[3], len(f[4])) for f in found], [("erdos_example", "Erdős–Example theorem", 1)])

    def test_arxiv_number(self):
        got = L.entry_tokens("main", "Main theorem", "arxiv/2404.08843/Papers/arxiv_2404_08843/Main.lean")
        self.assertLessEqual(L.tokens("2404.08843"), got)

    def test_lean_3_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for marker, ok in (("leanpkg.toml", False), ("lean-toolchain", True)):
                path = os.path.join(d, marker + ".tar.gz")
                with tarfile.open(path, "w:gz") as tar:
                    for name, body in (("x/A.lean", b"theorem a : True := trivial"), ("x/" + marker, b"v")):
                        info = tarfile.TarInfo(name); info.size = len(body)
                        tar.addfile(info, io.BytesIO(body))
                if ok:
                    self.assertEqual(len(L.rows_of(("a/b", path))), 1)
                else:
                    self.assertRaises(ValueError, L.rows_of, ("a/b", path))

    def test_site_fits_its_host(self):
        make = lambda: [["n", ("**Name.** " if i % 2 else "") + "word " * 30, "p", 0, 1, "t", 0] for i in range(100)]
        full = build_site.weight(make())
        self.assertEqual(build_site.fit(make(), full), make())
        some = build_site.fit(make(), full * 0.9)
        self.assertEqual((len(some), some[1][1]), (100, make()[1][1]))
        self.assertLess(len(some[0][1]), len(make()[0][1]))
        self.assertLessEqual(build_site.weight(build_site.fit(make(), full * 0.7)), full * 0.7)

    def test_names_only(self):
        self.assertEqual([build_pages.names_only(x) for x in ("Kutta–Joukowski theorem", "Lester's theorem", "Lee Hwa Chung theorem")],
                         ["Kutta Joukowski", "Lester", "Lee Hwa Chung"])

    def test_inner_capitals(self):
        code = ("/-- **Kraft–McMillan theorem.** Codes. -/\ntheorem kraft : True := trivial\n"
                "/-- **Unit theorem.** Text. -/\ntheorem exists_mulEquiv : True := trivial\n")
        with tempfile.TemporaryDirectory() as d:
            src, db, out = os.path.join(d, "src"), os.path.join(d, "i.db"), os.path.join(d, "out")
            os.mkdir(src)
            with open(os.path.join(src, "A.lean"), "w", encoding="utf-8") as f:
                f.write(code)
            con = L.connect(db); L.add_repo(con, "a/b", "main", 0, L.rows_of(("a/b", src))); con.commit()
            build_site.main([db], out)
            for find in (L.Site(pathlib.Path(out).as_uri()).search, lambda q: L.search(con, q)):
                for typed, name in (("Kraft-McMillan", "kraft"), ("McMillan theorem", "kraft"), ("mcmillan", "kraft"),
                                    ("mulEquiv", "exists_mulEquiv"), ("exists_mulEquiv", "exists_mulEquiv")):
                    self.assertEqual([h["name"] for h in find(typed)], [name], typed)
            con.close()

    def test_exact_names_come_first(self):
        noise = "".join(f"/-- **Euler identity number {i}.** Text. -/\ntheorem noise{i} : True := trivial\n" for i in range(300))
        with tempfile.TemporaryDirectory() as d:
            src, db, out = os.path.join(d, "src"), os.path.join(d, "i.db"), os.path.join(d, "out")
            os.mkdir(src)
            with open(os.path.join(src, "A.lean"), "w", encoding="utf-8") as f:
                f.write(noise + "/-- **Euler's theorem** for graphs. -/\ntheorem wanted : True := trivial\n")
            con = L.connect(db); L.add_repo(con, "a/b", "main", 0, L.rows_of(("a/b", src))); con.commit(); con.close()
            build_site.main([db], out)
            for q in ("Euler theorem", "Euler's theorem", "the euler theorem"):
                self.assertEqual(L.Site(pathlib.Path(out).as_uri()).search(q)[0]["name"], "wanted", q)

    def test_plain_statements_rank_first(self):
        docs = ["Menger's cube.", "**Menger's theorem (edge form).** x", "**Menger's theorem** in digraph form: x",
                "**Menger's theorem.** x", "**Menger's theorem**: x"]
        self.assertEqual([L.rank("Menger theorem", d) for d in docs], [3, 2, 1, 0, 0])

    def test_shared_slips_are_still_repaired(self):
        code = "/-- **Mengers theorem.** x -/\ntheorem slip : True := trivial\n" + "".join(
            f"/-- **Menger's theorem.** Form {i}. -/\ntheorem good{i} : True := trivial\n" for i in range(12))
        with tempfile.TemporaryDirectory() as d:
            src, db, out = os.path.join(d, "src"), os.path.join(d, "i.db"), os.path.join(d, "out")
            os.mkdir(src)
            with open(os.path.join(src, "A.lean"), "w", encoding="utf-8") as f:
                f.write(code)
            con = L.connect(db); L.add_repo(con, "a/b", "main", 0, L.rows_of(("a/b", src))); con.commit(); con.close()
            build_site.main([db], out)
            site = L.Site(pathlib.Path(out).as_uri())
            self.assertEqual((len(site.search("mengers theorem", 30)), site.note), (12, "Showing results for: menger theorem"))
            self.assertEqual((len(site.search("Menger theorem", 30)), site.note), (12, ""))

    def test_spelling(self):
        self.assertEqual([L.near(*p, 2) for p in (("abc", "abc"), ("abc", "acb"), ("shroder", "schroder"), ("a", "bcde"))], [0, 1, 1, 3])
        names = {"schroder": 5, "baranyai": 2, "menger": 9, "hand": 99, "hahn": 7}
        self.assertEqual(L.correct("hanh", names), "hahn")
        self.assertEqual([L.correct(w, names) for w in ("shroeder", "baranyay", "mengre", "xyzzyx", "men")],
                         ["schroder", "baranyai", "menger", None, None])

    def test_page_rules(self):
        self.assertTrue(L.exact("Frucht's theorem", "**Frucht's theorem.** Every group"))
        self.assertFalse(L.exact("Frucht's theorem", "**Frucht's theorem (cubic version).** Every"))
        chosen = build_pages.choices()
        self.assertFalse(chosen["none"] & set(chosen["only"]))
        self.assertEqual([r[1] for r in L.parse("theorem foo.{u, v} (a : Type u) : a = a := rfl")], ["foo"])

    def test_private(self):
        self.assertTrue(L.is_private("private lemma x : True"))
        self.assertTrue(L.is_private("@[simp] public private theorem x : True"))
        self.assertFalse(L.is_private("theorem x (private_key : Nat) : True"))
    def test_site_client(self):
        with tempfile.TemporaryDirectory() as d:
            src, db, out = os.path.join(d, "src"), os.path.join(d, "i.db"), os.path.join(d, "out")
            os.mkdir(src)
            with open(os.path.join(src, "A.lean"), "w", encoding="utf-8") as f:
                f.write(SRC)
            con = L.connect(db); L.add_repo(con, "a/b", "main", 0, L.rows_of(("a/b", src))); con.commit(); con.close()
            build_site.main([db], out)
            listing = os.path.join(d, "1000.yaml")
            with open(listing, "w", encoding="utf-8") as f:
                f.write("Q1:\n  title: Erdős–Example theorem\n\nQ2:\n  title: Absent <b> theorem\n\n"
                        "Q3:\n  title: A & B theorem\n  decls:\n    - Foo.a\n    - Foo.b\n")
            build_pages.main(out, listing)
            pages = sorted(os.listdir(os.path.join(out, "theorems")))
            self.assertEqual(pages, ["a-b-theorem-q3.html", "erdos-example-theorem-q1.html", "index.html", "not-found.html"])
            with open(os.path.join(out, "theorems", pages[0]), encoding="utf-8") as f:
                body = f.read()
            self.assertIn("A &amp; B theorem", body); self.assertIn("Foo.b", body)
            self.assertIn('<meta property="og:title" content="A &amp; B theorem in Lean 4 | leanprior">', body)
            for f in ("card.png", "icon.svg"):  # named in every page's sharing preview
                self.assertTrue(os.path.exists(os.path.join(out, f)))
            slim = [r[1] for _, _, rows in L.rows_of(("a/b", src), True) for r in rows]
            self.assertEqual(slim, ["", "erdos_example"])
            hits = L.Site(pathlib.Path(out).as_uri()).search("erdos example")
            self.assertEqual(hits[0]["name"], "erdos_example")
            site = L.Site(pathlib.Path(out).as_uri())
            self.assertEqual(site.search("absent word"), [])
            for typed in ("Erdoss example", "erdoses example", "Examples theorem", "exmaple"):
                with open(os.path.join(out, "names.json"), "w") as f:
                    json.dump({"erdos": 3, "example": 2}, f)
                site = L.Site(pathlib.Path(out).as_uri())
                self.assertEqual([h["name"] for h in site.search(typed) if h["name"]][:1], ["erdos_example"] if typed != "erdoses example" else [], typed)
            self.assertIn("example", site.note)

    def test_mcp(self):
        def find(text, n):
            if text == "boom": raise OSError("offline")
            return []
        ask = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
               {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
               {"id": 3, "method": "tools/call", "params": {"name": "find_formalization", "arguments": {"query": "Menger"}}},
               {"id": 4, "method": "tools/call", "params": {"name": "find_formalization", "arguments": {"query": "boom"}}},
               {"id": 5, "method": "tools/call", "params": {"name": "find_formalization", "arguments": {}}},
               {"id": 6, "method": "nope"}]
        out = io.StringIO()
        L.serve(find, [json.dumps(a) + "\n" for a in ask] + ["not json\n"], out)
        got = {r["id"]: r for r in map(json.loads, out.getvalue().splitlines())}
        self.assertEqual(set(got), {1, 2, 3, 4, 5, 6, None})
        self.assertEqual(got[1]["result"]["protocolVersion"], "2025-03-26")
        self.assertFalse(got[3]["result"]["isError"]); self.assertTrue(got[4]["result"]["isError"])
        self.assertTrue(got[5]["result"]["isError"]); self.assertEqual(got[6]["error"]["code"], -32601)

    def test_plugin_copy_is_current(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        for f in ("leanprior.py", "LICENSE"):
            self.assertEqual((root / f).read_text(), (root / "plugins/leanprior" / f).read_text(), f"copy {f} into the plugin")

    def test_versions_agree(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        server = json.loads((root / "server.json").read_text())
        plugin = json.loads((root / "plugins/leanprior/.claude-plugin/plugin.json").read_text())
        self.assertIn(f'version = "{L.VERSION}"', (root / "pyproject.toml").read_text())
        bundle = json.loads((root / "bundle/manifest.json").read_text())
        self.assertEqual({server["version"], bundle["version"], plugin["version"]}, {L.VERSION})
        self.assertIn(f"/download/v{L.VERSION}/leanprior.mcpb", server["packages"][0]["identifier"])
        self.assertIn(f"<!-- mcp-name: {server['name']} -->", (root / "README.md").read_text())

if __name__ == "__main__": unittest.main()
