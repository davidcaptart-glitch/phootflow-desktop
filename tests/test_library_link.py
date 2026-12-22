"""Enlace de los módulos con LIBRARY (`library.link`, sin Qt): dónde se abre cada archivo y qué viaja al arrastrar."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from library import catalog as C  # noqa: E402
from library import link as LK  # noqa: E402
from library import schema as S  # noqa: E402


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class LinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog(C.default_path(self.cfg), S.Schema(self.cfg))
        self.f = lambda n: _w(os.path.join(self.tmp, "f", n))

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def where(self, name, type=None, **meta):
        a = self.cat.add_asset(self.f(name), type=type, meta=meta or None)
        t = LK.open_target(self.cat, a["id"])
        return (t.kind, t.env) if t else None

    def test_escenas_y_modelos_3d_a_render(self):
        self.assertEqual(self.where("proyecto.pfscene"), ("env", "render"))
        self.assertEqual(self.where("silla.glb"), ("env", "render"))
        self.assertEqual(self.where("pieza.stl"), ("system", ""))          # RENDER no abre STL

    def test_each_module_opens_its_files(self):
        self.assertEqual(self.where("a.ARW"), ("env", "studio"))
        self.assertEqual(self.where("b.jpg", edits={"edited": True}), ("env", "edits"))   # sigue en Edits
        self.assertEqual(self.where("c.json", type="design"), ("env", "graphics"))
        self.assertEqual(self.where("d.pfvector"), ("env", "vector"))
        self.assertEqual(self.where("e.svg", type="vector.logo"), ("env", "vector"))
        self.assertEqual(self.where("f.pfflow"), ("env", "flow"))
        self.assertEqual(self.where("g.pffashion"), ("env", "fashion"))
        self.assertEqual(self.where("h.png", type="image.cutout"), ("env", "edits"))
        # lo exportado no se edita en el módulo: con su programa
        self.assertEqual(self.where("i.pdf", type="document.layout"), ("system", ""))
        self.assertEqual(self.where("j.png", type="design.poster"), ("system", ""))
        self.assertEqual(self.where("k.docx", type="document.contract"), ("system", ""))

    def test_prefer_and_missing(self):
        a = self.cat.add_asset(self.f("a.ARW"))
        self.assertEqual(LK.open_target(self.cat, a["id"], prefer="edits").env, "edits")
        os.remove(a["path"])
        self.assertIsNone(LK.open_target(self.cat, a["id"]))
        self.assertIsNone(LK.open_target(self.cat, "a000000000000"))

    def test_open_choices(self):
        ses = os.path.join(self.tmp, "Sesion")
        os.makedirs(ses)
        e = self.cat.create_entity("session", "Sesión")
        self.cat.update_entity(e["ref"], data={"folder": ses})
        a = self.cat.add_asset(self.f("a.ARW"))
        self.cat.relate(a["ref"], "belongs_to", e["ref"])
        ch = LK.open_choices(self.cat, a["id"])
        self.assertEqual([(t.kind, t.env) for t in ch],
                         [("env", "studio"), ("env", "edits"), ("session", "events"), ("system", "")])
        self.assertEqual(ch[0].label, "Abrir en Studio")                 # lo de siempre, primero
        self.assertEqual(ch[2].label, "En su sesión de Events")
        self.assertEqual(ch[2].path, ses)
        v = self.cat.add_asset(self.f("v.pfvector"))
        self.assertEqual([(t.kind, t.env) for t in LK.open_choices(self.cat, v["id"])],
                         [("env", "vector"), ("system", "")])
        os.remove(v["path"])
        self.assertEqual(LK.open_choices(self.cat, v["id"]), [])

    def test_entity_targets(self):
        ses = os.path.join(self.tmp, "Sesion")
        _w(os.path.join(ses, "Sesion.phootflow"), b"{}")
        e = self.cat.create_entity("session", "Sesión")
        self.cat.update_entity(e["ref"], data={"folder": ses})
        t = LK.entity_target(self.cat, e["ref"])
        self.assertEqual((t.kind, t.path), ("session", os.path.join(ses, "Sesion.phootflow")))
        client = self.cat.create_entity("client", "Ana")
        self.assertIsNone(LK.entity_target(self.cat, client["ref"]))        # sin casa fuera de LIBRARY

    def test_drag_payload_round_trip(self):
        a = self.cat.add_asset(self.f("a.jpg"))
        b = self.cat.add_asset(self.f("b.jpg"))
        os.remove(b["path"])                                              # lo que falta no viaja
        paths, data = LK.drag_payload(self.cat, [a["id"], b["id"]])
        self.assertEqual(paths, [a["path"]])
        rows = LK.read_payload(data)
        self.assertEqual([(r["id"], r["ref"], r["path"], r["type"]) for r in rows],
                         [(a["id"], "asset:" + a["id"], a["path"], "photo.jpeg")])
        self.assertEqual(json.loads(data)["v"], LK.PAYLOAD_VERSION)
        self.assertEqual(LK.read_payload(b"{roto"), [])
        self.assertEqual(LK.read_payload(json.dumps({"assets": [{"id": 1}]}).encode()), [])

    def test_ids_are_the_shared_ones(self):
        import flow_assets as FA
        p = self.f("a.jpg")
        self.assertEqual(C.asset_id(p), FA.asset_id(p))


if __name__ == "__main__":
    unittest.main()
