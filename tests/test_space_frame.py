"""Los espacios en el marco nuevo: sus apartados abajo, los mismos de siempre, y al apagarlo todo vuelve."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QRect  # noqa: E402

import broadcast as BC  # noqa: E402
import podcast as PC  # noqa: E402
import cinematics_shell as CS  # noqa: E402
import workspaces.registry as WR  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402

COMMON = ("brand", "celebration", "dtf", "engraving", "food", "illustration", "jewelry", "nightlife", "portrait", "print3d", "product",
          "real-estate", "signage", "sports", "tattoo")


class Spaces(FrameCase):
    @classmethod
    def setUpClass(cls):
        """Con CINEMATICS, ENGINEERING, BROADCAST y PODCAST encendidos: de fábrica no están, y aquí se miran todos."""
        env = mock.patch.dict(os.environ, {CS.ENV_VAR: "1", BC.ENV_VAR: "1", PC.ENV_VAR: "1", "PHOOTFLOW_BROADCAST_SIM": "3"})
        env.start()
        for m in (CS, BC, PC):
            cls.addClassCleanup(m.turn, False)
        cls.addClassCleanup(env.stop)
        super().setUpClass()

    def enter(self, sid):
        self.sh.switch("ws:" + sid)
        pump(12)
        self.assertEqual(self.sh.env, "ws:" + sid)
        return self.sh._ws_views()["ws:" + sid]

    def seen(self, v):
        fr = v.frame
        return (fr.nav.isHidden(), fr.route is not None and fr.route.isHidden(), fr.current(), fr.keys(), v.layout().contentsMargins().top(),
                v.layout().contentsMargins().bottom())

    def test_every_space_has_its_sections_below(self):
        self.assertTrue(all(WR.get("ws:" + k) is not None for k in COMMON))
        for sid in COMMON:
            with self.subTest(sid):
                self.f.set_on(False)
                v = self.enter(sid)
                before, air = self.seen(v), []
                if hasattr(v, "set_air"):                                                # llega a los bordes: recibe lo que ocupa el marco
                    was = v.set_air
                    v.set_air = lambda m: (air.append(m), was(m))
                self.on()
                pump(12)
                d, fr = v.mc, v.frame
                import shell_buttons as B
                self.assertEqual(set(d.icons), set(d.bt))                                # D-512: cada apartado, con su dibujo
                self.assertNotIn("apartado", d.icons.values())
                self.assertFalse([n for n in d.icons.values() if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
                self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()])
                open_ = [k for k in fr.keys() if not fr.is_locked(k)]
                self.assertTrue(d.bar.isVisible() and fr.nav.isHidden() and (fr.route is None or fr.route.isHidden()))
                self.assertEqual({k for k in d.bt if k != "more"}, set(open_))           # ninguno se pierde
                room = QRect(v.frame.mapTo(self.f.root, v.frame.rect().topLeft()), v.frame.size())
                if air:
                    l, t, r, b = air[-1]
                    room = room.adjusted(l, t, -r, -b)
                self.assertFalse(room.intersects(d.bar.geometry()) or room.intersects(self.f.left.geometry()))
                for k in open_:
                    if d._ready(k):
                        d.press(k)
                        pump()
                        self.assertIn(fr.current(), (k, "empty"))                # Brand sin marcas: su página vacía
                        self.assertTrue(fr.current() == "empty" or d.bt[k].is_on() if k not in d.hidden else d.bt["more"].is_on())
                fr.go("panel")
                self.f.set_on(False)
                pump(12)
                self.assertIsNone(v.mc)
                self.assertTrue(not air or air[-1] is None)
                self.assertEqual(self.seen(v), before if before[2] == "panel" else (*before[:2], fr.current(), *before[3:]))

    def test_sin_segunda_barra(self):
        """El nombre, una sola vez: lo útil de la cabecera va a un grupo, y deshacer y rehacer, a los del marco."""
        import space_frame as SF
        for sid in sorted(SF.SLIM):
            with self.subTest(sid):
                self.f.set_on(False)
                v = self.enter(sid)
                fr = v.frame
                was = [[lay.itemAt(i).widget() for i in range(lay.count())] for lay in (fr._left, fr._right)]
                self.assertFalse(fr.header.isHidden())
                self.on()
                pump(12)
                self.assertTrue(fr.header.isHidden())
                full = any(w is not None for row in was for w in row)
                self.assertEqual(v.mc.top.isHidden(), not full)                          # sin nada que poner, no hay grupo
                self.assertFalse(full and v.mc.top.geometry().intersects(self.f.left.geometry()) or full and v.mc.top.geometry().intersects(self.f.right.geometry()))
                if hasattr(v, "b_undo"):
                    self.assertFalse(self.f.b_undo.isHidden())
                    self.assertEqual(self.f.b_undo.isEnabled(), v.b_undo.isEnabled())
                self.f.set_on(False)
                pump(12)
                self.assertFalse(fr.header.isHidden())
                self.assertEqual(was, [[lay.itemAt(i).widget() for i in range(lay.count())] for lay in (fr._left, fr._right)])

    def test_apagados_no_se_entra(self):
        """CINEMATICS y ENGINEERING, de fábrica apagados: pedirlos no lleva a ningún sitio."""
        with mock.patch.dict(os.environ):
            del os.environ[CS.ENV_VAR]
            self.sh.s.remove(CS.KEY)
            self.assertFalse(CS.wanted(self.sh.s))
        self.addCleanup(CS.turn, True)
        CS.turn(False)
        for sid in CS.IDS:
            with self.subTest(sid):
                self.assertIsNone(WR.get("ws:" + sid))
                self.sh.switch("ws:" + sid)
                pump()
                self.assertEqual(self.sh.env, "events")

    def test_el_selector_no_queda_tapado(self):
        """A 1366 px, el menú del espacio y «Preparar · Entregar» caben sin pisarse, también con un nombre largo."""
        self.f.set_on(False)
        self.sh.resize(1366, 768)
        v = self.enter("celebration")
        self.on()
        pump(12)
        for name in ("Boda", "Boda de Marta y Andrés en la finca de los tilos con toda la familia"):
            v.name.setText(name)
            v.saved_lbl.setText("Guardado 12:30")
            self.f._soon.start()
            pump(12)
            sel, top = v.mc.sel, v.mc.top
            self.assertFalse(sel.isHidden() or top.isHidden())
            self.assertFalse(sel.geometry().intersects(top.geometry()), name)
            self.assertFalse(sel.geometry().intersects(self.f.right.geometry()), name)

    def test_los_lados_flotan(self):
        """La tira y las propiedades no son columnas: miden lo que llevan dentro, y al apagar el marco vuelven a serlo."""
        self.f.set_on(False)
        v = self.enter("dtf")
        sides = v.frame._sides
        v.frame.pages.setCurrentIndex(1)
        for s in (sides.left, sides.right):
            s.holder.show()
        self.on()
        pump(12)
        self.assertTrue(sides.floating)
        for s in (sides.left, sides.right):
            s.holder.show()
            pump(6)
            self.assertTrue(s.holder.floating)
            self.assertLess(s.holder.height(), v.frame.height() - 100)
        was = sides.left.holder.height()
        sides.left.panel.set_items([(str(n), f"Hoja {n}", "", None) for n in range(3)])
        pump(6)
        self.assertNotEqual(sides.left.holder.height(), was)
        self.f.set_on(False)
        pump(12)
        self.assertFalse(sides.floating or sides.left.holder.floating)

    def test_ilustracion_pinta_sin_la_barra_de_vector(self):
        """«Pintar»: los pasos de Ilustración y las capas; la barra de Vector, solo al pedir sus herramientas. Y todo vuelve."""
        self.on()
        v = self.enter("illustration")
        v.choose("exploradora")
        v.start()
        v.frame.go("paint")
        pump(20)
        p, d = v.paint, v.paint.view.mc
        self.assertTrue(v.mc.bar.isVisible() and d.panel.isVisible() and p.b_layers.isChecked())
        self.assertFalse(d.bar.isVisible() or d.row.isVisible() or d.sel.isVisible())
        p.b_layers.click()
        pump(6)
        self.assertFalse(d.panel.isVisible())
        p.b_more.click()
        pump(12)
        self.assertTrue(d.bar.isVisible() and self.f.b_undo.isVisible())                 # deshacer sigue a la vista
        self.assertFalse(v.mc.bar.isVisible())
        p.b_more.click()
        pump(12)
        self.assertTrue(v.mc.bar.isVisible() and not d.bar.isVisible())
        v.frame.go("panel")
        pump(12)
        self.sh.switch("vector")
        pump(12)
        self.assertFalse(self.sh.vector.vx_quiet)
        self.assertTrue(self.sh.vector.mc.bar.isVisible())

    def test_cambiar_el_nombre_sigue_en_un_menu_que_se_rehace(self):
        self.on()
        v = self.enter("illustration")
        v.choose("exploradora")
        v.start()
        for _ in range(3):
            v.menu.aboutToShow.emit()
            a = [x for x in v.menu.actions() if x.text().startswith("Cambiar el nombre")]
            self.assertEqual([x.isEnabled() for x in a], [True])
        with mock.patch("space_frame.SpaceDeck._rename") as r:
            a[0].trigger()
        self.assertEqual(r.call_count, 1)

    def test_celebration_has_its_selector_and_real_values(self):
        import celebration.model as CM
        v = self.enter("celebration")
        self.on()
        doc = CM.new_project("Boda inventada", "boda", "2027-06-12")
        CM.add(doc, "moments", name="Ceremonia", start="12:00", status="hecho")
        CM.add(doc, "moments", name="Cóctel", start="14:00")
        v._set_doc(doc)
        self.addCleanup(v._set_doc, None)
        self.f.refresh()
        pump(12)
        d = v.mc
        self.assertEqual([b.word() for b in d.picks.values()], ["Preparar", "Entregar"])
        self.assertEqual((d.value("timeline"), d.value("people"), d.value("event")), ("1 de 2", "", "Boda"))
        self.assertEqual(self.f._title()[0], "Boda inventada")
        v.frame.go("album")                                              # desde dentro del espacio, el selector va con ello
        pump(20)
        d.sync()
        self.assertEqual(d.part, "deliver")
        self.assertTrue(d.bt["album"].isVisible() and not d.bt["people"].isVisible())
        d.choose("prepare")
        self.assertTrue(d.bt["people"].isVisible() and v.frame.current() == "album")

    def test_more_says_what_is_coming(self):
        v = self.enter("engraving")
        self.on()
        pump(12)
        locked = [k for k in v.frame.keys() if v.frame.is_locked(k)]
        got = []
        with mock.patch.object(v.mc, "_pop", lambda m: got.extend((a.text(), a.isEnabled()) for a in m.actions() if a.text())):
            v.mc.press("more")
        self.assertEqual([t for t, on in got if t.endswith("Próximamente")], [v.mc.name(k) + " · Próximamente" for k in locked])
        self.assertFalse(any(on for t, on in got if t.endswith("Próximamente")))

    def test_a_borrowed_module_keeps_its_own_tasks(self):
        import tattoo.model as TM
        import tattoo.store as TS
        self.sh.switch("vector")
        pump(12)
        v = self.enter("tattoo")
        self.on()
        doc = TM.new_project("Rama inventada", v.p_style.currentData())
        d = TM.new_vector_design(doc, TS.designs_dir(v.cfg, doc["id"]), "Rama", 80, 120)
        TS.save(v.cfg, doc)
        v._set_doc(doc)
        self.addCleanup(v._set_doc, None)
        self.assertTrue(v.open_designer(d, TM.design_asset(doc, d)["path"]))
        self.f.refresh()
        pump(20)
        vec = self.sh.vector.mc
        self.assertTrue(vec.bar.isVisible())
        self.assertFalse(v.mc.bar.isVisible())
        at = QRect(vec.bar.mapTo(self.f.root, vec.bar.rect().topLeft()), vec.bar.size())
        self.assertFalse(any(at.intersects(g.geometry()) for g in (self.f.low_right, self.f.low_left) if g.isVisible()))
        v.close_designer()
        self.f.refresh()
        pump(20)
        self.assertTrue(v.mc.bar.isVisible())


if __name__ == "__main__":
    unittest.main()
