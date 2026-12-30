"""La entrada de PhootFlow en siete pasos (lámina EntradaPhootFlow, aprobada el 25/12/2026, D-428/D-429). Pantalla en
la zona de trabajo del Shell, como la bienvenida; al acabar, la bienvenida de siempre. Sustituye a `first_run_ui`.

Cada control escribe donde vive su ajuste, como en Ajustes: el paso 1 es la sección de Ajustes › Almacenamiento y nube
(`storage_settings_ui`, sin el estado), y el resto, los mismos ajustes de QSettings, `protection_prefs`, enlaces,
INSIGHTS y caras. Lo que no se toca sale como «recomendado» (`entrada.RECOMMENDED`). Nada se descarga hasta pulsar.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import ai_mode as AM
import app_settings as AS
import entrada as EN
import entrada_descargas as ED
import insights_consent as IC
import mascots as MS
import shell_welcome as W
import theme as T

QSS = f"""
QWidget#entrada {{ background: {T.SURFACE}; }}
QLabel#enTitle {{ color: {T.either("#FFFFFF", "TEXT_STRONG")}; font-size: 24px; font-weight: 800; }}
QLabel#enLead {{ color: {T.MUTED}; font-size: 12.5px; }}
QLabel#enSection {{ color: {T.TEXT_STRONG}; font-size: 12.5px; font-weight: 700; }}
QLabel#enHint {{ color: {T.FAINT}; font-size: 11.5px; }}
QLabel#enOk {{ color: {T.OK}; font-size: 11.5px; }}
QLabel#enStep {{ color: {T.FAINT}; font-size: 11.5px; padding: 3px 9px; border-radius: 10px; }}
QLabel#enStep[on="true"] {{ color: {T.either("#FFFFFF", "TEXT_STRONG")}; font-weight: 700; background: rgba(245,13,138,0.18); }}
QLabel#enStep[done="true"] {{ color: {T.OK}; }}
QFrame#enTile {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#enTile:hover {{ border-color: {T.FAINT}; }}
QFrame#enTile[on="true"] {{ border: 2px solid {T.ACCENT}; }}
QLabel#enTileTitle {{ color: {T.either("#FFFFFF", "TEXT_STRONG")}; font-size: 13px; font-weight: 700; }}
QLabel#enTileText {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#enBadge {{ color: #FFFFFF; background: {T.ACCENT_FILL}; border-radius: 4px; padding: 1px 6px; font-size: 10px; }}
QFrame#enRow {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#enNotice {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 12px; }}
QPushButton#enMore {{ background: transparent; border: 0; color: {T.MUTED}; text-align: left; padding: 0; }}
QPushButton#enMore:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#enChange {{ background: transparent; border: 0; color: {T.ACCENT_HOVER}; font-weight: 600; }}
QPushButton#enEqual {{ min-width: 150px; padding: 8px 14px; border-radius: 8px; background: {T.SURFACE_3};
    border: 1px solid {T.LINE}; color: {T.TEXT_STRONG}; font-weight: 600; }}
QPushButton#enEqual:checked {{ border: 2px solid {T.ACCENT}; }}
"""


LOOK = (("cards", "Tarjetas", "Eliges qué hacer con dibujos grandes"),
        ("list", "Lista, en grande", "Todo en listas, rápida de leer"),
        ("diary", "Diario", "Lo que has hecho, día a día, y seguir por donde ibas"))
INPUTS = (("auto", "Automático"), ("mouse", "Ratón"), ("pen", "Lápiz"), ("touch", "Táctil"))
DAYS = ((7, "7 días"), (15, "15 días"), (30, "30 días"), (60, "60 días"), (90, "90 días"), (180, "180 días"),
        (365, "1 año"), (None, "Sin caducidad"))


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _repolish(w, **props) -> None:
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)


def _truthy(v) -> bool:
    return str(v).lower() in ("true", "1")


class Tile(QFrame):
    """Una opción que se elige con un clic, con dibujo opcional arriba."""

    picked = Signal(str)
    hovered = Signal(str, bool)

    def __init__(self, key: str, title: str, text: str, badge: str = "", pixmap: QPixmap | None = None,
                 pic_h: int = 0):
        super().__init__()
        self.key = key
        self.setObjectName("enTile")
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(5)
        self.pic = None
        if pic_h:
            self.pic = QLabel()
            self.pic.setFixedHeight(pic_h)
            self.pic.setAlignment(Qt.AlignCenter)
            if pixmap is not None:
                self.set_pixmap(pixmap)
            v.addWidget(self.pic)
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(_label(title, "enTileTitle"))
        if badge:
            h.addWidget(_label(badge, "enBadge"))
        h.addStretch(1)
        v.addLayout(h)
        v.addWidget(_label(text, "enTileText", True))
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_pixmap(self, pm: QPixmap) -> None:
        if self.pic is not None and pm is not None and not pm.isNull():
            self.pic.setPixmap(pm.scaledToHeight(self.pic.height(), Qt.SmoothTransformation))

    def set_on(self, on: bool) -> None:
        _repolish(self, on=on)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.picked.emit(self.key)
        super().mouseReleaseEvent(e)

    def enterEvent(self, e):
        self.hovered.emit(self.key, True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hovered.emit(self.key, False)
        super().leaveEvent(e)


class Seg(QFrame):
    """Fila de botones de los que se elige uno (como en Ajustes)."""

    changed = Signal(str)

    def __init__(self, items, current: str = ""):
        super().__init__()
        from app_settings_ui import Seg as ASeg
        self.seg = ASeg(items, current)
        self.seg.changed.connect(self.changed)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.seg)
        h.addStretch(1)

    def current(self) -> str:
        return self.seg.current()

    def set_current(self, k: str) -> None:
        self.seg.set_current(k)


def landscape(w: int, h: int, flat: bool = False) -> QPixmap:
    """El dibujo de los ejemplos (una foto de montaña sintética): en color o «neutro», más plano."""
    pm = QPixmap(w, h)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(0, 0, 0, h)
    sky.setColorAt(0, QColor("#7FA7C9" if flat else "#5DA8E8"))
    sky.setColorAt(1, QColor("#C9D3D8" if flat else "#E8F1F7"))
    p.fillRect(0, 0, w, h, sky)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#E8D9A0" if flat else "#FFD34E"))
    p.drawEllipse(QPointF(w * 0.78, h * 0.25), h * 0.11, h * 0.11)
    mount = QPainterPath(QPointF(0, h * 0.85))
    for x, y in ((0.18, 0.42), (0.36, 0.7), (0.55, 0.3), (0.8, 0.72), (1.0, 0.55), (1.0, 1.0), (0.0, 1.0)):
        mount.lineTo(w * x, h * y)
    p.setBrush(QColor("#6B7F6A" if flat else "#3F8A4A"))
    p.drawPath(mount)
    p.setBrush(QColor("#9C8F70" if flat else "#C78B3A"))
    p.drawRect(QRectF(0, h * 0.86, w, h * 0.14))
    p.end()
    return pm


class _Bridge(QObject):
    pack = Signal(str)


class _Cols(QWidget):
    """Lo que `storage_settings_ui` necesita de una página: `group(título)`; aquí, en dos columnas como la lámina."""

    TOP, RIGHT = ("Dónde trabajas",), ("Copias de seguridad",)

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.top = QVBoxLayout()
        v.addLayout(self.top)
        self.below = QWidget()
        h = QHBoxLayout(self.below)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(24)
        self.left, self.right = QVBoxLayout(), QVBoxLayout()
        for c in (self.left, self.right):
            c.setSpacing(4)
            box = QWidget()
            box.setLayout(c)
            h.addWidget(box, 1, Qt.AlignTop)
        v.addWidget(self.below)
        self.groups = []

    def group(self, title: str):
        from app_settings_ui import Group
        g = Group(title)
        self.groups.append(g)
        (self.top if title in self.TOP else self.right if title in self.RIGHT else self.left).addWidget(g)
        return g


class EntryScreen(QWidget):
    """`kind`: «new» (la entrada entera), «returning» (aviso + paso 1 + resumen) o «review» (desde Ajustes).
    `preview(estilo)` → QPixmap de la bienvenida de verdad (lo da el Shell). `finished()` al acabar."""

    finished = Signal()
    later = Signal()            # «Ahora no» del aviso: la bienvenida de siempre, y vuelve a salir al abrir

    def __init__(self, settings, cfg_dir: str, shell=None, kind: str = "new", preview=None, parent=None):
        super().__init__(parent)
        self.s, self.cfg, self.shell, self.kind = settings, cfg_dir, shell, kind
        self.preview = preview
        self.steps = EN.steps(cfg_dir)
        self.keys = tuple(k for k, _t in self.steps)
        self.touched: set[str] = set()
        self.dl = ED.shared(cfg_dir)
        self.bridge = _Bridge()
        self.bridge.pack.connect(self._pack_changed)
        self.dl.listeners.append(self.bridge.pack.emit)
        self.setObjectName("entrada")
        self.setAttribute(Qt.WA_StyledBackground, True)
        from app_settings_ui import QSS as AQSS
        self.setStyleSheet(AQSS + QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 18, 40, 18)
        root.setSpacing(12)
        root.addLayout(self._steps_bar())
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.pages = {}
        for k in self.keys:
            w = getattr(self, "_page_" + k)()
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.NoFrame)
            sc.setWidget(w)
            self.stack.addWidget(sc)
            self.pages[k] = sc
        self.notice = self._page_notice()
        self.stack.addWidget(self.notice)
        root.addLayout(self._foot())
        if kind == "returning":
            self.stack.setCurrentWidget(self.notice)
            self._sync()
        else:
            self.go(self.keys[0])

    # ================================================================ armazón

    def showEvent(self, e):         # noqa: N802
        super().showEvent(e)
        import shell_inside_old as OLD
        OLD.wear(self, "inicio")                 # con el marco nuevo: su letra y sin magenta en lo elegido

    def _steps_bar(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(4)
        h.addStretch(1)
        self.step_lbl = {}
        for i, (k, name) in enumerate(self.steps):
            lb = _label(f"{i + 1}  {name}", "enStep")
            h.addWidget(lb)
            self.step_lbl[k] = lb
        h.addStretch(1)
        return h

    def _foot(self) -> QHBoxLayout:
        h = QHBoxLayout()
        self.back = QPushButton("‹ Atrás")
        self.back.setObjectName("ghost")
        self.back.clicked.connect(self.prev)
        self.hint = _label("", "enHint")
        h.addWidget(self.back)
        h.addWidget(self.hint)
        h.addStretch(1)
        self.rest = QPushButton("Lo demás, como recomiendas")
        self.rest.setObjectName("ghost")
        self.rest.clicked.connect(self.rest_recommended)
        self.guide = QPushButton("Ver la guía")
        self.guide.setObjectName("ghost")
        self.guide.clicked.connect(self.open_guide)
        self.go_btn = QPushButton()
        self.go_btn.setObjectName("primary")
        self.go_btn.clicked.connect(self.next)
        for b in (self.rest, self.guide, self.go_btn):
            h.addWidget(b)
        return h

    def _page(self, title: str, lead: str) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(8)
        v.addWidget(_label(title, "enTitle"))
        lb = _label(lead, "enLead", True)
        v.addWidget(lb)
        v.addSpacing(6)
        return w, v

    def current(self) -> str:
        w = self.stack.currentWidget()
        return next((k for k, sc in self.pages.items() if sc is w), "notice")

    def go(self, key: str) -> None:
        if key == "done":
            self._fill_done()
        if key == "look":
            self._load_previews()
        self.stack.setCurrentWidget(self.pages[key])
        self._sync()

    def _sync(self) -> None:
        cur = self.current()
        idx = self.keys.index(cur) if cur in self.keys else -1
        for i, (k, lb) in enumerate(self.step_lbl.items()):
            _repolish(lb, on=k == cur, done=0 <= i < idx or (k == "where" and EN.decided(self.cfg) and k != cur))
        notice = cur == "notice"
        for b in (self.back, self.rest, self.guide, self.go_btn):
            b.setVisible(not notice)
        self.hint.setText("")
        self.back.setVisible(not notice and idx > 0)
        self.rest.setVisible(cur == "where")
        self.guide.setVisible(cur == "done" and self._has_guide())
        decided = EN.decided(self.cfg)
        if cur == "where":
            self.go_btn.setText("Siguiente ›")
            self.go_btn.setEnabled(decided)
            self.rest.setEnabled(decided)
            if not decided:
                self.hint.setText("Elige una de las tres para seguir.")
        elif cur == "done":
            self.go_btn.setText("Empezar")
            self.go_btn.setEnabled(True)
        elif cur in ("look", "work", "deliver", "ai"):
            self.go_btn.setText("Siguiente ›" if cur in self.touched else "Aceptar lo recomendado ›")
            self.go_btn.setEnabled(True)
        else:
            self.go_btn.setText("Siguiente ›")
            self.go_btn.setEnabled(True)

    def touch(self, step: str) -> None:
        self.touched.add(step)
        if self.current() == step:
            self._sync()

    def next(self) -> None:
        cur = self.current()
        if cur in self.keys and cur not in ("where", "done", "account"):
            getattr(self, "_apply_" + cur)()
        if cur == "done":
            self.finish()
            return
        if cur == "where" and self.kind == "returning":
            self.go("done")                      # quien ya usaba PhootFlow: el resto, como lo tenía
            return
        i = self.keys.index(cur)
        self.go(self.keys[min(i + 1, len(self.keys) - 1)])

    def prev(self) -> None:
        cur = self.current()
        if cur == "done" and self.kind == "returning":
            self.go("where")
            return
        i = self.keys.index(cur)
        if i > 0:
            self.go(self.keys[i - 1])

    def rest_recommended(self) -> None:
        """«Lo demás, como recomiendas»: lo recomendado donde no hay nada, y al resumen."""
        EN.apply_recommended(self.s)
        self._apply_faces(_truthy(self.s.value(EN.FACES_KEY, True)))
        self.go("done")

    def finish(self) -> None:
        EN.finish(self.s, self.cfg)
        try:
            self.dl.listeners.remove(self.bridge.pack.emit)
        except ValueError:
            pass
        self.finished.emit()

    # ---------------------------------------------------------------- utilidades para Storage
    def _ask(self, title: str, text: str) -> bool:
        from PySide6.QtWidgets import QMessageBox
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def _info(self, title: str, text: str) -> None:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, title, text)

    # ================================================================ aviso a quien ya usaba PhootFlow
    def _page_notice(self) -> QWidget:
        outer = QWidget()
        v = QVBoxLayout(outer)
        v.addStretch(1)
        card = QFrame()
        card.setObjectName("enNotice")
        card.setFixedWidth(560)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(24, 20, 24, 18)
        cv.setSpacing(10)
        cv.addWidget(_label("Hemos ordenado la entrada", "enTitle"))
        txt = _label("Míralo una vez. Está puesto lo que ya tenías: tu bienvenida, tu modo de IA, tu mascota y "
                     "tus permisos. Solo falta decir dónde trabajas.", "enLead", True)
        txt.setFixedWidth(512)
        txt.setMinimumHeight(44)
        cv.addWidget(txt)
        h = QHBoxLayout()
        h.addStretch(1)
        later = QPushButton("Ahora no")
        later.setObjectName("ghost")
        later.clicked.connect(self.later.emit)
        rev = QPushButton("Revisarlo")
        rev.setObjectName("primary")
        rev.clicked.connect(lambda: self.go("where"))
        h.addWidget(later)
        h.addWidget(rev)
        cv.addLayout(h)
        v.addWidget(card, 0, Qt.AlignHCenter)
        v.addWidget(_label("«Ahora no» lo deja para la próxima vez que abras.", "enHint"), 0, Qt.AlignHCenter)
        v.addStretch(2)
        self.notice_rev = rev
        return outer

    # ================================================================ 1 · Dónde trabajas
    def _page_account(self) -> QWidget:
        """D-440: con servidor de cuentas, lo primero es entrar o crear la cuenta. Sin red se sigue igual."""
        import cuenta_ui as CU
        w, v = self._page("Tu cuenta de PhootFlow", "")
        self.acc_title, self.acc_lead = v.itemAt(0).widget(), v.itemAt(1).widget()
        self.account_box = CU.AccountBox(self.cfg)
        v.addWidget(self.account_box)
        self.acc_later = _label("Sin conexión puedes seguir: entra después en Ajustes › Cuenta y licencia. Tu licencia "
                                "de este equipo sigue valiendo.", "enLead", True)
        v.addWidget(self.acc_later)
        # ya dentro (D-448): «Hola, …», con lo que falta para tener aquí el trabajo
        self.hello = QWidget()
        hv = QVBoxLayout(self.hello)
        hv.setContentsMargins(0, 10, 0, 0)
        hv.setSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.hello_tiles = {}
        for k in ("account", "cloud", "work"):
            f = QFrame()
            f.setObjectName("enNotice")
            fv = QVBoxLayout(f)
            fv.setContentsMargins(18, 14, 18, 14)
            fv.addWidget(_label("", "enSection"))
            fv.addWidget(_label("", "enLead", True))
            row.addWidget(f, 1)
            self.hello_tiles[k] = f
        hv.addLayout(row)
        h = QHBoxLayout()
        self.hello_drive = QPushButton("Conectar mi Google Drive")
        self.hello_drive.setObjectName("primary")
        self.hello_drive.clicked.connect(self._hello_connect)
        self.hello_skip = QPushButton("Ahora no")
        self.hello_skip.setObjectName("ghost")
        self.hello_skip.clicked.connect(self.next)
        h.addWidget(self.hello_drive)
        h.addWidget(self.hello_skip)
        h.addStretch(1)
        hv.addLayout(h)
        hv.addWidget(_label("La nube te la pide tu navegador, una vez en cada equipo. Si aquí ya había trabajo se "
                            "pregunta antes, y no se pisa nada.", "enLead", True))
        v.addWidget(self.hello)
        v.addStretch(1)
        self.account_box.changed.connect(lambda _s: self._hello())
        self._hello()
        return w

    def _hello(self) -> None:
        """La misma página antes y después de entrar: una sola pantalla de entrar."""
        import cuenta_phootflow as CP
        from storage import other_pc as OP
        inside = self.account_box.state() == CP.SIGNED_IN
        for wd in (self.account_box, self.acc_later):
            wd.setVisible(not inside)
        self.hello.setVisible(inside)
        if not inside:
            self.acc_title.setText("Tu cuenta de PhootFlow")
            self.acc_lead.setText("Entra con tu cuenta, o créala, para tener tu licencia y tu trabajo contigo en "
                                  "cualquier equipo. Se abre tu navegador: aquí nunca se escribe la contraseña.")
            return
        p = self.account_box.acc.person()
        who = (p.name or p.email.split("@")[0]).split() if p else []
        self.acc_title.setText(f"Hola, {who[0]}" if who else "Hola")
        cfg = EN._storage(self.cfg)
        try:
            import drive as D
            cloud = D.Drive(self.cfg).connected()
        except Exception:  # noqa: BLE001
            cloud = False
        joined = bool((cfg.get("cloud_mode") or {}).get("joined"))
        self.acc_lead.setText("Ya está: tu cuenta y tu nube están en este equipo." if cloud else
                              "Falta un permiso para traer aquí tu trabajo." if _truthy(self.s.value(
                                  "entrada/other_pc", False)) else "Conecta tu nube para tener tu trabajo a salvo y en "
                              "todos tus equipos. También puedes hacerlo después.")
        hint = OP.hint_from_account(self.account_box.acc) or {}
        said = {"account": (True, "Tu cuenta", p.email if p else ""),
                "cloud": (cloud, "Tu nube", "Google Drive conectado" if cloud else
                          "Google Drive" + (f" de {hint['hint']}" if hint.get("hint") else "")),
                "work": (joined, "Tu trabajo", "Es el mismo que en tu otro equipo" if joined else
                         "Library y proyectos, si ya usas PhootFlow en otro equipo")}
        for i, (k, (ok, title, sub)) in enumerate(said.items()):
            ly = self.hello_tiles[k].layout()
            ly.itemAt(0).widget().setText(("✓  " if ok else f"{i + 1} · ") + title)
            ly.itemAt(1).widget().setText(sub)
        self.hello_drive.setVisible(not cloud)
        self.hello_skip.setText("Seguir ›" if cloud else "Ahora no")

    def _hello_connect(self) -> None:
        """Conectar la nube y mirar si ya hay trabajo de otro equipo: lo mismo que hace «Dónde trabajas»."""
        self.hello_drive.setEnabled(False)
        self.hello_drive.setText("Esperando al navegador…")
        self.storage.other_pc()

    def _page_where(self) -> QWidget:
        import storage_settings_ui as SSU
        w, v = self._page("¿Dónde quieres trabajar?", "Es lo único que hay que decidir antes de empezar. Lo cambias "
                          "cuando quieras en Ajustes › Almacenamiento y nube.")
        self.cols = _Cols()
        self.storage = SSU.build(self, self.cols, entry=True)
        self.storage.changed.connect(self._where_changed)
        if "account" in self.pages:
            self.storage.bridge.done.connect(lambda tag, _r: tag == "drive" and self._hello_back())
        v.addWidget(self.cols)
        v.addWidget(_label("✓  Ninguna de las tres borra tus originales. La nube es la tuya: nosotros no guardamos "
                           "nada.", "enOk", True))
        v.addStretch(1)
        self.cols.below.setVisible(EN.decided(self.cfg))
        return w

    def _hello_back(self) -> None:
        self.hello_drive.setEnabled(True)
        self.hello_drive.setText("Conectar mi Google Drive")
        self._hello()

    def _where_changed(self) -> None:
        self.cols.below.setVisible(EN.decided(self.cfg))
        self._sync()

    # ================================================================ 2 · Cómo se ve
    def _page_look(self) -> QWidget:
        w, v = self._page("¿Qué quieres ver al abrir PhootFlow?", "Son las pantallas de verdad. Pasa por encima para "
                          "verla en grande.")
        row = QHBoxLayout()
        row.setSpacing(14)
        self.look_tiles = {}
        cur = W.style_of(self.s.value(W.STYLE_KEY, W.DEFAULT_STYLE))
        for k, title, text in LOOK:
            t = Tile(k, title, text, "Recomendada" if k == W.DEFAULT_STYLE else "", None, 190)
            t.picked.connect(self._pick_look)
            t.hovered.connect(self._hover_look)
            row.addWidget(t, 1)
            self.look_tiles[k] = t
        v.addLayout(row)
        self.big = QLabel(self)
        self.big.setObjectName("enTile")
        self.big.hide()
        more, box = self._more("Más opciones", "Abrir en la bienvenida o donde lo dejaste")
        v.addWidget(more)
        import shell_welcome as SWL
        start = SWL.start_value(self.s.value("start_env") if self.s.contains("start_env") else None)
        self.w_start = Seg([(SWL.WELCOME, "La bienvenida"), ("", "Donde lo dejé")],
                           start if start in (SWL.WELCOME, "") else SWL.WELCOME)
        self.w_start.changed.connect(lambda _k: self.touch("look"))
        box.addWidget(_label("Al abrir PhootFlow", "enSection"))
        box.addWidget(self.w_start)
        v.addWidget(box.parentWidget())
        v.addStretch(1)
        self.look = cur
        self._pick_look(cur, user=False)
        return w

    def _more(self, title: str, hint: str):
        btn = QPushButton(f"▸  {title}   ·   {hint}")
        btn.setObjectName("enMore")
        btn.setCursor(Qt.PointingHandCursor)
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 0, 0, 0)
        lay.setSpacing(6)
        box.hide()

        def flip():
            box.setVisible(not box.isVisible())
            btn.setText(("▾  " if box.isVisible() else "▸  ") + f"{title}   ·   {hint}")
        btn.clicked.connect(flip)
        return btn, lay

    def theme_changed(self) -> None:
        """De noche a día: las vistas previas son fotos de la bienvenida; otra vez, cuando ya esté cambiada."""
        self._previews = None
        if self.current() == "look":
            QTimer.singleShot(0, self._load_previews)

    def _load_previews(self) -> None:
        if getattr(self, "_previews", None) is not None or self.preview is None:
            return
        self._previews = {}
        for k in self.look_tiles:
            try:
                pm = self.preview(k)
            except Exception:  # noqa: BLE001 - sin vista previa, la tarjeta sigue
                pm = None
            if pm is not None:
                self._previews[k] = pm
                self.look_tiles[k].set_pixmap(pm)

    def _pick_look(self, key: str, user: bool = True) -> None:
        self.look = W.style_of(key)
        for k, t in self.look_tiles.items():
            t.set_on(k == self.look)
        if user:
            self.touch("look")

    def _hover_look(self, key: str, on: bool) -> None:
        pm = (getattr(self, "_previews", None) or {}).get(key)
        if not on or pm is None:
            self.big.hide()
            return
        self.big.setPixmap(pm.scaledToWidth(min(760, self.width() - 120), Qt.SmoothTransformation))
        self.big.adjustSize()
        self.big.move((self.width() - self.big.width()) // 2, 90)
        self.big.raise_()
        self.big.show()

    def _apply_look(self) -> None:
        self.s.setValue(W.STYLE_KEY, self.look)
        self.s.setValue("start_env", self.w_start.current())

    # ================================================================ 3 · Cómo trabajas
    def _page_work(self) -> QWidget:
        w, v = self._page("¿Cómo trabajas?", "Ya está puesto lo que mejor va con tu equipo. Cámbialo si quieres.")
        v.addWidget(_label("¿Con qué manejas el programa?", "enSection"))
        self.w_input = Seg(list(INPUTS), str(self.s.value("input_mode", "auto") or "auto"))
        self.w_input.changed.connect(lambda _k: self.touch("work"))
        v.addWidget(self.w_input)
        v.addWidget(_label("Con Automático, PhootFlow cambia solo al tocar con el lápiz o con el dedo.", "enHint"))
        v.addSpacing(8)
        v.addWidget(_label("El color de tus fotos RAW", "enSection"))
        row = QHBoxLayout()
        row.setSpacing(14)
        self.prof_tiles = {}
        cur = "none" if str(self.s.value("cam_prof", "auto")) == "none" else "auto"
        for k, title, text, flat in (("auto", "Como en la cámara", "Parecido a lo que viste en su pantalla.", False),
                                     ("none", "Neutro", "Más plano, para editar tú desde cero.", True)):
            t = Tile(k, title, text, "Recomendado" if k == "auto" else "", landscape(300, 120, flat), 120)
            t.setMaximumWidth(340)
            t.picked.connect(self._pick_prof)
            row.addWidget(t)
            self.prof_tiles[k] = t
        row.addStretch(1)
        v.addLayout(row)
        more, box = self._more("Más opciones", "fotos a la vez e historial para volver atrás")
        v.addWidget(more)
        ev = getattr(self.shell, "events", None)
        wk = getattr(ev, "workers", None)
        hi = wk.maximum() if wk is not None else 8
        self.w_workers = Seg([(str(n), str(n)) for n in range(1, min(hi, 8) + 1)],
                             str(wk.value() if wk is not None else 3))
        self.w_workers.changed.connect(lambda _k: self.touch("work"))
        box.addWidget(_label("Fotos a la vez (más va más rápido y usa más memoria)", "enSection"))
        box.addWidget(self.w_workers)
        tot = AS.HISTORY_TOTAL
        cur_tot = AS.load_prefs(self.cfg)["history"].get("total_gb", 5)
        self.w_hist = Seg([(str(g), f"{g} GB") for g in tot], str(cur_tot))
        self.w_hist.changed.connect(lambda _k: self.touch("work"))
        box.addWidget(_label("Historial para volver atrás, como mucho en este equipo", "enSection"))
        box.addWidget(self.w_hist)
        v.addWidget(box.parentWidget())
        v.addStretch(1)
        self.prof = cur
        self._pick_prof(cur, user=False)
        return w

    def _pick_prof(self, key: str, user: bool = True) -> None:
        self.prof = key
        for k, t in self.prof_tiles.items():
            t.set_on(k == key)
        if user:
            self.touch("work")

    def _apply_work(self) -> None:
        mode = self.w_input.current() or "auto"
        sh = self.shell
        if sh is not None and hasattr(sh, "menus"):
            try:
                import shell_wiring as SW
                SW.set_input_mode(sh, mode)
                sh.menus.input.set_mode(mode)
            except Exception:  # noqa: BLE001
                self.s.setValue("input_mode", mode)
        else:
            self.s.setValue("input_mode", mode)
        self.s.setValue("cam_prof", self.prof)
        ev = getattr(sh, "events", None)
        if ev is not None and hasattr(ev, "set_camera_profile"):
            try:
                import dcp as DCP
                ev.set_camera_profile(DCP.NONE if self.prof == "none" else DCP.AUTO)
            except Exception:  # noqa: BLE001
                pass
        wk = getattr(ev, "workers", None)
        if wk is not None and self.w_workers.current():
            wk.setValue(int(self.w_workers.current()))
        if self.w_hist.current():
            AS.set_pref(self.cfg, "history", "total_gb", int(self.w_hist.current()))

    # ================================================================ 4 · Lo que entregas
    def _page_deliver(self) -> QWidget:
        w, v = self._page("Lo que entregas", "Cómo sale lo que enseñas y lo que mandas. Lo escribes una vez.")
        body = QHBoxLayout()
        body.setSpacing(28)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(_label("¿Cómo te llamo?", "enSection"))
        self.w_name = QLineEdit(str(self.s.value("user_name", "") or ""))
        self.w_name.setPlaceholderText("Tu nombre o el de tu estudio")
        self.w_name.setMaximumWidth(360)
        self.w_name.textEdited.connect(lambda _t: (self.touch("deliver"), self._mark_preview()))
        left.addWidget(self.w_name)
        left.addWidget(_label("Sale en la bienvenida y en la marca de agua.", "enHint"))
        left.addSpacing(8)
        left.addWidget(_label("Marca de agua al enseñar fotos", "enSection"))
        from collab.transport import protection_prefs as PPF
        marks = [("clean", "Sin marca")] + [(c["id"], c["label"]) for c in sorted(PPF.choices(self.cfg),
                                                                                  key=lambda c: c["level"])
                                            if c["id"] in ("basic", "medium", "high")]
        cur = PPF.defaults(self.cfg).get("gallery", "medium")
        self.w_mark = Seg(marks, cur if cur in dict(marks) else "medium")
        self.w_mark.changed.connect(lambda _k: (self.touch("deliver"), self._mark_preview()))
        left.addWidget(self.w_mark)
        left.addWidget(_label("Solo en galerías y revisiones. La entrega final nunca lleva marca.", "enHint", True))
        left.addSpacing(8)
        left.addWidget(_label("Los enlaces caducan", "enSection"))
        from app_settings_ui import select
        exp = self._link_defaults()
        self.w_exp = {}
        er = QHBoxLayout()
        for kind, title in (("delivery", "Entregas"), ("gallery", "Galerías")):
            er.addWidget(_label(title, "enHint"))
            c = select(list(DAYS), exp.get(kind), 130)
            c.currentIndexChanged.connect(lambda _i: self.touch("deliver"))
            er.addWidget(c)
            er.addSpacing(10)
            self.w_exp[kind] = c
        er.addStretch(1)
        left.addLayout(er)
        left.addWidget(_label("Pasada la fecha se quita el enlace; nada se borra.", "enHint"))
        left.addStretch(1)
        body.addLayout(left, 3)
        right = QVBoxLayout()
        right.addWidget(_label("Así lo verá tu cliente", "enSection"))
        self.mark_pic = QLabel()
        self.mark_pic.setFixedSize(360, 240)
        right.addWidget(self.mark_pic)
        right.addWidget(_label("Tu foto original no se toca.", "enHint"))
        right.addStretch(1)
        body.addLayout(right, 2)
        v.addLayout(body)
        v.addStretch(1)
        self._mark_preview()
        return w

    def _link_defaults(self) -> dict:
        import os
        from collab.transport import drive as CD
        if not os.path.exists(os.path.join(self.cfg, "colaboracion", "colab.db")):
            return dict(CD.EXPIRY_DAYS)
        links = CD.Links.for_cfg(self.cfg)
        try:
            return links.defaults()
        finally:
            links.close()

    def _mark_preview(self) -> None:
        import numpy as np
        from protection import profiles as PP
        from protection import watermark as WM
        pm = landscape(360, 240)
        img = pm.toImage().convertToFormat(QImage.Format_RGB888)
        arr = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :360 * 3]
        arr = arr.reshape(240, 360, 3).copy()
        pid = self.w_mark.current() or "medium"
        try:
            marks = PP.get(pid, self.cfg).get("marks") or []
            name = self.w_name.text().strip() or "Tu estudio"
            out = WM.apply(arr, marks, {"studio": name, "project": "", "date": "", "guest": "", "code": ""})
        except Exception:  # noqa: BLE001 - sin vista previa, el ajuste sigue valiendo
            out = arr
        q = QImage(out.data, out.shape[1], out.shape[0], out.shape[1] * 3, QImage.Format_RGB888).copy()
        self.mark_pic.setPixmap(QPixmap.fromImage(q))

    def _apply_deliver(self) -> None:
        self.s.setValue("user_name", self.w_name.text().strip())
        from collab.transport import protection_prefs as PPF
        pid = self.w_mark.current() or "medium"
        for kind in ("gallery", "review"):
            try:
                PPF.set_default(self.cfg, kind, pid)
            except Exception:  # noqa: BLE001
                pass
        if "deliver" in self.touched:            # tocar los enlaces crea su base; sin tocarlos, nada
            from collab.transport import drive as CD
            links = CD.Links.for_cfg(self.cfg)
            try:
                links.set_defaults({k: c.currentData() for k, c in self.w_exp.items()})
            finally:
                links.close()

    # ================================================================ 5 · Asistente e IA
    def _page_ai(self) -> QWidget:
        import mascots_ui as MU
        w, v = self._page("¿Cuánto quieres que te ayude la IA?", "Compartir, enviar, borrar o gastar dinero siempre te "
                          "lo pregunta antes.")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.mode_tiles = {}
        for k, name, desc in AM.MODES:
            t = Tile(k, name, desc, "Recomendado" if k == AM.DEFAULT else "")
            t.picked.connect(self._pick_mode)
            row.addWidget(t, 1)
            self.mode_tiles[k] = t
        v.addLayout(row)
        body = QHBoxLayout()
        body.setSpacing(28)
        left = QVBoxLayout()
        self.mascot_box = QWidget()
        mv = QVBoxLayout(self.mascot_box)
        mv.setContentsMargins(0, 8, 0, 0)
        mv.addWidget(_label("Tu asistente · se mueve al pasar por encima", "enSection"))
        mrow = QHBoxLayout()
        self.mascot = MS.chosen(self.s)
        self.mascot_cards = {}
        for m in MS.all_mascots(self.cfg):
            c = MU.MascotCard(m, m.id == self.mascot, 150)
            c.chosen.connect(self._pick_mascot)
            mrow.addWidget(c)
            self.mascot_cards[m.id] = c
        mrow.addStretch(1)
        mv.addLayout(mrow)
        left.addWidget(self.mascot_box)
        left.addStretch(1)
        body.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(4)
        right.addSpacing(8)
        right.addWidget(_label("Lo que se descarga · trabaja en este equipo, sin enviar tus fotos", "enSection", True))
        self.pack_checks, self.pack_state = {}, {}
        for pid, title, desc, _ms in ED.PACKS:
            f = QFrame()
            f.setObjectName("enRow")
            h = QHBoxLayout(f)
            h.setContentsMargins(10, 6, 10, 6)
            cb = QCheckBox()
            cb.setChecked(pid == "basic" and bool(ED.missing(self.cfg, pid)))
            cb.toggled.connect(lambda _on: (self.touch("ai"), self._dl_text()))
            h.addWidget(cb)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(_label(title, "enTileTitle"))
            st = _label(desc, "enTileText", True)
            col.addWidget(st)
            h.addLayout(col, 1)
            h.addWidget(_label(f"{ED.size_mb(self.cfg, pid, False)} MB", "enHint"))
            right.addWidget(f)
            self.pack_checks[pid], self.pack_state[pid] = cb, (st, desc)
        dr = QHBoxLayout()
        self.dl_btn = QPushButton()
        self.dl_btn.clicked.connect(self.download_checked)
        dr.addWidget(self.dl_btn)
        dr.addWidget(_label("Nada baja hasta que pulses aquí. Puedes dejarlo para luego.", "enHint", True), 1)
        right.addLayout(dr)
        right.addStretch(1)
        body.addLayout(right, 1)
        v.addLayout(body)
        v.addStretch(1)
        self.mode = AM.get(self.s)
        self._pick_mode(self.mode, user=False)
        for pid in self.pack_checks:
            self._pack_changed(pid)
        self._dl_text()
        return w

    def _pick_mode(self, key: str, user: bool = True) -> None:
        self.mode = AM.clean(key)
        for k, t in self.mode_tiles.items():
            t.set_on(k == self.mode)
        self.mascot_box.setVisible(self.mode == AM.HYBRID)
        if user:
            self.touch("ai")

    def _pick_mascot(self, mid: str) -> None:
        if mid in self.mascot_cards:
            self.mascot = mid
        for k, c in self.mascot_cards.items():
            c.set_on(k == self.mascot)
        self.touch("ai")

    def _dl_text(self) -> None:
        mb = sum(ED.size_mb(self.cfg, p) for p, cb in self.pack_checks.items() if cb.isChecked())
        self.dl_btn.setText(f"Descargar {mb} MB" if mb else "Descargar")
        self.dl_btn.setEnabled(bool(mb))

    def download_checked(self) -> None:
        pids = [p for p, cb in self.pack_checks.items() if cb.isChecked()]
        why = self.dl.start(pids)
        if why:
            self._info("Descargas", why)

    def _pack_changed(self, pid: str) -> None:
        state, _pct, text = self.dl.state(pid)
        if pid in self.pack_state:
            lb, desc = self.pack_state[pid]
            lb.setText(text if text else desc)
            if state == "done":
                self.pack_checks[pid].setChecked(False)
                self.pack_checks[pid].setEnabled(False)
        if pid in ("sface", "basic") and hasattr(self, "faces_dl"):
            self._faces_dl_text()
        if hasattr(self, "dl_btn"):
            self._dl_text()

    def _apply_ai(self) -> None:
        AM.put(self.s, self.mode)
        MS.choose(self.s, self.mascot)
        try:
            import ai_mode_ui as AMU
            if self.shell is not None:
                AMU.set_mode(self.shell, self.mode)
        except Exception:  # noqa: BLE001
            pass

    # ================================================================ 6 · Privacidad
    def _page_privacy(self) -> QWidget:
        from app_settings_ui import Toggle
        w, v = self._page("Tu privacidad", "Las caras se quedan en este equipo. Lo que compartes con nosotros empieza "
                          "apagado.")
        v.addWidget(_label("En este equipo", "enSection"))
        f = QFrame()
        f.setObjectName("enRow")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 10, 14, 10)
        col = QVBoxLayout()
        col.addWidget(_label("Reconocer caras", "enTileTitle"))
        col.addWidget(_label("Agrupa las fotos por persona para encontrarlas. Solo en este equipo, cifrado y lo borras "
                             "cuando quieras. Tener el permiso de las personas que salen es cosa tuya.",
                             "enTileText", True))
        h.addLayout(col, 1)
        rv = QVBoxLayout()
        self.faces_dl = QPushButton("Descargar")
        self.faces_dl.clicked.connect(lambda: self._start_faces())
        self.faces_lbl = _label("", "enHint")
        rv.addWidget(self.faces_lbl, 0, Qt.AlignRight)
        rv.addWidget(self.faces_dl, 0, Qt.AlignRight)
        h.addLayout(rv)
        self.w_faces = Toggle(_truthy(self.s.value(EN.FACES_KEY, True)))
        h.addWidget(self.w_faces)
        v.addWidget(f)
        self._faces_dl_text()
        v.addSpacing(10)
        v.addWidget(_label("Ayúdanos a mejorar PhootFlow · nunca tus fotos, diseños, nombres ni lo que escribes; hoy no "
                           "se envía nada, solo se guarda tu respuesta", "enSection", True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.perms = IC.perms(self.cfg) if not IC.needs_asking(self.cfg) else IC.none()
        self.answered = not IC.needs_asking(self.cfg)
        self.perm_toggles = {}
        for i, (key, title, text) in enumerate(IC.PERMS):
            pf = QFrame()
            pf.setObjectName("enRow")
            ph = QHBoxLayout(pf)
            ph.setContentsMargins(12, 8, 12, 8)
            pc = QVBoxLayout()
            pc.addWidget(_label(title, "enTileTitle"))
            pc.addWidget(_label(text, "enTileText", True))
            ph.addLayout(pc, 1)
            t = Toggle(bool(self.perms.get(key)))
            t.toggled.connect(lambda on, k=key: self._set_perm(k, on))
            ph.addWidget(t, 0, Qt.AlignTop)
            self.perm_toggles[key] = t
            grid.addWidget(pf, i // 2, i % 2)
        v.addLayout(grid)
        row = QHBoxLayout()
        self.answer_btns = {}
        for key, text in (("all", "Compartir todo"), ("choose", "Elegir…"), ("none", "No compartir")):
            b = QPushButton(text)
            b.setObjectName("enEqual")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._answer(k))
            row.addWidget(b)
            self.answer_btns[key] = b
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        return w

    def _faces_dl_text(self) -> None:
        mb = ED.faces_missing(self.cfg)
        busy = self.dl.state("sface")[0] in ("wait", "running") or self.dl.state("basic")[0] in ("wait", "running")
        self.faces_lbl.setText("Bajando…" if busy and mb else f"Falta descargar {mb} MB" if mb else "")
        self.faces_dl.setVisible(bool(mb) and not busy)

    def _start_faces(self) -> None:
        why = self.dl.start(["sface"])
        if why:
            self._info("Reconocer caras", why)
        self._faces_dl_text()

    def _set_perm(self, key: str, on: bool) -> None:
        self.perms[key] = on
        self.answered = True
        for k, b in self.answer_btns.items():
            b.setChecked(k == "choose")

    def _answer(self, kind: str) -> None:
        self.answered = True
        if kind in ("all", "none"):
            for k, t in self.perm_toggles.items():
                t.blockSignals(True)
                t.setChecked(kind == "all")
                t.blockSignals(False)
                t.update()
                self.perms[k] = kind == "all"
        for k, b in self.answer_btns.items():
            b.setChecked(k == kind)

    def _apply_faces(self, on: bool) -> None:
        ev = getattr(self.shell, "events", None)
        if ev is not None and hasattr(ev, "set_faces"):
            ev.set_faces(on)
            if hasattr(ev, "c_faces") and ev.c_faces.isChecked() != on:
                ev.c_faces.blockSignals(True)
                ev.c_faces.setChecked(on)
                ev.c_faces.blockSignals(False)
            return
        self.s.setValue(EN.FACES_KEY, bool(on))
        try:
            import engine as E
            E.enable_faces(on)
        except Exception:  # noqa: BLE001
            pass

    def _apply_privacy(self) -> None:
        self._apply_faces(self.w_faces.isChecked())
        if self.answered:
            IC.save(self.cfg, self.perms, "entrada")

    # ================================================================ 7 · Todo listo
    def _page_done(self) -> QWidget:
        w = QWidget()
        self.done_v = QVBoxLayout(w)
        self.done_v.setContentsMargins(0, 4, 0, 0)
        self.done_title = _label("Todo listo", "enTitle")
        self.done_v.addWidget(self.done_title)
        self.done_v.addWidget(_label("Esto es lo que queda puesto. Lo cambias aquí o, más adelante, en Ajustes.",
                                     "enLead"))
        self.done_list = QVBoxLayout()
        self.done_list.setSpacing(0)
        box = QFrame()
        box.setObjectName("enRow")
        box.setLayout(self.done_list)
        self.done_v.addSpacing(8)
        self.done_v.addWidget(box)
        self.done_v.addSpacing(6)
        self.done_v.addWidget(_label("Lo que no has tocado sale como «recomendado».", "enHint"))
        self.done_v.addStretch(1)
        return w

    def _fill_done(self) -> None:
        while self.done_list.count():
            it = self.done_list.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        name = str(self.s.value("user_name", "") or "").strip()
        self.done_title.setText(f"Todo listo, {name}" if name else "Todo listo")
        for step, what, value in EN.summary(self.s, self.cfg):
            r = QWidget()
            h = QHBoxLayout(r)
            h.setContentsMargins(14, 9, 14, 9)
            a = _label(what, "enHint")
            a.setFixedWidth(170)
            h.addWidget(a)
            h.addWidget(_label(value, "enTileTitle", True), 1)
            b = QPushButton("Cambiar")
            b.setObjectName("enChange")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=step: self.go(k))
            if self.kind == "returning" and step != "where":
                b.setText("En Ajustes ›")
                b.clicked.disconnect()
                b.clicked.connect(lambda _=False, k=step: self._open_settings(k))
            h.addWidget(b)
            self.done_list.addWidget(r)

    def _open_settings(self, step: str) -> None:
        import settings_link as SL
        SL.open_settings({"look": "general", "work": "input", "deliver": "share", "ai": "ai",
                          "privacy": "privacy"}.get(step, "storage"))

    def _has_guide(self) -> bool:
        return self.shell is not None and hasattr(self.shell, "open_academy")

    def open_guide(self) -> None:
        if self._has_guide():
            self.shell.open_academy()

