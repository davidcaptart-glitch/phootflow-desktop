"""«Volver a Motion» en el marco nuevo: el viaje de ida y vuelta pendiente (`shell_open.trip`), al lado del nombre de lo abierto (Qt).

Sale en cualquier módulo, espacio o Library mientras se esté en el sitio al que llevó el viaje, y Tab no lo esconde. Las bandas de STUDIO y de VECTOR que
solo servían para volver no salen con el marco: su texto va en una nota (`note`), que se cierra. Las que piden decidir algo (la revisión de Events en STUDIO
y EDITS, Joyería en FORMS) siguen siendo del módulo y mandan ellas: nunca hay dos.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy

import settings_link as SL
import shell_buttons as B
import shell_open as SO
import shell_shortcuts as K
import theme as T

tr = SL.tr


def framed(shell) -> bool:
    """¿Está puesto el marco? Entonces la vuelta la enseña él."""
    return bool(getattr(getattr(shell, "frame_c", None), "on", False))


def _own_band(shell, env: str) -> bool:
    """¿Lo dice ya el módulo con su propia banda?"""
    view = K._view(shell, env)
    if view is None:
        return False
    w = getattr(view, "banner_wrap", None) or getattr(view, "banner", None)                # EDITS, STUDIO
    if w is not None and hasattr(w, "isHidden") and not w.isHidden():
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


def words(shell) -> str:
    """Lo que decía la banda del módulo, además de volver."""
    env = SO.current(shell)
    view = K._view(shell, env)
    note = getattr(view, "vx_back", None)                  # el desplegado que llega de FORMS
    if note is not None and note.pending():
        return note.words()
    return tr("Tus ajustes se guardan solos.") if env == "studio" else ""


def _bands(shell, on: bool) -> None:
    """Las bandas que solo servían para volver: fuera con el marco, y otra vez al quitarlo."""
    made = getattr(shell, "made", None)                    # sin abrir ninguno
    if made is None:
        return
    st, note = made("studio"), getattr(made("vector"), "vx_back", None)
    if st is not None and hasattr(st, "_sync_trip") and (not on or getattr(st, "_trip_mode", False)):
        st._sync_trip()
    if note is not None and (not on or not note.isHidden()):
        note.sync()


def build(frame) -> None:
    """La nota: un grupo más del marco, arriba y centrada, con su aspa."""
    from shell_frame import Group
    g = frame.back_note = Group(frame.root, tr("Aviso"))
    h = QHBoxLayout(g)
    h.setContentsMargins(14, 0, 6, 0)
    h.setSpacing(6)
    g.text = QLabel()
    g.text.setTextFormat(Qt.PlainText)
    g.text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    g.shut = B.FrameButton(icon="cerrar", tip=tr("Cerrar la nota"))
    g.shut.clicked.connect(lambda: _shut(frame))
    h.addWidget(g.text, 1)
    h.addWidget(g.shut)


def drop(frame) -> None:
    g, frame.back_note = frame.back_note, None
    g.hide()
    g.shade.deleteLater()
    g.deleteLater()
    _bands(frame.shell, False)


def _shut(frame) -> None:
    trips = SO._trips(frame.shell)
    if trips:
        trips[-1]["quiet"] = True
    sync(frame)


def place_note(frame) -> None:
    """Bajo los grupos de arriba, en el centro de lo que se ve; si no cabe entera, se corta y se lee al pasar por encima."""
    g = frame.back_note
    text = g.property("mcText") or ""
    x0, x1 = frame.d_left(frame.bar.isVisible()), frame.root.width() - 16
    deck = next((d for d in _decks(frame.shell) if d.showing() and d.at), None)
    if deck is not None and deck.panel.isVisible():
        r = deck.panel.rect().translated(deck.panel.mapTo(frame.root, deck.panel.rect().topLeft()))
        x0, x1 = (r.right() + 13, x1) if r.center().x() < (x0 + x1) // 2 else (x0, r.left() - 12)
    m = g.text.fontMetrics()
    w = min(m.horizontalAdvance(text) + 32 + g.shut.sizeHint().width(), max(120, x1 - x0))
    g.text.setText(m.elidedText(text, Qt.ElideRight, w - 30 - g.shut.sizeHint().width()))
    g.setGeometry(x0 + max(0, x1 - x0 - w) // 2, frame.top, w, frame.d["group"])
    g.setVisible(bool(text) and not frame.tucked)
    g.raise_()


def band_css(fill: str) -> str:
    """La banda propia de un módulo, con la letra del marco y su color: el magenta es de Exportar."""
    text = T.ui_css(T.UI_TEXT)
    return f"""QFrame#banner {{ background: transparent; border: 0; }}
QFrame#banner QLabel, QFrame#banner QPushButton {{ {text} font-size: 14px; }}
QFrame#banner QLabel {{ color: {T.TEXT_STRONG}; }}
QFrame#banner QPushButton {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; padding: 0 12px; min-height: 30px; }}
QFrame#banner QPushButton#primary {{ background: {fill}; border-color: {fill}; color: {B.on_fill(fill)}; font-weight: 700; }}"""


def place_band(note, text, top: int, x0: int, x1: int, high: int) -> None:
    """La banda propia de un módulo («Editando … para Events»): centrada entre lo que haya a los lados, nunca debajo de un panel.
    Si no cabe entera, se queda en lo que va en negrita (lo demás, al pasar por encima); sus botones se ven siempre."""
    whole = text.property("mcWhole") or ""
    if text.text() not in (whole, text.property("mcShort")):
        whole = text.text()
        text.setProperty("mcWhole", whole)
        text.setProperty("mcShort", whole.split("</b>")[0] + "</b>" if "</b>" in whole else whole)
    text.setText(whole)
    text.setToolTip("")
    mid, y1 = (x0 + x1) // 2, top + high
    for g in note.parentWidget().findChildren(type(note), options=Qt.FindDirectChildrenOnly):
        r = g.geometry()
        if g is note or g.isHidden() or r.bottom() < top or r.top() > y1:
            continue
        if r.center().x() > mid:
            x1 = min(x1, r.left() - 8)
        else:
            x0 = max(x0, r.right() + 9)
    text.parentWidget().layout().activate()
    note.layout().activate()
    if note.sizeHint().width() > x1 - x0:
        text.setText(text.property("mcShort"))
        text.setToolTip(whole)
        text.parentWidget().layout().activate()
        note.layout().activate()
    z = note.sizeHint()
    w = min(z.width(), x1 - x0)
    note.setGeometry(x0 + (x1 - x0 - w) // 2, top, w, max(z.height(), high))


def _decks(shell):
    import shell_frame_tasks as FT
    return FT.decks(shell)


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
    _bands(frame.shell, True)
    desde, label = pending(frame.shell)
    b, g = frame.b_back, frame.back_note
    text = words(frame.shell) if label and not SO._trips(frame.shell)[-1].get("quiet") else ""
    if text != g.property("mcText"):
        g.setProperty("mcText", text)
        g.setAccessibleName(text or tr("Aviso"))
        g.text.setToolTip(text)
    if not text:
        g.hide()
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


def shorten(frame, left: int) -> bool:
    """Si por el texto largo no cabe arriba el selector del módulo (`left` = lo que ocupa el grupo), se queda en «Volver»."""
    import shell_frame_tasks as FT
    b, d = frame.b_back, FT.here(frame)
    if b.isHidden() or b.text() == tr("Volver") or d is None or d.sel is None or not d.has_sel():
        return False
    need, room = d.sel.layout().sizeHint().width(), frame.right.x() - left - 41
    was = b.sizeHint().width()
    if need <= room:
        return False
    long = b.text()
    b.set_text(tr("Volver"))
    if need <= room + was - b.sizeHint().width():
        return True
    b.set_text(long)                                       # ni así: el selector baja encima de las tareas, como siempre
    return False
