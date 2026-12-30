"""Compartir (aprobado por David: «la C, pero luego que puedas ver lo que tienes compartido… como la B»).

- `ShareDialog`: ventana en dos pasos. Paso 1, qué y con qué nombre; paso 2, protección en tarjetas y caducidad, con
  la galería al lado tal como la verá el cliente. «Quitar la marca de agua…» pregunta solo esta vez o siempre; con
  un perfil que no la deja quitar («Máxima»), desactivado y con el motivo. La entrega de Events abre directamente el
  paso 2 con `delivery` fijo: sin marca y a tamaño completo, sin poder cambiarlo.
- `LinksScreen`: pantalla «Enlaces compartidos» del Shell (como Library y Ajustes): filtros y origen a la izquierda,
  aviso de lo que caduca en 7 días, tabla de todos los enlaces y la ficha del elegido (copiar, abrir, prorrogar o sin
  caducidad, quitar el acceso público).
La lógica está en `share_core` (sin Qt); los textos pasan por `settings_link.tr` y los colores son los de `theme`.
"""
from __future__ import annotations

import os
import time

import numpy as np
from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton, QScrollArea,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import app_settings_ui as ASU
import settings_link as SL
import share_core as SC
import theme as T
from collab.transport import drive as LD

tr = SL.tr
STATE_COLOR = {"ok": T.OK, "none": T.OK, "expiring": T.WARN, "expired": T.DANGER, "revoked": T.MUTED,
               "pending": T.WARN}

QSS = f"""
QDialog#shareDialog, QWidget#linksScreen {{ background: {ASU.T.CHROME}; }}
QFrame#shCard {{ border: 1px solid {T.LINE}; border-radius: 10px; background: transparent; }}
QFrame#shCard[on="true"] {{ border: 1px solid {T.ACCENT}; background: {ASU.SELECTED}; }}
QFrame#shCard[off="true"] QLabel {{ color: {T.FAINT}; }}
QLabel#shTitle {{ color: {T.TEXT_STRONG}; font-size: 18px; font-weight: 700; }}
QLabel#shH1 {{ color: {T.TEXT_STRONG}; font-size: 21px; font-weight: 700; }}
QLabel#shName {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 600; }}
QLabel#shMuted {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#shLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QLabel#shPill {{ border-radius: 9px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
QFrame#shStep {{ background: {T.LINE}; border-radius: 1px; }}
QFrame#shStep[on="true"] {{ background: {T.ACCENT}; }}
QFrame#shSide {{ background: {ASU.PANEL_DEEP}; }}
QFrame#shPreview {{ background: {T.CHROME}; border-left: 1px solid {T.LINE}; }}
QFrame#shWarn {{ background: {T.veil(T.WARN, 0.08)}; border: 1px solid {T.veil(T.WARN, 0.35)}; border-radius: 10px; }}
QPushButton#shBtn {{ min-height: 30px; padding: 0 14px; border-radius: 8px; border: 1px solid {ASU.EDGE};
  background: {ASU.FIELD}; color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QPushButton#shBtn:hover {{ border-color: {ASU.EDGE_HOVER}; }}
QPushButton#shBtn:disabled {{ color: {T.FAINT}; }}
QPushButton#shDanger {{ min-height: 30px; padding: 0 14px; border-radius: 8px; border: 1px solid rgba(229,72,77,0.4);
  background: transparent; color: {T.DANGER}; font-size: 12.5px; }}
QPushButton#shPrimary {{ min-height: 34px; padding: 0 18px; border-radius: 9px; border: 0; color: white;
  font-size: 13px; font-weight: 600; background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T.ACCENT_FILL},
  stop:1 {T.VIOLET}); }}
QPushButton#shPrimary:disabled {{ background: {ASU.SELECTED}; color: {T.FAINT}; }}
QPushButton#shLink {{ border: 0; background: transparent; color: {ASU.PINK_SOFT}; font-size: 12px; text-align: left;
  padding: 0; }}
QPushButton#shLink:disabled {{ color: {T.FAINT}; }}
QPushButton#shNav {{ border: 0; border-radius: 8px; padding: 8px 10px; text-align: left; color: {ASU.TEXT_SOFT};
  font-size: 13px; background: transparent; }}
QPushButton#shNav:checked {{ background: {ASU.SELECTED}; color: {T.TEXT_STRONG}; }}
QLineEdit#shField {{ min-height: 30px; border-radius: 8px; border: 1px solid {ASU.EDGE}; background: {ASU.FIELD};
  color: {T.TEXT_STRONG}; padding: 0 10px; }}
QTableWidget#shTable {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px;
  color: {T.TEXT}; gridline-color: transparent; selection-background-color: {ASU.SELECTED}; }}
QTableWidget#shTable::item {{ padding: 6px 8px; border-bottom: 1px solid {ASU.SELECTED}; }}
QHeaderView::section {{ background: {T.SURFACE}; color: {T.MUTED}; border: 0; border-bottom: 1px solid {T.LINE};
  padding: 8px; font-size: 10.5px; font-weight: 600; }}
"""


ICONS = {
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
            '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "copy": '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
}


def icon(name: str, size: int, color: str = T.ICON) -> QPixmap:
    """Los iconos de Ajustes y los cuatro de aquí, con el mismo trazo."""
    if name not in ICONS:
        return ASU.svg_pixmap(name, size, color)
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QPainter
    from PySide6.QtSvg import QSvgRenderer
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>').encode()
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(data)).render(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def _lbl(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _btn(text: str, name: str = "shBtn", icon: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(globals()["icon"](icon, 14, T.TEXT_STRONG if name != "shDanger" else T.DANGER))
    return b


def _pill(state: str, text: str) -> QLabel:
    c = STATE_COLOR.get(state, T.MUTED)
    lb = _lbl(text, "shPill")
    lb.setStyleSheet(f"color: {c}; background: {_alpha(c, 0.15)};")
    return lb


def _alpha(hexcol: str, a: float) -> str:
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def _polish(w, prop: str, val) -> None:
    w.setProperty(prop, val)
    w.style().unpolish(w)
    w.style().polish(w)


def to_pixmap(rgb: np.ndarray) -> QPixmap:
    rgb = np.ascontiguousarray(rgb[:, :, :3])
    h, w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())


def qimage_rgb(img: QImage) -> np.ndarray | None:
    if img is None or img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    arr = np.frombuffer(ptr, np.uint8, img.bytesPerLine() * h).reshape(h, img.bytesPerLine())
    return arr[:, :w * 3].reshape(h, w, 3).copy()


def _crop_to(rgb: np.ndarray, aspect: float) -> np.ndarray:
    """Recorte centrado a la proporción del marco (ancho / alto)."""
    h, w = rgb.shape[:2]
    if w / h > aspect:
        nw = max(1, int(h * aspect))
        return rgb[:, (w - nw) // 2:(w - nw) // 2 + nw]
    nh = max(1, int(w / aspect))
    return rgb[(h - nh) // 2:(h - nh) // 2 + nh]


def _days_from_rec(rec: dict) -> str:
    st = rec["status"] if "status" in rec else LD.status(rec)
    if st["state"] in ("revoked", "expired", "pending"):
        return "—"
    return "—" if st["days_left"] is None else f"{st['days_left']} días"


# ======================================================================= ventana C
class ShareDialog(QDialog):
    """`kind` gallery | review | delivery. `images`: imágenes RGB (uint8) para la vista del cliente (las primeras).
    Al aceptar: `result` = {kind, name, profile, days, mark_scope ('' | once | always), comments}. `comments` (solo la
    entrega, D-247): True = el enlace permite comentar (por defecto en una nueva), False = solo ver; `was_view_only`
    = ya estaba compartida solo para ver (empieza en «Solo ver»: no se amplía sin que se elija). `only_marked`: lo
    sensible (PORTRAIT) sale siempre con marca y por correo: ni perfiles sin marca ni «Quitar la marca»."""

    def __init__(self, parent=None, kind: str = "gallery", name: str = "", count: int = 0, images=(),
                 cfg_dir: str | None = None, profile: str = "", days="default", title: str = "",
                 comments: bool = True, was_view_only: bool = False, only_marked: bool = False):
        super().__init__(parent)
        self.setObjectName("shareDialog")
        self.setStyleSheet(ASU.QSS + QSS)
        self.setWindowTitle(tr("Compartir"))
        self.resize(1060, 660)
        self.cfg = cfg_dir
        self.kind = kind
        self.delivery = kind == SC.DELIVERY
        self.images = [im for im in images if im is not None][:7]
        self.profile = profile or SC.default_profile(kind, cfg_dir)
        dflt = SC.default_days(kind, cfg_dir)
        self.days = dflt if days == "default" else days
        self.mark_scope = ""
        self.comments = bool(comments) and not was_view_only
        self.was_view_only = was_view_only
        self.only_marked = only_marked
        self.result: dict | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        left = QWidget()
        left.setFixedWidth(420)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(24, 22, 24, 20)
        lv.setSpacing(14)
        head = QHBoxLayout()
        ic = self.ic = QLabel()
        ic.setPixmap(ASU.svg_pixmap("share", 20, ASU.PINK_SOFT))
        head.addWidget(ic)
        head.addWidget(_lbl(title or {"gallery": tr("Compartir la galería"), "review": tr("Compartir para revisar"),
                                      "delivery": tr("Compartir la entrega")}.get(kind, tr("Compartir")),
                            "shTitle"), 1)
        self.step_lb = _lbl("", "shMuted")
        head.addWidget(self.step_lb)
        lv.addLayout(head)
        bars = QHBoxLayout()
        self.step_bars = []
        for _ in range(2):
            f = QFrame()
            f.setObjectName("shStep")
            f.setFixedHeight(3)
            bars.addWidget(f)
            self.step_bars.append(f)
        lv.addLayout(bars)
        self.steps = QStackedWidget()
        self.steps.addWidget(self._step1(name, count))
        self.steps.addWidget(self._step2())
        lv.addWidget(self.steps, 1)
        nav = QHBoxLayout()
        self.back = _btn(tr("‹ Atrás"))
        self.back.clicked.connect(lambda: self.go(0))
        nav.addWidget(self.back)
        nav.addStretch(1)
        self.cancel = _btn(tr("Cancelar"))
        self.cancel.clicked.connect(self.reject)
        nav.addWidget(self.cancel)
        self.next_btn = _btn(tr("Siguiente ›"), "shPrimary")
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.next_btn)
        lv.addLayout(nav)
        root.addWidget(left)
        root.addWidget(self._preview_side(), 1)
        self.go(1 if self.delivery else 0)
        self._refresh()
        import shell_inside_old as OLD
        OLD.wear(self)

    def retone(self, tone: str) -> None:
        self.ic.setPixmap(ASU.svg_pixmap("share", 20, tone or ASU.PINK_SOFT))
        if hasattr(self, "expiry"):
            self.expiry.setMinimumWidth(210 if tone else 170)

    # -------------------------------------------------------------- paso 1
    def _step1(self, name: str, count: int) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(10)
        v.addWidget(_lbl(tr("QUÉ COMPARTES"), "shLbl"))
        what = {"gallery": tr("Galería para ver: el cliente ve las fotos, marca favoritas y comenta."),
                "review": tr("Revisión de páginas: el cliente comenta cada página y aprueba o pide cambios."),
                "delivery": tr("Entrega final: las fotos editadas, para descargar.")}[self.kind]
        v.addWidget(_lbl(what, "shMuted", True))
        if count:
            v.addWidget(_lbl(tr("{n} archivos").format(n=count), "shName"))
        v.addSpacing(6)
        v.addWidget(_lbl(tr("NOMBRE QUE VERÁ EL CLIENTE"), "shLbl"))
        self.name_edit = QLineEdit(name)
        self.name_edit.setObjectName("shField")
        self.name_edit.textChanged.connect(lambda *_: self._refresh())
        v.addWidget(self.name_edit)
        v.addStretch(1)
        return w

    # -------------------------------------------------------------- paso 2
    def _step2(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(9)
        v.addWidget(_lbl(tr("CÓMO LO VERÁ EL CLIENTE"), "shLbl"))
        self.cards = {}
        for c in SC.cards(self.kind, self.cfg, self.profile):
            if self.only_marked and not c["marked"]:
                continue
            f = QFrame()
            f.setObjectName("shCard")
            f.setCursor(Qt.PointingHandCursor)
            h = QHBoxLayout(f)
            h.setContentsMargins(12, 9, 12, 9)
            ic = QLabel()
            ic.setPixmap(icon("lock" if c["per_guest"] else "privacy", 18, T.MUTED))
            h.addWidget(ic)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(_lbl(c["label"], "shName"))
            col.addWidget(_lbl(c["text"], "shMuted", True))
            h.addLayout(col, 1)
            if c["default"] and not self.only_marked:
                h.addWidget(_pill("ok", tr("Por defecto")))
            f.mousePressEvent = lambda _e, pid=c["id"]: self.set_profile(pid)
            self.cards[c["id"]] = f
            v.addWidget(f)
        if self.delivery:
            v.addWidget(_lbl(tr("La entrega va siempre sin marca y a tamaño completo."), "shMuted", True))
        else:
            v.addWidget(SL.link(tr("El perfil por defecto · Cambiar en Ajustes ›"), "share", "mark_" + self.kind))
        if self.delivery:
            v.addSpacing(4)
            v.addWidget(_lbl(tr("QUIÉN TENGA EL ENLACE"), "shLbl"))
            self.comment_cards = {}
            for on, name, text in (
                    (True, tr("Puede comentar"),
                     tr("Puede ver, descargar y comentar las fotos. Los comentarios los ve cualquiera que tenga el "
                        "enlace; te llegan como propuestas y nada cambia hasta que lo confirmas.")),
                    (False, tr("Solo ver"), tr("Puede ver y descargar las fotos, sin comentarios."))):
                f = QFrame()
                f.setObjectName("shCard")
                f.setCursor(Qt.PointingHandCursor)
                h = QHBoxLayout(f)
                h.setContentsMargins(12, 9, 12, 9)
                col = QVBoxLayout()
                col.setSpacing(1)
                col.addWidget(_lbl(name, "shName"))
                col.addWidget(_lbl(text, "shMuted", True))
                h.addLayout(col, 1)
                f.mousePressEvent = lambda _e, on=on: self.set_comments(on)
                self.comment_cards[on] = f
                v.addWidget(f)
            if self.was_view_only:
                v.addWidget(_lbl(tr("Esta entrega ya se compartió solo para ver: sigue así salvo que elijas "
                                    "«Puede comentar»."), "shMuted", True))
        v.addSpacing(4)
        v.addWidget(_lbl(tr("CADUCIDAD"), "shLbl"))
        h = QHBoxLayout()
        self.expiry = ASU.select(SC.expiry_choices(self.kind, self.cfg), self.days, 170)
        self.expiry.currentIndexChanged.connect(self._set_days)
        h.addWidget(self.expiry)
        self.until = _lbl("", "shMuted")
        h.addWidget(self.until, 1)
        v.addLayout(h)
        b = SL.link(tr("La caducidad por defecto · Cambiar en Ajustes ›"))
        b.clicked.disconnect()                  # esta ventana tapa el programa: se cierra para ir a Ajustes
        b.clicked.connect(lambda: (self.reject(), SL.open_settings("share", "expiry_" + self.kind)))
        v.addWidget(b)
        v.addStretch(1)
        return w

    def _preview_side(self) -> QWidget:
        side = QFrame()
        side.setObjectName("shPreview")
        v = QVBoxLayout(side)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QFrame()
        bar.setFixedHeight(44)
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(18, 0, 18, 0)
        bh.addWidget(_lbl(tr("Vista del cliente"), "shMuted"))
        bh.addStretch(1)
        self.size_lb = _lbl("", "shMuted")
        bh.addWidget(self.size_lb)
        v.addWidget(bar)
        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(24, 16, 24, 16)
        bv.setSpacing(12)
        self.client_title = _lbl("", "shTitle")
        self.client_title.setAlignment(Qt.AlignCenter)
        bv.addWidget(self.client_title)
        self.grid = QGridLayout()
        self.grid.setSpacing(10)
        self.thumbs = []
        for i in range(7):
            lb = QLabel()
            lb.setAlignment(Qt.AlignCenter)
            lb.setStyleSheet(f"background: {ASU.SELECTED}; border-radius: 6px;")
            big = i < 3
            lb.setFixedSize(*((170, 200) if big else (126, 84)))
            self.grid.addWidget(lb, 0 if big else 1, i if big else i - 3, Qt.AlignCenter)
            self.thumbs.append(lb)
        gw = QWidget()
        gw.setLayout(self.grid)
        bv.addWidget(gw, 0, Qt.AlignCenter)
        self.dl_lb = _lbl("", "shMuted")
        self.dl_lb.setAlignment(Qt.AlignCenter)
        bv.addWidget(self.dl_lb)
        bv.addStretch(1)
        v.addWidget(body, 1)
        foot = QFrame()
        foot.setObjectName("shFoot")
        foot.setStyleSheet(f"QFrame#shFoot {{ border-top: 1px solid {T.LINE}; }}")
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(18, 10, 18, 10)
        self.mark_btn = _btn(tr("Quitar la marca de agua…"), "shLink")
        self.mark_btn.clicked.connect(self.ask_mark_off)
        fh.addWidget(self.mark_btn)
        self.mark_why = _lbl("", "shMuted", True)
        fh.addWidget(self.mark_why, 1)
        links = _btn(tr("Enlaces compartidos ›"), "shLink")
        links.setToolTip(tr("Todo lo que has compartido desde PhootFlow"))
        links.clicked.connect(lambda: (self.reject(), SL.open_links()))
        fh.addWidget(links)
        v.addWidget(foot)
        return side

    # -------------------------------------------------------------- estado
    def go(self, step: int) -> None:
        self.steps.setCurrentIndex(step)
        for i, f in enumerate(self.step_bars):
            _polish(f, "on", i <= step)
        self.step_lb.setText(tr("Paso {a} de 2").format(a=step + 1))
        self.back.setVisible(step == 1 and not self.delivery)
        self.next_btn.setText((tr("Enviar por correo") if self.only_marked else tr("Crear enlace")) if step == 1 else tr("Siguiente ›"))
        self._refresh()

    def _next(self) -> None:
        if self.steps.currentIndex() == 0:
            self.go(1)
            return
        self.result = {"kind": self.kind, "name": self.name_edit.text().strip(), "profile": self.profile,
                       "days": self.days, "mark_scope": self.mark_scope}
        if self.delivery:
            self.result["comments"] = self.comments
        self.accept()

    def set_comments(self, on: bool) -> None:
        self.comments = bool(on)
        self._refresh()

    def set_profile(self, pid: str) -> None:
        if self.delivery or pid not in self.cards:
            return
        self.profile = pid
        self.mark_scope = ""
        self._refresh()

    def _set_days(self, _i=None) -> None:
        self.days = self.expiry.currentData()
        self._refresh()

    def ask_mark_off(self) -> str:
        """«¿Solo esta vez o siempre?». Devuelve el alcance elegido o ''."""
        ok, why = SC.can_turn_off(self.profile, self.cfg)
        if not ok or self.only_marked:
            return ""
        dlg = MarkOffDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return ""
        from collab.transport import protection_prefs as PPF
        self.mark_scope = dlg.scope
        self.profile = PPF.NO_MARK
        if PPF.NO_MARK not in self.cards:
            self.cards[PPF.NO_MARK] = None
        self._refresh()
        return dlg.scope

    def _refresh(self) -> None:
        for pid, f in self.cards.items():
            if f is not None:
                _polish(f, "on", pid == self.profile)
        for on, f in getattr(self, "comment_cards", {}).items():
            _polish(f, "on", on == self.comments)
        self.until.setText(SC.until_text(self.days))
        name = self.name_edit.text().strip() if hasattr(self, "name_edit") else ""
        self.client_title.setText(name)
        self.next_btn.setEnabled(bool(name) or self.steps.currentIndex() == 1)
        p = SC._profiles(self.cfg).get(self.profile) or {}
        self.size_lb.setText(SC.describe(p) if p else "")
        dl = (p.get("download") or {})
        if self.delivery:
            self.dl_lb.setText(tr("💬 Comentar · Descargar permitido") if self.comments else
                               tr("Solo ver · Descargar permitido"))
        else:
            self.dl_lb.setText(tr("♡ Marcar favoritas · 💬 Comentar · ") +
                               (tr("Descargar permitido") if dl.get("final") or dl.get("preview") else
                                tr("Descargar desactivado")))
        ok, why = SC.can_turn_off(self.profile, self.cfg)
        self.mark_btn.setVisible(not self.delivery and not self.only_marked)
        self.mark_btn.setEnabled(ok)
        txt = why if not ok and not self.mark_scope else ""
        if self.mark_scope:
            from collab.transport import protection_prefs as PPF
            txt = tr("Sin marca · {s}").format(s=PPF.SCOPES[self.mark_scope].lower())
        self.mark_why.setText(txt if not self.delivery and not self.only_marked else "")
        for i, lb in enumerate(self.thumbs):
            if i < len(self.images):
                try:
                    src = _crop_to(self.images[i], lb.width() / lb.height())   # la marca, sobre lo que se ve
                    pm = to_pixmap(SC.preview(src, self.profile, self.cfg, {"project": name}, max_px=400))
                    lb.setPixmap(pm.scaled(lb.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
                except Exception:   # noqa: BLE001 - la vista previa nunca impide compartir
                    lb.clear()
            lb.setVisible(i < max(3, len(self.images)))


class MarkOffDialog(QDialog):
    """«Quitar la marca de agua»: solo esta vez o siempre (`scope` once | always)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from collab.transport import protection_prefs as PPF
        self.setObjectName("shareDialog")
        self.setStyleSheet(ASU.QSS + QSS)
        self.setWindowTitle(tr("Quitar la marca de agua"))
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)
        v.addWidget(_lbl(tr("Quitar la marca de agua"), "shName"))
        v.addWidget(_lbl(tr("El cliente verá las fotos limpias, reducidas como hasta ahora. La entrega final no "
                            "cambia."), "shMuted", True))
        self.group = QButtonGroup(self)
        self.radios = {}
        for k, extra in (("once", tr("(este enlace)")), ("always", tr("(las nuevas, de ahora en adelante)"))):
            r = QRadioButton(f"{PPF.SCOPES[k]}  {extra}")
            r.setStyleSheet(f"color: {T.TEXT_STRONG};")
            self.group.addButton(r)
            self.radios[k] = r
            v.addWidget(r)
        self.radios["once"].setChecked(True)
        h = QHBoxLayout()
        h.addStretch(1)
        c = _btn(tr("Cancelar"))
        c.clicked.connect(self.reject)
        h.addWidget(c)
        ok = _btn(tr("Quitar"), "shPrimary")
        ok.clicked.connect(self.accept)
        h.addWidget(ok)
        v.addLayout(h)
        import shell_inside_old as OLD
        OLD.wear(self)

    @property
    def scope(self) -> str:
        return "always" if self.radios["always"].isChecked() else "once"


# ======================================================================= pantalla B
class _Job(QObject):
    done = Signal(object, str)


class LinksScreen(QWidget):
    """«Enlaces compartidos» en el Shell. `drive_factory()` = el Drive para quitar el acceso (por defecto
    `drive.Drive(cfg)`); `ask`/`info` se pueden sustituir en pruebas."""
    titleChanged = Signal(str)

    def __init__(self, cfg_dir: str, shell=None, drive_factory=None, parent=None):
        super().__init__(parent)
        self.setObjectName("linksScreen")
        self.setStyleSheet(ASU.QSS + QSS)
        self.cfg = cfg_dir
        self.shell = shell
        self.drive_factory = drive_factory
        self.filter = "all"
        self.origin = ""
        self.rows: list[dict] = []
        self.sel: str = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._nav())
        root.addWidget(self._center(), 1)
        root.addWidget(self._detail())
        self.refresh()
        import shell_inside_old as OLD
        OLD.wear(self)

    def retone(self, tone: str) -> None:
        self.ic.setPixmap(icon("link", 24, tone or ASU.PINK_SOFT))

    # -------------------------------------------------------------- columnas
    def _nav(self) -> QWidget:
        f = QFrame()
        f.setObjectName("shSide")
        f.setFixedWidth(248)
        f.setStyleSheet(f"QFrame#shSide {{ border-right: 1px solid {T.LINE}; }}")
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 16, 12, 14)
        v.setSpacing(3)
        v.addWidget(_lbl(tr("ENLACES COMPARTIDOS"), "shLbl"))
        self.nav = {}
        grp = QButtonGroup(self)
        for key, text in SC.FILTERS + tuple(("origin:" + o, n) for o, n in SC.ORIGIN_NAMES.items()):
            if key == "origin:events":
                v.addSpacing(10)
                v.addWidget(_lbl(tr("ORIGEN"), "shLbl"))
            b = QPushButton(text)
            b.setObjectName("shNav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if key == "expiring":
                b.setStyleSheet(f"color: {T.WARN};")
            b.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            grp.addButton(b)
            v.addWidget(b)
            self.nav[key] = b
        self.nav["all"].setChecked(True)
        v.addStretch(1)
        v.addWidget(_lbl(tr("Caducidad y marca por defecto"), "shMuted"))
        v.addWidget(SL.link(tr("Cambiar en Ajustes ›"), "share", "expiry_gallery"))
        return f

    def _center(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(26, 18, 26, 18)
        v.setSpacing(12)
        h = QHBoxLayout()
        ic = QLabel()
        self.ic = ic
        ic.setPixmap(icon("link", 24, ASU.PINK_SOFT))
        h.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_lbl(tr("Enlaces compartidos"), "shH1"))
        col.addWidget(_lbl(tr("Todo lo que has compartido desde PhootFlow, de todos los módulos"), "shMuted"))
        h.addLayout(col, 1)
        self.search = QLineEdit()
        self.search.setObjectName("shField")
        self.search.setPlaceholderText(tr("Buscar…"))
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(lambda *_: self.refresh())
        h.addWidget(self.search)
        v.addLayout(h)
        self.warn = QFrame()
        self.warn.setObjectName("shWarn")
        wh = QHBoxLayout(self.warn)
        wh.setContentsMargins(14, 8, 10, 8)
        self.warn_text = _lbl("", "")
        self.warn_text.setStyleSheet(f"color: {T.WARN}; font-size: 12.5px;")
        self.warn_text.setWordWrap(True)
        wh.addWidget(self.warn_text, 1)
        b = _btn(tr("Prorrogar 30 días"))
        b.clicked.connect(self.extend_expiring)
        wh.addWidget(b)
        v.addWidget(self.warn)
        self.table = QTableWidget(0, 6)
        self.table.setObjectName("shTable")
        self.table.setHorizontalHeaderLabels([tr("ORIGEN"), tr("TÍTULO"), tr("TIPO"), tr("PROTECCIÓN"),
                                              tr("ESTADO"), tr("QUEDAN")])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hd = self.table.horizontalHeader()
        hd.setSectionResizeMode(QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.itemSelectionChanged.connect(self._picked)
        v.addWidget(self.table, 1)
        self.empty = _lbl(tr("Todavía no has compartido nada. Se comparte desde Flow (galería o revisión) y desde "
                             "la entrega de Events."), "shMuted", True)
        v.addWidget(self.empty)
        return w

    def _detail(self) -> QWidget:
        f = QFrame()
        f.setObjectName("shSide")
        f.setFixedWidth(300)
        f.setStyleSheet(f"QFrame#shSide {{ border-left: 1px solid {T.LINE}; }}")
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 20, 18, 16)
        v.setSpacing(10)
        self.d_title = _lbl("", "shTitle", True)
        self.d_meta = _lbl("", "shMuted", True)
        v.addWidget(self.d_title)
        v.addWidget(self.d_meta)
        h = QHBoxLayout()
        self.b_copy = _btn(tr("Copiar enlace"), icon="copy")
        self.b_copy.clicked.connect(self.copy_link)
        self.b_open = _btn(tr("Abrir"), icon="eye")
        self.b_open.clicked.connect(self.open_link)
        h.addWidget(self.b_copy, 1)
        h.addWidget(self.b_open)
        v.addLayout(h)
        v.addWidget(_lbl(tr("CADUCIDAD"), "shLbl"))
        self.d_state = QHBoxLayout()
        v.addLayout(self.d_state)
        g = QGridLayout()
        g.setSpacing(8)
        self.b_ext = {}
        for i, (key, text) in enumerate((("+30", tr("+30 días")), ("+90", tr("+90 días")),
                                         ("none", tr("Sin caducidad")))):
            b = _btn(text)
            b.clicked.connect(lambda _=False, k=key: self.extend(k))
            g.addWidget(b, i // 2, i % 2, 1, 2 if i == 2 else 1)
            self.b_ext[key] = b
        v.addLayout(g)
        v.addWidget(_lbl(tr("PROTECCIÓN"), "shLbl"))
        self.d_prot = _lbl("", "shMuted", True)
        self.d_prot.setStyleSheet(f"color: {T.TEXT}; font-size: 12.5px;")
        v.addWidget(self.d_prot)
        self.d_prot_hint = _lbl("", "shMuted", True)
        v.addWidget(self.d_prot_hint)
        v.addStretch(1)
        self.b_revoke = _btn(tr("Quitar el acceso público"), "shDanger", "lock")
        self.b_revoke.clicked.connect(self.revoke)
        v.addWidget(self.b_revoke)
        v.addWidget(_lbl(tr("Los archivos siguen en tu Drive; el enlace deja de funcionar."), "shMuted", True))
        self.detail_box = f
        return f

    # -------------------------------------------------------------- datos
    def title(self) -> str:
        return tr("Enlaces compartidos")

    def set_filter(self, key: str) -> None:
        if key.startswith("origin:"):
            o = key.split(":", 1)[1]
            self.origin = "" if self.origin == o else o
            self.filter = "all"
        else:
            self.filter, self.origin = key, ""
        for k, b in self.nav.items():
            b.setChecked(k == key and (not k.startswith("origin:") or self.origin))
        if self.origin == "" and key.startswith("origin:"):
            self.nav["all"].setChecked(True)
        self.refresh()

    def refresh(self) -> None:
        try:
            cnt = SC.counts(self.cfg)
            self.rows = SC.rows(self.cfg, self.filter, self.origin, self.search.text())
        except Exception:   # noqa: BLE001 - una base dañada no tumba la pantalla
            cnt, self.rows = {}, []
        for k, b in self.nav.items():
            name = dict(SC.FILTERS).get(k) or SC.ORIGIN_NAMES.get(k.split(":", 1)[-1], k)
            b.setText(f"{name}   {cnt.get(k, 0)}")
            if k.split(":", 1)[-1] not in ("events", "flow", "history") and k.startswith("origin:"):
                b.setVisible(bool(cnt.get(k, 0)) or self.filter == k)   # los módulos, solo si tienen enlaces
        days = SL.warn_days(self.cfg)            # Ajustes › Compartir › «Avisar antes»
        exp = [r for r in SC.rows(self.cfg) if r["status"]["state"] in ("ok", "expiring")
               and r["status"].get("days_left") is not None and r["status"]["days_left"] <= days] if cnt else []
        self.warn.setVisible(bool(exp))
        if exp:
            first = exp[0]
            self.warn_text.setText(tr("{n} enlace(s) caducan en {k} días o menos: «{t}» ({d}).").format(
                n=len(exp), k=days, t=first["title"], d=_days_from_rec(first)))
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            st = r["status"]
            vals = [r["origin_name"], r["title"] or "—", r["kind_name"], r["prot"], st["label"], _days_from_rec(r)]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j == 4:
                    it.setForeground(Qt.GlobalColor.white)
                    from PySide6.QtGui import QColor
                    it.setForeground(QColor(STATE_COLOR.get(st["state"], T.MUTED)))
                if j == 1:
                    it.setToolTip(tr("Creado el {d}").format(d=time.strftime("%d/%m/%Y",
                                                                               time.localtime(r["created"]))))
                self.table.setItem(i, j, it)
        self.table.setVisible(bool(self.rows) or bool(cnt.get("all")))
        self.empty.setVisible(not cnt.get("all"))
        idx = next((i for i, r in enumerate(self.rows) if r["id"] == self.sel), 0 if self.rows else -1)
        if idx >= 0:
            self.table.selectRow(idx)
        self._show(self.rows[idx] if idx >= 0 else None)

    def _picked(self) -> None:
        r = self.table.currentRow()
        if 0 <= r < len(self.rows):
            self.sel = self.rows[r]["id"]
            self._show(self.rows[r])

    def current(self) -> dict | None:
        return next((r for r in self.rows if r["id"] == self.sel), None)

    def _show(self, r: dict | None) -> None:
        self.detail_box.setEnabled(r is not None)
        while self.d_state.count():
            it = self.d_state.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().setParent(None)
        if r is None:
            self.d_title.setText(tr("Nada elegido"))
            self.d_meta.setText("")
            self.d_prot.setText("")
            self.d_prot_hint.setText("")
            return
        self.sel = r["id"]
        st = r["status"]
        self.d_title.setText(r["title"] or "—")
        self.d_meta.setText(f"{r['origin_name']} · {r['kind_name']} · " + tr("creado el {d}").format(
            d=time.strftime("%d/%m/%Y", time.localtime(r["created"]))))
        when = (tr("Caduca el {d}").format(d=time.strftime("%d/%m", time.localtime(st["expires"])))
                if st["expires"] and st["state"] in ("ok", "expiring") else st["label"])
        self.d_state.addWidget(_pill(st["state"], when))
        if st["days_left"] is not None and st["state"] in ("ok", "expiring"):
            self.d_state.addWidget(_lbl(_days_from_rec(r), "shMuted"))
        self.d_state.addStretch(1)
        live = st["state"] != "revoked"
        for b in self.b_ext.values():
            b.setEnabled(live)
        self.b_copy.setEnabled(bool(r.get("url")) and live)
        self.b_open.setEnabled(bool(r.get("url")))
        self.b_revoke.setEnabled(live)
        self.d_prot.setText(r["prot"])
        self.d_prot_hint.setText(tr("La entrega va siempre sin marca.") if r["kind"] == "delivery" else
                                 tr("La marca se cambia al compartir desde {o} («Más › Protección y "
                                    "caducidad…»).").format(o=r["origin_name"]))

    # -------------------------------------------------------------- acciones
    def _links(self):
        return LD.Links.for_cfg(self.cfg)

    def extend(self, key: str) -> None:
        r = self.current()
        if r is None:
            return
        ln = self._links()
        try:
            if key == "none":
                ln.extend(r["id"], None)
            else:
                base = max(time.time(), r.get("expires") or 0)
                ln.extend(r["id"], base + int(key[1:]) * LD.DAY)
        finally:
            ln.close()
        self.refresh()

    def extend_expiring(self) -> None:
        ln = self._links()
        try:
            for r in ln.expiring(SL.warn_days(self.cfg)):
                ln.extend(r["id"], r["expires"] + 30 * LD.DAY)
        finally:
            ln.close()
        self.refresh()

    def copy_link(self) -> None:
        r = self.current()
        if r and r.get("url"):
            QGuiApplication.clipboard().setText(r["url"])

    def open_link(self) -> None:
        r = self.current()
        if r and r.get("url", "").startswith("https://"):
            QDesktopServices.openUrl(QUrl(r["url"]))

    def ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def info(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def revoke(self) -> None:
        r = self.current()
        if r is None or not self.ask(tr("Quitar el acceso público"),
                                     tr("«{t}» dejará de abrirse con el enlace. Los archivos siguen en tu Drive y "
                                        "puedes volver a compartirlos. ¿Quitar el acceso?").format(t=r["title"])):
            return
        try:
            if self.drive_factory is not None:
                d = self.drive_factory()
            else:
                import drive as gdrive
                d = gdrive.Drive(self.cfg)
            ln = self._links()
            try:
                ln.revoke(r["id"], d)
            finally:
                ln.close()
        except Exception as e:   # noqa: BLE001
            self.info(tr("Quitar el acceso público"),          # nunca se da por quitado lo que sigue abierto
                      tr("No se ha podido quitar: el enlace sigue abriéndose. Queda «Pendiente de quitar» y se "
                         "vuelve a intentar solo (al abrir PhootFlow y cada hora). Motivo: {e}").format(e=e))
        self.refresh()


# ======================================================================= enganche con Flow (pestaña Compartir)
def flow_images(view, s: dict, n: int = 7) -> list:
    """Hasta `n` imágenes para la vista del cliente: las fotos de la galería o las páginas de la revisión."""
    out = []
    try:
        if s.get("kind") == "review":
            import flow_render as FR
            for i in view._review_pages(s)[:n]:
                out.append(qimage_rgb(FR.thumbnail(view.doc, i, view.cache, 420)))
        else:
            for it in (s.get("items") or [])[:n]:
                out.append(qimage_rgb(view.cache.get(it["src"], 512)))
    except Exception:   # noqa: BLE001 - sin vista previa se comparte igual
        pass
    return [im for im in out if im is not None]


def _apply(view, s: dict, res: dict) -> None:
    """Lo elegido en la ventana, sobre la compartición: perfil (o quitar la marca) y caducidad pendiente."""
    import collab.transport.flow_compat as SH
    if res["mark_scope"]:
        if s.get("protection") == SH.PPF.NO_MARK:
            pass
        else:
            SH.turn_off_mark(s, res["mark_scope"], drive=view._drive())
    elif res["profile"] != (s.get("protection") or ""):
        if s.get("mark_off"):
            SH.restore_mark(s, drive=view._drive())       # queda apuntado que la marca vuelve
        SH.set_protection(s, res["profile"], view._drive())
    s["expiry_days"] = res["days"]


def flow_new(view, s: dict, count: int) -> bool:
    """Ventana C al crear una galería o revisión en Flow. False si se cancela (la compartición no se crea)."""
    dlg = ShareDialog(view, s["kind"], s.get("name", ""), count, flow_images(view, s), view.cfg_dir,
                      s.get("protection") or "")
    if dlg.exec() != QDialog.Accepted or not dlg.result:
        return False
    s["name"] = dlg.result["name"] or s.get("name", "")
    _apply(view, s, dlg.result)
    return True


def flow_edit(view, s: dict) -> bool:
    """«Protección y caducidad…» de una compartición que ya existe (abre en el paso 2). True si cambió."""
    dlg = ShareDialog(view, s["kind"], s.get("name", ""), len(s.get("items") or []), flow_images(view, s),
                      view.cfg_dir, s.get("protection") or "", title=tr("Protección y caducidad"))
    dlg.go(1)
    dlg.back.hide()
    if dlg.exec() != QDialog.Accepted or not dlg.result:
        return False
    _apply(view, s, dlg.result)
    if s.get("published"):          # ya tiene enlace: la caducidad nueva se pone ya
        flow_published(view, s)
    return True


def flow_published(view, s: dict) -> None:
    """Tras publicar: la caducidad elegida en la ventana (una vez; luego se cambia en «Enlaces compartidos»)."""
    if "expiry_days" not in s:
        return
    try:
        SC.apply_expiry(view.cfg_dir, "flow", s["id"], s.pop("expiry_days"))
    except Exception:   # noqa: BLE001 - la caducidad de Ajustes sigue valiendo
        pass


# ======================================================================= enganche con Events (entrega)
def events_images(main, n: int = 7) -> list:
    """Las primeras fotos conservadas, para la vista del cliente: la vista previa del análisis (en disco o en memoria) o, si no hay, la foto."""
    import cv2
    out = []
    for ph in [p for p in main.photos if getattr(p, "keep", True)][:n]:
        try:
            bgr = None
            if getattr(ph, "preview_path", "") and os.path.exists(ph.preview_path):
                bgr = _imread(ph.preview_path)
            for data in (getattr(ph, "preview", b""), getattr(ph, "thumb", b"")):
                if bgr is None and data:
                    bgr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                bgr = _imread(ph.path)
            if bgr is not None:
                out.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        except Exception:   # noqa: BLE001 - una foto que no se lee no quita la vista de las demás
            continue
    return out


def _imread(path: str):
    """Como `cv2.imread` reducido, pero con tildes en la ruta (en Windows, OpenCV no las abre)."""
    import cv2
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_REDUCED_COLOR_4)


# Sustituible (pruebas, selftest): fn(main, cloud) -> días | None | "default" | False (False = no exportar).
delivery_prompt = None
LAST_DAYS = "share/delivery_days"          # en QSettings de Events: lo último elegido (vacío = lo de Ajustes)


def _last_days(main):
    st = getattr(main, "s", None)
    v = str(st.value(LAST_DAYS, "") if st is not None else "")
    if v == "none":
        return None
    return int(v) if v.isdigit() else "default"


def events_before(main, cloud: dict) -> bool:
    """Ventana C para la entrega, al **empezar** (exportar o «Procesar todo»; nunca a mitad): paso 2 con `delivery`
    fijo —sin marca, tamaño completo, sin poder cambiarlo— y la caducidad (lo último elegido o la de Ajustes): un
    clic. False = no exportar."""
    if delivery_prompt is not None:
        days = delivery_prompt(main, cloud)
        if days is False:
            return False
        main._share_days = days
        return True
    import library_ui as LU
    from collab.transport import events as CTE
    cfg = LU._cfg_dir(None)
    session = os.path.basename(os.path.normpath(main.src.text().strip())) or tr("Entrega")
    out = main.out_dir()
    dlg = ShareDialog(main, SC.DELIVERY, session, len(main.photos), events_images(main), cfg,
                      days=_last_days(main), was_view_only=CTE.current_role(cfg, out) == CTE.VIEW)
    dlg.next_btn.setText(tr("Exportar y compartir"))
    if dlg.exec() != QDialog.Accepted or not dlg.result:
        return False
    days = dlg.result["days"]
    main._share_days = days
    try:                                                  # lo elegido, para cuando se suba (D-247)
        CTE.set_next_role(cfg, out, dlg.result.get("comments", True))
    except OSError:
        pass
    st = getattr(main, "s", None)
    if st is not None:
        st.setValue(LAST_DAYS, "none" if days is None else str(days))
    return True


def events_published(main, link: str) -> None:
    """Tras subir la entrega: la caducidad elegida en la ventana para su enlace."""
    days = main.__dict__.pop("_share_days", "default")
    if not link:
        return
    try:
        import library_ui as LU
        SC.apply_expiry(LU._cfg_dir(None), "events", os.path.normcase(os.path.abspath(main.out_dir())), days)
    except Exception:   # noqa: BLE001
        pass
