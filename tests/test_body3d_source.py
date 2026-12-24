"""Los archivos del cuerpo común: cuáles son, cómo se comprueban y que nunca entra nada de niños (sin red)."""
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from body3d import source as S  # noqa: E402


def sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Archivos(unittest.TestCase):
    GOOD = {"a/uno.target": b"# released as CC0 in 2020\n1 0 0 0\n", "b/malla.obj": b"v 0 0 0\n"}

    def install(self, sent, folder):
        rows = [(k, len(v), sha(v)) for k, v in self.GOOD.items()]
        with mock.patch.object(S, "files", lambda: rows):
            r = S.install(folder, get=lambda rel, size: sent[rel])
            return r, S.ready(folder), S.verify(folder)

    def test_the_list_is_the_authorised_one(self):
        f = S.files()
        self.assertEqual((len(f), sum(x[1] for x in f)), (453, 45119398))
        self.assertFalse([x[0] for x in f if S.CHILD.search(x[0]) or "-old" in x[0]])

    def test_same_list_as_the_decision(self):
        """D-303 cita la de `docs/`; el programa lee la de `assets/`."""
        with open(S.LIST, encoding="utf-8") as a, open(os.path.join(os.path.dirname(__file__), "..", "docs", "makehuman_archivos.tsv"), encoding="utf-8") as b:
            self.assertEqual(a.read(), b.read())

    def test_installs_what_matches(self):
        with tempfile.TemporaryDirectory() as d:
            r, ready, bad = self.install(self.GOOD, d)
            self.assertEqual((r["files"], r["bad"], ready, bad), (2, {}, True, {}))

    def test_sets_aside_what_does_not(self):
        changed = dict(self.GOOD, **{"b/malla.obj": b"v 9 9 9\n"})
        with tempfile.TemporaryDirectory() as d:
            r, ready, _bad = self.install(changed, d)
            self.assertIn("dañado", r["bad"]["b/malla.obj"])
            self.assertFalse(ready)
            self.assertFalse(os.path.exists(os.path.join(d, "b", "malla.obj")))
            self.assertTrue(os.path.exists(os.path.join(d, "apartados", "b", "malla.obj")))
        x = b"# CC BY\n1 0 0 0\n"
        self.assertIn("CC0", S.check("x.target", x, len(x), sha(x)))

    def test_never_children_nor_paths_outside(self):
        for rel in ("targets/macrodetails/universal-male-child-x.target", "../fuera.obj", "C:/x.obj"):
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "l.tsv")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(f"{rel}\t1\tabc\tx\n")
                with mock.patch.object(S, "LIST", p), self.assertRaises(S.SourceError):
                    S.files()


if __name__ == "__main__":
    unittest.main()
