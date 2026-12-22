"""Referencias de apoyo · interfaz (references_ui): panel Lista/Tablero, añadir, ficha, flotante, otros proyectos."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QMimeData, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

APP = QApplication.instance() or QApplication([])

import references_ui as RU  # noqa: E402
import theme as T  # noqa: E402
from references import model as RM  # noqa: E402
from tests.test_references import png_bytes  # noqa: E402


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        APP.setStyleSheet(T.QSS)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.proj = os.path.join(self.tmp, "Cartel Café")
        os.makedirs(self.proj)
        self.infos = []
        self._old = (RU._info, RU._confirm, RU._place_dialog)
        RU._info = lambda p, t, x: self.infos.append(x)
        self.panel = RU.ReferencesPanel(self.cfg, self.proj, module="graphics")

    def tearDown(self):
        RU._info, RU._confirm, RU._place_dialog = self._old
        if self.panel.float_win:
            self.panel.float_win.close()
        self.panel.deleteLater()
        APP.processEvents()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def file(self, name, **kw):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(png_bytes(**kw))
        return p

    def test_empty_state_then_list(self):
        self.assertEqual(self.panel.stack.currentIndex(), 0)            # estado vacío que dice qué hacer
        self.panel.add_paths([self.file("a.png"), self.file("b.png", color=(0, 90, 200))])
        self.assertEqual(self.panel.stack.currentIndex(), 1)
        self.assertEqual(self.panel.list.count(), 2)
        self.assertTrue(self.panel.detail.isVisibleTo(self.panel))
        self.assertTrue(self.panel.ref_chip.isChecked())
        self.assertIn("2", self.panel.count.text())
        self.assertTrue(os.path.isfile(self.panel.board.path))           # guardado en el proyecto

    def test_detail_edits_save(self):
        it = self.panel.add_paths([self.file("a.png")])[0]
        self.panel.url_edit.setText("https://pinterest.com/pin/1")
        self.panel.author_edit.setText("María L.")
        self.panel._save_source()
        self.panel.tag_edit.setText("madera")
        self.panel._add_tag()
        self.panel.notes.setPlainText("luz de ventana")
        self.panel._save_notes()
        self.panel._set_label("blue")
        b = RM.Board.open(self.proj, self.cfg)
        got = b.get(it["id"])
        self.assertEqual(got["source"]["site"], "pinterest.com")
        self.assertEqual(got["source"]["author"], "María L.")
        self.assertEqual(got["tags"], ["madera"])
        self.assertEqual(got["notes"], "luz de ventana")
        self.assertEqual(got["label"], "blue")

    def test_mark_own_asks_and_logs(self):
        it = self.panel.add_paths([self.file("a.png")])[0]
        RU._confirm = lambda *a: False
        self.panel._toggle_ref()
        self.assertTrue(self.panel.board.get(it["id"])["ref_only"])
        RU._confirm = lambda *a: True
        self.panel._toggle_ref()
        self.assertFalse(self.panel.board.get(it["id"])["ref_only"])
        self.assertIn("own", [e["what"] for e in self.panel.board.data["log"]])

    def test_palette_and_eyedropper_emit_color(self):
        self.panel.add_paths([self.file("a.png", color=(200, 30, 30))])
        got = []
        self.panel.colorPicked.connect(got.append)
        sw = self.panel.pal_lay.itemAt(0).widget()
        sw.click()
        self.assertTrue(got and got[0].startswith("#"))
        self.assertEqual(QGuiApplication.clipboard().text(), got[0])

    def test_board_view_moves(self):
        it = self.panel.add_paths([self.file("a.png")])[0]
        self.panel.board.add_note("contraluz")
        self.panel.set_view("board")
        self.assertEqual(self.panel.stack.currentIndex(), 2)
        self.assertEqual(len(self.panel.boardview.items_by_id), 2)
        self.panel._moved(it["id"], 300, 120)
        b = RM.Board.open(self.proj, self.cfg)
        self.assertEqual(b.data["view"], "board")
        self.assertEqual((b.get(it["id"])["pos"]["x"], b.get(it["id"])["pos"]["y"]), (300, 120))

    def test_paste_and_drop(self):
        img = QImage(30, 20, QImage.Format_RGB32)
        img.fill(QColor("#336699"))
        QGuiApplication.clipboard().setImage(img)
        self.panel.paste()
        self.assertEqual(len(self.panel.board.items), 1)
        self.assertTrue(self.panel.board.items[0]["copied"])               # lo pegado se copia
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(self.file("d.png", color=(1, 200, 1)))])
        self.assertTrue(self.panel._from_mime(md))
        self.assertFalse(self.panel.board.items[1]["copied"])              # lo del disco se enlaza

    def test_bad_url_is_refused(self):
        self.panel.download("file:///c:/windows/win.ini", sync=True)
        self.assertTrue(self.infos)
        self.assertEqual(self.panel.board.items, [])

    def test_calco_and_float(self):
        it = self.panel.add_paths([self.file("a.png")])[0]
        self.panel.add_paths([self.file("b.png", color=(0, 0, 200))])
        got = []
        self.panel.calcoRequested.connect(lambda p, r: got.append((p, r)))
        self.panel.request_calco(it["id"])
        self.assertEqual(got, [(self.panel.board.path_of(it), it["id"])])
        self.panel.open_float(it["id"])
        fw = self.panel.float_win
        self.assertTrue(fw.isVisible())
        self.assertIn("1 de 2", fw.title.text())
        fw.step(1)
        self.assertIn("2 de 2", fw.title.text())
        fw.opacity.setValue(40)
        self.assertAlmostEqual(fw.windowOpacity(), 0.4, places=1)
        fw.set_click_through(True)
        self.assertTrue(fw.windowFlags() & RU.Qt.WindowTransparentForInput)
        fw.set_click_through(False)
        self.assertFalse(fw.windowFlags() & RU.Qt.WindowTransparentForInput)

    def test_similar_filter_and_remove(self):
        r1 = self.panel.add_paths([self.file("r1.png", color=(220, 20, 20))])[0]
        self.panel.add_paths([self.file("g.png", color=(20, 200, 40))])
        self.panel.show_similar(r1["id"])
        self.assertTrue(self.panel.sim_bar.isVisibleTo(self.panel))
        self.assertEqual(self.panel.list.count(), 1)
        self.panel.clear_similar()
        self.assertEqual(self.panel.list.count(), 2)
        self.panel.remove(r1["id"])
        self.assertEqual(self.panel.list.count(), 1)

    def test_from_other_projects_links(self):
        other = os.path.join(self.tmp, "Boda Laura")
        os.makedirs(other)
        ob = RM.Board.open(other, self.cfg)
        a = ob.add_bytes(png_bytes(), "a.png")
        ob.update(a["id"], tags=["madera"])
        ob.add_bytes(png_bytes(color=(0, 0, 0)), "b.png")
        ob.save()
        dlg = RU.FromOthersDialog(self.cfg, exclude=self.panel.board.root)
        self.assertEqual(dlg.grid.count(), 2)
        dlg.tag_btn["madera"].setChecked(True)
        self.assertEqual(dlg.grid.count(), 1)
        dlg.grid.item(0).setSelected(True)
        self.assertEqual(dlg.ok.text(), "Enlazar 1")
        (b, it), = dlg.chosen()
        new = self.panel.board.adopt(it, b)
        self.assertFalse(new["copied"])
        dlg.deleteLater()

    def test_ask_place(self):
        it = self.panel.add_paths([self.file("a.png")])[0]
        RU._place_dialog = lambda p, b, i: RM.CALCO
        self.assertEqual(RU.ask_place(self.panel, self.panel.board, it["id"], "cartel"), RM.CALCO)
        RU._place_dialog = lambda p, b, i: RM.NONE
        self.assertIsNone(RU.ask_place(self.panel, self.panel.board, it["id"], "cartel"))
        RU._place_dialog = lambda p, b, i: RM.OWN
        self.assertEqual(RU.ask_place(self.panel, self.panel.board, it["id"], "cartel"), RM.OWN)
        RU._place_dialog = lambda p, b, i: self.fail("una ya mía no pregunta")
        self.assertEqual(RU.ask_place(self.panel, self.panel.board, it["id"], "cartel"), RM.OWN)
        d = RU.PlaceDialog(self.panel.board, self.panel.board.get(it["id"]))
        d._pick(RM.CALCO)
        self.assertEqual(d.choice, RM.CALCO)
        self.assertEqual(d.result(), QDialog.Accepted)

    def test_share_notice(self):
        RU._confirm = lambda p, t, x: self.infos.append(x) or True
        self.assertTrue(RU.share_notice(None, 0))
        self.assertEqual(self.infos, [])
        self.assertTrue(RU.share_notice(None, 6))
        self.assertIn("6 referencias no se compartirán", self.infos[0])

    def test_switch_project(self):
        self.panel.add_paths([self.file("a.png")])
        self.panel.set_project(None)
        self.assertEqual(self.panel.board.name, "Mis referencias")
        self.assertEqual(self.panel.stack.currentIndex(), 0)
        self.panel.set_project(self.proj)
        self.assertEqual(self.panel.list.count(), 1)


if __name__ == "__main__":
    unittest.main()
