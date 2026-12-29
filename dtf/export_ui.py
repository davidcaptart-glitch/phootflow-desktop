"""DTF PRODUCTION · Exportar (Qt). Lógica en dtf/export.py.

La plancha a tamaño real en archivos: color con transparencia, máscara de blanco, corte y ficha. Antes pasa el
preflight si hace falta; todo corre en un hilo con progreso y Cancelar.
"""
from __future__ import annotations

import copy
import os
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QProgressBar

import dtf.export as DE
import dtf.model as DM
import dtf.preflight as DF
import dtf.store as DS
import production_core as PC
import workspaces.view_kit as VK
from textos import coma

ALL = "*"
FATAL = {"missing", "unreadable", "no_size", "items_no_size"}        # con esto no hay archivo posible
CHECKS = (("mask", "Máscara de tinta blanca (PNG aparte)", "En grises, a la misma medida que el color"),
          ("svg", "Corte en SVG", "Solo si algún diseño lleva corte"), ("dxf", "Corte en DXF", "En milímetros"),
          ("pdf", "Corte en PDF", "Con el corte en su tinta plana; hasta 5 m de largo"),
          ("zip", "Además, un ZIP con todo", "Los mismos archivos juntos, para mandarlos al taller"))


class _Bridge(QObject):
    progress = Signal(int, float, str)
    reviewed = Signal(int, object, str)       # vuelta, informe o None, error
    done = Signal(int, object, str)           # vuelta, fichas exportadas, error («» = bien o cancelado)


class ExportPage(VK.Page):
    def __init__(self, view):
        super().__init__("Exportar", "La plancha a su tamaño real, en archivos para el taller.")
        self.view = view
        self.busy = False
        self.gen = 0
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.folder: str | None = None          # elegida a mano para este trabajo; None = la del trabajo
        self.opt = dict(DE.OPTIONS)
        self.bridge = _Bridge()
        self.bridge.progress.connect(self._progress)
        self.bridge.reviewed.connect(self._reviewed)
        self.bridge.done.connect(self._done)
        self.b_run = self.primary("  Exportar plancha", "export")
        self.b_run.clicked.connect(lambda: self.start())
        what, files = self.row("Qué plancha", "Qué archivos", stretches=(1, 1))
        self.box = QComboBox()
        self.box.activated.connect(lambda _: self._sync())
        what.add(self.box)
        self.size = QLabel("")
        self.size.setWordWrap(True)
        what.add(self.size)
        self.how = what.add(VK.note("", "muted"))
        self.pre = what.add(VK.note("", "warn"))
        what.lay.addStretch(1)
        lab = QLabel("Plancha en color (PNG con transparencia)")
        lab.setToolTip("Siempre se exporta")
        files.add(lab)
        self.checks = {}
        for key, text, tip in CHECKS:
            c = QCheckBox(text)
            c.setToolTip(tip)
            c.setChecked(self.opt[key])
            c.toggled.connect(lambda on, k=key: self.opt.__setitem__(k, bool(on)))
            files.add(c)
            self.checks[key] = c
        files.add(VK.note("Siempre va una ficha con las medidas, las copias y los valores usados.", "faint"))
        where = self.card("Dónde")
        fr = QHBoxLayout()
        self.dir_lbl = QLabel("")
        self.dir_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.dir_lbl.setWordWrap(True)
        fr.addWidget(self.dir_lbl, 1)
        self.b_dir = VK.button("Cambiar…", "ghost", "folder")
        self.b_dir.clicked.connect(lambda: self.choose_folder())
        fr.addWidget(self.b_dir)
        self.b_open = VK.button("Abrir la carpeta", "ghost", "open")
        self.b_open.clicked.connect(lambda: self._open_dir(self.target()))
        fr.addWidget(self.b_open)
        where.add(fr)
        out = self.card("Resultado", stretch=1)
        self.state = QLabel("")
        self.state.setWordWrap(True)
        out.add(self.state)
        pr = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.b_cancel = VK.button("Cancelar", "ghost")
        self.b_cancel.clicked.connect(self.cancel)
        pr.addWidget(self.bar, 1)
        pr.addWidget(self.b_cancel)
        out.add(pr)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.setMinimumHeight(150)
        out.add(self.list, 1)
        out.add(VK.note(DE.UNVERIFIED, "warn"))
        self._set_busy(False)

    # ------------------------------------------------------------------ enseñar
    def _open_dir(self, path: str) -> None:
        os.makedirs(path, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def target(self) -> str:
        if self.folder:
            return self.folder
        return DS.output_dir(self.view.cfg, self.view.doc["id"]) if self.view.doc else ""

    def choose_folder(self, path: str | None = None) -> None:
        path = path or QFileDialog.getExistingDirectory(self, "Dónde guardar lo exportado", self.target())
        if path:
            self.folder = path
            self._sync()

    def job_changed(self) -> None:
        """Otro trabajo a la vista. Lo que se esté exportando sigue: se apunta en su trabajo al acabar."""
        self.folder = None

    def sheets(self) -> list[dict]:
        return [s for s in (self.view.doc or {}).get("sheets", []) if s["items"]]

    def refresh(self) -> None:
        cur = self.box.currentData()
        self.box.clear()
        full = self.sheets()
        for s in full:
            self.box.addItem(s["name"], s["id"])
        if len(full) > 1:
            self.box.addItem("Todas las planchas", ALL)
        self.box.setCurrentIndex(max(0, self.box.findData(cur)))
        self._sync()

    def picked(self) -> list[dict]:
        k = self.box.currentData()
        return [s for s in self.sheets() if k == ALL or s["id"] == k]

    def _sync(self) -> None:
        doc, prof = self.view.doc, self.view.prep.profile()
        some = self.picked()
        self.box.setEnabled(bool(some) and not self.busy)
        self.b_run.setEnabled(bool(some) and not self.busy)
        self.b_run.setText("  Exportar todas" if self.box.currentData() == ALL else "  Exportar plancha")
        self.dir_lbl.setText("—" if doc is None else VK.short_path(self.folder) if self.folder else "Carpeta «salida» del trabajo")
        self.dir_lbl.setToolTip(self.target())
        self.b_dir.setEnabled(doc is not None and not self.busy)
        self.b_open.setEnabled(doc is not None)
        lines = []
        for s in some:
            p = DE.plan(doc, s, prof)
            lines.append((f"{s['name']}: " if len(some) > 1 else "") + f"{coma(p['width_mm'] / 10):g} × {coma(p['length_mm'] / 10):.1f} cm"
                         f" · {p['w']} × {p['h']} px a {coma(p['dpi']):g} ppp · {PC.n_of(p['copies'], 'copia', 'copias')}")
        self.size.setText("\n".join(lines) if some else "Abre un trabajo y coloca sus diseños en una plancha." if
                          doc is None or not doc["sheets"] else "Las planchas están vacías.")
        if some:
            self.how.setText(("La plancha sale ya en espejo: lo pide el taller." if p["mirror"] else
                              "Sale sin espejo: lo pone el programa de la impresora del taller (RIP).") + " En la máscara, " +
                             ("lo oscuro" if p["dark"] else "lo claro") + " lleva tinta blanca.")
        else:
            self.how.setText("")
        st = DF.state(doc, prof) if doc else "current"
        rep = DF.last(doc) if doc else None
        self.pre.setText("" if not some else "Antes de exportar se revisará el trabajo." if st != "current" else
                         f"Preflight: {DF.headline(rep)}.")
        if not self.busy:
            self._history()

    def _history(self) -> None:
        self.list.clear()
        ex = (self.view.doc or {}).get("exports", [])
        for r in reversed(ex[-20:]):
            fs = r.get("files") or []
            size = sum(f.get("bytes", 0) for f in fs) / 1e6
            self.list.addItem(f"{self.view.when(r.get('when', 0))}  {r.get('sheet_name', '')} · {len(fs)} archivos · "
                              f"{coma(size):.1f} MB\n    {r.get('path', '')}")
        if not ex:
            self.list.addItem("Todavía no se ha exportado nada de este trabajo.")

    def _set_busy(self, on: bool) -> None:
        self.busy = on
        self.bar.setVisible(on)
        self.b_cancel.setVisible(on)
        self.b_cancel.setEnabled(True)
        for c in self.checks.values():
            c.setEnabled(not on)
        self._sync()

    # ------------------------------------------------------------------ exportar
    def _spawn(self, fn) -> None:
        if getattr(self.view, "sync_render", False):
            fn()
        else:
            self.thread = threading.Thread(target=fn, daemon=True)
            self.thread.start()

    def start(self) -> None:
        """Revisa si hace falta y exporta la plancha elegida (o todas)."""
        some = self.picked()
        if self.busy or not some:
            return
        self.gen += 1
        self.stop = threading.Event()
        gen, stop = self.gen, self.stop
        doc, prof, cache = copy.deepcopy(self.view.doc), copy.deepcopy(self.view.prep.profile()), self.view.prep.cache
        self.job = {"doc": doc, "profile": prof, "ids": [s["id"] for s in some], "folder": self.target(),
                    "opt": dict(self.opt)}
        self.bar.setValue(0)
        self.state.setText("Revisando el trabajo…")
        self._set_busy(True)
        if DF.state(doc, prof) == "current":
            self._reviewed(gen, DF.last(doc), "")
            return

        def review():
            rep, err = None, ""
            try:
                rep = DF.run(doc, prof, cache, cancelled=stop.is_set)
            except DF.Cancelled:
                pass
            except Exception as e:  # noqa: BLE001
                err = str(e) or type(e).__name__
            self.bridge.reviewed.emit(gen, rep, err)
        self._spawn(review)

    def _reviewed(self, gen: int, rep: dict | None, err: str) -> None:
        if gen != self.gen or not self.busy:
            return
        if rep is None or self.stop.is_set():
            self._done(gen, [], f"No se pudo revisar el trabajo: {err}" if err else "")
            return
        doc = self.view.doc
        if doc is not None and doc["id"] == self.job["doc"]["id"]:
            doc["preflight"] = [rep]
            self.view.note_record()
        others = {s["id"] for s in self.job["doc"]["sheets"]} - set(self.job["ids"])
        used = {it["design"] for s in self.job["doc"]["sheets"] if s["id"] in self.job["ids"] for it in s["items"]}
        errs = [i for i in rep["issues"] if i["level"] == PC.ERROR and i.get("sheet") not in others
                and (not i.get("design") or i["design"] in used)]
        fatal = [i for i in errs if i["code"] in FATAL]
        if fatal:                                                # no hay «igualmente» que valga: faltaría un diseño
            self.view._warn("Así no se puede exportar:\n" + "\n".join(f"• {i['where']}: {i['message']} {i['fix']}"
                                                                       for i in fatal[:6]))
            self._done(gen, [], "")
            self.view.show_section("preflight")
            return
        if errs and not self.view._ask("La revisión (preflight) ha encontrado errores:\n" + "\n".join(
                f"• {i['where']}: {i['message']}" for i in errs[:6]) + ("\n…" if len(errs) > 6 else "") +
                "\n\n¿Exportar igualmente?"):
            self._done(gen, [], "")
            self.view.show_section("preflight")
            return
        job, stop = self.job, self.stop

        def work():
            recs, bad, n = [], "", len(job["ids"])
            try:
                for i, sid in enumerate(job["ids"]):
                    name = DM.sheet(job["doc"], sid)["name"] + ": " if n > 1 else ""
                    recs.append(DE.export_plate(job["doc"], sid, job["profile"], job["folder"], job["opt"],
                                                self.view.prep.cache, lambda f, t: self.bridge.progress.emit(
                                                    gen, (i + f) / n, name + t if t else ""), stop.is_set))
            except DE.Cancelled:
                pass
            except Exception as e:  # noqa: BLE001 — lo exportado antes se queda y se apunta
                bad = str(e) or type(e).__name__
            self.bridge.done.emit(gen, recs, bad)
        self._spawn(work)

    def _progress(self, gen: int, f: float, text: str) -> None:
        if gen == self.gen and self.busy:
            self.bar.setValue(int(f * 1000))
            if text and not self.stop.is_set():
                self.state.setText(text)

    def cancel(self) -> None:
        self.stop.set()
        self.b_cancel.setEnabled(False)
        self.state.setText("Cancelando…")

    def _done(self, gen: int, recs: list, err: str) -> None:
        if gen != self.gen:
            return
        if recs:
            self._record(recs)
        cancelled = self.stop.is_set() and not err and len(recs) < len(self.job["ids"])
        if recs:
            c = recs[-1]["checked"]
            text = (f"Exportado en {self.job['folder']}. Comprobado al leer el archivo: {coma(c['width_mm'] / 10):.1f} × "
                    f"{coma(c['length_mm'] / 10):.1f} cm a {coma(c['dpi']):g} ppp y {PC.n_of(c['copies'], 'copia', 'copias')} en su sitio.")
            if self.job["opt"]["svg"] or self.job["opt"]["dxf"] or self.job["opt"]["pdf"]:
                if not any(r["cut"] for r in recs):
                    text += " Sin archivo de corte: ningún diseño lleva corte."
            self.state.setText(("Cancelado; lo ya terminado se queda. " if cancelled else "") + text)
        else:
            self.state.setText("Cancelado: no ha quedado ningún archivo a medias." if cancelled else
                               f"No se ha exportado: {err}" if err else "")
        self._set_busy(False)
        if err:
            self.view._warn(f"No se pudo exportar: {err}")

    def _record(self, recs: list[dict]) -> None:
        """Apunta lo exportado en su trabajo, aunque ya haya otro a la vista, y se lo cuenta a LIBRARY."""
        clean = [{k: v for k, v in r.items() if k != "all"} for r in recs]
        did = self.job["doc"]["id"]
        cur = self.view.doc
        if cur is not None and cur["id"] == did:
            cur["exports"] = (cur["exports"] + clean)[-100:]
            self.view.note_record()
        else:
            try:
                doc = DS.STORE.load(self.view.cfg, did)
                doc["exports"] = (doc["exports"] + clean)[-100:]
                DS.STORE.save(self.view.cfg, doc)
            except (OSError, ValueError, KeyError):              # se ha borrado mientras tanto: los archivos quedan
                pass
        import export_visible as EV
        EV.note_exports([r["path"] for r in recs], None, "dtf")

    def shutdown(self) -> None:
        """Al cerrar: se cancela y se espera un momento para que no queden archivos a medias."""
        self.stop.set()
        self.gen += 1
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(10)
