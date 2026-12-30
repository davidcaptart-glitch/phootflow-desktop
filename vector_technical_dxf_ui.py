"""VECTOR · abrir DXF y DWG, y guardar DXF, en capas técnicas (D-216, pieza 6; maqueta aprobada VTec4; DWG: D-531).

- `open_dxf(view, ruta)` (.dxf o .dwg, la misma puerta y el mismo informe): lee en un hilo con una ventana de progreso con Cancelar (`_Reader`). Si el DXF no dice sus
  unidades (`$INSUNITS`) y no hay unas recordadas para su carpeta, pregunta con `UnitsDialog`: cada medida con el
  tamaño que saldría y con qué se compara, **ninguna marcada**, «Abrir» desactivado hasta elegir, y «Recordar para
  los archivos de esta carpeta». Un dibujo que pasa del tope de elementos pregunta si traer solo una parte (no sirve
  para fabricar). Se abre como documento nuevo con una capa técnica por capa del DXF y el informe en el panel.
- `DxfPanel(view)` («dxf» en el DockHost): el informe del último DXF abierto en tres bloques (✓ traído exacto,
  ≈ aproximado, ✕ no se ha podido traer) y «Guardar DXF» (para el taller: R12 en mm) con lo que pasará antes de
  guardar, la casilla de las líneas de construcción, «Guardar DXF…» y «Guardar en DWG · Próximamente».
- `save_dialog(view)`: pide la ruta y guarda las capas técnicas con `vector_technical_dxf.save`.

Diálogos por `_ask_units`, `_ask_partial`, `_ask_open`, `_ask_save`, `_info` (sustituibles en las pruebas); `SYNC`
lee sin hilo."""
from __future__ import annotations

import os

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QProgressDialog, QPushButton, QVBoxLayout, QWidget)

import theme as T
import vector_technical as VTE
import vector_technical_dxf as VX
from settings_link import tr
from sketch2d import dxf as DX
from textos import claro

SYNC = False                        # pruebas: leer sin hilo
TITLE = "DXF"
BIG = 5000                          # elementos a partir de los que el panel no adelanta lo que se guardaría


# ------------------------------------------------------------------ estilo (tokens de theme.py)

def _qss() -> str:
    return (f"QWidget#vxDxf, QDialog#vxDxfUnits {{ background: {T.SURFACE}; }}"
            f"QLabel#dxTitle {{ color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 700; }}"
            f"QLabel#dxMuted {{ color: {T.MUTED}; font-size: 13px; }}"
            f"QLabel#dxText {{ color: {T.TEXT_SOFT}; font-size: 13px; }}"
            f"QLabel#dxHead {{ font-size: 12px; font-weight: 700; letter-spacing: 0.5px; }}"
            f"QFrame#dxCard {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 10px; }}"
            f"QPushButton#dxUnit {{ text-align: left; padding: 9px 12px; border-radius: 9px;"
            f" border: 1px solid {T.EDGE}; background: {T.CHROME}; color: {T.TEXT_STRONG}; font-size: 13px; }}"
            f"QPushButton#dxUnit:hover {{ border-color: {T.EDGE_HOVER}; }}"
            f"QPushButton#dxUnit:checked {{ border: 2px solid {T.OK}; }}"
            f"QPushButton#dxBtn {{ height: 28px; padding: 0 14px; border-radius: 8px; border: 1px solid {T.EDGE};"
            f" background: {T.SURFACE}; color: {T.TEXT_STRONG}; font-size: 13px; }}"
            f"QPushButton#dxBtn:hover {{ border-color: {T.EDGE_HOVER}; }}"
            f"QPushButton#dxBtn:disabled {{ color: {T.MUTED}; }}"
            f"QPushButton#dxSoon {{ height: 28px; padding: 0 12px; border-radius: 8px; border: 1px dashed {T.EDGE};"
            f" background: transparent; color: {T.MUTED}; font-size: 13px; }}")


def _label(text: str, name: str = "dxText") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(True)
    return lb


# ------------------------------------------------------------------ pregunta de unidades

class UnitsDialog(QDialog):
    """«¿En qué unidades?»: ninguna marcada; Abrir solo con una elegida."""

    def __init__(self, parent, filename: str, hint: dict):
        super().__init__(parent)
        self.setObjectName("vxDxfUnits")
        self.setStyleSheet(_qss())
        self.setWindowTitle(tr(f"Abrir «{filename}»"))
        self.choice: str | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(_label(tr(f"Abrir «{filename}»"), "dxTitle"))
        lay.addWidget(_label(tr("El archivo no dice en qué medida está dibujado. Elige la que tenga sentido: así "
                                "saldría la pieza. No hay ninguna marcada a propósito."), "dxMuted"))
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for op in VX.units_options(hint):
            b = QPushButton(f"{op['title']}\n{op['size']} · {op['note']}")
            b.setObjectName("dxUnit")
            b.setCheckable(True)
            b.setChecked(False)
            b.clicked.connect(lambda _=False, u=op["units"]: self._pick(u))
            self.group.addButton(b)
            self.buttons[op["units"]] = b
            lay.addWidget(b)
        lay.addWidget(_label(tr("La forma no cambia; solo su tamaño real."), "dxMuted"))
        self.remember = QCheckBox(tr("Recordar para los archivos de esta carpeta"))
        lay.addWidget(self.remember)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton(tr("Cancelar"))
        cancel.setObjectName("dxBtn")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.ok = QPushButton(tr("Abrir · elige una medida"))
        self.ok.setObjectName("dxBtn")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        row.addWidget(self.ok)
        lay.addLayout(row)

    def _pick(self, u: str) -> None:
        self.choice = u
        self.ok.setEnabled(True)
        self.ok.setText(tr(f"Abrir en {VX.UNIT_WORDS[u]}"))
        self.ok.setDefault(True)


def _ask_units(view, filename: str, hint: dict) -> tuple[str | None, bool]:
    d = UnitsDialog(view, filename, hint)
    if d.exec() != QDialog.Accepted or not d.choice:
        return None, False
    return d.choice, d.remember.isChecked()


def _ask_partial(view, msg: str) -> bool:
    return QMessageBox.question(view, tr("Abrir un plano"), msg + "\n\n" + tr(
        "¿Traer solo una parte para mirarla? Le faltará el resto: no sirve para fabricar.")) == QMessageBox.Yes


def _ask_open(view) -> str:
    return QFileDialog.getOpenFileName(view, tr("Abrir DXF o DWG"), getattr(view, "_dxf_dir", "") or os.path.expanduser("~"),
                                       tr("Dibujos DXF y DWG (*.dxf *.dwg);;DXF (*.dxf);;DWG (*.dwg)"))[0]


def _ask_save(view, start: str) -> str:
    return QFileDialog.getSaveFileName(view, tr("Guardar DXF"), start, tr("DXF R12 en mm (*.dxf)"))[0]


def _info(view, title: str, text: str) -> None:
    QMessageBox.information(view, title, text)


# ------------------------------------------------------------------ leer en un hilo

class _Reader(QThread):
    progress = Signal(int, int)
    finished_ok = Signal(object, object)
    failed = Signal(str, bool)                     # mensaje, ¿es el tope de elementos?

    def __init__(self, path: str, units: str | None, partial: bool):
        super().__init__()
        self.path, self.units, self.partial = path, units, partial
        self.cancelled = False

    def _tick(self, done, total):
        self.progress.emit(int(done), int(total))
        return not self.cancelled

    def run(self):
        try:
            sk, rep = VX.reader(self.path).read(self.path, self.units, progress=self._tick, partial=self.partial)
        except DX.DxfCancelled:
            self.failed.emit("", False)
            return
        except DX.DxfError as e:
            self.failed.emit(str(e), str(e).startswith("El dibujo tiene más de"))
            return
        except OSError as e:
            self.failed.emit(tr(f"No se pudo leer el archivo: {e.strerror or e}"), False)
            return
        except Exception as e:                      # noqa: BLE001  (un archivo de fuera roto no tumba nada)
            self.failed.emit(tr(f"El archivo no se entiende como {_kind(self.path)} ({type(e).__name__})."), False)
            return
        self.finished_ok.emit(sk, rep)


class _Builder(_Reader):
    """Monta el documento fuera de la ventana: con cien mil líneas son segundos."""

    def __init__(self, sk: dict, rep: dict, name: str):
        super().__init__("", None, False)
        self.sk, self.rep, self.name = sk, rep, name

    def run(self):
        try:
            doc = VX.build_document(self.sk, self.rep, self.name, progress=self._tick)
        except DX.DxfCancelled:
            self.failed.emit("", False)
            return
        except Exception as e:                      # noqa: BLE001
            self.failed.emit(tr(f"No se pudo montar el dibujo ({type(e).__name__})."), False)
            return
        self.finished_ok.emit(doc, None)


class _Job(_Reader):
    """`fn(progreso)` fuera de la ventana: su resultado llega como primer valor de `_wait`."""

    def __init__(self, fn):
        super().__init__("", None, False)
        self.fn = fn

    def run(self):
        try:
            got = self.fn(self._tick)
            if self.cancelled:
                raise DX.DxfCancelled()
        except DX.DxfCancelled:
            self.failed.emit("", False)
            return
        except (OSError, DX.DxfError) as e:
            self.failed.emit(tr(f"No se pudo guardar: {claro(e)}"), False)
            return
        except Exception as e:                      # noqa: BLE001
            self.failed.emit(tr(f"No se pudo guardar ({type(e).__name__})."), False)
            return
        self.finished_ok.emit(got, None)


def _kind(path: str) -> str:
    return "DWG" if VX.is_dwg(path) else "DXF"


def read(view, path: str, units: str | None = None, partial: bool = False):
    """(croquis, informe, error, es_tope). Con ventana de progreso y Cancelar; cancelado = (None, None, "", False)."""
    name = os.path.basename(path)
    return _wait(view, _Reader(path, units, partial), tr(f"Leyendo «{name}»…"), tr(f"Abrir {_kind(path)}"))


def _wait(view, r: _Reader, label: str, title: str):
    """El trabajo `r` en su hilo, con la ventana de progreso y su Cancelar."""
    if SYNC:
        out = {}
        r.finished_ok.connect(lambda sk, rep: out.update(sk=sk, rep=rep))
        r.failed.connect(lambda m, cap: out.update(err=m, cap=cap))
        r.run()
        return out.get("sk"), out.get("rep"), out.get("err"), out.get("cap", False)
    dlg = QProgressDialog(label, tr("Cancelar"), 0, 0, view)
    dlg.setWindowTitle(title)
    dlg.setMinimumDuration(300)
    out = {}
    r.progress.connect(lambda d, t: (dlg.setMaximum(max(t, 1)), dlg.setValue(min(d, max(t, 1)))))
    r.finished_ok.connect(lambda sk, rep: out.update(sk=sk, rep=rep))
    r.failed.connect(lambda m, cap: out.update(err=m, cap=cap))
    dlg.canceled.connect(lambda: setattr(r, "cancelled", True))
    r.finished.connect(dlg.reset)
    r.start()
    from PySide6.QtCore import QEventLoop
    loop = QEventLoop()
    r.finished.connect(loop.quit)
    import vector_big as VBG
    if r.isRunning():
        with VBG.fair():
            loop.exec()
    r.wait()
    dlg.close()
    return out.get("sk"), out.get("rep"), out.get("err"), out.get("cap", False)


# ------------------------------------------------------------------ abrir

def open_dxf(view, path: str | None = None) -> bool:
    """Abre un DXF o un DWG como documento nuevo con capas técnicas. True si se abrió."""
    path = path or _ask_open(view)
    if not path:
        return False
    title = tr(f"Abrir {_kind(path)}")
    name = os.path.basename(path)
    view._dxf_dir = os.path.dirname(path)
    units = VX.remembered(view.dir, path)
    sk, rep, err, cap = read(view, path, units)
    if cap:
        if not _ask_partial(view, err):
            return False
        sk, rep, err, cap = read(view, path, units, partial=True)
    if err == "" and rep is None:
        view.st_msg.setText(tr("Lectura cancelada"))
        return False
    if err:
        _info(view, title, tr(f"No se ha abierto «{name}».\n\n{err}"))
        return False
    if rep.get("needs_units") and not any(rep.get("size") or ()) and not rep.get("dims") and not rep.get("dim_draw"):
        sk = {"entities": [], "dims": []}                 # nada que medir: no se pregunta por las unidades
    elif rep.get("needs_units"):
        u, keep = _ask_units(view, name, rep["hint"])
        if not u:
            return False
        if keep:
            VX.remember(view.dir, path, u)
        sk, rep, err, cap = read(view, path, u, partial=bool(rep.get("truncated")))
        if err or sk is None:
            if err:
                _info(view, title, tr(f"No se ha abierto «{name}».\n\n{err}"))
            return False
    elif units and rep.get("unit_code") not in DX.INSUNITS:
        rep["remembered"] = True
    rep["file"] = name
    rep["cut"] = VX.is_cut(path)
    import vector_technical_text as VTX
    rep["fonts"] = VTX.font_plan(rep)                      # aquí y no en el hilo: pregunta por las letras instaladas
    if not any(e["type"] != "point" for e in sk["entities"]) and not sk.get("dims") and not rep.get("texts") and not rep.get("dim_draw"):
        blocks = VX.report_blocks(sk, rep)
        miss = "\n".join(f"· {a}: {b}" for a, b in blocks["missing"]) or tr("· nada que se pueda dibujar")
        _info(view, title, tr(f"«{name}» no trae nada que se pueda traer a una capa técnica:\n{miss}"))
        return False
    doc, _, err, _ = _wait(view, _Builder(sk, rep, os.path.splitext(name)[0]), tr(f"Dibujando «{name}»…"), title)
    if doc is None:
        if err:
            _info(view, title, tr(f"No se ha abierto «{name}».\n\n{err}"))
        else:
            view.st_msg.setText(tr("Lectura cancelada"))
        return False
    import vector_big as VBG
    if VBG.is_big(doc):
        import gc
        gc.freeze()                                        # cientos de miles de datos que se quedan: que no los repase cada poco
    view.set_document(doc, view._unique_path(doc["name"]))
    view.history.dirty = True
    view._autosave()
    tops = VTE.technical_layers(view.doc)
    if tops:
        view.canvas.active_layer = tops[-1]["id"]
    try:
        view.canvas.fit_artboard(0)
        QTimer.singleShot(0, lambda: view.canvas.fit_artboard(0))   # otra vez con el panel ya abierto
    except Exception:                                    # noqa: BLE001
        pass
    view._dxf_report = (view.path, VX.report_blocks(sk, rep))
    panel = getattr(view, "dxf_panel", None)
    if panel is not None:
        panel.refresh()
    show(view)
    view.st_msg.setText(tr(f"{_kind(path)} abierto: {name}"))
    return True


# ------------------------------------------------------------------ guardar

def save_dialog(view, include_construction: bool | None = None) -> str:
    """Pide la ruta y guarda las capas técnicas. Devuelve la ruta guardada o ''."""
    import free_export as FE
    import free_export_ui as FEU
    if FEU.deny(view, "vector", FE.PRINT, "Guardar en DXF"):
        return ""                         # versión gratuita (D-274): salida de taller
    title = tr("Guardar DXF")
    panel = getattr(view, "dxf_panel", None)
    if include_construction is None:
        include_construction = bool(panel and panel.cons.isChecked())
    big = view.canvas.is_big()
    ready = None
    if big:                                               # en un plano grande son segundos: en un hilo, con su Cancelar
        ready, _, err, _ = _wait(view, _Job(lambda _p: VX.ready_to_save(view.doc)), tr("Preparando el DXF…"), title)
        if ready is None:
            _info(view, title, err) if err else view.st_msg.setText(tr("Sin guardar: cancelado"))
            return ""
    pv = VX.save_preview(view.doc, include_construction, ready)
    if not pv["can_save"]:
        _info(view, title, "\n".join(pv["no"]) or tr("No hay nada que guardar."))
        return ""
    start = os.path.join(getattr(view, "_dxf_dir", "") or os.path.expanduser("~"),
                         (view.doc.get("name") or "dibujo") + ".dxf")
    p = _ask_save(view, start)
    if not p:
        return ""
    if p.lower().endswith(".dwg"):
        _info(view, title, tr("En DWG todavía no se guarda: va en DXF, que abren los mismos programas."))
        p = p[:-4] + ".dxf"
    if not p.lower().endswith(".dxf"):
        p += ".dxf"
    if big:
        rep, _, err, _ = _wait(view, _Job(lambda tick: VX.save(view.doc, p, include_construction, ready, tick)),
                               tr(f"Guardando «{os.path.basename(p)}»…"), title)
        if rep is None:
            _info(view, title, err) if err else view.st_msg.setText(tr("Sin guardar: cancelado"))
            return ""
    else:
        try:
            rep = VX.save(view.doc, p, include_construction)
        except (OSError, DX.DxfError) as e:
            _info(view, title, tr(f"No se pudo guardar: {claro(e)}"))
            return ""
    view._dxf_dir = os.path.dirname(p)
    lines = [tr(f"Guardado: {os.path.basename(p)} (R12, en mm)")]
    if rep["exact"]:
        lines.append(tr(f"✓ {VX.fmt(rep['exact'], 0)} exactos"))
    if rep["approx"]:
        lines.append(tr(f"≈ {VX.fmt(rep['approx'], 0)} como polilínea a menos de {VX.fmt(rep['tolerance_mm'], 2)} mm"))
    if rep["texts"] or rep["dims"] or rep["leaders"]:
        lines.append(tr(f"textos: {VX.fmt(rep['texts'], 0)}, cotas y flechas: {VX.fmt(rep['dims'] + rep['leaders'], 0)}"))
    if rep["dims_skipped"]:
        lines.append(tr(f"✕ cotas sin dibujo, sin guardar: {VX.fmt(rep['dims_skipped'], 0)}"))
    view.st_msg.setText(" · ".join(lines))
    return p


# ------------------------------------------------------------------ panel

class DxfPanel(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setObjectName("vxDxf")
        self.setStyleSheet(_qss())
        self.setProperty("assistantAvoid", True)      # = assistant_ui.AVOID: la mascota no tapa el informe
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(_label(tr("Informe del plano"), "dxTitle"))
        self.report_box = QVBoxLayout()
        self.report_box.setSpacing(8)
        lay.addLayout(self.report_box)
        # guardar
        self.save_card = QFrame()
        self.save_card.setObjectName("dxCard")
        sv = QVBoxLayout(self.save_card)
        sv.setContentsMargins(12, 10, 12, 12)
        sv.setSpacing(6)
        sv.addWidget(_label(tr("Guardar DXF"), "dxTitle"))
        sv.addWidget(_label(tr("Para el taller (R12, en mm). Líneas, arcos y círculos van exactos."), "dxMuted"))
        self.cons = QCheckBox(tr("Incluir las líneas de construcción"))
        self.cons.toggled.connect(lambda _=False: self.refresh_save())
        sv.addWidget(self.cons)
        self.save_lines = QVBoxLayout()
        self.save_lines.setSpacing(4)
        sv.addLayout(self.save_lines)
        self.save_btn = QPushButton(tr("Guardar DXF…"))
        self.save_btn.setObjectName("dxBtn")
        self.save_btn.clicked.connect(lambda: save_dialog(self.view))
        sv.addWidget(self.save_btn)
        self.dwg = QPushButton(tr(VX.DWG_SOON))
        self.dwg.setObjectName("dxSoon")
        self.dwg.setEnabled(False)
        sv.addWidget(self.dwg)
        lay.addWidget(self.save_card)
        self.open_btn = QPushButton(tr("Abrir otro DXF o DWG…"))
        self.open_btn.setObjectName("dxBtn")
        self.open_btn.clicked.connect(lambda: open_dxf(self.view))
        lay.addWidget(self.open_btn)
        lay.addStretch(1)
        self.preview: dict | None = None
        self._stale = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.refresh_save)
        view.canvas.docChanged.connect(self.timer.start)
        self.refresh()

    # -- informe
    def _clear(self, box) -> None:
        while box.count():
            it = box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif it.layout() is not None:
                self._clear(it.layout())

    def blocks(self) -> dict | None:
        rep = getattr(self.view, "_dxf_report", None)
        if not rep or rep[0] != getattr(self.view, "path", None):
            return None
        return rep[1]

    def refresh(self) -> None:
        self._clear(self.report_box)
        b = self.blocks()
        if b is None:
            self.report_box.addWidget(_label(tr("Abre un DXF o un DWG para ver qué se ha traído y qué no. Lo que dibujes en las "
                                                "capas técnicas se guarda aquí abajo."), "dxMuted"))
        else:
            self.report_box.addWidget(_label(b["head"], "dxMuted"))
            for key, head, color, empty in (("exact", "✓ TRAÍDO EXACTO", T.OK, "Nada"),
                                            ("approx", "≈ APROXIMADO", T.CROSS_WARN, "Nada al abrir"),
                                            ("missing", "✕ NO SE HA PODIDO TRAER", T.OPEN_ERR, "Nada")):
                self.report_box.addWidget(self._block(tr(head), color, b[key], tr(empty)))
            for n in b["notes"]:
                self.report_box.addWidget(_label(n, "dxMuted"))
            self.report_box.addWidget(_label(b["untouched"], "dxMuted"))
        self.refresh_save()

    def _block(self, head: str, color: str, rows, empty: str) -> QFrame:
        f = QFrame()
        f.setObjectName("dxCard")
        f.setStyleSheet(f"QFrame#dxCard {{ border-left: 3px solid {color}; }}")
        g = QVBoxLayout(f)
        g.setContentsMargins(12, 8, 12, 8)
        g.setSpacing(3)
        h = QLabel(head)
        h.setObjectName("dxHead")
        h.setStyleSheet(f"color: {color};")
        g.addWidget(h)
        for what, n in (rows or [(empty, "")]):
            r = QHBoxLayout()
            r.setSpacing(8)
            w = _label(what)
            w.setMinimumWidth(40)
            r.addWidget(w, 1)
            if n not in ("", "—"):
                v = QLabel(str(n))
                v.setObjectName("dxText")
                v.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
                r.addWidget(v, 0)
            g.addLayout(r)
        f.rows = rows
        return f

    # -- guardar
    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._stale:
            self.refresh_save()

    def refresh_save(self) -> None:
        if not self.isVisible() and not SYNC:          # oculto: se rehace al verse (un DXF grande tarda)
            self._stale = True
            return
        self._stale = False
        self._clear(self.save_lines)
        doc = getattr(self.view, "doc", None)
        if doc is None:
            return
        if sum(len(x.get("children", ())) for x in VTE.technical_layers(doc)) > BIG:      # contarlo todo pararía la ventana unos segundos
            self.save_lines.addWidget(_label(tr("Es un plano muy grande: lo que irá exacto, aproximado o sin guardar se mira y se dice al guardarlo."), "dxMuted"))
            self.save_btn.setEnabled(True)
            return
        pv = VX.save_preview(doc, self.cons.isChecked())
        self.preview = pv
        for mark, color, lines in (("✓", T.OK, pv["ok"]), ("≈", T.CROSS_WARN, pv["approx_lines"]),
                                   ("✕", T.OPEN_ERR, pv["no"])):
            for t in lines:
                lb = _label(f"{mark} {t}")
                lb.setStyleSheet(f"color: {color if mark != '≈' or pv['approx'] else T.MUTED};")
                self.save_lines.addWidget(lb)
        self.save_btn.setEnabled(pv["can_save"])


def show(view) -> None:
    """Abre el panel si está cerrado (al abrir un DXF)."""
    deck = getattr(view, "mc", None)
    if "dxf" in getattr(deck, "pages", ()):              # con el marco común, la página de su mazo
        deck.open("dxf")
        return
    host = getattr(view, "host", None)
    d = host.docks.get("dxf") if host is not None else None
    if d is None or d.isVisible():
        return
    try:
        import vector_layout as VXL
        VXL.toggle_dock(view, "dxf")
    except Exception:                                     # noqa: BLE001
        from PySide6.QtCore import Qt as _Qt
        host.addDockWidget(_Qt.RightDockWidgetArea, d)
        d.show()
    d.raise_()


def toggle(view) -> None:
    host = getattr(view, "host", None)
    if host is None or "dxf" not in host.docks:
        return
    import vector_layout as VXL
    VXL.toggle_dock(view, "dxf")
