"""D-436: la carpeta privada nunca se comparte y los datos de caras no salen nunca."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import private as PV  # noqa: E402
from storage import sync as SY  # noqa: E402

FOLDER = "application/vnd.google-apps.folder"


class Tree:
    def __init__(self):
        self.f = {"root": {"name": "Mi unidad", "parents": [], "mimeType": FOLDER}}

    def add(self, fid, name, parent, folder=True):
        self.f[fid] = {"id": fid, "name": name, "parents": [parent], "mimeType": FOLDER if folder else "x"}

    def metadata(self, fid):
        return self.f[fid]

    def children(self, parent, name=None):
        return [m for m in self.f.values() if parent in m.get("parents", []) and (name is None or m["name"] == name)]


class GuardTest(unittest.TestCase):
    def setUp(self):
        t = self.t = Tree()
        t.add("pf", "PhootFlow", "root")
        t.add("priv", "Privado", "pf")
        t.add("sp", "sports", "priv")
        t.add("doc", "proyecto.pfsports", "sp", False)
        t.add("ent", "Entregas", "pf")
        t.add("ses", "Boda Ana", "ent")
        t.add("sh", "PhootFlow · Compartido", "root")

    def test_private_and_what_contains_it_are_never_shared(self):
        for fid in ("priv", "sp", "doc", "pf", "root"):
            with self.assertRaises(PV.PrivateFolder, msg=fid):
                PV.guard(self.t, fid)

    def test_deliveries_and_shares_are_fine(self):
        for fid in ("ent", "ses", "sh"):
            PV.guard(self.t, fid)

    def test_real_drive_checks_before_sharing(self):
        import drive as D
        d = D.Drive.__new__(D.Drive)
        d.metadata, d.children = self.t.metadata, self.t.children
        d._call = lambda *a, **k: self.fail("no debía llamar a Drive")
        with self.assertRaises(PV.PrivateFolder):
            d.share_link("sp")
        with self.assertRaises(PV.PrivateFolder):
            d.share_with("priv", "x@example.com")


class FacesTest(unittest.TestCase):
    def test_face_data_never_goes_out(self):
        for p in ("C:/x/caras/sc1.bin", "C:/s/.phootflow/personas.json", "C:/c/personas/conocidas.json",
                  "C:/p/proyectos/p1/privado/caras/a.bin"):
            self.assertEqual(SY.blocked_reason(p), PV.FACES_WHY, p)
        for p in ("C:/s/Personas/Ana/foto.jpg", "C:/p/proyectos/p1/proyecto.pfsports"):
            self.assertIsNone(SY.blocked_reason(p), p)

    def test_private_remote(self):
        self.assertTrue(PV.remote_is_private("PhootFlow/Privado/sports/p1/proyecto.pfsports"))
        self.assertFalse(PV.remote_is_private("PhootFlow/Entregas/Boda"))


if __name__ == "__main__":
    unittest.main()
