"""Studio S8: combinar las fotos elegidas en HDR o en panorama, como «Combinar fotos» de Lightroom.

Los motores son los comunes: `stack.hdr` (horquillados, con alineación y antifantasmas; el mismo de REAL ESTATE) y
`panorama.stitch`. Las tomas se leen en sRGB lineal (`engine.load_linear`, RAW incluidos) una a una y el resultado es
un **TIFF de 16 bits nuevo** junto a las originales (`<primera>-HDR.tif`, `<primera>-Pano.tif`; nunca pisa nada), que
se añade a la tira y queda elegido para revelarlo como cualquier otra foto. Los originales no se tocan.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QMessageBox,
                               QProgressDialog)

import engine as E
import panorama as PN
import stack as ST
import textos

KINDS = {"hdr": ("HDR", "Combinar en HDR"), "pano": ("Pano", "Combinar en panorama")}


def out_path(folder: str, first: str, kind: str) -> str:
    """Ruta libre para el resultado: `<primera>-HDR.tif`, `-HDR-2.tif`…"""
    stem = os.path.splitext(os.path.basename(first))[0]
    tag = KINDS[kind][0]
    p = os.path.join(folder, f"{stem}-{tag}.tif")
    n = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{stem}-{tag}-{n}.tif")
        n += 1
    return p


def run(kind: str, paths: list[str], out: str, opts: dict | None = None, progress=None) -> dict:
    """Combina `paths` y guarda en `out`. Devuelve el informe. Sin Qt: lo usan el hilo y las pruebas."""
    opts = opts or {}
    paths = list(paths)
    if len(paths) < 2:
        raise ValueError("Elige al menos dos fotos.")

    def read(p):
        try:
            return E.load_linear(p, half=False)
        except Exception as e:  # noqa: BLE001
            if isinstance(e, MemoryError):
                raise
            raise ValueError(f"«{os.path.basename(p)}» está dañada o no se puede leer.") from e
    frames = [lambda p=p: read(p) for p in paths]
    if kind == "hdr":
        shots = [ST.shot(p) for p in paths]
        order = sorted(range(len(paths)), key=lambda i: (shots[i]["ev"] is None, shots[i]["ev"] or 0))
        evs = [shots[i]["ev"] for i in order]
        img, rep = ST.hdr([frames[i] for i in order], evs, opts, progress)
    elif kind == "pano":
        img, rep = PN.stitch(frames, opts.get("projection", "spherical"), bool(opts.get("crop", True)), progress)
    else:
        raise ValueError(kind)
    ST.save_tiff16(img, out)
    rep = dict(rep, out=out, sources=[os.path.basename(p) for p in paths])
    return rep


class _Worker(QThread):
    step = Signal(int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, kind, paths, out, opts):
        super().__init__()
        self.args = (kind, paths, out, opts)

    def run(self):
        try:
            self.done.emit(run(*self.args, progress=lambda i, n: self.step.emit(int(i), int(n))))
        except Exception as e:  # noqa: BLE001 — se le dice al usuario tal cual
            self.failed.emit(textos.claro(e))


def ask_options(parent, kind: str, n: int) -> dict | None:
    """Diálogo corto con las opciones de cada modo; None = cancelado."""
    d = QDialog(parent)
    d.setWindowTitle(KINDS[kind][1])
    f = QFormLayout(d)
    f.addRow(QLabel(f"{n} fotos. El resultado es un TIFF de 16 bits nuevo junto a ellas; las originales no se tocan."))
    if kind == "hdr":
        method = QComboBox()
        for k, v in ST.METHODS.items():
            method.addItem(v, k)
        deghost = QCheckBox("Quitar fantasmas (lo que se movió entre tomas)")
        deghost.setChecked(True)
        align = QCheckBox("Alinear las tomas (cámara en mano)")
        align.setChecked(True)
        f.addRow("Método:", method)
        f.addRow(deghost)
        f.addRow(align)
    else:
        proj = QComboBox()
        for k, v in PN.PROJECTIONS.items():
            proj.addItem(v, k)
        crop = QCheckBox("Recortar los bordes vacíos")
        crop.setChecked(True)
        f.addRow("Proyección:", proj)
        f.addRow(crop)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText("Combinar")
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    f.addRow(bb)
    import shell_inside_old as OLD
    OLD.wear(d)
    if d.exec() != QDialog.Accepted:
        return None
    if kind == "hdr":
        return {"method": method.currentData(), "deghost": deghost.isChecked(), "align": align.isChecked()}
    return {"projection": proj.currentData(), "crop": crop.isChecked()}


def merge(view, kind: str, opts: dict | None = None, ask: bool = True):
    """Combina las fotos elegidas en la tira de `view` (StudioView). Devuelve el hilo (para las pruebas)."""
    if not view.folder:
        return None
    paths = []
    for it in view._targets():
        if it.copy == 0 and it.path not in paths:
            paths.append(it.path)
    title = KINDS[kind][1]
    if len(paths) < 2:
        QMessageBox.information(view, title, "Elige en la tira al menos dos fotos (Ctrl o Mayús + clic).")
        return None
    if ask:
        opts = ask_options(view, kind, len(paths))
        if opts is None:
            return None
    if not view._save_cur():
        return None
    out = out_path(view.folder, paths[0], kind)
    dlg = QProgressDialog(f"{title}: {len(paths)} fotos…", None, 0, 0, view)
    dlg.setWindowTitle(title)
    dlg.setMinimumDuration(0)
    w = _Worker(kind, paths, out, opts or {})

    def step(i, n):
        dlg.setMaximum(n)
        dlg.setValue(i)

    def done(rep):
        dlg.close()
        view.add_photo(rep["out"], after=paths[0])
        view.status.setText(f"{title}: {os.path.basename(rep['out'])} creada. Las originales no se han tocado.")

    def failed(msg):
        dlg.close()
        QMessageBox.warning(view, title, f"No se han podido combinar: {msg}")

    w.step.connect(step)
    w.done.connect(done)
    w.failed.connect(failed)
    view._merge_worker = w
    w.start()
    __import__("qt_threads").finish_on_quit(w)   # cerrar PhootFlow a mitad: se espera a que la escriba entera
    dlg.show()
    return w
