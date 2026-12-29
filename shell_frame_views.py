"""El marco nuevo en las vistas de varios paneles y en las ventanas sueltas (D-493, trozo 3; docs/marco_c.md).

Solo viste lo que ya hay (`shell_panes.PaneFrame`, `shell_detach.FloatWindow`): sus cabeceras de siempre se esconden y encima va un grupo del
marco, con las mismas funciones detrás. Al apagarlo, vuelve lo de siempre."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

import settings_link as SL
import shell_buttons as B
import theme as T

tr = SL.tr
EDGE = 3                 # el borde de lo enfocado
GAP = 4                  # entre paneles


def frame_of(shell):
    """El marco nuevo, si está encendido."""
    fc = getattr(shell, "frame_c", None)
    return fc if fc is not None and fc.on else None


def _color(fc, env: str) -> str:
    """El de su módulo en su entorno; Library no tiene color (NORMAS_C)."""
    import shell_bars as SB
    return B.color_of(env, fc.shade(env)) if env in SB.NAMES else T.TEXT_STRONG


def _text(fc, env: str) -> str:
    """Lo que tiene abierto, con el mismo nombre que arriba."""
    import shell_bars as SB
    import shell_panes as SP
    return (fc.doc(env) if env in SB.NAMES else SP.doc_text(fc.shell, env)) if env else ""


def _pixmap(fc, env: str, size: int):
    import brand_icons as BI
    import shell_panes as SP
    return BI.pixmap(env, size, env=fc.shade(env)) if env in BI.GRADIENT else SP._pixmap(env, size)


def _group(parent, name: str):
    from shell_frame import Group
    g = Group(parent, name)
    h = QHBoxLayout(g)
    h.setContentsMargins(3, 3, 3, 3)
    h.setSpacing(2)
    return g, h


def _hide(bar: QWidget) -> list:
    """Lo de siempre, escondido pero vivo; devuelve qué estaba a la vista."""
    out = []
    lay = bar.layout()
    for i in range(lay.count()):
        w = lay.itemAt(i).widget()
        if w is not None:
            out.append((w, not w.isHidden()))
            w.hide()
    return out


def _repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


def _name(b: B.FrameButton, icon, text: str) -> None:
    key = (icon.cacheKey() if hasattr(icon, "cacheKey") else icon, text)
    if b.property("mcKey") != key:
        b.setProperty("mcKey", key)
        b.set_icon(icon)
        b.set_text(text)


def edge(w) -> None:
    """El borde de lo enfocado, desde su `paintEvent`."""
    if w.edge:
        from PySide6.QtGui import QColor, QPainter
        p = QPainter(w)
        r, c = w.rect(), QColor(w.edge)
        for x in ((0, 0, r.width(), EDGE), (0, r.height() - EDGE, r.width(), EDGE), (0, 0, EDGE, r.height()), (r.width() - EDGE, 0, EDGE, r.height())):
            p.fillRect(*x, c)
        p.end()


# ---------------------------------------------------------------- un panel
def pane(fc, p) -> None:
    import shell_panes as SP
    head = p.head
    d = getattr(p, "mc", None)
    if d is None:
        d = p.mc = {"old": _hide(head), "margins": head.layout().contentsMargins(), "h": head.height()}
        g, h = _group(head, tr("Qué hay en este panel"))
        b = d["btn"] = B.FrameButton("", "", tr("Poner otro módulo en este panel"), arrow=True, weight=600)
        b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        b.setMinimumWidth(70)
        b.clicked.connect(lambda: _menu(p))
        h.addWidget(b)
        d["focus"] = QLabel(tr("enfocado"))
        h.addWidget(d["focus"])
        d["group"] = g
        head.layout().setContentsMargins(6, 0, 6, 0)
        head.layout().addWidget(g)
        head.layout().addStretch(1)
        d["stretch"] = head.layout().itemAt(head.layout().count() - 1)
        head.setObjectName("mcHead")
        _repolish(head)
        p.layout().setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        g.show()
    for w, _on in d["old"]:
        w.hide()
    b, on = d["btn"], bool(p.property("active"))
    b.set_mode(fc.mode or "mouse")
    d["group"].setFixedHeight(fc.d["btn"] + 6)
    head.setFixedHeight(fc.d["btn"] + 14)
    text = _text(fc, p.env) or (SP.NAMES[p.env] if p.env else tr("Panel {n}").format(n=p.index + 1))
    _name(b, _pixmap(fc, p.env, 22) if p.env else "", text)
    b.setAccessibleName(", ".join(x for x in (text, SP.NAMES.get(p.env, ""), tr("enfocado") if on else "") if x))
    c = _color(fc, p.env)
    if d.get("color") != c:
        d["color"] = c
        d["focus"].setStyleSheet(f"QLabel {{ color: {c}; padding: 0 9px 0 2px; font-size: 13px; {T.ui_css(T.UI_TEXT)} }}")
    d["focus"].setVisible(on and bool(p.env))
    if p.edge != (c if on else ""):
        p.edge = c if on else ""
        p.update()


def _menu(p) -> None:
    b = p.mc["btn"]
    b.set_on(True)
    try:
        p.menu.exec(b.mapToGlobal(QPoint(0, b.height() + 6)))
    finally:
        try:
            b.set_on(False)
        except RuntimeError:                    # elegir otro módulo puede haber rehecho los paneles
            pass


def _undress(w, bar: QWidget) -> None:
    d, w.mc = w.mc, None
    for g in d["groups"] if "groups" in d else (d["group"],):
        bar.layout().removeWidget(g)
        g.hide()
        g.shade.deleteLater()
        g.deleteLater()
    bar.layout().removeItem(d["stretch"])
    bar.layout().setContentsMargins(d["margins"])
    bar.setFixedHeight(d["h"])
    for x, on in d["old"]:
        x.setVisible(on)
    w.edge = ""
    w.update()


def unpane(p) -> None:
    if getattr(p, "mc", None) is None:
        return
    _undress(p, p.head)
    p.head.setObjectName("paneHead")
    _repolish(p.head)
    p.layout().setContentsMargins(1, 1, 1, 1)
    p.refresh()
    p.set_active(bool(p.property("active")))


# ---------------------------------------------------------------- una ventana suelta
def window(fc, win) -> None:
    import shell_panes as SP
    bar = win.bar
    d = getattr(win, "mc", None)
    if d is None:
        d = win.mc = {"old": _hide(bar), "margins": bar.layout().contentsMargins(), "h": bar.height()}
        g, h = _group(bar, tr("Lo que tiene esta ventana"))
        b = d["btn"] = B.FrameButton("", "", weight=600)
        b.setFocusPolicy(Qt.NoFocus)
        b.setAttribute(Qt.WA_TransparentForMouseEvents)          # no hace nada: por aquí también se arrastra la ventana
        b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        b.setMinimumWidth(70)
        h.addWidget(b)
        g.setToolTip(tr("Ctrl+K · los atajos de siempre"))
        r, h = _group(bar, tr("Ventana"))
        d["words"] = [b]
        for text, icon, name, tip, fn in ((tr("Devolver a la principal"), "deshacer", "", tr("La vista vuelve a la ventana de PhootFlow"), win.close),
                                          ("–", "", tr("Minimizar"), tr("Minimizar"), win.showMinimized),
                                          ("▢", "", tr("Maximizar"), tr("Maximizar"), bar._toggle),
                                          ("", "cerrar", tr("Cerrar"), tr("Cerrar (vuelve a la principal)"), win.close)):
            w = B.FrameButton(text, icon, tip, name=name)
            w.clicked.connect(lambda _=False, fn=fn: fn())
            h.addWidget(w)
            d["words"].append(w)
        d["groups"] = (g, r)
        bar.layout().setContentsMargins(8, 0, 8, 0)
        bar.layout().addWidget(g)
        bar.layout().addStretch(1)
        d["stretch"] = bar.layout().itemAt(bar.layout().count() - 1)
        bar.layout().addWidget(r)
        bar.setObjectName("mcHead")
        _repolish(bar)
        win.layout().setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        g.show()
        r.show()
    for w, _on in d["old"]:
        w.hide()
    for g in d["groups"]:
        g.setFixedHeight(fc.d["group"])
    for w in d["words"]:
        w.set_mode(fc.mode or "mouse")
    d["words"][1].set_compact(win.width() < 700)
    bar.setFixedHeight(fc.d["band"])
    text = _text(fc, win.env) or SP.NAMES.get(win.env, win.env)
    _name(d["btn"], _pixmap(fc, win.env, 24), text)
    d["groups"][0].setAccessibleName(f"{text}, {SP.NAMES.get(win.env, '')}")
    c = _color(fc, win.env) if win.isActiveWindow() else ""
    if win.edge != c:
        win.edge = c
        win.update()


def unwindow(win) -> None:
    if getattr(win, "mc", None) is None:
        return
    _undress(win, win.bar)
    win.bar.setObjectName("floatBar")
    _repolish(win.bar)
    win.layout().setContentsMargins(0, 0, 0, 0)
    win.refresh()


# ---------------------------------------------------------------- la mascota y sus preguntas
def mascot(fc) -> None:
    """Su tamaño y su sitio, y la nube con la letra del marco. Dónde no estorba lo decide ella, como siempre."""
    a = getattr(fc.shell, "assistant", None)
    if a is None or not hasattr(a, "fit"):
        return
    import assistant_ui as AU
    a.perch(AU.PERCH_NARROW if fc.root.width() < 1500 else AU.PERCH, (30, fc.low + 6))
    b = a.bubble
    if b.property("mcOwn") is None:
        b.setProperty("mcOwn", True)
        b.setMaximumWidth(320)
        text = T.ui_css(T.UI_TEXT)
        b.setStyleSheet(f"QLabel, QPushButton {{ {text} }}\nQLabel#asName {{ color: {T.TEXT_SOFT}; font-size: 13px; }}\n"
                        f"QLabel#asText {{ font-size: 15px; }}\nQPushButton#asBtn {{ min-height: 26px; font-size: 14px; }}")


def unmascot(shell) -> None:
    import assistant_ui as AU
    a = getattr(shell, "assistant", None)
    if a is None or not hasattr(a, "fit"):
        return
    a.unperch()
    import assistant_prefs as AP
    a.fit(round(AU.SIZE * AP.size_factor(shell.s)), (24, 34))
    a._set_small(False)
    a._place()
    if a.bubble.property("mcOwn") is not None:
        a.bubble.setProperty("mcOwn", None)
        a.bubble.setMaximumWidth(300)
        a.bubble.setStyleSheet("")


def approval(fc, dlg) -> None:
    """Lo que hay que aprobar sale abajo a la derecha, encima de los grupos (y de la mascota, si está), sin salirse de la pantalla."""
    dlg.setMinimumWidth(min(460, fc.root.width() - 32))
    dlg.adjustSize()
    a = getattr(fc.shell, "assistant", None)
    up = fc.low + 8 + (a.height() if a is not None and a.isVisible() and not a.small else 0)
    at = fc.root.mapToGlobal(QPoint(fc.root.width() - dlg.width() - 16, fc.root.height() - up - dlg.height() - 32))    # 32: la barra de título
    dlg.move(at.x(), max(fc.root.mapToGlobal(QPoint(0, 8)).y(), at.y()))


# ---------------------------------------------------------------- todas
def _all(shell) -> tuple:
    host, d = getattr(getattr(shell, "panes", None), "host", None), getattr(shell, "detach", None)
    return host, list(getattr(host, "frames", [])), list(d.wins.values()) if d is not None else []


def splitters(host) -> list:
    return [] if getattr(host, "split", None) is None else [host.split, *(getattr(host, "_rows", None) or [])]


def sync(fc) -> None:
    host, panes, wins = _all(fc.shell)
    for p in panes:
        pane(fc, p)
    for w in wins:
        window(fc, w)
    for s in splitters(host):
        try:
            if s.property("mcGap") is None:
                s.setProperty("mcGap", s.handleWidth())
                s.setHandleWidth(GAP)
        except RuntimeError:                    # el de una rejilla que ya no está
            pass


def drop(shell) -> None:
    host, panes, wins = _all(shell)
    for p in panes:
        unpane(p)
    for w in wins:
        unwindow(w)
    for s in splitters(host):
        try:
            if s.property("mcGap") is not None:
                s.setHandleWidth(s.property("mcGap"))
                s.setProperty("mcGap", None)
        except RuntimeError:
            pass


def groups(shell) -> list:
    """Los de los paneles, para F6."""
    return [p.mc["group"] for p in _all(shell)[1] if getattr(p, "mc", None) is not None]
