"""«Cliente» en TATTOO STUDIO (D-533, lámina aprobada): su cuerpo con lo propuesto, lo hecho y lo que ya tenía.

Aquí solo hay ventana: todo se guarda en `tattoo.clients`, cifrado y en este equipo. Quién es sale de LIBRARY. Los dibujos se pintan desde la
memoria: ninguno pasa por un archivo temporal ni por las miniaturas. El cuerpo se enseña siempre con su ropa interior.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import re

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import theme as T
import workspaces.view_kit as VK
from body3d import figure as F
from tattoo import clients as CL
from tattoo import live3d as L3
from tattoo import model as TM
from tattoo import placement as PL
from tattoo import stage as S
from tattoo import store as TS
from tattoo.canvas3d import TattooCanvas
from tattoo.fit_ui import line
from textos import claro

TITLE = "TATTOO STUDIO"
COLORS = {"proposed": "DANGER_TEXT", "done": "OK", "had": "TECH"}
PAIRED = ("arm", "forearm", "shoulder", "hand", "leg", "thigh", "calf", "foot", "chest", "ribs")
SHE = ("hand", "leg", "calf")                # «la mano izquierda»
MONTHS = "Escribe el día así: 29/12/2026."
SIDE_W = 286


# ------------------------------------------------------------------ palabras
def name_of(cfg: str, cid: str) -> str:
    return next((x["name"] for x in CL.listing(cfg) if x["id"] == cid), "Cliente")


def zone_text(zone: str, side: str = "") -> str:
    n = TM.ZONES.get(zone, "")
    if not zone or not side:
        return n if zone else "Sin zona"
    return f"{n}, lado {CL.SIDES[side]}" if zone == "ribs" else f"{n} {CL.SIDES[side][:-1] + 'a' if zone in SHE else CL.SIDES[side]}"


def day(text: str, exact: bool = True) -> str:
    """«29/12/2026» → «2026-12-29». Sin `exact` valen también «12/2026», «2018» y «Hacia 2018»."""
    t = re.sub(r"(?i)^\s*hacia\s+", "", text).strip()
    m = re.fullmatch(r"(?:(?:(\d{1,2})[/.-])?(\d{1,2})[/.-])?(\d{4})", t)
    if not t and not exact:
        return ""
    if m is None or exact and not m[1]:
        raise CL.ClientError(MONTHS if exact else "Escribe el año, como 2018, o el día, como 03/06/2018.")
    return "-".join([m[3], *(x.zfill(2) for x in (m[2], m[1]) if x)])


def said(iso: str, about: bool = False) -> str:
    if not iso:
        return "Sin fecha"
    t = "/".join(reversed(iso[:10].split("-")))
    return f"Hacia {t}" if about and len(iso) == 4 else t


def size_text(s) -> str:
    return f"{s[0]:.0f} × {s[1]:.0f} mm" if s else "sin medida"


def chip(state: str) -> QLabel:
    lab = QLabel(("✓ " if state == "done" else "") + CL.STATES[state])
    c = getattr(T, COLORS[state])
    lab.setStyleSheet(f"color: {c}; background: {VK.mix(c, T.SURFACE, 0.18)}; border-radius: 3px; padding: 2px 8px;")
    return lab


def red(text: str):
    b = VK.button(text, "ghost")
    b.setStyleSheet(f"QPushButton {{ color: {T.DANGER_TEXT}; border-color: {T.DANGER_TEXT}; }} QPushButton:disabled {{ color: {T.FAINT}; border-color: {T.LINE}; }}")
    return b


def _warn(parent, text: str) -> None:
    QMessageBox.warning(parent, TITLE, text)


def zones_box(zone: str, side: str) -> QComboBox:
    b = QComboBox()
    b.setAccessibleName("Zona")
    for z in TM.ZONES:
        for s in ("L", "R") if z in PAIRED else ("",):
            b.addItem(zone_text(z, s), (z, s))
    at = [i for i in range(b.count()) if b.itemData(i)[0] == zone]
    b.setCurrentIndex(next((i for i in at if b.itemData(i)[1] == side), at[0] if at else 0))
    return b


# ------------------------------------------------------------------ quién es, y su permiso
class PickDialog(QDialog):
    """Un cliente de LIBRARY. Si aún no tiene ficha de piel, su permiso."""

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        self.cfg, self.cid = cfg, ""
        self.setWindowTitle("Elegir cliente")
        self.setMinimumSize(520, 520)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Buscar o escribir un cliente nuevo")
        self.find.setAccessibleName("Buscar cliente")
        self.find.textChanged.connect(self._fill)
        v.addWidget(self.find)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.setAccessibleName("Clientes de Library")
        self.list.currentItemChanged.connect(lambda *_: self._sync())
        self.list.itemDoubleClicked.connect(lambda _: self.ok.isEnabled() and self._take())
        v.addWidget(self.list, 1)
        self.b_new = VK.button("Añadir a Library", "ghost", "plus")
        self.b_new.clicked.connect(self._new)
        v.addWidget(self.b_new, 0, Qt.AlignLeft)
        self.perm = VK.Card("Su permiso")
        self.who = QLineEdit()
        self.who.setPlaceholderText("Nombre de quien lo da")
        self.who.setAccessibleName("Quién da el permiso")
        self.adult = QCheckBox("Es mayor de edad y lo he comprobado")
        self.agrees = QCheckBox("Me permite guardar su cuerpo y sus tatuajes en este equipo")
        for w in (self.who, self.adult, self.agrees):
            self.perm.add(w)
        self.perm.add(VK.note("Se guarda cifrado, solo en este equipo. No sube a la nube, no se comparte y no se envía a ninguna IA. "
                              "Puede retirarlo cuando quiera: se borra todo lo suyo.", "muted"))
        for w in (self.adult, self.agrees):
            w.toggled.connect(self._sync)
        self.who.textChanged.connect(self._sync)
        v.addWidget(self.perm)
        self.say = VK.note("", "warn")
        v.addWidget(self.say)
        h = QHBoxLayout()
        h.addStretch(1)
        no, self.ok = VK.button("Cancelar", "ghost"), VK.button("Elegir", "primary")
        no.clicked.connect(self.reject)
        self.ok.clicked.connect(self._take)
        h.addWidget(no)
        h.addWidget(self.ok)
        v.addLayout(h)
        self._read()

    def _read(self, ref: str = "") -> None:
        from library.catalog import Catalog
        cat = Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            self.people = [e for e in cat.entities("client") if e["ref"].startswith("lib:")]
        finally:
            cat.close()
        self.sheets = {x["client"]: x["id"] for x in CL.listing(self.cfg) if "client" in x}
        self._fill(ref=ref)

    def _fill(self, _t: str = "", ref: str = "") -> None:
        from library.catalog import norm
        words = norm(self.find.text()).split()
        self.list.clear()
        for e in self.people:
            if not ref and not all(w in norm(e["name"]) for w in words):
                continue
            it = QListWidgetItem(e["name"] + ("  ·  ya tiene su ficha de piel" if e["ref"] in self.sheets else ""))
            it.setData(Qt.UserRole, e["ref"])
            self.list.addItem(it)
            if e["ref"] == ref:
                self.list.setCurrentItem(it)
        t = " ".join(self.find.text().split())
        self.b_new.setText(f"Añadir «{t}» a Library" if t else "Añadir a Library")
        self.b_new.setEnabled(bool(t) and not any(norm(e["name"]) == norm(t) for e in self.people))
        self._sync()

    def _new(self) -> None:
        from library.catalog import Catalog, CatalogError
        cat = Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            ref = cat.create_entity("client", " ".join(self.find.text().split()))["ref"]
        except CatalogError as e:
            self._tell(str(e))
            return
        finally:
            cat.close()
        self.find.blockSignals(True)
        self.find.clear()
        self.find.blockSignals(False)
        self._read(ref)

    def _tell(self, text: str) -> None:
        self.say.setText(text)
        self.say.setVisible(bool(text))

    def _sync(self) -> None:
        it = self.list.currentItem()
        ref = it.data(Qt.UserRole) if it else ""
        e = next((x for x in self.people if x["ref"] == ref), None)
        minor = bool(e and (e.get("data") or {}).get("minor"))
        has = ref in self.sheets
        self.perm.setVisible(bool(ref) and not has and not minor)
        self.ok.setEnabled(bool(ref) and (has or not minor and self.adult.isChecked() and self.agrees.isChecked() and bool(self.who.text().strip())))
        self._tell("Este cliente consta como menor de edad en Library: su cuerpo y sus tatuajes no se guardan." if minor and not has else
                   "Todavía no hay clientes en Library. Escribe su nombre arriba y añádelo." if not self.people else "")

    def _take(self) -> None:
        ref = self.list.currentItem().data(Qt.UserRole)
        try:
            self.cid = self.sheets.get(ref) or CL.create(self.cfg, ref, CL.permission(self.who.text().strip(), self.adult.isChecked(), self.agrees.isChecked()))
        except (CL.ClientError, OSError) as e:
            self._tell(claro(e))
            return
        self.accept()


def pick(parent, cfg: str) -> str:
    d = PickDialog(cfg, parent)
    return d.cid if d.exec() == QDialog.Accepted else ""


class EraseDialog(QDialog):
    """La lista de lo que se va, antes de borrarlo."""

    def __init__(self, name: str, w: dict, withdraw: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Retirar el permiso" if withdraw else "Borrar todo lo de este cliente")
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        t = QLabel(f"{name} retira su permiso" if withdraw else f"Borrar todo lo de {name}")
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Al retirarlo se borra todo lo suyo:" if withdraw else "Se borra de este equipo:", "muted"))

        def n(k, one, many):
            return [f"{k} {one if k == 1 else many}"] if k else []
        rows = ["Su cuerpo y sus medidas"] * w["body"] + n(w["tattoos"], "tatuaje con su sitio y su dibujo", "tatuajes con su sitio y su dibujo")
        rows += n(w["scans"], "escaneo", "escaneos") + n(w["named_bodies"], "cuerpo guardado con nombre", "cuerpos guardados con nombre")
        rows += [f"Su cuerpo y sus datos en los proyectos ({', '.join(f'«{p}»' for p in w['projects'])}), con sus versiones"] * bool(w["copies"]) + ["Su permiso"]
        self.rows = rows
        c = VK.Card()
        for r in rows:
            c.add(line("·  " + r))
        v.addWidget(c)
        v.addWidget(VK.note("Tus diseños no se borran: son tuyos. Su ficha de Library, con el nombre, tampoco.", "muted"))
        if w["unread"]:
            v.addWidget(VK.note(f"Hay {len(w['unread'])} proyectos dañados que no se han podido mirar.", "warn"))
        self.sure = QCheckBox("Sé que no se puede recuperar")
        v.addWidget(self.sure)
        h = QHBoxLayout()
        h.addStretch(1)
        no, self.ok = VK.button("Cancelar", "ghost"), red("Borrarlo todo")
        no.clicked.connect(self.reject)
        self.ok.clicked.connect(self.accept)
        self.ok.setEnabled(False)
        self.sure.toggled.connect(self.ok.setEnabled)
        h.addWidget(no)
        h.addWidget(self.ok)
        v.addLayout(h)


class FactsDialog(QDialog):
    """Corregir uno que ya está en la ficha. Su dibujo no se toca."""

    def __init__(self, t: dict, parent=None):
        super().__init__(parent)
        self.t, self.out = t, None
        self.setWindowTitle(f"Corregir «{t['name']}»")
        self.setMinimumWidth(400)
        f = QFormLayout(self)
        self.name = QLineEdit(t["name"])
        self.date = QLineEdit(said(t["date"]) if t["date"] else "")
        self.date.setPlaceholderText("29/12/2026" if t["state"] == "done" else "2018, o vacío si no lo sabe")
        self.wide = QLineEdit(f"{t['size_mm'][0]:g}".replace(".", ",") if t["size_mm"] else "")
        self.zone = zones_box(t["zone"], t["side"])
        self.note = QLineEdit(t["note"])
        for n, w in (("Nombre", self.name), ("Fecha", self.date), ("Ancho en mm", self.wide), ("Zona", self.zone), ("Nota", self.note)):
            f.addRow(n, w)
        self.say = VK.note("", "warn")
        self.say.hide()
        f.addRow(self.say)
        h = QHBoxLayout()
        h.addStretch(1)
        no, ok = VK.button("Cancelar", "ghost"), VK.button("Guardar", "primary")
        no.clicked.connect(self.reject)
        ok.clicked.connect(self._take)
        h.addWidget(no)
        h.addWidget(ok)
        f.addRow(h)

    def _take(self) -> None:
        try:
            z, s = self.zone.currentData()
            out = {"name": self.name.text(), "date": day(self.date.text(), self.t["state"] == "done"), "zone": z, "side": s, "note": self.note.text()}
            if self.t["size_mm"] or self.wide.text().strip():
                out["size_mm"] = wide_to_size(self.wide.text(), self.t["size_mm"] or (self.t["drawing"] or {}).get("px") or [1, 1])
            CL._facts(out)
        except CL.ClientError as e:
            self.say.setText(str(e))
            self.say.show()
            return
        self.out = out
        self.accept()


def wide_to_size(text: str, shape) -> list[float]:
    try:
        w = float(text.lower().replace("mm", "").strip().replace(",", "."))
    except ValueError:
        w = 0
    if not 3 <= w <= PL.MAX_SIDE:
        raise CL.ClientError("Escribe el ancho en milímetros, como 80.")
    return [round(w, 1), round(w * shape[1] / shape[0], 1)]


# ------------------------------------------------------------------ su piel
class SkinEngine(L3.Engine):
    """El mismo hilo de «Probar en 3D», con los dibujos en memoria: `job["art"]` = {id: (huella, RGBA)}."""

    def _one(self, st, _doc, p, job, quick, _posed) -> dict:
        ink, art = job["art"][p["id"]]
        spot = json.dumps([p["anchor"], p["size_mm"], p["rot"], p.get("band")], sort_keys=True)
        patch = self._once(("lay", spot, quick), lambda: st.lay(p, quick))
        rep = st.report(patch, None) if p["id"] == job.get("pick") and not p["locked"] else None
        wrong = rep is not None and not rep["can"]
        tint = st.tint(patch, job["tone"])
        key = ("look", ink, round(p["size_mm"][0], 1), tuple(tint.round(2)), wrong)
        return {"patch": patch, "look": self._once(key, lambda: S.look(art, p["size_mm"], tint, p.get("opacity", 1.0), wrong)), "size": p["size_mm"], "report": rep, "bent": None}


class SkinCanvas(TattooCanvas):
    """El cuerpo con el nombre de cada tatuaje al lado."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 240)
        self.setAccessibleName("El cuerpo del cliente con sus tatuajes")
        self.tags: dict = {}                 # {id: (nombre, estado)}
        self._at: dict = {}

    def show_result(self, sc, surface, layers, refit=False, along=False) -> None:
        self._at = {}
        for la in layers:
            f, bar = la["patch"].find(np.zeros((1, 2)))
            if f[0] >= 0:
                t = la["patch"].faces[f[0]]
                self._at[la["id"]] = bar[0] @ surface.p[surface.wt[t]], surface.fn[t]
        super().show_result(sc, surface, layers, refit, along)

    def labels(self) -> list[dict]:
        """Dónde va cada nombre: a su lado de la vista, sin pisarse. Los que quedan detrás no se dicen."""
        got = []
        for k, (p, n) in self._at.items():
            if k in self.tags:
                q, see = self._screen(p[None], n[None])
                if see[0] > 0.05:
                    got.append((float(q[0, 1]), float(q[0, 0]), k))
        out, busy = [], {-1: self.top + 26, 1: self.top + 90}
        for y, x, k in sorted(got):
            name, state = self.tags[k]
            text = self.fontMetrics().elidedText(name, Qt.ElideRight, 130) + "  ·  " + CL.STATES[state]
            s = 1 if x >= self.width() / 2 else -1
            wide = self.fontMetrics().horizontalAdvance(text) + 26
            top = max(busy[s], min(y - 14, self.height() - self.low - 40))
            busy[s] = top + 34
            out.append({"id": k, "x": x, "y": y, "box": QRectF(self.width() - wide - 10 if s > 0 else 10, top, wide, 28), "text": text, "side": s, "state": state})
        return out

    def face(self, k: str) -> None:
        """Gira hasta verlo de frente si ahora queda detrás."""
        if k in self._at and not any(r["id"] == k for r in self.labels()):
            n = self._at[k][1]
            cam = self.layout3d.cams[self.layout3d.main]
            cam.yaw, cam.pitch = float(np.degrees(np.arctan2(n[0], n[2]))), 0.0
            self.cameraChanged.emit(self.layout3d.main)
            self.update()

    def _was(self, p: QPainter) -> None:                                                     # lo primero que se pinta encima
        super()._was(p)
        for r in self.labels():
            c = QColor(getattr(T, COLORS[r["state"]]))
            b = r["box"]
            b.setWidth(p.fontMetrics().horizontalAdvance(r["text"]) + 22)                    # el letrero se pinta con su letra, no con la de la ventana
            if r["side"] > 0:
                b.moveRight(self.width() - 10)
            p.setPen(QPen(c, 1.6))
            p.drawLine(QPointF(r["x"], r["y"]), QPointF(b.left() if r["side"] > 0 else b.right(), b.center().y()))
            p.setBrush(c)
            p.drawEllipse(QPointF(r["x"], r["y"]), 3.5, 3.5)
            self._pill(p, b.x(), b.y(), r["text"], c.name() if r["id"] == self.pick_id else T.EDGE_HOVER)

    def _click(self, x, y, add) -> None:
        k = next((r["id"] for r in self.labels() if r["box"].contains(x, y)), "") if not self.carry else ""
        self.chosen.emit(k) if k else super()._click(x, y, add)


class SkinView(QWidget):
    """El visor con su hilo. `show_skin(cuerpo, [{"id", "name", "state", "place", "art"}])`."""
    hidden = Signal(dict)                    # {id: por qué no se ve}
    settled = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.canvas = SkinCanvas()
        v.addWidget(self.canvas, 1)
        self.engine = SkinEngine(self)
        self.engine.ready.connect(self._show, Qt.QueuedConnection)
        self.engine.failed.connect(lambda _m, why: self._say(why), Qt.QueuedConnection)
        self.gen, self.map, self.art, self.pick, self._refit, self.last = 0, None, {}, "", True, None
        self.wait = QLabel("Preparando el cuerpo…", self.canvas)
        self.wait.setObjectName("chip")
        q = self.views = QFrame(self.canvas)
        q.setObjectName("sessionChip")
        q.setProperty("assistantAvoid", True)
        h = QHBoxLayout(q)
        h.setContentsMargins(6, 3, 6, 3)
        h.setSpacing(0)
        for n, yaw in (("Frente", 0), ("Detrás", 180)):
            b = VK.button(n, "flat")
            b.clicked.connect(lambda _=False, y=yaw: self.look(y))
            h.addWidget(b)
        b = VK.button("Encajar", "flat")
        b.clicked.connect(self.canvas.see_all)
        h.addWidget(b)

    def look(self, yaw: float) -> None:
        cam = self.canvas.layout3d.cams[self.canvas.layout3d.main]
        cam.yaw, cam.pitch = yaw, 0.0
        self.canvas.cameraChanged.emit(self.canvas.layout3d.main)
        self.canvas.update()

    def show_skin(self, spec: dict, items: list[dict], pick: str = "", free: str = "") -> None:
        """`free`: el que se puede mover (los de la ficha no se mueven tocándolos)."""
        m = PL.clean_map({"kind": "body", "adult": True, "name": "Cuerpo del cliente", "body": F.clean(spec), "pose": {}})
        m["id"] = "piel"
        for t in items:
            if t["place"] and t["art"] is not None:
                m["placements"].append({**copy.deepcopy(t["place"]), "id": t["id"], "asset": "", "name": t["name"], "visible": True, "locked": t["id"] != free, "board": 0, "sig": ""})
        self.canvas.tags = {t["id"]: (t["name"], t["state"]) for t in items if t["id"] != free}             # el que se está poniendo ya lleva su medida
        self.map, self.art, self.pick = m, {t["id"]: t["art"] for t in items if t["art"] is not None}, pick
        self.canvas.choose(pick)
        self.ask()

    def choose(self, pid: str) -> None:
        self.pick = pid
        self.canvas.choose(pid)

    def ask(self) -> None:
        if self.map is None or not self.isVisible():
            return
        self.gen += 1
        self._say("Preparando el cuerpo…" if self.canvas.stage is None else "")
        self.engine.ask({"gen": self.gen, "map": copy.deepcopy(self.map), "assets": {}, "folder": "", "tone": "3", "pick": self.pick, "live": {}, "art": dict(self.art)})

    def _say(self, text: str) -> None:
        self.wait.setText(text)
        self.wait.setVisible(bool(text))
        self._place()

    def _show(self, r: dict) -> None:
        if self.map is None or r["gen"] < self.gen and r["quick"] is False:
            return
        c = self.canvas
        self.last, c.stage, c.person, first = r, r["stage"], True, c.stage is None or self._refit
        c.red = bool(r["report"]) and not r["report"]["can"]
        c.show_result(r["scene"], r["surface"], r["layers"], first)
        self._refit = False
        self._say("")
        if not r["quick"]:
            self.hidden.emit(dict(r["notes"]))
        self.settled.emit(r)

    def _place(self) -> None:
        self.views.adjustSize()
        self.views.move(max(8, self.canvas.width() - self.views.width() - 10), self.canvas.height() - self.views.height() - 10)
        self.canvas.low = self.views.height() + 44
        self.wait.adjustSize()
        self.wait.move((self.canvas.width() - self.wait.width()) // 2, self.canvas.height() // 2)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._place()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.ask()

    def shutdown(self) -> None:
        self.engine.stop()
        self.canvas.release_gl()


def ink_of(rgba: np.ndarray) -> np.ndarray:
    """De la foto de un tatuaje, lo que se distingue de la piel de alrededor: así se pinta en el cuerpo sin pegarle un trozo de foto encima.
    La imagen guardada no cambia."""
    a = rgba[..., 3].astype(np.float32) / 255
    lab = cv2.cvtColor(rgba[..., :3].astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    on = a > 0.5
    if on.sum() < 50:
        return rgba
    skin = np.median(lab[on][lab[on][:, 0] >= np.percentile(lab[on][:, 0], 60)], axis=0)     # lo claro de dentro del lazo es piel
    wide = max(rgba.shape[:2]) / 6
    m = on & (np.linalg.norm(lab - skin, axis=2) < 16)
    w = cv2.GaussianBlur(m.astype(np.float32), (0, 0), wide)[..., None]
    near = (cv2.GaussianBlur(lab * m[..., None], (0, 0), wide) + skin * 0.02) / (w + 0.02)   # la luz de la foto no es igual en todas partes
    d = np.linalg.norm(lab - near, axis=2)
    top = max(float(np.percentile(d[on], 97)), 14.0)
    k = np.clip((d - 0.28 * top) / (0.4 * top), 0, 1)
    out = rgba.copy()
    out[..., 3] = (k * k * (3 - 2 * k) * a * 255 + 0.5).astype(np.uint8)
    return out


# ------------------------------------------------------------------ su historial, de izquierda a derecha
class Timeline(QWidget):
    chosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []
        self.setMinimumHeight(74)
        self.setAccessibleName("Su historial")

    def put(self, rows: list[dict]) -> None:
        out: list[dict] = []
        for r in rows:
            when = said(r["date"], r["kind"] == "had") if r["kind"] != "proposed" else "Ahora"
            text = {"consent": "Permiso", "body": "Se guardó su cuerpo"}.get(r["kind"]) or f"{r['name']} · {CL.STATES[r['kind']].lower()}"
            if out and out[-1]["when"] == when:
                out[-1]["text"].append(text)
            else:
                out.append({"when": when, "text": [text], "kind": r["kind"], "id": r["tattoo"]})
            if r["kind"] in COLORS:
                out[-1].update(kind=r["kind"], id=r["tattoo"])
        self.rows = out
        self.setAccessibleDescription(". ".join(f"{r['when']}: {', '.join(r['text'])}" for r in out))
        self.setToolTip("\n".join(f"{r['when']}: {', '.join(r['text'])}" for r in out))
        self.update()

    def _shown(self) -> list[dict]:
        n = max(1, self.width() // 128)                                                      # si no caben todos, los últimos
        return self.rows[-n:]

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rows = self._shown()
        if not rows:
            return
        w = self.width() / len(rows)
        p.setPen(QPen(QColor(T.EDGE), 1.5))
        p.drawLine(QPointF(w / 2, 36), QPointF(self.width() - w / 2, 36))
        for i, r in enumerate(rows):
            x = w * (i + .5)
            c = QColor(getattr(T, COLORS.get(r["kind"], "MUTED")))
            p.setPen(QPen(QColor(T.SURFACE), 3))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, 36), 7, 7)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(QRectF(i * w, 4, w, 20), Qt.AlignCenter, r["when"])
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(i * w + 4, 50, w - 8, 20), Qt.AlignCenter, p.fontMetrics().elidedText(" · ".join(r["text"]) if len(r["text"]) > 1 else r["text"][0], Qt.ElideRight, int(w - 8)))

    def mousePressEvent(self, e) -> None:
        rows = self._shown()
        if rows:
            r = rows[min(len(rows) - 1, int(e.position().x() / self.width() * len(rows)))]
            if r["id"]:
                self.chosen.emit(r["id"])


# ------------------------------------------------------------------ cada tatuaje
class TattooCard(QFrame):
    chosen = Signal(str)

    def __init__(self, t: dict, pic: QPixmap | None, project: str, on: bool, page):
        super().__init__()
        self.t, self.page = t, page
        self.setObjectName("wsCard")
        self.setCursor(Qt.PointingHandCursor)
        if on:
            self.setStyleSheet(f"QFrame#wsCard {{ border: 1px solid {VK.space_color(VK._ws('tattoo'))}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(12)
        im = QLabel()
        im.setFixedSize(62, 62)
        im.setAlignment(Qt.AlignCenter)
        if pic is not None:
            im.setPixmap(pic)
        h.addWidget(im, 0, Qt.AlignTop)
        c = QVBoxLayout()
        c.setSpacing(3)
        top = QHBoxLayout()
        n = QLabel(t["name"])
        n.setObjectName("wsTitle")
        top.addWidget(n)
        top.addWidget(chip(t["state"]))
        top.addStretch(1)
        c.addLayout(top)
        where, size = zone_text(t["zone"], t["side"]), size_text(t["size_mm"])
        if t["state"] == "proposed":
            a, b = f"{where} · {size}" + (f" · proyecto «{project}»" if project else ""), "Sigue al diseño: si lo retocas, aquí también cambia"
            if t.get("gone"):
                b = "Ya no está en su proyecto"
        elif t["state"] == "done":
            a, b = f"{said(t['date'])} · {where} · {size}", "Dibujo guardado tal como se hizo"
        else:
            a, b = f"{said(t['date'], True)} · {where} · {size}", "Hecho en otro sitio · añadido con " + ("el escáner" if t["origin"] == "scan" else "una foto")
        c.addWidget(VK.note(a, "muted"))
        c.addWidget(VK.note(b, "muted"))
        if t["note"]:
            c.addWidget(VK.note(t["note"], "faint"))
        if t.get("why"):
            c.addWidget(VK.note(t["why"], "warn"))
        h.addLayout(c, 1)
        v.addLayout(h)
        if on:
            self._open(v)

    def _open(self, v) -> None:
        t, pg = self.t, self.page
        row = QHBoxLayout()
        row.setSpacing(8)
        if t["state"] == "proposed" and not t.get("gone"):
            v.addWidget(line("¿Ya está hecho? Confirma cómo quedó"))
            g = QGridLayout()
            g.setHorizontalSpacing(8)
            self.date = QLineEdit(datetime.date.today().strftime("%d/%m/%Y"))
            self.wide = QLineEdit(f"{t['size_mm'][0]:g}".replace(".", ",") + " mm")
            self.zone = zones_box(t["zone"], t["side"])
            for i, (n, w) in enumerate((("Fecha", self.date), ("Ancho real", self.wide), ("Zona", self.zone))):
                g.addWidget(VK.note(n, "muted"), 0, i)
                g.addWidget(w, 1, i)
                w.setAccessibleName(n)
            g.setColumnStretch(2, 1)
            self.date.setFixedWidth(126)
            self.wide.setFixedWidth(92)
            v.addLayout(g)
            v.addWidget(VK.note("Se guarda una copia del dibujo tal como se tatuó. Ya no cambia aunque retoques el diseño.", "muted"))
            self.b_done = VK.button("Ya está hecho", "primary")
            self.b_done.clicked.connect(lambda: pg.done(t, self))
            self.b_move = VK.button("Moverlo donde quedó", "ghost")
            self.b_move.clicked.connect(lambda: pg.move_it(t))
            self.b_not = VK.button("Todavía no", "ghost")
            self.b_not.clicked.connect(lambda: self.chosen.emit(""))
            for b in (self.b_done, self.b_move, self.b_not):
                row.addWidget(b)
        else:
            if t["state"] != "proposed":
                self.b_fix = VK.button("Corregir…", "ghost")
                self.b_fix.clicked.connect(lambda: pg.correct(t))
                row.addWidget(self.b_fix)
            self.b_drop = VK.button("Quitar de la ficha…", "ghost", "trash")
            self.b_drop.clicked.connect(lambda: pg.forget(t))
            row.addWidget(self.b_drop)
        row.addStretch(1)
        v.addLayout(row)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self.chosen.emit(self.t["id"])


class ClientPage(QStackedWidget):
    def __init__(self, view):
        super().__init__()
        self.view, self.cfg = view, view.cfg
        self.cid, self.pick, self.tattoos, self._art, self._sides = "", "", [], {}, {}
        self.addWidget(self._none())
        self.addWidget(self._sheet())
        from tattoo.had_ui import HadPage
        self.had = HadPage(self)
        self.addWidget(self.had)

    # ------------------------------------------------------------------ construcción
    def _none(self) -> QWidget:
        pg = VK.Page("Cliente", "Su cuerpo y sus tatuajes: lo propuesto, lo hecho y lo que ya tenía.")
        pg.primary("  Elegir cliente…", "plus").clicked.connect(self.choose_client)
        c = self.known = pg.card("Los que ya tienen su ficha")
        self.people = QListWidget()
        self.people.setObjectName("list")
        self.people.setAccessibleName("Clientes con ficha de piel")
        self.people.itemActivated.connect(lambda it: self.open(it.data(Qt.UserRole)))
        self.people.itemClicked.connect(lambda it: self.open(it.data(Qt.UserRole)))
        c.add(self.people, 1)
        self.blank = pg.card()
        self.blank.add(VK.note("Elige a tu cliente para guardar su cuerpo y sus tatuajes. Hace falta su permiso, y solo se guarda en este equipo.", "empty"))
        return pg

    def _sheet(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 10, 18, 12)
        v.setSpacing(12)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.b_who = VK.button("Cliente", "ghost")
        self.who_menu = QMenu(self.b_who)
        self.who_menu.aboutToShow.connect(self._fill_who)
        self.b_who.setMenu(self.who_menu)
        h.addWidget(self.b_who)
        self.count = VK.note("", "muted")
        h.addWidget(self.count, 1)
        self.b_adjust = VK.button("Ajustar el cuerpo", "ghost")
        self.b_adjust.clicked.connect(self.adjust)
        self.b_lib = VK.button("Abrir en Library", "ghost")
        self.b_lib.clicked.connect(self.open_library)
        self.b_had = VK.button("Añadir los que ya tiene", "primary", "plus")
        self.b_had.clicked.connect(self.add_had)
        for b in (self.b_adjust, self.b_lib, self.b_had):
            h.addWidget(b)
        v.addLayout(h)
        row = QHBoxLayout()
        row.setSpacing(12)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        self.skin = SkinView()
        self.skin.canvas.chosen.connect(self.select)
        self.skin.hidden.connect(self._why)
        self.skin.settled.connect(self._seen)
        lv.addWidget(self.skin, 1)
        self.sample = VK.note("Cuerpo de muestra: todavía no has guardado el suyo.", "warn")
        lv.addWidget(self.sample)
        self.filter = QComboBox(self.skin.canvas)
        self.filter.setAccessibleName("Qué tatuajes se ven")
        for k, t in (("", "Ver: todos"), *((k, f"Ver: {s.lower()}") for k, s in CL.STATES.items())):
            self.filter.addItem(t, k)
        self.filter.move(12, 12)
        self.filter.currentIndexChanged.connect(lambda _: self._paint())
        self.skin.canvas.top = 54
        row.addWidget(left, 4)
        self.cards = self._scroll()
        self.cards.setMinimumWidth(380)
        row.addWidget(self.cards, 5)
        self.side = self._scroll()
        self.side.setFixedWidth(SIDE_W)
        self.side.setProperty("assistantAvoid", True)
        self._privacy(self.side.widget().layout())
        row.addWidget(self.side)
        v.addLayout(row, 1)
        c = VK.Card()
        hh = QHBoxLayout()
        hh.addWidget(line("Su historial"))
        self.time = Timeline()
        self.time.chosen.connect(self.select)
        hh.addWidget(self.time, 1)
        c.lay.addLayout(hh)
        c.lay.setContentsMargins(14, 6, 14, 6)
        v.addWidget(c)
        return w

    @staticmethod
    def _scroll() -> QScrollArea:
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setFrameShape(QFrame.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(8)
        s.setWidget(w)
        return s

    def _privacy(self, v) -> None:
        c = VK.Card("Privacidad")
        self.p_ok = line("")
        self.p_ok.setStyleSheet(f"color: {T.OK};")
        self.p_text = VK.note("", "muted")
        c.add(self.p_ok)
        c.add(self.p_text)
        self.b_take = VK.button("Retirar el permiso…", "ghost")
        self.b_take.clicked.connect(lambda: self.erase(True))
        c.add(self.b_take)
        c.add(line("Solo en este equipo, cifrado"))
        c.add(VK.note("No sube a la nube, no se comparte y no se envía a ninguna IA.", "muted"))
        c.add(line("Qué hay guardado"))
        self.p_what = VK.note("", "muted")
        c.add(self.p_what)
        self.b_erase = red("Borrar todo lo de este cliente…")
        self.b_erase.clicked.connect(lambda: self.erase(False))
        c.add(self.b_erase)
        c.add(VK.note("No se puede recuperar. Te enseña la lista antes. Tus diseños no se borran: son tuyos.", "faint"))
        v.addWidget(c)
        v.addStretch(1)

    # ------------------------------------------------------------------ qué cliente
    def of_project(self) -> str:
        return next((m["client"] for m in reversed(self.view.doc["bodymaps"]) if m.get("client")), "") if self.view.doc else ""

    def refresh(self) -> None:
        """Al entrar o al cambiar el proyecto: el cliente del proyecto manda; si no tiene, el último que se miró."""
        here = {x["id"] for x in CL.listing(self.cfg) if "error" not in x}
        mine = self.of_project()
        self.cid = mine if mine in here else self.cid if self.cid in here else ""
        if not self.cid:
            self._fill_none()
            self.setCurrentIndex(0)
            return
        if self.currentIndex() == 2 and self.had.cid == self.cid:
            return
        self.setCurrentIndex(1)
        self._fill()

    def _fill_none(self) -> None:
        self.people.clear()
        rows = CL.listing(self.cfg)
        for x in rows:
            n = sum(x.get(s, 0) for s in CL.STATES)
            it = QListWidgetItem(f"{x['name']}  ·  {x['error']}" if "error" in x else f"{x['name']}  ·  {n} tatuaje{'' if n == 1 else 's'}")
            it.setData(Qt.UserRole, x["id"])
            self.people.addItem(it)
        self.known.setVisible(bool(rows))
        self.blank.setVisible(not rows)

    def _fill_who(self) -> None:
        m = self.who_menu
        m.clear()
        for x in CL.listing(self.cfg):
            a = m.addAction(x["name"], lambda k=x["id"]: self.open(k))
            a.setCheckable(True)
            a.setChecked(x["id"] == self.cid)
        m.addSeparator()
        m.addAction("Otro cliente…", self.choose_client)

    def choose_client(self) -> None:
        cid = pick(self, self.cfg)
        if cid:
            self.open(cid)

    def open(self, cid: str) -> None:
        try:
            CL.load(self.cfg, cid)
        except CL.ClientError as e:
            if QMessageBox.question(self, TITLE, f"{e}\n\n¿Borras lo que queda de ella?") == QMessageBox.Yes:
                CL.erase(self.cfg, cid, sure=True)
                self._fill_none()
            return
        if cid != self.cid:
            self.pick, self._sides, self.skin._refit = "", {}, True
        self.cid = cid
        self.setCurrentIndex(1)
        self._fill()

    # ------------------------------------------------------------------ enseñarlo
    def _load_art(self, t: dict) -> None:
        """`t["art"]` = (huella, RGBA), en memoria. Uno propuesto se pinta de su proyecto, como está ahora."""
        t["art"], t["project"] = None, ""
        try:
            if t["state"] == "proposed":
                s = t["source"]
                doc = self.view.doc if self.view.doc and self.view.doc["id"] == s["project"] else TS.load(self.cfg, s["project"])
                t["project"] = doc["name"]
                p = PL.get(next(m for m in doc["bodymaps"] if m["id"] == s["map"]), s["placement"])
                rec = doc["assets"][p["asset"]]
                key = json.dumps([rec["path"], PL.signature(rec["path"], p["board"]), p["size_mm"], p["board"], p.get("crop")])
                if key not in self._art:
                    self._art[key] = PL.art(rec["path"], p["size_mm"], S.ppmm(p["size_mm"], 1200), p["board"], crop=p.get("crop"))
            else:
                if not t["drawing"]:
                    return
                key = t["drawing"]["sha"] + t["state"]
                if key not in self._art:
                    a = cv2.imdecode(np.frombuffer(CL.drawing(self.cfg, self.cid, t["id"]), np.uint8), cv2.IMREAD_UNCHANGED)
                    a = cv2.cvtColor(a, cv2.COLOR_BGRA2RGBA if a.ndim == 3 and a.shape[2] == 4 else cv2.COLOR_BGR2RGBA if a.ndim == 3 else cv2.COLOR_GRAY2RGBA)
                    self._art[key] = ink_of(a) if t["state"] == "had" else a
            t["art"] = hashlib.sha1(key.encode()).hexdigest(), self._art[key]
        except (OSError, ValueError, KeyError, StopIteration) as e:                          # ClientError y SurfaceError son ValueError
            t["why"] = str(e) if isinstance(e, (CL.ClientError, PL.SurfaceError)) else "Su dibujo no se encuentra."

    def _thumb(self, t: dict) -> QPixmap | None:
        if t["art"] is None:
            return None
        a = np.ascontiguousarray(t["art"][1])
        im = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888).copy()
        r = self.devicePixelRatioF()
        im = im.scaled(round(54 * r), round(54 * r), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        px = QPixmap(round(62 * r), round(62 * r))                                            # sobre papel, de noche y de día: la tinta es oscura
        px.fill(Qt.white)
        p = QPainter(px)
        p.drawImage((px.width() - im.width()) // 2, (px.height() - im.height()) // 2, im)
        p.end()
        px.setDevicePixelRatio(r)
        return px

    def _fill(self) -> None:
        d = self.sheet = CL.load(self.cfg, self.cid)
        self.name = name_of(self.cfg, self.cid)
        self.tattoos = []
        for x in d["tattoos"]:
            t = CL.current(self.cfg, self.cid, x["id"], self.view.doc)
            self._load_art(t)
            t["side"] = t["side"] or (self._sides.get(t["id"], "") if t["zone"] in PAIRED else "")
            self.tattoos.append(t)
        order = {"proposed": 0, "done": 1, "had": 2}
        self.tattoos.sort(key=lambda t: t["date"], reverse=True)
        self.tattoos.sort(key=lambda t: order[t["state"]])
        n = {s: sum(t["state"] == s for t in self.tattoos) for s in CL.STATES}
        k = len(self.tattoos)
        self.b_who.setText(self.name)
        self.count.setText(" · ".join([f"{k} tatuaje{'' if k == 1 else 's'}"] + [x for x in (f"{n['proposed']} propuesto{'s' * (n['proposed'] > 1)}" * bool(n["proposed"]),
                                      f"{n['done']} hecho{'s' * (n['done'] > 1)} aquí" * bool(n["done"]), f"{n['had']} que ya tenía" * bool(n["had"])) if x]))
        self.sample.setVisible(not d["body"])
        self.b_adjust.setEnabled(self.view.doc is not None)
        self.b_adjust.setToolTip("" if self.view.doc is not None else "Abre antes un proyecto: el cuerpo se ajusta en «Probar en 3D».")
        c = d["consent"]
        self.p_ok.setText("✓ Con su permiso")
        self.p_text.setText(f"Dado el {said(c['at'][:10])}" + (f" por {c['who']}" if c.get("who") else "") + ", para guardar su cuerpo y sus tatuajes. Mayor de edad, confirmado ese día.")
        self.p_what.setText("\n".join(["Su cuerpo, con sus medidas" if d["body"] else "Su cuerpo, todavía no", f"{k} tatuaje{'' if k == 1 else 's'} con su sitio y su dibujo",
                                       f"{len(d['links']['scans'])} escaneos" if d["links"]["scans"] else "Ningún escaneo"]))
        self.time.put(CL.timeline(self.cfg, self.cid))
        self._cards()
        self._paint()

    def _cards(self) -> None:
        v = self.cards.widget().layout()
        at = self.cards.verticalScrollBar().value()
        VK.clear_layout(v)
        self.card = {}
        for t in self.tattoos:
            c = self.card[t["id"]] = TattooCard(t, self._thumb(t), t["project"], t["id"] == self.pick, self)
            c.chosen.connect(self.select)
            v.addWidget(c)
        if not self.tattoos:
            v.addWidget(VK.note("Todavía no hay ninguno. Los que coloques en su cuerpo en «Probar en 3D» salen aquí como propuestos; los que ya lleva se añaden con una foto.", "empty"))
        v.addStretch(1)
        self.cards.verticalScrollBar().setValue(at)

    def _paint(self) -> None:
        only = self.filter.currentData()
        self.skin.show_skin((self.sheet["body"] or {}).get("spec") or {}, [t for t in self.tattoos if not only or t["state"] == only], self.pick)

    def select(self, tid: str) -> None:
        if tid == self.pick:
            return
        self.pick = tid
        self.skin.choose(tid)
        self.skin.canvas.face(tid)
        self._cards()
        if tid in self.card:
            self.cards.widget().layout().activate()
            self.cards.ensureWidgetVisible(self.card[tid])

    def _why(self, notes: dict) -> None:
        changed = False
        for t in self.tattoos:
            w = notes.get(t["id"], "") if t["place"] else ""
            w = "En esta vista lo tapa su ropa interior." if "debajo de la ropa" in w else w
            if w and t.get("why") != w:
                t["why"], changed = w, True
        if changed:
            self._cards()

    def _seen(self, r: dict) -> None:
        """De qué lado está cada uno, por dónde cae en el cuerpo: su izquierda es la x positiva."""
        s, new = r["surface"], False
        for la in r["layers"]:
            if la["id"] not in self._sides and len(la["patch"].faces):
                self._sides[la["id"]] = "L" if s.p[s.wt[la["patch"].faces]][..., 0].mean() > 0 else "R"
                t = next((t for t in self.tattoos if t["id"] == la["id"]), None)
                if t is not None and not t["side"] and t["zone"] in PAIRED:
                    t["side"], new = self._sides[la["id"]], True
        if new:
            self._cards()

    # ------------------------------------------------------------------ lo que se hace
    def done(self, t: dict, card: TattooCard) -> None:
        try:
            z, side = card.zone.currentData()
            s = t["source"]
            doc = self.view.doc if self.view.doc and self.view.doc["id"] == s["project"] else TS.load(self.cfg, s["project"])
            p = PL.get(next(m for m in doc["bodymaps"] if m["id"] == s["map"]), s["placement"])
            CL.done(self.cfg, self.cid, t["id"], CL.png(doc, p), day(card.date.text()), size_mm=wide_to_size(card.wide.text(), t["size_mm"]), zone=z, side=side, place=t["place"], name=t["name"])
        except (OSError, ValueError, KeyError, StopIteration) as e:
            _warn(self, claro(e) if isinstance(e, (ValueError, OSError)) else "Ese tatuaje ya no está en su proyecto.")
            return
        self._fill()

    def move_it(self, t: dict) -> None:
        """A su sitio en «Probar en 3D», con él elegido."""
        s = t["source"]
        if self.view.doc is None or self.view.doc["id"] != s["project"]:
            self.view.open_project(s["project"])
        if self.view.doc is None or self.view.doc["id"] != s["project"]:
            return
        self.view.show_section("body_mapping")
        self.view.try3d.open_map(s["map"])
        self.view.try3d.choose(s["placement"])

    def correct(self, t: dict) -> None:
        d = FactsDialog(t, self)
        if d.exec() == QDialog.Accepted:
            try:
                CL.correct(self.cfg, self.cid, t["id"], **d.out)
            except (CL.ClientError, OSError) as e:
                _warn(self, claro(e))
            self._fill()

    def forget(self, t: dict) -> None:
        b = QMessageBox(QMessageBox.Question, TITLE, f"«{t['name']}» se quita de su ficha, con su dibujo. No se puede recuperar." if t["state"] != "proposed" else
                        f"«{t['name']}» se quita de su ficha.", parent=self)
        b.addButton("Cancelar", QMessageBox.RejectRole)
        yes = b.addButton("Quitar", QMessageBox.DestructiveRole)
        b.exec()
        if b.clickedButton() is yes:
            CL.forget(self.cfg, self.cid, t["id"])
            self.pick = ""
            self._fill()

    def adjust(self) -> None:
        """Su cuerpo, en el proyecto abierto y con el panel de la cinta. Si aún no lo tiene, desde uno corriente que al guardar será el suyo."""
        v, t = self.view, self.view.try3d
        if v.doc is None:
            return
        if self.sheet["body"]:
            t.use_client(self.cid)
        else:
            from tattoo import body as TB
            m = next((x for x in v.doc["bodymaps"] if isinstance(x.get("body"), dict) and not x.get("client")), None)
            if m is None:
                m = TB.add(v.doc)
                v._changed("Añadir dónde probarlo")
            t.open_map(m["id"])
        v.show_section("body_mapping")
        t._panel("")
        t.for_client = "" if self.sheet["body"] else self.cid
        t._panel("fit")

    def open_library(self) -> None:
        import shell_wiring as SW
        if self.view.host is not None:
            SW.show_library(self.view.host, self.sheet["client"])

    def add_had(self) -> None:
        self.had.begin(self.cid, self.name, self.sheet, self.tattoos)
        self.setCurrentIndex(2)

    def had_done(self, tid: str = "") -> None:
        self.setCurrentIndex(1)
        self.pick = tid or self.pick
        self._fill()

    def erase(self, withdraw: bool) -> None:
        v = self.view
        v.save_now()
        d = EraseDialog(self.name, CL.what(self.cfg, self.cid), withdraw, self)
        if d.exec() != QDialog.Accepted:
            return
        v.try3d.cancel()
        r = (CL.withdraw if withdraw else CL.erase)(self.cfg, self.cid, sure=True)
        self._art, self._sides, self.pick = {}, {}, ""
        self.skin.map, self.skin.art = None, {}
        self.had.clear()
        for e in (self.skin.engine, self.had.skin.engine, v.try3d.engine):                   # ni su cuerpo ni sus dibujos se quedan en memoria
            e.forget()
        if v.doc is not None and v.doc["id"] in r["ids"]:                                    # lo abierto aún lo lleva: se vuelve a leer, sin guardar nada
            v.save_timer.stop()
            v._set_doc(TS.load(self.cfg, v.doc["id"]))
        if r["left"]:
            _warn(self, "Algo no se ha podido borrar. Cierra lo que lo esté usando y repítelo:\n" + "\n".join(r["left"]))
        else:
            self.cid = ""
        self.refresh()

    def shutdown(self) -> None:
        self.skin.shutdown()
        self.had.skin.shutdown()
