"""Cierre de DTF: lo que no cabía a 1366 × 768 y la miniatura de lo que Qt no lee de una vez."""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_dtf as T  # noqa: E402

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QCheckBox, QComboBox,  # noqa: E402
                               QFileDialog, QGraphicsItem, QGraphicsView, QHBoxLayout, QInputDialog, QLabel)  # noqa: E402


class Cierre(T.ViewCase):
    def test_un_dibujo_sale_en_la_tira_con_su_miniatura(self):
        v = self.v
        v.sync_render = True
        svg = os.path.join(self.dir, "escudo.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="40mm" viewBox="0 0 80 40">'
                    '<rect width="80" height="40" fill="#C81E1E"/></svg>')
        v.new_job()
        v.add_paths([svg])
        img = v.d_list.item(0).icon().pixmap(120, 120).toImage()
        c = img.pixelColor(img.width() // 2, img.height() // 2)
        self.assertGreater(c.red(), 150)
        self.assertLess(c.green(), 80)

    def test_la_miniatura_que_llega_tarde_se_pone_sola(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        d = v.add_paths([T.logo(os.path.join(self.dir, "a.png"))])[0]
        real, self.DV._thumb = self.DV._thumb, lambda *a, **k: None         # como una imagen enorme
        try:
            v._pics.clear()
            v.sheets.thumbs.clear()
            v.sheets._request = lambda _d: None                               # aún se está preparando
            v._refresh_designs()
            self.assertIn(d["id"], v._waiting)
            del v.sheets._request
            v.sheets._request(d)
            self.assertEqual(v._waiting, set())
        finally:
            self.DV._thumb = real

    def test_los_botones_de_la_plancha_con_algo_elegido(self):
        """Duplicar, girar, candado, alinear y quitar, pulsados con el ratón; cada uno se deshace."""
        v = self.v
        v.sync_render = True
        v.new_job()
        v.add_paths([T.logo(os.path.join(self.dir, "a.png"))])
        v.frame.go("gang_sheet")
        v.resize(1600, 900)
        v.show()
        v.sheets.auto(False)
        view = v.sheets.findChild(QGraphicsView)

        def items():
            return copy.deepcopy(v.doc["sheets"][0]["items"])

        def pick():
            QApplication.processEvents()
            next(i for i in view.scene().items() if i.flags() & QGraphicsItem.ItemIsSelectable).setSelected(True)
            QApplication.processEvents()
        buttons = {b.text().strip(): b for b in v.sheets.findChildren(QAbstractButton)}
        before = items()
        for name, check in (("Duplicar", lambda a: len(a) == 2), ("Girar 90°", lambda a: a[0]["rot"] == 90),
                            ("Candado", lambda a: a[0]["locked"]), ("Quitar", lambda a: a == [])):
            pick()
            self.assertTrue(buttons[name].isEnabled(), name)
            QTest.mouseClick(buttons[name], Qt.LeftButton)
            self.assertTrue(check(items()), name)
            v.undo()
            self.assertEqual(items(), before, name)
        pick()
        menu = buttons["Alinear"].menu()
        moved = 0
        for a in [a for a in menu.actions() if a.text() and a.isEnabled()]:
            pick()
            a.trigger()
            if items() != before:
                moved += 1
                v.undo()
                self.assertEqual(items(), before, a.text())
        self.assertGreater(moved, 0)
        v.hide()

    def _job(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        d = v.add_paths([T.logo(os.path.join(self.dir, "a.png"), soft=True)])[0]
        v.resize(1800, 1000)
        v.show()
        return v, d["id"]

    @staticmethod
    def _state(v):
        """El trabajo sin lo que solo se mide."""
        c = copy.deepcopy(v.doc)
        for d in c["designs"]:
            d.pop("prep_px", None)
        return {k: c[k] for k in c if k not in ("modified", "log", "preflight", "exports")}

    def test_cada_valor_cambia_algo_y_se_deshace(self):
        """Todos los números, listas y casillas de cada página, uno a uno. Los que no tocan el trabajo se dicen aquí."""
        v, did = self._job()
        view_only = {"designs": set(), "gang_sheet": {"Imán 1 mm"}, "cut": {"Ver el dibujo"},
                     "white": set(), "prep": {"Ver el original", "Marcar semitransparencias"}}
        for page in ("job", "designs", "prep", "white", "gang_sheet", "cut"):
            v.frame.go(page)
            if page == "prep":
                v.prep._pick(did)
                v.prep.add_step("cleanup" if "cleanup" in self._kinds() else self._kinds()[0])
            QApplication.processEvents()
            boxes = [w for w in v.findChildren(QAbstractSpinBox) + v.findChildren(QCheckBox) + v.findChildren(QComboBox)
                     if w.isVisible() and w.isEnabled()]
            self.assertTrue(boxes, page)
            dead = []
            for w in boxes:
                try:
                    if not w.isVisible() or (isinstance(w, QCheckBox) and w.text() in view_only.get(page, ())):
                        continue
                    before = self._state(v)
                    if isinstance(w, QCheckBox):
                        name = w.text()
                        w.click()
                    elif isinstance(w, QComboBox):
                        name = "lista " + w.currentText()
                        if w.count() < 2:
                            continue
                        i = (w.currentIndex() + 1) % w.count()
                        w.setCurrentIndex(i)
                        w.activated.emit(i)
                    else:
                        name = "número " + w.text()
                        w.setValue(w.value() + (w.singleStep() if w.value() + w.singleStep() <= w.maximum() else -w.singleStep()))
                        w.editingFinished.emit()
                except RuntimeError:                 # la página rehízo sus controles al cambiar otro
                    continue
                if self._state(v) == before:
                    dead.append(name)
                    continue
                v.undo()
                self.assertEqual(self._state(v), before, (page, name))
            self.dead[page] = dead
        self.assertEqual(self.dead, self.QUIET)
        v.hide()

    dead: dict = {}
    # solo cambian cómo se mira, el pincel que se tiene en la mano o cómo sale el archivo: no son del trabajo
    QUIET = {"job": [], "designs": ["Mantener la proporción"], "prep": ["lista Cuadros (transparente)"], "gang_sheet": [], "cut": [],
             "white": ["número 2,0 mm", "Negro = tinta", "lista Sobre la prenda", "lista Sin pincel"]}

    @staticmethod
    def _kinds():
        import dtf.prep as DP
        return list(DP.STEPS)

    def test_deshacer_y_mirar_planchas_deja_rehacer(self):
        v, _did = self._job()
        v.frame.go("gang_sheet")
        v.sheets.auto(False)
        while v.hist.can_undo():
            v.undo()
        v.frame.go("panel")
        v.frame.go("gang_sheet")
        QApplication.processEvents()
        self.assertTrue(v.hist.can_redo())
        v.hide()

    def test_ir_al_aviso_y_anadir_desde(self):
        import graphics_engine as G
        v, _did = self._job()
        v.frame.go("preflight")
        v.preflight.run()
        self.assertGreater(v.preflight.list.count(), 0)
        for i in range(v.preflight.list.count()):
            v.frame.go("preflight")
            v.preflight.list.setCurrentRow(i)
            go = (v.preflight.issue() or {}).get("go")
            if go and v.preflight.b_go.isEnabled():
                QTest.mouseClick(v.preflight.b_go, Qt.LeftButton)
                self.assertEqual(v.frame.current(), go)
        d = G.new_design(400, 300, name="Cartel de la peña")
        os.makedirs(G.designs_dir(self.cfg), exist_ok=True)
        with open(os.path.join(G.designs_dir(self.cfg), d["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(d, f)
        v.frame.go("designs")
        m = v.b_from.menu()
        m.aboutToShow.emit()
        subs = {a.text(): a.menu() for a in m.actions()}
        next(a for a in subs["Diseños de Graphics"].actions() if a.text() == "Cartel de la peña").trigger()
        self.assertEqual(len(v.doc["designs"]), 2)
        v.undo()
        self.assertEqual(len(v.doc["designs"]), 1)
        v.hide()

    def test_anadir_desde_la_biblioteca_y_desde_vector(self):
        import flow_assets as FA
        import vector_model as VM
        from PIL import Image
        v, _did = self._job()
        png = os.path.join(self.dir, "Escudo de la peña.png")
        Image.new("RGBA", (300, 300), (200, 30, 30, 255)).save(png)
        FA.Library(self.cfg).add(FA.asset_record(png, module="file"))
        os.makedirs(VM.docs_dir(self.cfg), exist_ok=True)
        VM.save(VM.new_document(200, 100, "Lazo"), os.path.join(VM.docs_dir(self.cfg), "Lazo" + VM.EXT))
        v.show()
        v.frame.go("designs")
        m = v.b_from.menu()
        for group, name in (("Biblioteca", "Escudo de la peña"), ("Documentos de Vector", "Lazo")):
            m.aboutToShow.emit()
            subs = {a.text(): a.menu() for a in m.actions()}
            next(a for a in subs[group].actions() if a.text().startswith(name)).trigger()
            self.assertEqual(len(v.doc["designs"]), 2, group)
            v.undo()
            self.assertEqual(len(v.doc["designs"]), 1, group)
        v.hide()

    def test_receta_y_pincel_del_blanco(self):
        v, did = self._job()
        v.frame.go("prep")
        v.prep._pick(did)
        v.prep.add_step("trim")
        QTest.mouseClick(v.prep.b_save_recipe, Qt.LeftButton)
        QTest.mouseClick(v.prep.b_del, Qt.LeftButton)
        self.assertEqual(v.doc["designs"][0]["steps"], [])
        v.prep._fill_recipes()
        v.prep.recipe_menu.actions()[0].trigger()
        self.assertEqual([s["type"] for s in v.doc["designs"][0]["steps"]], ["trim"])
        v.frame.go("white")
        v.white._pick(did)
        QApplication.processEvents()
        v.white.brush.setCurrentIndex(1)
        v.white.brush.activated.emit(1)
        c = v.white.preview.rect().center()
        QTest.mousePress(v.white.preview, Qt.LeftButton, pos=c)
        QTest.mouseMove(v.white.preview, c + QPoint(12, 0))
        QTest.mouseRelease(v.white.preview, Qt.LeftButton, pos=c + QPoint(12, 0))
        self.assertEqual(len(v.doc["designs"][0]["white"]["edits"]), 1)
        QTest.mouseClick(v.white.b_clear, Qt.LeftButton)
        self.assertFalse(v.doc["designs"][0].get("white", {}).get("edits"))
        v.hide()

    def test_sin_trabajo_ningun_boton_falla(self):
        v = self.v
        v.resize(1800, 1000)
        v.show()
        QApplication.processEvents()
        self.assertIsNone(v.doc)
        real, QFileDialog.getOpenFileNames = QFileDialog.getOpenFileNames, staticmethod(lambda *a, **k: ([], ""))
        get, QInputDialog.getText = QInputDialog.getText, staticmethod(lambda *a, **k: ("", False))
        bad, hook = [], sys.excepthook
        sys.excepthook = lambda *a: bad.append(a[1])
        try:
            for k in v.frame.keys():
                v.frame.go(k)
                QApplication.processEvents()
                for b in v.frame.page(k).findChildren(QAbstractButton):
                    if b.isVisible() and b.isEnabled() and not (hasattr(b, "menu") and b.menu()) and "carpeta" not in b.text():
                        QTest.mouseClick(b, Qt.LeftButton)
            self.assertEqual((bad, v.doc), ([], None))
        finally:
            sys.excepthook = hook
            QFileDialog.getOpenFileNames, QInputDialog.getText = real, get
            v.hide()

    def test_los_datos_del_trabajo_se_escriben_y_vuelven(self):
        v, _did = self._job()
        v.frame.go("job")
        for w, get in ((v.client, lambda: v.doc["client"]["name"]), (v.client_ref, lambda: v.doc["client"]["ref"]),
                       (v.material, lambda: v.doc["material"]), (v.due, lambda: v.doc["due"])):
            w.setFocus()
            QTest.keyClicks(w, "Prueba")
            QTest.keyClick(w, Qt.Key_Return)
            self.assertEqual(get(), "Prueba")
        v.j_notes.setPlainText("Pecho izquierdo")
        self.assertEqual(v.doc["notes"], "Pecho izquierdo")
        v.save_now()
        w = self.DV.DtfView(self.cfg, None, self.DV.QSettings(self.ini, self.DV.QSettings.IniFormat))
        w._open_last()
        self.assertEqual((w.client.text(), w.due.text(), w.j_notes.toPlainText()), ("Prueba", "Prueba", "Pecho izquierdo"))
        w.shutdown()
        w.deleteLater()
        v.hide()

    def test_las_tarjetas_se_apilan_si_no_caben(self):
        import workspaces.view_kit as VK
        p = VK.Page("Trabajo")
        a, b = p.row("Datos", "Historial")
        for c in (a, b):
            c.add(QLabel("x"))
        p.resize(700, 500)
        p.show()

        def look():
            for _ in range(5):
                QApplication.processEvents()
            return p._rows[0].direction(), p.horizontalScrollBar().maximum()
        try:
            self.assertEqual(look(), (QHBoxLayout.LeftToRight, 0))
            wide = QLabel("lo que llega después")
            wide.setMinimumWidth(480)
            a.add(wide)                                                       # crece con la página ya a la vista
            b.setMinimumWidth(200)
            self.assertEqual(look(), (QHBoxLayout.TopToBottom, 0))
            p.resize(1200, 500)
            self.assertEqual(look(), (QHBoxLayout.LeftToRight, 0))
        finally:
            p.hide()
            p.deleteLater()


if __name__ == "__main__":
    unittest.main()
