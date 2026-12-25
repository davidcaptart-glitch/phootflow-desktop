"""Dos dibujos de VECTOR nunca comparten píxeles: pintar en una copia deja el original igual byte a byte, y al revés."""
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

app = QApplication.instance() or QApplication([])

import vector  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_raster as VRA  # noqa: E402
import vector_symbols as VSYM  # noqa: E402


def files(path):
    """El dibujo y todas las teselas que usa: {archivo: huella}."""
    with open(path, encoding="utf-8") as f:
        out = [path] + [os.path.join(n["src"], t) for n in VRA.everywhere(json.load(f)) if n.get("src") for t in os.listdir(n["src"])]
    got = {}
    for p in out:
        with open(p, "rb") as f:
            got[p] = hashlib.sha256(f.read()).hexdigest()
    return got


def filled(color):
    n = VRA.make(0, 0, 64, 64)
    a = np.zeros((64, 64, 4), np.uint8)
    a[10:40, 10:40] = color
    VRA.from_rgba(n, a)
    return n


class Copies(unittest.TestCase):
    def setUp(self):
        VRA.forget()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.v = vector.VectorView(self.tmp)
        self.v.new_document(ask=False)
        self.addCleanup(self._close)

    def _close(self):
        self.v.close()
        self.v.deleteLater()
        app.processEvents()

    def fill(self):
        """Una pintura suelta, un objeto con máscara de pintura y un símbolo con pintura y dos copias."""
        v = self.v
        r = VM.rect(100, 0, 60, 60)
        r["mask"] = filled((255, 255, 255, 255))
        g = VM.group([filled((0, 0, 255, 255))])
        kids = VM.layers(v.doc)[0]["children"]
        v.canvas.do("x", lambda tx: [tx.append(kids, n) for n in (filled((255, 0, 0, 255)), r, g)])
        v.canvas.do("x", lambda tx: VSYM.create(tx, v.doc, [g["id"]], "Sello"))
        sid = next(iter(VSYM.symbols(v.doc)))
        v.canvas.do("x", lambda tx: VSYM.place(tx, v.doc, sid))
        v.save_now()
        return v.path

    def paint(self, n):
        """Cambia los píxeles de esa pintura."""
        px = VRA.pixels(n)
        for k in list(px.surface.tiles):
            px.surface.tiles[k] = px.surface.tiles[k] // 2
            px.touch([k])
        self.v.canvas.do("Pintar", lambda tx: tx.set(n, "rev", n.get("rev", 0) + 1))

    def paint_all(self):
        nodes = VRA.raster_nodes(self.v.doc)
        self.assertGreaterEqual(len(nodes), 3)
        for n in nodes:
            self.paint(n)
        self.assertTrue(self.v.history.dirty)
        self.v.save_now()
        self.assertFalse(self.v.history.dirty)

    def both_ways(self, a, b):
        """Pintar en `b` no cambia `a`, ni pintar en `a` cambia `b`; y lo pintado sigue al volver a abrir."""
        for mine, other in ((b, a), (a, b)):
            was = files(other)
            self.assertTrue(self.v.open_path(mine))
            self.paint_all()
            want = [VRA.flatten(n)[0].tolist() for n in VRA.raster_nodes(self.v.doc)]
            self.assertEqual(files(other), was)
            VRA.forget()
            self.assertEqual([VRA.flatten(n)[0].tolist() for n in VRA.raster_nodes(VM.load(mine))], want)
        self.assertFalse(set(files(a)) & set(files(b)))

    def test_duplicar_el_documento(self):
        a = self.fill()
        was = files(a)
        self.v.duplicate_document()
        b = self.v.path
        self.assertNotEqual(a, b)
        self.assertEqual(files(a), was)
        self.assertFalse(set(files(a)) & set(files(b)))
        self.both_ways(a, b)

    def test_guardar_como(self):
        a, b = self.fill(), os.path.join(self.tmp, "otra", "b.pfvector")
        os.makedirs(os.path.dirname(b))
        was, keep = files(a), QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *_a, **_k: (b, ""))
        try:
            self.v.save_as()
        finally:
            QFileDialog.getSaveFileName = keep
        self.paint_all()                                       # se sigue en la misma ventana, sin volver a abrir
        self.assertEqual(files(a), was)
        self.both_ways(a, b)

    def old_copy(self, a):
        """Como los dejaba «Duplicar» antes: los dos dibujos con los mismos ids y las mismas carpetas."""
        d = VM.load(a)
        for n in VRA.everywhere(d):
            n.pop("own", None)
        VM.save(d, a)
        b = os.path.join(os.path.dirname(a), "vieja (copia).pfvector")
        VM.save(copy.deepcopy(d), b)
        return b

    def test_copias_guardadas_de_antes(self):
        a = self.fill()
        b = self.old_copy(a)
        self.assertTrue(set(files(a)) & set(files(b)))
        self.both_ways(a, b)

    def test_copia_de_antes_abierta_sin_pintar(self):
        """Abrirla y cambiar otra cosa no copia pinturas ni toca nada del otro."""
        a = self.fill()
        b = self.old_copy(a)
        was, folders = files(a), len(os.listdir(os.path.join(self.v.dir, "recursos", "raster")))
        ids = []
        for _ in range(2):
            self.v.open_path(b)
            ids.append([n["id"] for n in VRA.raster_nodes(self.v.doc)])
            self.v.canvas.do("x", lambda tx: tx.set(self.v.doc, "name", "otro" + str(len(ids))))
            self.v.save_now()
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(files(a), was)
        self.assertEqual(len(os.listdir(os.path.join(self.v.dir, "recursos", "raster"))), folders)

    def test_copia_hecha_en_el_explorador(self):
        a = self.fill()
        b = os.path.join(self.tmp, "suelta.pfvector")
        shutil.copyfile(a, b)
        was = files(a)
        self.v.open_path(b)
        self.paint_all()
        self.assertEqual(files(a), was)
        self.both_ways(a, b)

    def test_duplicar_un_proyecto_de_tattoo(self):
        import flow_assets as FA
        import tattoo.model as TM
        import tattoo.store as TS
        import work_copy as WC
        d = TM.new_project("A")
        rec = TM.new_vector_design(d, TS.designs_dir(self.tmp, d["id"]), "Rosa", 80, 80)
        a = TM.design_asset(d, rec)["path"]
        self.v.open_path(a)
        self.fill()                                             # pintura, máscara y símbolo
        FA.update_link(d, rec["asset"])
        TS.save(self.tmp, d)
        was = files(a)
        c = TS.duplicate(self.tmp, d)
        b = TM.design_asset(c, TM.design(c, rec["id"]))["path"]
        self.assertEqual(files(a), was)
        self.assertFalse(set(files(a)) & set(files(b)))
        self.assertEqual([VRA.flatten(n)[0].tolist() for n in VRA.raster_nodes(VM.load(b))],
                         [VRA.flatten(n)[0].tolist() for n in VRA.raster_nodes(VM.load(a))])
        self.assertEqual((c["assets"][rec["asset"]]["mtime"], c["assets"][rec["asset"]]["size"]), FA._stat(b))
        self.v.open_path(a)                                     # el fallo: pintar en el original antes de tocar la copia
        copy_ = files(b)
        self.paint_all()
        self.assertEqual(files(b), copy_)
        self.both_ways(a, b)
        res = os.path.join(self.v.dir, "recursos", "raster")    # la copia de los atajos pasa por aquí: una carpeta por pintura, sin sobras
        n = len(os.listdir(res))
        WC.copy_work(self.tmp, TS.path_of(self.tmp, d["id"]))
        self.assertEqual(len(os.listdir(res)) - n, len({x["src"] for x in VRA.everywhere(VM.load(a))}))
        # sin sitio en el disco: ni media copia
        keep, before = VRA.separate, len(TS.list_projects(self.tmp))
        VRA.separate = lambda *_a, **_k: (_ for _ in ()).throw(OSError("lleno"))
        try:
            with self.assertRaises(OSError):
                TS.duplicate(self.tmp, d)
        finally:
            VRA.separate = keep
        self.assertEqual((len(TS.list_projects(self.tmp)), len(os.listdir(TS.projects_dir(self.tmp)))), (before, before))

    def test_duplicar_un_objeto_con_mascara(self):
        self.fill()
        v = self.v
        r = next(n for n in VM.layers(v.doc)[0]["children"] if n.get("mask"))
        v.canvas.set_selection([r["id"]])
        import actions.bind as AB
        AB.run("vector.edit.duplicate")
        m1, m2 = [n["mask"] for n in VM.layers(v.doc)[0]["children"] if n.get("mask")]
        self.assertNotEqual(m1["id"], m2["id"])
        before = VRA.flatten(m1)[0].tolist()
        self.assertEqual(VRA.flatten(m2)[0].tolist(), before)
        self.paint(m2)
        v.save_now()
        self.assertEqual(VRA.flatten(m1)[0].tolist(), before)
        self.assertNotEqual(m1["src"], m2["src"])
        # guardadas de antes con el mismo id: al abrir se separan
        d = VM.load(v.path)
        a1, a2 = [n["mask"] for n in VM.layers(d)[0]["children"] if n.get("mask")]
        a2.update(id=a1["id"], src=a1["src"])
        a1.pop("own")
        a2.pop("own")
        VM.save(d, v.path)
        v.open_path(v.path)
        m1, m2 = [n["mask"] for n in VM.layers(v.doc)[0]["children"] if n.get("mask")]
        self.assertNotEqual(m1["id"], m2["id"])

    def test_si_falta_la_carpeta_no_se_pierde_el_enlace(self):
        a = self.fill()
        n = VRA.raster_nodes(self.v.doc)[0]
        src = n["src"]
        os.rename(src, src + "_fuera")                          # un disco que ahora no está
        VRA.forget()
        d = VM.load(a)
        VRA.save_all(d, self.tmp, os.path.join(self.tmp, "c.pfvector"))
        self.assertIn(src, [x["src"] for x in VRA.everywhere(d)])   # no se cambia el enlace por uno vacío


if __name__ == "__main__":
    unittest.main()
