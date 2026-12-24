"""DTF PRODUCTION · Preflight (Qt). Lógica en dtf/preflight.py.

Revisa en un hilo, con progreso y Cancelar, y enseña qué pasa, dónde, por qué y cómo se arregla. «Ir a arreglarlo»
lleva a la página; nada se corrige solo.
"""
from __future__ import annotations

import copy
import os
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar)

import dtf.preflight as DF
import dtf.store as DS
import production_core as PC
import workspaces.view_kit as VK
from dtf.cut_ui import MARK
from dtf.prep_ui import ISSUE_COLORS
from textos import claro

GO = {"job": "Ir a Trabajo", "designs": "Ir a Diseños", "prep": "Ir a Preparar", "white": "Ir a Tinta blanca",
      "gang_sheet": "Ir a Planchas", "cut": "Ir a Corte"}


class _Bridge(QObject):
    progress = Signal(int, int, int, str)      # generación, hechos, total, nombre
    done = Signal(int, object, str)            # generación, informe o None, error


class PreflightPage(VK.Page):
    def __init__(self, view):
        super().__init__("Preflight", "La última mirada antes de exportar. Dice qué revisar y dónde; no cambia nada.")
        self.view = view
        self.gen = 0
        self.busy = False
        self.stop = threading.Event()
        self.bridge = _Bridge()
        self.bridge.progress.connect(self._progress)
        self.bridge.done.connect(self._done)
        self.b_run = self.primary("  Revisar el trabajo", "check")
        self.b_run.clicked.connect(lambda: self.run())
        self.b_save = self.ghost("Guardar informe…", "save", "Un archivo de texto para el taller")
        self.b_save.clicked.connect(lambda: self.export_report())
        top = self.card("Resultado")
        self.head = QLabel("")
        self.head.setObjectName("h1")
        top.add(self.head)
        self.sub = top.add(VK.note("", "muted"))
        self.old = top.add(VK.note("", "warn"))
        pr = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.b_cancel = VK.button("Cancelar", "ghost")
        self.b_cancel.clicked.connect(self.cancel)
        pr.addWidget(self.bar, 1)
        pr.addWidget(self.b_cancel)
        top.add(pr)
        listing, det = self.row("Qué revisar", "Detalle", stretches=(3, 2))
        self.filter = QComboBox()
        for k, t in (("", "Todo"), (PC.ERROR, "Solo errores"), (PC.WARNING, "Errores y avisos")):
            self.filter.addItem(t, k)
        self.filter.activated.connect(lambda _: self._fill())
        listing.add(self.filter)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.setWordWrap(True)
        self.list.setMinimumHeight(380)
        self.list.currentItemChanged.connect(lambda *_: self._detail())
        self.list.itemDoubleClicked.connect(lambda _: self.go_fix())
        listing.add(self.list, 1)
        self.parts = {}
        for k, title in (("message", "Qué pasa"), ("where", "Dónde"), ("why", "Por qué importa"),
                         ("fix", "Cómo se arregla")):
            t = QLabel(title.upper())
            t.setObjectName("blockTitle")
            lab = QLabel("")
            lab.setWordWrap(True)
            det.add(t)
            det.add(lab)
            self.parts[k] = (t, lab)
        self.b_go = VK.button("", "ghost", "open")
        self.b_go.clicked.connect(self.go_fix)
        row = QHBoxLayout()
        row.addWidget(self.b_go)
        row.addStretch(1)
        det.add(row)
        det.lay.addStretch(1)
        self._set_busy(False)

    # ------------------------------------------------------------------ revisar
    def _set_busy(self, on: bool) -> None:
        self.busy = on
        self.bar.setVisible(on)
        self.b_cancel.setVisible(on)
        self.b_run.setEnabled(not on and self.view.doc is not None)

    def run(self) -> None:
        doc = self.view.doc
        if doc is None or self.busy:
            return
        self.gen += 1
        self.stop = stop = threading.Event()
        gen, prof, cache = self.gen, copy.deepcopy(self.view.prep.profile()), self.view.prep.cache
        snap = copy.deepcopy(doc)
        self._set_busy(True)
        self.bar.setRange(0, 0)

        def work():
            try:
                rep = DF.run(snap, prof, cache, lambda n, t, name: self.bridge.progress.emit(gen, n, t, name), stop.is_set)
                self.bridge.done.emit(gen, rep, "")
            except DF.Cancelled:
                self.bridge.done.emit(gen, None, "")
            except Exception as e:  # noqa: BLE001
                self.bridge.done.emit(gen, None, str(e) or type(e).__name__)
        if getattr(self.view, "sync_render", False):
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def cancel(self) -> None:
        self.stop.set()

    def job_changed(self) -> None:
        """Se ha abierto otro trabajo: lo que se estuviera revisando ya no vale."""
        self.stop.set()
        self.gen += 1
        self._set_busy(False)

    def _progress(self, gen: int, n: int, total: int, name: str) -> None:
        if gen == self.gen and self.busy:
            self.bar.setRange(0, max(1, total))
            self.bar.setValue(n)
            self.sub.setText(f"Revisando {name}…" if name else "Terminando…")

    def _done(self, gen: int, rep: dict | None, err: str) -> None:
        if gen != self.gen:
            return
        self._set_busy(False)
        if rep is not None and self.view.doc is not None:
            self.view.doc["preflight"] = [rep]
            self.view.note_record()              # se guarda con el trabajo, pero no es un paso que deshacer
        self.refresh()
        if err:
            self.view._warn(f"No se pudo terminar la revisión: {err}")

    # ------------------------------------------------------------------ enseñar
    def refresh(self) -> None:
        doc = self.view.doc
        rep = DF.last(doc) if doc else None
        if not self.busy:
            self.b_run.setEnabled(doc is not None)
            self.head.setText(DF.headline(rep) if rep else "Sin revisar")
            self.sub.setText(time.strftime("Revisado el %d/%m/%Y a las %H:%M", time.localtime(rep["when"])) +
                             f" con el perfil «{rep['profile']}»." if rep else
                             "Abre un trabajo para revisarlo." if doc is None else "Pulsa «Revisar el trabajo».")
        old = rep is not None and DF.state(doc, self.view.prep.profile()) == "outdated"
        self.old.setText("Ha cambiado algo desde esta revisión: vuelve a revisar antes de exportar." if old else "")
        self.b_save.setEnabled(rep is not None)
        self._fill()

    def _fill(self) -> None:
        doc = self.view.doc
        rep = DF.last(doc) if doc else None
        want = self.filter.currentData()
        levels = {"": (PC.ERROR, PC.WARNING, PC.INFO), PC.ERROR: (PC.ERROR,), PC.WARNING: (PC.ERROR, PC.WARNING)}[want]
        self.list.clear()
        for i in (rep or {}).get("issues", []):
            if i["level"] in levels:
                it = QListWidgetItem(f"{MARK[i['level']]}  {i['where']}: {i['message']}")
                it.setForeground(QColor(ISSUE_COLORS[i["level"]]))
                it.setData(Qt.UserRole, i)
                self.list.addItem(it)
        if rep and not self.list.count():
            self.list.addItem("✓  Nada que revisar." if not rep["issues"] else "✓  Nada con este filtro.")
        if self.list.count() and rep:
            self.list.setCurrentRow(0)
        self._detail()

    def issue(self) -> dict | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _detail(self) -> None:
        i = self.issue()
        for k, (t, lab) in self.parts.items():
            lab.setText((i or {}).get(k, ""))
            t.setVisible(i is not None)
        self.b_go.setVisible(bool(i and i.get("go") in GO))
        if i:
            self.b_go.setText(GO.get(i.get("go"), ""))

    def go_fix(self) -> None:
        i = self.issue()
        if i:
            self.view.go_to_issue(i)

    # ------------------------------------------------------------------ guardar
    def export_report(self, path: str | None = None) -> str | None:
        doc = self.view.doc
        rep = DF.last(doc) if doc else None
        if rep is None:
            return None
        if path is None:
            out = DS.output_dir(self.view.cfg, doc["id"])
            os.makedirs(out, exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(self, "Guardar informe", os.path.join(out, "revision.txt"),
                                                  "Texto (*.txt)")
            if not path:
                return None
        try:
            with open(path + ".part", "w", encoding="utf-8") as f:
                f.write(DF.text(doc, rep))
            os.replace(path + ".part", path)
        except OSError as e:
            self.view._warn(f"No se pudo guardar: {claro(e)}")
            return None
        return path
