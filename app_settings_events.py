"""Lo que se muda del ⚙ de Events a Ajustes de PhootFlow (propuesta B aprobada).

Los controles de Events siguen existiendo (los perfiles de ajustes y la sesión los leen y escriben): Ajustes los refleja
en los dos sentidos y aquí se quitan de la hoja ⚙ de Events. La nube se lleva tal cual (su campo de carpeta, su botón y
«Subir también el ZIP» tienen su propia lógica en Events) debajo de «Copia de lo que se entrega»."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

FALLBACK_CLOUDS = ["No subir", "Google Drive (sube y crea enlace)", "Carpeta sincronizada (Amazon Photos u otra)"]


def clouds(ev) -> list[str]:
    c = getattr(ev, "cloud", None)
    if c is None:
        return list(FALLBACK_CLOUDS)
    return [c.itemText(i) for i in range(c.count())]


def cloud_index(ev):
    c = getattr(ev, "cloud", None)
    return c.currentIndex() if c is not None else 0


def set_cloud(ev, i: int) -> None:
    c = getattr(ev, "cloud", None)
    if c is not None and c.currentIndex() != i:
        c.setCurrentIndex(i)


def cloud_details(ev) -> QWidget:
    """Carpeta o enlace de la nube, su botón y «Subir también el ZIP», los mismos widgets de Events."""
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 10)
    v.setSpacing(8)
    if ev is None:
        return box
    for name in ("cloud_folder", "cloud_btn"):
        w = getattr(ev, name, None)
        if w is not None:
            w.setParent(None)
    row = QHBoxLayout()
    row.setSpacing(8)
    for name in ("cloud_folder", "cloud_btn"):
        w = getattr(ev, name, None)
        if w is not None:
            row.addWidget(w, 1 if name == "cloud_folder" else 0)
    v.addLayout(row)
    up = getattr(ev, "c_up_orig", None)
    if up is not None:
        up.setParent(None)
        v.addWidget(up, 0, Qt.AlignLeft)
    if hasattr(ev, "cloud_ui"):
        ev.cloud_ui()                     # visibles solo si se sube a algún sitio
    return box


def _card_of(w):
    while w is not None and w.objectName() != "card":
        w = w.parentWidget()
    return w


def strip_sheet(ev, open_settings=None) -> None:
    """Quita del ⚙ de Events las tarjetas Nube y Privacidad y, de «Blanco y negro y calidad», la calidad y los hilos.
    Con `open_settings(sección)` deja al final de la hoja el enlace «En Ajustes ›» a donde se mudaron."""
    if ev is None or getattr(ev, "_settings_moved", False):
        return
    ev._settings_moved = True
    for name in ("c_faces",):
        c = _card_of(getattr(ev, name, None))
        if c is not None:
            c.hide()
    c = _card_of(getattr(ev, "cloud", None))
    if c is not None:
        c.hide()
    bw = None
    for name in ("q", "workers"):
        w = getattr(ev, name, None)
        if w is None:
            continue
        bw = bw or _card_of(w)
        box = w.parentWidget()            # el `labeled` de Events
        if box is not None and box is not bw:
            box.hide()
    if bw is not None:
        head = bw.findChild(QPushButton, "section")
        if head is not None:
            def title(on, h=head):
                h.setText(("▾   " if on else "▸   ") + "Blanco y negro")
            title(head.isChecked())
            head.toggled.connect(title)
    lay = getattr(getattr(ev, "sheet", None), "lay", None)
    if open_settings is not None and lay is not None:
        import settings_link as SL
        link = SL.link(SL.tr("Caras, nube, calidad JPG y fotos a la vez: ahora en Ajustes ›"),
                       tip=SL.tr("Se mudaron a Ajustes de PhootFlow (Ctrl+,)"))
        link.clicked.disconnect()
        link.clicked.connect(lambda: (ev.sheet.hide(), open_settings("perf", "quality")))
        ev.settings_link = link
        lay.insertWidget(max(0, lay.count() - 1), link)
