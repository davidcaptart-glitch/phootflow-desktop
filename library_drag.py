"""Arrastrar fotos de un módulo con la ficha de LIBRARY y soltarlas en Studio (§4.2 de
docs/hoja_de_ruta/enlace_modulos.md).

- `enable_drag(lista, rutas_de, módulo)`: una `QListWidget` (la rejilla de Events, la tira de Studio) arrastra lo
  elegido como rutas (`text/uri-list`: el Explorador, Graphics, Edits, Fashion…) más `library.link.MIME` con la
  ficha de cada archivo (`link.path_payload`). Sin subclases: un filtro de eventos en su `viewport`, así la lista no
  cambia de clase ni de comportamiento al hacer clic.
- `accept_drops(studio)`: Studio acepta fotos de LIBRARY, de otro módulo o del Explorador, y carpetas. Una foto de la
  carpeta abierta se elige (y entra en la tira si aún no estaba, como un HDR recién hecho); una de otra carpeta abre
  esa carpeta y la elige; una carpeta se abre. Nunca copia ni mueve nada.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QMimeData, QObject, Qt, QUrl
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication

from library import link as LK


def tr(text: str) -> str:
    try:
        import settings_link as SL
        return SL.tr(text)
    except Exception:
        return text


def mime_data(paths, module: str = "") -> QMimeData | None:
    """Rutas + ficha de LIBRARY; None si ninguna ruta existe."""
    ok, data = LK.path_payload(paths, module)
    if not ok:
        return None
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in ok])
    md.setData(LK.MIME, data)
    return md


def dropped_paths(md: QMimeData | None) -> list[str]:
    """Las rutas de lo soltado: primero la ficha de LIBRARY, si no las URL locales. Sin repetir."""
    if md is None:
        return []
    out = []
    if md.hasFormat(LK.MIME):
        out = [r["path"] for r in LK.read_payload(bytes(md.data(LK.MIME)))]
    if not out and md.hasUrls():
        out = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
    seen, res = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p)) if p else ""
        if k and k not in seen:
            seen.add(k)
            res.append(p)
    return res


class DragSource(QObject):
    """Filtro del `viewport` de una lista que empieza el arrastre al pasar la distancia de Qt."""

    def __init__(self, view, paths_of, module: str):
        super().__init__(view)
        self.view, self.paths_of, self.module = view, paths_of, module
        self._start = None
        self._item = None
        view.viewport().installEventFilter(self)

    def items(self) -> list:
        it = self._item
        sel = self.view.selectedItems()
        return sel if it is not None and it in sel else ([it] if it is not None else [])

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self._start = e.position().toPoint()
            self._item = self.view.itemAt(self._start)
        elif t == QEvent.MouseButtonRelease:
            self._start = self._item = None
        elif t == QEvent.MouseMove and self._start is not None and e.buttons() & Qt.LeftButton:
            if (e.position().toPoint() - self._start).manhattanLength() >= QApplication.startDragDistance():
                items = self.items()
                self._start = self._item = None
                if items:
                    self.start(items)
                    return True
        return False

    def start(self, items):
        try:
            md = mime_data(self.paths_of(items), self.module)
        except Exception:
            md = None
        if md is None:
            return None
        drag = QDrag(self.view)
        drag.setMimeData(md)
        ic = items[0].icon() if items else None
        if ic is not None and not ic.isNull():
            drag.setPixmap(ic.pixmap(64, 64))
        return drag.exec(Qt.CopyAction)


def enable_drag(view, paths_of, module: str) -> DragSource:
    """`paths_of(items)` = las rutas de esas filas. El filtro vive con la lista."""
    src = DragSource(view, paths_of, module)
    view._library_drag = src
    return src


# ------------------------------------------------------------------ soltar en Studio
def _photo_exts() -> set[str]:
    import engine as E
    return set(E.RAW_EXT) | set(E.IMG_EXT)


def usable(paths) -> list[str]:
    """Carpetas y fotos que Studio sabe abrir."""
    exts = _photo_exts()
    return [p for p in paths if os.path.isdir(p) or (os.path.isfile(p) and os.path.splitext(p)[1].lower() in exts)]


def _same(a: str | None, b: str | None) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def open_in_studio(view, paths) -> str:
    """Abre lo soltado en Studio (`StudioView`) y devuelve qué hizo, para la barra de estado ("" = nada)."""
    paths = usable(paths)
    if not paths:
        return ""
    folders = [p for p in paths if os.path.isdir(p)]
    if folders and not [p for p in paths if os.path.isfile(p)]:
        view.open_folder(folders[0])
        return tr("Abierta la carpeta «{0}».").format(os.path.basename(os.path.normpath(folders[0])))
    photos = [p for p in paths if os.path.isfile(p)]
    folder = os.path.dirname(os.path.abspath(photos[0]))
    if not _same(view.folder, folder):
        view.open_folder(folder)
    here = [p for p in photos if _same(os.path.dirname(os.path.abspath(p)), folder)]
    first = None
    for p in here:
        idx = next((i for i, it in enumerate(view.items) if it.copy == 0 and _same(it.path, p)), None)
        if idx is None:
            view.add_photo(p)
            idx = next((i for i, it in enumerate(view.items) if it.copy == 0 and _same(it.path, p)), None)
        if first is None:
            first = idx
    if first is not None:
        view.film.setCurrentRow(first)
    msg = tr("Abierta en Studio: {0}.").format(os.path.basename(here[0])) if len(here) == 1 else \
        tr("{0} fotos de «{1}» en la tira.").format(len(here), os.path.basename(folder))
    if len(here) < len(photos):
        msg += " " + tr("Las de otras carpetas no se abren a la vez: suéltalas por separado.")
    return msg


class DropTarget(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        view.setAcceptDrops(True)
        view.installEventFilter(self)

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QEvent.DragEnter, QEvent.DragMove):
            if usable(dropped_paths(e.mimeData())):
                e.acceptProposedAction()
                return True
        elif t == QEvent.Drop:
            msg = open_in_studio(self.view, dropped_paths(e.mimeData()))
            if msg:
                e.acceptProposedAction()
                st = getattr(self.view, "status", None)
                if st is not None:
                    st.setText(msg)
                return True
        return False


def accept_drops(view) -> DropTarget:
    tgt = DropTarget(view)
    view._library_drop = tgt
    return tgt
