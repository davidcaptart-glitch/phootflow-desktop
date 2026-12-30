"""VECTOR: acciones de «Símbolos» para la ventana (VectorView).

Enganches de la ventana (los pone la sesión de diseño):

- al crear el historial: `VSYM.install(self.history, lambda: self.doc)` — sin esto, editar una copia no cambia las
  demás hasta que se use una de estas acciones (que lo instalan también, por si acaso);
- menú Objeto: «Crear símbolo» (`create`), «Desvincular del símbolo» (`detach`); `selected_instance` para activarla;
- panel «Símbolos»: `SymbolsPanel(view)` = lista con miniatura y número de copias; doble clic o «Colocar» pone una
  copia en el centro de la vista; renombrar y quitar desde ahí. `refresh()` tras cada cambio del documento.

Sin estilos propios: hereda el tema de la ventana.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

import vector_model as VM
import vector_symbols as VSYM
import theme as T
from settings_link import tr

PICK = "Elige antes un símbolo de la lista"


def _ensure(c) -> None:
    if c.history is not None:
        VSYM.install(c.history, lambda: c.doc)


def selected_instance(c) -> dict | None:
    for i in c.sel:
        n = VM.find(c.doc, i)[0]
        if VSYM.is_instance(c.doc, n):
            return n
    return None


def create(view, name: str = "") -> str | None:
    c = view.canvas
    _ensure(c)
    if not c.sel:
        c.message.emit("Crear símbolo: elige antes lo que será el símbolo")
        return None
    gid = c.do("Crear símbolo", lambda tx: VSYM.create(tx, c.doc, list(c.sel), name))
    if gid:
        c.set_selection([gid])
        c.message.emit("Símbolo creado: lo que cambies dentro de una copia cambia en todas")
    return gid


def place(view, sid: str) -> str | None:
    c = view.canvas
    _ensure(c)
    x = y = None
    if hasattr(c, "to_world"):  # en el centro de lo que se ve
        x, y = c.to_world(c.width() / 2, c.height() / 2)
    gid = c.do("Colocar símbolo", lambda tx: VSYM.place(tx, c.doc, sid, c.active_layer, x, y))
    if gid:
        c.set_selection([gid])
    return gid


def detach(view) -> list[str]:
    c = view.canvas
    out = c.do("Desvincular del símbolo", lambda tx: VSYM.detach(tx, c.doc, list(c.sel))) or []
    c.message.emit(f"Desvinculadas: {len(out)}" if out else "Elige una copia de un símbolo")
    return out


def rename(view, sid: str, name: str) -> None:
    c = view.canvas
    c.do("Renombrar símbolo", lambda tx: VSYM.rename(tx, c.doc, sid, name))


def remove(view, sid: str) -> int:
    c = view.canvas
    return c.do("Quitar símbolo", lambda tx: VSYM.delete_symbol(tx, c.doc, sid)) or 0


def thumbnail(doc: dict, sid: str, size: int = 40) -> QPixmap:
    import vector_render as VR
    s = VSYM.symbols(doc).get(sid)
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    if not s or not s["children"]:
        return pm
    tmp = VM.new_document(size, size)
    tmp["artboards"] = []
    VM.layers(tmp)[0]["children"] = [VM.clone(VM.group(s["children"]))]
    img = VR.render_image(tmp, None, 1.0, transparent=True)
    if not img.isNull():
        pm = QPixmap.fromImage(img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return pm


class SymbolsPanel(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.list = QListWidget()
        self.list.setIconSize(QSize(40, 40))
        self.list.itemDoubleClicked.connect(lambda it: place(self.view, it.data(Qt.UserRole)))
        self.empty = QLabel(tr("Un símbolo es un dibujo que se repite: al cambiar una copia, cambian todas.\n\nElige algo en el dibujo y pulsa «Crear»."))
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet(f"color: {T.MUTED};")
        lay.addWidget(self.empty, 1)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, fn in (("Crear", lambda: create(self.view)), ("Colocar", self._place),
                         ("Renombrar", self._rename), ("Quitar", self._remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            b.clicked.connect(self.refresh)
            row.addWidget(b)
        lay.addLayout(row)
        self.refresh()

    def current(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def refresh(self) -> None:
        doc = self.view.canvas.doc
        keep = self.current()
        self.list.clear()
        self.empty.show()
        self.list.hide()
        if doc is None:
            return
        for s in VSYM.symbol_list(doc):
            n = len(VSYM.instances(doc, s["id"]))
            it = QListWidgetItem(QIcon(thumbnail(doc, s["id"])), f'{s.get("name", "")}  ·  {n}')
            it.setToolTip(f"{n} copia{'s' if n != 1 else ''}")
            it.setData(Qt.UserRole, s["id"])
            self.list.addItem(it)
            if s["id"] == keep:
                self.list.setCurrentItem(it)
        self.empty.setVisible(not self.list.count())
        self.list.setVisible(bool(self.list.count()))

    def _place(self) -> None:
        sid = self.current()
        if sid:
            place(self.view, sid)

    def _rename(self) -> None:
        sid = self.current()
        s = VSYM.symbols(self.view.canvas.doc).get(sid or "")
        if not s:
            self.view.canvas.message.emit(PICK)
            return
        name, ok = QInputDialog.getText(self, "Renombrar símbolo", "Nombre", text=s.get("name", ""))
        if ok:
            rename(self.view, sid, name)

    def _remove(self) -> None:
        sid = self.current()
        if not sid:
            self.view.canvas.message.emit(PICK)
            return
        n = len(VSYM.instances(self.view.canvas.doc, sid))
        if n and QMessageBox.question(self, "Quitar símbolo",
                                      f"Sus {n} copias se quedan como grupos sueltos. ¿Seguir?") != QMessageBox.Yes:
            return
        remove(self.view, sid)
