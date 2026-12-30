"""SPORTS STUDIO: pantallas de caras (maqueta aprobada D-324, SportsCaras), sobre `sports.groups`, `sports.faces` y
`sports.model`, con el kit común y colores de `theme`.

- `GroupsPage` («Agrupar por caras», desde Clasificar): grupos de un partido, Sin nombre · Con nombre · Solo en una
  foto; «¿Es X?» cuando hay referencias (solo propuesta: Sí / No) y «Poner nombre…»; «Terminar» borra las caras.
- `GroupPage` (un grupo): sus fotos con × para sacar las que no son, «¿Quién es?» con la plantilla y la pista del
  dorsal, lo que se recuerda, «No es del club» y «Unir con otro…».
- `PermitDialog`: apuntar el permiso (opcional, D-348) de caras de una persona (quién firma, qué es suyo, fecha, lo que se acepta, «lo ha
  firmado y tengo el papel»). Si falta algo no deja guardar. «Imprimir para firmar…».
- `TextDialog`: el texto del permiso, el de PhootFlow o el del club, con su versión y su huella.
- `RefsDialog`: sus fotos de referencia (1 a 5), «No reconocer» y su permiso.
- `PermitsCard`: a quién se reconoce y a quién no, en Privacidad.

Encendido de fábrica y sin ventana que aceptar: una línea (`people.NOTICE`). Con el interruptor general apagado no se
calcula ninguna cara. El modelo se baja la primera vez que hace falta (`get_model`).
"""
from __future__ import annotations

import datetime as dt
import os

import numpy as np
from PySide6.QtCore import QDate, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton,
                               QScrollArea, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

import icons as I
import people as P
import sports.classify as SCL
import sports.faces as SF
import sports.groups as SG
import sports.model as SM
import theme as T
from workspaces import view_kit as VK

FACE_PX = 64

OFF_TEXT = ("El reconocimiento de caras está apagado en Ajustes › Privacidad: no se mira ninguna cara. Lo demás de SPORTS "
            "funciona igual.")


class ModelThread(QThread):
    """Baja el modelo de caras la primera vez que hace falta."""
    progress = Signal(int, int)

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.ok = cfg, False

    def run(self):
        self.ok = SF.ensure(self.cfg, self.progress.emit)


def get_model(parent, cfg: str) -> bool:
    """El modelo de caras listo; si hay que bajarlo, con una barra que se puede dejar de mirar. False = no se ha podido."""
    if SF.ready() or not SF.global_on():
        return SF.ready() and SF.global_on()
    dlg = QProgressDialog(SF.GET_TEXT, "", 0, 100, parent)
    dlg.setWindowTitle("Reconocer caras")
    dlg.setCancelButton(None)
    dlg.setWindowModality(Qt.WindowModal)
    th = ModelThread(cfg)
    th.progress.connect(lambda a, b: dlg.setValue(min(99, a * 100 // b) if b else 0))
    th.finished.connect(dlg.reset)
    th.start()
    dlg.exec()
    th.wait()
    return th.ok


class TextDialog(QDialog):
    """«Texto del permiso»: el de PhootFlow o el del club, una línea por punto."""

    def __init__(self, parent, doc: dict):
        super().__init__(parent)
        self.doc = doc
        self.setWindowTitle("Texto del permiso")
        self.setMinimumSize(600, 460)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        t = QLabel("Qué se acepta al firmar")
        t.setObjectName("h1")
        v.addWidget(t)
        self.state = VK.note("", "muted")
        v.addWidget(self.state)
        self.edit = QPlainTextEdit("\n".join(SM.face_text(doc)["terms"]))
        self.edit.textChanged.connect(self.check)
        v.addWidget(self.edit, 1)
        v.addWidget(VK.note("Una línea por punto. Puedes pegar aquí el texto de tu club: sale en la hoja para firmar y "
                            "en cada permiso, con su versión y su huella.", "faint"))
        self.why = VK.note("", "warn")
        v.addWidget(self.why)
        h = QHBoxLayout()
        self.b_own = VK.button("Volver al de PhootFlow", "ghost")
        self.b_own.clicked.connect(lambda: self.edit.setPlainText("\n".join(SM.FACE_TERMS)))
        h.addWidget(self.b_own)
        h.addStretch(1)
        no = VK.button("Cancelar", "ghost")
        no.clicked.connect(self.reject)
        self.b_save = VK.button("Guardar el texto", "primary")
        self.b_save.clicked.connect(self.accept)
        h.addWidget(no)
        h.addWidget(self.b_save)
        v.addLayout(h)
        self.check()

    def value(self) -> str | None:
        """El texto escrito, o None si es el de PhootFlow."""
        terms = SM._terms(self.edit.toPlainText())
        return None if SM.text_sha(terms) == SM.text_sha(SM.FACE_TERMS) else "\n".join(terms)

    def check(self) -> None:
        cur, terms = SM.face_text(self.doc), SM._terms(self.edit.toPlainText())
        own = self.value() is not None
        same = SM.text_sha(terms) == cur["sha"]
        self.state.setText((("Texto de tu club" if own else SM.FACE_NOTE)
                            + (f" Versión: {SM.text_mark(cur)}" if same and not own else
                               f" · {SM.text_mark(cur)}" if same else "")))
        n = sum(1 for a in self.doc["athletes"] if SM.face_auth_ok(self.doc, a)[0])
        self.why.setText("" if same or not n else
                         f"Hay {SM.count(n, 'permiso firmado', 'permisos firmados')} con el texto de ahora. Al cambiarlo constará que "
                         "firmaron otro texto.")
        self.why.setVisible(bool(self.why.text()))
        self.b_own.setEnabled(own)
        self.b_save.setEnabled(bool(terms) and not same)


# ------------------------------------------------------------------ recortes de cara (solo para enseñar)
_PREV: dict = {}


@T.picture
def _blank(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(QColor(T.SURFACE))
    return pm


def face_pixmap(event: dict, g: SG.Grouping, key: str, size: int = FACE_PX) -> QPixmap:
    """Recorte de la cara desde la vista previa de Events. Nada se guarda recortado."""
    sid, name = key.rsplit("#", 1)[0].split(SG.SEP, 1)
    s = next((x for x in event["sessions"] if x["id"] == sid), None)
    pm = _blank(size)
    if s is None:
        return pm
    ck = (sid, name)
    if ck not in _PREV:
        rows = SCL.analysis_rows(s)
        img = SCL.load_image(s, name, (rows.get(name) or {}).get("data") or {})
        _PREV.clear() if len(_PREV) > 64 else None
        _PREV[ck] = img
    img = _PREV[ck]
    if img is None:
        return pm
    h, w = img.shape[:2]
    x0, y0, x1, y1 = g.box(key)[:4]
    cx, cy, half = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h, max((x1 - x0) * w, (y1 - y0) * h) * 0.75
    a, b = int(max(0, cy - half)), int(min(h, cy + half))
    c, d = int(max(0, cx - half)), int(min(w, cx + half))
    crop = np.ascontiguousarray((np.clip(img[a:b, c:d], 0, 1) * 255).astype(np.uint8))
    if crop.size == 0:
        return pm
    q = QImage(crop.data, crop.shape[1], crop.shape[0], crop.strides[0], QImage.Format_RGB888).copy()
    return QPixmap.fromImage(q).scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)


class BuildThread(QThread):
    progress = Signal(int, int)
    label = Signal(str)

    def __init__(self, cfg, doc, event):
        super().__init__()
        self.cfg, self.doc, self.match = cfg, doc, event
        self.result: SG.Grouping | None = None
        self.error = ""
        self._cancel = False

    def run(self):
        try:
            if not SF.ready():
                self.label.emit(SF.GET_TEXT)
                if not SF.ensure(self.cfg, self.progress.emit):
                    raise RuntimeError(SF.NO_MODEL)
                self.label.emit("Buscando caras…")
            self.result = SG.build(self.cfg, self.doc, self.match, progress=self.progress.emit,
                                   cancelled=lambda: self._cancel)
        except (PermissionError, RuntimeError) as e:
            self.error = str(e)


# ------------------------------------------------------------------ agrupar
class GroupsPage(QWidget):
    """«Agrupar por caras» de un partido. `view` = `SportsView`."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.g: SG.Grouping | None = None
        self.match: dict | None = None
        self.props: dict = {}
        self.mode = "unnamed"
        self.named: dict = {}            # grupo -> nombre puesto (ya fuera del temporal)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.page = VK.Page("Agrupar por caras", "Sin foto de referencia: tú pones el nombre. No hace falta foto "
                                                 "de referencia.")
        v.addWidget(self.page)
        self.page.add(VK.note(P.NOTICE, "faint"))
        back = self.page.ghost("‹ Clasificar")
        back.clicked.connect(lambda: self.view.show_section("classify"))
        row = QHBoxLayout()
        self.c_event = QComboBox()
        self.c_event.setMinimumWidth(280)
        row.addWidget(self.c_event, 1)
        self.b_build = VK.button("Buscar las caras", "primary", "group")
        self.b_build.clicked.connect(lambda: self.build())
        row.addWidget(self.b_build)
        self.page.add(row)
        self.off = VK.note("", "warn")
        self.page.add(self.off)
        chips = QHBoxLayout()
        self.chips = {}
        for k, t in (("unnamed", "Sin nombre"), ("named", "Con nombre"), ("single", "Solo en una foto")):
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(lambda _c=False, key=k: self._mode(key))
            chips.addWidget(b)
            self.chips[k] = b
        self.chips["unnamed"].setChecked(True)
        chips.addStretch(1)
        self.page.add(chips)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(12)
        self.page.add(self.grid_host)
        foot = VK.Card()
        h = QHBoxLayout()
        h.addWidget(VK.note("Al terminar se borran las caras de los grupos. Quedan los nombres que has puesto en "
                            "las fotos. Los grupos sin nombre desaparecen.", "muted"), 1)
        self.b_finish = VK.button("Terminar", "primary")
        self.b_finish.clicked.connect(self.finish)
        h.addWidget(self.b_finish)
        foot.add(h)
        self.foot = foot
        self.page.add(foot)

    def refresh(self) -> None:
        d = self.view.doc
        self.c_event.clear()
        for e in (d["events"] if d else []):
            if e["sessions"]:
                self.c_event.addItem(f"{e['date']} · {SM.event_title(d, e)}".strip(" ·"), e["id"])
        on = SF.global_on()
        self.off.setText("" if on else OFF_TEXT)
        self.off.setVisible(not on)
        self.b_build.setEnabled(on and self.c_event.count() > 0)
        self.draw()

    def build(self, wait: bool = False) -> None:
        """Busca y agrupa las caras del partido elegido (en un hilo). Apagado: no se calcula nada."""
        d = self.view.doc
        eid = self.c_event.currentData()
        e = SM.item(d, "events", eid) if d and eid else None
        if e is None:
            return
        if not SF.global_on():
            self.view._info(OFF_TEXT)
            return
        self.finish(ask=False)
        dlg = QProgressDialog("Buscando caras…", "Cancelar", 0, 0, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(400)
        th = BuildThread(self.view.cfg, d, e)
        th.progress.connect(lambda a, b: (dlg.setMaximum(b), dlg.setValue(a)))
        th.label.connect(dlg.setLabelText)
        dlg.canceled.connect(lambda: setattr(th, "_cancel", True))
        self._th = th

        def done():
            dlg.close()
            if th.error:
                self.view._info(th.error)
                return
            self.set_grouping(e, th.result)
            self.view._changed("Agrupar por caras")
        th.finished.connect(done)
        th.start()
        if wait:
            th.wait()
            th.finished.disconnect()
            done()

    def set_grouping(self, event: dict, g: SG.Grouping | None) -> None:
        self.match, self.g, self.named = event, g, {}
        self.props = SG.propose_names(self.view.cfg, self.view.doc, event, g) if g else {}
        self.draw()

    def _mode(self, key: str) -> None:
        self.mode = key
        self.draw()

    def groups(self) -> list[str]:
        if self.g is None:
            return []
        out = self.g.groups()
        if self.mode == "single":
            return [p for p in out if len(self.g.photos(p)) == 1]
        return [p for p in out if len(self.g.photos(p)) > 1] if self.mode == "unnamed" else []

    def draw(self) -> None:
        VK.clear_layout(self.grid)
        g = self.g
        n_unnamed = len([p for p in (g.groups() if g else []) if len(g.photos(p)) > 1])
        n_single = len([p for p in (g.groups() if g else []) if len(g.photos(p)) == 1])
        self.chips["unnamed"].setText(f"Sin nombre  {n_unnamed}")
        self.chips["named"].setText(f"Con nombre  {len(self.named)}")
        self.chips["single"].setText(f"Solo en una foto  {n_single}")
        self.foot.setVisible(g is not None)
        if self.match:
            self.page.set_title("Agrupar por caras", SM.event_title(self.view.doc, self.match))
        if g is None:
            self.grid.addWidget(VK.note("Elige un partido y pulsa «Buscar las caras». Se agrupan las caras de sus "
                                        "fotos; tú dices quién es cada grupo.", "empty"), 0, 0)
            return
        if self.mode == "named":
            for i, (pid, name) in enumerate(self.named.items()):
                self.grid.addWidget(VK.note(f"✓ {name}", "muted"), i // 3, i % 3)
            return
        for i, pid in enumerate(self.groups()):
            self.grid.addWidget(self._card(pid), i // 3, i % 3)

    def _card(self, pid: str) -> QWidget:
        g = self.g
        c = VK.Card()
        faces = g.faces(pid)
        row = QHBoxLayout()
        big = QLabel()
        big.setPixmap(face_pixmap(self.match, g, faces[0], 110))
        row.addWidget(big)
        small = QGridLayout()
        small.setSpacing(4)
        for j, k in enumerate(faces[1:7]):
            lab = QLabel()
            lab.setPixmap(face_pixmap(self.match, g, k, 50))
            small.addWidget(lab, j // 3, j % 3)
        row.addLayout(small)
        row.addStretch(1)
        c.add(row)
        prop = self.props.get(pid)
        head = QHBoxLayout()
        t = QLabel(f"¿{prop[0]['name']}?" if prop else "Sin nombre")
        t.setObjectName("cardTitle")
        head.addWidget(t)
        head.addStretch(1)
        head.addWidget(VK.note(f"{len(g.photos(pid))} fotos", "faint"))
        c.add(head)
        if prop:
            c.add(VK.note(prop[2], "warn"))
            h = QHBoxLayout()
            first = prop[0]["name"].split()[0]
            yes = VK.button(f"Sí, es {first}", "primary")
            yes.clicked.connect(lambda: self.name(pid, prop[0]["id"]))
            no = VK.button("No", "ghost")
            no.clicked.connect(lambda: self.say_no(pid, prop[0]["id"]))
            h.addWidget(yes, 1)
            h.addWidget(no, 1)
            c.add(h)
        else:
            c.add(VK.note("Mira sus fotos y dile quién es", "muted"))
            b = VK.button("Poner nombre…", "ghost")
            b.clicked.connect(lambda: self.view.open_group(pid))
            c.add(b)
        return c

    # ---- decisiones
    def say_no(self, pid: str, aid: str) -> None:
        self.g.not_this(pid, aid)
        SG.save(self.view.cfg, self.g)
        self.props.pop(pid, None)
        self.draw()

    def name(self, pid: str, aid: str = "", new_name: str = "") -> dict:
        r = SG.name_group(self.view.cfg, self.view.doc, self.match, self.g, pid, athlete_id=aid, new_name=new_name)
        self.named[pid] = f"{r['athlete']['name']} · {r['photos']} fotos" + \
            (f" · {r['refs']} referencias" if r["refs"] else "")
        self.props.pop(pid, None)
        self.view._changed("Poner nombre a un grupo")
        self.draw()
        return r

    def finish(self, ask: bool = True) -> None:
        """«Terminar»: las caras de todos los grupos, fuera (memoria y temporal)."""
        if self.g is not None:
            SG.finish(self.view.cfg, self.g.club, self.g.event)
            SM.log(self.view.doc, "caras", "Agrupar por caras: terminado, caras borradas")
            self.view._changed("Terminar de agrupar")
        self.g, self.props, self.named = None, {}, {}
        _PREV.clear()
        self.draw()


    def drop(self) -> None:
        """Se ha marcado «No reconocer» o apagado el club: los grupos a medias fuera, de la memoria y del disco."""
        SF.forget_groups(self.view.cfg, self.view.doc["id"])
        self.g, self.props = None, {}
        _PREV.clear()
        self.draw()


class GroupPage(QWidget):
    """Un grupo: «Grupo de N fotos · quita con × las que no sean de esta persona» y «¿Quién es?»."""

    def __init__(self, view, groups: GroupsPage):
        super().__init__()
        self.view, self.gp, self.pid = view, groups, ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.page = VK.Page("Grupo", "Quita con × las que no sean de esta persona.")
        v.addWidget(self.page)
        back = self.page.ghost("‹ Volver a los grupos")
        back.clicked.connect(lambda: self.view.frame.go("groups"))
        row = QHBoxLayout()
        self.faces_host = QWidget()
        self.fgrid = QGridLayout(self.faces_host)
        self.fgrid.setSpacing(8)
        row.addWidget(self.faces_host, 3, Qt.AlignTop)
        side = QVBoxLayout()
        t = QLabel("¿Quién es?")
        t.setObjectName("h1")
        side.addWidget(t)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Nombre o dorsal")
        self.q.textChanged.connect(lambda _t: self.fill())
        side.addWidget(self.q)
        self.list = QListWidget()
        self.list.setMinimumHeight(180)
        self.list.currentItemChanged.connect(lambda *_: self._picked())
        side.addWidget(self.list)
        self.info = VK.Card()
        self.info_title = QLabel()
        self.info_title.setObjectName("cardTitle")
        self.info_text = VK.note("", "muted")
        self.info.add(self.info_title)
        self.info.add(self.info_text)
        side.addWidget(self.info)
        self.b_is = VK.button("Es…", "primary")
        self.b_is.clicked.connect(self.confirm)
        side.addWidget(self.b_is)
        h = QHBoxLayout()
        b = VK.button("No es del club", "ghost")
        b.clicked.connect(self.not_club)
        h.addWidget(b)
        b = VK.button("Unir con otro…", "ghost")
        b.clicked.connect(self.merge)
        h.addWidget(b)
        side.addLayout(h)
        b = VK.button("Escribir un nombre nuevo…", "flat")
        b.clicked.connect(self.new_name)
        side.addWidget(b)
        side.addStretch(1)
        row.addLayout(side, 2)
        self.page.add(row)
        rules = VK.Card("Qué se recuerda al poner un nombre")
        h = QHBoxLayout()
        for title, text in (("Le pones nombre", "El nombre, en estas fotos. Y sus mejores caras, cifradas, para proponerle "
                                                "en otros partidos hasta que acabe la temporada."),
                            ("Marcado «No reconocer»", "Solo el nombre, en estas fotos. Su cara se borra al terminar."),
                            ("No es del club", "Nada. El grupo se quita y su cara se borra.")):
            c = VK.Card(title)
            c.add(VK.note(text, "muted"))
            h.addWidget(c, 1)
        rules.add(h)
        self.page.add(rules)

    def show_group(self, pid: str) -> None:
        self.pid = pid
        g = self.gp.g
        VK.clear_layout(self.fgrid)
        keys = g.faces(pid)
        self.page.set_title(f"Grupo de {len(g.photos(pid))} fotos",
                            "Quita con × las que no sean de esta persona.")
        for i, k in enumerate(keys):
            w = QFrame()
            w.setFixedSize(112, 112)
            lab = QLabel(w)
            lab.setGeometry(0, 0, 112, 112)
            lab.setPixmap(face_pixmap(self.gp.match, g, k, 112))
            x = QToolButton(w)
            x.setObjectName("reject")
            x.setIcon(I.icon("x", 12))
            x.setToolTip("No es esta persona: fuera del grupo")
            x.setGeometry(86, 4, 22, 22)
            x.clicked.connect(lambda _c=False, key=k: self.remove(key))
            self.fgrid.addWidget(w, i // 5, i % 5)
        self.fgrid.setColumnStretch(5, 1)
        self.q.clear()
        self.fill()

    def fill(self) -> None:
        d, g = self.view.doc, self.gp.g
        self.list.clear()
        if g is None or not self.pid:
            return
        hints = {a["id"]: (n, why) for a, n, why in SG.hints(d, self.gp.match, g, self.pid)}
        team_ids = set(self.gp.match["teams"])
        rej = set(g.people.rejected.get(self.pid, []))
        rows = [a for a in SM.find_athletes(d, self.q.text()) if a["active"] and a["id"] not in rej]
        rows.sort(key=lambda a: (a["id"] not in hints, not set(a["teams"]) & team_ids, a["name"]))
        for a in rows:
            extra = f" · {hints[a['id']][1]} en {hints[a['id']][0]}" if a["id"] in hints else ""
            it = QListWidgetItem(f"{a['number'] or '·'}  {a['name']}{extra}")
            it.setData(Qt.UserRole, a["id"])
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        self._picked()

    def _picked(self) -> None:
        it = self.list.currentItem()
        d = self.view.doc
        a = SM.item(d, "athletes", it.data(Qt.UserRole)) if it else None
        self.b_is.setEnabled(a is not None)
        if a is None:
            self.info.setVisible(False)
            return
        self.info.setVisible(True)
        n = len(self.gp.g.photos(self.pid))
        first = a["name"].split()[0]
        self.b_is.setText(f"Es {a['name']} · {n} fotos")
        if SM.can_recognize(d, a)[0] and SF.active(d):
            self.info_title.setText(f"Se recordará a {first}")
            self.info_text.setText(f"Su nombre se pone en estas {n} fotos y sus mejores caras se guardan, cifradas, "
                                   "para proponerlo en otros partidos.")
        else:
            self.info_title.setText(f"{first} está marcado «No reconocer»" if SF.active(d) else
                                    "Este club tiene las caras apagadas")
            self.info_text.setText(f"Su nombre se pone en estas {n} fotos y nada más. En el próximo partido no se "
                                   "le reconocerá.")

    def remove(self, key: str) -> None:
        self.gp.g.remove_face(key)
        SG.save(self.view.cfg, self.gp.g)
        if self.gp.g.faces(self.pid):
            self.show_group(self.pid)
        else:
            self.back()

    def confirm(self) -> None:
        it = self.list.currentItem()
        if it:
            self.gp.name(self.pid, it.data(Qt.UserRole))
            self.back()

    def new_name(self) -> None:
        name, ok = QInputDialog.getText(self, "Nombre nuevo", "Nombre y apellidos:")
        if ok and name.strip():
            self.gp.name(self.pid, new_name=name.strip())
            self.back()

    def not_club(self) -> None:
        SG.not_in_club(self.view.cfg, self.gp.g, self.pid)
        self.back()

    def merge(self) -> None:
        g = self.gp.g
        others = [p for p in g.groups() if p != self.pid]
        if not others:
            return
        labels = [f"Grupo de {len(g.photos(p))} fotos ({p})" for p in others]
        lab, ok = QInputDialog.getItem(self, "Unir con otro", "Es la misma persona que:", labels, 0, False)
        if ok and lab in labels:
            g.merge(self.pid, others[labels.index(lab)])
            SG.save(self.view.cfg, g)
            self.show_group(self.pid)

    def back(self) -> None:
        self.gp.draw()
        self.view.frame.go("groups")


# ------------------------------------------------------------------ permiso
class PermitDialog(QDialog):
    """«Permiso de caras» de una persona. Si falta algo, dice qué y no deja guardar."""

    def __init__(self, parent, doc: dict, a: dict):
        super().__init__(parent)
        self.doc, self.a = doc, a
        self.setWindowTitle("Permiso de caras")
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        t = QLabel(f"Permiso de caras · {a['name']}" + (" · MENOR" if a["minor"] else ""))
        t.setObjectName("h1")
        v.addWidget(t)
        if a["minor"]:
            c = VK.Card(f"Es menor de edad: firma quien tenga su tutela")
            c.add(VK.note(f"No vale la firma de {a['name'].split()[0]}.", "muted"))
            v.addWidget(c)
        f = QFormLayout()
        self.e_by = QLineEdit(a["face_auth"]["by"])
        f.addRow("Quién firma", self.e_by)
        self.c_rel = QComboBox()
        for k, txt in SM.RELATIONS.items():
            if not (a["minor"] and k == "self"):
                self.c_rel.addItem(txt, k)
        self.c_rel.setCurrentIndex(max(0, self.c_rel.findData(a["face_auth"]["relation"])))
        f.addRow(f"Qué es de {a['name'].split()[0]}", self.c_rel)
        self.e_date = QDateEdit(QDate.currentDate())
        self.e_date.setMaximumDate(QDate.currentDate())
        self.e_date.setCalendarPopup(True)
        self.e_date.setDisplayFormat("dd/MM/yyyy")
        f.addRow("Fecha", self.e_date)
        v.addLayout(f)
        now = SM.face_text(doc)
        terms = VK.Card("Qué se acepta")
        box = QScrollArea()                 # el texto del club puede ser largo
        box.setWidgetResizable(True)
        box.setFrameShape(QFrame.NoFrame)
        lab = VK.note("\n".join("•  " + x for x in now["terms"]), "muted")
        lab.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        box.setWidget(lab)
        box.setMinimumHeight(170)
        terms.add(box)
        if not now["own"]:
            terms.add(VK.note(SM.FACE_NOTE, "muted"))
        terms.add(VK.note(f"Versión del texto: {SM.text_mark(now)}. Tiene que ser la misma que pone en el papel.",
                          "faint"))
        v.addWidget(terms)
        self.c_paper = QCheckBox("Lo ha firmado y tengo el papel")
        v.addWidget(self.c_paper)
        self.problems = VK.note("", "warn")
        v.addWidget(self.problems)
        h = QHBoxLayout()
        b = VK.button("Imprimir para firmar…", "ghost")
        b.clicked.connect(lambda: print_form(self, doc, [a]))
        h.addWidget(b)
        h.addStretch(1)
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.reject)
        self.b_save = VK.button("Guardar permiso", "primary")
        self.b_save.clicked.connect(self.save)
        h.addWidget(cancel)
        h.addWidget(self.b_save)
        v.addLayout(h)
        for w in (self.e_by.textChanged, self.c_rel.currentIndexChanged, self.e_date.dateChanged,
                  self.c_paper.toggled):
            w.connect(lambda *_: self.check())
        self.check()

    def values(self) -> tuple:
        return (self.e_by.text().strip(), self.e_date.date().toString("yyyy-MM-dd"), self.c_rel.currentData(),
                self.c_paper.isChecked())

    def check(self) -> list:
        by, date, rel, paper = self.values()
        probs = SM.grant_problems(self.doc, self.a, by, date, rel, paper)
        self.problems.setText("Si falta algo, no deja guardar. " + " ".join(probs) if probs else "")
        self.problems.setVisible(bool(probs))
        self.b_save.setEnabled(not probs)
        return probs

    def save(self) -> None:
        if self.check():
            return
        by, date, rel, paper = self.values()
        SM.grant_faces(self.doc, self.a["id"], by, date, relation=rel, paper=paper)
        self.accept()


def print_form(parent, doc: dict, athletes: list, path: str = "") -> str:
    """«Imprimir para firmar…»: PDF con una hoja por persona."""
    import sports.face_form as FF
    if not path:
        path, _f = QFileDialog.getSaveFileName(parent, "Imprimir para firmar", f"Permiso de caras · {doc['name']}.pdf",
                                               "PDF (*.pdf)")
    if not path:
        return ""
    FF.export(doc, athletes, path)
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if parent is not None and not os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    return path


def signed_text(doc: dict, a: dict) -> str:
    """«Ver lo firmado»: quién, qué es, cuándo y qué versión del texto (no hay papel escaneado)."""
    s = SM.signed(doc, a)
    if not s["granted"]:
        return f"{a['name']} no tiene permiso de caras apuntado."
    lines = [f"Firma: {s['by']}" + (f" ({s['relation'].lower()})" if s["relation"] else ""),
             f"Fecha: {s['date']}", f"Temporada: {s['season'] or '—'}",
             f"Versión del texto: {s['text']}" + (f" · huella {s['sha'][:12]}" if s["sha"] else "") + ("" if s["current_text"] else " (el texto ha cambiado desde entonces)"),
             "Tengo el papel firmado: " + ("sí" if s["paper"] else "no consta")]
    if s["revoked"]:
        lines.append(f"Retirada el {s['revoked']}.")
    if s["terms"]:
        lines += ["", "Qué aceptó:"] + [f"•  {t}" for t in s["terms"]]
    lines += ["", "PhootFlow no guarda copia escaneada del papel."]
    return "\n".join(lines)


# ------------------------------------------------------------------ referencias
class RefsDialog(QDialog):
    """Sus fotos de referencia (1 a 5; se guarda un vector cifrado, nunca la foto), «No reconocer» y su permiso."""

    def __init__(self, view, a: dict):
        super().__init__(view)
        self.view, self.a = view, a
        self.setWindowTitle(f"Fotos de referencia · {a['name']}")
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        t = QLabel(a["name"] + (" · MENOR" if a["minor"] else ""))
        t.setObjectName("h1")
        v.addWidget(t)
        self.perm = VK.Card()
        self.perm_title = QLabel()
        self.perm_title.setObjectName("cardTitle")
        self.perm_text = VK.note("", "muted")
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(self.perm_title)
        col.addWidget(self.perm_text)
        h.addLayout(col, 1)
        self.b_seen = VK.button("Ver lo firmado", "ghost")
        self.b_seen.clicked.connect(lambda: self.view._info(signed_text(self.view.doc, self.a)))
        self.b_perm = VK.button("Retirar permiso…", "ghost")
        self.b_perm.clicked.connect(self.toggle_permit)
        self.b_no = VK.button("No reconocer", "ghost")
        self.b_no.clicked.connect(self.toggle_no)
        h.addWidget(self.b_seen)
        h.addWidget(self.b_perm)
        h.addWidget(self.b_no)
        self.perm.add(h)
        v.addWidget(self.perm)
        self.refs = VK.Card("Fotos de referencia")
        h = QHBoxLayout()
        self.slots = []
        for i in range(SF.MAX_REFS):
            lab = QLabel()
            lab.setFixedSize(84, 84)
            lab.setAlignment(Qt.AlignCenter)
            lab.setFrameShape(QFrame.StyledPanel)
            h.addWidget(lab)
            self.slots.append(lab)
        h.addStretch(1)
        self.refs.add(h)
        h = QHBoxLayout()
        self.b_add = VK.button("Añadir fotos…", "ghost")
        self.b_add.clicked.connect(lambda: self.add_photos())
        self.b_clear = VK.button("Quitar todas", "ghost")
        self.b_clear.clicked.connect(self.clear)
        h.addStretch(1)
        h.addWidget(self.b_clear)
        h.addWidget(self.b_add)
        self.refs.add(h)
        self.refs.add(VK.note("De cada foto se guardan solo unos números que describen la cara, cifrados y en este "
                              "ordenador. La foto no se guarda, por eso aquí no se ve.", "muted"))
        self.why = VK.note("", "warn")
        self.refs.add(self.why)
        v.addWidget(self.refs)
        self.refresh()

    def refresh(self) -> None:
        d, a = self.view.doc, self.a
        ok, why = SM.face_auth_ok(d, a)
        f = a["face_auth"]
        can, no = SM.can_recognize(d, a)
        self.perm_title.setText("Se le reconoce por la cara" if can else no.rstrip("."))
        rel = SM.RELATIONS.get(f["relation"], "")
        self.perm_text.setText((f"Permiso apuntado: firma {rel.lower() + ', ' if rel and f['relation'] != 'self' else ''}{f['by']} · "
                                f"{f['date']}") if ok else
                               f"Permiso apuntado, pero no está al día. {why}" if f["granted"] else
                               "Sin permiso apuntado. Apuntarlo es opcional.")
        self.b_perm.setText("Retirar permiso…" if ok else "Apuntar permiso…")
        self.b_no.setText("Volver a reconocer" if a["id"] in d["privacy"]["no_faces"] else "No reconocer")
        self.b_no.setEnabled(a["active"])
        self.b_seen.setEnabled(f["granted"])
        n = SF.ref_count(self.view.cfg, d, a["id"])
        self.refs.title.setText(f"Fotos de referencia · {n} de {SF.MAX_REFS}")
        for i, lab in enumerate(self.slots):
            lab.setText("✓\nReferencia " + str(i + 1) if i < n else "Libre")
        can = can and SF.active(d)
        self.b_add.setEnabled(can and n < SF.MAX_REFS)
        self.b_clear.setEnabled(n > 0)
        if not can:
            self.why.setText(no or "Para añadir fotos, el reconocimiento de caras tiene que estar encendido en el club y en "
                                   "Ajustes › Privacidad.")
        self.why.setVisible(not can or bool(self.why.text()))

    def add_photos(self, paths: list | None = None, describer=None) -> list:
        if paths is None:
            paths, _f = QFileDialog.getOpenFileNames(self, "Fotos de referencia", "", "Imágenes (*.jpg *.jpeg *.png)")
        if paths and describer is None and SF.active(self.view.doc) and not get_model(self, self.view.cfg):
            self.why.setText(SF.NO_MODEL)
            self.why.setVisible(True)
            return []
        out = []
        for p in paths:
            r = SF.add_reference(self.view.cfg, self.view.doc, self.a["id"], p,
                                 describer=describer or SF.describe)
            if not r.ok and r.faces:
                i, ok = QInputDialog.getInt(self, "Varias caras", f"{r.why}\nCuál es (1 a {len(r.faces)}):", 1, 1,
                                            len(r.faces))
                if ok:
                    r = SF.add_reference(self.view.cfg, self.view.doc, self.a["id"], p, pick=i - 1,
                                         describer=describer or SF.describe)
            out.append(r)
        bad = [f"{os.path.basename(p)}: {r.why}" for p, r in zip(paths, out) if not r.ok]
        self.why.setText("\n".join(bad))
        self.view._changed("Fotos de referencia")
        self.refresh()
        return out

    def clear(self) -> None:
        SF.remove_reference(self.view.cfg, self.view.doc, self.a["id"])
        self.view._changed("Quitar las referencias")
        self.refresh()

    def toggle_permit(self) -> None:
        self.view.permit(self.a)
        self.why.setText("")
        self.refresh()

    def toggle_no(self) -> None:
        self.view.toggle_no_faces(self.a)
        self.why.setText("")
        self.refresh()


# ------------------------------------------------------------------ Privacidad
PERMIT_COLS = ("Deportista", "Por la cara", "Referencias", "Permiso (opcional)", "")


class PermitsCard(QWidget):
    """A quién se reconoce por la cara y a quién no. El permiso firmado se puede apuntar, pero no hace falta."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.mode = "all"
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        self.title = QLabel("Deportistas")
        self.title.setObjectName("cardTitle")
        h.addWidget(self.title)
        h.addStretch(1)
        self.chips = {}
        for k, t in (("all", "Todos"), ("off", "No reconocer")):
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(lambda _c=False, key=k: (setattr(self, "mode", key), self.refresh()))
            h.addWidget(b)
            self.chips[k] = b
        self.chips["all"].setChecked(True)
        b = VK.button("Texto del permiso…", "ghost")
        b.clicked.connect(lambda: self.view.edit_face_text())
        h.addWidget(b)
        b = self.b_print = VK.button("Imprimir para firmar…", "ghost")
        b.clicked.connect(lambda: print_form(self, self.view.doc, self.missing()) if self.missing() else None)
        h.addWidget(b)
        v.addLayout(h)
        self.t = QTableWidget(0, len(PERMIT_COLS))
        self.t.setHorizontalHeaderLabels(PERMIT_COLS)
        self.t.verticalHeader().setVisible(False)
        self.t.verticalHeader().setDefaultSectionSize(40)
        self.t.setEditTriggers(QTableWidget.NoEditTriggers)
        self.t.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)         # el botón de cada fila, siempre entero
        self.t.setColumnWidth(0, 180)
        self.t.setColumnWidth(1, 120)
        self.t.setColumnWidth(2, 185)
        self.t.setColumnWidth(4, 150)
        self.t.setMinimumHeight(220)
        self.t.cellDoubleClicked.connect(lambda r, _c: self.view.open_refs(self.rows[r]))
        v.addWidget(self.t)
        v.addWidget(VK.note("Doble clic en una persona: sus fotos de referencia y su permiso. «No reconocer» borra lo que "
                            "haya de su cara y no se le vuelve a proponer. Los datos de caras van cifrados y se borran "
                            "solos al acabar la temporada, al dar de baja a la persona o quitar su ficha, y al apagar o "
                            "borrar el club. No van en la copia del club para otro PC ni suben a la nube.", "faint"))
        self.rows: list = []

    def missing(self) -> list:
        """Los que no tienen el permiso al día (para imprimir sus hojas)."""
        d = self.view.doc
        return [a for a in d["athletes"] if a["active"] and not SM.face_auth_ok(d, a)[0]] if d else []

    def refresh(self) -> None:
        d = self.view.doc
        self.rows = [a for a in (d["athletes"] if d else []) if a["active"]]
        off = [a for a in self.rows if not SM.can_recognize(d, a)[0]]
        self.title.setText(f"Deportistas · {len(self.rows)}")
        self.chips["off"].setText(f"No reconocer  {len(off)}")
        self.b_print.setEnabled(bool(self.missing()))
        self.b_print.setToolTip("Una hoja por cada persona sin el permiso apuntado" if self.b_print.isEnabled() else
                                "Todos tienen ya su permiso apuntado" if self.rows else "Todavía no hay deportistas")
        if self.mode == "off":
            self.rows = off
        self.t.setRowCount(0)                     # fuera los botones de antes
        self.t.setRowCount(len(self.rows))
        for r, a in enumerate(self.rows):
            can = SM.can_recognize(d, a)[0]
            ok, f = SM.face_auth_ok(d, a)[0], a["face_auth"]
            rel = SM.RELATIONS.get(f["relation"], "")
            firma = (f"{rel + ', ' if rel and f['relation'] != 'self' else 'Firma '}{f['by']} · {f['date']}" if ok
                     else f"Retirado · {f['revoked']}" if f["revoked"] else
                     "No está al día" if f["granted"] else "Sin apuntar")
            n = SF.ref_count(self.view.cfg, d, a["id"]) if can else 0
            refs = "—" if not can else "Sin fotos de referencia" if not n else \
                "1 referencia" if n == 1 else f"{n} referencias"
            for c, txt in enumerate((f"{a['number'] or '·'}  {a['name']}" + (" · menor" if a["minor"] else ""),
                                     "Se le reconoce" if can else "No reconocer", refs, firma)):
                it = QTableWidgetItem(txt)
                if c == 1:
                    it.setForeground(QColor(T.OK if can else T.WARN))
                self.t.setItem(r, c, it)
            b = VK.button("No reconocer" if can else "Volver a reconocer", "small")
            b.clicked.connect(lambda _c=False, x=a: self.view.toggle_no_faces(x))
            self.t.setCellWidget(r, 4, b)
