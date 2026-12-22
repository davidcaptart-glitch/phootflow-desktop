"""FORMS: ensamblajes. Piezas enlazadas, copias, avisos, guardar, versiones y deshacer."""
import copy
import json
import os
import shutil
import tempfile
import unittest

from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import store as ST
from tests import forms_parts as P
from tests.test_forms_combine import box, rod


@unittest.skipUnless(P.HAS, P.WHY)
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.s = A.Assembly(self.e, self.cfg)

    def form(self, name, fn):
        """Una pieza de FORMS guardada: su id."""
        d = D.new_form(name)
        fn(D.first(d))
        ST.STORE.save(self.cfg, d)
        return d["id"]

    def edit(self, fid, fn):
        d = ST.STORE.load(self.cfg, fid)
        fn(d)
        ST.STORE.save(self.cfg, d)

    def step(self, name, fn):
        d = D.new_part(name)
        fn(d)
        r = self.e.call("rebuild", {**D.plan(d), "step": name})
        p = os.path.join(self.cfg, name + ".step")
        shutil.copy(os.path.join(r["dir"], r["step"]["file"]), p)
        return p


class Piezas(Base):
    def test_linked_once_many_copies(self):
        f = self.form("Base", lambda p: box(p, 0, 0, 60, 40, 20))
        file = os.path.join(ST.STORE.project_dir(self.cfg, f), "proyecto.pfform")
        before = A.IM._sha(file)
        a, b = self.s.add_form(f), self.s.add_form(f)
        c = self.s.add_copy(self.s.doc["parts"][0]["id"], [1, 0, 0, 5, 0, 1, 0, 0, 0, 0, 1, 0])
        self.assertEqual((len(self.s.doc["parts"]), [x["id"] for x in self.s.doc["copies"]]), (1, [a, b, c]))
        self.assertEqual([bool(x.get("fixed")) for x in self.s.doc["copies"]], [True, False, False])
        self.assertNotIn("features", self.s.doc["parts"][0])                       # enlazada, no copiada
        self.assertAlmostEqual(self.s.info("p1")["body"]["volume"], 48000, places=6)
        self.assertEqual((self.s.states(), self.s.warnings()), ({"p1": "ok"}, []))
        self.assertEqual(A.IM._sha(file), before)
        for m in ([2, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0], [-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]):
            with self.assertRaisesRegex(ValueError, "es otra pieza"):
                self.s.add_copy("p1", m)
        self.assertEqual(len(self.s.doc["copies"]), 3)

    def test_changed_missing_and_damaged(self):
        f = self.form("Tapa", lambda p: box(p, 0, 0, 10, 10, 10))
        self.s.add_form(f)
        self.s.add_form(f)
        self.edit(f, lambda d: D.first(d)["features"][1].update(distance=30))
        self.assertEqual(self.s.states(), {"p1": "changed"})
        self.assertEqual(self.s.warnings(), ["«Tapa» ha cambiado desde que la pusiste. Sus 2 copias siguen aquí como la última vez. Actualízala cuando quieras."])
        self.assertAlmostEqual(self.s.info("p1")["body"]["volume"], 1000)             # nada cambia solo
        self.s.refresh("p1")
        self.assertEqual(self.s.states(), {"p1": "ok"})
        self.assertAlmostEqual(self.s.info("p1")["body"]["volume"], 3000)
        self.assertEqual(self.s.undo(), "Actualizar pieza")                          # y se deshace: lo de antes sigue guardado
        self.assertAlmostEqual(self.s.info("p1")["body"]["volume"], 1000)
        self.s.redo()
        path = ST.STORE.path_of(self.cfg, f)
        with open(path, "wb") as h:
            h.write(b"\0" * 500)
        self.assertEqual(self.s.states(), {"p1": "damaged"})
        self.assertEqual(os.path.getsize(path), 500)                                # se mira, no se arregla ni se aparta
        shutil.rmtree(os.path.dirname(path))
        self.assertEqual(self.s.states(), {"p1": "missing"})
        self.assertIn("no está donde estaba", self.s.warnings()[0])
        doc = copy.deepcopy(self.s.doc)
        with self.assertRaisesRegex(ValueError, "ya no está en FORMS"):
            self.s.refresh("p1")
        self.assertEqual(self.s.doc, doc)
        self.s._info.clear()
        self.assertAlmostEqual(self.s.info("p1")["body"]["volume"], 3000)             # se sigue viendo

    def test_saving_a_piece_without_changing_it_does_not_warn(self):
        f = self.form("Tapa", lambda p: box(p, 0, 0, 10, 10, 10))
        self.s.add_form(f)
        self.edit(f, lambda d: D.first(d).update(next=50))
        self.assertEqual(self.s.states(), {"p1": "ok"})

    def test_a_step_that_moves_and_changes(self):
        path = self.step("Eje", lambda p: rod(p, "XY", 5, 40))
        a = self.s.add_file(path)
        self.s.add_file(path)
        p = self.s.doc["parts"][0]
        self.assertEqual((p["name"][:3], p["link"]["kind"], len(self.s.doc["parts"]), len(self.s.doc["copies"])), ("Eje", "step", 1, 2))
        names = sorted(tuple(x["names"]) for x in self.s.info(p["id"])["topology"]["faces"])
        new = os.path.join(self.cfg, "otro sitio.step")
        os.replace(self.step("Eje", lambda q: rod(q, "XY", 5, 60)), new)
        self.assertEqual(self.s.states(), {"p1": "missing"})
        with self.assertRaisesRegex(ValueError, "dime dónde está"):
            self.s.refresh("p1")
        self.s.refresh("p1", path=new)
        self.assertEqual((self.s.states(), self.s.doc["parts"][0]["link"]["path"]), ({"p1": "ok"}, new))
        now = self.s.info("p1")
        self.assertAlmostEqual(now["body"]["bbox"][1][2], 60, places=6)
        self.assertEqual(len(set(names) & {tuple(x["names"]) for x in now["topology"]["faces"]}), 1)     # la base, la que no ha cambiado
        self.assertEqual(self.s.remove(a), [])
        self.assertEqual(len(self.s.doc["parts"]), 1)
        self.s.remove(self.s.doc["copies"][0]["id"])
        self.assertEqual(self.s.doc["parts"], [])
        self.assertTrue(os.path.isfile(new))

    def test_what_cannot_enter(self):
        r = self.e.call("_samples", {"gap": 0.005})
        path = os.path.join(self.cfg, "conjunto.step")
        shutil.copy(os.path.join(r["dir"], "conjunto.step"), path)
        with self.assertRaisesRegex(ValueError, "trae 3 cuerpos"):
            self.s.add_file(path)
        self.s.add_file(path, 0)
        self.assertEqual((self.s.doc["parts"][0]["name"], self.s.doc["parts"][0]["color"]), ("Tapa grande ñ", "#FF0000"))
        shutil.copy(os.path.join(r["dir"], "abierta.igs"), self.cfg)
        doc = copy.deepcopy(self.s.doc)
        with self.assertRaisesRegex(ValueError, "no puede entrar"):
            self.s.add_file(os.path.join(self.cfg, "abierta.igs"), 0)
        with self.assertRaisesRegex(ValueError, "aún no tiene volumen"):
            self.s.add_form(self.form("Vacía", lambda p: None))
        self.assertEqual(self.s.doc, doc)

    def test_save_versions_damage_and_history(self):
        f = self.form("Base", lambda p: box(p, 0, 0, 60, 40, 20))
        self.s.save()                                                               # vacío también se guarda
        self.s.add_form(f)
        self.s.save("Con la base")
        one = copy.deepcopy(self.s.doc)
        self.s.add_form(f)
        self.s.save()
        aid = self.s.doc["id"]
        got, note = A.open_doc(self.cfg, aid)
        self.assertEqual((note, got["copies"]), ("", self.s.doc["copies"]))
        v = next(x for x in A.STORE.versions(self.cfg, aid) if x["label"] == "Con la base")
        self.assertEqual(A.STORE.restore_version(v["path"])["copies"], one["copies"])
        with open(A.STORE.path_of(self.cfg, aid), "wb") as h:
            h.write(b"\0" * 900)
        got, note = A.open_doc(self.cfg, aid)
        self.assertIn("dañado", note)
        self.assertGreaterEqual(len(got["copies"]), 1)
        self.assertEqual([r["name"] for r in ST.listing(self.cfg)], ["Base"])        # la ventana de una pieza no los ofrece
        # el historial común, tal cual
        from history import store as HS
        h = HS.HistoryStore(os.path.join(self.cfg, "historial"))
        self.addCleanup(h.close)
        k = h.file_for(key=aid, module="forms", name="Ensamblaje")
        h.open(k, one)
        n1 = h.record(k, one | {"name": "Montaje"}, "Cambiar el nombre")
        h.record(k, self.s.doc, "Otra copia")
        self.assertEqual(json.loads(json.dumps(h.undo(k)))["name"], "Montaje")
        n1, one = (n1 if isinstance(n1, int) else n1["id"]), one | {"name": "Montaje"}
        self.assertEqual(h.state(n1), json.loads(json.dumps(one)))

    def test_the_kept_piece_damaged_and_duplicating(self):
        f = self.form("Base", lambda p: box(p, 0, 0, 60, 40, 20))
        self.s.add_form(f)
        self.s.save()
        other = A.Assembly(self.e, self.cfg, A.STORE.duplicate(self.cfg, self.s.doc))
        kept = os.path.join(self.s.folder, A.PIECES, self.s.doc["parts"][0]["link"]["sig"] + ".json")
        with open(kept, "wb") as h:
            h.write(b"\0" * os.path.getsize(kept))
        with self.assertRaisesRegex(ValueError, "está dañado: actualízala"):
            self.s.info("p1")
        self.s.refresh("p1")
        self.assertAlmostEqual(self.s.info("p1")["body"]["volume"], 48000)
        self.assertAlmostEqual(other.info("p1")["body"]["volume"], 48000)

    def test_a_bad_file_is_said(self):
        self.s.add_form(self.form("Base", lambda p: box(p, 0, 0, 60, 40, 20)))
        for bad in (lambda d: d["parts"][0]["link"].update(sig="../../x"), lambda d: d["parts"][0]["link"].update(id="../x"),
                    lambda d: d["joints"].append({"id": "j9", "a": {"copy": "c2"}, "b": {"copy": "c99"}}), lambda d: d.pop("kind")):
            d = copy.deepcopy(self.s.doc)
            bad(d)
            with self.assertRaises(ValueError):
                A.clean(d)


if __name__ == "__main__":
    unittest.main()
