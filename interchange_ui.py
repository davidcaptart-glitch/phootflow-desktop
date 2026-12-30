"""Ventana sencilla del informe de formatos de otros programas (D-431). Provisional: la definitiva la dibuja la
sesión de diseño. Solo estilos comunes de theme.py (nombres de objeto `h`, `muted`, `warn`, `primary`)."""
from __future__ import annotations

from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from interchange import report as R


class ReportDialog(QDialog):
    def __init__(self, rep: R.Report, parent=None):
        super().__init__(parent)
        verb = "Abrir" if rep.direction == "open" else "Guardar"
        self.setWindowTitle(f"{verb} {rep.fmt} · lo que cambia")
        self.resize(620, 520)
        lay = QVBoxLayout(self)
        head = QLabel(rep.source or rep.fmt)
        head.setObjectName("h")
        lay.addWidget(head)
        summ = QLabel(rep.summary())
        summ.setObjectName("muted" if rep.clean else "warn")
        summ.setWordWrap(True)
        lay.addWidget(summ)
        self.text = QPlainTextEdit("\n".join(rep.lines()[1:]).strip())
        self.text.setReadOnly(True)
        lay.addWidget(self.text, 1)
        if rep.direction == "open":
            note = QLabel("El archivo original no se ha tocado: esto es un documento nuevo.")
            note.setObjectName("muted")
            note.setWordWrap(True)
            lay.addWidget(note)
        row = QHBoxLayout()
        copy = QPushButton("Copiar el informe")
        copy.clicked.connect(lambda: (QApplication.clipboard().setText("\n".join(rep.lines())), copy.setText("Copiado")))
        ok = QPushButton("Entendido")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(copy)
        row.addStretch(1)
        row.addWidget(ok)
        lay.addLayout(row)


def show_report(rep: R.Report, parent=None) -> None:
    ReportDialog(rep, parent).exec()
