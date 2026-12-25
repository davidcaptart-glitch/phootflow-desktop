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
                               QDoubleSpinBox, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTabWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import champions as CH
import team_series as TS

SIZE_NAMES = {"wide": "Cartel 40 × 30 (4:3)", "screen": "Pantalla 4:3", "square": "Cuadrado", "portrait": "4:5",
              "story": "Historia", "poster": "Cartel A3"}


class SeriesDialog(QDialog):
    def __init__(self, parent, cfg_dir: str, series: dict | None = None, open_design=None):
        super().__init__(parent)
        self.setWindowTitle("Un cartel por equipo")
        self.cfg_dir = cfg_dir
        self.s = series or TS.new()
        self.open_design = open_design            # función(ruta) para retocar uno en GRAPHICS
        self.resize(1100, 680)                    # cabe en una pantalla de 1366 × 768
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
        self.bg_btn = QPushButton("Fondo ✓" if self.s.get("bg_image") else "Fondo…")
        self.bg_btn.setToolTip("El fondo de todos los carteles: el pintado o una imagen tuya")
        self.bg_btn.clicked.connect(lambda: self.pick_bg(None))
        top.addWidget(self.bg_btn)
        top.addStretch(1)
        lay.addLayout(top)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Equipo", "Categoría (la escribes tú)", "Línea aparte", "Colores · letra · mover", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(92)
        self.table.setColumnWidth(0, 150)
        import team_series_style_ui as TSU
        self.tabs = QTabWidget()
        teams = QWidget()
        tv = QVBoxLayout(teams)
        tv.setContentsMargins(0, 6, 0, 0)
        tv.addWidget(self.table, 1)
        self.tabs.addTab(teams, "Equipos")
        self.style_page = TSU.StylePage(self)
        self.tabs.addTab(self.style_page, "Estilo de todos")
        self.tabs.currentChanged.connect(self._tab_changed)
        lay.addWidget(self.tabs, 1)
        bot = QHBoxLayout()
        other = QPushButton("Abrir otra serie…")
        other.clicked.connect(self.open_other)
        bot.addWidget(other)
        add = QPushButton("Añadir equipo…")
        add.clicked.connect(self.add_team)
        self.many_btn = QPushButton("Recortar varias…")
        self.many_btn.setToolTip("Elige varias fotos de grupo (o las de grupo de una carpeta de EVENTS) y se recortan "
                                 "seguidas; luego revisas cada una con «Revisar».")
        self.many_btn.clicked.connect(self.add_many)
        self.apply_btn = QPushButton("Poner al día los carteles")
        self.apply_btn.clicked.connect(self.update_all)
        exp = QPushButton("Exportar todos…")
        exp.setObjectName("primary")
        exp.clicked.connect(self.export_all)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        for b in (add, self.many_btn, self.apply_btn):
            bot.addWidget(b)
        bot.addStretch(1)
        bot.addWidget(exp)
        bot.addWidget(close)
        tv.addLayout(bot)
        self.fill()

    def _tab_changed(self, i: int) -> None:
        if self.tabs.widget(i) is self.style_page:
            self.common()
            if any(not it.get("design") or not os.path.exists(it["design"]) for it in self.s["items"]):
                self.update_all()
            self.style_page.reload()
        else:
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
            cbox = QWidget()
            ch = QHBoxLayout(cbox)
            ch.setContentsMargins(0, 0, 0, 0)
            cb = QPushButton("De la serie" if not it.get("colors") else "Propios")
            cb.clicked.connect(lambda _=False, it=it, cb=cb: self.pick_colors(it, cb))
            ch.addWidget(cb)
            lw = QDoubleSpinBox()
            lw.setRange(0.5, 2.5)
            lw.setSingleStep(0.05)
            lw.setDecimals(2)
            lw.setPrefix("Letra ×")
            lw.setToolTip("Anchura de letra de la palabra (1 = la normal)")
            lw.setValue(float(it.get("letter_w") or 1.0))
            lw.valueChanged.connect(lambda v, it=it: it.update(letter_w=round(v, 2)))
            ch.addWidget(lw)
            dx = QDoubleSpinBox()
            dx.setRange(-30, 30)
            dx.setSingleStep(0.5)
            dx.setDecimals(1)
            dx.setPrefix("Mover ")
            dx.setSuffix(" %")
            dx.setToolTip("Desplazar el equipo a la izquierda (−) o a la derecha (+), en % del ancho")
            dx.setValue(float(it.get("team_dx") or 0.0) * 100)
            dx.valueChanged.connect(lambda v, it=it: it.update(team_dx=round(v / 100, 4)))
            ch.addWidget(dx)
            cap = QDoubleSpinBox()
            cap.setRange(0, 60)
            cap.setSingleStep(0.5)
            cap.setDecimals(1)
            cap.setPrefix("Alto ")
            cap.setSuffix(" %")
            cap.setSpecialValueText("Alto auto")
            cap.setToolTip("Alto de las mayúsculas de la palabra, en % del alto del cartel (sin contar acentos). "
                           "Auto = el de la serie. Con él puesto, la palabra se estrecha para caber y no baja")
            cap.setValue(float(it.get("cap") or 0) * 100)
            cap.valueChanged.connect(lambda v, it=it: it.update(cap=round(v / 100, 4) if v else None))
            ch.addWidget(cap)
            gp = it.get("gap") or {}
            ga = QSpinBox()
            ga.setRange(0, 20)
            ga.setPrefix("Hueco tras ")
            ga.setSpecialValueText("Sin hueco")
            ga.setToolTip("Un hueco mayor detrás de esta letra de la palabra (para que quepa algo entre dos letras)")
            ga.setValue(int(gp.get("after") or 0))
            ge = QDoubleSpinBox()
            ge.setRange(0, 2)
            ge.setSingleStep(0.02)
            ge.setDecimals(2)
            ge.setSuffix(" em")
            ge.setToolTip("Cuánto hueco de más, en em (el ancho de una M)")
            ge.setValue(float(gp.get("em") or 0.10))

            def set_gap(_=None, it=it, ga=ga, ge=ge):
                it.update(gap={"after": ga.value(), "em": round(ge.value(), 3)} if ga.value() else None)
            ga.valueChanged.connect(set_gap)
            ge.valueChanged.connect(set_gap)
            ch.addWidget(ga)
            ch.addWidget(ge)
            self.table.setCellWidget(r, 3, cbox)
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            rev = QPushButton("Revisar" + (" •" if it.get("review") else ""))
            rev.setToolTip("Abre el recorte con el pincel" + (": aún sin revisar" if it.get("review") else ""))
            rev.setEnabled(bool(it.get("src") and it.get("mask")))
            rev.clicked.connect(lambda _=False, it=it: self.review(it))
            h.addWidget(rev)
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

    def pick_bg(self, it=None):
        """Fondo común (o de una fila, `it`): el pintado o una imagen propia; avisa si es pequeña para la medida."""
        from PySide6.QtWidgets import QMenu
        target = it if it is not None else self.s
        m = QMenu(self)
        own = m.addAction("Usar una imagen mía…")
        painted = m.addAction("El pintado de PhootFlow" if it is None else "El común de la serie")
        btn = self.bg_btn if it is None else None
        act = m.exec(btn.mapToGlobal(btn.rect().bottomLeft()) if btn else self.cursor().pos())
        if act is painted:
            target.pop("bg_image", None)
        elif act is own:
            p, _ = QFileDialog.getOpenFileName(self, "Imagen de fondo", "", "Imágenes (*.png *.jpg *.jpeg *.webp *.tif *.tiff)")
            if not p:
                return
            target["bg_image"] = p
            self.common()
            note = TS.bg_warning(p, self.s.get("size", "wide"))
            if note:
                QMessageBox.information(self, "Fondo", note)
        else:
            return
        if it is None:
            self.bg_btn.setText("Fondo ✓" if self.s.get("bg_image") else "Fondo…")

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

    # ------------------------------------------------------------------ varias seguidas
    def add_many(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        a1 = m.addAction("Elegir las fotos…")
        a2 = m.addAction("Las de grupo de una carpeta de EVENTS…")
        act = m.exec(self.many_btn.mapToGlobal(self.many_btn.rect().bottomLeft()))
        if act is a1:
            files, _ = QFileDialog.getOpenFileNames(self, "Fotos de grupo", "", "Fotos (*.arw *.nef *.dng *.cr3 *.jpg "
                                                    "*.jpeg *.png *.tif *.tiff *.heic)")
        elif act is a2:
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de la sesión")
            files = TS.group_photos(folder) if folder else []
            if folder and not files:
                QMessageBox.information(self, "Recortar varias", "No hay fotos de grupo en esa carpeta.")
        else:
            return
        if files:
            self.cut_many(files)

    def cut_many(self, files: list[str], sync: bool = False):
        """Recorta `files` una tras otra en un hilo; cada una entra como fila «por revisar»."""
        import threading
        import graphics_engine as G
        import masks as M
        import product.cutout as PC
        from PySide6.QtCore import QObject, Signal
        M.configure(os.path.join(self.cfg_dir, "modelos"))
        PC.configure(os.path.join(self.cfg_dir, "modelos"))
        if not PC.model_ready():
            QMessageBox.information(self, "Recortar varias", "Falta el modelo de recorte (IS-Net): se descarga desde "
                                    "PRODUCT › Recorte.")
            return
        out = os.path.join(G.designs_dir(self.cfg_dir), "recortes")
        os.makedirs(out, exist_ok=True)

        class _B(QObject):
            one = Signal(str, object)
            end = Signal()

        self._many_bridge = b = _B()
        b.one.connect(self._cut_one)
        b.end.connect(lambda: (self.many_btn.setEnabled(True), self.many_btn.setText("Recortar varias…")))
        self.many_btn.setEnabled(False)
        self._many_total, self._many_done = len(files), 0

        def run():
            for p in files:
                try:
                    res = TS.cut_photo(p, out)
                except Exception as e:  # noqa: BLE001 - una foto que falla no para las demás
                    res = e
                b.one.emit(p, res)
            b.end.emit()

        if sync:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    def _cut_one(self, path, res):
        self._many_done += 1
        self.many_btn.setText(f"Recortando {self._many_done} de {self._many_total}…")
        if not res or isinstance(res, Exception):
            return
        png, mask, m = res
        it = TS.add_team(self.s, png, "", path, src=path, mask=mask)
        it["review"] = True
        it["people"] = [m.get("people_in"), m.get("people")]
        self.fill()

    def review(self, it):
        """El recorte de esa fila con el pincel, partiendo de lo que ya tiene (no se recalcula)."""
        import graphics_engine as G
        import team_light as TL
        from group_cutout_ui import GroupCutoutDialog
        rgb = G.load_rgb(it["src"], 3000)
        if rgb is None:
            QMessageBox.warning(self, "Revisar", "No se encuentra la foto de partida.")
            return
        import cv2
        a = TL._read_l(it["mask"]).astype(np.float32) / 255
        if a.shape != rgb.shape[:2]:
            a = cv2.resize(a, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
        dlg = GroupCutoutDialog(self, rgb, base=a)
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            return
        import graphics_engine as G
        TS.set_row_cutout(it, dlg.result, os.path.join(G.designs_dir(self.cfg_dir), "recortes"))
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
