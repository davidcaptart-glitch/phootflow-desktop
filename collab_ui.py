"""«Colaboración ▴» (maqueta APROBADA Colab7, D-233): botón abajo a la derecha de la barra del Shell y su panel.

El botón sale en todos los módulos, Library y los espacios (la barra de `history_ui`; «Historial ▴» solo donde hay
historial). Número = lo nuevo sin ver (`collab.seen`: respuestas, comentarios, menciones, enlaces que caducan en 7
días y accesos pendientes de quitar; lo tuyo nunca cuenta); «99+» desde cien. Sin número pero con algo que espera tu
decisión: un punto. Sin `colab.db`: apagado y sin número; al pulsarlo, «Aún no compartes nada aquí». Abierto: borde
magenta y ▾. Abrir el panel da lo nuevo por visto; abrir un archivo, lo suyo (`Host`, en `history_ui`). Con la
ventana estrecha (< `NARROW` px) los botones se quedan en icono.

El panel (lo que dibuja Colab7; «Ver todo ›» abre la pantalla Colaboración, `collab_screen`): «Nuevo desde la
última vez», y del archivo abierto «Compartido en», «Selección», «Revisión» y «Comentarios» (responder y resolver,
en local). Lo que lee sale de `colab.db` sin tocar nada (`file_view`); el resumen se pide en un hilo.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

import icons as I
import settings_link as SL
import theme as T

tr = SL.tr
NARROW = 1100
PANEL_W = 380
PANEL_H = 560
COLORS = ("#C79BFF", "#5FB4FF", "#4cc38a", "#e8b04a", "#FF6BB0", "#9b6bff")
THEME_FIXED = ("COLORS",)      # datos, no aspecto: iguales de noche y de día

QSS = f"""
QFrame#cbPanel {{ background: #0B0E15; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QFrame#cbPanel[docked="true"] {{ border: 0; border-left: 1px solid {T.LINE}; border-radius: 0; }}
QFrame#cbHead {{ border: 0; border-bottom: 1px solid {T.LINE}; background: transparent; }}
QLabel {{ background: transparent; color: {T.TEXT}; }}
QLabel#cbTitle {{ color: {T.lit()}; font-size: 13.5px; font-weight: 700; }}
QLabel#cbSec {{ color: {T.MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 0.4px; }}
QLabel#cbText {{ color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QLabel#cbK {{ color: {T.MUTED}; font-size: 11px; }}
QLabel#cbOk {{ color: {T.OK}; font-size: 12px; }}
QLabel#cbWarn {{ color: {T.WARN}; font-size: 12px; }}
QFrame#cbRow {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#cbRow[new="true"] {{ border-color: rgba(245,13,138,102); }}
QPushButton#cbLink {{ border: 0; background: transparent; color: {T.ACCENT_HOVER}; font-size: 11.5px;
    font-weight: 600; padding: 0; }}
QPushButton#cbLink:hover {{ color: {T.lit()}; }}
QPushButton#cbX {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 13px; padding: 0 4px; }}
QPushButton#cbX:hover {{ color: {T.lit()}; }}
QLineEdit {{ height: 28px; padding: 0 9px; border-radius: 8px; border: 1px solid #34405A; background: {T.SURFACE};
    color: {T.lit()}; font-size: 12px; }}
QScrollArea {{ background: transparent; border: 0; }}
QWidget#cbBody {{ background: transparent; }}
"""

BTN_QSS = f"""
QPushButton#cbBtn {{ height: 24px; min-height: 24px; padding: 0 10px; border-radius: 7px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#cbBtn:hover {{ color: {T.lit()}; border-color: {T.EDGE_HOVER}; }}
QPushButton#cbBtn:checked {{ border-color: {T.ACCENT}; background: {T.SURFACE_3}; color: {T.lit()}; }}
QPushButton#cbBtn[off="true"] {{ color: {T.FAINT}; }}
QLabel#cbBadge {{ background: {T.ACCENT_FILL}; color: {T.WHITE}; border-radius: 8px; font-size: 10.5px; font-weight: 700;
    padding: 0 5px; min-width: 6px; }}
QLabel#cbDot {{ background: {T.ACCENT}; border-radius: 4px; }}
"""


# ---------------------------------------------------------------- datos (sin widgets)
def badge_text(n: int) -> str:
    return "" if n <= 0 else ("99+" if n > 99 else str(n))


def exists(cfg_dir: str) -> bool:
    from collab import seen as SN
    return os.path.isfile(SN.db_path(cfg_dir))


def button_state(summary: dict, has_db: bool) -> dict:
    """{badge, dot, tip, off} del botón."""
    if not has_db:
        return {"badge": "", "dot": False, "off": True, "tip": tr("Aún no compartes nada aquí")}
    n = summary.get("count", 0)
    dec = summary.get("decide", 0)
    if n:
        tip = summary.get("text") or ""
    elif dec:
        tip = tr("1 cosa espera tu decisión") if dec == 1 else tr("{n} cosas esperan tu decisión").format(n=dec)
    else:
        tip = tr("Nada nuevo")
    return {"badge": badge_text(n), "dot": not n and bool(summary.get("dot")), "off": False, "tip": tip}


def ago(t: float | None, now: float | None = None) -> str:
    if not t:
        return ""
    now = time.time() if now is None else now
    d = now - t
    if d < 60:
        return tr("ahora")
    if d < 3600:
        return tr("hace {n} min").format(n=int(d // 60))
    a, b = time.localtime(t), time.localtime(now)
    if a.tm_yday == b.tm_yday and a.tm_year == b.tm_year:
        return tr("hace {n} h").format(n=int(d // 3600)) if d < 6 * 3600 else time.strftime("hoy %H:%M", a)
    return time.strftime("%d/%m", a)


def new_rows(items: list[dict], now: float | None = None) -> list[dict]:
    """«Nuevo desde la última vez»: {who, text, ctx} de lo que aún no has visto, lo más reciente arriba."""
    out = []
    for it in sorted((x for x in items if not x["seen"]), key=lambda x: -(x.get("at") or 0)):
        k, body = it["kind"], (it.get("text") or "").strip().replace("\n", " ")
        short = body[:60] + ("…" if len(body) > 60 else "")
        text = {"reply": tr("Respondió: «{t}»").format(t=short),
                "comment": tr("Comentó: «{t}»").format(t=short),
                "mention": tr("Te mencionó en un comentario"),
                "expiring": body or tr("El enlace caduca pronto"),
                "pending": tr("Pendiente de quitar el acceso")}[k]
        when = ago(it.get("at"), now) if k not in ("expiring",) else ""
        ctx = " · ".join(x for x in (it.get("title") or "", when) if x)
        out.append({"who": it.get("who") or "", "text": text, "ctx": ctx, "kind": k, "decide": it.get("decide")})
    return out


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)) if p else ""


def file_view(cfg_dir: str, path: str = "", fid: str | None = None, now: float | None = None) -> dict:
    """Lo del archivo abierto, de `colab.db` y sin tocar nada: {shared, selection, reviews, comments}."""
    out = {"shared": [], "selection": [], "reviews": [], "comments": []}
    if not exists(cfg_dir):
        return out
    from collab import review as RV
    from collab.transport import drive as LD
    rv = RV.Reviews.for_cfg(cfg_dir)
    try:
        st = rv.st
        tables = {r["name"] for r in st.q("select name from sqlite_master where type = 'table'")}
        key = _norm(path)
        links = LD.Links(st)
        seen_links = set()

        def add_link(origin, link_id):
            rec = links.find(origin, link_id) if origin and link_id else None
            if rec and rec["id"] not in seen_links:
                seen_links.add(rec["id"])
                out["shared"].append({"title": rec["title"], "kind": LD.KINDS.get(rec["kind"], rec["kind"]),
                                      "url": rec.get("url") or "", "state": LD.status(rec, now)["label"],
                                      "proposal": None})
        if key and "inbox_item" in tables:
            for r in st.q("select * from inbox_item order by received"):
                if key in (_norm(r["path"]), _norm(r["shown"])):
                    add_link(r["origin"], r["link_id"])
        if key and "selection_item" in tables:
            for r in st.q("select si.*, s.origin, s.link_id, s.title stitle from selection_item si join selection s "
                          "on s.id = si.selection_id where si.removed_at is null"):
                if _norm(r["path"]) != key:
                    continue
                it = st.one("select * from inbox_item where id = ?", (r["inbox_id"],)) if r["inbox_id"] else None
                who = (it or {}).get("author") or tr("el cliente")
                at = (it or {}).get("decided_at") or r["added"]
                out["selection"].append({"text": tr("Elegida por {w}").format(w=who),
                                         "ctx": tr("confirmada el {d}").format(d=time.strftime("%d/%m",
                                                                                              time.localtime(at)))})
                add_link(r["origin"], r["link_id"])
        if fid:
            from collab import proposals as P
            if os.path.isdir(P.default_dir(cfg_dir)):
                for p in os.listdir(P.default_dir(cfg_dir)):
                    try:
                        import json
                        with open(os.path.join(P.default_dir(cfg_dir), p, "propuesta.json"), encoding="utf-8") as f:
                            prop = json.load(f)
                    except (OSError, ValueError):
                        continue
                    if prop.get("fid") == fid and prop.get("status") != "withdrawn":
                        out["shared"].append({"title": prop["title"], "kind": tr("Propuesta"), "url": "",
                                              "state": tr("{n} propuestas").format(n=len(prop["items"])),
                                              "proposal": prop["id"]})
        if key:
            for r in st.q("select i.*, q.title qtitle, q.state qstate from review_item i join review_request q "
                          "on q.id = i.review_id where i.removed_at is null and q.state != 'archived'"):
                if _norm(r["path"]) != key:
                    continue
                stt = rv.items(r["review_id"])
                me = next((x for x in stt if x["key"] == r["key"]), None)
                if me is None:
                    continue
                vers = rv.versions(r["review_id"], r["key"])
                for v in vers:
                    if v["version"] == me["version"]:
                        continue
                    dec = [d for d in rv._latest(r["review_id"], r["key"], v["version"]).values()
                           if d["decision"] == "approved"]
                    if dec:
                        d = dec[-1]
                        out["reviews"].append({"text": tr("Versión anterior aprobada · {w} {d}").format(
                            w=d["principal"], d=time.strftime("%d/%m", time.localtime(d["at"]))), "ok": True,
                            "review": r["review_id"]})
                status = me["status"]
                words = {RV.APPROVED: tr("Esta versión, aprobada"), RV.CHANGES: tr("Esta versión: piden cambios"),
                         RV.REJECTED: tr("Esta versión, rechazada"), RV.IN_REVIEW: tr("Esta versión, en revisión"),
                         RV.READY: tr("Esta versión, sin revisar")}
                who = ", ".join(me.get("approved_by") or [])
                out["reviews"].append({"text": words.get(status, status) + (f" · {who}" if who else ""),
                                       "ok": status == RV.APPROVED, "review": r["review_id"],
                                       "title": r["qtitle"]})
                for c in rv.comments(r["review_id"], key=r["key"]):
                    if c["status"] != "open":
                        continue
                    out["comments"].append({"review": r["review_id"], "key": r["key"], "id": c["id"],
                                            "author": c["author"], "body": c["body"], "old": c["old"],
                                            "source": c["source"], "at": c["created"],
                                            "replies": [{"author": x["author"], "body": x["body"],
                                                         "at": x["created"]} for x in c["replies"]]})
    finally:
        rv.close()
    return out


def path_of(frow: dict | None) -> str:
    """La ruta del archivo de una fila del historial (Studio guarda la foto en la clave)."""
    if not frow:
        return ""
    if frow.get("path"):
        return frow["path"]
    from collab import proposal_render as PR
    return PR.photo_of(frow.get("key", ""))


# ---------------------------------------------------------------- piezas
def _fg(c: str) -> str:
    """Texto que se lee sobre el color `c` (negro sobre claros, blanco sobre oscuros)."""
    r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    return "#0B0E15" if 0.299 * r + 0.587 * g + 0.114 * b > 140 else "#FFFFFF"


def _alpha(c: str, a: int) -> str:
    """«#RRGGBB» con transparencia (Qt lee «#AARRGGBB», no «#RRGGBBAA»)."""
    return f"rgba({int(c[1:3], 16)},{int(c[3:5], 16)},{int(c[5:7], 16)},{a})"
def _lbl(text: str, name: str = "cbK", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    if wrap:
        lb.setWordWrap(True)
    return lb


def _avatar(name: str) -> QLabel:
    c = COLORS[sum(map(ord, name or "?")) % len(COLORS)]
    lb = QLabel((name or "·")[:1].upper())
    lb.setFixedSize(22, 22)
    lb.setAlignment(Qt.AlignCenter)
    lb.setStyleSheet(f"border-radius: 11px; background: {c}; border: 1px solid {c}; color: {_fg(c)}; "
                     "font-size: 10.5px; font-weight: 700;")
    return lb


def _clear(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif it.layout() is not None:
            _clear(it.layout())


class CollabButton(QWidget):
    """«Colaboración ▴» con su número o su punto."""
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(BTN_QSS)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.btn = QPushButton(tr("Colaboración ▴"))
        self.btn.setObjectName("cbBtn")
        self.btn.setCheckable(True)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setIcon(I.icon("review", 14, T.ACCENT_HOVER))
        self.btn.clicked.connect(self.clicked.emit)
        h.addWidget(self.btn)
        self.badge = QLabel("", self.btn)
        self.badge.setObjectName("cbBadge")
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.hide()
        self.dot = QLabel("", self.btn)
        self.dot.setObjectName("cbDot")
        self.dot.setFixedSize(8, 8)
        self.dot.hide()
        self.state = {"badge": "", "dot": False, "off": True, "tip": ""}
        self.narrow = False

    def apply(self, state: dict) -> None:
        self.state = state
        self.btn.setProperty("off", state["off"])
        self.btn.style().unpolish(self.btn)
        self.btn.style().polish(self.btn)
        self.btn.setToolTip(state["tip"])
        self.badge.setText(state["badge"])
        self.badge.setVisible(bool(state["badge"]))
        self.dot.setVisible(state["dot"])
        self._layout_marks()

    def set_open(self, on: bool) -> None:
        self.btn.setChecked(on)
        self.set_narrow(self.narrow)

    def set_narrow(self, on: bool) -> None:
        self.narrow = on
        arrow = "▾" if self.btn.isChecked() else "▴"
        self.btn.setText("" if on else tr("Colaboración") + " " + arrow)
        self.btn.setToolTip(self.state.get("tip", "") if not on else tr("Colaboración") + " · " +
                            self.state.get("tip", ""))
        self._layout_marks()

    def _layout_marks(self) -> None:
        extra = (self.badge.sizeHint().width() + 6) if self.state.get("badge") else (12 if self.state.get("dot")
                                                                                     else 0)
        self.btn.setStyleSheet(f"QPushButton#cbBtn {{ padding-right: {10 + extra}px; }}" if extra else "")
        self.btn.adjustSize()
        w = self.btn.sizeHint().width()
        self.btn.setFixedWidth(w)
        if self.state.get("badge"):
            bw = max(16, self.badge.sizeHint().width())
            self.badge.setGeometry(w - bw - 6, max(5, (self.btn.sizeHint().height() - 16) // 2), bw, 16)
        self.dot.move(w - 14, max(9, (self.btn.sizeHint().height() - 8) // 2))
        self.setFixedWidth(w)


class CollabPanel(QFrame):
    """El panel que sube desde la esquina (a la derecha, encima de la barra)."""
    closed = Signal()
    propose = Signal()
    see_all = Signal()                 # «Ver todo ›»: la pantalla Colaboración (collab_screen)

    def __init__(self, cfg_dir: str, parent=None, clock=time.time):
        super().__init__(parent)
        self.setObjectName("cbPanel")
        self.setStyleSheet(QSS)
        try:
            import assistant_ui as AU
            self.setProperty(AU.AVOID, True)                 # la mascota se queda a su izquierda
        except Exception:  # noqa: BLE001
            pass
        self.cfg = cfg_dir
        self.clock = clock
        self.path = ""
        self.fid = None
        self.name = ""
        self.can_propose = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QFrame()
        head.setObjectName("cbHead")
        hh = QHBoxLayout(head)
        hh.setContentsMargins(14, 10, 10, 10)
        self.title = _lbl(tr("Colaboración"), "cbTitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # un nombre largo no ensancha el panel
        hh.addWidget(self.title, 1)
        all_ = QPushButton(tr("Ver todo ›"))
        all_.setObjectName("cbLink")
        all_.setCursor(Qt.PointingHandCursor)
        all_.clicked.connect(self.see_all.emit)
        hh.addWidget(all_)
        x = QPushButton("▾")
        x.setObjectName("cbX")
        x.setToolTip(tr("Cerrar"))
        x.clicked.connect(self.close_panel)
        hh.addWidget(x)
        v.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.scroll, 1)

    def sizeHint(self):
        from PySide6.QtCore import QSize
        hint = super().sizeHint()
        return QSize(PANEL_W, hint.height()) if self.property("docked") else hint

    def set_docked(self, on: bool) -> None:
        """Columna de la zona de trabajo (Colab7) en vez de ventana flotante."""
        self.setProperty("docked", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def close_panel(self) -> None:
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_panel()
            return
        super().keyPressEvent(e)

    def load(self, path: str = "", fid: str | None = None, name: str = "", can_propose: bool = False) -> None:
        """Rellena con lo de ahora (lo nuevo, antes de darlo por visto) y lo da por visto."""
        from collab import seen as SN
        self.path, self.fid, self.name, self.can_propose = path, fid, name, can_propose
        self.title.setText(tr("Colaboración") + (f" · {name}" if name else ""))
        body = QWidget()
        body.setObjectName("cbBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        self.body = lay
        if not exists(self.cfg):
            self._empty(lay)
            self.scroll.setWidget(body)
            self.rows = []
            self.view = {"shared": [], "selection": [], "reviews": [], "comments": []}
            return
        s = SN.Seen.open(self.cfg)
        try:
            items = s.items(self.clock())
        finally:
            s.close()
        self.rows = new_rows(items, self.clock())
        self.view = file_view(self.cfg, path, fid, self.clock())
        if self.rows:
            lay.addWidget(_lbl(tr("Nuevo desde la última vez · {n}").format(n=len(self.rows)).upper(), "cbSec"))
            for r in self.rows:
                lay.addWidget(self._row(r["who"], r["text"], r["ctx"], new=True))
        if self.view["shared"]:
            lay.addWidget(_lbl(tr("Compartido en").upper(), "cbSec"))
            for sh in self.view["shared"]:
                f = self._row("", sh["title"], f"{sh['kind']} · {sh['state']}")
                if sh.get("proposal"):
                    b = QPushButton(tr("Abrir ›"))
                    b.setObjectName("cbLink")
                    b.clicked.connect(self.propose.emit)
                    f.layout().addWidget(b)
                elif sh.get("url"):
                    b = QPushButton(tr("Enlace ›"))
                    b.setObjectName("cbLink")
                    b.setToolTip(sh["url"])
                    b.clicked.connect(lambda _=False, u=sh["url"]: self._open_url(u))
                    f.layout().addWidget(b)
                lay.addWidget(f)
        if self.view["selection"]:
            lay.addWidget(_lbl(tr("Selección").upper(), "cbSec"))
            for x in self.view["selection"]:
                lay.addWidget(self._row("", "★ " + x["text"], x["ctx"]))
        if self.view["reviews"]:
            lay.addWidget(_lbl(tr("Revisión").upper(), "cbSec"))
            for x in self.view["reviews"]:
                f = QFrame()
                f.setObjectName("cbRow")
                h = QHBoxLayout(f)
                h.setContentsMargins(10, 7, 10, 7)
                h.addWidget(_lbl(x["text"], "cbOk" if x["ok"] else "cbWarn", wrap=True), 1)
                lay.addWidget(f)
        if self.view["comments"]:
            lay.addWidget(_lbl(tr("Comentarios").upper(), "cbSec"))
            for c in self.view["comments"]:
                lay.addWidget(self._thread(c))
        if not (self.rows or any(self.view.values())):
            lay.addWidget(_lbl(tr("Nada nuevo. Aquí verás lo que te respondan y lo que caduque."), "cbK", wrap=True))
        lay.addStretch(1)
        self.scroll.setWidget(body)
        SN.mark(self.cfg)                                  # abrir el panel: lo nuevo, visto

    def _empty(self, lay) -> None:
        lay.addWidget(_lbl(tr("Aún no compartes nada aquí"), "cbText"))
        lay.addWidget(_lbl(tr("Cuando compartas una galería, una entrega o una propuesta, aquí verás lo que te "
                              "respondan."), "cbK", wrap=True))
        if self.can_propose:
            b = QPushButton(tr("Compartir…"))
            b.setObjectName("cbLink")
            b.setToolTip(tr("Proponer al cliente las ramas de este documento"))
            b.clicked.connect(self.propose.emit)
            lay.addWidget(b, 0, Qt.AlignLeft)
            self.share_btn = b
        lay.addStretch(1)

    def _row(self, who: str, text: str, ctx: str, new: bool = False) -> QFrame:
        f = QFrame()
        f.setObjectName("cbRow")
        f.setProperty("new", new)
        h = QHBoxLayout(f)
        h.setContentsMargins(10, 7, 10, 7)
        h.setSpacing(8)
        if who:
            h.addWidget(_avatar(who), 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(_lbl(text, "cbText", wrap=True))
        if ctx:
            v.addWidget(_lbl(ctx, "cbK", wrap=True))
        h.addLayout(v, 1)
        return f

    def _thread(self, c: dict) -> QFrame:
        f = QFrame()
        f.setObjectName("cbRow")
        v = QVBoxLayout(f)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        for x in [c] + c["replies"]:
            h = QHBoxLayout()
            h.setSpacing(8)
            h.addWidget(_avatar(x["author"]), 0, Qt.AlignTop)
            tv = QVBoxLayout()
            tv.setSpacing(1)
            tv.addWidget(_lbl(x["body"], "cbText", wrap=True))
            tv.addWidget(_lbl(f"{x['author']} · {ago(x['at'], self.clock())}", "cbK"))
            h.addLayout(tv, 1)
            v.addLayout(h)
        reply = QLineEdit()
        reply.setPlaceholderText(tr("Responder…"))
        v.addWidget(reply)
        bh = QHBoxLayout()
        b1 = QPushButton(tr("Responder"))
        b1.setObjectName("cbLink")
        b1.clicked.connect(lambda: self.reply(c, reply.text()))
        reply.returnPressed.connect(lambda: self.reply(c, reply.text()))
        b2 = QPushButton(tr("Resolver"))
        b2.setObjectName("cbLink")
        b2.clicked.connect(lambda: self.resolve(c))
        bh.setSpacing(14)
        bh.addWidget(b1)
        bh.addWidget(b2)
        bh.addStretch(1)
        v.addLayout(bh)
        f.reply_edit, f.reply_btn, f.resolve_btn = reply, b1, b2
        return f

    def _open_url(self, url: str) -> None:
        if url.startswith("https://"):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(url))

    def reply(self, c: dict, text: str) -> bool:
        """Respuesta en local, en el hilo de la revisión (la tuya: no cuenta como nueva)."""
        if not text.strip():
            return False
        from collab import review as RV
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            rv.comment(c["review"], RV.OWNER, text.strip(), key=c["key"], parent=c["id"])
        finally:
            rv.close()
        self.load(self.path, self.fid, self.name, self.can_propose)
        return True

    def resolve(self, c: dict) -> None:
        from collab import review as RV
        rv = RV.Reviews.for_cfg(self.cfg)
        try:
            rv.resolve(c["id"])
        finally:
            rv.close()
        self.load(self.path, self.fid, self.name, self.can_propose)


def place(host, panel: QWidget) -> None:
    """Sube desde la esquina de abajo a la derecha, encima de la barra; en una ventana muy estrecha, todo el ancho."""
    bar = host.bar
    g = bar.mapTo(host.shell, QPoint(0, 0))
    w = bar.width()
    top = 60
    area = host.column.parentWidget() if host.column is not None else None
    if area is not None:
        top = area.mapTo(host.shell, QPoint(0, 0)).y() + 56
    h = min(PANEL_H, max(260, g.y() - top - 6))
    pw = w - 16 if w < 760 else PANEL_W
    panel.setGeometry(g.x() + w - pw - 8, g.y() - h - 6, pw, h)
