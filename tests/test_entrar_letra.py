"""El botón lleno de «Entra en PhootFlow» se lee: sus letras no son del mismo color que su fondo (salían blancas sobre blanco)."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget  # noqa: E402

import shell_buttons as B  # noqa: E402
import theme as T  # noqa: E402
import usuario_cuenta_ui as UC  # noqa: E402


class Letra(unittest.TestCase):
    def test_reads_on_any_fill(self):
        app = QApplication.instance() or QApplication([])
        for tone in ("", T.WHITE, T.OK):
            w = QWidget()
            w.setProperty("inTone", tone)
            c = UC.Choice("Ya tengo cuenta", "Entrar", True)
            QVBoxLayout(w).addWidget(c)
            w.show()
            app.processEvents()
            for lb in c.findChildren(QLabel):
                ink = QColor(lb.styleSheet().split(":")[1].strip(" ;")).name()
                if tone:
                    self.assertGreaterEqual(B.contrast(ink, tone), 4.5, tone)
                else:
                    self.assertEqual(ink, T.WHITE.lower())
            w.close()


if __name__ == "__main__":
    unittest.main()
