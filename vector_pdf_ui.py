"""VECTOR: diálogo «Exportar PDF…» para la ventana (VectorView).

La ventana solo tiene que llamar a `export_dialog(view)` desde su menú o su panel de exportación. Sin estilos
propios: hereda el tema de la ventana. El motor es `vector_pdf`.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox)

import color_cmyk as CC

import vector_pdf as VP
from textos import claro

_last = {"what": "all", "bleed": 0.0, "marks": False, "res": 300, "cmyk": False, "icc": ""}


class PdfDialog(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view, self.doc = view, view.doc
        self.setWindowTitle("Exportar PDF")
        f = QFormLayout(self)
        self.what = QComboBox()
        self.what.addItem("Todas las mesas de trabajo", "all")
        cur = view.canvas.current_artboard()
        self.current = cur
        if cur >= 0:
            self.what.addItem(f"Solo «{self.doc['artboards'][cur].get('name', 'Mesa')}»", "current")
        self.what.setCurrentIndex(max(0, self.what.findData(_last["what"])))
        self.bleed = QDoubleSpinBox()
        self.bleed.setRange(0, 50)
        self.bleed.setDecimals(1)
        self.bleed.setSuffix(" mm")
        self.bleed.setValue(_last["bleed"])
        self.bleed.setToolTip("Lo que sale de la mesa se imprime hasta aquí y se corta en el borde de la mesa")
        self.marks = QCheckBox("Marcas de corte")
        self.marks.setChecked(_last["marks"])
        self.res = QSpinBox()
        self.res.setRange(72, 1200)
        self.res.setSuffix(" ppp")
        self.res.setValue(_last["res"])
        self.res.setToolTip("Solo para lo que va como imagen: fotos, pintura y capas con opacidad, máscara o fusión")
        self.cmyk = QCheckBox("CMYK (sin perfil, conversión simple; con el de la imprenta, color exacto)")
        self.cmyk.setChecked(_last["cmyk"])
        self.icc = _last["icc"] if CC.is_cmyk_profile(_last["icc"]) else ""
        self.icc_btn = QPushButton("Perfil de la imprenta (ICC)…")
        self.icc_btn.setToolTip("El perfil CMYK que te da la imprenta (FOGRA, GRACoL…): convierte colores, "
                                "degradados y fotos; los grises y el negro del texto quedan en solo K")
        self.icc_btn.clicked.connect(self._pick_icc)
        self.icc_clear = QPushButton("Quitar")
        self.icc_clear.clicked.connect(lambda: self._set_icc(""))
        self.icc_lbl = QLabel()
        self.icc_lbl.setObjectName("muted")
        self.icc_lbl.setWordWrap(True)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(280, 200)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        f.addRow("Páginas", self.what)
        f.addRow("Sangrado", self.bleed)
        f.addRow("", self.marks)
        f.addRow("Resolución de imágenes", self.res)
        f.addRow("", self.cmyk)
        ir = QHBoxLayout()
        ir.addWidget(self.icc_btn)
        ir.addWidget(self.icc_clear)
        ir.addStretch(1)
        f.addRow("", ir)
        f.addRow("", self.icc_lbl)
        f.addRow(self.preview)
        f.addRow(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Exportar…")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.what.currentIndexChanged.connect(self._update)
        self.bleed.valueChanged.connect(self._update)
        self.marks.toggled.connect(self._update)
        self.cmyk.toggled.connect(self._update)
        self._update()

    def _set_icc(self, path: str) -> None:
        self.icc = path
        self._update()

    def _pick_icc(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Perfil de la imprenta", "", "Perfiles ICC (*.icc *.icm)")
        if not path:
            return
        if not CC.is_cmyk_profile(path):
            QMessageBox.warning(self, "Perfil de la imprenta", "Ese archivo no es un perfil ICC CMYK.")
            return
        self._set_icc(path)

    def boards(self) -> list[int] | None:
        return [self.current] if self.what.currentData() == "current" else None

    def options(self) -> dict:
        cmyk = self.cmyk.isChecked()
        return {"boards": self.boards(), "bleed_mm": float(self.bleed.value()), "marks": self.marks.isChecked(),
                "res": int(self.res.value()), "cmyk": cmyk, "icc": self.icc if cmyk else ""}

    def _update(self, *_a) -> None:
        o = self.options()
        on = self.cmyk.isChecked()
        self.icc_btn.setEnabled(on)
        self.icc_clear.setEnabled(on and bool(self.icc))
        self.icc_lbl.setEnabled(on)
        self.icc_lbl.setText("Perfil: " + CC.icc_info(self.icc)["name"] if self.icc
                             else "Sin perfil: conversión simple.")
        pages = VP.pages_of(self.doc, o["boards"])
        if not pages:
            self.preview.setText("No hay nada que exportar")
            return
        try:
            img = VP.preview(self.doc, 0, o["boards"], o["bleed_mm"], o["marks"], px_per_mm=2.0)
            self.preview.setPixmap(QPixmap.fromImage(img).scaled(360, 240, Qt.KeepAspectRatio,
                                                                 Qt.SmoothTransformation))
        except Exception as e:  # noqa: BLE001
            self.preview.setText(f"Sin vista previa: {claro(e)}")
        sizes = sorted({f"{VP.px_to_mm(p[3]):.1f}×{VP.px_to_mm(p[4]):.1f} mm".replace(".", ",") for p in pages})
        txt = f"{len(pages)} página{'s' if len(pages) != 1 else ''} · {', '.join(sizes)} · {'CMYK' if o['cmyk'] else 'RGB'}, texto en contornos"
        if VP.has_raster(self.doc):
            txt += ". Fotos, pintura y capas con opacidad, máscara o fusión irán como imagen."
        self.note.setText(txt)


def export_dialog(view) -> str | None:
    """Pide opciones y archivo, exporta y avisa. → ruta escrita o None."""
    import free_export as FE
    import free_export_ui as FEU
    if FEU.deny(view, "vector", FE.PRINT, "El PDF de imprenta"):
        return None                       # versión gratuita (D-274)
    if not VP.pages_of(view.doc):
        view.canvas.message.emit("No hay nada que exportar")
        return None
    dlg = PdfDialog(view)
    if dlg.exec() != QDialog.Accepted:
        return None
    o = dlg.options()
    _last.update(what=dlg.what.currentData(), bleed=o["bleed_mm"], marks=o["marks"], res=o["res"], cmyk=o["cmyk"],
                 icc=dlg.icc)
    name = "".join(ch for ch in view.doc.get("name", "diseño") if ch not in '<>:"/\\|?*').strip() or "diseño"
    path, _ = QFileDialog.getSaveFileName(view, "Exportar PDF", os.path.join(os.path.expanduser("~"), name + ".pdf"),
                                          "PDF (*.pdf)")
    if not path:
        return None
    if not path.lower().endswith(".pdf"):
        path += ".pdf"
    try:
        rep = VP.export_pdf(view.doc, path, **o)
    except Exception as e:  # noqa: BLE001
        QMessageBox.warning(view, "Exportar PDF", f"No se pudo exportar:\n{claro(e)}")
        return None
    if rep.get("cmyk_note"):
        QMessageBox.warning(view, "Exportar PDF", rep["cmyk_note"])
    if not rep.get("ok"):
        QMessageBox.warning(view, "Exportar PDF", "El PDF se escribió pero tiene problemas:\n" + "\n".join(rep["errors"]))
    view.canvas.message.emit(f"PDF exportado: {rep['pages']} página{'s' if rep['pages'] != 1 else ''} · {path}")
    return path
