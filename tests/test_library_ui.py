"""Ventana de LIBRARY y ficha de ENTITY HUB (Qt offscreen). Sin red ni fotos reales; los diálogos se simulan."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

import library_ui as LU  # noqa: E402
from library import catalog as C  # noqa: E402
from library import schema as S  # noqa: E402


class Host(QWidget):
    """Lo que la ventana usa del Shell."""

    def __init__(self):
        super().__init__()
        self.went, self.opened = [], []

    def switch(self, env, quiet=False):
        self.went.append(env)
        return True

    def open_from_flow(self, env, path):
        self.opened.append((env, path))


def _png(path, color=0xFF3366):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = QImage(40, 30, QImage.Format_RGB32)
    img.fill(color)
    img.save(path)
    return path


class LibraryWindowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog(C.default_path(self.cfg), S.Schema(self.cfg))
        c = self.cat
        self.club = c.create_entity("sports_club", "CD Sintético")
        self.team = c.create_entity("team", "Alevín A")
        c.relate(self.club["ref"], "has", self.team["ref"])
        self.photo = c.add_asset(_png(os.path.join(self.tmp, "f", "CD Sintético", "foto.png")), type="photo")
        self.crest = c.add_asset(_png(os.path.join(self.tmp, "f", "escudo.png")), type="vector.crest")
        c.relate(self.photo["ref"], "belongs_to", self.team["ref"])
        c.relate(self.crest["ref"], "belongs_to", self.club["ref"])
        self.other = c.add_asset(_png(os.path.join(self.tmp, "f", "otra.png")))
        self.host = Host()
        self.win = LU.LibraryWindow(self.cfg, host=self.host, catalog=self.cat)
        self.msgs = []
        self.win.info = self.msgs.append
        self.win.ask = lambda _t: True

    def tearDown(self):
        self.win.shutdown()
        self.win.deleteLater()
        app.processEvents()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def names(self, grid):
        return {grid.item(i).text() for i in range(grid.count())}

    def test_explore_by_text_type_and_relations(self):
        self.win.go("explore")
        self.assertEqual(self.win.results.count(), 3)
        self.win.kind.setCurrentIndex(self.win.kind.findData("vector"))
        self.assertEqual(self.names(self.win.results), {"escudo.png"})          # incluye subtipos
        self.win.kind.setCurrentIndex(0)
        with mock.patch.object(LU.EntityPicker, "exec", return_value=True), \
                mock.patch.object(LU.EntityPicker, "ref", return_value=self.club["ref"]):
            self.win.add_related()
        self.assertEqual(self.names(self.win.results), {"foto.png", "escudo.png"})
        self.win.q.setText("escudo")
        self.win.refresh_results()
        self.assertEqual(self.names(self.win.results), {"escudo.png"})

    def test_asset_panel_changes_and_relations(self):
        p = self.win.panel
        p.show_asset(self.other["id"])
        self.assertEqual(p.title.text(), "otra.png")
        p.type.setCurrentIndex(p.type.findData("vector.logo"))
        p.change_type()
        self.assertEqual(self.cat.asset(self.other["id"])["type"], "vector.logo")
        self.assertTrue(self.cat.asset(self.other["id"])["type_locked"])
        p.tags.setText("oficial, 2027")
        p.tags.editingFinished.emit()
        self.assertEqual(self.cat.asset(self.other["id"])["tags"], ["oficial", "2027"])
        p.show_asset(self.photo["id"])
        facets = {p.facets.item(i).text() for i in range(p.facets.count())}
        self.assertTrue(any("Alevín A" in f for f in facets))
        self.assertTrue(any("CD Sintético" in f for f in facets))          # por estar en el equipo
        p.show_asset(None)
        self.assertFalse(p.type.isEnabled())

    def test_open_asset_in_module(self):
        self.win.open_asset(self.photo["id"])
        self.assertEqual(self.host.opened, [("studio", self.photo["path"])])

    def test_pending_confirm_and_reject(self):
        self.win.go("pending")
        self.win.propose_names()
        self.assertEqual(self.win.plist.count(), 1)                      # «CD Sintético» en la carpeta
        self.win.plist.item(0).setSelected(True)
        self.win._decide(False)
        self.assertEqual(self.cat.pending(), [])
        self.win.propose_names()
        self.assertEqual(self.cat.pending(), [])                         # lo rechazado no vuelve

    def test_entity_hub_sheet(self):
        self.win.show_entity(self.club["ref"])
        ev = self.win.entity_view
        self.assertEqual(ev.title.text(), "CD Sintético")
        areas = [ev.areas.item(i).data(Qt.UserRole) for i in range(ev.areas.count())]
        self.assertEqual(areas[0], "overview")
        self.assertIn("athletes", areas)                                 # plantilla de club
        ev.show_area("teams")
        ev.show_area("crests")
        ev.show_area("photography")
        ev.show_area("activity")
        ev.show_area("collaboration")
        with mock.patch.object(LU.MemberDialog, "exec", return_value=True), \
                mock.patch.object(LU.MemberDialog, "values",
                                  return_value={"name": "Prensa", "email": "", "role": "communication",
                                                "areas": ["crests"]}):
            ev.add_member()
        self.assertEqual([m["name"] for m in self.win.hub.config(self.club["ref"])["members"]], ["Prensa"])
        ev.p_on.setChecked(True)
        for i in range(ev.p_areas.count()):
            if ev.p_areas.item(i).data(Qt.UserRole) == "crests":
                ev.p_areas.item(i).setCheckState(Qt.Checked)
        ev.save_portal()
        ev.show_plan()
        self.assertIn("Prensa", self.msgs[-1])
        ev.tpl.setCurrentIndex(ev.tpl.findData("company"))
        ev.change_template()
        self.assertEqual(self.win.hub.config(self.club["ref"])["template"], "company")

    def test_new_entity_and_project(self):
        with mock.patch.object(LU.NewEntityDialog, "exec", return_value=True), \
                mock.patch.object(LU.NewEntityDialog, "values",
                                  return_value={"type": "client", "name": "Cliente Uno", "description": "",
                                                "data": {"email": "c@example.test"}}):
            self.win.new_entity()
        ref = self.win.entity_view.ref
        self.assertEqual(self.cat.entity(ref)["name"], "Cliente Uno")
        self.assertTrue(self.win.entity_view.b_edit.isVisibleTo(self.win))
        p = self.win.hub.new_project(ref, "Feria", "campaign")
        self.win.show_entity(p["ref"])
        self.assertEqual(self.win.entity_view.title.text(), "Feria")

    def test_workspace_entity_opens_its_space(self):
        e = {"ref": "brand:b1", "type": "brand", "name": "Marca", "description": "", "image": "", "data": {},
             "tags": [], "source": "brand", "editable_in": "ws:brand", "sensitive": False,
             "privacy": {"publish": True}, "archived": False}
        self.cat._implicit = {"entities": {"brand:b1": e}, "relations": [], "by_s": {}, "by_o": {}, "errors": []}
        self.win.show_entity("brand:b1")
        self.assertFalse(self.win.entity_view.b_edit.isVisibleTo(self.win))
        self.win.entity_view.open_ws()
        self.assertEqual(self.host.went, ["ws:brand"])

    def test_add_page(self):
        self.win.go("add")
        self.win.sync_flow()
        self.win.find_dupes()
        self.assertTrue(self.msgs)
        _png(os.path.join(self.tmp, "nueva", "a.png"))
        with mock.patch.object(LU.QFileDialog, "getExistingDirectory", return_value=os.path.join(self.tmp, "nueva")):
            self.win.add_folder()
        self.assertEqual(self.cat.count_assets(), 4)


class OpenLibraryTest(unittest.TestCase):
    def test_single_window(self):
        tmp = tempfile.mkdtemp()
        try:
            host = Host()
            with mock.patch.object(LU, "_cfg_dir", return_value=os.path.join(tmp, "cfg")), \
                    mock.patch.object(C.Catalog, "for_cfg",
                                      lambda cfg, with_adapters=True: C.Catalog(C.default_path(cfg))):
                w1 = LU.open_library(host)
                w2 = LU.open_library(host)
            self.assertIs(w1, w2)
            self.assertFalse(w1.isModal())
            w1.shutdown()
            w1.close()
        finally:
            LU._WINDOW = None
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
