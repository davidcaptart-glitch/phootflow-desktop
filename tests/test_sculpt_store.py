"""SCULPT · guardar, abrir lo dañado y exportar."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402  (nunca QGuiApplication: tumba a las pruebas con ventanas que vayan detrás)

from sculpt import brush as B  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import export as X  # noqa: E402
from sculpt import mesh as M  # noqa: E402
from sculpt import store as ST  # noqa: E402
from sculpt.scene import scene  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402
from tests.sculpt_drawing import circle  # noqa: E402

app = QApplication.instance() or QApplication([])


def face(name="Cara"):
    doc = D.new_doc(name)
    doc["detail"] = 3.0
    doc["parts"] = [{"id": "p1", "name": "Cara", "rings": [np.array(circle(50))], "recipe": {"thickness": 40}, "color": "#F0C0A0"},
                    {"id": "p2", "name": "Ojo", "rings": [np.array(circle(9, (15, 10)))], "recipe": {"thickness": 6}, "seat": "wrap", "on": "p1",
                     "detail": 1.5}]
    return D.Model(D.normalize(doc))


def touch(m, pid="p1", kind="inflate", x=15.0):
    s = B.Sculptor(m, pid)
    h = s.pick((x, 10, 300), (0, 0, -1))
    return s.stroke(B.Brush(kind, 8, 1.0), h["point"], h["normal"]).end()


def zero(path):
    n = os.path.getsize(path)
    with open(path, "wb") as f:
        f.write(b"\0" * n)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name

    def blob(self, m, pid):
        d = json.loads(Path(ST.STORE.path_of(self.cfg, m.doc["id"])).read_text("utf-8"))
        sha = next(p for p in d["parts"] if p["id"] == pid)["geo"]["sha"]
        return os.path.join(ST.STORE.project_dir(self.cfg, m.doc["id"]), "mallas", sha + ".npz")


class TestGuardar(Base):
    def test_ida_y_vuelta_con_lo_esculpido(self):
        m = face()
        touch(m)
        touch(m, "p2")
        touch(m, kind="mask", x=-20)
        ST.save(self.cfg, m)
        n, notes = ST.open(self.cfg, m.doc["id"])
        self.assertEqual(notes, "")
        self.assertEqual(n.made, {"plan": 0, "base": 0})  # se abre sin rehacer nada
        for pid in ("p1", "p2"):
            a, b = m.mesh(pid), n.mesh(pid)
            np.testing.assert_allclose(a["pos"], b["pos"], atol=1e-5)
            np.testing.assert_allclose(a["mask"], b["mask"], atol=1e-6)
            np.testing.assert_array_equal(a["tri"], b["tri"])
            self.assertTrue(n.sculpted(b))
        self.assertEqual(n.change("p1", color="#112233"), [])
        self.assertEqual(n.made["base"], 0)
        self.assertTrue(n.change("p1", thickness=50))     # avisa de que lo esculpido se ha vuelto a poner
        self.assertTrue(n.sculpted(n.mesh("p1")))

    def test_solo_se_escribe_lo_que_cambia(self):
        m = face()
        ST.save(self.cfg, m)
        f = os.path.dirname(self.blob(m, "p1"))
        self.assertEqual(len(os.listdir(f)), 2)
        before = {n: os.path.getmtime(os.path.join(f, n)) for n in os.listdir(f)}
        touch(m, "p2")
        ST.save(self.cfg, m)
        self.assertEqual(len(os.listdir(f)), 3)
        for n, t in before.items():
            self.assertEqual(os.path.getmtime(os.path.join(f, n)), t)
        self.assertEqual(ST.tidy(self.cfg, m.doc["id"]), 0)               # reciente: se queda
        self.assertEqual(ST.tidy(self.cfg, m.doc["id"], older=-1), 0)     # la usa la primera versión
        v = ST.STORE.versions_dir(self.cfg, m.doc["id"])
        for n in os.listdir(v):
            os.remove(os.path.join(v, n))
        self.assertEqual(ST.tidy(self.cfg, m.doc["id"], older=-1), 1)
        self.assertEqual(ST.open(self.cfg, m.doc["id"])[1], "")

    def test_autoguardado_y_copia(self):
        m = face()
        ST.save(self.cfg, m)
        self.assertIsNone(ST.recovery(self.cfg, m.doc["id"]))
        touch(m)
        a = ST.autosave(self.cfg, m)
        os.utime(a, (os.path.getmtime(a) + 5,) * 2)
        r = ST.recovery(self.cfg, m.doc["id"])
        self.assertTrue(r.sculpted(r.mesh("p1")))
        c = ST.duplicate(self.cfg, m)
        self.assertNotEqual(c.doc["id"], m.doc["id"])
        n, notes = ST.open(self.cfg, c.doc["id"])
        self.assertEqual((notes, n.sculpted(n.mesh("p1"))), ("", True))
        self.assertEqual({r["name"] for r in ST.listing(self.cfg)}, {"Cara", "Cara (copia)"})


class TestDañado(Base):
    def test_json_a_ceros_o_a_medias(self):
        for how in ("ceros", "medias"):
            m = face(how)
            touch(m)
            path = ST.save(self.cfg, m)                   # deja también una versión
            if how == "ceros":
                zero(path)
            else:
                raw = Path(path).read_bytes()
                Path(path).write_bytes(raw[:len(raw) // 2])
            self.assertEqual(next(r for r in ST.listing(self.cfg) if r["id"] == m.doc["id"])["state"], "damaged")
            n, notes = ST.open(self.cfg, m.doc["id"])
            self.assertIn("estaba dañado: se ha abierto la versión", notes)
            self.assertTrue(n.sculpted(n.mesh("p1")))
            self.assertTrue([f for f in os.listdir(os.path.dirname(path)) if ".dañado-" in f])
            self.assertEqual(ST.open(self.cfg, m.doc["id"])[1], "")       # ya está arreglado

    def test_sin_nada_bueno(self):
        m = face()
        path = ST.save(self.cfg, m, version=False)
        zero(path)
        with self.assertRaisesRegex(ValueError, "ninguna versión buena"):
            ST.open(self.cfg, m.doc["id"])
        self.assertTrue(os.path.exists(path))

    def test_malla_esculpida_dañada_vuelve_de_la_version(self):
        m = face()
        touch(m)
        ST.save(self.cfg, m)
        good = m.mesh("p1")["pos"].copy()
        touch(m, x=-20)
        m.change("p2", color="#00FF00")
        ST.save(self.cfg, m, version=False)
        zero(self.blob(m, "p1"))
        n, notes = ST.open(self.cfg, m.doc["id"])
        self.assertIn("«Cara» estaba dañado: vuelve como estaba en la versión", notes)
        np.testing.assert_allclose(n.mesh("p1")["pos"], good, atol=1e-5)
        self.assertEqual(D.get(n.doc, "p2")["color"], "#00FF00")          # lo demás, lo último
        self.assertEqual(ST.open(self.cfg, m.doc["id"])[1], "")

    def test_malla_dañada_sin_copia(self):
        m = face()
        touch(m)
        ST.save(self.cfg, m)
        zero(self.blob(m, "p1"))
        n, notes = ST.open(self.cfg, m.doc["id"])
        self.assertIn("recién hecha del dibujo", notes)
        self.assertFalse(n.sculpted(n.mesh("p1")))
        self.assertTrue(M.closed(n.mesh("p1")["tri"]))

    def test_malla_sin_esculpir_se_rehace_sin_ruido(self):
        m = face()
        ST.save(self.cfg, m)
        zero(self.blob(m, "p1"))
        n, notes = ST.open(self.cfg, m.doc["id"])
        self.assertEqual(notes, "")
        np.testing.assert_allclose(n.mesh("p1")["pos"], m.mesh("p1")["pos"], atol=1e-5)

    def test_textura_dañada(self):
        m, _d = SD.model(self.cfg, 6.0)
        ST.save(self.cfg, m)
        f = os.path.join(ST.STORE.project_dir(self.cfg, m.doc["id"]), "tex")
        zero(os.path.join(f, os.listdir(f)[0]))
        n, notes = ST.open(self.cfg, m.doc["id"])
        self.assertIn("se queda en un color liso", notes)
        self.assertEqual(len(scene(n)["nodes"]), 15)

    def test_version_mas_nueva_no_se_toca(self):
        m = face()
        path = ST.save(self.cfg, m)
        d = json.loads(Path(path).read_text("utf-8"))
        d["version"] = 99
        Path(path).write_text(json.dumps(d), "utf-8")
        raw = Path(path).read_bytes()
        with self.assertRaises(D.Newer):
            ST.open(self.cfg, m.doc["id"])
        self.assertEqual(Path(path).read_bytes(), raw)

    def test_mallas_que_no_cuadran(self):
        m = face().mesh("p1")
        self.assertEqual(len(ST.unpack(ST.pack(m))["tri"]), len(m["tri"]))
        for bad in ({"tri": m["tri"][1:], "side": m["side"][1:]}, {"rest": m["rest"][:-1], "pos": m["pos"][:-1], "mask": m["mask"][:-1]},
                    {"rest": m["rest"] * np.nan, "pos": m["pos"] * np.nan}):
            with self.assertRaises(ValueError):
                ST.unpack(ST.pack({**m, **bad}))
        for raw in (b"", b"\0" * 900, ST.pack(m)[:500]):
            with self.assertRaises(ValueError):
                ST.unpack(raw)


class TestExportar(Base):
    def test_todos_los_formatos(self):
        m, _d = SD.model(self.cfg, 5.0)
        got = [X.export(m, os.path.join(self.cfg, "Brote ñ" + e)) for e in X.FORMATS]
        for r in got:
            self.assertEqual(r["parts"], 15)
            self.assertEqual(r["tris"], got[0]["tris"])
            self.assertTrue(all(os.path.getsize(f) for f in r["files"]))
        self.assertIn("15 cuerpos sueltos", got[2]["notes"][0])
        self.assertFalse([f for f in os.listdir(self.cfg) if f.startswith(".sculpt-")])
        again = X.export(m, got[1]["files"][0])           # encima de lo suyo, los mismos archivos
        self.assertEqual(again["files"], got[1]["files"])

    def test_obj_no_pisa_archivos_de_otros(self):
        m = face()
        own = os.path.join(self.cfg, "cara.mtl")
        Path(own).write_text("mío", "utf-8")
        r = X.export(m, os.path.join(self.cfg, "cara.obj"))
        self.assertEqual(Path(own).read_text("utf-8"), "mío")
        self.assertIn("cara-2.mtl", [os.path.basename(f) for f in r["files"]])
        self.assertEqual(X.export(m, os.path.join(self.cfg, "cara.obj"))["files"], r["files"])

    def test_si_no_se_lee_bien_no_se_da_por_bueno(self):
        m = face()
        path = os.path.join(self.cfg, "cara.stl")
        Path(path).write_bytes(b"lo de antes")

        def cut(p, pos, tri, real=X.FE.write_stl):
            real(p, pos, tri)
            with open(p, "r+b") as f:
                f.truncate(os.path.getsize(p) - 50)

        def moved(p, pos, tri, real=X.FE.write_stl):
            real(p, pos * 1.01, tri)
        for bad in (cut, moved):
            with mock.patch.object(X.FE, "write_stl", bad), self.assertRaises(X.ExportError):
                X.export(m, path)
            self.assertEqual(Path(path).read_bytes(), b"lo de antes")

    def test_solo_lo_visible_y_nombres_repetidos(self):
        m = face()
        m.change("p1", name="Ojo")
        self.assertEqual(X.export(m, os.path.join(self.cfg, "a.obj"))["parts"], 2)
        m.change("p2", visible=False)
        self.assertEqual(X.export(m, os.path.join(self.cfg, "a.glb"))["parts"], 1)
        m.change("p1", visible=False)
        with self.assertRaises(X.ExportError):
            X.export(m, os.path.join(self.cfg, "a.glb"))
        with self.assertRaises(X.ExportError):
            X.export(m, os.path.join(self.cfg, "a.fbx"))

    def test_avisa_si_se_atraviesa(self):
        m = face()
        s = B.Sculptor(m, "p1")
        st = s.stroke(B.Brush("grab", 12), s.pick((0, 0, 300), (0, 0, -1))["point"])
        st.move((0, 0, -60))
        st.end()
        self.assertIn("«Cara»", " ".join(X.export(m, os.path.join(self.cfg, "a.glb"))["notes"]))


class TestOcupado(unittest.TestCase):
    def test_si_otro_lo_esta_leyendo_se_espera(self):
        from unittest import mock
        m, real, n = D.Model(D.new_doc("x")), ST.STORE.save, []

        def busy(*a):
            n.append(1)
            if len(n) < 3:
                raise PermissionError(5, "Acceso denegado")
            return real(*a)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ST.STORE, "save", busy), mock.patch.object(ST.time, "sleep"):
            self.assertTrue(os.path.isfile(ST.save(tmp, m)))
            self.assertEqual(len(n), 3)
            with mock.patch.object(ST.STORE, "save", side_effect=PermissionError(5, "x")), self.assertRaises(PermissionError):
                ST.save(tmp, m)


if __name__ == "__main__":
    unittest.main()
