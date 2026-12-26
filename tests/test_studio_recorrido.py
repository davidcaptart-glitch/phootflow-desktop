"""Recorrido completo de STUDIO con el Shell real y fotos inventadas: valorar, revelar, copiar, deshacer, copias, instantáneas,
combinar, encuesta, prueba de color, espacio amplio, exportar, la ida y vuelta con EVENTS y EDITS, y lo que pasa cuando algo
se tuerce (cerrar a mitad, carpeta movida, archivo dañado, otro módulo escribiendo a la vez)."""
import tests._qt_env  # noqa: F401
import glob
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import cv2
import numpy as np

import ratings as RT
import stack as ST
import studio_engine as SE
from tests import live_camera as LC
from tests import studio_scenes as SC
from tests.test_repaso_edits_studio import ShellCase


def _bytes(p):
    with open(p, "rb") as f:
        return f.read()


def _read(p):
    im = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / (65535 if im.dtype == np.uint16 else 255)


class Recorrido(ShellCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lin = SC.room(900, 600)

    def setUp(self):
        self.d = os.path.join(tempfile.mkdtemp(), "Sesion")
        os.makedirs(self.d)
        for i, k in enumerate((1.0, 0.8, 1.2)):
            SC.save(self.d, f"f{i}.jpg", self.lin * k)
        self.v = self.sh.studio
        self.said = []
        self.v._warn = lambda t, x: self.said.append(x)
        self.v._gone = False
        self.addCleanup(shutil.rmtree, os.path.dirname(self.d), True)

    def tearDown(self):
        self.v._events_cb = None
        self.v.banner.hide()

    def open(self, d=None):
        d = d or self.d
        self.sh.events.src.setText(d)
        self.sh.switch("studio", quiet=True)
        self.v.open_folder(d)
        self.ready()

    def ready(self):
        """Hasta que la foto elegida se ve revelada con lo último."""
        v = self.v
        self._pump(lambda: v.cur is not None and v.cur.path in v._proxy and not v.cur.needs_auto_ev
                   and getattr(v, "_shown_n", -1) >= v._req)
        self.assertGreaterEqual(getattr(v, "_shown_n", -1), v._req)

    def row(self, *rows):
        v = self.v
        v.film.setCurrentRow(rows[0])
        v.film.clearSelection()
        for r in rows:
            v.film.item(r).setSelected(True)
        self.ready()

    def disk(self, name, copia=0):
        with open(SE.settings_file(self.d, name, copia), encoding="utf-8") as f:
            return json.load(f)

    def export(self, size=0, fmt=0):
        """El diálogo de exportar de verdad, aceptado, hasta que acaba."""
        from PySide6.QtWidgets import QComboBox, QDialog

        def go(dlg):
            a, b = dlg.findChildren(QComboBox)[:2]
            a.setCurrentIndex(size)
            b.setCurrentIndex(fmt)
            return QDialog.Accepted
        self.v.status.setText("")
        with mock.patch.object(QDialog, "exec", go), mock.patch("free_export_ui.ask", return_value=True):
            self.v.export_dialog()
        self._pump(lambda: self.v.status.text().startswith("Exportadas"), 120)
        return self.v.status.text()

    # ---------------------------------------------------------------- valorar
    def test_valorar_sin_abrir_no_quita_su_partida(self):
        self.open()
        self.row(1, 2)                                            # la 0 se abrió; la 2, solo elegida
        it = self.v.items[2]
        self.assertIsNone(it.settings)
        self.v.set_rating(4)
        self.assertEqual(self.disk("f2.jpg"), {"rating": 4})
        self.row(2)
        self.assertEqual(it.settings["rating"], 4)
        self.assertNotEqual(it.settings["exposure"], 0)           # su exposición automática, como cualquier otra
        self.v.set_flag(-1)
        self.assertEqual(self.disk("f2.jpg")["flag"], -1)

    def test_deshacer_no_quita_las_estrellas(self):
        self.open()
        v = self.v
        v._set("contrast", 30)
        v.set_rating(5)
        v.undo()
        self.assertEqual((v.cur.settings["contrast"], v.cur.settings["rating"]), (0, 5))
        v.redo()
        self.assertEqual((v.cur.settings["contrast"], v.cur.settings["rating"]), (30, 5))
        v.reset()
        self.assertEqual((v.cur.settings["contrast"], v.cur.settings["rating"]), (0, 5))

    def test_pasar_deprisa_no_deja_fotos_oscuras(self):
        """Pasar de foto antes de que se cargue no guarda una exposición a cero que luego se quede para siempre."""
        self.open()
        v = self.v
        v.film.setCurrentRow(1)
        v.film.setCurrentRow(2)
        self.assertFalse(os.path.isfile(SE.settings_file(self.d, "f1.jpg")))
        self.ready()
        self.row(1)
        self.assertNotEqual(v.cur.settings["exposure"], 0)

    # ---------------------------------------------------------------- copiar ajustes
    def test_copiar_a_muchas(self):
        self.open()
        v = self.v
        v.cur.settings["_events_override"] = True
        v._set("contrast", 25)
        v._set("angle", 2.0)
        v.set_rating(3)
        v.copy_settings()
        self.row(1, 2)
        v.paste_settings()
        self.assertEqual(v.status.text(), "Ajustes aplicados a 2 fotos.")
        for n in ("f1.jpg", "f2.jpg"):
            s = self.disk(n)
            self.assertEqual(s["contrast"], 25)
            self.assertEqual((s["angle"], s["rating"]), (0, 0))   # el enderezado y las estrellas son de cada foto
            self.assertNotIn("_events_override", s)               # ni pasa a exportarse con Studio en Events
        v.undo()
        self.assertEqual(v.cur.settings["contrast"], 0)

    def test_pegar_en_otra_camara_no_la_quema(self):
        self.open()
        v = self.v
        v._set("exposure", 2.5)
        v.copy_settings()
        self.row(1)
        v.cur.settings.update(cam_look={"id": "x"}, exposure=0.0)
        with mock.patch.object(v, "request"), mock.patch.object(v, "_load_controls"):
            v.paste_settings()
            self.assertEqual(v.cur.settings["exposure"], 0.0)
            self.assertEqual(v.cur.settings["cam_look"], {"id": "x"})
            v.cur.settings["cam_look"] = None
            v._save_cur()

    # ---------------------------------------------------------------- lo que se ve es lo que sale
    def test_exportar_lo_que_se_ve(self):
        self.open()
        v = self.v
        ST.save_tiff16(self.lin, os.path.join(self.d, "g16.tif"))
        with open(os.path.join(self.d, "raw.dng"), "wb") as f:
            f.write(LC.raw(np.clip(self.lin * 0.4, 0, 1) ** (1 / 2.2)))
        v.open_folder(self.d)                                    # la misma carpeta: entran las nuevas
        names = [it.name for it in v.items]
        self.assertEqual(names, ["f0", "f1", "f2", "g16", "raw"])
        for r, n in enumerate(names):
            if r in (1, 2):
                continue
            with self.subTest(n):
                self.row(r)
                v.cur.settings["curve_pts"] = [[0, 0], [0.3, 0.25], [0.7, 0.8], [1, 1]]
                v._set("persp_v", -20)
                v._set("vignette", -40)
                v.add_mask("radial")
                v._mask()["adj"]["exposure"] = 0.7
                v.b_mshow.setChecked(False)
                v.request(draft=False)
                self.ready()
                self.assertTrue(self.export().startswith("Exportadas 1 "))
                out = _read(os.path.join(self.d, "Studio", n + ".jpg"))
                im = v.canvas.pm.toImage().convertToFormat(__import__("PySide6.QtGui", fromlist=["QImage"]).QImage.Format_RGB888)
                seen = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[
                    :, :im.width() * 3].reshape(im.height(), im.width(), 3).astype(np.float32) / 255
                out = cv2.resize(out, seen.shape[1::-1], interpolation=cv2.INTER_AREA)
                self.assertLess(float(np.abs(cv2.GaussianBlur(out, (0, 0), 4) - cv2.GaussianBlur(seen, (0, 0), 4)).mean()),
                                0.012)

    def test_exportar_tamanos_repetir_y_sin_abrir(self):
        self.open()
        v = self.v
        with open(os.path.join(self.d, "f0.png"), "wb") as f:
            f.write(cv2.imencode(".png", SC.srgb8(self.lin[::-1]))[1].tobytes())
        v.open_folder(self.d)
        n = len(v.items)
        self.row(*range(n))
        said = self.export()                                    # la mayoría, sin abrir nunca: también salen
        self.assertEqual(said, f"Exportadas {n} en «Studio».")
        files = sorted(os.listdir(os.path.join(self.d, "Studio")))
        self.assertEqual(len(files), n)                         # f0.jpg y f0.png no se pisan
        self.export()
        self.assertEqual(sorted(os.listdir(os.path.join(self.d, "Studio"))), files)   # repetir no duplica
        self.row(1)
        whole = os.path.getsize(os.path.join(self.d, "Studio", v.cur.name + ".jpg"))
        self.export(size=2)
        self.assertEqual(os.path.getsize(os.path.join(self.d, "Studio", v.cur.name + ".jpg")), whole)
        self.assertTrue(os.path.isfile(os.path.join(self.d, "Studio", v.cur.name + "-1080.jpg")))
        self.export(fmt=1)
        self.assertEqual(cv2.imread(os.path.join(self.d, "Studio", v.cur.name + ".tif"), cv2.IMREAD_UNCHANGED).dtype,
                         np.uint16)

    # ---------------------------------------------------------------- copias, instantáneas, combinar, encuesta, color
    def test_copias_e_instantaneas(self):
        from PySide6.QtWidgets import QInputDialog
        self.open()
        v = self.v
        v._set("contrast", 20)
        v.new_virtual_copy()
        self.ready()
        self.assertEqual((v.cur.name, v.cur.settings["contrast"]), ("f0 (copia 1)", 20))
        v._set("contrast", -40)
        with mock.patch.object(QInputDialog, "getText", return_value=("Suave", True)):
            v.take_snapshot()
        v._set("contrast", 70)
        v.set_rating(2)
        v.apply_snapshot(v.snap_list.item(0))
        v._save_cur()
        self.assertEqual((v.cur.settings["contrast"], v.cur.settings["rating"]), (-40, 2))
        self.assertEqual((self.disk("f0.jpg")["contrast"], self.disk("f0.jpg", 1)["contrast"]), (20, -40))
        self.assertTrue(self.export().startswith("Exportadas 1 "))
        self.assertTrue(os.path.isfile(os.path.join(self.d, "Studio", "f0 (copia 1).jpg")))

    def test_combinar(self):
        self.open()
        v = self.v
        before = {n: _bytes(os.path.join(self.d, n)) for n in ("f0.jpg", "f1.jpg", "f2.jpg")}
        for k in range(2):                                      # repetido: otro archivo, nunca encima
            self.row(0, *[i for i, it in enumerate(v.items) if it.name in ("f1", "f2")])
            v.merge_photos("hdr", {"method": next(iter(ST.METHODS)), "deghost": False, "align": False}, ask=False)
            self._pump(lambda k=k: len(v.items) == 4 + k, 120)
            self.ready()
        self.assertEqual(sorted(os.path.basename(p) for p in glob.glob(os.path.join(self.d, "*.tif"))),
                         ["f0-HDR-2.tif", "f0-HDR.tif"])
        self.assertEqual(before, {n: _bytes(os.path.join(self.d, n)) for n in before})

    def test_encuesta_prueba_y_espacio_amplio(self):
        self.open()
        v = self.v
        self.row(0, 1)
        self.assertTrue(v.set_survey(True))
        v.survey.active = 1
        v.set_rating(5)
        self.assertEqual((RT.read(v.items[1].path)["rating"], RT.read(v.items[0].path)["rating"]), (5, 0))
        v.set_survey(False)
        v._set("contrast", 10)
        v.set_work_space("prophoto")
        self.ready()
        v._save_cur()
        self.assertEqual(self.disk("f0.jpg")["ws"], "prophoto")
        v.reset()
        self.assertEqual(v.cur.settings["ws"], "prophoto")
        self.assertEqual(self.export(), "Exportadas 2 en «Studio».")

    def test_ajuste_automatico_respeta_lo_tuyo(self):
        self.open()
        v = self.v
        v.add_mask("radial")
        v._set("persp_v", 15)
        v.cur.settings["crop"] = [0.1, 0.1, 0.8, 0.8]
        v.auto()
        s = v.cur.settings
        self.assertEqual((len(s["masks"]), s["persp_v"], s["crop"]), (1, 15, [0.1, 0.1, 0.8, 0.8]))

    # ---------------------------------------------------------------- lo que se tuerce
    def test_cerrar_a_mitad_y_volver(self):
        import studio
        self.open()
        self.v._set("contrast", 33)
        self.v._save_cur()
        w = studio.StudioView(tempfile.mkdtemp())
        try:
            w.open_folder(self.d)
            self.assertEqual(w.cur.settings["contrast"], 33)
            self.assertEqual(w.cur.name, "f0")
        finally:
            w.shutdown()
            w.deleteLater()

    def test_carpeta_movida(self):
        self.open()
        v = self.v
        v._set("contrast", 12)
        v._save_cur()
        moved = self.d + "-otra"
        for _ in range(50):                                      # hasta que suelta las miniaturas
            try:
                os.rename(self.d, moved)
                break
            except OSError:
                self._pump(lambda: False, 0.1)
        v._set("contrast", 44)
        self.assertFalse(v._save_cur())
        self.assertIn("ya no está en su sitio", v.status.text())
        v.set_rating(3)
        v.new_virtual_copy()
        v.export_dialog()
        self.assertTrue(any("ya no está" in t for t in self.said))
        self.assertFalse(os.path.exists(self.d))                 # nunca se crea otra vacía
        os.rename(moved, self.d)                                 # vuelve: lo de la ventana se guarda
        self.assertTrue(v._save_cur())
        self.assertEqual(self.disk("f0.jpg")["contrast"], 44)

    def test_archivo_danado_se_aparta(self):
        p = SE.settings_file(self.d, "f0.jpg")
        os.makedirs(os.path.dirname(p))
        with open(p, "w", encoding="utf-8") as f:
            f.write('{"contrast": 40, "expo')
        self.open()
        self._pump(lambda: "dañado" in self.v.status.text(), 5)
        self.v._set("contrast", 5)
        self.v._save_cur()
        with open(p + ".dañado", encoding="utf-8") as f:
            self.assertIn('"contrast": 40', f.read())
        self.assertEqual(self.disk("f0.jpg")["contrast"], 5)

    def test_foto_danada_no_tapa_a_las_demas(self):
        with open(os.path.join(self.d, "rota.jpg"), "wb") as f:
            f.write(b"no es una foto")
        self.open()
        v = self.v
        v.film.setCurrentRow(3)
        self._pump(lambda: "dañado" in (v.canvas.msg or ""), 30)
        self.assertNotIn("Error", v.canvas.msg)
        self.row(1, 3)
        v.merge_photos("hdr", {}, ask=False)
        with mock.patch("PySide6.QtWidgets.QMessageBox.warning") as w:
            self._pump(lambda: w.called, 60)
        self.assertIn("«rota.jpg» está dañada", w.call_args[0][2])
        self.row(0, 1, 2, 3)
        self.assertEqual(self.export(), "Exportadas 3 de 4 en «Studio». No se pudo exportar: rota.")

    def test_muchas_fotos_seguidas(self):
        """Volver a una foto que ya se había soltado de la memoria la enseña otra vez."""
        for i in range(3, 9):
            SC.save(self.d, f"f{i}.jpg", self.lin)
        self.open()
        for r in (*range(9), 0, 5, 1):
            self.row(r)
        self.v._proxy.pop(self.v.cur.path)
        self.v._set("contrast", 14)
        self._pump(lambda: self.v.cur.path in self.v._proxy, 30)
        self.ready()

    def test_otro_modulo_escribe_a_la_vez(self):
        """La revisión de Events recorta y el cliente elige la foto mientras Studio la tiene abierta: no se pierde nada."""
        self.open()
        v = self.v
        v._set("contrast", 21)
        v._save_cur()
        s = SE.load(self.d, v.cur.path)
        s["crop"] = [0.2, 0.2, 0.7, 0.7]
        SE.save(self.d, v.cur.path, s)
        RT.write(v.cur.path, client=True)
        v._set("shadows", 9)
        v._save_cur()
        got = self.disk("f0.jpg")
        self.assertEqual((got["contrast"], got["shadows"], got["crop"], got["client"]), (21, 9, [0.2, 0.2, 0.7, 0.7], True))
        self.assertTrue(v.cur.settings["client"])

    def test_mirar_no_toca_el_archivo(self):
        self.open()
        self.v._set("contrast", 8)
        self.row(1)
        p = SE.settings_file(self.d, "f0.jpg")
        os.utime(p, (1, 1))
        self.row(0)
        self.row(1)
        self.assertEqual(os.path.getmtime(p), 1)

    # ---------------------------------------------------------------- ida y vuelta
    def test_events_ida_y_vuelta(self):
        self.open()
        v = self.v
        v._set("contrast", 60)                                   # su edición de Studio
        v._save_cur()
        used = []
        init = SE.new_settings(contrast=-10, exposure=0.5)
        v.edit_for_events(v.cur.path, init, lambda: used.append(True), lambda: used.append(False))
        self.ready()
        self.assertEqual(v.cur.settings["contrast"], -10)
        v._set("shadows", 40)
        v._finish_events(False)                                  # «Volver sin cambios»
        self.assertEqual(self.disk("f0.jpg")["contrast"], 60)
        self.assertNotIn("_events_override", self.disk("f0.jpg"))
        v.edit_for_events(v.cur.path, init, lambda: used.append(True), lambda: used.append(False))
        v._set("shadows", 15)
        self.row(1)                                              # se mira otra antes de aprobar
        v._finish_events(True)
        self.assertEqual(used, [False, True])
        self.assertTrue(self.disk("f0.jpg")["_events_override"])
        self.assertNotIn("_events_override", v.items[1].settings)
        self.row(0)
        v.undo()
        self.assertTrue(v.cur.settings["_events_override"])      # Ctrl+Z no la quita de la entrega

    def test_edits_ida_y_vuelta(self):
        import edits_engine as EE
        self.open()
        v = self.v
        v._set("contrast", 35)
        v._save_cur()
        self.assertTrue(self.sh.open_in("edits", v.cur.path, "studio", True))
        self._pump(lambda: self.sh.edits.item is not None if hasattr(self.sh.edits, "item") else True, 20)
        self.assertEqual(EE.base_settings(self.d, v.cur.path, None)["contrast"], 35)
        import shell_open as SO
        SO.go_back(self.sh, True)
        self.assertEqual(self.sh.env, "studio")
        self.assertEqual(v.cur.settings["contrast"], 35)


del ShellCase

if __name__ == "__main__":
    unittest.main()
