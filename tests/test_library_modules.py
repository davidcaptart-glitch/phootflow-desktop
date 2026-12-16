"""LIBRARY y los 7 módulos (`library.modules`): Events, Studio, Edits, Graphics, Vector, Flow y Fashion vistos sin
copiar ni tocar nada. Archivos sintéticos en una carpeta temporal; sin Qt, sin red."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from library import adapters as A  # noqa: E402
from library import catalog as C  # noqa: E402
from library import modules as M  # noqa: E402
from library import schema as S  # noqa: E402


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w", **({} if isinstance(data, bytes) else
                                                                 {"encoding": "utf-8"})) as f:
        f.write(data if isinstance(data, (bytes, str)) else json.dumps(data))
    return path


class ModulesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        # una sesión de Events: dos fotos, una descartada en la revisión y otra favorita y entregada
        self.ses = os.path.join(self.tmp, "Boda Ana")
        self.p1 = _w(os.path.join(self.ses, "IMG_1.ARW"))
        self.p2 = _w(os.path.join(self.ses, "IMG_2.JPG"))
        work = os.path.join(self.ses, "Editadas", ".phootflow")
        _w(os.path.join(work, "analisis.json"), {"IMG_1.ARW": {"sig": 1, "data": {"when": "2026-06-01T12:00:00"}},
                                                 "IMG_2.JPG": {"sig": 1, "data": {}}})
        _w(os.path.join(work, "revision.json"), {"_meta": {}, "IMG_1.ARW": {"keep": True, "reviewed": True,
                                                                             "fav": True},
                                                 "IMG_2.JPG": {"keep": False, "reviewed": True}})
        _w(os.path.join(work, "ajustes.json"), {"style": "Boda"})
        self.deliv = _w(os.path.join(self.ses, "Editadas", "Entrega", "Color", "IMG_1.jpg"))
        # Studio y Edits sobre la foto 1
        _w(os.path.join(self.ses, ".phootflow", "studio", "IMG_1.ARW.json"), {"exposure": 0.3, "rating": 4})
        self.layer = _w(os.path.join(self.ses, ".phootflow", "edits", "capas", "logo.png"))
        _w(os.path.join(self.ses, ".phootflow", "edits", "IMG_1.ARW.json"),
           {"version": 1, "layers": [{"type": "image", "path": self.layer, "vectorized": {"job": "j"}},
                                     {"type": "skin"}]})
        # documentos de los módulos de diseño, que colocan la foto entregada
        self.design = _w(os.path.join(self.cfg, "diseños", "d1.json"),
                         {"id": "d1", "name": "Cartel", "w": 100, "h": 100, "elements": [],
                          "pages": [{"elements": [{"type": "image", "path": self.deliv}]}],
                          "brand": {"id": "b1", "name": "Marca"}})
        self.vec = _w(os.path.join(self.cfg, "vectores", "logo.pfvector"),
                      {"format": "phootflow-vector", "name": "Logo", "root": {"id": "root", "type": "group",
                       "children": [{"type": "group", "children": [{"type": "image", "href": self.deliv}]},
                                    {"type": "group", "vectorized": {"job": "j", "source": self.p2}}]}})
        self.flow = _w(os.path.join(self.cfg, "flow", "documentos", "album.pfflow"),
                       {"name": "Álbum", "pages": [{"elements": []}], "masters": [],
                        "assets": {"a": {"path": self.p1}}})
        self.fash = _w(os.path.join(self.cfg, "fashion", "proyectos", "kit.pffashion"),
                       {"id": "kit", "name": "Kit", "garments": [{"garment": "tshirt", "size": "M",
                                                                 "layers": [{"type": "image", "orig": self.deliv}]}]})
        self.assertTrue(M.add_session(self.cfg, self.ses))
        self.cat = C.Catalog.for_cfg(self.cfg)
        self.assertEqual(self.cat.refresh(), [])         # lee los módulos

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rels(self, ref):
        return {(r["predicate"], r["object"]) for r in self.cat.relations(ref)}

    def test_events_session_photos_and_delivery(self):
        sref = A.session_ref(self.ses)
        e = self.cat.entity(sref)
        self.assertEqual(e["type"], "session")
        self.assertEqual(e["name"], "Boda Ana")
        self.assertEqual(e["data"]["style"], "Boda")
        a1, a2 = self.cat.by_path(self.p1), self.cat.by_path(self.p2)
        self.assertEqual(a1["module"], "events")
        self.assertEqual(a1["type"], "photo.raw")
        self.assertTrue(a1["meta"]["events"]["fav"])
        self.assertEqual(a1["meta"]["captured"], "2026-06-01T12:00:00")
        self.assertFalse(a2["meta"]["events"]["kept"])
        d = self.cat.by_path(self.deliv)
        self.assertIn(("derived_from", a1["ref"]), self.rels(d["ref"]))
        self.assertIn(("belongs_to", sref), self.rels(a1["ref"]))
        self.assertIn(a1["id"], self.cat.assets_of(sref))

    def test_studio_and_edits(self):
        a1 = self.cat.by_path(self.p1)
        self.assertEqual(a1["meta"]["studio"], {"rating": 4, "edited": True})
        self.assertEqual(a1["meta"]["edits"], {"edited": True, "layers": 2})
        self.assertEqual(a1["module"], "events")          # ya era de Events: no se cambia
        lay = self.cat.by_path(self.layer)
        self.assertIn(("used_in", a1["ref"]), self.rels(lay["ref"]))
        self.assertIn(("derived_from", a1["ref"]), self.rels(lay["ref"]))      # la ilustración sale de la foto

    def test_design_documents(self):
        d = self.cat.by_path(self.deliv)
        for path, module, t in ((self.design, "graphics", "design"), (self.vec, "vector", "vector"),
                                (self.flow, "flow", "document.layout"), (self.fash, "fashion", "garment")):
            a = self.cat.by_path(path)
            self.assertIsNotNone(a, path)
            self.assertEqual((a["module"], a["type"]), (module, t))
            if path != self.flow:
                self.assertIn(("used_in", a["ref"]), self.rels(d["ref"]), path)
        self.assertEqual(self.cat.by_path(self.design)["name"], "Cartel")
        self.assertEqual(self.cat.by_path(self.fash)["meta"]["garment_type"], "tshirt")
        self.assertIn(("used_in", self.cat.by_path(self.flow)["ref"]),
                      self.rels(self.cat.by_path(self.p1)["ref"]))
        self.assertIn(("belongs_to", "brand:b1"), self.rels(self.cat.by_path(self.design)["ref"]))
        self.assertIn(("derived_from", self.cat.by_path(self.p2)["ref"]),        # vectorizado de la foto 2
                      self.rels(self.cat.by_path(self.vec)["ref"]))

    def test_cache_reuses_and_notices_changes(self):
        self.cat.entity(A.session_ref(self.ses))
        with open(os.path.join(self.cfg, "biblioteca", M.CACHE_FILE), encoding="utf-8") as f:
            cache = json.load(f)
        self.assertIn(self.ses, cache["sources"]["events"])
        ev = next(a for a in self.cat.adapters if isinstance(a, M.EventsAdapter))
        calls = []
        orig = ev.read
        ev.read = lambda k: calls.append(k) or orig(k)
        self.cat.refresh()
        self.assertEqual(calls, [])                      # sin cambios: lo leído antes, sin abrir nada
        self.assertIsNotNone(self.cat.entity(A.session_ref(self.ses)))
        work = os.path.join(self.ses, "Editadas", ".phootflow")
        _w(os.path.join(work, "revision.json"), {"IMG_1.ARW": {"keep": True, "reviewed": True, "fav": False}})
        os.utime(os.path.join(work, "revision.json"), (1, 1))
        self.cat.refresh()
        self.assertEqual(calls, [self.ses])
        self.assertFalse(self.cat.by_path(self.p1)["meta"]["events"]["fav"])     # quitar la ★ también se ve

    def test_read_only_and_damaged(self):
        before = {os.path.join(d, f): os.path.getmtime(os.path.join(d, f))
                  for d, _s, fs in os.walk(self.ses) for f in fs}
        _w(os.path.join(self.cfg, "vectores", "roto.pfvector"), "{no es json")
        self.cat.refresh()
        self.assertEqual(self.cat.refresh(), [])         # un archivo dañado de un módulo se salta sin error
        after = {os.path.join(d, f): os.path.getmtime(os.path.join(d, f))
                 for d, _s, fs in os.walk(self.ses) for f in fs}
        self.assertEqual(before, after)
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "flow", "biblioteca.json")))

    def test_sessions_list(self):
        self.assertFalse(M.add_session(self.cfg, self.ses))            # ya estaba
        self.assertFalse(M.add_session(self.cfg, self.tmp))            # no es una sesión
        other = os.path.join(self.tmp, "Liga", "Jornada 3")
        _w(os.path.join(other, "Editadas", ".phootflow", "analisis.json"), {})
        self.assertEqual(M.add_sessions_under(self.cfg, self.tmp), [other])
        self.assertTrue(M.remove_session(self.cfg, other))
        self.assertEqual(M.known_sessions(self.cfg), [os.path.normpath(self.ses)])

    def test_session_found_from_indexed_photos(self):
        M.remove_session(self.cfg, self.ses)
        self.cat.close()
        self.cat = C.Catalog.for_cfg(self.cfg)
        self.cat.index_folder(self.ses)
        self.cat.refresh()
        self.assertIsNotNone(self.cat.entity(A.session_ref(self.ses)))


if __name__ == "__main__":
    unittest.main()
