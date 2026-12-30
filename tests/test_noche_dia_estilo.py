"""Noche y día (D-536) en ILUSTRACIÓN, JOYERÍA y FASHION: al cambiar con el trabajo abierto, lo del documento (el dibujo, la joya, la prenda) y lo que se
exporta quedan igual, aunque uno de sus colores sea justo uno del programa; y el visor de la joya y sus avisos cogen los colores de ahora."""
import json
import os
import unittest

import theme as T
import theme_live as TL
from tests import test_fashion_collection_ui as TF
from tests import test_illustration as TI
from tests import test_jewelry_view as TJ


def _only(base):
    """Las piezas de otra prueba, sin volver a pasar las suyas."""
    return {x: None for x in dir(base) if x.startswith("test_")}


class _Turns:
    def both_ways(self, state):
        """`state()` tiene que dar lo mismo de noche, de día y otra vez de noche."""
        self.addCleanup(TL.switch, T.NIGHT)
        was = state()
        for tid in (T.DAY, T.NIGHT):
            TL.switch(tid)
            self.assertEqual(T.THEME["id"], tid)
            self.assertEqual(state(), was)


class Ilustracion(_Turns, type("Base", (TI.TestVentana,), _only(TI.TestVentana))):
    def test_the_drawing_and_what_is_saved(self):
        from illustration import model as IM
        self.begin()
        self.v._paint_look({"top": T.of("BG", T.NIGHT).upper()}, "Color")
        self.v._sync()
        out = os.path.join(self.cfg, "fuera.png")

        def state():
            IM.export_png(IM.load_drawing(self.v._pdir()), out)
            with open(out, "rb") as f:
                return json.dumps(self.v.doc, sort_keys=True), json.dumps(IM.load_drawing(self.v._pdir()), sort_keys=True), f.read()
        self.assertIn(T.of("BG", T.NIGHT).upper(), json.dumps(self.v.doc["character"]))
        self.both_ways(state)


class Joyeria(_Turns, TJ.Base):
    def test_the_ring_and_its_pictures(self):
        import jewelry.photos as P
        v = self.start()

        def state():
            sc = P.scene(v.ring, "warm")
            return json.dumps(v.doc, sort_keys=True), sc["env"]["bg"], json.dumps(sc["materials"], sort_keys=True, default=str), len(v.hist.undo_stack)
        self.both_ways(state)

    def test_the_viewer_follows(self):
        v = self.start()
        self.addCleanup(TL.switch, T.NIGHT)
        for page in ("design", "stones", "check", "deliver", "design"):
            v.frame.go(page)
            for tid in (T.DAY, T.NIGHT):
                v.stage.cam.yaw = 77.0
                TL.switch(tid)
                self.assertEqual((v.page(), v.stage.sc["env"]["bg"], v.stage.cam.yaw), (page, T.BG, 77.0))

    def test_panels_are_not_made_again(self):
        """El panel de «Revisar» y lo de «Entregar» siguen siendo los mismos: rehacerlos a mitad del cambio los descolocaba."""
        from PySide6.QtGui import QColor, QPixmap
        from PySide6.QtWidgets import QFrame
        v = self.start()
        self.addCleanup(TL.switch, T.NIGHT)

        def flat(_which, w, h):
            pm = QPixmap(w, h)
            pm.fill(QColor(T.BG))
            return pm
        v.picture = flat
        v.frame.go("check")
        was = v.check.side.findChildren(QFrame)
        TL.switch(T.DAY)
        self.assertEqual(v.check.side.findChildren(QFrame), was)
        v.frame.go("deliver")
        v.deliver.by["print"].click()
        pic = v.deliver.printed
        for tid in (T.NIGHT, T.DAY):
            TL.switch(tid)
            self.assertIs(v.deliver.printed, pic)
            self.assertEqual(pic.pixmap().toImage().pixelColor(3, 3).name(), T.BG.lower())

    def test_the_sign_of_a_notice_follows(self):
        """El dibujo de un aviso ya puesto: con `icon(…).pixmap(…)` se quedaba el de antes."""
        import jewelry.ui_kit as U
        self.addCleanup(TL.switch, T.NIGHT)
        signs = lambda n: [x.pixmap().toImage() for x in n.findChildren(TJ.QLabel) if not x.pixmap().isNull()]  # noqa: E731
        a = [U.Notice(k, "Uno", "Dos") for k in U.TINT]
        for tid in (T.DAY, T.NIGHT):
            TL.switch(tid)
            for n, k in zip(a, U.TINT):
                self.assertTrue(signs(n))
                self.assertEqual(signs(n), signs(U.Notice(k, "Uno", "Dos")), (tid, k))
        look = lambda n: n.findChild(U.Dot).grab().toImage()  # noqa: E731  (lo pintado: Qt puede tener la hoja buena y pintar con la de antes)
        b = [U.Notice(k, "Uno", number="1") for k in U.TINT]
        [look(n) for n in b]
        for tid in (T.DAY, T.NIGHT):
            TL.switch(tid)
            for n, k in zip(b, U.TINT):
                new = U.Notice(k, "Uno", number="1")
                self.assertEqual(look(n), look(new), (tid, k))

    def test_what_is_wrong_keeps_its_red(self):
        v = self.start()
        v.edit(lambda r: r["band"].update(thick=0.8), "Fino")
        v.frame.go("check")
        self.addCleanup(TL.switch, T.NIGHT)
        self.assertTrue(v.stage.marks)
        for tid in (T.DAY, T.NIGHT):
            TL.switch(tid)
            self.assertLessEqual({m[1] for m in v.stage.marks}, {T.DANGER, T.CROSS_WARN})


class Moda(_Turns, type("Base", (TF.Page,), _only(TF.Page))):
    def test_the_garment_and_its_art(self):
        import fashion_design as DZ
        v = self.v
        DZ.add_layer(self.tee, DZ.new_layer("text", "front", text="MAR", color=T.of("BG", T.NIGHT).upper()))
        v.commit("Texto", what="all")
        piece = next(p for p in v.pieces_of() if p["id"] == "front")

        def state():
            im = DZ.render_piece(piece, DZ.layers(self.tee), 1.0)[0]
            return json.dumps(v.doc, sort_keys=True), [im.width(), im.height(), bytes(im.constBits())], len(v.hist.undo_stack)
        self.both_ways(state)

    def test_the_empty_colour_is_drawn_again(self):
        import fashion_kit_ui as FK
        self.addCleanup(TL.switch, T.NIGHT)
        seen = lambda b: b.icon().pixmap(14, 14).toImage()  # noqa: E731
        a = FK.ColorButton("Contorno")
        TL.switch(T.DAY)
        self.assertEqual(seen(a), seen(FK.ColorButton("Contorno")))

    def test_the_squares_behind_the_art(self):
        """Las miniaturas de «Enviar a DTF»: con cuadros de noche y de día (de noche salían negras) y al día al cambiar."""
        import fashion_dtf_ui as FDU
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QIcon, QImage
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        self.addCleanup(TL.switch, T.NIGHT)
        im = QImage(20, 10, QImage.Format_RGBA8888_Premultiplied)
        im.fill(Qt.transparent)
        w = QListWidget()
        self.addCleanup(w.deleteLater)
        w.addItem(QListWidgetItem(QIcon(FDU._thumb(im)), "Zona"))

        def corners():
            p = w.item(0).icon().pixmap(FDU.THUMB, FDU.THUMB).toImage()
            return p.pixelColor(2, 2).name(), p.pixelColor(10, 2).name()
        for tid in (T.NIGHT, T.DAY):
            TL.switch(tid)
            self.assertEqual(corners(), tuple(QColor(T.either(x, y)).name() for x, y in ((T.SURFACE_2, "MUTED"), (T.SURFACE_3, "FAINT"))))
            self.assertNotEqual(corners()[0], corners()[1])


if __name__ == "__main__":
    unittest.main()
