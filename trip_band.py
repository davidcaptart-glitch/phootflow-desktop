"""La banda de un viaje de ida y vuelta: encima del módulo al que se ha ido, de dónde viene lo abierto y los dos botones para volver (Qt).

Quien manda el viaje (`Shell.open_in(…, volver=fn)`) pone en su función `fn.band = {"space": "jewelry", "title", "note", "back": "Volver a Joyería"}`. El módulo
pone la banda arriba (con `"env": "vector"` en vez de `space`, el logo de un módulo; con `"one": True`, un solo botón: no hay nada que llevar de vuelta) (`TripBand("forms", shell)`) y ella sola se enseña mientras el viaje pendiente sea hacia él.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy

import settings_link as SL
import shell_open as SO
import workspaces.view_kit as VK

tr = SL.tr


class TripBand(QFrame):
    def __init__(self, env: str, shell, before=None):
        """`before()` = lo que hay que guardar antes de volver; si devuelve False, no se vuelve."""
        super().__init__()
        self.env, self.shell, self.before = env, shell, before
        self.setObjectName("wsBand")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(12, 5, 12, 5)
        self.lay.setSpacing(8)
        self.logo, self.title, self.note = QLabel(), QLabel(), QLabel()
        self.title.setObjectName("h1")
        self.note.setObjectName("muted")
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)      # si no cabe, se corta: nunca ensancha la ventana
        self.b_no = VK.button(tr("Volver sin cambios"), "ghost")
        self.b_yes = VK.button("", "primary")
        self.b_no.clicked.connect(lambda: self.go(False))
        self.b_yes.clicked.connect(lambda: self.go(True))
        for w in (self.logo, self.title):
            self.lay.addWidget(w)
        self.lay.addWidget(self.note, 1)
        self.lay.addWidget(self.b_no)
        self.lay.addWidget(self.b_yes)
        self.hide()

    def look(self) -> None:
        """Se enseña si el viaje pendiente es hacia este módulo."""
        t = SO.trip(self.shell) if self.shell is not None and hasattr(self.shell, "__dict__") else None
        b = t.get("band") if t and t["destino"] == self.env else None
        if b:
            if b.get("env"):
                import brand_icons as BI
                self.logo.setPixmap(BI.pixmap(b["env"], 22))
            else:
                import shell_spaces as SS
                self.logo.setPixmap(SS.badge(VK._ws(b["space"]), 22))
            self.b_no.setVisible(not b.get("one"))
            self.title.setText(b["title"])
            self.note.setText(tr(b["note"]))
            self.note.setToolTip(tr(b["note"]))
            self.b_yes.setText("‹ " + tr(b["back"]))
        self.setVisible(bool(b))

    def showing(self) -> bool:
        return not self.isHidden()

    def go(self, use: bool) -> None:
        if use and self.before and self.before() is False:
            return
        QTimer.singleShot(0, self.shell, lambda: (SO.go_back(self.shell, use), self.look()))
