"""«Un cartel por equipo» (GRAPHICS): la tabla de la serie «Equipo de la temporada» (`team_series`).

Arriba lo común (cancha, escudo, temporada, palabra, medida): cambiarlo rehace todos. Una fila por equipo: el recorte,
la categoría (la escribe quien la sabe; vacía = «EQUIPO n») y sus colores. «Añadir equipo…» recorta una foto de grupo
con «Recortar el equipo» (pincel incluido); «Retocar» abre ese cartel en GRAPHICS para tocarlo suelto; «Exportar
todos» saca uno por cartel con el nombre de la categoría. Sin nombres de personas en archivos ni textos."""
from __future__ import annotations

import os

import numpy as np

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QColorDialog, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import champions as CH
import team_series as TS

SIZE_NAMES = {"square": "Cuadrado", "portrait": "4:5", "story": "Historia", "poster": "Cartel A3"}


class SeriesDialog(QDialog):
    def __init__(self, parent, cfg_dir: str, series: dict | None = None, open_design=None):
        super().__init__(parent)
        self.setWindowTitle("Un cartel por equipo")
        self.cfg_dir = cfg_dir
        self.s = series or TS.new()
        self.open_design = open_design            # función(ruta) para retocar uno en GRAPHICS
        self.resize(920, 600)                     # cabe en una pantalla de 11"
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kind = QComboBox()
        for k, n in CH.KINDS.items():
            self.kind.addItem(n, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(self.s.get("kind", "basket"))))
        self.season = QLineEdit(self.s.get("season", "26/27"))
        self.season.setMaximumWidth(90)
        self.word = QComboBox()
        self.word.addItem("La categoría", "{category}")
        self.word.addItem("CAMPEONES", "CAMPEONES")
        self.word.setCurrentIndex(max(0, self.word.findData(self.s.get("word", "{category}"))))
        self.size = QComboBox()
        for k, n in SIZE_NAMES.items():
            self.size.addItem(n, k)
        self.size.setCurrentIndex(max(0, self.size.findData(self.s.get("size", "square"))))
        self.crest_btn = QPushButton("Escudo…")
        self.crest_btn.clicked.connect(self.pick_crest)
        for lab, w in (("Cancha", self.kind), ("Temporada", self.season), ("Texto grande", self.word),
                       ("Medida", self.size)):
            top.addWidget(QLabel(lab))
            top.addWidget(w)
        top.addWidget(self.crest_btn)
        top.addStretch(1)
        lay.addLayout(top)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Equipo", "Categoría (la escribes tú)", "Línea aparte", "Colores", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(92)
        self.table.setColumnWidth(0, 150)
        lay.addWidget(self.table, 1)
        bot = QHBoxLayout()
        other = QPushButton("Abrir otra serie…")
        other.clicked.connect(self.open_other)
        bot.addWidget(other)
        add = QPushButton("Añadir equipo…")
        add.clicked.connect(self.add_team)
        self.apply_btn = QPushButton("Poner al día los carteles")
        self.apply_btn.clicked.connect(self.update_all)
        exp = QPushButton("Exportar todos…")
        exp.setObjectName("primary")
        exp.clicked.connect(self.export_all)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        for b in (add, self.apply_btn):
            bot.addWidget(b)
        bot.addStretch(1)
        bot.addWidget(exp)
        bot.addWidget(close)
        lay.addLayout(bot)
        self.fill()

    # ------------------------------------------------------------------ tabla
    def fill(self):
        self.table.setRowCount(len(self.s["items"]))
        for r, it in enumerate(self.s["items"]):
            th = QTableWidgetItem()
            if it.get("cutout") and os.path.exists(it["cutout"]):
                th.setIcon(QIcon(QPixmap(it["cutout"]).scaled(140, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            th.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(r, 0, th)
            ed = QLineEdit(it.get("category", ""))
            ed.setPlaceholderText(TS.label(self.s, it))
            ed.editingFinished.connect(lambda it=it, ed=ed: it.update(category=ed.text().strip()))
            self.table.setCellWidget(r, 1, ed)
            sub = QLineEdit(it.get("sub", ""))
            sub.setPlaceholderText("femenino, masculino… (opcional)")
            sub.editingFinished.connect(lambda it=it, sub=sub: it.update(sub=sub.text().strip()))
            self.table.setCellWidget(r, 2, sub)
            cb = QPushButton("De la serie" if not it.get("colors") else "Propios")
            cb.clicked.connect(lambda _=False, it=it, cb=cb: self.pick_colors(it, cb))
            self.table.setCellWidget(r, 3, cb)
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            ret = QPushButton("Retocar")
            ret.setEnabled(bool(self.open_design))
            ret.clicked.connect(lambda _=False, it=it: self.retouch(it))
            rm = QPushButton("Quitar")
            rm.clicked.connect(lambda _=False, it=it: self.remove(it))
            h.addWidget(ret)
            h.addWidget(rm)
            self.table.setCellWidget(r, 4, box)

    def common(self):
        self.s.update(kind=self.kind.currentData(), season=self.season.text().strip() or "26/27",
                      word=self.word.currentData(), size=self.size.currentData())

    # ------------------------------------------------------------------ acciones
    def pick_crest(self):
        p, _ = QFileDialog.getOpenFileName(self, "Escudo del club", "", "Imágenes (*.png *.jpg *.jpeg *.webp *.svg)")
        if p:
            self.s["crest"] = p
            self.crest_btn.setText("Escudo ✓")

    def pick_colors(self, it, btn):
        cols = list(it.get("colors") or self.s.get("colors") or CH.DEFAULT_COLORS)
        out = []
        for k, t in enumerate(("Zona pintada y etiqueta", "Luces")):
            c = QColorDialog.getColor(QColor(cols[k]), self, t)
            if not c.isValid():
                return
            out.append(c.name())
        it["colors"] = out
        btn.setText("Propios")

    def add_team(self):
        import graphics_engine as G
        import masks as M
        import product.cutout as PC
        from group_cutout_ui import GroupCutoutDialog
        p, _ = QFileDialog.getOpenFileName(self, "Foto del grupo", "", "Fotos (*.arw *.nef *.dng *.cr3 *.jpg *.jpeg "
                                           "*.png *.tif *.tiff *.heic)")
        if not p:
            return
        M.configure(os.path.join(self.cfg_dir, "modelos"))
        PC.configure(os.path.join(self.cfg_dir, "modelos"))
        if not PC.model_ready():
            QMessageBox.information(self, "Añadir equipo", "Falta el modelo de recorte (IS-Net): se descarga desde "
                                    "PRODUCT › Recorte.")
            return
        rgb = G.load_rgb(p, 3000)
        if rgb is None:
            return
        dlg = GroupCutoutDialog(self, rgb)
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            return
        path = G.cutout_path(self.cfg_dir, p, "group")
        G.save_cutout(dlg.result, path)
        import team_light as TL
        mp = os.path.splitext(path)[0] + "_mascara.png"
        TL._save(mp, np.clip(dlg.alpha() * 255 + 0.5, 0, 255).astype(np.uint8), "L")
        TS.add_team(self.s, path, "", p, src=p, mask=mp)
        self.fill()

    def open_other(self):
        p, _ = QFileDialog.getOpenFileName(self, "Abrir una serie de carteles", TS.folder_of(self.cfg_dir),
                                           "Serie (*.json)")
        if not p:
            return
        try:
            self.s = TS.load(p)
        except (OSError, ValueError):
            QMessageBox.warning(self, "Abrir serie", "No es una serie de carteles.")
            return
        for combo, key in ((self.kind, "kind"), (self.word, "word"), (self.size, "size")):
            combo.setCurrentIndex(max(0, combo.findData(self.s.get(key))))
        self.season.setText(self.s.get("season", "26/27"))
        self.fill()

    def remove(self, it):
        self.s["items"].remove(it)
        self.fill()

    def retouch(self, it):
        if not it.get("design") or not os.path.exists(it["design"]):
            self.update_all()
        if self.open_design and it.get("design"):
            TS.save(self.s, self.cfg_dir)
            self.accept()
            self.open_design(it["design"])

    def update_all(self):
        from PySide6.QtWidgets import QApplication
        self.common()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            TS.update_all(self.s, self.cfg_dir)
        finally:
            QApplication.restoreOverrideCursor()
        self.apply_btn.setText("Poner al día los carteles ✓")

    def export_all(self):
        import free_export_ui as FEU
        if not self.s["items"]:
            return
        if not FEU.ask(self, "graphics"):
            return
        folder = QFileDialog.getExistingDirectory(self, "Carpeta para los carteles")
        if not folder:
            return
        self.update_all()
        files = TS.export_all(self.s, self.cfg_dir, folder)
        QMessageBox.information(self, "Exportar todos", f"{len(files)} carteles en {folder}.")
