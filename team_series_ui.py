"""«Un cartel por equipo» (GRAPHICS): la tabla de la serie «Equipo de la temporada» (`team_series`).

Arriba lo común (cancha, escudo, temporada, palabra, medida): cambiarlo rehace todos. Una fila por equipo: el recorte,
la categoría (la escribe quien la sabe; vacía = «EQUIPO n») y sus colores. «Añadir equipo…» recorta una foto de grupo
con «Recortar el equipo» (pincel incluido); «Retocar» abre ese cartel en GRAPHICS para tocarlo suelto; «Exportar
todos» saca uno por cartel con el nombre de la categoría. Sin nombres de personas en archivos ni textos."""
from __future__ import annotations

import os

import numpy as np

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QColorDialog, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QDoubleSpinBox, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTabWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import champions as CH
import icons as I
import team_series as TS

SIZE_NAMES = {"wide": "Cartel 40 × 30 (4:3)", "screen": "Pantalla 4:3", "square": "Cuadrado", "portrait": "4:5",
              "story": "Historia", "poster": "Cartel A3"}
# zona libre de las historias: Meta no publica una cifra oficial; las guías de anuncios dicen ≈ 14 % arriba y 20 %
# abajo (D-426). Es un ajuste de la serie, apagado por defecto: con él, todo baja y el equipo se queda por encima.
SAFE_DEFAULT = {"top": 0.14, "bottom": 0.20}
SAFE_TIP = ("Deja libre arriba y abajo lo que tapan el nombre, la barra y la respuesta en una historia de Instagram "
            "(solo en historia, 4:5, cuadrado y A3). Meta no da una medida oficial: se usa la de las guías de "
            "anuncios, 14 % arriba y 20 % abajo")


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
        self.season.setFixedWidth(76)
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
        self.safe_btn = QPushButton()
        self.safe_btn.setCheckable(True)
        self.safe_btn.setToolTip(SAFE_TIP)
        self.safe_btn.toggled.connect(self._safe_toggled)
        self._sync_safe()
        for lab, w in (("Cancha", self.kind), ("Temporada", self.season), ("Texto grande", self.word),
                       ("Medida", self.size)):
            top.addWidget(QLabel(lab))
            top.addWidget(w)
        top.addWidget(self.crest_btn)
        top.addWidget(self.safe_btn)
        self.bg_btn = QPushButton("Fondo ✓" if self.s.get("bg_image") else "Fondo…")
        self.bg_btn.setToolTip("El fondo de todos los carteles: el pintado o una imagen tuya")
        self.bg_btn.clicked.connect(lambda: self.pick_bg(None))
        top.addWidget(self.bg_btn)
        top.addStretch(1)
        lay.addLayout(top)
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(["Equipo", "Categoría", "Línea aparte", "Letra ×", "Alto %", "Hueco",
                                              "Filas", "Mover %", "Estilo", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(9, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(64)
        self.table.setColumnWidth(0, 92)
        self.table.setIconSize(QSize(80, 60))
        self._thumbs: dict = {}
        for c, w in ((1, 130), (2, 112), (3, 74), (4, 104), (5, 60), (6, 200), (7, 76), (8, 120)):
            self.table.setColumnWidth(c, w)
        import team_series_style_ui as TSU
        self.tabs = QTabWidget()
        teams = QWidget()
        tv = QVBoxLayout(teams)
        tv.setContentsMargins(0, 6, 0, 0)
        tv.addWidget(self.table, 1)
        self.empty = QLabel("Todavía no hay equipos. Pulsa «Añadir equipo…» y elige su foto de grupo, o «Recortar varias…» para traerlos todos.")
        self.empty.setObjectName("muted")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        tv.addWidget(self.empty, 1)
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
        self.apply_btn.clicked.connect(self.update_all_bg)
        self._update_job = None
        exp = self.exp_btn = QPushButton("Exportar todos…")
        exp.setObjectName("primary")
        exp.clicked.connect(self.export_all)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        for b in (add, self.many_btn):
            bot.addWidget(b)
        note = QLabel("En negrita y en violeta, lo propio de ese equipo. Si cambias el estilo de todos, eso se respeta.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        bot.addWidget(note, 1)
        bot.addWidget(self.apply_btn)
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
        import team_series_style_ui as TSU
        self.table.setRowCount(len(self.s["items"]))
        self.table.setVisible(bool(self.s["items"]))
        self.empty.setVisible(not self.s["items"])
        for b in (self.apply_btn, self.exp_btn):
            b.setEnabled(bool(self.s["items"]))
        for r, it in enumerate(self.s["items"]):
            th = QTableWidgetItem()
            icon = self._thumb(it)
            if icon is not None:
                th.setIcon(icon)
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
            lw = QDoubleSpinBox()
            lw.setRange(0.5, 2.5)
            lw.setSingleStep(0.05)
            lw.setDecimals(2)
            lw.setToolTip("Anchura de letra de la palabra en este equipo (1,00 = la de todos)")
            lw.setValue(float(it.get("letter_w") or 1.0))
            lw.valueChanged.connect(lambda v, it=it, r=r: self._own(r, it, "letter_w",
                                                                    None if abs(v - 1) < 1e-6 else round(v, 2)))
            self.table.setCellWidget(r, 3, lw)
            cap = QDoubleSpinBox()
            cap.setRange(0, 60)
            cap.setSingleStep(0.5)
            cap.setDecimals(1)
            cap.setSpecialValueText("De todos")
            cap.setToolTip("Alto de las mayúsculas de la palabra en este equipo, en % del alto del cartel (sin contar "
                           "acentos). «De todos» = el del estilo de todos. Con él puesto, la palabra se estrecha para "
                           "caber y no baja")
            cap.setValue(float(it.get("cap") or 0) * 100)
            cap.valueChanged.connect(lambda v, it=it, r=r: self._own(r, it, "cap", round(v / 100, 4) if v else None))
            self.table.setCellWidget(r, 4, cap)
            gp = it.get("gap") or {}
            ga = QSpinBox()
            ga.setRange(0, 20)
            ga.setSpecialValueText("—")
            ga.setToolTip("Un hueco mayor detrás de esa letra de la palabra (para que quepa algo entre dos letras); "
                          "— = sin hueco")
            ga.setValue(int(gp.get("after") or 0))
            ga.valueChanged.connect(lambda v, it=it, r=r: self._own(
                r, it, "gap", {"after": v, "em": round(float((it.get("gap") or {}).get("em") or 0.10), 3)}
                if v else None))
            self.table.setCellWidget(r, 5, ga)
            dx = QDoubleSpinBox()
            dx.setRange(-30, 30)
            dx.setSingleStep(0.5)
            dx.setDecimals(1)
            dx.setToolTip("Desplazar el equipo a la izquierda (−) o a la derecha (+), en % del ancho")
            dx.setValue(float(it.get("team_dx") or 0.0) * 100)
            dx.valueChanged.connect(lambda v, it=it, r=r: self._own(r, it, "team_dx", round(v / 100, 4) if v else None))
            self.table.setCellWidget(r, 7, dx)
            rows = self._rows_combo(r, it)
            self.table.setCellWidget(r, 6, rows)
            for w, k in ((lw, "letter_w"), (cap, "cap"), (ga, "gap"), (rows, "cut"), (dx, "team_dx")):
                f = w.font()
                f.setBold(k in self._own_keys(it))
                w.setFont(f)
            self._state(r, it)
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(3)

            def small(name, ic, tip):                     # cuatro con texto no caben: icono con su nombre
                b = QPushButton()
                b.setObjectName("flat")
                b.setIcon(I.icon(ic, 18))
                b.setIconSize(QSize(18, 18))
                b.setFixedSize(30, 34)
                b.setAccessibleName(name)
                b.setToolTip(f"{name}. {tip}")
                return b
            cb = small("Colores", "palette", "Los colores de este equipo: los de la serie o propios")
            cb.clicked.connect(lambda _=False, it=it, cb=cb, r=r: (self.pick_colors(it, cb), self._state(r, it)))
            h.addWidget(cb)
            rev = small("Revisar", "warn" if it.get("review") else "mask",
                        "Abre el recorte con el pincel" + (": aún sin revisar" if it.get("review") else ""))
            rev.setEnabled(bool(it.get("src") and it.get("mask")))
            rev.clicked.connect(lambda _=False, it=it: self.review(it))
            h.addWidget(rev)
            ret = small("Retocar", "edits", "Abre el cartel en GRAPHICS")
            ret.setEnabled(bool(self.open_design))
            ret.clicked.connect(lambda _=False, it=it: self.retouch(it))
            rm = small("Quitar", "trash", "Deja de estar en la serie; su cartel no se borra")
            rm.clicked.connect(lambda _=False, it=it: self.remove(it))
            h.addWidget(ret)
            h.addWidget(rm)
            self.table.setCellWidget(r, 9, box)

    def _rows_combo(self, r: int, it: dict) -> QComboBox:
        """Filas de la palabra en vertical: como venga mejor, en una, o cortada tras una letra (D-426)."""
        word = TS.label(self.s, it).upper()
        letters = [c for c in word if c != " "]
        cb = QComboBox()
        cb.setToolTip("En historia, 4:5, cuadrado y A3: la palabra en una fila o en dos, y dónde se corta. «Como "
                      "venga mejor» = una larga se corta por un espacio o un prefijo (PRE…), nunca a mitad de palabra")
        cb.addItem("Como venga mejor", None)
        cb.addItem("En una fila", 0)
        for n in range(1, len(letters)):
            a, b = TS.word_rows(word, n)[0], TS.word_rows(word, n)[-1]
            cb.addItem(f"{a} | {b}", n)
        cur = it.get("cut")
        i = cb.findData(cur) if cur is not None else 0
        cb.setCurrentIndex(max(0, i))
        cb.currentIndexChanged.connect(lambda _i, it=it, r=r, cb=cb: self._own(r, it, "cut", cb.currentData()))
        return cb

    def _thumb(self, it: dict):
        """La miniatura del cartel (o el recorte, si aún no está montado), guardada por la fecha del archivo."""
        import team_series_style_ui as TSU
        p = it.get("design")
        if p and os.path.exists(p):
            key = (p, os.path.getmtime(p))
            if key not in self._thumbs:
                img = TSU.render_thumb(TS._design_of(it), 100)
                self._thumbs[key] = QIcon(QPixmap.fromImage(img)) if img is not None else None
            return self._thumbs[key]
        if it.get("cutout") and os.path.exists(it["cutout"]):
            return QIcon(QPixmap(it["cutout"]).scaled(100, 75, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        return None

    @staticmethod
    def _own_keys(it) -> set:
        return {k for k, _w in TS.ROW_OWN if TS.row_own({k: it.get(k)})}

    def _own(self, r: int, it: dict, key: str, value) -> None:
        if value is None:
            it.pop(key, None)
        else:
            it[key] = value
        w = self.table.cellWidget(r, {"letter_w": 3, "cap": 4, "gap": 5, "cut": 6, "team_dx": 7}[key])
        if w is not None:
            f = w.font()
            f.setBold(value is not None)
            w.setFont(f)
        self._state(r, it)

    def _state(self, r: int, it: dict) -> None:
        import team_series_style_ui as TSU
        kind, text = TSU.row_state(self.s, it)
        self.table.setCellWidget(r, 8, TSU.state_label(kind, text, lambda it=it: self.back_to_all(it)))

    def back_to_all(self, it: dict, ask: bool = True) -> None:
        """«Volver al de todos»: la fila deja lo suyo y su cartel olvida lo hecho a mano en la plantilla."""
        if ask and QMessageBox.question(
                self, "Volver al de todos",
                f"{TS.label(self.s, it)} deja lo suyo (lo movido, su letra, su alto, sus colores y lo retocado a mano "
                "en el cartel) y vuelve al estilo de todos.\n\nLo que añadiste al cartel (capas nuevas) se queda."
                ) != QMessageBox.Yes:
            return
        self.common()
        TS.clear_own(it)
        TS.reset_poster(self.s, it, self.cfg_dir)
        self.fill()

    def _sync_safe(self):
        on = bool(self.s.get("safe"))
        self.safe_btn.blockSignals(True)
        self.safe_btn.setChecked(on)
        self.safe_btn.blockSignals(False)
        sf = self.s.get("safe") or SAFE_DEFAULT
        self.safe_btn.setText(f"Zona libre {round(sf['top'] * 100)} % · {round(sf['bottom'] * 100)} %" if on
                              else "Zona libre de historias")

    def _safe_toggled(self, on: bool):
        """Dejar libre arriba y abajo lo que tapa Instagram en una historia (solo en las medidas verticales)."""
        if on:
            self.s["safe"] = dict(self.s.get("safe_last") or SAFE_DEFAULT)
        else:
            if self.s.get("safe"):
                self.s["safe_last"] = dict(self.s["safe"])
            self.s.pop("safe", None)
        self._sync_safe()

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
        btn.setToolTip("Colores. Este equipo tiene los suyos")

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
        it = TS.add_team(self.s, path, "", p, src=p, mask=mp)
        self.fill()
        self.new_team_notice(it)

    def new_team_notice(self, it: dict, ask: bool = True) -> bool:
        """«Un equipo nuevo»: si la serie ya tiene su estilo, el equipo entra con él; no hay que volver a aplicarlo."""
        if not self.s.get("style"):
            return False
        if ask:
            box = QMessageBox(QMessageBox.Information, "Un equipo nuevo",
                              "Entra ya con el estilo de todos.\n\nNo hay que volver a aplicarlo.", parent=self)
            ret = box.addButton("Retocar", QMessageBox.ActionRole)
            box.addButton("Vale", QMessageBox.AcceptRole)
            box.exec()
            if box.clickedButton() is ret:
                self.retouch(it)
        return True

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
        self._sync_safe()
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
        self.fill()

    def update_all_bg(self, sync: bool = False):
        """«Poner al día los carteles» en un hilo: el botón dice por cuál va y, pulsado otra vez, cancela (los ya
        hechos quedan al día; los demás, como estaban)."""
        import team_series_style_ui as TSU
        if self._update_job is not None:
            self._update_job.cancel()
            return
        self.common()
        ctx = TS.open_posters(self.s, "Puesto al día con la serie")
        ctx.__enter__()
        s, cfg = self.s, self.cfg_dir

        def progress(i, n, text):
            self.apply_btn.setText(f"Cancelar · {i} de {n}")

        def end(ok: bool):
            ctx.__exit__(None, None, None)
            self._update_job = None
            self.apply_btn.setText("Poner al día los carteles ✓" if ok else "Poner al día los carteles")
            self.fill()

        def fail(e):
            end(False)
            if not isinstance(e, TS.Cancelled):
                QMessageBox.warning(self, "Poner al día", f"No se pudieron poner al día: {e}")
        self.apply_btn.setText("Cancelar")
        self._update_job = TSU.run_job(self, lambda p, c: TS._update_all(s, cfg, p, c), lambda _r: end(True), fail,
                                       progress, sync)
        if sync:
            self._update_job = None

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
