"""Tira «Historial ▴» (maqueta APROBADA · C del lienzo, «Acciones en un desplegable hacia arriba»; CO-29…CO-36).

Una barra fina abajo del Shell en los módulos con historial por acciones (`history_shell`): botón «Historial ▴»
(Ctrl+Alt+Z) y «Principal · 46 acciones · última: Viñeta −10 (16:30)». El botón abre encima del lienzo la tira de
ACCIONES del documento abierto (lo que has ido haciendo, no los guardados): cada una con nombre y miniatura, un
arrastre = una acción, agrupadas por sesión u hora; hitos, ramas y entregado/aprobado son marcas en la misma tira;
lo deshecho sale atenuado (se rehace). Clic en una acción: Volver aquí, Rama desde aquí, Comparar con ahora
(cortina, si el módulo guarda vistas previas) y Marcar como hito. Arriba, las ramas como chips (las automáticas
«Alternativa n» son privadas; las que tienen nombre las ve el equipo al hacer check-in) y abajo el espacio con su
enlace a Ajustes. Todo pasa por `history.live` (Tracker del entorno) y `history.store`; esta vista no toca nada más.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

import icons as I
import settings_link as SL
import shell_inside_old as OLD
import theme as T
from textos import claro

tr = SL.tr
TRACKED = ("graphics", "studio", "edits", "vector", "fashion", "flow", "events", "render", "forms", "sculpt")
SHORTCUT = "Ctrl+Alt+Z"
GROUPS = (("session", "Por sesión"), ("hour", "Por hora"), ("all", "Todas"))
CARD_W, THUMB_H = 86, 56
STRIP_H = 236
POLL_MS = 2000       # repaso de lo abierto mientras se ve la barra
MARK_COLOR = {"milestone": T.WARN, "branch": T.VIOLET_LIGHT, "checkin": T.OK, "approved": T.OK, "shared": T.OK}
MARK_NAME = {"checkin": "Entregado", "approved": "Aprobado", "shared": "Compartido"}
MARK_ICON = {"milestone": "star", "branch": "branch", "checkin": "send", "approved": "done", "shared": "send"}

QSS = f"""
QFrame#hsBar {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QPushButton#hsBtn {{ height: 24px; min-height: 24px; padding: 0 10px; border-radius: 7px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#hsBtn:hover {{ color: {T.lit()}; border-color: {T.EDGE_HOVER}; }}
QPushButton#hsBtn:checked {{ border-color: {T.ACCENT}; background: {T.SURFACE_3}; color: {T.lit()}; }}
QLabel#hsSum {{ color: {T.MUTED}; font-size: 12px; }}
QFrame#hsStrip {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QLabel#hsTitle {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 600; }}
QPushButton#hsChip {{ height: 26px; min-height: 26px; padding: 0 10px; border-radius: 7px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#hsChip:hover {{ color: {T.lit()}; border-color: {T.EDGE_HOVER}; }}
QPushButton#hsChip:checked {{ border-color: {T.ACCENT}; color: {T.lit()}; background: {T.SURFACE_3}; }}
QFrame#hsSeg {{ border: 1px solid {T.EDGE}; border-radius: 8px; background: transparent; }}
QFrame#hsSeg QPushButton {{ height: 24px; min-height: 24px; padding: 0 10px; border: 0; border-radius: 6px;
    background: transparent; color: {T.MUTED}; font-size: 11.5px; }}
QFrame#hsSeg QPushButton:checked {{ background: {T.SURFACE_3}; color: {T.lit()}; }}
QPushButton#hsAct {{ height: 26px; min-height: 26px; padding: 0 10px; border-radius: 7px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#hsAct:hover {{ color: {T.lit()}; border-color: {T.EDGE_HOVER}; }}
QPushButton#hsClose {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 15px; padding: 0 4px; }}
QPushButton#hsClose:hover {{ color: {T.lit()}; }}
QScrollArea#hsScroll, QWidget#hsRow {{ background: transparent; border: 0; }}
QLabel#hsCardName {{ color: {T.TEXT_SOFT}; font-size: 11.5px; }}
QLabel#hsCardName[current="true"] {{ color: {T.TEXT_STRONG}; }}
QLabel#hsK {{ color: {T.MUTED}; font-size: 10.5px; }}
QLabel#hsGroup {{ color: {T.MUTED}; font-size: 10.5px; padding-left: 8px; }}
QFrame#hsGroupCol {{ border: 0; border-left: 1px solid {T.EDGE}; background: transparent; }}
QFrame#hsCard, QFrame#hsCard QLabel {{ background: transparent; }}
QLabel#hsEmpty {{ color: {T.MUTED}; font-size: 12.5px; }}
QPushButton#hsLink {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 11.5px; padding: 0; }}
QPushButton#hsLink:hover {{ color: {T.lit()}; }}
"""


# ---------------------------------------------------------------- datos (sin widgets: también para pruebas)
def _clock(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def day_label(t: float, now: float | None = None) -> str:
    """«Hoy · 15:00», «Ayer · 18:02» o «20/12 · 10:15»."""
    now = time.time() if now is None else now
    d, today = time.localtime(t), time.localtime(now)
    days = (time.mktime(time.struct_time((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1)))
            - time.mktime(time.struct_time((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1)))) / 86400
    when = tr("Hoy") if round(days) == 0 else tr("Ayer") if round(days) == 1 else time.strftime("%d/%m", d)
    return f"{when} · {_clock(t)}"


def entries(timeline: dict, group: str = "session", now: float | None = None) -> list[dict]:
    """La línea de tiempo en el orden de la tira (lo antiguo a la izquierda): {kind: group|item|mark, …}.
    Las marcas van detrás de la acción en la que están (hito, ramas que nacen ahí, entregado/aprobado/compartido)."""
    out: list[dict] = []
    for s in reversed(timeline.get("sessions") or []):
        if group == "session":
            out.append({"kind": "group", "label": day_label(s["start"], now)})
        for h in reversed(s.get("hours") or []):
            if group == "hour":
                out.append({"kind": "group", "label": day_label(h["start"], now)})
            for it in reversed(h.get("items") or []):
                out.append({"kind": "item", "item": it})
                if it.get("milestone"):
                    out.append({"kind": "mark", "type": "milestone", "label": it["milestone"]["name"],
                                "note": it["milestone"].get("note", ""), "id": it["id"]})
                for b in it.get("branches") or []:
                    out.append({"kind": "mark", "type": "branch", "label": b["name"], "branch": b["id"],
                                "private": bool(b.get("auto")), "id": it["id"]})
                for m in it.get("marks") or []:
                    k = m.get("kind", "")
                    out.append({"kind": "mark", "type": k, "label": tr(MARK_NAME.get(k, k)), "id": it["id"]})
    return out


def summary(timeline: dict | None) -> str:
    """«Principal · 46 acciones · última: Viñeta −10 (16:30)»."""
    if not timeline:
        return tr("Sin documento abierto")
    b = timeline.get("branch") or {}
    n = sum(s.get("count", 0) for s in timeline.get("sessions") or [])
    if not n:
        return tr("{b} · aún no hay acciones").format(b=b.get("name") or tr("Principal"))
    last = None
    for s in timeline["sessions"]:
        for h in s.get("hours") or []:
            for it in h.get("items") or []:
                if it.get("current"):
                    last = it
                    break
            if last:
                break
        if last:
            break
    txt = (tr("{b} · {n} acción") if n == 1 else tr("{b} · {n} acciones")).format(b=b.get("name") or tr("Principal"),
                                                                                   n=n)
    if last:
        txt += tr(" · última: {a} ({t})").format(a=last["label"], t=_clock(last["t"]))
    return txt


# ---------------------------------------------------------------- piezas
def _btn(text: str, name: str = "hsAct", icon: str = "") -> QPushButton:
    b = QPushButton(tr(text))
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(I.icon(icon, 14, T.TEXT_SOFT))
    return b


@T.picture
def _placeholder(module: str, w: int = CARD_W, h: int = THUMB_H) -> QPixmap:
    """Sin vista previa del módulo: un bloque con el logo del módulo."""
    pm = QPixmap(w, h)
    pm.fill(QColor(T.SURFACE_3))
    p = QPainter(pm)
    try:
        ic = I.pixmap(module, 20, T.FAINT) if module in I.names() else I.pixmap("clock", 20, T.FAINT)
        p.drawPixmap((w - 20) // 2, (h - 20) // 2, ic)
    finally:
        p.end()
    return pm


class Card(QFrame):
    """Una acción de la tira: miniatura, nombre (×n si agrupa) y hora."""
    clicked = Signal(object, QPoint)

    def __init__(self, it: dict, thumb: bytes | None = None, parent=None):
        super().__init__(parent)
        self.it = it
        self.setObjectName("hsCard")
        self.setFixedWidth(CARD_W)
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        self.pic = QLabel()
        self.pic.setFixedSize(CARD_W, THUMB_H)
        pm = QPixmap()
        if thumb and pm.loadFromData(thumb):
            pm = pm.scaled(CARD_W, THUMB_H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        else:
            pm = _placeholder(it.get("module", ""))
        self.pic.setPixmap(pm)
        border = T.ACCENT if it.get("current") else T.LINE
        self.pic.setStyleSheet(f"border: {2 if it.get('current') else 1}px solid {border}; border-radius: 6px;")
        v.addWidget(self.pic)
        name = it["label"] + (f" ×{it['count']}" if it.get("count", 1) > 1 else "")
        self.name = QLabel()
        self.name.setObjectName("hsCardName")
        self.name.setProperty("current", "true" if it.get("current") else "false")
        self.name.setText(self.name.fontMetrics().elidedText(name, Qt.ElideRight, CARD_W))
        v.addWidget(self.name)
        k = QLabel(_clock(it["t"]) + (tr(" · guardado") if it.get("saved") else ""))
        k.setObjectName("hsK")
        v.addWidget(k)
        tip = [name, day_label(it["t"])]
        if it.get("undone"):
            tip.append(tr("Deshecho: se puede rehacer"))
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.45)
            self.setGraphicsEffect(eff)
        if not it.get("restorable", True):
            tip.append(tr("De esta acción ya solo queda el nombre"))
        if it.get("recipe"):
            tip.append(tr("Dentro de una receta de Academy"))
        self.setToolTip("\n".join(tip))

    def mousePressEvent(self, e):
        if e.button() in (Qt.LeftButton, Qt.RightButton):
            self.clicked.emit(self.it, e.globalPosition().toPoint())
            e.accept()
            return
        super().mousePressEvent(e)


class Mark(QWidget):
    """Hito, rama que nace aquí o entregado/aprobado/compartido: línea de color, círculo con icono y nombre."""
    clicked = Signal(object, QPoint)

    def __init__(self, m: dict, parent=None):
        super().__init__(parent)
        self.m = m
        self.color = MARK_COLOR.get(m["type"], T.OK)
        self.setFixedWidth(max(26, min(110, self.fontMetrics().horizontalAdvance(m["label"]) + 6)))
        tip = {"milestone": tr("Hito: {n}"), "branch": tr("Rama «{n}»"), }.get(m["type"], "{n}")
        txt = tip.format(n=m["label"])
        if m.get("note"):
            txt += "\n" + m["note"]
        if m["type"] == "branch":
            txt += "\n" + (tr("Privada: solo la ves tú") if m.get("private") else
                           tr("Con nombre: la ve el equipo al hacer check-in"))
        self.setToolTip(txt)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.color)
        w, h = self.width(), self.height()
        cx = w // 2
        p.fillRect(QRect(cx - 1, 0, 2, h - 40), c)
        bg = QColor(c)
        bg.setAlpha(34)
        p.setBrush(bg)
        p.setPen(c)
        p.drawEllipse(QRect(cx - 11, h - 38, 22, 22))
        p.drawPixmap(cx - 6, h - 33, I.pixmap(MARK_ICON.get(self.m["type"], "star"), 12, self.color))
        p.setPen(c)
        f = p.font()
        f.setPixelSize(10)
        p.setFont(f)
        p.drawText(QRect(0, h - 14, w, 14), Qt.AlignHCenter | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.m["label"], Qt.ElideRight, w))
        p.end()

    def mousePressEvent(self, e):
        self.clicked.emit(self.m, e.globalPosition().toPoint())


class Curtain(QWidget):
    """«Comparar con ahora»: las dos vistas una sobre otra con una cortina que se arrastra."""

    def __init__(self, before: QPixmap, after: QPixmap, parent=None):
        super().__init__(parent)
        self.a, self.b, self.pos = before, after, 0.5
        self.setMinimumSize(480, 320)
        self.setCursor(Qt.SplitHCursor)

    def set_pos(self, f: float):
        self.pos = max(0.0, min(1.0, f))
        self.update()

    def _rect(self) -> QRect:
        s = self.a.size().scaled(self.size(), Qt.KeepAspectRatio)
        return QRect((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s.width(), s.height())

    def paintEvent(self, _e):
        p = QPainter(self)
        r = self._rect()
        p.drawPixmap(r, self.b)
        cut = r.left() + int(r.width() * self.pos)
        p.setClipRect(QRect(r.left(), r.top(), cut - r.left(), r.height()))
        p.drawPixmap(r, self.a)
        p.setClipping(False)
        p.fillRect(QRect(cut - 1, r.top(), 2, r.height()), QColor(OLD.tone(self)))
        p.end()

    def mouseMoveEvent(self, e):
        r = self._rect()
        if r.width():
            self.set_pos((e.position().x() - r.left()) / r.width())

    mousePressEvent = mouseMoveEvent


# ---------------------------------------------------------------- la tira
class HistoryStrip(QFrame):
    """El desplegable con la tira de acciones del documento abierto en `env`."""
    closed = Signal()
    propose = Signal()                       # «Proponer al cliente» (Colab6, D-232)

    def __init__(self, cfg_dir: str, parent=None):
        super().__init__(parent)
        self.setObjectName("hsStrip")
        self.setProperty("assistantAvoid", True)     # = assistant_ui.AVOID: la mascota se sube encima
        self.setStyleSheet(QSS)
        self.cfg = cfg_dir
        self.env = ""
        self.group = "session"
        self.tl: dict | None = None
        self.fid: str | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 10)
        v.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        t = QLabel(tr("Historial"))
        t.setObjectName("hsTitle")
        top.addWidget(t)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        top.addLayout(self.chips)
        top.addStretch(1)
        seg = QFrame()
        seg.setObjectName("hsSeg")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)
        self.seg = {}
        for k, n in GROUPS:
            b = QPushButton(tr(n))
            b.setCheckable(True)
            b.setChecked(k == self.group)
            b.clicked.connect(lambda _=False, k=k: self.set_group(k))
            sl.addWidget(b)
            self.seg[k] = b
        top.addWidget(seg)
        self.b_mile = _btn("Marcar hito", icon="star")
        self.b_mile.clicked.connect(lambda: self.milestone())
        top.addWidget(self.b_mile)
        self.b_prop = _btn("Proponer al cliente", icon="send")
        self.b_prop.setToolTip(tr("Enseñar de 2 a 6 ramas al cliente para que elija"))
        self.b_prop.clicked.connect(self.propose.emit)
        top.addWidget(self.b_prop)
        x = QPushButton("×")
        x.setObjectName("hsClose")
        x.setToolTip(tr("Cerrar (Esc)"))
        x.clicked.connect(self.close_strip)
        top.addWidget(x)
        v.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("hsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        v.addWidget(self.scroll, 1)
        self.top, self.bot = top, QHBoxLayout()
        bot = self.bot
        self.k_old = QLabel("")
        self.k_old.setObjectName("hsK")
        bot.addWidget(self.k_old)
        bot.addStretch(1)
        self.k_now = QLabel(tr("Ahora"))
        self.k_now.setObjectName("hsK")
        bot.addWidget(self.k_now)
        self.space = QPushButton("")
        self.space.setObjectName("hsLink")
        self.space.setCursor(Qt.PointingHandCursor)
        self.space.clicked.connect(lambda: SL.open_settings("storage", "history_file"))
        bot.addWidget(self.space)
        v.addLayout(bot)
        self.short = False

    def resizeEvent(self, e):       # noqa: N802
        """En una pantalla baja, el espacio del archivo sube a la fila de arriba: las miniaturas salían cortadas, sin su nombre."""
        super().resizeEvent(e)
        short = self.height() < 216
        if short == self.short:
            return
        self.short = short
        (self.bot if short else self.top).removeWidget(self.space)
        if short:
            self.top.insertWidget(self.top.count() - 4, self.space)
        else:
            self.bot.addWidget(self.space)
        for w in (self.k_old, self.k_now):              # «Hoy» y «Ahora»: ya lo dicen el grupo y las horas
            w.setVisible(not short)
        self.layout().setContentsMargins(16, 6 if short else 12, 16, 4 if short else 10)
        self.layout().setSpacing(4 if short else 10)

    # -------------------------------------------------- datos
    def tracker(self):
        from history import live as HL
        return HL.tracker(self.env) if self.env else None

    def store(self):
        import history_shell as HSH
        return HSH.store()

    def load(self, env: str) -> None:
        self.env = env
        self.refresh()

    def refresh(self) -> None:
        trk, st = self.tracker(), self.store()
        self.tl, self.fid = None, None
        if trk is not None and st is not None:
            try:
                trk.flush()
                fid, _tok = trk.current()
                if fid:
                    self.fid = fid
                    self.tl = st.timeline(fid)
            except Exception:  # noqa: BLE001 — un historial dañado no tumba la vista
                import traceback
                traceback.print_exc()
        self._fill_chips()
        self._fill_row()
        self._fill_space()
        self.b_mile.setEnabled(bool(self.tl and self.tl.get("cursor")))
        from collab import proposal_render as PR
        self.b_prop.setVisible(PR.supported(self.env))
        self.b_prop.setEnabled(bool(self.fid))

    def _fill_chips(self) -> None:
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        st = self.store()
        if not (self.fid and st):
            return
        cur = (self.tl or {}).get("branch", {}).get("id")
        for b in st.branches(self.fid, archived=False):
            c = QPushButton(b["name"])
            c.setObjectName("hsChip")
            c.setCheckable(True)
            c.setChecked(b["id"] == cur)
            if b["auto"]:
                c.setToolTip(tr("Alternativa privada: nace al deshacer y seguir. Ponle nombre para que la vea el "
                                "equipo."))
            elif b.get("team"):
                c.setIcon(I.icon("send", 12, T.OK))
                c.setToolTip(tr("La ve el equipo (subida con el último check-in)"))
            else:
                c.setToolTip(tr("Con nombre: la verá el equipo en el próximo check-in"))
            c.clicked.connect(lambda _=False, bid=b["id"]: self.checkout(bid))
            c.setContextMenuPolicy(Qt.CustomContextMenu)
            c.customContextMenuRequested.connect(lambda _p, bb=b, cc=c: self._branch_menu(bb, cc))
            self.chips.addWidget(c)

    def _fill_row(self) -> None:
        row = QWidget()
        row.setObjectName("hsRow")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        st = self.store()
        es = entries(self.tl, self.group) if self.tl else []
        if not es:
            msg = (tr("Abre un documento para ver lo que has ido haciendo.") if not self.fid else
                   tr("Aún no hay acciones: lo que hagas saldrá aquí, una por paso (un arrastre = una acción)."))
            e = QLabel(msg)
            e.setObjectName("hsEmpty")
            h.addWidget(e)
            h.addStretch(1)
            self.k_old.setText("")
        else:
            first = next((x["item"] for x in es if x["kind"] == "item"), None)
            self.k_old.setText(day_label(first["t0"]).split(" · ")[0] if first else "")
            for x in es:
                if x["kind"] == "group":
                    col = QFrame()
                    col.setObjectName("hsGroupCol")
                    cl = QVBoxLayout(col)
                    cl.setContentsMargins(0, 0, 0, 0)
                    g = QLabel(x["label"])
                    g.setObjectName("hsGroup")
                    cl.addWidget(g)
                    cl.addStretch(1)
                    h.addWidget(col)
                elif x["kind"] == "item":
                    it = x["item"]
                    thumb = None
                    if it.get("thumb") and st is not None:
                        try:
                            thumb = st.thumb(it["id"])
                        except Exception:  # noqa: BLE001
                            thumb = None
                    c = Card(it, thumb)
                    c.clicked.connect(self._item_menu)
                    h.addWidget(c, 0, Qt.AlignTop)
                else:
                    m = Mark(x)
                    m.clicked.connect(self._mark_menu)
                    h.addWidget(m)
            h.addStretch(1)
        self.scroll.setWidget(row)
        QTimer.singleShot(0, lambda: self.scroll.horizontalScrollBar().setValue(
            self.scroll.horizontalScrollBar().maximum()))

    def _fill_space(self) -> None:
        try:
            import app_settings as AS
            import history_shell as HSH
            st = self.store()
            per, _tot = HSH.limits(self.cfg)
            used = st.file_bytes(self.fid) if (st and self.fid) else 0
            self.space.setText(tr("{u} / {t} · Ajustes ›").format(u=AS.human_size(used), t=AS.human_size(per)))
        except Exception:  # noqa: BLE001
            self.space.setText(tr("Ajustes ›"))

    def set_group(self, k: str) -> None:
        self.group = k
        for kk, b in self.seg.items():
            b.setChecked(kk == k)
        self._fill_row()

    # -------------------------------------------------- acciones
    def _item_menu(self, it: dict, pos: QPoint) -> None:
        m = QMenu(self)
        a = m.addAction(I.icon("back", 14), tr("Volver aquí"), lambda: self.goto(it["id"]))
        a.setEnabled(it.get("restorable", True) and not it.get("current"))
        a = m.addAction(I.icon("branch", 14), tr("Rama desde aquí"), lambda: self.branch_from(it["id"]))
        a.setEnabled(it.get("restorable", True))
        a = m.addAction(I.icon("compare", 14), tr("Comparar con ahora"), lambda: self.compare(it["id"]))
        can = bool(it.get("thumb")) and self._current_thumb() is not None and not it.get("current")
        a.setEnabled(can)
        if not can and not it.get("current"):
            a.setToolTip(tr("Este módulo aún no guarda vistas previas de cada paso"))
        if it.get("milestone"):
            m.addAction(I.icon("star", 14), tr("Quitar el hito"), lambda: self.remove_milestone(it["id"]))
        else:
            m.addAction(I.icon("star", 14), tr("Marcar como hito"), lambda: self.milestone(it["id"]))
        m.exec(pos)

    def _mark_menu(self, mk: dict, pos: QPoint) -> None:
        if mk["type"] == "branch":
            self.checkout(mk["branch"])
        elif mk["type"] == "milestone":
            m = QMenu(self)
            m.addAction(I.icon("back", 14), tr("Volver aquí"), lambda: self.goto(mk["id"]))
            m.addAction(I.icon("x", 14), tr("Quitar el hito"), lambda: self.remove_milestone(mk["id"]))
            m.exec(pos)

    def _branch_menu(self, b: dict, chip: QPushButton) -> None:
        m = QMenu(self)
        a = m.addAction(I.icon("compare", 14), tr("Comparar con lo de ahora"), lambda: self.compare_branch(b))
        a.setEnabled(b.get("head") is not None and b["id"] != ((self.tl or {}).get("branch") or {}).get("id"))
        m.addAction(tr("Cambiar el nombre…"), lambda: self.rename_branch(b))
        a = m.addAction(tr("Hacer principal"), lambda: self._do(lambda st: st.set_main(b["id"])))
        a.setEnabled(not b["is_main"])
        a = m.addAction(tr("Archivar"), lambda: self._do(lambda st: st.archive_branch(b["id"])))
        a.setEnabled(not b["is_main"])
        a = m.addAction(I.icon("trash", 14), tr("Eliminar…"), lambda: self.delete_branch(b))
        a.setEnabled(not b["is_main"])
        m.exec(chip.mapToGlobal(QPoint(0, chip.height())))

    def _do(self, fn) -> None:
        st = self.store()
        if st is None:
            return
        try:
            fn(st)
        except Exception as e:  # noqa: BLE001
            self._info(claro(e))
        self.refresh()

    def goto(self, aid: int) -> bool:
        trk = self.tracker()
        ok = bool(trk and trk.goto(aid))
        self.refresh()
        return ok

    def checkout(self, bid: str) -> bool:
        trk = self.tracker()
        ok = bool(trk and trk.checkout(bid))
        self.refresh()
        return ok

    def branch_from(self, aid: int, name: str | None = None) -> str | None:
        st, trk = self.store(), self.tracker()
        if not (st and trk and self.fid):
            return None
        if name is None:
            name = self._ask_text(tr("Rama desde aquí"), tr("Nombre de la rama (vacío = «Alternativa n», privada):"))
            if name is None:
                return None
        bid = st.new_branch(self.fid, aid, name.strip())
        trk.checkout(bid)
        self.refresh()
        return bid

    def rename_branch(self, b: dict, name: str | None = None) -> None:
        if name is None:
            name = self._ask_text(tr("Cambiar el nombre"), tr("Nombre de la rama (con nombre la ve el equipo):"),
                                  b["name"])
        if name and name.strip():
            self._do(lambda st: st.rename_branch(b["id"], name.strip()))

    def delete_branch(self, b: dict, ask: bool = True) -> bool:
        st = self.store()
        if st is None:
            return False
        plan = st.delete_plan(b["id"])
        if not plan["ok"]:
            self._info(plan["reason"])
            return False
        import app_settings as AS
        txt = tr("Se eliminan {n} acciones que solo están en «{b}» y se liberan {s}. Lo común con otras ramas, lo "
                 "aprobado, lo compartido y los hitos se quedan.").format(
            n=plan["actions"], b=b["name"], s=AS.human_size(plan["bytes"]))
        if ask and not self._ask(tr("Eliminar la rama"), txt):
            return False
        self._do(lambda s: s.delete_branch(b["id"]))
        return True

    def milestone(self, aid: int | None = None, name: str | None = None) -> int | None:
        st = self.store()
        if not (st and self.fid):
            return None
        if name is None:
            name = self._ask_text(tr("Marcar hito"), tr("Nombre del hito:"))
        if not name or not name.strip():
            return None
        out = st.add_milestone(self.fid, name.strip(), aid)
        self.refresh()
        return out

    def remove_milestone(self, aid: int) -> None:
        """«Quitar el hito»: los puestos a mano en esa acción. Los de un módulo (una instantánea de Studio) se quitan
        allí, al borrarla."""
        st = self.store()
        if st is None:
            return
        if not st.remove_milestone(aid) and any(m["action"] == aid for m in st.milestones(self.fid)):
            self._info(tr("Este hito es de una instantánea de Studio: se quita al borrar la instantánea."))
        self.refresh()

    def _current_thumb(self):
        st = self.store()
        cur = (self.tl or {}).get("cursor")
        if not (st and cur):
            return None
        try:
            return st.thumb(cur)
        except Exception:  # noqa: BLE001
            return None

    def compare(self, aid: int) -> None:
        self._compare(aid, tr("Comparar con ahora"),
                      [("Volver aquí", "back", lambda: self.goto(aid)),
                       ("Rama desde aquí", "branch", lambda: self.branch_from(aid))])

    def compare_branch(self, b: dict) -> None:
        """La cabeza de otra rama frente a lo de ahora; desde ahí, cambiar a ella o traer su estado a esta."""
        if b.get("head") is None:
            return
        self._compare(b["head"], tr("«{b}» frente a lo de ahora").format(b=b["name"]),
                      [("Cambiar a esta rama", "branch", lambda: self.checkout(b["id"])),
                       ("Traer su estado aquí", "back", lambda: self.goto(b["head"]))])

    def _compare(self, aid: int, title: str, buttons) -> None:
        st = self.store()
        a, b = (st.thumb(aid) if st else None), self._current_thumb()
        pa, pb = QPixmap(), QPixmap()
        if not (a and b and pa.loadFromData(a) and pb.loadFromData(b)):
            self._info(tr("Este módulo aún no guarda vistas previas de cada paso."))
            return
        d = QDialog(self)
        d.setWindowTitle(title)
        d.setStyleSheet(f"QDialog {{ background: {T.SURFACE}; }}")
        lay = QVBoxLayout(d)
        cur = Curtain(pa, pb)
        lay.addWidget(cur, 1)
        s = QSlider(Qt.Horizontal)
        s.setRange(0, 100)
        s.setValue(50)
        s.valueChanged.connect(lambda val: cur.set_pos(val / 100))
        lay.addWidget(s)
        row = QHBoxLayout()
        for text, icon, fn in buttons:
            b_ = _btn(text, icon=icon)
            b_.clicked.connect(lambda _=False, f=fn: (d.accept(), f()))
            row.addWidget(b_)
        b3 = _btn("Salir de comparar")
        b3.clicked.connect(d.reject)
        row.addStretch(1)
        row.addWidget(b3)
        lay.addLayout(row)
        d.resize(720, 520)
        d.exec()

    # -------------------------------------------------- preguntas (sustituibles en pruebas)
    def _ask_text(self, title: str, label: str, text: str = "") -> str | None:
        v, ok = QInputDialog.getText(self, title, label, text=text)
        return v if ok else None

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def _info(self, text: str) -> None:
        QMessageBox.information(self, tr("Historial"), text)

    def close_strip(self) -> None:
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_strip()
            return
        super().keyPressEvent(e)


class HistoryBar(QFrame):
    """La barra fina de abajo: «Historial ▴» y el resumen de la rama a la izquierda (solo donde hay historial) y
    «Colaboración ▴» a la derecha (siempre, Colab7)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hsBar")
        self.setStyleSheet(QSS)
        self.setFixedHeight(32)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(10)
        import shell_shortcuts_ui as SSU
        self.home = SSU.HomeButton()                  # «Inicio» (D-462): siempre, lo primero
        h.addWidget(self.home)
        self.btn = QPushButton(tr("Historial ▴"))
        self.btn.setObjectName("hsBtn")
        self.btn.setCheckable(True)
        self.btn.setIcon(I.icon("clock", 14, T.ACCENT_HOVER))
        self.btn.setToolTip(tr("Lo que has ido haciendo en este documento ({k})").format(k=SHORTCUT))
        self.btn.setCursor(Qt.PointingHandCursor)
        h.addWidget(self.btn)
        self.sum = QLabel("")
        self.sum.setObjectName("hsSum")
        h.addWidget(self.sum, 1)
        h.addStretch(0)                               # sin historial (Library…), Colaboración sigue a la derecha
        import collab_ui as CU
        import recent_works_ui as RWU
        self.works = RWU.BarButton()                  # «Últimos trabajos ▴» (D-451): siempre, junto a Atajos
        h.addWidget(self.works)
        self.shortcuts = SSU.BarButton()              # «Atajos ▴» (D-443): siempre, junto a Colaboración
        h.addWidget(self.shortcuts)
        self.collab = CU.CollabButton()
        h.addWidget(self.collab)
        app = QApplication.instance()
        if app is not None and app.property("inputMode") in ("pen", "touch"):
            self.set_input(app.property("inputMode"))

    def set_input(self, mode: str) -> None:
        """En Lápiz y Táctil la barra y sus botones crecen: antes, tres salían cortados."""
        import collab_ui as CU
        import shell_bars as SB
        h = SB.MIN_HIT.get(mode, 0)
        self.setFixedHeight(h + 10 if h else 32)
        big = f"\nQPushButton {{ min-height: {h}px; height: {h}px; font-size: 14px; }}" if h else ""
        named = big.replace("QPushButton", "QPushButton#cbBtn")
        self.setStyleSheet(QSS + big.replace("QPushButton", "QPushButton#hsBtn"))
        for b in (self.home, self.works, self.shortcuts):
            b.setStyleSheet(CU.QSS + named)
            b.setFixedHeight(h + 2 if h else 26)
        self.collab.setStyleSheet(CU.BTN_QSS + named)
        self.collab.set_open(self.collab.btn.isChecked())

    def set_narrow(self, on: bool) -> None:
        """Ventana estrecha: los botones se quedan en icono."""
        self.btn.setText("" if on else (tr("Historial ▾") if self.btn.isChecked() else tr("Historial ▴")))
        self.home.set_narrow(on)
        self.works.set_narrow(on)
        self.shortcuts.set_narrow(on)
        self.collab.set_narrow(on)


# ---------------------------------------------------------------- enganche al Shell
class Host(QObject):
    """Barra + tira para el Shell. `install` la crea; la barra sale siempre con «Colaboración ▴» y «Historial ▴» solo en
    los módulos con historial (no en Library, Ajustes ni los espacios)."""
    seenReady = Signal(object)
    SCREENS = ("library_screen", "settings_screen", "links_screen", "modules_screen", "collab_screen", "spaces")
    frame = None         # el marco nuevo (`shell_frame.Frame`) cuando está encendido: la barra no sale y él dice dónde va la tira
    SEEN_MS = 15000      # el número de Colaboración se repasa cada 15 s (y al cambiar de archivo o de módulo)

    def __init__(self, shell, cfg_dir: str, column):
        super().__init__(shell)
        self.shell, self.cfg = shell, cfg_dir
        shell.installEventFilter(self)
        self.bar = HistoryBar()
        self.column = column
        column.addWidget(self.bar)
        self.strip = HistoryStrip(cfg_dir, shell)
        self.strip.hide()
        self.strip.closed.connect(lambda: self.bar.btn.setChecked(False))
        self.strip.propose.connect(self.propose)
        self.propose_sheet = None
        import collab_ui as CU
        self.collab_panel = CU.CollabPanel(cfg_dir, shell)
        self.collab_panel.hide()
        self.collab_panel.closed.connect(lambda: self.bar.collab.set_open(False))
        self.collab_panel.propose.connect(lambda: (self.show_collab(False), self.propose()))
        self.collab_panel.see_all.connect(self.see_all)
        self.bar.home.clicked.connect(self.go_home)
        self.bar.collab.clicked.connect(lambda: self.show_collab(not self.collab_panel.isVisible()))
        self.bar.btn.toggled.connect(lambda _on: self.bar.set_narrow(self.narrow))
        self.narrow = False
        self.screen = False
        self.fid = None
        self.sync = False                     # pruebas: el resumen en el mismo hilo
        self._marked_fid = None
        self.seenReady.connect(self._seen_ready)
        self._seen = QTimer(self.bar)
        self._seen.setInterval(self.SEEN_MS)
        self._seen.timeout.connect(self.update_collab)
        self._seen.start()
        self._watched = None
        self._watch_stack()
        self.bar.btn.toggled.connect(self.show_strip)
        self.env = ""
        self._timer = QTimer(self.bar)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.refresh)
        # lo abierto cambia sin acciones (otra foto, otro documento): un repaso ligero mientras la barra se ve
        self._poll = QTimer(self.bar)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self.refresh)
        self.bar.hide()
        try:
            from actions import bind as AB
            AB.add_listener(self._on_action)
        except Exception:  # noqa: BLE001
            pass

    def eventFilter(self, obj, e):
        if obj is self.shell and e.type() == QEvent.Resize:
            import collab_ui as CU
            narrow = self.shell.width() < CU.NARROW
            if narrow != self.narrow:
                self.narrow = narrow
                self.bar.set_narrow(narrow)
                if self.collab_panel.isVisible():
                    QTimer.singleShot(0, self._mascot)
            if self.collab_panel.isVisible():
                QTimer.singleShot(0, self._fit_collab)
        if obj is self.shell and e.type() == QEvent.Resize and self.strip.isVisible():
            QTimer.singleShot(0, self.place)
        if obj is self.shell and e.type() == QEvent.Resize and self.propose_sheet is not None \
                and self.propose_sheet.isVisible():
            import proposals_ui as PU
            QTimer.singleShot(0, lambda: PU.place(self, self.propose_sheet))
        return False

    def _on_action(self, _aid: str, phase: str = "after") -> None:
        if phase == "after":
            self._timer.start()

    def to_bottom(self) -> None:
        """La barra, la última de la columna: lo que se añade a la columna después (la zona de trabajo, avisos) va
        encima de ella, como en la maqueta C."""
        col = self.column
        i = col.indexOf(self.bar)
        if 0 <= i != col.count() - 1:
            col.removeWidget(self.bar)
            col.addWidget(self.bar)

    def _watch_stack(self) -> None:
        """Escucha qué hay en la zona de trabajo. La barra se instala antes de que exista `shell.stack`: se engancha
        la primera vez que la hay."""
        stack = getattr(self.shell, "stack", None)
        if stack is None or stack is self._watched or not hasattr(stack, "currentChanged"):
            return
        self._watched = stack
        stack.currentChanged.connect(lambda _i: self._screen_changed())
        # Library y compañía se crean y se ponen en el mismo paso: `shell.library_screen` aún no existe al avisar
        stack.currentChanged.connect(lambda _i: QTimer.singleShot(0, self._screen_changed))

    def on_switch(self, env: str) -> None:
        self._watch_stack()
        self.env = env if env in TRACKED else ""
        self.screen = self._on_screen()
        self._mark_home()
        if self.propose_sheet is not None:
            self.propose_sheet.hide()
        self.to_bottom()
        self.bar.setVisible(self.frame is None)
        self._sync_history()
        self.refresh()
        self.update_collab()

    def _screen_changed(self) -> None:
        """Library, Ajustes, Enlaces… ocupan la zona de trabajo: sin «Historial ▴» (Colaboración sigue)."""
        self.screen = self._on_screen()
        self._mark_home()
        if self.screen and self.propose_sheet is not None:
            self.propose_sheet.hide()
        self._sync_history()
        self.update_collab()
        self._mascot()                              # Ajustes, Library…: la mascota se aparta de lo que marcan
        if self.collab_panel.isVisible():           # lo del archivo abierto solo donde hay uno
            self.show_collab(True)

    def go_home(self) -> None:
        import shell_welcome_host as WH
        WH.home(self.shell)
        self._mark_home()

    def _mark_home(self) -> None:
        """«Inicio» marcado mientras se ve la pantalla de inicio."""
        try:
            import shell_welcome_host as WH
            self.bar.home.setChecked(WH.is_shown(self.shell))
        except Exception:  # noqa: BLE001 — un Shell de pruebas a medias
            self.bar.home.setChecked(False)

    def _on_screen(self) -> bool:
        st = getattr(self.shell, "stack", None)
        cur = st.currentWidget() if st is not None and hasattr(st, "currentWidget") else None
        return any(cur is not None and cur is getattr(self.shell, n, None) for n in self.SCREENS)

    def _sync_history(self) -> None:
        on = bool(self.env) and not self.screen
        self.bar.btn.setVisible(on)
        self.bar.sum.setVisible(on)
        if on:
            self._poll.start()
        else:
            self._poll.stop()
            self.show_strip(False)

    def history_on(self) -> bool:
        return bool(self.env) and not self.screen

    def refresh(self) -> None:
        if not self.history_on() or (self.bar.isHidden() and self.frame is None):
            return
        try:
            from history import live as HL
            import history_shell as HSH
            trk, st = HL.tracker(self.env), HSH.store()
            tl = None
            fid = None
            if trk is not None and st is not None:
                fid, _ = trk.current()
                tl = st.timeline(fid) if fid else None
            self.bar.sum.setText(summary(tl))
            if fid != self.fid:
                self.fid = fid
                self.update_collab()              # otro archivo: lo suyo queda visto
        except Exception:  # noqa: BLE001
            self.bar.sum.setText("")
        if self.strip.isVisible():
            self.strip.load(self.env)

    # -------------------------------------------------- Colaboración (Colab7)
    def _file(self) -> tuple[str, str | None, str]:
        """(ruta, fid, nombre) del documento abierto con historial, o ("", None, "")."""
        if not self.history_on() or not self.fid:
            return "", None, ""
        try:
            import collab_ui as CU
            import history_shell as HSH
            frow = HSH.store().file(self.fid)
            return CU.path_of(frow), self.fid, frow.get("name") or ""
        except Exception:  # noqa: BLE001
            return "", None, ""

    def update_collab(self) -> None:
        """El número y el punto, en un hilo (nunca frena la barra); abrir un archivo da lo suyo por visto."""
        from collab import seen as SN
        path, fid, _name = self._file()
        mark = path if fid and fid != self._marked_fid else ""
        self._marked_fid = fid

        def work():
            if mark:
                SN.mark(self.cfg, mark)
            return SN.summary(self.cfg)
        if self.sync:
            self._seen_ready(work())
            return
        import threading
        threading.Thread(target=lambda: self.seenReady.emit(work()), name="collab-seen", daemon=True).start()

    def _seen_ready(self, summ: dict) -> None:
        import collab_ui as CU
        self.bar.collab.apply(CU.button_state(summ, CU.exists(self.cfg)))
        self.bar.collab.set_narrow(self.narrow)

    def show_collab(self, on: bool) -> None:
        import collab_ui as CU
        from collab import proposal_render as PR
        if not on:
            self.collab_panel.hide()
            st = getattr(self.shell, "stack", None)
            if st is not None and self._dock is not None:
                st.show()
            self.bar.collab.set_open(False)
            if self.strip.isVisible():
                self.place()
            self._mascot()
            return
        path, fid, name = self._file()
        self.collab_panel.load(path, fid, name, can_propose=PR.supported(self.env) and bool(fid))
        if self.dock() is None:                      # sin la zona de trabajo del Shell: flotante (pruebas sueltas)
            CU.place(self, self.collab_panel)
        self.collab_panel.show()
        self._fit_collab()
        self.collab_panel.raise_()
        self.collab_panel.setFocus()
        self.bar.collab.set_open(True)
        if self.strip.isVisible():
            self.place()
        self._mascot()
        self.update_collab()

    _dock = None

    def dock(self):
        """Colab7: el panel es una columna a la derecha de la zona de trabajo, de arriba abajo, y la zona de trabajo
        se acorta (no tapa herramientas ni lienzo). La primera vez, `shell.stack` pasa a una caja con el panel a su
        derecha, en el mismo sitio de su layout. None si el Shell no tiene esa zona."""
        if self._dock is not None:
            return self._dock
        st = getattr(self.shell, "stack", None)
        par = st.parentWidget() if st is not None else None
        lay = par.layout() if par is not None else None
        i = lay.indexOf(st) if lay is not None else -1
        if i < 0:
            return None
        stretch = lay.stretch(i) if hasattr(lay, "stretch") else 1
        box = QWidget()
        box.setObjectName("cbDock")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        lay.removeWidget(st)
        lay.insertWidget(i, box, stretch or 1)
        h.addWidget(st, 1)
        shown = self.collab_panel.isVisible()
        self.collab_panel.setParent(box)
        self.collab_panel.set_docked(True)
        h.addWidget(self.collab_panel)
        if not shown:
            self.collab_panel.hide()                 # cerrado hasta que se abra (al enseñar la ventana no sale solo)
        box.show()                                   # lo que entra tarde en un layout no siempre se enseña solo
        st.show()
        self._dock = box
        return box

    mode = ""          # "column" (al lado), "over" (encima del panel derecho del módulo) o "full" (< 1100 px)

    def _fit_collab(self) -> None:
        """Dónde va el panel, sin agrandar nunca la ventana:
        - «column»: columna al lado de la zona de trabajo, que se acorta (Colab7), si el módulo cabe;
        - «over»: si no cabe, con su ancho y encima del lado derecho del módulo (su panel de propiedades),
          nunca del lienzo entero ni de las herramientas de la izquierda;
        - «full»: solo con la ventana de verdad estrecha (< 1100 px), ocupa la zona de trabajo."""
        import collab_ui as CU
        p, st = self.collab_panel, getattr(self.shell, "stack", None)
        if self._dock is None:
            if p.isVisible():
                CU.place(self, p)
            return
        if not p.isVisible():
            return
        if self.frame is not None:
            self.fit_floating()
            if self.strip.isVisible():
                self.place()
            return
        h = self._dock.layout()
        mode = "full" if self.narrow else "column" if self.collab_fits() else "over"
        if mode == "over":
            if h.indexOf(p) >= 0:
                h.removeWidget(p)                    # fuera del layout: encima, a la derecha
            st.show()
            self._place_over()
        else:
            if h.indexOf(p) < 0:
                h.addWidget(p)
            if mode == "full":
                p.setMinimumWidth(0)
                p.setMaximumWidth(16777215)
                st.hide()
            else:
                p.setMinimumWidth(1)                 # si se estrecha la ventana, cede (y se vuelve a decidir)
                p.setMaximumWidth(CU.PANEL_W)
                st.show()
        self.mode = mode
        p.raise_()
        if self.strip.isVisible():
            self.place()
        self._mascot()

    def fit_floating(self) -> None:
        """Con el marco nuevo, Colaboración es un panel suelto: 16 px por fuera y 8 hasta el trabajo, que se estrecha."""
        import collab_ui as CU
        p, box = self.collab_panel, self._dock
        if box is None:
            return
        free, h = self.frame is not None, box.layout()
        home = self.frame.root if free else box           # suelto baja hasta los grupos, también junto a la tira del Historial
        if p.parentWidget() is not home:
            seen = p.isVisible()
            p.setParent(home)
            p.setVisible(seen)
        if p.property("docked") is free:
            p.set_docked(not free)
        if not p.isVisible() or not free:
            if h.contentsMargins().right():
                h.setContentsMargins(0, 0, 0, 0)
            if p.isVisible():
                self._fit_collab()
            return
        self.mode = "full" if self.narrow else "column" if self.collab_fits() else "over"
        if h.indexOf(p) >= 0:
            h.removeWidget(p)
        self.shell.stack.setVisible(self.mode != "full")
        h.setContentsMargins(0, 0, CU.PANEL_W + 24 if self.mode == "column" else 0, 0)
        w = box.width() - 32 if self.mode == "full" else min(CU.PANEL_W, box.width() - 32)
        f = self.frame
        p.setMinimumWidth(0)
        p.setMaximumWidth(16777215)
        p.setGeometry(home.width() - w - 16, f.top, w, max(120, home.height() - f.top - f.low))
        p.raise_()

    def _place_over(self) -> None:
        import collab_ui as CU
        box, p = self._dock, self.collab_panel
        w = min(CU.PANEL_W, box.width())
        p.setMinimumWidth(w)
        p.setMaximumWidth(w)
        p.setGeometry(box.width() - w, 0, w, box.height())
        p.raise_()

    def see_all(self) -> None:
        """«Ver todo ›» del panel: la pantalla Colaboración en la zona de trabajo."""
        self.show_collab(False)
        import collab_screen as CS
        CS.show(self.shell)

    def collab_fits(self) -> bool:
        """¿Cabe la columna junto al módulo sin agrandar la ventana? La zona de trabajo (`shell.stack`) no baja del
        mínimo del módulo que se ve (`shell_fit`); plegar sus paneles no da sitio (su mínimo es el de la vista)."""
        import collab_ui as CU
        st = getattr(self.shell, "stack", None)
        if st is None or self._dock is None:
            return True
        w = st.currentWidget()
        need = max(st.minimumSizeHint().width(), w.minimumSizeHint().width() if w is not None else 0)
        return self._dock.width() >= need + CU.PANEL_W + (24 if self.frame is not None else 0)

    def _mascot(self) -> None:
        """La mascota se aparta a la izquierda del panel; con el panel a todo el ancho, se oculta."""
        a = getattr(self.shell, "assistant", None)
        if a is None:
            return
        if self.collab_panel.isVisible() and self.mode == "full":
            a.hide()
            return
        try:
            import assistant_ui as AU
            AU.refresh(self.shell)
        except Exception:  # noqa: BLE001
            pass
        if hasattr(a, "_place"):
            QTimer.singleShot(0, a._place)

    def propose(self):
        """«Proponer al cliente» del documento abierto (Studio, Graphics o Vector)."""
        import proposals_ui as PU
        self.show_strip(False)
        return PU.open_sheet(self, self.env)

    def toggle(self) -> None:
        if self.env:
            self.bar.btn.setChecked(not self.bar.btn.isChecked())

    def show_strip(self, on: bool) -> None:
        if not on or not self.env:
            self.strip.hide()
            if self.bar.btn.isChecked():
                self.bar.btn.blockSignals(True)
                self.bar.btn.setChecked(False)
                self.bar.btn.blockSignals(False)
            return
        self.place()
        self.strip.load(self.env)
        self.strip.show()
        self.strip.raise_()
        self.strip.setFocus()

    def place(self) -> None:
        """Encima de la barra, de lado a lado de la columna del Shell (hasta el panel de Colaboración si está)."""
        if self.frame is not None:
            self.strip.setGeometry(self.frame.strip_rect())
            return
        g = self.bar.mapTo(self.shell, QPoint(0, 0))
        w = self.bar.width()
        if self.collab_panel.isVisible():
            w = self.collab_panel.mapTo(self.shell, QPoint(0, 0)).x() - g.x()
        self.strip.setGeometry(g.x() + 8, g.y() - STRIP_H - 6, max(320, w - 16), STRIP_H)


def install(shell, column, cfg_dir: str) -> Host:
    """Barra abajo de la columna del Shell, tira y Ctrl+Alt+Z (también Ctrl+K «Historial…»)."""
    from PySide6.QtGui import QKeySequence, QShortcut
    host = Host(shell, cfg_dir, column)
    shell.history_host = host
    import shell_shortcuts_ui as SSU
    SSU.install(shell, cfg_dir)
    import recent_works_ui as RWU
    RWU.install(shell, cfg_dir)
    sc = QShortcut(QKeySequence(SHORTCUT), shell)
    sc.setContext(Qt.WindowShortcut)
    sc.activated.connect(host.toggle)
    try:
        from actions import bind as AB, registry as R
        AB.bind(R.SHELL, {"shell.history.toggle": host.toggle,
                          "shell.history.milestone": lambda: (host.show_strip(True), host.strip.milestone())})
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    return host
