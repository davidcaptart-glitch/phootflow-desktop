"""Ajustes de PhootFlow (propuesta B aprobada: pantalla en el Shell): motor sin Qt, pantalla, carril y lo que se muda
del ⚙ de Events."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen, fuentes y la carpeta temporal que se borra al salir)
os.environ["APPDATA"] = tempfile.mkdtemp()   # datos en una carpeta temporal
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app_settings as AS  # noqa: E402


class Motor(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def test_secciones_y_ayuda(self):
        keys = [k for k, _t, _s in AS.SECTIONS]
        self.assertEqual(keys, ["general", "input", "screens", "storage", "share", "privacy", "ai", "assistant", "perf",
                                "color", "forms", "account", "modules", "keys"])
        for k in keys:
            self.assertIn(k, AS.HELP)
            self.assertIn(k, AS.SUBTITLES)

    def test_buscar_sin_tildes(self):
        self.assertTrue(AS.matches("caras", "Reconocer caras (Personas)"))
        self.assertTrue(AS.matches("CARÁS persona", "Reconocer caras", "Personas"))
        self.assertFalse(AS.matches("", "lo que sea"))
        self.assertFalse(AS.matches("drive", "Caras"))

    def test_preferencias(self):
        self.assertEqual(AS.load_prefs(self.cfg)["history"]["per_file_mb"], 250)
        AS.set_pref(self.cfg, "history", "total_gb", 10)
        AS.set_pref(self.cfg, "share", "warn_days", 3)
        p = AS.load_prefs(self.cfg)
        self.assertEqual((p["history"]["total_gb"], p["history"]["per_file_mb"], p["share"]["warn_days"]), (10, 250, 3))
        with open(AS.prefs_path(self.cfg), "w", encoding="utf-8") as f:
            f.write("{roto")
        self.assertEqual(AS.load_prefs(self.cfg)["history"]["total_gb"], 5)   # dañado: lo de fábrica y se aparta
        self.assertTrue(os.path.exists(AS.prefs_path(self.cfg) + ".dañado"))

    def test_espacio_del_historial(self):
        d = os.path.join(self.cfg, "flow", "versiones")
        os.makedirs(d)
        with open(os.path.join(d, "a.json"), "wb") as f:
            f.write(b"x" * 3000)
        self.assertEqual(AS.versions_usage(self.cfg), 3000)
        self.assertEqual(AS.human_size(1.8 * 1024 ** 3), "1,8 GB")

    def test_curva_de_presion(self):
        self.assertEqual(AS.curve_points(0.5), ((0.25, 0.25), (0.75, 0.75)))
        self.assertEqual(AS.curve_points(0), ((0.1, 0.45), (0.5, 0.95)))
        self.assertEqual(AS.curve_points(1), ((0.5, 0.05), (0.9, 0.55)))
        for a in (0, 0.3, 0.5, 0.8, 1):
            self.assertAlmostEqual(AS.curve_amount(*AS.curve_points(a)), a, places=2)
        self.assertEqual(AS.curve_label(0), "Muy suave")
        self.assertEqual(AS.curve_label(1), "Muy firme")

    def test_tableta(self):
        from draw.input import DeviceStore
        self.assertEqual(AS.apply_tablet(self.cfg, amount=0.2), 0)     # sin lápices conocidos no hace nada
        st = DeviceStore(self.cfg)
        st.get("wacom-1", "Wacom", "pen", ("pressure",))
        st.get("mouse", "Ratón", "mouse")
        st.save()
        self.assertEqual(AS.apply_tablet(self.cfg, amount=1, threshold=0.04, eraser="none"), 1)
        p = DeviceStore(self.cfg).profiles["wacom-1"]
        self.assertEqual((p.curve.c1, p.threshold, p.eraser), ((0.5, 0.05), 0.04, "none"))
        self.assertEqual(DeviceStore(self.cfg).profiles["mouse"].eraser, "tip")

    def test_almacenamiento_global(self):
        import storage.config as SC
        cfg = SC.load(self.cfg)
        self.assertEqual(AS.keep_local(cfg), "working")
        self.assertIsNone(AS.projects_account(cfg))
        root = tempfile.mkdtemp()
        acc = AS.add_synced(cfg, root, "Mi Drive")
        self.assertIs(AS.add_synced(cfg, root), acc)                      # la misma carpeta no se repite
        AS.set_global(cfg, keep_local="none", account=acc["id"])
        AS.set_global(cfg, keep_local="all")
        SC.save(self.cfg, cfg)
        cfg = SC.load(self.cfg)
        self.assertEqual((AS.keep_local(cfg), AS.projects_account(cfg)), ("all", acc["id"]))
        self.assertEqual(len([r for r in cfg["rules"] if r["level"] == "global"]), 1)
        self.assertEqual(AS.account_choices(cfg)[1], (acc["id"], "Mi Drive"))

    def test_modelos(self):
        rows = {r["id"]: r for r in AS.model_rows(self.cfg)}
        self.assertEqual(rows["yunet"]["state"], "incluido")
        self.assertEqual(rows["gfpgan"]["state"], "no descargado")
        self.assertEqual(rows["sface"]["state"], "apagado")
        d = AS.models_dir(self.cfg)
        os.makedirs(os.path.join(d, "real_esrgan_general_x4v3"))
        with open(os.path.join(d, "real_esrgan_general_x4v3", "m.onnx"), "wb") as f:
            f.write(b"0" * 200_000)
        self.assertEqual(AS.model_state(next(m for m in AS.MODELS if m.id == "upscale"), self.cfg), ("descargado",
                                                                                                    200_000))
        sent = []
        self.assertEqual(AS.remove_model("upscale", self.cfg, trash=sent.extend),
                         [os.path.join(d, "real_esrgan_general_x4v3")])
        self.assertEqual(sent, [os.path.join(d, "real_esrgan_general_x4v3")])
        self.assertEqual(AS.remove_model("yunet", self.cfg, trash=sent.extend), [])   # el incluido no se quita
        with self.assertRaises(ValueError):
            AS.ensure_model("yunet", self.cfg)

    def test_atajos(self):
        rows = AS.key_rows()
        self.assertTrue(rows)
        self.assertTrue(all(r["keys"] for r in rows))
        ctrl_z = AS.key_rows("deshacer", "edits")
        self.assertTrue(ctrl_z and all(r["env"] == "edits" for r in ctrl_z))
        self.assertIn("Ctrl+Z", " ".join(r["keys"] for r in ctrl_z))
        self.assertIn("events", AS.key_envs())


class _FakeEvents:
    """Lo mínimo de Events que usa la pantalla (controles reales de Qt)."""

    def __init__(self):
        from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QPushButton, QSpinBox
        self.workers = QSpinBox()
        self.workers.setRange(1, 8)
        self.workers.setValue(3)
        self.q = QSpinBox()
        self.q.setRange(60, 100)
        self.q.setValue(92)
        self.c_faces = QCheckBox()
        self.cloud = QComboBox()
        self.cloud.addItems(["No subir", "Google Drive", "Carpeta sincronizada"])
        self.cloud_folder = QLineEdit()
        self.cloud_btn = QPushButton()
        self.c_up_orig = QCheckBox()
        self.autosave = True
        self.forgot = 0

    def cloud_ui(self):
        for w in (self.cloud_folder, self.cloud_btn, self.c_up_orig):
            w.setVisible(self.cloud.currentIndex() > 0)

    def forget_faces(self):
        self.forgot += 1

    def set_autosave(self, on):
        self.autosave = on


class _FakeShell:
    def __init__(self, d):
        from PySide6.QtCore import QSettings
        self.s = QSettings(os.path.join(d, "shell.ini"), QSettings.IniFormat)
        self.events = _FakeEvents()


class Pantalla(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import app_settings_ui as ASU
        self.cfg = tempfile.mkdtemp()
        self.sh = _FakeShell(self.cfg)
        self.scr = ASU.SettingsScreen(self.cfg, self.sh)
        self.scr.resize(1364, 820)

    def test_secciones_y_titulo(self):
        titles = []
        self.scr.titleChanged.connect(titles.append)
        self.assertEqual(self.scr.title(), "Ajustes · General")
        for k, t, _s in AS.SECTIONS:
            self.scr.show_section(k)
            self.assertIs(self.scr.stack.currentWidget(), self.scr.pages[k])
            self.assertTrue(self.scr.nav_btns[k].isChecked())
        self.assertEqual(titles[-1], "Ajustes · Atajos de teclado")
        self.assertGreater(self.scr.keys.rowCount(), 20)

    def test_atajos_editor(self):
        # Ajustes › Atajos es el editor de perfiles; el buscador y el módulo son los de Ajustes
        self.scr.show_section("keys")
        ed = self.scr.keys_ed
        self.assertIs(self.scr.keys, ed.table)
        self.assertFalse(ed.search.isVisibleTo(self.scr))
        self.assertTrue(ed.btn_new.isVisibleTo(self.scr))
        todas = self.scr._fill_keys("")
        self.scr.search.setText("Ctrl+Z")          # el buscador de Ajustes filtra el editor
        pocas = self.scr.keys.rowCount()
        self.assertGreater(todas, pocas)
        self.assertGreater(pocas, 0)
        self.assertEqual(ed.search.text(), "Ctrl+Z")
        ed.changed.emit()                          # guardar o cambiar de perfil: mismo filtro
        self.assertEqual(self.scr.keys.rowCount(), pocas)
        self.scr.search.setText("")

    def test_buscar(self):
        self.scr.search.setText("caras")
        self.assertEqual(self.scr.counts["privacy"].text(), "2")
        self.assertTrue(self.scr.counts["privacy"].isVisibleTo(self.scr))
        self.assertFalse(self.scr.counts["storage"].isVisibleTo(self.scr))
        self.assertTrue(self.scr.nav_btns["storage"].property("dim"))
        self.assertEqual(self.scr.current, "privacy")
        rows = self.scr.pages["privacy"].rows()
        self.assertEqual(len([r for r in rows if r.isVisibleTo(self.scr)]), 2)   # «informes de errores» se oculta
        self.scr.search.setText("")
        self.assertFalse(self.scr.nav_btns["storage"].property("dim"))

    def test_mascota_fuera_de_la_lista(self):
        """La mascota se queda en el hueco de la ayuda (encima de la leyenda), no en la lista de ajustes."""
        from PySide6.QtWidgets import QLabel
        self.assertFalse(self.scr.help.property("assistantAvoid"))
        marked = [lb for lb in self.scr.findChildren(QLabel, "ajLegend") if lb.property("assistantAvoid")]
        self.assertEqual(len(marked), len(self.scr.findChildren(QLabel, "ajLegend")))
        self.assertTrue(marked)

    def test_secciones_al_verse(self):
        """Abrir los Ajustes rellena solo la sección que se ve; las demás, al verse o poco después."""
        import app_settings as AS
        from PySide6.QtWidgets import QWidget
        import app_settings_ui as ASU
        scr = ASU.SettingsScreen(self.cfg, self.sh)
        try:
            self.assertEqual(len(scr._unbuilt), len(AS.SECTIONS) - 1)
            self.assertNotIn("general", scr._unbuilt)
            scr.show_section("color")
            self.assertNotIn("color", scr._unbuilt)
            self.assertTrue(scr.rows_by_key)                     # lo que necesita todas las termina
            self.assertEqual(scr._unbuilt, [])
        finally:
            scr.deleteLater()
        import app_settings_ui as ASU
        scr = ASU.SettingsScreen(self.cfg, self.sh)
        try:
            missing = [n for n in ("keys_ed",) if n not in scr.__dict__]
            self.assertTrue(missing)
            self.assertIsInstance(scr.keys_ed, QWidget)          # un control de otra sección: se rellenan antes
            self.assertEqual(scr._unbuilt, [])
        finally:
            scr.deleteLater()

    def test_etiquetas_de_la_maqueta(self):
        from PySide6.QtWidgets import QLabel
        self.scr.pages                       # las secciones se rellenan al verse: aquí, todas
        moved = [lb for lb in self.scr.findChildren(QLabel, "ajMoved")]
        new = [lb for lb in self.scr.findChildren(QLabel, "ajNew")]
        self.assertEqual(len(moved), 5)      # nube, caras ×2, hilos, calidad
        self.assertEqual(len(new), 33)    # gráfica, nombre, tableta ×3, pantallas ×2, almacenamiento ×2, compartir ×6, modo IA,
        #                                   agentes externos,
        #                                   INSIGHTS ×3 + informes de errores (D-148), asistente ×7, color ×4, roscas de Forms

    def test_sincronia_con_events(self):
        ev = self.sh.events
        self.scr.w_workers.s.setValue(5)
        self.assertEqual(ev.workers.value(), 5)
        ev.q.setValue(80)
        self.assertEqual(self.scr.w_quality.s.value(), 80)
        self.assertEqual(self.scr.w_quality.val.text(), "80")
        ev.c_faces.setChecked(True)
        self.assertTrue(self.scr.w_faces.isChecked())
        self.scr.w_faces.click()
        self.assertFalse(ev.c_faces.isChecked())
        self.scr.w_cloud.setCurrentIndex(2)
        self.assertEqual(ev.cloud.currentIndex(), 2)
        ev.cloud.setCurrentIndex(1)
        self.assertEqual(self.scr.w_cloud.currentIndex(), 1)
        self.assertIs(ev.cloud_folder.window(), self.scr.window())      # la carpeta de la nube vive en Ajustes

    def test_general_guarda(self):
        import shell_welcome as SWL
        self.scr.w_wstyle.buttons["list"].click()
        self.assertEqual(self.sh.s.value(SWL.STYLE_KEY), "list")
        self.scr.w_start.setCurrentIndex(self.scr.w_start.findData("vector"))
        self.assertEqual(self.sh.s.value("start_env"), "vector")
        self.scr.w_name.setText("David")
        self.scr.w_name.editingFinished.emit()
        self.assertEqual(self.sh.s.value("user_name"), "David")
        self.scr.w_autosave.click()
        self.assertFalse(self.sh.events.autosave)

    def test_compartir_y_historial(self):
        from collab.transport import drive as CD
        self.scr.w_exp["gallery"].setCurrentIndex(self.scr.w_exp["gallery"].findData(15))
        links = CD.Links.for_cfg(self.cfg)
        try:
            self.assertEqual(links.defaults()["gallery"], 15)
        finally:
            links.close()
        self.scr.w_htot.s.setValue(AS.HISTORY_TOTAL.index(20))
        self.assertEqual(AS.load_prefs(self.cfg)["history"]["total_gb"], 20)
        import storage.config as SC
        from storage import setup as SU
        self.scr.show_section("storage")
        self.scr.storage_ui.cards["local"].click()                   # «Solo en este equipo» (D-428)
        self.assertEqual(SU.mode(SC.load(self.cfg)), "local")
        self.assertTrue(self.scr.storage_ui.warn.isVisibleTo(self.scr.storage_ui.warn.parentWidget()))
        self.assertFalse(self.scr.storage_ui.toggles["projects"].isEnabled())   # sin nube, no se puede
        ui = self.scr.storage_ui                                     # D-436: el interruptor de los espacios personales
        self.assertTrue(ui.t_personal.isChecked())
        ui.t_personal.setEnabled(True)
        ui.t_personal.click()
        self.assertFalse(SU.personal_cloud(SC.load(self.cfg)))
        self.assertIn("Solo en este equipo", ui.rows["personal"].desc.text())
        # D-437: «En la nube» enseña antes lo que subiría y pregunta por los originales con su texto
        cfg = SC.load(self.cfg)
        cfg["accounts"].append({"id": "gdrive", "provider": "gdrive", "label": "Google Drive", "root": "root"})
        SU.set_mode(cfg, "hybrid", "gdrive")
        SC.save(self.cfg, cfg)
        asked = []
        ui.s._ask = lambda title, text: asked.append(text) or True
        ui.run = lambda tag, fn: ui._done(tag, fn())
        ui.cards["cloud"].click()
        self.assertIn("GB por subir", asked[0])
        self.assertEqual(SU.mode(SC.load(self.cfg)), "cloud")
        from storage import cloud_mode as CM
        self.assertTrue(CM.is_on(SC.load(self.cfg)))
        # D-438: «Ya uso PhootFlow en otro equipo» con trabajo en la nube: pregunta y sigue con él
        from storage import other_pc as OP
        found = OP.Found("PhootFlow", ["PC-A"], {"graphics": 1})
        ui._connect_drive = lambda connect=True: ("found", found, "gdrive")
        ui._drive_on = True
        asked.clear()
        ui.other_pc()
        self.assertIn("PC-A", asked[0])
        self.assertTrue(OP.asked(SC.load(self.cfg)))

    def test_modelos_en_la_tabla(self):
        self.scr.show_section("ai")
        size, st, act = self.scr.model_cells["yunet"]
        self.assertEqual(st.text(), "incluido")
        self.assertTrue(act.isHidden())
        size, st, act = self.scr.model_cells["lama"]
        self.assertEqual((st.text(), act.text()), ("no descargado", "Descargar"))


class EnElShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.qa.processEvents()      # quita del ⚙ de Events lo que se muda (tras crearse Events)

    def test_carril_en_su_sitio(self):
        r = self.sh.rail
        lay = r.v
        self.assertLess(lay.indexOf(r.b_academy), lay.indexOf(r.b_settings))
        self.assertLess(lay.indexOf(r.b_settings), lay.indexOf(r.b_export))
        self.assertEqual(r.b_settings.text(), "Ajustes")

    def test_pantalla_pestana_y_vuelta(self):
        import shell_wiring as SW
        sh = self.sh
        sh.rail.b_settings.click()
        self.assertIs(sh.stack.currentWidget(), sh.settings_screen)
        self.assertTrue(sh.rail.b_settings.property("active"))
        self.assertEqual(sh.tabs.current, "settings")
        self.assertEqual(sh.tabs.tabs["settings"].name.text(), "Ajustes · General")
        SW.show_settings(sh, "privacy")
        self.assertEqual(sh.tabs.tabs["settings"].name.text(), "Ajustes · Privacidad")
        sh.switch("studio")
        self.assertFalse(sh.rail.b_settings.property("active"))
        SW.show_settings(sh)
        self.assertEqual(sh.settings_screen.current, "privacy")     # vuelve donde estaba
        SW._tab_activated(sh, "studio")
        SW._tab_activated(sh, "settings")
        self.assertIs(sh.stack.currentWidget(), sh.settings_screen)
        sh.switch("events")

    def test_events_sin_lo_que_se_muda(self):
        ev = self.sh.events
        self.assertTrue(ev._settings_moved)

        def card(w):
            while w is not None and w.objectName() != "card":
                w = w.parentWidget()
            return w
        self.assertTrue(card(ev.c_faces).isHidden())
        self.assertTrue(card(ev.cloud).isHidden())
        self.assertTrue(ev.q.parentWidget().isHidden())
        self.assertTrue(ev.workers.parentWidget().isHidden())
        bw = card(ev.bw_style_cb)
        self.assertFalse(bw.isHidden())
        from PySide6.QtWidgets import QPushButton
        self.assertTrue(bw.findChild(QPushButton, "section").text().endswith("Blanco y negro"))
        self.assertIn("en Ajustes", ev.settings_link.text())       # el enlace a donde se mudaron
        ev.settings_link.click()
        self.assertIs(self.sh.stack.currentWidget(), self.sh.settings_screen)
        self.assertEqual(self.sh.settings_screen.current, "perf")      # va a Calidad del JPG
        self.assertTrue(self.sh.settings_screen.w_errors.isEnabled())    # registro de errores (fase 2)
        self.sh.switch("events")

    def test_llevar_a_un_ajuste(self):
        import settings_link as SL
        from actions import bind as AB
        self.assertTrue(SL.open_settings("share", "mark_gallery"))
        self.assertEqual(self.sh.settings_screen.current, "share")
        self.assertTrue(AB.run("shell.settings.keys"))
        self.assertEqual(self.sh.settings_screen.current, "keys")
        self.assertIsNotNone(self.sh.notice_bar)
        SL.open_settings("general")
        self.sh.switch("events")

    def test_ctrl_coma(self):
        from PySide6.QtGui import QKeySequence
        self.assertEqual(self.sh._settings_shortcut.key(), QKeySequence("Ctrl+,"))
        from actions import registry as R
        self.assertEqual(R.get("events.session.settings").keys, ())


class Llevar(unittest.TestCase):
    """Pieza común «llevar a Ajustes»: abrir con el ajuste resaltado, Ctrl+K y avisos."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_sin_shell_no_hace_nada(self):
        import settings_link as SL
        old = SL._OPENER["fn"]
        SL.set_opener(None)
        try:
            self.assertFalse(SL.open_settings("privacy", "faces"))
        finally:
            SL.set_opener(old)

    def test_resaltar(self):
        import app_settings_ui as ASU
        scr = ASU.SettingsScreen(tempfile.mkdtemp(), _FakeShell(tempfile.mkdtemp()))
        self.assertTrue(scr.highlight("quality"))
        self.assertEqual(scr.current, "perf")
        self.assertTrue(scr.rows_by_key["quality"][1].property("hl"))
        self.assertFalse(scr.highlight("no-existe"))
        for k in ("language", "appearance", "errors", "welcome_style", "expiry_gallery", "mark_review"):
            self.assertIn(k, scr.rows_by_key)

    def test_avisos(self):
        import settings_link as SL
        from PySide6.QtCore import QSettings
        cfg = tempfile.mkdtemp()
        AS.set_pref(cfg, "history", "total_gb", 1)
        import history_shell as HSH    # sin escribir 1 GB de verdad: en NTFS `truncate` sí ocupa el disco
        with mock.patch.object(HSH, "usage", return_value=1024 ** 3):
            ns = [n for n in SL.notices(cfg) if n.id == "history.full"]
        self.assertEqual((len(ns), ns[0].section, ns[0].level), (1, "storage", "danger"))
        s = QSettings(os.path.join(cfg, "s.ini"), QSettings.IniFormat)
        bar = SL.NoticeBar(s)
        opened = []
        old = SL._OPENER["fn"]
        SL.set_opener(lambda sec, key: opened.append((sec, key)) or True)
        try:
            bar.show_notices(ns)
            self.assertFalse(bar.isHidden())
            bar.go.click()
            self.assertEqual(opened, [("storage", "history_total")])
            bar.show_notices(ns)
            bar.never.click()
            self.assertTrue(bar.isHidden())
            bar.show_notices(ns)                     # no volver a mostrar
            self.assertTrue(bar.isHidden())
        finally:
            SL.set_opener(old)

    def test_modelo_que_falta(self):
        import settings_link as SL
        SL._NEEDED.clear()
        got = []
        SL.set_notice_sink(got.append)
        try:
            n = SL.need_model("gfpgan", "«Mejorar con IA»")
            self.assertIsNone(SL.need_model("gfpgan"))            # un aviso por modelo
            self.assertEqual((n.section, n.key), ("ai", "models"))
            self.assertIn("GFPGAN", n.text)
            self.assertEqual(got, [n])
            self.assertIn(n, SL.notices(tempfile.mkdtemp()))
            self.assertIsNone(SL.need_model("no-existe"))
        finally:
            SL.set_notice_sink(None)
            SL._NEEDED.clear()

    def test_menu_del_modo_de_entrada(self):
        import settings_link as SL
        import shell_bars as SB
        w = SB.InputMode("pen")
        m = w.context_menu()
        acts = [a for a in m.actions() if not a.isSeparator()]
        self.assertEqual([a.text() for a in acts][:4], ["Automático", "Ratón", "Lápiz", "Táctil"])
        self.assertTrue(acts[2].isChecked())
        opened = []
        old = SL._OPENER["fn"]
        SL.set_opener(lambda sec, key: opened.append((sec, key)) or True)
        try:
            acts[-1].trigger()
        finally:
            SL.set_opener(old)
        self.assertEqual(opened, [("input", "input_mode")])
        acts[0].trigger()
        self.assertEqual(w.mode, "auto")

    def test_personas_apagado(self):
        from types import SimpleNamespace
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QVBoxLayout, QWidget
        import engine as E
        import people_ui as PUI
        host = QWidget()
        lay = QVBoxLayout(host)
        cfg = tempfile.mkdtemp()
        main = SimpleNamespace(photos=[SimpleNamespace(thumb=object(), error=None, people=[])],
                               s=QSettings(os.path.join(cfg, "s.ini"), QSettings.IniFormat), out_dir=cfg)
        bar = PUI.PeopleBar.__new__(PUI.PeopleBar)
        PUI.QFrame.__init__(bar)
        bar.main = main
        lay.addWidget(bar)
        old = E.FACES.get("enabled")
        E.FACES["enabled"] = False
        try:
            bar._faces_off_note(bool(main.photos) and not E.faces_enabled())
            self.assertFalse(bar.off_note.isHidden())
            self.assertEqual(lay.indexOf(bar.off_note), lay.indexOf(bar) + 1)
            bar._dismiss_off_note()
            self.assertTrue(bar.off_note.isHidden())
            bar._faces_off_note(True)                              # no vuelve a salir
            self.assertTrue(bar.off_note.isHidden())
        finally:
            E.FACES["enabled"] = old


if __name__ == "__main__":
    unittest.main()
