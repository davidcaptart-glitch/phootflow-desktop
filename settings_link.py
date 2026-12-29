"""Llevar a Ajustes de PhootFlow desde donde un ajuste decide algo (pieza común; regla de David: «es importante que
hayan avisos y anotaciones que te lleven a ajustes…»).

- `open_settings(sección, clave)`: abre la pantalla de Ajustes en esa sección con ese ajuste resaltado. La función
  real la pone el Shell (`set_opener`); sin Shell no hace nada y devuelve False. Vale para cualquier módulo, Ctrl+K
  (acciones `shell.settings.*`) y las recetas de Academy.
- `link(texto, sección, clave)`: el enlace discreto «Cambiar en Ajustes ›» (texto pequeño y gris).
- Avisos que saltan solos (`NoticeBar` + `notices()`): espacio del historial, enlaces a punto de caducar, licencia,
  cada uno con «Ir a Ajustes ›» y «No volver a mostrar» (`dismissed/<id>` en QSettings). Sin agobiar: una barra fina
  encima de la zona de trabajo, solo cuando hay que actuar.

Los textos pasan por `tr()` (un solo sitio para traducir más adelante) y los colores son los de `theme.py`."""
from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

import theme as T

_OPENER = {"fn": None, "links": None, "space": None}


def tr(text: str) -> str:
    """Punto único de traducción de los textos nuevos (hoy devuelve el español tal cual)."""
    return QCoreApplication.translate("PhootFlow", text)


def set_opener(fn) -> None:
    """El Shell registra aquí cómo abrir Ajustes: fn(sección, clave) -> bool."""
    _OPENER["fn"] = fn


def open_settings(section: str = "", key: str = "") -> bool:
    fn = _OPENER["fn"]
    if fn is None:
        return False
    return bool(fn(section or None, key or None))


def set_links_opener(fn) -> None:
    """El Shell registra aquí cómo abrir «Enlaces compartidos»: fn() -> bool."""
    _OPENER["links"] = fn


def open_links() -> bool:
    """La pantalla «Enlaces compartidos» del Shell; sin Shell no hace nada."""
    fn = _OPENER["links"]
    return bool(fn()) if fn is not None else False


def set_space_opener(fn) -> None:
    """El Shell registra aquí cómo abrir un espacio: fn(id) -> bool."""
    _OPENER["space"] = fn


LINKS = "links"          # «sección» de un aviso que lleva a «Enlaces compartidos» y no a Ajustes


LINK_QSS = (f"QPushButton#settingsLink {{ border: 0; background: transparent; padding: 0; color: {T.MUTED};"
            f" font-size: 11.5px; text-align: left; }}"
            f"QPushButton#settingsLink:hover {{ color: {T.ACCENT_HOVER}; text-decoration: underline; }}")


def link(text: str = "", section: str = "", key: str = "", tip: str = "") -> QPushButton:
    """«Cambiar en Ajustes ›»: abre Ajustes en `sección` con `clave` resaltada."""
    b = QPushButton(text or tr("Cambiar en Ajustes ›"))
    b.setObjectName("settingsLink")
    b.setStyleSheet(LINK_QSS)
    b.setCursor(Qt.PointingHandCursor)
    b.setFlat(True)
    b.setToolTip(tip or tr("Abre Ajustes de PhootFlow (Ctrl+,)"))
    b.clicked.connect(lambda: open_settings(section, key))
    return b


# ------------------------------------------------------------------ avisos que saltan solos
@dataclass
class Notice:
    id: str              # estable: «no volver a mostrar» se guarda por él
    text: str
    section: str
    key: str = ""
    level: str = "warn"  # warn | danger


_NEEDED: dict[str, Notice] = {}
_BAR = {"fn": None}


def set_notice_sink(fn) -> None:
    """El Shell registra aquí cómo enseñar un aviso al momento: fn(Notice)."""
    _BAR["fn"] = fn


def need_model(model_id: str, why: str = "") -> Notice | None:
    """Una función ha pedido un modelo de IA que falta (y no se ha descargado): aviso con «Ir a Ajustes ›» a IA y
    modelos. Solo cuando se pide, nunca al arrancar; un aviso por modelo y sesión."""
    import app_settings as AS
    m = next((x for x in AS.MODELS if x.id == model_id), None)
    if m is None or model_id in _NEEDED:
        return None
    text = tr("Falta el modelo «{name}»").format(name=m.name) + (" " + tr("para {why}").format(why=why) if why else "") \
        + ". " + tr("Puedes descargarlo cuando quieras en IA y modelos.")
    n = Notice("model." + model_id, text, "ai", "models")
    _NEEDED[model_id] = n
    if _BAR["fn"] is not None:
        try:
            _BAR["fn"](n)
        except Exception:
            pass
    return n


def warn_days(cfg_dir: str) -> int:
    """Ajustes › Compartir › «Avisar antes» (días antes de que caduque un enlace; 7 si no se ha tocado)."""
    import app_settings as AS
    try:
        return max(1, int(AS.load_prefs(cfg_dir).get("share", {}).get("warn_days", 7)))
    except (TypeError, ValueError):
        return 7


def notices(cfg_dir: str, now: float | None = None) -> list[Notice]:
    """Lo que pide actuar ahora. Solo lee: sin colab.db no la crea."""
    import time
    out: list[Notice] = list(_NEEDED.values())
    import app_settings as AS
    try:   # historial de versiones (por acciones + carpetas `versiones`) por encima del 90 % del tope de Ajustes
        import history_shell as HSH
        b = HSH.budget(cfg_dir)
        tot, used = b["limit"], b["used"]
        if b["warn"]:
            out.append(Notice("history.full", tr("El historial de versiones ocupa {u} de {t}.").format(
                u=AS.human_size(used), t=AS.human_size(tot)), "storage", "history_total",
                "danger" if used >= tot else "warn"))
    except Exception:
        pass
    try:   # enlaces de Drive a punto de caducar
        if os.path.exists(os.path.join(cfg_dir, "colaboracion", "colab.db")):
            from collab.transport import drive as LD
            ln = LD.Links.for_cfg(cfg_dir)
            try:
                soon = ln.expiring(warn_days(cfg_dir))
            finally:
                ln.close()
            if soon:
                n = len(soon)
                out.append(Notice("links.expiring." + time.strftime("%Y%m%d", time.localtime(now)),
                                  tr("{n} enlace(s) compartido(s) caducan en {d} días o menos.").format(
                                      n=n, d=warn_days(cfg_dir)),
                                  LINKS, ""))
    except Exception:
        pass
    try:   # galerías de invitados de «En directo» a punto de borrarse, aunque no esté abierto su evento
        if os.path.isdir(os.path.join(cfg_dir, "directo", "invitados")):
            from live import guests as GU
            for r in GU.expiring(cfg_dir, now=now):
                out.append(Notice(f"guests.expiring.{int(r['until'])}", tr("La galería de invitados «{n}» se borra {d}.").format(
                    n=r["title"], d=tr("hoy") if not r["left"] else tr("en 1 día") if r["left"] == 1 else tr("en {n} días").format(n=r["left"])),
                    "ws:live", ""))
    except Exception:
        pass
    try:   # Drive con el permiso de antes (todo el Drive): volver a conectar para pedir solo lo de PhootFlow (D-334)
        import drive as gdrive
        dv = gdrive.Drive(cfg_dir)
        if dv.connected() and dv.wide_permission():
            out.append(Notice("drive.scope", tr("PhootFlow pide ahora menos permiso en tu Google Drive: solo lo que "
                                                "crea él. Vuelve a conectarlo cuando quieras; hasta entonces todo "
                                                "sigue funcionando."), "storage", "drive", "warn"))
    except Exception:
        pass
    try:   # licencia que hay que renovar
        import license as LIC
        e = LIC.evaluate()
        # la versión gratuita no caduca: no hay nada que renovar
        if e.codigo in ("vencida", "caducada") or (e.ok and e.codigo != "gratuita" and e.hasta
                                                   and e.hasta - (now or time.time()) < 3 * 86400):
            out.append(Notice("license." + e.codigo, tr("Tu licencia necesita conectarse o renovarse pronto."),
                              "account", "license", "danger" if not e.ok else "warn"))
    except Exception:
        pass
    return out


class NoticeBar(QFrame):
    """Barra fina con un aviso: texto, «Ir a Ajustes ›», «No volver a mostrar» y ×. `settings` = QSettings."""
    changed = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.queue: list[Notice] = []
        self.cur: Notice | None = None
        self.setObjectName("noticeBar")
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 6, 10, 6)
        h.setSpacing(12)
        self.text = QLabel()
        h.addWidget(self.text, 1)
        self.go = QPushButton(tr("Ir a Ajustes ›"))
        self.never = QPushButton(tr("No volver a mostrar"))
        self.close_btn = QPushButton("×")
        for b in (self.go, self.never, self.close_btn):
            b.setObjectName("noticeBtn")
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        self.go.clicked.connect(self._go)
        self.never.clicked.connect(self._never)
        self.close_btn.clicked.connect(self.next)
        self.hide()

    def restyle(self) -> None:
        """Con el marco nuevo flota debajo de los mandos (`shell_frame._warn_place`): su forma y su letra."""
        f = bool(self.property("mcFloat"))
        self.text.setWordWrap(f)
        self.setStyleSheet(self._qss(self.cur.level if self.cur else "warn"))
        for b in (self.go, self.never, self.close_btn):
            b.setAccessibleName(tr("Cerrar el aviso") if b is self.close_btn else "")

    def sizeHint(self):
        z = super().sizeHint()
        if self.property("mcFloat"):                 # en una línea si cabe
            others = sum(b.sizeHint().width() + 12 for b in (self.go, self.never, self.close_btn) if not b.isHidden())
            z.setWidth(self.text.fontMetrics().horizontalAdvance(self.text.text()) + others + 40)
        return z

    def _qss(self, level: str) -> str:
        c = T.DANGER if level == "danger" else T.WARN
        if self.property("mcFloat"):
            return (f"QFrame#noticeBar {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-left: 4px solid {c}; border-radius: 9px; }}"
                    f"QFrame#noticeBar QLabel {{ color: {T.TEXT_STRONG}; font-family: '{T.UI_TEXT}'; font-size: 14px; background: transparent; }}"
                    f"QPushButton#noticeBtn {{ border: 0; background: transparent; color: {T.TEXT_SOFT}; font-family: '{T.UI_TEXT}'; font-size: 14px;"
                    f" font-weight: 600; min-height: 30px; min-width: 24px; padding: 2px 6px; }}"
                    f"QPushButton#noticeBtn:hover, QPushButton#noticeBtn:focus {{ color: {T.TEXT_STRONG}; text-decoration: underline; }}")
        return (f"QFrame#noticeBar {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE};"
                f" border-left: 3px solid {c}; }}"
                f"QFrame#noticeBar QLabel {{ color: {T.TEXT}; font-size: 12px; }}"
                f"QPushButton#noticeBtn {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 12px;"
                f" padding: 2px 4px; }}"
                f"QPushButton#noticeBtn:hover {{ color: {T.ACCENT_HOVER}; }}")

    def dismissed(self, nid: str) -> bool:
        return str(self.s.value("dismissed/" + nid, "")).lower() in ("true", "1")

    def show_notices(self, items: list[Notice]) -> None:
        self.queue = [n for n in items if not self.dismissed(n.id)]
        self.next()

    def push(self, n: Notice) -> None:
        """Un aviso más sin quitar el que se ve."""
        if self.dismissed(n.id) or (self.cur is not None and self.cur.id == n.id) or n in self.queue:
            return
        self.queue.append(n)
        if self.cur is None:
            self.next()

    def next(self) -> None:
        if not self.queue:
            self.cur = None
            self.hide()
            self.changed.emit()
            return
        self.cur = self.queue.pop(0)
        self.setStyleSheet(self._qss(self.cur.level))
        self.text.setText(self.cur.text)
        self.go.setText(tr("Ver los enlaces ›") if self.cur.section == LINKS else tr("Verla ›") if self.cur.section.startswith("ws:")
                        else tr("Ir a Ajustes ›"))
        for b in (self.go, self.never):            # un aviso de una sola vez no tiene a dónde ir ni qué callar
            b.setVisible(bool(self.cur.section))
        self.show()
        self.changed.emit()

    def _go(self) -> None:
        n = self.cur
        self.next()
        if n is not None:
            if n.section == LINKS:
                open_links()
            elif n.section.startswith("ws:"):
                if _OPENER["space"] is not None:
                    _OPENER["space"](n.section[3:])
            else:
                open_settings(n.section, n.key)

    def _never(self) -> None:
        if self.cur is not None:
            self.s.setValue("dismissed/" + self.cur.id, True)
        self.next()
