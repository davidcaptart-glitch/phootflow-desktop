"""LIBRARY · dónde está cada archivo (lámina LibraryNube aprobada, D-342): las tres pantallas sobre `storage.status`.

1 · Dónde está cada archivo: en Explorar, la columna «DÓNDE ESTÁ» con los siete estados y su número, «ESPACIO» y
    «Liberar espacio…»; los filtros encima de la rejilla; cada ficha con su estado (icono y palabra); la barra de lo
    que se sube y se baja (con «Parar») y la de lo que no se encuentra («Buscarlos…»); y en la ficha de la derecha,
    dónde está, «Traer a este equipo», «Liberar espacio», «Subir a la nube» y cómo trabaja la carpeta.
2 · Liberar espacio y traer: qué se puede quitar (la nube tiene la misma versión), qué se queda y por qué, a la
    Papelera; traer lo que solo está en la nube; y al acabar, lo que se quedó porque cambió.
3 · Conflicto: las dos versiones, «Quedarme con las dos» de entrada, y lo elegido se hace con `storage.conflicts`.

Todo lo que lee el disco, el registro o la nube va en un hilo (`Worker`): la ventana solo pinta. Sin almacenamiento
en uso (`library.cloud.active`) no se ve nada y LIBRARY es la de siempre. `install(screen)` lo engancha.
"""
from __future__ import annotations

import os
import queue as _queue
import time

from PySide6.QtCore import QRect, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QRadioButton, QScrollArea, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

import icons as IC
import theme as T
from library import cloud as LC

TONE = {"ok": T.OK, "info": T.TECH, "warn": T.WARN, "error": T.DANGER, "muted": T.MUTED}
POLL_MS = 3000            # con algo subiendo o bajando
IDLE_MS = 20000           # sin nada en marcha
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


def _label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _button(text: str, name: str = "ghost", fn=None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    if fn is not None:
        b.clicked.connect(lambda _=False: fn())
    return b


def _icon(state: str, size: int = 16) -> QPixmap:
    return IC.pixmap(LC.ICONS[state], size, TONE[LC.TONE[state]])


def _card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 12)
    v.setSpacing(6)
    return f, v


def _clear(layout) -> None:
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.deleteLater()
        elif it.layout() is not None:
            _clear(it.layout())


def _alive(w) -> bool:
    try:
        w.objectName()
        return True
    except RuntimeError:
        return False


# ====================================================================== el hilo
class Worker(QThread):
    """Un hilo para todo lo que toca el disco, el registro o la nube: `run_task(etiqueta, fn)` con fn(storage)."""
    done = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, cfg_dir: str, storage=None, parent=None):
        super().__init__(parent)
        self.cfg = cfg_dir
        self.st = storage
        self.q: _queue.Queue = _queue.Queue()
        self._stop = False

    def run_task(self, tag: str, fn) -> None:
        self.q.put((tag, fn))
        if not self.isRunning() and not self._stop:
            self.start()

    def stop(self, wait_ms: int = 3000) -> None:
        self._stop = True
        self.q.put(None)
        self.wait(wait_ms)

    def storage(self):
        if self.st is None:
            from storage import status as ST
            self.st = ST.Storage.for_cfg(self.cfg)
        return self.st

    def run(self) -> None:
        while not self._stop:
            item = self.q.get()
            if item is None:
                break
            tag, fn = item
            try:
                res = fn(self.storage())
            except Exception as e:                   # noqa: BLE001 — se dice en la pantalla
                if not self._stop:
                    from textos import claro
                    self.failed.emit(tag, claro(e))
                continue
            if not self._stop:
                self.done.emit(tag, res)


def _thumb(path: str, w: int, h: int) -> QImage | None:
    """En el hilo: la imagen reducida (o None si no es una imagen)."""
    if not path or os.path.splitext(path)[1].lower() not in IMAGE_EXT or not os.path.isfile(path):
        return None
    r = QImageReader(path)
    r.setAutoTransform(True)
    s = r.size()
    if s.isValid() and s.width() > 0:
        s.scale(QSize(w, h), Qt.KeepAspectRatio)
        r.setScaledSize(s)
    img = r.read()
    return None if img.isNull() else img


# ====================================================================== 1 · rejilla y columnas
class StateDelegate(QStyledItemDelegate):
    """La ficha de la rejilla con su estado debajo del nombre (icono y palabra en su color)."""
    EXTRA = 18

    def __init__(self, ctl: "Cloud", grid):
        super().__init__(grid)
        self.ctl = ctl

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width(), s.height() + self.EXTRA)

    def paint(self, painter, option, index):
        fs = self.ctl.status_of(index.data(Qt.UserRole))
        if fs is None:
            super().paint(painter, option, index)
            return
        r = QRect(option.rect)
        top = type(option)(option)
        top.rect = r.adjusted(0, 0, 0, -self.EXTRA)        # el nombre arriba; el estado en su franja de abajo
        super().paint(painter, top, index)
        line = QRect(r.left() + 4, r.bottom() - self.EXTRA + 2, r.width() - 8, self.EXTRA - 4)
        painter.save()
        pm = _icon(fs.state, 12)
        painter.drawPixmap(line.left(), line.top() + (line.height() - 12) // 2, pm)
        painter.setPen(QColor(TONE[LC.TONE[fs.state]]))
        f = painter.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        painter.setFont(f)
        painter.drawText(line.adjusted(16, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(LC.word(fs), Qt.ElideRight, line.width() - 16))
        painter.restore()


class WhereBox(QWidget):
    """Columna izquierda: «DÓNDE ESTÁ» (los siete estados con su número; clic = filtrar), «ESPACIO» y «Liberar
    espacio…»."""

    def __init__(self, ctl: "Cloud"):
        super().__init__()
        self.ctl = ctl
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(2)
        v.addWidget(_label("DÓNDE ESTÁ", "cardTitle"))
        self.rows: dict[str, tuple[QPushButton, QLabel]] = {}
        flt = {"both": "here", "local": "here", "cloud": "cloud", "upload": "here", "download": "cloud",
               "conflict": "conflict", "missing": "missing"}
        for st in LC.STATES:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            b = QPushButton(LC.WORDS[st])
            b.setObjectName("flat")
            b.setIcon(_icon(st, 16))
            b.setStyleSheet("text-align: left;")
            b.clicked.connect(lambda _=False, k=flt[st]: ctl.set_filter(k))
            n = _label("0", "faint")
            row.addWidget(b, 1)
            row.addWidget(n)
            v.addLayout(row)
            self.rows[st] = (b, n)
        v.addSpacing(8)
        v.addWidget(_label("ESPACIO", "cardTitle"))
        self.here = _label("", "meta")
        self.freeable = _label("", "meta")
        v.addWidget(self.here)
        v.addWidget(self.freeable)
        self.b_free = _button("Liberar espacio…", "ghost", ctl.open_free)
        v.addWidget(self.b_free)
        self.thumbs = _label("", "faint", True)
        self.thumbs.linkActivated.connect(lambda _h: ctl.clear_thumbs())
        v.addWidget(self.thumbs)

    def update_summary(self, s: LC.Summary) -> None:
        for st, (_b, n) in self.rows.items():
            n.setText(LC.count_text(s.counts.get(st, 0)))
        self.here.setText(f"En este equipo: <b>{LC.size_text(s.here_bytes)}</b>")
        self.freeable.setText(f"Se pueden liberar: <b>{LC.size_text(s.freeable_bytes)}</b>")
        self.b_free.setEnabled(bool(s.freeable) or s.counts.get("cloud", 0) > 0)

    def update_thumbs(self, n: int) -> None:
        self.thumbs.setText(f'Miniaturas guardadas: {LC.size_text(n)} · <a href="#" style="color:{T.MUTED};">'
                            'Borrar</a>' if n > 0 else "")
        self.thumbs.setVisible(n > 0)


class Bars(QWidget):
    """Encima de la rejilla: los filtros; debajo: lo que se sube y se baja, y lo que no se encuentra."""

    def __init__(self, ctl: "Cloud"):
        super().__init__()
        self.ctl = ctl
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.group = QButtonGroup(self)
        self.chips: dict[str, QPushButton] = {}
        for key, name, _states in LC.FILTERS:
            b = QPushButton(name)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: ctl.set_filter(k))
            self.group.addButton(b)
            self.chips[key] = b
            row.addWidget(b)
        row.addStretch(1)
        self.chips["all"].setChecked(True)
        v.addLayout(row)

    def update_counts(self, s: LC.Summary) -> None:
        self.chips["conflict"].setText("Con conflicto" + (f"  {s.counts['conflict']}" if s.counts["conflict"] else ""))
        self.chips["missing"].setText("No encontrados" + (f"  {s.counts['missing']}" if s.counts["missing"] else ""))

    def check(self, key: str) -> None:
        self.chips[key].setChecked(True)


class Notice(QFrame):
    """Una franja con icono, título, frase y un botón (la de lo que se sube y la de lo que no se encuentra)."""

    def __init__(self, icon: str, color: str, button: str, fn):
        super().__init__()
        self.setObjectName("card")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        ic = QLabel()
        ic.setPixmap(IC.pixmap(icon, 18, color))
        h.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = _label("", "", True)
        self.title.setStyleSheet("font-weight: 600;")
        self.text = _label("", "muted", True)
        col.addWidget(self.title)
        col.addWidget(self.text)
        h.addLayout(col, 1)
        self.button = _button(button, "ghost", fn)
        h.addWidget(self.button)
        self.hide()


class CloudBlock(QWidget):
    """Ficha de la derecha: «DÓNDE ESTÁ», las tres acciones (con el motivo debajo de la que no se puede) y «ESTA
    CARPETA TRABAJA» con «Cambiar en Ajustes ›»."""

    def __init__(self, ctl: "Cloud"):
        super().__init__()
        self.ctl = ctl
        self.fs = None
        self.key = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addWidget(_label("DÓNDE ESTÁ", "cardTitle"))
        r = QHBoxLayout()
        self.ic = QLabel()
        self.state = _label("", "")
        self.state.setStyleSheet("font-weight: 600;")
        r.addWidget(self.ic)
        r.addWidget(self.state, 1)
        v.addLayout(r)
        self.where = _label("", "muted", True)
        self.synced = _label("", "faint", True)
        v.addWidget(self.where)
        v.addWidget(self.synced)
        self.b_conflict = _button("Ver las dos versiones…", "primary", lambda: ctl.open_conflict(self.fs))
        v.addWidget(self.b_conflict)
        self.acts: dict[str, tuple[QPushButton, QLabel]] = {}
        for act, text in (("bring_local", "Traer a este equipo"), ("free_local", "Liberar espacio"),
                          ("upload", "Subir a la nube")):
            b = _button(text, "ghost", lambda a=act: ctl.act_one(a, self.key, self.fs))
            why = _label("", "faint", True)
            v.addWidget(b)
            v.addWidget(why)
            self.acts[act] = (b, why)
        v.addSpacing(6)
        v.addWidget(_label("ESTA CARPETA TRABAJA", "cardTitle"))
        self.mode = _label("", "muted", True)
        v.addWidget(self.mode)
        link = _label(f'<a href="#" style="color:{T.MUTED}; text-decoration:none;">Cambiar en Ajustes ›</a>', "faint")
        link.linkActivated.connect(lambda _h: ctl.open_settings())
        v.addWidget(link)
        self.hide()

    def show_status(self, key: str | None, fs) -> None:
        self.key, self.fs = key, fs
        if fs is None:
            self.hide()
            return
        self.ic.setPixmap(_icon(fs.state, 16))
        self.state.setText(LC.word(fs))
        self.state.setStyleSheet(f"font-weight: 600; color: {TONE[LC.TONE[fs.state]]};")
        self.where.setText(LC.where_text(fs))
        self.synced.setText(LC.synced_text(fs))
        self.where.setVisible(bool(self.where.text()))
        self.synced.setVisible(bool(self.synced.text()))
        self.b_conflict.setVisible(fs.state == "conflict")
        primary = "bring_local" if fs.state == "cloud" else None
        for act, (b, why) in self.acts.items():
            ok = fs.can(act)
            b.setEnabled(ok)
            b.setObjectName("primary" if act == primary and ok else "ghost")
            b.style().unpolish(b)
            b.style().polish(b)
            reason = fs.actions.get(act) or ""
            why.setText("" if ok else (reason.rstrip(".") + "."))
            why.setVisible(not ok and bool(reason))
        self.mode.setText(LC.mode_text(fs))
        self.show()


# ====================================================================== 2 · liberar espacio y traer
class FreePage(QWidget):
    def __init__(self, ctl: "Cloud"):
        super().__init__()
        self.ctl = ctl
        self.statuses: dict = {}
        self.ok_groups: list[LC.Group] = []
        self.checks: list[tuple[QCheckBox, LC.Group]] = []
        self.blocked_last: dict = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 12)
        outer.setSpacing(10)
        head = QHBoxLayout()
        self.title = _label("Liberar espacio", "h1")
        self.sub = _label("", "muted")
        head.addWidget(self.title)
        head.addWidget(self.sub)
        head.addStretch(1)
        head.addWidget(_button("Cancelar", "ghost", ctl.back))
        self.b_go = _button("Liberar", "primary", self.do_free)
        head.addWidget(self.b_go)
        outer.addLayout(head)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        sc.setWidget(body)
        outer.addWidget(sc, 1)

    def fill(self, statuses: dict, scope: str) -> None:
        self.statuses = statuses
        self.sub.setText(scope)
        _clear(self.v)
        self.checks = []
        ok, kept = LC.free_plan(statuses)
        self.ok_groups = ok
        self.v.addWidget(_label("SE PUEDEN QUITAR DE AQUÍ · LA NUBE TIENE LA MISMA VERSIÓN", "cardTitle"))
        box, bv = _card()
        if not ok:
            bv.addWidget(_label("Ahora no hay nada que se pueda quitar de este equipo.", "muted", True))
        for g in ok:
            r = QHBoxLayout()
            cb = QCheckBox(g.label)
            cb.setChecked(True)
            cb.toggled.connect(lambda _v: self._total())
            r.addWidget(cb, 1)
            r.addWidget(_label(f"{LC.count_text(g.n)} archivo{'' if g.n == 1 else 's'}", "muted"))
            r.addSpacing(24)
            sz = _label(LC.size_text(g.bytes), "")
            sz.setStyleSheet("font-weight: 600;")
            r.addWidget(sz)
            bv.addLayout(r)
            self.checks.append((cb, g))
        self.v.addWidget(box)
        if kept:
            self.v.addWidget(_label("SE QUEDAN", "cardTitle"))
            box, bv = _card()
            for g in kept:
                r = QHBoxLayout()
                ic = QLabel()
                ic.setPixmap(IC.pixmap("lock", 14, T.MUTED))
                r.addWidget(ic)
                lb = _label(g.label, "")
                lb.setStyleSheet("font-weight: 600;")
                lb.setMinimumWidth(170)
                r.addWidget(lb)
                r.addWidget(_label(g.note, "muted", True), 1)
                r.addWidget(_label(LC.size_text(g.bytes), "muted"))
                bv.addLayout(r)
            self.v.addWidget(box)
        box, bv = _card()
        r = QHBoxLayout()
        ic = QLabel()
        ic.retone = lambda tone, ic=ic: ic.setPixmap(IC.pixmap("trash", 16, tone or T.ACCENT))
        ic.retone("")
        r.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        t = _label(LC.TRASH_TITLE, "")
        t.setStyleSheet("font-weight: 600;")
        col.addWidget(t)
        col.addWidget(_label(LC.TRASH_TEXT, "muted", True))
        r.addLayout(col, 1)
        bv.addLayout(r)
        self.v.addWidget(box)
        bring = LC.bring_plan(statuses)
        self.bring = bring
        if bring.n:
            box, bv = _card()
            bv.addWidget(_label("TRAER A ESTE EQUIPO", "cardTitle"))
            r = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(IC.pixmap("cloud_down", 18, T.TECH))
            r.addWidget(ic, 0, Qt.AlignTop)
            col = QVBoxLayout()
            t = _label(bring.label, "")
            t.setStyleSheet("font-weight: 600;")
            col.addWidget(t)
            col.addWidget(_label(LC.BRING_TEXT, "muted", True))
            r.addLayout(col, 1)
            r.addWidget(_button("Traer", "ghost", lambda: self.ctl.request("bring_local", self.bring.paths)))
            bv.addLayout(r)
            self.v.addWidget(box)
        self.result = QFrame()
        self.result.setObjectName("card")
        rv = QHBoxLayout(self.result)
        rv.setContentsMargins(14, 12, 14, 12)
        ic = QLabel()
        ic.setPixmap(IC.pixmap("check", 18, T.OK))
        rv.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.addWidget(_label("CUANDO ACABA", "cardTitle"))
        self.r_title = _label("", "")
        self.r_title.setStyleSheet("font-weight: 600;")
        self.r_text = _label("", "muted", True)
        col.addWidget(self.r_title)
        col.addWidget(self.r_text)
        rv.addLayout(col, 1)
        self.b_seen = _button("Ver", "ghost", self.show_blocked)
        rv.addWidget(self.b_seen)
        self.result.hide()
        self.v.addWidget(self.result)
        self.v.addStretch(1)
        self._total()

    def chosen(self) -> list[str]:
        return [p for cb, g in self.checks if cb.isChecked() for p in g.paths]

    def _total(self) -> None:
        total = sum(g.bytes for cb, g in self.checks if cb.isChecked())
        self.b_go.setText(f"Liberar {LC.size_text(total)}" if total else "Liberar")
        self.b_go.setEnabled(total > 0)

    def do_free(self) -> None:
        paths = self.chosen()
        if not paths:
            return
        self.b_go.setEnabled(False)
        self.ctl.request("free_local", paths, on_job=self.job_done)

    def job_done(self, job: dict) -> None:
        if not _alive(self):
            return
        c = job.get("counts", {})
        done, kept = c.get("done", 0), c.get("blocked", 0) + c.get("failed", 0) + c.get("conflict", 0)
        self.blocked_last = {e["path"]: e["error"] for e in job.get("errors", [])}
        self.r_title.setText(f"{LC.count_text(done)} a la Papelera" + (f" · {kept} se han quedado" if kept else ""))
        self.r_text.setText("Cambiaron mientras tanto: no se tocan." if kept else "Ya está: ese espacio queda libre "
                                                                                 "cuando vacíes la Papelera.")
        self.b_seen.setText(f"Ver los {kept}" if kept else "Ver")
        self.b_seen.setVisible(bool(kept))
        self.result.show()

    def show_blocked(self) -> None:
        text = "\n".join(f"{os.path.basename(p)}: {why}" for p, why in list(self.blocked_last.items())[:40])
        QMessageBox.information(self, "Library", text or "Nada se ha quedado.")


# ====================================================================== 3 · conflicto
class ConflictPage(QWidget):
    def __init__(self, ctl: "Cloud"):
        super().__init__()
        self.ctl = ctl
        self.c = None
        self.file_id = None
        self.views: dict[str, str] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 12)
        outer.setSpacing(10)
        head = QHBoxLayout()
        self.title = _label("", "h1")
        head.addWidget(self.title)
        head.addWidget(_label("No se ha pisado nada: están las dos", "muted"))
        head.addStretch(1)
        head.addWidget(_button("Decidir luego", "ghost", ctl.back))
        self.b_do = _button("Hacerlo", "primary", self.do_it)
        head.addWidget(self.b_do)
        outer.addLayout(head)
        two = QHBoxLayout()
        two.setSpacing(12)
        self.cards = {}
        for where, name, icon in (("local", "La de este equipo", "monitor"), ("cloud", "La de la nube", "cloud")):
            f, v = _card()
            h = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(IC.pixmap(icon, 16, T.TEXT))
            h.addWidget(ic)
            t = _label(name, "")
            t.setStyleSheet("font-weight: 600;")
            h.addWidget(t, 1)
            when = _label("", "faint")
            when.setMinimumWidth(96)
            when.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            h.addWidget(when)
            v.addLayout(h)
            pic = QLabel()
            pic.setAlignment(Qt.AlignCenter)
            pic.setFixedHeight(200)
            v.addWidget(pic)
            size = _label("", "")
            size.setStyleSheet("font-weight: 600;")
            text = _label("", "muted", True)
            text.setMinimumHeight(36)
            v.addWidget(size)
            v.addWidget(text)
            two.addWidget(f, 1)
            self.cards[where] = (f, when, pic, size, text)
        outer.addLayout(two)
        outer.addWidget(_label("QUÉ HACER", "cardTitle"))
        box, bv = _card()
        self.group = QButtonGroup(self)
        self.radios: dict[str, QRadioButton] = {}
        for key, name, text in LC.CHOICES:
            r = QHBoxLayout()
            rb = QRadioButton(name)
            rb.setMinimumWidth(220)
            self.group.addButton(rb)
            self.radios[key] = rb
            r.addWidget(rb)
            r.addWidget(_label(text, "muted", True), 1)
            bv.addLayout(r)
        outer.addWidget(box)
        box, bv = _card()
        r = QHBoxLayout()
        ic = QLabel()
        ic.retone = lambda tone, ic=ic: ic.setPixmap(IC.pixmap("cloud", 16, tone or T.ACCENT))
        ic.retone("")
        r.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        t = _label(LC.RECOVER_TITLE, "")
        t.setStyleSheet("font-weight: 600;")
        col.addWidget(t)
        col.addWidget(_label(LC.RECOVER_TEXT, "muted", True))
        r.addLayout(col, 1)
        self.b_open = _button("Abrir las dos", "ghost", self.open_both)
        r.addWidget(self.b_open)
        bv.addLayout(r)
        outer.addWidget(box)
        outer.addWidget(_label(LC.NO_DATE, "faint", True))
        outer.addStretch(1)

    def load(self, file_id: str, name: str) -> None:
        self.file_id = file_id
        self.c = None
        self.views = {}
        self.title.setText(f"Hay dos versiones de «{name}»")
        self.radios["both"].setChecked(True)               # de entrada: no se pierde nada
        self.b_do.setEnabled(False)
        for _f, when, pic, size, text in self.cards.values():
            when.setText("")
            pic.setPixmap(IC.pixmap("image", 48, T.FAINT))
            size.setText("")
            text.setText("Mirando…")

    def show_info(self, data: dict) -> None:
        c = data["conflict"]
        if c is None or c.file_id != self.file_id:
            return
        self.c = c
        texts = data["texts"]
        for where, ver in (("local", c.local), ("cloud", c.cloud)):
            _f, when, pic, size, text = self.cards[where]
            from storage import conflicts as CF
            when.setText(CF.when_text(ver.mtime))
            size.setText(LC.size_text(ver.size))
            text.setText(texts[where])
            img = data["images"].get(where)
            if img is not None:
                pic.setPixmap(QPixmap.fromImage(img))
            else:
                pic.setPixmap(IC.pixmap("file_off" if ver.size < 0 else "image", 48, T.FAINT))
        self.views = data["views"]
        self.b_do.setEnabled(True)

    def choice(self) -> str:
        return next(k for k, rb in self.radios.items() if rb.isChecked())

    def do_it(self) -> None:
        if not self.file_id:
            return
        self.b_do.setEnabled(False)
        self.ctl.resolve(self.file_id, self.choice())

    def open_both(self) -> None:
        for p in (self.views.get("local"), self.views.get("cloud")):
            if p and os.path.exists(p):
                QDesktopServices.openUrl(QUrl.fromLocalFile(p))


class FoundDialog(QDialog):
    """«Buscarlos…»: lo encontrado se propone y la persona lo confirma; lo que no, con el motivo."""

    def __init__(self, props: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Library")
        self.props = props
        v = QVBoxLayout(self)
        found = [p for p in props if p.new]
        v.addWidget(_label(f"Encontrados {len(found)} de {len(props)}" if found else
                           "No se ha encontrado ninguno en esa carpeta", "h1"))
        v.addWidget(_label("Se reconocen por el nombre, el tamaño y la fecha. Marca los que son: su ficha pasa a la "
                           "carpeta nueva con todo lo suyo. No se mueve ni se copia ningún archivo.", "muted", True))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        bv = QVBoxLayout(body)
        self.checks = []
        for p in props:
            if p.new:
                cb = QCheckBox(f"{p.name}  →  {p.new}")
                cb.setChecked(True)
                bv.addWidget(cb)
                self.checks.append((cb, p))
            else:
                bv.addWidget(_label(f"{p.name}: {p.why}", "faint", True))
        bv.addStretch(1)
        sc.setWidget(body)
        v.addWidget(sc, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Son estos")
        bb.button(QDialogButtonBox.Ok).setEnabled(bool(found))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(640, 380)

    def chosen(self) -> list:
        return [p for cb, p in self.checks if cb.isChecked()]


# ====================================================================== el que lo junta
class Cloud:
    """Engancha las tres pantallas en `LibraryScreen` (solo si hay almacenamiento en uso)."""

    def __init__(self, screen, storage=None):
        self.s = screen
        self.cfg = screen.cfg
        self.on = False
        self.statuses: dict = {}           # id de la ficha → FileStatus
        self.paths: dict = {}              # id de la ficha → ruta
        self.summary = LC.Summary()
        self.filter = "all"
        self.prev_page = None
        self.jobs: dict[str, object] = {}  # trabajos pedidos aquí → qué hacer al acabar
        self._bytes = (0.0, None)
        self.rate = None
        self.thumb_paths: dict[str, str] = {}   # id de la ficha → miniatura guardada (lo que solo está en la nube)
        self.tried: set[str] = set()           # a la nube se le pide una vez
        self.worker = Worker(self.cfg, storage)
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        # ---- piezas (ocultas hasta saber que hay almacenamiento en uso)
        self.where = WhereBox(self)
        self.bars = Bars(self)
        self.job_bar = Notice("cloud_up", T.TECH, "Parar", self.stop_all)
        self.job_bar.text.setText(LC.JOB_TEXT)
        self.miss_bar = Notice("x", T.DANGER, "Buscarlos…", self.find_missing)
        self.miss_bar.text.setText(LC.MISSING_TEXT)
        self.note = _label(LC.CLOUD_ONLY_NOTE, "faint", True)
        self.block = CloudBlock(self)
        self.free_page = FreePage(self)
        self.conflict_page = ConflictPage(self)
        for w in (self.where, self.bars, self.note):
            w.hide()
        self.timer = QTimer(screen)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.poll)

    # ---------------------------------------------------------- colocar
    def place(self) -> None:
        s = self.s
        if getattr(s, "left_v", None) is not None:
            s.left_v.insertWidget(s.left_v.count() - 1, self.where)
        ev = getattr(s, "explore_v", None)
        if ev is not None:
            i = ev.indexOf(s.results)
            ev.insertWidget(i, self.bars)
            ev.insertWidget(i + 2, self.job_bar)
            ev.insertWidget(i + 3, self.miss_bar)
            ev.insertWidget(i + 4, self.note)
        pv = s.panel.v
        pv.insertWidget(pv.indexOf(s.panel.model3d) + 1, self.block)
        s.center.addWidget(self.free_page)
        s.center.addWidget(self.conflict_page)
        s.results.setItemDelegate(StateDelegate(self, s.results))
        gs = s.results.gridSize()
        s.results.setGridSize(QSize(gs.width(), gs.height() + StateDelegate.EXTRA))

    def shutdown(self) -> None:
        self.timer.stop()
        self.worker.stop()

    # ---------------------------------------------------------- datos
    def status_of(self, aid):
        return self.statuses.get(aid) if self.on else None

    def results_filled(self, rows: list[dict]) -> None:
        self.paths = {r["id"]: r["path"] for r in rows if r.get("path")}
        self.statuses = {}
        self.poll()

    def poll(self) -> None:
        paths = dict(self.paths)
        cfg = self.cfg
        jids = list(self.jobs)

        def job(st):
            if not LC.active(cfg):
                return {"active": False}
            from library import cloud_thumbs as CT
            res = st.status_many(paths=list(paths.values()))
            by_aid = {aid: res[p] for aid, p in paths.items() if p in res}
            thumbs = {aid: CT.cached(cfg, paths[aid]) for aid, fs in by_aid.items() if fs.state == "cloud"}
            jobs = {j: st.job(j) for j in jids}
            return {"active": True, "statuses": by_aid, "queue": LC.queue_counts(st.queue.stats()),
                    "jobs": jobs, "t": time.time(), "thumbs": thumbs, "thumbs_size": CT.size(cfg)}
        self.worker.run_task("status", job)

    def _set_on(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        page = getattr(self.s, "page", "")
        for w in (self.where, self.bars, self.note):
            w.setVisible(on and page == "explore")
        for w in (self.s.eq, self.s.tree):
            if page == "explore":
                w.setVisible(not on)
        self.s.results.viewport().update()

    def page_changed(self, page: str) -> None:
        if not self.on:
            return
        exp = page == "explore"
        for w in (self.where, self.bars, self.note):
            w.setVisible(exp)
        for w in (self.s.eq, self.s.tree):
            w.setVisible(not exp)
        if not exp:
            self.job_bar.hide()
            self.miss_bar.hide()

    def _done(self, tag: str, res) -> None:
        if not _alive(self.s) or getattr(self.s, "_closed", False):
            return
        if tag == "status":
            self._status(res)
        elif tag == "one":
            key, fs = res
            if self.block.key == key or key is None:
                self.block.show_status(key, fs)
        elif tag == "request":
            jid, on_job = res
            if jid:
                self.jobs[jid] = on_job
            self.poll()
        elif tag == "conflict":
            self.conflict_page.show_info(res)
        elif tag == "resolve":
            self.s.info("Hecho. " + ("Están las dos: la otra se ha guardado al lado." if res["choice"] == "both"
                                     else "La otra está en «Versiones anteriores», por si la necesitas."))
            self.back()
            self.s.refresh_results()
        elif tag == "thumbs":
            for aid, p in res.items():
                if p:
                    self._use_thumb(aid, p)
        elif tag == "thumbs_cleared":
            self.thumb_paths.clear()
            self.tried.clear()
            self.where.update_thumbs(0)
        elif tag == "found":
            self._found(res)
        elif tag == "accepted":
            done, total = res
            self.s.info(f"{done} de {total} vuelven a estar en Library." if total else "No se ha cambiado nada.")
            self.s.refresh_results()

    def _failed(self, tag: str, msg: str) -> None:
        if not _alive(self.s) or getattr(self.s, "_closed", False):
            return
        if tag == "status":
            self.timer.start(IDLE_MS)
            return
        if tag == "resolve":
            self.conflict_page.b_do.setEnabled(True)
        self.s.info(msg)

    def _status(self, res: dict) -> None:
        self._set_on(res.get("active", False))
        if not self.on:
            self.block.hide()
            return
        self.statuses = res["statuses"]
        self.summary = LC.summarize(self.statuses)
        self.where.update_summary(self.summary)
        self.bars.update_counts(self.summary)
        self._apply_filter()
        self.s.results.viewport().update()
        q = res["queue"]
        left, t = q["bytes_left"], res["t"]
        last_left, last_t = self._bytes[0], self._bytes[1]
        if last_t is not None and last_left > left and t > last_t:
            self.rate = (last_left - left) / (t - last_t)
        self._bytes = (left, t)
        text = LC.job_text(q, self.rate)
        explore = getattr(self.s, "page", "") == "explore"
        self.job_bar.title.setText(text)
        self.job_bar.setVisible(bool(text) and explore)
        n = self.summary.counts.get("missing", 0)
        self.miss_bar.title.setText(f"{n} archivo{'s' if n != 1 else ''} no aparece{'n' if n != 1 else ''} en este "
                                    "equipo ni en la nube")
        self.miss_bar.setVisible(bool(n) and explore)
        for jid, job in res["jobs"].items():
            if job.get("state") in ("done", "done_with_problems", "cancelled", "missing"):
                cb = self.jobs.pop(jid, None)
                if callable(cb):
                    cb(job)
        self.where.update_thumbs(res.get("thumbs_size", 0))
        self._thumbs(res.get("thumbs", {}))
        aid = self.s.panel.aid
        if aid in self.statuses:
            self.block.show_status(aid, self.statuses[aid])
        busy = q["up"] or q["down"] or self.jobs
        self.timer.start(POLL_MS if busy else IDLE_MS)

    # ---------------------------------------------------------- miniaturas de lo que solo está en la nube
    def _use_thumb(self, aid: str, p: str) -> None:
        if self.thumb_paths.get(aid) == p:
            return
        self.thumb_paths[aid] = p
        g = self.s.results
        if aid in getattr(g, "_paths", {}):
            g._paths[aid] = p
            if self.s.thumbs.get(aid) is None:
                self.s.loader.forget(aid)
                self.s.loader.want(aid, p)

    def _thumbs(self, found: dict) -> None:
        """Las guardadas, a la rejilla; las que faltan se piden a la nube, una vez cada una y en el hilo."""
        ask = []
        for aid, p in found.items():
            if p:
                self._use_thumb(aid, p)
            elif aid not in self.tried:
                fs = self.statuses.get(aid)
                place = next((x for x in (fs.cloud if fs else []) if x.state == "synced"), None)
                if place is not None and aid in self.paths:
                    self.tried.add(aid)
                    ask.append((aid, self.paths[aid], place.account, place.remote_path))
        if not ask:
            return
        cfg = self.cfg

        def job(st):
            from library import cloud_thumbs as CT
            out = {}
            for aid, path, acc, rp in ask:
                try:
                    data = st.queue.provider(acc).thumbnail(rp)
                except Exception:                       # noqa: BLE001 — sin red: el icono del tipo
                    data = None
                out[aid] = CT.save_bytes(cfg, path, data) if data else None
            return out
        self.worker.run_task("thumbs", job)

    def clear_thumbs(self) -> None:
        cfg = self.cfg

        def job(st):
            from library import cloud_thumbs as CT
            return CT.clear(cfg)
        self.worker.run_task("thumbs_cleared", job)

    def _apply_filter(self) -> None:
        g = self.s.results
        for i in range(g.count()):
            it = g.item(i)
            fs = self.statuses.get(it.data(Qt.UserRole))
            it.setHidden(fs is not None and not LC.matches(fs, self.filter))

    def set_filter(self, key: str) -> None:
        self.filter = key
        self.bars.check(key)
        self._apply_filter()

    # ---------------------------------------------------------- ficha de la derecha
    def show_asset(self, a: dict | None) -> None:
        if a is None or not self.on:
            self.block.hide()
            return
        aid, path = a["id"], a.get("path")
        fs = self.statuses.get(aid)
        if fs is not None:
            self.block.show_status(aid, fs)
        if path:
            self.worker.run_task("one", lambda st: (aid, st.status(path=path)))

    def act_one(self, action: str, key, fs) -> None:
        if fs is None:
            return
        target = fs.local_path or fs.file_ref
        if action == "free_local":                     # siempre con la lista y el tamaño delante
            self.open_free({key: fs})
            return
        self.request(action, [target])

    def request(self, action: str, items, on_job=None) -> None:
        items = list(items)

        cfg = self.cfg

        def job(st):
            if action == "free_local":                     # la miniatura, guardada antes de quitarlo de aquí
                from library import cloud_thumbs as CT
                for p in items:
                    if isinstance(p, str) and os.path.isfile(p):
                        CT.save_from_file(cfg, p)
            return st.request(action, items, screen=True), on_job
        self.worker.run_task("request", job)

    def stop_all(self) -> None:
        def job(st):
            for j in st.queue.active_jobs():
                st.cancel(j)
            return None
        self.worker.run_task("stopped", job)
        self.job_bar.hide()

    def find_missing(self) -> None:
        folder = self.ask_folder()
        if not folder:
            return
        aids = [a for a, fs in self.statuses.items() if fs.state == "missing"]
        cat = self.s.cat

        def job(st):
            from library import cloud_find as CFD
            return CFD.propose(cat, aids, folder)
        self.worker.run_task("found", job)

    def ask_folder(self) -> str:
        return QFileDialog.getExistingDirectory(self.s, "¿Dónde pueden estar?")

    def confirm_found(self, props: list) -> list:
        """Las propuestas que la persona confirma (todas las que tienen sitio, marcadas; se puede desmarcar)."""
        d = FoundDialog(props, self.s)
        return d.chosen() if d.exec() else []

    def _found(self, props: list) -> None:
        ok = self.confirm_found(props)
        if not ok:
            return
        cat = self.s.cat

        def job(st):
            from library import cloud_find as CFD
            done = 0
            for p in ok:
                try:
                    CFD.accept(cat, p, registry=st.reg)
                    done += 1
                except Exception:                       # noqa: BLE001 — se cuenta como no hecho
                    pass
            return done, len(ok)
        self.worker.run_task("accepted", job)

    def open_settings(self) -> None:
        try:
            import settings_link as SL
            SL.open_settings("storage")
        except Exception:                               # noqa: BLE001
            pass

    # ---------------------------------------------------------- páginas
    def scope_name(self) -> str:
        s = self.s
        try:
            names = [s.cat.entity(r)["name"] for r in s.related if s.cat.entity(r)]
        except Exception:                               # noqa: BLE001
            names = []
        return " · ".join(names) or (s.q.text().strip() if s.q.text().strip() else "Lo que ves en Explorar")

    def open_free(self, statuses: dict | None = None) -> None:
        self.prev_page = self.s.center.currentWidget()
        self.free_page.fill(statuses if statuses is not None else dict(self.statuses),
                            os.path.basename(next(iter(statuses.values())).local_path or "") if statuses
                            else self.scope_name())
        self.s.center.setCurrentWidget(self.free_page)

    def open_conflict(self, fs) -> None:
        if fs is None or not fs.file_ref:
            return
        self.prev_page = self.s.center.currentWidget()
        name = os.path.basename(fs.local_path or "") or "el archivo"
        self.conflict_page.load(fs.file_ref, name)
        self.s.center.setCurrentWidget(self.conflict_page)
        fid, cfg = fs.file_ref, self.cfg

        def job(st):
            from storage import conflicts as CF
            c = CF.info(st.queue, fid)
            views, images = {}, {}
            if c is not None:
                views["local"] = c.local_path
                images["local"] = _thumb(c.local_path, 360, 200)
                try:
                    views["cloud"] = CF.cloud_copy(st.queue, fid, cfg)
                    images["cloud"] = _thumb(views["cloud"], 360, 200)
                except Exception:                       # noqa: BLE001 — sin red se ve sin la imagen
                    pass
            return {"conflict": c, "texts": CF.describe(c) if c else {}, "views": views, "images": images}
        self.worker.run_task("conflict", job)

    def resolve(self, file_id: str, choice: str) -> None:
        cfg = self.cfg

        def job(st):
            from storage import conflicts as CF
            out = CF.resolve(st.queue, file_id, choice)
            CF.forget_views(cfg, file_id)
            return out
        self.worker.run_task("resolve", job)

    def back(self) -> None:
        w = self.prev_page
        if w is not None and _alive(w):
            self.s.center.setCurrentWidget(w)
        else:
            self.s.go("explore")
        self.prev_page = None
        self.poll()


def install(screen, storage=None) -> Cloud | None:
    """Lo llama `LibraryScreen` al crearse. Nunca lanza: sin esto, LIBRARY es la de siempre."""
    try:
        c = Cloud(screen, storage)
        c.place()
        return c
    except Exception:                                   # noqa: BLE001
        import traceback
        traceback.print_exc()
        return None


__all__ = ["install", "Cloud", "Worker", "FreePage", "ConflictPage", "CloudBlock", "WhereBox"]
