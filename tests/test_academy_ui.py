"""ACADEMY B2: ventana de la biblioteca, ficha y editor (Qt offscreen). Sin red: abrir el original se simula."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTextBrowser  # noqa: E402

app = QApplication.instance() or QApplication([])

from academy import model as M  # noqa: E402
from academy import store as S  # noqa: E402
from academy.ui import library as L  # noqa: E402
from academy.ui.editor import TutorialEditor  # noqa: E402


def _write(folder, t):
    with open(os.path.join(folder, t["id"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(t, f)


class Host:
    """Lo que la ventana usa del Shell."""
    def __init__(self):
        self.went = []
        self.env, self.folder = "", ""

    def switch(self, env):
        self.went.append(env)


class Library(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        b = os.path.join(self.dir, "assets")
        os.makedirs(os.path.join(b, "tutoriales"))
        shutil.copy(os.path.join(S.ASSETS, "categorias.json"), b)
        self.portrait = M.new_tutorial(
            "Retrato cinematográfico", id="retrato-1", summary="Color de cine.", envs=["studio"],
            categories=["fotografia.retrato"], level="intermedio", minutes=15, programs=["Lightroom"],
            techniques=["gradación"], body_md="## Pasos\n\n1. Abre la foto\n\n[más](https://example.com/x)",
            sources=[M.new_source("https://youtu.be/abc", creator="Canal X", title="Look de cine")])
        self.logo = M.new_tutorial("Logo con la pluma", id="logo-1", summary="Trazos.", envs=["graphics"],
                                   categories=["diseno_vectorial"], actions=["graphics.tool.pen", "vector.nada"],
                                   premium=True)
        self.grade = M.new_tutorial("Gradación en retratos", id="grad-1", summary="Más color.", envs=["studio"],
                                    techniques=["gradación"])
        for t in (self.portrait, self.logo, self.grade):
            _write(os.path.join(b, "tutoriales"), t)
        self.store = S.Store(os.path.join(self.dir, "cfg"), builtin_dir=b)
        self.host = Host()
        self.w = L.AcademyWindow("", host=self.host, store=self.store)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _ids(self, lst):
        return [lst.item(i).data(Qt.UserRole) for i in range(lst.count()) if lst.item(i).data(Qt.UserRole)]

    def test_non_modal_and_pages(self):
        self.assertFalse(self.w.isModal())
        self.assertEqual(self.w.pages.currentIndex(), 0)
        # escaparate: el destacado no se repite en Novedades
        self.assertEqual(len(self._ids(self.w.disc_new)) + 1, 3)
        self.assertNotIn(self.w._hero_tid, self._ids(self.w.disc_new))
        self.w.go("learning")
        self.assertEqual(self.w.pages.currentIndex(), 2)

    def test_escaparate(self):
        w = self.w
        self.assertEqual(w.windowFlags() & Qt.FramelessWindowHint, Qt.FramelessWindowHint)
        # sigue donde lo dejaste: el último a medias, con el paso de su guía
        self.store.mark_opened("retrato-1", 0.5)
        w.refresh()
        self.assertEqual(w._hero_tid, "retrato-1")
        self.assertEqual(w.hero_kicker.text(), "SIGUE DONDE LO DEJASTE")   # su guía tiene un solo paso
        self.assertEqual(w.hero_do.text().strip(), "Hacerlo en Studio")
        w.hero_do.click()
        self.assertEqual(self.host.went[-1], "studio")
        # para lo que tienes abierto: lo del módulo del Shell primero
        self.host.env, self.host.folder = "graphics", r"C:\fotos\Boda Laura y Pablo"
        w.refresh()
        self.assertEqual(w.ctx_sub.text(), "Graphics · Boda Laura y Pablo")
        self.assertEqual(self._ids(w.disc_context)[0], "logo-1")
        # buscar lleva a Tutoriales con el texto; una disciplina, a su filtro
        w.search.setText("lightroom")
        w.search.returnPressed.emit()
        self.assertEqual(w.pages.currentIndex(), 1)
        self.assertEqual(self._ids(w.lst), ["retrato-1"])
        # una tarjeta abre la ficha a la derecha
        w.disc_new.chosen.emit("grad-1")
        self.assertFalse(w.side.isHidden())

    def test_filters(self):
        self.w.go("tutorials")
        self.assertEqual(len(self._ids(self.w.lst)), 3)
        self.w.f_env.setCurrentIndex(self.w.f_env.findData("studio"))
        self.assertEqual(set(self._ids(self.w.lst)), {"retrato-1", "grad-1"})
        self.w.f_env.setCurrentIndex(0)
        self.w.show_category("fotografia")       # la disciplina incluye sus subcategorías
        self.assertEqual(self._ids(self.w.lst), ["retrato-1"])
        self.w.f_cat.setCurrentIndex(0)
        self.w.f_free.setChecked(True)
        self.assertNotIn("logo-1", self._ids(self.w.lst))
        self.w.f_free.setChecked(False)
        self.w.q.setText("lightroom")
        self.assertEqual(self._ids(self.w.lst), ["retrato-1"])
        self.assertEqual(self.w.count.text(), "1 tutorial")

    def test_card_and_learning(self):
        self.w.card.show_tutorial("retrato-1")
        texts = [lab.text() for lab in self.w.card.findChildren(QLabel)]
        self.assertIn("Retrato cinematográfico", texts)
        self.assertTrue(any("Canal X" in x for x in texts))          # atribución a la vista
        self.assertTrue(self.w.card.findChildren(QTextBrowser))      # guía en Markdown
        self.assertEqual([t["id"] for t in self.store.history()], ["retrato-1"])
        with mock.patch.object(L.QDesktopServices, "openUrl") as op:
            b = next(b for b in self.w.card.findChildren(QPushButton) if "Abrir el original" in b.text())
            b.click()
            op.assert_called_once()
            self.assertEqual(op.call_args[0][0].toString(), "https://youtu.be/abc")
            self.assertFalse(L.open_external("file:///C:/Windows/notepad.exe"))
            self.assertFalse(L.open_external("javascript:alert(1)"))
            self.assertEqual(op.call_count, 1)
        fav = next(b for b in self.w.card.findChildren(QPushButton) if b.text() == "Favorito")
        fav.click()
        self.assertEqual([t["id"] for t in self.store.favorites()], ["retrato-1"])
        self.assertEqual(self._ids(self.w.ml_lists["favorites"]), ["retrato-1"])
        go = next(b for b in self.w.card.findChildren(QPushButton) if b.text() == "Ir a Studio")
        go.click()
        self.assertEqual(self.host.went, ["studio"])
        rel = [lab for lab in self.w.card.findChildren(QLabel) if lab.text() == "RELACIONADOS"]
        self.assertTrue(rel)

    def test_card_tools(self):
        self.w.card.show_tutorial("logo-1")
        texts = [lab.text() for lab in self.w.card.findChildren(QLabel)]
        self.assertTrue(any("vector.nada" in x for x in texts))     # lo que aún no existe se dice
        chip = next(b for b in self.w.card.findChildren(QPushButton) if b.text().startswith("Graphics › Pluma"))
        self.assertIsNotNone(chip)

    def test_editor_new_and_blocking(self):
        dlg = TutorialEditor(self.store, None, self.w)
        self.assertFalse(dlg.save(confirm=False))                    # sin título
        dlg.e_title.setText("Cartel de evento")
        dlg.e_summary.setPlainText("Un cartel.")
        dlg.env_chips["graphics"].setChecked(True)
        dlg.s_url.setText("https://www.instagram.com/reel/xyz/")
        block, _ = dlg.problems()
        self.assertTrue(any(b.startswith("fuente sin autor") for b in block))   # atribución obligatoria
        dlg.s_creator.setText("@alguien")
        dlg.s_url.setText("ftp://x")
        self.assertTrue(any(b.startswith("URL no válida") for b in dlg.problems()[0]))
        dlg.s_url.setText("https://www.instagram.com/reel/xyz/")
        for i in range(dlg.e_actions.count()):
            if dlg.e_actions.item(i).data(Qt.UserRole) == "graphics.text.bold":
                dlg.e_actions.item(i).setCheckState(Qt.Checked)
        self.assertTrue(dlg.save(confirm=False))
        t = dlg.saved
        self.assertEqual(t["envs"], ["graphics"])
        self.assertEqual(t["actions"], ["graphics.text.bold"])
        self.assertEqual(t["sources"][0]["platform"], "instagram")
        self.assertEqual(t["sources"][0]["embed"], "link_only")
        self.assertEqual(self.store.get(t["id"])["origin"], "propia")

    def test_editor_keeps_unknown_and_builtin_copy(self):
        dlg = TutorialEditor(self.store, self.store.get("logo-1"), self.w)
        dlg.e_summary.setPlainText("Trazos con la pluma.")
        t = dlg.collect()
        self.assertIn("vector.nada", t["actions"])                  # no se pierde lo que no se conoce
        self.assertIn("graphics.tool.pen", t["actions"])
        self.assertTrue(dlg.save(confirm=False))
        self.assertTrue(self.store.is_user("logo-1"))                # copia del usuario
        self.assertEqual(self.store.get("logo-1")["summary"], "Trazos con la pluma.")
        self.assertEqual(self.store.get("logo-1")["version"], 2)

    def test_editor_source_keeps_extra_fields(self):
        t = dict(self.store.get("retrato-1"))
        t["sources"][0]["duration"] = 300.0
        self.store.save(t)
        dlg = TutorialEditor(self.store, self.store.get("retrato-1"), self.w)
        dlg.s_creator.setText("Canal X (oficial)")
        src = dlg.collect()["sources"][0]
        self.assertEqual(src["duration"], 300.0)
        self.assertEqual(src["creator"], "Canal X (oficial)")


class ShellEntry(unittest.TestCase):
    def test_open_academy_from_shell(self):
        """El método real del Shell: una sola ventana, que se reutiliza, con el Shell de anfitrión."""
        import app as APP
        from PySide6.QtWidgets import QWidget

        class FakeShell(QWidget):
            switch = Host.switch
        tmp = tempfile.mkdtemp()
        try:
            shell = FakeShell()
            shell.went = []
            with mock.patch.object(APP, "CFG_DIR", tmp):
                w1 = APP.Shell.open_academy(shell)
                w2 = APP.Shell.open_academy(shell)
            self.assertIs(w1, w2)
            self.assertIs(w1.host, shell)
            self.assertTrue(w1.isVisible())
            self.assertEqual(w1.store.root, os.path.join(tmp, "academy"))
            w1.close()
            shell.deleteLater()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
