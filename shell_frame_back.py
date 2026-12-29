"""«Volver a Motion» en el marco nuevo: el viaje de ida y vuelta pendiente (`shell_open.trip`), al lado del nombre de lo abierto (Qt).

Sale en cualquier módulo, espacio o Library mientras se esté en el sitio al que llevó el viaje, y Tab no lo esconde. Si el módulo ya enseña su propia
banda (la revisión de Events en STUDIO y EDITS, Joyería en FORMS, el desplegado en VECTOR), manda ella: nunca hay dos.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer

import settings_link as SL
import shell_buttons as B
import shell_open as SO
import shell_shortcuts as K

tr = SL.tr


def _own_band(shell, env: str) -> bool:
    """¿Lo dice ya el módulo con su propia banda?"""
    view = K._view(shell, env)
    if view is None:
        return False
    w = getattr(view, "banner_wrap", None) or getattr(view, "banner", None)                # EDITS, STUDIO
    if w is not None and hasattr(w, "isHidden") and not w.isHidden():
        return True
    note = getattr(view, "vx_back", None)                  # VECTOR, desde FORMS
    if note is not None and note.pending():
        return True
    if hasattr(view, "findChildren"):
        from trip_band import TripBand
        return any(b.showing() for b in view.findChildren(TripBand))
    return False


def pending(shell) -> tuple[str, str]:
    """(de dónde se vino, «Volver a …»); ("", "") si no hay que ofrecerlo."""
    trips = SO._trips(shell)
    if not trips or not K.at_work(shell):
        return "", ""
    x, here = trips[-1], SO.current(shell)
    if here != x["destino"]:
        if x.get("seen") and here == x["desde"] and not callable(x["cb"]):
            trips.pop()                                    # ya ha vuelto por su cuenta: el viaje se acabó
            return pending(shell)
        return "", ""
    x["seen"] = True
    if _own_band(shell, here):
        return "", ""
    band = getattr(x["cb"], "band", None) or {}
    label = tr(band["back"]) if band.get("back") else x["label"] if callable(x["cb"]) else tr("Volver a {m}").format(m=K.target_name(x["desde"]))
    return x["desde"], label


def button(frame) -> B.FrameButton:
    b = B.FrameButton(icon="volver", name=tr("Volver"), weight=600)
    b.hide()
    b.clicked.connect(lambda: go(frame))
    return b


def go(frame) -> None:
    """Guarda lo abierto y vuelve. Si no se ha podido guardar, se pregunta antes."""
    shell = frame.shell
    ctl = getattr(shell, "shortcuts", None)
    if not pending(shell)[1] or (ctl is not None and not ctl._safe()):
        return
    QTimer.singleShot(0, shell, lambda: (SO.go_back(shell, True), frame._soon.start()))


def sync(frame) -> None:
    desde, label = pending(frame.shell)
    b = frame.b_back
    if (desde, label) != b.property("mcBack"):
        b.setProperty("mcBack", (desde, label))
        b.setToolTip(label + "\n" + tr("Lo que has hecho aquí se guarda solo") if label else "")
        b.setAccessibleName(label or tr("Volver"))
    b.setVisible(bool(label))


def fit(frame, narrow: bool) -> int:
    """Su texto según el sitio. Devuelve lo que ocupa, con el aire de al lado."""
    b = frame.b_back
    label = (b.property("mcBack") or ("", ""))[1]
    if b.isHidden() or not label:
        return 0
    b.set_text(tr("Volver") if narrow or len(label) > 34 else label)
    return b.sizeHint().width() + frame.left.layout().spacing()
