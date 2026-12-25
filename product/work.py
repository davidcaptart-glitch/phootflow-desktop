"""Trabajos largos de la ventana de PRODUCT STUDIO (Qt): en otro hilo, con progreso y «Parar», y la carpeta movida."""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QEventLoop, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QWidget

import product.model as PM
from textos import claro

TITLE = "PRODUCT STUDIO"


class WorkMixin:
    """Necesita `doc` y `_change_folder`."""
    _busy = False

    def work(self, text: str, jobs, fn) -> list[tuple]:
        """Hace `fn(trabajo)` con cada uno en otro hilo: la ventana sigue viva y, si tarda, dice por cuál va y se puede
        parar. Devuelve [(trabajo, resultado, error)] de los hechos; uno que falla no para los demás."""
        jobs = list(jobs)
        if self._busy or not jobs:
            return []
        self._busy, out = True, []
        parent = self if isinstance(self, QWidget) else None
        dlg = QProgressDialog(text, "Parar" if len(jobs) > 1 else "", 0, len(jobs) if len(jobs) > 1 else 0, parent)
        if len(jobs) == 1:
            dlg.setCancelButton(None)
        dlg.setWindowTitle(TITLE)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setAutoReset(False)
        dlg.setAutoClose(False)
        dlg.setMinimumDuration(10 ** 8)         # se enseña aquí, si tarda
        start = time.monotonic()
        try:
            for i, job in enumerate(jobs):
                if dlg.wasCanceled():
                    break
                if len(jobs) > 1:
                    dlg.setLabelText(f"{text}\n{i + 1} de {len(jobs)}")
                    dlg.setValue(i)
                box = []

                def run(job=job, box=box):
                    try:
                        box.append((job, fn(job), ""))
                    except Exception as e:  # noqa: BLE001 - se dice al acabar
                        box.append((job, None, claro(e)))
                t = threading.Thread(target=run, daemon=True)
                t.start()
                while t.is_alive():
                    if not dlg.isVisible() and not dlg.wasCanceled() and time.monotonic() - start > 0.5:
                        dlg.show()
                    # hasta que se ve el aviso no se atienden clics: nada cambia a mitad
                    QApplication.processEvents(QEventLoop.AllEvents if dlg.isVisible()
                                               else QEventLoop.ExcludeUserInputEvents)
                    t.join(0.01)
                out += box
        finally:
            self._busy = False
            dlg.close()
            dlg.deleteLater()
        return out

    def say_errors(self, title: str, errors: list[str]) -> None:
        if errors:
            QMessageBox.warning(self if isinstance(self, QWidget) else None, TITLE, f"{title}\n\n" + "\n".join(f"· {x}" for x in errors[:8]) +
                                (f"\n· Y {len(errors) - 8} más." if len(errors) > 8 else ""))

    def folder_ok(self) -> bool:
        """Con la carpeta movida no se guarda nada: se haría otra en el sitio de antes. Se pregunta dónde está."""
        if not PM.lost_folder(self.doc):
            return True
        QMessageBox.information(self if isinstance(self, QWidget) else None, TITLE, f"No encuentro la carpeta de fotos del proyecto:\n{self.doc['folder']}\n\n"
                                "Si la has movido, dime ahora dónde está.")
        self._change_folder()
        return not PM.lost_folder(self.doc)
