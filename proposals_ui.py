"""«Proponer al cliente» (maqueta APROBADA Colab6, D-232): ramas del historial como propuestas para el cliente.

Se abre desde la tira «Historial ▴» de Studio, Graphics y Vector (sin botón en el carril). Una hoja encima de la zona
de trabajo con dos caras:

- **Preparar**: 1 · ramas (de 2 a 6, con nombre; las automáticas, «Ponerle nombre»), 2 · lo que verá el cliente
  (imagen de cada rama y el nombre para él; la rama solo la ves tú, en pequeño; avisos de quién sale con
  `Proposals.check`, por rama con las fotos de `proposal_render.photos_in`), 3 · personas (nombre, correo, elige u
  opina), caducidad, mensaje y «Enviar a N personas». Enviar **siempre** pasa por la confirmación con a quién y qué
  sale (`confirm_text`); nada se envía sin ese clic. Primero se crea la propuesta (`Proposals.create`: las imágenes
  fijas) y después se sube a Drive (`proposal_drive.publish`) en un hilo.
- **Después de enviar**: quién eligió qué (`Proposals.chosen`: solo cuenta lo confirmado), lo que llegó de Drive sin
  confirmar (se confirma aquí: D-20), una tarjeta por propuesta con «Marcar como elegida» (`apply_choice`) y «Hacerla
  principal» (`set_main`, aparte), aviso si la rama cambió desde que se propuso, personas con su respuesta y si aún
  tienen acceso, «Volver a enviar», «Quitar el acceso» (`revoke_link`, puede quedar pendiente sin red) y «Retirar la
  propuesta». La caducidad se cambia abajo (`Links.extend`).

Diálogos por `_ask`/`_info`/`_confirm`/`_ask_text` (se sustituyen en pruebas) y Drive por `drive_factory`.
"""
from __future__ import annotations

import os
import re
import threading
import time

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import icons as I
import settings_link as SL
import theme as T
from textos import claro

tr = SL.tr
DAY = 86400.0
EXPIRY = ((7, "7 días"), (30, "30 días"), (90, "90 días"), (None, "Sin caducidad"))
CARD_W, CARD_H = 170, 113
COLORS = ("#C79BFF", "#5FB4FF", "#4cc38a", "#e8b04a", "#FF6BB0", "#9b6bff")
THEME_FIXED = ("COLORS",)      # datos, no aspecto: iguales de noche y de día
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

QSS = f"""
QFrame#ppSheet {{ background: {T.either('#0B0E15', 'SURFACE')}; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QFrame#ppHead {{ border: 0; border-bottom: 1px solid {T.LINE}; background: transparent; }}
QFrame#ppCol {{ border: 0; background: transparent; }}
QFrame#ppColL {{ border: 0; border-right: 1px solid {T.LINE}; background: transparent; }}
QFrame#ppColR {{ border: 0; border-left: 1px solid {T.LINE}; background: transparent; }}
QFrame#ppFoot {{ border: 0; border-top: 1px solid {T.LINE}; background: transparent; }}
QLabel {{ background: transparent; color: {T.TEXT}; }}
QLabel#ppTitle {{ color: {T.TEXT_STRONG}; font-size: 16px; font-weight: 700; }}
QLabel#ppH {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 700; }}
QLabel#ppK {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#ppFaint {{ color: {T.FAINT}; font-size: 10.5px; }}
QLabel#ppName {{ color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QLabel#ppBad {{ color: {T.DANGER}; font-size: 12px; }}
QLabel#ppWarnTxt {{ color: {T.WARN}; font-size: 12px; }}
QFrame#ppRow {{ background: transparent; border: 1px solid {T.either('#161B27', 'LINE')}; border-radius: 9px; }}
QFrame#ppRow[on="true"] {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; }}
QFrame#ppPerson {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#ppDanger {{ background: rgba(229,72,77,18); border: 1px solid rgba(229,72,77,85); border-radius: 9px; }}
QFrame#ppWarn {{ background: {T.veil(T.WARN, 15)}; border: 1px solid {T.veil(T.WARN, 85)}; border-radius: 9px; }}
QFrame#ppInfo {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#ppCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#ppCard[chosen="true"] {{ border: 1px solid {T.OK}; }}
QLineEdit {{ height: 30px; padding: 0 9px; border-radius: 8px; border: 1px solid {T.either('#34405A', 'EDGE_HOVER')}; background: {T.SURFACE};
    color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QLineEdit[bad="true"] {{ border-color: {T.DANGER}; }}
QLineEdit#ppLabel {{ font-size: 13px; }}
QPushButton#ppLink {{ border: 0; background: transparent; color: {T.ACCENT_HOVER}; font-size: 11.5px;
    font-weight: 600; padding: 0; }}
QPushButton#ppLink:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#ppBtn {{ height: 28px; min-height: 28px; padding: 0 12px; border-radius: 8px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_3}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#ppBtn:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QPushButton#ppBtn:disabled {{ color: {T.FAINT}; }}
QPushButton#ppDangerBtn {{ height: 28px; min-height: 28px; padding: 0 12px; border-radius: 8px;
    border: 1px solid rgba(229,72,77,102); background: transparent; color: {T.DANGER}; font-size: 12px; }}
QPushButton#ppDangerBtn:hover {{ border-color: {T.DANGER}; }}
QPushButton#ppChip {{ height: 26px; min-height: 26px; padding: 0 11px; border-radius: 13px; border: 1px solid {T.EDGE};
    background: transparent; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#ppChip:checked {{ border-color: {T.ACCENT}; background: rgba(245,13,138,30); color: {T.TEXT_STRONG}; }}
QFrame#ppSeg {{ border: 1px solid {T.EDGE}; border-radius: 7px; background: transparent; }}
QFrame#ppSeg QPushButton {{ height: 22px; min-height: 22px; padding: 0 9px; border: 0; border-radius: 5px;
    background: transparent; color: {T.MUTED}; font-size: 11.5px; }}
QFrame#ppSeg QPushButton:checked {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
QPushButton#ppX {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 15px; padding: 0 6px; }}
QPushButton#ppX:hover {{ color: {T.TEXT_STRONG}; }}
QCheckBox {{ background: transparent; }}
QScrollArea {{ background: transparent; border: 0; }}
QWidget#ppScrollBody {{ background: transparent; }}
"""


# ---------------------------------------------------------------- datos (sin widgets)
def when(t: float | None, now: float | None = None) -> str:
    """«las 16:30», «ayer 19:12», «el 03/12 10:00»."""
    if not t:
        return ""
    now = time.time() if now is None else now
    a, b = time.localtime(t), time.localtime(now)
    hm = time.strftime("%H:%M", a)
    if a.tm_yday == b.tm_yday and a.tm_year == b.tm_year:
        return f"las {hm}"
    if (time.mktime(b[:3] + (0, 0, 0) + b[6:]) - time.mktime(a[:3] + (0, 0, 0) + a[6:])) <= DAY + 3600:
        return f"ayer {hm}"
    return time.strftime("el %d/%m %H:%M", a)


def day_word(t: float | None, now: float | None = None) -> str:
    w = when(t, now)
    return "hoy" if w.startswith("las ") else ("ayer" if w.startswith("ayer") else w.split(" ")[1] if w else "")


def person_id(name: str, email: str, taken) -> str:
    base = (email or name or "persona").strip().lower()
    base = re.sub(r"[^a-z0-9@._-]+", "-", base).strip("-") or "persona"
    pid, n = base, 2
    while pid in taken:
        pid, n = f"{base}-{n}", n + 1
    return pid


def clean_people(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """(personas válidas para `Proposals.create`, problemas). Una fila sin nombre ni correo se ignora; sin correo o con
    uno que no lo es, no entra (se dice)."""
    out, bad, taken = [], [], set()
    for r in rows:
        name, email = (r.get("name") or "").strip(), (r.get("email") or "").strip()
        if not name and not email:
            continue
        who = name or email
        if not email:
            bad.append(f"{who} no tiene correo: añade uno o quítala.")
            continue
        if not EMAIL.match(email):
            bad.append(f"El correo de {who} no parece válido.")
            continue
        if email.lower() in taken:
            bad.append(f"{email} está dos veces.")
            continue
        pid = person_id(name, email, {x["id"] for x in out})
        taken.add(email.lower())
        out.append({"id": pid, "name": name or email.split("@")[0], "email": email, "chooses": bool(r.get("chooses"))})
    return out, bad


def confirm_text(people: list[dict], labels: list[str], warnings: list[str], days: int | None, title: str) -> str:
    """Lo que se enseña antes de enviar: a quién y qué sale."""
    from collab.transport import proposal_drive as PD
    lines = [tr("Vas a enviar «{t}» a:").format(t=title)]
    for x in people:
        lines.append(f"  · {x['name']} <{x['email']}> — " + (tr("elige") if x["chooses"] else tr("opina")))
    lines.append("")
    lines.append(tr("Lo que verá cada persona en su carpeta: ") + ", ".join(f"«{lab}.jpg»" for lab in labels) +
                 tr(" (vistas reducidas con marca; nunca el original ni el nombre de la rama)."))
    lines.append(tr("Caduca: ") + (tr("sin caducidad") if days is None else tr("en {n} días").format(n=days)) + ".")
    if warnings:
        lines.append("")
        lines += [f"⚠ {w}" for w in warnings]
    lines.append("")
    lines.append(PD.SHARE_NOTICE)
    return "\n".join(lines)


def chosen_text(ch: dict) -> str:
    """La frase de arriba de «Después de enviar»."""
    parts = []
    if ch.get("disagree"):
        parts.append(ch["disagree"])
    elif not ch.get("branch"):
        for name, lab in ch.get("picked") or []:
            parts.append(tr("{n} eligió la {l}.").format(n=name, l=lab) if lab.startswith("Propuesta")
                         else tr("{n} eligió «{l}».").format(n=name, l=lab))
    else:
        who = [b for b in ch.get("by") or []]
        if who == ["Tú"]:
            parts.append(tr("Has elegido la {l}.").format(l=ch["label"]) if ch["label"].startswith("Propuesta")
                         else tr("Has elegido «{l}».").format(l=ch["label"]))
        else:
            parts.append(tr("Elegida: {l}.").format(l=ch["label"]))
    for n in ch.get("unconfirmed") or []:
        parts.append(tr("{n} ha respondido: falta que lo confirmes.").format(n=n))
    waiting = [n for n in ch.get("waiting") or [] if n not in (ch.get("unconfirmed") or [])]
    if waiting:
        parts.append(tr("Falta que elija: ") + ", ".join(waiting) + ".")
    return " ".join(parts) or tr("Aún no ha respondido nadie.")


# ---------------------------------------------------------------- piezas
def _alpha(c: str, a: int) -> str:
    """«#RRGGBB» con transparencia (Qt lee «#AARRGGBB», no «#RRGGBBAA»)."""
    return f"rgba({int(c[1:3], 16)},{int(c[3:5], 16)},{int(c[5:7], 16)},{a})"
def _lbl(text: str, name: str = "ppK", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    if wrap:
        lb.setWordWrap(True)
    return lb


def _btn(text: str, name: str = "ppBtn") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    return b


def _pix(data: bytes | str | None, w: int, h: int) -> QPixmap:
    pm = QPixmap()
    if isinstance(data, (bytes, bytearray)):
        pm.loadFromData(bytes(data))
    elif isinstance(data, str) and data and os.path.isfile(data):
        pm.load(data)
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    from PySide6.QtGui import QColor, QPainter, QPainterPath
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, w, h, 6, 6)
    p.setClipPath(path)
    p.fillRect(out.rect(), QColor(T.SURFACE_3))
    if not pm.isNull():
        sc = pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap((w - sc.width()) // 2, (h - sc.height()) // 2, sc)
    p.end()
    return out


def _image(data, w: int, h: int) -> QLabel:
    lb = QLabel()
    lb.setFixedSize(w, h)
    lb.setPixmap(_pix(data, w, h))
    return lb


class Thumb(QLabel):
    """La imagen de una propuesta: crece con el sitio que hay (`fit`) y con un clic se ve grande."""
    clicked = Signal(object)

    def __init__(self, data, title: str = ""):
        super().__init__()
        self.data, self.title = data, title
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Verla grande"))
        self.fit(CARD_W, CARD_H)

    def fit(self, w: int, h: int) -> None:
        if (w, h) != (self.width(), self.height()) or self.pixmap().isNull():
            self.setFixedSize(w, h)
            self.setPixmap(_pix(self.data, w, h))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self)
        super().mousePressEvent(e)


def _fg(c: str) -> str:
    """Texto que se lee sobre el color `c` (negro sobre claros, blanco sobre oscuros)."""
    r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    return "#0B0E15" if 0.299 * r + 0.587 * g + 0.114 * b > 140 else "#FFFFFF"


def _avatar(name: str, n: int) -> QLabel:
    c = COLORS[n % len(COLORS)]
    lb = QLabel((name or "?")[:1].upper())
    lb.setFixedSize(24, 24)
    lb.setAlignment(Qt.AlignCenter)
    lb.setProperty("ownColors", True)                      # el color de la persona y su tinta: iguales de noche y de día
    lb.setStyleSheet(f"border-radius: 12px; background: {c}; border: 1px solid {c}; color: {_fg(c)}; "
                     "font-size: 11px; font-weight: 700;")
    return lb


def _banner(text: str, kind: str) -> QFrame:
    f = QFrame()
    f.setObjectName("ppDanger" if kind == "bad" else "ppWarn" if kind == "warn" else "ppInfo")
    h = QHBoxLayout(f)
    h.setContentsMargins(10, 8, 10, 8)
    lb = _lbl(("⛔ " if kind == "bad" else "⚠ " if kind == "warn" else "") + text,
              "ppBad" if kind == "bad" else "ppWarnTxt" if kind == "warn" else "ppK", wrap=True)
    h.addWidget(lb, 1)
    f.text = lb
    return f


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


class _Bridge(QObject):
    done = Signal(object, object)            # (resultado, error)


# ---------------------------------------------------------------- la hoja
class ProposeSheet(QFrame):
    """Hoja «Proponer al cliente» de un archivo del historial (`fid`)."""
    closed = Signal()
    WORD = "rama"                            # cómo llama a cada alternativa quien abre la hoja (femenino: «propuesta»)

    def _w(self, text: str) -> str:
        return text.replace("rama", self.WORD).replace("Rama", self.WORD.capitalize())

    def __init__(self, cfg_dir: str, store, fid: str, parent=None, drive_factory=None, catalog=None, props=None,
                 clock=time.time):
        super().__init__(parent)
        self.setObjectName("ppSheet")
        self.setStyleSheet(QSS)
        self.cfg, self.st, self.fid = cfg_dir, store, fid
        self.frow = store.file(fid)
        self.module = self.frow.get("module", "")
        self.clock = clock
        self.sync = False                    # pruebas: Drive en el mismo hilo
        self._drive_factory = drive_factory
        self._catalog = catalog
        self._props = props
        self._bridge = _Bridge()
        self._bridge.done.connect(self._published)
        self.busy = False
        self.rid: str | None = None
        self.mode = ""
        self.picked: list[str] = []
        self.label_edits: dict[str, QLineEdit] = {}
        self.people_rows: list[dict] = []
        self.days: int | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = QFrame()
        self.head.setObjectName("ppHead")
        hh = QHBoxLayout(self.head)
        hh.setContentsMargins(16, 12, 12, 12)
        hh.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(I.pixmap("send", 18, T.either("#FF6BB0", "ACCENT")))
        hh.addWidget(ic)
        self.title = _lbl(tr("Proponer al cliente"), "ppTitle")
        hh.addWidget(self.title)
        self.sub = _lbl("")
        hh.addWidget(self.sub)
        hh.addStretch(1)
        self.head_btns = QHBoxLayout()
        self.head_btns.setSpacing(8)
        hh.addLayout(self.head_btns)
        x = _btn("✕", "ppX")
        x.setToolTip(tr("Cerrar (Esc)"))
        x.clicked.connect(self.close_sheet)
        hh.addWidget(x)
        v.addWidget(self.head)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        v.addLayout(self.body, 1)

    # -------------------------------------------------- servicios
    def props(self):
        if self._props is None:
            from collab import proposals as P
            self._props = P.Proposals(self.cfg, self.st, catalog=self.catalog())
        return self._props

    def catalog(self):
        if self._catalog is None:
            try:
                from library import catalog as C
                self._catalog = C.Catalog.for_cfg(self.cfg, with_adapters=False)
            except Exception:  # noqa: BLE001 - sin LIBRARY se avisa de que no se ha podido comprobar
                self._catalog = False
        return self._catalog or None

    def drive(self):
        if self._drive_factory is not None:
            return self._drive_factory()
        import drive as gdrive
        return gdrive.Drive(self.cfg)

    def existing(self) -> dict | None:
        """La última propuesta abierta de este archivo (sin crear `colab.db` si no hay ninguna)."""
        from collab import proposals as P
        d = P.default_dir(self.cfg)
        if not os.path.isdir(d):
            return None
        live = [p for p in self.props().all(self.fid) if p.get("status") != "withdrawn"]
        return max(live, key=lambda p: p.get("created", 0)) if live else None

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, tr(title), text) == QMessageBox.Yes

    def _confirm(self, title: str, text: str, ok: str) -> bool:
        box = QMessageBox(QMessageBox.Question, tr(title), text, QMessageBox.Cancel, self)
        b = box.addButton(ok, QMessageBox.AcceptRole)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        return box.clickedButton() is b

    def _info(self, text: str) -> None:
        QMessageBox.information(self, tr("Proponer al cliente"), text)

    def _ask_text(self, title: str, label: str, text: str = "") -> str | None:
        t, ok = QInputDialog.getText(self, tr(title), tr(label), text=text)
        return t.strip() if ok and t.strip() else None

    # -------------------------------------------------- abrir
    def open(self) -> None:
        """Lo que toca: la propuesta enviada de este archivo o preparar una."""
        p = self.existing()
        if p is not None:
            self.show_sent(p["id"])
        else:
            self.show_prepare()

    def close_sheet(self) -> None:
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_sheet()
            return
        super().keyPressEvent(e)

    def _head_buttons(self, btns) -> None:
        _clear(self.head_btns)
        for b in btns:
            self.head_btns.addWidget(b)

    # ================================================== 1 · PREPARAR
    def branches(self) -> list[dict]:
        out = []
        for b in self.st.branches(self.fid, archived=False):
            if b["head"] is None:
                continue
            b = dict(b)
            b["count"] = len(self.st.chain(b["head"]))
            b["at"] = self.st.action(b["head"]).get("t") or b.get("touched") or 0
            out.append(b)
        return out

    def show_prepare(self, branch_ids=None, people=None) -> None:
        from collab import proposals as P
        self.mode = "prepare"
        self.rid = None
        self.title.setText(tr("Proponer al cliente"))
        self.sub.setText(f"{self.frow.get('name') or ''} · {self.module.capitalize()}")
        self._head_buttons([])
        _clear(self.body)
        self.all = self.branches()
        named = [b["id"] for b in self.all if not b["auto"]]
        if branch_ids is None:
            branch_ids = named[:3]
        self.picked = [b for b in branch_ids if b in named][:P.MAX_ALTS]
        if people is None:
            people = self._last_people()
        self.people_rows = [dict(x) for x in people] or [{"name": "", "email": "", "chooses": True}]
        if self.days is None:
            self.days = self._default_days()
        cols = QHBoxLayout()
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(0)
        # columna 1: ramas
        c1 = QFrame()
        c1.setObjectName("ppColL")
        c1.setFixedWidth(300)
        self.c1 = QVBoxLayout(c1)
        self.c1.setContentsMargins(16, 14, 16, 14)
        self.c1.setSpacing(8)
        cols.addWidget(c1)
        # columna 2: lo que verá el cliente
        c2 = QFrame()
        c2.setObjectName("ppCol")
        self.c2 = QVBoxLayout(c2)
        self.c2.setContentsMargins(16, 14, 16, 14)
        self.c2.setSpacing(8)
        cols.addWidget(c2, 1)
        # columna 3: personas
        c3 = QFrame()
        c3.setObjectName("ppColR")
        c3.setFixedWidth(380)
        self.c3 = QVBoxLayout(c3)
        self.c3.setContentsMargins(16, 14, 16, 14)
        self.c3.setSpacing(8)
        cols.addWidget(c3)
        self.body.addLayout(cols, 1)
        # pie
        foot = QFrame()
        foot.setObjectName("ppFoot")
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(16, 10, 16, 12)
        fh.setSpacing(8)
        fh.addWidget(_lbl(tr("Caduca en")))
        self.exp_chips = {}
        for d, name in EXPIRY:
            c = _btn(tr(name), "ppChip")
            c.setCheckable(True)
            c.setChecked(d == self.days)
            c.clicked.connect(lambda _=False, d=d: self.set_days(d))
            fh.addWidget(c)
            self.exp_chips[d] = c
        self.msg = QLineEdit()
        self.msg.setPlaceholderText(tr("Mensaje para el correo (opcional)…"))
        fh.addWidget(self.msg, 1)
        self.why = _lbl("", "ppBad", wrap=True)
        self.why.setMaximumWidth(360)
        fh.addWidget(self.why)
        self.send_btn = _btn("", "primary")
        self.send_btn.setMinimumHeight(34)
        self.send_btn.clicked.connect(self.send)
        fh.addWidget(self.send_btn)
        cancel = _btn(tr("Cancelar"))
        cancel.clicked.connect(self.close_sheet)
        fh.addWidget(cancel)
        self.body.addWidget(foot)
        self._fill_branches()
        self._fill_client()
        self._fill_people()
        self.update_send()

    def _last_people(self) -> list[dict]:
        from collab import proposals as P
        if not os.path.isdir(P.default_dir(self.cfg)):
            return []
        mine = sorted(self.props().all(self.fid), key=lambda p: p.get("created", 0))
        return [{"name": x["name"], "email": x["email"], "chooses": x["chooses"]} for x in mine[-1]["people"]] \
            if mine else []

    def _default_days(self) -> int | None:
        from collab.transport import drive as LD
        if os.path.isfile(os.path.join(self.cfg, "colaboracion", "colab.db")):
            ln = LD.Links.for_cfg(self.cfg)
            try:
                return ln.defaults().get("proposal", LD.EXPIRY_DAYS["proposal"])
            finally:
                ln.close()
        return LD.EXPIRY_DAYS["proposal"]

    def set_days(self, d: int | None) -> None:
        self.days = d
        for k, c in self.exp_chips.items():
            c.setChecked(k == d)

    # -- columna 1
    def _fill_branches(self) -> None:
        from collab import proposals as P
        _clear(self.c1)
        hh = QHBoxLayout()
        hh.addWidget(_lbl(self._w(tr("1 · Ramas")), "ppH"))
        hh.addWidget(_lbl(tr("de {a} a {b}, con nombre").format(a=P.MIN_ALTS, b=P.MAX_ALTS)))
        hh.addStretch(1)
        self.c1.addLayout(hh)
        box = QWidget()
        box.setObjectName("ppScrollBody")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        self.branch_checks = {}
        for b in self.all:
            on = b["id"] in self.picked
            row = QFrame()
            row.setObjectName("ppRow")
            row.setProperty("on", on)
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 8, 10, 8)
            h.setSpacing(10)
            cb = QCheckBox()
            cb.setChecked(on)
            cb.setEnabled(not b["auto"])
            cb.toggled.connect(lambda v, bid=b["id"]: self.toggle_branch(bid, v))
            h.addWidget(cb)
            self.branch_checks[b["id"]] = cb
            h.addWidget(_image(self.st.thumb(b["head"]), 46, 31))
            tx = QVBoxLayout()
            tx.setSpacing(2)
            nm = _lbl(b["name"], "ppName")
            nm.setMinimumWidth(10)
            tx.addWidget(nm)
            what = tr("Principal") if b["is_main"] else self._w(tr("rama"))
            if b["auto"]:
                meta = tr("automática")
            else:
                meta = f"{what} · {b['count']} " + tr("acciones") + f" · {day_word(b['at'], self.clock())}"
            mt = _lbl(meta, "ppFaint")
            mt.setMinimumWidth(10)
            tx.addWidget(mt)
            h.addLayout(tx, 1)
            if b["auto"]:
                for w in (cb,):
                    w.setToolTip(tr("Las automáticas no se pueden proponer sin nombre."))
                ln = _btn(tr("Ponerle nombre"), "ppLink")
                ln.clicked.connect(lambda _=False, bb=b: self.name_branch(bb))
                h.addWidget(ln)
                eff = __import__("PySide6.QtWidgets", fromlist=["QGraphicsOpacityEffect"]).QGraphicsOpacityEffect(row)
                eff.setOpacity(0.55)
                row.setGraphicsEffect(eff)
            bl.addWidget(row)
        bl.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(box)
        self.c1.addWidget(sc, 1)
        self.c1.addWidget(_lbl(tr("{n} de {m} como mucho · las automáticas no se pueden proponer sin nombre.")
                               .format(n=len(self.picked), m=P.MAX_ALTS), wrap=True))

    def toggle_branch(self, bid: str, on: bool) -> None:
        from collab import proposals as P
        if on and bid not in self.picked:
            if len(self.picked) >= P.MAX_ALTS:
                self._info(tr("Como mucho {m} propuestas.").format(m=P.MAX_ALTS))
                self.branch_checks[bid].blockSignals(True)
                self.branch_checks[bid].setChecked(False)
                self.branch_checks[bid].blockSignals(False)
                return
            self.picked.append(bid)
        elif not on and bid in self.picked:
            self.picked.remove(bid)
        self._keep_labels()
        self._fill_branches()
        self._fill_client()
        self.update_send()

    def name_branch(self, b: dict) -> None:
        name = self._ask_text("Ponerle nombre", "Nombre de la rama:", b["name"])
        if not name:
            return
        self.st.rename_branch(b["id"], name)
        self._keep_labels()
        self.all = self.branches()
        self._fill_branches()
        self._fill_client()
        self.update_send()

    # -- columna 2
    def _keep_labels(self) -> None:
        """Lo que se ha escrito a mano (no «Propuesta n», que se renumera)."""
        self._labels = {bid: e.text() for bid, e in self.label_edits.items()
                        if not re.fullmatch(r"\s*Propuesta \d+\s*", e.text())}

    def labels(self) -> dict[str, str]:
        out = {}
        for n, bid in enumerate(self.picked, 1):
            e = self.label_edits.get(bid)
            out[bid] = (e.text().strip() if e else "") or f"Propuesta {n}"
        return out

    def sources(self) -> dict:
        from collab import proposal_render as PR
        out = {}
        for bid in self.picked:
            b = self.st.branch(bid)
            try:
                self.st.materialize(b["head"])
                state = self.st.state(b["head"])
            except Exception:  # noqa: BLE001 - no se ha podido leer: no se sabe
                state = None
            out[bid] = PR.photos_in(self.frow, state)
        return out

    def check(self) -> dict:
        if len(self.picked) < 1:
            return {"blocked": {}, "warnings": []}
        return self.props().check(self.sources(), list(self.picked), self.labels())

    # -- imágenes que crecen (lo que se compara) y se ven grandes
    def _thumb(self, data, title: str) -> Thumb:
        th = Thumb(data, title)
        th.clicked.connect(self.show_big)
        return th

    def _fit_later(self) -> None:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.fit_cards)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_later()

    def fit_cards(self) -> None:
        """Las imágenes llenan la zona central: de 1 a 3 por fila, 3:2, sin pasar del alto que hay."""
        area, items = getattr(self, "_fit_area", None), getattr(self, "_fit", [])
        if area is None or not items:
            return
        try:
            vw, vh = area.viewport().width(), area.viewport().height()
        except RuntimeError:                  # la zona ya no está (se rehízo la vista)
            return
        cols = min(len(items), 3)
        pad = items[0][2]
        margins = 32 if pad else 0             # la rejilla de «Después de enviar» lleva 16 px a cada lado
        w = (vw - margins - 12 * (cols - 1)) // cols - pad - 2
        rows = (len(items) + cols - 1) // cols
        hmax = (vh - 12 * (rows - 1)) // rows - self._fit_text_h if rows == 1 else 10 ** 6
        w = max(120, min(w, 640, int(hmax * 3 / 2)))
        h = w * 2 // 3
        for th, others, pad in items:
            th.fit(w, h)
            for o in others:
                o.setFixedWidth(w + pad)
        body = area.widget()
        if body is not None and body.layout() is not None:
            body.layout().activate()
            body.updateGeometry()

    def show_big(self, th: Thumb) -> None:
        """La imagen grande, encima de la hoja; clic o Esc la cierra."""
        old = getattr(self, "big", None)
        if old is not None:
            old.deleteLater()
        big = QFrame(self)
        big.setObjectName("ppBig")
        big.setStyleSheet("QFrame#ppBig { background: rgba(5,7,15,235); border-radius: 12px; } QLabel, QPushButton { color: %s; }" % T.WHITE)
        big.setGeometry(self.rect())
        lay = QVBoxLayout(big)
        lay.setContentsMargins(24, 16, 24, 24)
        top = QHBoxLayout()
        top.addWidget(_lbl(th.title, "ppTitle"))
        top.addStretch(1)
        x = _btn("✕", "ppX")
        x.clicked.connect(big.deleteLater)
        top.addWidget(x)
        lay.addLayout(top)
        img = QLabel()
        img.setAlignment(Qt.AlignCenter)
        pm = QPixmap()
        if isinstance(th.data, (bytes, bytearray)):
            pm.loadFromData(bytes(th.data))
        elif isinstance(th.data, str) and os.path.isfile(th.data):
            pm.load(th.data)
        aw, ah = max(200, big.width() - 48), max(200, big.height() - 90)
        if not pm.isNull():
            img.setPixmap(pm.scaled(aw, ah, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(img, 1)
        big.mousePressEvent = lambda _e: big.deleteLater()
        big.show()
        big.raise_()
        self.big = big

    def _fill_client(self) -> None:
        _clear(self.c2)
        self._fit = []
        old = getattr(self, "_labels", {})
        hh = QHBoxLayout()
        hh.addWidget(_lbl(tr("2 · Lo que verá el cliente"), "ppH"))
        hh.addWidget(_lbl(tr("el nombre se puede cambiar")))
        hh.addStretch(1)
        self.c2.addLayout(hh)
        self.banners = QVBoxLayout()
        self.banners.setSpacing(6)
        self.c2.addLayout(self.banners)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.label_edits = {}
        self.dup_marks = {}
        names = {b["id"]: b for b in self.all}
        for i, bid in enumerate(self.picked):
            b = names.get(bid) or self.st.branch(bid)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(7)
            th = self._thumb(self.st.thumb(b["head"]), b["name"])
            col.addWidget(th)
            e = QLineEdit(old.get(bid) or f"Propuesta {i + 1}")
            e.setObjectName("ppLabel")
            e.setFixedWidth(CARD_W)
            e.textChanged.connect(lambda _t: self.update_send())
            col.addWidget(e)
            self.label_edits[bid] = e
            dup = _lbl(tr("Ya hay otra con ese nombre"), "ppBad")
            dup.hide()
            col.addWidget(dup)
            self.dup_marks[bid] = dup
            at = names.get(bid, {}).get("at") or 0
            note = _lbl(self._w(tr("interna: rama «{n}» · imagen de {w}")).format(n=b["name"], w=when(at, self.clock())),
                        "ppFaint", wrap=True)
            note.setFixedWidth(CARD_W)
            col.addWidget(note)
            self._fit.append((th, [e, note], 0))
            col.addStretch(1)
            w = QWidget()
            w.setObjectName("ppScrollBody")
            w.setLayout(col)
            grid.addWidget(w, i // 3, i % 3)
        gw = QWidget()
        gw.setObjectName("ppScrollBody")
        gl = QVBoxLayout(gw)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.addLayout(grid)
        gl.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(gw)
        self.c2.addWidget(sc, 1)
        self._fit_area, self._fit_text_h = sc, 90
        self._fit_later()
        eye = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(I.icon("eye", 14, T.MUTED).pixmap(14, 14))
        eye.addWidget(ic)
        nums = ", ".join(str(n) for n in range(1, len(self.picked) + 1)) or "1, 2"
        eye.addWidget(_lbl(self._w(tr("El cliente ve «Propuesta {n}» con la imagen fija de ese momento. Nunca el nombre de "
                                      "la rama ni el del archivo.")).format(n=nums), wrap=True), 1)
        self.c2.addLayout(eye)
        first = next((x for x in self.people_rows if x.get("name")), None)
        who = first["name"] if first else tr("Ana")
        self.c2.addWidget(_lbl(tr("En su Drive: carpeta «{t} · {w}» con «{l}.jpg»… Dos propuestas no pueden "
                                 "llamarse igual.").format(t=self.frow.get("name") or "", w=who,
                                                          l=(list(self.labels().values()) or ["Propuesta 1"])[0]),
                               wrap=True))

    def _fill_banners(self, chk: dict) -> None:
        _clear(self.banners)
        labels = self.labels()
        if chk["blocked"]:
            blocked = [b for b in self.picked if b in chk["blocked"]]
            if self.module == "studio" or len(blocked) == len(self.picked):
                why = "; ".join(dict.fromkeys(r for b in blocked for r in chk["blocked"][b]))
                self.banners.addWidget(_banner(tr("No se puede enviar ninguna propuesta: ") + why + ".", "bad"))
            else:
                for b in blocked:
                    f = _banner(f"{labels[b]}: " + "; ".join(dict.fromkeys(chk["blocked"][b])) + ".", "bad")
                    q = _btn(tr("Quitarla de la propuesta"), "ppLink")
                    q.clicked.connect(lambda _=False, bid=b: self.branch_checks[bid].setChecked(False))
                    f.layout().addWidget(q)
                    self.banners.addWidget(f)
        for w in chk["warnings"]:
            self.banners.addWidget(_banner(w, "warn"))

    # -- columna 3
    def _fill_people(self) -> None:
        _clear(self.c3)
        hh = QHBoxLayout()
        hh.addWidget(_lbl(tr("3 · Personas"), "ppH"))
        hh.addWidget(_lbl(tr("nombre y correo")))
        hh.addStretch(1)
        self.c3.addLayout(hh)
        box = QWidget()
        box.setObjectName("ppScrollBody")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        self.person_widgets = []
        for i, r in enumerate(self.people_rows):
            f = QFrame()
            f.setObjectName("ppPerson")
            v = QVBoxLayout(f)
            v.setContentsMargins(10, 8, 10, 8)
            v.setSpacing(5)
            top = QHBoxLayout()
            top.setSpacing(8)
            top.addWidget(_avatar(r.get("name") or r.get("email") or "?", i))
            name = QLineEdit(r.get("name", ""))
            name.setPlaceholderText(tr("Nombre"))
            top.addWidget(name, 1)
            seg = QFrame()
            seg.setObjectName("ppSeg")
            sl = QHBoxLayout(seg)
            sl.setContentsMargins(2, 2, 2, 2)
            sl.setSpacing(2)
            ch, op = QPushButton(tr("Elige")), QPushButton(tr("Opina"))
            for b in (ch, op):
                b.setCheckable(True)
                sl.addWidget(b)
            ch.setChecked(bool(r.get("chooses")))
            op.setChecked(not r.get("chooses"))
            top.addWidget(seg)
            x = _btn("✕", "ppX")
            x.setToolTip(tr("Quitar"))
            top.addWidget(x)
            v.addLayout(top)
            mail = QLineEdit(r.get("email", ""))
            mail.setPlaceholderText(tr("correo@example.com"))
            v.addWidget(mail)
            note = _lbl("", "ppBad", wrap=True)
            note.hide()
            v.addWidget(note)
            bl.addWidget(f)
            row = {"name": name, "email": mail, "chooses": ch, "opines": op, "note": note}
            self.person_widgets.append(row)
            name.textChanged.connect(lambda t, i=i: self._set_person(i, name=t))
            mail.textChanged.connect(lambda t, i=i: self._set_person(i, email=t))
            ch.clicked.connect(lambda _=False, i=i: self.set_chooses(i, True))
            op.clicked.connect(lambda _=False, i=i: self.set_chooses(i, False))
            x.clicked.connect(lambda _=False, i=i: self.remove_person(i))
        add = _btn(tr("＋ Añadir persona"), "ppLink")
        add.clicked.connect(self.add_person)
        bl.addWidget(add, 0, Qt.AlignLeft)
        bl.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(box)
        self.c3.addWidget(sc, 1)
        self.two_choose = _lbl(tr("Has marcado dos que eligen: si no coinciden, decides tú."), "ppWarnTxt", wrap=True)
        self.c3.addWidget(self.two_choose)
        self.c3.addWidget(_lbl(tr("Google enviará un correo a cada persona desde tu cuenta. Cada una tiene su carpeta "
                                  "en tu Drive y no ve a las demás ni lo que eligen. Lo que respondan llega como "
                                  "propuesta: nada cuenta hasta que lo confirmes."), wrap=True))

    def _set_person(self, i: int, **kw) -> None:
        self.people_rows[i].update(kw)
        self.update_send()

    def set_chooses(self, i: int, on: bool) -> None:
        self.people_rows[i]["chooses"] = on
        w = self.person_widgets[i]
        w["chooses"].setChecked(on)
        w["opines"].setChecked(not on)
        self.update_send()

    def add_person(self, name: str = "", email: str = "", chooses: bool = False) -> None:
        self.people_rows.append({"name": name, "email": email, "chooses": chooses or not self.people_rows})
        self._fill_people()
        self.update_send()

    def remove_person(self, i: int) -> None:
        del self.people_rows[i]
        self._fill_people()
        self.update_send()

    # -- enviar
    def reason(self, chk: dict | None = None) -> str:
        """Por qué no se puede enviar todavía ("" = se puede)."""
        from collab import proposals as P
        if len(self.picked) < P.MIN_ALTS:
            return self._w(tr("Elige al menos {n} ramas con nombre.")).format(n=P.MIN_ALTS)
        labels = list(self.labels().values())
        if len(set(x.lower() for x in labels)) != len(labels):
            return tr("Dos propuestas se llaman igual.")
        if chk and chk["blocked"]:
            if self.module == "studio" or len(chk["blocked"]) == len(self.picked):
                return tr("No se puede enviar: ") + "; ".join(
                    dict.fromkeys(r for v in chk["blocked"].values() for r in v)) + "."
            return tr("Quita las propuestas marcadas en rojo para enviar las demás.")
        people, bad = clean_people(self.people_rows)
        if bad:
            return bad[0]
        if not people:
            return tr("Añade al menos una persona con su correo.")
        return ""

    def update_send(self) -> None:
        if self.mode != "prepare":
            return
        labels = self.labels()
        seen: dict[str, int] = {}
        for v in labels.values():
            seen[v.lower()] = seen.get(v.lower(), 0) + 1
        for bid, lab in self.dup_marks.items():
            lab.setVisible(seen.get(labels.get(bid, "").lower(), 0) > 1)
        try:
            chk = self.check()
        except Exception as e:  # noqa: BLE001
            chk = {"blocked": {}, "warnings": [str(e)]}
        self.last_check = chk
        self._fill_banners(chk)
        people, bad = clean_people(self.people_rows)
        for i, r in enumerate(self.people_rows):
            w = self.person_widgets[i] if i < len(self.person_widgets) else None
            if not w:
                continue
            email = (r.get("email") or "").strip()
            msg = ""
            if (r.get("name") or "").strip() and not email:
                msg = tr("Sin correo no entra: añade uno o quítala.")
            elif email and not EMAIL.match(email):
                msg = tr("Ese correo no parece válido.")
            w["note"].setText(msg)
            w["note"].setVisible(bool(msg))
            w["email"].setProperty("bad", bool(msg))
            w["email"].style().unpolish(w["email"])
            w["email"].style().polish(w["email"])
        self.two_choose.setVisible(sum(1 for x in people if x["chooses"]) > 1)
        why = self.reason(chk)
        self.why.setText(why)
        self.why.setVisible(bool(why))
        n = len(people)
        self.send_btn.setText(tr("Enviar a {n} persona").format(n=n) if n == 1 else
                              tr("Enviar a {n} personas").format(n=n))
        self.send_btn.setEnabled(not why and not self.busy)

    def send(self) -> bool:
        """Crea la propuesta y la sube a Drive, después de enseñar a quién y qué sale. False si no se envía."""
        from collab import proposals as P
        chk = self.check()
        why = self.reason(chk)
        if why or self.busy:
            if why:
                self._info(why)
            return False
        people, _bad = clean_people(self.people_rows)
        labels = self.labels()
        title = self.frow.get("name") or tr("Propuesta")
        try:
            drive = self.drive()
            if not drive.connected():
                self._info(tr("Para enviarla hace falta conectar Google Drive (Ajustes › Almacenamiento y nube)."))
                return False
        except Exception as e:  # noqa: BLE001
            self._info(tr("No se ha podido usar Google Drive: {e}").format(e=e))
            return False
        text = confirm_text(people, [labels[b] for b in self.picked], chk["warnings"], self.days, title)
        if not self._confirm("Enviar la propuesta", text, tr("Enviar")):
            return False
        try:
            p = self.props().create(self.fid, list(self.picked), people, labels=labels, title=title,
                                    sources=self.sources(), message=self.msg.text().strip())
        except P.PrivacyBlocked as e:
            self._info(claro(e))
            self.update_send()
            return False
        except Exception as e:  # noqa: BLE001
            self._info(tr("No se ha podido preparar la propuesta: {e}").format(e=e))
            return False
        self.rid = p["id"]
        self._run_publish(drive, p["id"])
        return True

    def _run_publish(self, drive, rid: str) -> None:
        from collab.transport import proposal_drive as PD
        self.busy = True
        if self.mode == "prepare":
            self.send_btn.setEnabled(False)
            self.send_btn.setText(tr("Enviando…"))

        def work():
            try:
                return PD.publish(drive, self.props(), rid), None
            except Exception as e:  # noqa: BLE001
                return None, e
        if self.sync:
            self._published(*work())
            return
        threading.Thread(target=lambda: self._bridge.done.emit(*work()), name="proposal-send", daemon=True).start()

    def _published(self, stats, err) -> None:
        self.busy = False
        if err is not None:
            self._info(tr("No se ha podido enviar: {e}\nLa propuesta queda preparada: puedes volver a "
                          "enviarla.").format(e=err))
            if self.rid:
                self.show_sent(self.rid)
            return
        if stats and stats.get("link") and self.mode == "prepare":
            self._apply_days(stats["link"], self.days)
        if self.rid:
            self.show_sent(self.rid)

    def _apply_days(self, link_id: str, days: int | None) -> None:
        from collab.transport import drive as LD
        ln = LD.Links.for_cfg(self.cfg)
        try:
            ln.extend(link_id, None if days is None else self.clock() + days * DAY)
        finally:
            ln.close()

    # ================================================== 2 · DESPUÉS DE ENVIAR
    def link(self) -> dict | None:
        from collab.transport import drive as LD
        from collab.transport import proposal_drive as PD
        if not self.rid or not os.path.isfile(os.path.join(self.cfg, "colaboracion", "colab.db")):
            return None
        ln = LD.Links.for_cfg(self.cfg)
        try:
            return ln.find(PD.ORIGIN, self.rid)
        finally:
            ln.close()

    def sent_model(self, rid: str) -> dict:
        """Todo lo que enseña «Después de enviar», sin widgets."""
        from collab import inbox as IB
        from collab.transport import drive as LD
        pr = self.props()
        p = pr.get(rid)
        ch = pr.chosen(rid)
        allp = pr.picks(rid)
        names = {x["id"]: x["name"] for x in p["people"]}
        self._color = {x["name"]: i for i, x in enumerate(p["people"])}
        inbox = pr.box.items(origin="history.proposal", link_id=rid)
        files = p.get("files") or {}
        pending = {}
        for it in inbox:
            ref = files.get(it["file_id"]) or {}
            pid = ref.get("person")
            if pid:
                pending.setdefault(pid, []).append(dict(it, branch=ref.get("branch")))
        items = []
        for it in p["items"]:
            try:
                b = self.st.branch(it["branch"])
                head = self.st.action(b["head"]) if b["head"] is not None else None
                changed = head is None or head["state_sha"] != it["state_sha"]
                bname, is_main = b["name"], bool(b["is_main"])
            except Exception:  # noqa: BLE001 - la rama ya no está
                changed, bname, is_main = True, "", False
            who = []
            for pid, pk in allp.items():
                if pk["branch"] == it["branch"]:
                    who.append({"name": names.get(pid, pid), "chose": True, "verified": pk["verified"]})
            for pid, its in pending.items():
                for x in its:
                    if x["branch"] == it["branch"] and not any(w["name"] == names.get(pid) for w in who):
                        who.append({"name": names.get(pid, pid), "chose": False, "verified": False,
                                    "text": x["text"]})
            items.append({"branch": it["branch"], "label": it["label"], "image": it["image"], "bname": bname,
                          "action": it["action"], "changed": changed, "main": is_main, "who": who,
                          "chosen": (p.get("applied") or {}).get("branch") == it["branch"]})
        d = p.get("drive") or {}
        people = []
        for x in p["people"]:
            pk = allp.get(x["id"])
            g = (d.get("people") or {}).get(x["id"]) or {}
            row = {"id": x["id"], "name": x["name"], "chooses": x["chooses"], "pick": None, "verified": False,
                   "pending": pending.get(x["id"], []), "access": bool(g.get("perm"))}
            if pk:
                row["pick"] = pk["label"]
                row["verified"] = pk["verified"]
            people.append(row)
        rec = self.link()
        st = LD.status(rec, self.clock()) if rec else None
        choosers = {x["id"] for x in p["people"] if x["chooses"]}
        waiting_ok = [names.get(pid, pid) for pid in pending
                      if pid in choosers and names.get(pid, pid) not in ch.get("unconfirmed", [])]
        ch = dict(ch, unconfirmed=list(ch.get("unconfirmed") or []) + waiting_ok,     # lo de Drive sin confirmar
                  picked=[(names[pid], allp[pid]["label"]) for pid in names
                          if pid in choosers and pid in allp and allp[pid]["verified"]])
        return {"p": p, "chosen": ch, "text": chosen_text(ch), "items": items, "people": people, "link": rec,
                "link_state": st, "inbox": inbox, "select": IB.SELECT}

    def show_sent(self, rid: str) -> None:
        self.mode = "sent"
        self.rid = rid
        m = self.sent_model(rid)
        self.model = m
        p = m["p"]
        self.title.setText(tr("Propuesta enviada") if p.get("status") != "draft" else tr("Propuesta preparada"))
        sent_at = (p.get("drive") or {}).get("sent_at") or p.get("created")
        self.sub.setText(f"{p['title']} · {len(p['items'])} " + tr("propuestas") +
                         (f" · {tr('enviada')} {day_word(sent_at, self.clock())} "
                          f"{time.strftime('%H:%M', time.localtime(sent_at))}" if p.get("status") != "draft"
                          else " · " + tr("sin enviar")))
        again = _btn(tr("Volver a enviar") if p.get("status") != "draft" else tr("Enviar"))
        again.clicked.connect(self.resend)
        off = _btn(tr("Quitar el acceso"), "ppBtn")
        off.clicked.connect(self.take_access)
        off.setEnabled(any(x["access"] for x in m["people"]))
        wd = _btn(tr("Retirar la propuesta"), "ppDangerBtn")
        wd.clicked.connect(self.withdraw)
        self._head_buttons([again, off, wd])
        self.b_again, self.b_off, self.b_withdraw = again, off, wd
        _clear(self.body)
        top = QVBoxLayout()
        top.setContentsMargins(16, 12, 16, 0)
        top.setSpacing(6)
        ban = _banner(m["text"], "info")
        ban.text.setStyleSheet(f"color: {T.TEXT}; font-size: 12.5px;")
        self.sent_text = ban.text
        top.addWidget(ban)
        st = m["link_state"]
        if st and st["state"] == "pending":
            f = _banner(tr("Quitar el acceso: pendiente (sin red) · se reintenta solo"), "warn")
            r = _btn(tr("Reintentar ahora"), "ppLink")
            r.clicked.connect(self.take_access)
            f.layout().addWidget(r)
            top.addWidget(f)
        self.body.addLayout(top)
        cols = QHBoxLayout()
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(0)
        left = QWidget()
        left.setObjectName("ppScrollBody")
        grid = QGridLayout(left)
        grid.setContentsMargins(16, 12, 16, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.cards = {}
        self._fit = []
        for i, it in enumerate(m["items"]):
            grid.addWidget(self._card(it), i // 3, i % 3, Qt.AlignTop | Qt.AlignLeft)
        grid.setRowStretch(grid.rowCount(), 1)
        grid.setColumnStretch(3, 1)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(left)
        col.addWidget(sc, 1)
        self._fit_area, self._fit_text_h = sc, 250
        self._fit_later()
        col.addWidget(_lbl(self._w(tr("«Marcar como elegida» aprueba esa rama y le pone el hito «Elegida por el cliente». "
                                      "«Hacerla principal» es aparte.")), wrap=True), 0)
        col.itemAt(1).widget().setContentsMargins(16, 0, 16, 10)
        cw = QFrame()
        cw.setObjectName("ppCol")
        cw.setLayout(col)
        cols.addWidget(cw, 1)
        right = QFrame()
        right.setObjectName("ppColR")
        right.setFixedWidth(380)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(16, 12, 16, 12)
        rv.setSpacing(8)
        n_ch = sum(1 for x in m["people"] if x["chooses"])
        hh = QHBoxLayout()
        hh.addWidget(_lbl(tr("Personas"), "ppH"))
        hh.addWidget(_lbl(tr("{a} eligen · {b} opinan · Drive no dice quién ha entrado").format(
            a=n_ch, b=len(m["people"]) - n_ch), wrap=True), 1)
        rv.addLayout(hh)
        self.person_rows = {}
        for i, x in enumerate(m["people"]):
            rv.addWidget(self._person_row(x, i))
        rv.addStretch(1)
        rv.addWidget(_lbl(tr("Cada persona en su carpeta; no ve a las demás. Lo que llega de Drive es una propuesta "
                             "hasta que la confirmas."), wrap=True))
        rec = m["link"]
        exp = QHBoxLayout()
        if rec and st and st["state"] not in ("revoked",):
            exp.addWidget(_lbl(tr("Sin caducidad") if rec.get("expires") is None else
                               tr("Caduca el {d}").format(d=time.strftime("%d/%m", time.localtime(rec["expires"])))))
            ch = _btn(tr("Cambiar"), "ppLink")
            ch.clicked.connect(self.change_expiry)
            exp.addWidget(ch)
        elif rec:
            exp.addWidget(_lbl(tr("Acceso quitado")))
        exp.addStretch(1)
        rv.addLayout(exp)
        cols.addWidget(right)
        self.body.addLayout(cols, 1)

    def _card(self, it: dict) -> QFrame:
        f = QFrame()
        f.setObjectName("ppCard")
        f.setProperty("chosen", it["chosen"])
        f.setFixedWidth(CARD_W + 24)
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(6)
        th = self._thumb(it["image"], it["label"])
        v.addWidget(th)
        self._fit.append((th, [f], 24))
        v.addWidget(_lbl(it["label"], "ppName"))
        v.addWidget(_lbl(self._w(tr("interna: rama «{n}»")).format(n=it["bname"] or "—"), "ppFaint", wrap=True))
        for w in it["who"]:
            h = QHBoxLayout()
            h.setSpacing(6)
            h.addWidget(_avatar(w["name"], getattr(self, "_color", {}).get(w["name"], 0)))
            if w["chose"]:
                t = w["name"] + " " + tr("eligió") + ("" if w["verified"] else " · " + tr("sin confirmar"))
            else:
                t = f"{w['name']}: «{(w.get('text') or '')[:40]}»"
            h.addWidget(_lbl(t, "ppK", wrap=True), 1)
            v.addLayout(h)
        if it["changed"]:
            v.addWidget(_lbl(self._w(tr("⚠ La rama cambió después de proponerla: lo elegido es la imagen de entonces.")),
                             "ppWarnTxt", wrap=True))
            again = _btn(tr("Volver a proponerla"), "ppLink")
            again.clicked.connect(lambda: self.propose_again())
            v.addWidget(again, 0, Qt.AlignLeft)
        mark = _btn(tr("Elegida ✓") if it["chosen"] else tr("Marcar como elegida"))
        mark.setEnabled(not it["chosen"] and not it["changed"])
        mark.clicked.connect(lambda _=False, b=it["branch"]: self.mark_chosen(b))
        v.addWidget(mark)
        main = _btn(tr("Es la principal") if it["main"] else tr("Hacerla principal"))
        main.setEnabled(not it["main"] and bool(it["bname"]))
        main.clicked.connect(lambda _=False, b=it["branch"]: self.make_main(b))
        v.addWidget(main)
        self.cards[it["branch"]] = {"frame": f, "mark": mark, "main": main}
        return f

    def _person_row(self, x: dict, i: int) -> QFrame:
        f = QFrame()
        f.setObjectName("ppPerson")
        h = QHBoxLayout(f)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(9)
        h.addWidget(_avatar(x["name"], i), 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(2)
        v.addWidget(_lbl(f"{x['name']} · " + (tr("elige") if x["chooses"] else tr("opina")), "ppName"))
        btns = []
        if x["pick"]:
            v.addWidget(_lbl(tr("Eligió la {l}").format(l=x["pick"]) if x["pick"].startswith("Propuesta") else
                             tr("Eligió «{l}»").format(l=x["pick"]), "ppK"))
            v.addWidget(_lbl(tr("confirmada") if x["verified"] else tr("sin confirmar"), "ppFaint"))
        for it in x["pending"]:
            sug = tr("elige") if it["suggestion"] == self.model["select"] and x["chooses"] else \
                tr("opina") if not x["chooses"] else tr("comenta")
            v.addWidget(_lbl(f"«{it['text'][:80]}» · Drive · {sug} · " + tr("sin confirmar"), "ppK", wrap=True))
            b = _btn(tr("Confirmar"), "ppLink")
            b.clicked.connect(lambda _=False, iid=it["id"]: self.confirm_item(iid))
            btns.append(b)
            n = _btn(tr("Solo leído"), "ppLink")
            n.clicked.connect(lambda _=False, iid=it["id"]: self.dismiss_item(iid))
            btns.append(n)
        if not x["pick"] and not x["pending"]:
            v.addWidget(_lbl(tr("Sin respuesta") + (" · " + tr("aún tiene acceso") if x["access"] else ""), "ppK"))
        bh = QHBoxLayout()
        bh.setSpacing(14)
        for b in btns:
            bh.addWidget(b)
        bh.addStretch(1)
        v.addLayout(bh)
        h.addLayout(v, 1)
        self.person_rows[x["id"]] = {"frame": f, "buttons": btns}
        return f

    # -- acciones después de enviar
    def _reload(self) -> None:
        if self.rid:
            self.show_sent(self.rid)

    def confirm_item(self, iid: str) -> None:
        try:
            self.props().confirm(self.rid, iid)
        except Exception as e:  # noqa: BLE001
            self._info(claro(e))
        self._reload()

    def dismiss_item(self, iid: str) -> None:
        try:
            self.props().box.dismiss(iid)
        except Exception as e:  # noqa: BLE001
            self._info(claro(e))
        self._reload()

    def mark_chosen(self, branch: str) -> dict:
        r = self.props().apply_choice(self.rid, branch)
        if not r.get("ok"):
            self._info(r.get("why", ""))
        self._reload()
        return r

    def make_main(self, branch: str) -> None:
        self.st.set_main(branch)
        self._reload()

    def resend(self) -> bool:
        p = self.props().get(self.rid)
        try:
            chk = self.props().recheck(self.rid)
        except Exception as e:  # noqa: BLE001 - un «no» confirmado: no se envía
            self._info(claro(e))
            return False
        try:
            drive = self.drive()
            if not drive.connected():
                self._info(tr("Para enviarla hace falta conectar Google Drive (Ajustes › Almacenamiento y nube)."))
                return False
        except Exception as e:  # noqa: BLE001
            self._info(claro(e))
            return False
        people = [x for x in p["people"] if x.get("email")]
        text = confirm_text(people, [it["label"] for it in p["items"]], chk.get("warnings") or [],
                            None if not self.link() or self.link().get("expires") is None else
                            max(0, round((self.link()["expires"] - self.clock()) / DAY)), p["title"])
        if not self._confirm("Volver a enviar", text, tr("Enviar")):
            return False
        self._run_publish(drive, self.rid)
        return True

    def take_access(self) -> bool:
        from collab.transport import drive as LD
        from collab.transport import proposal_drive as PD
        if not self._ask("Quitar el acceso", tr("Nadie podrá volver a abrir sus carpetas. Lo elegido y lo comentado "
                                                "se conservan, y la puedes volver a enviar.")):
            return False
        rec = self.link()
        try:
            PD.revoke_link(self.cfg, self.drive(), self.rid)
            if rec:
                ln = LD.Links.for_cfg(self.cfg)
                try:
                    ln.mark_revoked(rec["id"], "manual")
                finally:
                    ln.close()
        except Exception as e:  # noqa: BLE001 - sin red: queda pendiente y se reintenta
            if rec:
                ln = LD.Links.for_cfg(self.cfg)
                try:
                    ln.mark_pending(rec["id"], f"manual: {claro(e)}")
                finally:
                    ln.close()
            self._info(tr("No se ha podido quitar el acceso ahora: queda pendiente y se reintenta solo."))
        self._reload()
        return True

    def withdraw(self) -> bool:
        if not self._ask("Retirar la propuesta", tr("Se quita el acceso a todos y la propuesta deja de estar "
                                                    "abierta. Lo comentado se conserva.")):
            return False
        from collab.transport import proposal_drive as PD
        p = self.props().get(self.rid)
        if any(g.get("perm") for g in ((p.get("drive") or {}).get("people") or {}).values()):
            try:
                PD.unpublish(self.drive(), self.props(), self.rid)
            except Exception as e:  # noqa: BLE001
                self._info(tr("No se ha podido quitar el acceso: {e}\nNo se ha retirado.").format(e=e))
                return False
        self.props().withdraw(self.rid)
        self.show_prepare()
        return True

    def change_expiry(self) -> None:
        rec = self.link()
        if not rec:
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        for d, name in EXPIRY:
            a = menu.addAction(tr("Desde hoy: ") + tr(name) if d else tr(name))
            a.triggered.connect(lambda _=False, d=d: (self._apply_days(rec["id"], d), self._reload()))
        menu.exec(self.mapToGlobal(QPoint(self.width() - 200, self.height() - 60)))

    def propose_again(self) -> None:
        p = self.props().get(self.rid)
        self.show_prepare([it["branch"] for it in p["items"]],
                          [{"name": x["name"], "email": x["email"], "chooses": x["chooses"]} for x in p["people"]])


def open_sheet(host, env: str) -> ProposeSheet | None:
    """Desde la tira del historial: la hoja del documento abierto en `env` (Studio, Graphics o Vector)."""
    from collab import proposal_render as PR
    from history import live as HL
    import history_shell as HSH
    if not PR.supported(env):
        return None
    trk, st = HL.tracker(env), HSH.store()
    if trk is None or st is None:
        return None
    trk.flush()
    fid, _ = trk.current()
    if not fid:
        return None
    old = getattr(host, "propose_sheet", None)
    if old is not None:
        old.hide()
        old.deleteLater()
    sh = ProposeSheet(host.cfg, st, fid, host.shell)
    host.propose_sheet = sh
    place(host, sh)
    sh.open()
    sh.show()
    sh.raise_()
    sh.setFocus()
    return sh


def place(host, sheet: QWidget) -> None:
    """Encima de la zona de trabajo, sobre la barra de abajo (márgenes de la maqueta)."""
    bar = host.bar
    g = bar.mapTo(host.shell, QPoint(0, 0))
    top = 12
    area = host.column.parentWidget() if host.column is not None else None
    if area is not None:
        top = area.mapTo(host.shell, QPoint(0, 0)).y() + 56
    h = max(420, g.y() - top - 8)
    sheet.setGeometry(g.x() + 14, g.y() - h - 8, max(900, bar.width() - 28), h)
