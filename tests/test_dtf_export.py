"""DTF PRODUCTION fase 7: exportar la plancha a tamaño real por franjas. Los PNG se leen aparte con Pillow y se compara
medida, ppp, posición, color y blanco; cancelar o fallar no deja nada a medias. Sin fotos reales ni red."""
import hashlib
import os
import sys
import unittest
import zipfile

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_dtf as T  # noqa: E402

import dtf.export as DE  # noqa: E402
import dtf.model as DM  # noqa: E402
import dtf.sheet as DSH  # noqa: E402
import production as PR  # noqa: E402
import production_core as PC  # noqa: E402

K = 300 / 25.4


def flag(path, size=(236, 118)):
    """20 × 10 mm a 300 ppp, sin simetría: rojo arriba a la izquierda, azul abajo, transparente lo demás."""
    a = np.zeros((size[1], size[0], 4), np.uint8)
    a[10:60, 20:120] = (210, 30, 40, 255)
    a[80:110, 150:220] = (20, 60, 200, 255)
    Image.fromarray(a).save(path, dpi=(300, 300))
    return a


class TestPng(T.Tmp):
    def test_ida_y_vuelta(self):
        rng = np.random.default_rng(3)
        for ch in (4, 1):
            a = rng.integers(0, 256, (700, 333, ch), np.uint8)
            a[100:400] = 7
            p = os.path.join(self.dir, f"{ch}.png")
            w = DE.PngWriter(p, 333, 700, ch, 300)
            for y in range(0, 700, 256):
                w.write(a[y:y + 256])
            w.close()
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA" if ch == 4 else "L")
                self.assertAlmostEqual(im.info["dpi"][0], 300, delta=0.01)
                self.assertTrue(np.array_equal(np.asarray(im).reshape(a.shape), a))
            it = DE.read_png(p)
            self.assertEqual((next(it)["w"], round(next(DE.read_png(p))["dpi"])), (333, 300))
            self.assertTrue(np.array_equal(np.concatenate([r for _, r in it]), a))
            with open(p, "r+b") as f:                                   # un bit cambiado se nota
                f.seek(os.path.getsize(p) // 2)
                b = f.read(1)
                f.seek(-1, 1)
                f.write(bytes([b[0] ^ 1]))
            with self.assertRaises(DE.ExportError):
                list(DE.read_png(p))

    def test_remuestrear(self):
        a = np.zeros((200, 200, 4), np.uint8)
        a[..., :3] = (0, 255, 0)                                        # lo transparente es verde: no debe manchar
        a[50:150, 50:150] = (200, 10, 10, 255)
        for size in ((90, 90), (333, 333)):
            b = DE.resample(a, *size)
            self.assertEqual(b.shape, (size[1], size[0], 4))
            seen = b[b[..., 3] > 20]
            self.assertLess(int(seen[:, 1].max()), 40, size)
        self.assertIs(DE.resample(a, 200, 200), a)


class TestExport(T.Tmp):
    def setUp(self):
        super().setUp()
        self.out = os.path.join(self.dir, "salida ñ")
        self.path = os.path.join(self.dir, "bandera.png")
        self.art = flag(self.path)
        self.doc = DM.new_job("Pedido: 1/2")
        self.d = DM.add_design(self.doc, self.path, qty=3)
        self.d["size_mm"] = [236 / K, 118 / K]
        self.s = DM.add_sheet(self.doc, width_mm=100, length_mm=80, margin_mm=2, gap_mm=1)
        self.s["items"] = [{"id": "a", "design": self.d["id"], "x": 5, "y": 5, "rot": 0, "locked": False},
                           {"id": "b", "design": self.d["id"], "x": 40, "y": 30, "rot": 90, "locked": False},
                           {"id": "c", "design": self.d["id"], "x": 70, "y": 60.5, "rot": 180, "locked": False}]

    def prof(self, **kw):
        return PR.normalize_profile({"id": "t", "name": "Taller", "dtf": kw})

    def go(self, prof=None, **kw):
        return DE.export_plate(self.doc, self.s["id"], prof or self.prof(), self.out, **kw)

    def want(self, mirror=False):
        """La plancha hecha aquí de otra manera: Pillow gira y pega."""
        W, H = round(100 * K), round(80 * K)
        im = Image.new("RGBA", (W, H))
        for it in self.s["items"]:
            t = Image.fromarray(self.art).rotate(-it["rot"], expand=True)
            im.paste(t, (round(it["x"] * K), round(it["y"] * K)))
        return np.asarray(im.transpose(Image.FLIP_LEFT_RIGHT) if mirror else im)

    def read(self, rec, n=0):
        with Image.open(os.path.join(self.out, rec["files"][n]["name"])) as im:
            return np.asarray(im), im.info

    def test_medida_ppp_posicion_y_blanco(self):
        sha = T.sha(self.path)
        rec = self.go()
        a, info = self.read(rec)
        self.assertAlmostEqual(a.shape[1] / info["dpi"][0] * 25.4, 100, delta=0.05)
        self.assertAlmostEqual(a.shape[0] / info["dpi"][1] * 25.4, 80, delta=0.05)
        self.assertTrue(np.array_equal(a, self.want()))                  # al píxel, y sale de otra cuenta
        m, _ = self.read(rec, 1)
        self.assertTrue(np.array_equal(m > 0, a[..., 3] > 0))
        self.assertEqual(rec["checked"], {"width_mm": 99.99, "length_mm": 80.01, "dpi": 300.0, "copies": 3})
        self.assertEqual(rec["files"][0]["sha256"], T.sha(os.path.join(self.out, rec["files"][0]["name"])))
        self.assertEqual(T.sha(self.path), sha)

    def test_espejo_y_mascara_oscura(self):
        rec = self.go(self.prof(mirror="file", mask="dark"))
        a, _ = self.read(rec)
        self.assertTrue(np.array_equal(a, self.want(True)))
        m, _ = self.read(rec, 1)
        self.assertTrue(np.array_equal(m == 0, a[..., 3] > 0))
        self.d["mirror"] = True                                          # el del diseño, antes de girar
        self.art = self.art[:, ::-1].copy()
        self.assertTrue(np.array_equal(self.read(self.go())[0], self.want()))

    def test_otra_resolucion_y_tamano(self):
        self.d["size_mm"] = [30, 15]
        self.s["items"] = self.s["items"][:1]
        a, info = self.read(self.go(self.prof(dpi=200)))
        self.assertEqual((a.shape[1], round(info["dpi"][0])), (787, 200))
        ys, xs = np.nonzero(a[..., 3] > 127)
        mm = 25.4 / 200
        self.assertTrue(np.allclose((xs.min() * mm, ys.min() * mm, (xs.max() + 1) * mm, (ys.max() + 1) * mm),
                                    (5 + 30 * 20 / 236, 5 + 15 * 10 / 118, 5 + 30 * 220 / 236, 5 + 15 * 110 / 118), atol=0.15))

    def test_corte_ficha_y_zip(self):
        DM.set_cut(self.doc, None, on=True, offset_mm=0.5, mode="box")
        rec = self.go(self.prof(mirror="file"), options={"svg": True, "dxf": True, "pdf": True, "zip": True})
        self.assertEqual([f["name"].rsplit("_", 1)[1] for f in rec["files"]],
                         ["color.png", "blanco.png", "corte.svg", "corte.dxf", "corte.pdf"])
        a, _ = self.read(rec)
        import re
        with open(os.path.join(self.out, rec["files"][2]["name"]), encoding="utf-8") as f:
            pts = np.array([[float(x), float(y)] for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", f.read())])
        ys, xs = np.nonzero(a[..., 3])                                   # el corte rodea lo que se imprime, en espejo
        self.assertTrue(np.allclose(pts.min(0) + 0.5, (xs.min() / K, ys.min() / K), atol=0.1))
        self.assertTrue(np.allclose(pts.max(0) - 0.5, ((xs.max() + 1) / K, (ys.max() + 1) / K), atol=0.1))
        txt = next(f for f in rec["all"] if f.endswith("_ficha.txt"))
        with open(txt, encoding="utf-8") as f:
            t = f.read()
        for s in ("ningún RIP", "SHA-256", "ya va en espejo", "punto de partida", "bandera"):
            self.assertIn(s, t)
        with zipfile.ZipFile(rec["all"][-1]) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()), 6)
        self.assertEqual(sorted(os.listdir(self.out)), sorted(os.path.basename(f) for f in rec["all"]))

    def test_nunca_pisa(self):
        a, b = self.go(), self.go()
        self.assertNotEqual(a["path"], b["path"])
        self.assertTrue(b["files"][1]["name"].startswith("Pedido 1 2_Plancha 1-2_"), b["files"][1]["name"])
        for r in (a, b):
            for f in r["files"]:
                self.assertEqual(T.sha(os.path.join(self.out, f["name"])), f["sha256"])

    def test_cancelar_en_cualquier_momento(self):
        import glob
        import tempfile
        tmp = lambda: set(glob.glob(os.path.join(tempfile.gettempdir(), "phootflow_dtf_*")))  # noqa: E731
        before = tmp()
        for at in (0.0, 0.41, 0.8, 0.97):
            seen = [0.0]
            with self.assertRaises(DE.Cancelled):
                self.go(progress=lambda f, t: seen.append(f), cancelled=lambda: seen[-1] >= at)
            self.assertEqual(os.listdir(self.out), [], at)
        self.assertEqual(tmp(), before)

    def test_fallos_sin_restos(self):
        real = DE.verify
        DE.verify = lambda *a, **k: (_ for _ in ()).throw(OSError(28, "lleno"))
        try:
            with self.assertRaisesRegex(DE.ExportError, "llenado el disco"):
                self.go()
        finally:
            DE.verify = real
        self.assertEqual(os.listdir(self.out), [])
        self.s["items"][0]["x"] = 95
        with self.assertRaisesRegex(DE.ExportError, "se sale"):
            self.go()
        self.s["items"][0]["x"] = 5
        os.remove(self.path)
        with self.assertRaisesRegex(DE.ExportError, "bandera"):
            self.go()
        self.d["size_mm"] = None
        with self.assertRaisesRegex(DE.ExportError, "sin tamaño"):
            self.go()
        self.s["items"] = []
        with self.assertRaisesRegex(DE.ExportError, "vacía"):
            self.go()
        self.assertEqual(os.listdir(self.out), [])

    def test_la_comprobacion_se_entera(self):
        """Si una copia cayera un píxel más allá, `verify` lo dice."""
        real = DE._write

        def moved(p, spots, *a):
            return real(p, [(t, x + 1, y, i) for t, x, y, i in spots], *a)
        DE._write = moved
        try:
            with self.assertRaisesRegex(DE.ExportError, "en su sitio"):
                self.go()
        finally:
            DE._write = real

    def test_por_franjas(self):
        """Nunca hay en memoria más de una franja de la plancha."""
        rows = []
        real = DE.PngWriter.write
        DE.PngWriter.write = lambda s, a: (rows.append(len(a)), real(s, a))[1]
        try:
            self.go()
        finally:
            DE.PngWriter.write = real
        self.assertLessEqual(max(rows), DE.STRIPE)
        self.assertEqual(sum(rows), 2 * PC.px_for_mm(80, 300))

    def test_plan(self):
        s = DSH.new_sheet(width_mm=580, length_mm=3000)
        p = DE.plan(self.doc, s, self.prof())
        self.assertEqual((p["w"], p["h"], p["dpi"]), (6850, 35433, 300))



class TestExportView(T.ViewCase):
    def job(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        p = os.path.join(self.dir, "b.png")
        flag(p)
        v.add_paths([p])
        v.sheets.refresh()
        v.sheets.auto(False)
        v.show_section("export")
        return v, v.export

    def test_pagina(self):
        self.v.show_section("export")
        self.assertFalse(self.v.export.b_run.isEnabled())
        v, e = self.job()
        self.assertIn("7087 ×", e.size.text())
        self.assertIn("se revisará", e.pre.text())
        self.assertTrue(e.b_run.isEnabled())
        steps = len(v.hist.undo_stack)
        e.start()
        self.assertFalse(e.busy)
        self.assertEqual(len(v.doc["sheets"][0]["items"]), 1)
        self.assertIn(" y 1 copia en su sitio.", e.state.text())                  # las contadas al leer el archivo escrito
        self.assertIn("ningún diseño lleva corte", e.state.text())
        self.assertEqual(len(v.hist.undo_stack), steps)                          # exportar no es un paso
        rec = v.doc["exports"][0]
        self.assertTrue(os.path.isfile(rec["path"]) and rec["path"].startswith(T.DS.output_dir(self.cfg, v.doc["id"])))
        self.assertIn("Plancha 1 · 2 archivos", e.list.item(0).text())
        self.assertIn("Preflight:", e.pre.text())
        v.save_now()
        self.assertEqual(len(T.DS.STORE.load(self.cfg, v.doc["id"])["exports"]), 1)
        e.checks["mask"].setChecked(False)
        e.choose_folder(os.path.join(self.dir, "otra"))
        e.start()
        self.assertEqual([f["name"] for f in v.doc["exports"][1]["files"]], ["Pedido camisetas_Plancha 1_color.png"])
        v.show_section("panel")
        v.export_current()                                                        # el botón del carril
        self.assertEqual(v.frame.current(), "export")

    def test_sueltos_en_un_hilo(self):
        """El PNG preparado y la máscara sueltos ya no paran la ventana, y cancelar no deja nada."""
        import threading
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QProgressDialog
        v, _ = self.job()
        for page in ("prep", "white"):
            v.show_section(page)
        v.sync_render = False
        a, b = os.path.join(self.dir, "p.png"), os.path.join(self.dir, "m.png")
        self.assertEqual((v.prep.export_png(a), v.white.export_mask(b)), (a, b))
        with Image.open(a) as im, Image.open(b) as mk:
            self.assertEqual((im.size, mk.size, mk.mode), ((236, 118), (236, 118), "L"))
        seen, gate = [], threading.Event()

        def fn(cancelled):
            seen.append(threading.current_thread() is threading.main_thread())
            gate.wait(10)
            return T.DS.save_whole(a, lambda p: open(p, "wb").close(), cancelled)
        QTimer.singleShot(60, lambda: (v.findChildren(QProgressDialog)[-1].canceled.emit(), gate.set()))
        sha = T.sha(a)
        self.assertIsNone(v.run_long("…", fn))
        self.assertEqual((seen, T.sha(a), os.path.exists(a + ".part")), ([False], sha, False))
        with self.assertRaises(ValueError):
            v.run_long("…", lambda c: int("x"))

    def test_errores_del_preflight(self):
        v, e = self.job()
        v.doc["designs"][0]["size_mm"] = [200, 100]                              # 30 ppp
        v._changed("Tamaño")
        v.sheets.refresh()
        v.sheets.auto(False)
        asked = []
        v._ask = lambda t: asked.append(t) and False
        v.show_section("export")
        e.start()
        self.assertIn("Resolución insuficiente", asked[0])
        self.assertEqual((v.doc["exports"], v.frame.current(), e.busy), ([], "preflight", False))

    def test_hilo_cancelar_y_otro_trabajo(self):
        import threading
        import time
        v, e = self.job()
        first = v.doc["id"]
        v.sync_render = False

        def wait():
            end = time.time() + 20
            while e.busy and time.time() < end:
                T.app.processEvents()
                time.sleep(0.01)
            self.assertFalse(e.busy)
        real, gate = DE._write, threading.Event()

        reached = threading.Event()

        def slow(*a):
            reached.set()
            gate.wait(10)
            return real(*a)
        DE._write = slow
        try:
            e.start()
            self.assertTrue(e.bar.isVisibleTo(e) and not e.b_run.isEnabled())
            end = time.time() + 20
            while not reached.is_set() and time.time() < end:                    # ya escribiendo la plancha
                T.app.processEvents()
                time.sleep(0.01)
            e.cancel()
            gate.set()
            wait()
            self.assertIn("ningún archivo a medias", e.state.text())
            self.assertEqual(os.listdir(T.DS.output_dir(self.cfg, first)), [])
            gate.clear()
            e.start()
            v.sync_render = True
            v.new_job()                                                          # sigue y se apunta en el suyo
            gate.set()
            wait()
        finally:
            DE._write = real
            gate.set()
        self.assertNotEqual(v.doc["id"], first)
        self.assertEqual(v.doc["exports"], [])
        self.assertEqual(len(T.DS.STORE.load(self.cfg, first)["exports"]), 1)


if __name__ == "__main__":
    unittest.main()
