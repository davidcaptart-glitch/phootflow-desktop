"""Abrir y guardar PSD en la ventana de EDITS (D-431): los diálogos, el hilo con su progreso y Cancelar, y el informe.
El trabajo es de `edits_psd`; la ventana del informe, de `interchange_ui`."""
from __future__ import annotations

import copy
import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

import edits_engine as EE
import edits_psd as EP
from interchange.safe import UnsafeFile
from textos import claro

EXT = (".psd", ".psb")
FILTER = "Photoshop (*.psd *.psb)"


def _ask_open(view, start: str) -> str:
    return QFileDialog.getOpenFileName(view, "Abrir un PSD", start, FILTER)[0]


def _ask_save(view, start: str) -> str:
    return QFileDialog.getSaveFileName(view, "Guardar como PSD", start, "Photoshop (*.psd);;Photoshop grande (*.psb)")[0]


def _warn(view, title: str, text: str) -> None:
    QMessageBox.warning(view, title, text)


def _report(view, rep) -> None:
    import interchange_ui
    interchange_ui.show_report(rep, view)


class Task(QObject):
    """Un trabajo en un hilo de la vista, con ventana de progreso. `fn(progress, cancelled)`; `done(resultado, error)`."""
    step = Signal(int, int, str)
    end = Signal(object, object)

    def __init__(self, view, title: str, fn, done):
        super().__init__(view)
        self.view, self.fn, self.done = view, fn, done
        self.stop = threading.Event()
        self.dlg = QProgressDialog(title, "Cancelar", 0, 0, view)
        self.dlg.setWindowTitle("Photoshop")
        self.dlg.setWindowModality(Qt.WindowModal)
        self.dlg.setAutoClose(False)
        self.dlg.setAutoReset(False)
        self.dlg.setMinimumDuration(400)
        self.dlg.canceled.connect(self.stop.set)
        self.title = title
        self.step.connect(self._step)
        self.end.connect(self._end)
        view._psd_task = self
        self.halt = getattr(view, "_halt", None) or threading.Event()       # GRAPHICS no lo tiene: `stop_task` al cerrar
        self.thread = None
        if hasattr(view, "_spawn"):
            view._spawn(self._run)
        else:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def _run(self):
        halt = self.halt
        try:
            r, e = self.fn(self.step.emit, lambda: self.stop.is_set() or halt.is_set()), None
        except BaseException as ex:  # noqa: BLE001 - llega a la ventana y se dice
            r, e = None, ex
        if not halt.is_set():
            self.end.emit(r, e)

    def _step(self, k, n, name):
        self.dlg.setMaximum(n)                        # 0 = no se sabe cuánto falta (leyendo el archivo)
        self.dlg.setValue(min(k, n))
        self.dlg.setLabelText(f"{self.title}\n{name}")

    def _end(self, r, e):
        self.dlg.canceled.disconnect(self.stop.set)
        self.dlg.close()
        self.dlg.deleteLater()
        self.view._psd_task = None
        self.done(r, e)
        self.deleteLater()


def stop_task(view, limit: float = 10.0) -> None:
    """Al cerrar una vista que no lleva sus propios hilos."""
    t = getattr(view, "_psd_task", None)
    if t is not None and t.thread is not None:
        t.halt.set()
        t.thread.join(limit)
        view._psd_task = None


def _say(view, text: str) -> None:
    if hasattr(view, "status"):
        view.status.setText(text)


def _busy(view) -> bool:
    if getattr(view, "_psd_task", None) is None:
        return False
    _say(view, "Espera a que acabe el PSD que está en marcha.")
    return True


def _why(e) -> str:
    if isinstance(e, MemoryError):
        return "No hay memoria suficiente para un archivo tan grande."
    return str(e) if isinstance(e, UnsafeFile) else claro(e)


def open_psd(view, path: str = "") -> None:
    """Archivo › Abrir un PSD…: un documento nuevo en la carpeta abierta (o en la del PSD, si no hay ninguna)."""
    if _busy(view):
        return
    path = path or _ask_open(view, view.folder or "")
    if not path:
        return
    folder = view.folder or os.path.dirname(os.path.abspath(path))
    name = os.path.basename(path)
    view._save_doc()

    def done(r, e):
        if isinstance(e, EP.Cancelled):
            view.status.setText(f"{name}: cancelado, no se ha creado nada.")
            return
        if e is not None:
            view.status.setText(f"No se ha podido abrir {name}.")
            _warn(view, "Abrir un PSD", f"No se ha podido abrir {name}: {_why(e)}")
            return
        canvas, _, rep = r
        if view.folder != folder:
            view.open_folder(folder)
        if not any(os.path.normcase(i.path) == os.path.normcase(canvas) for i in view.items):
            view._add_item(canvas)
        view.open_photo(canvas)
        view.status.setText(f"{name} abierto como documento nuevo. El archivo original no se ha tocado.")
        _report(view, rep)

    Task(view, f"Abriendo {name}…", lambda p, c: EP.import_psd(path, folder, p, c), done)


def open_in_graphics(view, path: str = "") -> None:
    """GRAPHICS, Archivo › Abrir un PSD…: un diseño nuevo en «Míos»."""
    if _busy(view):
        return
    path = path or _ask_open(view, "")
    if not path:
        return
    import graphics_psd as GP
    name = os.path.basename(path)

    def done(r, e):
        if isinstance(e, EP.Cancelled):
            return
        if e is not None:
            _warn(view, "Abrir un PSD", f"No se ha podido abrir {name}: {_why(e)}")
            return
        d, rep = r
        view._start(d)
        view.save_now()
        view.refresh_mine()
        _report(view, rep)

    Task(view, f"Abriendo {name}…", lambda p, c: GP.import_psd(path, view.ddir, p, c), done)


def save_psd(view) -> None:
    """Archivo › Guardar como PSD…: la foto abierta con sus capas."""
    if not view.cur or not view.doc or _busy(view):
        return
    import free_export as FE
    import free_export_ui as FEU
    if FEU.deny(view, "edits", FE.PRINT, "El PSD con capas"):
        return
    src, folder = view.cur.path, view.folder
    start = os.path.join(folder, "Edits", os.path.splitext(os.path.basename(src))[0] + ".psd")
    os.makedirs(os.path.dirname(start), exist_ok=True)
    out = _ask_save(view, start)
    if not out:
        return
    if not out.lower().endswith(EXT):
        out += ".psd"
    if os.path.normcase(os.path.abspath(out)) == os.path.normcase(os.path.abspath(src)):
        _warn(view, "Guardar como PSD", "Ese es el archivo original: elige otro nombre.")
        return
    view._save_doc()
    doc = copy.deepcopy(view.doc)
    name = os.path.basename(out)

    def done(rep, e):
        if isinstance(e, EP.Cancelled):
            view.status.setText(f"{name}: cancelado, no se ha guardado.")
            return
        if e is not None:
            view.status.setText(f"No se ha podido guardar {name}.")
            _warn(view, "Guardar como PSD", f"No se ha podido guardar {name}: {_why(e)}")
            return
        import export_visible as EXV
        EXV.note_exports([out], src, "edits")
        view.status.setText(f"Guardado: {out}")
        _report(view, rep)

    Task(view, f"Guardando {name}…", lambda p, c: EP.export_psd(folder, src, doc, out, progress=p, cancelled=c), done)


def dropped(e) -> list:
    """Los PSD que se sueltan en la ventana."""
    m = e.mimeData()
    return [u.toLocalFile() for u in m.urls() if u.isLocalFile() and u.toLocalFile().lower().endswith(EXT)
            and os.path.isfile(u.toLocalFile())] if m.hasUrls() else []
