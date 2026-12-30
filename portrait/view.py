"""PORTRAIT STUDIO: la ventana del espacio (Qt). Lógica en portrait/model, store y profiles.

Secciones de esta versión (las de las fases siguientes se ven en la navegación, pero no se pueden pulsar):
- Panel: pasos del flujo con su estado real, tipo de retrato, fecha, hora y lugar, estado, cliente, notas y la
  lista de proyectos.
- Planificación: shot list (con estado de cada toma), vestuario, fondos, esquema de iluminación con sus luces
  (receta de partida de cada esquema) y referencias visuales por referencia.
- Fotos: sesiones de Events enlazadas (o importadas por copia) con lo que Events sabe de ellas; abrir en EVENTS
  (`Shell.open_session_file`) o en STUDIO / EDITS (`Shell.open_from_flow`, la misma vista de siempre).
- Selección: las fotos de una sesión con la valoración única (`ratings`: estrellas, elegida/rechazada, color,
  elegida por el cliente), recomendaciones con sus motivos (`portrait.selection`, nunca cambian nada solas),
  expresión leída con MediaPipe, comparar 2–4 y aceptar las sugerencias. Todo se deshace con Ctrl+Z.
- Retoque: niveles Natural · Editorial · Beauty como capas de EDITS (`portrait.retouch`), por lotes en un hilo,
  con antes/después y la textura conservada medida; quitar solo las capas de Portrait; Ctrl+Z.
- Entrega (`portrait.delivery_view`): galería para que el cliente elija, sus respuestas y la entrega final.
- Privacidad: proyecto sensible, consentimientos del cliente y registro de operaciones sensibles.
- Perfiles: los 10 tipos de retrato (datos) y los del usuario.

Hecha con el kit común de los workspaces (`workspaces.view_kit`, docs/estilo_comun.md §2): sin QSS propio; las
secciones que llegan en otras fases salen del catálogo (`add_planned`).
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import (QItemSelection, QItemSelectionModel, QSettings, QSize, Qt, QThread, QTimer, QUrl,
                            Signal)
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog,
                               QPushButton, QSizePolicy, QSplitter, QTableWidget, QTableWidgetItem,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget)

import flow_history as FH
import shell_inside_old as OLD
import theme
import icons as I
import backdrops as BD
import portrait.assistant as AS
import portrait.delivery as DV
import portrait.delivery_view as DVW
import portrait.framing as FRM
import portrait.lighting as LT
import portrait.model as RM
import portrait.privacy_view as PVW
import portrait.thumbs as TH
import portrait.profiles as RP
import portrait.retouch as RTC
import portrait.selection as SEL
import portrait.skin_color as SC
import portrait.store as RS
import ratings as RT
import ui as UI
import workspaces.space_help as SHELP
import workspaces.view_kit as VK
from workspaces.photo_grid import FADED, Ask, Look, PhotoGrid
from workspaces.strip_icons import FitLabel, LazyIcons, blank, fit_to_current
from workspaces import photo_sessions as PS
from textos import claro, coma

APP = "PhootFlow"
TITLE = "Portrait Studio"
REF_FILTER = "Referencias (*.jpg *.jpeg *.png *.webp *.tif *.tiff *.heic *.pdf *.json *.pfvector *.svg);;" \
             "Todos los archivos (*)"
# (clave, icono, texto) de las secciones que existen; las de las fases siguientes salen del catálogo
SECTIONS = (("panel", "info", "Panel"), ("plan", "review", "Planificación"), ("photos", "events", "Fotos"),
            ("selection", "star", "Selección"), ("retouch", "edits", "Retoque"),
            ("light", "sun", "Luz, color y fondo"), ("assistant", "wand", "Asistente"),
            ("delivery", "send", "Entrega"),
            ("privacy", "lock", "Privacidad"),
            ("profiles", "sliders", "Tipos de retrato"))
NEEDS_DOC = ("plan", "photos", "selection", "retouch", "light", "assistant", "delivery",
             "privacy")   # necesitan una sesión abierta
NO_PHOTOS = "No hay fotos en la lista: elígelas en «Selección» o cambia el filtro"
LIST_MIN = 260   # alto mínimo de rejillas y tablas dentro de una página del kit


def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    return VK.button(text, kind, icon, tip)


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


def _buttons(*specs) -> UI.FlowLayout:
    """Fila de botones (texto, tipo, icono, función, ayuda) alineada a la izquierda; los que no caben, debajo."""
    row = UI.FlowLayout()
    for text, kind, icon, fn, tip in specs:
        b = _btn(text, kind, icon, tip)
        b.clicked.connect(fn)
        row.addWidget(b)
    return row


def _table(headers) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _cell(text, data=None) -> QTableWidgetItem:
    it = QTableWidgetItem(str(text))
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


class _ImportThread(QThread):
    """Copia en segundo plano (`photo_sessions.import_photos`): nunca mueve ni borra el origen."""
    progress = Signal(int, int)

    def __init__(self, sources, dest):
        super().__init__()
        self.sources, self.dest = sources, dest
        self.report: dict | None = None
        self.error = ""
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            self.report = PS.import_photos(self.sources, self.dest, progress=lambda a, b: self.progress.emit(a, b),
                                           cancel=lambda: self._cancel)
        except OSError as e:
            self.error = str(e)


class _ExprThread(QThread):
    """Lee la expresión de las caras en segundo plano (MediaPipe local; la primera vez baja su modelo de 3,6 MB)."""
    progress = Signal(int, int)

    def __init__(self, cfg_dir: str, folder: str, rows: list[dict]):
        super().__init__()
        self.cfg, self.folder, self.rows = cfg_dir, folder, rows
        self.report: dict | None = None
        self.error = ""
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        import engine as E
        try:
            if not E.EYES["ready"]:
                E.setup_eyes(os.path.join(self.cfg, "modelos"))
            if not E.EYES["ready"]:
                self.error = E.EYES.get("error", "El modelo que mira los ojos y la sonrisa no está disponible")
                return
            self.report = SEL.analyze_expressions(self.folder, self.rows, progress=lambda a, b: self.progress.emit(a, b),
                                                  cancel=lambda: self._cancel)
        except Exception as e:  # el análisis es una ayuda: un fallo no tumba la vista
            self.error = claro(e)


def _pixmap(row: dict, size: int) -> QPixmap:
    """La vista previa de Events (o la miniatura, o la propia foto si no es RAW) a `size` px de lado largo."""
    import engine as E
    for p in (row.get("preview"), row.get("thumb"), "" if E.is_raw(row["path"]) else row["path"]):
        if p and os.path.isfile(p):
            pm = QPixmap(p)
            if not pm.isNull():
                return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return QPixmap()


def _marks_text(m: dict) -> str:
    bits = ["★" * m["rating"] if m["rating"] else "☆"]
    if m["flag"] == 1:
        bits.append("⚑")
    elif m["flag"] == -1:
        bits.append("✕")
    if m["client"]:
        bits.append("♥")
    return " ".join(bits)


def _rec_html(rec: dict, row: dict) -> str:
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
    head = SEL.TIERS.get(rec["tier"], "")
    if rec["score"] is not None:
        head += f" · {round(rec['score'] * 100)}/100"
    out = [f"<b>{esc(head)}</b>"]
    out += [f"<br>✓ {esc(w)}" for w in rec["why"]]
    out += [f"<br><span style='color:{theme.WARN}'>• {esc(i)}</span>" for i in rec["issues"]]
    ex = SEL.face_summary(row.get("expr"))
    if ex:
        out.append(f"<br><span style='color:{theme.MUTED}'>Expresión ({ex['faces']} cara/s): sonrisa "
                   f"{round(ex['smile'] * 100)} %, ojos {round(ex['eyes'] * 100)} %</span>")
    elif row["analyzed"]:
        out.append(f"<br><span style='color:{theme.MUTED}'>Expresión sin leer («Leer expresiones»)</span>")
    out.append(f"<br><span style='color:{theme.MUTED}'>Es una sugerencia: no cambia nada hasta que valoras.</span>")
    return "".join(out)


class _RetouchThread(QThread):
    """Pone el nivel de retoque en un lote de fotos (capas de Edits) sin bloquear la ventana."""
    progress = Signal(int, int)

    def __init__(self, paths: list[str], level: str, blemishes: bool, deliver: bool):
        super().__init__()
        self.paths, self.level, self.blemishes, self.deliver = paths, level, blemishes, deliver
        self.entries: list = []
        self.errors: list = []
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        self.entries, self.errors = RTC.apply_many(self.paths, self.level, self.blemishes, self.deliver,
                                                   progress=lambda a, b: self.progress.emit(a, b),
                                                   cancel=lambda: self._cancel)


def _faces_model(cfg: str) -> str:
    """Prepara el modelo que lee la cara (lo baja si falta, 4 MB). Devuelve por qué no se puede, o ""."""
    import eyes
    import engine as E
    if os.path.isfile(eyes._cfg["model_path"] or "") or E.setup_eyes(os.path.join(cfg, "modelos")):
        return ""
    return f"falta el modelo que lee la cara y no se ha podido descargar: {E.EYES.get('error') or 'no hay conexión a internet'}"


class _PreviewThread(QThread):
    """Antes/después de una foto con un nivel (no guarda nada)."""

    def __init__(self, path: str, level: str, blemishes: bool, cfg: str):
        super().__init__()
        self.cfg = cfg
        self.path, self.level, self.blemishes = path, level, blemishes
        self.result = None
        self.error = ""

    def run(self):
        why = _faces_model(self.cfg)
        try:
            self.result = RTC.preview(self.path, self.level, 900, self.blemishes)
        except Exception as e:
            self.error = why or claro(e)


class _Job(QThread):
    """Un trabajo de Luz, color y fondo en segundo plano: `fn(progress, cancel)` → resultado."""
    progress = Signal(int, int)

    def __init__(self, fn, tag: str, cfg: str):
        super().__init__()
        self.cfg = cfg
        self.fn, self.tag = fn, tag
        self.result = None
        self.error = ""
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        why = _faces_model(self.cfg)
        try:
            self.result = self.fn(lambda a, b: self.progress.emit(a, b), lambda: self._cancel)
        except Exception as e:  # se enseña en la vista; nada queda a medias en disco
            self.error = why or claro(e)


class SchemeDiagram(QWidget):
    """Planta del esquema de luz planificado: sujeto en el centro, cámara abajo y cada luz con su papel."""

    def __init__(self):
        super().__init__()
        self.lights: list[dict] = []
        self.setMinimumSize(220, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_lights(self, lights: list[dict]) -> None:
        self.lights = LT.scheme_points(lights)
        self.update()

    def paintEvent(self, _e):
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        side = min(w, h, 460) * 0.4
        cx, cy = w / 2, min(h / 2, h - 1.05 * side - 34)          # «cámara», debajo de la cámara, entera
        put = lambda at_, dy, t: p.drawText(QRectF(at_.x() - 90, at_.y() + dy, 180, 20), Qt.AlignCenter, t)  # noqa: E731
        at = lambda x, y: QPointF(cx + x * side, cy + y * side)  # noqa: E731
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.setBrush(QColor(theme.SURFACE_3))
        p.drawEllipse(at(0, 0), 14, 14)                       # sujeto
        p.setPen(QColor(theme.MUTED))
        put(at(0, 0), -38, "sujeto")                          # encima: las luces suelen venir de abajo, de la cámara
        cam = at(0, 1.05)
        p.setBrush(QColor(theme.SURFACE_2))
        p.drawRect(int(cam.x() - 12), int(cam.y() - 8), 24, 16)   # cámara
        put(cam, 10, "cámara")
        for lt in self.lights:
            pt = at(lt["x"], lt["y"])
            col = QColor(OLD.tone(self) if lt["role"] == "key" else theme.TEXT)
            p.setPen(QPen(col, 1, Qt.DashLine))
            way = at(0, 0) - pt
            far = max(1.0, (way.x() ** 2 + way.y() ** 2) ** .5)
            p.drawLine(pt, at(0, 0) - way * (15 / far))
            p.setPen(QPen(col, 1))
            p.setBrush(col)
            r = 5 + 5 * min(1.0, lt["power"])
            p.drawEllipse(pt, r, r)
            p.setPen(QColor(theme.TEXT))
            name = RM.LIGHT_ROLES.get(lt["role"], lt["role"])           # hacia fuera: dos luces juntas no se tapan el nombre
            left = pt.x() < cx - 4
            p.drawText(QRectF(pt.x() - 134 if left else pt.x() + 14, pt.y() - 10, 120, 20), Qt.AlignVCenter | (Qt.AlignRight if left else Qt.AlignLeft), name)
        if not self.lights:
            p.setPen(QColor(theme.FAINT))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), Qt.AlignTop | Qt.AlignLeft,
                       "Sin luces planificadas (Planificación › Iluminación)")
        p.end()


def _array_pixmap(a, size: int) -> QPixmap:
    import numpy as np
    from PySide6.QtGui import QImage
    a8 = np.ascontiguousarray((np.clip(a[..., :3], 0, 1) * 255 + 0.5).astype(np.uint8))
    h, w = a8.shape[:2]
    qi = QImage(a8.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(qi).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class CompareDialog(QDialog):
    """2–4 fotos lado a lado con su valoración y su recomendación; elegir o rechazar desde aquí."""

    def __init__(self, view, rows: list[dict]):
        super().__init__(view)
        self.view = view
        self.setWindowTitle("Comparar")
        self.resize(1280, 760)
        h = QHBoxLayout(self)
        side = max(260, 1200 // max(1, len(rows)) - 20)
        self.marks = []
        for r in rows:
            col = QVBoxLayout()
            img = QLabel()
            img.setAlignment(Qt.AlignCenter)
            img.setPixmap(_pixmap(r, side))
            img.setMinimumHeight(side * 2 // 3)
            col.addWidget(img, 1)
            col.addWidget(_label(r["name"], "blockTitle"))
            m = _label(_marks_text(r["marks"]), "")
            self.marks.append((r, m))
            col.addWidget(m)
            rec = _label(_rec_html(view._recs.get(r["name"], {"tier": "", "score": None, "why": [], "issues": []}),
                                   r), "")
            rec.setTextFormat(Qt.RichText)
            col.addWidget(rec)
            row = QHBoxLayout()
            for text, kw in (("⚑ Elegir", {"flag": 1}), ("✕ Rechazar", {"flag": -1}), ("Sin marca", {"flag": 0})):
                b = _btn(text, "ghost")
                b.clicked.connect(lambda _=False, r=r, kw=kw: self._mark(r, kw))
                row.addWidget(b)
            col.addLayout(row)
            h.addLayout(col, 1)

    def _mark(self, row: dict, kw: dict) -> None:
        self.view.apply_marks([row], **kw)
        for r, lab in self.marks:
            lab.setText(_marks_text(r["marks"]))


class NewProjectDialog(QDialog):
    def __init__(self, parent, profiles: dict):
        super().__init__(parent)
        self.setWindowTitle("Nueva sesión de retrato")
        f = QFormLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Ej.: Headshots equipo Acme")
        f.addRow("Nombre", self.name)
        self.kind = QComboBox()
        for p in profiles.values():
            self.kind.addItem(p["name"], p["id"])
            self.kind.setItemData(self.kind.count() - 1, p["description"], Qt.ToolTipRole)
        f.addRow("Tipo de retrato", self.kind)
        self.date = QLineEdit(time.strftime("%Y-%m-%d"))
        self.date.setPlaceholderText("AAAA-MM-DD")
        f.addRow("Fecha", self.date)
        self.client = QLineEdit()
        self.client.setPlaceholderText("Nombre del cliente o de la persona retratada")
        f.addRow("Cliente", self.client)
        f.addRow(_label("El tipo propone una lista de tomas, fondos y esquema de luz; todo se puede cambiar después.", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _ok(self):
        d = self.date.text().strip()
        if d and not RM.valid_date(d):
            QMessageBox.warning(self, TITLE, "La fecha tiene que ser AAAA-MM-DD (por ejemplo 2026-12-15).")
            return
        self.accept()


class PortraitView(QWidget, DVW.DeliveryMixin, PVW.PrivacyMixin):
    def __init__(self, cfg_dir: str, host=None, settings: QSettings | None = None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.qs = settings if settings is not None else QSettings(APP, APP)   # las pruebas pasan uno temporal
        self.ask = True             # el selftest lo apaga: sin cuadros de diálogo
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self._stats: list[dict] = []
        self._thread: _ImportThread | None = None
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.profiles = RP.all_profiles(cfg_dir)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("portrait")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self._rows: list[dict] = []
        self._recs: dict = {}
        self._mark_undo: list = []
        self._sel_id = None               # la sesión de fotos a la que pertenece `_mark_undo`
        self._thumbs = TH.Thumbs()        # miniaturas de todas las listas, solo las que se ven
        self._picked = 0
        self._expr_thread = None
        self._ret_rows: list[dict] = []
        self._ret_undo: list = []
        self._ret_thread = None
        self._prev_thread = None
        self._retouched = 0
        self._lit = 0
        self._l_rows: list[dict] = []
        self._light_undo: list = []        # [("edits" | "studio", entradas)]
        self._job = None
        self._light_res: dict | None = None
        self._d_live: dict = {}
        self._a_rows: list[dict] = []
        self._a_sugs: list[dict] = []
        self._a_undo: list = []            # [("apply", entradas) | ("dismiss", (carpeta, ids))]
        builders = {"panel": self._dashboard_page, "plan": self._plan_page, "photos": self._photos_page,
                    "selection": self._selection_page, "retouch": self._retouch_page, "light": self._light_page,
                    "assistant": self._assistant_page, "delivery": self._delivery_page,
                    "privacy": self._privacy_page, "profiles": self._profiles_page}
        for key, icon, text in SECTIONS:
            self.frame.add_page(key, text, icon, builders[key]())
        self.frame.add_planned()
        self._sides()
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ avisos
    def _info(self, text: str) -> None:
        if self.ask:
            QMessageBox.information(self, TITLE, text)
        else:
            self.saved_lbl.setText(text.splitlines()[0][:120])

    def _warn(self, text: str) -> None:
        if self.ask:
            QMessageBox.warning(self, TITLE, text)
        else:
            self.saved_lbl.setText(text.splitlines()[0][:120])

    def _confirm(self, text: str) -> bool:
        return (not self.ask) or QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: sesiones, nombre editable, aviso de sensible, guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Sesiones: nueva, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nueva sesión de retrato…", self.new_project)
        m.addAction(I.icon("open", 16), "Abrir un archivo de sesión…", self.open_file)
        a1 = m.addAction("Duplicar (misma planificación, sin fotos ni cliente)", self.duplicate_project)
        m.addSeparator()
        a2 = m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        a3 = m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        a4 = m.addAction(I.icon("trash", 16), "Eliminar esta sesión (a la papelera)", self.delete_project)
        VK.menu_needs(m, lambda: self.doc is not None, a1, a2, a3, a4)
        m.addAction("Recuperar una sesión eliminada…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre de la sesión")
        self.name.setPlaceholderText("Sin sesión abierta")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        self.sens_lbl = VK.note("", "warn")
        self.sens_lbl.setWordWrap(False)
        fr.header_left(self.sens_lbl)
        self.saved_lbl = VK.note("", "faint")
        self.saved_lbl.setWordWrap(False)
        fr.header_left(self.saved_lbl)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)
        self.b_help = SHELP.install(fr)              # «?» y F1: la ficha del espacio

    def _sides(self) -> None:
        """La shot list en la tira y las propiedades con el siguiente paso (distribución aprobada, estilo_comun §6)."""
        fr = self.frame
        self.strip = fr.strip("Lista de tomas", add=lambda: self._add_item("shots"), add_tip="Añadir una toma",
                              empty="Aún no hay tomas. Añade con ＋ lo que hay que conseguir.")
        self.strip_icons = LazyIcons(self.strip, FRM.pixmap, blank("studio_photo"))
        self.strip.picked.connect(self.pick_shot)
        self.strip.opened.connect(self._open_shot)
        self.strip.menuAsked.connect(self._shot_menu)
        self.tables["shots"].itemSelectionChanged.connect(self._shot_changed)
        self.props = fr.props()
        for key, title in (("shot", "Toma"), ("light", "Luz"), ("background", "Fondo"), ("retouch", "Retoque")):
            self.props.fact(key, title)
        self.props.table("Sesión", [("client", "Cliente"), ("shots", "Lista de tomas"), ("photos", "Fotos"),
                                    ("picked", "Selección"), ("done", "Retocadas")])
        for key in ("selection", "retouch", "light", "assistant", "privacy", "profiles"):  # traen su lista de fotos
            fr.sides_for(key, strip=False)
        fr.sides_for("delivery", strip=False, props=False)       # su lámina ya reparte la página
        fit_to_current(fr)

    def current_shot(self) -> str:
        return self._cur_id(self.tables["shots"]) or ""

    def pick_shot(self, iid: str) -> None:
        t = self.tables["shots"]
        row = next((r for r in range(t.rowCount()) if t.item(r, 0).data(Qt.UserRole) == iid), -1)
        if row >= 0 and row != t.currentRow():
            t.selectRow(row)

    def _shot_changed(self) -> None:
        if self._loading:
            return
        if self.strip.current() != self.current_shot():
            self.strip.set_current(self.current_shot())
        self._refresh_props()

    def _open_shot(self, iid: str) -> None:
        self.pick_shot(iid)
        if self.frame.current() == "plan" and self.plan_tabs.currentIndex() == 0:
            self._edit_item("shots")
        else:
            self.plan_tabs.setCurrentIndex(0)
            self.show_section("plan")

    def _shot_menu(self, iid: str, pos) -> None:
        self.strip.set_current(iid)
        self.pick_shot(iid)
        m = QMenu(self)
        m.addAction(I.icon("pencil", 16), "Editar…", lambda: self._edit_item("shots"))
        m.addAction(I.icon("check", 16), "Marcar hecha / pendiente", lambda: self._toggle_item("shots"))
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Quitar", lambda: self._remove_item("shots"))
        m.exec(pos)

    def _refresh_sides(self) -> None:
        items = [(x["id"], x["title"], ("✓ " if x["status"] == "done" else "") + RM.SHOT_STATUS[x["status"]] +
                  (f" · {x['ratio']}" if x["ratio"] else ""), f"{x['ratio']}|{x['title']}")
                 for x in (self.doc["shots"] if self.doc else [])]
        self.strip_icons.fill(items, self.current_shot())
        self._refresh_props()

    def _refresh_props(self) -> None:
        d, pr = self.doc, self.props
        x = RM.find(d, "shots", self.current_shot()) if d and self.current_shot() else None
        pr.set_fact("shot", " · ".join(b for b in (x["title"], x["ratio"]) if b) if x else "")
        pr.set_fact("light", self.l_scheme.currentText() if d and d["lighting"]["scheme"] else "")
        bg = [b["name"] for b in d["backgrounds"]] if d else []
        pr.set_fact("background", ", ".join(bg[:2]) + (f" y {len(bg) - 2} más" if len(bg) > 2 else ""))
        pr.set_fact("retouch", RTC.LEVELS[self._level()]["name"] if d and self.frame.current() == "retouch" else "")
        tot = PS.totals(self._stats) if d else None
        n = len(d["shots"]) if d else 0
        ok = sum(1 for s in d["shots"] if s["status"] == "done") if d else 0
        pr.set_row("client", d["client"]["name"] if d else "")
        pr.set_row("shots", f"{n} · {ok} hechas" if n else "")
        pr.set_row("photos", str(tot["photos"]) if tot and tot["photos"] else "")
        pr.set_row("picked", f"{self._picked} elegidas" if d and self._picked else "")
        pr.set_row("done", str(self._retouched) if d and self._retouched else "")
        todo = {"plan": ("Planificar las tomas", "plan"), "photos": ("Traer las fotos", "photos"),
                "selection": ("Hacer la selección", "selection"), "retouch": ("Retocar las elegidas", "retouch"),
                "light": ("Mirar la luz y el fondo", "light"), "delivery": ("Preparar la entrega", "delivery")}
        steps = [s for s in (RM.pipeline(d, self._stats, self._picked, self._retouched, self._lit) if d else [])
                 if s["key"] in todo]
        last = max((i for i, s in enumerate(steps) if s["state"] == "done"), default=-1)
        cur = self.frame.current()
        # lo que sigue a lo último hecho; lo saltado antes, solo si ya no queda nada delante
        nxt = next((todo[s["key"]] for s in steps[last + 1:] + steps[:last + 1]
                    if s["state"] in ("next", "todo") and todo[s["key"]][1] != cur), None)
        pr.set_next(nxt[0], lambda k=nxt[1]: self.show_section(k)) if nxt else pr.set_next("", None)

    def _dashboard_page(self) -> QWidget:
        page = VK.Page(TITLE, "La sesión abierta: en qué paso está, para quién es y cuándo se hace.")
        self.p_title = page.h1
        b_new = page.primary("  Nueva sesión de retrato", "plus")
        b_new.clicked.connect(self.new_project)
        left, right = page.row("Sesión", "Ficha", stretches=(3, 2))
        page.fill()
        self.p_left, self.p_right = left, right
        self.steps_row = UI.FlowLayout()        # si no caben en una línea, siguen debajo
        left.add(self.steps_row)
        self.p_next = left.add(VK.note("", "muted"))
        self.p_warn = left.add(VK.note("", "warn"))
        self.p_summary = left.add(VK.note("", "muted"))
        self.p_wall = PhotoGrid(190, many=False)
        self.p_wall.setToolTip("Clic: verla en Selección")
        self.p_wall.itemClicked.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        left.add(self.p_wall, 1)
        self.p_empty = left.add(Ask("portrait"), 1)
        self.p_form = QWidget()
        f = QFormLayout(self.p_form)
        f.setContentsMargins(0, 0, 0, 0)
        self.p_type = QComboBox()
        self.p_type.activated.connect(lambda _: self._set_type(self.p_type.currentData()))
        f.addRow("Tipo de retrato", self.p_type)
        self.p_status = QComboBox()
        for k, t in RM.STATUSES.items():
            self.p_status.addItem(t, k)
        self.p_status.activated.connect(lambda _: self._set_field("status", self.p_status.currentData()))
        f.addRow("Estado", self.p_status)
        self.p_fields = {}
        for key, label, hint in (("date", "Fecha", "AAAA-MM-DD"), ("start", "Hora de inicio", "HH:MM"),
                                 ("end", "Hora de fin", "HH:MM"), ("location", "Lugar", "Estudio, dirección…"),
                                 ("photographer", "Fotógrafo", "Quién dispara")):
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.setAccessibleName(label)
            e.editingFinished.connect(lambda k=key, w=e: self._set_field(k, w.text().strip()))
            self.p_fields[key] = e
        when = QHBoxLayout()
        when.addWidget(self.p_fields["start"])
        when.addWidget(QLabel("a"))
        when.addWidget(self.p_fields["end"])
        f.addRow("Fecha", self.p_fields["date"])
        f.addRow("Horario", when)
        f.addRow("Lugar", self.p_fields["location"])
        f.addRow("Fotógrafo", self.p_fields["photographer"])
        f.addRow(_label("CLIENTE", "blockTitle"))
        self.c_fields = {}
        for key, label, hint in (("name", "Nombre", "Persona retratada o quien encarga"),
                                 ("company", "Empresa", "Para retrato corporativo"),
                                 ("email", "Correo", "Para enviarle la galería"), ("phone", "Teléfono", "")):
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.editingFinished.connect(lambda k=key, w=e: self._set_client(k, w.text().strip()))
            self.c_fields[key] = e
            f.addRow(label, e)
        self.c_notes = QPlainTextEdit()
        self.c_notes.setPlaceholderText("Preferencias, lo que quiere transmitir, uso de las fotos…")
        self.c_notes.setFixedHeight(64)
        self.c_notes.textChanged.connect(lambda: self._set_client("notes", self.c_notes.toPlainText(), merge=True))
        f.addRow("Notas del cliente", self.c_notes)
        self.p_notes = QPlainTextEdit()
        self.p_notes.setPlaceholderText("Notas del fotógrafo: encargo, ideas, pendientes…")
        self.p_notes.setFixedHeight(64)
        self.p_notes.textChanged.connect(lambda: self._set_field("notes", self.p_notes.toPlainText(), merge=True))
        f.addRow("Notas", self.p_notes)
        right.add(self.p_form)
        self.proj_title = right.add(_label("OTRAS SESIONES", "blockTitle"))
        self.proj_list = QListWidget()
        self.proj_list.setObjectName("list")
        self.proj_list.setMinimumHeight(96)
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        right.add(self.proj_list, 1)
        self.proj_none = right.add(VK.note("Aquí irán tus sesiones.", "empty"), 1)
        row = right.add(_buttons(("Abrir", "ghost", "open", lambda: self.proj_list.currentItem() and
                                  self.open_project(self.proj_list.currentItem().data(Qt.UserRole)), "")))
        self.proj_open = row.itemAt(0).widget()
        VK.needs(self.proj_list, row)
        right.lay.addStretch(0)
        return page

    def _from_panel(self, name: str) -> None:
        """Una foto del Panel: verla en grande en «Selección»."""
        self.show_section("selection")
        self.s_filter.setCurrentIndex(0)
        self._sel_fill()
        for i in range(self.s_grid.count()):
            if self.s_grid.item(i).data(Qt.UserRole) == name:
                self.s_grid.clearSelection()
                self.s_grid.setCurrentRow(i)
                self.s_grid.scrollToItem(self.s_grid.item(i))
                return

    def _fill_walls(self) -> None:
        """Las fotos del Panel (las elegidas; si aún no hay, las primeras) y todas las de la carpeta en «Fotos»."""
        cur = self.frame.current()
        if cur == "panel" and self.doc:
            rows = [r for s in self.doc["sessions"] if os.path.isdir(s["folder"]) for r in SEL.photo_rows(s)]
            best = sorted((r for r in rows if r["marks"]["flag"] == 1), key=lambda r: -r["marks"]["rating"]) or \
                [r for r in rows if r["marks"]["flag"] != -1]
            self._wall(self.p_wall, best[:8])
            self.p_wall.setVisible(bool(rows))
            self.p_empty.setVisible(not rows)
            if not rows:
                self._ask_photos(self.p_empty)
        elif cur == "photos":
            s = self._cur_session()
            ok = s is not None and os.path.isdir(s["folder"])
            self._wall(self.ph_grid, SEL.photo_rows(s) if ok else [])
            self.ph_grid.setVisible(self.ph_grid.count() > 0)
            self.ph_ask.setVisible(self.ph_grid.count() == 0)
            self._ask_photos(self.ph_ask, s)

    def _wall(self, grid: PhotoGrid, rows: list[dict]) -> None:
        now = [(r["path"], r["thumb"], str(r["marks"])) for r in rows]
        if now == getattr(grid, "shown", None):
            return
        grid.shown = now
        cur = grid.currentItem().data(Qt.UserRole) if grid.currentItem() else None
        grid.clear()
        for r in rows:
            it = TH.ThumbItem(self._thumbs, r, f"{r['name']}\n{_marks_text(r['marks'])}")
            it.setData(Qt.UserRole, r["name"])
            it.setData(Qt.UserRole + 1, r["path"])
            it.setData(FADED, r["marks"]["flag"] == -1)
            grid.addItem(it)
            if r["name"] == cur:
                grid.setCurrentItem(it)

    def _ask_photos(self, ask: Ask, s: dict | None = None) -> None:
        """Sin fotos que enseñar: qué falta y el botón que lo arregla."""
        lost = RM.lost_text(self.doc) if self.doc else ""
        if s is not None and not os.path.isdir(s["folder"]):
            ask.say("La carpeta no está", lost, "Decir dónde está…", "search", lambda: self.find_session())
        elif lost:
            ask.say("La carpeta no está", lost, "Ir a Fotos", "folder", lambda: self.show_section("photos"))
        elif self.doc and len(self.doc["sessions"]) > 1 and self.frame.current() == "photos":
            ask.say("Elige una carpeta de la tabla", "Aquí verás sus fotos.")
        elif self.doc and self.doc["sessions"]:
            ask.say("Esta carpeta no tiene fotos", "Copia aquí las de la tarjeta.", "Importar fotos…", "down", self.import_photos)
        else:
            ask.say("Trae las fotos de la sesión", "Cópialas de la tarjeta, o enlaza la carpeta donde ya están. El original no se toca.",
                    "Importar fotos…", "down", self.import_photos)

    def _ask_scope(self, ask: Ask, rows: list, scope: QComboBox, fill) -> None:
        """Una lista de trabajo vacía: porque no hay fotos, o porque el filtro no deja ninguna."""
        if not rows:
            if self.doc and self.doc["sessions"]:
                self._ask_photos(ask)
            else:
                ask.say("Primero, las fotos", "Impórtalas de la tarjeta o enlaza su carpeta.", "Ir a Fotos", "events", lambda: self.show_section("photos"))
            return
        what = {"picked": "Aún no has elegido ninguna foto", "stars3": "Ninguna foto tiene 3 estrellas o más",
                "client": "El cliente aún no ha elegido ninguna"}.get(scope.currentData(), "No hay fotos con este filtro")
        i = scope.findData("all")
        if i < 0:                                              # la entrega: solo sale lo elegido
            ask.say(what, "Márcalas en «Selección»: solo se entrega lo que eliges.", "Ir a Selección", "star", lambda: self.show_section("selection"))
            return
        ask.say(what, "" if self.frame.current() == "selection" else "Márcalas en «Selección», o trabaja con todas.",
                f"Ver las {len(rows)} fotos", "image", lambda: (scope.setCurrentIndex(i), fill()))

    def _list_tab(self, key: str, headers, hint: str) -> QWidget:
        """Pestaña de una lista del proyecto (shot list, vestuario, fondos) con añadir, editar, subir/bajar."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(_label(hint, "muted"))
        t = _table(headers)
        t.setMinimumHeight(LIST_MIN - 80)
        t.verticalHeader().setDefaultSectionSize(40)
        t.itemDoubleClicked.connect(lambda *_: self._edit_item(key))
        v.addWidget(t, 1)
        ask = self.asks[key] = Ask("portrait")
        ask.say(*{"shots": ("Aún no hay tomas", "Apunta lo que hay que conseguir: primer plano, plano medio, cuerpo entero…", "Añadir una toma"),
                  "wardrobe": ("Aún no hay vestuario", "Lo que trae el cliente y lo que pone el estudio.", "Añadir una prenda"),
                  "backgrounds": ("Aún no hay fondos", "Los fondos de estudio, localizaciones o ambientes de la sesión.", "Añadir un fondo")}[key],
                "plus", lambda: self._add_item(key))
        v.addWidget(ask, 1)
        row = UI.FlowLayout()
        for text, icon, fn in (("Añadir", "plus", lambda: self._add_item(key)),
                               ("Editar", "edits", lambda: self._edit_item(key)),
                               ("Subir", "up", lambda: self._move_item(key, -1)),
                               ("Bajar", "down", lambda: self._move_item(key, 1)),
                               ("Quitar", "trash", lambda: self._remove_item(key))):
            b = _btn(text, "ghost", icon)
            b.clicked.connect(fn)
            row.addWidget(b)
        b = _btn("Marcar hecho / pendiente", "ghost", "check")
        b.clicked.connect(lambda: self._toggle_item(key))
        row.addWidget(b)
        v.addLayout(row)
        VK.needs(t, *[row.itemAt(i).widget() for i in (1, 4, 5)])
        VK.needs(t, row.itemAt(2).widget(), when=lambda: t.currentRow() > 0, tip="Elige antes una que no sea la primera")
        VK.needs(t, row.itemAt(3).widget(), when=lambda: 0 <= t.currentRow() < t.rowCount() - 1,
                 tip="Elige antes una que no sea la última")
        self.tables[key] = t
        return w

    def _plan_page(self) -> QWidget:
        self.tables: dict[str, QTableWidget] = {}
        self.asks: dict[str, Ask] = {}
        page = VK.Page("Planificación", "Lo que hay que conseguir y cómo: tomas, vestuario, fondos, luz y "
                                        "referencias. Todo se puede cambiar y Ctrl+Z lo deshace.")
        tabs = self.plan_tabs = QTabWidget()
        tabs.addTab(self._list_tab("shots", ["Toma", "Formato", "Estado", "Notas"],
                                   "Las tomas que hay que conseguir. El formato es la proporción del recorte."),
                    "Lista de tomas")
        tabs.addTab(self._list_tab("wardrobe", ["Prenda o look", "Listo", "Notas"],
                                   "Vestuario y complementos que trae el cliente o el estudio."), "Vestuario")
        tabs.addTab(self._list_tab("backgrounds", ["Fondo", "Listo", "Notas"],
                                   "Fondos de estudio, localizaciones o ambientes."), "Fondos")
        tabs.addTab(self._light_tab(), "Iluminación")
        tabs.addTab(self._refs_tab(), "Referencias")
        page.card(stretch=1).add(tabs, 1)
        page.fill()
        return page

    def _light_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Esquema"))
        self.l_scheme = QComboBox()
        for k, t in RM.LIGHTING.items():
            self.l_scheme.addItem(t, k)
        self.l_scheme.activated.connect(lambda _: self._set_scheme(self.l_scheme.currentData()))
        row.addWidget(self.l_scheme)
        b = _btn("Usar las luces de este esquema", "ghost", "wand",
                 "Pone las luces de partida del esquema (posiciones de manual) si aún no hay ninguna")
        b.clicked.connect(self._apply_recipe)
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(_label("Ángulo: 0° = desde la cámara, positivo = a la izquierda del sujeto visto desde cámara. "
                           "Altura en grados sobre los ojos. Potencia relativa a la principal. La luz de una foto ya "
                           "hecha se lee en «Luz, color y fondo».", "muted"))
        self.l_table = _table(["Papel", "Modificador", "Ángulo", "Altura", "Potencia", "Notas"])
        self.l_table.setMinimumHeight(LIST_MIN - 140)
        self.l_table.verticalHeader().setDefaultSectionSize(40)
        self.l_table.itemDoubleClicked.connect(lambda *_: self._edit_light())
        both = QHBoxLayout()
        both.setSpacing(16)
        both.addWidget(self.l_table, 3)
        self.p_diagram = SchemeDiagram()
        both.addWidget(self.p_diagram, 2)
        v.addLayout(both, 1)
        row = QHBoxLayout()
        for text, icon, fn in (("Añadir luz", "plus", self._add_light), ("Editar", "edits", self._edit_light),
                               ("Quitar", "trash", lambda: self._remove_item("lights", self.l_table))):
            b = _btn(text, "ghost", icon)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        VK.needs(self.l_table, row.itemAt(1).widget(), row.itemAt(2).widget())
        self.l_notes = QPlainTextEdit()
        self.l_notes.setPlaceholderText("Notas de iluminación: distancias, potencias de flash, geles…")
        self.l_notes.setMaximumHeight(80)
        self.l_notes.textChanged.connect(self._light_notes)
        v.addWidget(self.l_notes)
        return w

    def _refs_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(_label("Moodboard (tablero de ideas): fotos, imágenes o diseños de referencia. No se copian: se enlazan "
                           "(si el archivo cambia o se mueve, aquí se avisa).", "muted"))
        self.r_table = _table(["Referencia", "Estado", "Nota"])
        self.r_table.setMinimumHeight(LIST_MIN - 80)
        self.r_table.verticalHeader().setDefaultSectionSize(40)
        self.r_table.itemDoubleClicked.connect(lambda *_: self._open_ref())
        self.r_table.itemSelectionChanged.connect(self._show_ref)
        both = QHBoxLayout()
        both.setSpacing(16)
        both.addWidget(self.r_table, 1)
        self.r_pic = FitLabel(200, 200)
        self.r_pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        both.addWidget(self.r_pic, 1)
        v.addLayout(both, 1)
        self.r_ask = Ask("portrait")
        self.r_ask.say("Aún no hay referencias", "Fotos, imágenes o diseños que enseñan lo que se busca. Se enlazan: no se copian.",
                       "Añadir referencias…", "plus", lambda: self.add_references())
        v.addWidget(self.r_ask, 1)
        row = QHBoxLayout()
        for text, icon, fn in (("Añadir…", "plus", lambda: self.add_references()), ("Abrir", "open", self._open_ref),
                               ("Nota…", "edits", self._ref_note), ("Quitar", "trash", self._remove_ref),
                               ("Tablero…", "image", self.open_moodboard)):
            b = _btn(text, "ghost", icon)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        VK.needs(self.r_table, *[row.itemAt(i).widget() for i in (1, 2, 3)])
        return w

    def _show_ref(self) -> None:
        """La referencia elegida, en grande."""
        x = self._cur_ref()
        pm = QPixmap(RM.reference_path(self.doc, x)) if x and self.doc else QPixmap()
        self.r_pic.setPixmap(pm if pm.isNull() or max(pm.width(), pm.height()) <= 1400 else
                             pm.scaled(1400, 1400, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.r_pic.setVisible(not pm.isNull())

    def _photos_page(self) -> QWidget:
        page = VK.Page("Fotos", "Las fotos siguen en su carpeta. Una sesión de Events enlazada se analiza, revisa y "
                                "exporta en EVENTS; cada foto se revela en STUDIO y se retoca en EDITS. Las estrellas "
                                "de Studio son la valoración de Portrait Studio.")
        b = page.primary("  Importar fotos…", "down", "Copiar desde una tarjeta o carpeta (el origen no se toca)")
        b.clicked.connect(self.import_photos)
        card = page.card(stretch=1)
        page.fill()
        self.ph_total = card.add(VK.note("", "muted"))
        self.t_sess = _table(["Sesión", "Fotos", "Analizadas", "Revisadas", "Conservadas", "Exportadas",
                              "Carpeta"])
        self.t_sess.setTextElideMode(Qt.ElideLeft)            # de la carpeta importa el final
        self.t_sess.horizontalHeader().setMinimumSectionSize(84)
        self.t_sess.itemDoubleClicked.connect(lambda *_: self.open_in_events())
        card.add(self.t_sess)
        row = card.add(_buttons(
            ("Enlazar una carpeta…", "ghost", "folder", lambda: self.link_folder(), "Sin copiar nada"),
            ("Abrir en EVENTS", "ghost", "events", self.open_in_events, "Analizar, revisar, exportar"),
            ("Revelar en STUDIO", "ghost", "studio", lambda: self.open_photo("studio"), ""),
            ("Retocar en EDITS", "ghost", "edits", lambda: self.open_photo("edits"), ""),
            ("Ver carpeta", "ghost", "open", self.reveal_session, ""),
            ("Decir dónde está…", "ghost", "search", lambda: self.find_session(),
             "La carpeta se ha movido o ha cambiado de nombre: elige dónde está y sigue todo como estaba"),
            ("Quitar de la sesión", "ghost", "trash", self.unlink_session, "Las fotos no se tocan")))
        self.b_find = row.itemAt(5).widget()
        self.ph_lost = card.add(VK.note("", "warn"))
        self.ph_grid = PhotoGrid(200, many=False)
        self.ph_grid.setToolTip("Doble clic: revelarla en STUDIO")
        self.ph_grid.itemDoubleClicked.connect(lambda _it: self.open_photo("studio"))
        card.add(self.ph_grid, 1)
        self.ph_ask = card.add(Ask("portrait"), 1)
        self.t_sess.itemSelectionChanged.connect(self._find_button)
        self.t_sess.itemSelectionChanged.connect(lambda: self._loading or self._fill_walls())
        VK.needs(self.t_sess, *[row.itemAt(i).widget() for i in range(1, 7)],
                 when=lambda: self._cur_session() is not None, tip="Elige antes una sesión de la tabla")
        return page

    def _privacy_page(self) -> QWidget:
        page = VK.Page("Privacidad", "Lo que el cliente ha autorizado y lo que se ha hecho con sus fotos. Las fotos "
                                     "nunca se usan para entrenar IA.")
        card = page.card("Consentimiento del cliente")
        self.pv_sens = QCheckBox("Sesión sensible (íntima, boudoir…)")
        self.pv_sens.setToolTip("En una sesión sensible la IA solo se usa con el consentimiento marcado, y lo que "
                                "se exporte o comparta queda en el registro")
        self.pv_sens.toggled.connect(self._set_sensitive)
        card.add(self.pv_sens)
        card.add(VK.note("El documento firmado es del estudio; aquí solo se anota lo autorizado.", "muted"))
        self.pv_uses = {}
        for k, t in RM.CONSENT_USES.items():
            cb = QCheckBox(t)
            cb.toggled.connect(lambda on, k=k: self._set_consent(k, on))
            self.pv_uses[k] = cb
            card.add(cb)
        f = QFormLayout()
        self.pv_date = QLineEdit()
        self.pv_date.setPlaceholderText("AAAA-MM-DD")
        self.pv_date.editingFinished.connect(self._consent_meta)
        f.addRow("Fecha", self.pv_date)
        self.pv_by = QLineEdit()
        self.pv_by.setPlaceholderText("Quién firma")
        self.pv_by.editingFinished.connect(self._consent_meta)
        f.addRow("Firmado por", self.pv_by)
        self.pv_until = QLineEdit()
        self.pv_until.setPlaceholderText("AAAA-MM-DD, o vacío si no caduca")
        self.pv_until.editingFinished.connect(self._consent_meta)
        f.addRow("Vale hasta", self.pv_until)
        card.add(f)
        self.pv_ai = card.add(VK.note("", "muted"))
        self._privacy_cards(page)
        log = page.card("Registro de operaciones sensibles")
        self.pv_log = QListWidget()
        self.pv_log.setObjectName("list")
        self.pv_log.setMinimumHeight(220)
        log.add(self.pv_log, 1)
        return page

    def _profiles_page(self) -> QWidget:
        page = VK.Page("Tipos de retrato", "Cada tipo propone una lista de tomas, fondos, esquema de luz, retoque y revelado "
                                           "de partida. Los tuyos están en la carpeta de perfiles y mandan.")
        b_use = page.primary("Usar en esta sesión", "check", "Cambia el tipo de la sesión abierta")
        b_use.clicked.connect(lambda: self.pf_list.currentItem() and
                              self._set_type(self.pf_list.currentItem().data(Qt.UserRole)))
        self.b_use = b_use
        left, right = page.row("Tipos", "", stretches=(1, 3))
        page.fill()
        self.pf_list = QListWidget()
        self.pf_list.setObjectName("list")
        self.pf_list.setMinimumHeight(LIST_MIN)
        self.pf_list.currentRowChanged.connect(self._show_profile)
        left.add(self.pf_list, 1)
        self.pf_text = _label("", "")
        self.pf_text.setTextFormat(Qt.RichText)
        self.pf_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        both = QHBoxLayout()
        both.setSpacing(24)
        both.addWidget(self.pf_text, 1)
        plan = QVBoxLayout()
        self.pf_light = _label("", "blockTitle")
        plan.addWidget(self.pf_light)
        self.pf_diagram = SchemeDiagram()
        plan.addWidget(self.pf_diagram, 1)
        both.addLayout(plan, 1)
        right.add(both, 1)
        for p in self.profiles.values():
            it = QListWidgetItem(p["name"] + ("  (propio)" if p["origin"] == "user" else ""))
            it.setData(Qt.UserRole, p["id"])
            self.pf_list.addItem(it)
        self.pf_list.setCurrentRow(0)
        VK.needs(self.pf_list, b_use, when=lambda: self.doc is not None, tip="Abre antes una sesión de retrato")
        return page

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        self._refresh_actions()            # Ctrl+Z deshace lo de la página en la que estás
        if key == "panel":
            self._refresh_stats()          # lo hecho en las demás secciones, y si falta una carpeta
            self._fill_projects()
        elif key == "photos":
            self._refresh_stats()
        elif key == "selection":
            self._sel_sessions()
        elif key == "retouch":
            self._ret_sessions()
        elif key == "light":
            self._light_sessions()
        elif key == "assistant":
            self._a_sessions()
        elif key == "delivery":
            self._d_reload()
        elif key == "privacy":
            self._refresh_privacy()
        if key not in ("panel", "delivery"):
            self._refresh_sides()

    def show_section(self, key: str) -> None:
        """Va a una sección; si no existe, está bloqueada o necesita una sesión que no hay, al Panel."""
        key = {"dashboard": "panel"}.get(key, key)
        keys = self.frame.keys()
        ok = (key in keys and not self.frame.is_locked(key)
              and bool(self.nav.item(keys.index(key)).flags() & Qt.ItemIsEnabled))
        self.frame.go(key if ok else "panel")

    # ------------------------------------------------------------------ proyectos
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("portrait/last", "")
        if last and os.path.isfile(RS.STORE.path_of(self.cfg, last)):
            self.open_project(last)
        else:
            self._fill_projects()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        for pile in (self._mark_undo, self._ret_undo, self._light_undo, self._a_undo):
            pile.clear()                   # Ctrl+Z nunca toca las fotos de la sesión que había abierta antes
        if doc is not None:
            self.qs.setValue("portrait/last", doc["id"])
            self._sync_moodboard()         # el moodboard, también en el tablero común de referencias
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def create_project(self, name: str, kind: str = RP.DEFAULT, date: str = "", client: str = "") -> dict:
        """Sesión nueva con lo que propone su tipo de retrato. Sin cuadros (lo usan el diálogo y el selftest)."""
        self.save_now()
        prof = self.profiles.get(kind) or self.profiles[RP.DEFAULT]
        doc = RM.new_project(name or "Sesión de retrato", date=date, profile=prof)
        doc["client"]["name"] = client.strip()[:120]
        RS.STORE.save(self.cfg, doc)
        self._set_doc(doc)
        return doc

    def new_project(self) -> None:
        dlg = NewProjectDialog(self, self.profiles)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            self.create_project(dlg.name.text().strip(), dlg.kind.currentData(), dlg.date.text().strip(),
                                dlg.client.text())
        except OSError as e:
            self._warn(f"No se pudo crear la sesión:\n{claro(e)}")
            return
        self.show_section("plan")

    def open_project(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        try:
            doc = RS.STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo abrir la sesión:\n{claro(e)}")
            return
        doc = RS.STORE.recover(self.cfg, pid, doc, lambda: self._confirm(
            "Esta sesión tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?"))
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfportrait (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = RS.STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_project(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir sesión de retrato", "", f"Sesiones de retrato (*{RM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc:
            return
        self.save_now()
        self._set_doc(RS.duplicate(self.cfg, self.doc))

    def delete_project(self) -> None:
        if not self.doc:
            return
        import portrait.privacy as PP
        faces, live = PP.known_faces(self.doc, self.faces_path), len(PP.shared(self.cfg, self.doc))
        text = (f"¿Mover «{self.doc['name']}» a la papelera de PORTRAIT STUDIO? Se puede recuperar desde el menú de "
                "sesiones. Las fotos no se tocan.")
        if live:
            text += (f"\n\nOjo: {live} enlace{'s' if live != 1 else ''} con sus fotos sigue{'n' if live != 1 else ''} "
                     f"abierto{'s' if live != 1 else ''}. Si no debe verse nada, quita antes el acceso en «Privacidad».")
        if faces:
            text += (f"\n\nSe olvidan las caras que «Personas» aprendió de esta sesión ({faces} persona"
                     f"{'s' if faces != 1 else ''}). Eso no se recupera.")
        if not self._confirm(text):
            return
        if faces:
            PP.forget_faces(self.doc, self.faces_path)
        self.save_timer.stop()
        RS.STORE.save(self.cfg, self.doc, version=False)
        RS.STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("portrait/last")
        self._set_doc(None)
        self.show_section("dashboard")

    def restore_deleted(self) -> None:
        items = RS.STORE.deleted_projects(self.cfg)
        if not items:
            self._info("La papelera de PORTRAIT STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar sesión", "Sesión eliminada:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            RS.STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return
        self.open_project(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            try:
                RS.STORE.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = RS.STORE.versions(self.cfg, self.doc["id"])
        if not vs:
            self._info("Esta sesión todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) +
                 (f"  ·  {x['label']}" if x["label"] else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        RS.STORE.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = RS.STORE.restore_version(vs[names.index(choice)]["path"])
        doc["id"] = self.doc["id"]
        # lo que el cliente permite hoy, manda: volver atrás no devuelve un permiso retirado
        doc = RM.keep_happened(dict(RM.normalize(doc), privacy=self.doc["privacy"]), self.doc)
        self.doc.clear()
        self.doc.update(doc)
        self._changed("Volver a una versión")
        self._refresh_all()

    # ------------------------------------------------------------------ cambios, deshacer, guardar
    def _changed(self, label: str, key: str | None = None) -> None:
        if self.doc is None or self.hist is None:
            return
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
        self._refresh_actions()

    def undo(self) -> None:
        if self.frame.current() == "selection" and self._mark_undo:
            self.undo_marks()
            return
        if self.frame.current() == "retouch" and self._ret_undo:
            self.undo_retouch()
            return
        if self.frame.current() == "light" and self._light_undo:
            self.undo_light()
            return
        if self.frame.current() == "assistant" and self._a_undo:
            self.undo_assistant()
            return
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        # deshacer cambia el proyecto, no lo que ya pasó: lo compartido, lo entregado y el registro se quedan
        uses = dict(self.doc["privacy"]["consent"]["uses"])
        new = RM.keep_happened(RM.normalize(doc), self.doc)
        self.doc.clear()
        self.doc.update(new)
        back = self.doc["privacy"]["consent"]["uses"]
        if back != uses:                          # un permiso que vuelve o se va al deshacer también queda dicho
            RM.log(self.doc, "consent", "Al deshacer, autorizado: " +
                   (", ".join(RM.CONSENT_USES[k] for k, v in back.items() if v) or "nada"))
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            if self.saved_lbl.text().startswith("Cambios"):     # deshecho hasta lo guardado: ya no falta nada
                self.saved_lbl.setText("Guardado")
            return
        try:
            RS.STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            RS.STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self.save_now()

    # ------------------------------------------------------------------ datos de la sesión
    def _rename(self) -> None:
        t = self.name.text().strip()
        if self.doc and t and t != self.doc["name"]:
            self.doc["name"] = t[:120]
            self._changed("Renombrar")
            self._refresh_dashboard()

    def _set_field(self, key: str, value, merge: bool = False) -> None:
        if self._loading or not self.doc or value is None or self.doc.get(key) == value:
            return
        if key == "date" and value and not RM.valid_date(value):
            self._warn("La fecha tiene que ser AAAA-MM-DD.")
            self.p_fields["date"].setText(self.doc["date"])
            return
        if key in ("start", "end") and value and not RM._time(value):
            self._warn("La hora tiene que ser HH:MM.")
            self.p_fields[key].setText(self.doc[key])
            return
        self.doc[key] = value
        self._changed("Datos de la sesión", key=f"project-{key}" if merge else None)
        if not merge:
            self._refresh_dashboard()

    def _set_client(self, key: str, value: str, merge: bool = False) -> None:
        if self._loading or not self.doc or self.doc["client"].get(key) == value:
            return
        self.doc["client"][key] = value
        self._changed("Datos del cliente", key=f"client-{key}" if merge else None)
        if not merge:
            self._refresh_dashboard()

    def _set_type(self, pid: str) -> None:
        """Cambia el tipo de retrato. No toca lo planificado; en uno sensible marca la sesión como sensible."""
        if not self.doc or not pid or pid == self.doc["type"]:
            return
        self.doc["type"] = pid
        prof = self.profiles.get(pid)
        if prof and prof["sensitive"] and not self.doc["privacy"]["sensitive"]:
            self.doc["privacy"]["sensitive"] = True
            RM.log(self.doc, "sensitive", "Marcada como sensible por el tipo de retrato")
        self._changed("Tipo de retrato")
        self._refresh_all()

    # ------------------------------------------------------------------ listas
    def _cur_id(self, table: QTableWidget) -> str | None:
        r = table.currentRow()
        it = table.item(r, 0) if r >= 0 else None
        return it.data(Qt.UserRole) if it else None

    def _item_dialog(self, key: str, x: dict | None) -> dict | None:
        """Cuadro para una toma, prenda o fondo. Devuelve los campos o None si se cancela."""
        dlg = QDialog(self)
        dlg.setWindowTitle({"shots": "Toma", "wardrobe": "Vestuario", "backgrounds": "Fondo"}[key])
        f = QFormLayout(dlg)
        main = QLineEdit((x or {}).get("title" if key == "shots" else "name", ""))
        f.addRow("Toma" if key == "shots" else "Nombre", main)
        ratio = None
        if key == "shots":
            ratio = QComboBox()
            ratio.addItem("Sin formato", "")
            prof = self.profiles.get(self.doc["type"])
            for r in dict.fromkeys((prof["ratios"] if prof else []) + ["1:1", "4:5", "2:3", "3:2", "16:9", "9:16"]):
                ratio.addItem(r, r)
            i = ratio.findData((x or {}).get("ratio", ""))
            ratio.setCurrentIndex(max(0, i))
            f.addRow("Formato", ratio)
        notes = QPlainTextEdit((x or {}).get("notes", ""))
        notes.setMaximumHeight(100)
        f.addRow("Notas", notes)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted or not main.text().strip():
            return None
        out = {"title" if key == "shots" else "name": main.text().strip(), "notes": notes.toPlainText()}
        if ratio is not None:
            out["ratio"] = ratio.currentData()
        return out

    def add_item(self, key: str, **fields) -> dict | None:
        """Añadir sin cuadros (selftest y pruebas)."""
        if not self.doc:
            return None
        x = RM.add(self.doc, key, **fields)
        self._changed("Añadir")
        self._refresh_plan()
        return x

    def _add_item(self, key: str) -> None:
        if not self.doc:
            return
        fields = self._item_dialog(key, None)
        if fields:
            self.add_item(key, **fields)

    def _edit_item(self, key: str) -> None:
        iid = self._cur_id(self.tables[key])
        x = RM.find(self.doc, key, iid) if (self.doc and iid) else None
        if x is None:
            return
        fields = self._item_dialog(key, x)
        if fields:
            RM.update(self.doc, key, iid, **fields)
            self._changed("Editar")
            self._refresh_plan()

    def _toggle_item(self, key: str) -> None:
        iid = self._cur_id(self.tables[key])
        x = RM.find(self.doc, key, iid) if (self.doc and iid) else None
        if x is None:
            return
        if key == "shots":
            RM.update(self.doc, key, iid, status="todo" if x["status"] == "done" else "done")
        else:
            RM.update(self.doc, key, iid, done=not x["done"])
        self._changed("Marcar")
        self._refresh_plan()
        self._refresh_dashboard()

    def _move_item(self, key: str, step: int) -> None:
        iid = self._cur_id(self.tables[key])
        if self.doc and iid and RM.move(self.doc, key, iid, step):
            self._changed("Reordenar")
            self._refresh_plan(select=(key, iid))

    def _remove_item(self, key: str, table: QTableWidget | None = None) -> None:
        iid = self._cur_id(table or self.tables[key])
        if self.doc and iid and RM.remove(self.doc, key, iid):
            self._changed("Quitar")
            self._refresh_plan()

    # ------------------------------------------------------------------ iluminación
    def _set_scheme(self, scheme: str) -> None:
        if self._loading or not self.doc or self.doc["lighting"]["scheme"] == scheme:
            return
        self.doc["lighting"]["scheme"] = scheme
        self._changed("Esquema de luz")
        self._refresh_dashboard()

    def _apply_recipe(self) -> None:
        if not self.doc:
            return
        scheme = self.l_scheme.currentData()
        if not scheme:
            return
        if self.doc["lighting"]["lights"] and not self._confirm(
                "Ya hay luces en esta sesión. ¿Sustituirlas por las de partida de este esquema?"):
            return
        self.doc["lighting"]["lights"] = []
        RM.apply_lighting_preset(self.doc, scheme)
        self._changed("Luces del esquema")
        self._refresh_plan()

    def _light_dialog(self, x: dict | None) -> dict | None:
        from PySide6.QtWidgets import QDoubleSpinBox
        x = x or {"role": "key", "modifier": "softbox", "angle": 45, "height": 30, "power": 1.0, "notes": ""}
        dlg = QDialog(self)
        dlg.setWindowTitle("Luz")
        f = QFormLayout(dlg)
        role, mod = QComboBox(), QComboBox()
        for k, t in RM.LIGHT_ROLES.items():
            role.addItem(t, k)
        for k, t in RM.MODIFIERS.items():
            mod.addItem(t, k)
        role.setCurrentIndex(max(0, role.findData(x["role"])))
        mod.setCurrentIndex(max(0, mod.findData(x["modifier"])))
        f.addRow("Papel", role)
        f.addRow("Modificador", mod)
        spins = {}
        for k, label, lo, hi, suf in (("angle", "Ángulo", -180, 180, "°"), ("height", "Altura", -90, 90, "°"),
                                      ("power", "Potencia", 0, 10, "")):
            s = QDoubleSpinBox(minimum=lo, maximum=hi, decimals=1 if k != "power" else 2, suffix=suf)
            s.setValue(float(x[k]))
            spins[k] = s
            f.addRow(label, s)
        notes = QLineEdit(x.get("notes", ""))
        f.addRow("Notas", notes)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        return {"role": role.currentData(), "modifier": mod.currentData(), "notes": notes.text(),
                **{k: s.value() for k, s in spins.items()}}

    def _add_light(self) -> None:
        if not self.doc:
            return
        fields = self._light_dialog(None)
        if fields:
            RM.add(self.doc, "lights", **fields)
            self._changed("Añadir luz")
            self._refresh_plan()

    def _edit_light(self) -> None:
        iid = self._cur_id(self.l_table)
        x = RM.find(self.doc, "lights", iid) if (self.doc and iid) else None
        if x is None:
            return
        fields = self._light_dialog(x)
        if fields:
            RM.update(self.doc, "lights", iid, **fields)
            self._changed("Editar luz")
            self._refresh_plan()

    def _light_notes(self) -> None:
        if self._loading or not self.doc:
            return
        self.doc["lighting"]["notes"] = self.l_notes.toPlainText()
        self._changed("Notas de luz", key="light-notes")

    # ------------------------------------------------------------------ referencias
    def add_references(self, paths=None) -> int:
        if not self.doc:
            return 0
        if paths is None:
            paths, _ = QFileDialog.getOpenFileNames(self, "Añadir referencias", self.qs.value("portrait/refs", ""),
                                                    REF_FILTER)
            if not paths:
                return 0
            self.qs.setValue("portrait/refs", os.path.dirname(paths[0]))
        n, bad = 0, []
        for p in paths:
            try:
                before = len(self.doc["references"])
                RM.add_reference(self.doc, p)
                n += len(self.doc["references"]) - before
            except ValueError as e:
                bad.append(str(e))
        if n:
            self._changed("Añadir referencias")
            self._sync_moodboard()
            self._refresh_plan()
            self._refresh_dashboard()
        if bad:
            self._warn("\n".join(bad[:6]))
        return n

    def _sync_moodboard(self) -> dict | None:
        """Las imágenes del moodboard, enlazadas en el tablero común de referencias (`portrait.moodboard`)."""
        if not self.doc:
            return None
        try:
            import portrait.moodboard as MB
            return MB.sync(self.doc, self.cfg)
        except OSError:
            return None

    def open_moodboard(self) -> None:
        """El moodboard en el Tablero de Referencias (R-6): libre, notas y paleta; lo de aquí sigue en la lista."""
        if not self.doc:
            return
        import portrait.moodboard as MB
        import references_ui as RU
        self._sync_moodboard()
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Moodboard · {self.doc.get('name', '')}")
        dlg.resize(900, 640)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        panel = RU.ReferencesPanel(self.cfg, MB.project_dir(self.cfg, self.doc), dlg, module="portrait")
        panel.set_view("board")
        lay.addWidget(panel)
        self.moodboard_dialog = dlg
        dlg.show()

    def _cur_ref(self) -> dict | None:
        rid = self._cur_id(self.r_table)
        return next((r for r in self.doc["references"] if r["id"] == rid), None) if (self.doc and rid) else None

    def _open_ref(self) -> None:
        r = self._cur_ref()
        if r is None:
            return
        p = RM.reference_path(self.doc, r)
        if os.path.isfile(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))
        else:
            self._warn(f"No se encuentra el archivo:\n{p}")

    def _ref_note(self) -> None:
        r = self._cur_ref()
        if r is None:
            return
        t, ok = QInputDialog.getText(self, "Nota de la referencia", "Qué interesa de esta referencia:",
                                     text=r["note"])
        if ok:
            r["note"] = t.strip()[:500]
            self._changed("Nota de referencia")
            self._refresh_plan()

    def _remove_ref(self) -> None:
        r = self._cur_ref()
        if r and RM.remove_reference(self.doc, r["id"]):
            self._changed("Quitar referencia")
            self._refresh_plan()

    # ------------------------------------------------------------------ fotos
    def _cur_session(self) -> dict | None:
        sid = self._cur_id(self.t_sess)
        if sid is None and self.doc and len(self.doc["sessions"]) == 1:
            return self.doc["sessions"][0]
        return next((s for s in self.doc["sessions"] if s["id"] == sid), None) if (self.doc and sid) else None

    def _find_button(self) -> None:
        s = self._cur_session()
        self.b_find.setVisible(s is not None and not os.path.isdir(s["folder"]))

    def find_session(self, folder: str | None = None, s: dict | None = None) -> bool:
        """La carpeta de unas fotos está en otro sitio: se cambia el enlace y nada más. Lo elegido y retocado va con ellas."""
        s = s or self._cur_session()
        if s is None:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self, f"¿Dónde está ahora «{s['label']}»?",
                                                            os.path.dirname(os.path.dirname(s["folder"])))
        if not folder:
            return False
        import portrait.compcard as CC
        try:
            old = RM.moved_session(self.doc, s["id"], folder)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        self._changed("Carpeta en otro sitio")
        self.save_now()
        try:
            DV.moved(self.cfg, old, s["folder"])
            CC.moved(self.doc, old, s["folder"])
        except (OSError, ValueError) as e:
            self._warn("La carpeta ya está en su sitio, pero no se ha podido poner al día todo lo enviado:\n" + claro(e))
        self._refresh_stats()
        self.saved_lbl.setText("Carpeta encontrada: todo sigue como estaba")
        return True

    def link_folder(self, folder: str | None = None) -> dict | None:
        if not self.doc:
            return None
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de fotos de la sesión",
                                                      self.qs.value("portrait/dir", ""))
            if not folder:
                return None
        for old in RM.lost(self.doc):
            names = RM._worked(self.doc, old)
            same = any(os.path.isfile(os.path.join(folder, n)) for n in names) if names else \
                os.path.basename(old["folder"]).lower() == os.path.basename(folder).lower()
            if same and self._confirm(f"«{old['label']}» no se encontraba y esta carpeta parece la misma, en otro sitio. ¿Lo es? "
                                      "Así no se pierde lo que ya has enviado o entregado."):
                return old if self.find_session(folder, old) else None
        try:
            s = RM.link_session(self.doc, folder)
        except ValueError as e:
            self._warn(claro(e))
            return None
        self.qs.setValue("portrait/dir", os.path.dirname(folder))
        self._changed("Enlazar fotos")
        self._refresh_stats()
        return s

    def import_photos(self) -> None:
        if not self.doc or self._thread is not None:
            return
        src = QFileDialog.getExistingDirectory(self, "¿De dónde se importan? (tarjeta o carpeta)", "")
        if not src:
            return
        base = QFileDialog.getExistingDirectory(self, "¿Dónde se guarda la carpeta de la sesión?",
                                                self.qs.value("portrait/dir", ""))
        if not base:
            return
        n = len(PS.import_candidates(src))
        if not n:
            self._info("No hay fotos en esa carpeta.")
            return
        dest = os.path.join(base, RM.import_folder_name(self.doc))
        if os.path.normcase(os.path.abspath(dest)).startswith(os.path.normcase(os.path.abspath(src)) + os.sep):
            self._warn("La carpeta de destino no puede estar dentro de la de origen.")
            return
        self.qs.setValue("portrait/dir", base)
        dlg = QProgressDialog(f"Copiando {RM.count(n, 'archivo')} a\n{dest}", "Cancelar", 0, n, self)
        dlg.setWindowTitle("Importar fotos")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        th = _ImportThread(src, dest)
        self._thread = th
        th.progress.connect(lambda a, b: dlg.setValue(a))
        dlg.canceled.connect(th.cancel)
        th.finished.connect(lambda: self._import_done(th, dlg, dest))
        th.start()

    def _import_done(self, th: _ImportThread, dlg: QProgressDialog, dest: str) -> None:
        self._thread = None
        dlg.close()
        rep = th.report
        if th.error or rep is None:
            self._warn(f"No se pudo importar:\n{th.error}")
            return
        if self.doc is not None and (rep["copied"] or rep["skipped"]) and os.path.isdir(dest):
            RM.link_session(self.doc, dest, origin="import")
            self._changed("Importar fotos")
        msg = f"Copiadas: {rep['copied']}  ·  ya estaban: {rep['skipped']}"
        if rep["renamed"]:
            msg += f"  ·  con otro nombre: {rep['renamed']}"
        if rep["errors"]:
            msg += f"\n\n{len(rep['errors'])} con error:\n" + "\n".join(rep["errors"][:8])
        msg += "\n\nLos originales no se han tocado."
        self._refresh_stats()
        self.show_section("photos")
        self._info(msg)

    def open_in_events(self) -> None:
        s = self._cur_session()
        if s is None:
            return
        if not os.path.isdir(s["folder"]):
            self._warn(f"No se encuentra la carpeta:\n{s['folder']}")
            return
        if self.host is None or not hasattr(self.host, "open_session_file"):
            return
        self.save_now()
        self.host.open_session_file(PS.open_target(s))

    def open_photo(self, env: str) -> None:
        """Abre la foto elegida (o la primera) en STUDIO o EDITS: la misma vista de siempre, con su carpeta."""
        s = self._cur_session()
        if s is None:
            return
        import engine as E
        try:
            photos = E.list_photos(s["folder"])
        except OSError:
            photos = []
        if not photos:
            self._warn(f"No hay fotos en:\n{s['folder']}")
            return
        if self.host is None or not hasattr(self.host, "open_from_flow"):
            return
        self.save_now()
        it = self.ph_grid.currentItem()                       # la elegida en la rejilla; si no, la primera
        path = it.data(Qt.UserRole + 1) if it else ""
        first = path if path and os.path.isfile(path) else photos[0] if isinstance(photos[0], str) else getattr(photos[0], "path", str(photos[0]))
        self.host.open_from_flow(env, first if os.path.isabs(first) else os.path.join(s["folder"], first))

    def reveal_session(self) -> None:
        s = self._cur_session()
        if s and os.path.isdir(s["folder"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(s["folder"]))

    def unlink_session(self) -> None:
        s = self._cur_session()
        if s is None:
            return
        if self._confirm(f"¿Quitar «{s['label']}» de la sesión? Las fotos y lo editado siguen en su carpeta:\n"
                         f"{PS.short(s['folder'])}" + ("" if os.path.isdir(s["folder"]) else "\n\nSi solo la has movido de sitio, di que no "
                                             "y usa «Decir dónde está…».")) and RM.unlink_session(self.doc, s["id"]):
            self._changed("Quitar fotos")
            self._refresh_stats()

    # ------------------------------------------------------------------ selección
    def _selection_page(self) -> QWidget:
        page = VK.Page("Selección", "La misma valoración que en STUDIO. Teclas: 0–5 estrellas, P elegida, X rechazada, U sin marca, C cliente.")
        page.sub.setToolTip("Las estrellas, la marca, el color y «elegida por el cliente» son los de STUDIO, y los ven también Flow y Lightroom. "
                            "Las recomendaciones solo proponen: nada cambia hasta que valoras, y Ctrl+Z lo deshace.")
        card = page.card(stretch=1)
        page.fill()
        v = card.lay
        top = UI.FlowLayout()              # a 1366 px no caben en una línea
        self.s_sess = QComboBox()
        self.s_sess.setMinimumWidth(220)
        self.s_sess.activated.connect(lambda _: self._sel_reload())
        top.addWidget(self.s_sess)
        self.s_filter = QComboBox()
        for k, t in SEL.FILTERS.items():
            self.s_filter.addItem(t, k)
        self.s_filter.activated.connect(lambda _: self._sel_fill())
        top.addWidget(self.s_filter)
        for text, icon, fn, tip in (
                ("Leer expresiones", "eye", self.read_expressions,
                 "Sonrisa, boca a medias, mirada fuera y ojos, con IA en tu equipo"),
                ("Aceptar sugerencias…", "check", self.accept_suggestions,
                 "Marca como elegidas las sugeridas que aún no has valorado"),
                ("Comparar", "layers", self.compare, "Elige de 2 a 4 fotos"),
                ("Abrir en STUDIO", "studio", lambda: self._sel_open("studio"), ""),
                ("Retocar en EDITS", "edits", lambda: self._sel_open("edits"), "")):
            b = _btn(text, "ghost", icon, tip)
            b.clicked.connect(fn)
            top.addWidget(b)
        sel_top = [top.itemAt(i).widget() for i in range(2, 7)]
        v.addLayout(top)
        self.s_count = _label("", "muted")
        v.addWidget(self.s_count)
        split = QSplitter(Qt.Horizontal)
        self.s_grid = PhotoGrid(165)
        self.s_grid.setMinimumHeight(LIST_MIN)
        self.s_grid.currentRowChanged.connect(lambda _: self._sel_detail())
        self.s_grid.itemSelectionChanged.connect(self._sel_detail)
        split.addWidget(self.s_grid)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(12, 0, 0, 0)
        self.s_img = FitLabel(240, 170)
        self.s_img.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        rv.addWidget(self.s_img, 1)
        self.s_name = _label("", "blockTitle")
        rv.addWidget(self.s_name)
        stars = UI.FlowLayout()
        for n in range(6):
            b = _btn("☆" if n == 0 else "★" * n, "ghost", tip="Sin estrellas" if n == 0 else RM.count(n, "estrella"))
            b.clicked.connect(lambda _=False, n=n: self.apply_marks(None, rating=n))
            stars.addWidget(b)
        rv.addLayout(stars)
        flags = UI.FlowLayout()
        for text, kw in (("⚑ Elegida", {"flag": 1}), ("✕ Rechazada", {"flag": -1}), ("Sin marca", {"flag": 0})):
            b = _btn(text, "ghost")
            b.clicked.connect(lambda _=False, kw=kw: self.apply_marks(None, **kw))
            flags.addWidget(b)
        self.s_label = QComboBox()
        for k, t in RT.LABELS.items():
            self.s_label.addItem(t, k)
        self.s_label.activated.connect(lambda _: self.apply_marks(None, label=self.s_label.currentData()))
        flags.addWidget(self.s_label)
        self.s_client = QCheckBox("Elegida por el cliente")
        self.s_client.clicked.connect(lambda on: self.apply_marks(None, client=on))
        flags.addWidget(self.s_client)
        rv.addLayout(flags)
        VK.needs(self.s_grid, stars, flags, *sel_top[3:], when=lambda: bool(self.s_grid.selectedItems()),
                 tip="Elige antes una foto")
        VK.needs(self.s_grid, *sel_top[:3], when=lambda: bool(self._rows), tip="Enlaza o importa antes las fotos en «Fotos»")
        self.s_rec = _label("", "")
        self.s_rec.setTextFormat(Qt.RichText)
        self.s_rec.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        rv.addWidget(self.s_rec)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.setMinimumHeight(470)                            # la foto, sus botones y el motivo: nada se pisa
        self.s_split = split
        v.addWidget(split, 1)
        self.s_ask = card.add(Ask("portrait"), 1)
        for key, kw in ([(str(n), {"rating": n}) for n in range(6)] +
                        [("P", {"flag": 1}), ("X", {"flag": -1}), ("U", {"flag": 0})]):
            QShortcut(QKeySequence(key), self.s_grid, lambda kw=kw: self.apply_marks(None, **kw),
                      context=Qt.WidgetShortcut)
        QShortcut(QKeySequence("C"), self.s_grid, self._toggle_client, context=Qt.WidgetShortcut)
        return page

    def _sel_session(self) -> dict | None:
        sid = self.s_sess.currentData()
        return next((s for s in self.doc["sessions"] if s["id"] == sid), None) if (self.doc and sid) else None

    def _sel_sessions(self) -> None:
        """Rellena el selector de sesiones y recarga si cambió la que se ve."""
        cur = self.s_sess.currentData()
        self.s_sess.blockSignals(True)
        self.s_sess.clear()
        for s in (self.doc["sessions"] if self.doc else []):
            self.s_sess.addItem(s["label"], s["id"])
        i = self.s_sess.findData(cur)
        self.s_sess.setCurrentIndex(i if i >= 0 else 0)
        self.s_sess.blockSignals(False)
        if self.frame.current() == "selection" or not self.doc:
            self._sel_reload()

    def _sel_reload(self) -> None:
        s = self._sel_session()
        if s is None or not os.path.isdir(s["folder"]):
            self._rows, self._recs = [], {}
        else:
            self._rows = SEL.photo_rows(s)
            self._recs = SEL.recommend(self._rows)
        if (s or {}).get("id") != self._sel_id:      # volver a la página no olvida lo que se puede deshacer
            self._mark_undo.clear()
            self._sel_id = (s or {}).get("id")
        self._sel_fill()

    def _sel_fill(self) -> None:
        key = self.s_filter.currentData() or "all"
        cur = {it.data(Qt.UserRole) for it in self.s_grid.selectedItems()}
        self.s_grid.blockSignals(True)          # el detalle, una vez al final: con 2000 elegidas tardaba un minuto
        self.s_grid.clearSelection()
        self.s_grid.clear()
        for r in self._rows:
            rec = self._recs[r["name"]]
            if not SEL.matches(r, rec, key):
                continue
            it = TH.ThumbItem(self._thumbs, r, self._item_text(r, rec))
            it.setData(Qt.UserRole, r["name"])
            self._style_item(it, r, rec)
            self.s_grid.addItem(it)
        # lo que estaba elegido, de una vez: con `setSelected` se abría la miniatura de cada una
        sel, m = QItemSelection(), self.s_grid.model()
        for i in range(self.s_grid.count() if cur else 0):
            if self.s_grid.item(i).data(Qt.UserRole) in cur:
                sel.select(m.index(i, 0), m.index(i, 0))
        self.s_grid.selectionModel().select(sel, QItemSelectionModel.ClearAndSelect)
        if self.s_grid.count() and sel.isEmpty():
            self.s_grid.setCurrentRow(0)
        self.s_grid.blockSignals(False)
        c = SEL.counts(self._rows, self._recs) if self._rows else {}
        s = self._sel_session()
        if not self.doc or not self.doc["sessions"]:
            self.s_count.setText("Enlaza o importa las fotos en «Fotos» para elegir aquí.")
        elif s is not None and not os.path.isdir(s["folder"]):
            self.s_count.setText(RM.lost_text(self.doc))
        else:
            unk = sum(1 for r in self._rows if not r["analyzed"])
            self.s_count.setText(
                f"{len(self._rows)} fotos · {c.get('pick', 0)} sugeridas · {c.get('picked', 0)} elegidas · "
                f"{c.get('rejected', 0)} rechazadas · {c.get('client', 0)} del cliente"
                + (f" · {unk} sin analizar en EVENTS" if unk else ""))
        self.s_grid.needs_sync()
        self.s_split.setVisible(self.s_grid.count() > 0)
        self.s_ask.setVisible(self.s_grid.count() == 0)
        self._ask_scope(self.s_ask, self._rows, self.s_filter, self._sel_fill)
        self._sel_detail()

    @staticmethod
    def _item_text(r: dict, rec: dict) -> str:
        tier = {"pick": " · sugerida", "weak": " · floja"}.get(rec["tier"], "")
        return f"{r['name']}\n{_marks_text(r['marks'])}{tier}"

    @staticmethod
    def _style_item(it: QListWidgetItem, r: dict, rec: dict) -> None:
        col = RT.LABEL_COLOR.get(r["marks"]["label"])
        it.setBackground(QColor(col + "55") if col else QColor(0, 0, 0, 0))
        tip = [SEL.TIERS.get(rec["tier"], "")] + rec["why"] + rec["issues"]
        it.setToolTip("\n".join(t for t in tip if t))
        it.setData(FADED, r["marks"]["flag"] == -1)

    def _sel_rows(self) -> list[dict]:
        names = {it.data(Qt.UserRole) for it in self.s_grid.selectedItems()}
        if not names and self.s_grid.currentItem():
            names = {self.s_grid.currentItem().data(Qt.UserRole)}
        return [r for r in self._rows if r["name"] in names]

    def _sel_detail(self) -> None:
        rows = self._sel_rows()
        r = rows[0] if rows else None
        loading, self._loading = self._loading, True
        try:
            if r is None:
                self.s_img.setPixmap(QPixmap())
                self.s_name.setText("")
                self.s_rec.setText("")
                return
            self.s_img.setPixmap(_pixmap(r, 1400))
            self.s_name.setText(r["name"] + (f"  (+{len(rows) - 1} más)" if len(rows) > 1 else "")
                                + "   " + _marks_text(r["marks"]))
            self.s_label.setCurrentIndex(max(0, self.s_label.findData(r["marks"]["label"])))
            self.s_client.setChecked(r["marks"]["client"])
            self.s_rec.setText(_rec_html(self._recs[r["name"]], r))
        finally:
            self._loading = loading

    def apply_marks(self, rows: list[dict] | None = None, **marks) -> int:
        """Valora las fotos elegidas (o las dadas). Se escribe al momento en Studio y se puede deshacer."""
        if self._loading:
            return 0
        rows = self._sel_rows() if rows is None else rows
        if not rows:
            return 0
        self._mark_undo.append(SEL.set_marks(rows, **marks))
        self._after_marks(rows)
        return len(rows)

    def _toggle_client(self) -> None:
        rows = self._sel_rows()
        if rows:
            self.apply_marks(rows, client=not rows[0]["marks"]["client"])

    def _after_marks(self, rows: list[dict]) -> None:
        by = {r["name"]: r for r in rows}
        key = self.s_filter.currentData() or "all"
        for i in range(self.s_grid.count()):
            it = self.s_grid.item(i)
            r = by.get(it.data(Qt.UserRole))
            if r is not None:
                it.setText(self._item_text(r, self._recs[r["name"]]))
                self._style_item(it, r, self._recs[r["name"]])
        if key != "all" and any(not SEL.matches(r, self._recs[r["name"]], key) for r in rows):
            self._sel_fill()
        else:
            self._sel_detail()
        self._picked = sum(SEL.picked_count(s["folder"]) for s in self.doc["sessions"]) if self.doc else 0
        self._refresh_dashboard()
        self.saved_lbl.setText("Valoración guardada en Studio")
        self._refresh_actions()

    def undo_marks(self) -> None:
        if not self._mark_undo:
            return
        SEL.undo(self._mark_undo.pop(), self._rows)
        self._after_marks(self._rows)
        self.saved_lbl.setText("Valoración deshecha")

    def accept_suggestions(self) -> int:
        todo = [r for r in self._rows if self._recs.get(r["name"], {}).get("tier") == "pick"
                and not r["marks"]["flag"] and not r["marks"]["rating"]]
        if not todo:
            self._info("No hay sugerencias pendientes: las sugeridas ya tienen tu valoración.")
            return 0
        if not self._confirm(f"¿Marcar como elegidas (⚑) las {len(todo)} fotos sugeridas que aún no has valorado? "
                             "No se mueve ni se borra nada y se deshace con Ctrl+Z."):
            return 0
        self._mark_undo.append(SEL.accept_suggestions(self._rows, self._recs))
        self._after_marks(todo)
        return len(todo)

    def compare(self) -> None:
        rows = self._sel_rows()
        if not 2 <= len(rows) <= 4:
            self._info("Elige de 2 a 4 fotos (Ctrl+clic) para compararlas.")
            return
        CompareDialog(self, rows).exec()
        self._sel_fill()

    def _sel_open(self, env: str) -> None:
        rows = self._sel_rows()
        if rows and self.host is not None and hasattr(self.host, "open_from_flow"):
            self.save_now()
            self.host.open_from_flow(env, rows[0]["path"])

    def read_expressions(self) -> None:
        s = self._sel_session()
        if s is None or not self._rows or self._expr_thread is not None:
            return
        if not RM.ai_allowed(self.doc):
            self._warn("Sesión sensible sin consentimiento para IA: la expresión no se lee. Se puede anotar el "
                       "consentimiento en «Privacidad».")
            return
        dlg = QProgressDialog("Leyendo la expresión de las caras (IA local, nada sale del equipo)…", "Cancelar", 0,
                              len(self._rows), self)
        dlg.setWindowTitle(TITLE)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        th = _ExprThread(self.cfg, s["folder"], self._rows)
        self._expr_thread = th
        th.progress.connect(lambda a, b: dlg.setValue(a))
        dlg.canceled.connect(th.cancel)
        th.finished.connect(lambda: self._expr_done(th, dlg))
        th.start()

    def _expr_done(self, th, dlg) -> None:
        self._expr_thread = None
        dlg.close()
        if th.error:
            self._warn(f"No se pudo leer la expresión:\n{th.error}")
            return
        rep = th.report or {}
        if self.doc is not None and rep.get("done"):
            RM.log(self.doc, "ai", f"Expresión leída con IA local en {RM.count(rep['done'], 'foto')}")
            self._changed("Leer expresiones")
            self._refresh_privacy()
        self._recs = SEL.recommend(self._rows)
        self._sel_fill()
        if rep.get("skipped"):
            self._info(f"{RM.count(rep['skipped'], 'foto')} RAW sin vista previa: analiza la sesión en EVENTS para poder leer la "
                       "expresión.")

    # ------------------------------------------------------------------ retoque
    def _retouch_page(self) -> QWidget:
        page = VK.Page("Retoque", "Capas de EDITS con tres intensidades: después se ajustan allí. El original no se toca y Ctrl+Z lo deshace.")
        page.sub.setToolTip("No cambia la forma de la cara, la edad ni el color de ojos o labios, y la piel conserva su textura.")
        b_apply = page.primary("  Aplicar el retoque", "check", "A las fotos de la lista elegidas, o a todas las de "
                                                                "la lista")
        b_apply.clicked.connect(lambda: self.apply_retouch())
        self.r_apply = b_apply
        card = page.card(stretch=1)
        page.fill()
        v = card.lay
        top = QHBoxLayout()
        self.r_sess = QComboBox()
        self.r_sess.setMinimumWidth(220)
        self.r_sess.activated.connect(lambda _: self._ret_reload())
        top.addWidget(self.r_sess)
        self.r_scope = QComboBox()
        for k, t in (("picked", "Las elegidas (⚑)"), ("stars3", "3 estrellas o más"), ("client", "Las del cliente"),
                     ("all", "Todas")):
            self.r_scope.addItem(t, k)
        self.r_scope.activated.connect(lambda _: self._ret_fill())
        top.addWidget(self.r_scope)
        top.addStretch(1)
        v.addLayout(top)
        lv = QHBoxLayout()
        self.r_levels = {}
        for k, x in RTC.LEVELS.items():
            b = UI.chip(x["name"], tip=x["about"])         # el elegido se ve; como botón normal no se distinguía
            b.clicked.connect(lambda _=False, k=k: self._set_level(k))
            self.r_levels[k] = b
            lv.addWidget(b)
        self.r_about = _label("", "muted")
        lv.addWidget(self.r_about, 1)
        v.addLayout(lv)
        opts = UI.FlowLayout()
        self.r_blem = QCheckBox("Quitar granos y rojeces (repásalo en EDITS: lo que sea de la persona, se devuelve)")
        opts.addWidget(self.r_blem)
        self.r_deliver = QCheckBox("Entregar desde EVENTS la versión retocada")
        self.r_deliver.setChecked(True)
        self.r_deliver.setToolTip("Al exportar en EVENTS, las aprobadas con este retoque salen de EDITS")
        opts.addWidget(self.r_deliver)
        v.addLayout(opts)
        self.r_count = _label("", "muted")
        v.addWidget(self.r_count)
        split = QSplitter(Qt.Horizontal)
        self.r_list = PhotoGrid(150, 230)
        self.r_list.setMinimumHeight(LIST_MIN)
        self.r_list.currentRowChanged.connect(lambda _: self._ret_show())
        split.addWidget(self.r_list)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(12, 0, 0, 0)
        self.r_look = Look("Antes", "Después")
        self.r_before, self.r_after = self.r_look.before, self.r_look.after
        rv.addWidget(self.r_look, 1)
        self.r_note = _label("", "muted")
        rv.addWidget(self.r_note)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        self.r_split = split
        v.addWidget(split, 1)
        self.r_ask = card.add(Ask("portrait"), 1)
        row = _buttons(
            ("Ver antes / después", "ghost", "eye", self.preview_retouch, "De la foto elegida, sin guardar nada"),
            ("Quitar el retoque de Portrait", "ghost", "trash", self.remove_retouch,
             "Solo sus capas: lo hecho a mano en EDITS se queda"),
            ("Ajustar en EDITS", "ghost", "edits", lambda: self._ret_open("edits"), ""))
        v.addLayout(row)
        VK.needs(self.r_list, b_apply, row, when=lambda: self.r_list.count() > 0, tip=NO_PHOTOS)
        self._set_level("natural", quiet=True)
        return page

    def _level(self) -> str:
        return next((k for k, b in self.r_levels.items() if b.isChecked()), "natural")

    def _set_level(self, level: str, quiet: bool = False) -> None:
        for k, b in self.r_levels.items():
            b.setChecked(k == level)
        self.r_about.setText(RTC.LEVELS[level]["about"])
        self.r_blem.setChecked(RTC.LEVELS[level]["blemishes"])
        if not quiet:
            self._ret_show()

    def _ret_show(self) -> None:
        """La foto elegida, en grande, hasta que se pide el antes y el después."""
        r = self._ret_current()
        self.r_look.one(_pixmap(r, 1400) if r else QPixmap(), r["name"] if r else "")
        self.r_note.setText("Pulsa «Ver antes / después» para ver cómo quedaría." if r else "")

    def _ret_sessions(self) -> None:
        cur = self.r_sess.currentData()
        self.r_sess.blockSignals(True)
        self.r_sess.clear()
        for s in (self.doc["sessions"] if self.doc else []):
            self.r_sess.addItem(s["label"], s["id"])
        i = self.r_sess.findData(cur)
        self.r_sess.setCurrentIndex(i if i >= 0 else 0)
        self.r_sess.blockSignals(False)
        if self.doc:   # el nivel de partida es el del tipo de retrato
            prof = self.profiles.get(self.doc["type"])
            if prof and not cur:
                self._set_level(prof["retouch"], quiet=True)
        if self.frame.current() == "retouch" or not self.doc:
            self._ret_reload()

    def _ret_session(self) -> dict | None:
        sid = self.r_sess.currentData()
        return next((s for s in self.doc["sessions"] if s["id"] == sid), None) if (self.doc and sid) else None

    def _ret_reload(self) -> None:
        s = self._ret_session()
        self._ret_rows = SEL.photo_rows(s) if s is not None and os.path.isdir(s["folder"]) else []
        for r in self._ret_rows:
            r["level"] = RTC.photo_level(r["path"])
        self._count_edits()
        self._ret_fill()

    def _ret_fill(self) -> None:
        key = self.r_scope.currentData() or "picked"
        m = lambda r: {"picked": r["marks"]["flag"] == 1, "stars3": r["marks"]["rating"] >= 3,  # noqa: E731
                       "client": r["marks"]["client"], "all": r["marks"]["flag"] != -1}[key]
        self.r_list.clear()
        shown = [r for r in self._ret_rows if m(r)]
        for r in shown:
            lv = RTC.LEVELS.get(r["level"], {}).get("name", "sin retoque")
            it = TH.ThumbItem(self._thumbs, r, f"{r['name']}\n{lv}")
            it.setData(Qt.UserRole, r["name"])
            self.r_list.addItem(it)
        self.r_list.needs_sync()
        if shown:
            self.r_list.setCurrentRow(0, QItemSelectionModel.NoUpdate)     # la que se ve, sin elegirla
        self.r_split.setVisible(bool(shown))
        self.r_ask.setVisible(not shown)
        self._ask_scope(self.r_ask, self._ret_rows, self.r_scope, self._ret_fill)
        done = sum(1 for r in shown if r["level"])
        self.r_count.setText(f"{RM.count(len(shown), 'foto')} · {done} con retoque de Portrait" if shown else
                             self._no_photos())

    def _no_photos(self) -> str:
        return (RM.lost_text(self.doc) if self.doc else "") or "No hay fotos aquí: elígelas en «Selección» o cambia el filtro."

    def _ret_targets(self) -> list[dict]:
        names = {it.data(Qt.UserRole) for it in self.r_list.selectedItems()}
        if not names:         # ninguna elegida: todas las de la lista
            names = {self.r_list.item(i).data(Qt.UserRole) for i in range(self.r_list.count())}
        return [r for r in self._ret_rows if r["name"] in names]

    @staticmethod
    def _scope_text(rows: list[dict]) -> str:
        """A cuántas va, dicho para que no haya sorpresas: con una elegida, solo a esa."""
        return f"la foto {rows[0]['name']} (si no eliges ninguna, a todas)" if len(rows) == 1 else f"{len(rows)} fotos"

    def _ret_current(self) -> dict | None:
        it = self.r_list.currentItem()
        return next((r for r in self._ret_rows if it and r["name"] == it.data(Qt.UserRole)), None)

    def _ai_ok(self) -> bool:
        if self._job is not None:         # antes de preguntar nada
            self._info("Aún se está trabajando con lo anterior: espera a que termine.")
            return False
        if RM.ai_allowed(self.doc):
            return True
        self._warn("Sesión sensible sin consentimiento para IA: el retoque automático (que localiza la cara con "
                   "IA local) no se usa. Se puede anotar el consentimiento en «Privacidad» o retocar a mano en EDITS.")
        return False

    def apply_retouch(self, wait: bool = False) -> int:
        rows = self._ret_targets()
        if not rows or self._ret_thread is not None or not self._ai_ok():
            return 0
        level = self._level()
        if not self._confirm(f"¿Aplicar el retoque {RTC.LEVELS[level]['name']} a {self._scope_text(rows)}? Va en capas de "
                             "EDITS (el original no se toca) y se deshace con Ctrl+Z."):
            return 0
        th = _RetouchThread([r["path"] for r in rows], level, self.r_blem.isChecked(), self.r_deliver.isChecked())
        self._ret_thread = th
        dlg = None
        if not wait:
            dlg = QProgressDialog(f"Retocando {RM.count(len(rows), 'foto')}…", "Cancelar", 0, len(rows), self)
            dlg.setWindowTitle(TITLE)
            dlg.setWindowModality(Qt.WindowModal)
            dlg.setMinimumDuration(300)
            th.progress.connect(lambda a, b: dlg.setValue(a))
            dlg.canceled.connect(th.cancel)
            th.finished.connect(lambda: self._ret_done(th, dlg))
            th.start()
            return len(rows)
        th.run()   # selftest y pruebas: en este hilo
        self._ret_done(th, None)
        return len(th.entries)

    def _ret_done(self, th, dlg) -> None:
        self._ret_thread = None
        if dlg is not None:
            dlg.close()
        if th.entries:
            self._ret_undo.append(th.entries)
            RM.log(self.doc, "retouch", f"Retoque {RTC.LEVELS[th.level]['name']} en {RM.count(len(th.entries), 'foto')}")
            self._changed("Retoque")
            self._refresh_privacy()
        self._ret_reload()
        self._refresh_actions()
        if th.errors:
            self._warn(f"Sin retocar por un error: {RM.count(len(th.errors), 'foto')}:\n" +
                       "\n".join(f"{os.path.basename(p)}: {e}" for p, e in th.errors[:6]))

    def remove_retouch(self) -> int:
        rows = [r for r in self._ret_targets() if r["level"]]
        if not rows:
            self._info("Ninguna de estas fotos tiene retoque de Portrait.")
            return 0
        if not self._confirm(f"¿Quitar el retoque de Portrait de {self._scope_text(rows)}? Lo hecho a mano en EDITS se "
                             "queda; Ctrl+Z lo vuelve a poner."):
            return 0
        entries = [e for e in (RTC.remove_photo(r["path"]) for r in rows) if e]
        if entries:
            self._ret_undo.append(entries)
        self._ret_reload()
        self._refresh_actions()
        return len(entries)

    def undo_retouch(self) -> None:
        if self._ret_undo:
            RTC.undo(self._ret_undo.pop())
            self._ret_reload()
            self._refresh_actions()
            self.saved_lbl.setText("Retoque deshecho")

    def preview_retouch(self) -> None:
        r = self._ret_current()
        if r is None or self._prev_thread is not None or not self._ai_ok():
            return
        self.r_note.setText("Calculando el antes y el después…")
        th = _PreviewThread(r["path"], self._level(), self.r_blem.isChecked(), self.cfg)
        self._prev_thread = th
        th.finished.connect(lambda: self._preview_done(th))
        th.start()

    def _preview_done(self, th) -> None:
        self._prev_thread = None
        if th.error or th.result is None:
            self.r_note.setText(f"No se pudo calcular: {th.error}")
            return
        before, after = th.result
        self.r_look.both(_array_pixmap(before, 1400), _array_pixmap(after, 1400))
        kept = RTC.texture_kept(before, after)
        self.r_note.setText(f"{RTC.LEVELS[th.level]['name']} · textura de la imagen conservada: {round(kept * 100)} %"
                            " (vista previa, sin guardar)")

    def _ret_open(self, env: str) -> None:
        r = self._ret_current()
        if r and self.host is not None and hasattr(self.host, "open_from_flow"):
            self.save_now()
            self.host.open_from_flow(env, r["path"])

    # ------------------------------------------------------------------ luz, color y fondo
    AMOUNTS = (("Suave", 30), ("Media", 50), ("Fuerte", 75))
    SHADOWS = (("Sin sombra", 0), ("Sombra suave", 35), ("Sombra marcada", 65))

    def _light_page(self) -> QWidget:
        page = VK.Page("Luz, color y fondo", "Lee la luz, iguala la piel de la sesión y pon fondos de estudio. El original no se toca y Ctrl+Z lo deshace.")
        page.sub.setToolTip("Lo que se corrige va en capas de EDITS o en el balance de STUDIO. «Ajuste fotográfico» trabaja con la luz que hay; "
                            "«Simulación» añade luz o fondo que no estaban.")
        b = page.primary("  Leer la luz", "sun", "De la foto elegida: patrón, relación, reflejos en los ojos")
        b.clicked.connect(lambda: self.read_light())
        b_read = b
        top, info = page.row("", "", stretches=(7, 2))
        page.fill()
        page._cards.setStretch(0, 1)
        h = QHBoxLayout()
        self.l_sess = QComboBox()
        self.l_sess.setMinimumWidth(220)
        self.l_sess.activated.connect(lambda _: self._light_reload())
        h.addWidget(self.l_sess)
        self.l_scope = QComboBox()
        for k, t in (("picked", "Las elegidas (⚑)"), ("stars3", "3 estrellas o más"), ("client", "Las del cliente"),
                     ("all", "Todas")):
            self.l_scope.addItem(t, k)
        self.l_scope.activated.connect(lambda _: self._light_fill())
        h.addWidget(self.l_scope)
        h.addStretch(1)
        top.add(h)
        self.l_count = top.add(VK.note("", "muted"))
        self.l_list = PhotoGrid(150, 230)
        self.l_list.setMinimumHeight(LIST_MIN - 20)
        self.l_list.currentRowChanged.connect(lambda _: self._light_current_changed())
        self.l_look = Look("Antes", "Después")
        self.l_before, self.l_after = self.l_look.before, self.l_look.after
        split = self.l_split = QSplitter(Qt.Horizontal)
        split.addWidget(self.l_list)
        split.addWidget(self.l_look)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        top.add(split, 1)
        self.l_ask = top.add(Ask("portrait"), 1)
        self.l_note = top.add(VK.note("", "muted"))
        self.l_report = _label("", "")
        self.l_report.setTextFormat(Qt.RichText)
        self.l_report.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        info.add(_label("LECTURA DE LA LUZ", "blockTitle"))
        info.add(self.l_report)
        info.add(_label("ESQUEMA PLANIFICADO", "blockTitle"))
        self.l_diagram = info.add(SchemeDiagram(), 1)

        lc, cc, bc = page.row("Luz", "Color de piel", "Fondo")
        self.l_amount = QComboBox()
        for t, v in self.AMOUNTS:
            self.l_amount.addItem(t, v)
        self.l_amount.setCurrentIndex(1)
        lc.add(self.l_amount)
        r1 = lc.add(_buttons(("Probar relleno", "ghost", "eye", lambda: self.preview_light("fill"), "Sin guardar nada"),
                        ("Rellenar sombras", "ghost", "sun", lambda: self.apply_light("fill"),
                         "Ajuste fotográfico: levanta la sombra desde su lado")))
        r2 = lc.add(_buttons(("Probar recorte", "ghost", "eye", lambda: self.preview_light("rim"), "Sin guardar nada"),
                        ("Luz de recorte", "ghost", "wand", lambda: self.apply_light("rim"),
                         "Simulación: un foco estrecho detrás del lado en sombra")))
        self.c_report = cc.add(VK.note("Mide la piel de la foto elegida.", "muted"))
        r3 = cc.add(_buttons(("Medir la piel", "ghost", "eye", self.read_skin, "")))
        r4 = cc.add(_buttons(("Corregir la dominante", "ghost", "check", self.correct_skin,
                         "Solo las que se salen del tono habitual de la piel; con temperatura y matiz de STUDIO")))
        self.c_light = QCheckBox("Igualar también la luz (exposición)")
        self.c_light.setChecked(True)
        cc.add(self.c_light)
        r5 = cc.add(_buttons(("Igualar a esta foto", "ghost", "layers", self.match_skin,
                         "La piel de las fotos de la lista, como la de la foto elegida")))
        self.b_preset = QComboBox()
        for k, (name, _kind, _p) in BD.PRESETS.items():
            self.b_preset.addItem(name, k)
        bc.add(self.b_preset)
        self.b_shadow = QComboBox()
        for t, v in self.SHADOWS:
            self.b_shadow.addItem(t, v)
        self.b_shadow.setCurrentIndex(1)
        bc.add(self.b_shadow)
        r6 = bc.add(_buttons(("Probar", "ghost", "eye", lambda: self.preview_light("backdrop"), "Sin guardar nada"),
                        ("Poner el fondo", "ghost", "image", lambda: self.apply_light("backdrop"),
                         "Simulación: sustituye el fondo, con sombra de contacto")))
        r7 = page.add(_buttons(
            ("Quitar luz y fondo de Portrait", "ghost", "trash", self.remove_light,
             "Solo sus capas: lo demás de EDITS se queda"),
            ("Ajustar en EDITS", "ghost", "edits", lambda: self._light_open("edits"), ""),
            ("Revelar en STUDIO", "ghost", "studio", lambda: self._light_open("studio"), "")))
        self.l_cards = (info, lc, cc, bc)                      # sin foto no hay nada que ajustar: no se enseñan
        self.l_rows7 = [r7.itemAt(i).widget() for i in range(r7.count())]
        VK.needs(self.l_list, b_read, r1, r2, r3, r4, r5, r6, r7, when=lambda: self.l_list.count() > 0, tip=NO_PHOTOS)
        return page

    def _backdrop(self) -> dict:
        name, kind, p = BD.PRESETS[self.b_preset.currentData() or "gris_estudio"]
        return dict(BD.params(kind, p), kind=kind, shadow=float(self.b_shadow.currentData() or 0), match=25.0)

    def _light_sessions(self) -> None:
        cur = self.l_sess.currentData()
        self.l_sess.blockSignals(True)
        self.l_sess.clear()
        for s in (self.doc["sessions"] if self.doc else []):
            self.l_sess.addItem(s["label"], s["id"])
        i = self.l_sess.findData(cur)
        self.l_sess.setCurrentIndex(i if i >= 0 else 0)
        self.l_sess.blockSignals(False)
        self.l_diagram.set_lights(self.doc["lighting"]["lights"] if self.doc else [])
        if self.frame.current() == "light" or not self.doc:
            self._light_reload()

    def _light_session(self) -> dict | None:
        sid = self.l_sess.currentData()
        return next((s for s in self.doc["sessions"] if s["id"] == sid), None) if (self.doc and sid) else None

    def _light_reload(self) -> None:
        s = self._light_session()
        self._l_rows = SEL.photo_rows(s) if s is not None and os.path.isdir(s["folder"]) else []
        for r in self._l_rows:
            r["light"] = LT.photo_marks(r["path"])
        self._count_edits()
        self._light_fill()

    def _light_fill(self) -> None:
        key = self.l_scope.currentData() or "picked"
        m = lambda r: {"picked": r["marks"]["flag"] == 1, "stars3": r["marks"]["rating"] >= 3,  # noqa: E731
                       "client": r["marks"]["client"], "all": r["marks"]["flag"] != -1}[key]
        self.l_list.clear()
        shown = [r for r in self._l_rows if m(r)]
        for r in shown:
            tags = ", ".join(LT.LIGHT_MARKS[k].lower() for k in sorted(r["light"])) or "sin cambios"
            it = TH.ThumbItem(self._thumbs, r, f"{r['name']}\n{tags}")
            it.setData(Qt.UserRole, r["name"])
            self.l_list.addItem(it)
        if shown:
            self.l_list.setCurrentRow(0, QItemSelectionModel.NoUpdate)
        self.l_list.needs_sync()
        for w in (self.l_split, self.l_note, *self.l_cards, *self.l_rows7):
            w.setVisible(bool(shown))
        self.l_ask.setVisible(not shown)
        self._ask_scope(self.l_ask, self._l_rows, self.l_scope, self._light_fill)
        self.l_count.setText(f"{RM.count(len(shown), 'foto')} · {sum(1 for r in shown if r['light'])} con luz o fondo de "
                             "Portrait" if shown else self._no_photos())

    def _light_targets(self) -> list[dict]:
        names = {it.data(Qt.UserRole) for it in self.l_list.selectedItems()}
        if not names:
            names = {self.l_list.item(i).data(Qt.UserRole) for i in range(self.l_list.count())}
        return [r for r in self._l_rows if r["name"] in names]

    def _light_current(self) -> dict | None:
        it = self.l_list.currentItem()
        return next((r for r in self._l_rows if it and r["name"] == it.data(Qt.UserRole)), None)

    def _light_current_changed(self) -> None:
        self._light_res = None
        self.l_report.setText(f"<span style='color:{theme.MUTED}'>Pulsa «Leer la luz» para saber cómo está iluminada esta foto.</span>")
        r = self._light_current()
        self.l_look.one(_pixmap(r, 1400) if r else QPixmap(), r["name"] if r else "")

    def _run(self, fn, tag: str, n: int, done, wait: bool, label: str = "") -> bool:
        """Lanza `fn` en un hilo (con barra si son varias fotos); con `wait`, aquí mismo (pruebas y selftest)."""
        if self._job is not None:
            self._info("Aún se está trabajando con lo anterior: espera a que termine.")
            return False
        th = _Job(fn, tag, self.cfg)
        self._job = th
        dlg = None
        if wait:
            th.run()
            self._job = None
            done(th)
            return True
        if n > 1:
            dlg = QProgressDialog(label or "Trabajando…", "Cancelar", 0, n, self)
            dlg.setWindowTitle(TITLE)
            dlg.setWindowModality(Qt.WindowModal)
            dlg.setMinimumDuration(300)
            th.progress.connect(lambda a, b: dlg.setValue(a))
            dlg.canceled.connect(th.cancel)
        else:
            self.l_note.setText(label or "Trabajando…")

        def fin():
            self._job = None
            if dlg is not None:
                dlg.close()
            done(th)
        th.finished.connect(fin)
        th.start()
        return True

    def read_light(self, wait: bool = False) -> bool:
        r = self._light_current()
        if r is None or not self._ai_ok():
            return False
        return self._run(lambda pr, ca: LT.analyze_photo(r["path"]), "read", 1, self._light_read_done, wait,
                         "Leyendo la luz…")

    def _light_read_done(self, th) -> None:
        if th.error or not th.result:
            self.l_note.setText(f"No se pudo leer la luz: {th.error}")
            return
        res = self._light_res = th.result
        self.l_note.setText("")
        esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
        if not res.get("pattern"):
            self.l_report.setText("<br>".join(esc(x) for x in res.get("explain", [])))
            return
        head = f"<b>{esc(LT.PATTERNS.get(res['pattern'], res['pattern']))}</b>"
        if res.get("broad"):
            head += " · " + ("luz ancha" if res["broad"] == "broad" else "luz corta")
        head += f" · confianza {round(res['confidence'] * 100)} %"
        lines = [head] + [esc(x) for x in res["explain"]]
        cmp = LT.compare(res, self.doc["lighting"]["scheme"]) if self.doc else ""
        if cmp:
            lines.append(f"<span style='color:{theme.WARN if 'Planificado' in cmp else theme.OK}'>{esc(cmp)}</span>")
        lines.append(f"<span style='color:{theme.MUTED}'>Es una lectura de la foto: no cambia nada.</span>")
        self.l_report.setText("<br>".join(lines))
        RM.log(self.doc, "ai", f"Luz leída con IA local en {self._light_current()['name']}"
               if self._light_current() else "Luz leída con IA local")
        self._changed("Leer la luz")

    def _amount(self) -> float:
        return float(self.l_amount.currentData() or 50)

    def preview_light(self, mark: str, wait: bool = False) -> bool:
        r = self._light_current()
        if r is None or not self._ai_ok():
            return False
        amount, bd, res = self._amount(), self._backdrop(), self._light_res
        return self._run(lambda pr, ca: LT.preview(r["path"], mark, amount, bd, 900, res), "preview", 1,
                         self._light_preview_done, wait, "Calculando el antes y el después…")

    def _light_preview_done(self, th) -> None:
        import numpy as np
        if th.error or th.result is None:
            self.l_note.setText(f"No se pudo calcular: {th.error}")
            return
        before, after = th.result
        self.l_look.both(_array_pixmap(before, 1400), _array_pixmap(after, 1400))
        self.l_note.setText("En esta foto no se nota: prueba con más cantidad u otra foto." if np.array_equal(before, after)
                            else "Vista previa: no se ha guardado nada.")

    def apply_light(self, mark: str, wait: bool = False) -> int:
        rows = self._light_targets()
        if not rows or not self._ai_ok():
            return 0
        label = f"{LT.LIGHT_MARKS[mark]} ({LT.KIND_LABEL[mark].lower()})"
        if not self._confirm(f"¿{label} en {self._scope_text(rows)}? Va en una capa de EDITS (el original no se toca) "
                             "y se deshace con Ctrl+Z."):
            return 0
        amount, bd = self._amount(), self._backdrop()
        paths = [r["path"] for r in rows]
        self._run(lambda pr, ca: LT.apply_many(paths, mark, amount, bd, True, pr, ca), mark, len(paths),
                  lambda th: self._light_done(th, label, "edits"), wait, f"{label}…")
        return len(paths)

    def _light_done(self, th, label: str, store: str) -> None:
        self.l_note.setText("")
        if th.error:
            self._warn(f"No se pudo terminar: {th.error}")
            return
        entries, errors = th.result[0], th.result[1]
        if entries:
            self._light_undo.append((store, entries))
            RM.log(self.doc, "light", f"{label} en {RM.count(len(entries), 'foto')}")
            self._changed(label)
            self._refresh_privacy()
        self._light_reload()
        self._refresh_actions()
        self._refresh_dashboard()
        extra = th.result[2] if len(th.result) > 2 else 0
        if extra and store == "studio":
            self.l_note.setText(f"{RM.count(extra, 'foto')} sin cambio (piel ya correcta o sin cara).")
        if errors:
            self._warn(f"Sin cambiar por un error: {RM.count(len(errors), 'foto')}:\n" +
                       "\n".join(f"{os.path.basename(p)}: {e}" for p, e in errors[:6]))

    def remove_light(self) -> int:
        rows = [r for r in self._light_targets() if r["light"]]
        if not rows:
            self._info("Ninguna de estas fotos tiene luz o fondo de Portrait.")
            return 0
        if not self._confirm(f"¿Quitar la luz y el fondo de Portrait de {self._scope_text(rows)}? Lo demás de EDITS se "
                             "queda; Ctrl+Z lo vuelve a poner."):
            return 0
        entries = [e for e in (LT.remove_photo(r["path"]) for r in rows) if e]
        if entries:
            self._light_undo.append(("edits", entries))
        self._light_reload()
        self._refresh_actions()
        return len(entries)

    def read_skin(self, wait: bool = False) -> bool:
        r = self._light_current()
        if r is None or not self._ai_ok():
            return False
        return self._run(lambda pr, ca: SC.sample_photo(r["path"]), "skin", 1, self._skin_read_done, wait,
                         "Midiendo la piel…")

    def _skin_read_done(self, th) -> None:
        self.l_note.setText("")
        if th.error or not th.result:
            self.c_report.setText(f"No se pudo medir: {th.error}" if th.error else
                                  "No hay ninguna cara en la que medir la piel.")
            return
        info = th.result
        fix = SC.correction(info)
        txt = f"Tono {info['hue']:.0f}° (habitual {SC.SKIN_HUE[0]:.0f}–{SC.SKIN_HUE[1]:.0f}°). " + \
            SC.STATE_TEXT[info["state"]]
        if fix:
            txt += f" Propuesta: temperatura {fix['temp']:+d}, matiz {fix['tint']:+d} (ahora {info['temp']:+.0f}, " \
                   f"{info['tint']:+.0f})."
        self.c_report.setText(txt)

    def correct_skin(self, wait: bool = False) -> int:
        rows = self._light_targets()
        if not rows or not self._ai_ok():
            return 0
        if not self._confirm(f"¿Corregir la dominante de la piel en {self._scope_text(rows)}? Cambia temperatura y matiz "
                             "de STUDIO solo donde la piel se sale del tono habitual; Ctrl+Z lo deshace."):
            return 0
        paths = [r["path"] for r in rows]
        self._run(lambda pr, ca: SC.correct_many(paths, pr, ca), "skin_fix", len(paths),
                  lambda th: self._light_done(th, "Corregir la dominante de la piel", "studio"), wait,
                  "Corrigiendo la piel…")
        return len(paths)

    def match_skin(self, wait: bool = False) -> int:
        ref = self._light_current()
        rows = [r for r in self._light_targets() if ref and r["name"] != ref["name"]]
        if ref is not None and not rows:
            self._info("Hacen falta al menos dos fotos en la lista: las demás se igualan a la que elijas.")
        if ref is None or not rows or not self._ai_ok():
            return 0
        light = self.c_light.isChecked()
        if not self._confirm(f"¿Igualar la piel de {RM.count(len(rows), 'foto')} a la de {ref['name']}? Cambia temperatura, "
                             f"matiz{' y exposición' if light else ''} de STUDIO; Ctrl+Z lo deshace."):
            return 0
        paths = [r["path"] for r in rows]
        self._run(lambda pr, ca: SC.match_many(ref["path"], paths, light, pr, ca), "skin_match", len(paths),
                  lambda th: self._light_done(th, f"Igualar la piel a {ref['name']}", "studio"), wait,
                  "Igualando la piel…")
        return len(paths)

    def undo_light(self) -> None:
        if not self._light_undo:
            return
        store, entries = self._light_undo.pop()
        (SC.undo if store == "studio" else RTC.undo)(entries)
        self._light_reload()
        self._refresh_actions()
        self.saved_lbl.setText("Luz, color o fondo deshecho")

    def _light_open(self, env: str) -> None:
        r = self._light_current()
        if r and self.host is not None and hasattr(self.host, "open_from_flow"):
            self.save_now()
            self.host.open_from_flow(env, r["path"])

    # ------------------------------------------------------------------ asistente
    def _assistant_page(self) -> QWidget:
        page = VK.Page("Asistente", "Revisa las fotos y propone qué hacer en cada una. No cambia nada hasta que aceptas, y se deshace con Ctrl+Z.")
        page.sub.setToolTip("Usa lo que ya miden la selección, el retoque, la luz y la piel. Nunca mueve ni borra fotos y no usa IA generativa.")
        b = page.primary("  Revisar las fotos", "wand", "Mide las que faltan (luz, retoque y piel) y propone")
        b.clicked.connect(lambda: self.review_assistant())
        b_rev = b
        card = page.card(stretch=1)
        page.fill()
        h = QHBoxLayout()
        self.a_sess = QComboBox()
        self.a_sess.setMinimumWidth(220)
        self.a_sess.activated.connect(lambda _: self._a_reload())
        h.addWidget(self.a_sess)
        self.a_kind = QComboBox()
        self.a_kind.addItem("Todas las sugerencias", "")
        for k in AS.ORDER:
            self.a_kind.addItem(AS.KINDS[k], k)
        self.a_kind.activated.connect(lambda _: self._a_fill())
        h.addWidget(self.a_kind)
        h.addStretch(1)
        card.add(h)
        self.a_count = card.add(VK.note("", "muted"))
        self.a_list = QListWidget()
        self.a_list.setObjectName("list")
        self.a_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.a_list.setMinimumHeight(LIST_MIN - 60)
        self.a_list.setUniformItemSizes(True)
        self.a_list.setIconSize(QSize(112, 112))
        self.a_list.setSpacing(3)
        card.add(self.a_list, 1)
        self.a_ask = card.add(Ask("portrait"), 1)
        row = card.add(_buttons(
            ("Aceptar las elegidas", "ghost", "check", lambda: self.accept_assistant(),
             "Las marcadas en la lista (o todas si no hay ninguna marcada)"),
            ("No volver a sugerir", "ghost", "x", self.dismiss_assistant, "Se puede deshacer con Ctrl+Z"),
            ("Deshacer", "ghost", "undo", self.undo_assistant, "Deshace lo último que has aceptado o descartado aquí")))
        self.b_undo_a = row.itemAt(2).widget()
        VK.needs(self.a_list, row.itemAt(0).widget(), row.itemAt(1).widget(), when=lambda: self.a_list.count() > 0,
                 tip="No hay sugerencias en la lista")
        VK.needs(self.a_list, b_rev, when=lambda: bool(self._a_rows), tip="Enlaza o importa antes las fotos en «Fotos»")
        self.a_note = card.add(VK.note("", "muted"))
        return page

    def _a_sessions(self) -> None:
        cur = self.a_sess.currentData()
        self.a_sess.blockSignals(True)
        self.a_sess.clear()
        for s in (self.doc["sessions"] if self.doc else []):
            self.a_sess.addItem(s["label"], s["id"])
        i = self.a_sess.findData(cur)
        self.a_sess.setCurrentIndex(i if i >= 0 else 0)
        self.a_sess.blockSignals(False)
        if self.frame.current() == "assistant" or not self.doc:
            self._a_reload()

    def _a_session(self) -> dict | None:
        sid = self.a_sess.currentData()
        return next((s for s in self.doc["sessions"] if s["id"] == sid), None) if (self.doc and sid) else None

    def _a_level(self) -> str:
        prof = RP.get(self.cfg, self.doc["type"]) if self.doc else None
        return (prof or {}).get("retouch") or "natural"

    def _a_reload(self) -> None:
        s = self._a_session()
        self._a_rows = SEL.photo_rows(s) if s is not None and os.path.isdir(s["folder"]) else []
        if self._a_rows:
            data = AS.load(s["folder"])
            recs = SEL.recommend(self._a_rows)
            scheme = self.doc["lighting"]["scheme"] if self.doc else ""
            self._a_sugs = AS.suggestions(self._a_rows, recs, data, scheme, self._a_level())
            measured = sum(1 for r in self._a_rows if (data["photos"].get(r["name"]) or {}).get("sig")
                           == SEL._sig(r["path"]))
        else:
            self._a_sugs, measured = [], 0
        self._a_measured = measured
        self._a_fill()

    def _a_fill(self) -> None:
        kind = self.a_kind.currentData() or ""
        rows = {r["name"]: r for r in self._a_rows}
        self.a_list.clear()
        shown = [g for g in self._a_sugs if not kind or g["kind"] == kind]
        for g in shown:
            r = rows.get(g["photo"])
            it = TH.ThumbItem(self._thumbs, r, f"{g['photo']} · {g['title']}\n{g['why']}")
            it.setData(Qt.UserRole, g["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            self.a_list.addItem(it)
        self.a_list.needs_sync()
        self.a_list.setVisible(bool(shown))
        self.a_ask.setVisible(not shown)
        if self._a_rows and kind and self._a_sugs:
            self.a_ask.say("No hay sugerencias de este tipo", "", f"Ver las {len(self._a_sugs)} sugerencias", "wand",
                           lambda: (self.a_kind.setCurrentIndex(0), self._a_fill()))
        elif self._a_rows and self._a_measured < len(self._a_rows):
            self.a_ask.say("Aún no he mirado estas fotos", "Mido la luz, la piel y el retoque de cada una, en tu equipo, y te digo qué haría.",
                           "Revisar las fotos", "wand", lambda: self.review_assistant())
        elif self._a_rows:
            self.a_ask.say("Nada que proponer", "Estas fotos no piden nada más.")
        else:
            self._ask_scope(self.a_ask, [], self.a_kind, self._a_fill)
        if not self._a_rows:
            self.a_count.setText((RM.lost_text(self.doc) if self.doc else "") or "Elige una sesión con fotos.")
        else:
            self.a_count.setText(f"{RM.count(len(shown), 'sugerencia')} · {self._a_measured} de {RM.count(len(self._a_rows), 'foto medida', 'fotos medidas')}"
                                 + ("" if self._a_measured == len(self._a_rows) else
                                    " — «Revisar las fotos» mide las que faltan"))

    def _a_chosen(self) -> list[dict]:
        ids = {self.a_list.item(i).data(Qt.UserRole) for i in range(self.a_list.count())
               if self.a_list.item(i).checkState() == Qt.Checked}
        if not ids:
            ids = {it.data(Qt.UserRole) for it in self.a_list.selectedItems()}
        if not ids:
            ids = {self.a_list.item(i).data(Qt.UserRole) for i in range(self.a_list.count())}
        return [g for g in self._a_sugs if g["id"] in ids]

    def review_assistant(self, wait: bool = False) -> bool:
        s = self._a_session()
        if s is None or not self._a_rows or not self._ai_ok():
            return False
        rows = list(self._a_rows)
        return self._run(lambda pr, ca: AS.measure_many(s["folder"], rows, pr, ca), "assistant", len(rows),
                         self._a_review_done, wait, "Revisando las fotos…")

    def _a_review_done(self, th) -> None:
        self.l_note.setText("")
        if th.error:
            self._warn(f"No se pudo terminar la revisión: {th.error}")
            return
        RM.log(self.doc, "ai", f"Asistente: {RM.count(len(self._a_rows), 'foto revisada', 'fotos revisadas')} con IA local")
        self._changed("Revisar con el asistente")
        self._a_reload()
        self.saved_lbl.setText(f"Revisadas · {RM.count(len(self._a_sugs), 'sugerencia')}")

    def accept_assistant(self, wait: bool = False) -> int:
        sugs = self._a_chosen()
        if not sugs or not self._ai_ok():
            return 0
        if not self._confirm(f"¿Aceptar {RM.count(len(sugs), 'sugerencia')}? Se guardan como valoración, capas de EDITS o "
                             "ajustes de STUDIO; el original no se toca y Ctrl+Z lo deshace."):
            return 0
        self._run(lambda pr, ca: AS.apply_many(sugs, pr, ca), "assistant_apply", len(sugs),
                  lambda th: self._a_apply_done(th, len(sugs)), wait, "Aplicando las sugerencias…")
        return len(sugs)

    def _a_apply_done(self, th, n: int) -> None:
        self.l_note.setText("")
        if th.error:
            self._warn(f"No se pudo terminar: {th.error}")
            return
        entries, errors = th.result
        if entries:
            self._a_undo.append(("apply", entries))
            RM.log(self.doc, "assistant", f"Asistente: {RM.count(len(entries), 'sugerencia aceptada', 'sugerencias aceptadas')}")
            self._changed("Aceptar sugerencias")
            self._refresh_privacy()
        self._a_reload()
        self._refresh_actions()
        self._refresh_dashboard()
        self.a_note.setText(f"{len(entries)} de {n} aceptadas." if entries else "")
        if errors:
            self._warn(f"Sin aplicar por un error: {RM.count(len(errors), 'sugerencia')}:\n" +
                       "\n".join(f"{os.path.basename(p)}: {e}" for p, e in errors[:6]))

    def dismiss_assistant(self) -> int:
        s = self._a_session()
        sugs = self._a_chosen()
        if s is None or not sugs:
            return 0
        new = AS.dismiss(s["folder"], [g["id"] for g in sugs])
        if new:
            self._a_undo.append(("dismiss", (s["folder"], new)))
        self._a_reload()
        self._refresh_actions()
        return len(new)

    def undo_assistant(self) -> None:
        if not self._a_undo:
            return
        what, data = self._a_undo.pop()
        if what == "apply":
            AS.undo(data)
        else:
            AS.undismiss(*data)
        self._a_reload()
        self._refresh_actions()
        self.saved_lbl.setText("Sugerencias deshechas")

    # ------------------------------------------------------------------ privacidad
    def _set_sensitive(self, on: bool) -> None:
        if self._loading or not self.doc or self.doc["privacy"]["sensitive"] == on:
            return
        self.doc["privacy"]["sensitive"] = on
        RM.log(self.doc, "sensitive", "Marcada como sensible" if on else "Ya no es sensible")
        self._changed("Sesión sensible")
        self.save_now()                 # Library y «Recientes» lo miran en el proyecto guardado (`library.private`)
        self._refresh_privacy()
        self._refresh_all_labels()
        self._after_sensitive(on)

    def _set_consent(self, use: str, on: bool) -> None:
        if self._loading or not self.doc or self.doc["privacy"]["consent"]["uses"][use] == on:
            return
        RM.set_consent(self.doc, {use: on})
        self._changed("Consentimiento")
        self._refresh_privacy()
        if not on:
            self._withdrawn(use)

    def _consent_meta(self) -> None:
        if self._loading or not self.doc:
            return
        d = self.pv_date.text().strip()
        if d and not RM.valid_date(d):
            self._warn("La fecha tiene que ser AAAA-MM-DD.")
            return
        c = self.doc["privacy"]["consent"]
        by = self.pv_by.text().strip()
        until = self.pv_until.text().strip()
        if until and not RM.valid_date(until):
            self._warn("La fecha tiene que ser AAAA-MM-DD.")
            return
        if d == c["date"] and by == c["by"] and until == c["until"]:
            return
        c["date"], c["by"], c["until"] = d, by[:120], until
        RM.log(self.doc, "consent", f"Firmado por {by or '—'} el {d or '—'}" + (f", vale hasta {until}" if until else ""))
        self._changed("Consentimiento")
        self._refresh_privacy()

    # ------------------------------------------------------------------ pintar
    def _count_edits(self) -> None:
        """Fotos con el retoque o la luz de Portrait, de todas las carpetas (no solo de la que se mira)."""
        got = [LT.counts(s["folder"]) for s in self.doc["sessions"]] if self.doc else []
        self._retouched, self._lit = sum(a for a, _ in got), sum(b for _, b in got)

    def _refresh_stats(self, redraw: bool = True) -> None:
        self._count_edits()
        self._stats = [PS.stats(s) for s in self.doc["sessions"]] if self.doc else []
        self._picked = sum(SEL.picked_count(s["folder"]) for s in self.doc["sessions"]) if self.doc else 0
        if redraw:
            self._refresh_photos()
            self._refresh_dashboard()

    def _refresh_all_labels(self) -> None:
        has = self.doc is not None
        self.name.setEnabled(has)
        self.name.setText(self.doc["name"] if has else "")
        self.sens_lbl.setText("  Sesión sensible" if has and self.doc["privacy"]["sensitive"] else "")
        if not has:
            self.saved_lbl.setText("")

    def _refresh_all(self) -> None:
        self._loading = True
        try:
            self._refresh_all_labels()
            has = self.doc is not None
            for key in NEEDS_DOC:
                self.frame.set_enabled(key, has)
            self._refresh_dashboard()
            self._refresh_plan()
            self._refresh_photos()
            self._refresh_privacy()
            self._sel_sessions()
            self._ret_sessions()
            self._light_sessions()
            self._a_sessions()
            if self.frame.current() == "delivery":
                self._d_reload()
            self._fill_projects()
            self._refresh_actions()
        finally:
            self._loading = False

    def _refresh_actions(self) -> None:
        pile = {"selection": self._mark_undo, "retouch": self._ret_undo, "light": self._light_undo,
                "assistant": self._a_undo}.get(self.frame.current())
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()) or bool(pile))
        self.b_undo_a.setEnabled(bool(self._a_undo))
        self.pf_list.needs_sync()
        self.t_sess.needs_sync()
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))

    def _refresh_dashboard(self) -> None:
        loading, self._loading = self._loading, True
        try:
            has = self.doc is not None
            self.p_form.setVisible(has)
            self.p_right.title.setText("FICHA" if has else "SESIONES")
            if not has:
                self.p_wall.hide()
                self.p_empty.show()
                self.p_empty.say("Tu primera sesión de retrato" if not self.proj_list.count() else "Abre una sesión, o empieza otra",
                                 "El cliente, lo que quieres conseguir y las fotos, que siguen en su carpeta.", "Crear una sesión", "plus", self.new_project)
            VK.clear_layout(self.steps_row)
            if not has:
                self.p_title.setText("Tus sesiones de retrato")
                self.p_summary.setText("")
                self.p_next.hide()
                self.p_warn.hide()
                return
            d = self.doc
            prof = self.profiles.get(d["type"])
            self.p_title.setText(d["name"])
            steps = RM.pipeline(d, self._stats, self._picked, self._retouched, self._lit)
            do = next((x for x in steps if x["state"] == "next"), None)
            self.p_next.setText(f"<b>Lo siguiente</b>: {do['label']} · {do['detail']}" if do else
                                "<b>Todo hecho</b>.")
            self.p_next.show()
            warns = [t for t in (RM.lost_text(d), *DV.exposed(self.cfg, d)) if t]
            self.p_warn.setText("\n".join(warns))
            self.p_warn.setVisible(bool(warns))
            for i, st in enumerate(steps):
                if i:
                    self.steps_row.addWidget(_label("›", "stepLine"))
                b = QPushButton(("✓ " if st["state"] == "done" else "") + st["label"])
                b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(st["state"], "step"))
                b.setEnabled(st["state"] != "unavailable")
                b.setToolTip(st["detail"] or ("Todavía no está en esta versión" if st["state"] == "unavailable"
                                              else ""))
                b.clicked.connect(lambda _=False, k=st["key"]: self.show_section(k))
                self.steps_row.addWidget(b)
            s = RM.summary(d)
            tot = PS.totals(self._stats)
            bits = [prof["name"] if prof else d["type"], d["date"] or "sin fecha",
                    f"{s['shots_done']}/{s['shots']} tomas", RM.count(tot["photos"], "foto"),
                    f"{s['references']} referencias"]
            self.p_summary.setText("  ·  ".join(bits))
            self.p_type.clear()
            for p in self.profiles.values():
                self.p_type.addItem(p["name"], p["id"])
            if self.p_type.findData(d["type"]) < 0:
                self.p_type.addItem(f"{d['type']} (perfil que no está en este equipo)", d["type"])
            self.p_type.setCurrentIndex(self.p_type.findData(d["type"]))
            self.p_status.setCurrentIndex(self.p_status.findData(d["status"]))
            for k, e in self.p_fields.items():
                if not e.hasFocus():
                    e.setText(d[k])
            for k, e in self.c_fields.items():
                if not e.hasFocus():
                    e.setText(d["client"][k])
            if not self.c_notes.hasFocus():
                self.c_notes.setPlainText(d["client"]["notes"])
            if not self.p_notes.hasFocus():
                self.p_notes.setPlainText(d["notes"])
        finally:
            self._loading = loading

    def _refresh_plan(self, select: tuple | None = None) -> None:
        loading, self._loading = self._loading, True
        try:
            d = self.doc
            rows = {
                "shots": [(x["id"], (x["title"], x["ratio"] or "—", RM.SHOT_STATUS[x["status"]], x["notes"]))
                          for x in (d["shots"] if d else [])],
                "wardrobe": [(x["id"], (x["name"], "✓" if x["done"] else "", x["notes"]))
                             for x in (d["wardrobe"] if d else [])],
                "backgrounds": [(x["id"], (x["name"], "✓" if x["done"] else "", x["notes"]))
                                for x in (d["backgrounds"] if d else [])],
            }
            for key, items in rows.items():
                t = self.tables[key]
                t.setRowCount(len(items))
                for r, (iid, cols) in enumerate(items):
                    for c, txt in enumerate(cols):
                        t.setItem(r, c, _cell(txt, iid if c == 0 else None))
                if select and select[0] == key:
                    t.selectRow(next((r for r, (iid, _) in enumerate(items) if iid == select[1]), 0))
            for key, ask in self.asks.items():
                ask.setVisible(not rows[key])
                self.tables[key].setVisible(bool(rows[key]))
            lights = d["lighting"]["lights"] if d else []
            self.p_diagram.set_lights(lights)
            self.l_table.setRowCount(len(lights))
            for r, x in enumerate(lights):
                for c, txt in enumerate((RM.LIGHT_ROLES[x["role"]], RM.MODIFIERS[x["modifier"]], f"{coma(x['angle']):g}°",
                                         f"{coma(x['height']):g}°", f"{coma(x['power']):g}", x["notes"])):
                    self.l_table.setItem(r, c, _cell(txt, x["id"] if c == 0 else None))
            self.l_scheme.setCurrentIndex(max(0, self.l_scheme.findData(d["lighting"]["scheme"] if d else "")))
            if not self.l_notes.hasFocus():
                self.l_notes.setPlainText(d["lighting"]["notes"] if d else "")
            refs = d["references"] if d else []
            st = RM.reference_links(d) if d else {}
            label = {"ok": "", "modified": "Cambió", "missing": "No se encuentra"}
            self.r_table.setRowCount(len(refs))
            for r, x in enumerate(refs):
                name = os.path.basename(RM.reference_path(d, x))
                for c, txt in enumerate((name, label[st[x["id"]]], x["note"])):
                    self.r_table.setItem(r, c, _cell(txt, x["id"] if c == 0 else None))
            self.r_table.setVisible(bool(refs))
            self.r_ask.setVisible(not refs)
            if refs and self.r_table.currentRow() < 0:
                self.r_table.selectRow(0)
            self._show_ref()
            self._refresh_sides()
        finally:
            self._loading = loading

    def _refresh_photos(self) -> None:
        sess = self.doc["sessions"] if self.doc else []
        stats = self._stats if len(self._stats) == len(sess) else [PS.stats(s) for s in sess]
        self.t_sess.setRowCount(len(sess))
        for r, (s, st) in enumerate(zip(sess, stats)):
            cols = (s["label"], st["photos"], st["analyzed"], st["reviewed"], st["kept"], st["exported"],
                    ("" if st["exists"] else "No se encuentra: ") + PS.short(s["folder"]))
            for c, txt in enumerate(cols):
                it = _cell(txt, s["id"] if c == 0 else None)
                if c == len(cols) - 1:
                    it.setToolTip(s["folder"])
                self.t_sess.setItem(r, c, it)
        lost = RM.lost_text(self.doc) if self.doc else ""
        self.ph_lost.setText(lost and lost + " Para eso, elígela en la tabla y pulsa «Decir dónde está…».")
        self.ph_lost.setVisible(bool(lost))
        self.t_sess.setVisible(bool(sess))
        self.t_sess.setFixedHeight(self.t_sess.horizontalHeader().sizeHint().height() + 14 +
                                   min(4, max(1, len(sess))) * self.t_sess.verticalHeader().defaultSectionSize())
        self._find_button()
        self._fill_walls()
        tot = PS.totals(stats)
        self.ph_total.setText(f"{RM.count(tot['photos'], 'foto')} en {RM.count(tot['sessions'], 'carpeta')} · {tot['analyzed']} "
                              f"analizadas · {tot['reviewed']} revisadas · {tot['exported']} exportadas"
                              if sess else "Todavía no hay fotos: impórtalas desde la tarjeta o enlaza su carpeta.")

    def _refresh_privacy(self) -> None:
        loading, self._loading = self._loading, True
        try:
            d = self.doc
            p = d["privacy"] if d else RM.normalize({})["privacy"]
            self.pv_sens.setChecked(p["sensitive"])
            for k, cb in self.pv_uses.items():
                cb.setChecked(p["consent"]["uses"][k])
            self.pv_date.setText(p["consent"]["date"])
            self.pv_by.setText(p["consent"]["by"])
            self.pv_until.setText(p["consent"]["until"])
            self._refresh_shared()
            self.pv_ai.setText("" if not d else
                               ("La IA (local) se puede usar en esta sesión." if RM.ai_allowed(d) else
                                "Sesión sensible sin consentimiento para IA: las funciones de IA no se usarán."))
            self.pv_log.clear()
            for e in reversed(p["log"]):
                self.pv_log.addItem(f"{time.strftime('%d/%m/%Y %H:%M', time.localtime(e['t']))}  ·  "
                                    f"{RM.LOG_NAMES.get(e['action'], e['action'])}  ·  {e['detail']}")
        finally:
            self._loading = loading

    def _fill_projects(self) -> None:
        self.proj_list.clear()
        try:
            items = RS.STORE.list_projects(self.cfg)
        except OSError:
            items = []
        here = self.doc["id"] if self.doc else ""
        for r in items:
            if r["id"] == here:                                # la abierta ya está a la vista
                continue
            prof = self.profiles.get(r.get("type", ""))
            sub = "  ·  ".join(x for x in (prof["name"] if prof else "", r.get("date", ""), r.get("client", ""))
                               if x)
            it = QListWidgetItem(r["name"] + (f"\n{sub}" if sub else "") + ("  🔒" if r.get("sensitive") else ""))
            it.setData(Qt.UserRole, r["id"])
            self.proj_list.addItem(it)
        n = self.proj_list.count()
        for w in (self.proj_list, self.proj_open):
            w.setVisible(n > 0)
        self.proj_title.setVisible(n > 0 and self.doc is not None)
        self.proj_none.setVisible(not n and self.doc is None)
        self._refresh_dashboard()

    def _show_profile(self, row: int) -> None:
        it = self.pf_list.item(row)
        p = self.profiles.get(it.data(Qt.UserRole)) if it else None
        if not p:
            self.pf_text.setText("")
            return
        esc = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
        light = ", ".join(RM.LIGHTING[x] for x in p["lighting"]) or "—"
        first = next((x for x in p["lighting"] if RM.LIGHT_RECIPES.get(x)), "")
        self.pf_light.setText(("Luz de partida: " + RM.LIGHTING[first]).upper() if first else "")
        self.pf_diagram.setVisible(bool(first))
        self.pf_diagram.set_lights([RM._light(x) for x in RM.LIGHT_RECIPES.get(first, ())])
        exports = ", ".join(RP.EXPORTS[x]["name"] for x in p["exports"]) or "—"
        shots = "".join(f"<li>{esc(s['title'])}{' · ' + s['ratio'] if s['ratio'] else ''}</li>" for s in p["shots"])
        self.pf_text.setText(
            f"<h2>{esc(p['name'])}</h2><p>{esc(p['description'])}</p>"
            f"<p><b>Formatos:</b> {', '.join(p['ratios'])}<br><b>Retoque:</b> {RP.RETOUCH[p['retouch']]}"
            f"<br><b>Revelado de partida (Studio):</b> {esc(p['studio_preset']) or 'el de la cámara'}"
            f"{' · blanco y negro' if p['bw'] else ''}<br><b>Luz:</b> {light}"
            f"<br><b>Fondos:</b> {esc(', '.join(p['backgrounds'])) or '—'}<br><b>Salidas:</b> {exports}"
            f"<br><b>Tipo de sesión en Events:</b> {p['events_type']}"
            f"{'<br><b>Sesión sensible</b> (la IA pide consentimiento)' if p['sensitive'] else ''}</p>"
            f"<p><b>Tomas de partida</b></p><ul>{shots}</ul>")
