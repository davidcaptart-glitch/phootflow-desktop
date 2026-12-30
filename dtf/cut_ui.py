"""DTF PRODUCTION · Corte (Qt). Lógica en dtf/cut.py.

La línea de corte de cada diseño y la de la plancha entera, a tamaño real (1 unidad del lienzo = 1 mm). Los avisos
dicen dónde está el trozo fino o la entrada estrecha y llevan hasta él; aquí no se corrige nada solo.
"""
from __future__ import annotations

import copy
import json
import os
import threading

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGraphicsPathItem,
                               QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QRadioButton, QVBoxLayout, QWidget)

import dtf.cut as DC
import dtf.model as DM
import dtf.profile as DPF
import dtf.sheet as DSH
import dtf.store as DS
import production_core as PC
import theme
import ui as UI
import workspaces.view_kit as VK
from dtf.prep_ui import ISSUE_COLORS
from dtf.sheet_ui import FILM, SheetView
from textos import claro, coma

MARK = {PC.ERROR: "✖", PC.WARNING: "⚠", PC.INFO: "ℹ"}
THUMB = 1024


class _Bridge(QObject):
    done = Signal(int, object, object)          # generación, {id: (clave, Cut, QImage)}, {id: error}


def qimage(a: np.ndarray, side: int = THUMB) -> QImage:
    a = np.ascontiguousarray(a)
    img = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888)
    if max(a.shape[:2]) > side:
        return img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return img.copy()


def cut_color() -> QColor:
    """El de la capa técnica de corte en todo PhootFlow."""
    import production as PR
    return QColor(PR.TECH["cut"][1])


class CutPage(VK.Page):
    def __init__(self, view):
        super().__init__("Corte", "La línea que seguirá la plotter alrededor de cada diseño, a su medida real.")
        self.view = view
        self.did: str | None = None
        self._loading = False
        self.gen = 0
        self.ready: dict[str, tuple] = {}          # id de diseño → (clave, Cut, QImage)
        self.errors: dict[str, str] = {}
        self.shown_issues: list[dict] = []
        self.bridge = _Bridge()
        self.bridge.done.connect(self._computed)
        self.timer = QTimer(self, singleShot=True, interval=150, timeout=self.render)

        self.b_save = self.primary("  Guardar corte de la plancha…", "save",
                                   "SVG, DXF o PDF con las líneas de corte de todas las copias, a tamaño real")
        self.b_save.clicked.connect(lambda: self.export_cut())
        card = self.card(stretch=1)
        top = QHBoxLayout()
        self.show_box = QComboBox()
        self.show_box.setMinimumWidth(280)
        self.show_box.setToolTip("Un diseño de cerca o una plancha entera")
        self.show_box.activated.connect(lambda _: self._pick(self.show_box.currentData()))
        top.addWidget(self.show_box)
        top.addStretch(1)
        self.c_art = QCheckBox("Ver el dibujo")
        self.c_art.setChecked(True)
        self.c_art.toggled.connect(lambda _: self.draw(False))
        top.addWidget(self.c_art)
        self.b_fit = VK.button("Ajustar vista", "ghost", None, "Ctrl + rueda acerca y aleja")
        self.b_fit.clicked.connect(self.fit)
        top.addWidget(self.b_fit)
        card.add(top)
        self.scene = QGraphicsScene()
        self.canvas = SheetView(self.scene)
        self.canvas.setDragMode(SheetView.ScrollHandDrag)
        side = self.side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        scope = UI.FlowLayout()
        self.r_job = QRadioButton("Todo el trabajo")
        self.r_design = QRadioButton("Solo este diseño")
        self.r_job.setChecked(True)
        self.r_job.toggled.connect(lambda _: self._load_form())
        scope.addWidget(QLabel("Ajustes de:"))
        scope.addWidget(self.r_job)
        scope.addWidget(self.r_design)
        sv.addLayout(scope)
        self.on = QCheckBox("Lleva corte")
        self.on.setToolTip("Sin marcar, el diseño no sale en el archivo de corte")
        self.on.toggled.connect(lambda v: self._set(on=bool(v)))
        sv.addWidget(self.on)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.mode = QComboBox()
        for k, text in DC.MODES.items():
            self.mode.addItem(text, k)
        self.mode.activated.connect(lambda _: self._set(mode=self.mode.currentData()))
        form.addRow("Línea", self.mode)
        self.offset = QDoubleSpinBox(decimals=2, minimum=0, maximum=50, singleStep=0.5, suffix=" mm")
        self.simple = QDoubleSpinBox(decimals=2, minimum=0, maximum=2, singleStep=0.05, suffix=" mm")
        self.simple.setToolTip("Cuánto se puede apartar la línea del contorno exacto para llevar menos puntos")
        for w, key, text in ((self.offset, "offset_mm", "Distancia al dibujo"), (self.simple, "simplify_mm",
                                                                                 "Simplificar hasta")):
            w.setKeyboardTracking(False)
            w.valueChanged.connect(lambda v, k=key: self._set(**{k: v}))
            form.addRow(text, w)
        self.holes = QCheckBox("Cortar los huecos de dentro")
        self.holes.toggled.connect(lambda v: self._set(holes=bool(v)))
        form.addRow(self.holes)
        sv.addLayout(form)
        self.source = VK.note("", "faint")
        sv.addWidget(self.source)
        self.b_reset = VK.button("", "ghost")
        self.b_reset.clicked.connect(self.reset)
        sv.addWidget(self.b_reset, 0, Qt.AlignLeft)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        sv.addWidget(self.info)
        self.issues = QListWidget()
        self.issues.setObjectName("list")
        self.issues.setWordWrap(True)
        self.issues.setToolTip("Clic en un aviso: lleva al sitio")
        self.issues.itemClicked.connect(self._to_issue)
        sv.addWidget(self.issues, 1)
        self.canvas.setMinimumSize(360, 220)
        card.add(self.canvas, 1)
        card.add(VK.note("Es solo la línea: la cuchilla, la fuerza y las marcas de registro las pone la máquina. No se ha "
                         "comprobado con ninguna plotter; haz una prueba antes de cortar un pedido.", "faint"))

    # ------------------------------------------------------------------ datos
    def design(self) -> dict | None:
        doc = self.view.doc
        return DM.design(doc, self.did) if doc and self.did else None

    def sheet(self) -> dict | None:
        """La plancha a la vista (la opción elegida es una plancha)."""
        doc = self.view.doc
        return DM.sheet(doc, self.did) if doc and self.did else None

    def _key(self, d: dict) -> str:
        prof = self.view.prep.profile()
        rec = DM.design_asset(self.view.doc, d)
        return json.dumps([rec.get("path"), rec.get("mtime"), d.get("size_mm"), d.get("steps"),
                           DM.cut_settings(self.view.doc, d, prof), DPF.semi(prof), DPF.dpi(prof),
                           DPF.get(prof, "cut_min_line_mm"), DPF.get(prof, "cut_min_gap_mm")], sort_keys=True)

    def _pick(self, key) -> None:
        if key != self.did:
            self.did = key
            if self.design() is None:
                self.r_job.setChecked(True)
            else:
                self.view.mark_design(key)
            self.refresh()

    def refresh(self) -> None:
        doc = self.view.doc
        self._loading = True
        try:
            self.show_box.clear()
            for s in (doc or {}).get("sheets", []):
                self.show_box.addItem("Plancha: " + s["name"], s["id"])
            for d in (doc or {}).get("designs", []):
                self.show_box.addItem("Diseño: " + d["name"], d["id"])
            if self.design() is None and self.sheet() is None:
                self.did = doc["designs"][0]["id"] if doc and doc["designs"] else None
            self.show_box.setCurrentIndex(max(0, self.show_box.findData(self.did)))
        finally:
            self._loading = False
        on = self.did is not None
        for w in (self.show_box, self.on, self.mode, self.offset, self.simple, self.holes, self.b_fit, self.c_art,
                  self.r_job):
            w.setEnabled(on)
        self.r_design.setEnabled(self.design() is not None)
        self.b_save.setEnabled(bool(doc and doc["sheets"]))
        self._load_form()
        self._fit_next = True
        if not on:
            self.scene.clear()
            self.b_reset.setVisible(False)
            self.info.setText("Abre un trabajo y añade diseños." if doc is None else
                              "Este trabajo todavía no tiene diseños.")
            self.issues.clear()
            return
        self._later()

    def _load_form(self) -> None:
        doc = self.view.doc or {}
        job = not self.r_design.isChecked()
        d = None if job else self.design()
        prof = self.view.prep.profile()
        s = DM.cut_settings(doc, d, prof)
        self._loading = True
        try:
            self.on.setChecked(s["on"])
            self.mode.setCurrentIndex(max(0, self.mode.findData(s["mode"])))
            self.offset.setValue(s["offset_mm"])
            self.simple.setValue(s["simplify_mm"])
            self.holes.setChecked(s["holes"])
        finally:
            self._loading = False
        shape = s["mode"] == "shape" and self.did is not None
        self.simple.setEnabled(shape)
        self.holes.setEnabled(shape)
        own = bool((doc if job else d or {}).get("cut"))
        self.b_reset.setText("Volver a los del perfil" if job else "Volver a los del trabajo")
        self.b_reset.setVisible(own)
        v, src = DPF.value(prof, "cut_offset_mm")
        self.source.setText(f"El taller pide {coma(v):g} mm de distancia." if src == DPF.SHOP else
                            f"El taller no ha dicho la distancia: {coma(v):g} mm es un punto de partida.")

    def _set(self, **fields) -> None:
        if self._loading or self.did is None:
            return
        did = self.did if self.r_design.isChecked() and self.design() is not None else None
        DM.set_cut(self.view.doc, did, **fields)
        self.view._changed("Corte", key="cut-" + (did or "job") + "-" + ",".join(fields))
        self._load_form()
        self._later()

    def reset(self) -> None:
        if self.did is None:
            return
        did = self.did if self.r_design.isChecked() and self.design() is not None else None
        DM.reset_cut(self.view.doc, did)
        self.view._changed("Corte de partida")
        self._load_form()
        self._later()

    # ------------------------------------------------------------------ cálculo
    def _later(self) -> None:
        if getattr(self.view, "sync_render", False):
            self.render()
        else:
            self.timer.start()

    def _wanted(self) -> list[dict]:
        s = self.sheet()
        if s is None:
            return [d for d in [self.design()] if d]
        ids = {it["design"] for it in s["items"]}
        return [d for d in self.view.doc["designs"] if d["id"] in ids]

    def render(self) -> None:
        if self.view.doc is None or self.did is None:
            return
        self.gen += 1
        gen, prof, cache, doc = self.gen, self.view.prep.profile(), self.view.prep.cache, self.view.doc
        todo = []
        for d in self._wanted():
            key = self._key(d)
            if self.ready.get(d["id"], ("",))[0] != key:
                todo.append((d["id"], key, copy.deepcopy(DM.design_asset(doc, d)), copy.deepcopy(d),
                             DM.cut_settings(doc, d, prof)))
        if not todo:
            self.draw()
            return
        self.info.setText("Calculando el contorno…")

        def work():
            out, bad = {}, {}
            for did, key, rec, d, s in todo:
                if gen != self.gen:
                    return
                try:
                    c, res = DC.design_cut(rec, d, s, prof, cache)
                    out[did] = (key, c, qimage(res.img))
                except Exception as e:  # noqa: BLE001 — se dice en su sitio
                    bad[did] = str(e)
            self.bridge.done.emit(gen, out, bad)
        if getattr(self.view, "sync_render", False):
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _computed(self, gen: int, out: dict, bad: dict) -> None:
        if self.view.doc is None:
            return
        self.ready.update(out)
        if gen == self.gen:
            self.errors = bad
            self.draw()

    # ------------------------------------------------------------------ dibujo
    def _add_art(self, img: QImage, size: tuple, rot: int, mirror: bool, x: float, y: float) -> None:
        if img.isNull():
            return
        if mirror:
            img = img.mirrored(True, False)
        if rot:
            img = img.transformed(QTransform().rotate(rot))
        w, h = (size[1], size[0]) if rot % 180 else size
        g = QGraphicsPixmapItem(QPixmap.fromImage(img))
        g.setTransform(QTransform.fromScale(w / img.width(), h / img.height()))
        g.setPos(x, y)
        g.setTransformationMode(Qt.SmoothTransformation)
        self.scene.addItem(g)

    def _add_lines(self, lines: list, color: QColor) -> None:
        path = QPainterPath()
        for p in lines:
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in p]))
            path.closeSubpath()
        g = QGraphicsPathItem(path)
        pen = QPen(color, 2)
        pen.setCosmetic(True)
        g.setPen(pen)
        g.setZValue(2)
        self.scene.addItem(g)

    def _add_film(self, w: float, h: float, x: float = 0.0, y: float = 0.0) -> None:
        film = QGraphicsRectItem(x, y, w, h)
        film.setBrush(QBrush(FILM))
        film.setPen(QPen(Qt.NoPen))
        film.setZValue(-2)
        self.scene.addItem(film)

    def draw(self, fit: bool | None = None) -> None:
        self.scene.clear()
        s, d = self.sheet(), self.design()
        if s is not None:
            self._draw_sheet(s)
        elif d is not None:
            self._draw_design(d)
        if self._fit_next if fit is None else fit:
            self.fit()
            QTimer.singleShot(0, self, self.fit)      # la primera vez el lienzo aún no tiene su tamaño
        self._fit_next = False

    def theme_changed(self) -> None:
        """Las líneas de aviso llevan el color del tema: se dibujan otra vez, sin mover la vista ni lo elegido."""
        if self.scene.items() and self.view.doc is not None:
            row = self.issues.currentRow()
            self.draw(False)
            self.issues.setCurrentRow(row)

    def _draw_design(self, d: dict) -> None:
        got = self.ready.get(d["id"])
        if d["id"] in self.errors or got is None:
            self.info.setText(f"No se pudo calcular: {self.errors.get(d['id'], '')}")
            self._fill([])
            return
        _, c, img = got
        o = c.settings["offset_mm"] + 5
        w, h = c.size_mm
        self._add_film(w + 2 * o, h + 2 * o, -o, -o)
        if self.c_art.isChecked():
            self._add_art(img, c.size_mm, 0, False, 0, 0)
        self._add_lines(c.paths, cut_color())
        self.scene.setSceneRect(QRectF(-o - 10, -o - 10, w + 2 * o + 20, h + 2 * o + 20))
        on = DM.cut_settings(self.view.doc, d, self.view.prep.profile())["on"]
        self.info.setText(f"{PC.n_of(c.pieces, 'pieza', 'piezas')} · {coma(c.length_mm / 1000):.2f} m de corte por copia · {c.points} puntos" +
                          ("" if on else "\nEste diseño no lleva corte: la línea es solo de muestra."))
        self._fill(DC.issues(d, c, self.view.prep.profile()))

    def placed(self, s: dict, mirror: bool = False) -> list:
        """El corte de cada copia de la plancha con lo ya calculado (solo los diseños que llevan corte)."""
        prof = self.view.prep.profile()
        cuts = {d["id"]: self.ready[d["id"]][1] for d in self.view.doc["designs"] if d["id"] in self.ready
                and DM.cut_settings(self.view.doc, d, prof)["on"]}
        return DC.sheet_paths(self.view.doc, s, cuts, mirror)

    def _draw_sheet(self, s: dict) -> None:
        doc = self.view.doc
        D = DM.designs_by_id(doc)
        L = DSH.used_length(s, D)
        self._add_film(s["width_mm"], L)
        placed = self.placed(s)
        if self.c_art.isChecked():
            for it in s["items"]:
                d, got = D[it["design"]], self.ready.get(it["design"])
                if got is not None and d.get("size_mm"):
                    self._add_art(got[2], got[1].size_mm, (d["rotation"] + it["rot"]) % 360, d["mirror"], it["x"], it["y"])
        iss = DC.sheet_issues(doc, s, placed)
        bad = {i for x in iss for i in x.get("items", [])}
        for iid, lines in placed:
            self._add_lines(lines, QColor(theme.DANGER) if iid in bad else cut_color())
        self.scene.setSceneRect(QRectF(-20, -20, s["width_mm"] + 40, L + 40))
        total = sum(DC.Cut(lines, (0, 0), {}, 1, [], 0, 0).length_mm for _, lines in placed)
        self.info.setText(f"{len(placed)} de {len(s['items'])} copias con corte · {coma(total / 1000):.1f} m de corte" if placed
                          else "Ningún diseño de esta plancha lleva corte. Marca «Lleva corte».")
        for d in self._wanted():
            if d["id"] in self.ready and DM.cut_settings(doc, d, self.view.prep.profile())["on"]:
                iss += DC.issues(d, self.ready[d["id"]][1], self.view.prep.profile())
        self._fill(PC.sort_issues(iss))

    def _fill(self, iss: list[dict]) -> None:
        self.shown_issues = iss
        self.issues.clear()
        for i in iss:
            it = QListWidgetItem(f"{MARK[i['level']]}  " + (f"{i['where']}: " if self.sheet() and i.get("where") else "") +
                                 f"{i['message']}\n    {i['fix']}")
            it.setForeground(QColor(ISSUE_COLORS[i["level"]]))
            it.setToolTip(i["why"])
            it.setData(Qt.UserRole, i)
            self.issues.addItem(it)
            if i.get("at") and self.design() is not None:
                g = self.scene.addEllipse(-7, -7, 14, 14, QPen(QColor(theme.WARN), 2))
                g.setFlag(g.GraphicsItemFlag.ItemIgnoresTransformations, True)
                g.setPos(*i["at"])
                g.setZValue(3)
        if not iss and self.did is not None and not self.errors:
            self.issues.addItem("✓  Nada que revisar en el corte.")

    def _to_issue(self, it: QListWidgetItem) -> None:
        i = it.data(Qt.UserRole) or {}
        if i.get("at") is None:
            return
        if self.sheet() is not None and i.get("design"):
            self._pick(i["design"])
        x, y = i["at"]
        self._fit_next = False
        self.canvas.fitInView(QRectF(x - 10, y - 10, 20, 20), Qt.KeepAspectRatio)

    def fit(self) -> None:
        self.canvas.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    # ------------------------------------------------------------------ guardar
    def export_cut(self, path: str | None = None, sheet_id: str | None = None) -> str | None:
        """El corte de la plancha a la vista (o la primera) en SVG, DXF o PDF."""
        doc = self.view.doc
        if not doc or not doc["sheets"]:
            return None
        s = DM.sheet(doc, sheet_id) if sheet_id else self.sheet() or doc["sheets"][0]
        if self.did != s["id"]:
            self.did = s["id"]
            self.r_job.setChecked(True)
            self.refresh()
        waiting = [d["name"] for d in self._wanted() if self.ready.get(d["id"], ("",))[0] != self._key(d)]
        if waiting and not self.errors:
            self.view._info("El contorno se está calculando. Vuelve a pulsar cuando se vea en la plancha.")
            return None
        if self.errors:
            self.view._warn("No se puede guardar el corte: hay diseños que no se han podido calcular.\n" +
                            "\n".join(self.errors.values()))
            return None
        placed = self.placed(s)
        if not placed:
            self.view._info("Ningún diseño de esta plancha lleva corte. Marca «Lleva corte».")
            return None
        errs = [i for i in self.shown_issues if i["level"] == PC.ERROR]
        if errs and not self.view._ask("El corte tiene errores:\n" + "\n".join(f"• {i['message']}" for i in errs[:5]) +
                                       "\n\n¿Guardarlo igualmente?"):
            return None
        if path is None:
            out = DS.output_dir(self.view.cfg, doc["id"])
            os.makedirs(out, exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(self, "Guardar corte de la plancha", os.path.join(
                out, f"{s['name']}_corte.svg"), ";;".join(f"{t} (*.{k})" for k, t in DC.FORMATS.items()))
            if not path:
                return None
        try:
            DC.write(placed, s["width_mm"], DSH.used_length(s, DM.designs_by_id(doc)), path, self.view.prep.profile(),
                     doc["name"])
        except (OSError, ValueError) as e:
            self.view._warn(f"No se pudo guardar: {claro(e)}")
            return None
        return path
