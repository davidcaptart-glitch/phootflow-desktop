"""FORMS: editar una pieza dentro de su ensamblaje (D-301). Cancelar no deja rastro, un corte no pierde nada y nunca se pisa lo de otro."""
import copy
import hashlib
import json
import os
import unittest
from unittest import mock

from forms import assembly as A
from forms import doc as D
from forms import gestures as G
from forms import inplace as IP
from forms import store as ST
from tests import forms_parts as P
from tests.test_forms_assembly import Base
from tests.test_forms_combine import box, rod


def prints(cfg):
    """La huella de cada archivo de la carpeta de datos (las miniaturas no: son una caché y se hacen solas)."""
    out = {}
    for d, sub, fs in os.walk(cfg):
        sub[:] = [s for s in sub if s != "miniaturas"]
        for f in fs:
            p = os.path.join(d, f)
            with open(p, "rb") as h:
                out[os.path.relpath(p, cfg)] = hashlib.sha256(h.read()).hexdigest()
    return out


@unittest.skipUnless(P.HAS, P.WHY)
class Dentro(Base):
    def setUp(self):
        super().setUp()
        self.f = self.form("Tablero", lambda p: box(p, 0, 0, 60, 40, 10))
        self.g = self.form("Taco", lambda p: rod(p, "XY", 5, 20))
        self.a = self.s.add_form(self.f)
        self.b = self.s.add_form(self.g)
        self.c = self.s.add_copy(self.pid(self.b), [1, 0, 0, 100, 0, 1, 0, 0, 0, 0, 1, 0])
        self.s.save()

    def pid(self, cid):
        return A.item(self.s.doc, "copies", cid)["part"]

    def draft(self, cid, fn=None, **k):
        d = IP.start(self.cfg, self.s.doc, cid, **k)
        if fn:
            fn(D.first(d["doc"]))
            IP.keep(self.cfg, d)
        return d

    @staticmethod
    def taller(t):
        return lambda p: next(f for f in p["features"] if f["type"] == "extrude").__setitem__("distance", t)

    def volume(self, cid):
        return self.s.info(self.pid(cid))["body"]["volume"]

    def test_cancel_leaves_everything_as_it_was(self):
        before, doc, undo = prints(self.cfg), copy.deepcopy(self.s.doc), len(self.s._undo)
        d = self.draft(self.a, self.taller(30))
        self.assertTrue(IP.changed(d))
        self.assertNotEqual(prints(self.cfg), before)                               # solo está el borrador
        self.assertEqual({k: v for k, v in prints(self.cfg).items() if IP.FOLDER not in k}, before)
        IP.cancel(self.cfg, self.s.doc["id"])
        self.assertEqual((prints(self.cfg), self.s.doc, len(self.s._undo)), (before, doc, undo))

    def test_nothing_changed_is_nothing(self):
        before = prints(self.cfg)
        self.assertFalse(IP.finish(self.s, self.draft(self.a)).changed)
        self.assertEqual(prints(self.cfg), before)

    def test_finish_is_one_step_and_reaches_the_piece(self):
        old, undo = self.s.doc, len(self.s._undo)
        done = IP.finish(self.s, self.draft(self.b, self.taller(30)))
        self.assertEqual((len(self.s._undo), sorted(done.copies)), (undo + 1, sorted([self.b, self.c])))
        self.assertAlmostEqual(self.volume(self.c), 2356.194490, places=4)          # π · 25 · 30, en las dos
        self.assertEqual(self.s.states()[self.pid(self.b)], "ok")
        self.assertEqual(ST.STORE.load(self.cfg, self.g)["id"], self.g)
        self.assertEqual(A.STORE.load(self.cfg, self.s.doc["id"])["parts"], self.s.doc["parts"])      # guardado
        self.assertFalse(os.path.exists(IP.folder(self.cfg, self.s.doc["id"])))
        self.assertTrue(any("Antes de editarla" in json.dumps(v, ensure_ascii=False) for v in ST.STORE.versions(self.cfg, self.g)))
        self.s.undo()
        self.assertEqual(self.s.doc, old)
        self.assertEqual(self.s.states()[self.pid(self.b)], "changed")              # la pieza sigue cambiada, y se dice
        self.assertTrue(IP.give_back(self.cfg, done))
        self.assertEqual(self.s.states()[self.pid(self.b)], "ok")

    def test_only_this_one(self):
        before = IP._now(self.cfg, self.g)[1]
        done = IP.finish(self.s, self.draft(self.c, self.taller(30), only=True, name="Taco (alto)"))
        self.assertEqual([p["name"] for p in self.s.doc["parts"]], ["Tablero", "Taco", "Taco (alto)"])
        self.assertAlmostEqual(self.volume(self.b), 1570.796327, places=4)
        self.assertAlmostEqual(self.volume(self.c), 2356.194490, places=4)
        self.assertEqual((IP._now(self.cfg, self.g)[1], done.copies), (before, [self.c]))
        self.assertEqual(ST.STORE.load(self.cfg, done.form)["name"], "Taco (alto)")
        self.assertEqual(set(self.s.states().values()), {"ok"})
        self.s.undo()
        self.assertTrue(IP.give_back(self.cfg, done))
        self.assertFalse(os.path.isfile(ST.STORE.path_of(self.cfg, done.form)))     # en la papelera

    def test_a_crash_loses_nothing(self):
        self.draft(self.b, self.taller(30))
        doc = A.open_doc(self.cfg, self.s.doc["id"])[0]                              # como al volver a abrir
        d = IP.pending(self.cfg, doc)
        self.assertEqual(D.first(d["doc"])["features"][1]["distance"], 30)
        # se va la luz entre guardar la pieza y guardar el ensamblaje
        with mock.patch.object(A.STORE, "save", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                IP.finish(A.Assembly(self.e, self.cfg, doc), d)
        self.s = A.Assembly(self.e, self.cfg, A.open_doc(self.cfg, self.s.doc["id"])[0])
        self.assertEqual(self.s.states()[self.pid(self.b)], "changed")
        self.assertTrue(IP.finish(self.s, IP.pending(self.cfg, self.s.doc)).changed)      # no lo toma por un cambio de otro
        self.assertEqual(set(self.s.states().values()), {"ok"})
        self.assertIsNone(IP.pending(self.cfg, self.s.doc))

    def test_a_failed_save_changes_nothing(self):
        d, old = self.draft(self.b, self.taller(30)), self.s.doc
        with mock.patch.object(ST.STORE, "save", side_effect=OSError("disco lleno")):
            with self.assertRaisesRegex(OSError, "disco lleno"):
                IP.finish(self.s, d)
        self.assertIs(self.s.doc, old)
        self.assertIsNotNone(IP.pending(self.cfg, self.s.doc))

    def test_a_damaged_draft_is_not_used(self):
        self.draft(self.b)
        path = os.path.join(IP.folder(self.cfg, self.s.doc["id"]), IP.FILE)
        with open(path, "wb") as f:
            f.write(b"\0" * 900)
        self.assertIsNone(IP.pending(self.cfg, self.s.doc))

    def test_the_piece_changed_somewhere_else(self):
        d = self.draft(self.b, self.taller(30))
        self.edit(self.g, lambda x: self.taller(50)(D.first(x)))
        theirs = prints(ST.STORE.project_dir(self.cfg, self.g))
        with self.assertRaisesRegex(IP.Conflict, "en otro sitio") as got:
            IP.finish(self.s, d)
        self.assertEqual((got.exception.state, prints(ST.STORE.project_dir(self.cfg, self.g))), ("changed", theirs))
        done = IP.finish(self.s, d, IP.NEW)                                          # la mía, como pieza nueva
        self.assertEqual(prints(ST.STORE.project_dir(self.cfg, self.g)), theirs)
        self.assertNotEqual(done.form, self.g)
        self.assertAlmostEqual(self.volume(self.b), 2356.194490, places=4)
        self.assertEqual([p["name"] for p in self.s.doc["parts"]], ["Tablero", "Taco (Ensamblaje)"])

    def test_on_top_of_the_other_keeps_theirs_as_a_version(self):
        d = self.draft(self.b, self.taller(30))
        self.edit(self.g, lambda x: self.taller(50)(D.first(x)))
        IP.finish(self.s, d, IP.OVER)
        old = [ST.STORE.restore_version(v["path"]) for v in ST.STORE.versions(self.cfg, self.g)]
        self.assertIn(50, [D.first(x)["features"][1]["distance"] for x in old])
        self.assertEqual(D.first(ST.STORE.load(self.cfg, self.g))["features"][1]["distance"], 30)

    def test_it_does_not_start_from_an_old_one(self):
        self.edit(self.g, lambda x: self.taller(50)(D.first(x)))
        with self.assertRaises(IP.Conflict):
            IP.start(self.cfg, self.s.doc, self.b)
        self.assertEqual(D.first(IP.start(self.cfg, self.s.doc, self.b, only=True)["doc"])["features"][1]["distance"], 20)

    def test_a_step_keeps_its_file_and_link(self):
        path = self.step("Regleta", lambda p: box(p, 0, 0, 50, 10, 10))
        sha = A.IM._sha(path)
        cid = self.s.add_file(path)
        done = IP.finish(self.s, self.draft(cid, lambda p: box(p, 0, 0, 10, 10, 10, z=10.0, op="add")))
        self.assertAlmostEqual(self.volume(cid), 6000, places=6)
        ln = A.item(self.s.doc, "parts", done.part)["link"]
        self.assertEqual((ln["kind"], ln["path"], A.IM._sha(path), done.form), ("step", path, sha, ""))
        self.assertEqual(self.s.states()[done.part], "ok")
        os.replace(self.step("Regleta2", lambda p: box(p, 0, 0, 60, 10, 10)), path)      # llega un STEP nuevo
        self.assertEqual(self.s.states()[done.part], "changed")
        self.s.refresh(done.part)
        self.assertAlmostEqual(self.volume(cid), 7000, places=6)                    # debajo de lo mío

    def test_review_only_what_touches_it(self):
        s = self.s
        top = lambda cid, z: s.pick(cid, next(f for f in s.info(self.pid(cid))["topology"]["faces"] if f["kind"] == "plane" and round(f["frame"]["n"][2]) == z))
        s.join("faces", top(self.a, 1), top(self.b, -1), 0)
        old = s.doc
        done = IP.finish(s, self.draft(self.a, self.taller(12)))
        self.assertEqual({k: v for k, v in IP.review(s, done, old).items() if k != "good"}, {"joints": [], "clashes": [], "failed": []})
        old = s.doc
        done = IP.finish(s, self.draft(self.a, lambda p: box(p, 90, -10, 20, 20, 10, op="add")))      # llega hasta el otro taco
        got = IP.review(s, done, old)
        self.assertEqual([{x["a"], x["b"]} for x in got["clashes"]], [{self.a, self.c}])
        self.assertEqual((got["joints"], got["good"]), ([], 1))

    def test_a_joint_that_lost_its_face_is_said(self):
        s = self.s
        face = next(f for f in s.info(self.pid(self.b))["topology"]["faces"] if f["kind"] == "cylinder")
        hole = next(f for f in s.info(self.pid(self.a))["topology"]["faces"] if f["kind"] == "plane" and round(f["frame"]["n"][2]) == 1)
        fid = self.form("Con agujero", lambda p: (box(p, 0, 0, 60, 40, 10), G.drill(p, hole, (15, 20), 10.0)))
        cid = s.add_form(fid)
        cyl = next(f for f in s.info(self.pid(cid))["topology"]["faces"] if f["kind"] == "cylinder")
        j = s.join("axes", s.pick(cid, cyl), s.pick(self.b, face))
        old = s.doc
        done = IP.finish(s, self.draft(cid, lambda p: p["features"].pop()))
        got = IP.review(s, done, old)
        self.assertEqual([x["id"] for x in got["joints"]], [j])
        self.assertTrue(got["joints"][0]["text"])


if __name__ == "__main__":
    unittest.main()
