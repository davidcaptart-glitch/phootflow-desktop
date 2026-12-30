"""Kit común de vista de los workspaces (workspaces.view_kit) y su primer uso, TATTOO STUDIO."""
import os
import re
import sys
import tempfile
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402

import workspaces.view_kit as VK  # noqa: E402
from workspaces import registry as R  # noqa: E402

APP = QApplication.instance() or QApplication([])


class TestFrame(unittest.TestCase):
    def setUp(self):
        self.f = VK.WorkspaceFrame("tattoo")

    def test_panel_first(self):
        with self.assertRaises(ValueError):
            self.f.add_page("designs", "Diseños", "pen", QWidget())
        self.f.add_page("panel", "Panel", "info", QWidget())
        self.assertEqual(self.f.keys(), ["panel"])
        with self.assertRaises(ValueError):
            self.f.add_page("panel", "Otra", "info", QWidget())

    def test_panel_icon_is_common(self):
        self.f.add_page("panel", "Panel", "party", QWidget())   # el icono pedido no cuenta: es el común
        got = self.f.nav.item(0).icon().pixmap(18, 18).toImage()
        want = VK.I.icon(VK.PANEL_ICON, 18).pixmap(18, 18).toImage()
        self.assertEqual(got, want)

    def test_navigation_and_hidden(self):
        a, b, h = QWidget(), QWidget(), QWidget()
        self.f.add_page("panel", "Panel", "info", a)
        self.f.add_page("designs", "Diseños", "pen", b)
        self.f.add_hidden("designer", h)
        seen = []
        self.f.pageChanged.connect(seen.append)
        self.f.go("designs")
        self.assertIs(self.f.pages.currentWidget(), b)
        self.assertEqual(self.f.current(), "designs")
        self.f.nav.setCurrentRow(0)
        self.assertEqual(self.f.current(), "panel")
        self.f.go("designer")
        self.assertIs(self.f.pages.currentWidget(), h)
        self.assertEqual(self.f.nav.currentRow(), -1)   # una página oculta no deja nada elegido
        self.assertEqual(seen, ["designs", "panel", "designer"])
        self.assertNotIn("designer", self.f.keys())

    def test_locked_seen_not_clickable(self):
        self.f.add_page("panel", "Panel", "info", QWidget())
        self.f.add_locked("stencil", "Stencil")
        row = self.f.keys().index("stencil")
        it = self.f.nav.item(row)
        self.assertEqual(it.text(), "Stencil\n" + VK.LOCKED_TEXT)
        self.assertFalse(it.flags() & Qt.ItemIsEnabled)
        self.assertTrue(self.f.is_locked("stencil"))
        self.f.go("stencil")                     # no hace nada
        self.assertEqual(self.f.current(), "panel")
        page = QWidget()
        self.f.unlock("stencil", page, icon="pen")
        self.assertEqual(self.f.nav.item(row).text(), "Stencil")
        self.assertTrue(self.f.nav.item(row).flags() & Qt.ItemIsEnabled)
        self.f.go("stencil")
        self.assertIs(self.f.pages.currentWidget(), page)

    def test_planned_from_catalog(self):
        self.f.add_page("panel", "Panel", "info", QWidget())
        added = self.f.add_planned()
        planned = [w for w, _, s in R.get("tattoo").workflows if s == "planned"]
        self.assertEqual(added, planned)
        self.assertTrue(all(self.f.is_locked(k) for k in planned))
        self.assertEqual(self.f.add_planned(), [])   # no se repiten

    def test_disable_existing_page(self):
        self.f.add_page("panel", "Panel", "info", QWidget())
        self.f.add_page("designs", "Diseños", "pen", QWidget())
        self.f.go("designs")
        self.f.set_enabled("designs", False)
        self.assertEqual(self.f.current(), "panel")
        self.assertFalse(self.f.nav.item(1).flags() & Qt.ItemIsEnabled)
        self.assertFalse(self.f.is_locked("designs"))   # deshabilitada no es «Próximamente»
        self.f.set_enabled("designs", True)
        self.assertTrue(self.f.nav.item(1).flags() & Qt.ItemIsEnabled)

    def test_header_uses_space_name(self):
        self.assertEqual(self.f.nav.objectName(), "wsNav")
        self.assertEqual(self.f.header.objectName(), "wsHeader")
        self.assertNotEqual(self.f.space_lbl.text(), "")
        self.assertFalse(self.f.space_lbl.text().isupper())   # nice_name: «Tattoo Studio»

    def test_unknown_workspace(self):
        with self.assertRaises(KeyError):
            VK.WorkspaceFrame("no-existe")


class TestPage(unittest.TestCase):
    def test_one_primary(self):
        p = VK.Page("Diseños", "Lo que hay")
        self.assertEqual(p.h1.objectName(), "h1")
        self.assertEqual(p.sub.objectName(), "muted")
        b = p.primary("Nuevo")
        self.assertEqual(b.objectName(), "primary")
        p.ghost("Añadir")
        with self.assertRaises(ValueError):
            p.primary("Otro")

    def test_cards(self):
        p = VK.Page("Panel")
        self.assertFalse(p.sub.isVisibleTo(p))
        c = p.card("Estado")
        self.assertEqual(c.objectName(), "wsCard")
        self.assertEqual(c.title.objectName(), "cardTitle")
        self.assertEqual(c.title.text(), "ESTADO")
        a, b = p.row("Uno", "", stretches=(2, 1))
        self.assertIsNone(b.title)
        lab = a.add(QLabel("x"))
        self.assertIs(lab.parent(), a)

    def test_notes_and_buttons(self):
        for kind in VK.NOTE_KINDS:
            self.assertEqual(VK.note("t", kind).objectName(), kind)
        with self.assertRaises(ValueError):
            VK.note("t", "rojo")
        with self.assertRaises(ValueError):
            VK.button("t", "magenta")


class TestSpaces(unittest.TestCase):
    def test_every_space_can_be_closed(self):
        """`Shell.closeEvent` llama a `shutdown` de cada espacio abierto: si a uno le falta, el cierre se corta."""
        from workspaces import registry as R
        for ws in R.all_workspaces():
            self.assertTrue(callable(getattr(ws.view_class(), "shutdown", None)), ws.id)


class TestHelpers(unittest.TestCase):
    def test_frame_paints_app_background(self):
        f = VK.WorkspaceFrame("tattoo")
        self.assertEqual(f.objectName(), "root")
        self.assertTrue(f.testAttribute(Qt.WA_StyledBackground))

    def test_clear_layout_hides_at_once(self):
        from PySide6.QtWidgets import QHBoxLayout
        host = QWidget()
        row = QHBoxLayout(host)
        inner = QHBoxLayout()
        a, b = QLabel("a"), QLabel("b")
        row.addWidget(a)
        inner.addWidget(b)
        row.addLayout(inner)
        host.show()
        VK.clear_layout(row)
        self.assertEqual(row.count(), 0)
        self.assertFalse(a.isVisible())
        self.assertFalse(b.isVisible())
        self.assertIsNone(a.parent())


    def test_clear_form_layout_drops_rows(self):
        from PySide6.QtWidgets import QFormLayout, QLineEdit
        host = QWidget()
        form = QFormLayout(host)
        host.show()
        for _ in range(5):
            VK.clear_layout(form)
            for i in range(3):
                form.addRow(f"Fila {i}", QLineEdit())
            self.assertEqual(form.rowCount(), 3)
            self.assertEqual(form.count(), 6)
        old = form.itemAt(0, QFormLayout.FieldRole).widget()
        VK.clear_layout(form)
        self.assertEqual((form.rowCount(), form.count()), (0, 0))
        self.assertFalse(old.isVisible())


class TestBand(unittest.TestCase):
    def test_attach_detach(self):
        band = VK.BorrowBand("tattoo", "Volver al proyecto")
        self.assertEqual(band.band.objectName(), "wsBand")
        self.assertEqual(band.strip.height(), 2)
        view = QWidget()
        band.attach(view)
        self.assertIs(view.parent(), band)
        with self.assertRaises(ValueError):
            band.attach(QWidget())
        band.attach(view)    # la misma: no pasa nada
        hits = []
        band.back.connect(lambda: hits.append(1))
        band.b_back.click()
        self.assertEqual(hits, [1])
        self.assertIs(band.detach(), view)
        self.assertIsNone(view.parent())
        self.assertIsNone(band.detach())


class TestNoOwnStyles(unittest.TestCase):
    """Las vistas migradas no traen QSS ni colores propios (docs/estilo_comun.md §1)."""

    FILES = ("workspaces/view_kit.py", "tattoo/view.py", "tattoo/designer.py")

    def test_no_stylesheets_or_hex(self):
        for rel in self.FILES:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                src = fh.read()
            if rel == "workspaces/view_kit.py":   # solo el color activo del espacio (space_qss), nada más
                self.assertEqual(src.count("setStyleSheet("), 2, rel)
                self.assertIn("space_qss(self.ws)", src, rel)
            else:
                self.assertNotIn("setStyleSheet", src, rel)
            code = "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith(("\"", "'")) else line
                             for line in src.splitlines())
            self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code), rel)
            self.assertNotRegex(src, r"\btat(Bar|Nav|Name|Title|Warn|Empty|Band)\b", rel)


class TestSpaceActive(unittest.TestCase):
    """Lo activo de cada espacio va en su color, con el texto legible (WCAG ≥ 4,5); la vista prestada no."""

    def test_color_and_contrast(self):
        from workspaces import registry as R
        for w in R.all_workspaces():
            a = VK.active_colors(w)
            self.assertGreaterEqual(a["contrast"], 4.5, w.id)
            self.assertIn(a["color"].lstrip("#")[:2].lower(), VK.space_qss(w).lower() + a["border"].lower())

    def test_pages_tinted_band_not(self):
        f = VK.WorkspaceFrame("sports")
        pg = VK.Page("Panel")
        f.add_page("panel", "Panel", "info", pg)
        band = VK.BorrowBand("sports")
        f.add_hidden("designer", band)
        self.assertEqual(pg.styleSheet(), f.qss)
        self.assertEqual(band.styleSheet(), "")
        self.assertIn("QListWidget#wsNav::item:selected", f.nav.styleSheet())


class TestTattooView(unittest.TestCase):
    def test_built_with_kit(self):
        from tattoo.view import TattooView
        with tempfile.TemporaryDirectory() as d:
            tv = TattooView(d)
            self.assertIsInstance(tv.frame, VK.WorkspaceFrame)
            keys = tv.frame.keys()
            self.assertEqual(keys[:5], ["panel", "designs", "body_mapping", "client", "styles"])
            self.assertTrue(tv.frame.is_locked("composer"))
            self.assertEqual(tv.frame.current(), "panel")
            self.assertFalse(tv.nav.item(1).flags() & Qt.ItemIsEnabled)   # sin proyecto, Diseños apagado
            tv.show_section("styles")
            self.assertEqual(tv.frame.current(), "styles")
            self.assertIsInstance(tv.designer, VK.BorrowBand)
            tv.shutdown() if hasattr(tv, "shutdown") else None
            tv.deleteLater()


if __name__ == "__main__":
    unittest.main()
