"""Referencias de apoyo (4/4): acciones `references.*` (Ctrl+K y recetas) y el moodboard de PORTRAIT en el motor."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])

import references_actions as RA  # noqa: E402
import references_ui as RU  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402
from references import model as RM  # noqa: E402
from tests.test_references import png_bytes  # noqa: E402


class _Fold:
    def __init__(self):
        self.opened = False

    def set_open(self, on, remember=True):
        self.opened = on


class Actions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.proj = os.path.join(self.tmp, "proyecto")
        os.makedirs(self.proj)
        self.old = RU._ask_text

    def tearDown(self):
        RU._ask_text = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_registered_and_bound(self):
        ids = [a.id for a in R.actions(R.SHELL) if a.id.startswith("references.")]
        self.assertIn("references.add_file", ids)
        self.assertIn("references.calco", ids)
        RU.ReferencesPanel(self.cfg, self.proj)             # el primer panel las enlaza
        self.assertEqual([i for i in AB.missing(R.SHELL) if i.startswith("references.")], [])

    def test_runs_on_the_panel_of_the_view(self):
        host = QWidget()
        lay = QHBoxLayout(host)
        p = RU.ReferencesPanel(self.cfg, self.proj, host)
        lay.addWidget(p)
        host.refs, host.refs_fold = p, _Fold()
        self.assertIs(RA.host_of(p), host)
        host.show()
        self.assertIs(RA.current(), p)
        self.assertTrue(AB.run("references.view_board"))
        self.assertEqual(p.board.data["view"], "board")
        self.assertTrue(host.refs_fold.opened)               # lo despliega
        RU._ask_text = lambda *a, **k: "Luz de ventana"
        AB.run("references.note")
        self.assertEqual([i["text"] for i in p.board.items], ["Luz de ventana"])
        AB.run("references.view_list")
        self.assertEqual(p.board.data["view"], "list")
        host.close()
        host.deleteLater()


class PortraitMoodboard(unittest.TestCase):
    def setUp(self):
        import portrait.model as PM
        self.PM = PM
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        src = os.path.join(self.tmp, "inspiracion")
        os.makedirs(src)
        self.img = os.path.join(src, "luz.png")
        with open(self.img, "wb") as f:
            f.write(png_bytes((180, 120, 60), (40, 30)))
        self.gone = os.path.join(src, "borrada.png")
        with open(self.gone, "wb") as f:
            f.write(png_bytes((1, 1, 200)))
        self.pdf = os.path.join(src, "logo.pfvector")
        with open(self.pdf, "wb") as f:
            f.write(b"{}")
        self.doc = PM.new_project("Retrato de prueba")
        PM.add_reference(self.doc, self.img, "la luz lateral")
        PM.add_reference(self.doc, self.gone)
        PM.add_reference(self.doc, self.pdf)
        os.remove(self.gone)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sync_keeps_everything(self):
        import portrait.moodboard as MB
        before = [dict(r) for r in self.doc["references"]]
        st = MB.sync(self.doc, self.cfg)
        self.assertEqual(st, {"linked": 1, "already": 0, "other": 1, "missing": 1})
        self.assertEqual(self.doc["references"], before)          # Portrait no pierde nada
        b = MB.board(self.cfg, self.doc)
        self.assertEqual(b.name, "Retrato de prueba")
        [it] = b.items
        self.assertEqual(os.path.normcase(b.path_of(it)), os.path.normcase(os.path.abspath(self.img)))
        self.assertFalse(it.get("copied"))                         # enlazada, nunca copiada
        self.assertEqual(it["notes"], "la luz lateral")
        self.assertTrue(it["ref_only"])
        self.assertTrue(os.path.isfile(self.img))
        self.assertEqual(MB.sync(self.doc, self.cfg)["already"], 1)  # otra vez: nada nuevo
        self.assertEqual(len(MB.board(self.cfg, self.doc).items), 1)
        found = RM.search_all(self.cfg, "luz")                     # sale en «De otros proyectos…»
        self.assertTrue(found)

    def test_view_opens_the_board(self):
        import portrait.store as PS
        import portrait.view as PV
        PS.STORE.save(self.cfg, self.doc)
        v = PV.PortraitView(self.cfg, None, QSettings(os.path.join(self.tmp, "p.ini"), QSettings.IniFormat))
        v.ask = False
        v.open_project(self.doc["id"])
        import portrait.moodboard as MB
        self.assertEqual(len(MB.board(self.cfg, v.doc).items), 1)   # al abrir se sincroniza
        v.open_moodboard()
        panel = v.moodboard_dialog.findChild(RU.ReferencesPanel)
        self.assertEqual(panel.board.data["view"], "board")
        self.assertEqual(len(panel.board.items), 1)
        v.moodboard_dialog.close()
        v.deleteLater()


if __name__ == "__main__":
    unittest.main()
