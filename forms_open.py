"""FORMS: empezar y abrir (lámina «FormsEnsamblajeInicio», D-265). `Start` = «¿Qué quieres hacer?», encima de la pieza vacía; `OpenDialog` = «Abrir»,
con piezas y ensamblajes en la misma lista. Las fichas (`Cards`) son las mismas en los dos."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontInfo, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import forms_pictures as FP3
import render_icons as RI
import shell_buttons as B
import shell_inside_old as OLD
import theme as T
from forms import importer as IM
from forms import kinds as K
from forms_canvas import ACCENT
from forms_panels import button, label, tr

KINDS = {"form": "Pieza", "weld": "Pieza soldada", "assembly": "Ensamblaje"}
ICONS = {"form": "component", "weld": "weld", "assembly": "asm_add"}
STATE = {"damaged": "Dañad{}: se abrirá lo último bueno", "unsaved": "Sin guardar: se abrirá el autoguardado"}
GAP = 5
QSS = f"""
QFrame#foBox {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QPushButton#foX {{ border: 0; background: transparent; color: {T.TEXT_SOFT}; font-size: 16px; min-width: 24px; max-width: 24px; min-height: 24px; padding: 0; }}
QPushButton#foX:hover {{ color: {RI.STRONG}; }}
QPushButton#foLink {{ border: 0; background: transparent; color: {ACCENT}; font-weight: 700; padding: 0 2px; min-height: 22px; }}
QPushButton#foPick {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 11px; }}
QPushButton#foPick:hover, QPushButton#foPick:focus, QPushButton#foPick[first="true"] {{ border-color: {ACCENT}; }}
QListWidget#foCards {{ background: transparent; border: 0; outline: 0; }}
QFrame#fmSeg {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#fmSeg QPushButton {{ border: 0; border-radius: 7px; background: transparent; color: {T.TEXT_SOFT}; padding: 0 14px; min-height: 28px; font-weight: 600; }}
QFrame#fmSeg QPushButton:checked {{ background: {ACCENT}; color: {T.INK}; }}
QLabel#fmTitle {{ color: {RI.STRONG}; font-size: 15px; font-weight: 700; }}
QLabel#fmLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QLabel#fmHint {{ color: {T.MUTED}; font-size: 11.5px; }}
"""


class _Card(QStyledItemDelegate):
    """Una ficha: dibujo, nombre, «Pieza» o «Ensamblaje», cuándo, y el aviso si lo hay."""

    def sizeHint(self, _o, i) -> QSize:
        return i.data(Qt.SizeHintRole) or QSize(180, 180)

    def paint(self, p: QPainter, o, i) -> None:
        r = i.data(Qt.UserRole)
        cards: Cards = self.parent()
        on = bool(o.state & QStyle.State_Selected) and cards.marks
        hot = bool(o.state & QStyle.State_MouseOver) or not cards.marks and cards.hasFocus() and bool(o.state & QStyle.State_HasFocus)
        box = QRectF(o.rect).adjusted(GAP, GAP, -GAP, -GAP)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(QPen(QColor(ACCENT if on or hot else T.EDGE), 2 if on else 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(box, 9, 9)
        f = QFont(o.font)
        foot = 68 if cards.warned else 50
        pic = box.adjusted(8, 8, -8, -foot)
        p.fillRect(pic, QColor(T.SURFACE_3))
        got = cards.pictures.of(r)
        pm = got["pixmap"] if got else None
        if pm is not None and not pm.isNull():
            s = pm.size().scaled(pic.size().toSize(), Qt.KeepAspectRatio)
            p.drawPixmap(QRect(round(pic.center().x() - s.width() / 2), round(pic.center().y() - s.height() / 2), s.width(), s.height()), pm)
        else:                                                 # aún no está, o no se puede dibujar
            ic = RI.pixmap(ICONS[r["kind"]], 28, ACCENT)
            p.setOpacity(0.5)
            p.drawPixmap(round(pic.center().x() - 14), round(pic.center().y() - 14), ic)
            p.setOpacity(1)
        x, y, w = pic.x(), pic.bottom() + 5, pic.width()
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(RI.STRONG))
        p.drawText(QRectF(x, y, w, 18), Qt.AlignVCenter, p.fontMetrics().elidedText(r["name"], Qt.ElideRight, round(w)))
        f.setPixelSize(max(12, QFontInfo(o.font).pixelSize() - 2))
        p.setFont(f)
        t = tr(KINDS[r["kind"]])
        bw = p.fontMetrics().horizontalAdvance(t) + 12
        good = r["kind"] == "assembly"
        back = QColor(ACCENT if good else T.EDGE)
        back.setAlpha(45 if good else 110)
        p.setPen(Qt.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(QRectF(x, y + 20, bw, 16), 4, 4)
        p.setPen(QColor(B.tone_of(ACCENT) if good else T.TEXT_SOFT))              # escrito, no relleno: de día, el tono oscuro
        p.drawText(QRectF(x, y + 20, bw, 16), Qt.AlignCenter, t)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(x + bw + 7, y + 20, w - bw - 7, 16), Qt.AlignVCenter, p.fontMetrics().elidedText(meta(r, cards.here), Qt.ElideRight, round(w - bw - 7)))
        if r["state"] in STATE:
            p.setPen(QColor(T.WARN))
            p.drawText(QRectF(x, y + 38, w, 16), Qt.AlignVCenter, p.fontMetrics().elidedText(trouble(r), Qt.ElideRight, round(w)))
        p.restore()


def trouble(r: dict) -> str:
    return tr(STATE[r["state"]].format("o" if r["kind"] == "assembly" else "a"))


def meta(r: dict, here: str) -> str:
    n = r.get("copies")
    out = [f"{n} {tr('pieza' if n == 1 else 'piezas')}"] if n else []
    return " · ".join(out + [tr("abierto ahora" if r["kind"] == "assembly" else "abierta ahora") if r["id"] == here else tr(FP3.when(r["modified"]))])


class Cards(QListWidget):
    """Las fichas. `marks` = se eligen antes de abrir; sin él, un clic abre."""
    opened = Signal(object)

    def __init__(self, pictures, size: QSize, marks: bool = True, parent=None):
        super().__init__(parent)
        self.pictures, self.card, self.marks, self.here, self.warned = pictures, size, marks, "", False
        self.setObjectName("foCards")
        self.setViewMode(QListWidget.IconMode)
        self.setMovement(QListWidget.Static)
        self.setResizeMode(QListWidget.Adjust)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setItemDelegate(_Card(self))
        self.itemActivated.connect(lambda i: self.opened.emit(i.data(Qt.UserRole)))
        if not marks:
            self.itemClicked.connect(lambda i: self.opened.emit(i.data(Qt.UserRole)))
        pictures.ready.connect(self._news)                       # de la ficha, no suelta: al cerrarse deja de escuchar

    def _news(self, *_a) -> None:
        self.viewport().update()

    def fill(self, rows: list[dict], here: str = "") -> None:
        self.here, self.warned = here, any(r["state"] in STATE for r in rows)
        self.blockSignals(True)
        self.clear()
        for r in rows:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, r)
            it.setData(Qt.AccessibleTextRole, f"{r['name']}, {tr(KINDS[r['kind']])}, {meta(r, here)}" + (f", {trouble(r)}" if r["state"] in STATE else ""))
            it.setToolTip(r["name"])
            it.setSizeHint(self.card + QSize(0, 18 * self.warned))
            if r["state"] == "newer":                         # el nombre ya dice que es de una versión más nueva
                it.setFlags(Qt.NoItemFlags)
            self.addItem(it)
        self.blockSignals(False)
        self.pictures.want(rows)

    def row(self) -> dict | None:
        it = self.currentItem()
        return it.data(Qt.UserRole) if it is not None and it.isSelected() else None


def _pick(icon: str, title: str, text: str, fn) -> QPushButton:
    """Un botón grande con su dibujo y su explicación."""
    b = QPushButton()
    b.setObjectName("foPick")
    b.setCursor(Qt.PointingHandCursor)
    b.setAccessibleName(tr(title))
    b.setAccessibleDescription(tr(text))
    b.clicked.connect(lambda *_: fn())
    h = QHBoxLayout(b)
    h.setContentsMargins(14, 12, 12, 12)
    h.setSpacing(12)
    ic = QLabel()
    ic.setPixmap(RI.pixmap(icon, 28, ACCENT))
    h.addWidget(ic, 0, Qt.AlignTop)
    v = QVBoxLayout()
    v.setSpacing(3)
    v.addWidget(label(title, "fmTitle", False))
    v.addWidget(label(text), 1, Qt.AlignTop)
    h.addLayout(v, 1)
    for w in b.findChildren(QLabel):
        w.setAttribute(Qt.WA_TransparentForMouseEvents)
    b.setMinimumHeight(84)
    return b


class Start(QFrame):
    """«¿Qué quieres hacer?»: la pieza vacía ya está detrás; al dibujar se quita solo."""
    W, H, SHORT = 640, 500, 288

    def __init__(self, host, v):
        super().__init__(host)
        self.v = v
        self.setObjectName("foBox")
        self.setStyleSheet(QSS)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("¿Qué quieres hacer?", "fmTitle", False), 1)
        x = button("×", v.start_over, "Quitar y ver la pieza vacía", name="foX")
        x.setAccessibleName(tr("Quitar"))
        top.addWidget(x)
        lay.addLayout(top)
        four = QGridLayout()
        four.setSpacing(10)
        self.picks = [_pick(ic, t, text, fn) for ic, t, text, fn in (
            ("component", "Una pieza", "De un solo bloque. Dibuja y da volumen.", v.start_over),
            ("flange", "Una chapa", "Una lámina que se corta y se dobla.", self._sheet),
            ("weld", "Una pieza soldada", "Tubos, perfiles y placas unidos para siempre: un bastidor, una reja, un soporte.", v.new_weld),
            ("asm_add", "Un ensamblaje", "Piezas sueltas que se montan y se pueden desmontar.", v.new_assembly))]
        self.picks[0].setProperty("first", True)
        for i, b in enumerate(self.picks):
            four.addWidget(b, i // 2, i % 2)
        lay.addLayout(four)
        self.last = QWidget()
        h = QHBoxLayout(self.last)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label("SIGUE CON LO ÚLTIMO", "fmLbl", False), 1)
        h.addWidget(button("Ver todo ›", v.open_dialog, name="foLink"))
        lay.addWidget(self.last)
        self.cards = Cards(v.pictures, QSize(198, 170), False)
        self.cards.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cards.opened.connect(v.open_row)
        lay.addWidget(self.cards, 1)
        self.foot = label("También puedes soltar aquí un STEP, un IGES, una pieza de SolidWorks o un dibujo.", wrap=False)
        lay.addWidget(self.foot)
        self.rows: list[dict] = []
        self.hide()

    def _sheet(self) -> None:
        """Una chapa empieza por su base: se dibuja y se le da el espesor."""
        self.v.start_over()
        self.v.set_tool("rect")
        self.v.ui.say("Dibuja la base y empújala (P) lo que mide de gruesa. Luego, «Pestaña»", 9000)

    def look(self) -> None:
        """Lo último guardado, cada vez que se enseña."""
        self.rows = [r for r in FP3.listing(self.v.cfg) if r["state"] != "newer"][:3]
        self.cards.fill(self.rows)

    def fit(self, w: int, h: int) -> None:
        """En el centro del lienzo; si no cabe, sin lo último."""
        full = bool(self.rows) and h >= self.H + 70
        for x in (self.last, self.cards):
            x.setVisible(full)
        a = min(self.W, w - 20)
        self.cards.card = QSize(max(120, (a - 46) // 3), 170)
        tall = self.H if full else self.SHORT
        self.setGeometry((w - a) // 2, max(6, (h - tall) // 2 - 10), a, tall)
        for k in range(self.cards.count()):
            self.cards.item(k).setSizeHint(self.cards.card + QSize(0, 18 * self.cards.warned))


class OpenDialog(QDialog):
    """«Abrir»: piezas y ensamblajes juntos, con su dibujo."""

    def __init__(self, v):
        super().__init__(v)
        self.v = v
        self.rows = FP3.listing(v.cfg)
        self.here = "" if v.front.fresh else v.front.s.doc["id"]
        self.setWindowTitle(tr("Abrir"))
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(QSS)
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        self.box = QFrame()
        self.box.setObjectName("foBox")
        out.addWidget(self.box, 0, Qt.AlignCenter)
        lay = QVBoxLayout(self.box)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(label("Abrir", "fmTitle", False))
        seg = QFrame()
        seg.setObjectName("fmSeg")
        s = QHBoxLayout(seg)
        s.setContentsMargins(3, 3, 3, 3)
        s.setSpacing(2)
        self.kind, self.tabs, g = "", {}, QButtonGroup(self)
        for k, t in (("", "Todo"), ("form", "Piezas"), ("weld", "Soldadas"), ("assembly", "Ensamblajes")):
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setChecked(k == "")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=0, k=k: self.show_kind(k))
            g.addButton(b)
            s.addWidget(b)
            self.tabs[k] = b
        top.addWidget(seg)
        top.addStretch(1)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar por nombre"))
        self.find.setClearButtonEnabled(True)
        self.find.setFixedWidth(230)
        self.find.textChanged.connect(lambda _t: self.fill())
        top.addWidget(self.find)
        x = button("×", self.reject, "Cerrar", name="foX")
        x.setAccessibleName(tr("Cerrar"))
        top.addWidget(x)
        lay.addLayout(top)
        self.cards = Cards(v.pictures, QSize(230, 188))
        self.cards.opened.connect(self.go)
        self.cards.itemSelectionChanged.connect(self._ok)
        lay.addWidget(self.cards, 1)
        self.none = label("")
        self.none.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.none, 1)
        foot = QHBoxLayout()
        disk = button("Un archivo del disco…", self.disk, "Uno de PhootFlow, un STEP, un IGES, una pieza de SolidWorks (.sldprt), Parasolid (.x_t) o un dibujo")
        foot.addWidget(disk)
        foot.addStretch(1)
        no = button("Cancelar", self.reject)
        self.ok = button("Abrir", lambda: self.go(self.cards.row()), "Intro", True)
        foot.addWidget(no)
        foot.addWidget(self.ok)
        for b in (x, disk, no):
            b.setAutoDefault(False)
        self.ok.setDefault(True)
        lay.addLayout(foot)
        self.fill()
        self._cover()
        self.cards.setFocus()
        v.window().installEventFilter(self)              # si la ventana se mueve o se maximiza, el velo va con ella
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    def _cover(self) -> None:
        """Ocupa la ventana entera, con el carril y las barras, y la oscurece."""
        v = self.v.window()
        at = v.mapToGlobal(v.rect().topLeft())
        self.setGeometry(at.x(), at.y(), v.width(), v.height())
        self.box.setFixedSize(min(1010, v.width() - 30), min(546, v.height() - 30))

    def resizeEvent(self, e) -> None:
        """El marco da a cada ventana un tamaño que deje aire en la pantalla (`OLD.fit`); esta tiene que taparla entera."""
        super().resizeEvent(e)
        if self.size() != self.v.window().size():
            QTimer.singleShot(0, self, self._cover)

    def eventFilter(self, o, e) -> bool:
        if e.type() in (QEvent.Move, QEvent.Resize):
            self._cover()
        return False

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(5, 7, 15, 150))

    def show_kind(self, k: str) -> None:
        self.kind = k
        self.tabs[k].setChecked(True)
        self.fill()

    def fill(self) -> None:
        from ui import _fold as plain_text
        t = plain_text(self.find.text())
        rows = [r for r in self.rows if self.kind in ("", r["kind"]) and t in plain_text(r["name"])]
        self.cards.fill(rows, self.here)
        first = next((k for k, r in enumerate(rows) if r["id"] != self.here and r["state"] != "newer"), -1)
        self.cards.setCurrentRow(first)
        self.cards.setVisible(bool(rows))
        self.none.setVisible(not rows)
        self.none.setText(tr("Nada se llama así." if t and self.rows else "Aún no hay ninguno guardado." if self.kind == "assembly" else "Aún no hay nada guardado."))
        self._ok()

    def _ok(self) -> None:
        r = self.cards.row()
        self.ok.setEnabled(r is not None)
        name = r["name"] if r else ""
        self.ok.setText(tr("Abrir") + (f" «{name if len(name) < 26 else name[:25] + '…'}»" if name else ""))

    def go(self, r: dict | None) -> None:
        if r is None or r["state"] == "newer":
            return
        self.accept()
        if r["id"] != self.here:
            self.v.open_row(r)

    def disk(self) -> None:
        p = self.v._open_path(tr("Qué archivo quieres abrir"), f"FORMS, {IM.programs().replace(' y ', ', ')} y dibujos (" + " ".join("*" + e for e in K.ALL) + f" {IM.masks()} *.pfvector *.svg)")
        if p:
            self.accept()
            self.v.open_path(p)
