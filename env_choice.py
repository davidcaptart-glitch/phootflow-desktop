"""«¿En qué vas a trabajar?»: la primera vez se elige entorno (D-480, lámina «Elegir y cambiar de entorno»; con D-504, siempre uno).

Solo con el marco nuevo encendido y solo al abrir PhootFlow: detrás de la entrada de la primera vez, si toca, y delante de Inicio.
Una vez (`ASKED`); después se cambia con «Entorno», arriba de los módulos. Elegirlo en otro sitio también cuenta como contestado.
Con un solo entorno posible no se pregunta: se pone ese.

`choices` (sin ventana) dice qué se puede de cada uno. No decide nada de la licencia: con la regla de un solo entorno gratuito lo pregunta
`entorno_gratuito_ui.pick`, y el sí es del servidor."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

import brand_icons as BI
import shell_bars as SB
import shell_buttons as B
import shell_frame as F
import theme as T
from settings_link import tr

ASKED = "shell/marco_entorno_elegido"
FREE, PAID, OPEN, NO, SOON = "free", "paid", "open", "no", "soon"
SUBS = {"PF-PHO": "Fotos y entregas", "PF-CRV": "Diseño y marca", "PF-FSH": "Moda y prendas", "PF-3D": "Piezas y figuras",
        "Video": "Vídeo y sonido", "Music": "Componer y pinchar"}
CHIPS = {FREE: "Tu entorno gratuito", PAID: "Contratado", NO: "No está en tu licencia", SOON: "Próximamente"}
WIDE = 940


def choices(envs: dict, ent, locked) -> dict[str, str]:
    """{código: free · paid · open · no}. `locked(módulo)` = si hoy lleva candado. Gratis y pagado no se mezclan (D-484)."""
    if ent is None or not getattr(ent, "rule", False):
        return {c: NO if all(locked(m) for m in e["modulos"]) else OPEN for c, e in envs.items()}
    info = ent.free_info() or {}
    now = info.get("gratuito") or (info.get("turnos") or {}).get("actual")
    got = [c for c in info.get("tiene") or [] if c in envs and c != info.get("gratuito")]
    if got:
        return {c: PAID if c in got else NO for c in envs}
    return {c: FREE if now in (None, "", c) else NO for c in envs}


class Card(QAbstractButton):
    """Un entorno: nombre, para qué, los logos de sus módulos y, si hace falta, un rótulo."""

    def __init__(self, code: str, name: str, sub: str, mods=(), chip: str = "", kind: str = OPEN):
        super().__init__()
        self.code, self.name, self.sub, self.kind = code, name, sub, kind
        self.chip = chip
        self.logos = [BI.pixmap(m, 32, env=code) for m in mods]
        can = kind in (OPEN, FREE, PAID)
        self.setCheckable(can)
        self.setEnabled(can)
        if can:
            self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus if can else Qt.NoFocus)
        names = " · ".join(SB.NAMES[m] for m in mods)
        self.setToolTip(names)
        self.setAccessibleName(" · ".join(x for x in (name, sub, names, chip if kind != FREE else "") if x))

    def sizeHint(self):
        return QSize(280, 144)

    minimumSizeHint = sizeHint

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    leaveEvent = enterEvent

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        on, can = self.isChecked(), self.isEnabled()
        shape = B.frame_path(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 12, 18)
        edge = T.ACCENT if on else T.TEXT_SOFT if self.hasFocus() or (can and self.underMouse()) else T.SURFACE_4
        p.setPen(QPen(QColor(edge), 2, Qt.SolidLine if can else Qt.DashLine))
        p.setBrush(QColor(T.SURFACE_2 if can else T.SURFACE))
        p.drawPath(shape)
        if on and self.hasFocus():                              # con el teclado se ve dónde se está aunque ya esté elegido
            p.setPen(QPen(QColor(T.TEXT_STRONG), 1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(B.frame_path(QRectF(self.rect()).adjusted(5.5, 5.5, -5.5, -5.5), 9, 16))
        x, w = 20, self.width() - 40
        p.setPen(QColor(T.TEXT_STRONG if can else T.TEXT_SOFT))
        p.setFont(T.ui_font("Oxanium", 20, 600))
        p.drawText(x, 16, w - 34, 26, Qt.AlignLeft | Qt.AlignVCenter, self.name)
        p.setPen(QColor(T.TEXT_SOFT))
        p.setFont(T.ui_font("Red Hat Text", 14))
        p.drawText(x, 43, w, 20, Qt.AlignLeft | Qt.AlignVCenter, self.sub)
        p.setOpacity(1 if can else .45)
        for i, pm in enumerate(self.logos):
            p.drawPixmap(x + i * 42, 69, 32, 32, pm)
        p.setOpacity(1)
        if self.chip and (self.kind != FREE or on):
            f = T.ui_font("Red Hat Text", 13, 500)
            p.setFont(f)
            r = QRectF(x + .5, 107.5, QFontMetrics(f).horizontalAdvance(self.chip) + 22, 26)
            c = QColor({FREE: T.WARN, PAID: T.OK}.get(self.kind, T.TEXT_SOFT))
            p.setPen(QPen(c, 1, Qt.SolidLine if can else Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 13, 13)
            p.drawText(r, Qt.AlignCenter, self.chip)
        if on:
            r = QRectF(self.width() - 42, 16, 24, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT_FILL))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QPen(QColor("#ffffff"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for a, b in (((6.5, 12.5), (10.5, 16.5)), ((10.5, 16.5), (17.5, 8))):
                p.drawLine(r.topLeft() + QPointF(*a), r.topLeft() + QPointF(*b))
        p.end()


def _label(text: str, css: str) -> QLabel:
    lb = QLabel(text)
    lb.setAlignment(Qt.AlignCenter)
    lb.setWordWrap(True)
    lb.setStyleSheet(css)
    return lb


class EnvChoice(QWidget):
    """La pantalla. `then()` al elegir."""

    def __init__(self, shell, kinds: dict[str, str], then):
        super().__init__()
        T.load_ui_fonts()
        self.shell, self.kinds, self.then = shell, kinds, then
        envs = F.environments()
        self.names = {c: e["nombre"] for c, e in envs.items()}
        paid, free = PAID in kinds.values(), FREE in kinds.values()
        self.setObjectName("envChoice")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#envChoice {{ background: {T.BG}; }} QScrollArea, QWidget#envBody {{ background: transparent; }}")
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        sc = self.scroll = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        out.addWidget(sc)
        body = QWidget()
        body.setObjectName("envBody")
        sc.setWidget(body)
        mid = QHBoxLayout(body)
        mid.setContentsMargins(24, 8, 24, 16)
        box = QWidget()
        box.setMaximumWidth(WIDE)
        mid.addStretch(1)
        mid.addWidget(box, 100)
        mid.addStretch(1)
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addStretch(1)
        v.addWidget(_label(tr("Tus entornos") if paid else tr("¿En qué vas a trabajar?"),
                           f"{T.ui_css('Oxanium')} font-size: 30px; font-weight: 600; color: {T.TEXT_STRONG};"))
        lead = (tr("Completos, sin límites. ¿Con cuál empiezas?") if paid else tr("Gratis eliges uno. Dentro de 30 días podrás probar otro.") if free
                else tr("Elige con qué empiezas. Lo cambias cuando quieras en «Entorno», arriba de los módulos."))
        self.lead = _label(lead, f"{T.ui_css('Red Hat Text')} font-size: 16px; color: {T.TEXT_SOFT};")
        v.addWidget(self.lead)
        v.addSpacing(12)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards: dict[str, Card] = {}
        self.group = QButtonGroup(self)
        for c, e in envs.items():
            self.cards[c] = Card(c, e["nombre"], tr(SUBS.get(c) or SUBS.get(e["nombre"], "")), e["modulos"], tr(CHIPS.get(kinds[c], "")), kinds[c])
            self.group.addButton(self.cards[c])
        for n in (n for n in F.SOON if n not in self.names.values()):
            self.cards[n] = Card(n, n, tr(SUBS[n]), chip=tr(CHIPS[SOON]), kind=SOON)
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 2, i % 2)
        v.addLayout(grid)
        v.addSpacing(12)
        self.go = QPushButton()
        self.go.setObjectName("primary")
        self.go.setCursor(Qt.PointingHandCursor)
        self.go.setMinimumHeight(46)
        self.go.setAutoDefault(True)
        self.go.setStyleSheet(f"QPushButton#primary {{ {T.ui_css('Red Hat Text')} font-size: 16px; padding: 0 24px; }}")
        self.go.clicked.connect(self.accept)
        v.addWidget(self.go, 0, Qt.AlignRight)
        v.addStretch(1)
        cur = shell.frame_c.environment()
        if not self.usable(cur):
            cur = next(c for c in kinds if self.usable(c))
        self.group.buttonToggled.connect(lambda *_a: self._sync())
        self.cards[cur].setChecked(True)
        self._sync()

    def usable(self, code: str) -> bool:
        return self.kinds.get(code) in (OPEN, FREE, PAID)

    def chosen(self) -> str:
        return self.group.checkedButton().code

    def _sync(self) -> None:
        b = self.group.checkedButton()
        if b is not None:
            self.go.setText(tr("Empezar gratis con {n}").format(n=b.name) if b.kind == FREE else tr("Empezar con {n}").format(n=b.name))

    def showEvent(self, e):
        super().showEvent(e)
        self.group.checkedButton().setFocus(Qt.OtherFocusReason)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.accept()
        else:
            super().keyPressEvent(e)

    def accept(self) -> None:
        import entorno_gratuito_ui as EGU
        import derechos as D
        code = self.chosen()
        if code not in D.ENTORNOS_APP or not EGU.pick(self.shell, code, lambda: self._done(code)):
            self._done(code)                                    # con el gratuito pregunta antes; con un «no», aquí se sigue

    def _done(self, code: str) -> None:
        self.shell.frame_c.set_environment(code)
        self.shell.s.setValue(ASKED, "1")
        self.then()
        drop(self.shell)


def _kinds(shell) -> dict[str, str]:
    def locked(m):
        b = shell.env_btn.get(m)
        return b is None or bool(b.property("locked"))
    return choices(F.environments(), shell._entitlements(), locked)


def ask(shell, then) -> bool:
    """Enseña la pantalla si toca. `then()` = lo que venía detrás (Inicio, o el módulo del arranque)."""
    f = getattr(shell, "frame_c", None)
    if f is None or not f.on or str(shell.s.value(ASKED, "") or ""):
        return False
    kinds = _kinds(shell)
    can = [c for c, k in kinds.items() if k != NO]
    if len(can) < 2:
        if can:
            f.set_environment(can[0])
            shell.s.setValue(ASKED, "1")
        return False
    drop(shell)
    scr = shell.env_choice = EnvChoice(shell, kinds, then)
    shell.stack.addWidget(scr)
    shell.stack.setCurrentWidget(scr)
    import shell_welcome_host as WH
    WH.mark_active(shell, tr("Bienvenida"))
    return True


def is_shown(shell) -> bool:
    scr = getattr(shell, "env_choice", None)
    return scr is not None and shell.stack.currentWidget() is scr


def drop(shell) -> None:
    old = getattr(shell, "env_choice", None)
    if old is not None:
        shell.env_choice = None
        shell.stack.removeWidget(old)
        old.deleteLater()


def start(shell) -> None:
    """Sin Inicio al abrir: el módulo del arranque si es del entorno elegido; si no, el primero de los suyos."""
    f = shell.frame_c
    mods = F.environments()[f.environment()]["modulos"]
    for m in ([shell.env] if shell.env in mods else []) + list(mods):
        if shell.switch(m):
            return
