"""LIBRARY · «Mis modelos 3D» en la pantalla de LIBRARY (D-244, fase 1). El motor es `library/models3d.py`.

- `ModelsPage`: la página «3D» del centro, con el estilo de Explorar: tus carpetas de modelos, un solo catálogo con dos
  vistas («Todos · FORMS 3D · SCULPT 3D»), buscar, filtro de licencia y la rejilla con sus miniaturas. Lee en un hilo
  (`ScanThread`: lo nuevo o cambiado; lo demás no se relee) y pinta las miniaturas en ese hilo con su contexto OpenGL.
- `ModelSection`: en la columna del archivo elegido, «MODELO 3D» (medidas, unidades —a mano si el archivo no las dice—,
  triángulos o sólido, cerrada, materiales y texturas, avisos, dónde se abre) y «PROCEDENCIA Y LICENCIA» (licencia,
  autor, web y nota, a mano; lo que dice el archivo solo como pista). Sin licencia: «solo uso privado» y por qué.

Nada aquí copia, mueve ni toca un modelo. «Abrir» y «Abrir en ▾» son los de siempre (`library.link`): RENDER para GLB,
OBJ y escenas, FORMS para STEP, IGES y lo suyo (.pfpart, .pfweld, .pfasm); lo que RENDER aún no abre (STL, PLY, 3MF, glTF) se dice y va con Windows.
"""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QMenu,
                               QPushButton, QVBoxLayout, QWidget)

import icons as IC
from library import models3d as M
from textos import claro

OPENS_IN = {".glb": "RENDER", ".obj": "RENDER", ".step": "FORMS", ".stp": "FORMS", ".iges": "FORMS", ".igs": "FORMS", ".sldprt": "FORMS", ".x_t": "FORMS", ".x_b": "FORMS",
            ".pfpart": "FORMS", ".pfweld": "FORMS", ".pfasm": "FORMS", ".pfform": "FORMS", ".pfsculpt": "SCULPT"}
SAID = {"author": "autor", "license": "licencia", "copyright": "copyright", "note": "nota"}
LICENSE_FILTERS = (("", "Cualquier licencia"), ("ok", "Se puede compartir"), ("private", "Solo uso privado"))


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _ui():
    import library_ui as LU          # las piezas de la pantalla (etiquetas, botones, rejilla), sin importarla al cargar
    return LU


def make_engine():
    """El motor de sólidos de FORMS si está en este equipo (se arranca al primer uso, en su proceso); si no, None."""
    try:
        from forms import engine as FE
        return FE.Engine() if FE.find() else None
    except Exception:                                # noqa: BLE001 — sin motor, las fichas lo dicen
        return None


class ScanThread(QThread):
    """Lee las carpetas en un hilo; las miniaturas, con su contexto OpenGL (la superficie llega del hilo principal).
    Con el motor de sólidos, al final mide los STEP e IGES uno a uno (`measuring`); parar corta también eso y el
    proceso del motor se cierra al acabar, pase lo que pase."""
    progress = Signal(int, int, str)
    measuring = Signal(int, int, str)
    done = Signal(dict)

    def __init__(self, cat, cfg_dir: str, surface=None, engine_factory=make_engine, parent=None):
        super().__init__(parent)
        self.cat, self.cfg, self.surface = cat, cfg_dir, surface
        self.engine_factory = engine_factory
        self.halt = threading.Event()

    def stop(self) -> None:
        self.halt.set()

    def run(self) -> None:
        thumb = engine = None
        try:
            if self.surface is not None:
                thumb = M.make_thumbnailer(self.surface)
            engine = self.engine_factory() if self.engine_factory else None
            r = M.scan(self.cat, self.cfg, engine=engine, thumb=thumb, cancelled=self.halt.is_set, stop=self.halt,
                       progress=lambda i, n, name: self.progress.emit(i, n, name),
                       measure_progress=lambda i, n, name: self.measuring.emit(i, n, name))
        except Exception as e:                       # noqa: BLE001 — un fallo no tumba la pantalla
            r = {"read": 0, "error": str(e) or type(e).__name__}
        finally:
            if thumb is not None:
                thumb.close()
            if engine is not None:
                engine.close()
        self.done.emit(r)


class ModelsPage(QWidget):
    """La página «3D» de LIBRARY."""

    def __init__(self, win):
        super().__init__()
        LU = _ui()
        self.win, self.cat, self.cfg = win, win.cat, win.cfg
        self.thread: ScanThread | None = None
        self.sync = False                            # las pruebas leen sin hilo
        self.engine_factory = make_engine
        self._again = False
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(LU._label("Mis modelos 3D", "h1"))
        head.addStretch(1)
        self.b_folders = QPushButton("Carpetas")
        self.b_folders.setObjectName("ghost")
        self.b_folders.setIcon(IC.icon("folder", 16))
        self.folder_menu = QMenu(self.b_folders)
        self.folder_menu.aboutToShow.connect(self._fill_folders)
        self.b_folders.setMenu(self.folder_menu)
        head.addWidget(self.b_folders)
        head.addWidget(LU._button("Añadir carpeta…", "ghost", self.add_folder, "plus"))
        v.addLayout(head)
        v.addWidget(LU._label("Los modelos de tus carpetas, sin copiarlos: PhootFlow solo apunta dónde están y no los "
                              "mueve ni los toca. Sin licencia conocida, un modelo es de uso privado: no se comparte "
                              "ni se entrega.", "muted", True))
        row = QHBoxLayout()
        bar = QFrame()
        bar.setObjectName("segBar")
        seg = QHBoxLayout(bar)
        seg.setContentsMargins(2, 2, 2, 2)
        seg.setSpacing(2)
        self.view_grp = QButtonGroup(self)
        self.view_btn: dict[str, QPushButton] = {}
        for key, name in (("", "Todos"), ("forms", M.VIEWS["forms"]), ("sculpt", M.VIEWS["sculpt"])):
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            self.view_grp.addButton(b)
            seg.addWidget(b)
            self.view_btn[key] = b
        self.view = ""
        self.view_btn[""].setChecked(True)
        row.addWidget(bar)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Buscar modelo…")
        self.q.setClearButtonEnabled(True)
        self.q.textChanged.connect(lambda _t: self.refresh())
        row.addWidget(self.q, 1)
        self.lic = QComboBox()
        for k, lb in LICENSE_FILTERS:
            self.lic.addItem(lb, k)
        self.lic.currentIndexChanged.connect(lambda _i: self.refresh())
        row.addWidget(self.lic)
        v.addLayout(row)
        self.hint = LU._label("", "faint", True)
        v.addWidget(self.hint)
        self.count = LU._label("", "meta")
        v.addWidget(self.count)
        self.grid = LU.AssetGrid(win)
        self.grid.picked.connect(lambda aid: win.pick_asset(aid))
        win.grids.append(self.grid)
        v.addWidget(self.grid, 1)
        self.empty = LU._label("", "empty", True)
        self.empty.setAlignment(Qt.AlignCenter)
        v.addWidget(self.empty, 1)

    # ---------------------------------------------------------- carpetas
    def add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Elegir una carpeta con modelos 3D")
        if d:
            M.add_folder(self.cfg, d)
            self.scan()

    def _fill_folders(self) -> None:
        self.folder_menu.clear()
        fs = M.folders(self.cfg)
        if not fs:
            a = self.folder_menu.addAction("Aún no has elegido ninguna carpeta")
            a.setEnabled(False)
        for f in fs:
            sub = self.folder_menu.addMenu(f)
            sub.addAction("Dejar de mirarla (no borra nada)", lambda f=f: self.remove_folder(f))
        self.folder_menu.addSeparator()
        self.folder_menu.addAction("Volver a leer", self.scan)

    def remove_folder(self, folder: str) -> None:
        if self.win.ask(f"¿Dejar de mirar «{folder}»?\n\nSus fichas salen de Library. Los archivos no se tocan."):
            M.remove_folder(self.cfg, folder, self.cat)
            self.refresh()

    # ---------------------------------------------------------- leer
    def scan(self) -> None:
        if self.win._closed or not (M.folders(self.cfg) or M.module_docs(self.cat)
                                    or (self.engine_factory and M.to_measure(self.cat))):
            self.refresh()
            return
        if self.sync:
            engine = self.engine_factory() if self.engine_factory else None
            try:
                self._done(M.scan(self.cat, self.cfg, engine=engine))
            finally:
                if engine is not None:
                    engine.close()
            return
        if self.thread is not None and self.thread.isRunning():
            self._again = True
            return
        from render3d import gl as RG
        try:
            surface = RG.offscreen_surface()         # en el hilo principal: Qt lo pide así
        except Exception:                            # noqa: BLE001 — sin OpenGL, fichas sin miniatura
            surface = None
        self.thread = ScanThread(self.cat, self.cfg, surface, self.engine_factory, self)
        self.thread.progress.connect(self._progress)
        self.thread.measuring.connect(self._measuring)
        self.thread.done.connect(self._done)
        self.hint.setText("Leyendo tus modelos…")
        self.thread.start()

    def _progress(self, i: int, n: int, name: str) -> None:
        if not self.win._closed:
            self.hint.setText(f"Leyendo {i + 1} de {n}: {name}")
            if i and i % 50 == 0:
                self.refresh()

    def _measuring(self, i: int, n: int, name: str) -> None:
        if not self.win._closed:
            self.hint.setText(f"Midiendo sólidos, {i + 1} de {n}: {name}… (puede tardar; lo demás ya se puede usar)")
            self.refresh()

    def _done(self, r: dict) -> None:
        if self.win._closed:
            return
        bits = []
        if r.get("error"):
            bits.append("No se ha podido leer: " + r["error"])
        if r.get("read"):
            bits.append(f"{r['read']} leídos")
        if r.get("measured"):
            bits.append(_n(r["measured"], "sólido medido", "sólidos medidos"))
        if r.get("failed"):
            bits.append(f"{r['failed']} no se abren (mira su ficha)")
        if r.get("missing"):
            bits.append(f"{r['missing']} ya no están en su sitio")
        self.hint.setText(" · ".join(bits))
        self.win.refresh_stats()
        self.win.thumbs = {k: v for k, v in self.win.thumbs.items()
                           if not (self.cat.asset(k) or {}).get("meta", {}).get("m3d")}   # miniaturas nuevas
        for a in M.models(self.cat):
            self.win.loader.forget(a["id"])
        self.refresh()
        if self._again:
            self._again = False
            QTimer.singleShot(0, self.scan)

    def stop(self) -> None:
        if self.thread is not None:
            self.thread.stop()

    # ---------------------------------------------------------- ver
    def set_view(self, key: str) -> None:
        self.view = key
        self.view_btn[key].setChecked(True)
        self.refresh()

    def rows(self) -> list[dict]:
        rows = M.models(self.cat, self.view or None)
        t = self.q.text().strip().lower()
        if t:
            rows = [a for a in rows if t in (a["name"] + " " + a["path"]).lower()]
        lic = self.lic.currentData()
        if lic == "ok":
            rows = [a for a in rows if M.share_state(a)["ok"]]
        elif lic == "private":
            rows = [a for a in rows if not M.share_state(a)["ok"]]
        return rows

    def refresh(self) -> None:
        if self.win._closed:
            return
        rows = self.rows()
        self.grid.fill(rows)
        allm = M.models(self.cat)
        nf = sum(1 for a in allm if M.view_of(a) == "forms")
        self.view_btn["forms"].setText(f"{M.VIEWS['forms']} · {nf}")
        ns = sum(1 for a in allm if M.view_of(a) == "sculpt")       # lo que no se abre no es de ninguna vista
        self.view_btn["sculpt"].setText(f"{M.VIEWS['sculpt']} · {ns}")
        self.view_btn[""].setText(f"Todos · {len(allm)}")
        self.count.setText(f"{len(rows)} modelos")
        fs = M.folders(self.cfg)
        self.empty.setText("" if rows else (
            "Elige con «Añadir carpeta…» dónde guardas tus modelos 3D (GLB, glTF, OBJ, STL, PLY, 3MF, STEP, IGES). "
            "Se apuntan donde están: no se copian ni se mueven. Tus figuras de SCULPT y piezas de FORMS salen solas."
            if not fs and not allm else "Ningún modelo con estos filtros."))
        self.empty.setVisible(not rows)
        self.grid.setVisible(bool(rows))


class ModelSection(QWidget):
    """«MODELO 3D» y «PROCEDENCIA Y LICENCIA» en la columna del archivo elegido."""

    def __init__(self, panel):
        super().__init__()
        LU = _ui()
        self.panel, self.cat = panel, panel.cat
        self.aid: str | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(LU._rule())
        v.addWidget(LU._label("MODELO 3D", "cardTitle"))
        self.facts = LU._label("", "meta", True)
        self.facts.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.facts)
        urow = QHBoxLayout()
        self.units_lb = LU._label("Unidades:", "meta")
        self.units = QComboBox()
        self.units.addItem("Sin unidades", "")
        for k in ("mm", "cm", "m", "in", "ft"):
            self.units.addItem(M.UNIT_NAMES[k].capitalize(), k)
        self.units.setToolTip("El archivo no dice en qué unidades está: elige tú cuáles son. PhootFlow no las supone.")
        self.units.activated.connect(self._set_units)
        urow.addWidget(self.units_lb)
        urow.addWidget(self.units, 1)
        v.addLayout(urow)
        self.opens = LU._label("", "faint", True)
        v.addWidget(self.opens)
        self.notes = LU._label("", "warn", True)
        v.addWidget(self.notes)
        v.addWidget(LU._rule())
        v.addWidget(LU._label("PROCEDENCIA Y LICENCIA", "cardTitle"))
        self.state = LU._label("", "warn", True)
        v.addWidget(self.state)
        self.credit = LU._label("", "muted", True)
        v.addWidget(self.credit)
        self.declared = LU._label("", "faint", True)
        v.addWidget(self.declared)
        self.lic = QComboBox()
        for k, d in M.LICENSES.items():
            self.lic.addItem(d["name"], k)
        self.author = QLineEdit()
        self.author.setPlaceholderText("Autor")
        self.url = QLineEdit()
        self.url.setPlaceholderText("Web de donde viene (https://…)")
        self.note = QLineEdit()
        self.note.setPlaceholderText("Nota (factura, permiso del cliente…)")
        for w in (self.lic, self.author, self.url, self.note):
            v.addWidget(w)
        row = QHBoxLayout()
        row.addWidget(LU._button("Guardar", "ghost", self.save, "check"))
        row.addStretch(1)
        v.addLayout(row)

    def show_asset(self, a: dict | None) -> None:
        m = ((a or {}).get("meta") or {}).get("m3d")
        self.setVisible(bool(m))
        if not m:
            self.aid = None
            return
        self.aid = a["id"]
        bits = [m.get("format") or ""]
        if m.get("error"):
            bits.append("no se abre")
        elif m.get("kind") == "solid":
            sd = m.get("solid") or {}
            if sd.get("engine"):
                nb, ok = sd.get("bodies", 0), sd.get("valid", 0)
                bits.append(_n(nb, "pieza", "piezas"))
                bits.append(("cerrada" if nb == 1 else "todas cerradas") if ok == nb and nb else
                            "abierta (no es un sólido válido)" if nb == 1 else
                            "ninguna cerrada" if not ok else f"{ok} de {nb} cerradas")
            elif sd.get("declared"):
                d = sd["declared"]
                if d.get("solids"):
                    bits.append("declara " + _n(d["solids"], "sólido", "sólidos")
                                + (f", {d['faces']} caras" if d.get("faces") else ""))
                elif d.get("surfaces"):
                    bits.append("declara " + _n(d["surfaces"], "superficie", "superficies") + ", sin sólido")
            elif sd.get("params") is not None:
                bits.append(f"{sd['params']} parámetros")
        else:
            if m.get("tris") is not None:
                bits.append(f"{m['tris']:,} triángulos".replace(",", "."))
            if m.get("parts", 0) > 1:
                bits.append(f"{m['parts']} partes")
        size = M.size_text(m)
        if size:
            bits.append(size)
        if m.get("kind") == "solid" and (m.get("solid") or {}).get("engine"):
            vol = (m.get("solid") or {}).get("volume")
            if vol:
                bits.append(f"{vol / 1000:,.1f} cm³".replace(",", " ").replace(".", ","))
        elif m.get("closed") is not None:
            bits.append("cerrada" if m["closed"] else "abierta (no es estanca)")
        if m.get("materials"):
            bits.append(_n(m["materials"], "material", "materiales"))
        if m.get("textures"):
            big = max((t.get("w") or 0) for t in m["textures"])
            bits.append(_n(len(m["textures"]), "textura", "texturas") + (f" (hasta {big} px)" if big else ""))
        self.facts.setText(" · ".join(b for b in bits if b))
        file_units = m.get("format") in ("OBJ", "STL", "PLY") or (m.get("format") == "3MF" and not m.get("units"))
        self.units_lb.setVisible(file_units and not m.get("error"))
        self.units.setVisible(file_units and not m.get("error"))
        self.units.setCurrentIndex(max(0, self.units.findData(m.get("units") or "")))
        ext = os.path.splitext(a["path"])[1].lower()
        where = OPENS_IN.get(ext)
        self.opens.setText(f"Se abre en {where}." if where else
                           "" if m.get("error") else f"{M.MESH_EXT.get(ext, ext)}: RENDER aún no lo abre; se abre con "
                                                    "su programa de Windows.")
        notes = [m["error"]] if m.get("error") else list(m.get("notes") or [])
        self.notes.setText("\n".join(notes[:6]))
        self.notes.setVisible(bool(notes))
        st = M.share_state(a)
        self.state.setObjectName("warn" if not st["ok"] else "meta")
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        self.state.setText(st["why"] or f"{st['license_name']}: se puede compartir y entregar.")
        self.credit.setText(st["credit"])
        self.credit.setVisible(bool(st["credit"]))
        dec = m.get("declared") or {}
        said = [f"{SAID[k]}: {v}" for k, v in dec.items() if k in SAID and v]
        self.declared.setText("El archivo dice — " + " · ".join(said) + ". Es una pista: compruébalo antes de ponerlo."
                              if said else "")
        self.declared.setVisible(bool(said))
        r = M.rights_of(a)
        self.lic.setCurrentIndex(max(0, self.lic.findData(r["license"])))
        self.author.setText(r["author"] or "")
        self.url.setText(r["url"] or "")
        self.note.setText(r["note"] or "")

    def _set_units(self) -> None:
        if self.aid:
            M.set_units(self.cat, self.aid, self.units.currentData() or None)
            self.panel.show_asset(self.aid)

    def save(self) -> None:
        if not self.aid:
            return
        try:
            M.set_rights(self.cat, self.aid, self.lic.currentData(), self.author.text(), self.url.text(),
                         self.note.text())
        except ValueError as e:
            self.panel.win.info(claro(e))
            return
        self.panel.show_asset(self.aid)
        page = getattr(self.panel.win, "models_page", None)
        if page is not None:
            page.refresh()


def thumb_source(cfg_dir: str, a: dict) -> str:
    """De dónde sale la miniatura de un archivo: la imagen pintada de un modelo 3D, o el propio archivo."""
    m = (a.get("meta") or {}).get("m3d")
    if m and m.get("thumb"):
        return os.path.join(cfg_dir, "biblioteca", "miniaturas3d", m["thumb"])
    return a.get("path") or ""
