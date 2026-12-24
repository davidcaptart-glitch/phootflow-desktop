"""Pantalla de LIBRARY (propuesta C) y ficha de ENTITY HUB (Qt offscreen). Sin red ni fotos reales; los diálogos se
simulan."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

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

    def open_session_file(self, path):
        self.opened.append(("session", path))


def _png(path, color=0xFF3366):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = QImage(40, 30, QImage.Format_RGB32)
    img.fill(color)
    img.save(path)
    return path


class EmptyTreeTest(unittest.TestCase):
    """Quien solo usa EVENTS no tiene clubes, marcas ni clientes: el árbol dice qué hacer en vez de salir vacío."""

    def test_says_what_to_do(self):
        tmp = tempfile.mkdtemp()
        cfg = os.path.join(tmp, "cfg")
        cat = C.Catalog(C.default_path(cfg), S.Schema(cfg))
        win = LU.LibraryScreen(cfg, Host(), catalog=cat)
        win.sync_refresh = True
        try:
            win.tree.fill()
            texts = [win.tree.topLevelItem(i).text(0) for i in range(win.tree.topLevelItemCount())]
            self.assertTrue(any("Explorar" in t for t in texts), texts)
            cat.create_entity("session", "Boda Ana")
            win.tree.fill()
            items = [win.tree.topLevelItem(i) for i in range(win.tree.topLevelItemCount())]
            self.assertTrue(any("1 sesión de EVENTS" in it.text(0) for it in items))
            link = next(it for it in items if it.data(0, Qt.UserRole) == win.tree.EXPLORE)
            win.tree._clicked(link, 0)
            self.assertEqual(win.page, "explore")
            win.tree.text = "zzz"
            win.tree.fill()
            self.assertIn("zzz", win.tree.topLevelItem(0).text(0))
        finally:
            win.shutdown()
            win.deleteLater()
            app.processEvents()
            shutil.rmtree(tmp, ignore_errors=True)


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
        self.win = LU.LibraryScreen(self.cfg, self.host, catalog=self.cat)
        self.msgs = []
        self.win.info = self.msgs.append
        self.win.ask = lambda _t: True
        self.win.sync_refresh = True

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
        facets = {p.ent_flow.itemAt(i).widget().text() for i in range(p.ent_flow.count())}
        self.assertTrue(any("Alevín A" in f for f in facets))
        self.assertTrue(any("CD Sintético" in f for f in facets))          # por estar en el equipo
        p.show_asset(None)
        self.assertFalse(p.type.isEnabled())

    def test_panel_se_vacia_al_cambiar_de_entidad(self):
        self.win.show_entity(self.club["ref"])
        self.win.pick_asset(self.crest["id"])
        self.assertEqual(self.win.panel.title.text(), "escudo.png")
        self.win.show_entity(self.team["ref"])                         # otra entidad: el escudo era del club
        self.assertIsNone(self.win.panel.aid)
        self.assertEqual(self.win.panel.title.text(), "Elige un archivo")
        self.win.pick_asset(self.photo["id"])                          # elegir en la nueva sigue igual
        self.assertEqual(self.win.panel.title.text(), "foto.png")
        self.win.pick_asset(self.photo["id"])
        self.assertEqual(self.win.panel.title.text(), "foto.png")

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
        self.assertEqual(self.win.board.name.text(), "CD Sintético")
        areas = [a["id"] for a in self.win.hub.areas(self.club["ref"])]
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
        self.win.hub.allow_unconfirmed(self.club["ref"], self.crest["id"])   # un club: lo incluye él, a mano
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
        self.assertTrue(self.win.board.b_edit.isVisibleTo(self.win))
        p = self.win.hub.new_project(ref, "Feria", "campaign")
        self.win.show_entity(ref)
        self.assertIs(self.win.board.stack.currentWidget(), self.win.board.board)     # el proyecto, primero
        self.assertEqual(self.win.board.board.title.text(), "Feria")

    def test_workspace_entity_opens_its_space(self):
        e = {"ref": "brand:b1", "type": "brand", "name": "Marca", "description": "", "image": "", "data": {},
             "tags": [], "source": "brand", "editable_in": "ws:brand", "sensitive": False,
             "privacy": {"publish": True}, "archived": False}
        self.cat._implicit = {"entities": {"brand:b1": e}, "relations": [], "by_s": {}, "by_o": {}, "errors": []}
        self.win.show_entity("brand:b1")
        self.assertFalse(self.win.board.b_edit.isVisibleTo(self.win))
        self.assertTrue(self.win.board.b_ws.isVisibleTo(self.win))
        self.win.board.open_ws()
        self.assertEqual(self.host.went, ["ws:brand"])

    def test_add_page(self):
        self.win.go("explore")
        self.win.sync_flow()
        self.win.find_dupes()
        self.assertTrue(self.msgs)
        _png(os.path.join(self.tmp, "nueva", "a.png"))
        with mock.patch.object(LU.QFileDialog, "getExistingDirectory", return_value=os.path.join(self.tmp, "nueva")):
            self.win.add_folder()
        self.assertEqual(self.cat.count_assets(), 4)

    def test_tree_groups_and_entity_areas(self):
        self.win.go("entities")
        tree = self.win.tree
        groups = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
        self.assertIn("CLUBES", groups)
        club = tree.topLevelItem(groups.index("CLUBES")).child(0)
        self.assertEqual(club.text(0), "CD Sintético")
        tree._clicked(club, 0)
        self.assertEqual(self.win.board.ref, self.club["ref"])
        kids = [club.child(i).text(0) for i in range(club.childCount())]
        self.assertIn("Equipos · 1", kids)                                   # sus áreas de entidades con número
        tree._clicked(club.child(kids.index("Equipos · 1")), 0)
        self.assertIs(self.win.board.stack.currentWidget(), self.win.board.areas_view)
        titles = []
        self.win.titleChanged.connect(titles.append)
        self.win.go("explore")
        self.win.go("entities")
        self.assertEqual(titles, ["Library", "Library · CD Sintético"])

    def test_project_board_steps_and_review(self):
        p = self.win.hub.new_project(self.club["ref"], "Lanzamiento", "kit_launch")
        self.cat.relate(self.crest["ref"], "belongs_to", p["ref"])
        self.win.show_entity(self.club["ref"])
        board = self.win.board.board
        self.assertEqual(board.title.text(), "Lanzamiento")
        self.assertTrue(board.count.text().startswith("0 de "))
        cards = board.scroll.widget().findChildren(LU.StepCard)
        self.assertEqual(len(cards), LU.ProjectBoard.SHOWN)
        self.assertTrue(board.after.text().startswith("Y después:"))
        identity = next(c for c in cards if c.step["id"] == "identity")
        self.assertEqual(identity.step["assets"], [self.crest["id"]])     # el escudo es de la identidad
        self.win.set_step(p["ref"], "identity", "done")
        self.assertTrue(board.count.text().startswith("1 de "))
        # el archivo, desde su paso: dónde está, quién lo ve y la revisión como «Tú»
        self.win.pick_asset(self.crest["id"], identity.step)
        panel = self.win.panel
        self.assertIn("paso 1 del proyecto", panel.where.text())
        self.assertTrue(panel.b_approve.isVisibleTo(self.win))
        with mock.patch.object(self.win, "ask_text", return_value="El escudo más grande"):
            panel.decide("changes")
        self.assertIn("El escudo más grande", panel.rev_last.text())
        panel.decide("approved")
        self.assertEqual(self.cat.asset(self.crest["id"])["status"], "approved")
        self.assertFalse(panel.b_approve.isEnabled())
        board.b_list.setChecked(True)
        self.assertEqual(board.after.text(), "")
        # «Abrir en …» del paso lleva a su espacio o módulo
        self.win.open_target("env:fashion")
        self.win.open_target("ws:brand")
        self.assertEqual(self.host.went, ["fashion", "ws:brand"])

    def test_who_sees_follows_member_scope(self):
        hub = self.win.hub
        hub.add_member(self.club["ref"], "Prensa", "communication", areas=["crests"])
        self.win.show_entity(self.club["ref"])
        self.win.pick_asset(self.crest["id"])
        texts = [self.win.panel.who.itemAt(i).layout().itemAt(1).widget().text()
                 for i in range(self.win.panel.who.count()) if self.win.panel.who.itemAt(i).layout()]
        self.assertTrue(any(t.startswith("Prensa") for t in texts))
        self.win.pick_asset(self.photo["id"])
        texts = [self.win.panel.who.itemAt(i).layout().itemAt(1).widget().text()
                 for i in range(self.win.panel.who.count()) if self.win.panel.who.itemAt(i).layout()]
        self.assertFalse(any(t.startswith("Prensa") for t in texts))      # la foto no está en su área

    def test_drag_carries_paths_and_library_card(self):
        from library import link as LK
        self.win.go("explore")
        self.win.refresh_results()
        grid = self.win.results
        it = next(grid.item(i) for i in range(grid.count()) if grid.item(i).data(Qt.UserRole) == self.photo["id"])
        md = grid.mimeData([it])
        self.assertEqual([u.toLocalFile() for u in md.urls()], [self.photo["path"].replace("\\", "/")])
        rows = LK.read_payload(bytes(md.data(LK.MIME)))
        self.assertEqual(rows[0]["id"], self.photo["id"])
        self.assertEqual(rows[0]["ref"], "asset:" + self.photo["id"])

    def test_open_in_menu(self):
        self.win.pick_asset(self.photo["id"])
        p = self.win.panel
        p._fill_more()
        names = [a.text() for a in p.more_menu.actions()]
        self.assertEqual(names[:2], ["Abrir en Studio", "Abrir en Edits"])
        p.more_menu.actions()[1].trigger()
        self.assertEqual(self.host.opened[-1], ("edits", self.photo["path"]))

    def test_session_opens_in_events(self):
        ses = os.path.join(self.tmp, "Sesion")
        os.makedirs(ses)
        e = self.cat.create_entity("session", "Sesión")       # una propia, con su carpeta
        self.cat.update_entity(e["ref"], data={"folder": ses})
        self.win.open_entity(e["ref"])
        self.assertEqual(self.host.opened, [("session", ses)])


    def test_refresh_in_background(self):
        from library import modules as LM
        ses = os.path.join(self.tmp, "Sesion")
        os.makedirs(os.path.join(ses, "Editadas", ".phootflow"))
        with open(os.path.join(ses, "Editadas", ".phootflow", "analisis.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        LM.add_session(self.cfg, ses)
        scr = LU.LibraryScreen(self.cfg, self.host)          # su propio catálogo: se abre sin leer los módulos
        try:
            from library import adapters as A
            self.assertIsNone(scr.cat.entity(A.session_ref(ses)))
            scr.reload_workspaces()
            self.assertTrue(scr._refresher.wait(20000))
            app.processEvents()
            self.assertIsNotNone(scr.cat.entity(A.session_ref(ses)))
            self.assertGreater(scr._refreshed_at, 0)
        finally:
            scr.shutdown()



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
