"""ACADEMY F1 · «Desde un tutorial…»: pegar texto y URL y ver el borrador de receta (academy/analyzer.py).

Nada se descarga ni se ejecuta: la URL solo se guarda limpia. Cada paso dice si la herramienta está identificada
(cita literal), inferida (con el motivo) o es desconocida (queda como paso manual). «Usar este borrador» lo pasa al
editor de recetas, que lo deja como importado y sin revisar.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from academy import analyzer as AZ
from actions import registry as R

STATUS_TEXT = {AZ.IDENTIFIED: "Identificado", AZ.INFERRED: "Inferido", AZ.UNKNOWN: "Desconocido"}


class AnalyzeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.draft: AZ.Draft | None = None
        self.setWindowTitle("Academy · Receta desde un tutorial")
        self.resize(860, 640)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        h = QLabel("Receta desde un tutorial")
        h.setObjectName("h1")
        v.addWidget(h)
        note = QLabel("Pega lo que tengas del tutorial (la descripción, tus notas o su transcripción) y su enlace. "
                      "PhootFlow no descarga nada: busca en el texto herramientas que existen y números con unidad, "
                      "y te propone un borrador que tienes que revisar.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        self.url = QLineEdit()
        self.url.setPlaceholderText("Enlace del tutorial (opcional)")
        self.title = QLineEdit()
        self.title.setPlaceholderText("Título (opcional)")
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("1. Abre la foto…\n2. Sube la exposición +0,7 EV…")
        v.addWidget(self.url)
        v.addWidget(self.title)
        v.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.b_go = QPushButton("Analizar")
        self.b_go.clicked.connect(self.run)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        row.addWidget(self.b_go)
        row.addWidget(self.summary, 1)
        v.addLayout(row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["PASO", "ESTADO", "HERRAMIENTA", "POR QUÉ"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        hh = self.table.horizontalHeader()
        for i in range(3):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        v.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        cancel = QPushButton("Cancelar")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        self.b_use = QPushButton("Usar este borrador")
        self.b_use.setObjectName("primary")
        self.b_use.setEnabled(False)
        self.b_use.clicked.connect(self.accept)
        bottom.addWidget(cancel)
        bottom.addWidget(self.b_use)
        v.addLayout(bottom)

    def run(self) -> None:
        self.draft = AZ.analyze(self.text.toPlainText(), self.url.text(), self.title.text())
        rows = self.draft.rows
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            a = R.get(r["action"]) if r["action"] else None
            cells = [r["quote"][:90], f"{STATUS_TEXT[r['status']]} · {round(r['confidence'] * 100)} %",
                     a.name if a else "Paso manual", r["reason"]]
            for j, t in enumerate(cells):
                it = QTableWidgetItem(t)
                it.setToolTip(r["quote"] if j == 0 else t)
                self.table.setItem(i, j, it)
        c = self.draft.counts()
        self.summary.setText(f"{c[AZ.IDENTIFIED]} identificados · {c[AZ.INFERRED]} inferidos · "
                             f"{c[AZ.UNKNOWN]} desconocidos. Revisa cada paso antes de usar la receta.")
        self.b_use.setEnabled(bool(rows))


def ask(parent=None) -> AZ.Draft | None:
    dlg = AnalyzeDialog(parent)
    return dlg.draft if dlg.exec() == QDialog.Accepted else None
