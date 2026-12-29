"""DTF PRODUCTION · Tinta blanca (Qt). Lógica en dtf/white.py.

Ajustes del trabajo o solo de un diseño, vista combinada sobre el color de la prenda, la máscara sola o el
diseño; retoques a mano con un pincel que suma o quita blanco (trazos guardados, no píxeles); cifras, avisos y
«Guardar máscara PNG…» a resolución completa. Los valores de partida no son universales: hay que probarlos con
la tinta, el film, el polvo y la prenda reales.
"""
from __future__ import annotations

import copy
import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QRadioButton,
                               QSpinBox, QVBoxLayout, QWidget)

import dtf.model as DM
import dtf.prep as DP
import dtf.profile as DPF
import dtf.store as DS
import dtf.white as DW
import production_core as PC
import theme
import ui as UI
import workspaces.view_kit as VK
from dtf.prep_ui import ISSUE_COLORS, Preview
from textos import claro, coma

VIEWS = (("combined", "Sobre la prenda"), ("mask", "Máscara de blanco"), ("original", "Diseño"))
BRUSH = (("", "Sin pincel"), ("add", "Pincel: sumar blanco"), ("sub", "Pincel: quitar blanco"))
# clave: (texto, mínimo, máximo, paso, decimales, sufijo)
FIELDS = (("alpha_threshold", "Umbral de alfa", 1, 254, 1, 0, ""),
          ("lpi", "Lineatura del semitono", 10, 150, 5, 0, " lpp"),
          ("angle", "Ángulo del semitono", 0, 90, 7.5, 1, "°"),
          ("choke_mm", "Encoger el blanco (choke)", -3, 3, 0.05, 2, " mm"),
          ("min_line_mm", "Conservar trazos de menos de", 0, 5, 0.05, 2, " mm"),
          ("density", "Densidad", 0, 100, 5, 0, " %"),
          ("knockout_tol", "Parecido al color de la prenda", 1, 60, 1, 0, " ΔE"))


class _Bridge(QObject):
    done = Signal(int, object, object)


class PaintPreview(Preview):
    """Vista previa en la que se pueden trazar retoques: emite el trazo en coordenadas 0..1 al soltar."""
    stroke = Signal(list)

    def __init__(self):
        super().__init__()
        self.mode = ""
        self.radius_px = 6.0
        self.pts: list[tuple[float, float]] = []
        self.setMouseTracking(True)

    def mousePressEvent(self, e):
        if self.mode and e.button() == Qt.LeftButton:
            p = self.to_image(e.position())
            if p is not None:
                self.pts = [p]
                self.update()

    def mouseMoveEvent(self, e):
        if self.pts:
            p = self.to_image(e.position())
            if p is not None:
                self.pts.append(p)
                self.update()

    def mouseReleaseEvent(self, e):
        if self.pts:
            pts, self.pts = self.pts, []
            self.stroke.emit(pts)
            self.update()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if not self.pts:
            return
        r = self.img_rect
        p = QPainter(self)
        col = QColor("#FFFFFF" if self.mode == "add" else theme.ACCENT)         # el blanco es la tinta, no la interfaz
        col.setAlpha(150)
        pen = QPen(col, max(2.0, 2 * self.radius_px * r.width() / max(1, self.img.width())))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        pts = [(r.x() + x * r.width(), r.y() + y * r.height()) for x, y in self.pts]
        if len(pts) == 1:
            p.drawPoint(int(pts[0][0]), int(pts[0][1]))
        for a, b in zip(pts, pts[1:]):
            p.drawLine(int(a[0]), int(a[1]), int(b[0]), int(b[1]))


class WhitePage(VK.Page):
    def __init__(self, view):
        super().__init__("Tinta blanca", "Dónde lleva blanco cada diseño. Valores de partida, no universales: "
                         "dependen de la tinta, el film, el polvo, la prenda y el RIP. Pruébalos en un retal.")
        self.view = view
        self.bridge = _Bridge()
        self.bridge.done.connect(self._rendered)
        self.gen = 0
        self.white: DW.White | None = None
        self.did: str | None = None
        self._loading = False
        self.timer = QTimer(self, singleShot=True, interval=150, timeout=self.render)

        top = QHBoxLayout()
        self.design_box = QComboBox(self)
        self.design_box.setMinimumWidth(240)
        self.design_box.activated.connect(lambda _: self._pick(self.design_box.currentData()))
        self.design_box.hide()               # se elige en la tira de diseños
        top.addStretch(1)
        self.view_box = QComboBox()
        for k, text in VIEWS:
            self.view_box.addItem(text, k)
        self.view_box.activated.connect(lambda _: self._show())
        top.addWidget(self.view_box)
        self.b_garment = VK.button("Color de la prenda", "ghost")
        self.b_garment.clicked.connect(self.pick_garment)
        top.addWidget(self.b_garment)
        card = self.card(stretch=1)
        card.add(top)
        self.preview = PaintPreview()
        self.preview.stroke.connect(self.add_stroke)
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
        self.source = VK.note("", "faint")
        sv.addWidget(self.source)
        self.own = VK.note("", "warn")
        sv.addWidget(self.own)
        self.b_reset = QPushButton("Volver a los del trabajo")
        self.b_reset.setObjectName("ghost")
        self.b_reset.clicked.connect(self.reset_design)
        sv.addWidget(self.b_reset)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        form.setVerticalSpacing(8)
        self.semi = QComboBox()
        for k, text in DW.SEMI_MODES.items():
            self.semi.addItem(text, k)
        self.semi.activated.connect(lambda _: self._set(semi=self.semi.currentData()))
        form.addRow("Semitransparencias", self.semi)
        self.fields = {}
        for key, text, lo, hi, step, dec, suf in FIELDS:
            w = QDoubleSpinBox(decimals=dec, minimum=lo, maximum=hi, singleStep=step, suffix=suf) if dec or \
                isinstance(DW.DEFAULTS[key], float) else QSpinBox(minimum=lo, maximum=hi, singleStep=step, suffix=suf)
            w.setKeyboardTracking(False)
            w.setMinimumHeight(30)
            w.valueChanged.connect(lambda x, k=key: self._set(**{k: x}))
            self.fields[key] = w
            form.addRow(text, w)
        self.knock = QCheckBox("Sin tinta en el color de la prenda")
        self.knock.setToolTip("Donde el diseño es del color de la prenda no se imprime: se ve la tela")
        self.knock.toggled.connect(lambda on: self._set(knockout=bool(on)))
        form.addRow(self.knock)
        sv.addLayout(form)
        br = UI.FlowLayout()
        self.brush = QComboBox()
        for k, text in BRUSH:
            self.brush.addItem(text, k)
        self.brush.activated.connect(lambda _: self._brush())
        self.brush_mm = QDoubleSpinBox(decimals=1, minimum=0.1, maximum=50, singleStep=0.5, suffix=" mm")
        self.brush_mm.setValue(2.0)
        self.brush_mm.valueChanged.connect(lambda _: self._brush())
        self.b_clear = QPushButton("Borrar retoques")
        self.b_clear.setObjectName("ghost")
        self.b_clear.clicked.connect(self.clear_edits)
        br.addWidget(self.brush)
        br.addWidget(self.brush_mm)
        br.addWidget(self.b_clear)
        sv.addLayout(br)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        sv.addWidget(self.info)
        self.issues = QListWidget()
        self.issues.setObjectName("list")
        self.issues.setWordWrap(True)
        sv.addWidget(self.issues, 1)
        sr = UI.FlowLayout()
        self.c_black = QCheckBox("Negro = tinta")
        self.c_black.setToolTip("Algunos RIP piden la máscara invertida. Compruébalo con el tuyo.")
        self.b_save = QPushButton("Guardar máscara PNG…")
        self.b_save.setObjectName("ghost")
        self.b_save.clicked.connect(lambda: self.export_mask())
        sr.addWidget(self.b_save)
        sr.addWidget(self.c_black)
        sv.addLayout(sr)
        card.add(self.preview, 1)

    def _later(self) -> None:
        """Recalcula la vista previa en un momento (en las pruebas, `sync_render`, al instante)."""
        if getattr(self.view, "sync_render", False):
            self.render()
        else:
            self.timer.start()

    # ------------------------------------------------------------------ datos
    def design(self) -> dict | None:
        doc = self.view.doc
        return DM.design(doc, self.did) if (doc and self.did) else None

    def settings(self) -> dict:
        d = self.design()
        return DM.white_settings(self.view.doc or {}, d, self.view.prep.profile())

    def _pick(self, did) -> None:
        if did != self.did:
            self.did = did
            self.white = None
            self.refresh()

    def refresh(self) -> None:
        doc = self.view.doc
        self._loading = True
        try:
            self.design_box.clear()
            for d in (doc or {}).get("designs", []):
                self.design_box.addItem(d["name"], d["id"])
            if doc is None or not doc["designs"]:
                self.did = None
            elif self.design() is None:
                self.did = (self.view.prep.did if DM.design(doc, self.view.prep.did or "") else None) \
                    or doc["designs"][0]["id"]
            self.design_box.setCurrentIndex(max(0, self.design_box.findData(self.did)))
        finally:
            self._loading = False
        on = self.design() is not None
        for w in (self.semi, self.knock, self.brush, self.brush_mm, self.b_clear, self.b_save, self.b_garment,
                  self.r_job, self.r_design, *self.fields.values()):
            w.setEnabled(on)
        self._load_form()
        if not on:
            self.preview.note = "Abre un trabajo y añade diseños." if doc is None else \
                "Este trabajo todavía no tiene diseños."
            self.preview.set_image(None)
            self.info.setText("")
            self.issues.clear()
            return
        self._later()

    def _load_form(self) -> None:
        d = self.design()
        s = self.settings()
        self._loading = True
        try:
            self.semi.setCurrentIndex(max(0, self.semi.findData(s["semi"])))
            for k, w in self.fields.items():
                w.setValue(s[k])
            self.knock.setChecked(s["knockout"])
        finally:
            self._loading = False
        job = not self.r_design.isChecked()
        own = {k for k in (d or {}).get("white", {}) if k != "edits"}
        mine = {k for k in (self.view.doc or {}).get("white", {}) if k != "edits"}
        prof = self.view.prep.profile()
        self.own.setText("Este diseño tiene ajustes propios: " + self._names(own) if own else "")
        self.b_reset.setText("Volver a los del perfil" if job else "Volver a los del trabajo")
        self.b_reset.setVisible(bool(mine if job else own))
        said = set(DPF.white(prof))
        self.source.setText(("Del taller: " + self._names(said) + ". Lo demás es punto de partida.") if said else
                            "El taller no ha dicho nada del blanco: todo es punto de partida.")
        semi = s["semi"]
        self.fields["lpi"].setEnabled(semi == "halftone" and d is not None)
        self.fields["angle"].setEnabled(semi == "halftone" and d is not None)
        self.fields["alpha_threshold"].setEnabled(semi == "threshold" and d is not None)
        self.fields["knockout_tol"].setEnabled(s["knockout"] and d is not None)
        n = len(s["edits"])
        self.b_clear.setText(f"Borrar retoques ({n})" if n else "Borrar retoques")
        self.b_clear.setEnabled(bool(n))
        sw = QPixmap(14, 14)
        sw.fill(QColor(s["garment"]))
        self.b_garment.setIcon(QIcon(sw))

    def _set(self, **fields) -> None:
        if self._loading or self.design() is None:
            return
        did = self.did if self.r_design.isChecked() else None
        DM.set_white(self.view.doc, did, **fields)
        key = "white-" + (did or "job") + "-" + ",".join(fields)
        self.view._changed("Tinta blanca", key=key)
        self._load_form()
        self._later()

    @staticmethod
    def _names(keys) -> str:
        names = {k: t for k, t, *_ in FIELDS}
        names.update(semi="Semitransparencias", knockout="Sin tinta en el color de la prenda",
                     garment="Color de la prenda")
        return ", ".join(sorted(names.get(k, k) for k in keys))

    def reset_design(self) -> None:
        if self.design() is not None:
            job = not self.r_design.isChecked()
            DM.reset_white(self.view.doc, None if job else self.did)
            self.view._changed("Blanco del perfil en el trabajo" if job else "Blanco del trabajo en el diseño")
            self._load_form()
            self._later()

    def pick_garment(self) -> None:
        c = QColorDialog.getColor(QColor(self.settings()["garment"]), self, "Color de la prenda")
        if c.isValid():
            self._set(garment=c.name().upper())

    def _brush(self) -> None:
        self.preview.mode = self.brush.currentData()
        self.preview.setCursor(Qt.CrossCursor if self.preview.mode else Qt.ArrowCursor)
        if self.white is not None:
            self.preview.radius_px = self.brush_mm.value() * self.white.px_per_mm

    def add_stroke(self, pts: list, mode: str | None = None) -> None:
        d = self.design()
        mode = mode or self.preview.mode
        if d is None or mode not in ("add", "sub") or not pts:
            return
        edits = list(d.get("white", {}).get("edits", [])) + [{"mode": mode, "r_mm": self.brush_mm.value(),
                                                              "pts": [list(p) for p in pts]}]
        DM.set_white(self.view.doc, self.did, edits=edits)
        self.view._changed("Retoque del blanco")
        self._load_form()
        self.render()

    def clear_edits(self) -> None:
        d = self.design()
        if d is not None and d.get("white", {}).get("edits"):
            DM.set_white(self.view.doc, self.did, edits=[])
            self.view._changed("Borrar retoques del blanco")
            self._load_form()
            self._later()

    # ------------------------------------------------------------------ vista
    def _source(self):
        d = self.design()
        rec = DM.design_asset(self.view.doc, d)
        return d, rec, self.view.prep.dpi()

    def render(self) -> None:
        d = self.design()
        if d is None:
            return
        d, rec, dpi = self._source()
        self.gen += 1
        gen, design, s, cache = self.gen, copy.deepcopy(d), self.settings(), self.view.prep.cache
        semi = DPF.semi(self.view.prep.profile())
        self.preview.note = "Calculando…"
        self.preview.update()

        def work():
            try:
                res = DP.prepare(rec, design, dpi, cache=cache)
                ppm = DW.px_per_mm(res.img.shape[1], design.get("size_mm") or
                                   [PC.mm_for_px(res.full_px[0], dpi), PC.mm_for_px(res.full_px[1], dpi)])
                self.bridge.done.emit(gen, DW.build(res.img, s, ppm, semi), None)
            except Exception as e:  # noqa: BLE001
                self.bridge.done.emit(gen, None, e)
        if getattr(self.view, "sync_render", False):
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _rendered(self, gen: int, white, err) -> None:
        if gen != self.gen or self.design() is None:
            return
        self.white = white
        self.preview.note = "" if white is not None else f"No se pudo calcular: {err}"
        self._brush()
        self._show()
        self.issues.clear()
        if white is None:
            return
        d = self.design()
        min_line = float(self.view.prep.profile().get("min_line_mm", 0.3) or 0.3)
        mark = {PC.ERROR: "✖", PC.WARNING: "⚠", PC.INFO: "ℹ"}
        color = ISSUE_COLORS
        issues = DW.issues(d, white, min_line)
        for i in issues:
            it = QListWidgetItem(f"{mark[i['level']]}  {i['message']}\n    {i['fix']}")
            it.setForeground(QColor(color[i["level"]]))
            it.setToolTip(i["why"])
            self.issues.addItem(it)
        if not issues:
            self.issues.addItem("✓  Nada que revisar en el blanco de este diseño.")

    def _show(self) -> None:
        w = self.white
        if w is None:
            self.preview.set_image(None)
            self.info.setText("")
            return
        mode = self.view_box.currentData()
        self.preview.bg = "checker"
        self.preview.set_image(DW.view(w, mode, w.settings["garment"]))
        st = w.stats
        self.info.setText(f"Blanco: {coma(st['white_mm2'] / 100):.1f} cm² · {st['white_of_visible'] * 100:.0f} % de lo "
                          f"que se imprime ({coma(st['visible_mm2'] / 100):.1f} cm²)")

    # ------------------------------------------------------------------ guardar
    def export_mask(self, path: str | None = None) -> str | None:
        """La máscara a resolución completa, en grises, con los ppp de su tamaño de impresión."""
        d = self.design()
        if d is None:
            return None
        d, rec, dpi = self._source()
        if path is None:
            out = DS.output_dir(self.view.cfg, self.view.doc["id"])
            os.makedirs(out, exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(self, "Guardar máscara de blanco",
                                                  os.path.join(out, d["name"] + "_blanco.png"), "PNG (*.png)")
            if not path:
                return None
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(rec["path"])):
            self.view._warn("No se guarda encima del original: elige otro nombre.")
            return None
        try:
            job, s, black = copy.deepcopy(d), copy.deepcopy(self.settings()), self.c_black.isChecked()
            semi, cache = DPF.semi(self.view.prep.profile()), self.view.prep.cache

            def work(cancelled):
                res = DP.prepare(rec, job, dpi, full=True, cache=cache, cancel=cancelled)
                size = job.get("size_mm") or [PC.mm_for_px(res.full_px[0], dpi), PC.mm_for_px(res.full_px[1], dpi)]
                w = DW.build(res.img, s, DW.px_per_mm(res.img.shape[1], size), semi)
                eff = PC.effective_dpi(res.img.shape[1], res.img.shape[0], *size) or dpi
                return DS.save_whole(path, lambda p: DW.save_mask(w.mask, p, eff, black), cancelled)
            return self.view.run_long(f"Calculando el blanco de «{d['name']}» a tamaño real…", work)
        except Exception as e:  # noqa: BLE001
            self.view._warn(f"No se pudo guardar: {claro(e)}")
            return None
