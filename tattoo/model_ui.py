"""«¿Dónde lo probamos?»: el cuerpo de PhootFlow, un escaneo, una figura de SCULPT o un objeto (Qt)."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QSlider, QStackedWidget, QVBoxLayout, QWidget)

import icons as I
import tattoo.model as TM
import workspaces.view_kit as VK
from tattoo import placement as PL
from tattoo import stage as S
from tattoo import store as TS
from textos import claro

KINDS = (("body", "Cuerpo", "move", "Hombre o mujer, con su talla y su postura."), ("scan", "Escaneo", "lock", "El brazo o la pierna de verdad, hecho con fotos. Privado."),
         ("character", "Personaje", "spark", "Una figura hecha en SCULPT."), ("object", "Objeto", "part3d", "Una prótesis, piel de práctica o cualquier pieza."))
FILES = "Modelos 3D (*.glb *.gltf *.obj *.stl *.ply *.3mf *.fbx)"


class _Load(QObject):
    step = Signal(int, int)
    done = Signal(str)


class ModelDialog(QDialog):
    """Al aceptar, el modelo ya está en `doc["bodymaps"]` y es `self.map`."""

    def __init__(self, cfg: str, doc: dict, parent=None):
        super().__init__(parent)
        self.cfg, self.doc, self.map, self.kind, self.scan = cfg, doc, None, "body", False
        self._cancel = threading.Event()
        self._job: _Load | None = None
        self.setWindowTitle("¿Dónde lo probamos?")
        self.setMinimumWidth(640)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(12)
        t = QLabel("¿Dónde lo probamos?")
        t.setObjectName("h1")
        v.addWidget(t)
        g = QGridLayout()
        g.setSpacing(10)
        self.cards = {}
        for i, (k, name, icon, text) in enumerate(KINDS):
            b = QPushButton(f"  {name}\n  {text}")
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setIcon(I.icon(icon, 22))
            b.setMinimumHeight(56)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _=False, x=k: self.choose(x))
            self.cards[k] = b
            g.addWidget(b, i // 2, i % 2)
        v.addLayout(g)
        self.stack = QStackedWidget()
        v.addWidget(self.stack)
        self.stack.addWidget(self._body())
        self.stack.addWidget(self._file())
        self.private = VK.note("Privado · solo en este PC. No se sube, no se comparte y no se copia al duplicar el proyecto. Lo borras cuando quieras.", "warn")
        v.addWidget(self.private)
        self.adult = QCheckBox("Es una persona adulta")
        self.adult.toggled.connect(self._sync)
        v.addWidget(self.adult)
        self.say = VK.note("", "muted")
        v.addWidget(self.say)
        self.bar = QProgressBar()
        self.bar.hide()
        v.addWidget(self.bar)
        h = QHBoxLayout()
        h.addStretch(1)
        self.b_no = VK.button("Cancelar", "ghost")
        self.b_no.clicked.connect(self.reject)
        self.b_ok = VK.button("Continuar", "primary")
        self.b_ok.clicked.connect(self.go)
        self.b_ok.setDefault(True)
        h.addWidget(self.b_no)
        h.addWidget(self.b_ok)
        v.addLayout(h)
        self.choose("body")

    def _body(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self.sex = QComboBox()
        self.sex.addItem("Mujer", "female")
        self.sex.addItem("Hombre", "male")
        self.tall = QDoubleSpinBox(decimals=0, minimum=140, maximum=215, value=165, suffix=" cm")
        self.sex.currentIndexChanged.connect(lambda i: self.tall.setValue((165, 178)[i]))
        self.weight, self.muscle = self._slider(), self._slider()
        f.addRow("Cuerpo", self.sex)
        f.addRow("Altura", self.tall)
        f.addRow("Peso", self._ends("Delgado", self.weight, "Grueso"))
        f.addRow("Músculo", self._ends("Poco", self.muscle, "Mucho"))
        return w

    @staticmethod
    def _slider() -> QSlider:
        s = QSlider(Qt.Horizontal)
        s.setRange(0, 100)
        s.setValue(50)
        return s

    @staticmethod
    def _ends(a: str, s: QSlider, b: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(VK.note(a, "muted"))
        h.addWidget(s, 1)
        h.addWidget(VK.note(b, "muted"))
        return w

    def _file(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self.figure = QComboBox()
        self.figure.activated.connect(self._sync)
        self.path = QLineEdit()
        self.path.setPlaceholderText("Elige el archivo del modelo")
        self.path.textChanged.connect(self._sync)
        b = VK.button("Buscar…", "ghost", "folder")
        b.clicked.connect(self._browse)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.path, 1)
        h.addWidget(b)
        self.units = QComboBox()
        self.units.addItem("Elige una", "")
        for k, n in S.UNITS.items():
            self.units.addItem(n, k)
        self.units.activated.connect(self._sync)
        f.addRow("Figura", self.figure)
        f.addRow("Archivo", row)
        self.b_scan = VK.button("Escanearlo ahora con el móvil…", "ghost", "part3d")
        self.b_scan.clicked.connect(self._scan)
        f.addRow("", self.b_scan)
        f.addRow("Sus medidas están en", self.units)
        self.form = f
        return w

    # ------------------------------------------------------------------
    def choose(self, kind: str) -> None:
        self.kind = kind
        self.cards[kind].setChecked(True)
        self.stack.setCurrentIndex(0 if kind == "body" else 1)
        self.private.setVisible(kind == "scan")
        self.adult.setVisible(kind in ("scan", "character"))
        self.form.setRowVisible(0, kind == "character")
        self.form.setRowVisible(self.b_scan, kind in ("scan", "object"))
        if kind == "character" and not self.figure.count():
            self.figure.addItem("De un archivo", "")
            from sculpt import store as SS
            for r in SS.listing(self.cfg):
                if r["state"] == "ok":
                    self.figure.addItem(r["name"], r["id"])
        self._ask_units(False)
        self._sync()

    def _ask_units(self, on: bool) -> None:
        self.form.setRowVisible(self.units, on)
        if not on:
            self.units.setCurrentIndex(0)

    def _scan(self) -> None:
        self.scan = True                                                                     # lo abre quien ha llamado, ya sin esta ventana delante
        self.reject()

    def _browse(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Elegir el modelo", os.path.dirname(self.path.text()), FILES)
        if p:
            self._ask_units(False)
            self.path.setText(p)

    def _sync(self, *_a) -> None:
        fig = self.kind == "character" and self.figure.currentData()
        self.form.setRowVisible(1, not fig)
        ok, text = True, ""
        if self.kind == "body":
            from body3d import source as BS
            text = "El cuerpo de PhootFlow es siempre de una persona adulta."
            if not BS.ready():
                text += " La primera vez se descargan sus archivos de MakeHuman (libres, unos 45 MB); después ya no hace falta internet."
        else:
            if not (fig or os.path.isfile(self.path.text())):
                ok = False
            if self.kind != "object" and not self.adult.isChecked():
                ok, text = False, PL.ADULTS
            elif self.form.isRowVisible(self.units) and not self.units.currentData():
                ok, text = False, "Este archivo no dice en qué unidad están sus medidas. Elígela: de eso depende el tamaño del tatuaje."
        self.say.setText(text)
        self.b_ok.setEnabled(ok and self._job is None)

    def go(self) -> None:
        if self.kind == "body":
            from body3d import source as BS
            if not BS.ready():
                self._download()
                return
        try:
            self._add()
        except (PL.SurfaceError, ValueError, OSError, RuntimeError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        if self.map is not None:
            self.accept()

    def _add(self) -> None:
        if self.kind == "body":
            from tattoo import body as TB
            self.map = TB.add(self.doc, {"sex": self.sex.currentData(), "height_mm": self.tall.value() * 10, "weight": self.weight.value() / 100, "muscle": self.muscle.value() / 100})
            return
        if self.kind == "character" and self.figure.currentData():
            self.map = self._from_sculpt(self.figure.currentData(), self.figure.currentText())
            return
        path, units = self.path.text(), self.units.currentData() or None
        if not units:
            _sc, info = S.read_model(path)
            if info.get("asked"):
                self._ask_units(True)
                self._sync()
                return
        if self.kind == "scan":
            self.map = TS.add_scan(self.cfg, self.doc, path, self.adult.isChecked(), units)
        else:
            self.map = PL.add_map(self.doc, path, self.kind, self.adult.isChecked())
            if units:
                self.map["units"] = units

    def _from_sculpt(self, pid: str, name: str) -> dict:
        """La figura tal como está hoy, copiada dentro del proyecto."""
        from render3d import scene_glb as SG
        from sculpt import store as SS
        if not self.adult.isChecked():
            raise PL.SurfaceError(PL.ADULTS)
        from sculpt.scene import scene
        folder = os.path.join(TS.project_dir(self.cfg, self.doc["id"]), "modelos")
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(folder, TM.new_id("f") + ".glb")
        SG.export(out, scene(SS.open(self.cfg, pid)[0]), name)
        return PL.add_map(self.doc, out, "character", True, name)

    # ------------------------------------------------------------------ la descarga
    def _download(self) -> None:
        from body3d import source as BS
        self._job = job = _Load(self)
        self.bar.show()
        self.bar.setRange(0, 0)
        self.say.setText("Descargando el cuerpo… Solo esta vez.")
        self.b_ok.setEnabled(False)
        job.step.connect(lambda a, b: (self.bar.setRange(0, b), self.bar.setValue(a)))
        job.done.connect(self._downloaded)

        def run():
            try:
                BS.install(progress=job.step.emit, cancelled=self._cancel.is_set)
                text = "" if BS.ready() else "La descarga no se ha completado. Vuelve a intentarlo."
            except Exception as e:  # noqa: BLE001 — sin red, disco lleno…: se dice y se puede repetir
                text = str(e) or "No se ha podido descargar."
            job.done.emit(text)
        threading.Thread(target=run, daemon=True).start()

    def _downloaded(self, error: str) -> None:
        self._job = None
        self.bar.hide()
        self._sync()
        if self._cancel.is_set():
            return
        if error:
            self.say.setText(error)
        else:
            QTimer.singleShot(0, self.go)

    def reject(self) -> None:
        self._cancel.set()
        super().reject()
