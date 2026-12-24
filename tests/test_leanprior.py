import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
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
        self.assertFalse(L.states("Darboux's theorem", "`f` decreases: by Darboux's theorem it has a sign"))
        self.assertFalse(L.states("Zariski's main theorem", "**Quasi-affine schemes**, from Zariski's main theorem."))
    def test_private(self):
        self.assertTrue(L.is_private("private lemma x : True"))
        self.assertTrue(L.is_private("@[simp] public private theorem x : True"))
        self.assertFalse(L.is_private("theorem x (private_key : Nat) : True"))
if __name__ == "__main__": unittest.main()
