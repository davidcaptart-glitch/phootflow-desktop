"""«Revisar» (Qt): las fotos de una en una, sin parar la entrada (lámina 3, D-217).

La misma sesión y las mismas teclas que «En directo» (`now_view.NowPage`), con dos diferencias: la foto **nunca** cambia sola
porque llegue otra, y al decidir se pasa a la siguiente por revisar. Con el dedo: → conservar, ← descartar.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QListView, QPushButton, QVBoxLayout

import theme as T
from assistant_ui import AVOID
from settings_link import tr

from . import alerts as A
from . import session as L
from .now_view import KEY, ArrivalDelegate, ArrivalModel, NowPage, PhotoView
from .ui_kit import LIVE, AlertBand, BigButton, count, rgba

ALL, FRESH, TODO, PROPOSED = "", "new", "todo", "proposed"
SWIPE = 110                     # px que hay que arrastrar para que cuente


class SwipePhoto(PhotoView):
    """La foto se arrastra con el dedo. El ratón y el lápiz no: usan los botones."""

    swiped = Signal(int)        # 1 = a la derecha, -1 = a la izquierda

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_AcceptTouchEvents)
        self.can = False

    def event(self, e):
        k = e.type()
        if k not in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            return super().event(e)
        pts = e.points() if k != QEvent.TouchCancel else []
        if not self.can or len(pts) != 1:                       # dos dedos o cancelado: nada
            self._to(0)
            self.can = self.can and k in (QEvent.TouchEnd, QEvent.TouchCancel)
            e.accept()
            return True
        d = pts[0].position() - pts[0].pressPosition()
        dx = int(d.x()) if abs(d.x()) > abs(d.y()) else 0
        if k == QEvent.TouchEnd:
            self._to(0)
            if abs(dx) >= SWIPE:
                self.swiped.emit(1 if dx > 0 else -1)
        else:
            self._to(dx)
        e.accept()
        return True

    def _to(self, dx: int) -> None:
        self.shift = dx
        self.hint = ("", "") if abs(dx) < SWIPE else (tr("Conservar"), T.OK) if dx > 0 else (tr("Descartar"), T.DANGER)
        self.update()


class ReviewPage(NowPage):
    close_event = Signal()

    def __init__(self):
        self.filter, self._kept_in = ALL, set()                 # las que el filtro ya enseñó no se van al decidirlas
        super().__init__()

    def _build(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.band = AlertBand()
        self.band.action.connect(self._alert_action)
        v.addWidget(self.band)
        top = QFrame()
        top.setObjectName("topbar")
        top.setFixedHeight(60)
        h = QHBoxLayout(top)
        h.setContentsMargins(18, 0, 14, 0)
        h.setSpacing(12)
        name = QLabel(tr("Revisar"))
        name.setObjectName("h1")
        self.todo = QLabel("")
        self.todo.setObjectName("muted")
        h.addWidget(name)
        h.addWidget(self.todo)
        h.addStretch(1)
        self.pill = QLabel("")
        self.pill.setFixedHeight(32)
        self.pill.setStyleSheet(f"background: {rgba(LIVE, .12)}; border: 1px solid {LIVE}; border-radius: 16px;"
                                f"color: {T.TEXT_STRONG}; padding: 0 12px;")
        h.addWidget(self.pill)
        self.b_filter = QPushButton(tr("Ver solo las nuevas"))
        self.b_filter.setObjectName("ghost")
        self.b_close = QPushButton(tr("Cerrar el evento…"))
        self.b_close.setObjectName("ghost")
        for b in (self.b_filter, self.b_close):
            b.setMinimumHeight(44)
            b.setFocusPolicy(Qt.NoFocus)
            h.addWidget(b)
        self.b_filter.clicked.connect(lambda: self.set_filter(ALL if self.filter else FRESH))
        self.b_close.clicked.connect(self.close_event)
        v.addWidget(top)

        mid = QVBoxLayout()
        mid.setContentsMargins(16, 14, 16, 10)
        mid.setSpacing(12)
        self.photo = SwipePhoto()
        self.photo.swiped.connect(lambda way: self.decide(keep=way > 0))
        mid.addWidget(self.photo, 1)
        self.toast = QFrame(self.photo)
        self.toast.setObjectName("liveToast")
        self.toast.setStyleSheet(f"QFrame#liveToast {{ background: {rgba(T.CHROME, .9)}; border-radius: 10px; }}")
        t = QHBoxLayout(self.toast)
        t.setContentsMargins(14, 6, 8, 6)
        t.setSpacing(12)
        self.said = QLabel("")
        t.addWidget(self.said)
        self.b_undo = QPushButton(tr("Deshacer"))
        self.b_undo.setMinimumHeight(44)
        self.b_undo.setFocusPolicy(Qt.NoFocus)
        self.b_undo.setToolTip(tr("Deshacer (Ctrl+Z)"))
        self.b_undo.clicked.connect(self.undo)
        t.addWidget(self.b_undo)
        self.toast.hide()

        row = QHBoxLayout()
        row.setSpacing(10)
        self.b_out = BigButton(tr("Descartar"), "x", "X", T.DANGER, tip=tr("Descartar (X). No se borra ni se mueve nada"))
        self.b_fav = BigButton(tr("Favorita"), "star", "F", T.SNAP)
        self.b_edit = BigButton(tr("Retocar en Studio"), "studio", "R")
        self.b_keep = BigButton(tr("Conservar"), "check", "P", T.OK)
        self.b_out.clicked.connect(lambda: self.decide(keep=False))
        self.b_keep.clicked.connect(lambda: self.decide(keep=True))
        self.b_fav.clicked.connect(self.toggle_fav)
        self.b_edit.clicked.connect(self.retouch)
        row.addStretch(1)
        for b in (self.b_out, self.b_fav, self.b_edit, self.b_keep):
            b.setMaximumWidth(230)
            row.addWidget(b, 4)
        row.addStretch(1)
        mid.addLayout(row)
        tip = QLabel(tr("Teclado: P conservar, X descartar, F favorita, R retocar; ← → solo pasan de foto  ·  "
                        "Con el dedo: desliza → conservar, ← descartar"))
        tip.setObjectName("meta")
        tip.setAlignment(Qt.AlignCenter)
        tip.setWordWrap(True)
        mid.addWidget(tip)
        v.addLayout(mid, 1)

        strip = QFrame()
        strip.setObjectName("filmstrip")
        strip.setProperty(AVOID, True)
        strip.setFixedHeight(100)
        sh = QHBoxLayout(strip)
        sh.setContentsMargins(14, 0, 14, 0)
        self.model = ArrivalModel()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setItemDelegate(ArrivalDelegate(self))
        self.list.setFlow(QListView.LeftToRight)
        self.list.setWrapping(False)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setAccessibleName(tr("Fotos en el orden en que llegaron"))
        self.list.setStyleSheet("QListView { background: transparent; border: none; }")
        self.list.clicked.connect(lambda i: self.show_key(i.data(KEY)["key"]))
        sh.addWidget(self.list, 1)
        v.addWidget(strip)
        self.b_last = QPushButton(self)                         # de «En directo»: aquí no se sigue a la última
        self.b_last.hide()

    # ------------------------------------------------------------------ qué se ve
    def bind(self, session) -> None:
        self.filter, self._kept_in = ALL, set()
        super().bind(session)
        self.toast.hide()

    def _wanted(self, r: dict) -> bool:
        if self.filter == FRESH:
            return r["key"] in self.fresh and not r["reviewed"]
        if self.filter == TODO:
            return not r["reviewed"]
        return self.filter != PROPOSED or (bool(r["proposal"]) and not r["reviewed"])

    def set_filter(self, which: str) -> None:
        self.filter, self._kept_in, self.key = which, set(), ""
        self.refresh()

    def refresh(self) -> None:
        if self.s is None:
            self.model.set_rows([])
            self.band.clear()
            return
        rows = [r for r in sorted(self.s.listing(), key=lambda r: r["seq"]) if r["state"] not in (L.LATE, L.LEFT)]
        now = {r["key"] for r in rows}
        self.fresh = (self.fresh | (now - self._known)) & now
        self._known = now
        self.pending = sum(not r["reviewed"] for r in rows)
        self.total = len(rows)
        self.news = sum(r["key"] in self.fresh and not r["reviewed"] for r in rows)
        if self.filter:
            self._kept_in |= {r["key"] for r in rows if self._wanted(r)}
            rows = [r for r in rows if r["key"] in self._kept_in]
        self.model.set_rows(rows)
        if self.model.row_of(self.key) < 0:
            self.key = ""
            first = self._next_key(-1) or (rows[0]["key"] if rows else "")
            if first:
                self._set_key(first)
        self._show_photo()
        self._second()

    @staticmethod
    def _ready(r: dict) -> bool:
        return not r["reviewed"] and (bool(r["version"]) or r["state"] in (L.ASIDE, L.FAILED))

    def _next_key(self, at: int) -> str:
        """La siguiente por revisar que ya se puede ver; al llegar al final, las que se quedaron atrás."""
        rows = self.model.rows
        return next((r["key"] for r in rows[at + 1:] + rows[:at + 1] if self._ready(r)), "")

    def _show_photo(self) -> None:
        super()._show_photo()
        self.photo.can = self.b_keep.isEnabled()
        self.b_last.hide()
        if not self.row():
            self.photo.message = (tr("No queda ninguna.") if self.filter
                                  else tr("Aún no ha llegado ninguna foto. En cuanto llegue, sale aquí."))

    def step(self, by: int) -> None:
        super().step(-by)                                       # aquí la tira va de la primera a la última

    def show_key(self, key: str) -> None:
        super().show_key(key)
        self.follow = False

    def go_last(self) -> None:
        if self.model.rows:
            self.show_key(self.model.rows[-1]["key"])

    # ------------------------------------------------------------------ decidir
    def decide(self, **kw) -> bool:
        at = self.model.row_of(self.key)
        if not super().decide(**kw):
            return False
        if "keep" in kw:
            following = self._next_key(at)
            if following:
                self.show_key(following)
            elif not self.pending:
                self._tell(self.said.text() + " · " + tr("ya no queda ninguna por revisar"))
        return True

    def _tell(self, text: str) -> None:
        super()._tell(text)
        self.b_undo.setVisible(self.s is not None and self.s.can_undo())
        self.toast.show()
        self._place_toast()

    def _place_toast(self) -> None:
        self.toast.adjustSize()
        self.toast.move((self.photo.width() - self.toast.width()) // 2, self.photo.height() - self.toast.height() - 14)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_toast()

    def _second(self) -> None:
        if self.s is None or not self.isVisible():
            return
        st = self.s.status()
        self.todo.setText(tr("{n} de {t} por revisar").format(n=self.pending, t=self.total) if self.pending
                          else tr("todas revisadas") if self.total else "")
        news = " · +" + count(self.news, "nueva", "nuevas") if self.news else ""
        stuck = st["folder_lost"] or st["hold"]
        self.pill.setText((tr("En pausa") if st["paused"] else tr("Parado") if stuck else tr("Siguen llegando")) + news)
        self.pill.setVisible(not st["closed"])
        self.b_filter.setText(tr("Ver todas") if self.filter else tr("Ver solo las nuevas"))
        self.b_filter.setEnabled(bool(self.filter or self.news))
        self.b_filter.setToolTip("" if self.b_filter.isEnabled() else tr("No ha llegado ninguna nueva desde que miraste"))
        self.b_close.setVisible(bool(self.total) and not self.pending)
        a = st["alert"]
        words = A.words(a, st) if a else None
        if words and words[0] == A.RED:                         # mirando fotos, solo interrumpe lo que hay que arreglar ya
            self.alert = a
            self.band.show_alert(*words)
        else:
            self.band.clear()
        if self.said.text() and self.clock() > self._said_until:
            self.said.setText("")
            self.toast.hide()
        self._caption()
