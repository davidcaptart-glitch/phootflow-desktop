"""EDITS en el marco nuevo (`edits_frame`): las seis tareas, sus herramientas, el panel «Capas» y que al apagar cada mando vuelve a su sitio."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

import edits_layout as EDL
from tests.test_shell_frame import FrameCase, pump


def tree(v):
    """Dónde está cada mando de Edits (los menús y las filas que se rehacen, no)."""
    out = {}
    names = ("film", "layer_list", "blend_cb", "opacity", "clip_chk", "opt_mode", "opt_size", "opt_hard", "opt_str", "opt_sel", "opt_shape", "opt_feather",
             "opt_hint", "swatches", "ed_portrait", "ed_f_ok", "ed_f_ret", "lib_info", "banner_wrap", "refs", "hist_list", "b_export", "fmt", "size", "quality",
             "cmp_bar", "ed_palette", "ed_vcard", "ed_pill", "ed_left", "ed_right", "props_title")
    for n in names:
        w = getattr(v, n)
        p, path = w.parentWidget(), []
        while p is not None and p is not v:
            path.append(p.objectName() or type(p).__name__)
            p = p.parentWidget()
        out[n] = (path, w.isHidden(), w.minimumWidth(), w.maximumWidth(), w.height() if w.isVisibleTo(v) and n != "props_title" else 0)
    for k, ws in v.ed_group_extra.items():
        out[k] = [(type(w.parentWidget()).__name__, w.isHidden()) for w in ws]
    return out


class Edits(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        for n in ("uno.jpg", "dos.jpg"):
            Image.new("RGB", (900, 600), (90, 120, 160)).save(os.path.join(cls.dir, n))
        cls.sh.switch("edits")
        cls.v = cls.sh.made("edits")

    def setUp(self):
        super().setUp()
        for k in ("open", "pin", "film"):
            self.sh.s.remove("marco/edits/" + k)
        self.sh.switch("edits")
        if self.v.cur is None and self._testMethodName != "test_a_empty":
            self.v.open_folder(self.dir)
            QTest.qWait(300)
            self.v.film.setCurrentRow(0)
            QTest.qWait(600)
        EDL.select_group(self.v, "retouch")

    def tearDown(self):
        self.sh.menus.input.set_mode("auto", emit=True)
        pump()

    def deck(self):
        self.on()
        QTest.qWait(150)
        self.f = self.sh.frame_c
        return self.v.mc

    def test_a_empty(self):
        d = self.deck()
        d.sync()
        self.assertTrue(d.blank.isVisible() and d.blank.go.isVisible())
        self.assertFalse(d.row.isVisible() or d.panel.isVisible())       # sin foto, ni herramientas ni capas

    def test_icons_with_their_name(self):
        """D-512: cada grupo y cada herramienta, con su dibujo, su nombre y su tecla."""
        import os

        import edits_frame as EF
        import shell_buttons as B
        d = self.deck()
        self.assertEqual(set(d.icons), set(d.bt))
        self.assertEqual(set(EF.TOOL_ICON), set(d.tb))
        for name in (*d.icons.values(), *EF.TOOL_ICON.values()):
            self.assertTrue(os.path.isfile(os.path.join(B.TASKS, name + ".svg")), name)
        d.tb["clone"].click()
        pump()
        b = d.bt["retouch"]
        self.assertEqual((b.word(), b.icon_name, b._small(b.value())), ("Retoque", "clonar", ""))
        self.assertTrue(b.toolTip().startswith("Clonar\n"))
        self.assertEqual(b.accessibleName(), "Retoque, Clonar")
        self.assertEqual(d.bt["montage"].icon_name, "fotomontaje")
        self.assertEqual(d.bt["photos"]._small(d.bt["photos"].value()), "1 de 2")
        self.assertEqual(d.tb["heal"].accessibleName(), "Corrector, J")
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
            for key, _n, tools in EDL.GROUPS:
                EDL.select_group(self.v, key)
                d.sync()
                pump()
                for x in (*d.bt.values(), *(d.tb[t] for t in tools)):
                    self.assertFalse(x.isVisible() and x.width() < x.sizeHint().width(), (mode, key, x.word()))

    def test_b_everything_goes_back(self):
        EDL.select_group(self.v, "paint")                               # la primera vez, los colores entran en la paleta
        EDL.select_group(self.v, "retouch")
        QTest.qWait(200)
        before, look = tree(self.v), self.v.grab().toImage()
        d = self.deck()
        for k, _n, _t in EDL.GROUPS:
            d.press(k)
            QTest.qWait(30)
        for k in ("photos", "export", "refs", "photos"):
            d.press(k)
            QTest.qWait(30)
        EDL.select_group(self.v, "retouch")
        self.f.set_on(False)
        QTest.qWait(200)
        after = tree(self.v)
        for k in before:
            self.assertEqual(after[k], before[k], k)
        self.assertEqual(self.v.grab().toImage(), look)                  # y se ve igual, al píxel

    def test_tasks_tools_and_keys(self):
        d, v = self.deck(), self.v
        self.assertEqual([k for k in d.bt], ["retouch", "paint", "select", "montage", "text", "effects", "photos", "more"])
        for k, _n, tools in EDL.GROUPS:
            if v.ed_group != k:
                d.press(k)
            d.sync()
            self.assertEqual([t for t, b in d.tb.items() if b.isVisible()], [t for t in d.tb if t in tools], k)
            self.assertTrue(d.bt[k].is_on())
            for t in tools:                                              # todas las herramientas se pulsan de verdad
                d.tb[t].click()
                self.assertEqual((v.tool, v.ed_group), (t, k))
        v.set_tool("clone")                                              # una tecla: la tarea va con ella
        d.sync()
        self.assertTrue(d.bt["retouch"].is_on() and d.tb["clone"].is_on())
        self.assertEqual(d.value("retouch"), "Clonar")
        d.press("paint")
        d.press("retouch")
        self.assertEqual(v.tool, "clone")                                # se acuerda de la última de cada tarea
        d.press("retouch")
        self.assertEqual(d.at, "")                                       # otra vez la misma: esconde el panel
        d.press("retouch")
        self.assertEqual(d.at, "layers")
        self.assertFalse(d.row.geometry().intersects(d.bar.geometry()))
        self.assertFalse(d.row.geometry().intersects(d.panel.geometry()))

    def test_nothing_is_lost(self):
        d, v = self.deck(), self.v
        for k, ws in v.ed_group_extra.items():
            d.press(k)
            d.sync()
            for w in ws:
                self.assertTrue(d.panel.isAncestorOf(w) and not w.isHidden(), (k, getattr(w, "text", lambda: w)()))
        m = QMenu()
        d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for w in ("Referencias", "Exportar: formato, tamaño y calidad…", "Filtro", "Capa", "Imagen", "Selección", "Texto", "Guardar como PSD con capas…",
                  "Vectorizar para imprenta…", "Descartar el retoque de esta foto…"):
            self.assertIn(w, words)

    def test_a_new_layer_opens_its_properties(self):
        d, v = self.deck(), self.v
        v.set_tool("heal")
        QTest.qWait(80)
        self.assertEqual(d.sec, "tool")
        v.add_adjust("exposure")
        QTest.qWait(400)
        self.assertEqual(d.sec, "props")
        self.assertTrue(d.props_box.isVisible())
        v.undo()

    def test_no_layer_is_wider_than_the_panel(self):
        import edits_adjust as EA
        d, v = self.deck(), self.v
        wide = {}
        for k, make in [(k, v.add_adjust) for k in EA.ADJUSTMENTS] + [(k, v.add_layer) for k in ("portrait", "text", "paint", "speed", "background", "particles", "enhance")]:
            n = len(v.doc["layers"])
            make(k)
            QTest.qWait(60)
            d.sync()
            if d.body.minimumSizeHint().width() > d.width_of("layers") - 24:
                wide[k] = d.body.minimumSizeHint().width()
            self.assertGreater(len(v.doc["layers"]), n, k)
            v.undo()
        self.assertEqual(wide, {})

    def test_dragged_slider_is_one_step(self):
        """Al soltar el regulador, el valor ya está puesto: el paso se apunta igual y Ctrl+Z solo quita eso."""
        v = self.v
        self.deck()
        v.add_layer("skin")
        QTest.qWait(60)
        n = v.hpos
        for x in (60, 70, 80):
            v.skin_amount.changed.emit("amount", x, False)
        v.skin_amount.changed.emit("amount", 80, True)
        QTest.qWait(350)
        self.assertEqual(v.hpos, n + 1)
        v.undo()
        self.assertEqual([(x["kind"], x["amount"]) for x in v.doc["layers"][-1:]], [("skin", 55)])
        v.undo()

    def test_logo_cancelled_leaves_nothing(self):
        v = self.v
        n = len(v.doc["layers"])
        v._ask_logo = lambda: ""
        try:
            v.add_layer("logo")
        finally:
            del v._ask_logo
        self.assertEqual(len(v.doc["layers"]), n)

    def test_nothing_to_remove_is_off(self):
        v = self.v
        v.add_layer("skin")
        QTest.qWait(60)
        off = [b.isEnabled() for b, _ in v._only_when]
        self.assertFalse(any(off))
        v.undo()

    def test_new_canvas_shows_its_colour(self):
        """«Nuevo lienzo» se abre con el marco y sin él, y enseña el color del fondo."""
        from unittest import mock

        from PySide6.QtWidgets import QDialog, QPushButton
        seen = []

        def look(dlg):
            b = next(b for b in dlg.findChildren(QPushButton) if b.text().startswith("#"))
            seen.append((b.icon().isNull(), "border-left" in b.styleSheet()))
            return QDialog.Rejected
        with mock.patch.object(QDialog, "exec", look):
            self.v.new_canvas()
            self.deck()
            self.v.new_canvas()
        self.assertEqual(seen, [(True, True), (False, False)])

    def test_photos_and_empty(self):
        d, v = self.deck(), self.v
        self.assertTrue(d.blank.isHidden())
        if not d.film_on:
            d.press("photos")
        self.assertTrue(d.strip.isVisible() and d.strip.isAncestorOf(v.film))
        self.assertLessEqual(d.panel.geometry().bottom(), d.strip.y())
        d.press("photos")
        self.assertFalse(d.strip.isVisible())

    def test_pen_and_touch(self):
        d = self.deck()
        inp = self.sh.menus.input
        try:
            for mode in ("touch", "pen"):
                inp.set_mode(mode, emit=True)
                QTest.qWait(150)
                d.sync()
                self.assertFalse(d.row.geometry().intersects(d.bar.geometry()), mode)
                self.assertFalse(d.row.geometry().intersects(d.panel.geometry()), mode)
                self.assertFalse(any(b.hint for b in d.tb.values()))
        finally:
            inp.set_mode("mouse", emit=True)


if __name__ == "__main__":
    unittest.main()
