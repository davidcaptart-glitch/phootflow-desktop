"""«Comprobar marca» en Graphics (G2): el diseño abierto contra la marca activa con `brand_core.check`.

Solo lee hasta que se pide corregir: «Corregir» arregla las incidencias elegidas que se pueden (colores al más
parecido de la paleta, fuentes a las de la marca: `check.fix`) en **un** paso del historial (Ctrl+Z lo deshace). Doble
clic en una incidencia lleva a su página y elige el elemento. Estilo común: sin colores propios (theme.py).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

import graphics_engine as G

ICON = {"error": "✖", "warning": "⚠", "info": "ℹ"}


def brand_for(view) -> dict | None:
    """La marca activa de brand_core (la de Graphics, Flow y BRAND STUDIO) o None."""
    import brand_core.kit as BK
    try:
        return BK.active(view.cfg_dir)
    except Exception:  # noqa: BLE001 — una marca dañada no debe tumbar el editor
        return None


def run_check(view, b: dict) -> list[dict]:
    import brand_core.check as BC
    G.sync_page(view.d)
    return BC.check(view.d, b)


def fix_issues(view, b: dict, issues: list[dict]) -> int:
    """Corrige las incidencias que se pueden, en un solo paso del historial. Devuelve cuántas cambiaron algo."""
    import brand_core.check as BC
    G.sync_page(view.d)
    n = sum(1 for i in issues if i.get("fix") and BC.fix(view.d, i, b))
    if n:
        G.ensure_pages(view.d)
        view.canvas.resetCachedContent()
        view.rebuild()
        view.commit()
        view.refresh_pages()
    return n


class BrandCheckDialog(QDialog):
    def __init__(self, view, b: dict):
        super().__init__(view)
        self.view, self.b = view, b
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
                      "fuentes (a las de la marca); Ctrl+Z lo deshace.")
        note.setObjectName("faint")
        note.setWordWrap(True)
        v.addWidget(note)
        r = QHBoxLayout()
        self.b_fix = QPushButton("Corregir las elegidas")
        self.b_fix.clicked.connect(lambda: self._fix(selected=True))
        self.b_all = QPushButton("Corregir todo lo que se puede")
        self.b_all.clicked.connect(lambda: self._fix(selected=False))
        again = QPushButton("Volver a comprobar")
        again.clicked.connect(self.refresh)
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

    def refresh(self):
        import brand_core.check as BC
        self.issues = run_check(self.view, self.b)
        c = BC.counts(self.issues)
        self.head.setText(f"Marca «{self.b.get('name', '')}»")
        if not self.issues:
            self.sub.setText("Todo de acuerdo con la marca.")
        else:
            self.sub.setText(f"{c['error']} errores · {c['warning']} avisos · {c['info']} notas")
        self.list.clear()
        for i in self.issues:
            pg = f"Pág. {i['page'] + 1} · " if i.get("page", -1) >= 0 and len(self.view.d.get("pages") or []) > 1 else ""
            it = QListWidgetItem(f"{ICON.get(i['level'], '')}  {pg}{i['message']}" + ("  (se puede corregir)"
                                                                                      if i.get("fix") else ""))
            it.setData(Qt.UserRole, i)
            it.setToolTip(i.get("rule", ""))
            self.list.addItem(it)
        fixable = any(i.get("fix") for i in self.issues)
        self.b_fix.setEnabled(fixable)
        self.b_all.setEnabled(fixable)

    def _go(self, it):
        i = it.data(Qt.UserRole)
        page = i.get("page", -1)
        if page >= 0 and page != self.view.d.get("page", 0):
            self.view.goto_page(page)
        if i.get("element"):
            self.view.rebuild(select=[i["element"]])

    def _fix(self, selected: bool):
        chosen = [it.data(Qt.UserRole) for it in self.list.selectedItems()] if selected else self.issues
        n = fix_issues(self.view, self.b, chosen)
        self.view.saved_lbl.setText(f"Marca: {n} corregidas · Ctrl+Z para deshacer" if n else "Marca: nada que corregir")
        self.refresh()


def open_dialog(view) -> BrandCheckDialog | None:
    b = brand_for(view)
    if b is None:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(view, "Comprobar marca", "No hay una marca activa. Elige una en el panel Marca "
                                                         "(o créala en BRAND STUDIO).")
        return None
    dlg = BrandCheckDialog(view, b)
    dlg.show()
    return dlg
