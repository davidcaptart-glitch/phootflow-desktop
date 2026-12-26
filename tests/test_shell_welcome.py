"""Bienvenida al abrir PhootFlow: datos (shell_welcome), las tres pantallas (shell_welcome_ui) y el enganche con el
Shell (shell_welcome_host), con un Shell mínimo: nada de licencias, red ni carpetas reales."""
import os
import tempfile
import time
import unittest

import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget

import entitlements as EN
import shell_welcome as W

APP = QApplication.instance() or QApplication([])
FULL = EN.Entitlements(None)
NONE = EN.Entitlements({})


class Engine(unittest.TestCase):
    def test_welcome_is_the_default_start(self):
        self.assertTrue(W.wants_welcome(None))          # nada guardado: bienvenida
        self.assertTrue(W.wants_welcome("welcome"))
        self.assertFalse(W.wants_welcome(""))           # «la última en la que trabajé» / No volver a mostrar
        self.assertFalse(W.wants_welcome("graphics"))
        self.assertEqual(W.style_of("list"), "list")
        self.assertEqual(W.style_of("rara"), W.DEFAULT_STYLE)
        self.assertEqual(W.style_of(None), W.DEFAULT_STYLE)

    def test_intents_and_licence(self):
        ids = [i.id for i in W.INTENTS]
        for need in ("event", "edit", "tattoo", "design", "social", "vector", "album", "garment", "production"):
            self.assertIn(need, ids)
        self.assertEqual(W.availability(W.INTENT["tattoo"], FULL)[0], "ok")
        st, why = W.availability(W.INTENT["tattoo"], NONE)
        self.assertEqual(st, "lock")
        self.assertTrue(why)
        self.assertEqual(W.availability(W.INTENT["production"], FULL)[0], "soon")

    def test_search(self):
        import workspaces.registry as R
        R.load_builtin()
        hits = W.search("un tatuaje para un antebrazo", FULL, R.all_workspaces())
        self.assertEqual(hits[0].id, "tattoo")
        self.assertFalse([h for h in hits if h.kind == "space" and h.id == "ws:tattoo"])   # sin repetirlo
        self.assertEqual(W.search("las fotos de una boda", FULL)[0].id, "event")
        self.assertEqual(W.search("un post para instagram", FULL)[0].id, "social")
        self.assertEqual(W.search("", FULL), [])
        prof = [{"id": "boda-completa", "name": "Boda completa", "desc": "Sesión de boda", "target": "events:boda"}]
        tut = [{"id": "t1", "title": "Vectorizar un logo", "summary": "", "envs": ["vector"], "minutes": 5}]
        kinds = {h.kind for h in W.search("boda", FULL, (), prof, tut)} | {h.kind for h in
                                                                          W.search("vectorizar", FULL, (), prof, tut)}
        self.assertTrue({"intent", "profile", "tutorial"} <= kinds)
        self.assertEqual(W.search("tatuaje", NONE)[0].state, "lock")

    def test_when(self):
        self.assertEqual(W.when_text(time.time() - 30, time.time()), "hace un momento")
        self.assertEqual(W.when_text(time.time() - 3 * 3600, time.time()), "hace 3 h")
        at = lambda d, h: time.mktime((2026, 12, d, h, 0, 0, 0, 0, -1))  # noqa: E731
        self.assertEqual(W.when_text(at(23, 23), at(24, 9)), "ayer")
        self.assertEqual(W.when_text(at(22, 23), at(24, 9)), "hace 2 días")       # 34 horas, pero no fue ayer


class Screen(unittest.TestCase):
    def make(self, style="cards", ent=FULL):
        import shell_welcome_ui as WU
        s = WU.WelcomeScreen()
        got = []
        s.act.connect(lambda k, d: got.append((k, d)))
        s.set_data(ent, "David", [W.Recent("Boda", "Sesión de Events", "events", time.time(), tempfile.gettempdir(),
                                           "", "session")],
                   [{"id": "p", "name": "Perfil", "desc": "x", "target": "env:graphics"}],
                   [{"id": "t", "title": "Tutorial", "envs": ["graphics"]}], (), style)
        s.resize(1300, 860)
        return s, got

    def test_three_styles_and_choice(self):
        s, got = self.make()
        self.assertEqual(len(s.cards), len(W.INTENTS))
        s.cards["tattoo"].clicked.emit()
        self.assertEqual(got[-1], ("intent", "tattoo"))
        s.style_btn["list"].click()
        self.assertEqual(s.style, "list")
        self.assertEqual(got[-1], ("style", "list"))
        self.assertEqual(len(s.lines), len(W.INTENTS))
        s.style_btn["diary"].click()
        self.assertEqual((s.style, got[-1]), ("diary", ("style", "diary")))
        self.assertEqual([k for k, _t, _d in W.STYLES], list(s.style_btn))
        s.set_data(FULL, style=W.ORDER)                          # la del modo IA no se elige: la pone el modo
        s.search.setText("tatuaje")
        self.assertEqual(s.hits[0].id, "tattoo")
        s.search.returnPressed.emit()
        self.assertEqual(got[-1], ("intent", "tattoo"))
        s.never_box.setChecked(True)
        self.assertEqual(got[-1], ("never", True))

    def test_locks(self):
        s, _ = self.make(ent=NONE)
        self.assertTrue(s.cards["tattoo"].property("locked"))
        self.assertFalse(s.cards["production"].property("locked"))   # próximamente, no candado


class FakeShell:
    """Lo que la bienvenida usa del Shell."""
    remember_start = True

    def __init__(self, ini):
        self.s = QSettings(ini, QSettings.IniFormat)
        self.stack = QStackedWidget()
        self.calls = []
        self.folder = ""
        self.ent = FULL

    def _entitlements(self):
        return self.ent

    def _can_enter(self, target, quiet=False):
        import workspaces.gate as WG
        return WG.target_access(target, self.ent).ok

    def switch(self, env, quiet=False):
        self.calls.append(("switch", env))
        return self._can_enter(env)

    def open_folder(self, folder="", ask=False):
        self.calls.append(("folder", folder))

    def open_in(self, destino, ref, *a, **k):
        self.calls.append(("open_in", ref))
        return True

    def open_folder_in(self, d, choice, preset, session_type="", profile=None):
        self.calls.append(("folder_in", choice, session_type, (profile or {}).get("id")))


class Host(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = self.tmp          # perfiles, Academy y Library de las pruebas, vacíos
        self.sh = FakeShell(os.path.join(self.tmp, "s.ini"))
        self.sh.s.setValue("first_run/done", "1")             # la de la primera vez, en test_first_run
        import insights_consent as IC
        import shell_welcome_host as H
        IC.save(H._cfg(self.sh), IC.none())
        from storage import config as SC
        from storage import setup as SU
        c = SC.load(H._cfg(self.sh))
        SU.set_mode(c, "local")                                # dónde trabaja: elegido (la entrada, en test_entrada)
        SC.save(H._cfg(self.sh), c)

    def test_first_run_before_welcome(self):
        """Quien llega nuevo ve la entrada de siete pasos (sustituye a la de tres); al acabar, la bienvenida."""
        import entrada_ui as EU
        import shell_welcome_host as H
        self.sh.s.remove("first_run/done")
        H.install(self.sh)
        self.assertIsInstance(self.sh.first_run, EU.EntryScreen)
        self.assertIs(self.sh.stack.currentWidget(), self.sh.first_run)
        self.sh.first_run.finish()
        self.assertTrue(H.is_shown(self.sh))
        self.assertIsNone(self.sh.first_run)
        sh2 = FakeShell(os.path.join(self.tmp, "s.ini"))
        H.install(sh2)
        self.assertIsNone(getattr(sh2, "first_run", None))      # terminada: no vuelve

    def test_ai_mode_goes_to_its_home(self):
        """Elegir «IA» lleva a la pantalla de pedírselo; el estilo de cada uno vuelve en los otros modos."""
        import ai_mode_ui as AMU
        import shell_welcome_host as H
        self.sh.s.setValue("welcome_style", "cards")
        AMU.set_mode(self.sh, "hybrid")
        H.screen(self.sh)
        other = QWidget()
        self.sh.stack.addWidget(other)
        self.sh.stack.setCurrentWidget(other)
        AMU.choose(self.sh, "manual")
        self.assertFalse(H.is_shown(self.sh))                    # los demás modos no mueven a nadie
        for _ in range(2):                                       # también si ya estaba puesto
            self.sh.stack.setCurrentWidget(other)
            AMU.choose(self.sh, "autonomous")
            self.assertTrue(H.is_shown(self.sh))
            self.assertEqual(self.sh.welcome.style, "search")
            self.assertTrue(self.sh.welcome.fixed)
        self.assertEqual(self.sh.s.value("welcome_style"), "cards")
        AMU.set_mode(self.sh, "hybrid")
        H.refresh(self.sh)
        self.assertEqual(self.sh.welcome.style, "cards")
        self.sh.first_run = other                                # a mitad de la entrada no se salta nada
        self.sh.stack.setCurrentWidget(other)
        AMU.choose(self.sh, "autonomous")
        self.assertIs(self.sh.stack.currentWidget(), other)
        self.sh.first_run = None

    def test_shown_at_start_and_never(self):
        import shell_welcome_host as H
        H.install(self.sh)
        self.assertTrue(H.is_shown(self.sh))
        H.act(self.sh, "never", True)
        self.assertEqual(self.sh.s.value("start_env"), "")
        sh2 = FakeShell(os.path.join(self.tmp, "s.ini"))
        H.install(sh2)
        self.assertFalse(H.is_shown(sh2))
        H.act(self.sh, "style", "list")
        H.show(sh2)
        self.assertEqual(sh2.welcome.style, "list")               # se queda la elegida
        sh2.s.setValue("welcome_style", "search")                 # quien tenía «Buscar» pasa a «Diario» (D-461)
        H.show(sh2)
        self.assertEqual(sh2.welcome.style, "diary")
        H.show(sh2, order=True)                                   # «Otro encargo»: solo esa vez
        self.assertEqual(sh2.welcome.style, "search")
        H.show(sh2)
        self.assertEqual(sh2.welcome.style, "diary")

    def test_selftest_does_not_show(self):
        import shell_welcome_host as H
        self.sh.remember_start = False
        H.install(self.sh)
        self.assertFalse(H.is_shown(self.sh))

    def test_choices_go_through_the_shell(self):
        import shell_welcome_host as H
        H.act(self.sh, "intent", "tattoo")
        H.act(self.sh, "intent", "event")
        H.act(self.sh, "space", "ws:tattoo")
        H.act(self.sh, "drop", self.tmp)
        open(os.path.join(self.tmp, "s.ini"), "a").close()      # un reciente que existe (el que no, se avisa)
        H.act(self.sh, "recent", W.Recent("x", "Vector", "vector", 0, os.path.join(self.tmp, "s.ini")))
        self.assertEqual(self.sh.calls, [("switch", "ws:tattoo"), ("folder", ""), ("switch", "ws:tattoo"),
                                         ("folder", self.tmp), ("open_in", os.path.join(self.tmp, "s.ini"))])
        self.sh.ent = NONE
        self.sh.calls.clear()
        self.assertFalse(H.intent(self.sh, "event"))                  # sin Events no se pide la carpeta
        self.assertEqual(self.sh.calls, [])

    def test_production_is_announced(self):
        import shell_welcome_host as H
        from PySide6.QtWidgets import QMessageBox
        seen = []
        orig = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: seen.append(a[1]))
        try:
            self.assertFalse(H.intent(self.sh, "production"))
        finally:
            QMessageBox.information = orig
        self.assertEqual(seen, ["Preparar para producción"])
        self.assertEqual(self.sh.calls, [])

    def test_profile_opens_folder_with_it(self):
        import shell_welcome_host as H
        from PySide6.QtWidgets import QFileDialog
        orig = QFileDialog.getExistingDirectory
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: self.tmp)
        try:
            from workspace_context import profiles as WP
            pid = WP.Store(self.tmp).all()[0]["id"]
            self.assertTrue(H.profile(self.sh, pid))
        finally:
            QFileDialog.getExistingDirectory = orig
        self.assertEqual(self.sh.calls[-1][0], "folder_in")
        self.assertEqual(self.sh.calls[-1][3], pid)


if __name__ == "__main__":
    unittest.main()
