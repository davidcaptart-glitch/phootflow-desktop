"""LIBRARY lee los proyectos de los espacios que ya funcionan (`library.adapters.WORKSPACE_PROJECTS`), con proyectos
creados por su propio modelo y archivos sintéticos."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from library import adapters as A
from library import catalog as C


def _new(name: str) -> dict:
    """Un proyecto nuevo de cada espacio, con su constructor."""
    if name == "dtf":
        from dtf import model as M
        return M.new_job("Camisetas", client="Ana")
    if name == "tattoo":
        from tattoo import model as M
        return M.new_project("Rosa")
    if name == "portrait":
        from portrait import model as M
        return M.new_project("Retrato Ana")
    if name == "signage":
        from signage import model as M
        return M.new_project("Furgoneta", client="Ana")
    if name == "nightlife":
        from nightlife import model as M
        return M.new_event("Fiesta")
    if name == "real-estate":
        from realestate import model as M
        return M.new_property("Piso centro")
    if name == "engraving":
        from engraving import model as M
        return M.new_project("Placa")
    raise KeyError(name)


class WorkspaceProjects(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.file = os.path.join(self.tmp, "logo.png")
        with open(self.file, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
        self.session = os.path.join(self.tmp, "Boda Ana")
        os.makedirs(self.session)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def save(self, cls) -> dict:
        doc = _new(cls.name)
        doc["assets"] = {"a1": {"id": "a1", "path": self.file, "name": "logo.png"}}
        if "sessions" in doc:
            doc["sessions"] = [{"id": "s1", "folder": self.session}]
        cls(self.cfg)._store().save(self.cfg, doc)
        return doc

    def test_cada_espacio(self):
        for cls in A.WORKSPACE_PROJECTS:
            with self.subTest(espacio=cls.name):
                doc = self.save(cls)
                r = cls(self.cfg).collect()
                pref = f"{cls.name}:{doc['id']}"
                self.assertEqual([e["ref"] for e in r["entities"]], [pref])
                self.assertEqual(r["entities"][0]["editable_in"], f"ws:{cls.name}")
                self.assertEqual([p for p, _ in r["assets"]], [self.file])
                self.assertIn((C.asset_ref(C.asset_id(self.file)), "belongs_to", pref), r["relations"])
                if "sessions" in doc:
                    self.assertIn((pref, "has", A.session_ref(self.session)), r["relations"])
                    self.assertEqual(r["entities"][0]["data"]["folder"], self.session)

    def test_en_el_catalogo_sin_tocar_nada(self):
        cls = next(c for c in A.WORKSPACE_PROJECTS if c.name == "dtf")
        doc = self.save(cls)
        before = os.path.getmtime(self.file)
        cat = C.Catalog(C.default_path(self.cfg), adapters=[cls(self.cfg)])
        cat.refresh()
        e = cat.entity(f"dtf:{doc['id']}")
        self.assertEqual((e["type"], e["name"]), ("project", "Camisetas"))
        self.assertEqual([cat.asset(a)["path"] for a in cat.assets_of(e["ref"])], [self.file])
        self.assertEqual(before, os.path.getmtime(self.file))

    def test_un_proyecto_danado_no_para(self):
        cls = next(c for c in A.WORKSPACE_PROJECTS if c.name == "signage")
        self.save(cls)
        st = cls(self.cfg)._store()
        bad = os.path.join(st.projects_dir(self.cfg), "roto")
        os.makedirs(bad)
        with open(os.path.join(bad, st.project_file), "w") as f:
            f.write("{no es json")
        self.assertEqual(len(cls(self.cfg).collect()["entities"]), 1)

    def test_en_los_de_siempre(self):
        names = [type(a).__name__ for a in A.default_adapters(self.cfg)]
        for cls in A.WORKSPACE_PROJECTS:
            self.assertIn(cls.__name__, names)


if __name__ == "__main__":
    unittest.main()
