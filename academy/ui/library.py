"""ACADEMY: ventana de la biblioteca (Qt). Entrega B2 de `docs/academy_arquitectura.md`.

Ventana aparte y no modal: el proyecto abierto sigue detrás, intacto. Tres secciones (Descubrir, Tutoriales y
Mi aprendizaje) a la izquierda, la lista en el centro y la ficha del tutorial a la derecha.

Los vídeos se abren en el navegador (no hay reproductor dentro, §7). De los textos que vienen de fuera, solo se
siguen enlaces http(s) y siempre con un clic de la persona.
"""
from __future__ import annotations

import html
import os

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

import actions as A
import actions.bind as AB
import icons as I
import shell_inside_old as OLD
import theme as T
import ui as UI
from academy import model as M
from academy import sources as SRC
from academy import store as S
from academy.ui.bg import Background
from textos import claro

PAGES = (("discover", "Descubrir", "star"), ("tutorials", "Tutoriales", "academy"),
         ("learning", "Mi aprendizaje", "check"))
LEVEL_NAMES = {"inicial": "Inicial", "intermedio": "Intermedio", "avanzado": "Avanzado"}
PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "vimeo": "Vimeo", "tiktok": "TikTok",
                  "phootflow": "PhootFlow", "web": "Web"}


GUIDE_QSS = (f"QTextBrowser {{ background: {T.SURFACE}; color: {T.TEXT}; border: 1px solid {T.LINE}; "
             f"border-radius: 6px; padding: 8px; }}")


def env_name(env: str) -> str:
    if env.startswith("ws:"):
        import workspaces as W
        w = W.get(env)
        return w.name if w else env
    return AB.ENV_NAMES.get(env, env)


def workspace_names() -> dict[str, str]:
    import workspaces as W
    return {w.id: w.name for w in W.all_workspaces()}


def meta_line(t: dict, cats: dict | None = None) -> str:
    """«Intermedio · 15 min · Studio, Edits · Retrato»"""
    bits = [LEVEL_NAMES.get(t["level"], t["level"])]
    if t["minutes"]:
        bits.append(f"{t['minutes']} min")
    if t["envs"]:
        bits.append(", ".join(env_name(e) for e in t["envs"]))
    if cats and t["categories"]:
        bits.append(", ".join(cats[c]["name"] for c in t["categories"] if c in cats))
    if t["premium"]:
        bits.append("Premium")
    return " · ".join(bits)


def safe_url(url) -> bool:
    return isinstance(url, str) and M.valid_url(url)


def open_external(url: str) -> bool:
    """Abre un enlace en el navegador; solo http(s)."""
    if not safe_url(url):
        return False
    QDesktopServices.openUrl(QUrl(url))
    return True


class TutorialCard(QWidget):
    """Ficha de un tutorial: datos, fuente con su autor, herramientas, guía y relacionados."""
    changed = Signal()             # favoritos, para luego, editado, borrado…
    open_tutorial = Signal(str)    # un relacionado
    edit_requested = Signal(str)

    def __init__(self, store: S.Store, host=None):
        super().__init__()
        self.store, self.host, self.t = store, host, None
        self.bg = Background(self)
        self.bg.done.connect(self._bg_done)
        self._thumbs: dict[str, QLabel] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        outer.addWidget(sc)
        body = QWidget()
        sc.setWidget(body)
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(20, 16, 20, 16)
        self.v.setSpacing(10)
        self.empty = QLabel("Elige un tutorial para ver su ficha.")
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.v.addWidget(self.empty)
        self.content = QWidget()
        self.c = QVBoxLayout(self.content)
        self.c.setContentsMargins(0, 0, 0, 0)
        self.c.setSpacing(10)
        self.v.addWidget(self.content)
        self.v.addStretch(1)
        self.content.hide()

    # -------------------------------------------------------------- pintar
    def _clear(self):
        while self.c.count():
            it = self.c.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()          # deleteLater llega después: que no se vea debajo de la ficha nueva
                w.deleteLater()

    def _label(self, text: str, name: str = "", wrap: bool = True, rich: bool = False) -> QLabel:
        lab = QLabel(text)
        if name:
            lab.setObjectName(name)
        lab.setWordWrap(wrap)
        lab.setTextFormat(Qt.RichText if rich else Qt.PlainText)
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.c.addWidget(lab)
        return lab

    def show_tutorial(self, tid: str | None, data: dict | None = None):
        """`data`: la ficha ya en memoria (p. ej. una incluida con los datos de su fuente recién pedidos)."""
        self._clear()
        self._thumbs = {}
        self.t = data if data is not None else (self.store.get(tid) if tid else None)
        self.empty.setVisible(self.t is None)
        self.content.setVisible(self.t is not None)
        if self.t is None:
            return
        t = self.t
        self.store.mark_opened(t["id"])
        cats = self.store.categories()
        self._label(t["title"], "h1")
        self._label(meta_line(t, cats), "meta")
        if t["summary"]:
            self._label(t["summary"])
        if t["result"]:
            self._label("Resultado: " + t["result"], "muted")
        self._actions_row()
        for src in t["sources"]:
            self._source(src)
        tools = [A.get(a) for a in t["actions"]]
        missing = [a for a, x in zip(t["actions"], tools) if x is None]
        tools = [x for x in tools if x is not None]
        if tools:
            self._section("HERRAMIENTAS DE PHOOTFLOW")
            row = []
            for a in tools:
                keys = AB.display_keys(a.keys[:1]) if a.keys else ""
                b = UI.chip(f"{env_name(a.env)} › {a.name}" + (f"   {keys}" if keys else ""), checkable=False)
                b.setToolTip("Abre el entorno y la usa" if AB.handler(a.id) else "Aún no se puede lanzar desde aquí")
                b.setEnabled(AB.handler(a.id) is not None)
                b.clicked.connect(lambda _=False, a=a: self.run_action(a.id))
                row.append(b)
            self.c.addWidget(UI.flow(row))
        if missing:
            self._label("Esta versión de PhootFlow aún no tiene: " + ", ".join(missing), "faint")
        if t["programs"]:
            self._label("Programas de referencia: " + ", ".join(t["programs"]), "muted")
        if t["techniques"]:
            self._label("Técnicas: " + ", ".join(t["techniques"]), "muted")
        if t["body_md"]:
            self._section("GUÍA")
            tb = QTextBrowser()
            tb.setOpenLinks(False)
            tb.setOpenExternalLinks(False)
            tb.anchorClicked.connect(lambda u: open_external(u.toString()))
            tb.setStyleSheet(GUIDE_QSS)
            tb.setMarkdown(t["body_md"])
            tb.document().setDocumentMargin(4)
            # la guía es lo principal: entera, y la ficha se desplaza (sin una barra dentro de otra)
            tb.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            tb.document().documentLayout().documentSizeChanged.connect(
                lambda s, tb=tb: tb.setFixedHeight(max(120, int(s.height()) + 2 * tb.frameWidth() + 4)))
            self.c.addWidget(tb)
        rel = M.related(t, self.store.tutorials(), 5)
        if rel:
            self._section("RELACIONADOS")
            lst = QListWidget()
            lst.setObjectName("list")
            for r in rel:
                it = QListWidgetItem(r["title"])
                it.setData(Qt.UserRole, r["id"])
                it.setToolTip(meta_line(r))
                lst.addItem(it)
            lst.setMaximumHeight(28 * len(rel) + 8)
            lst.itemActivated.connect(lambda it: self.open_tutorial.emit(it.data(Qt.UserRole)))
            lst.itemClicked.connect(lambda it: self.open_tutorial.emit(it.data(Qt.UserRole)))
            self.c.addWidget(lst)
        origin = {"incluida": "Incluido con PhootFlow", "propia": "Creado por ti", "importada": "Importado",
                  "comunidad": "De la comunidad"}.get(t["origin"], "")
        self._label(f"{origin} · versión {t['version']}" + (f" · {t['author']}" if t["author"] else ""), "faint")

    def _section(self, title: str):
        self._label(title, "cardTitle", wrap=False)

    def _actions_row(self):
        t, b = self.t, self.store.learning().get(self.t["id"], {})
        fav = UI.chip("Favorito", "star", "Guardar en favoritos")
        fav.setChecked(bool(b.get("favorite")))
        fav.toggled.connect(lambda on: (self.store.set_favorite(t["id"], on), self.changed.emit()))
        later = UI.chip("Para luego", "down", "Guardar para verlo más tarde")
        later.setChecked(bool(b.get("later")))
        later.toggled.connect(lambda on: (self.store.set_later(t["id"], on), self.changed.emit()))
        done = UI.chip("Hecho", "check", "Marcar como aprendido")
        done.setChecked(bool(b.get("seen")))
        done.setEnabled(not b.get("seen"))
        done.toggled.connect(lambda on: on and (self.store.mark_opened(t["id"], 1.0), done.setEnabled(False),
                                               self.changed.emit()))
        row = [fav, later, done]
        for env in t["envs"]:
            if self.host is not None and hasattr(self.host, "switch"):
                go = UI.chip(f"Ir a {env_name(env)}", env if not env.startswith("ws:") else "star", checkable=False)
                go.clicked.connect(lambda _=False, e=env: self.host.switch(e))
                row.append(go)
        ed = UI.chip("Editar…", "pen", "Editar la ficha (las incluidas se guardan como copia tuya)",
                     checkable=False)
        ed.clicked.connect(lambda: self.edit_requested.emit(t["id"]))
        dup = UI.chip("Duplicar", "swap", checkable=False)
        dup.clicked.connect(self.duplicate)
        ex = UI.chip("Exportar…", "export", checkable=False)
        ex.clicked.connect(self.export)
        row += [ed, dup, ex]
        if self.store.is_user(t["id"]):
            rm = UI.chip("Restaurar la incluida" if self.store.is_builtin(t["id"]) else "Borrar", "trash", checkable=False)
            rm.clicked.connect(self.delete)
            row.append(rm)
        self.c.addWidget(UI.flow(row))

    def _source(self, src: dict):
        f = QFrame()
        f.setObjectName("card")
        h = QHBoxLayout(f)
        h.setContentsMargins(0, 4, 0, 8)
        if SRC.thumb_ok(src.get("thumbnail")):
            th = QLabel()
            th.setFixedSize(128, 72)
            th.setScaledContents(False)
            th.hide()                                  # aparece cuando llega (no se guarda en disco)
            h.addWidget(th, 0, Qt.AlignTop)
            self._thumbs[src["thumbnail"]] = th
            self.bg.run(("thumb", self.t["id"], src["thumbnail"]), lambda u=src["thumbnail"]: SRC.fetch_thumbnail(u))
        who = src["creator"] or "autor sin indicar"
        title = src["title"] or src["url"]
        plat = PLATFORM_NAMES.get(src["platform"], src["platform"])
        lab = QLabel(f"<b>{html.escape(title)}</b><br><span>{html.escape(who)} · {html.escape(plat)}"
                     + (f" · {int(src['duration'] // 60)} min" if src.get("duration") else "")
                     + (f"<br>{html.escape(src['license_note'])}" if src["license_note"] else "")
                     + ("<br>No disponible: borrado o privado." if src["availability"] == "missing" else "")
                     + "</span>")
        lab.setTextFormat(Qt.RichText)
        lab.setWordWrap(True)
        h.addWidget(lab, 1)
        b = QPushButton("  Abrir el original")
        b.setObjectName("ghost")
        b.setIcon(I.icon("open", 16))
        b.setToolTip(src["url"] + "\nSe abre en el navegador: el contenido es de su autor.")
        b.setEnabled(safe_url(src["url"]))
        b.clicked.connect(lambda: open_external(src["url"]))
        col = QVBoxLayout()
        col.addWidget(b)
        if src["platform"] in SRC.OEMBED:
            up = QPushButton("  Actualizar datos")
            up.setObjectName("ghost")
            up.setIcon(I.icon("refresh", 16))
            up.setToolTip("Pide a la plataforma título, autor y si sigue disponible (solo se envía el enlace)")
            up.clicked.connect(lambda: self.refresh_sources(up))
            col.addWidget(up)
        col.addStretch(1)
        h.addLayout(col)
        self.c.addWidget(f)

    def refresh_sources(self, button=None):
        if self.t is None:
            return
        if button is not None:
            button.setEnabled(False)
            button.setText("  Pidiendo…")
        tid = self.t["id"]
        self.bg.run(("refresh", tid), lambda: SRC.refresh_tutorial(self.store, tid))

    def _bg_done(self, tag, res):
        if self.t is None or tag[1] != self.t["id"]:
            return                                   # la ficha ya es otra
        if tag[0] == "thumb":
            lab = self._thumbs.get(tag[2])
            pm = QPixmap()
            if lab is not None and isinstance(res, bytes) and pm.loadFromData(res):
                lab.setPixmap(pm.scaled(lab.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
                lab.show()
        elif tag[0] == "refresh":
            if isinstance(res, Exception):
                QMessageBox.warning(self, "Academy", f"No se pudieron actualizar los datos: {res}")
                return
            t, states = res
            self.show_tutorial(tag[1], t)
            self.changed.emit()
            bad = [SRC.STATUS_TEXT[st] for st in states if st != SRC.OK]
            if bad:
                QMessageBox.information(self, "Academy", "\n".join(dict.fromkeys(bad)))

    # -------------------------------------------------------------- acciones
    def run_action(self, aid: str):
        a = A.get(aid)
        if a is None:
            return
        if self.host is not None and hasattr(self.host, "switch") and a.env != A.SHELL:
            self.host.switch(a.env)
        AB.run(aid)

    def duplicate(self):
        d = self.store.duplicate(self.t["id"])
        self.changed.emit()
        self.open_tutorial.emit(d["id"])

    def export(self):
        name = M.slug(self.t["title"]) + S.FILE_EXT
        path, _ = QFileDialog.getSaveFileName(self, "Exportar el tutorial", name, f"Tutorial (*{S.FILE_EXT})")
        if path:
            self.store.export(self.t["id"], path)

    def delete(self):
        builtin = self.store.is_builtin(self.t["id"])
        q = ("¿Quitar tus cambios y volver a la versión incluida?" if builtin
             else f"¿Borrar «{self.t['title']}»? Va a la Papelera.")
        if QMessageBox.question(self, "Academy", q) != QMessageBox.Yes:
            return
        tid = self.t["id"]
        self.store.delete(tid)
        self.changed.emit()
        self.show_tutorial(tid if builtin else None)


# ======================================================================= escaparate (aprobado «A · Escaparate»)
GRID_W, GRID_H = 280, 236          # celda de una tarjeta (262 × 146 de imagen + título y datos)
THUMB = (262, 146)
TILE_QSS = f"""
QFrame#acTitle {{ background: {T.CHROME}; border-bottom: 1px solid {T.LINE}; }}
QLabel#acName {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 700; }}
QLabel#acHint {{ color: {T.FAINT}; font-size: 11.5px; }}
QToolButton#acWin {{ border: 0; background: transparent; padding: 4px 8px; }}
QToolButton#acWin:hover {{ background: {T.LINE}; border-radius: 5px; }}
QFrame#acNav {{ background: {T.CHROME}; border-right: 1px solid {T.LINE}; }}
QPushButton#acPage {{ text-align: left; padding: 0 14px; min-height: 40px; border: 0; border-radius: 9px;
  background: transparent; color: {T.TEXT}; font-size: 13.5px; }}
QPushButton#acPage:hover {{ background: {T.SURFACE}; }}
QPushButton#acPage:checked {{ background: {T.SURFACE}; color: {T.TEXT_STRONG}; font-weight: 700;
  border-left: 3px solid {T.ACCENT}; }}
QLabel#acSection {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QPushButton#acDisc {{ text-align: left; padding: 0 12px; min-height: 32px; border: 0; border-radius: 7px;
  background: transparent; color: {T.TEXT}; font-size: 12.5px; }}
QPushButton#acDisc:hover {{ background: {T.SURFACE}; }}
QLabel#acCount {{ color: {T.FAINT}; font-size: 12px; }}
QLineEdit#acSearch {{ min-height: 42px; border: 1px solid {T.LINE}; border-radius: 10px; background: {T.CHROME};
  color: {T.TEXT_STRONG}; padding: 0 12px; font-size: 13px; }}
QLineEdit#acSearch:focus {{ border-color: {T.ACCENT}; }}
QFrame#acHero {{ border: 1px solid {T.LINE}; border-radius: 16px;
  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1a0b1c, stop:0.55 {T.SURFACE}, stop:1 #120b22); }}
QLabel#acKicker {{ color: {T.ACCENT}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#acHeroTitle {{ color: {T.TEXT_STRONG}; font-size: 26px; font-weight: 800; }}
QLabel#acHeroText {{ color: {T.TEXT}; font-size: 13.5px; }}
QPushButton#acGhost {{ min-height: 40px; padding: 0 16px; border: 1px solid {T.LINE}; border-radius: 9px;
  background: {T.CHROME}; color: {T.TEXT_STRONG}; font-size: 13px; }}
QPushButton#acGhost:hover {{ border-color: {T.ACCENT}; }}
QLabel#acRowTitle {{ color: {T.TEXT_STRONG}; font-size: 16px; font-weight: 800; }}
QLabel#acRowSub {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#acTileTitle {{ color: {T.TEXT_STRONG}; font-size: 12.5px; font-weight: 700; }}
QLabel#acTileMeta {{ color: {T.MUTED}; font-size: 11.5px; }}
QListWidget#acGrid {{ background: transparent; border: 0; outline: 0; }}
QListWidget#acGrid::item, QListWidget#acGrid::item:selected, QListWidget#acGrid::item:hover {{
  background: transparent; border: 0; }}
QFrame#acSide {{ background: {T.CHROME}; border-left: 1px solid {T.LINE}; }}
"""


def _shade(hex_color: str, k: float):
    from PySide6.QtGui import QColor
    c = QColor(hex_color)
    return QColor(int(c.red() * k), int(c.green() * k), int(c.blue() * k))


def paint_thumb(p, rect, env: str, minutes: int = 0, progress: float = 0.0, seen: bool = False, big: bool = False):
    """La imagen de una tarjeta: degradado del módulo, su logo, duración, «Hecho», reproducir y el avance."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainterPath, QPen
    import brand_icons as BI
    acc = BI.ACCENT.get(env.split(":")[0] if not env.startswith("ws:") else "", T.VIOLET)
    fc = OLD.frame_of(p.device()) if isinstance(p.device(), QWidget) else None
    if fc is not None and env in BI.ACCENT:                    # con el marco nuevo, el color que tiene ahora cada módulo
        acc = fc.color(env)
    r = QRectF(rect)
    path = QPainterPath()
    path.addRoundedRect(r, 10, 10)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, _shade(acc, 0.78))
    g.setColorAt(0.6, _shade(acc, 0.32))
    g.setColorAt(1, QColor(T.SURFACE))
    p.save()
    p.setClipPath(path)
    p.fillPath(path, QBrush(g))
    s = 22 if not big else 26
    mod = env if env in BI.ACCENT else ""
    if mod:
        p.drawPixmap(int(r.left() + 10), int(r.top() + 10), BI.pixmap(mod, s))
    f = QFont(p.font())
    f.setPixelSize(11)
    f.setBold(True)
    p.setFont(f)
    x = r.right() - 10

    def pill(text, bg, fg):
        nonlocal x
        w = p.fontMetrics().horizontalAdvance(text) + 14
        pr = QRectF(x - w, r.top() + 10, w, 20)
        pp = QPainterPath()
        pp.addRoundedRect(pr, 10, 10)
        p.fillPath(pp, QColor(bg))
        p.setPen(QColor(fg))
        p.drawText(pr, Qt.AlignCenter, text)
        x -= w + 4
    if minutes:
        pill(f"{minutes} min", "#0B0D14", T.WHITE)
    if seen:
        pill("✓ Hecho", T.OK, T.WHITE)
    d = 54 if big else 38
    c = QRectF(r.center().x() - d / 2, r.center().y() - d / 2, d, d)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 120))
    p.drawEllipse(c)
    from PySide6.QtGui import QPolygonF
    from PySide6.QtCore import QPointF
    k = d / 38
    tri = QPolygonF([QPointF(c.center().x() - 4 * k, c.center().y() - 6 * k),
                     QPointF(c.center().x() - 4 * k, c.center().y() + 6 * k),
                     QPointF(c.center().x() + 6 * k, c.center().y())])
    p.setBrush(QColor(T.WHITE))
    p.drawPolygon(tri)
    if seen or progress > 0:
        bar = QRectF(r.left(), r.bottom() - 3, r.width() * (1.0 if seen else min(1.0, progress)), 3)
        if seen:
            p.fillRect(bar, QColor(T.OK))
        else:
            gb = QLinearGradient(bar.topLeft(), bar.topRight())
            gb.setColorAt(0, QColor(T.ACCENT))
            gb.setColorAt(1, QColor(T.VIOLET))
            p.fillRect(bar, QBrush(gb))
    p.restore()


class Thumb(QWidget):
    def __init__(self, t: dict, b: dict, size=THUMB, big: bool = False):
        super().__init__()
        self.t, self.b, self.big = t, b, big
        self.setFixedSize(*size)

    def paintEvent(self, _e):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        env = (self.t.get("envs") or [""])[0]
        paint_thumb(p, self.rect().adjusted(0, 0, -1, -1), env, self.t.get("minutes") or 0,
                    float(self.b.get("progress") or 0), bool(self.b.get("seen")), self.big)
        p.end()


class Tile(QWidget):
    """Una tarjeta del escaparate: imagen, título y «Módulo · Nivel»."""
    clicked = Signal(str)

    def __init__(self, t: dict, b: dict):
        super().__init__()
        self.tid = t["id"]
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(t.get("summary") or "")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, GRID_W - THUMB[0], 0)   # la separación va a la derecha: alineada con el resto
        v.setSpacing(6)
        v.addWidget(Thumb(t, b))
        title = QLabel(t["title"])
        title.setObjectName("acTileTitle")
        title.setWordWrap(True)
        title.setFixedWidth(THUMB[0])
        v.addWidget(title)
        env = (t.get("envs") or [""])[0]
        bits = [env_name(env)] if env else []
        bits.append(LEVEL_NAMES.get(t["level"], t["level"]))
        if t.get("premium"):
            bits.append("Premium")
        meta = QLabel(" · ".join(bits))
        meta.setObjectName("acTileMeta")
        v.addWidget(meta)
        v.addStretch(1)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.tid)


class TileGrid(QListWidget):
    """Rejilla de tarjetas. `fit`: sin barra propia, tan alta como sus filas (dentro de una página que desplaza)."""
    chosen = Signal(str)

    def __init__(self, fit: bool = False):
        super().__init__()
        self.setObjectName("acGrid")
        self.fit = fit
        self.setViewMode(QListWidget.IconMode)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setGridSize(QSize(GRID_W, GRID_H))
        self.setSelectionMode(QListWidget.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        if fit:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def set_tutorials(self, tutorials, learning: dict, empty: str = ""):
        self.clear()
        for t in tutorials:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, t["id"])
            it.setSizeHint(QSize(GRID_W, GRID_H))
            self.addItem(it)
            tile = Tile(t, learning.get(t["id"], {}))
            tile.clicked.connect(self.chosen)
            self.setItemWidget(it, tile)
        if not tutorials and empty:
            it = QListWidgetItem(empty)
            it.setFlags(Qt.NoItemFlags)
            it.setSizeHint(QSize(GRID_W * 2, 40))
            self.addItem(it)
        self._fit()

    def _fit(self):
        if not self.fit:
            return
        cols = max(1, (self.viewport().width() or GRID_W * 4) // GRID_W)
        rows = max(1, -(-self.count() // cols))
        self.setFixedHeight(rows * GRID_H + 6)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


def guide_steps(t: dict) -> int:
    """Los pasos de la guía: las líneas numeradas de su Markdown."""
    import re
    return len(re.findall(r"(?m)^\s*\d+[.)]\s", t.get("body_md") or ""))


def resume_text(t: dict, b: dict) -> tuple[str, str]:
    """(«SIGUE DONDE LO DEJASTE · PASO 3 DE 5», «Te quedan 2 pasos (≈ 2 min).»)"""
    p = float(b.get("progress") or 0)
    n = guide_steps(t)
    kicker = "Sigue donde lo dejaste"
    rest = ""
    if n >= 2:
        k = min(n, int(p * n) + 1)
        kicker += f" · paso {k} de {n}"
        left = n - k
        if left > 0:
            mins = round((t.get("minutes") or 0) * left / n)
            rest = (f"Te quedan {left} pasos" if left != 1 else "Te queda 1 paso") + \
                (f" (≈ {mins} min)." if mins else ".")
    return kicker.upper(), rest


class TitleBar(QFrame):
    """Barra propia de la ventana (sin marco): logo, nombre, la pista y minimizar / maximizar / cerrar."""

    def __init__(self, win: QWidget):
        super().__init__()
        self.win = win
        self.setObjectName("acTitle")
        self.setFixedHeight(40)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 0, 6, 0)
        h.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(_logo_pixmap(22))
        h.addWidget(logo)
        name = QLabel("PhootFlow Academy")
        name.setObjectName("acName")
        h.addWidget(name)
        h.addStretch(1)
        hint = QLabel("ventana aparte · tu trabajo sigue detrás")
        hint.setObjectName("acHint")
        h.addWidget(hint)
        h.addSpacing(10)
        from PySide6.QtWidgets import QToolButton
        for ic, tip, fn in (("minus", "Minimizar", win.showMinimized), ("square", "Maximizar", self._toggle),
                            ("x", "Cerrar", win.close)):
            b = QToolButton()
            b.setObjectName("acWin")
            b.setToolTip(tip)
            if ic == "square":
                b.setText("▢")
                b.setStyleSheet(f"color: {T.MUTED};")
            else:
                b.setIcon(I.icon(ic, 14, T.MUTED))
            b.clicked.connect(fn)
            h.addWidget(b)

    def _toggle(self):
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle() is not None:
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, _e):
        self._toggle()


@T.picture
def _logo_pixmap(size: int) -> QPixmap:
    """El logo de Academy del carril: cuadrado con el degradado y el birrete blanco."""
    from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(T.ACCENT_FILL))
    g.setColorAt(1, QColor(T.VIOLET))
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, 6, 6)
    p.fillPath(path, QBrush(g))
    k = int(size * 0.64)
    p.drawPixmap((size - k) // 2, (size - k) // 2, I.pixmap("academy", k, T.WHITE))
    p.end()
    return pm


class AcademyWindow(QDialog):
    """La biblioteca, ventana aparte y no modal (el proyecto sigue detrás). `host`: el Shell (para «Ir a…»,
    «Hacerlo en…», lo que tienes abierto y lanzar acciones); sin él, solo se consulta."""

    def __init__(self, cfg_dir: str, host=None, store: S.Store | None = None, parent=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint)
        self.setWindowTitle("Academy · PhootFlow")
        self.setModal(False)
        self.resize(1440, 900)
        self.setStyleSheet(TILE_QSS)
        self.store = store or S.Store(cfg_dir)
        self.host = host
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(TitleBar(self))
        root = QHBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        outer.addLayout(root, 1)
        root.addWidget(self._build_nav())
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_discover())
        self.pages.addWidget(self._build_tutorials())
        self.pages.addWidget(self._build_learning())
        root.addWidget(self.pages, 1)
        self.side = QFrame()                       # la ficha, a la derecha cuando se abre un tutorial
        self.side.setObjectName("acSide")
        self.side.setFixedWidth(460)
        sv = QVBoxLayout(self.side)
        sv.setContentsMargins(0, 6, 0, 0)
        sv.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(12, 0, 8, 0)
        top.addStretch(1)
        from PySide6.QtWidgets import QSizeGrip, QToolButton
        x = QToolButton()
        x.setObjectName("acWin")
        x.setIcon(I.icon("x", 14, T.MUTED))
        x.setToolTip("Cerrar la ficha")
        x.clicked.connect(self.side.hide)
        top.addWidget(x)
        sv.addLayout(top)
        self.card = TutorialCard(self.store, host)
        self.card.changed.connect(self.refresh)
        self.card.open_tutorial.connect(self.open_tutorial)
        self.card.edit_requested.connect(self.edit_tutorial)
        sv.addWidget(self.card, 1)
        root.addWidget(self.side)
        self.side.hide()
        grip = QSizeGrip(self)                     # sin marco: la esquina para cambiar el tamaño
        grip.setFixedSize(14, 14)
        self._grip = grip
        self.go("discover")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._grip.move(self.width() - 14, self.height() - 14)
        self._grip.raise_()

    # -------------------------------------------------------------- navegación
    def _build_nav(self) -> QWidget:
        nav = QFrame()
        nav.setObjectName("acNav")
        nav.setFixedWidth(232)
        v = QVBoxLayout(nav)
        v.setContentsMargins(12, 16, 12, 12)
        v.setSpacing(4)
        self.nav_btn: dict[str, QPushButton] = {}
        grp = QButtonGroup(self)
        for key, name, ic in (("discover", "Descubrir", "star"), ("tutorials", "Tutoriales", "academy"),
                              ("learning", "Mi aprendizaje", "check")):
            b = QPushButton("  " + name)
            b.setObjectName("acPage")
            b.setIcon(I.icon(ic, 16))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            grp.addButton(b)
            v.addWidget(b)
            self.nav_btn[key] = b
        v.addSpacing(18)
        t = QLabel("DISCIPLINAS")
        t.setObjectName("acSection")
        t.setContentsMargins(12, 0, 0, 6)
        v.addWidget(t)
        self.disc_box = QWidget()
        self.disc_lay = QVBoxLayout(self.disc_box)
        self.disc_lay.setContentsMargins(0, 0, 0, 0)
        self.disc_lay.setSpacing(2)
        roll = QScrollArea()                       # en una pantalla baja se desplazan ellas, y no se corta «Importar…»
        roll.setObjectName("acDisc")
        roll.setWidgetResizable(True)
        roll.setFrameShape(QFrame.NoFrame)
        roll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        roll.setStyleSheet("QScrollArea#acDisc, QScrollArea#acDisc > QWidget > QWidget { background: transparent; border: 0; }")
        self.disc_lay.setAlignment(Qt.AlignTop)
        roll.setWidget(self.disc_box)
        v.addWidget(roll, 1)
        new = QPushButton("  Nuevo tutorial")
        new.setObjectName("acGhost")
        new.clicked.connect(lambda: self.edit_tutorial(None))
        v.addWidget(new)
        imp = QPushButton("  Importar…")
        imp.setObjectName("acGhost")
        imp.clicked.connect(self.import_tutorial)
        v.addWidget(imp)
        return nav

    def go(self, page: str):
        keys = [k for k, _, _ in PAGES]
        self.pages.setCurrentIndex(keys.index(page))
        self.nav_btn[page].setChecked(True)
        self.refresh()

    def refresh(self):
        self._fill_disciplines()
        self._fill_discover()
        self._fill_tutorials()
        self._fill_learning()

    def _fill_disciplines(self):
        while self.disc_lay.count():
            it = self.disc_lay.takeAt(0)
            if it.widget() is not None:            # fuera en el acto: con deleteLater se pintaban encima
                it.widget().hide()
                it.widget().setParent(None)
        cats = self.store.categories()
        tuts = self.store.tutorials()
        for c in M.roots(cats):
            n = len(M.search(tuts, category=c["id"], categories=cats))
            b = QPushButton(c["name"])
            b.setObjectName("acDisc")
            b.setCursor(Qt.PointingHandCursor)
            h = QHBoxLayout(b)
            h.setContentsMargins(0, 0, 12, 0)
            h.addStretch(1)
            cnt = QLabel(str(n))
            cnt.setObjectName("acCount")
            h.addWidget(cnt)
            b.clicked.connect(lambda _=False, cid=c["id"]: self.show_category(cid))
            self.disc_lay.addWidget(b)

    # -------------------------------------------------------------- listas
    @staticmethod
    def _list() -> TileGrid:
        return TileGrid()

    def _fill(self, lst: TileGrid, tutorials, empty: str):
        lst.set_tutorials(list(tutorials), self.store.learning(), empty)

    def _connect(self, lst: TileGrid):
        lst.chosen.connect(self.open_tutorial)

    # -------------------------------------------------------------- Descubrir
    def _build_discover(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        sc.setWidget(w)
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(14)
        self.search = QLineEdit()
        self.search.setObjectName("acSearch")
        self.search.setPlaceholderText("Busca una técnica: «cielo dramático», «piel», «logo con la pluma»…")
        self.search.addAction(I.icon("search", 16, T.MUTED), QLineEdit.LeadingPosition)
        self.search.returnPressed.connect(self._search)
        v.addWidget(self.search)
        v.addSpacing(8)
        self.hero = QFrame()
        self.hero.setObjectName("acHero")
        hh = QHBoxLayout(self.hero)
        hh.setContentsMargins(20, 20, 28, 20)
        hh.setSpacing(24)
        self.hero_img = QWidget()
        self.hero_img.setFixedSize(440, 246)
        self.hero_img_l = QVBoxLayout(self.hero_img)
        self.hero_img_l.setContentsMargins(0, 0, 0, 0)
        hh.addWidget(self.hero_img)
        hv = QVBoxLayout()
        hv.setSpacing(10)
        hv.addStretch(1)
        self.hero_kicker = QLabel()
        self.hero_kicker.setObjectName("acKicker")
        hv.addWidget(self.hero_kicker)
        self.hero_title = QLabel()
        self.hero_title.setObjectName("acHeroTitle")
        self.hero_title.setWordWrap(True)
        hv.addWidget(self.hero_title)
        self.hero_text = QLabel()
        self.hero_text.setObjectName("acHeroText")
        self.hero_text.setWordWrap(True)
        hv.addWidget(self.hero_text)
        hb = QHBoxLayout()
        hb.setSpacing(10)
        self.hero_go = QPushButton("Continuar el tutorial")
        self.hero_go.setObjectName("primary")
        self.hero_go.setMinimumHeight(42)
        self.hero_go.setStyleSheet("font-size: 14px; font-weight: 700; padding: 0 20px;")
        self.hero_go.clicked.connect(lambda: self._hero_tid and self.open_tutorial(self._hero_tid))
        hb.addWidget(self.hero_go)
        self.hero_do = QPushButton()
        self.hero_do.setObjectName("acGhost")
        self.hero_do.clicked.connect(self._hero_do)
        hb.addWidget(self.hero_do)
        hb.addStretch(1)
        hv.addLayout(hb)
        hv.addStretch(1)
        hh.addLayout(hv, 1)
        v.addWidget(self.hero)
        self._hero_tid = None
        self._hero_env = ""
        v.addSpacing(8)
        self.ctx_head, self.ctx_sub = self._row_head(v, "Para lo que tienes abierto")
        self.disc_context = TileGrid(fit=True)
        self._connect(self.disc_context)
        v.addWidget(self.disc_context)
        self.new_head, _ = self._row_head(v, "Novedades")
        self.disc_new = TileGrid(fit=True)
        self._connect(self.disc_new)
        v.addWidget(self.disc_new)
        self.disc_continue = self.disc_context     # (compatibilidad: «sigue donde lo dejaste» es el destacado)
        v.addStretch(1)
        return sc

    @staticmethod
    def _row_head(v, title: str):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 6, 0, 0)
        h.setSpacing(10)
        t = QLabel(title)
        t.setObjectName("acRowTitle")
        h.addWidget(t)
        sub = QLabel()
        sub.setObjectName("acRowSub")
        h.addWidget(sub, 0, Qt.AlignBottom)
        h.addStretch(1)
        v.addWidget(box)
        return box, sub

    def _search(self):
        text = self.search.text().strip()
        self.go("tutorials")
        self.q.setText(text)
        self.q.setFocus()

    def _hero_do(self):
        if self.host is not None and self._hero_env and hasattr(self.host, "switch"):
            self.host.switch(self._hero_env)

    def _open_context(self) -> tuple[str, str]:
        """(entorno, «Studio · Boda Laura y Pablo») de lo que tiene abierto el Shell."""
        h = self.host
        env = getattr(h, "env", "") if h is not None else ""
        if not isinstance(env, str) or not env:
            return "", ""
        folder = getattr(h, "folder", "") or ""
        name = os.path.basename(os.path.normpath(folder)) if isinstance(folder, str) and folder else ""
        return env, " · ".join(x for x in (env_name(env), name) if x)

    def _fill_discover(self):
        tuts = self.store.tutorials()
        learning = self.store.learning()
        by_id = {t["id"]: t for t in tuts}
        # destacado: el último a medias; si no hay, el más nuevo para empezar
        hero = next((t for t in self.store.history(20) if not learning.get(t["id"], {}).get("seen")
                     and t["id"] in by_id), None)
        newest = sorted(tuts, key=lambda t: t["modified"], reverse=True)
        if hero is not None:
            kicker, rest = resume_text(hero, learning.get(hero["id"], {}))
            go = "Continuar el tutorial"
        elif newest:
            hero, kicker, rest, go = newest[0], "EMPIEZA POR AQUÍ", "", "Ver el tutorial"
        self.hero.setVisible(bool(hero))
        self._hero_tid = hero["id"] if hero else None
        if hero:
            while self.hero_img_l.count():
                it = self.hero_img_l.takeAt(0)
                if it.widget():
                    it.widget().hide()
                    it.widget().setParent(None)
            self.hero_img_l.addWidget(Thumb(hero, learning.get(hero["id"], {}), (440, 246), big=True))
            self.hero_kicker.setText(kicker)
            self.hero_title.setText(hero["title"])
            self.hero_text.setText(" ".join(x for x in (hero.get("summary") or "", rest) if x))
            self.hero_go.setText(go)
            self._hero_env = (hero.get("envs") or [""])[0]
            can = bool(self._hero_env) and self.host is not None
            self.hero_do.setVisible(can)
            if can:
                self.hero_do.setText(f"  Hacerlo en {env_name(self._hero_env)}")
                mod = self._hero_env if not self._hero_env.startswith("ws:") else ""
                try:
                    import brand_icons as BI
                    self.hero_do.setIcon(BI.qicon(mod, 18) if mod in BI.ACCENT else I.icon("academy", 16))
                except Exception:   # noqa: BLE001
                    pass
        # para lo que tienes abierto: los de ese módulo primero
        env, label = self._open_context()
        rest_t = [t for t in newest if t["id"] != self._hero_tid]
        ctx = []
        if env:
            ctx = [t for t in rest_t if env in t["envs"]]
            ctx += [t for t in rest_t if t not in ctx]
        ctx = ctx[:4]
        self.ctx_head.setVisible(bool(ctx))
        self.disc_context.setVisible(bool(ctx))
        self.ctx_sub.setText(label)
        self.disc_context.set_tutorials(ctx, learning)
        shown = {t["id"] for t in ctx} | {self._hero_tid}
        news = [t for t in newest if t["id"] not in shown][:8] or newest[:8]
        self.disc_new.set_tutorials(news, learning,
                                    "Todavía no hay tutoriales. Crea el primero con «Nuevo tutorial».")

    def show_category(self, cid: str):
        self.go("tutorials")
        i = self.f_cat.findData(cid)
        self.f_cat.setCurrentIndex(max(0, i))

    def _combo(self, items) -> QComboBox:
        c = QComboBox()
        for name, data in items:
            c.addItem(name, data)
        c.currentIndexChanged.connect(self._fill_tutorials)
        return c

    # -------------------------------------------------------------- Tutoriales
    def _build_tutorials(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(10)
        h = QLabel("Tutoriales")
        h.setObjectName("acRowTitle")
        v.addWidget(h)
        self.q = QLineEdit()
        self.q.setObjectName("acSearch")
        self.q.setPlaceholderText("Buscar: máscara, retrato, logo, Lightroom…")
        self.q.addAction(I.icon("search", 16, T.MUTED), QLineEdit.LeadingPosition)
        self.q.setClearButtonEnabled(True)
        self.q.textChanged.connect(self._fill_tutorials)
        v.addWidget(self.q)
        import video_shell as VS
        envs = [("Todos los entornos", None)] + [(AB.ENV_NAMES[e], e) for e in
                                                  ("events", "studio", "edits", "graphics", "vector", "flow",
                                                   "fashion", "render", "forms", "sculpt", *(r[0] for r in VS.rail()))]
        self.f_env = self._combo(envs)
        self.f_ws = self._combo([("Todos los espacios", None)] + [(n, i) for i, n in workspace_names().items()])
        self.f_cat = self._combo([("Todas las disciplinas", None)])
        self.f_level = self._combo([("Cualquier nivel", None)] + [(n, k) for k, n in LEVEL_NAMES.items()])
        self.f_free = UI.chip("Solo gratuitos")
        self.f_free.toggled.connect(self._fill_tutorials)
        v.addWidget(UI.flow([self.f_env, self.f_ws, self.f_cat, self.f_level, self.f_free]))
        self.count = QLabel("")
        self.count.setObjectName("acRowSub")
        v.addWidget(self.count)
        self.lst = self._list()
        self._connect(self.lst)
        v.addWidget(self.lst, 1)
        return w

    def _sync_categories(self):
        cats = self.store.categories()
        cur = self.f_cat.currentData()
        self.f_cat.blockSignals(True)
        self.f_cat.clear()
        self.f_cat.addItem("Todas las disciplinas", None)

        def add(c, depth):
            self.f_cat.addItem("    " * depth + c["name"], c["id"])
            for ch in M.children(cats, c["id"]):
                add(ch, depth + 1)
        for r in M.roots(cats):
            add(r, 0)
        self.f_cat.setCurrentIndex(max(0, self.f_cat.findData(cur)))
        self.f_cat.blockSignals(False)

    def filters(self) -> dict:
        return {"text": self.q.text(), "env": self.f_env.currentData(), "workspace": self.f_ws.currentData(),
                "category": self.f_cat.currentData(), "level": self.f_level.currentData(),
                "free_only": self.f_free.isChecked(), "categories": self.store.categories()}

    def _fill_tutorials(self, *_):
        if not hasattr(self, "lst"):
            return
        self._sync_categories()
        found = M.search(self.store.tutorials(), **self.filters())
        self.count.setText(f"{len(found)} tutorial{'es' if len(found) != 1 else ''}")
        self._fill(self.lst, found, "Nada con estos filtros.")

    # -------------------------------------------------------------- Mi aprendizaje
    def _build_learning(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        sc.setWidget(w)
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(10)
        h = QLabel("Mi aprendizaje")
        h.setObjectName("acRowTitle")
        v.addWidget(h)
        self.ml_lists = {}
        for key, title in (("favorites", "Favoritos"), ("later", "Para luego"), ("history", "Historial")):
            t = QLabel(title)
            t.setObjectName("acRowSub")
            v.addWidget(t)
            lst = TileGrid(fit=True)
            self._connect(lst)
            v.addWidget(lst)
            self.ml_lists[key] = lst
        v.addStretch(1)
        return sc

    def _fill_learning(self):
        self._fill(self.ml_lists["favorites"], self.store.favorites(), "Marca un tutorial con «Favorito».")
        self._fill(self.ml_lists["later"], self.store.later(), "Nada guardado para luego.")
        self._fill(self.ml_lists["history"], self.store.history(), "Aún no has abierto ningún tutorial.")

    # -------------------------------------------------------------- fichas
    def open_tutorial(self, tid: str):
        self.side.show()
        self.card.show_tutorial(tid)
        self.refresh()

    def edit_tutorial(self, tid: str | None):
        from academy.ui.editor import TutorialEditor
        t = self.store.get(tid) if tid else None
        dlg = TutorialEditor(self.store, t, self)
        if dlg.exec() == QDialog.Accepted and dlg.saved is not None:
            self.refresh()
            self.open_tutorial(dlg.saved["id"])

    def import_tutorial(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar un tutorial", os.path.expanduser("~"),
                                              f"Tutorial (*{S.FILE_EXT} *.json)")
        if not path:
            return
        try:
            t = self.store.import_file(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Academy", f"No se pudo importar: {claro(e)}")
            return
        warn = self.store.problems(t)
        self.open_tutorial(t["id"])
        if warn:
            QMessageBox.information(self, "Academy", "Importado, con avisos:\n• " + "\n• ".join(warn))
