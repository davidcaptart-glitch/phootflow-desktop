"""FORMS: ensamblajes. Piezas enlazadas, copias, avisos, guardar, versiones y deshacer."""
import copy
import json
import os
import shutil
import tempfile
import time
import unittest

from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import gestures as G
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
        file = os.path.join(ST.STORE.project_dir(self.cfg, f), "proyecto.pfpart")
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

    def test_two_different_pieces_with_the_same_name(self):
        f, g = (self.form("Taco", lambda p, h=h: box(p, 0, 0, 10, 10, h)) for h in (10, 20))
        a, b = self.s.add_form(f), self.s.add_form(g)
        self.assertEqual(A.copy_names(self.s.doc), {a: "Taco", b: "Taco (2)"})
        self.edit(f, lambda d: d.update(name="Tope"))
        self.assertEqual(self.s.states()["p1"], "ok")                                 # cambiar solo el nombre no es cambiar la pieza
        self.edit(f, lambda d: D.first(d)["features"][1].update(distance=12))
        self.s.refresh("p1")
        self.assertEqual([p["name"] for p in self.s.doc["parts"]], ["Tope", "Taco (2)"])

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


class Uniones(Base):
    """Una base de 60 × 40 × 20 con un agujero de Ø 10 en (15, 20) y una clavija de Ø 10 × 40."""

    def setUp(self):
        super().setUp()
        def base(p):
            box(p, 0, 0, 60, 40, 20)
            top = next(f for f in self.e.call("rebuild", {**D.plan(p), "topology": True})["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
            G.drill(p, top, (15, 20), 10.0)
        self.f = self.form("Base", base)
        self.g = self.form("Clavija", lambda p: rod(p, "XY", 5, 40))
        self.a, self.b = self.s.add_form(self.f), self.s.add_form(self.g)

    def face(self, cid, kind="plane", n=None, near=None):
        pid = A.item(self.s.doc, "copies", cid)["part"]
        fs = [f for f in self.s.info(pid)["topology"]["faces"] if f["kind"] == kind and (n is None or [round(c) for c in f["frame"]["n"]] == n)]
        return self.s.pick(cid, fs[0])

    def at(self, cid):
        return A.item(self.s.doc, "copies", cid)["m"]

    def test_the_whole_thing(self):
        s = self.s
        s.move(self.b, [1, 0, 0, 90, 0, 0, -1, 10, 0, 1, 0, 5])
        self.assertEqual(s.lines(), ["«Clavija»: libre del todo: no tiene ninguna unión."])
        j1 = s.join("axes", self.face(self.a, "cylinder"), self.face(self.b, "cylinder"))
        self.assertEqual(s.lines(), ["«Clavija»: gira alrededor de su eje y se desliza por él."])
        s.join("faces", self.face(self.a, n=[0, 0, -1]), self.face(self.b, n=[0, 0, -1]), 3, flip=True)
        m = self.at(self.b)
        for x, y in zip((m[3], m[7], m[11], m[10]), (15, 20, -3, 1)):                    # 3 mm por debajo de la base
            self.assertAlmostEqual(x, y, places=8)
        self.assertEqual(s.lines(), ["«Clavija»: gira alrededor de un eje."])
        self.assertTrue(D.rigid(m))
        n = len(s._undo)
        j3 = s.join("faces", self.face(self.a, n=[0, 0, 1]), self.face(self.b, n=[0, 0, 1]), 5, flip=True)
        self.assertEqual(s.report.clash, {j3: ["j6"]})
        self.assertEqual(s.lines()[0], f"«Cara con cara {j3[1:]}»: Choca con «Cara con cara 6»: le faltan 12 mm. Cambia o quita una de ellas.")
        for x, y in zip(self.at(self.b), m):
            self.assertAlmostEqual(x, y, places=9)                                    # se queda en su última posición buena
        s.doc["params"]["alto"] = {"value": 17}
        s.set_joint(j3, distance="alto")
        self.assertEqual((s.report.clash, s.report.extra), ({}, [j3]))
        s.undo()
        self.assertEqual(list(s.report.clash), [j3])
        s.undo()
        self.assertEqual((len(s._undo), s.report.clash), (n, {}))
        s.remove_joint(j1)
        self.assertEqual(s.report.free[self.b]["n"], 3)
        s.save()
        self.assertEqual(A.open_doc(self.cfg, s.doc["id"])[0]["joints"], s.doc["joints"])
        self.assertEqual(s.remove(self.b), ["j6"])
        self.assertEqual(s.doc["joints"], [])

    def test_the_piece_changes_and_the_rest_follows(self):
        s = self.s
        s.join("axes", self.face(self.a, "cylinder"), self.face(self.b, "cylinder"))
        s.join("faces", self.face(self.a, n=[0, 0, 1]), self.face(self.b, n=[0, 0, -1]))
        self.assertAlmostEqual(self.at(self.b)[11], 20, places=8)
        self.edit(self.f, lambda d: D.first(d)["features"][1].update(distance=33))
        self.assertAlmostEqual(self.at(self.b)[11], 20, places=8)
        s.refresh("p1")
        self.assertAlmostEqual(self.at(self.b)[11], 33, places=8)
        # el agujero desaparece: su unión se para, se dice, y la clavija no se va a otro sitio
        self.edit(self.f, lambda d: D.first(d)["features"].pop())
        m = self.at(self.b)
        s.refresh("p1")
        self.assertEqual(list(s.report.failed.values()), ["La cara elegida ya no existe"])
        self.assertEqual(self.at(self.b), m)
        self.assertEqual(s.report.free[self.b]["n"], 3)
        s.undo()
        self.assertEqual(s.report.failed, {})

    def test_fixed_angle_and_still(self):
        s = self.s
        s.move(self.b, [1, 0, 0, 70, 0, 1, 0, 0, 0, 0, 1, 0])
        s.join("fixed", {"copy": self.a}, {"copy": self.b})
        self.assertEqual(s.lines(), [])
        with self.assertRaisesRegex(ValueError, "Está quieta"):
            s.move(self.a, D.HERE)
        s.hold(self.a, False)
        self.assertIn("ninguna pieza quieta", s.lines()[0])
        s.move(self.a, [0, -1, 0, 5, 1, 0, 0, 6, 0, 0, 1, 7])
        self.assertTrue(all(abs(x - y) < 1e-9 for x, y in zip(self.at(self.b), [0, -1, 0, 5, 1, 0, 0, 76, 0, 0, 1, 7])), self.at(self.b))
        # una puerta: el ángulo cuenta alrededor del eje que comparten
        c = s.add_form(self.f)
        s.hold(self.a)
        s.join("axes", self.face(self.a, "cylinder"), self.face(c, "cylinder"))
        j = s.join("angle", self.face(self.a, n=[1, 0, 0]), self.face(c, n=[1, 0, 0]), 0)
        self.assertIn("turn", s.doc["joints"][-1])
        seen = []
        for v in (90, -90):
            s.set_joint(j, angle=v)
            self.assertEqual(s.report.failed, {})
            seen.append([round(x) for x in A.PL.between(self.at(self.a), self.at(c))][:2])
        self.assertEqual(sorted(x[1] for x in seen), [-1, 1])
        s.set_joint(j, angle=400)
        self.assertIn("de −360 a 360", s.report.failed[j])

    def test_what_cannot_be_joined(self):
        s, doc = self.s, copy.deepcopy(self.s.doc)
        flat, hole = self.face(self.a, n=[0, 0, 1]), self.face(self.a, "cylinder")
        with self.assertRaisesRegex(ValueError, "dos piezas distintas"):
            s.join("faces", flat, flat)
        self.assertEqual(s.doc, doc)
        j = s.join("faces", flat, self.face(self.b, "cylinder"))
        self.assertIn("dos caras planas", s.report.failed[j])
        s.undo()
        j = s.join("axes", hole, self.face(self.b, n=[0, 0, 1]))
        self.assertIn("necesita dos cilindros", s.report.failed[j])
        s.undo()
        self.assertEqual(s.doc, doc)
        self.e.kill()                                                                # el motor se puede caer: sigue todo igual y vuelve
        s._ends.clear()
        s.join("axes", hole, self.face(self.b, "cylinder"))
        self.assertEqual(s.report.failed, {})


class Choques(Base):
    def test_touching_is_not_clashing(self):
        s = self.s
        f = self.form("Cubo", lambda p: box(p, 0, 0, 10, 10, 10))
        s.add_form(f)
        b, c = s.add_copy("p1", [1, 0, 0, 10, 0, 1, 0, 0, 0, 0, 1, 0]), s.add_copy("p1", [1, 0, 0, 18, 0, 1, 0, 0, 0, 0, 1, 0])
        r = s.clashes()
        self.assertEqual((r["failed"], [(x["a"], x["b"], x["accepted"]) for x in r["pairs"]]), ([], [(b, c, False)]))
        self.assertAlmostEqual(r["pairs"][0]["volume"], 200, places=6)
        self.assertEqual(r["pairs"][0]["text"], "«Cubo 2» y «Cubo 3» se meten una en otra: 200 mm³ en común")
        for x, y in zip(sum(r["pairs"][0]["bbox"], []), (18, 0, 0, 20, 10, 10)):
            self.assertAlmostEqual(x, y, places=6)
        s.accept(r["pairs"][0])
        self.assertTrue(s.clashes()["pairs"][0]["accepted"])
        s.move(c, [1, 0, 0, 15, 0, 1, 0, 0, 0, 0, 1, 0])                               # ahora se mete más: vuelve a avisar
        self.assertFalse(s.clashes()["pairs"][0]["accepted"])
        s.undo()
        s.accept(r["pairs"][0], False)
        self.assertEqual(s.doc["accepted"], [])
        q = 0.5 ** 0.5
        s.move(c, [q, -q, 0, 20 + 10 * q - 2, q, q, 0, 5 - 10 * q, 0, 0, 1, 0])          # girada 45°: entra una punta de 2 mm, un triángulo de 4 mm²
        self.assertAlmostEqual(s.clashes()["pairs"][0]["volume"], 40, places=6)
        s.move(c, [q, -q, 0, 20 + 10 * q, q, q, 0, 5 - 10 * q, 0, 0, 1, 0])              # solo la toca con el filo
        self.assertEqual(s.clashes()["pairs"], [])
        s.remove(c)
        self.assertEqual(s.clashes()["pairs"], [])

    def test_a_piece_with_two_bodies_and_one_inside_another(self):
        s = self.s
        s.add_form(self.form("Dos", lambda p: (box(p, 0, 0, 10, 10, 10), box(p, 30, 0, 10, 10, 10))))
        s.add_form(self.form("Barra", lambda p: box(p, 2, 2, 40, 2, 2, z=2)))
        r = s.clashes()["pairs"]
        self.assertEqual(len(r), 1)
        self.assertAlmostEqual(r[0]["volume"], (8 + 10) * 4, places=6)
        self.assertEqual([round(v) for v in r[0]["bbox"][1]], [40, 4, 4])

    def test_a_screw_in_its_thread_is_not_a_clash(self):
        """Las roscas se comparan sin hélice: el aro que comparten no cuenta si son la misma y van por el mismo eje."""
        from forms import hardware as HW
        from forms import holes as HO
        from sketch2d import model as M
        s = self.s

        def nut(size, pitch):
            def make(p):
                box(p, -10, -10, 20, 20, 10)
                sk = M.new_sketch()
                M.add_constraint(sk, "fixed", [M.add_point(sk, 0, 0)])
                D.add(p, "hole", sketch=D.add(p, "sketch", plane="XY", offset=10, sketch=sk), **HO.with_thread(HO.plain(), "M", size, pitch, make="tap"))
            return make
        s.add_form(self.form("Placa", nut("M8", 1.25)))
        s.add_form(HW.keep(self.cfg, "screw", "M8", 30))
        c = s.doc["copies"][-1]["id"]

        def at(x, z):
            s.move(c, [1, 0, 0, x, 0, 1, 0, 0, 0, 0, 1, z])
            return s.clashes()
        r = at(0, -12)                                                              # dentro del agujero, por el mismo eje
        self.assertEqual((r["pairs"], r["failed"], [x["label"] for x in r["threads"]]), ([], [], ["M8"]))
        r = at(0, -25)                                                              # baja tanto que la cabeza se mete en la placa: eso sí
        self.assertEqual((len(r["pairs"]), r["threads"]), (1, []))
        self.assertGreater(r["pairs"][0]["volume"], 300)
        self.assertEqual(len(at(1, -12)["pairs"]), 1)                                # torcido de sitio
        s.add_form(self.form("Otra", nut("M6", 1.0)))
        s.move(s.doc["copies"][-1]["id"], [1, 0, 0, 200, 0, 1, 0, 0, 0, 0, 1, 0])
        r = at(200, -12)
        self.assertEqual((len(r["pairs"]), r["threads"]), (1, []))
        self.assertIn("Las roscas no son la misma: M8 y M6", r["pairs"][0]["text"])

    def test_three_hundred(self):
        s = self.s
        s.add_form(self.form("Cubo", lambda p: (box(p, 0, 0, 10, 10, 10), rod(p, "XY", 2, 5, at=(20, 5)))))
        def many(d):
            for i in range(299):
                A.add_copy(d, "p1", [1, 0, 0, (i % 20) * 30.0, 0, 1, 0, (i // 20) * (9.0 if i % 7 == 0 else 10.0), 0, 0, 1, 0])
        s.change("Muchas", many)
        t = time.perf_counter()
        r = s.clashes()
        took = time.perf_counter() - t
        self.assertEqual(r["failed"], [])
        self.assertGreater(len(r["pairs"]), 10)
        self.assertLess(took, 8, f"{took:.2f} s")
        print(f"\n300 piezas: {took:.2f} s, {len(r['pairs'])} choques")

    def test_the_list(self):
        s = self.s
        a = s.add_form(self.form("Base", lambda p: (box(p, 5, 5, 60, 40, 20), p.update(material="roble"))))
        path = self.step("Eje", lambda p: rod(p, "XY", 5, 40))
        for _ in range(4):
            s.add_file(path)
        rows = s.materials()
        self.assertEqual([(r["name"][:4], r["count"], [round(v, 6) for v in r["size"]], r["material"], r["origin"]) for r in rows],
                         [("Base", 1, [60, 40, 20], "roble", "FORMS · Base"), ("Eje ", 4, [10, 10, 40], "", "Eje.step")])
        self.assertAlmostEqual(rows[1]["volume"], 3.141592653589793 * 1000, places=5)
        s.move(s.doc["copies"][1]["id"], [0, -1, 0, 5, 1, 0, 0, 6, 0, 0, 1, 7])
        self.assertEqual(s.materials(), rows)                                        # colocarla no cambia sus medidas
        os.remove(os.path.join(s.folder, A.PIECES, s.doc["parts"][0]["link"]["sig"] + ".json"))
        r = s.materials()[0]
        self.assertEqual((r["size"], r["count"]), (None, 1))
        self.assertIn("está dañado", r["error"])
        self.assertIn("está dañado", s.clashes()["failed"][0])
        self.assertTrue(a)


if __name__ == "__main__":
    unittest.main()
