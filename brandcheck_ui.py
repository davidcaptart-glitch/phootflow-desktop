"""«Comprobar marca» común a Graphics, Flow y Vector: el documento abierto contra la marca activa.

El motor es `brand_core.check` (diseños de Graphics y documentos de Flow) y `brand_core.check_vector` (dibujos de
VECTOR). Solo lee hasta que se pide corregir: «Corregir» arregla las incidencias elegidas que se pueden (colores al
más parecido de la paleta, fuentes a las de la marca) en **un** paso del historial del módulo (Ctrl+Z lo deshace).
Doble clic en una incidencia lleva a su página y elige el elemento.

Cada módulo da un anfitrión (`GraphicsHost`, `FlowHost`, `VectorHost`) con lo mismo: `issues(b)`, `fix(b, lista)` →
cuántas cambiaron, `go(incidencia)`, `note(texto)`, `pages()` y `limits` (lo que ese módulo no comprueba). Estilo
común: sin colores propios (theme.py).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout)

ICON = {"error": "✖", "warning": "⚠", "info": "ℹ"}


def brand_for(cfg_dir: str) -> dict | None:
    """La marca activa de brand_core (la de Graphics, Flow, Vector y BRAND STUDIO) o None."""
    import brand_core.kit as BK
    try:
        return BK.active(cfg_dir)
    except Exception:  # noqa: BLE001 — una marca dañada no debe tumbar el editor
        return None


# ------------------------------------------------------------------ anfitriones
class GraphicsHost:
    limits = ""

    def __init__(self, view):
        self.view = view

    def issues(self, b):
        import brand_core.check as BC
        import graphics_engine as G
        G.sync_page(self.view.d)
        return BC.check(self.view.d, b)

    def fix(self, b, issues) -> int:
        import brand_core.check as BC
        import graphics_engine as G
        v = self.view
        G.sync_page(v.d)
        n = sum(1 for i in issues if i.get("fix") and BC.fix(v.d, i, b))
        if n:
            G.ensure_pages(v.d)
            v.canvas.resetCachedContent()
            v.rebuild()
            v.commit()
            v.refresh_pages()
        return n

    def go(self, i):
        page = i.get("page", -1)
        if page >= 0 and page != self.view.d.get("page", 0):
            self.view.goto_page(page)
        if i.get("element"):
            self.view.rebuild(select=[i["element"]])

    def note(self, text):
        self.view.saved_lbl.setText(text)

    def pages(self) -> int:
        return len(self.view.d.get("pages") or [])


class FlowHost:
    limits = ""

    def __init__(self, view):
        self.view = view

    def issues(self, b):
        import brand_core.check as BC
        return BC.check(self.view.doc, b) if self.view.doc else []

    def fix(self, b, issues) -> int:
        import brand_core.check as BC
        v = self.view
        n = sum(1 for i in issues if i.get("fix") and BC.fix(v.doc, i, b))
        if n:
            v.commit("Corregir la marca")
            v.canvas.update()
            v.refresh_props()
        return n

    def go(self, i):
        v = self.view
        page = i.get("page", -1)
        if 0 <= page < len(v.doc["pages"]) and page != v.page:
            v.set_page(page)
        if i.get("element"):
            v.canvas.sel = [i["element"]]
            v.canvas.update()
            v.refresh_props()

    def note(self, text):
        self.view.state_lbl.setText(text)

    def pages(self) -> int:
        return len((self.view.doc or {}).get("pages") or [])


class VectorHost:
    limits = "En un dibujo de VECTOR se comprueban colores (también los degradados) y fuentes; logotipo, contraste y " \
             "márgenes, en Graphics o Flow."

    def __init__(self, view):
        self.view = view

    def issues(self, b):
        import brand_core.check_vector as BCV
        return BCV.check(self.view.doc, b) if self.view.doc else []

    def fix(self, b, issues) -> int:
        import brand_core.check_vector as BCV
        import vector_model as VM
        c = self.view.canvas
        todo = [ch for i in issues if i.get("fix") for ch in BCV.changes(self.view.doc, i, b)]
        if not todo:
            return 0

        def apply(tx):
            done = 0
            for nid, key, value in todo:
                n, _p, _i = VM.find(c.doc, nid)
                if n is None:
                    continue
                if key == "style":     # varias incidencias del mismo nodo: se suman sobre el estilo actual
                    st = dict(n.get("style") or {})
                    for k2 in ("fill", "stroke"):
                        if value.get(k2) != (n.get("style") or {}).get(k2):
                            st[k2] = value[k2]
                    value = st
                if n.get(key) != value:
                    tx.set(n, key, value)
                    done += 1
            return done
        return c.do("Corregir la marca", apply) or 0

    def go(self, i):
        if i.get("element"):
            self.view.canvas.set_selection([i["element"]])

    def note(self, text):
        self.view.canvas.message.emit(text)

    def pages(self) -> int:
        return 1


# ------------------------------------------------------------------ diálogo
class BrandCheckDialog(QDialog):
    def __init__(self, parent, host, b: dict):
        super().__init__(parent)
        self.host, self.b = host, b
        self.setWindowTitle("Comprobar marca")
        self.resize(620, 460)
        v = QVBoxLayout(self)
        self.head = QLabel()
        self.head.setObjectName("cardTitle")
        v.addWidget(self.head)
        self.sub = QLabel()
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        v.addWidget(self.sub)
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.itemDoubleClicked.connect(self._go)
        v.addWidget(self.list, 1)
        note = QLabel("Doble clic: ir al elemento. «Corregir» solo cambia colores (al más parecido de la paleta) y "
                      "fuentes (a las de la marca); Ctrl+Z lo deshace." + (" " + host.limits if host.limits else ""))
        note.setObjectName("faint")
        note.setWordWrap(True)
        v.addWidget(note)
        r = QHBoxLayout()
        self.b_fix = QPushButton("Corregir las elegidas")
        self.b_fix.clicked.connect(lambda: self._fix(selected=True))
        self.b_all = QPushButton("Corregir todo lo que se puede")
        self.b_all.clicked.connect(lambda: self._fix(selected=False))
        again = QPushButton("Volver a comprobar")
        again.clicked.connect(self._again)
        r.addWidget(self.b_fix)
        r.addWidget(self.b_all)
        r.addStretch(1)
        r.addWidget(again)
        v.addLayout(r)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.issues: list[dict] = []
        self.refresh()

    def _again(self):
        import time
        self.refresh()
        self.sub.setText(self.sub.text() + time.strftime(" · Comprobado otra vez a las %H:%M:%S"))

    def refresh(self):
        import brand_core.check as BC
        self.issues = self.host.issues(self.b)
        c = BC.counts(self.issues)
        self.head.setText(f"Marca «{self.b.get('name', '')}»")
        if not self.issues:
            self.sub.setText("Todo de acuerdo con la marca.")
        else:
            self.sub.setText(f"{c['error']} errores · {c['warning']} avisos · {c['info']} notas")
        self.list.clear()
        multi = self.host.pages() > 1
        for i in self.issues:
            pg = f"Pág. {i['page'] + 1} · " if i.get("page", -1) >= 0 and multi else ""
            it = QListWidgetItem(f"{ICON.get(i['level'], '')}  {pg}{i['message']}" + ("  (se puede corregir)"
                                                                                      if i.get("fix") else ""))
            it.setData(Qt.UserRole, i)
            it.setToolTip(i.get("rule", ""))
            self.list.addItem(it)
        fixable = any(i.get("fix") for i in self.issues)
        self.b_fix.setEnabled(fixable)
        self.b_all.setEnabled(fixable)

    def _go(self, it):
        self.host.go(it.data(Qt.UserRole))

    def _fix(self, selected: bool):
        chosen = [it.data(Qt.UserRole) for it in self.list.selectedItems()] if selected else self.issues
        n = self.host.fix(self.b, chosen)
        self.host.note(f"Marca: {n} corregidas · Ctrl+Z para deshacer" if n else "Marca: nada que corregir")
        self.refresh()


def open_dialog(parent, host, cfg_dir: str, where: str = "el panel Marca de Graphics",
                b: dict | None = None) -> BrandCheckDialog | None:
    b = b or brand_for(cfg_dir)
    if b is None:
        QMessageBox.information(parent, "Comprobar marca", f"No hay una marca activa. Elige una en {where} "
                                                           "(o créala en BRAND STUDIO).")
        return None
    dlg = BrandCheckDialog(parent, host, b)
    dlg.show()
    return dlg


def for_flow(view) -> BrandCheckDialog | None:
    """Con la marca aplicada al documento (`doc["brand"]`) si sigue existiendo; si no, la activa."""
    if not view.doc:
        return None
    b = None
    ref = view.doc.get("brand") or {}
    if ref.get("id"):
        import brand_core.store as BS
        try:
            b = BS.load(view.cfg_dir, ref["id"])
        except Exception:  # noqa: BLE001
            b = None
    return open_dialog(view, FlowHost(view), view.cfg_dir, "el panel «Marca» o en BRAND STUDIO", b)


def for_vector(view) -> BrandCheckDialog | None:
    if view.doc is None:
        return None
    return open_dialog(view, VectorHost(view), view.cfg_dir, "el panel «Marca»")
