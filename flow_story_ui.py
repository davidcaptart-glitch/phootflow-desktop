"""Ventanas de Flow para STORY (maquetar con fotos), plantillas de documento e informe de revisión en PDF."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QSpinBox, QVBoxLayout)

import flow_model as FM
import theme as T
import flow_review as RV
import flow_story as ST
import flow_templates as TP


# ------------------------------------------------------------------ STORY
class StoryDialog(QDialog):
    """Maquetar las fotos elegidas: orden, capítulos, densidad y destacadas."""

    def __init__(self, view, recs: list[dict]):
        super().__init__(view)
        self.view, self.recs = view, recs
        self.setWindowTitle("Maquetar con fotos")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        photos = [r for r in recs if r.get("kind") in ("photo", "image")]
        empty = len(ST.empty_frames(view.doc, view.page))
        lab = QLabel(f"{len(photos)} foto{'s' if len(photos) != 1 else ''} elegida{'s' if len(photos) != 1 else ''}."
                     + (f" Primero se rellenan los {empty} marcos vacíos desde esta página." if empty else "")
                     + " Lo demás va en las páginas en blanco que siguen a la actual y, si no caben, en páginas "
                       "nuevas, eligiendo para cada página la plantilla que menos recorta.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        f = QFormLayout()
        self.order = QComboBox()
        self.order.addItem("Por la hora de la toma", "time")
        self.order.addItem("En el orden de la sesión de Events", "order")
        self.order.addItem("Como están elegidas", "list")
        f.addRow("Orden", self.order)
        self.density = QComboBox()
        blank = ST.blank_after(view.doc, view.page)
        for k, (name, _) in ST.DENSITY.items():
            if k == "fit" and blank < 2:
                continue
            self.density.addItem(f"{name} ({blank})" if k == "fit" else name, k)
        self.density.setCurrentIndex(self.density.findData("fit") if blank >= 2 else 1)
        f.addRow("Fotos por página", self.density)
        self.heroes = QSpinBox()
        self.heroes.setRange(0, 50)
        self.heroes.setSuffix(" %")
        self.heroes.setValue(10)
        self.heroes.setToolTip("Las mejor puntuadas (Events) o con más estrellas van solas a página completa")
        f.addRow("Destacadas a página completa", self.heroes)
        self.gap = QSpinBox()
        self.gap.setRange(5, 600)
        self.gap.setSuffix(" min")
        self.gap.setValue(40)
        self.gap.setToolTip("Nuevo capítulo cuando entre dos fotos seguidas pasa más de este tiempo")
        f.addRow("Capítulo nuevo tras una pausa de", self.gap)
        self.titles = QCheckBox("Página de título al empezar cada capítulo")
        self.titles.setChecked(True)
        f.addRow("", self.titles)
        self.fill = QCheckBox("Rellenar antes los marcos vacíos")
        self.fill.setChecked(bool(empty))
        self.fill.setEnabled(bool(empty))
        f.addRow("", self.fill)
        import flow_extras as FX
        self.ai = QCheckBox("Capítulos por momento (IA)")
        self.ai.setEnabled(FX.moments_ready())
        self.ai.setToolTip("Local, con la IA de escenas de Events: parte y nombra los capítulos por lo que se ve "
                           "(ceremonia, cóctel, baile…) y abre cada uno con su foto más típica")
        f.addRow("", self.ai)
        v.addLayout(f)
        self.order.currentIndexChanged.connect(lambda _: (self.gap.setEnabled(self.order.currentData() == "time"),
                                                          self.ai.setEnabled(FX.moments_ready() and
                                                                             self.order.currentData() == "time")))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Maquetar")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.result_info: dict = {}

    def run(self) -> dict:
        doc = self.view.doc
        by = self.order.currentData()
        size_of = self.view.cache.full_size if hasattr(self.view, "cache") else None
        info = None
        if self.ai.isChecked() and self.ai.isEnabled() and by == "time":
            import flow_extras as FX
            info = FX.analyze_moments(self.view, self.recs, size_of)
        self.result_info = ST.build(doc, self.recs, at=self.view.page, density=self.density.currentData(),
                                    heroes=self.heroes.value() / 100, by=by if by != "list" else "none",
                                    gap_min=self.gap.value(), chapter_pages=self.titles.isChecked(),
                                    size_of=size_of, fill=self.fill.isChecked(), info=info or None)
        return self.result_info


def story_summary(info: dict) -> str:
    parts = [f"{info['photos']} fotos"]
    if info.get("filled"):
        parts.append(f"{info['filled']} en marcos que ya había")
    new = len(info["pages"]) - info.get("reused", 0)
    if info.get("reused"):
        parts.append(f"{info['reused']} páginas en blanco usadas")
    if new > 0:
        parts.append(f"{new} páginas nuevas")
    if info["chapters"] > 1:
        parts.append(f"{info['chapters']} capítulos")
    out = " · ".join(parts) + "."
    if info.get("blank_left"):
        out += f" Quedan {info['blank_left']} páginas en blanco."
    return out


# ------------------------------------------------------------------ plantillas
def template_preview(doc: dict, cache, side: int = 220) -> QPixmap:
    """Primera página (o la doble) con los marcos vacíos en gris, para la lista de plantillas."""
    import flow_render as FR
    import graphics_engine as G
    d = copy.deepcopy(doc)
    for pg in d["pages"][:1]:
        holes = [G.shape_el({"w": d["w"], "h": d["h"]}, "rect", x=e["x"], y=e["y"], w=e["w"], h=e["h"],
                            fill=T.TEXT, stroke="#00000000")   # hueco: gris claro del tema
                 for e in pg["elements"] if e.get("type") == "image" and not e.get("path")]
        pg["elements"] = holes + pg["elements"]
    img = FR.render_page(d, 0, cache, side / max(d["w"], d["h"]), opaque=True)
    pm = QPixmap(side, side)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.drawImage((side - img.width()) // 2, (side - img.height()) // 2, img)
    p.setPen(QColor(T.LINE))
    p.drawRect((side - img.width()) // 2, (side - img.height()) // 2, img.width() - 1, img.height() - 1)
    p.end()
    return pm


class TemplateDialog(QDialog):
    """Elegir una plantilla de documento y su nombre."""

    def __init__(self, parent, cache):
        super().__init__(parent)
        self.setWindowTitle("Nuevo desde plantilla")
        self.resize(900, 620)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.group = QComboBox()
        self.group.addItem("Todas", "")
        for g in TP.GROUPS:
            self.group.addItem(g, g)
        top.addWidget(QLabel("Grupo"))
        top.addWidget(self.group)
        top.addStretch(1)
        v.addLayout(top)
        self.list = QListWidget()
        self.list.setObjectName("grid")
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(200, 200))
        self.list.setGridSize(QSize(224, 262))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setWordWrap(True)
        v.addWidget(self.list, 1)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)
        row = QHBoxLayout()
        row.addWidget(QLabel("Nombre"))
        self.name = QLineEdit()
        row.addWidget(self.name, 1)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Crear")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for tid, name, group, hint, _ in TP.TEMPLATES:
            it = QListWidgetItem(QIcon(template_preview(TP.create(tid), cache, 200)), name)
            it.setData(Qt.UserRole, tid)
            it.setData(Qt.UserRole + 1, group)
            it.setToolTip(hint)
            self.list.addItem(it)
        self.group.currentIndexChanged.connect(self._filter)
        self.list.currentItemChanged.connect(self._picked)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        self.list.setCurrentRow(0)

    def _filter(self):
        g = self.group.currentData()
        for k in range(self.list.count()):
            it = self.list.item(k)
            it.setHidden(bool(g) and it.data(Qt.UserRole + 1) != g)

    def _picked(self, it, _=None):
        if it is None:
            return
        t = next(t for t in TP.TEMPLATES if t[0] == it.data(Qt.UserRole))
        self.hint.setText(t[3])
        self.name.setText(t[1])

    def document(self) -> dict | None:
        it = self.list.currentItem()
        return TP.create(it.data(Qt.UserRole), self.name.text().strip()) if it else None


# ------------------------------------------------------------------ informe de revisión
class ReviewPdfDialog(QDialog):
    """Guardar el informe de una compartición en PDF (todo o solo lo que pide cambios)."""

    def __init__(self, view, share: dict):
        super().__init__(view)
        self.view, self.share = view, share
        self.setWindowTitle("Informe de revisión en PDF")
        v = QVBoxLayout(self)
        lab = QLabel("Cada archivo en una página, con su estado y los comentarios del cliente y tus respuestas, "
                     "para leerlo, imprimirlo o mandarlo. Las páginas del documento salen como están ahora.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        self.which = QComboBox()
        self.which.addItem("Todos los archivos", None)
        self.which.addItem("Solo los que piden cambios", ("changes",))
        self.which.addItem("Los que piden cambios o tienen notas", ("changes", "noted"))
        self.which.addItem("Solo los aprobados", ("approved",))
        v.addWidget(self.which)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        v.addWidget(self.count)
        self.which.currentIndexChanged.connect(self._count)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Guardar PDF…")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.path = ""
        self._count()

    def _count(self):
        n = len(RV.entries(self.view.doc, self.share, self.which.currentData()))
        self.count.setText(f"Entrarán {n} archivo{'s' if n != 1 else ''}.")

    def _save(self):
        if not RV.entries(self.view.doc, self.share, self.which.currentData()):
            return QMessageBox.information(self, "Flow", "No hay archivos con ese estado.")
        path, _ = QFileDialog.getSaveFileName(self, "Informe", os.path.join(os.path.expanduser("~"),
                                              f"{self.share['name']} - revisión.pdf"), "PDF (*.pdf)")
        if not path:
            return
        RV.export_pdf(self.view.doc, self.share, path, self.view.cache, self.which.currentData())
        self.path = path
        self.accept()


def new_from_template(view) -> None:
    """«Desde plantilla…» de la pantalla de inicio de Flow."""
    import flow_store as FS
    dlg = TemplateDialog(view, view.cache)
    if dlg.exec() != QDialog.Accepted:
        return
    doc = dlg.document()
    if doc is None:
        return
    FM.normalize(doc)
    view.load_doc(doc, FS.doc_path(view.cfg_dir, doc["id"]))
    view.save_now()
