"""El historial del cliente en la ventana de verdad (D-533): ajustar, guardar, dar por hecho, añadir uno que ya tenía y borrarlo todo."""
import datetime
import os
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication

from tests.test_tattoo_clients import HEIGHT, WHO, Base
from tattoo import client_ui as CU
from tattoo import clients as C
from tattoo import fit_ui as FU
from tattoo import placement as PL
from tattoo import store as TS

APP = QApplication.instance() or QApplication([])


def settle(e, n=60):
    end = time.time() + n
    while time.time() < end:
        APP.processEvents()
        time.sleep(0.01)
        if e.idle():
            APP.processEvents()
            time.sleep(0.05)
            APP.processEvents()
            if e.idle():
                return
    raise AssertionError("no acaba")


class Palabras(unittest.TestCase):
    def test_centimetros(self):
        self.assertEqual([FU.read_cm(x) for x in ("33,8", "33.8 cm", " 100 ", "")], [338.0, 338.0, 1000.0, None])
        for bad in ("treinta", "-3", "0", "9999", "33,8,1"):
            self.assertRaises(ValueError, FU.read_cm, bad)

    def test_fechas_y_zonas(self):
        self.assertEqual([CU.day(x, False) for x in ("Hacia 2018", "3/2018", "3/6/2018", "")], ["2018", "2018-03", "2018-06-03", ""])
        self.assertEqual(CU.day("29/12/2026"), "2026-12-29")
        for bad in ("2018", "ayer", ""):
            self.assertRaises(C.ClientError, CU.day, bad)
        self.assertEqual((CU.said("2018", True), CU.said("2018-06-03", True)), ("Hacia 2018", "03/06/2018"))
        self.assertEqual([CU.zone_text(*x) for x in (("forearm", "L"), ("calf", "R"), ("ribs", "L"), ("back", ""), ("", ""))],
                         ["Antebrazo izquierdo", "Pantorrilla derecha", "Costillas, lado izquierdo", "Espalda", "Sin zona"])

    def test_la_tinta_de_una_foto(self):
        """De la foto se pinta la línea, no el trozo de piel; y lo guardado no se toca."""
        a = np.zeros((300, 400, 4), np.uint8)
        a[:] = (205, 160, 130, 255)
        a[140:160, 60:340] = (50, 45, 50, 255)
        was = a.copy()
        k = CU.ink_of(a)[..., 3]
        self.assertGreater(k[150, 200], 230)
        self.assertLess(k[40, 200], 12)
        self.assertTrue((a == was).all())


class Ventana(Base):
    def setUp(self):
        super().setUp()
        from tattoo.view import TattooView
        self.doc, m, _p = self.project()
        self.doc["bodymaps"][0]["placements"] = []
        TS.save(self.cfg, self.doc)
        self.v = v = TattooView(self.cfg)
        self.addCleanup(v.shutdown)
        v.resize(1400, 820)
        v.show()
        v.open_project(self.doc["id"])
        v.show_section("body_mapping")
        self.t = v.try3d
        settle(self.t.engine)
        b = self.t.canvas.stage.body
        at = b.hit((b.joint("lowerarm01.L") + b.joint("wrist.L")) / 2, (0, 0, 1))
        PL.place(v.doc, v.doc["bodymaps"][0], v.doc["designs"][0]["id"], at, 60)
        v._changed("Colocar un tatuaje")
        self.t.refresh()
        settle(self.t.engine)

    def client(self):
        cid = self.make()
        self.t._panel("fit")
        settle(self.t.engine)
        self.t.fit.f["arm"].setText("33,8")
        self.t.fit._typed("arm")
        with mock.patch.object(CU, "pick", lambda *_a: cid):
            self.t.b_client.click()
        settle(self.t.engine)
        self.v.show_section("client")
        settle(self.v.client.skin.engine)
        return cid, self.v.client

    def test_ajustar_con_la_cinta_y_tirando(self):
        t, v = self.t, self.v
        t.set_pose({"elbow.L": 60.0})
        settle(t.engine)
        t._panel("fit")
        settle(t.engine)
        self.assertEqual((t.pose, len(t.canvas.tapes)), ({}, 8))                             # se mide en la postura normal
        self.assertIsNotNone(t.canvas.before)
        size = list(v.doc["bodymaps"][0]["placements"][0]["size_mm"])
        t.fit.f["arm"].setText("33,8")
        t.fit._typed("arm")
        settle(t.engine)
        self.assertAlmostEqual(t.fit.now["arm"], 338, delta=1)
        self.assertEqual((t.fit.tag["arm"].text(), t.fit.tag["calf"].text()), ("con cinta", "calculado"))
        self.assertEqual(v.doc["bodymaps"][0]["placements"][0]["size_mm"], size)
        c = t.canvas
        s = next(s for s in c.tape_spots() if s["t"]["key"] == "waist" and s["side"] == 1)
        was = t.fit.now["waist"]
        self.assertTrue(c._grab(0, s["x"], s["y"]))
        c._own["moved"], c._mouse = True, (s["x"] + 12, s["y"])
        c._drag_now()
        c._own = None
        self.assertGreater(t.fit.now["waist"], was + 10)
        self.assertEqual(t.fit.tag["waist"].text(), "a ojo")
        v.undo()
        self.assertEqual((sorted(t.fit.want), t.fit.tag["arm"].text()), (["arm"], "con cinta"))
        t.fit.f["arm"].setText("mucho")
        t.fit._typed("arm")
        self.assertIn("33,8", t.fit.say.text())
        t.fit.f["arm"].setText("70")
        t.fit._typed("arm")
        self.assertIn("llega a", t.fit.say.text())
        t.fit.b_back.click()
        self.assertEqual(t.fit._id(v.doc["bodymaps"][0]["body"]), t.fit._id(t.fit.start))
        t._panel("")
        self.assertEqual(t.pose, {"elbow.L": 60.0})
        self.assertFalse(c.tapes or c.before)

    def test_guardar_hecho_y_borrar(self):
        cid, p = self.client()
        v = self.v
        self.assertEqual(C.load(self.cfg, cid)["body"]["measured"]["arm"]["how"], "tape")
        self.assertFalse(v.hist.can_undo())                                                  # deshacer no lo devuelve al proyecto
        with open(TS.path_of(self.cfg, v.doc["id"]), encoding="utf-8") as f:
            self.assertNotIn(str(HEIGHT), f.read())
        x = p.tattoos[0]
        self.assertEqual((x["state"], x["side"], x["zone"]), ("proposed", "L", "forearm"))
        p.select(x["id"])
        card = p.card[x["id"]]
        card.date.setText("mañana")
        with mock.patch.object(CU, "_warn") as w:
            card.b_done.click()
        w.assert_called_once()
        card.date.setText(datetime.date.today().strftime("%d/%m/%Y"))
        card.b_done.click()
        self.assertEqual(p.tattoos[0]["state"], "done")
        v.doc["bodymaps"][0]["placements"].clear()                                           # el proyecto cambia; lo hecho, no
        v._changed("Quitar")
        v.save_now()
        settle(p.skin.engine)
        self.assertEqual(len(C.load(self.cfg, cid)["tattoos"]), 1)
        with mock.patch.object(CU.EraseDialog, "exec", lambda d: 0):
            p.b_erase.click()
        self.assertTrue(C.listing(self.cfg))                                                 # cancelar no borra nada
        with mock.patch.object(CU.EraseDialog, "exec", lambda d: 1):
            p.b_erase.click()
        self.assertEqual((C.listing(self.cfg), p.currentIndex(), v.doc["bodymaps"], v.alias.text()), ([], 0, [], ""))
        self.assertEqual(self.seen(HEIGHT) + self.seen(WHO), [])

    def test_quitar_del_proyecto_lo_propuesto(self):
        cid, p = self.client()
        self.v.doc["bodymaps"][0]["placements"].clear()
        self.v._changed("Quitar")
        self.v._go("client")
        self.assertEqual((C.load(self.cfg, cid)["tattoos"], p.tattoos), ([], []))

    def test_uno_que_ya_tenia(self):
        cid, p = self.client()
        yy, xx = np.mgrid[0:600, 0:800]
        im = np.zeros((600, 800, 3), np.uint8) + np.uint8([205, 160, 130])
        im[(np.abs(yy - 300 - 20 * np.sin(xx / 40)) < 7) & (xx > 150) & (xx < 650)] = (50, 45, 50)
        photo, bad = os.path.join(self.tmp, "foto.jpg"), os.path.join(self.tmp, "rota.jpg")
        Image.fromarray(im).save(photo)
        with open(bad, "wb") as f:
            f.write(b"nada")
        p.b_had.click()
        h = p.had
        h.load_photo(bad)
        self.assertIn("No se puede leer", h.say.text())
        h.load_photo(photo)
        h._cut(np.array([[1, 1], [5, 1], [5, 5]], float))
        self.assertIn("demasiado pequeño", h.say.text())
        h._cut(np.array([[130, 250], [670, 250], [670, 350], [130, 350]], float))
        settle(h.skin.engine)
        h.add()
        self.assertIn("dónde lo lleva", h.say.text())
        b = h.skin.canvas.stage.body
        h._moved({"anchor": b.hit((b.joint("lowerleg01.L") + b.joint("foot.L")) / 2, (0, 0, 1))}, False)
        h._dropped()
        h.add()
        self.assertIn("cuánto mide", h.say.text())
        h.wide.setText("100")
        h._resize()
        h.name.setText("Olas")
        h.date.setText("Hacia 2018")
        h.zone.setCurrentIndex(h.zone.findText("Pantorrilla izquierda"))
        h.b_add.click()
        t = next(t for t in C.load(self.cfg, cid)["tattoos"] if t["state"] == "had")
        self.assertEqual((t["name"], t["date"], t["zone"], t["side"], t["size_mm"][0]), ("Olas", "2018", "calf", "L", 100.0))
        self.assertEqual((p.currentIndex(), h.art, h.lasso.photo), (1, None, None))
        settle(p.skin.engine)
        self.assertEqual({r["id"] for r in p.skin.last["layers"]}, {t["id"] for t in p.tattoos})
        p.b_had.click()
        h.b_no.click()
        self.assertEqual(p.currentIndex(), 1)

    def test_corregir_mover_quitar_y_retirar_el_permiso(self):
        cid, p = self.client()
        v, tid = self.v, p.tattoos[0]["id"]
        p.select(tid)
        p.card[tid].b_move.click()                                                           # a su sitio en «Probar en 3D», elegido
        self.assertEqual((v.frame.current(), self.t.pick), ("body_mapping", v.doc["bodymaps"][0]["placements"][0]["id"]))
        v.show_section("client")
        settle(p.skin.engine)
        p.card[tid].b_done.click()

        def fix(d):
            d.date.setText("nunca")
            d._take()
            self.assertTrue(d.out is None and d.say.text())
            d.date.setText("02/03/2025")
            d.wide.setText("64")
            d.name.setText("Brújula vieja")
            d._take()
            return d.result()
        with mock.patch.object(CU.FactsDialog, "exec", fix):
            p.card[tid].b_fix.click()
        x = C.load(self.cfg, cid)["tattoos"][0]
        self.assertEqual((x["name"], x["date"], x["size_mm"][0]), ("Brújula vieja", "2025-03-02", 64.0))
        for i in range(p.filter.count()):
            p.filter.setCurrentIndex(i)
            settle(p.skin.engine)
            self.assertEqual(len(p.skin.last["layers"]), 1 if p.filter.currentData() in ("", "done") else 0)
        with mock.patch.object(CU.QMessageBox, "exec", lambda b: 0), mock.patch.object(CU.QMessageBox, "clickedButton", lambda b: b.buttons()[0]):
            p.card[tid].b_drop.click()                                                       # cancelar
        self.assertEqual(len(p.tattoos), 1)
        with mock.patch.object(CU.QMessageBox, "exec", lambda b: 0), \
                mock.patch.object(CU.QMessageBox, "clickedButton", lambda b: next(x for x in b.buttons() if x.text() == "Quitar")):
            p.card[tid].b_drop.click()
        self.assertEqual((p.tattoos, C.load(self.cfg, cid)["tattoos"]), ([], []))
        with mock.patch.object(CU.EraseDialog, "exec", lambda d: 1):
            p.b_take.click()
        self.assertEqual((C.listing(self.cfg), p.currentIndex()), ([], 0))
        self.assertEqual(self.seen(HEIGHT) + self.seen(WHO), [])

    def test_ajustar_desde_la_ficha(self):
        """Sin su cuerpo aún: se parte del que hay, y «Guardar» ya sabe de quién es."""
        cid = self.make()
        v, p = self.v, self.v.client
        v.show_section("client")
        p.open(cid)
        self.assertFalse(p.sample.isHidden())
        p.b_adjust.click()
        settle(self.t.engine)
        self.assertEqual(self.t.b_client.text(), "Guardar en Cliente 12")
        self.t.b_client.click()
        self.assertTrue(C.load(self.cfg, cid)["body"])
        v.show_section("client")
        self.assertTrue(p.sample.isHidden())
        settle(p.skin.engine)
        p.b_adjust.click()
        settle(self.t.engine)
        self.assertEqual((v.frame.current(), len(self.t.canvas.tapes), v.doc["bodymaps"][0]["client"]), ("body_mapping", 8, cid))

    def test_elegir_cliente_pide_permiso(self):
        d = CU.PickDialog(self.cfg)
        rows = {d.list.item(i).text(): d.list.item(i) for i in range(d.list.count())}
        d.list.setCurrentItem(rows["Otro"])                                                  # consta como menor
        self.assertFalse(d.ok.isEnabled())
        self.assertIn("menor", d.say.text())
        d.list.setCurrentItem(rows["Cliente 12"])
        self.assertFalse(d.ok.isEnabled())
        d.who.setText(WHO)
        d.adult.setChecked(True)
        self.assertFalse(d.ok.isEnabled())
        d.agrees.setChecked(True)
        d.ok.click()
        self.assertEqual(C.find(self.cfg, self.ref), d.cid)
        d2 = CU.PickDialog(self.cfg)
        d2.find.setText("Nora")
        d2.b_new.click()
        self.assertEqual((d2.list.currentItem().text(), d2.ok.isEnabled()), ("Nora", False))


if __name__ == "__main__":
    unittest.main()
