"""Portal desde ENTITY HUB antes de publicar (Colab5 A + «Ver como…», D-256). La vista previa sale del mismo cálculo
que lo que se sube: se publica en un Drive simulado y se compara, papel a papel. Nada se envía."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QFrame, QWidget  # noqa: E402

from tests.test_entity_hub_collab import PortalBase  # noqa: E402

APP = QApplication.instance() or QApplication([])


class PortalViewTest(PortalBase):
    def setUp(self):
        super().setUp()
        self.marta = self.coach("Marta", "Alevín A", "marta@example.com")
        self.luis = self.coach("Luis", "Infantil B", "luis@example.com")

    def uploaded_to(self, email):
        return {self.drive.files[k]["props"]["pf_asset"] for k in self.drive.visible_to(email)}

    def test_preview_is_what_gets_uploaded(self):
        import collab_portal as CP
        v = CP.view(self.hub, self.ref)
        before = {p["name"]: set(CP.as_person(v, p["id"]).items) for p in CP.people(v)}
        self.assertTrue(before["Marta"])
        self.assertNotEqual(before["Marta"], before["Luis"])           # dos entrenadores no ven lo del otro
        self.publish()
        self.assertEqual(self.uploaded_to("marta@example.com"), before["Marta"])
        self.assertEqual(self.uploaded_to("luis@example.com"), before["Luis"])
        self.assertTrue(CP.view(self.hub, self.ref)["published"])

    def test_roles_say_what_and_why(self):
        import collab_portal as CP
        v = CP.view(self.hub, self.ref)
        g = CP.as_person(v, self.marta["id"])
        self.assertEqual(sum(n for _w, n, _i in g.see), len(g.items))
        self.assertEqual(sorted(i for _w, _n, ids in g.see for i in ids), sorted(g.items))
        self.assertIn("foto", CP.count_text(v, g.items))
        self.assertTrue(any(why == "fuera de su alcance" for _w, _n, why in g.not_see))
        self.assertTrue(any("Se crean" in c for c in v["changes"]))
        self.assertIsNone(CP.as_person(v, "nadie"))

    def test_screen_publishes_only_when_pressed_and_confirmed(self):
        import collab_portal_ui as CPU
        asks = []
        w = CPU.PortalView(self.hub, self.ref, drive_factory=lambda: self.drive)
        w.sync = True
        self.assertEqual(self.drive.log, [])                           # abrirla no toca Drive
        w._ask = lambda t, text: (asks.append(text), False)[1]
        w.publish()
        self.assertEqual(self.drive.log, [])                           # sin confirmar, nada
        self.assertIn("Google enviará un correo", asks[0])
        w._ask = lambda *_a: True
        w.publish()
        self.assertTrue(self.uploaded_to("marta@example.com"))
        self.assertIn("Publicado", w.last_note)

    def test_nothing_is_cut_at_1440_and_1600(self):
        """Ningún botón más estrecho que su texto, los papeles sin desplazarse a un lado y «Verá» se despliega."""
        import collab_portal_ui as CPU
        from PySide6.QtWidgets import QLabel, QPushButton, QScrollBar
        self.coach("Ana", "Infantil B", "ana@example.com")
        self.hub.add_member(self.ref, "Dirección", "direction", areas=["*"], email="dir@example.com")
        for width in (1440 - 76 - 248, 1600 - 76 - 248):        # sin el carril ni la columna de LIBRARY
            w = CPU.PortalView(self.hub, self.ref, drive_factory=lambda: self.drive)
            w.resize(width, 820)
            w.show()
            APP.processEvents()
            for b in w.findChildren(QPushButton):
                if b.isVisible() and b.text():
                    need = max(b.fontMetrics().horizontalAdvance(x) for x in b.text().split("\n"))
                    self.assertGreaterEqual(b.width(), need, f"{width}: «{b.text()}»")
            for lb in w.findChildren(QLabel):                    # los nombres de los papeles, enteros
                if lb.objectName() == "ptName":
                    self.assertTrue(lb.wordWrap() or lb.width() >= lb.fontMetrics().horizontalAdvance(lb.text()))
            hs = [s for s in w.findChildren(QScrollBar) if s.orientation() == Qt.Horizontal and s.isVisible()]
            self.assertEqual(hs, [], width)
            cols = [c for c in w.findChildren(QFrame) if c.objectName() == "ptCol"]
            self.assertGreaterEqual(len(cols), 3)
            for c in cols:                                       # todo el papel a la vista: bajan de línea
                self.assertLessEqual(c.geometry().right(), w.roles_body.width())
            row = next(x for x in w.findChildren(QWidget) if hasattr(x, "lst"))
            self.assertIn("fotos", row.btn.text())
            row.btn.click()
            self.assertTrue(row.lst.isVisible())
            w.close()

    def test_see_as(self):
        import collab_portal_ui as CPU
        w = CPU.PortalView(self.hub, self.ref, drive_factory=lambda: self.drive)
        names = [a.text() for a in w.as_menu.actions()]
        self.assertTrue(any(n.startswith("Marta") for n in names))
        w.see_as(self.marta["id"])
        texts = " ".join(lb.text() for lb in w.findChildren(type(w.status_lb)))
        self.assertIn("Ver como Marta", texts)


if __name__ == "__main__":
    unittest.main()
