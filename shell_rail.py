"""Carril de módulos del Shell (diseño común aprobado, al estilo de la suite Affinity): a la izquierda, de arriba
abajo, la P de PhootFlow, los siete módulos con su logo (brand_icons, familia C), Library, Academy, Ajustes, una línea
y Exportar.

Solo interfaz: el Shell decide qué hace cada botón (`add_module` devuelve el botón para su QButtonGroup)."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QToolButton, QVBoxLayout, QWidget

import brand_icons as BI

WIDTH = 76

QSS = """
QFrame#moduleRail { background: #05070F; border-right: 1px solid #141927; }
QToolButton#railBtn { min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 0; border-radius: 10px; background: transparent; color: #8A90A2; font-size: 10.5px; font-weight: 600; }
QToolButton#railBtn:hover { background: #121622; color: #D9DCE6; }
QToolButton#railBtn:checked { background: #1A1F2D; color: #FFFFFF; }
QToolButton#railBtn[locked="true"] { color: #5A6275; }
QToolButton#railAcademy, QToolButton#railLibrary { min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 1px solid #2A3144; border-radius: 10px; background: #0D1018; color: #D9DCE6; font-size: 10.5px;
    font-weight: 600; }
QToolButton#railAcademy:hover, QToolButton#railLibrary:hover { border-color: #3A4258; color: #FFFFFF; }
QToolButton#railLibrary[active="true"] { background: #1A1F2D; border-color: #34405A; color: #FFFFFF; }
QToolButton#railSettings { min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 1px solid #2A3144; border-radius: 10px; background: #0D1018; color: #D9DCE6; font-size: 10.5px;
    font-weight: 600; }
QToolButton#railSettings:hover { border-color: #3A4258; color: #FFFFFF; }
QToolButton#railSettings[active="true"] { background: #1A1F2D; border: 1px solid #F50D8A; color: #FFFFFF; }
QToolButton#railExport { min-width: 64px; max-width: 64px; min-height: 58px; max-height: 58px; padding: 0;
    border: 0; border-radius: 10px; color: #FFFFFF; font-size: 10.5px; font-weight: 600;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #F50D8A, stop:1 #7B2FF7); }
QToolButton#railExport:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF2C9C, stop:1 #8E49FF); }
QToolButton#railExport:disabled { background: #1A1F2D; color: #5A6275; }
QFrame#railLine { background: #1F2534; max-height: 1px; min-height: 1px; }
"""


def _rail_button(text: str, tip: str, name: str = "railBtn") -> QToolButton:
    b = QToolButton()
    b.setObjectName(name)
    b.setText(text)
    b.setToolTip(tip)
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    b.setIconSize(QSize(24, 24))
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)
    return b


class ModuleRail(QFrame):
    """El carril. Señales: `library`, `academy`, `settings` y `export_clicked` (lo que hacen lo decide el Shell)."""

    library = Signal()
    academy = Signal()
    settings = Signal()
    export_clicked = Signal()

    def __init__(self, mark_path: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("moduleRail")
        self.setFixedWidth(WIDTH)
        self.setStyleSheet(QSS)
        self.v = v = QVBoxLayout(self)
        v.setContentsMargins(6, 10, 6, 10)
        v.setSpacing(4)
        self.mark = QLabel()
        self.mark.setAlignment(Qt.AlignCenter)
        self.mark.setToolTip("PhootFlow")
        if mark_path:
            pm = QPixmap(mark_path)
            if not pm.isNull():
                dpr = self.devicePixelRatioF() or 1.0
                pm = pm.scaled(int(32 * dpr), int(32 * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                pm.setDevicePixelRatio(dpr)
                self.mark.setPixmap(pm)
        v.addWidget(self.mark, 0, Qt.AlignHCenter)
        v.addSpacing(10)
        self._mods = QVBoxLayout()
        self._mods.setSpacing(4)
        v.addLayout(self._mods)
        v.addStretch(1)
        self.b_library = _rail_button("Library", "Library: todos tus recursos de PhootFlow (fotos, diseños, vectores, "
                                      "marcas…) en un solo catálogo", "railLibrary")
        self.b_library.clicked.connect(self.library)
        v.addWidget(self.b_library, 0, Qt.AlignHCenter)
        self.b_academy = _rail_button("Academy", "Aprende una técnica y hazla en PhootFlow: tutoriales y guías",
                                      "railAcademy")
        self.b_academy.clicked.connect(self.academy)
        v.addWidget(self.b_academy, 0, Qt.AlignHCenter)
        self.b_settings = _rail_button("Ajustes", "Ajustes de PhootFlow: al abrir, tableta, nube, privacidad, IA… "
                                       "(Ctrl+,)", "railSettings")
        self.b_settings.clicked.connect(self.settings)
        v.addWidget(self.b_settings, 0, Qt.AlignHCenter)
        line = QFrame()
        line.setObjectName("railLine")
        line.setFixedWidth(40)
        v.addSpacing(2)
        v.addWidget(line, 0, Qt.AlignHCenter)
        v.addSpacing(2)
        self.b_export = _rail_button("Exportar", "Exportar lo que estás viendo", "railExport")
        self.b_export.clicked.connect(self.export_clicked)
        v.addWidget(self.b_export, 0, Qt.AlignHCenter)
        self.buttons: dict[str, QToolButton] = {}

    def set_library_icon(self, icon) -> None:
        self.b_library.setIcon(icon)

    def set_library_active(self, on: bool) -> None:
        """Library a la vista (pantalla en el Shell): su botón marcado."""
        self.b_library.setProperty("active", bool(on))
        self.b_library.style().unpolish(self.b_library)
        self.b_library.style().polish(self.b_library)

    def set_settings_icon(self, icon) -> None:
        self.b_settings.setIcon(icon)

    def set_settings_active(self, on: bool) -> None:
        """Ajustes a la vista (pantalla en el Shell): su botón marcado con el borde magenta."""
        self.b_settings.setProperty("active", bool(on))
        self.b_settings.setChecked(False)
        self.b_settings.style().unpolish(self.b_settings)
        self.b_settings.style().polish(self.b_settings)
        self.b_settings.setIcon(self._settings_icons[bool(on)] if hasattr(self, "_settings_icons") else
                                self.b_settings.icon())

    def set_settings_icons(self, off, on) -> None:
        """Iconos del engranaje: normal y con la pantalla abierta (magenta)."""
        self._settings_icons = {False: off, True: on}
        self.b_settings.setIcon(off)

    def set_academy_icon(self, icon) -> None:
        self.b_academy.setIcon(icon)

    def set_export_icon(self, icon) -> None:
        self.b_export.setIcon(icon)

    def add_module(self, key: str, text: str, tip: str) -> QToolButton:
        """Botón de un módulo con su logo (atenuado mientras no está elegido)."""
        b = _rail_button(text, tip)
        b.setCheckable(True)
        b.setProperty("module", key)
        if key in BI.MODULES:
            b.setIcon(BI.qicon(key, 24, dim_off=True))
        self._mods.addWidget(b, 0, Qt.AlignHCenter)
        self.buttons[key] = b
        return b
