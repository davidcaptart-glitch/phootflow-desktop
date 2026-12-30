"""«Letra» en VECTOR (D-540), en la ventana de verdad: puntos, partir de una fuente, guardar y la lista."""
import json
import os
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QFontDatabase, QMouseEvent
from PySide6.QtTest import QTest

import font_list_ui as FLU
import font_mine as FN
import font_model as FM
import graphics_fonts as GF
import shell_open as SO
import theme as T
import theme_live
import vector_model as VM
from tests.shell_frame_case import FrameCase


class Letra(FrameCase):
    def setUp(self):
        super().setUp()
        self.f.set_on(True)
        self.sh.resize(1600, 900)
        self.f.set_environment("PF-CRV")
        self.sh.switch("vector")
        QTest.qWait(200)
        self.v = self.sh.made("vector")
        self.v.new_document(ask=False)
        QTest.qWait(80)
        self.d = self.v.mc

    def letter(self, *kinds):
        self.d.choose("font")
        QTest.qWait(60)
        m = self.d.font.mixer
        m.start_from(kinds[0] if kinds else "palo")
        for k in kinds[1:]:
            m.add(k)
        self.wait(lambda: m.busy is None)
        self.d.font.pages["ffrom"].use()
        QTest.qWait(60)
        return self.d.font.lt

    def wait(self, ok, ms=60000):
        for _ in range(ms // 40):
            if ok():
                return
            QTest.qWait(40)
        self.fail("no ha acabado")

    def text(self, family="Kanit", words="Regata Norte"):
        n = {**VM.TEXT_DEFAULTS, "id": VM.new_id(), "type": "text", "name": words, "visible": True, "locked": False, "opacity": 1.0,
             "matrix": [1, 0, 0, 1, 0, 0], "style": {"fill": "#112233", "stroke": None, "stroke_w": 0}, "text": words, "x": 100, "y": 300, "family": family}
        kids = VM.layers(self.v.doc)[-1]["children"]
        self.v._do("Texto", lambda tx: tx.insert(kids, len(kids), n))
        self.v.canvas.set_selection([n["id"]])
        return n

    def save(self, name):
        desk = self.d.font
        self.d.press("fsave")
        p = desk.pages["fsave"]
        p.name.setText(name)
        p._named()
        p.b_save.click()
        self.wait(lambda: desk.keeper.busy is None)
        QTest.qWait(120)
        return desk.keeper

    # ---- puntos
    def test_entrar_y_salir_deja_el_dibujo_como_estaba(self):
        before = json.dumps(self.v.doc["root"])
        self.d.choose("font")
        QTest.qWait(80)
        self.assertTrue(self.d.font.stage.isVisible())
        self.assertNotIn("font", self.v.doc, "mirar no crea nada")
        self.d.choose("draw")
        self.assertFalse(self.d.font.stage.isVisible())
        self.assertEqual(json.dumps(self.v.doc["root"]), before)

    def test_arrastrar_un_punto_es_un_paso_y_se_deshace(self):
        lt = self.letter()
        self.d.press("fpoints")
        QTest.qWait(80)
        c = self.d.font.stage.canvas
        was = json.dumps(lt.f, sort_keys=True)
        a = c._anchor_screen(c.ids[0])[0][2].toPoint()
        steps = len(self.v.history.undo_stack)
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, a)
        for k in (8, 20, 34):
            q = QPointF(a + QPoint(k, -k))
            c.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, q, QPointF(c.mapToGlobal(q)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, a + QPoint(34, -34))
        QTest.qWait(80)
        self.assertNotEqual(json.dumps(lt.f, sort_keys=True), was)
        self.assertEqual(len(self.v.history.undo_stack), steps + 1)
        self.v.undo()
        self.assertEqual(json.dumps(lt.f, sort_keys=True), was)

    def test_un_dibujo_que_es_una_letra_se_abre_en_letra(self):
        self.letter()
        self.v.save_now()
        p = self.v.path
        self.v.new_document(ask=False)
        QTest.qWait(60)
        self.assertEqual(self.d.part, "draw")
        self.v.open_path(p)
        QTest.qWait(80)
        self.assertEqual(self.d.part, "font")

    # ---- partir de
    def test_mezclar_con_una_de_las_libres_y_dice_lo_que_no_encaja(self):
        self.d.choose("font")
        m = self.d.font.mixer
        look = FLU.FS.look(FLU.FS.store_of(self.v), os.path.join(GF.HERE, GF.FILES["Kanit"] + ".ttf"))
        self.assertTrue(look["lic"])
        m.start_from("palo")
        m.add(look["path"], look)
        self.wait(lambda: m.busy is None)
        self.assertFalse(m.error)
        self.d.font.pages["ffrom"].use()
        lt = self.d.font.lt
        self.assertEqual(sum(x["share"] for x in lt.f["base"]["fonts"]), 100)
        self.assertTrue(lt.bad)
        for c in lt.bad:
            self.assertFalse(FM.rough(lt.f, lt.glyphs, c)[0].isEmpty(), c)
        self.assertEqual(FN.credits_of(lt.f)[0]["family"], "Kanit")

    def test_un_dibujo_nuevo_no_empieza_por_la_mezcla_del_anterior(self):
        self.letter("clasica", "gorda")
        self.v.new_document(ask=False)
        self.d.choose("font")
        self.d.press("ffrom")
        self.assertEqual([i["key"] for i in self.d.font.mixer.items], ["palo"])

    # ---- guardar
    def test_guardar_la_pone_en_mias_con_cifras_de_verdad_y_sin_instalarla(self):
        from fontTools.ttLib import TTFont
        self.letter("palo", "cuadrada")
        with mock.patch("graphics_online.windows_install") as system:
            k = self.save("Muelle Uno")
        system.assert_not_called()
        self.assertEqual(k.said[0], "ok", k.said)
        path = os.path.join(FN.folder(k.store), k.mine["file"])
        n = len([c for c in TTFont(path).getBestCmap() if c not in (32, 160)])
        page = self.d.font.pages["fsave"]
        page._count()
        self.assertEqual(page.n_all.value.text(), str(n))
        self.assertIn(f"{n} letras", k.said[2])
        self.assertTrue(QFontDatabase.hasFamily("Muelle Uno"))

    def test_en_la_gratuita_se_guarda_en_mias_pero_no_sale_del_programa(self):
        import free_export as FE
        self.letter()
        self.d.press("fsave")
        page = self.d.font.pages["fsave"]
        with mock.patch.object(FE, "blocked", return_value="no está en la versión gratuita"), mock.patch("free_export_ui._show") as say, \
                mock.patch("font_save_ui.QFileDialog.getSaveFileName") as path:
            page._export()
            page.system(True)
        path.assert_not_called()
        self.assertEqual(say.call_count, 2)
        self.assertFalse(self.d.font.keeper.system)
        self.assertEqual(self.save("Muelle Seis").said[0], "ok")

    def test_con_un_nombre_que_ya_existe_no_se_guarda(self):
        self.letter()
        k = self.save("Kanit")
        self.assertEqual(k.said[0], "bad")
        self.assertFalse(k.mine)

    def test_cambiar_una_que_ya_usan_no_cambia_los_disenos(self):
        lt = self.letter()
        k = self.save("Muelle Dos")
        first = k.mine["file"]
        d = os.path.join(self.v.cfg_dir, "diseños")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "cartel_letra.json"), "w", encoding="utf-8") as fh:
            json.dump({"pages": [{"elements": [{"type": "text", "font": "Muelle Dos"}]}]}, fh, ensure_ascii=False)
        self.addCleanup(os.remove, os.path.join(d, "cartel_letra.json"))
        lt.step("Más gruesa", lambda f: {**f, "spec": {**f["spec"], "w": f["spec"]["w"] + 20}})
        k = self.save("Muelle Dos")
        self.assertEqual(lt.f["name"], k.mine["family"])
        self.assertNotEqual(k.mine["family"], "Muelle Dos")
        self.assertTrue(os.path.isfile(os.path.join(FN.folder(k.store), first)), "la de antes sigue")
        self.assertEqual(FN.newer(k.store, ["Muelle Dos"]), {"Muelle Dos": k.mine["family"]})
        n = self.text("Muelle Dos")
        with mock.patch.object(FLU, "ask", return_value=False) as ask:
            FLU._offer(self.v, "vector")
            FLU._offer(self.v, "vector")
        self.assertEqual((ask.call_count, n["family"]), (1, "Muelle Dos"), "si dices que no, no insiste")
        self.v.doc["id"] = "otro"
        with mock.patch.object(FLU, "ask", return_value=True):
            FLU._offer(self.v, "vector")
        self.assertEqual(n["family"], k.mine["family"])

    # ---- la lista
    def test_hacer_una_desde_la_lista_vuelve_con_ella_puesta(self):
        n = self.text()
        self.d.press("text")
        self.v.canvas.set_selection([n["id"]])
        QTest.qWait(250)
        self.assertEqual(self.d.at, "fonts")
        self.d.fonts.b_new.click()
        QTest.qWait(80)
        self.assertEqual((self.d.part, self.d.font.now), ("font", "ffrom"))
        self.d.font.pages["ffrom"].use()
        self.save("Muelle Tres")
        self.assertEqual((self.d.part, self.d.at, n["family"]), ("draw", "fonts", "Muelle Tres"))
        self.d.fonts.fill()
        self.assertTrue(next(r for r in self.d.fonts.rows if r.family == "Muelle Tres").isChecked())
        path, first = self.v.path, json.dumps(self.v.doc["font"], sort_keys=True)
        self.d.fonts.b_new.click()                                         # otra: en un dibujo aparte, y este no la pierde
        QTest.qWait(200)
        self.assertNotEqual(self.v.path, path)
        self.d.font.pages["ffrom"].use()
        self.save("Muelle Cuatro")
        QTest.qWait(200)
        self.assertEqual(self.v.path, path)
        self.assertEqual(json.dumps(self.v.doc["font"], sort_keys=True), first)
        self.assertEqual(FLU.texts(self.v.doc)[0]["family"], "Muelle Cuatro")
        self.assertFalse(SO._trips(self.sh))

    def test_de_una_del_sistema_no_se_parte_y_se_dice(self):
        self.text("Segoe UI")
        self.d.press("text")
        self.d.press("text") if self.d.at != "fonts" else None
        n = FLU.texts(self.v.doc)[0]
        self.v.canvas.set_selection([n["id"]])
        self.d.fonts.make("like")
        self.assertEqual(self.d.part, "draw")
        self.assertIn("no se puede partir", self.d.fonts.say.text())

    def poster(self, *ids):
        self.sh.switch("graphics")
        QTest.qWait(300)
        g = self.sh.made("graphics")
        for k, i in enumerate(ids):
            g.d["elements"].append({"id": i, "type": "text", "x": 100, "y": 100 + 250 * k, "w": 700, "h": 200, "rot": 0, "text": "Regata", "font": "Kanit",
                                    "size": 90, "color": "#111111"})
        g.rebuild(list(ids))
        g.commit()
        return g, lambda: [x["font"] for x in g.d["elements"] if x["id"] in ids]

    def test_desde_graphics_y_vuelta(self):
        from actions import bind as AB
        g, fonts = self.poster("letra1", "letra2")
        steps = len(g.undo_st)
        AB.run("graphics.text.new_font")
        QTest.qWait(400)
        self.assertEqual((SO.current(self.sh), self.d.part), ("vector", "font"))
        self.d.font.pages["ffrom"].use()
        self.save("Muelle Cinco")
        QTest.qWait(300)
        self.assertEqual(SO.current(self.sh), "graphics")
        self.assertEqual(fonts(), ["Muelle Cinco"] * 2)
        self.assertEqual(len(g.undo_st), steps + 1)
        g.elements.font_cat = "Mías"
        g.elements.set_mode("fonts")
        have = [g.elements.list.item(i).data(Qt.UserRole)["family"] for i in range(g.elements.list.count())]
        self.assertIn("Muelle Cinco", have)
        g.undo()
        self.assertEqual(fonts(), ["Kanit"] * 2, "un solo Ctrl+Z")

    def test_desde_graphics_cancelando_no_cambia_nada(self):
        g, fonts = self.poster("letra3")
        def design():                                                          # sin la hora: guardar al salir la pone al día
            return json.dumps({k: v for k, v in g.d.items() if k != "modified"}, sort_keys=True)

        before, steps = design(), len(g.undo_st)
        paths = []
        for _ in range(2):
            self.assertTrue(g.new_font())
            QTest.qWait(300)
            paths.append(self.v.path)
            SO.go_back(self.sh, True)                                      # «Volver a Graphics», sin haber guardado
            QTest.qWait(200)
            self.assertEqual(SO.current(self.sh), "graphics")
        self.assertEqual((design(), len(g.undo_st)), (before, steps))
        self.assertEqual(paths[0], paths[1], "cancelar no va dejando dibujos vacíos")

    def test_sin_vector_en_la_licencia_se_dice_y_no_se_abre_nada(self):
        from workspaces import gate as WG
        g, _f = self.poster("letra4")
        d = os.path.join(g.cfg_dir, "vectores")
        files = sorted(os.listdir(d))
        no = mock.Mock(ok=False, message="Entra con PHOOTFLOW Design.")
        with mock.patch.object(WG, "target_access", return_value=no), mock.patch("graphics.QMessageBox.information") as say:
            self.assertFalse(g.new_font())
        self.assertIn("PHOOTFLOW Design", say.call_args[0][2])
        self.assertEqual((SO.current(self.sh), sorted(os.listdir(d))), ("graphics", files))

    def test_de_noche_a_dia(self):
        self.addCleanup(theme_live.switch, theme_live.now() if hasattr(theme_live, "now") else T.NIGHT)
        self.letter("palo", "redonda")
        for key in ("fpoints", "ffrom", "fsave"):
            self.d.press(key)
            theme_live.switch(T.DAY)
            QTest.qWait(80)
            day = self.d.font.stage.grab().toImage().pixelColor(30, 200).lightness()
            theme_live.switch(T.NIGHT)
            QTest.qWait(80)
            night = self.d.font.stage.grab().toImage().pixelColor(30, 200).lightness()
            self.assertGreater(day, night + 80, key)


if __name__ == "__main__":
    unittest.main()
