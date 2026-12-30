"""Ventana «Jornada de partido» (D-406) y propuestas de fotos con permisos, con una sesión sintética de EVENTS."""
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication

import sports.assign as SA
from packs import engine as PE
from packs import photos as PP
from packs import view as PV
from tests.test_sports_match import club, ids


def session(root: str, doc: dict, e: dict) -> str:
    """Seis fotos: 0-2 de Vega (confirmado), 3 con Nieto (no puede publicarse), 4 con caras sin confirmar, 5 sin
    nadie (el balón)."""
    folder = os.path.join(root, "sesion")
    wd = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(wd)
    rows = {}
    for i in range(6):
        im = np.full((600, 450, 3), (40 + 30 * i, 140, 60), np.uint8)
        Image.fromarray(im).save(os.path.join(folder, f"DSC{i}.jpg"))
        rows[f"DSC{i}.jpg"] = {"data": {"name": f"DSC{i}", "sharp": 10 - i, "faces": 0 if i == 5 else 1,
                                        "eyes_open": 1.0, "dhash": 0}}
    with open(os.path.join(wd, "analisis.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    a = ids(doc)
    nieto = next(x["id"] for x in doc["athletes"] if x["name"] == "Sergio Nieto")
    d = SA.empty(doc["id"], e["id"])
    for i in range(3):
        SA.confirm(d, SA.set_manual(d, f"DSC{i}.jpg", "athlete", a[7])["id"])
    SA.set_manual(d, "DSC3.jpg", "athlete", nieto)
    SA.suggest(d, "DSC4.jpg", "athlete", a[2], "kit", 0.5)
    SA.save(os.path.join(folder, "Editadas"), d)
    e["sessions"] = [{"id": "s1", "folder": folder, "out": "", "label": "", "photographer": "", "origin": "link"}]
    return folder


class TestPackView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.doc, self.e = club()
        a = ids(self.doc)
        self.e["match"] = {"lineup": [{"athlete": i} for i in a[:11]], "mvp": a[7], "mvp_note": "2 goles",
                           "scorers": [{"athlete": a[7], "minute": 12}, {"athlete": a[7], "minute": 58},
                                       {"athlete": a[5], "minute": 77}]}
        session(self.root, self.doc, self.e)

    def test_photos_permissions(self):
        rows = PP.rows(self.doc, self.e)
        why = {r["name"]: r["why"] for r in rows}
        self.assertEqual((why["DSC3.jpg"], why["DSC4.jpg"], why["DSC5.jpg"]), ("blocked", "unconfirmed", ""))
        s = PP.summary(rows)
        self.assertEqual((s["blocked"], s["unconfirmed"], s["blocked_names"]), (1, 1, ["Sergio Nieto"]))
        prop = PP.propose(self.doc, self.e, rows)
        used = [os.path.basename(p) for v in prop.values() for p in v]
        self.assertNotIn("DSC3.jpg", used)
        self.assertNotIn("DSC4.jpg", used)
        self.assertEqual(len(used), len(set(used)))                       # nunca la misma foto dos veces
        self.assertEqual([os.path.basename(p) for p in prop["mvp"]], ["DSC0.jpg"])

    def test_permiso_retirado(self):
        """Un pack ya guardado: quien retira su permiso deja de salir, en foto y por su nombre, sin tener que aceptarlo."""
        cfg = os.path.join(self.root, "cfg")
        w = PV.PackWindow(cfg, self.doc, self.e["id"])
        w.set_text("resultado", "title", "¡Vega, enorme!")
        w.save()
        self.assertIn("DSC0.jpg", str(w.pack["photos"]))
        vega = next(a for a in self.doc["athletes"] if a["name"] == "Álex Vega")
        vega["consent"]["publish"] = "no"
        said = []
        w._info = said.append
        w.export()                                       # con la ventana abierta: no sale nada hasta verlo
        self.assertTrue(said and "Álex Vega" in said[0])
        w2 = PV.PackWindow(cfg, self.doc, self.e["id"])
        self.assertNotRegex(str(w2.pack["photos"]), r"DSC[012]\.jpg")
        self.assertEqual(PE.value(w2.pack, "mvp", "name") if "name" in w2.pack["pieces"]["mvp"]["slots"] else "", "N.º 8")
        self.assertNotIn("Vega 12", str(w2.pack["pieces"]))
        self.assertTrue(any("escribiste tú" in x for x in w2.privacy))
        for x in (w, w2):
            x.close()
            x.deleteLater()

    def test_permiso_retirado_en_pieza_retocada(self):
        """Lo retocado en GRAPHICS tampoco conserva la foto de quien ya no puede publicarse."""
        import time
        import graphics_engine as G
        w = PV.PackWindow(os.path.join(self.root, "cfg"), self.doc, self.e["id"])
        w._ask = lambda t: True
        w._info = lambda t: None
        photo = w.pack["photos"]["previa"][0]
        path = w.open_in_graphics("previa", "post")
        d = G.load(path)
        self.assertIn(photo, [x.get("path") for x in d["elements"]])
        next(x for x in d["elements"] if x["type"] == "shape" and "slot" not in x.get("pack", {}))["fill"] = "#FF00FF"
        G.save(d, os.path.dirname(path))
        os.utime(path, (time.time() + 2, time.time() + 2))
        w.pull_graphics()
        self.assertTrue(PR_design(w, "previa", "post")[1].get("retouched"))
        for a in self.doc["athletes"]:
            a["consent"]["publish"] = "no"
        w.export()
        dz, info = PR_design(w, "previa", "post")
        self.assertTrue(info.get("retouched"))
        self.assertNotIn(photo, [x.get("path") for x in dz["elements"]])
        w.close()
        w.deleteLater()

    def test_carpeta_movida(self):
        cfg = os.path.join(self.root, "cfg")
        w = PV.PackWindow(cfg, self.doc, self.e["id"])
        w.save()
        s = self.e["sessions"][0]
        new = s["folder"] + " movida"
        os.rename(s["folder"], new)
        s["folder"] = new
        w2 = PV.PackWindow(cfg, self.doc, self.e["id"])
        self.assertTrue(all(os.path.exists(p) for v in w2.pack["photos"].values() for p in v))
        for x in (w, w2):
            x.close()
            x.deleteLater()

    def test_window_flow(self):
        cfg = os.path.join(self.root, "cfg")
        changed = []
        w = PV.PackWindow(cfg, self.doc, self.e["id"], on_club_changed=changed.append)
        w.sync = True
        asked = []
        w._info = lambda t: asked.append(t)
        w._ask_text = lambda *a: ("Jornada Ribera 2026", True)
        for step, _ in PV.STEPS:
            w.go(step)
        self.assertEqual(len(w.piece_labels), 15)
        self.assertFalse(w.piece_labels[("previa", "post")].pixmap().isNull())
        # retocar a mano y que un dato nuevo no lo pise
        w.go("pieces")
        w.set_text("resultado", "title", "¡Remontada!")
        self.e["score"] = "4-1"
        w2 = PV.PackWindow(cfg, self.doc, self.e["id"])
        self.assertTrue(w2.pending_rows and w2.current == "pieces")
        w2.apply_pending()
        self.assertEqual(PE.value(w2.pack, "resultado", "score"), "4-1")
        self.assertEqual(PE.value(w2.pack, "resultado", "title"), "¡Remontada!")
        # estilo, exportar y guardar como pack
        w2.set_style("cronica")
        w2.sync = True
        w2._info = asked.append
        w2._ask_text = lambda *a: ("Jornada Ribera 2026", True)
        w2.go("export")
        w2.size_checks["poster"].setChecked(False)
        w2.folder.setText(os.path.join(self.root, "salida"))
        w2.cut.setChecked(False) if hasattr(w2, "cut") else None
        w2.pack["cut"] = False
        w2.export()
        files = sorted(os.listdir(os.path.join(self.root, "salida")))
        self.assertEqual(len(files), 10)
        self.assertIn("01_previa_post.png", files)
        self.assertTrue(w2.save_as_pack())
        t = PE.list_templates(cfg)[0]
        self.assertEqual((t["style"], t["photos"]), ("cronica", {}))
        self.assertTrue(PE.value(t, "resultado", "title"), "¡Remontada!")
        for x in (w, w2):
            x.close()
            x.deleteLater()

    def test_from_graphics(self):
        """Desde GRAPHICS: estilo y origen de los datos; sin clubes, «Los escribo yo»."""
        cfg = os.path.join(self.root, "cfg")
        dlg = PV.from_graphics(cfg)
        self.assertEqual(dlg.styles.count(), 5)
        self.assertTrue(dlg.r_manual.isChecked() and not dlg.r_sports.isEnabled())
        self.assertFalse(dlg.r_table.isEnabled())
        dlg.r_table.click()
        self.assertTrue(dlg.r_manual.isChecked() and not dlg.r_table.isChecked())
        dlg.show()
        self.app.processEvents()
        rects = [dlg.styles.visualItemRect(dlg.styles.item(i)) for i in range(5)]
        self.assertEqual(len({(r.width(), r.height()) for r in rects}), 1)             # tarjetas iguales y en su columna
        self.assertEqual([r.x() for r in rects[3:]], [r.x() for r in rects[:2]])
        self.assertGreater(rects[3].y(), rects[0].y())
        self.assertFalse(any(a.intersects(b) for a in rects for b in rects if a is not b))
        dlg.styles.setCurrentRow(1)
        self.assertEqual(dlg.choice()["style"], "cronica")
        dlg.accept()
        self.assertEqual(dlg.window_.pack["style"], "cronica")
        dlg.window_.close()
        dlg.window_.deleteLater()
        dlg.deleteLater()

    def test_manual(self):
        cfg = os.path.join(self.root, "cfg")
        w = PV.PackWindow(cfg)
        w.go("data")
        w.set_manual("rival", "Puerto Alto")
        w.set_manual("score", "2-0")
        self.assertEqual(PE.value(w.pack, "resultado", "score"), "2-0")
        self.assertEqual(PE.value(w.pack, "previa", "rival"), "Puerto Alto")
        w.set_manual("lineup", "1 Nora, 10 Vega, Leo")
        w.set_manual("mvp", "10 Vega")
        w.go("photos")
        w.go("data")
        self.assertEqual([w.manual_edits[k].text() for k in ("lineup", "mvp", "rival")], ["1 Nora, 10 Vega, Leo", "10 Vega", "Puerto Alto"])
        w.manual_edits["lineup"].editingFinished.emit()                 # pasar por el campo sin tocarlo no pierde los dorsales
        self.assertEqual([p["number"] for p in w.pack["data"]["lineup"]], ["1", "10", ""])
        self.assertEqual((w.pack["data"]["mvp"], w.pack["data"]["mvp_number"]), ("Vega", "10"))
        w.go("pieces")
        self.assertEqual(len(w.piece_labels), 15)
        w.close()
        w.deleteLater()


    def test_fifth_photo_in_the_summary_says_why(self):
        w = PV.PackWindow(os.path.join(self.root, "cfg"), self.doc, self.e["id"])
        said = []
        w._info = said.append
        w.photo_piece = "resumen"
        four = [f"foto{i}.jpg" for i in range(4)]
        w.pack["photos"]["resumen"] = list(four)
        w.choose_photo("otra.jpg")
        self.assertEqual(w.pack["photos"]["resumen"], four)
        self.assertIn("cuatro fotos", said[0])


if __name__ == "__main__":
    unittest.main()


class TestSportsEntry(unittest.TestCase):
    """«Preparar las piezas» en Eventos de SPORTS abre la ventana con ese partido."""
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_button(self):
        from sports import view as SV
        from sports.store import STORE
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        cfg = os.path.join(root, "cfg")
        doc, e = club()
        STORE.save(cfg, doc)
        v = SV.SportsView(cfg)
        v.open_club(doc["id"])
        v.frame.go("events")
        v._cur_event = lambda: v.doc["events"][0]
        w = v.open_packs()
        self.assertIsNotNone(w)
        self.assertEqual(w.pack["data"]["rival"], "Villar Norte")
        w.close()
        w.deleteLater()
        v.deleteLater()


class TestRoundTrip(unittest.TestCase):
    """Lo retocado en GRAPHICS vuelve al pack: un texto = «a mano»; otro cambio = la medida retocada, con los datos
    al día en lo que no se tocó; con otro estilo no se ve y vuelve con el suyo; «Volver a como era»."""
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_round_trip(self):
        import time
        import graphics_engine as G
        from packs import roundtrip as RT
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        cfg = os.path.join(root, "cfg")
        doc, e = club()
        a = ids(doc)
        e["match"] = {"lineup": [{"athlete": i} for i in a[:11]], "mvp": a[7],
                      "scorers": [{"athlete": a[7], "minute": 12}, {"athlete": a[7], "minute": 58},
                                  {"athlete": a[5], "minute": 77}]}
        w = PV.PackWindow(cfg, doc, e["id"])
        w.sync = True
        asked = []
        w._ask = lambda t: asked.append(t) or True
        path = w.open_in_graphics("resultado", "post")
        self.assertIn("Una página nueva", asked[0])
        # en GRAPHICS: cambia el título y el color de la banda
        d = G.load(path)
        title = next(x for x in d["elements"] if x.get("pack", {}).get("slot") == "title")
        title["text"] = "¡REMONTADA!"
        G.save(d, os.path.dirname(path))
        time.sleep(0.05)
        os.utime(path)
        w.pull_graphics()
        self.assertEqual(PE.value(w.pack, "resultado", "title"), "¡REMONTADA!")
        self.assertFalse(RT.retouched(w.pack, "resultado", "post"))        # solo un texto: no hace falta más
        d = G.load(path)
        band = next(x for x in d["elements"] if x["type"] == "shape" and "slot" not in x.get("pack", {}))
        band["fill"] = "#FF00FF"
        G.save(d, os.path.dirname(path))
        os.utime(path, (time.time() + 2, time.time() + 2))
        w.pull_graphics()
        self.assertTrue(RT.retouched(w.pack, "resultado", "post"))
        # un dato nuevo llega a lo que no se tocó, y el retoque se queda (en el pack y al exportar)
        w.pack["data"]["score"] = "4-1"
        PE.apply(w.pack, dict(w.pack["data"], score="4-1"))
        dz, info = PR_design(w, "resultado", "post")
        self.assertTrue(info.get("retouched"))
        self.assertIn("#FF00FF", [x.get("fill") for x in dz["elements"]])
        texts = [x.get("text") for x in dz["elements"]]
        self.assertIn("4", texts)
        self.assertIn("¡REMONTADA!", texts)
        dz2, info2 = PR_design(w, "resultado", "story")                     # las otras medidas, con el estilo
        self.assertFalse(info2.get("retouched"))
        # otro estilo: no se ve; vuelve con el suyo
        w.set_style("cronica")
        self.assertFalse(PR_design(w, "resultado", "post")[1].get("retouched"))
        w.set_style("grada")
        self.assertTrue(PR_design(w, "resultado", "post")[1].get("retouched"))
        self.assertEqual(w.open_in_graphics("resultado", "post"), path)     # se sigue donde se dejó
        RT.drop(w.pack, "resultado", "post")
        self.assertFalse(PR_design(w, "resultado", "post")[1].get("retouched"))
        w.close()
        w.deleteLater()


def PR_design(w, pid, size):
    from packs import render as PR
    return PR.design(w.pack, pid, size, w.style_doc, None)
