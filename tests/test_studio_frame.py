"""STUDIO en el marco nuevo (D-493, trozo 5): nada de lo de hoy se pierde, cada tarea abre lo suyo y al apagar todo vuelve a su sitio."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QComboBox, QListWidget, QMenu, QWidget  # noqa: E402

import fold_panel as FP  # noqa: E402
import shell_frame as F  # noqa: E402
import studio as ST  # noqa: E402
import studio_frame as SF  # noqa: E402
import studio_layout as SL  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402

# lo de la barra de herramientas de siempre (escondida) → dónde está ahora: tarea, «Más», el panel o el marco
BAR = {"b_crop_bar": "crop", "b_bw_bar": "panel:bw_cb", "b_splash_bar": "panel:splash_cb", "b_proof": "Prueba de color", "b_auto": "auto",
       "b_copy": "Copiar ajustes", "b_paste": "Pegar ajustes", "b_sync": "Sincronizar", "b_reset": "Restablecer", "b_vector": "Versión ilustrada",
       "b_export": "marco"}
TOOLS = {"hand": "move", "crop": "crop", "brush": "brush", "erase": "mt", "dropper": "mt"}


def tree(view) -> dict:
    """Dónde está cada widget: padre, puesto en su caja, si se ve y lo que mide de fijo."""
    out = {}
    for w in view.findChildren(QWidget):
        if view.st_mask_panel.isAncestorOf(w):                 # sus renglones se rehacen solos con cada máscara
            continue
        lay = FP.find_layout(w)
        out[w] = (w.parentWidget(), lay.indexOf(w) if lay is not None else -1, w.isHidden(), w.maximumWidth(), w.maximumHeight())
    return out


class Studio(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dir = os.path.join(tempfile.mkdtemp(), "Prueba")
        os.makedirs(cls.dir)
        for i in range(3):
            im = np.full((400, 600, 3), 90 + 40 * i, np.uint8)
            cv2.circle(im, (300, 200), 80, (40, 90, 200), -1)
            cv2.imwrite(os.path.join(cls.dir, f"dibujo{i}.jpg"), im)
        cls.v = cls.sh.view("studio")
        cls.sh.switch("studio")
        pump(20)
        cls.v.open_folder(cls.dir)
        for _ in range(400):
            pump(1)
            if cls.v.canvas.pm is not None:
                break
            QTest.qWait(20)

    def setUp(self):
        super().setUp()
        for k in ("open", "pin", "film", "part"):
            self.sh.s.remove("marco/studio/" + k)
        self.sh.switch("studio")
        self.v.set_compare("off")
        SL.set_tool(self.v, None)
        SL.select_group(self.v, "light")
        pump()

    def tearDown(self):
        self.sh.tabs.view_buttons["one"].click() if "one" in self.sh.tabs.view_buttons else None
        self.sh.menus.input.set_mode("auto", emit=True)
        self.sh.s.remove(F.HAND_KEY)
        pump()

    def deck(self) -> SF.StudioDeck:
        self.on()
        pump()
        return self.v.mc

    def wait(self, fn, n=300):
        for _ in range(n):
            if fn() is not None:
                return fn()
            pump(1)
            QTest.qWait(20)

    def test_icons_with_their_name(self):
        """D-512: junto al dibujo, la cifra; qué se ha cambiado, entero en la ayuda y para el lector de pantalla."""
        d = self.deck()
        self.assertEqual(set(d.icons), set(d.bt))
        d.sync()
        for v, small in (("Viñeta −15", "−15"), ("+0,33", "+0,33"), ("Blanco y negro", "B/N"), ("–", ""), ("Selectivo", "Selectivo")):
            b = d.bt["effects"]
            with mock.patch.object(SF.StudioDeck, "value", lambda self, k, v=v: v):
                b.sync()
                self.assertEqual(b._small(b.value()), small)
                self.assertEqual(b.accessibleName(), "Efectos" if v == "–" else f"Efectos, {v}")
                self.assertEqual(b.toolTip().startswith(v + "\n"), small not in ("", v))
        self.assertEqual(d.short("presets", "Boda en la playa, cálido"), "Boda en l…")
        d.sync()
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
            for part, _w, _t in d.parts:
                d.choose(part)
                pump()
                self.assertFalse([k for k, b in d.bt.items() if b.isVisible() and b.width() < b.sizeHint().width()], (mode, part))

    # ------------------------------------------------------------ mando a mando
    def test_every_control_is_still_there(self):
        v = self.v
        inside = [w for sc in v.st_pages.values() for w in sc.findChildren(QWidget) if isinstance(w, (QAbstractButton, QComboBox, QListWidget))]
        left = [w for s in v.st_left.findChildren(ST.Section) if s.title in ("Presets", "Instantáneas") for w in s.findChildren(QWidget)
                if isinstance(w, (QAbstractButton, QComboBox, QListWidget))]
        old = {n: getattr(v, n) for n in BAR}
        bar = v.b_export.parentWidget()
        loose = [w for w in bar.findChildren(QAbstractButton) if w not in old.values() and not v.cmp_bar.isAncestorOf(w)]
        other = [w.toolTip()[:19] for w in {*loose} - {*v.stars, v.b_pick, v.b_rej}]
        self.assertEqual(other, ["Retocar esta foto e"])            # Más › Retocar en Edits. Si alguien añade un botón aquí, que diga adónde va
        self.assertEqual(set(v.st_tool_btn), set(TOOLS))
        d = self.deck()
        for w in inside + left:
            self.assertTrue(d.panel.isAncestorOf(w), w)
        for k, r in {**v.rows, **v.mrows}.items():
            self.assertTrue(d.panel.isAncestorOf(r), k)
        for w in (*v.stars, v.b_pick, v.b_rej, v.film, v.filter, v.nav_info):
            self.assertTrue(d.strip.isAncestorOf(w), w)
        self.assertTrue(d.nav.isAncestorOf(v.nav))
        self.assertTrue(d.note.isAncestorOf(v.b_use) and d.note.isAncestorOf(v.b_back))
        self.assertTrue(d.panel.isAncestorOf(v.refs) and d.panel.isAncestorOf(v.st_histo) and d.panel.isAncestorOf(v.exif))
        m = QMenu()
        d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for name, to in BAR.items():
            if to.startswith("panel:"):
                self.assertTrue(d.panel.isAncestorOf(getattr(v, to[6:])), name)
            elif to not in ("marco", "auto", "crop"):
                self.assertTrue(any(x.startswith(to) for x in words), (name, words))
        for x in ("Referencias", "Propagar", "Guardar una instantánea", "Encuesta", "Combinar en HDR", "Combinar en panorama", "Retocar en Edits",
                  "Abrir directamente en VECTOR"):
            self.assertTrue(any(w.startswith(x) for w in words), x)
        for k, to in TOOLS.items():
            self.assertIn(k if to == "mt" else to, d.mt_btn if to == "mt" else d.bt)
        self.assertEqual({"show", "active"} - set(d.mt_btn), set())

    def test_off_leaves_everything_in_its_place(self):
        self.v.st_mask_panel.refresh()
        before = tree(self.v)
        margins = [s.lay.contentsMargins() for s in self.v.findChildren(ST.Section)]
        d = self.deck()
        for k in ("presets", "color", "masks", "crop", "crop", "photos", "photos"):
            d.press(k)
            pump()
        d.press("light")
        d.tool("hand")
        d.tool("hand")
        self.f.set_on(False)
        pump(10)
        after = tree(self.v)
        self.assertEqual(set(before), set(after))
        name = lambda w: (type(w).__name__, w.objectName(), getattr(w, "title", ""))      # noqa: E731
        self.assertEqual([], [(name(w), before[w], after[w]) for w in before if before[w] != after[w] and w is not self.v.st_toast
                              and not w.objectName().startswith("qt_")])          # las barras de desplazamiento las pone y las quita Qt
        self.assertEqual(margins, [s.lay.contentsMargins() for s in self.v.findChildren(ST.Section)])
        self.assertIsNone(self.v.mc)
        self.assertEqual(self.v.canvas._area().x(), 12)
        self.assertFalse(any(r.mc or r.on_drag for r in self.v.findChildren(SL.BarSlider)))

    # ------------------------------------------------------------ tareas
    def test_tasks_open_their_panel_and_say_their_value(self):
        d, v = self.deck(), self.v
        self.assertEqual(d.at, "light")
        self.assertEqual(d.bt["photos"].value(), "1 de 3")
        for k in ("presets", "color", "effects", "detail", "masks", "ai", "light"):
            d.bt[k].click()
            pump()
            self.assertEqual((d.at, d.panel.isVisible(), d.bt[k].is_on()), (k, True, True))
        d.bt["light"].click()
        self.assertFalse(d.panel.isVisible())
        v.rows["exposure"].set_value(0.6, emit=True)
        v.rows["vignette"].set_value(-15, emit=True)
        d.sync()
        self.assertEqual((d.bt["light"].value(), d.bt["effects"].value()), ("+0,60", "Viñeta −15"))
        d.bt["crop"].click()
        pump()
        self.assertTrue(v.crop_mode and d.at == "crop")
        d.bt["crop"].click()
        pump()
        self.assertFalse(v.crop_mode or d.at)                              # vuelve a como estaba: sin panel
        QTest.mouseClick(d.dock.b["full"], Qt.LeftButton)
        self.assertEqual(v.canvas.cmp.mode, "full")
        self.assertIsNotNone(self.wait(lambda: v.canvas.before))              # el antes llega (antes tiraba el hilo del revelado)
        QTest.mouseClick(d.dock.b["full"], Qt.LeftButton)
        self.assertEqual(v.canvas.cmp.mode, "off")

    def test_from_crop_to_another_panel_without_the_mouse_over(self):
        """Con el dedo o sin foto: el botón pulsado abre su panel, no deja la ventana sin ninguno."""
        d = self.deck()
        d.open("crop")
        d.press("ai")
        self.assertEqual(d.at, "ai")
        self.assertTrue(d.panel.isVisible())

    def test_nothing_is_cut_at_the_right(self):
        d = self.deck()
        for k, sc in self.v.st_pages.items():
            d.open(k)
            for s in sc.findChildren(ST.Section):
                s.head.setChecked(True)
            pump()
            self.assertLessEqual(sc.widget().minimumSizeHint().width(), sc.viewport().width(), k)

    def test_touching_the_photo_closes_the_loose_panel(self):
        d, c = self.deck(), self.v.canvas
        for pin, stays in ((True, True), (False, False)):
            d.panel.pin.setChecked(pin)
            d.open("light")
            pump()
            QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, QPoint(200, 300))
            pump()
            self.assertEqual(bool(d.at), stays)
        d.open("masks")
        QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, QPoint(200, 300))
        self.assertEqual(d.at, "masks")                                    # con las máscaras se trabaja sobre la foto

    def test_moving_a_setting_leaves_it_alone(self):
        d, f = self.deck(), self.f
        r = self.v.rows["contrast"]
        size, c = self.v.canvas.size(), r.rect().center()
        QTest.mousePress(r, Qt.LeftButton, Qt.NoModifier, c)
        for x in (10, 20):
            QTest.mouseMove(r, c + QPoint(x, 0))
        f.refresh()                                                        # el repaso de cada segundo no trae nada
        self.assertTrue(d.solo and d.panel.isVisible() and not d.panel.mask().isEmpty())
        self.assertFalse(any(g.isVisible() for g in (f.left, f.right, f.low_left, f.low_right, d.bar)))
        self.assertEqual(self.v.canvas.size(), size)
        QTest.mouseRelease(r, Qt.LeftButton, Qt.NoModifier, c + QPoint(20, 0))
        pump()
        self.assertTrue(not d.solo and d.panel.mask().isEmpty() and f.left.isVisible() and d.bar.isVisible())
        self.assertNotEqual(self.v.cur.settings["contrast"], 0)

    def test_mask_guides_and_veil_belong_to_masks(self):
        d, v = self.deck(), self.v
        d.press("masks")
        v.add_mask("radial")
        v.b_mshow.setChecked(True)
        self.assertIsNotNone(v._gz_comp())
        d.press("light")
        self.assertFalse(v.b_mshow.isChecked() or v._gz_comp() or v.canvas.mask_drawing())
        d.press("masks")
        self.assertTrue(v.b_mshow.isChecked() and v._gz_comp() and v.canvas.mask_drawing())
        d.press("masks")                                                   # cerrar el panel para ver más foto no las quita
        self.assertTrue(v.b_mshow.isChecked() and v._gz_comp())
        d.press("light")
        self.f.set_on(False)
        self.assertTrue(v.b_mshow.isChecked() and v._gz_comp())            # apagado, como siempre
        v.b_mshow.setChecked(False)
        v._delete_mask()
        pump(5)

    # ------------------------------------------------------------ el selector de arriba (D-505)
    def test_the_selector_shares_out_the_bar(self):
        d, f = self.deck(), self.f
        shown = lambda: {k for k, b in d.bt.items() if b.isVisible()}      # noqa: E731
        always = {"photos", "move", "more"}
        d.picks["develop"].click()
        pump()
        self.assertEqual(shown(), always | {"presets", "light", "color", "effects", "detail"})
        d.picks["retouch"].click()
        pump()
        self.assertEqual((shown(), d.at, self.v.crop_mode), (always | {"crop", "masks", "brush", "ai"}, "masks", False))
        self.assertEqual(self.sh.s.value("marco/studio/part"), "retouch")
        parts = [t for _k, _w, ts in d.parts for t in ts]
        self.assertEqual((len(parts), set(parts) | always), (len(set(parts)), set(d.bt)))        # cada tarea, en una sola parte
        self.assertFalse(any(d.sel.geometry().intersects(g.geometry()) for g in (f.left, f.right, d.panel, d.bar)))
        self.assertIn(d.sel, f.groups())
        next(e for e in f._palette() if e[1] == "Studio: Revelar")[3]()
        pump()
        self.assertEqual((d.part, d.at), ("develop", "light"))
        self.v.b_crop.toggle()                                             # la tecla R desde Revelar
        pump()
        self.assertEqual((d.part, d.bt["crop"].isVisible()), ("retouch", True))
        self.v.b_crop.toggle()
        pump()
        self.assertEqual((d.part, d.at), ("develop", "light"))
        f.tuck(True)
        self.assertFalse(d.sel.isVisible())
        f.tuck(False)

    def test_without_room_the_selector_sits_on_the_bar(self):
        d = self.deck()
        self.sh.tabs.view_buttons["split"].click()
        pump(12)
        self.assertTrue(d.sel.isVisible() and d.sel.y() > d.panel.y() and d.sel.geometry().bottom() < d.bar.y())
        self.assertFalse(d.sel.geometry().intersects(d.panel.geometry()))

    # ------------------------------------------------------------ sitios
    def test_tab_hides_and_brings_back(self):
        d = self.deck()
        self.f.tuck(True)
        pump()
        self.assertFalse(d.bar.isVisible() or d.panel.isVisible())
        self.f.tuck(False)
        pump()
        self.assertTrue(d.bar.isVisible() and d.panel.isVisible())

    def test_leaving_the_crop_for_the_presets(self):
        """De Recortar a Presets o a Referencias, el marco se cierra como al pasar a cualquier otro panel."""
        d, v = self.deck(), self.v
        for key in ("presets", "refs"):
            v.b_crop.setChecked(True)
            pump()
            self.assertTrue(v.crop_mode)
            d.press(key)
            pump()
            self.assertEqual((v.crop_mode, d.at), (False, key))

    def test_the_survey_wears_the_colour_of_studio(self):
        d, v = self.deck(), self.v
        self.assertEqual(v.survey.property("mcTone"), v.film.property("mcTone"))
        self.assertTrue(v.survey.property("mcTone"))

    def test_the_shot_is_said_in_plain_words(self):
        from unittest import mock
        import engine as E

        def meta(ph):
            ph.iso, ph.meta = 400, {"exposure": [(0.005,)], "fnumber": "[14/5]", "focal": "(35,)"}
        with mock.patch.object(E, "read_meta", meta):
            self.v._show_exif(self.v.cur)
        self.assertEqual(self.v.exif.text().split("   "), ["ISO 400", "1/200 s", "f/2.8", "35 mm"])

    def test_the_brush_is_let_go_in_develop(self):
        """En Revelar el pincel no está en la barra: si seguía encendido, un clic en la foto pintaba sin querer."""
        d, v = self.deck(), self.v
        d.choose("retouch")
        d.press("brush")
        self.assertEqual(v.st_tool, "brush")
        d.choose("develop")
        self.assertIsNone(v.st_tool)
        self.assertFalse(v.st_pill.isVisible())

    def test_a_broken_photo_does_not_show_the_one_before(self):
        v = self.v
        self.deck()
        self.wait(lambda: v.canvas.pm)
        try:
            v._on_proxy("ERROR:" + v.cur.path + "|No se pudo abrir")
            self.assertEqual((v.canvas.pm, v.canvas.before, v.canvas.msg, v.st_histo.bars), (None, None, "No se pudo abrir", None))
            v.canvas.grab()                                # el aviso se pinta entero, en varias líneas si hace falta
        finally:
            v.request(draft=False)
            self.wait(lambda: v.canvas.pm)

    def test_pen_puts_them_on_the_other_side(self):
        d = self.deck()
        self.sh.menus.input.set_mode("pen", emit=True)
        for hand, left in (("right", True), ("left", False)):
            self.f._hand(hand)
            pump()
            self.assertGreater(d.bar.height(), d.bar.width())
            self.assertEqual(d.bar.x() < self.f.root.width() / 2, left)
            self.assertEqual(d.panel.x() < self.f.root.width() / 2, left)
            self.assertFalse(d.bar.geometry().intersects(d.panel.geometry()))
            self.assertFalse(d.bar.geometry().intersects(self.f.low_left.geometry()))

    def test_small_screen_and_touch_send_the_rest_to_more(self):
        d = self.deck()
        self.sh.resize(1366, 740)
        self.sh.menus.input.set_mode("touch", emit=True)
        pump()
        self.sh.resize(1100, 740)
        pump()
        self.assertFalse({"photos", "more"} & set(d.hidden) or set(d.hidden) & set(d.away()))
        m = QMenu()
        d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for k in d.hidden:
            self.assertIn(next(t[1] for t in SF.TASKS if t and t[0] == k), words)
        self.assertFalse(d.bar.geometry().intersects(self.f.low_right.geometry()) or d.bar.geometry().intersects(self.f.low_left.geometry()))

    def test_the_way_back_to_events_is_never_under_a_panel(self):
        d = self.deck()
        self.v.edit_for_events(self.v.items[0].path, {}, lambda *a: None, lambda *a: None)
        self.addCleanup(lambda: (self.v.banner.hide(), setattr(self.v, "_events_cb", None)))
        for mode in ("mouse", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            d.toggle("light") if not d.at else None
            pump(8)
            self.assertFalse(d.note.isHidden())
            for g in d.note.parentWidget().findChildren(type(d.note), options=Qt.FindDirectChildrenOnly):
                if g is not d.note and not g.isHidden():
                    self.assertFalse(g.geometry().intersects(d.note.geometry()), (mode, g.accessibleName()))
            for b in (self.v.b_use, self.v.b_back):
                self.assertGreaterEqual(b.width(), b.minimumSizeHint().width())

    def test_only_the_focused_pane_shows_its_tasks(self):
        d = self.deck()
        self.sh.tabs.view_buttons["split"].click()
        pump(12)
        self.assertTrue(d.bar.isVisible() and self.v.isAncestorOf(d.bar))
        self.sh.switch("events")
        pump(12)
        self.assertFalse(d.bar.isVisible() or d.panel.isVisible())


if __name__ == "__main__":
    unittest.main()
