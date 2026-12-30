"""FASHION · ventana «Enviar a DTF» (fase 5). La lógica está en `fashion_dtf.py`; aquí solo se elige qué zonas, a qué
trabajo de WS-DTF y cuántas copias. Estilo de docs/estilo_comun.md: tokens de `theme.py`, objectName de `theme.QSS`,
`icons.icon()`; ninguna hoja de estilo propia."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QSpinBox, QVBoxLayout)

import fashion_design as DZ
import fashion_dtf as FX
import fashion_doc as FD
import theme as T
from icons import icon
from textos import claro, coma

TECH_NAMES = {"screen": "Serigrafía", "embroidery": "Bordado", "sublimation": "Sublimación"}

THUMB = 96                 # px del lado de la miniatura de cada zona
THUMB_DPI = 25.0           # basta para verla; el PNG de verdad sale a los ppp elegidos


@T.picture
def _thumb(img: QImage) -> QPixmap:
    """Miniatura sobre un cuadro de dos tonos de la interfaz (para ver el blanco y la transparencia)."""
    pm = QPixmap(THUMB, THUMB)
    pm.fill(QColor(T.either(T.SURFACE_2, "MUTED")))            # de día, cuadros oscuros: el arte blanco se perdía
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    step = 8
    for y in range(0, THUMB, step):
        for x in range(0, THUMB, step):
            if (x // step + y // step) % 2:
                p.fillRect(x, y, step, step, QColor(T.either(T.SURFACE_3, "FAINT")))
    s = img.scaled(THUMB - 8, THUMB - 8, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p.drawImage((THUMB - s.width()) // 2, (THUMB - s.height()) // 2, s)
    p.end()
    return pm


class SendDialog(QDialog):
    """Elige las zonas y el trabajo. `result_job` y `result_zones` quedan rellenos al aceptar (lo hace quien llama
    con `send`, para poder mostrar el error en esta misma ventana)."""

    NEW = "__new__"

    def __init__(self, cfg_dir: str, doc: dict, g: dict, defn: dict, parent=None):
        super().__init__(parent)
        self.cfg_dir, self.doc, self.g, self.defn = cfg_dir, doc, g, defn
        self.result_job = None
        self.result_zones = []
        self.setWindowTitle("Enviar a DTF")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        t = QLabel(f"Enviar «{g['name']}» a DTF PRODUCTION")
        t.setObjectName("h1")
        v.addWidget(t)
        m = QLabel("Cada zona con arte sale como PNG transparente a tamaño real, compuesta desde sus capas y recortada "
                   "a la costura. El espejo, la tinta blanca y las planchas se deciden en DTF con el perfil del RIP.")
        m.setObjectName("muted")
        m.setWordWrap(True)
        v.addWidget(m)

        pieces = FD.garment_pieces(g, defn)
        self.by_id = {p["id"]: p for p in pieces}
        self.zones = FX.inked(g, pieces)
        self.list = QListWidget()
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setSpacing(2)
        for z in self.zones:
            piece = self.by_id[z["piece"]]
            img = FX.render_zone(self.g, piece, dict(z), THUMB_DPI)
            w, h = z["bbox"][2] - z["bbox"][0], z["bbox"][3] - z["bbox"][1]
            text = f"{z['name']}\n{z['detail']}\n{FX.describe_position(z, piece)}"
            low = FX.zone_min_dpi(g, z)
            if low and low < 299.5:                 # el mismo aviso que la ficha técnica
                text += f"\n{'⚠ ' if low < 150 else ''}Una imagen queda a {low:.0f} ppp a este tamaño (conviene 300)"
            gone = [L["name"] for L in g.get("layers", []) if L["id"] in z["layers"] and DZ.art_missing(L)]
            if gone:
                text += "\n⚠ Falta la imagen de " + ", ".join(f"«{n}»" for n in gone)
            old = [L["name"] for L in g.get("layers", []) if L["id"] in z["layers"] and DZ.original_changed(L)]
            if old:
                text += "\nEl original de " + ", ".join(f"«{n}»" for n in old) + " ha cambiado: se envía la copia de antes"
            tech = FX.zone_tech(g, z)
            if tech not in (None, "dtf"):     # arte marcado para serigrafía o bordado: se ve, sin marcar
                text += f"\nTécnica elegida: {TECH_NAMES.get(tech, tech)} (no se envía salvo que la marques)"
            it = QListWidgetItem(QIcon(_thumb(img)), text)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if tech in (None, "dtf") else Qt.Unchecked)
            it.setData(Qt.UserRole, z["id"])
            it.setToolTip(f"{coma(w / 10):.1f} × {coma(h / 10):.1f} cm")
            self.list.addItem(it)
        if not self.zones:
            e = QLabel("Esta prenda no tiene arte. Añade imágenes, texto, formas o ribetes en la pestaña Arte.")
            e.setObjectName("empty")
            e.setWordWrap(True)
            v.addWidget(e)
        else:
            v.addWidget(self.list, 1)
            row = QHBoxLayout()
            self.all = QCheckBox("Todas las zonas")
            self.all.setChecked(all(self.list.item(i).checkState() == Qt.Checked for i in range(self.list.count())))
            self.all.toggled.connect(lambda on: [self.list.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)
                                                 for i in range(self.list.count())])
            row.addWidget(self.all)
            row.addStretch(1)
            v.addLayout(row)

        f = QFormLayout()
        f.setHorizontalSpacing(12)
        self.job = QComboBox()
        self.job.addItem(icon("plus"), "Trabajo nuevo", self.NEW)
        try:
            jobs = FX.open_jobs(cfg_dir)
        except Exception:  # noqa: BLE001 — el almacén de DTF ilegible no impide crear uno nuevo
            jobs = []
        for j in jobs:
            client = f" · {j['client']}" if j.get("client") else ""
            self.job.addItem(icon("layers"), f"{j['name']}{client} ({j['designs']} diseños)", j["id"])
        self.job.currentIndexChanged.connect(self._job_changed)
        f.addRow("Trabajo", self.job)
        self.name = QLineEdit(f"{doc.get('name', 'Fashion')} · {g['name']}")
        f.addRow("Nombre", self.name)
        self.qty = QSpinBox()
        self.qty.setRange(1, 10000)
        self.qty.setSuffix(" por zona")
        f.addRow("Copias", self.qty)
        self.dpi = QComboBox()
        for d in (300, 360, 600):
            self.dpi.addItem(f"{d} ppp", float(d))
        f.addRow("Resolución", self.dpi)
        v.addLayout(f)
        self.open_after = QCheckBox("Abrir el trabajo en DTF PRODUCTION al terminar")
        self.open_after.setChecked(True)
        v.addWidget(self.open_after)
        self.err = QLabel("")
        self.err.setObjectName("warn")
        self.err.setWordWrap(True)
        self.err.hide()
        v.addWidget(self.err)

        bb = QDialogButtonBox()
        self.ok = bb.addButton("Enviar a DTF", QDialogButtonBox.AcceptRole)
        self.ok.setObjectName("primary")
        self.ok.setEnabled(bool(self.zones))
        cancel = bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        cancel.setObjectName("ghost")
        bb.accepted.connect(self._send)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _job_changed(self) -> None:
        new = self.job.currentData() == self.NEW
        self.name.setEnabled(new)
        self.qty.setRange(1 if new else 0, 10000)      # 0 = no tocar las copias que ya se pidieron
        self.qty.setSpecialValueText("" if new else "Las que ya tiene cada zona")
        self.qty.setValue(1 if new else 0)

    def selected(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]

    def _send(self) -> None:
        sel = self.selected()
        if not sel:
            self.err.setText("Elige al menos una zona.")
            self.err.show()
            return
        job_id = self.job.currentData()
        self.setCursor(Qt.WaitCursor)
        try:
            self.result_job, self.result_zones = FX.send(
                self.cfg_dir, self.doc, self.g, self.defn, selected=sel,
                job_id=None if job_id == self.NEW else job_id, job_name=self.name.text(),
                qty=self.qty.value() or None, dpi=self.dpi.currentData())
        except Exception as e:  # noqa: BLE001 — se enseña aquí mismo y se puede volver a intentar
            self.unsetCursor()
            self.err.setText(f"No se pudo enviar: {claro(e)}")
            self.err.show()
            return
        self.unsetCursor()
        gone = FX.leftovers(self.result_job, self.doc, self.g)
        if gone and QMessageBox.question(
                self, "Enviar a DTF", "En el trabajo queda arte que ya no está en la prenda:\n"
                + "\n".join(f"• {d['name']} ({d['qty']} {'copia' if d['qty'] == 1 else 'copias'})" for d in gone[:8])
                + "\n\n¿Quitarlo del trabajo? Si no, se imprimirá.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes:
            FX.drop_leftovers(self.cfg_dir, self.result_job, self.doc, self.g)
        self.accept()
