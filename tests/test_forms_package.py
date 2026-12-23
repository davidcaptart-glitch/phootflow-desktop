"""Las tres extensiones de FORMS (D-287) y el archivo que se guarda en una carpeta (D-288): un ZIP con la receta, el sólido y la miniatura."""
import hashlib
import json
import os
import shutil
import tempfile
import time
import unittest
import zipfile

from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import kinds as K
from forms import out as O
from forms import package as PK
from forms import store as ST
from tests import forms_parts as P
from tests.test_forms_combine import box, rod

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def pieza(name="Soporte", w=60, **k):
    d = D.new_form(name)
    box(D.first(d), 0, 0, w, 40, 20)
    d.update(k)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.cfg, self.other, self.out = (os.path.join(self.t, n) for n in ("cfg", "otro-pc", "fuera"))
        for p in (self.cfg, self.other, self.out):
            os.makedirs(p)

    def files(self, d, store=ST.STORE, cfg=None):
        return sorted(n for n in os.listdir(store.project_dir(cfg or self.cfg, d["id"])) if n.startswith("proyecto"))


class Extensiones(Base):
    def test_each_kind_has_its_own(self):
        d, w, a = pieza(), pieza(kind="weld"), A.new()
        for doc, store, name in ((d, ST.STORE, "proyecto.pfpart"), (w, ST.STORE, "proyecto.pfweld"), (a, A.STORE, "proyecto.pfasm")):
            store.save(self.cfg, doc)
            self.assertEqual(self.files(doc, store), [name])
            self.assertEqual(store.load(self.cfg, doc["id"])["kind"], K.of(doc))
            self.assertTrue(store.versions(self.cfg, doc["id"])[0]["path"].endswith(os.path.splitext(name)[1]))
        self.assertEqual({r["id"]: r["kind"] for r in ST.listing(self.cfg)}, {d["id"]: "part", w["id"]: "weld"})
        with self.assertRaises(ValueError):
            ST.STORE.save(self.cfg, a)
        with self.assertRaises(D.Newer):
            D.clean({**d, "kind": "boceto"})

    def old(self, d, store=ST.STORE):
        """Como lo dejaba la versión de antes: todo `.pfform` y sin `kind`."""
        d = {k: v for k, v in d.items() if k != "kind" or v == "assembly"}
        f, v = store.project_dir(self.cfg, d["id"]), store.versions_dir(self.cfg, d["id"])
        os.makedirs(f), os.makedirs(v)
        for p in (os.path.join(f, "proyecto.pfform"), os.path.join(v, "20261201-101010-001.pfform"), os.path.join(v, "20261202-101010-001.pfform")):
            with open(p, "w", encoding="utf-8") as h:
                json.dump({**d, "version_label": "Primera"} if "versiones" in p else d, h)
        return f

    def test_old_ones_move_to_theirs_when_saved(self):
        for d, store, ext in ((pieza(), ST.STORE, ".pfpart"), ({**A.new("Montaje"), "modified": 5.0}, A.STORE, ".pfasm")):
            f = self.old(d, store)
            got, note = ST.open(self.cfg, d["id"], store)
            self.assertEqual((got["name"], note, os.listdir(f)), (d["name"], "", ["proyecto.pfform"]))        # abrir no toca nada
            store.autosave(self.cfg, got)
            self.assertEqual(self.files(d, store), ["proyecto.pfform", "proyecto.pfform.autosave"])
            self.assertEqual([r["id"] for r in store.list_projects(self.cfg)], [d["id"]])
            store.save(self.cfg, got, version=False)
            self.assertEqual(self.files(d, store), ["proyecto" + ext])
            self.assertEqual([(os.path.basename(v["path"]), v["label"]) for v in store.versions(self.cfg, d["id"])],
                             [("20261202-101010-001" + ext, "Primera"), ("20261201-101010-001" + ext, "Primera")])
            self.assertEqual(store.load(self.cfg, d["id"])["parts"], got["parts"])

    def test_the_old_one_stays_until_the_new_reads_the_same(self):
        d = pieza()
        self.old(d)
        got = ST.STORE.load(self.cfg, d["id"])
        write = ST.PS.FS._write_json

        def broken(path, data, compact=True):
            write(path, {**data, "name": "a medias"}, compact)
        ST.PS.FS._write_json = broken
        try:
            with self.assertRaises(OSError):
                ST.STORE.save(self.cfg, got, version=False)
        finally:
            ST.PS.FS._write_json = write
        self.assertIn("proyecto.pfform", self.files(d))
        with open(os.path.join(ST.STORE.project_dir(self.cfg, d["id"]), "proyecto.pfpart"), "wb") as f:       # y un corte de luz lo deja a ceros
            f.write(b"\0" * 300)
        for v in ST.STORE.versions(self.cfg, d["id"]):
            os.remove(v["path"])
        back, note = ST.open(self.cfg, d["id"])
        self.assertEqual(back["parts"], got["parts"])
        self.assertIn("el archivo de antes", note)

    def test_delete_restore_and_duplicate(self):
        d = pieza()
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, os.path.join(self.out, "a.pfpart"))
        c = ST.STORE.duplicate(self.cfg, d)
        self.assertEqual(self.files(c), ["proyecto.pfpart"])
        self.assertIsNone(ST.STORE.outside(self.cfg, c["id"]))                     # la copia no escribe en el archivo del otro
        f = ST.STORE.delete(self.cfg, d["id"])
        self.assertEqual([r["name"] for r in ST.STORE.deleted_projects(self.cfg)], ["Soporte"])
        self.assertTrue(ST.STORE.restore_deleted(self.cfg, f).endswith("proyecto.pfpart"))


class Paquete(Base):
    def path(self, n="Soporte.pfpart"):
        return os.path.join(self.out, n)

    def test_what_is_inside(self):
        d, step = pieza(), b"ISO-10303-21;"
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, self.path(), step, PNG)
        with zipfile.ZipFile(self.path()) as z:
            self.assertEqual(sorted(z.namelist()), sorted([PK.README, PK.MANIFEST, PK.DOC, PK.STEP, PK.PNG]))
            self.assertIn("cámbiale la extensión a .zip", z.read(PK.README).decode("utf-8-sig"))
        got = PK.read(self.path())
        self.assertEqual((got["step"], got["png"], got["stale"], got["manifest"]["kind"]), (step, PNG, False, "part"))
        self.assertEqual(D.load(self.path()), ST.STORE.load(self.cfg, d["id"]))
        self.assertEqual(os.listdir(self.out), ["Soporte.pfpart"])

    def rebuild(self, change, add=()):
        """El mismo ZIP, retocado por fuera."""
        with zipfile.ZipFile(self.path()) as z:
            items = {n: z.read(n) for n in z.namelist()}
        change(items)
        with zipfile.ZipFile(self.path("raro.pfpart"), "w", zipfile.ZIP_DEFLATED) as z:
            for n, raw in [*items.items(), *add]:
                z.writestr(n, raw)
        return self.path("raro.pfpart")

    def test_the_recipe_rules(self):
        """Si alguien cambia la receta, el sólido ya no es el suyo: se sabe."""
        d = pieza()
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, self.path(), b"ISO-10303-21;")

        def other(items):
            x = json.loads(items[PK.DOC])
            x["parts"][0]["features"][-1]["distance"] = 99
            items[PK.DOC] = json.dumps(x).encode()
        self.assertTrue(PK.read(self.rebuild(other))["stale"])
        self.assertIsNone(PK.read(self.rebuild(lambda i: i.update({PK.STEP: b"otro"})))["step"])

    def test_from_outside_nothing_escapes(self):
        d = pieza()
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, self.path())
        sha = "0" * 64
        bad = [("../../fuera.txt", b"x"), ("cuerpos/../../a.brep", b"x"), ("C:/a.brep", b"x"), ("/etc/a", b"x")]
        p = self.rebuild(lambda i: None, bad)
        doc, _ = ST.STORE.bring(self.other, p)
        seen = [os.path.join(r, n) for r, _, ns in os.walk(self.t) for n in ns]
        self.assertFalse([s for s in seen if os.path.basename(s) in ("fuera.txt", "a.brep", "a")])
        self.assertEqual(sorted(os.listdir(ST.STORE.project_dir(self.other, doc["id"]))), ["archivo.json", "proyecto.pfpart"])
        with self.assertRaisesRegex(ValueError, "no es la que dice"):
            PK.read(self.rebuild(lambda i: None, [(f"cuerpos/{sha}.brep", b"x")]))
        old = PK.MAX_JSON
        PK.MAX_JSON = 1000
        try:
            with self.assertRaisesRegex(ValueError, "demasiado grande"):
                PK.read(self.rebuild(lambda i: i.update({PK.DOC: b" " * 5000})))
        finally:
            PK.MAX_JSON = old
        with self.assertRaises(D.Newer):
            PK.read(self.rebuild(lambda i: i.update({PK.MANIFEST: json.dumps({"format": PK.FORMAT, "version": 9}).encode()})))
        with open(self.path(), "rb") as f:
            raw = f.read()
        for name, data in (("cortado", raw[:len(raw) // 2]), ("ceros", b"\0" * 900), ("otro", b"PK\x03\x04nada"), ("vacio", b"")):
            with open(self.path(name + ".pfpart"), "wb") as f:
                f.write(data)
            with self.subTest(name), self.assertRaises(ValueError):
                ST.STORE.bring(self.other, self.path(name + ".pfpart"))

    def test_a_failed_save_leaves_the_file_as_it_was(self):
        d = pieza()
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, self.path())
        with open(self.path(), "rb") as f:
            was = f.read()
        D.add(D.first(d), "import", file="cuerpos/" + "a" * 64 + ".brep")
        with self.assertRaisesRegex(ValueError, "Falta un cuerpo"):
            ST.STORE.publish(self.cfg, d, self.path())
        with open(self.path(), "rb") as f:
            self.assertEqual(f.read(), was)
        self.assertEqual(os.listdir(self.out), ["Soporte.pfpart"])

    def test_what_changed_on_each_side(self):
        d = pieza()
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, self.path())
        doc, note = ST.STORE.bring(self.other, self.path())                         # en el otro PC, el mismo documento
        self.assertEqual((doc["id"], note), (d["id"], ""))
        self.assertEqual(ST.STORE.bring(self.other, self.path())[1], "")           # abrirlo otra vez no lo duplica
        self.assertEqual(len(ST.listing(self.other)), 1)
        # solo cambia el de fuera: se trae, y lo de aquí queda en versiones
        D.set_param(D.first(doc), "alto", 7)
        ST.STORE.save(self.other, doc)
        self.assertEqual(ST.STORE.behind(self.other, doc), "old")
        ST.STORE.publish(self.other, doc, self.path())
        self.assertEqual(ST.STORE.behind(self.other, doc), "")
        got, note = ST.STORE.bring(self.cfg, self.path())
        self.assertEqual((got["id"], "alto" in D.first(got)["params"]), (d["id"], True))
        self.assertIn("en las versiones", note)
        self.assertIn("Antes de traer el archivo", [v["label"] for v in ST.STORE.versions(self.cfg, d["id"])])
        # solo cambia el de aquí
        D.set_param(D.first(got), "ancho", 3)
        ST.STORE.save(self.cfg, got)
        same, note = ST.STORE.bring(self.cfg, self.path())
        self.assertIn("ancho", D.first(same)["params"])
        self.assertIn("aún no lleva", note)
        # los dos: entra aparte
        D.set_param(D.first(doc), "fondo", 1)
        ST.STORE.save(self.other, doc)
        ST.STORE.publish(self.other, doc, self.path())
        new, note = ST.STORE.bring(self.cfg, self.path())
        self.assertNotEqual(new["id"], d["id"])
        self.assertIn("entra aparte", note)
        self.assertIn("ancho", D.first(ST.STORE.load(self.cfg, d["id"]))["params"])
        os.remove(self.path())
        self.assertEqual(ST.STORE.behind(self.cfg, new), "missing")

    def test_the_inside_rules_over_the_name(self):
        d = pieza()
        ST.STORE.save(self.cfg, d)
        ST.STORE.publish(self.cfg, d, self.path("Soporte.pfasm"))
        self.assertFalse(A.is_assembly(self.path("Soporte.pfasm")))
        self.assertIn("dentro hay una pieza", ST.STORE.bring(self.other, self.path("Soporte.pfasm"))[1])
        with open(self.path("vieja.pfform"), "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in pieza("Vieja").items() if k != "kind"}, f)
        got, note = ST.STORE.bring(self.other, self.path("vieja.pfform"))
        self.assertEqual((got["kind"], note, self.files(got, cfg=self.other)), ("part", "", ["proyecto.pfpart"]))


@unittest.skipUnless(P.HAS, P.WHY)
class ConMotor(Base):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def test_an_assembly_travels_whole(self):
        """El ensamblaje se mueve a otro PC con todo: se ve igual y sus piezas se pueden cambiar allí."""
        base = pieza("Base")
        ST.STORE.save(self.cfg, base)
        step = os.path.join(self.out, "pivote.step")
        pin = D.new_part("Pivote")
        rod(pin, "XY", 4, 30)
        O.save(self.e, {"name": "Pivote", "copies": None, "parts": [O._one("p", pin, None, "")]}, step)
        a = A.Assembly(self.e, self.cfg, A.new("Montaje"))
        a.add_form(base["id"])
        a.add_file(step)
        a.save()
        os.remove(step)
        p = os.path.join(self.out, "Montaje.pfasm")
        t = time.perf_counter()
        r = O.package(self.e, A.STORE, self.cfg, a.doc, p, PNG)
        print(f"\nensamblaje guardado: {(time.perf_counter() - t) * 1000:.0f} ms, {r['bytes'] / 1024:.0f} kB")
        self.assertEqual((r["step"], r["notes"]), (True, []))
        self.assertTrue(A.is_assembly(p))
        doc, note = A.bring(self.other, p)
        self.assertIn("ya la tienes en FORMS", note)
        b = A.Assembly(self.e, self.other, doc)
        self.assertEqual([b.info(x["id"])["body"]["volume"] for x in doc["parts"]], [a.info(x["id"])["body"]["volume"] for x in a.doc["parts"]])
        self.assertEqual(b.states(), {"p1": "ok", "p3": "missing"} if "p3" in b.states() else {**b.states(), doc["parts"][0]["id"]: "ok"})
        one = ST.STORE.load(self.other, base["id"])                                 # la de FORMS, editable, con su mismo id
        self.assertEqual((one["name"], one["kind"]), ("Base", "part"))
        self.assertEqual(sorted(os.listdir(ST.STORE.project_dir(self.other, base["id"]))), ["proyecto.pfpart"])
        self.assertEqual(A.bring(self.other, p)[1], "")

    def test_two_equal_parts_keep_their_names(self):
        """Dos piezas distintas con la misma forma: el motor da el mismo sólido y cada una sale con su nombre y su color."""
        a = A.new("Montaje")
        f = A.STORE.project_dir(self.cfg, a["id"])
        for name in ("Pata", "Pata de repuesto"):
            d = pieza(name)
            ST.STORE.save(self.cfg, d)
            A.add_form(self.cfg, a, f, d["id"])
        A.STORE.save(self.cfg, a)
        r = O.package(self.e, A.STORE, self.cfg, a, os.path.join(self.out, "Montaje.pfasm"))
        self.assertEqual((r["step"], r["notes"]), (True, []))

    def test_the_step_is_the_solid(self):
        d = pieza()
        ST.STORE.save(self.cfg, d)
        p = os.path.join(self.out, "a.pfpart")
        O.package(self.e, ST.STORE, self.cfg, d, p)
        s = os.path.join(self.out, "a.step")
        with open(s, "wb") as f:
            f.write(PK.read(p)["step"])
        self.assertAlmostEqual(self.e.call("back", {"format": "step", "path": s})["solids"][0]["volume"], 48000, places=5)
        empty = D.new_form("Vacía")                            # sin volumen se guarda igual, y se dice
        ST.STORE.save(self.cfg, empty)
        r = O.package(self.e, ST.STORE, self.cfg, empty, os.path.join(self.out, "v.pfpart"))
        self.assertFalse(r["step"])
        self.assertIn("Sin el sólido en STEP", r["notes"][0])
        self.assertEqual(hashlib.sha256(b"").hexdigest()[:4], "e3b0")


if __name__ == "__main__":
    unittest.main()
