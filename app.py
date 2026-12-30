"""PhootFlow — edición por lotes de sesiones de fotos (interfaz de escritorio)."""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # antes de numpy: con más, varios hilos calculando a la vez tumban el programa (tests/test_calculo_hilos.py)
from storage import home as _home
import shutil
from collections import OrderedDict
import sys
import tempfile
import threading
import time
import traceback
from textos import claro, coma

if "--selftest" in sys.argv:      # antes que nada: la prueba del build no toca los ajustes ni los datos de este equipo
    import aislar
    aislar.activate()
elif __name__ == "__main__" and not getattr(sys, "frozen", False):
    import updater                # una actualización que se quedó a medias se arregla antes de cargar lo demás
    if hasattr(updater, "ready"):
        updater.ready()
    elif updater.mode() == "source":                 # ni el actualizador llegó a cambiarse: es aún el de antes
        try:
            updater.apply(updater.latest())
        except Exception:
            os.name == "nt" and ctypes.windll.user32.MessageBoxW(None, "La última actualización se quedó a medias. Comprueba que hay internet y espacio libre "
                                                               "en el disco y vuelve a abrir PhootFlow. Tus fotos y tus trabajos no se han tocado.", "PhootFlow", 0x30)
        sys.exit(0)

import numpy as np
from PySide6.QtCore import QByteArray, QRectF, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QImage, QKeySequence, QPainter, QPainterPath,
                           QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
                               QFileDialog, QInputDialog,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QSplitter, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import drive as gdrive
import session_file as SF
import shell_open as SO
import session_presets as SP
import session_setup as SSU
import actions.bind as AB
import compare as CMP
import zoomview as Z
import event_presets as EP
import event_presets_ui as EPU
import engine as E
import people_ui as PUI
import dcp as DCP
import license as LIC
import luts as L
import marca_app as MA
import theme_live  # noqa: F401  (antes que ninguna ventana: apunta los dibujos que se ponen)
import styles as S
import theme as T
import icons as I
import ui as UI
import sistema
import updater
import workspaces as WS
import workspaces.gate as WG
from version import __version__

APP = "PhootFlow"
OLD_APP = "EventEdits"
_APPDATA = _home.appdata("~/.config")
CFG_DIR = _home.data(fallback="~/.config")      # lo protegido: un solo sitio (D-439, `storage.home`)
CLOUDS = ["No subir", "Google Drive (sube y crea enlace)", "Carpeta sincronizada (Amazon Photos u otra)"]
UPDATE_EVERY_MS = 4 * 3600 * 1000
DELIVERY_ASK = None   # pruebas: fn(comprobación) -> «remove» / «anyway» en lugar de la ventana (D-343)
ROLE_IDX = Qt.UserRole + 1
THUMB_CACHE = 600  # miniaturas decodificadas en memoria a la vez (con 2000 fotos no caben todas)


keep_awake = sistema.keep_awake      # durante un trabajo largo; la pantalla sí puede apagarse


def work_dir(out_dir: str) -> str:
    return os.path.join(out_dir, ".phootflow")


def studio_start(ph, style: dict) -> dict:
    """Ajustes de Studio equivalentes a la edición de Events de esta foto."""
    import studio_engine as SE
    init = SE.from_style(SE.auto_settings(ph, cam=bool(style.get("cam"))), style)
    if init.get("cam_look"):            # la luz puesta a mano en EVENTS va en el regulador
        import camera_look
        init["exposure"] = round(init["exposure"] + camera_look.by_hand(ph, style["cam"]), 2)
    if style.get("cube"):
        init.update(lut=style["cube"], lut_strength=int(100 * float(style.get("cube_strength", 1.0))))
    return init


def migrate_old_config() -> None:
    """Trae los ajustes y la conexión de Drive de EventEdits (el nombre anterior) la primera vez."""
    old = os.path.join(_APPDATA, OLD_APP)
    if os.path.isdir(old) and not os.path.isdir(CFG_DIR):
        shutil.copytree(old, CFG_DIR)
    new, prev = QSettings(APP, APP), QSettings(OLD_APP, OLD_APP)
    if not new.allKeys() and prev.allKeys():
        for k in prev.allKeys():
            new.setValue(k, prev.value(k))


# ------------------------------------------------------------------ trabajo en segundo plano

class Worker(QThread):
    progress = Signal(int, int, str)
    photo = Signal(int)
    plan = Signal(list)          # pasos del trabajo: [(clave, etiqueta, nº de fotos o None)]
    step = Signal(str, str, str)  # clave, estado ("active", "done", "skip", "error"), detalle
    item = Signal(str, str, str)  # paso, fase ("start", "done", "skip", "error"), ruta de la foto
    scene = Signal(str, dict)  # tipo detectado, parámetros
    calibrated = Signal(dict)  # ajustes únicos de la sesión (curva, color) para el revelado
    done = Signal(str, str)  # resumen, enlace
    failed = Signal(str)
    ask_delivery = Signal(object)  # fotos que no se pueden publicar antes de subir la entrega (D-343)

    def __init__(self, mode, photos, st, src, out, cloud=None):
        super().__init__()
        self.mode, self.photos, self.st, self.src, self.out, self.cloud = mode, photos, st, src, out, cloud or {}
        self.cancel = False
        self.held_note = ""        # lo apartado de la entrega, para el resumen
        self.retired: list = []    # JPG que ya no van en la entrega (export_state)
        self.answer = None         # «remove» / «anyway», de la ventana
        self.answered = threading.Event()
        self.overrides: dict = {}  # ruta (normcase) -> ajustes de Studio para exportar esa foto con ellos

    def run(self):
        keep_awake(True)
        import storage.hooks as SH          # la cola de subida del modo híbrido cede el paso mientras dura
        SH.hold("events." + self.mode)
        try:
            if self.mode == "analyze":
                self.done.emit(self.analyze(), "")
            elif self.mode == "export":
                self.export()
            elif self.mode == "people":
                self.export_people()
            elif self.mode == "faces":
                self.done.emit(self.find_faces(), "")
            elif self.mode == "look":
                self.calibrate()
                self.done.emit("Las fotos se ven como en la cámara." if self.st.style.get("cam") else
                               "Las fotos se ven con el revelado de antes." if not self.st.camera_match else
                               "Estas fotos no se pueden ver como en la cámara: siguen con el revelado de antes.", "")
            else:  # automático: analizar, seleccionar y exportar sin parar
                self.plan.emit([("analyze", "Analizar y seleccionar", None)] + self._export_plan(None))
                self.step.emit("analyze", "active", "")
                msg = self.analyze()
                self.step.emit("analyze", "done", msg)
                if self.cancel:
                    self.done.emit(msg, "")
                else:
                    self.export(prefix=msg + " ")
        except Exception as e:
            import errores
            errores.report(e, nivel="error", accion="events." + self.mode)
            self.failed.emit(f"{claro(e)}\n\n{traceback.format_exc(limit=3)}")
        else:
            if self.mode not in ("analyze", "faces") and not self.cancel:
                SH.after_stage(self.out)    # solo hace algo si el usuario eligió el modo híbrido
        finally:
            SH.release("events." + self.mode)
            keep_awake(False)

    def analyze(self) -> str:
        wd = work_dir(self.out)
        reused = E.load_session(self.photos, self.st, wd)
        for i, p in enumerate(self.photos):
            if p.thumb:
                self.photo.emit(i)
        pending = {i for i, p in enumerate(self.photos) if not p.thumb}
        todo, n, t0, count = len(pending), len(self.photos), time.time(), [0]

        def on_done(i):
            if i in pending and (self.photos[i].thumb or self.photos[i].error):
                count[0] += 1
                k = count[0]
                left = (time.time() - t0) / k * (todo - k)
                self.progress.emit(k, todo, f"Analizando {k}/{todo} · quedan ~{_fmt_time(left)}")
                self.photo.emit(i)
                if k % 50 == 0:  # solo lo nuevo, al diario; el analisis.json completo, al acabar
                    E.save_session(self.photos, self.st, wd, partial=True)

        extra = f" ({reused} recuperadas de la vez anterior)" if reused else ""
        self.progress.emit(0, max(todo, 1), f"Analizando {todo} fotos{extra}…")
        E.analyze_many(self.photos, self.st, self.st.workers, on_done, lambda: self.cancel)
        if not self.cancel:  # análisis de una versión sin «Personas»: las caras salen de la vista previa
            E.face_pass_many(self.photos, self.st.workers, lambda k, n: self.progress.emit(
                k, n, f"Buscando personas en las fotos ya analizadas ({k}/{n})…"), lambda: self.cancel)
        E.save_session(self.photos, self.st, wd)
        self._write_session_file()
        if self.cancel:
            E.load_review(self.photos, wd)      # lo decidido otro día, también aquí: si no, el siguiente guardado lo borraría
            return "Análisis cancelado (lo analizado se guarda para la próxima vez)."
        detected = ""
        if self.st.style_name == S.AUTO:
            name, _ = S.detect_scene(self.photos)
            self.st.style, self.st.style_name = dict(S.PRESETS[name]), name
            self.scene.emit(name, self.st.style)
            detected = f"Tipo detectado: {name}. "
        # recorte inteligente con el tipo de la sesión (en deporte, la pelota y quien la disputa; en bodas, la
        # pareja…): instantáneo, con lo guardado en el análisis; lo revisado a mano se respeta
        scene = self.st.style_name if self.st.style_name in S.PRESETS else S.detect_scene(self.photos)[0]
        E.smart_crops(self.photos, scene)
        # una sola curva y un solo color para toda la sesión, y exposición igualada entre fotos
        self.calibrate()
        E.cull(self.photos, self.st)
        rev = E.load_review(self.photos, wd)  # lo ya revisado otro día manda sobre la propuesta automática
        E.still_apart(self.photos)
        import export_state
        export_state.keep_delivered(self.photos, self.out)
        _, n_enh = SSU.apply_rules(self.photos, self.st.smart_crop, self.st.auto_enhance)
        export_state.adopt(self.photos, self.st, self.out)      # lo exportado con otra versión, con su ficha antes de cambiar nada
        keep = sum(p.keep for p in self.photos)
        warn = sum(1 for p in self.photos if p.warn)
        saved = f" Revisión guardada: {rev} ya revisadas; pulsa «Revisar» para seguir." if rev else ""
        saved += f" {n_enh} marcadas para «Mejorar con IA»." if n_enh else ""
        bad = sum(E.unread(p) for p in self.photos)
        saved += (f" {bad} no se {'han' if bad > 1 else 'ha'} podido leer: se {'quedan' if bad > 1 else 'queda'} en su sitio, sin tocar."
                  if bad else "")
        fix = sum(1 for p in self.photos if p.keep and p.fix)
        fix_t = (f" {fix} se podrían mejorar con IA (filtro «Para reparar con IA» en la revisión)."
                 if fix else "")
        return detected + f"Análisis: {keep} para editar, {n - keep - bad} descartadas" + \
            (f", {warn} con avisos." if warn else ".") + E.same_name_text(self.photos) + fix_t + saved

    def calibrate(self):
        """Los ajustes únicos de la sesión y, con «Como la cámara», las vistas previas con ese aspecto."""
        import camera_look
        if camera_look.wanted(self.st):
            self.progress.emit(0, 0, "Aprendiendo el color de tu cámara…")
        session = E.calibrate_session(self.photos, self.st)
        self.st.style = dict(self.st.style, **session)
        camera_look.previews(self.photos, self.st, self.st.workers, lambda k, n: self.progress.emit(
            k, n, f"Poniendo las fotos como en la cámara ({k}/{n})…"), lambda: self.cancel)
        self.calibrated.emit(session)
        for i, p in enumerate(self.photos):
            if p.thumb:
                self.photo.emit(i)

    def find_faces(self) -> str:
        """Caras para reconocer personas de las fotos analizadas que aún no las tienen."""
        n = E.face_pass_many(self.photos, self.st.workers, lambda k, n: self.progress.emit(
            k, n, f"Buscando personas ({k}/{n})…"), lambda: self.cancel)
        E.save_session(self.photos, self.st, work_dir(self.out))
        return f"Personas: {n} fotos revisadas." if n else "No había fotos sin revisar."

    def export_people(self):
        """Exporta solo las fotos de unas personas (`self.photos`). Las que ya tienen su JPG de entrega no se
        revelan otra vez; con `people_folders` (nombre → fotos) se copian a «Personas/<nombre>/»."""
        import dataclasses
        import people as PE
        E.bring_back(self.photos, self.src)
        folders = getattr(self, "people_folders", {}) or {}
        sizes = self.st.sizes
        dsize = E.delivery_size(sizes)

        import export_state as ES
        stale = ES.plan(self.photos, self.st, self.out).all     # exportadas, pero cambiadas después
        ES.redo(self.out, stale)
        stale = {id(p) for p in stale}

        def have(p):
            return id(p) not in stale and os.path.exists(E.delivery_path(self.out, p.name, dsize, False, sizes))

        todo = [p for p in self.photos if not have(p)]
        studio = [p for p in todo if os.path.normcase(p.path) in self.overrides]
        todo = [p for p in todo if p not in studio]
        import edits_engine as EE
        try:
            edits = EE.events_todo(todo, self.src)
        except Exception:
            edits = []
        plan = [("edit", "Revelar las fotos que faltan", len(todo) + len(studio))]
        if folders:
            plan.append(("people", "Copiar a «Personas» (una carpeta por persona)", None))
        self.plan.emit(plan)
        t0 = time.time()
        self.step.emit("edit", "active", f"{len(self.photos) - len(todo) - len(studio)} ya exportadas")
        st = dataclasses.replace(self.st, resume=False)  # solo van las que no tienen JPG: no saltar ninguna

        def on_done(k, n):
            self.progress.emit(k, n, f"Editando {k}/{n} · quedan ~{_fmt_time((time.time() - t0) / k * (n - k))}")

        files = E.export_many(todo, st, self.out, __version__, on_done, lambda: self.cancel,
                              on_event=lambda ph_, ph: self.item.emit("edit", ph_, ph.path))
        if studio and not self.cancel:
            import studio_engine as SE
            for p in studio:
                self.item.emit("edit", "start", p.path)
                try:
                    files += len(SE.export_events(p, self.overrides[os.path.normcase(p.path)], self.st, self.out,
                                                  __version__))
                except Exception as e:
                    p.error = claro(e)
                self.item.emit("edit", "error" if p.error else "done", p.path)
        if edits and not self.cancel:  # el retoque de Edits sustituye a la foto en Entrega/Color
            files += EE.export_for_events(edits, self.src, self.out, sizes, self.st.quality)
        errs = sum(1 for p in todo + studio if p.error)
        self.step.emit("edit", "error" if errs else "done", f"{errs} con error" if errs else "")
        if self.cancel:
            return self.done.emit("Exportación cancelada (lo ya exportado se conserva).", "")
        copied = 0
        if folders:
            self.step.emit("people", "active", "")
            copied = PE.copy_to_folders(self.out, folders, sizes, E.delivery_path, E.delivery_size,
                                        lambda a, b: self.progress.emit(a, b, f"Copiando a «Personas» ({a}/{b})"))
            self.step.emit("people", "done", f"{copied} archivos")
        msg = f"Listo: {len(self.photos)} fotos" + (" de " + ", ".join(folders) if folders else "")
        msg += f" ({len(todo) + len(studio)} reveladas ahora, {files} archivos JPG"
        msg += f", {copied} copias en «Personas»)." if folders else ")."
        if errs:
            msg += f" {errs} fotos fallaron."
        self.done.emit(msg, "")

    def _write_session_file(self):
        """Deja «<sesión>.phootflow» en la carpeta: con doble clic vuelve a abrir esta sesión."""
        try:
            SF.write(self.src, self.out, __version__)
        except OSError:
            pass
        import recent_works as RW
        RW.note_session(CFG_DIR, self.src)

    def _export_plan(self, counts) -> list:
        """Pasos de la exportación para el panel de progreso (los que no tocan se marcan «no hace falta»)."""
        c = counts or {}
        plan = [("edit", "Editar las fotos aprobadas", c.get("edit")),
                ("studio", "Exportar las retocadas en Studio", c.get("studio")),
                ("edits", "Exportar las retocadas en Edits", c.get("edits")),
                ("report", "Informe" + (" y XMP de las descartadas" if self.st.write_xmp else ""), None)]
        if self.st.archive_originals:
            plan.append(("zip", "Comprimir los originales", None))
        kind = self.cloud.get("kind", 0)
        if kind == 1:
            plan.append(("cloud", "Subir a Google Drive", None))
        elif kind == 2:
            plan.append(("cloud", "Copiar a la carpeta sincronizada", None))
        if self.st.delete_discards:
            plan.append(("delete", "Borrar para siempre las descartadas", None))
        elif self.st.move_discards:
            plan.append(("discards", "Mover las descartadas a «Descartadas»", None))
        if self.st.archive_originals and self.st.trash_originals:
            plan.append(("trash", "Mandar los RAW del ZIP a la Papelera", None))
        return plan

    def export(self, prefix: str = ""):
        E.bring_back(self.photos, self.src)
        studio_keep = [p for p in self.photos if p.keep and os.path.normcase(p.path) in self.overrides]
        keep = [p for p in self.photos if p.keep and os.path.normcase(p.path) not in self.overrides]
        import edits_engine as EE
        try:
            n_edits = len(EE.events_todo(self.photos, self.src))
        except Exception:
            n_edits = 0
        import export_state as ES
        edited = {os.path.basename(p.path) for p in EE.events_todo(self.photos, self.src)} if n_edits else set()
        over = edited | {os.path.basename(p.path) for p in studio_keep}
        ES.redo(self.out, ES.undone(self.out, keep, over) + (ES.plan(keep, self.st, self.out).all if self.mode == "auto" else []))
        self.retired = ES.retire(self.out, self.photos)          # lo descartado después de exportar no se queda en la entrega
        self.plan.emit(self._export_plan({"edit": len(keep), "studio": len(studio_keep), "edits": n_edits}))
        before = E.exported_names(self.out) if self.st.resume else set()
        resumed = sum(1 for p in keep if os.path.basename(p.path) in before)
        t0 = time.time()

        def on_done(k, n):
            real = max(1, k - resumed)
            left = (time.time() - t0) / real * (n - k)
            self.progress.emit(k, n, f"Editando {k}/{n} · quedan ~{_fmt_time(left)}")

        extra = f", {resumed} ya hechas antes" if resumed else ""
        self.progress.emit(0, len(keep), f"Editando {len(keep)} fotos ({self.st.workers} a la vez{extra})…")
        self.step.emit("edit", "active", f"{self.st.workers} a la vez{extra}")
        try:
            files = E.export_many(keep, self.st, self.out, __version__, on_done, lambda: self.cancel,
                                  on_event=lambda ph_, ph: self.item.emit("edit", ph_, ph.path))
        except E.FolderGone as e:          # disco externo desconectado, tarjeta sacada: nada se crea ni se pierde
            self.step.emit("edit", "error", "falta la carpeta")
            return self.failed.emit(
                f"Se ha parado la exportación: ya no está la carpeta\n{e.path}\n\n"
                "¿Se ha desconectado el disco o se ha movido la carpeta? Vuelve a conectarla y pulsa «Exportar»: "
                "sigue con las fotos que faltan. Lo ya exportado se conserva.")
        errs_edit = sum(1 for p in keep if p.error)
        self.step.emit("edit", "error" if errs_edit else ("done" if keep else "skip"),
                       f"{errs_edit} con error" if errs_edit else "")
        if not studio_keep:
            self.step.emit("studio", "skip", "")
        if studio_keep and not self.cancel:
            import studio_engine as SE
            self.step.emit("studio", "active", "")
            for j, p in enumerate(studio_keep):
                self.item.emit("studio", "start", p.path)
                self.progress.emit(j, len(studio_keep), f"Exportando las retocadas en Studio ({j + 1}/{len(studio_keep)})…")
                s = self.overrides[os.path.normcase(p.path)]
                try:  # como las demás: sugerido (el recorte de Studio), formatos elegidos y B/N
                    files += len(SE.export_events(p, s, self.st, self.out, __version__))
                except Exception as e:
                    p.error = claro(e)
                self.item.emit("studio", "error" if p.error else "done", p.path)
            self.step.emit("studio", "done", "")
            ES.others(self.out, [p for p in studio_keep if not p.error], "studio")
            ES.redo(self.out, studio_keep)
            keep = keep + studio_keep
        if not self.cancel:
            if n_edits:
                self.step.emit("edits", "active", "")
                last = []

                def eprog(j, n, text):
                    if last:
                        self.item.emit("edits", "done", last[-1])
                    todo = EE.events_todo(self.photos, self.src) if not hasattr(eprog, "todo") else eprog.todo
                    eprog.todo = todo
                    if j < len(todo):
                        last.append(todo[j].path)
                        self.item.emit("edits", "start", todo[j].path)
                    self.progress.emit(j, n, text)
                files += EE.export_for_events(self.photos, self.src, self.out, self.st.sizes, self.st.quality, eprog)
                if last:
                    self.item.emit("edits", "done", last[-1])
                ES.others(self.out, EE.events_todo(self.photos, self.src), "edits")
                self.step.emit("edits", "done", "")
            else:
                self.step.emit("edits", "skip", "")
        if self.cancel:
            E.write_report(self.photos, self.out)
            return self.done.emit("Exportación cancelada (lo ya exportado se conserva).", "")
        self.step.emit("report", "active", "")
        if self.st.write_xmp:
            for p in self.photos:
                if not p.keep and not p.error:
                    E.xmp_sidecar(p, self.st)
        E.write_report(self.photos, self.out)
        self.step.emit("report", "done", "informe.csv")
        zip_path = None
        if self.st.archive_originals and keep:
            self.step.emit("zip", "active", "")
            self.progress.emit(0, 0, "Comprimiendo originales…")
            zip_path = E.archive_originals(
                self.photos, self.out, lambda a, b: self.progress.emit(a, b, f"Comprimiendo originales ({a}/{b})"),
                src_dir=self.src)
            self.step.emit("zip", "done", os.path.basename(zip_path) if zip_path else "")
        elif self.st.archive_originals:
            self.step.emit("zip", "skip", "")
        if self.cloud.get("kind", 0) in (1, 2):
            self.step.emit("cloud", "active", "")
        link = self.upload(zip_path)
        if self.cloud.get("kind", 0) in (1, 2):
            self.step.emit("cloud", "done", "enlace copiado" if link else "")
        move = self.st.move_discards and not self.st.delete_discards
        if move:
            self.step.emit("discards", "active", "")
        moved = E.move_discards(self.photos, self.src) if move else 0
        if move:
            self.step.emit("discards", "done", f"{moved} archivos")
        trashed = left = 0
        if self.st.archive_originals and self.st.trash_originals:
            if zip_path:
                self.step.emit("trash", "active", "")
                try:
                    trashed, left = E.trash_archived_originals(
                        self.photos, zip_path,
                        lambda a, b: self.progress.emit(a, b, f"Comprobando el ZIP antes de quitar los RAW ({a}/{b})"))
                    self.step.emit("trash", "done", f"{trashed} archivos" + (f", {left} se quedan" if left else ""))
                except Exception as e:
                    left = -1
                    self.step.emit("trash", "error", claro(e))
            else:
                self.step.emit("trash", "skip", "")
        deleted = freed = 0
        if self.st.delete_discards:
            self.step.emit("delete", "active", "")
            deleted, freed = E.delete_discards(self.photos, self.src)
            self.step.emit("delete", "done", f"{deleted} archivos · {coma(freed / 1e9):.1f} GB")
        self._write_session_file()
        errs = sum(1 for p in keep if p.error)
        msg = prefix + (f"Listo: {len(keep) - errs} fotos editadas ({files} archivos JPG nuevos) en {_fmt_time(time.time() - t0)}."
                        if files or errs or not keep else f"La entrega ya estaba al día: {len(keep)} fotos, nada que rehacer.")
        if moved:
            msg += f" {moved} originales descartados movidos a «Descartadas»."
        if deleted:
            msg += f" {deleted} originales descartados borrados ({coma(freed / 1e9):.1f} GB liberados)."
        if trashed:
            msg += f" {trashed} originales a la Papelera (están en Originales.zip)."
        if left > 0:
            msg += f" {left} originales no coincidían con el ZIP y se han dejado."
        elif left < 0:
            msg += " No se han quitado los RAW: falló el paso a la Papelera."
        if errs:
            msg += f" {errs} fotos fallaron (ver informe.csv)."
        msg += E.same_name_text(self.photos, self.st, self.out)
        msg += ES.text(self.retired) + self.held_note
        self.done.emit(msg, link)

    def delivery_privacy(self, tree):
        """D-343: antes de subir la entrega, las fotos que no se pueden publicar se dicen y decide el usuario
        («Quitarlas» / «Entregarlas igual»); un menor sin quién firma y lo retirado a petición no salen nunca. En
        «procesar todo» (desatendido) no se espera: se apartan y se dice al final. Un espacio que no se puede leer: no
        sale nada (None). Lo exportado al disco no cambia. Queda en la actividad de COLLABORATION."""
        from collab.transport import events as CTE
        c = CTE.check(CFG_DIR, self.out, tree, CTE.originals_of(self.photos))
        if c["errors"]:
            self.held_note = CTE.unattended_text(c)
            if self.mode != "auto":
                self._ask_window(c)
            return None
        if not c["warn"] and not c["hard"]:
            return tree
        anyway = False
        if self.mode != "auto":
            anyway = self._ask_window(c) == "anyway" and bool(c["warn"])
        if anyway:
            CTE.note(CFG_DIR, self.out, CTE.ANYWAY, c["warn"])
        held = c["hard"] + ([] if anyway else c["warn"])
        CTE.note(CFG_DIR, self.out, CTE.HELD, held, "desatendido" if self.mode == "auto" else "")
        self.held_note = CTE.unattended_text({"warn": held, "hard": [], "errors": []})
        return CTE.without(tree, held)

    def _ask_window(self, c) -> str:
        """Pregunta en la ventana y espera la respuesta (cancelar = quitarlas)."""
        self.answer = None
        self.answered.clear()
        self.ask_delivery.emit(c)
        while not self.answered.wait(0.2):
            if self.cancel:
                return "remove"
        return self.answer or "remove"

    def upload(self, zip_path) -> str:
        import export_state
        kind = self.cloud.get("kind", 0)
        session = os.path.basename(os.path.normpath(self.src))
        tree = [(r, f) for sub in E.OUTPUT_DIRS for r, _, fs in os.walk(os.path.join(self.out, sub))
                for f in fs]
        # JPG de antes con un nombre que ahora comparten dos fotos: se quedan en el disco, no en la entrega nueva
        old = {os.path.normcase(p) for p in E.stale_outputs(self.photos, self.out)}
        tree = [(r, f) for r, f in tree if os.path.normcase(os.path.join(r, f)) not in old]
        if kind in (1, 2):
            tree = self.delivery_privacy(tree)
            if tree is None:                 # un espacio que no se puede leer: no se sube nada (se dice)
                return ""
        if kind == 2:  # carpeta local que sincroniza otra aplicación (proveedor común de storage/)
            import storage.providers as SPR
            prov = SPR.SyncedFolderProvider(SPR.Account("events", "synced", root=self.cloud["folder"]))

            def put(src, rel):  # lo que no cambió no se toca (la aplicación de la nube no lo vuelve a subir)
                try:
                    prov.write_from(src, rel)
                except SPR.Conflict:  # entrega nueva de la misma sesión: sustituye a la anterior, como siempre
                    prov.write_from(src, rel, overwrite=True)
            for j, (r, f) in enumerate(tree):
                put(os.path.join(r, f), SPR.join(session, "Editadas", os.path.relpath(r, self.out), f))
                self.progress.emit(j + 1, len(tree), "Copiando a la carpeta sincronizada…")
            if zip_path and self.cloud.get("originals"):
                put(zip_path, SPR.join(session, "Originales", os.path.basename(zip_path)))
            left = 0
            for rel in export_state.gone_from_delivery(self.out):       # lo descartado después de subirlo, a la Papelera
                try:
                    prov.trash(SPR.join(session, "Editadas", *rel.split(os.sep)))
                except SPR.NotFound:
                    pass
                except (SPR.ProviderError, OSError):
                    left += 1
            if left:
                self.held_note += f" {left} archivos descartados siguen en la carpeta sincronizada: no se han podido quitar."
            return ""
        if kind != 1:
            return ""
        from collab.transport import events as CTE   # entrega final sin marca; enlace anotado en COLLABORATION
        drv = gdrive.Drive(CFG_DIR)
        link = CTE.publish_session(drv, session, self.out, tree, zip_path, bool(self.cloud.get("originals")), self.progress.emit,
                                   self.cloud["folder"], CFG_DIR)
        try:
            self.held_note += CTE.withdraw_retired(drv, CFG_DIR, self.out, export_state.gone_from_delivery(self.out))
        except Exception as e:  # noqa: BLE001 - la entrega ya está subida: se dice y se sigue
            self.held_note += f" No se ha podido quitar de Drive lo descartado: {claro(e)}."
        return link


class LearnWorker(QThread):
    progress = Signal(int, int)
    done = Signal(str, int)
    failed = Signal(str)

    def __init__(self, finals, originals, name, base):
        super().__init__()
        self.finals, self.originals, self.name, self.base = finals, originals, name, base

    def run(self):
        try:
            prog = lambda a, b: self.progress.emit(a, b)  # noqa: E731
            if self.originals:
                path, n = S.learn_style(E, self.originals, self.finals, CFG_DIR, self.name, self.base, prog)
            else:
                path, n = S.learn_from_finals(E, self.finals, CFG_DIR, self.name, self.base, prog)
            self.done.emit(path, n)
        except Exception as e:
            self.failed.emit(str(e))


class LearnDialog(QDialog):
    """Aprender un estilo propio a partir de sesiones ya editadas."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Aprender mi estilo")
        self.setMinimumWidth(560)
        self.worker = None
        self.result_name = ""
        v = QVBoxLayout(self)
        v.setSpacing(10)
        intro = QLabel("Elige una carpeta con <b>tus fotos ya editadas</b> de un tipo de evento. Con eso PhootFlow "
                       "aprende tu aspecto final (luces, contraste, color, B/N, formatos).<br><br>Si además "
                       "indicas la carpeta de los <b>originales</b> (mismos nombres de archivo), aprende también "
                       "cuánto transformas cada foto: el resultado es más fiel.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        v.addWidget(intro)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Nombre del estilo (p. ej. «Bodas de verano»)")
        self.base = QComboBox()
        self.base.addItems(list(S.PRESETS))
        self.finals, self.origs = QLineEdit(), QLineEdit()
        self.finals.setPlaceholderText("Carpeta con las fotos editadas (obligatoria)")
        self.origs.setPlaceholderText("Carpeta con los originales RAW (opcional)")
        v.addWidget(self.name)
        v.addWidget(labeled("Tipo de evento", self.base))
        for e in (self.finals, self.origs):
            row = QHBoxLayout()
            b = button("…", "small")
            b.setFixedWidth(36)
            b.clicked.connect(lambda _, ed=e: self._pick(ed))
            row.addWidget(e, 1)
            row.addWidget(b)
            v.addLayout(row)
        self.pb = QProgressBar()
        self.pb.setTextVisible(False)
        self.msg = QLabel("")
        self.msg.setObjectName("muted")
        self.msg.setWordWrap(True)
        v.addWidget(self.pb)
        v.addWidget(self.msg)
        row = QHBoxLayout()
        row.addStretch(1)
        self.b_cancel = button("Cerrar", "ghost")
        self.b_go = button("Aprender", "primary")
        self.b_cancel.clicked.connect(self.reject)
        self.b_go.clicked.connect(self.go)
        row.addWidget(self.b_cancel)
        row.addWidget(self.b_go)
        v.addLayout(row)
        import shell_inside_old as OLD
        OLD.wear(self)

    def _pick(self, edit):
        d = QFileDialog.getExistingDirectory(self, "Elegir carpeta", edit.text())
        if d:
            edit.setText(os.path.normpath(d))

    def go(self):
        name = self.name.text().strip()
        if not name or not os.path.isdir(self.finals.text().strip()):
            return QMessageBox.warning(self, APP, "Pon un nombre y elige la carpeta de fotos editadas.")
        origs = self.origs.text().strip()
        if origs and not os.path.isdir(origs):
            return QMessageBox.warning(self, APP, "La carpeta de originales no existe.")
        self.b_go.setEnabled(False)
        self.msg.setText("Aprendiendo…")
        self.worker = LearnWorker(self.finals.text().strip(), origs, name, self.base.currentText())
        self.parent()._threads.add(self.worker)
        self.worker.finished.connect(lambda w=self.worker: self.parent()._threads.discard(w))
        self.worker.progress.connect(lambda a, b: (self.pb.setMaximum(b), self.pb.setValue(a),
                                                   self.msg.setText(f"Analizando {a}/{b}…")))
        self.worker.done.connect(self.finished_ok)
        self.worker.failed.connect(lambda m: (self.msg.setText(m), self.b_go.setEnabled(True)))
        self.worker.start()

    def finished_ok(self, path, n):
        self.result_name = "Mi estilo: " + self.name.text().strip()
        self.msg.setText(f"Estilo aprendido de {n} fotos y guardado. Ya puedes elegirlo en «Tipo de sesión».")
        self.b_go.setEnabled(True)
        self.b_cancel.setText("Listo")


def ensure_extras() -> None:
    """En la instalación con Python: si faltan los paquetes que se instalan sin dependencias (MediaPipe),
    instalarlos una vez. Cubre la actualización desde versiones cuyo actualizador no los conocía."""
    import importlib.util
    import subprocess
    req = os.path.join(updater.APP_DIR, "requirements-nodeps.txt")
    if updater.mode() != "source" or not os.path.exists(req) or importlib.util.find_spec("mediapipe"):
        return
    subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install", "-q",
                    "--disable-pip-version-check", "--no-deps", "-r", req],
                   check=False, creationflags=0x08000000 if os.name == "nt" else 0)
    importlib.invalidate_caches()


def _fmt_time(sec: float) -> str:
    sec = int(max(0, sec))
    return f"{sec // 60} min {sec % 60:02d} s" if sec >= 60 else f"{sec} s"


# ------------------------------------------------------------------ piezas de interfaz

def card(title: str, open_: bool = True) -> tuple[QFrame, QVBoxLayout]:
    """Panel plegable con cabecera, como los paneles de Lightroom (Biblioteca) y Capture One."""
    f = QFrame()
    f.setObjectName("card")
    outer = QVBoxLayout(f)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    head = QPushButton()
    head.setObjectName("section")
    head.setCheckable(True)
    head.setChecked(open_)
    head.setCursor(Qt.PointingHandCursor)
    body = QWidget()
    v = QVBoxLayout(body)
    v.setContentsMargins(12, 8, 12, 12)
    v.setSpacing(7)
    body.setVisible(open_)

    def label(on):
        head.setText(("\u25be   " if on else "\u25b8   ") + title)

    label(open_)
    head.toggled.connect(lambda on: (body.setVisible(on), label(on)))
    outer.addWidget(head)
    outer.addWidget(body)
    return f, v


def button(text: str, kind: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


class DriveSetupDialog(QDialog):
    """Asistente de la primera conexión con Google Drive: pasos con botones que abren cada página de Google
    y detección del client_secret*.json en cuanto aparece en Descargas."""

    GC = "https://console.cloud.google.com/"
    STEPS = [
        ("Crear un proyecto", "projectcreate",
         "Ponle un nombre cualquiera (p. ej. «PhootFlow») y pulsa <b>Crear</b>. Comprueba arriba que queda "
         "seleccionado."),
        ("Activar Google Drive API", "apis/library/drive.googleapis.com",
         "Pulsa <b>Habilitar</b>."),
        ("Pantalla de consentimiento", "auth/overview",
         "<b>Comenzar</b> → nombre de la app y tu correo → público <b>Externo</b> → acepta y <b>Crear</b>. "
         "Luego, en <b>Público</b>: añade tu cuenta en «Usuarios de prueba» y pulsa <b>Publicar la "
         "aplicación</b> (si se queda «en pruebas», Google caduca el permiso cada 7 días)."),
        ("Crear la credencial", "auth/clients/create",
         "Tipo de aplicación: <b>App de escritorio</b> → <b>Crear</b> → <b>Descargar JSON</b>. "
         "Guárdalo en Descargas: PhootFlow lo detecta solo."),
    ]

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Conectar Google Drive (una sola vez)")
        self.setMinimumWidth(620)
        self.path = ""
        v = QVBoxLayout(self)
        v.setSpacing(10)
        intro = QLabel("Google pide que cada programa de escritorio tenga su propia credencial. Se hace una sola "
                       "vez (unos 5 minutos) con tu cuenta de Google; cada botón abre la página exacta.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        v.addWidget(intro)
        for i, (title, url, text) in enumerate(self.STEPS, 1):
            row = QHBoxLayout()
            lab = QLabel(f"<b>{i}. {title}</b><br>{text}")
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.RichText)
            b = button("Abrir", "small", self.GC + url)
            b.setFixedWidth(80)
            b.clicked.connect(lambda _=False, u=self.GC + url: QDesktopServices.openUrl(QUrl(u)))
            row.addWidget(lab, 1)
            row.addWidget(b, 0, Qt.AlignTop)
            v.addLayout(row)
        self.found = QLabel()
        self.found.setWordWrap(True)
        v.addWidget(self.found)
        row = QHBoxLayout()
        b_pick = button("Elegir el archivo…", "ghost")
        b_pick.clicked.connect(self._pick)
        b_cancel = button("Cancelar", "ghost")
        b_cancel.clicked.connect(self.reject)
        self.b_go = button("Conectar", "primary")
        self.b_go.clicked.connect(self.accept)
        row.addWidget(b_pick)
        row.addStretch(1)
        row.addWidget(b_cancel)
        row.addWidget(self.b_go)
        v.addLayout(row)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._scan)
        self._timer.start(1500)
        self._scan()
        import shell_inside_old as OLD
        OLD.wear(self)

    def _set(self, path: str):
        self.path = path
        self.b_go.setEnabled(bool(path))
        if path:
            self.found.setText(f"✓ Credencial encontrada: <b>{os.path.basename(path)}</b>. Pulsa <b>Conectar</b> "
                               "y autoriza en el navegador.")
        else:
            self.found.setText("5. Esperando el JSON en Descargas… (o elígelo tú con «Elegir el archivo…»)")

    def _scan(self):
        if not self.path or not os.path.exists(self.path):
            self._set(gdrive.Drive.find_downloaded_client())

    def _pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "Credencial de Google (client_secret….json)",
                                           os.path.join(os.path.expanduser("~"), "Downloads"), "JSON (*.json)")
        if f:
            self._timer.stop()
            self._set(f)


def labeled(label: str, w: QWidget) -> QWidget:
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    lab = QLabel(label)
    lab.setObjectName("muted")
    w.setMinimumWidth(120)
    h.addWidget(lab, 1)
    h.addWidget(w)
    return box


def np_to_pixmap(a: np.ndarray) -> QPixmap:
    a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    return QPixmap.fromImage(QImage(a.data, w, h, 3 * w, QImage.Format_RGB888).copy())


def render_before(ph: E.Photo) -> np.ndarray:
    """La foto tal como salió de la cámara (exposición 0, sin estilo), con el mismo giro, para comparar."""
    import copy as _copy
    c = _copy.copy(ph)
    c.ev = 0.0
    return render_preview(c, None)


def render_studio_review(path: str, s: dict, bw: bool, long_px: int = 1600) -> np.ndarray:
    """Vista de la revisión de una foto retocada en Studio: como la revela Studio (`StudioView._dev`), con el lado
    largo del original y la curva de las ya reveladas (JPEG…); si no, un JPEG saldría con la curva de un RAW.
    bw=True: tal como se exportará (con su B/N de Studio si lo tiene); el recorte lo aplica la revisión."""
    import studio_engine as SE
    lin = SE.load_for(path, s, half=True) if SE.source(s) == 2 else E.load_linear(path, half=True)
    f = long_px / max(lin.shape[:2])
    if f < 1:
        import cv2
        lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    # is_display después de load_linear: un RAW que solo da su JPEG entra entonces en PREVIEW_ONLY
    return SE.render(lin, s if bw else dict(s, bw=False), crop=False,
                     display=SE.is_display(path), native=SE.native_long(path) or None)


class PreviewMissing(OSError):
    """No se puede leer la vista previa de una foto: casi siempre, la carpeta de la sesión ya no está."""

    def __init__(self, name: str):
        super().__init__(f"No se encuentra la vista previa de {name}. ¿Se ha desconectado el disco o se ha movido "
                         "la carpeta de la sesión? Vuelve a conectarla y elige la foto otra vez.")


def render_preview(ph: E.Photo, style: dict | None = None) -> np.ndarray:
    """Vista previa con la exposición y el giro actuales, el color de la sesión y el LUT (si hay)."""
    from PIL import Image
    import io
    import camera_look
    cam = camera_look.shown(ph, style)
    src = cam or ph.preview_path or io.BytesIO(ph.preview)
    try:
        a = np.asarray(Image.open(src).convert("RGB"), dtype=np.float32) / 255.0
    except OSError as e:               # la carpeta de la sesión ya no está (disco desconectado, carpeta movida)
        raise PreviewMissing(ph.name) from e
    d_ev, d_ang = ph.ev - ph.preview_ev, ph.angle - ph.preview_angle
    if cam:                             # ya trae su luz, su curva y su color
        d_ev, style = camera_look.by_hand(ph, style["cam"]), dict(style, lut=None, chroma=1.0)
    if abs(d_ev) > 0.01:  # aproximación: deshace la curva sRGB, cambia la exposición y la vuelve a aplicar
        lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
        a = E.tone(lin, d_ev)
    if abs(d_ang) > 0.01:
        a = E.rotate(a, d_ang)
    if style and ph.live_style:         # se entrega con el color con que se vio en directo
        style = dict(style, **{k: v for k, v in ph.live_style.items() if k not in ("look", "bw", "bw_style")})
    if style:
        a = S.apply_color(np.clip(a, 0, 1).astype(np.float32), style)
        if style.get("cube"):
            k = float(style.get("cube_strength", 1.0)) if ph.lut_strength is None else float(ph.lut_strength)
            try:
                a = L.apply(a, style["cube"], k)
            except Exception:
                pass
        if not style.get("_no_look"):
            a = E.apply_look(a, ph.look or style.get("look") or "Natural")
        if style.get("bw"):
            bws = ph.bw_style or style.get("bw_style") or "Editorial"
            if bws != E.BW_NONE:
                a = E.bw_editorial(a, seed=ph.dhash & 0xFFFFFFFF, style=bws)
    return (np.clip(a, 0, 1) * 255).astype(np.uint8)


class ThumbDelegate(QStyledItemDelegate):
    """Miniatura redondeada con estado: borde magenta al seleccionar, atenuada y con etiqueta si se descarta."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def sizeHint(self, option, index):
        return getattr(self.win, "ev_cell", None) or QSize(206, 178)      # en el marco nuevo, las columnas llenan el ancho

    def paint(self, p: QPainter, option, index):
        ph = self.win.photos[index.data(ROLE_IDX)]
        r = option.rect.adjusted(5, 5, -5, -5)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.CELL))
        p.drawRoundedRect(r, 3, 3)
        img = r.adjusted(6, 6, -6, -30)
        pm = self.win.thumb_pixmap(ph)
        if pm:
            s = pm.size().scaled(img.size(), Qt.KeepAspectRatio)
            tr = QRectF(img.x() + (img.width() - s.width()) / 2, img.y() + (img.height() - s.height()) / 2,
                        s.width(), s.height())
            path = QPainterPath()
            path.addRoundedRect(tr, 6, 6)
            p.setClipPath(path)
            p.drawPixmap(tr.toRect(), pm)
            if not ph.keep:
                p.fillRect(tr, QColor(5, 7, 15, 150))
            p.setClipping(False)
        else:
            p.setPen(QColor(T.MUTED))
            p.drawText(img, Qt.AlignCenter, "Analizando…" if self.win.worker else "Sin analizar")
        # etiquetas
        f = QFont(p.font())
        f.setPointSizeF(8)
        f.setBold(True)
        p.setFont(f)
        x = img.x() + 6
        tags = []
        if ph.error:
            tags.append(("Error", T.DANGER))
        elif ph.reviewed:  # decidida por ti en la revisión (no una propuesta)
            tags.append(("✓ Aprobada" if ph.keep else "✕ Rechazada", T.OK if ph.keep else T.DANGER))
        elif not ph.keep and ph.thumb:
            tags.append(("Descartada", T.DANGER))
        if ph.fav:
            tags.append(("★", T.ACCENT))
        if ph.warn:
            tags.append(("Revisar", T.WARN))
        for text, col in tags:
            w = p.fontMetrics().horizontalAdvance(text) + 14
            box = QRectF(x, img.y() + 6, w, 18)
            p.setPen(Qt.NoPen)
            c = QColor(col)
            c.setAlpha(230)
            p.setBrush(c)
            p.drawRoundedRect(box, 9, 9)
            p.setPen(QColor(T.either("#0B0B12", "WHITE")))
            p.drawText(box, Qt.AlignCenter, text)
            x += w + 4
        # pie: nombre y ajustes
        f.setBold(False)
        f.setPointSizeF(8.5)
        p.setFont(f)
        foot = r.adjusted(10, r.height() - 26, -10, -6)
        p.setPen(QColor(T.TEXT if ph.keep else T.MUTED))
        p.drawText(foot, Qt.AlignLeft | Qt.AlignVCenter, ph.name)
        if ph.thumb:
            p.setPen(QColor(T.MUTED))
            p.drawText(foot, Qt.AlignRight | Qt.AlignVCenter, f"{coma(ph.ev):+.1f} EV · {ph.best}")
        if sel or hover:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor((getattr(self.win, "ev_tone", "") or T.ACCENT) if sel else T.either("#3A4163", "EDGE")), 2))
            p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 3, 3)
        p.restore()


class PreviewLabel(QLabel):
    """Imagen grande con el recorte del formato elegido marcado (lo de fuera, oscurecido)."""

    def __init__(self):
        super().__init__()
        self.setObjectName("previewImage")
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.pm, self.crop, self.dim = None, None, False
        self.before = None
        self.cmp = CMP.CompareState()
        self.zoom = Z.Zoom(self)
        self.r = QRectF()

    def set_image(self, pm, crop, dim=False, before=None, message=""):
        self.pm, self.crop, self.dim, self.before, self.message = pm, crop, dim, before, message
        self.update()

    def zoom_pixmap(self):
        return self.pm

    def _area(self):
        return QRectF(self.rect()).adjusted(10, 10, -10, -10)

    def wheelEvent(self, e):
        if self.pm is not None:
            self.zoom.wheel(e.angleDelta().y(), e.position(), self._area(), self.pm.size())

    def mouseDoubleClickEvent(self, e):
        if self.pm is not None:
            self.zoom.toggle(e.position(), self._area(), self.pm.size())

    def mousePressEvent(self, e):
        if self.zoom.active and (e.button() == Qt.MiddleButton or not self.cmp.split):
            self.zoom.start_pan(e.position())
            return
        if CMP.drag(self.cmp, self.r, e.position().x(), e.position().y()):
            self.cmp.dragging = True
            self.update()

    def mouseMoveEvent(self, e):
        if self.zoom.panning:
            self.zoom.pan(e.position(), self._area(), self.pm.size())
            return self.update()
        if self.cmp.dragging and CMP.drag(self.cmp, self.r, e.position().x(), e.position().y()):
            self.update()

    def mouseReleaseEvent(self, e):
        self.zoom.end_pan()
        self.cmp.dragging = False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.BG))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        if not self.pm:
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(self.rect()).adjusted(24, 0, -24, 0), Qt.AlignCenter | Qt.TextWordWrap,
                       getattr(self, "message", "") or "Elige una foto de la rejilla")
            return
        area = self._area()
        r = self.zoom.rect(area, self.pm.size())
        self.r = r
        p.save()
        p.setClipRect(area)
        CMP.paint(p, r, self.pm, self.before, self.cmp)
        if not self.cmp.active:
            self.zoom.draw_tile(p, r)
        p.restore()
        self.zoom.draw_badge(p, area, self.pm.size())
        if self.crop and self.crop != (0.0, 0.0, 1.0, 1.0) and not self.cmp.active:
            x0, y0, x1, y1 = self.crop
            c = QRectF(r.x() + x0 * r.width(), r.y() + y0 * r.height(), (x1 - x0) * r.width(),
                       (y1 - y0) * r.height())
            outside = QPainterPath()
            outside.addRect(r)
            inner = QPainterPath()
            inner.addRect(c)
            p.fillPath(outside.subtracted(inner), QColor(5, 7, 15, 170))
            p.setPen(QPen(QColor(T.ACCENT), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(c)
            # tercios
            p.setPen(QPen(QColor(255, 255, 255, 60), 1))
            for k in (1, 2):
                p.drawLine(int(c.x() + c.width() * k / 3), int(c.y()), int(c.x() + c.width() * k / 3), int(c.bottom()))
                p.drawLine(int(c.x()), int(c.y() + c.height() * k / 3), int(c.right()), int(c.y() + c.height() * k / 3))
        if self.dim:
            p.fillRect(r, QColor(5, 7, 15, 120))


# ------------------------------------------------------------------ ventana principal

class Main(QMainWindow):
    update_found = Signal(dict, bool)  # info, comprobación pedida a mano
    recalibrated = Signal(dict)        # ajustes de sesión recalculados (p. ej. al cambiar de LUT)
    request_studio = Signal(object)    # la revisión pide retocar esta foto en Studio
    request_edits = Signal(object)     # … o retocarla en Edits
    models_status = Signal(str)        # mensajes de la descarga/carga de los modelos de IA
    faces_status = Signal(str)         # bajando el modelo de caras, o por qué no se ha podido ("" = nada que decir)
    faces_ready = Signal()             # el modelo de personas cargó tras encender «Reconocer caras»
    enh_ready = Signal(object)         # vista previa «Mejorar con IA» calculada en segundo plano

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP)
        self.setWindowIcon(QIcon(E.asset("icon.ico")))
        self.resize(1440, 900)
        self.s = QSettings(APP, APP)
        # reconocer caras (Personas): encendido de fábrica (D-348); quien lo apagó sigue con él apagado
        E.enable_faces(self.s.value("privacy/faces", True, type=bool))
        self._faces_loading = self._faces_pending = False
        self.photos, self.worker, self.filter = [], None, "all"
        self._threads: set = set()
        self._thumbs: OrderedDict[int, QPixmap] = OrderedDict()
        self.cur: E.Photo | None = None
        self.pending_update = None
        self.drive = gdrive.Drive(CFG_DIR)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.build_sidebar())
        h.addWidget(self.build_content(), 1)

        self.load()
        self.cloud_ui()
        self.busy(False)
        self.update_found.connect(self.on_update_found)
        self.upd_timer = QTimer(self)
        self.upd_timer.timeout.connect(lambda: self.check_update(False))
        self.upd_timer.start(UPDATE_EVERY_MS)
        QTimer.singleShot(1500, lambda: self.check_update(False))
        self.recalibrated.connect(self.on_recalibrated)
        self.models_status.connect(lambda t: self.status.setText(t))
        self.faces_ready.connect(self._on_faces_ready)
        self.faces_status.connect(self.people_bar.set_status)
        QTimer.singleShot(800, self.load_models)
        import events_actions
        events_actions.attach(self)  # teclas, Ctrl+K y recetas desde el registro común (actions/events.py)

    # ---------------------------------------------------------- construcción
    def build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(330)
        outer = QVBoxLayout(side)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        brand = QWidget()
        bh = QHBoxLayout(brand)
        bh.setContentsMargins(18, 18, 18, 10)
        mark = QLabel()
        mark.setPixmap(MA.picture(34))
        word = QLabel()
        word.setPixmap(MA.picture(20, True))
        bh.addWidget(mark)
        bh.addSpacing(8)
        bh.addWidget(word)
        bh.addStretch(1)
        outer.addWidget(brand)
        self.brand = brand

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        # Todos los controles de siempre siguen existiendo (guardan los ajustes: cargar, guardar y procesar no
        # cambian); a la vista solo queda lo de cada sesión, en chips. El resto, en el panel ⚙ «Ajustes».
        self.src, self.out = QLineEdit(), QLineEdit()
        self.src.setPlaceholderText("Carpeta con los RAW o JPG")
        self.out.setPlaceholderText("Salida: «Editadas» dentro de la sesión")
        self.style_cb = QComboBox()
        self.style_cb.currentTextChanged.connect(self.on_style_changed)
        self.style_info = QLabel("")
        self.style_info.setObjectName("muted")
        self.style_info.setWordWrap(True)
        self.lut_cb = QComboBox()
        self.lut_cb.setToolTip("LUT (.cube) asociados a este tipo de sesión, más los comunes.\n"
                               "Con un LUT elegido, el programa iguala la sesión y aplica el mismo LUT a todas.")
        self.lut_k = QSpinBox()
        self.lut_k.setRange(0, 100)
        self.lut_k.setSuffix(" %")
        self.lut_k.setValue(100)
        self.detected: tuple[str, dict] | None = None
        self.session_extra: dict = {}
        self._lut_loading = False
        self.lut_cb.currentIndexChanged.connect(self.on_lut_changed)
        self.lut_k.valueChanged.connect(self.on_lut_changed)
        self.reload_styles()
        self.nr = QComboBox()
        self.nr.addItems(list(E.NR_LEVELS))
        self.evc = QDoubleSpinBox()
        self.evc.setRange(-1.5, 1.5)
        self.evc.setSingleStep(0.1)
        self.evc.setSuffix(" EV")
        self.straight = QCheckBox("Enderezar")
        self.straight.setChecked(True)
        self.c_uniform = QCheckBox("Edición uniforme")
        self.c_uniform.setToolTip("Una sola curva y un solo color para todas las fotos, y el mismo brillo\n"
                                  "(sobre todo en las caras) entre fotos del mismo momento.")
        self.c_cam = QCheckBox("Look de la cámara")
        self.c_cam.setToolTip("Toma el contraste y el color del JPEG que lleva el RAW (mediana de la sesión).\n"
                              "No se usa con los estilos aprendidos, que ya llevan tu aspecto.")
        self.look_cb = QComboBox()
        self.look_cb.addItems(list(E.COLOR_LOOKS))
        self.look_cb.currentTextChanged.connect(lambda _: self.show_preview() if hasattr(self, "preview") else None)
        self.c_prof = QCheckBox("Color de la cámara")  # perfil DCP del estilo de la cámara, en todo PhootFlow
        self.c_prof.setChecked(True)
        self.c_prof.setToolTip(
            "Revela los RAW con el perfil de color del estilo que tenía la cámara al disparar cada foto\n"
            "(Estándar, Vívido, Retrato…), como se ve en su pantalla; si no se sabe, el Estándar o Adobe Standard.\n"
            "Los de blanco y negro se revelan en color (el B/N lo hace PhootFlow aparte).\n"
            "Usa los perfiles .dcp que instala el Adobe DNG Converter (gratis). Vale para Events, Studio, Edits\n"
            "y Graphics. Apagado: un color genérico, igual para todas las cámaras.")
        self._prof_name = DCP.AUTO  # un perfil fijo guardado en un ajuste se respeta mientras siga marcado
        self.c_prof.toggled.connect(lambda on: E.set_camera_profile(self.camera_profile()))
        self.c_crop = UI.as_chip(QCheckBox("Recorte inteligente"), "crop",
                                 "La entrega de cada foto con el recorte sugerido (la pareja, la pelota y quien la\n"
                                 "disputa, lo que destaca). Apagado: con la proporción de la cámara.")
        self.c_crop.setChecked(True)
        self.c_enh = UI.as_chip(QCheckBox("Mejorar con IA las que lo piden"), "wand",
                                "Tras el análisis, marca «Mejorar con IA» en las fotos blandas, con ruido o con caras\n"
                                "poco nítidas (lento: ≈1 min por foto al exportar). En la revisión se quita foto a foto.")
        self.c_portrait = UI.as_chip(QCheckBox("Retocar retratos"), "eyes",
                                     "Al exportar, las fotos con caras grandes salen con el retoque de retrato\n"
                                     "sobre su revelado: piel suavizada, volumen (dodge and burn), ojeras, dientes\n"
                                     "y ojos, en todos los formatos y en B/N. En la revisión se quita o se pone\n"
                                     "foto a foto.")
        self.c_portrait.setChecked(True)
        self.c_match = UI.as_chip(QCheckBox("Como la cámara"), "camera",
                                  "Las fotos RAW salen con la luz, el contraste y el color que les dio la cámara,\n"
                                  "y los ojos y el pelo más nítidos. Debajo sigue el RAW entero.\n"
                                  "Apagado: el revelado de antes. Cada sesión recuerda el suyo.")
        self.c_match.setChecked(True)
        self.c_match.toggled.connect(self.on_match)
        self.undereye = E.UNDEREYE_DEFAULT  # ojeras de ese retoque (lo elige «¿Cómo editar esta sesión?»)
        self.c_faces = UI.as_chip(QCheckBox("Reconocer caras (Personas)"), "eyes",
                                  "Agrupa las caras de la sesión por persona y recuerda a las que nombras en\n"
                                  "otras sesiones. Se guardan cifradas.\n" + PUI.P.NOTICE.replace(". ", ".\n"))
        self.c_faces.setChecked(E.faces_enabled())  # ajuste del equipo, no de la sesión (no va en los perfiles)
        self.c_faces.toggled.connect(self.set_faces)
        self.c_focus = QCheckBox("Desenfocadas")
        self.c_exp = QCheckBox("Mal expuestas")
        self.c_dup = QCheckBox("Repetidas")
        self.c_eyes = QCheckBox("Ojos cerrados")
        self.c_move = QCheckBox("Mover descartes")
        for w_, ic, tip in ((self.c_focus, "blur", "Descartar las desenfocadas o movidas (mira la nitidez de las caras)"),
                            (self.c_exp, "sun", "Descartar las de exposición irrecuperable"),
                            (self.c_dup, "dupes", "Casi duplicadas: deja solo la más nítida de cada ráfaga"),
                            (self.c_eyes, "eyes", "Descartar las de ojos cerrados (apagado: solo avisa)"),
                            (self.c_move, "move", "Al exportar, mover los descartes a «Descartadas» (nunca se borran)")):
            w_.setChecked(True)
            UI.as_chip(w_, ic, tip)
        for w_, ic in ((self.straight, "crop"), (self.c_uniform, "sliders"), (self.c_cam, "studio_photo"),
                       (self.c_prof, "palette")):
            UI.as_chip(w_, ic)
        self.sens = QComboBox()
        self.sens.addItems(list(E.SENS))
        self.r_orig = UI.as_chip(QCheckBox("Original"), tip="Exportar también con la proporción de la cámara")
        self.ratio_cb = {}
        for name in E.RATIOS:
            self.ratio_cb[name] = UI.as_chip(QCheckBox(name), tip=f"Exportar también en {name}")
        self.size_cb = {}
        for k, label, tip in [("max", "Máxima", "Máxima resolución"), ("2048", "2048 px", "2048 px de lado largo"),
                              ("1080", "1080 px", "1080 px de ancho (redes)")]:
            self.size_cb[k] = UI.as_chip(QCheckBox(label), tip=tip)
        import bokeh as BK
        self.bokeh_cb = QComboBox()  # regla de sesión: desenfocar el fondo de las fotos con sujeto claro
        self.bokeh_cb.addItem("No", "")
        for lv in BK.LEVELS:
            self.bokeh_cb.addItem(f"{lv} (≈{BK.LEVEL_FSTOP[lv]})", lv)
        self.bokeh_cb.setToolTip("Al exportar, desenfoca el fondo (bokeh con discos en las luces) de las fotos con un\n"
                                 "sujeto claro: retratos y parejas, no grupos grandes ni paisajes. El sujeto queda\n"
                                 "nítido. En la revisión se quita o se cambia foto a foto.")
        self.c_bw = UI.as_chip(QCheckBox("Versión B/N"), "bw",
                               "Además del color, una versión B/N de catálogo en «Entrega/Blanco y negro»: mezcla pensada para la piel,\n"
                               "contraste local, negros densos sin empastar, blancos limpios y grano fino.")
        self.bw_style_cb = QComboBox()
        self.bw_style_cb.addItems(list(E.BW_STYLES))
        self.q = QSpinBox()
        self.q.setRange(70, 100)
        self.c_exif = UI.as_chip(QCheckBox("EXIF"), "info", "Conservar EXIF (cámara, objetivo, fecha)")
        self.c_xmp = UI.as_chip(QCheckBox("XMP para Lightroom"), "sliders",
                                "Exposición, giro, recorte y reducción de ruido; los descartes como «rechazadas».\n"
                                "Nunca sobrescribe un XMP que ya exista.\n"
                                "Si dos cámaras repiten un nombre, cada foto lleva el suyo (DSC0001.ARW.xmp): "
                                "Lightroom puede no leerlos.")
        self.c_zip = UI.as_chip(QCheckBox("ZIP de originales"), "archive", "Guardar los originales en un ZIP sin pérdida")
        self.c_trash = UI.as_chip(QCheckBox("Quitar los RAW tras el ZIP"), "archive",
                                  "Libera espacio: cuando el ZIP está hecho y comprobado foto a foto (tamaño y CRC),\n"
                                  "los originales conservados van a la Papelera de reciclaje (se pueden restaurar).\n"
                                  "Las descartadas no se tocan. «Recuperar sesión» los saca del ZIP para volver a editar.")
        self.c_zip.toggled.connect(self.c_trash.setEnabled)
        self.c_del_disc = UI.as_chip(QCheckBox("Borrar las descartadas"), "trash",
                                     "Al terminar la exportación, las descartadas se borran PARA SIEMPRE (no van al ZIP\n"
                                     "ni a la Papelera), también lo que haya en «Descartadas». Se pide confirmación.")
        self.c_review = UI.as_chip(QCheckBox("Revisar antes de exportar"), "review",
                                   "Antes de exportar se abre la revisión: aprobar/rechazar, ver B/N, recortes y\n"
                                   "retocar en Studio las que no convenzan.")
        self.workers = QSpinBox()
        self.workers.setRange(1, max(1, min(8, (os.cpu_count() or 2))))
        self.workers.setToolTip("Más fotos a la vez es más rápido pero usa más memoria (≈1,5 GB por foto).")
        self.cloud = QComboBox()
        self.cloud.addItems(CLOUDS)
        self.cloud_folder = QLineEdit()
        self.cloud_btn = button("", "small")
        self.cloud_btn.clicked.connect(self.cloud_action)
        self.c_up_orig = UI.as_chip(QCheckBox("Subir también el ZIP (privado)"), "cloud")
        self.cloud.currentIndexChanged.connect(self.cloud_ui)
        self.b_upd = button("Buscar actualizaciones", "ghost")  # la acción está en el menú ⚙ de la cabecera
        self.b_upd.clicked.connect(lambda: self.check_update(True))
        self.b_upd.hide()

        # --- a la vista: sesión
        blk, bv = UI.section("Sesión")
        sess = QFrame()
        sess.setObjectName("sessionChip")
        sh = QHBoxLayout(sess)
        sh.setContentsMargins(10, 8, 6, 8)
        ic = QLabel()
        ic.setPixmap(I.pixmap("folder", 18, T.ACCENT_HOVER))
        names = QVBoxLayout()
        names.setSpacing(0)
        self.sess_name = QLabel("Sin carpeta")
        self.sess_name.setObjectName("h1")
        self.sess_meta = QLabel("Elige la carpeta de la sesión")
        self.sess_meta.setObjectName("meta")
        names.addWidget(self.sess_name)
        names.addWidget(self.sess_meta)
        b_pick = UI.icon_button("folder", "Elegir la carpeta de la sesión")
        b_pick.clicked.connect(lambda: self.pick(self.src))
        sh.addWidget(ic)
        sh.addSpacing(6)
        sh.addLayout(names, 1)
        sh.addWidget(b_pick)
        bv.addWidget(sess)
        self.src.textChanged.connect(self._session_label)
        v.addWidget(blk)
        blk.hide()  # la sesión ya se ve en el chip de la cabecera y en el título

        # --- tipo de evento (detectado solo o elegido) y look
        blk, bv = UI.section("Tipo de evento")
        self.style_chips = UI.ComboChips(self.style_cb, icon_for=I.for_style, labels={S.AUTO: "Auto"},
                                         tips={S.AUTO: "Detectarlo solo (IA local)"},
                                         label_fn=lambda t: t.replace("Mi estilo: ", "") + " ✦"
                                         if t.startswith("Mi estilo") else t.split(" / ")[0],
                                         tip_fn=lambda t: "Tu estilo aprendido" if t.startswith("Mi estilo") else t)
        bv.addWidget(self.style_chips)
        bv.addWidget(self.style_info)
        self.b_setup = button("  ¿Cómo editar esta sesión?", "ghost",
                              "Tipo, recorte, retratos, IA, desenfoque, color, descartes y qué exportar, en un\n"
                              "solo panel, con tus preconfiguraciones (Ctrl+Mayús+E)")
        self.b_setup.setIcon(I.icon("wand", 16))
        self.b_setup.clicked.connect(lambda: self.open_setup())
        bv.addWidget(self.b_setup)
        v.addWidget(blk)
        blk, bv = UI.section("Look")
        bv.addWidget(UI.ComboChips(self.look_cb))
        bv.addWidget(UI.flow([self.c_bw]))
        v.addWidget(blk)

        # --- descartar solo
        blk, bv = UI.section("Descartar automáticamente")
        bv.addWidget(UI.flow([self.c_focus, self.c_exp, self.c_dup, self.c_eyes]))
        sens = UI.ComboChips(self.sens, tips={k: f"Exigencia: {k}" for k in E.SENS})
        lab = QLabel("Exigencia")
        lab.setObjectName("meta")
        bv.addWidget(lab)
        bv.addWidget(sens)
        v.addWidget(blk)

        # --- formatos
        blk, bv = UI.section("Formatos además del sugerido")
        bv.addWidget(UI.flow([self.r_orig] + list(self.ratio_cb.values())))
        lab = QLabel("Tamaños")
        lab.setObjectName("meta")
        bv.addWidget(lab)
        bv.addWidget(UI.flow(list(self.size_cb.values())))
        v.addWidget(blk)
        v.addStretch(1)

        foot = QWidget()
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(14, 8, 14, 12)
        b_set = button("  Ajustes de la sesión", "ghost", "LUT, aprender estilo, grano, exposición, B/N, "
                                                          "Lightroom…")
        b_set.setIcon(I.icon("gear", 16))
        b_set.clicked.connect(self.open_settings)
        fh.addWidget(b_set, 1)
        outer.addWidget(foot)

        # --- panel ⚙: lo que no se toca en cada sesión
        self.sheet = UI.SideSheet(self, "Ajustes de la sesión", 420)
        c, cv = card("Ajustes guardados")
        self.preset_cb = QComboBox()
        self.preset_cb.setToolTip("Configuraciones completas: LUT, revelado, B/N, formatos, cómo exportar, nube y calidad.")
        self.preset_info = QLabel("")
        self.preset_info.setObjectName("muted")
        self.preset_info.setWordWrap(True)
        self.preset_cb.currentTextChanged.connect(self._preset_hint)
        b_apply = button("  Aplicar", "ghost", "Pone estos ajustes en la sesión abierta")
        b_apply.setIcon(I.icon("check", 16))
        b_apply.clicked.connect(lambda: self.apply_preset(self.preset_cb.currentText()))
        b_saveas = button("  Guardar como…", "ghost", "Guarda los ajustes actuales con un nombre")
        b_saveas.setIcon(I.icon("save", 16))
        b_saveas.clicked.connect(self.save_preset_as)
        self.b_preset_del = button("  Borrar", "ghost", "Borra este ajuste guardado")
        self.b_preset_del.setIcon(I.icon("trash", 16))
        self.b_preset_del.clicked.connect(self.delete_preset)
        cv.addWidget(self.preset_cb)
        cv.addWidget(self.preset_info)
        cv.addWidget(UI.flow([b_apply, b_saveas, self.b_preset_del]))
        self.sheet.add(c)
        self.preset_name = ""
        self.reload_presets()
        c, cv = card("Carpetas")
        for label, edit in (("Sesión", self.src), ("Salida", self.out)):
            row = QHBoxLayout()
            row.setSpacing(6)
            b = UI.icon_button("folder", "Elegir carpeta")
            b.clicked.connect(lambda _, e=edit: self.pick(e))
            row.addWidget(edit, 1)
            row.addWidget(b)
            cv.addWidget(QLabel(label))
            cv.addLayout(row)
        self.sheet.add(c)
        c, cv = card("LUT y estilo propio")
        row = QHBoxLayout()
        row.addWidget(self.lut_cb, 1)
        row.addWidget(self.lut_k)
        cv.addLayout(row)
        b_lut = button("  Importar LUT…", "ghost", "Añade uno o varios .cube a este tipo de sesión")
        b_lut.setIcon(I.icon("lut", 16))
        b_lut.clicked.connect(self.import_luts)
        b_learn = button("  Aprender mi estilo…", "ghost", "Crea un preset a partir de tus sesiones ya editadas")
        b_learn.setIcon(I.icon("wand", 16))
        b_learn.clicked.connect(self.learn_style)
        cv.addWidget(UI.flow([b_lut, b_learn]))
        self.sheet.add(c)
        c, cv = card("Revelado")
        cv.addWidget(labeled("Reducción de grano", self.nr))
        cv.addWidget(labeled("Compensar exposición", self.evc))
        cv.addWidget(UI.flow([self.c_match, self.straight, self.c_uniform, self.c_cam, self.c_prof]))
        self.sheet.add(c)
        c, cv = card("Blanco y negro y calidad")
        cv.addWidget(labeled("Estilo B/N", self.bw_style_cb))
        cv.addWidget(labeled("Calidad JPG", self.q))
        cv.addWidget(labeled("Fotos a la vez", self.workers))
        self.sheet.add(c)
        c, cv = card("Al exportar")
        cv.addWidget(UI.flow([self.c_review, self.c_portrait, self.c_move, self.c_exif, self.c_xmp, self.c_zip,
                              self.c_trash, self.c_del_disc]))
        cv.addWidget(labeled("Desenfocar fondo", self.bokeh_cb))
        cv.addWidget(UI.flow([self.c_crop, self.c_enh]))
        self.sheet.add(c)
        c, cv = card("Nube")
        cv.addWidget(self.cloud)
        cv.addWidget(self.cloud_folder)
        cv.addWidget(self.cloud_btn)
        cv.addWidget(UI.flow([self.c_up_orig]))
        self.sheet.add(c)
        c, cv = card("Privacidad")
        b_forget = button("  Borrar datos de caras…", "ghost",
                          "Borra los vectores de caras de esta sesión, sus nombres y las personas conocidas")
        b_forget.setIcon(I.icon("trash", 16))
        b_forget.clicked.connect(self.forget_faces)
        cv.addWidget(UI.flow([self.c_faces, b_forget]))
        self.sheet.add(c)
        self.sheet.lay.addStretch(1)
        return side

    def build_content(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 16, 0, 0)
        v.setSpacing(12)

        # aviso de actualización
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 8, 8, 8)
        self.banner_text = QLabel()
        self.b_apply = button("Actualizar y reiniciar", "primary")
        self.b_apply.clicked.connect(self.apply_update)
        b_later = button("Más tarde", "ghost")
        b_later.clicked.connect(self.banner.hide)
        bl.addWidget(self.banner_text, 1)
        bl.addWidget(b_later)
        bl.addWidget(self.b_apply)
        self.banner.hide()
        top_wrap = QVBoxLayout()
        top_wrap.setContentsMargins(0, 0, 20, 0)
        top_wrap.addWidget(self.banner)
        v.addLayout(top_wrap)

        # cabecera
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 20, 0)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.h1 = QLabel("Nueva sesión")
        self.h1.setObjectName("h1")
        self.sub = QLabel("Elige la carpeta de la sesión y pulsa «Analizar».")
        self.sub.setObjectName("muted")
        titles.addWidget(self.h1)
        titles.addWidget(self.sub)
        head.addLayout(titles, 1)
        self.b_open = UI.icon_button("open", "Abrir la carpeta de salida")
        self.b_ca = button("  Cancelar", "ghost")
        self.b_ca.setIcon(I.icon("stop", 16))
        self.b_prog = button("  Ver el progreso", "ghost", "Pasos de la exportación, fotos en curso y tiempo que queda")
        self.b_prog.setIcon(I.icon("eye", 16))
        self.b_prog.clicked.connect(self.show_progress)
        self.b_prog.hide()
        self.prog_panel = None
        self.b_an = button("  1  Analizar", "step", "Pasada rápida para revisar antes de exportar: no mueve ni borra nada")
        self.b_ex = button("  3  Exportar", "step", "Revela a resolución completa las fotos conservadas")
        self.b_auto = UI.icon_button("zap", "Procesar todo: analiza, selecciona y exporta la sesión sin parar.\n"
                                            "Si se corta, al volver a pulsarlo sigue donde se quedó.")
        self.b_an.clicked.connect(lambda: self.start_analyze(False))
        self.b_ex.clicked.connect(self.start_export)
        self.b_rev = button("  2  Revisar", "step", "Revisión una a una antes de exportar (se guarda sola)")
        for b_, ic in ((self.b_an, "scan"), (self.b_rev, "review"), (self.b_ex, "export")):
            b_.setIcon(I.icon(ic, 16))
        self.b_rev.clicked.connect(lambda: self.open_review())
        self.b_auto.clicked.connect(lambda: self.start_analyze(True))
        self.b_ca.clicked.connect(self.do_cancel)
        self.b_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.out_dir())))
        self.b_save = UI.icon_button("save", "Guardar el trabajo (Ctrl+S)", checkable=True)
        self.b_save.clicked.connect(lambda: (self.save_now(), self._save_hint()))
        head.addWidget(self.b_save)
        head.addWidget(self.b_open)
        head.addWidget(self.b_prog)
        head.addWidget(self.b_ca)
        head.addSpacing(6)
        for i_, b in enumerate((self.b_an, self.b_rev, self.b_ex)):
            if i_:
                ln = QLabel("—")
                ln.setObjectName("stepLine")
                head.addWidget(ln)
            head.addWidget(b)
        head.addSpacing(6)
        head.addWidget(self.b_auto)
        v.addLayout(head)

        # filtros + contadores
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 20, 0)
        seg = QFrame()
        seg.setObjectName("segBar")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(3, 3, 3, 3)
        sh.setSpacing(2)
        self.seg_group = QButtonGroup(self)
        self.seg_btn = {}
        for key, text in [("all", "Todas"), ("keep", "Para editar"), ("fav", "★"), ("drop", "Descartadas"),
                          ("warn", "Avisos")]:
            b = button(text, "seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _, k=key: self.set_filter(k))
            self.seg_group.addButton(b)
            self.seg_btn[key] = b
            sh.addWidget(b)
        self.seg_btn["all"].setChecked(True)
        bar.addWidget(seg)
        bar.addStretch(1)
        self.chip_keep, self.chip_drop, self.chip_warn = QLabel(), QLabel(), QLabel()  # (ocultos: ya van en los filtros)
        self.chip_keep.setObjectName("chipAccent")
        self.chip_drop.setObjectName("chip")
        self.chip_warn.setObjectName("chip")
        for c in (self.chip_keep, self.chip_drop, self.chip_warn):
            bar.addWidget(c)
        v.addLayout(bar)
        self.people_bar = PUI.PeopleBar(self)  # caras de cada persona: filtrar, nombrar y exportar sus fotos
        self.people_bar.changed.connect(self.apply_filter)
        self.people_bar.export_requested.connect(self.export_people)
        self.people_bar.backfill_requested.connect(self.find_faces)
        v.addWidget(self.people_bar)

        # rejilla + vista previa
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        self.grid = QListWidget()
        self.grid.setObjectName("grid")
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(2)
        self.grid.setMouseTracking(True)
        self.grid.setItemDelegate(ThumbDelegate(self))
        self.grid.currentRowChanged.connect(self.on_select)
        self.grid.itemDoubleClicked.connect(lambda _: self.cur and self.set_keep(not self.cur.keep))
        import library_drag as LD  # arrastrar fotos de la rejilla con la ficha de LIBRARY (rutas + MIME)
        LD.enable_drag(self.grid, lambda its: [self.photos[i.data(ROLE_IDX)].path for i in its], "events")
        split.addWidget(self.grid)
        split.addWidget(self.build_preview())
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([700, 460])
        v.addWidget(split, 1)

        # pie
        foot = QVBoxLayout()
        foot.setContentsMargins(0, 0, 20, 12)
        foot.setSpacing(6)
        self.pb = QProgressBar()
        self.pb.setTextVisible(False)
        self.status = QLabel("Listo.")
        self.status.setObjectName("muted")
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        foot.addWidget(self.pb)
        foot.addWidget(self.status)
        v.addLayout(foot)
        self.refresh_counts()
        return w

    def build_preview(self) -> QWidget:
        pane = QFrame()
        pane.setObjectName("previewPane")
        v = QVBoxLayout(pane)
        v.setContentsMargins(16, 6, 20, 12)
        v.setSpacing(10)
        self.preview = PreviewLabel()
        row = QHBoxLayout()
        lab = QLabel("Antes / después")
        lab.setObjectName("meta")
        self.cmp_bar = CMP.CompareBar()
        self.cmp_bar.changed.connect(self.set_compare)
        row.addWidget(lab)
        row.addStretch(1)
        row.addWidget(self.cmp_bar)
        v.addLayout(row)
        v.addWidget(self.preview, 1)
        self.p_title = QLabel("")
        self.p_title.setObjectName("h1")
        self.p_info = QLabel("")
        self.p_info.setObjectName("muted")
        self.p_info.setWordWrap(True)
        v.addWidget(self.p_title)
        v.addWidget(self.p_info)

        c, cv = card("Ajustes de esta foto")
        self.p_keep = QCheckBox("Conservar y editar   (P / X / espacio)")
        self.p_keep.toggled.connect(lambda on: self.set_keep(on))
        self.p_keep.hide()  # la cara visible son los dos botones de abajo
        krow = QHBoxLayout()
        self.b_keep = button("  Conservar", "chip", "Conservar y editar (P)")
        self.b_drop = button("  Descartar", "chip", "Descartar (X)")
        for b_, ic, val in ((self.b_keep, "check", True), (self.b_drop, "x", False)):
            b_.setCheckable(True)
            b_.setIcon(I.icon(ic, 16))
            b_.clicked.connect(lambda _, v_=val: self.set_keep(v_))
            krow.addWidget(b_, 1)
        self.p_keep.toggled.connect(self._keep_buttons)
        cv.addLayout(krow)
        self.p_ev = QDoubleSpinBox()
        self.p_ev.setRange(-3.0, E.EV_MAX + 1.0)
        self.p_ev.setSingleStep(0.1)
        self.p_ev.setDecimals(1)
        self.p_ev.setSuffix(" EV")
        self.p_ang = QDoubleSpinBox()
        self.p_ang.setRange(-10, 10)
        self.p_ang.setSingleStep(0.1)
        self.p_ang.setDecimals(1)
        self.p_ang.setSuffix(" °")
        self.p_fmt = QComboBox()
        self.p_ev.valueChanged.connect(self.on_photo_edit)
        self.p_ang.valueChanged.connect(self.on_photo_edit)
        self.p_fmt.currentTextChanged.connect(self.on_photo_edit)
        cv.addWidget(self.p_keep)
        er = QHBoxLayout()
        er.setSpacing(8)
        for ic, tip, w_ in (("sun", "Exposición de esta foto", self.p_ev), ("sync", "Giro (enderezar)", self.p_ang)):
            lab = QLabel()
            lab.setPixmap(I.pixmap(ic, 16))
            lab.setToolTip(tip)
            w_.setToolTip(tip)
            er.addWidget(lab)
            er.addWidget(w_, 1)
        cv.addLayout(er)
        self.p_fmt.hide()  # la cara visible son los chips de formato
        flab = QLabel("Formato")
        flab.setObjectName("meta")
        cv.addWidget(flab)
        self.p_fmt_chips = UI.ComboChips(self.p_fmt)
        cv.addWidget(self.p_fmt_chips)
        self.p_lut = QSpinBox()
        self.p_lut.setRange(0, 100)
        self.p_lut.setSuffix(" %")
        self.p_lut.setToolTip("Intensidad del LUT solo en esta foto (las demás no cambian).")
        self.p_lut.valueChanged.connect(self.on_photo_lut)
        cv.addWidget(labeled("Intensidad del LUT", self.p_lut))
        self.p_bw = QComboBox()
        self.p_bw.addItems(["Como la sesión"] + list(E.BW_STYLES) + [E.BW_NONE])
        self.p_bw.setToolTip("Estilo de blanco y negro solo para esta foto, o sin versión B/N.")
        self.p_bw.currentTextChanged.connect(self.on_photo_bw)
        cv.addWidget(labeled("Blanco y negro", self.p_bw))
        self.p_look = QComboBox()
        self.p_look.addItems(["Como la sesión"] + list(E.COLOR_LOOKS))
        self.p_look.setToolTip("Look de color solo para esta foto.")
        self.p_look.currentTextChanged.connect(self.on_photo_look)
        cv.addWidget(labeled("Look", self.p_look))
        self.p_enh = QCheckBox("Mejorar con IA")
        self.p_enh.setToolTip("Enfoca, quita ruido, restaura caras y aclara esta foto (se ve en la vista previa en unos "
                              "segundos y se exporta así). Opciones e intensidad, en la revisión (I)")
        self.p_enh.toggled.connect(self.on_photo_enhance)
        cv.addWidget(self.p_enh)
        self._enh_view: dict = {}
        self._enh_busy: set = set()
        self.enh_ready.connect(lambda _k: self.show_preview())
        v.addWidget(c)
        self.p_card = c
        c.setEnabled(False)
        return pane

    # ---------------------------------------------------------- ajustes
    def load(self):
        g = self.s.value
        # el programa arranca en blanco: la sesión se abre con «Abrir carpeta» y se recupera tal como se dejó
        self.src.setText("")
        self.out.setText("")
        self.autosave = str(g("autosave", True)).lower() in ("true", "1")
        self.dirty = False
        self._review_pos = None
        self._resume = False
        self.nr.setCurrentText(g("nr", "Normal"))
        self.sens.setCurrentText(g("sens", "Normal"))
        ratios = (g("ratios", "4:5") or "").split(",")
        for k, c in self.ratio_cb.items():
            c.setChecked(k in ratios)
        sizes = (g("sizes", "max,1080") or "").split(",")
        for k, c in self.size_cb.items():
            c.setChecked(k in sizes)
        b = lambda key, d: str(g(key, d)).lower() in ("true", "1")  # noqa: E731
        self.r_orig.setChecked(b("orig", True))
        self.c_exif.setChecked(b("exif", True))
        self.c_xmp.setChecked(b("xmp", False))
        self.c_bw.setChecked(b("bw", False))
        self.bw_style_cb.setCurrentText(g("bw_style", "Editorial"))
        EPU.set_look(self.look_cb, g("look", "Natural"), CFG_DIR)
        self.c_uniform.setChecked(b("uniform", True))
        self.c_cam.setChecked(b("cam", True))
        self.set_camera_profile(g("cam_prof", DCP.AUTO))
        self.c_eyes.setChecked(b("eyes", False))
        self.style_cb.setCurrentText(g("style", S.AUTO))
        self.c_zip.setChecked(b("zip", True))
        self.c_trash.setChecked(b("trash_orig", False))
        self.c_trash.setEnabled(self.c_zip.isChecked())
        self.c_del_disc.setChecked(b("del_disc", False))
        self.c_review.setChecked(b("review", True))
        self.c_up_orig.setChecked(b("up_orig", True))
        self.q.setValue(int(g("quality", 95)))
        self.workers.setValue(int(g("workers", min(3, max(1, (os.cpu_count() or 2) // 4)))))
        self.cloud.setCurrentIndex(int(g("cloud", 0)))
        self.cloud_folder.setText(g("cloud_folder", ""))
        self.bokeh_cb.setCurrentIndex(max(0, self.bokeh_cb.findData(g("bokeh", "") or "")))
        self.c_portrait.setChecked(b("portrait", True))
        self.c_crop.setChecked(b("crop", True))
        self.c_enh.setChecked(b("enhance", False))

    def save(self):
        st = self.settings()
        EP.keep(CFG_DIR, st.look)
        self.s.setValue("autosave", getattr(self, "autosave", True))
        for k, v in [("src", self.src.text()), ("out", self.out.text()), ("nr", st.nr), ("sens", st.sensitivity),
                     ("ratios", ",".join(st.ratios)), ("sizes", ",".join(st.sizes)),
                     ("orig", st.export_original_ratio), ("exif", st.keep_exif), ("xmp", st.write_xmp), ("bw", st.bw), ("bw_style", st.bw_style), ("look", st.look),
                     ("uniform", st.uniform), ("cam", st.camera_look), ("eyes", st.cull_eyes),
                     ("cam_prof", st.camera_profile),
                     ("style", self.style_cb.currentText()),
                     ("zip", st.archive_originals), ("trash_orig", self.c_trash.isChecked()), ("del_disc", self.c_del_disc.isChecked()), ("review", self.c_review.isChecked()), ("up_orig", self.c_up_orig.isChecked()),
                     ("quality", st.quality), ("workers", st.workers),
                     ("cloud", self.cloud.currentIndex()), ("cloud_folder", self.cloud_folder.text()),
                     ("crop", st.smart_crop), ("enhance", st.auto_enhance),
                     ("bokeh", st.bokeh), ("portrait", st.portrait)]:
            self.s.setValue(k, v)

    # ---------------------------------------------------- perfil de cámara (DCP)
    def camera_profile(self) -> str:
        return self._prof_name if self.c_prof.isChecked() else DCP.NONE

    def set_camera_profile(self, name: str):
        name = name or DCP.AUTO
        if name != DCP.NONE:
            self._prof_name = name
        self.c_prof.setChecked(name != DCP.NONE)
        E.set_camera_profile(self.camera_profile())

    def resolved_style(self) -> tuple[str, dict]:
        name = self.style_cb.currentText()
        if name == S.AUTO:
            return self.detected if self.detected else (S.AUTO, {})
        return name, dict(S.all_styles(CFG_DIR).get(name, S.BASE))

    def settings(self) -> E.Settings:
        style_name, style = self.resolved_style()
        ratios = [k for k, c in self.ratio_cb.items() if c.isChecked()]
        ratios += [r for r in style.get("formats", []) if r in E.RATIOS and r not in ratios]
        cube = self.lut_cb.currentData() if hasattr(self, "lut_cb") else None
        if cube:
            style = dict(style, cube=cube, cube_strength=self.lut_k.value() / 100)
        auto = self.style_cb.currentText() == S.AUTO          # lo detectado puede cambiar solo: cuenta que es automático
        adj = {k: v for k, v in (getattr(self, "session_adj", None) or {}).items() if v}
        sig = json.dumps([S.AUTO if auto else [style_name, style], cube, cube and self.lut_k.value(), adj], sort_keys=True, default=str)
        if self.session_extra and bool(self.session_extra.get("_cube")) == bool(cube):
            style = dict(style, **{k: v for k, v in self.session_extra.items() if k != "_cube"})
        return E.Settings(style=style, style_name=style_name, style_sig=sig,
            uniform=self.c_uniform.isChecked(), camera_look=self.c_cam.isChecked(),
            camera_profile=self.camera_profile(), cull_eyes=self.c_eyes.isChecked(),
            nr=self.nr.currentText(), straighten=self.straight.isChecked(), ev_comp=self.evc.value(),
            cull_focus=self.c_focus.isChecked(), cull_exposure=self.c_exp.isChecked(),
            cull_dupes=self.c_dup.isChecked(), sensitivity=self.sens.currentText(),
            ratios=ratios,
            export_original_ratio=self.r_orig.isChecked(),
            sizes=[k for k, c in self.size_cb.items() if c.isChecked()] or ["max"],
            quality=self.q.value(), move_discards=self.c_move.isChecked(),
            archive_originals=self.c_zip.isChecked(),
            trash_originals=self.c_zip.isChecked() and self.c_trash.isChecked(),
            delete_discards=self.c_del_disc.isChecked(), keep_exif=self.c_exif.isChecked(),
            write_xmp=self.c_xmp.isChecked(), workers=self.workers.value(), bw=self.c_bw.isChecked(),
            bw_style=self.bw_style_cb.currentText(), look=EPU.look_of(self.look_cb),
            bokeh=self.bokeh_cb.currentData() or "", portrait=self.c_portrait.isChecked(),
            undereye=self.undereye, smart_crop=self.c_crop.isChecked(), auto_enhance=self.c_enh.isChecked(),
            camera_match=self.c_match.isChecked(), feature_sharp=self.c_match.isChecked(),
            cache_dir=os.path.join(work_dir(self.out_dir()), "previas"), resume=True)

    # ---------------------------------------------------- ajustes guardados
    def snapshot(self) -> dict:
        """Los ajustes de la sesión tal como están en la ventana (las claves de `session_presets.KEYS`)."""
        return {
            "style": self.style_cb.currentText(), "look": EPU.look_of(self.look_cb),
            "nr": self.nr.currentText(), "evc": round(self.evc.value(), 2), "straight": self.straight.isChecked(),
            "uniform": self.c_uniform.isChecked(), "cam": self.c_cam.isChecked(),
            "focus": self.c_focus.isChecked(), "exp": self.c_exp.isChecked(), "dup": self.c_dup.isChecked(),
            "eyes": self.c_eyes.isChecked(), "sens": self.sens.currentText(),
            "ratios": [k for k, c in self.ratio_cb.items() if c.isChecked()],
            "sizes": [k for k, c in self.size_cb.items() if c.isChecked()], "orig": self.r_orig.isChecked(),
            "bw": self.c_bw.isChecked(), "bw_style": self.bw_style_cb.currentText(), "quality": self.q.value(),
            "workers": self.workers.value(), "review": self.c_review.isChecked(), "move": self.c_move.isChecked(),
            "exif": self.c_exif.isChecked(), "xmp": self.c_xmp.isChecked(), "zip": self.c_zip.isChecked(),
            "trash_orig": self.c_trash.isChecked(), "del_disc": self.c_del_disc.isChecked(),
            "cloud": self.cloud.currentIndex(), "cloud_folder": self.cloud_folder.text(),
            "up_orig": self.c_up_orig.isChecked(), "portrait": self.c_portrait.isChecked(),
            "undereye": self.undereye, "cam_match": self.c_match.isChecked(),
            "lut": self.lut_cb.currentData() or "", "lutk": self.lut_k.value(),
            "cam_prof": self.camera_profile(), "bokeh": self.bokeh_cb.currentData() or "",
            "crop": self.c_crop.isChecked(), "enhance": self.c_enh.isChecked()}

    def apply_snapshot(self, d: dict):
        """Pone en la ventana los ajustes de `d`; las claves que no trae se quedan como están."""
        checks = {"straight": self.straight, "uniform": self.c_uniform, "cam": self.c_cam, "focus": self.c_focus,
                  "exp": self.c_exp, "dup": self.c_dup, "eyes": self.c_eyes, "orig": self.r_orig, "bw": self.c_bw,
                  "review": self.c_review, "move": self.c_move, "exif": self.c_exif, "xmp": self.c_xmp,
                  "zip": self.c_zip, "trash_orig": self.c_trash, "del_disc": self.c_del_disc,
                  "up_orig": self.c_up_orig, "portrait": self.c_portrait}
        checks.update(crop=self.c_crop, enhance=self.c_enh)
        if d.get("look"):
            EPU.set_look(self.look_cb, str(d["look"]), CFG_DIR)
        combos = {"nr": self.nr, "sens": self.sens, "bw_style": self.bw_style_cb}
        if "style" in d and self.style_cb.findText(d["style"]) >= 0:
            self.style_cb.setCurrentText(d["style"])  # antes que el LUT: cambia la lista de LUT
        for k, cb in combos.items():
            if k in d and cb.findText(str(d[k])) >= 0:
                cb.setCurrentText(str(d[k]))
        for k, w_ in checks.items():
            if k in d:
                w_.setChecked(bool(d[k]))
        if d.get("undereye") in E.UNDEREYE_LEVELS:
            self.undereye = d["undereye"]
        if "ratios" in d:
            for k, c in self.ratio_cb.items():
                c.setChecked(k in d["ratios"])
        if "sizes" in d:
            for k, c in self.size_cb.items():
                c.setChecked(k in (d["sizes"] or ["max"]))
        for k, sp in (("evc", self.evc), ("quality", self.q), ("workers", self.workers), ("lutk", self.lut_k)):
            if k in d:
                try:
                    sp.setValue(type(sp.value())(d[k]))
                except (TypeError, ValueError):
                    pass
        if d.get("cam_prof"):
            self.set_camera_profile(str(d["cam_prof"]))
        if "bokeh" in d:
            self.bokeh_cb.setCurrentIndex(max(0, self.bokeh_cb.findData(d["bokeh"] or "")))
        if "cloud" in d:
            self.cloud.setCurrentIndex(max(0, min(len(CLOUDS) - 1, int(d["cloud"] or 0))))
        if "cloud_folder" in d:
            self.cloud_folder.setText(str(d["cloud_folder"] or ""))
        if "lut" in d:
            want = d["lut"] or None
            idx = self.lut_cb.findData(want) if want else 0
            if idx < 0 and want and os.path.isfile(want):
                self.lut_cb.addItem(os.path.splitext(os.path.basename(want))[0], want)
                idx = self.lut_cb.count() - 1
            if idx >= 0:
                self.lut_cb.setCurrentIndex(idx)
        self.c_trash.setEnabled(self.c_zip.isChecked())
        self.cloud_ui()
        self.save()

    def reload_presets(self, select: str = ""):
        cur = select or self.preset_cb.currentText()
        self.preset_cb.blockSignals(True)
        self.preset_cb.clear()
        self.preset_cb.addItems(list(SP.all_presets(CFG_DIR)))
        if cur and self.preset_cb.findText(cur) >= 0:
            self.preset_cb.setCurrentText(cur)
        self.preset_cb.blockSignals(False)
        self._preset_hint(self.preset_cb.currentText())

    def _preset_hint(self, name: str):
        p = SP.all_presets(CFG_DIR).get(name)
        mine = SP.is_user(CFG_DIR, name)
        self.preset_info.setText((SP.describe(p) if p else "") +
                                 (" (tuyo)" if mine and name not in SP.BUILTIN else
                                  " (predefinido, modificado por ti)" if mine else ""))
        self.b_preset_del.setEnabled(mine)
        self.b_preset_del.setText("  Volver al original" if mine and name in SP.BUILTIN else "  Borrar")

    def apply_preset(self, name: str) -> bool:
        p = SP.all_presets(CFG_DIR).get(name)
        if not p:
            return False
        self.apply_snapshot(p)
        self.preset_name = name
        self.save_session_settings()
        self.status.setText(f"Ajustes «{name}» aplicados a la sesión.")
        return True

    def save_preset_as(self):
        name, ok = QInputDialog.getText(self, APP, "Nombre de estos ajustes (p. ej. «Bodas con LUT cálido»):",
                                        text=self.preset_name or self.preset_cb.currentText())
        name = (name or "").strip()
        if not ok or not name:
            return
        if name in SP.all_presets(CFG_DIR) and QMessageBox.question(
                self, APP, f"Ya hay unos ajustes «{name}». ¿Sustituirlos?") != QMessageBox.Yes:
            return
        try:
            SP.save_preset(CFG_DIR, name, self.snapshot())
        except (OSError, ValueError) as e:
            return QMessageBox.warning(self, APP, f"No se pudo guardar: {claro(e)}")
        self.preset_name = name
        self.reload_presets(name)
        self.save_session_settings()
        self.status.setText(f"Ajustes guardados como «{name}».")

    def delete_preset(self):
        name = self.preset_cb.currentText()
        if not SP.is_user(CFG_DIR, name):
            return
        txt = (f"¿Devolver «{name}» a como venía?" if name in SP.BUILTIN else f"¿Borrar los ajustes «{name}»?")
        if QMessageBox.question(self, APP, txt) != QMessageBox.Yes:
            return
        SP.delete_preset(CFG_DIR, name)
        self.reload_presets(name if name in SP.BUILTIN else "")

    def save_session_settings(self):
        """Deja en la sesión los ajustes con los que se trabaja (se recuperan al volver a abrirla)."""
        if not os.path.isdir(self.src.text().strip()):
            return
        try:
            SP.save_for_session(work_dir(self.out_dir()), self.snapshot(), self.preset_name)
        except OSError:
            pass

    def out_dir(self) -> str:
        return self.out.text().strip() or os.path.join(self.src.text().strip(), "Editadas")

    def pick(self, edit):
        d = QFileDialog.getExistingDirectory(self, "Elegir carpeta", edit.text())
        if d:
            edit.setText(os.path.normpath(d))

    # ------------------------------------------------------------- estilos
    def reload_styles(self, select: str = ""):
        cur = select or self.style_cb.currentText()
        self.style_cb.blockSignals(True)
        self.style_cb.clear()
        self.style_cb.addItems([S.AUTO] + list(S.all_styles(CFG_DIR)))
        self.style_cb.setCurrentText(cur if cur else S.AUTO)
        self.style_cb.blockSignals(False)
        self.on_style_changed(self.style_cb.currentText())

    def lut_kind(self) -> str:
        name = self.style_cb.currentText()
        if name == S.AUTO:
            return self.detected[0] if self.detected else L.COMMON
        if name.startswith("Mi estilo: "):
            return S.all_styles(CFG_DIR).get(name, {}).get("_base") or L.COMMON
        return name

    def reload_luts(self):
        kind = self.lut_kind()
        self._lut_loading = True
        self.lut_cb.clear()
        self.lut_cb.addItem("Sin LUT", None)
        for label, path in L.available(CFG_DIR, kind):
            self.lut_cb.addItem(label, path)
        want = self.s.value(f"lut/{L.folder_name(kind)}", "")
        idx = self.lut_cb.findData(want) if want else 0
        self.lut_cb.setCurrentIndex(max(0, idx))
        self.lut_k.setValue(int(self.s.value(f"lutk/{L.folder_name(kind)}", 100)))
        self.lut_k.setEnabled(self.lut_cb.currentData() is not None)
        self._lut_loading = False

    def import_luts(self):
        kind = self.lut_kind()
        files, _ = QFileDialog.getOpenFileNames(self, f"LUT para «{kind}»", "", "LUT (*.cube)")
        if not files:
            return
        try:
            done = L.import_luts(CFG_DIR, kind, files)
        except Exception as e:
            return QMessageBox.warning(self, APP, f"No se pudo importar: {claro(e)}")
        self.reload_luts()
        self.lut_cb.setCurrentIndex(max(0, self.lut_cb.findData(done[-1])))
        self.status.setText(f"{len(done)} LUT añadidos a «{kind}».")

    def on_lut_changed(self, *_):
        if self._lut_loading:
            return
        kind = L.folder_name(self.lut_kind())
        self.s.setValue(f"lut/{kind}", self.lut_cb.currentData() or "")
        self.s.setValue(f"lutk/{kind}", self.lut_k.value())
        self.lut_k.setEnabled(self.lut_cb.currentData() is not None)
        self.recalibrate()

    def on_match(self, on: bool):
        """«Como la cámara» encendido o apagado con la sesión abierta: cambia el revelado de todas."""
        if not any(p.thumb for p in self.photos):
            return
        if self.worker:                 # trabajando: se queda como estaba
            self.c_match.blockSignals(True)
            self.c_match.setChecked(not on)
            self.c_match.blockSignals(False)
            self.status.setText("Espera a que acabe para cambiar «Como la cámara».")
            return
        E.redo_exports(self.out_dir())  # lo exportado llevaba el otro color: se vuelve a exportar
        self.session_extra = {}
        self.run(Worker("look", self.photos, self.settings(), self.src.text().strip(), self.out_dir()))

    def recalibrate(self):
        """Recalcula los ajustes únicos de la sesión (y el aviso «Revisar LUT») sin bloquear la ventana."""
        if not any(p.thumb for p in self.photos) or self.worker:
            return self.show_preview() if hasattr(self, "preview") else None
        saved, self.session_extra = self.session_extra, {}
        st = self.settings()
        self.session_extra = saved
        self.status.setText("Recalculando la sesión con el nuevo ajuste…")

        def job():
            extra = E.calibrate_session(self.photos, st)
            if extra.get("cam"):
                import camera_look
                camera_look.previews(self.photos, E.replace_style(st, extra), st.workers)
            extra["_cube"] = st.style.get("cube") or ""
            self.recalibrated.emit(extra)

        threading.Thread(target=job, daemon=True).start()

    def on_recalibrated(self, extra):
        self.session_extra = extra
        n = sum(1 for p in self.photos if E.LUT_WARN in p.warn)
        self.status.setText("Sesión recalculada." + (f" {n} fotos a revisar con el LUT (filtro «Avisos»)." if n else ""))
        self.refresh_counts()
        self.apply_filter()
        self.grid.viewport().update()
        if self.grid.currentRow() >= 0:
            self.on_select(self.grid.currentRow())

    def load_models(self):
        """Carga (y la primera vez descarga) los modelos de IA en segundo plano: ojos cerrados (3,6 MB)
        y tipo de evento (89 MB). Si no hay red, la app usa los métodos sin IA."""
        model_dir = os.path.join(CFG_DIR, "modelos")

        def say(text):
            try:               # cerrar PhootFlow mientras carga: la ventana ya no está y el aviso no tiene a quién ir
                self.models_status.emit(text)
            except (RuntimeError, TypeError):
                pass

        def prog(a, b):
            if b:
                say(f"Descargando el modelo de IA de tipo de evento ({a * 100 // b} %)…")

        def job():
            ensure_extras()
            E.setup_eyes(model_dir)
            import masks as M
            M.configure(model_dir)
            E.setup_scene_ai(model_dir, prog)
            E.setup_detector(model_dir, lambda a, b: b and say(
                f"Descargando el modelo de IA de recorte ({a * 100 // b} %)…"))
            import people as PE
            if E.faces_enabled() and os.path.exists(os.path.join(model_dir, PE.MODEL_FILE)):
                E.setup_faces(model_dir)     # si no está, se baja la primera vez que hace falta (`need_faces`)
            bits = ["ojos cerrados" if E.EYES["ready"] else "", "tipo de evento" if E.AI["ready"] else "",
                    "recorte inteligente" if E.DET["ready"] else "", "personas" if E.FACES["ready"] and E.faces_enabled() else ""]
            bits = [b for b in bits if b]
            say("IA lista: " + ", ".join(bits[:-1]) + (" y " if len(bits) > 1 else "") + bits[-1] + "." if bits else
                "IA no disponible (sin conexión la primera vez): se usan los métodos clásicos.")

        threading.Thread(target=job, daemon=True).start()

    def need_faces(self):
        """Hacen falta las caras (se va a analizar, o se pide buscarlas): si falta el modelo, se baja en segundo plano y se
        dice. Mientras tanto todo lo demás sigue; al llegar se miran las fotos que falten."""
        if not E.faces_enabled() or E.FACES["ready"] or self._faces_loading:
            return
        self._faces_loading = True
        self.faces_status.emit("Preparando el reconocimiento de caras…")

        def say(a, b):
            if b:
                self.faces_status.emit(f"Bajando lo que hace falta para reconocer caras (39 MB, solo esta vez): "
                                       f"{a * 100 // b} %. Puedes seguir trabajando.")

        def job():
            try:
                ok = E.setup_faces(os.path.join(CFG_DIR, "modelos"), say)
                self._faces_loading = False
                if ok:
                    self.faces_status.emit("")
                    self.faces_ready.emit()
                else:
                    self.faces_status.emit("No se ha podido bajar lo que hace falta para reconocer caras. Todo lo demás "
                                           "funciona; se intentará otra vez en el próximo análisis.")
            except RuntimeError:           # se ha cerrado la ventana mientras bajaba
                pass

        threading.Thread(target=job, daemon=True).start()

    def _on_faces_ready(self):
        """El modelo ya está: las fotos analizadas sin caras se miran ahora o, si hay algo en marcha, al acabar."""
        if self.worker:
            self._faces_pending = True
        elif any(p.thumb and not p.error and not p.people for p in self.photos):
            self.find_faces()

    # ---------------------------------------------------------- privacidad: reconocer caras
    def set_faces(self, on: bool):
        """Encender o apagar «Reconocer caras (Personas)» en todo PhootFlow (ajuste del equipo)."""
        E.enable_faces(on)
        self.s.setValue("privacy/faces", bool(on))
        if not on:
            self.people_bar.rebuild()
            self.apply_filter()
            self.status.setText("Reconocer caras, apagado: no se calcularán más. Lo ya guardado se borra en "
                                "Ajustes › Privacidad › «Borrar datos de caras».")
            return
        self.status.setText("Reconocer caras, encendido.")
        self.people_bar.rebuild()
        if E.FACES["ready"]:
            self._on_faces_ready()       # busca las caras de la sesión abierta, si la hay
        elif self.photos:
            self.need_faces()

    def forget_faces(self):
        """Borra los datos de caras: vectores de esta sesión, sus nombres (personas.json) y personas conocidas."""
        import people as PE
        n_ph = sum(1 for p in self.photos if p.people)
        known = os.path.exists(PE.library_path())
        if QMessageBox.question(
                self, "Borrar datos de caras",
                f"Se borrarán las caras para reconocer personas de esta sesión ({n_ph} fotos), los nombres que "
                f"les pusiste y {'todas las personas conocidas de otras sesiones' if known else 'nada más'}.\n\n"
                "Las fotos, los recortes y la revisión no se tocan. No se puede deshacer."
                + (" Si no lo apagas, las caras se volverán a mirar la próxima vez que analices."
                   if E.faces_enabled() else "") + " ¿Borrar?") \
                != QMessageBox.Yes:
            return
        E.forget_faces(self.photos)
        msgs = []
        try:
            if self.out_dir():
                wd = work_dir(self.out_dir())
                if n_ph and os.path.isdir(wd):
                    E.save_session(self.photos, self.settings(), wd)
                PE.forget_session(wd)
            if PE.forget_all():
                msgs.append("personas conocidas")
        except OSError as e:
            return self.status.setText(f"No se pudo borrar todo: {claro(e)}")
        self.people_bar.rebuild()
        self.apply_filter()
        self.status.setText(f"Datos de caras borrados ({n_ph} fotos" + (", " + ", ".join(msgs) if msgs else "")
                            + ").")

    def on_style_changed(self, name):
        if name == S.AUTO:
            if self.detected:
                self.style_info.setText(f"Detectado: {self.detected[0]} — {S.describe(self.detected[1])}")
            else:
                self.style_info.setText("Se detecta al analizar (boda, fiesta, discoteca, deporte…). "
                                        "Si lo sabes, elígelo tú.")
        else:
            self.style_info.setText(S.describe(S.all_styles(CFG_DIR).get(name, S.BASE)))
        if hasattr(self, "lut_cb"):
            self.reload_luts()
            if not self._lut_loading:
                self.recalibrate()

    def on_scene(self, name, params):
        self.detected = (name, params)
        self.style_info.setText(f"Detectado: {name} — {S.describe(params)}")
        if self.style_cb.currentText() == S.AUTO:
            self.reload_luts()

    def learn_style(self):
        dlg = LearnDialog(self)
        dlg.exec()
        if dlg.result_name:
            self.reload_styles(dlg.result_name)

    # ------------------------------------------------------------- nube
    def cloud_ui(self):
        k = self.cloud.currentIndex()
        for w in (self.cloud_folder, self.cloud_btn, self.c_up_orig):
            w.setVisible(k > 0)
        if k == 1:
            self.cloud_folder.setPlaceholderText("Opcional · vacío = PhootFlow › Entregas en tu Drive")
            self.cloud_btn.setText("Drive conectado ✓ (desconectar)" if self.drive.connected()
                                   else "Conectar Google Drive…")
        elif k == 2:
            self.cloud_folder.setPlaceholderText("Carpeta que Amazon Photos (u otra app) sube sola")
            self.cloud_btn.setText("Elegir carpeta…")

    def cloud_action(self):
        if self.cloud.currentIndex() == 2:
            return self.pick(self.cloud_folder)
        try:
            if self.drive.connected():
                self.drive.disconnect()
            else:
                if not self.drive.has_client():
                    dlg = DriveSetupDialog(self)
                    if dlg.exec() != QDialog.Accepted or not dlg.path:
                        return
                    self.drive.install_client(dlg.path)
                self.status.setText("Autoriza el acceso en el navegador que se acaba de abrir…")
                QApplication.processEvents()
                self.drive.connect()
                self.status.setText("Google Drive conectado.")
        except Exception as e:
            QMessageBox.warning(self, APP, claro(e))
        self.cloud_ui()

    # ---------------------------------------------------------- rejilla y vista previa
    def thumb_pixmap(self, ph: E.Photo):
        if not ph.thumb:
            return None
        key = id(ph)
        pm = self._thumbs.get(key)
        if pm is None:
            pm = QPixmap()
            import camera_look
            cam = camera_look.shown(ph, self.session_extra, mini=True)
            if not cam or not pm.load(cam):
                pm.loadFromData(QByteArray(ph.thumb))
            pm = pm.scaled(196, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._thumbs[key] = pm
            if len(self._thumbs) > THUMB_CACHE:
                self._thumbs.popitem(last=False)
        else:
            self._thumbs.move_to_end(key)
        return pm

    def visible(self, ph: E.Photo) -> bool:
        return {"all": True, "keep": ph.keep, "fav": ph.fav, "drop": not ph.keep and bool(ph.thumb or ph.error),
                "warn": bool(ph.warn)}[self.filter] and self.people_bar.match(ph)

    def set_filter(self, key):
        self.filter = key
        self.apply_filter()

    def apply_filter(self):
        for row in range(self.grid.count()):
            it = self.grid.item(row)
            it.setHidden(not self.visible(self.photos[it.data(ROLE_IDX)]))

    def fill_grid(self):
        self._thumbs.clear()
        self.grid.blockSignals(True)      # al vaciarla «elige» fotos de la sesión de antes, que ya no están
        self.grid.clear()
        self.grid.blockSignals(False)
        for i, ph in enumerate(self.photos):
            it = QListWidgetItem()
            it.setData(ROLE_IDX, i)
            it.setSizeHint(QSize(206, 178))
            it.setToolTip(os.path.basename(ph.path))
            self.grid.addItem(it)
        self.refresh_counts()
        self.people_bar.rebuild()

    def refresh_counts(self):
        t = getattr(self, "_counts_timer", None)
        if t is not None:
            t.stop()                                     # esta cuenta ya vale por la que estaba en espera
        done = [p for p in self.photos if p.thumb or p.error]
        keep = sum(p.keep for p in done)
        warn = sum(1 for p in done if p.warn)
        for c in (self.chip_keep, self.chip_drop, self.chip_warn):
            c.hide()
        fav = sum(1 for p in done if p.fav)
        n = {"all": len(self.photos), "keep": keep, "fav": fav, "drop": len(done) - keep, "warn": warn}
        for k, t in (("all", "Todas"), ("keep", "Para editar"), ("fav", "★"), ("drop", "Descartadas"),
                     ("warn", "Avisos")):
            self.seg_btn[k].setText(f"{t}  {n[k]}" if self.photos else t)
        self.update_steps()

    def update_steps(self):
        """Pasos de la sesión: el siguiente se ilumina; los hechos, en verde."""
        analyzed = any(p.thumb for p in self.photos)
        reviewed = analyzed and any(p.reviewed for p in self.photos)
        state = {self.b_an: "stepDone" if analyzed else "stepNext",
                 self.b_rev: "stepDone" if reviewed else ("stepNext" if analyzed else "step"),
                 self.b_ex: "stepNext" if reviewed else "step"}
        shown = [p for p in self.photos if p.thumb and not p.error]
        half = reviewed and any(not p.reviewed for p in shown)
        self.b_rev.setText("  2  Seguir revisando" if half else "  2  Revisar")
        for b_, name in state.items():
            if b_.objectName() != name:
                b_.setObjectName(name)
                b_.style().unpolish(b_)
                b_.style().polish(b_)

    def _session_label(self, path):
        path = (path or "").strip()
        self.sess_name.setText(os.path.basename(path.rstrip("\\/")) or "Sin carpeta")
        n = len(self.photos)
        self.sess_meta.setText((f"{n} fotos · " if n else "") + (path if len(path) < 42 else "…" + path[-40:])
                               if path else "Elige la carpeta de la sesión")
        self.sess_name.setToolTip(path)

    def _keep_buttons(self, on):
        self.b_keep.setChecked(bool(on))
        self.b_drop.setChecked(not on)


    def open_setup(self, start: bool = False) -> bool:
        """«¿Cómo quieres editar esta sesión?»: todo lo que se aplica a la sesión entera, con las
        preconfiguraciones a mano. `start`: al elegir la carpeta (el botón principal analiza)."""
        import session_setup_ui as SSUI
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, APP, "Espera a que termine el trabajo en curso.")
            return False
        before = self.snapshot()
        dlg = SSUI.SessionSetupDialog(self, CFG_DIR, start, CLOUDS)
        if dlg.exec() != QDialog.Accepted:
            return False
        self.apply_setup(dlg.values(), dlg.preset_name, before)
        if start:
            self.start_analyze(False)
        return True

    def apply_setup(self, values: dict, preset: str = "", before: dict | None = None):
        """Pone en Events lo elegido en el panel y, si la sesión ya está analizada, rehace al momento lo que
        depende de ello (recorte de entrega y «Mejorar con IA» en las no revisadas)."""
        before = before or self.snapshot()
        self.apply_snapshot(values)
        self.preset_name = preset
        if preset:
            self.reload_presets(preset)
        self.save_session_settings()
        self.s.setValue("setup/preset", preset)
        if any(p.thumb for p in self.photos):
            if values.get("crop", True) and not before.get("crop", True):
                name = self.resolved_style()[0]
                E.smart_crops(self.photos, name if name in S.PRESETS else S.detect_scene(self.photos)[0])
            st = self.settings()
            _, n_enh = SSU.apply_rules(self.photos, st.smart_crop, st.auto_enhance)
            self.grid.viewport().update()
            if self.cur is not None:
                self.show_preview()
            self.status.setText("Cambios aplicados a la sesión." +
                                (f" {n_enh} fotos marcadas para «Mejorar con IA»." if n_enh else ""))
        else:
            self.status.setText("Listo: pulsa «1 Analizar» cuando quieras empezar.")
    def open_settings(self):
        self.sheet.open_at(self, "left")

    def on_select(self, row):
        if row < 0 or row >= self.grid.count():
            return
        self.cur = self.photos[self.grid.item(row).data(ROLE_IDX)]
        ph = self.cur
        self.p_title.setText(ph.name)
        bits = []
        if ph.thumb:
            bits.append(f"{ph.faces} cara(s)")
            bits.append(f"nitidez {coma(ph.sharp):.3f}")
        state = ph.error or ph.reason or ("Para editar" if ph.thumb else "Sin analizar")
        info = " · ".join(bits)
        shot = E.shot_info(ph)
        lines = [f"{state}{'  —  ' + info if info else ''}"]
        if shot.get("fecha"):
            lines.append(f"📅 {shot['fecha']}  ·  {shot.get('hora', '')}")
        gear = " · ".join(shot[k] for k in ("camara", "objetivo") if k in shot)
        if gear:
            lines.append(f"📷 {gear}")
        params = " · ".join(shot[k] for k in ("velocidad", "apertura", "iso", "focal") if k in shot)
        if params:
            lines.append(params)
        if ph.warn:
            lines.append(f"⚠ {ph.warn}")
        self.p_info.setText("\n".join(lines))
        for w in (self.p_keep, self.p_ev, self.p_ang, self.p_fmt, self.p_lut, self.p_bw, self.p_look, self.p_enh):
            w.blockSignals(True)
        self.p_enh.setChecked(bool(ph.enhance))
        self.p_enh.setText("Mejorar con IA" + (f" (sugerido: {E.fix_text(ph)})" if ph.fix else ""))
        EPU.set_look(self.p_look, ph.look or "Como la sesión")
        self.p_bw.setCurrentText(ph.bw_style or "Como la sesión")
        has_lut = self.lut_cb.currentData() is not None
        self.p_lut.setEnabled(has_lut)
        self.p_lut.setValue(int(round(100 * (ph.lut_strength if ph.lut_strength is not None
                                             else self.lut_k.value() / 100))))
        self.p_keep.setChecked(ph.keep)
        self._keep_buttons(ph.keep)
        self.p_ev.setValue(ph.ev)
        self.p_ang.setValue(ph.angle)
        self._p_shown = (self.p_ev.value(), self.p_ang.value())     # con un decimal y dentro de su margen
        self.p_fmt.clear()
        self.p_fmt.addItems(list(ph.crops) or ["Original"])
        self.p_fmt.setCurrentText(ph.best)
        why = f"Recorte: {ph.best}" + (" (sugerido)" if ph.best == E.suggested_crop(ph) else "") + "".join(
            f"\n• {r}: {w}" for r, w in E.crop_rules(ph))
        self.p_fmt.setToolTip(why)
        self.p_fmt_chips.setToolTip(why)
        self.p_fmt_chips.rebuild()  # (con las señales bloqueadas, los chips no se enteran solos)
        for w in (self.p_keep, self.p_ev, self.p_ang, self.p_fmt, self.p_lut, self.p_bw, self.p_look, self.p_enh):
            w.blockSignals(False)
        self.p_card.setEnabled(bool(ph.thumb) and not ph.error and not self.worker)
        self.show_preview()

    def convert_to_vector(self):
        """La foto que se está viendo → diálogo común «Convertir en vector» (silueta, ilustración… para álbumes y
        recuerdos). Usa su JPG de Entrega si ya está exportada; si no, la vista con la edición de la sesión. Aparte
        del flujo de Events: no cambia el análisis, la revisión ni la exportación."""
        ph = self.cur
        if not ph:
            QMessageBox.information(self, "Convertir en vector", "Elige primero una foto de la sesión.")
            return
        import vectorize_ui as VU
        from ai_core.vectorize import profiles as VP
        st = self.settings()
        done = E.delivery_path(self.out_dir(), ph.name, E.delivery_size(st.sizes), False, st.sizes)
        if os.path.exists(done):
            src = done
        elif (ph.preview or ph.preview_path) and (not ph.preview_path or os.path.exists(ph.preview_path)):
            src = render_preview(ph, st.style)
        else:
            src = ph.path  # sin analizar: el original (el motor revela el RAW)
        VU.convert_to_vector(self, src, "events", (), name=ph.name, origin={"path": ph.path},
                             profile=VP.SILHOUETTE if ph.faces else VP.FLAT)

    def show_preview(self):
        ph = self.cur
        if not ph or not (ph.preview or ph.preview_path):
            pm = self.thumb_pixmap(ph) if ph else None
            return self.preview.set_image(pm, None)
        try:
            arr = render_preview(ph, self.settings().style)
        except PreviewMissing as e:
            return self.preview.set_image(None, None, message=str(e))
        before = np_to_pixmap(render_before(ph)) if self.preview.cmp.active else None
        if ph.enhance:
            e = self._enhanced_preview(ph, arr)
            if e is not None:
                if self.preview.cmp.active:  # antes/después: la misma edición sin la IA
                    before = np_to_pixmap(E.cv2.resize(arr, (e.shape[1], e.shape[0]), interpolation=E.cv2.INTER_AREA))
                arr = e
        pm = np_to_pixmap(arr)
        self.preview.set_image(pm, ph.crops.get(ph.best), dim=not ph.keep, before=before)
        style = self.settings().style
        self.preview.zoom.reset(key=(ph.path, round(ph.ev, 2), round(ph.angle, 2), ph.look, ph.bw_style,
                                     str(sorted((k, str(v)) for k, v in style.items() if k != "lut"))[:400],
                                     str(sorted(ph.enhance.items()))),
                                full_size=E.full_size(ph.path))
        self.preview.zoom.provider = lambda box, ph=ph: self._enh_tile(ph, self.zone_tile(ph, box, False))
        self.preview.zoom.schedule()

    # ---------------------------------------------------------- mejorar con IA (vista previa)
    def _enhanced_preview(self, ph, arr):
        """Vista previa mejorada con IA: se calcula en un hilo (None mientras tanto) y `enh_ready` la muestra."""
        import zlib
        small = arr[::16, ::16]
        k = (ph.path, str(sorted(ph.enhance.items())), arr.shape, zlib.crc32(np.ascontiguousarray(small).tobytes()))
        if k in self._enh_view:
            return self._enh_view[k]
        if k not in self._enh_busy:
            self._enh_busy.add(k)
            src = arr.astype(np.float32) / 255 if arr.dtype == np.uint8 else arr.astype(np.float32)
            f = 1600 / max(src.shape[:2])
            if f < 1:
                src = E.cv2.resize(src, (int(src.shape[1] * f), int(src.shape[0] * f)), interpolation=E.cv2.INTER_AREA)
            opts = dict(ph.enhance)

            def job():
                try:
                    out = (np.clip(E.enhance_photo(src, opts), 0, 1) * 255 + 0.5).astype(np.uint8)
                except Exception:
                    out = None
                if out is not None:
                    self._enh_view[k] = out
                    while len(self._enh_view) > 12:
                        self._enh_view.pop(next(iter(self._enh_view)))
                self._enh_busy.discard(k)
                if out is not None and self.cur is not None and self.cur.path == k[0]:
                    self.enh_ready.emit(k)

            threading.Thread(target=job, daemon=True).start()
        return None

    def _enh_tile(self, ph, tile):
        """Zona al 100 % (zoom, en un hilo), mejorada con IA si la foto lo lleva."""
        if tile is None or not ph.enhance:
            return tile
        if tile.dtype == np.uint8:
            out = E.enhance_photo(tile.astype(np.float32) / 255, ph.enhance)
            return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
        return E.enhance_photo(tile.astype(np.float32), ph.enhance)

    def on_photo_enhance(self, on: bool):
        ph = self.cur
        if not ph or not ph.thumb:
            return
        if on:
            import fx_engine as FX
            import fx_ui
            o = E.suggested_enhance(ph)
            if not fx_ui.ensure_enhance_models(self, [o]):
                o["faces"] = o["faces"] and FX.face_ready()
                o["detail"] = o["detail"] and FX.upscaler_ready()
                if not (o["faces"] or o["detail"] or o["light"]):
                    self.p_enh.blockSignals(True)
                    self.p_enh.setChecked(False)
                    self.p_enh.blockSignals(False)
                    return
            ph.enhance = o
        else:
            ph.enhance = {}
        ph.hand["enhance"] = True
        self.save_review()
        self.show_preview()
        self.grid.viewport().update()

    def zone_tile(self, ph, box_rot, bw_view: bool):
        """Zona visible a resolución completa con el revelado real de Events (para el zoom > vista previa)."""
        st = self.settings()
        kind = (ph.path, bool((st.style or {}).get("cam")))  # «Como la cámara» parte de otra imagen
        if getattr(self, "_full", None) is None or self._full[0] != kind:
            self._full = (kind, E.load_dev(ph, st))
        stats = None
        if (st.style or {}).get("target_q") is not None:  # estilo aprendido: medidas de la foto entera
            stats = {}
            E.develop_lin(self._full[1][::6, ::6], ph, st, stats)

        def dev(part):
            out = E.develop_lin(part, ph, st, stats, EP.zone_of(part, self._full[1]))
            if bw_view and not st.style.get("bw"):
                bws = E.photo_bw_style(ph, st)
                if bws != E.BW_NONE:
                    out = E.bw_editorial(out, seed=ph.dhash & 0xFFFFFFFF, style=bws)
            return out

        return Z.region(self._full[1], ph.angle, box_rot, dev, E._safe_rect)

    def set_compare(self, mode):
        self.preview.cmp.mode = mode
        self.cmp_bar.set_mode(mode)
        self.show_preview()

    def set_session_look(self, look: str):
        """Pone el look (o el preset) de toda la sesión y lo guarda con ella."""
        EPU.set_look(self.look_cb, look, CFG_DIR)
        self.save()
        self.save_review()
        if self.photos:
            self.save_session_settings()
        self.show_preview()
        self.grid.viewport().update()

    def on_photo_look(self, text):
        if self.cur:
            self.cur.look = "" if text == "Como la sesión" else self.p_look.itemData(self.p_look.findText(text)) or text
            self.save_review()
            self.show_preview()
            self.grid.viewport().update()

    def on_photo_bw(self, text):
        if self.cur:
            self.cur.bw_style = "" if text == "Como la sesión" else text
            self.save_review()

    def on_photo_lut(self, v):
        ph = self.cur
        if not ph or not ph.thumb:
            return
        ph.lut_strength = None if v == self.lut_k.value() else v / 100
        ph.warn = " · ".join(w for w in ph.warn.split(" · ") if w and not w.startswith(E.LUT_WARN))
        self.save_review_soon()
        self.show_preview()
        self.grid.viewport().update()

    def on_photo_edit(self, *_):
        ph = self.cur
        if not ph or not ph.thumb:
            return
        ev, ang = round(self.p_ev.value(), 2), round(self.p_ang.value(), 2)
        was, self._p_shown = self._p_shown, (self.p_ev.value(), self.p_ang.value())
        if self._p_shown[0] != was[0]:          # solo lo que se ha movido: lo demás sigue siendo automático
            ph.ev = ph.hand["ev"] = ev
        if self._p_shown[1] != was[1]:
            ph.angle = ph.hand["angle"] = ang
        if self.p_fmt.currentText() and self.p_fmt.currentText() != ph.best:
            ph.best = self.p_fmt.currentText()
            ph.hand["best"] = True
        self.save_review_soon()
        self.show_preview()
        self.grid.viewport().update()

    def set_keep(self, on: bool):
        ph = self.cur
        if not ph or ph.error or not ph.thumb or self.worker:
            return
        ph.keep = on
        ph.reason = "" if on else (ph.reason or "Descartada a mano")
        ph.reviewed = True      # decidida a mano: `load_review` solo recupera conservar/descartar de las revisadas
        self.p_keep.blockSignals(True)
        self.p_keep.setChecked(on)
        self.p_keep.blockSignals(False)
        self._keep_buttons(on)
        self.refresh_counts()
        self.on_select(self.grid.currentRow())
        self.grid.viewport().update()
        self.b_ex.setEnabled(any(p.keep for p in self.photos))
        self.save_review()

    def set_fav(self, on: bool):
        """Favorita (★, F): no cambia si se exporta; sirve para filtrar y llega al XMP con 5 estrellas."""
        ph = self.cur
        if not ph or ph.error or not ph.thumb or self.worker:
            return
        ph.fav = bool(on)
        self.refresh_counts()
        self.apply_filter()
        self.grid.viewport().update()
        self.save_review()

    # ---------------------------------------------------------- acciones
    def busy(self, on: bool):
        self.b_an.setEnabled(not on)
        self.b_auto.setEnabled(not on)
        self.b_rev.setEnabled(not on and any(p.thumb for p in self.photos))
        self.b_ex.setEnabled(not on and any(p.keep and p.thumb for p in self.photos))
        self.b_ca.setVisible(on)
        self.b_open.setVisible(not on and bool(self.src.text().strip()))
        self.p_card.setEnabled(not on and bool(self.cur and self.cur.thumb))

    def _working(self) -> bool:
        """Hay un trabajo de Events en marcha (p. ej. el análisis que recupera la sesión al abrirla): no se empieza
        otro encima. Dos a la vez escribían los mismos archivos y Cancelar o cerrar ya no paraban el primero."""
        if self.worker is not None and self.worker.isRunning():
            self.status.setText("Espera a que termine el trabajo en curso (o cancélalo).")
            return True
        return False

    def start_analyze(self, auto: bool = False):
        if self._working():
            return None
        src = self.src.text().strip()
        if not os.path.isdir(src):
            return QMessageBox.warning(self, APP, self.no_folder(src))
        missing = E.archived_missing(src, self.out_dir())
        if missing and QMessageBox.question(
                self, APP, f"{len(missing)} originales de esta sesión están guardados en «Originales.zip» "
                           "pero ya no en la carpeta (se quitaron para ahorrar espacio).\n\n"
                           "¿Recuperarlos para poder volver a editarlas? Se conservan la revisión y los retoques.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes:
            self.restore_session(ask=False)
        self.photos = E.list_photos(src, work_dir(self.out_dir()))      # con las descartadas ya apartadas: se ven y se recuperan
        if not self.photos:
            self.cur = None                 # fuera las de la sesión de antes: seguían a la vista y tocarlas daba error
            self.h1.setText(os.path.basename(os.path.normpath(src)))
            self.sub.setText(f"Sin fotos · {src}")
            self.fill_grid()
            self.busy(False)
            return QMessageBox.information(self, APP, "No hay fotos RAW ni JPG en esa carpeta.")
        self.save()
        self.h1.setText(os.path.basename(os.path.normpath(src)))
        self.sub.setText(f"{len(self.photos)} fotos · {src}")
        self.cur = None
        self.detected = None
        self.session_extra = {}
        self.on_style_changed(self.style_cb.currentText())
        cloud = self.cloud_params() if auto else None
        if auto and cloud is None:
            return
        self.fill_grid()
        self._review_after = bool(auto and self.c_review.isChecked())
        mode = "analyze" if (not auto or self._review_after) else "auto"
        if mode == "auto" and not self.confirm_delete_discards(self.settings(), known=False):
            return
        w = Worker(mode, self.photos, self.settings(), src, self.out_dir(), cloud)
        if self.enough_disk(w):
            self.run(w)

    def restore_session(self, ask: bool = True) -> int:
        """Saca de «Originales.zip» los RAW que se quitaron, para volver a editar la sesión."""
        src = self.src.text().strip()
        if not os.path.isdir(src):
            QMessageBox.warning(self, APP, "Elige primero la carpeta de la sesión.")
            return 0
        missing = E.archived_missing(src, self.out_dir())
        if not missing:
            if ask:
                QMessageBox.information(self, APP, "No falta ningún original: la sesión ya está completa.")
            return 0
        if ask and QMessageBox.question(
                self, APP, f"¿Sacar de «Originales.zip» los {len(missing)} originales que faltan en la carpeta?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return 0
        dlg = QProgressDialog("Recuperando los originales del ZIP…", "", 0, len(missing), self)
        dlg.setCancelButton(None)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)

        def prog(a, b):
            dlg.setValue(a)
            QApplication.processEvents()
        try:
            n = E.restore_originals(src, self.out_dir(), prog)
        except Exception as e:
            dlg.close()
            QMessageBox.warning(self, APP, f"No se pudieron recuperar los originales:\n{claro(e)}")
            return 0
        dlg.close()
        if ask:
            QMessageBox.information(self, APP, f"{n} originales recuperados. Pulsa «Analizar» para retomar la sesión: "
                                               "la revisión y los retoques siguen ahí.")
        return n

    def cloud_params(self):
        cloud = {"kind": self.cloud.currentIndex(), "folder": self.cloud_folder.text().strip(),
                 "originals": self.c_up_orig.isChecked()}
        try:
            if cloud["kind"] == 1:
                if not self.drive.connected():
                    raise gdrive.DriveError("Conecta Google Drive antes de exportar, o elige «No subir».")
                from collab.transport import events as CTE   # vacía = «PhootFlow/Entregas» (D-334, drive.file)
                CTE.check_destination(self.drive, cloud["folder"])
            if cloud["kind"] == 2 and not os.path.isdir(cloud["folder"]):
                raise gdrive.DriveError("Elige la carpeta sincronizada, o cambia el destino a «No subir».")
        except Exception as e:
            QMessageBox.warning(self, APP, claro(e))
            return None
        import share_ui as SHU   # ventana C de la entrega: sin marca, tamaño completo; solo la caducidad
        if cloud["kind"] == 1 and not SHU.events_before(self, cloud):
            return None
        return cloud

    def confirm_delete_discards(self, st, known: bool = True) -> bool:
        """Borrar las descartadas no tiene vuelta atrás: se pregunta cada vez, con cuántas y cuánto ocupan."""
        if not st.delete_discards:
            return True
        if known:
            files = E.discard_files(self.photos, self.src.text().strip())
            if not files:
                return True
            gb = sum(os.path.getsize(p) for p in files) / 1e9
            what = f"{len(files)} archivos de fotos descartadas ({coma(gb):.1f} GB)"
        else:
            what = "las fotos que se descarten"
        r = QMessageBox.warning(
            self, APP, f"Al terminar se borrarán PARA SIEMPRE {what}, también lo que haya en «Descartadas».\n\n"
                       "No van al ZIP ni a la Papelera: no se podrán recuperar. ¿Seguir?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    @staticmethod
    def no_folder(src: str) -> str:
        return (f"Ya no está la carpeta\n{src}\n\nSi la has movido, ábrela en su sitio nuevo: sigue donde la dejaste. Si está en un disco "
                "externo, vuelve a conectarlo.") if src else "Elige primero la carpeta de la sesión."

    def start_export(self, reviewed: bool = False):
        if self._working():
            return None
        if not os.path.isdir(self.src.text().strip()):
            return QMessageBox.warning(self, APP, self.no_folder(self.src.text().strip()))
        if self.c_review.isChecked() and not reviewed:
            return self.open_review()
        st = self.settings()
        if not self.confirm_delete_discards(st):
            return
        cloud = self.cloud_params()
        if cloud is None:
            return
        self.save()
        import review
        w = Worker("export", self.photos, st, self.src.text().strip(), self.out_dir(), cloud)
        w.overrides = review.pending_studio_paths(self.src.text().strip())
        if not self.redo_changed(w):
            return
        if not self.enough_disk(w):
            return
        self.run(w)

    def redo_changed(self, w) -> bool:
        """Las ya exportadas que hoy saldrían de otra manera se vuelven a hacer. Si son muchas, se pregunta. False = cancelar."""
        import export_state as ES
        mine = [p for p in w.photos if p.keep and os.path.normcase(p.path) not in w.overrides]
        pl = ES.plan(mine, w.st, w.out)
        ask, todo = ES.question(pl, len(mine)), pl.all
        if ask:
            box = QMessageBox(QMessageBox.Question, APP, ask, QMessageBox.NoButton, self)
            again = box.addButton("Volver a hacerlas", QMessageBox.AcceptRole)
            new = box.addButton("Solo lo nuevo", QMessageBox.NoRole)
            stop = box.addButton("Cancelar", QMessageBox.RejectRole)
            box.setDefaultButton(again)
            box.setEscapeButton(stop)
            box.exec()
            if box.clickedButton() is new:
                todo = pl.missing
            elif box.clickedButton() is not again:
                return False
        ES.redo(w.out, todo)
        return True

    def enough_disk(self, w) -> bool:
        """Si lo que va a escribir ese trabajo no cabe, se dice cuánto falta y se pregunta. Es a ojo: puede seguir igualmente."""
        import disco
        try:
            if w.mode == "analyze":
                needs = [(w.out, disco.ANALYSIS * len(w.photos), "las vistas y los datos del análisis")]
            else:
                needs = disco.events_needs(w.photos, w.st, w.out, w.src, w.cloud, all_kept=w.mode == "auto")
            gaps = disco.short(needs)
        except OSError:
            return True                      # una carpeta que ya no está: lo dice el propio trabajo
        if not gaps:
            return True
        tip = "Puedes apagar «Originales.zip» en ⚙ o elegir otra carpeta de salida." if w.mode != "analyze" and w.st.archive_originals \
            else "Libera espacio o elige otra carpeta de salida."
        r = QMessageBox.warning(self, APP, f"Puede que no quepa en el disco.\n\n{disco.text(gaps)}\n\n{tip}\n\n¿Seguir de todos modos?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def export_people(self, pids: list, per_folder: bool, only_keep: bool, together: bool):
        """Exporta solo las fotos de esas personas (y, si se pide, una carpeta por persona en «Personas»)."""
        if self.worker:
            return
        photos, folders = self.people_bar.plan(pids, only_keep, together)
        if not photos:
            return self.status.setText("Esas personas no salen en ninguna foto aprobada.")
        self.save()
        import review
        src = self.src.text().strip()
        w = Worker("people", photos, self.settings(), src, self.out_dir(), None)
        w.overrides = review.pending_studio_paths(src)
        w.people_folders = folders if per_folder else {}
        self.run(w)

    def find_faces(self):
        """Busca las caras para reconocer personas en las fotos analizadas con una versión anterior."""
        if self.worker or not E.faces_enabled():
            return
        if not E.FACES["ready"]:
            return self.need_faces()     # al acabar de bajar, se buscan solas
        self.run(Worker("faces", self.photos, self.settings(), self.src.text().strip(), self.out_dir()))

    # ----------------------------------------------------- revisión
    SAVE_SOON_MS = 400

    def save_review_soon(self):
        """Para lo que cambia en ráfaga (la intensidad del LUT o el recorte con las flechas o la rueda): un solo
        guardado cuando se para. Cerrar o cambiar de sesión antes de que llegue lo guarda igual (`ask_save`)."""
        if not self.autosave:
            return self.save_review()                    # apagado: solo queda marcado como pendiente
        t = getattr(self, "_rev_timer", None)
        if t is None:
            t = self._rev_timer = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(self.SAVE_SOON_MS)
            t.timeout.connect(lambda: self.save_review())
        t.start()

    def flush_review(self):
        """Guarda ya lo que `save_review_soon` tenía en espera."""
        t = getattr(self, "_rev_timer", None)
        if t is not None and t.isActive():
            t.stop()
            self.save_review()

    def save_review(self, force: bool = False):
        """Con el autoguardado, cada decisión se guarda al momento; si está apagado, queda pendiente hasta
        «Guardar» (Ctrl+S) o hasta cerrar la revisión."""
        t = getattr(self, "_rev_timer", None)
        if t is not None:
            t.stop()                                     # esto ya lo guarda todo
        if not any(p.thumb for p in self.photos):
            return
        if not (force or self.autosave):
            self.dirty = True
            return self._save_hint()
        try:
            stage = "revisando" if any(p.reviewed for p in self.photos) else "analizada"
            E.save_review(self.photos, work_dir(self.out_dir()), {"stage": stage, "last": self._review_pos})
            self.dirty = False
        except E.FolderGone as e:
            self.dirty = True
            self.status.setText(f"Sin guardar: ya no está la carpeta {e.path}. Si la has movido, ábrela en su sitio nuevo y lo que "
                                "acabas de decidir irá con ella.")
        except OSError as e:
            self.dirty = True
            self.status.setText(f"No se pudo guardar el trabajo: {claro(e)}")
        self._save_hint()

    def save_now(self):
        if not any(p.thumb for p in self.photos):
            return self.status.setText("No hay ningún trabajo que guardar todavía.")
        self.save_review(force=True)
        self.status.setText("Trabajo guardado: al volver a abrir la carpeta, sigue donde lo has dejado.")

    def set_autosave(self, on: bool):
        self.autosave = bool(on)
        self.s.setValue("autosave", self.autosave)
        if on and self.dirty:
            self.save_review(force=True)
        self._save_hint()

    def _save_hint(self):
        if hasattr(self, "b_save"):
            self.b_save.setChecked(self.dirty)
            self.b_save.setToolTip(("Hay cambios sin guardar. " if self.dirty else "") +
                                   "Guardar el trabajo (Ctrl+S). Autoguardado: " +
                                   ("activado" if self.autosave else "desactivado (menú ⚙)"))

    def open_session(self, folder: str, out: str = "", preset: str | None = None):
        """Abre una carpeta. Si ya tiene trabajo guardado lo recupera tal cual, sin pulsar «Analizar»: tus
        aprobadas y rechazadas, recortes y looks; y si estabas revisando, vuelve a esa foto.
        `preset`: ajustes guardados que aplicar; None o `SP.OWN` = los de esta sesión si los tiene;
        `SP.KEEP` = no tocar los que hay."""
        self.flush_review()
        self.follow_moved(folder, out)
        if not self.ask_save():
            return
        self.src.setText(folder)
        default = os.path.normcase(os.path.normpath(os.path.join(folder, "Editadas")))
        self.out.setText("" if not out or os.path.normcase(os.path.normpath(out)) == default else out)
        self.preset_name = ""
        own = SP.load_for_session(work_dir(self.out_dir()))
        # «Como la cámara»: lo que diga la sesión; si no dice nada, solo las nuevas (lo ya editado conserva su color)
        self.c_match.blockSignals(True)
        self.c_match.setChecked(bool(own["cam_match"]) if own and "cam_match" in own
                                else not E.has_saved_work(work_dir(self.out_dir())))
        self.c_match.blockSignals(False)
        if preset and preset not in (SP.KEEP, SP.OWN):
            self.apply_preset(preset)
        elif own and preset != SP.KEEP:
            self.apply_snapshot(own)
            self.preset_name = own.get("_preset", "")
        if self.preset_name:
            self.reload_presets(self.preset_name)
        self.photos, self.cur, self.dirty = [], None, False
        self.fill_grid()
        self.refresh_counts()
        self.h1.setText(os.path.basename(os.path.normpath(folder)))
        self.sub.setText(folder)
        if E.has_saved_work(work_dir(self.out_dir())) or E.archived_missing(folder, self.out_dir()):
            self._resume = True
            self.status.setText("Recuperando el trabajo guardado de esta sesión…")
            self.start_analyze(False)
        else:
            self.status.setText("Sesión nueva: pulsa «1 Analizar» para empezar.")
        self._save_hint()

    def follow_moved(self, folder: str, out: str = "") -> bool:
        """La sesión abierta se ha movido a `folder`: lo decidido desde entonces se guarda allí antes de abrirla."""
        old = self.src.text().strip()
        if not self.dirty or not old or os.path.isdir(old) or not os.path.isdir(folder):
            return False
        mine = {os.path.basename(p.path) for p in self.photos if p.keep and not p.error}
        if not mine or len(mine & set(os.listdir(folder))) < 0.8 * len(mine):
            return False
        try:
            E.save_review(self.photos, work_dir(out or os.path.join(folder, "Editadas")), {"last": self._review_pos})
            self.dirty = False
        except OSError:
            return False
        return True

    def ask_save(self) -> bool:
        """Antes de cambiar de sesión o cerrar con el autoguardado apagado. False = cancelar."""
        self.flush_review()
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP, "Hay cambios de la revisión sin guardar. ¿Guardarlos?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self.save_review(force=True)
            if self.dirty:                   # no se ha podido guardar: se dice y se sigue aquí
                QMessageBox.warning(self, APP, self.status.text())
                return False
        self.dirty = False
        return True

    def propagator(self):
        """Copiar la edición de Studio o Edits a otras fotos: (propagador, fotos con edición de Studio, estilo de la sesión)."""
        import propagate
        import review
        style = self.settings().style
        overrides = review.pending_studio_paths(self.src.text().strip())
        return propagate.Propagator(self.src.text().strip(), lambda ph: studio_start(ph, style), overrides), overrides, style

    def open_review(self, start: int | None = None):
        import review
        if not any(p.thumb for p in self.photos):
            return QMessageBox.information(self, APP, "Analiza primero la sesión.")
        prop, overrides, style = self.propagator()
        if start is None:  # seguir por la primera sin revisar
            shown = [p for p in self.photos if p.thumb and not p.error]
            start = next((i for i, p in enumerate(shown) if not p.reviewed), 0)

        def render_fn(ph, bw):
            return render_preview(ph, dict(style, bw=False, _no_look=True))

        def studio_fn(ph, bw):
            return render_studio_review(ph.path, overrides[os.path.normcase(ph.path)], bw)

        dlg = review.ReviewDialog(self, render_fn, studio_fn,
                                  lambda ph: os.path.normcase(ph.path) in overrides, start,
                                  bw_style=self.bw_style_cb.currentText(), bw_on=self.c_bw.isChecked(),
                                  look=EPU.look_of(self.look_cb), before_fn=render_before,
                                  tile_fn=self.zone_tile, on_change=self.save_review_soon, prop=prop)
        dlg.exec()
        self.save_review(force=True)  # cerrar la revisión siempre deja guardado lo hecho
        self.refresh_counts()
        self.apply_filter()
        self.grid.viewport().update()
        if self.grid.currentRow() >= 0:
            self.on_select(self.grid.currentRow())
        if dlg.action == "export":
            self.start_export(reviewed=True)
        elif dlg.action == "studio":
            self.request_studio.emit(dlg.studio_photo)
        elif dlg.action == "edits":
            self.request_edits.emit(dlg.studio_photo)

    def run(self, worker):
        if self._working():
            return None
        st_cube = worker.st.style.get("cube") or ""
        self.save_session_settings()  # la sesión recuerda con qué ajustes se analizó y exportó
        if worker.mode in ("analyze", "auto", "faces"):
            E.prepare_detectors(worker.st.workers)  # en el hilo principal (ver engine.prepare_detectors)
        self.worker = worker
        self._worker_mode = worker.mode
        if worker.mode in ("analyze", "auto"):
            self.need_faces()
        # se guarda hasta que el hilo termine de verdad: destruir un QThread en marcha aborta el programa
        self._threads.add(worker)
        worker.finished.connect(lambda w=worker: self._threads.discard(w))
        worker.progress.connect(self.on_progress)
        if worker.mode in ("export", "auto", "people"):  # panel con los pasos, las fotos en curso y el tiempo que queda
            import progress_panel
            if self.prog_panel is not None:
                self.prog_panel.close()
                self.prog_panel.deleteLater()
            pp = progress_panel.ExportProgress(self, {"auto": "Procesando la sesión",
                                                      "people": "Exportando las fotos de unas personas"}.get(
                worker.mode, "Exportando la sesión"))
            worker.plan.connect(pp.set_plan)
            worker.step.connect(pp.set_step)
            worker.item.connect(pp.on_item)
            worker.progress.connect(pp.set_progress)
            self.prog_panel = pp
            self.b_prog.show()
            pp.show()
        worker.photo.connect(self.on_photo)
        worker.scene.connect(self.on_scene)
        worker.calibrated.connect(lambda d: setattr(self, "session_extra", dict(d, _cube=st_cube)))
        worker.done.connect(self.on_done)
        worker.failed.connect(self.on_failed)
        if hasattr(worker, "ask_delivery"):
            worker.ask_delivery.connect(lambda c, w=worker: self.on_delivery_ask(w, c))
        self.busy(True)
        worker.start()

    def do_cancel(self):
        if self.worker:
            self.worker.cancel = True
            self.status.setText("Cancelando al terminar las fotos en curso…")

    def on_progress(self, i, n, text):
        self.pb.setMaximum(n)
        self.pb.setValue(i)
        self.status.setText(text)

    def on_photo(self, i):
        self._thumbs.pop(id(self.photos[i]), None)
        self.grid.viewport().update()
        if self.grid.currentRow() < 0 and self.photos[i].thumb:
            self.grid.setCurrentRow(i)
        self.refresh_counts_soon()

    COUNTS_SOON_MS = 250

    def refresh_counts_soon(self):
        """Contar recorre todas las fotos: con 10.000, hacerlo por cada foto analizada dejaba la ventana parada
        minutos. Mientras llegan seguidas, una cuenta cada `COUNTS_SOON_MS`."""
        t = getattr(self, "_counts_timer", None)
        if t is None:
            t = self._counts_timer = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(self.COUNTS_SOON_MS)
            t.timeout.connect(self.refresh_counts)
        if not t.isActive():
            t.start()

    def show_progress(self):
        if self.prog_panel is not None:
            self.prog_panel.show()
            self.prog_panel.raise_()
            self.prog_panel.activateWindow()

    def _progress_end(self, msg, ok=True):
        if self.prog_panel is not None:
            self.prog_panel.finish(msg, ok)

    def on_delivery_ask(self, worker, c):
        """D-343: qué fotos de la entrega no se pueden publicar y por qué. «Quitarlas» (por defecto) o «Entregarlas
        igual»; lo que no sale nunca solo se dice. La respuesta vuelve al hilo de la exportación."""
        from collab.transport import events as CTE
        if DELIVERY_ASK is not None:
            ans = DELIVERY_ASK(c)
        else:
            m = QMessageBox(QMessageBox.Warning, CTE.WARN_TITLE,
                            CTE.unattended_text(c).strip() if c["errors"] else CTE.question(c), QMessageBox.NoButton, self)
            if c["warn"] and not c["errors"]:
                rm = m.addButton("Quitarlas", QMessageBox.AcceptRole)
                m.addButton("Entregarlas igual", QMessageBox.DestructiveRole)
                m.setDefaultButton(rm)
                m.exec()
                ans = "remove" if m.clickedButton() in (rm, None) else "anyway"
            else:
                m.addButton("Entendido", QMessageBox.AcceptRole)
                m.exec()
                ans = "remove"
        worker.answer = ans
        worker.answered.set()

    def on_failed(self, msg):
        self.worker = None
        self._progress_end("Se ha parado por un error: " + msg.split("\n")[0], ok=False)
        self.busy(False)
        text, _sep, tech = msg.partition("\n\n")           # lo técnico, solo en «Mostrar detalles»
        box = QMessageBox(QMessageBox.Critical, APP, "Se ha parado por un error:\n" + text, QMessageBox.Ok, self)
        if tech.strip():
            box.setDetailedText(tech)
        box.exec()

    def on_done(self, msg, link):
        self.worker = None
        if getattr(self, "_worker_mode", "") in ("analyze", "auto", "faces"):
            self.people_bar.rebuild()
        if self._faces_pending:          # el modelo de caras llegó mientras tanto: ahora, las fotos que falten
            self._faces_pending = False
            QTimer.singleShot(0, self._on_faces_ready)
        self._progress_end(msg, ok="cancelad" not in msg)
        QTimer.singleShot(0, self._warn_dng)
        resume, self._resume = self._resume, False
        if getattr(self, "_review_after", False):
            self._review_after = False
            self.busy(False)
            self.status.setText(msg + " Revisa y aprueba antes de exportar.")
            self.refresh_counts()
            self.grid.viewport().update()
            return self.open_review()
        self.pb.setMaximum(1)
        self.pb.setValue(1)
        self.status.setText(msg + (f"  Enlace para compartir: {link}" if link else ""))
        self.busy(False)
        self.refresh_counts()
        self.apply_filter()
        self.grid.viewport().update()
        if self.grid.currentRow() >= 0:
            self.on_select(self.grid.currentRow())
        if link:
            import share_ui as SHU
            SHU.events_published(self, link)
            QApplication.clipboard().setText(link)
            QMessageBox.information(self, APP, f"{msg}\n\nEnlace para compartir (ya copiado al portapapeles):\n{link}")
        if self.pending_update and not self.worker:
            self.on_update_found(self.pending_update, False)
        if resume:
            self._after_resume()

    def _warn_dng(self):
        """RAW que LibRaw no revela (NEF «High Efficiency»…) y sin Adobe DNG Converter: se avisa una vez por carpeta."""
        n = sum(1 for p in self.photos if p.path in E.PREVIEW_ONLY)
        key = self.src.text()
        if not n or E.dng_converter() or key in self.__dict__.setdefault("_dng_warned", set()):
            return
        self._dng_warned.add(key)
        box = QMessageBox(self)
        box.setWindowTitle(APP)
        box.setIcon(QMessageBox.Information)
        box.setText(f"{n} RAW no se pueden revelar directamente (p. ej. NEF «High Efficiency» de las Nikon Z).")
        box.setInformativeText("Ahora se usa la vista previa JPEG que lleva cada RAW. Instala el Adobe DNG Converter "
                               "(gratis): PhootFlow los convertirá solo a DNG, sin tocar los originales, y se "
                               "revelarán a calidad completa al exportar o al volver a analizar.")
        get = box.addButton("Descargar el conversor", QMessageBox.AcceptRole)
        box.addButton("Ahora no", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is get:
            QDesktopServices.openUrl(QUrl(E.DNG_URL))

    def _after_resume(self):
        meta = E.review_meta(work_dir(self.out_dir()))
        shown = [p for p in self.photos if p.thumb and not p.error]
        n = sum(1 for p in shown if p.reviewed)
        when = (meta.get("saved_at") or "").replace("T", " a las ")[:-3]
        self.status.setText(f"Trabajo recuperado: {n} de {len(shown)} fotos revisadas por ti"
                            + (f" (guardado el {when})." if when else "."))
        if 0 < n < len(shown):  # estaba revisando: volver a la revisión, en la foto en la que se quedó
            if E.exported_names(self.out_dir()):   # ya exportada: no se abre sola, se ofrece
                self.status.setText(self.status.text() + " Ya está exportada: «2  Seguir revisando» continúa donde "
                                    "lo dejaste.")
                return
            last = meta.get("last")
            QTimer.singleShot(150, lambda: self.open_review(last if isinstance(last, int) else None))

    # ----------------------------------------------------- actualización
    def check_update(self, manual: bool):
        if manual:
            self.b_upd.setText("Comprobando…")

        def job():
            info = updater.latest()
            if info and updater.is_newer(info["version"], __version__):
                self.update_found.emit(info, manual)
            elif manual:
                self.update_found.emit({}, True)

        threading.Thread(target=job, daemon=True).start()

    def on_update_found(self, info: dict, manual: bool):
        self.b_upd.setText("Buscar actualizaciones")
        if not info:
            return self.status.setText(f"Tienes la última versión ({__version__}).")
        self.pending_update = info
        mode = updater.mode()
        if mode == "dev":
            self.banner_text.setText(f"Hay una versión nueva ({info['version']}). Esta copia es de desarrollo: "
                                     "actualízala con «git pull».")
            self.b_apply.hide()
        else:
            self.banner_text.setText(f"<b>PhootFlow {info['version']}</b> está disponible (tienes la {__version__}). "
                                     "Se descarga, se comprueba y el programa se reinicia solo.")
            self.b_apply.show()
            self.b_apply.setEnabled(not self.worker)
        self.banner.show()

    def apply_update(self):
        info = self.pending_update
        if not info or self.worker:
            return
        try:
            self.b_apply.setEnabled(False)
            self.status.setText("Descargando la actualización…")

            def prog(a, b):
                self.on_progress(a, b, f"Descargando la actualización ({a * 100 // max(b, 1)} %)…")
                QApplication.processEvents()

            updater.apply(info, prog)
            self.save()
            QApplication.quit()
        except Exception as e:
            self.b_apply.setEnabled(True)
            QMessageBox.warning(self, APP, f"No se pudo actualizar: {claro(e)}")

    def closeEvent(self, e):
        if not self.ask_save():
            return e.ignore()
        if self.worker and QMessageBox.question(
                self, APP, "Hay un trabajo en curso. ¿Salir igualmente? Lo ya exportado se conserva.") != \
                QMessageBox.Yes:
            return e.ignore()
        if self.worker:
            self.worker.cancel = True
            self.worker.wait(60000)
        self.save()
        e.accept()


# ------------------------------------------------------------------ entornos: Events y Studio

ENV_EVENTS, ENV_STUDIO, ENV_EDITS, ENV_GRAPHICS = "events", "studio", "edits", "graphics"
ENV_VECTOR = "vector"
ENV_FLOW = "flow"
ENV_FASHION = "fashion"
ENV_RENDER, ENV_FORMS, ENV_SCULPT = "render", "forms", "sculpt"
ENVS = (ENV_EVENTS, ENV_STUDIO, ENV_EDITS, ENV_GRAPHICS, ENV_VECTOR, ENV_FLOW, ENV_FASHION, ENV_RENDER, ENV_FORMS,
        ENV_SCULPT)


class ModeDialog(QDialog):
    """Al abrir una carpeta: ¿dónde la trabajamos? El selector contextual (workspace_context_ui.ContextPicker)
    recomienda un entorno, un workspace o un tipo de sesión de Events por lo que hay en la carpeta, y enseña los
    demás que la licencia deja abrir. `choice` = lo que recibe `Shell.switch`; `target` = el destino elegido."""

    def __init__(self, parent, folder: str, ent=None, saved: str = ""):
        super().__init__(parent)
        import entitlements as EN
        import workspace_context_ui as WCU
        self.setWindowTitle("Abrir carpeta")
        self.choice = ""
        self.target = None
        self.resize(720, 640)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        t = QLabel(f"<b>{os.path.basename(os.path.normpath(folder))}</b>")
        t.setObjectName("h1")
        sub = QLabel("¿Dónde quieres trabajar con esta carpeta? Las fotos no se copian: puedes cambiar de "
                     "entorno o de espacio cuando quieras.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(sub)
        from workspace_context import profiles as WP
        self.profile = None   # perfil de trabajo elegido (workspace_context.profiles), o None
        self.picker = WCU.ContextPicker(folder, ent if ent is not None else EN.Entitlements(None), self,
                                        saved=saved, store=WP.Store(CFG_DIR), rules_dir=CFG_DIR)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.picker)
        v.addWidget(scroll, 1)
        self.picker.chosen.connect(lambda _t: self._sync())
        self.picker.activated.connect(lambda _t: self._open())
        # ajustes de Events con los que abrir la sesión (LUT, exportar, nube, calidad…)
        own = SP.load_for_session(os.path.join(folder, "Editadas", ".phootflow"))
        self.preset = QComboBox()
        if own:
            self.preset.addItem(SP.OWN + (f" ({own['_preset']})" if own.get("_preset") else ""), SP.OWN)
        self.preset.addItem(SP.KEEP, SP.KEEP)
        for name in SP.all_presets(CFG_DIR):
            self.preset.addItem(name, name)
        self.preset.setToolTip("Configuración de Events para esta sesión: LUT, revelado, B/N, formatos,\n"
                               "cómo exportar, nube y calidad. Se guardan en «⚙ Ajustes de la sesión».")
        pinfo = QLabel("")
        pinfo.setObjectName("muted")
        pinfo.setWordWrap(True)
        presets = SP.all_presets(CFG_DIR)
        self.preset.currentIndexChanged.connect(lambda _: pinfo.setText(
            SP.describe(presets[self.preset.currentData()]) if self.preset.currentData() in presets else
            "Los que tenía esta sesión la última vez." if self.preset.currentData() == SP.OWN else
            "Los ajustes que tienes ahora en Events, sin cambiar nada."))
        prow = QHBoxLayout()
        plab = QLabel("Ajustes de la sesión")
        plab.setObjectName("meta")
        prow.addWidget(plab)
        prow.addWidget(self.preset, 1)
        v.addLayout(prow)
        v.addWidget(pinfo)
        self.preset.currentIndexChanged.emit(0)
        row = QHBoxLayout()
        row.addStretch(1)
        b_cancel = QPushButton("Cancelar")
        b_cancel.setObjectName("ghost")
        b_cancel.clicked.connect(self.reject)
        self.b_open = QPushButton("Abrir")
        self.b_open.setObjectName("primary")
        self.b_open.setDefault(True)
        self.b_open.clicked.connect(self._open)
        row.addWidget(b_cancel)
        row.addWidget(self.b_open)
        v.addLayout(row)
        self._sync()
        import shell_inside_old as OLD
        OLD.wear(self)

    def _sync(self):
        t = self.picker.selected()
        self.b_open.setEnabled(t is not None)
        self.b_open.setText(f"Abrir en {t.name}" if t is not None else "Abrir")
        p = self.picker.selected_profile()
        pre = p["events"]["preset"] if p is not None else ""
        if pre and hasattr(self, "preset") and self.preset.findData(pre) >= 0:
            self.preset.setCurrentIndex(self.preset.findData(pre))   # el perfil trae sus ajustes guardados

    def _open(self):
        t = self.picker.selected()
        if t is None:
            return
        self.target, self.choice = t, t.open
        self.profile = self.picker.selected_profile()
        self.accept()

    def session_type(self) -> str:
        """Tipo de sesión de Events elegido («disco»), o ''."""
        return self.target.session_type if self.target is not None else ""

    def preset_choice(self) -> str:
        return self.preset.currentData() or SP.KEEP


from PySide6.QtCore import QEvent as _QE, QObject as _QObject  # noqa: E402


class _QuietWatch(_QObject):
    """Cuándo se tocó por última vez el ratón, el teclado, el lápiz o la pantalla (para no hacer nada pesado entonces)."""
    KINDS = {_QE.MouseMove, _QE.MouseButtonPress, _QE.MouseButtonRelease, _QE.KeyPress, _QE.Wheel, _QE.TabletMove,
             _QE.TabletPress, _QE.TouchBegin, _QE.TouchUpdate}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.last = time.monotonic()

    def eventFilter(self, obj, e):  # noqa: N802 (Qt)
        if e.type() in self.KINDS:
            self.last = time.monotonic()
        return False

    def idle_ms(self) -> float:
        return (time.monotonic() - self.last) * 1000


class Shell(QMainWindow):
    """Ventana principal: cabecera con la marca, el interruptor de entorno y «Abrir carpeta»."""
    opens_fashion = True   # open_in abre un .pffashion en Fashion (LIBRARY lo mira antes de pedirlo)

    def __init__(self):
        super().__init__()
        import studio
        self.setWindowTitle(APP)
        self.setWindowIcon(QIcon(E.asset("icon.ico")))
        self.resize(1500, 920)
        self.s = QSettings(APP, APP)
        import video_shell as VS         # VIDEO: apagado de fábrica; apagado, ninguna lista lo nombra
        VS.start(self.s)
        self.LAZY_VIEWS = (*self.LAZY_VIEWS, *VS.live())
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        # carril de módulos a la izquierda (shell_rail: logos de cada módulo, Academy y Exportar), como Affinity
        from shell_rail import ModuleRail
        hroot = QHBoxLayout(root)
        hroot.setContentsMargins(0, 0, 0, 0)
        hroot.setSpacing(0)
        self.rail = ModuleRail(MA.mark())
        self.rail.set_academy_icon(I.icon("academy", 22))
        self.rail.set_export_icon(I.icon("export", 22))
        self.rail.set_library_icon(I.icon("library", 22))
        self.rail.library.connect(lambda: __import__("shell_wiring").open_library(self))
        self.rail.academy.connect(self.open_academy)
        self.rail.export_clicked.connect(self.export_current)
        hroot.addWidget(self.rail)
        col = QWidget()
        hroot.addWidget(col, 1)
        v = QVBoxLayout(col)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # cabecera como la placa de identidad + selector de módulos de Lightroom
        head = QFrame()
        head.setObjectName("topbar")
        head.setFixedHeight(48)
        hh = QHBoxLayout(head)
        hh.setContentsMargins(16, 6, 18, 6)
        word = QLabel()  # la P va arriba del carril; aquí, solo el nombre
        word.setPixmap(QPixmap(MA.wordmark()).scaledToHeight(15, Qt.SmoothTransformation))
        hh.addWidget(word)
        hh.addSpacing(18)
        self.folder_lbl = QLabel("")  # (compatibilidad: el nombre se ve en el chip de la carpeta)
        self.folder_lbl.hide()
        self.b_folder = button("  Abrir carpeta…", "chip", "Elige la sesión y en qué entorno trabajarla (Ctrl+O)")
        self.b_folder.setIcon(I.icon("folder", 16))
        self.b_folder.clicked.connect(self.open_folder)
        hh.addWidget(self.b_folder)
        hh.addStretch(1)
        self.env_btn = {}
        group = self.env_group = QButtonGroup(self)
        for key, text, ic, tip in ((ENV_EVENTS, "Events", "events", "Edición automática de sesiones completas"),
                                   (ENV_STUDIO, "Studio", "studio", "Edición foto a foto, como Lightroom"),
                                   (ENV_EDITS, "Edits", "edits", "Retoque: piel, objetos, fondos"),
                                   (ENV_GRAPHICS, "Graphics", "graphics", "Diseño: posts, flyers, imprenta"),
                                   (ENV_VECTOR, "Vector", "vector", "Ilustración vectorial: pluma, nodos, capas, SVG"),
                                   (ENV_FLOW, "Flow", "flow", "Composición y producción: álbumes, revistas, "
                                                              "presentaciones, moodboards e imprenta"),
                                   (ENV_FASHION, "Fashion", "fashion", "Diseño de prendas: catálogo, patrones y "
                                                                       "visor 3D"),
                                   (ENV_RENDER, "Render", "render", "Imágenes realistas de objetos 3D: materiales, "
                                                                    "luz y escena"),
                                   (ENV_FORMS, "Forms", "forms", "Piezas 3D con medidas exactas, para fabricar o "
                                                                 "imprimir en 3D"),
                                   (ENV_SCULPT, "Sculpt", "sculpt", "Figuras 3D a partir de tus dibujos, con "
                                                                    "pinceles"), *VS.rail()):
            b = self.rail.add_module(key, text, tip + " (Ctrl+Tab)")  # con el logo del módulo (brand_icons)
            b.clicked.connect(lambda _, k=key: self.switch(k))
            group.addButton(b)
            self.env_btn[key] = b
        hh.addWidget(self._workspace_button())
        hh.addStretch(1)
        b_cmd = UI.icon_button("search", "Buscar una acción (Ctrl+K)")
        b_cmd.clicked.connect(self.command_palette)
        from PySide6.QtWidgets import QMenu, QToolButton
        b_menu = UI.icon_button("gear", "Ajustes, licencia y actualizaciones")
        b_menu.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(b_menu)
        menu.addAction(I.icon("wand", 16), "¿Cómo editar esta sesión?…", lambda: self.switch(ENV_EVENTS)
                       and self.events.open_setup())
        menu.addAction(I.icon("sliders", 16), "Ajustes de la sesión…", lambda: self.switch(ENV_EVENTS)
                       and self.events.open_settings())
        menu.addAction(I.icon("save", 16), "Guardar el trabajo  (Ctrl+S)", lambda: self.events.save_now())
        self.a_autosave = menu.addAction("Autoguardado (cada decisión se guarda al momento)")
        self.a_autosave.setCheckable(True)
        self.a_autosave.toggled.connect(lambda on: self.events.set_autosave(on))
        self._start_menu(menu.addMenu(I.icon("open", 16), "Pantalla al abrir PhootFlow"))
        menu.addSeparator()
        menu.addAction(I.icon("key", 16), "Licencia…", lambda: LIC.show_status(self))
        menu.addAction(I.icon("refresh", 16), "Buscar actualizaciones", lambda: (self.switch(ENV_EVENTS, quiet=True),
                                                                              self.events.check_update(True)))
        menu.addSeparator()
        menu.addAction(I.icon("info", 16), f"PhootFlow {__version__}").setEnabled(False)
        b_menu.setMenu(menu)
        b_menu.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        hh.addWidget(b_cmd)
        hh.addWidget(b_menu)
        v.addWidget(head)
        import shell_wiring as SW  # fase 2 del estilo común: menús, Ratón/Lápiz/Táctil, espacio y pestañas
        SW.install(self, v)
        SW.place_header(self, head, b_cmd, b_menu)

        from PySide6.QtWidgets import QStackedWidget
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        if getattr(self, "history_host", None) is not None:
            # la caja del panel de Colaboración, con la zona de trabajo aún vacía: hacerla después (con las vistas
            # dentro) les vuelve a aplicar el estilo a todas y paraba la ventana 5 s al abrir el panel
            self.history_host.dock()
        self.events = Main()
        self.events.brand.hide()  # la marca ya está en la cabecera
        import events_layout as EVL  # distribución aprobada: barra de revisión, foto grande, tira y ficha
        EVL.install(self.events)
        self.events.src.textChanged.connect(self._folder_chip)
        self.a_autosave.blockSignals(True)
        self.a_autosave.setChecked(self.events.autosave)
        self.a_autosave.blockSignals(False)
        self.stack.addWidget(self.events)
        if self.eager_views:       # el selftest y las pruebas que lo piden: todas al arrancar, como antes
            for env in self.LAZY_VIEWS:
                self.view(env)
        self.events.request_studio.connect(self.edit_in_studio)
        self.events.request_edits.connect(self.edit_in_edits)
        SW.add_spaces_screen(self)  # «Ver todos los espacios…»
        QShortcut(QKeySequence("Ctrl+O"), self, self.open_folder)
        QShortcut(QKeySequence("Ctrl+K"), self, self.command_palette)
        QShortcut(QKeySequence("Ctrl+Tab"), self, lambda: self.switch(
            WG.next_allowed(ENVS, self.env, self._entitlements()) or self.env or ENV_EVENTS))
        self.folder = self.events.src.text().strip()
        self._last_env = str(self.s.value("env", "") or "") if self.remember_start else ""
        self.env = ""
        self.apply_rights()
        self._started = False  # el cambio de entorno del arranque no anota la carpeta (contexto.json)
        self.switch(self._start_env(), quiet=True)  # sin aviso al abrir; la pantalla elegida; si no, la última usada; si no, la primera de la licencia
        self._started = True
        import shell_welcome_host as SWH  # bienvenida al abrir (⚙ › Pantalla al abrir PhootFlow) y la P del carril
        SWH.install(self)
        self._rights_timer = QTimer(self, interval=10 * 60 * 1000, timeout=self.refresh_rights)
        self._rights_timer.start()  # license.watch renueva el token; aquí se vuelven a aplicar los derechos
        self._prewarm_start()       # el último módulo usado, preparado de antemano cuando la ventana esté quieta

    def command_palette(self):
        """Ctrl+K: todas las acciones a mano escribiendo lo que se quiere hacer. Las de Events, Studio, Edits…
        salen del registro común (`AB.palette_entries`)."""
        import video_shell as VS
        acts = [("events", "Ir a Events", "modulo sesiones automatico", lambda: self.switch(ENV_EVENTS)),
                ("studio", "Ir a Studio", "modulo lightroom revelado", lambda: self.switch(ENV_STUDIO)),
                ("edits", "Ir a Edits", "modulo retoque photoshop piel", lambda: self.switch(ENV_EDITS)),
                ("graphics", "Ir a Graphics", "modulo diseno canva flyer post", lambda: self.switch(ENV_GRAPHICS)),
                ("vector", "Ir a Vector", "modulo vectorial illustrator pluma nodos svg logo ilustracion",
                 lambda: self.switch(ENV_VECTOR)),
                ("flow", "Ir a Flow", "modulo composicion album revista libro catalogo presentacion moodboard "
                 "imprenta produccion preflight", lambda: self.switch(ENV_FLOW)),
                ("fashion", "Ir a Fashion", "modulo moda prendas camiseta sudadera polo patron 3d coleccion",
                 lambda: self.switch(ENV_FASHION)),
                ("render", "Ir a Render", "modulo 3d render realista materiales luz escena camara glb keyshot blender",
                 lambda: self.switch(ENV_RENDER)),
                ("forms", "Ir a Forms", "modulo 3d cad pieza solido medidas exactas imprimir stl step iges sketchup freecad",
                 lambda: self.switch(ENV_FORMS)),
                ("sculpt", "Ir a Sculpt", "modulo 3d esculpir escultura figura personaje inflar dibujo pincel zbrush blender",
                 lambda: self.switch(ENV_SCULPT)),
                *VS.palette(self),
                *[(w.icon, f"Ir a {w.name}", "espacio especializado " + w.keywords,
                   lambda w=w: self.switch(w.env)) for w in WS.all_workspaces()],
                ("folder", "Abrir carpeta…", "sesion elegir", self.open_folder),
                ("folder", "Abrir esta carpeta en…", "cambiar espacio entorno workspace donde trabajar "
                 "recomendado contexto", self.open_folder_elsewhere),
                ("crop", "Recortar en Studio", "recorte encuadre", lambda: self.switch(ENV_STUDIO)
                 and self.studio.b_crop.setChecked(True)),
                ("key", "Licencia", "clave activar", lambda: LIC.show_status(self)),
                ("academy", "Academy: aprender una técnica…", "aprender tutorial curso guia academia ayuda "
                 "como se hace video", self.open_academy),
                ("academy", "Academy: crear una receta…", "receta flujo de trabajo pasos workflow academia",
                 self.new_recipe),
                ("academy", "Academy: seguir una receta…", "receta seguir paso a paso guiado ejecutar academia",
                 self.run_recipe),
                # y las de cada entorno que ya están en el registro común de acciones (actions/)
                *AB.palette_entries(go=self.switch,
                                    pending=[e for e in self.LAZY_VIEWS if self.made(e) is None])]
        UI.CommandPalette(self, acts).show_centered()

    def events_photo(self, path: str):
        for p in self.events.photos:
            if os.path.normcase(p.path) == os.path.normcase(path):
                return p
        return None

    def open_session_file(self, path: str):
        """Abre la sesión de un archivo «.phootflow» (doble clic en el Explorador) o de una carpeta."""
        try:
            src, out = SF.read(path) if os.path.isfile(path) else (os.path.normpath(path), "")
        except (OSError, ValueError) as e:
            return QMessageBox.warning(self, APP, f"No se pudo abrir la sesión:\n{claro(e)}")
        if not self.switch(ENV_EVENTS):
            return None
        self.folder = src
        self.events.open_session(src, out)
        self.events.save()

    def open_folder(self, folder: str = "", ask: bool = False):
        """«Abrir carpeta»: si la carpeta ya se trabajó (workspace_context.project) se abre donde se dejó, sin
        preguntar; si no, o con `ask`, el selector contextual (ModeDialog)."""
        from workspace_context import project as PC
        from workspace_context import recommend as RC
        from workspace_context import targets as TG
        d = folder or QFileDialog.getExistingDirectory(self, "Elegir carpeta de la sesión", self.folder)
        if not d:
            return
        d = os.path.normpath(d)
        ent = self._entitlements()
        saved = PC.current(d)
        if saved and not ask:
            rec = RC._project(saved, TG.discover(ent))
            if rec is not None and rec.target is not None:
                t = rec.target
                self.open_folder_in(d, t.open, SP.KEEP, t.session_type)
                self._opened_where_left(t.name)
                return
        if not ask:   # una regla tuya con «Abrir sin preguntar» (workspace_context.rules)
            from workspace_context import profiles as WP
            from workspace_context import rules as RU
            from workspace_context import signals as WS_SIG
            hit, _notes = RU.evaluate(RU.load(CFG_DIR), d, WS_SIG.collect(d, deep=False).exts, TG.discover(ent))
            if hit is not None and hit.rule.get("direct"):
                prof = WP.Store(CFG_DIR).get(hit.rule["then"].get("profile", "")) if hit.rule["then"].get(
                    "profile") else None
                pre = (prof or {}).get("events", {}).get("preset") or SP.KEEP
                t = hit.target
                self.open_folder_in(d, t.open, pre, t.session_type, prof)
                self._opened_where_left(t.name, f"por tu regla «{hit.rule['name']}»")
                return
        dlg = ModeDialog(self, d, ent, saved)
        if dlg.exec() != QDialog.Accepted or not dlg.choice:
            return
        PC.note_recommendation(d, dlg.picker.rec)
        t = dlg.picker.selected()
        if t is not None:   # lo que eliges aquí se aprende para carpetas parecidas (workspace_context.memory)
            from workspace_context import memory as MM
            MM.record(CFG_DIR, d, t.id, (getattr(dlg, "profile", None) or {}).get("id", ""))
        self.open_folder_in(d, dlg.choice, dlg.preset_choice(), dlg.session_type(), getattr(dlg, "profile", None))

    def _opened_where_left(self, name: str, why: str = "donde la dejaste"):
        """Aviso discreto junto a la carpeta: se abrió donde se dejó, y cómo cambiarlo."""
        from PySide6.QtWidgets import QToolTip
        msg = f"Abierta en {name}, {why}.\nPara abrirla en otro sitio: Ctrl+K › «Abrir esta carpeta en…»"
        w = getattr(getattr(self, "tabs", None), "pill", None) or self.b_folder   # la pestaña de la sesión
        if w.isVisible():
            QTimer.singleShot(0, lambda: QToolTip.showText(w.mapToGlobal(w.rect().bottomLeft()), msg, w))

    def open_folder_elsewhere(self):
        """Ctrl+K: vuelve a elegir dónde trabajar la carpeta actual (o otra, si no hay)."""
        folder = self.events.src.text().strip() or self.folder
        self.open_folder(folder if folder and os.path.isdir(folder) else "", ask=True)

    def _note_use(self, folder: str, choice: str, session_type: str = "", profile: str = ""):
        from workspace_context import project as PC
        if not folder or not os.path.isdir(folder):
            return
        target = (f"events:{session_type}" if choice == ENV_EVENTS and session_type
                  else choice if choice.startswith("ws:") else f"env:{choice}")
        PC.note_use(folder, target, profile=profile)
        import recent_works as RW
        RW.note_session(CFG_DIR, folder)     # si tiene trabajo de Events, sale en «Últimos trabajos» y en LIBRARY

    def open_folder_in(self, d: str, choice: str, preset: str = SP.KEEP, session_type: str = "",
                       profile: dict | None = None):
        """Abre la carpeta `d` en `choice` (entorno o «ws:<id>») con los ajustes `preset`. `session_type`: tipo
        de sesión de Events elegido en el selector; en una sesión nueva, el panel «¿Cómo editar?» lo trae marcado
        (con lo que propone si no se eligió un perfil de ajustes; si se eligió, solo el tipo). `profile`: perfil de
        trabajo (workspace_context.profiles); en una sesión nueva sus claves de Events van encima."""
        if not self._can_enter(choice):
            return
        self.folder = d
        if choice == ENV_EVENTS:
            self.events.open_session(d, preset=preset)  # recupera el trabajo guardado, si lo hay
            ev = self.events
            if not (E.has_saved_work(work_dir(ev.out_dir())) or E.archived_missing(d, ev.out_dir())):
                st = SSU.BY_KEY.get(session_type)
                if st is not None:
                    ev.apply_snapshot(SSU.propose(st.key, ev.snapshot()) if preset in (SP.KEEP, SP.OWN)
                                      else {"style": st.style})
                vals = (profile or {}).get("events", {}).get("values") or {}
                if vals:
                    ev.apply_snapshot({k: v for k, v in vals.items() if k in SP.KEYS})
                QTimer.singleShot(0, lambda: ev.open_setup(start=True))  # sesión nueva: ¿cómo editarla?
        else:
            self.events.src.setText(d)
            if preset not in (SP.KEEP, SP.OWN):
                self.events.apply_preset(preset)
        self.events.save()
        if choice == ENV_STUDIO:
            self.studio.open_folder(d)
        if choice == ENV_EDITS:
            self.edits.open_folder(d)
        if self.switch(choice):
            self._note_use(d, choice, session_type,  # la carpeta recuerda dónde se trabajó (contexto.json)
                           (profile or {}).get("id", ""))

    # ---------------------------------------------------------------- vistas que se crean al entrar
    # Las de estos módulos no se construyen al arrancar (≈ 1 s cada una): la primera vez que se entra en el módulo
    # o que algo pide `shell.<módulo>`. `made(env)` solo pregunta (None si aún no existe): úsalo para lo que no
    # necesita la vista (¿hay cambios sin guardar?, cerrar, recorrer las vistas). Siempre en el hilo principal.
    LAZY_VIEWS = (ENV_STUDIO, ENV_EDITS, ENV_GRAPHICS, ENV_VECTOR, ENV_FLOW, ENV_FASHION, ENV_RENDER, ENV_FORMS,
                  ENV_SCULPT)           # EVENTS, siempre al arrancar
    eager_views = False
    studio = property(lambda self: self.view(ENV_STUDIO), lambda self, v: self._set_view(ENV_STUDIO, v))
    edits = property(lambda self: self.view(ENV_EDITS), lambda self, v: self._set_view(ENV_EDITS, v))
    graphics = property(lambda self: self.view(ENV_GRAPHICS), lambda self, v: self._set_view(ENV_GRAPHICS, v))
    vector = property(lambda self: self.view(ENV_VECTOR), lambda self, v: self._set_view(ENV_VECTOR, v))
    flow = property(lambda self: self.view(ENV_FLOW), lambda self, v: self._set_view(ENV_FLOW, v))
    fashion = property(lambda self: self.view(ENV_FASHION), lambda self, v: self._set_view(ENV_FASHION, v))
    render = property(lambda self: self.view(ENV_RENDER), lambda self, v: self._set_view(ENV_RENDER, v))
    forms = property(lambda self: self.view(ENV_FORMS), lambda self, v: self._set_view(ENV_FORMS, v))
    sculpt = property(lambda self: self.view(ENV_SCULPT), lambda self, v: self._set_view(ENV_SCULPT, v))
    video = property(lambda self: self.view("video"), lambda self, v: self._set_view("video", v))   # solo encendido (video_shell)
    motion = property(lambda self: self.view("motion"), lambda self, v: self._set_view("motion", v))
    music = property(lambda self: self.view("music"), lambda self, v: self._set_view("music", v))
    podcast = property(lambda self: self.view("podcast"), lambda self, v: self._set_view("podcast", v))
    broadcast = property(lambda self: self.view("broadcast"), lambda self, v: self._set_view("broadcast", v))

    def _set_view(self, env: str, v) -> None:
        self.__dict__.setdefault("_made_views", {})[env] = v

    def made(self, env: str):
        if env in self.LAZY_VIEWS:
            return self.__dict__.get("_made_views", {}).get(env)
        return self.__dict__.get(env)

    def view(self, env: str, quiet: bool = False):
        """La vista del módulo, creándola si hace falta (en el hilo principal; desde otro hilo, None). `quiet` = sin
        «Abriendo…» (al prepararla de antemano)."""
        made = self.__dict__.setdefault("_made_views", {})
        if env in made:
            return made[env]
        from PySide6.QtCore import QThread
        if QThread.currentThread() is not QApplication.instance().thread():
            return None
        note = None
        if self.isVisible() and not quiet:   # la ventana responde enseguida: «Abriendo…» mientras se construye
            import shell_bars as SB
            note = QLabel(f"Abriendo {SB.NAMES.get(env, env)}…", self)
            note.setObjectName("muted")
            note.setAlignment(Qt.AlignCenter)
            from PySide6.QtCore import QPoint
            note.setGeometry(self.stack.geometry().translated(self.stack.parentWidget().mapTo(self, QPoint(0, 0))))
            note.show()
            note.raise_()
            note.repaint()
        try:
            while env not in made:
                self._build_step(env)
        finally:
            if note is not None:
                note.hide()                # ya: si justo después sale un diálogo, no se queda encima del módulo
                note.deleteLater()
        return made[env]

    def _build_step(self, env: str) -> bool:
        """Un trozo de la construcción de un módulo; True = ya está. STUDIO va en muchos trozos cortos, los demás en uno."""
        half = self.__dict__.setdefault("_half_views", {})
        steps = half.get(env)
        if steps is None:
            steps = half[env] = self._build_view(env)
        try:
            with self._no_filters():
                next(steps)
                return False
        except StopIteration as e:
            half.pop(env, None)
            self.__dict__.setdefault("_made_views", {})[env] = e.value
            self._view_built(env, e.value)
            return True
        except BaseException:
            half.pop(env, None)
            raise

    @contextlib.contextmanager
    def _no_filters(self):
        """Sin los vigilantes de ratón y teclado mientras se crean piezas: Qt les pasa además los avisos internos de cada una (decenas de
        miles, la mitad del tiempo) y a mitad de un trozo no puede llegar ninguna pulsación."""
        app = QApplication.instance()
        fs = [f for f in (getattr(self, "input_auto", None), getattr(getattr(self, "panes", None), "clicks", None),
                          getattr(self, "_quiet", None) if getattr(self, "_quiet_on", False) else None) if f is not None]
        for f in fs:
            app.removeEventFilter(f)
        try:
            yield
        finally:
            for f in fs:
                app.installEventFilter(f)

    # Preparar de antemano solo el último módulo usado (los demás, al entrar: no se gasta memoria de más), unos
    # segundos después de abrir y solo con la ventana quieta: sin ratón ni teclado en QUIET_MS y sin analizar,
    # exportar ni procesar nada.
    PREWARM_AFTER_MS = 4000
    QUIET_MS = 2000
    PREWARM_STEP_MS = 15

    def _prewarm_start(self) -> None:
        if self.eager_views:
            return
        self._quiet = _QuietWatch(self)
        QApplication.instance().installEventFilter(self._quiet)
        self._quiet_on = True
        self._prewarm_timer = QTimer(self, singleShot=True, interval=self.PREWARM_AFTER_MS, timeout=self._prewarm_try)
        self._prewarm_timer.start()

    def _prewarm_wanted(self) -> list:
        """Lo que conviene tener preparado: el último módulo usado y, con EVENTS a la vista y una sesión cargada,
        STUDIO (el paso natural: «Editar en Studio»). Lo que ya existe o la licencia no da, fuera."""
        want = [getattr(self, "_last_env", "")]
        if self.env == ENV_EVENTS and getattr(self.events, "photos", None):
            want.append(ENV_STUDIO)
        ent = self._entitlements()
        return [e for e in dict.fromkeys(want) if e in self.LAZY_VIEWS and self.made(e) is None
                and WG.env_access(e, ent).ok]

    def _prewarm_try(self) -> None:
        if not self.isVisible():
            QApplication.instance().removeEventFilter(self._quiet)
            self._quiet_on = False
            return
        want = self._prewarm_wanted()
        studio_later = self.made(ENV_STUDIO) is None and WG.env_access(ENV_STUDIO, self._entitlements()).ok
        if want:
            import ai_order_host as AOH
            if not (self._quiet.idle_ms() < self.QUIET_MS or AOH._working(self) or QApplication.activePopupWidget()
                    or QApplication.activeModalWidget()):
                if not self._build_step(want[0]):   # un trozo por vuelta: la ventana responde entre medias
                    self._prewarm_timer.setInterval(self.PREWARM_STEP_MS)
                    self._prewarm_timer.start()
                    return
        if self._prewarm_wanted() or studio_later and self.made(ENV_STUDIO) is None:
            self._prewarm_timer.setInterval(1000)  # STUDIO puede hacer falta más tarde (al cargar una sesión)
            self._prewarm_timer.start()
            return
        self._prewarm_timer.stop()
        QApplication.instance().removeEventFilter(self._quiet)
        self._quiet_on = False

    def _build_view(self, env: str):
        """Generador: devuelve la vista del módulo (cada `yield`, un sitio donde parar; ver `_build_step`)."""
        if env == ENV_STUDIO:
            import edits
            yield
            import studio_layout as SL  # distribución aprobada: grupos arriba, foto con herramientas flotantes, panel
            yield
            v = yield from SL.make_steps(CFG_DIR, self.events_photo)
            yield
            self.stack.addWidget(v)
            edits.attach_studio_button(v, self.studio_to_edits)
            yield
            yield from SL.install_steps(v, self)
            return v
        if env == ENV_EDITS:
            import edits_layout as EDL  # distribución aprobada (EditsMezcla)
            v = EDL.make_view(CFG_DIR, self.events_photo)
            self.stack.addWidget(v)
            EDL.install(v, self)
            return v
        if env == ENV_GRAPHICS:
            import graphics
            v = graphics.GraphicsView(CFG_DIR)
            self.stack.addWidget(v)
            import graphics_layout as GRL  # distribución aprobada (GraphicsMezcla)
            GRL.install(v, self)
            return v
        if env == ENV_VECTOR:
            import vector
            v = vector.VectorView(CFG_DIR)
            self.stack.addWidget(v)
            import vector_layout as VXL  # distribución aprobada (VectorMezcla)
            VXL.install(v, self)
            return v
        if env == ENV_FLOW:
            import flow
            v = flow.FlowView(CFG_DIR, lambda: self.events.src.text().strip() or self.folder)
            v.open_in = self.open_from_flow
            self.stack.addWidget(v)
            import flow_layout as FLL  # distribución aprobada (FlowMezcla)
            FLL.install(v, self)
            return v
        if env == ENV_FASHION:
            import fashion
            v = fashion.FashionView(CFG_DIR)
            self.stack.addWidget(v)
            import fashion_layout as FAL  # distribución aprobada (FashionMezcla)
            FAL.install(v, self)
            return v
        if env == ENV_RENDER:
            import render_view  # «Estudio» (RENDER A): sus paneles ya vienen puestos
            v = render_view.RenderView(CFG_DIR, self)
        elif env == ENV_FORMS:
            import forms_view  # «Taller» (FORMS A): su motor no se arranca hasta usarlo
            v = forms_view.FormsView(CFG_DIR, shell=self)
        elif env == ENV_SCULPT:
            import sculpt_view  # «Estudio de escultura» (SCULPT A)
            v = sculpt_view.SculptView(CFG_DIR, shell=self)
        elif env in ("video", "motion", "music", "podcast", "broadcast"):
            import video_shell as VS
            return VS.build(CFG_DIR, self.stack, env)
        else:
            raise KeyError(env)
        self.stack.addWidget(v)
        return v

    def _view_built(self, env: str, v) -> None:
        """Lo que antes se enganchaba al arrancar con todas las vistas hechas."""
        import shell_wiring as SW
        try:
            SW.view_built(self, env, v)
        except Exception:
            import traceback
            traceback.print_exc()

    def switch(self, env: str, quiet: bool = False) -> bool:
        """Cambia de entorno conservando la carpeta: lo de un lado se ve en el otro. Es la única puerta: si la
        licencia no da ese entorno o workspace (workspaces.gate), avisa (salvo `quiet`) y devuelve False."""
        import video_shell as VS
        ws = WS.get(env) if env.startswith("ws:") else None
        env = env if (env in ENVS or ws is not None or VS.has(env) and not env.startswith("ws:")) else ENV_EVENTS
        if not self._can_enter(ws.env if ws is not None else env, quiet):
            return False
        if env != self.env:
            self.return_views()  # lo que un workspace tenía prestado vuelve a su entorno
        folder = self.events.src.text().strip() or self.folder
        if self.env.startswith("ws:") and env != self.env and self.env in self._ws_views():
            self._ws_views()[self.env].save_now()
        if env == ENV_STUDIO and folder and os.path.isdir(folder):
            self.studio.open_folder(folder)  # no hace nada si ya está abierta
        if self.env == ENV_STUDIO and env != ENV_STUDIO:
            self.studio._save_cur()
        if self.env == ENV_VECTOR and env != ENV_VECTOR:
            self.vector.save_now()
        if self.env == ENV_FLOW and env != ENV_FLOW:
            self.flow.save_on_leave()
        if self.env == ENV_FASHION and env != ENV_FASHION:
            self.fashion.save_now()
        if self.env == ENV_RENDER and env != ENV_RENDER:
            self.render.save_now()
        if self.env == ENV_FORMS and env != ENV_FORMS:
            self.forms.save_now()
        if self.env == ENV_SCULPT and env != ENV_SCULPT:
            self.sculpt.save_now()
        if VS.has(self.env) and not self.env.startswith("ws:") and env != self.env:
            self.view(self.env).save_now()
        if env == ENV_EDITS and folder and os.path.isdir(folder):
            self.edits.open_folder(folder)
            self.edits.refresh()  # si se tocó el revelado en Studio, Edits parte del nuevo
        other = [getattr(v, "folder", "") for v in (self.made(ENV_STUDIO), self.made(ENV_EDITS)) if v is not None]
        if env == ENV_EVENTS and any(other) and not self.events.src.text().strip():
            self.events.src.setText(next(f for f in other if f))
        self.env = env
        import errores
        errores.set_context(entorno=None if env.startswith("ws:") else env,
                            workspace=env if env.startswith("ws:") else None)
        if env == ENV_GRAPHICS and folder and os.path.isdir(folder):
            self.graphics.set_folder(folder)
        if env == ENV_GRAPHICS and hasattr(self.graphics, "brand_reload"):
            self.graphics.brand_reload()   # la marca activa (brand_core) puede haber cambiado en BRAND STUDIO o Flow
        if env == ENV_FLOW and hasattr(self.flow, "refresh_brand"):
            self.flow.refresh_brand()      # avisa si la marca del documento cambió después de aplicarla
        self.stack.setCurrentWidget(self._workspace_view(ws) if ws is not None else getattr(self, env))
        if env in self.env_btn:
            self.env_btn[env].setChecked(True)
        else:  # en un workspace no se marca ningún entorno
            self.env_group.setExclusive(False)
            for b in self.env_btn.values():
                b.setChecked(False)
            self.env_group.setExclusive(True)
        self.ws_btn.setProperty("active", ws is not None)
        import shell_wiring as SW
        SW.on_switch(self, env, ws)
        self.folder = folder
        self.folder_lbl.setText(os.path.basename(folder) if folder else "")
        self._folder_chip(folder)
        self.s.setValue("env", env)
        if env in (ENV_EVENTS, ENV_STUDIO, ENV_EDITS, ENV_GRAPHICS) and getattr(self, "_started", False):
            self._note_use(folder, env)   # los que trabajan con la carpeta: se abrirá aquí la próxima vez
        return True

    # ---------------------------------------------------------------- ACADEMY (academy/)
    # ---------------------------------------------------------------- carril: inicio y Exportar
    remember_start = True  # el selftest lo apaga: siempre arranca igual, sin mirar los ajustes del equipo

    def _start_env(self) -> str:
        """Al abrir: la pantalla que eligió el usuario (⚙ › Pantalla al abrir PhootFlow); si no eligió ninguna, la
        última en la que trabajó; si la licencia no la da, la primera que da."""
        import video_shell as VS
        ent = self._entitlements()
        for cand in () if not self.remember_start else (str(self.s.value("start_env", "") or ""), str(self.s.value("env", "") or "")):
            if cand in ENVS and WG.env_access(cand, ent).ok or VS.has(cand) and not cand.startswith("ws:"):
                return cand
        return self._first_env()

    def _start_menu(self, sub) -> None:
        from PySide6.QtGui import QActionGroup
        grp = QActionGroup(sub)
        import shell_welcome as SWL
        cur = SWL.start_value(self.s.value("start_env") if self.s.contains("start_env") else None)
        for key, text in ((SWL.WELCOME, "Bienvenida: ¿qué quieres hacer?"), ("", "La última en la que trabajé"),
                          (ENV_EVENTS, "Events"), (ENV_STUDIO, "Studio"),
                          (ENV_EDITS, "Edits"), (ENV_GRAPHICS, "Graphics"), (ENV_VECTOR, "Vector"),
                          (ENV_FLOW, "Flow"), (ENV_FASHION, "Fashion"), (ENV_RENDER, "Render"),
                          (ENV_FORMS, "Forms"), (ENV_SCULPT, "Sculpt")):
            a = sub.addAction(text, lambda k=key: self.s.setValue("start_env", k))
            a.setCheckable(True)
            a.setChecked(key == cur)
            a.setData(key)
            grp.addAction(a)
            if not key:
                sub.addSeparator()
        sub.aboutToShow.connect(lambda: [a.setChecked(a.data() == SWL.start_value(
            self.s.value("start_env") if self.s.contains("start_env") else None)) for a in grp.actions()])

    def export_current(self) -> None:
        """Exportar del carril: lo que se está viendo, con el exportar de cada módulo. (La ventana común
        «Exportar lo que ves» llegará en otra fase.)"""
        view = self.stack.currentWidget()
        name = {ENV_EVENTS: "start_export", ENV_STUDIO: "export_dialog", ENV_EDITS: "export_current",
                ENV_GRAPHICS: "export", ENV_VECTOR: "export_dialog", ENV_FLOW: "export_dialog"}.get(self.env)
        fn = getattr(getattr(self, self.env), name, None) if name else None   # solo la vista del módulo a la vista
        if fn is None:
            for name in ("export_current", "export_dialog", "export"):
                fn = getattr(view, name, None)
                if callable(fn):
                    break
        if callable(fn):
            fn()
        elif (frame := getattr(view, "frame", None)) is not None and hasattr(frame, "go_export"):
            why = frame.go_export()                                 # un espacio: su página de entrega
            if why:
                self._notify(APP, why)
        else:
            self._notify(APP, "Este módulo todavía no tiene exportar.")

    def open_academy(self):
        """La biblioteca de Academy en su propia ventana: el proyecto abierto sigue detrás, intacto."""
        if getattr(self, "_academy", None) is None:
            from academy.ui.library import AcademyWindow
            self._academy = AcademyWindow(CFG_DIR, host=self, parent=self)
        self._academy.show()
        self._academy.raise_()
        self._academy.activateWindow()
        return self._academy

    def new_recipe(self):
        """Editor de recetas de Academy (C2). Hasta que la ventana de Academy tenga su sitio de recetas, se abre aquí."""
        from academy.store import Store
        from academy.ui.builder import edit_recipe
        return edit_recipe(Store(CFG_DIR), None, self)

    def run_recipe(self, rid: str | None = None):
        """Ejecutor guiado de Academy (D1): panel flotante con los pasos; sin `rid`, se elige la receta."""
        from academy.store import Store
        from academy.ui.runner_panel import run_recipe
        st = Store(CFG_DIR)
        recipes = st.recipes()
        r = st.get_recipe(rid) if rid else None
        if r is None:
            if not recipes:
                QMessageBox.information(self, "Academy", "Aún no hay recetas. Crea una con Ctrl+K › "
                                        "«Academy: crear una receta…».")
                return None
            names = [x["name"] for x in recipes]
            name, ok = QInputDialog.getItem(self, "Academy", "Receta que quieres seguir:", names, 0, False)
            if not ok:
                return None
            r = recipes[names.index(name)]
        if getattr(self, "_runner", None) is not None:
            self._runner.close()
        self._runner = run_recipe(st, r, host=self, parent=self, app_version=__version__)
        return self._runner

    # ---------------------------------------------------------------- Specialized Workspaces (workspaces/)
    def _workspace_button(self) -> QPushButton:
        from PySide6.QtWidgets import QMenu
        b = button("  Espacios", "chip", "Especializaciones sobre los entornos (TATTOO STUDIO…)")
        b.setIcon(I.icon("star", 16))
        menu = QMenu(b)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(lambda: self._fill_workspace_menu(menu))
        b.setMenu(menu)
        self.ws_btn = b
        return b

    def _fill_workspace_menu(self, menu) -> None:
        import shell_wiring as SW  # selector aprobado: sin espacio, fijados, por oficio y «Ver todos los espacios…»
        SW.fill_space_menu(self, menu)

    def _entitlements(self):
        """Derechos de este equipo (token firmado de la licencia), leídos una vez; `refresh_rights` los renueva.
        El selftest lo sustituye."""
        if "_ent" not in self.__dict__:
            import entitlements as EN
            self._ent = EN.current()
        return self._ent

    def _can_enter(self, target: str, quiet: bool = False) -> bool:
        """La puerta de entornos y workspaces (workspaces.gate), con el mensaje de por qué no."""
        import video_shell as VS
        if VS.has(target) and not target.startswith("ws:"):      # la licencia aún no lo conoce: manda su interruptor
            return True
        acc = WG.target_access(target, self._entitlements())
        if not acc.ok and not quiet:
            ws = WS.get(target) if target.startswith("ws:") else None
            self._notify(ws.name if ws is not None else WG.ENV_LABEL.get(target, APP), acc.message)
        return acc.ok

    def _first_env(self) -> str:
        return WG.first_allowed(ENVS, self._entitlements(), prefer=ENV_EVENTS) or ENV_EVENTS

    def apply_rights(self) -> None:
        """Botones de entorno: los que la licencia no da, en gris con candado y «Incluido en …» (se pueden
        pulsar: dicen por qué no)."""
        ent = self._entitlements()
        for env, b in self.env_btn.items():
            if env not in ENVS:          # VIDEO, con su interruptor
                continue
            acc = WG.env_access(env, ent)
            if "tip0" not in b.__dict__:
                b.tip0, b.icon0 = b.toolTip(), b.icon()
            b.setProperty("locked", not acc.ok)
            b.setIcon(b.icon0 if acc.ok else I.icon("lock", 16))
            b.setToolTip(b.tip0 if acc.ok else WG.locked_text(env, acc, ent))     # con los entornos de D-473
            b.style().unpolish(b)  # el carril pinta en gris los que tienen `locked` (shell_rail.QSS)
            b.style().polish(b)
        if not WG.allowed_envs(ENVS, ent):
            self.stack.setEnabled(False)   # sin ningún entorno (licencia sin derechos): nada que usar
        else:
            self.stack.setEnabled(True)

    def refresh_rights(self) -> None:
        """Vuelve a leer los derechos (token renovado por license.watch) y los aplica; si el entorno actual ya no
        está, pasa al primero permitido."""
        self.__dict__.pop("_ent", None)
        self.apply_rights()
        if self.env and not self._can_enter(self.env, True):
            self.switch(self._first_env(), quiet=True)

    def open_workspace_file(self, path: str) -> bool:
        """Doble clic en el documento de un workspace (.pftattoo): por la misma puerta que todo lo demás."""
        ws = WG.workspace_for_file(path)
        if ws is None or not self.switch(ws.env):
            return False
        view = self._ws_views().get(ws.env)
        return bool(view is not None and hasattr(view, "open_path") and view.open_path(path))

    def _notify(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def _ws_views(self) -> dict:
        if not hasattr(self, "_ws_view_map"):
            self._ws_view_map = {}
        return self._ws_view_map

    def borrow_view(self, env: str, holder):
        """Presta la vista de un entorno a un workspace (TATTOO STUDIO usa la misma VectorView: ningún segundo
        editor). Se devuelve con `return_views`, que llama a `holder.release_view(env, vista)`."""
        view = getattr(self, env) if env in (ENV_VECTOR, ENV_GRAPHICS) else None
        if view is None:
            return None
        lent = self.__dict__.setdefault("_lent", {})
        if env not in lent:
            lent[env] = (holder, self.stack.indexOf(view))
            self.stack.removeWidget(view)
        return view

    def return_views(self) -> None:
        lent = self.__dict__.get("_lent") or {}
        for env, (holder, idx) in list(lent.items()):
            view = getattr(self, env)
            del lent[env]
            holder.release_view(env, view)
            if self.stack.indexOf(view) < 0:
                self.stack.insertWidget(min(max(idx, 0), self.stack.count()), view)

    def _workspace_view(self, w):
        views = self._ws_views()
        if w.env not in views:
            views[w.env] = w.view_class()(CFG_DIR, self)
            self.stack.addWidget(views[w.env])
        return views[w.env]

    def _folder_chip(self, folder: str):
        folder = (folder or "").strip()
        self.b_folder.setText("  " + (os.path.basename(folder.rstrip("\\/")) if folder else "Abrir carpeta…"))
        self.b_folder.setToolTip((folder + "\n" if folder else "") + "Elegir otra sesión (Ctrl+O)")
        if hasattr(self, "tabs"):
            import shell_wiring as SW
            SW.on_folder(self, folder)

    def events_settings(self, ph) -> dict:
        """Ajustes de Studio equivalentes a la edición de Events de esta foto."""
        return studio_start(ph, self.events.settings().style)

    def open_in(self, destino, ref, desde=None, volver=None, **kw) -> bool:
        """La puerta única para llevar algo a otro módulo (shell_open): destino = entorno, «ws:<id>», «library» o
        None (su sitio); ref = ruta, id de LIBRARY o entidad; volver = ida y vuelta (ver `go_back`)."""
        return SO.open_in(self, destino, ref, desde, volver, **kw)

    def go_back(self, use: bool = True) -> bool:
        """Cierra la ida y vuelta pendiente (`shell_open.trip`)."""
        return SO.go_back(self, use)

    def edit_in_studio(self, ph):
        """Desde la revisión: retocar esta foto en Studio partiendo de la edición de Events (alias de open_in)."""
        E.bring_back([ph], self.events.src.text().strip(), anyway=True)     # apartada: vuelve a la carpeta para poder abrirla
        return self.open_in(ENV_STUDIO, ph.path, ENV_EVENTS, lambda use: self.back_to_review(ph, use),
                            init=self.events_settings(ph))

    def edit_in_edits(self, ph):
        """Desde la revisión: retocar esta foto en Edits partiendo de la edición de Events (alias de open_in)."""
        E.bring_back([ph], self.events.src.text().strip(), anyway=True)
        return self.open_in(ENV_EDITS, ph.path, ENV_EVENTS, lambda use: self.back_to_review(ph, use),
                            init=self.events_settings(ph))

    def open_from_flow(self, env: str, path: str):
        """Abrir un archivo en el módulo que lo edita (alias de open_in; lo usan Flow, LIBRARY y BRAND STUDIO)."""
        return self.open_in(env, path)

    def studio_to_edits(self, path: str):
        """Desde Studio: seguir con esta foto en Edits, partiendo de su revelado de Studio (alias de open_in)."""
        self.studio._save_cur()
        return self.open_in(ENV_EDITS, path, ENV_STUDIO)

    def back_to_review(self, ph, use: bool):
        if use:
            ph.keep, ph.reviewed, ph.reason = True, True, ""
            self.events.save_review()
        self.switch(ENV_EVENTS)
        photos = [p for p in self.events.photos if p.thumb and not p.error]
        i = photos.index(ph) if ph in photos else 0
        # si se aprobó, se sigue con la siguiente; si se volvió sin cambios, se queda en esa
        self.events.open_review(min(i + 1, len(photos) - 1) if use else i)

    def closeEvent(self, e):
        for v in (self.made("video"), self.made("motion"), self.made("music"), self.made("podcast"), self.made("broadcast"), *self._ws_views().values()):
            if hasattr(v, "may_close") and not v.may_close():      # se está sacando un vídeo y no se quiere cortar
                e.ignore()
                return
        self.events.closeEvent(e)
        if e.isAccepted():
            self.return_views()
            for env in list(self.__dict__.get("_half_views", {})):     # a medio preparar: entera, para poder cerrarla
                self.view(env, quiet=True)
            for env in self.LAZY_VIEWS:
                if (v := self.made(env)) is not None:      # las que no se crearon no tienen nada que cerrar
                    v.shutdown()
            for wv in self._ws_views().values():
                wv.shutdown()
            scr = getattr(self, "library_screen", None)
            if scr is not None:
                scr.shutdown()


# ------------------------------------------------------------------ arranque

def make_app() -> QApplication:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setOrganizationName(APP)
    app.setWindowIcon(QIcon(E.asset("icon.ico")))
    app.setStyle("Fusion")
    check = os.path.join(tempfile.gettempdir(), "phootflow_check.svg")
    try:
        with open(check, "wb") as f:
            f.write(T.CHECK_SVG)
    except OSError:
        pass
    import theme_live
    theme_live.app_sheet(app, lambda: T.QSS.replace(":/check.svg", check.replace("\\", "/")))
    spanish_buttons(app)
    return app


def spanish_buttons(app) -> bool:
    """Los textos que pone Qt (Aceptar, Cancelar, Sí, No, el menú de un campo de texto…), en español como el resto.
    Sin esto salen en inglés aunque Windows esté en español."""
    if getattr(app, "_qt_es", None) is not None:
        return True
    from PySide6.QtCore import QLibraryInfo, QTranslator
    t = QTranslator(app)
    if not t.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        return False
    app._qt_es = t
    return app.installTranslator(t)


_SELFTEST_WIN = None
_SELFTEST_SHELL = None


def selftest() -> int:
    """Comprobación que ejecuta el compilado en GitHub antes de publicar una versión."""
    log = os.path.join(tempfile.gettempdir(), "phootflow_selftest.log")
    d = None
    try:
        import cv2
        import rawpy
        from PIL import Image
        import temporales
        d = temporales.carpeta("phootflow_prueba_")
        rng = np.random.default_rng(1)
        for k in range(2):
            a = np.full((900, 600, 3), 18, np.uint8)
            cv2.rectangle(a, (150, 250 + 40 * k), (450, 700), (200, 190, 170), -1)
            for x in range(40, 600, 70):
                cv2.line(a, (x, 0), (x + 16, 899), (90, 90, 90), 3)
            a = np.clip(a + rng.normal(0, 4, a.shape), 0, 255).astype(np.uint8)
            Image.fromarray(a).save(os.path.join(d, f"t{k}.jpg"), quality=92)
        st = E.Settings(ratios=["4:5", "16:9"], sizes=["max", "1080"], bw=True)
        ps = E.list_photos(d)
        E.analyze_many(ps, st, 2)
        assert len(ps) == 2 and not any(p.error for p in ps), [p.error for p in ps]
        assert E._detector("yunet") is not False, "falta el modelo YuNet"
        assert not E._detector("eye").empty()
        # la IA tiene que viajar dentro del .exe (los modelos se descargan al usarla; aquí solo los paquetes)
        # los espacios se cargan por su nombre: si el compilado no los trae, el programa abriría igual, pero sin ellos
        import importlib
        import workspaces.registry as WSR
        assert not WSR.load_errors(), WSR.load_errors()
        for w_ in WSR.all_workspaces():
            importlib.import_module(w_.view.partition(":")[0])
        import eyes
        import onnxruntime  # noqa: F401
        import scene_ai  # noqa: F401
        import smartcrop  # noqa: F401
        assert all(p.aspect and p.sal and "4:5" in p.crops for p in ps), "falta el recorte inteligente"
        eyes._mediapipe()
        assert os.path.exists(E.asset("text_embeddings.npy"))
        import luts as LL
        cube = os.path.join(d, "t.cube")
        LL.write_cube(cube, 9, lambda x: x)
        assert abs(float(LL.apply(np.full((4, 4, 3), 0.5, np.float32), cube).mean()) - 0.5) < 0.01
        E.cull(ps, st)
        for p in ps:
            p.keep = True
        out = os.path.join(d, "Editadas")
        n = E.export_many(ps, st, out, __version__)
        # color (el sugerido, el original y los formatos elegidos, sin repetir; a 600 px solo «max») + B/N
        assert n >= sum(len({p.best, "Original", "4:5", "16:9"}) + 1 for p in ps), n
        assert os.path.getsize(E.archive_originals(ps, out)) > 0
        E.write_report(ps, out)
        global _SELFTEST_WIN
        make_app()
        m = _SELFTEST_WIN = Main()
        m.photos = ps
        m.fill_grid()
        m.grid.setCurrentRow(0)
        assert m.preview.pm is not None
        # personas: el reconocedor está en el OpenCV empaquetado y el panel agrupa (vectores simulados)
        assert hasattr(E.cv2, "FaceRecognizerSF"), "OpenCV sin FaceRecognizerSF"
        import people as PE
        m.src.setText(d)
        m.out.setText(out)  # personas.json en la carpeta de prueba, nunca en la última sesión de verdad
        v = PE._unit(np.ones((1, 128), np.float32))
        for p_ in ps[:2]:
            p_.people = {"v": 1, "b": [[0.1, 0.1, 0.3, 0.3, 80, 0.95, 200]], "e": PE.encode(v)}
        faces_before = E.faces_enabled()
        E.enable_faces(False)  # apagado: el panel no se usa aunque haya caras guardadas
        m.people_bar.rebuild()
        assert m.people_bar.people is None
        E.enable_faces(True)
        m.people_bar.rebuild()
        E.enable_faces(faces_before)
        assert m.people_bar.people is not None and len(m.people_bar.people.groups()) == 1
        m.people_bar._toggle(m.people_bar.people.groups()[0], True)
        assert sum(not m.grid.item(i).isHidden() for i in range(m.grid.count())) == 2
        m.people_bar.clear()
        # los dos entornos y el interruptor
        global _SELFTEST_SHELL
        Shell.remember_start = False
        Shell.eager_views = True   # el selftest crea todas las vistas al arrancar, como antes
        import entitlements as EN0
        Shell._entitlements = lambda self: EN0.Entitlements(None)  # el selftest no usa licencia: todo abierto
        sh = _SELFTEST_SHELL = Shell()
        import entitlements as EN
        sh._ent = EN.Entitlements(None)  # el selftest no usa licencia: acceso completo (como un token v1)
        sh.events.src.setText(d)
        sh.switch(ENV_STUDIO)
        assert sh.studio.items and sh.stack.currentWidget() is sh.studio
        import studio_engine as SE
        lin = E.load_linear(sh.studio.items[0].path, half=True)
        assert SE.render(lin, SE.new_settings(exposure=0.5, clarity=20, hsl_orange_s=10)).shape[2] == 3
        # Edits: se crea, abre la carpeta y compone capas sobre una foto
        sh.switch(ENV_EDITS)
        assert sh.edits.items and sh.stack.currentWidget() is sh.edits
        import edits_engine as EDE
        base = SE.render(lin, SE.new_settings(), crop=False)
        doc = EDE.new_doc()
        op = {"tool": "heal", "r": 0.02, "pts": [[0.5, 0.5]]}
        op["src"] = EDE.find_source(base, op)
        EDE.add_layer(doc, "retouch")["ops"].append(op)
        EDE.add_layer(doc, "liquify")["strokes"].append({"mode": "push", "r": 0.1, "s": 0.5,
                                                          "pts": [[0.3, 0.3], [0.4, 0.3]]})
        EDE.add_layer(doc, "text", text="PhootFlow")
        adj = EDE.add_layer(doc, "adjust", adj="curves")  # capa de ajuste con máscara de una selección
        adj["mask"] = {"shapes": [{"type": "ellipse", "box": [0.2, 0.2, 0.8, 0.8], "op": "add"}], "feather": 0.02}
        adj["p"]["curves"]["rgb"] = [[0, 0], [0.5, 0.6], [1, 1]]
        out, _ = EDE.compose(base, doc, [0.0, 0.0, 1.0, 1.0])
        assert out.shape == base.shape and out.std() > 0
        # Graphics: plantilla con foto, vectorizar, quitar fondo y PDF de imprenta (CMYK)
        import graphics_engine as GE
        sh.switch(ENV_GRAPHICS)
        assert sh.stack.currentWidget() is sh.graphics
        gd = GE.design_from_preset("A5 (flyer)")
        GE.apply_template(gd, "Flyer de servicios")
        next(e for e in gd["elements"] if e["type"] == "image")["path"] = os.path.join(d, "t0.jpg")
        logo = np.full((120, 160, 3), 255, np.uint8)
        cv2.circle(logo, (80, 60), 40, (245, 13, 138), -1)
        vec = GE.vectorize(logo, "color", 3)
        assert any(p["fill"].startswith("#F") for p in vec["paths"]), vec["paths"]
        assert GE.remove_background(logo, "color")[0][5, 5, 3] == 0
        gd["elements"].append(GE.vector_el(vec, 10, 10, 300, 225))
        pdf = os.path.join(d, "diseño.pdf")
        GE.export_pdf(gd, pdf, sh.graphics.canvas.cache, 3.0, True, True)
        with open(pdf, "rb") as f:
            assert b"DeviceCMYK" in f.read(), "el PDF no salió en CMYK"
        # Vector: documento con formas, SVG de ida y vuelta y PNG
        import vector_model as VM
        import vector_render as VR
        import vector_svg as VS
        sh.switch(ENV_VECTOR)
        assert sh.stack.currentWidget() is sh.vector
        vd = VM.new_document(200, 100)
        VM.layers(vd)[0]["children"] += [VM.rect(10, 10, 80, 40, 6), VM.polygon(150, 50, 30, 5, 0.5)]
        vg, _rep = VS.parse_svg(VS.to_svg(vd))
        assert [n["type"] for n in vg["children"][0]["children"]] == ["rect", "polygon"]
        VR.export_png(vd, os.path.join(d, "vector.png"), 0, 2.0)
        # Flow: documento con foto y vector enlazados, guardado y versión; producción: PDF con TrimBox, capas
        # técnicas con tinta plana y preflight
        import flow_assets as FA
        import flow_model as FM
        import flow_store as FS
        import production as PR
        sh.switch(ENV_FLOW)
        assert sh.stack.currentWidget() is sh.flow
        vp = VM.save(vd, os.path.join(d, "logo.pfvector"))
        fd = PR.new_print_document("Flyer A5")
        for p in (os.path.join(d, "t0.jpg"), vp):
            r = FA.place(fd, FA.asset_record(p))
            FM.add_frame(fd, 0, 100, 100, 600, 400, asset=r, path=p if p.endswith(".jpg") else "")
        PR.add_tech_shape(fd, 0, "cut", "rect", 0, 0, fd["w"], fd["h"], radius=40)
        FS.save(d, fd)
        assert FS.read(FS.doc_path(d, fd["id"]))["assets"] and FS.versions(d, fd["id"])
        rep = PR.export_print_pdf(fd, os.path.join(d, "flow.pdf"), sh.flow.cache, PR.generic_profile())
        assert rep["ok"] and rep["pages"] == 1 and all(rep["trim_pt"]), rep
        tp = PR.export_tech_pdf(fd, 0, os.path.join(d, "corte.pdf"), PR.generic_profile())
        assert tp["ok"] and "CutContour" in tp["spots"], tp
        assert any(i["code"] == "profile" for i in PR.preflight(fd, PR.generic_profile(), sh.flow.cache))
        import flow_share as FSH    # galerías y revisiones por Drive: el módulo y la pestaña cargan
        assert FSH.verdict("Perfecta") == FSH.APPROVE and FSH.verdict("Cambia el título") == FSH.CHANGE
        assert len(FSH.review_items(fd)) == len(fd["pages"]) and sh.flow.sh_tree is not None
        dg = FM.new_document("Diagrama", FM.DIAGRAM)     # conectores (vectores al pintar) y entrega para pantalla
        ca, cb = FM.add_shape(dg, 0, "rect", x=10, y=10, w=90, h=60), FM.add_shape(dg, 0, "ellipse", x=300, y=200,
                                                                                    w=90, h=60)
        cn = FM.add_connector(dg, 0, ca["id"], cb["id"], "curve", label="sí")
        assert any(e["id"] == cn["id"] + "~linea" for e in FM.flat_elements(dg, 0))
        import flow_render as FRN
        assert FRN.export_delivery(dg, 0, os.path.join(d, "ig.jpg"), sh.flow.cache,
                                   FRN.DELIVERY["ig_post"])["w"] == 1080
        import flow_text as FTX                          # texto que corre por marcos enlazados y páginas nuevas
        rv = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        st = FTX.place_story(rv, 0, "\n".join(["Texto de prueba en columnas. " * 40] * 30))
        assert not st["overflow"] and len(rv["pages"]) > 1 and len(st["frames"]) == len(rv["pages"]) * rv["layout"]["columns"]
        import flow_merge as FMG                         # combinar datos: un registro por celda
        FM.add_text(rv, 0, "Hola {{Nombre}}", "title")
        md, _ = FMG.merge(rv, [{"Nombre": "Ana"}, {"Nombre": "Luis"}], d, [0], 2, 1)
        assert len(md["pages"]) == 1 and "Hola Luis" in [e.get("text") for e in md["pages"][0]["elements"]]
        import flow_story as FSTO                        # STORY: plantilla de álbum rellena con fotos
        import flow_templates as FTPL
        ab = FTPL.create("album_boda")
        holes = len(FSTO.empty_frames(ab))
        tj = sorted(os.path.join(d, n) for n in os.listdir(d) if n.startswith("t") and n.endswith(".jpg"))
        si = FSTO.build(ab, [FA.asset_record(p, "events") for p in tj] * (holes // len(tj) + 2), at=0)
        assert si["filled"] == holes and not FSTO.empty_frames(ab) and si["pages"]
        # Fashion: catálogo, malla 3D desde el patrón con las costuras casadas y proyecto guardado
        import fashion_doc as FD
        import fashion_garments as FGA
        import fashion_mesh as FMS
        sh.switch(ENV_FASHION)
        assert sh.stack.currentWidget() is sh.fashion
        # RENDER: entra, y una pieza GLB queda en su escena con luces y cámara
        import render3d.scene as R3S
        import render3d.scene_glb as R3G
        r3 = R3S.new_scene()
        r3m = R3S.add_material(r3, R3S.material(name="Pieza"))
        R3S.add_object(r3, R3S.prim([[0, 0, 0], [40, 0, 0], [0, 40, 0], [0, 0, 40]],
                                    [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]], None, None, r3m), "Pieza")
        rcfg, sh.render.cfg = sh.render.cfg, os.path.join(d, "cfg")
        assert sh.switch(ENV_RENDER) and sh.stack.currentWidget() is sh.render
        assert sh.render.open_path(R3G.export(os.path.join(d, "pieza.glb"), r3, "Pieza"))
        assert sh.render.doc["lights"] and sh.render.doc["shots"] and not sh.render.empty
        sh.render.save_now()
        sh.render.new_scene()
        sh.render.cfg = rcfg
        # FORMS: entra; con motor o sin él se ve algo que tiene sentido, y no lo arranca
        assert sh.switch(ENV_FORMS) and sh.stack.currentWidget() is sh.forms
        assert sh.forms.ui.pages.currentIndex() == (1 if sh.forms.why else 0) and not sh.forms.engine.running
        # SCULPT: entra vacío, sin nada que guardar
        assert sh.switch(ENV_SCULPT) and sh.stack.currentWidget() is sh.sculpt and sh.sculpt.fresh
        fcat = FGA.catalog()
        assert len(fcat) >= 7
        for fg in fcat.values():
            FGA.validate(fg)
        fm = FMS.build(fcat["tee-classic"], "M", spacing=16)
        assert max(v for _, v in FMS.seam_report(fm)) < 1.0
        fpj = FD.new_project("Prueba")
        FD.add_garment(fpj, fcat["hoodie"])
        assert FD.read(FD.save(os.path.join(d, "fashion"), fpj))["garments"]
        # TATTOO STUDIO: sin derechos la puerta no deja entrar; con ellos, proyecto con un diseño de Vector
        import entitlements as EN
        import tattoo.model as TTM
        import tattoo.store as TTS
        denied = []
        sh._notify = lambda title, text: denied.append(text)
        sh._entitlements = lambda: EN.Entitlements({})
        sh.switch("ws:tattoo")
        assert sh.env != "ws:tattoo" and denied and "TATTOO STUDIO" in denied[0]
        sh._entitlements = lambda: EN.Entitlements(None)
        sh.switch("ws:tattoo")
        tv = sh.stack.currentWidget()
        assert sh.env == "ws:tattoo" and tv is sh._ws_views()["ws:tattoo"]
        tv.cfg = os.path.join(d, "cfg")   # nada del selftest en el %APPDATA% de verdad
        tv.qs = QSettings(os.path.join(d, "tattoo.ini"), QSettings.IniFormat)
        tpj = TTM.new_project("Prueba")
        TTM.new_vector_design(tpj, os.path.join(d, "tattoo"), "Rosa", 80, 120)
        tv._set_doc(tpj)
        tv._set_client("alias", "Cliente de prueba")
        tv.save_now()
        tsaved = TTS.load(tv.cfg, tpj["id"])
        assert tsaved["designs"][0]["size_mm"] == [80.0, 120.0] and tsaved["client"]["alias"]
        tv.undo()
        assert tv.doc["client"]["alias"] == ""
        # Designer: la misma VectorView, prestada bajo la banda de Tattoo, y de vuelta en su sitio al salir
        tv._refresh_designs()
        tv.d_list.setCurrentRow(0)
        vstyle = dict(sh.vector.canvas.current_style)
        tv.open_design()
        assert tv.designer.view is sh.vector and sh.stack.indexOf(sh.vector) < 0
        assert abs(sh.vector.canvas.current_style["stroke_w"] - 0.3 * 96 / 25.4) < 1e-3   # fine line: 0,3 mm
        sh.switch(ENV_VECTOR)
        assert sh.stack.currentWidget() is sh.vector and tv.designer.view is None
        assert sh.vector.canvas.current_style == vstyle
        sh.switch("ws:tattoo")
        tv.open_design()
        tv.close_designer()
        assert sh.stack.indexOf(sh.vector) >= 0 and tv.pages.currentIndex() == 1
        assert tv.d_list.count() == 1 and tv.s_list.count() >= 14
        # SIGNAGE STUDIO: con DESIGN sin el complemento no entra; con todo, proyecto, aprobación bloqueada y deshacer
        import signage.model as SGM
        import signage.store as SGS
        denied.clear()
        sh._entitlements = lambda: EN.Entitlements({"environment.graphics.access": None,
                                                    "environment.vector.access": None})
        sh.switch("ws:signage")
        assert sh.env != "ws:signage" and denied and "SIGNAGE STUDIO" in denied[0]
        sh._entitlements = lambda: EN.Entitlements(None)
        sh.switch("ws:signage")
        sv = sh.stack.currentWidget()
        assert sh.env == "ws:signage" and sv is sh._ws_views()["ws:signage"]
        sv.cfg = os.path.join(d, "cfg")
        sv.qs = QSettings(os.path.join(d, "signage.ini"), QSettings.IniFormat)
        sv.ask = False
        spj = sv.new_project("Flota de prueba")
        # fase 2: las furgonetas genéricas del catálogo se construyen, se dibujan y se eligen
        svan = next(sv.cat_tree.topLevelItem(0).child(j) for j in range(sv.cat_tree.topLevelItem(0).childCount())
                    if sv.cat_tree.topLevelItem(0).child(j).data(0, Qt.UserRole) == "van_medium_generic")
        sv.cat_tree.setCurrentItem(svan)
        assert sv.v_face.count() == 5 and not sv.v_img.pixmap().isNull()
        sv.use_vehicle()
        assert spj["vehicle"]["id"] == "van_medium_generic" and spj["vehicle"]["precision"] == "illustrative"
        sv.add_variant()
        sv.set_status("approved")                                      # sin ningún diseño no se aprueba (D-344)
        assert sv.doc["status"] == "draft" and not SGM.is_locked(SGM.active_variant(sv.doc))
        # fase 2b: lámina por cara con la vista de Graphics del Shell (guarda en la lámina; Graphics recupera lo suyo)
        import graphics_engine as SGG
        import signage.sheet as SGH
        sh.graphics.ddir = SGG.designs_dir(os.path.join(d, "gcfg"))   # nada en los diseños reales del equipo
        sgprev = sh.graphics.d
        assert len(sv.create_sheet()) == 5
        sv.set_status("approved")                                      # la plantilla del vehículo tampoco cuenta como diseño
        assert not SGM.is_locked(SGM.active_variant(sv.doc)) and sv.open_face("left")
        assert sh.stack.indexOf(sh.graphics) < 0 and sv.gband.view is sh.graphics
        sh.graphics.d["elements"].insert(0, SGG.base_el("shape", 900, 600, 1200, 400, shape="rect", name="Franja"))
        sh.graphics.commit()
        sv.close_face()
        assert sh.stack.indexOf(sh.graphics) >= 0 and sh.graphics.d is sgprev and sv.gband.view is None
        sgleft = SGH.load_face(sv.cfg, spj["id"], SGM.active_variant(sv.doc)["id"], "left")
        assert [e["name"] for e in SGH.art_elements(sgleft)] == ["Franja"]
        assert os.path.getsize(sv.export_proof(os.path.join(d, "signage_prueba.pdf"))) > 1000
        sv.set_status("approved")                                      # con la franja puesta, sí
        ssaved = SGS.STORE.load(sv.cfg, spj["id"])
        assert ssaved["status"] == "approved" and SGM.is_locked(SGM.active_variant(ssaved))
        sv.undo()
        assert sv.doc["status"] == "draft"
        # DTF PRODUCTION: trabajo con un diseño a tamaño real (ppp efectivos) y su estado
        import dtf.model as DTM
        import dtf.store as DTS
        sh.switch("ws:dtf")
        dv = sh.stack.currentWidget()
        assert sh.env == "ws:dtf" and dv is sh._ws_views()["ws:dtf"]
        dv.cfg = os.path.join(d, "cfg")
        dv.qs = QSettings(os.path.join(d, "dtf.ini"), QSettings.IniFormat)
        Image.fromarray(np.full((591, 1181, 4), 200, np.uint8)).save(os.path.join(d, "dtf.png"), dpi=(300, 300))
        djob = DTM.new_job("Prueba DTF")
        dd = DTM.add_design(djob, os.path.join(d, "dtf.png"), qty=2)
        assert abs(dd["size_mm"][0] - 100) < 0.2 and abs(DTM.effective_dpi(djob, dd) - 300) < 1
        dv._set_doc(djob)
        dv._set_status("layout")
        dv.save_now()
        assert DTS.STORE.load(dv.cfg, djob["id"])["status"] == "layout" and dv.d_list.count() == 1
        # DTF: preparación no destructiva (quitar el fondo liso y recortar) con la vista previa sin hilos
        import dtf.prep as DTP
        dv.sync_render = True
        dv.prepare_design()
        dv.prep.add_step("trim")
        assert dv.prep.result is not None and dv.prep.result.full_px == (1181, 591)
        assert DTS.STORE.load(dv.cfg, djob["id"]) and dd["steps"][0]["type"] == "trim"
        assert DTP.issues(dd, DTM.design_asset(djob, dd), dv.prep.result)
        # DTF: tinta blanca del trabajo con choke y la vista combinada sobre la prenda
        dv.show_section("white")
        dv.white.fields["choke_mm"].setValue(0.2)
        assert djob["white"]["choke_mm"] == 0.2 and dv.white.white is not None
        assert dv.white.white.mask.shape == dv.prep.result.img.shape[:2]
        dv.show_section("sheets")                     # planchas: propuesta automática sin solapes
        dres = dv.sheets.auto(False)
        assert dres["placed"] >= 1 and not dres["left"] and not dv.sheets.problems.text()
        # PRODUCT STUDIO: sin el complemento no entra; con él, proyecto, foto copiada a Originales y abrir en Studio
        import product.model as PRM
        import product.store as PRS
        denied.clear()
        sh._entitlements = lambda: EN.Entitlements({"environment.studio.access": None,
                                                    "environment.edits.access": None})
        sh.switch("ws:product")
        assert sh.env != "ws:product" and denied and "PRODUCT STUDIO" in denied[0]
        sh._entitlements = lambda: EN.Entitlements(None)
        sh.switch("ws:product")
        pv = sh.stack.currentWidget()
        assert sh.env == "ws:product" and pv is sh._ws_views()["ws:product"]
        pv.cfg = os.path.join(d, "cfg")
        pv.qs = QSettings(os.path.join(d, "product.ini"), QSettings.IniFormat)
        ppj = PRS.create(pv.cfg, "Catálogo de prueba", os.path.join(d, "producto"), "cosmetica")
        pv._set_doc(ppj)
        pprod = PRM.add_product(pv.doc, "Sérum 30 ml", sku="SR-30")
        pim = PRM.import_photos(pv.doc, pprod["id"], [os.path.join(d, "t0.jpg")])
        assert len(pim) == 1 and os.path.isfile(PRM.image_path(pv.doc, pim[0]))
        assert os.path.isfile(os.path.join(d, "t0.jpg"))   # el de partida no se toca
        pv._changed("Importar")
        pv._refresh_products(pprod["id"])
        pv.im_list.setCurrentRow(0)
        pv.open_image("studio")
        assert sh.env == ENV_STUDIO
        assert PRS.STORE.load(pv.cfg, ppj["id"])["products"][0]["sku"] == "SR-30"
        sh.switch("ws:product")
        # fase 2: recorte clásico (sin descargar nada) → imagen nueva en «Recortes», el original intacto
        import product.cutout as PRC
        pcut = PRC.save(pv.doc, pprod["id"], pim[0]["id"], {"method": "classic"})
        assert pcut and pcut[0]["process"] == "cutout" and os.path.isfile(PRM.image_path(pv.doc, pcut[0]))
        assert os.sep + PRM.CUTOUTS + os.sep in PRM.image_path(pv.doc, pcut[0])
        # fase 3: escena (fondo, sombras y reflejo) con el producto intacto
        import product.scene as PRSC
        pscn = PRSC.save(pv.doc, pprod["id"], pcut[0]["id"], {"background": "gris_estudio", "reflect": 30})
        assert pscn["process"] == "scene" and os.path.isfile(PRM.image_path(pv.doc, pscn))
        pv._changed("Recorte")
        pv.undo()
        pv.undo()
        assert not pv.doc["products"]   # producto y foto, en un solo paso
        # H4: la misma puerta para los 7 entornos (workspaces.gate)
        import derechos as D_
        cat1 = D_.catalog_v1()

        def rights(code):
            return EN.Entitlements({g: None for g in D_.current_composition(cat1, code)["derechos"]})
        denied.clear()
        sh.switch(ENV_EVENTS)
        sh._entitlements = lambda: rights("PF-PHO")
        sh.apply_rights()
        assert sh.env_btn[ENV_VECTOR].property("locked") and not sh.env_btn[ENV_STUDIO].property("locked")
        assert "Incluido en" in sh.env_btn[ENV_VECTOR].toolTip()
        assert sh.switch(ENV_VECTOR) is False and sh.env == ENV_EVENTS and "VECTOR" in denied[-1]
        assert sh.switch(ENV_STUDIO) is True and sh.env == ENV_STUDIO
        assert sh.open_workspace_file(os.path.join(d, "x.pftattoo")) is False and sh.env == ENV_STUDIO
        sh.open_from_flow(ENV_GRAPHICS, os.path.join(d, "no.json"))
        assert sh.env == ENV_STUDIO
        sh._entitlements = lambda: rights("PF-DES")
        sh.refresh_rights()   # ya no tiene Studio: pasa al primer entorno permitido
        assert sh.env == ENV_GRAPHICS and sh._first_env() == ENV_GRAPHICS
        sh._entitlements = lambda: EN.Entitlements(None)
        sh.apply_rights()
        assert not any(b.property("locked") for b in sh.env_btn.values())
        # NIGHTLIFE STUDIO: evento con una sesión importada por copia (el origen no se toca) y su recuento
        import nightlife.model as NLM
        import nightlife.store as NLS
        sh.switch("ws:nightlife")
        nv = sh.stack.currentWidget()
        assert sh.env == "ws:nightlife" and nv is sh._ws_views()["ws:nightlife"]
        nv.cfg = os.path.join(d, "cfg")
        nv.qs = QSettings(os.path.join(d, "nightlife.ini"), QSettings.IniFormat)
        ncard = os.path.join(d, "tarjeta", "DCIM", "100MSDCF")
        os.makedirs(ncard)
        for nn in ("DSC0001", "DSC0002"):
            Image.fromarray(np.full((40, 60, 3), 30, np.uint8)).save(os.path.join(ncard, nn + ".jpg"))
        nev = NLM.new_event("Noche de prueba", "concert", "2026-12-31")
        NLM.add_artist(nev, "DJ de prueba", "dj", "23:30", "01:00")
        nrep = NLM.import_photos(os.path.join(d, "tarjeta"), os.path.join(d, "noche"))
        assert nrep["copied"] == 2 and len(os.listdir(ncard)) == 2
        NLM.link_session(nev, os.path.join(d, "noche"), photographer="Ana", origin="import")
        nv._set_doc(nev)
        nv._set_field("venue.name", "Sala de prueba")
        nv.save_now()
        nsaved = NLS.STORE.load(nv.cfg, nev["id"])
        assert nsaved["venue"]["name"] == "Sala de prueba" and nsaved["artists"][0]["role"] == "dj"
        assert NLM.totals(nv._stats)["photos"] == 2 and nv.t_sess.rowCount() == 1
        # PORTRAIT STUDIO: sesión de retrato con su shot list, luces del esquema y una carpeta de fotos enlazada
        import portrait.store as PRS
        sh.switch("ws:portrait")
        pv = sh.stack.currentWidget()
        assert sh.env == "ws:portrait" and pv is sh._ws_views()["ws:portrait"]
        pv.cfg = os.path.join(d, "cfg")
        pv.qs = QSettings(os.path.join(d, "portrait.ini"), QSettings.IniFormat)
        pv.ask = False
        pdoc = pv.create_project("Retrato de prueba", "corporate", "2026-12-20", "Cliente de prueba")
        pv.l_scheme.setCurrentIndex(pv.l_scheme.findData("rembrandt"))
        pv._apply_recipe()
        pfold = os.path.join(d, "retrato")
        os.makedirs(pfold)
        from PIL import Image as PImage
        for pn, pc in (("r1.jpg", (180, 140, 120)), ("r2.jpg", (150, 120, 100))):
            PImage.new("RGB", (320, 240), pc).save(os.path.join(pfold, pn), quality=90)
        pv.link_folder(pfold)
        pv.save_now()
        psaved = PRS.STORE.load(pv.cfg, pdoc["id"])
        assert psaved["shots"] and len(psaved["lighting"]["lights"]) == 2 and len(psaved["sessions"]) == 1
        assert pv.t_sess.rowCount() == 1 and pv._stats[0]["photos"] == 2
        import ratings as PRT
        pv.show_section("selection")
        assert pv.s_grid.count() == 2
        pv.s_grid.setCurrentRow(0)
        pv.apply_marks(None, rating=4, flag=1)
        pfirst = pv._rows[0]["path"]
        assert PRT.read(pfirst)["rating"] == 4 and pv._picked == 1
        pv.undo()
        assert not PRT.has_marks(pfirst)
        import portrait.retouch as PRTC
        PRT.write(pfirst, flag=1)
        pv.show_section("retouch")
        assert pv.r_list.count() == 1
        pv._set_level("natural")
        assert pv.apply_retouch(wait=True) == 1 and PRTC.photo_level(pfirst) == "natural"
        pv.undo()
        assert PRTC.photo_level(pfirst) == ""
        import portrait.lighting as PLT
        pv.show_section("light")                     # Luz, color y fondo: fondo de estudio en una capa de EDITS
        assert pv.l_list.count() == 1 and pv.apply_light("backdrop", wait=True) == 1
        assert PLT.photo_marks(pfirst) == {"backdrop"}
        pv.undo()
        assert PLT.photo_marks(pfirst) == set()
        pv.show_section("assistant")                 # Asistente: solo propone; aceptar se deshace
        assert pv.frame.current() == "assistant" and pv.a_list is not None
        # ENGRAVING STUDIO: pieza a tamaño real, diseño en la VectorView prestada y SVG con medidas en mm
        import engraving.model as EGM
        import engraving.store as EGS
        sh.switch("ws:engraving")
        ev = sh.stack.currentWidget()
        assert sh.env == "ws:engraving" and ev is sh._ws_views()["ws:engraving"]
        ev.cfg = os.path.join(d, "cfg")
        ev.qs = QSettings(os.path.join(d, "engraving.ini"), QSettings.IniFormat)
        ejob = EGM.new_project("Llavero de prueba", "llavero_rect")
        EGS.save(ev.cfg, ejob)
        ev.open_project(ejob["id"])
        ev.create_design()
        assert ev.designer.view is sh.vector and sh.stack.indexOf(sh.vector) < 0
        ev.close_designer()
        assert sh.stack.indexOf(sh.vector) >= 0 and ev.designer.view is None
        Image.fromarray(np.tile(np.linspace(0, 255, 200).astype(np.uint8), (100, 1))).save(
            os.path.join(d, "grabar.png"), dpi=(254, 254))   # 20 × 10 mm: foto → grabado con el motor común
        EGM.import_into_design(ev.doc, ev._pdir(), os.path.join(d, "grabar.png"))
        ev.show_section("image")
        ev.image_page.refresh()
        ev.image_page._apply_preset()
        ev.image_page.compute_now()
        assert ev.image_page.result.px == (200, 100) and 0.4 < ev.image_page.result.coverage < 0.6
        erec = EGM.export_svg(ev.doc, os.path.join(d, "llavero.svg"))
        assert erec["images"][0]["px"] == [200, 100]
        with open(os.path.join(d, "llavero.svg"), encoding="utf-8") as f:
            assert 'width="50mm" height="30mm"' in f.read()
        import engraving.materials as EGMT            # material de la biblioteca → operaciones por color
        import engraving.operations as EGOP
        emat = EGMT.new_material("Abedul de prueba", "contrachapado")
        EGMT.set_recipe(emat, "image", {"power": 40, "speed": 3000})
        EGMT.Library(ev.cfg).save(emat)
        ev.show_section("material")
        ev.material_page.refresh(select=emat["id"])
        ev.material_page.use_in_job()
        ev.show_section("operations")
        assert ev.ops_page.table.rowCount() == 1 and EGOP.by_key(ev.doc, "image")["power"] == 40
        # CELEBRATION STUDIO: con EVENTS sin el complemento no entra; con todo, boda del perfil, persona menor sin
        # quién firma (no cuenta), caras que no se pueden encender, guardar y deshacer
        import celebration.model as CLM
        import celebration.profiles as CLP
        import celebration.store as CLS
        denied.clear()
        sh._entitlements = lambda: EN.Entitlements({"environment.events.access": None})
        sh.switch("ws:celebration")
        assert sh.env != "ws:celebration" and denied and "CELEBRATION STUDIO" in denied[0]
        sh._entitlements = lambda: EN.Entitlements(None)
        sh.switch("ws:celebration")
        cv = sh.stack.currentWidget()
        assert sh.env == "ws:celebration" and cv is sh._ws_views()["ws:celebration"]
        cv.cfg = os.path.join(d, "cfg")
        cv.qs = QSettings(os.path.join(d, "celebration.ini"), QSettings.IniFormat)
        cmsgs = []
        cv._info, cv._ask = cmsgs.append, (lambda text: True)
        cdoc = CLM.new_project("Boda de prueba", "boda", "2027-06-12",
                               CLP.for_type(CLP.all_profiles(cv.cfg), "boda"))
        cv._set_doc(cdoc)
        cleo = CLM.add(cv.doc, "participants", name="Leo", role="nino", minor=True, consent={"image": "si"})
        cv._changed("Persona")
        assert CLM.consent_state(cleo) == "tutor"
        cv._toggle_faces(True)
        assert not cv.doc["privacy"]["face_recognition"] and cmsgs
        cv.save_now()
        csaved = CLS.load(cv.cfg, cdoc["id"])
        assert len(csaved["moments"]) >= 10 and csaved["participants"][0]["minor"]
        cv.undo()
        assert not cv.doc["participants"] and cv.tables["moments"][0].t.rowCount() == len(cdoc["moments"])
        # fase 2: una sesión de Events analizada (sin fotos de verdad) enlazada como fuente, en la sección Fotos
        import json
        cwork = os.path.join(d, "cel_fotos", "Editadas", ".phootflow")
        os.makedirs(cwork)
        with open(os.path.join(cwork, "analisis.json"), "w", encoding="utf-8") as f:
            json.dump({"F1.ARW": {"sig": "x", "data": {"when": "2027-06-12T12:40:00", "keep": True,
                                                       "meta": {"make": "SONY", "model": "ILCE-6700"}}}}, f)
        cv.show_section("photos")
        assert cv.photos.link_session(os.path.join(d, "cel_fotos"), team="") and cv.photos.grid.count() == 1
        # SPORTS STUDIO: sin el complemento no entra; con todo, un club con plantilla CSV (dorsal repetido y
        # menores), un partido con su sesión de Events, caras que no se encienden, guardar y deshacer
        import sports.model as SPM
        import sports.store as SPS
        denied.clear()
        sh._entitlements = lambda: EN.Entitlements({"environment.events.access": None})
        sh.switch("ws:sports")
        assert sh.env != "ws:sports" and denied and "SPORTS STUDIO" in denied[0]
        sh._entitlements = lambda: EN.Entitlements(None)
        sh.switch("ws:sports")
        spv = sh.stack.currentWidget()
        assert sh.env == "ws:sports" and spv is sh._ws_views()["ws:sports"]
        spv.cfg = os.path.join(d, "cfg")
        spv.qs = QSettings(os.path.join(d, "sports.ini"), QSettings.IniFormat)
        smsgs = []
        spv._info, spv._ask = smsgs.append, (lambda text: True)
        spv._run_import_dialog = lambda dlg: dlg.plan is not None
        spv.create_club("CD Prueba", "club", ["futbol"])
        spcsv = os.path.join(d, "plantilla.csv")
        with open(spcsv, "w", encoding="utf-8") as f:
            f.write("Nombre;Apellidos;Dorsal;Equipo;Año\nAna;López;10;Infantil A;2013\nLeo;Ruiz;10;Infantil A;2012\n")
        spv.import_roster(spcsv)
        assert len(spv.doc["athletes"]) == 2 and all(a["minor"] for a in spv.doc["athletes"])
        assert "dorsal 10" in spv.p_warn.text() and spv.doc["teams"][0]["name"] == "Infantil A"
        spe = SPM.add(spv.doc, "events", rival="CF Rival", teams=[spv.doc["teams"][0]["id"]])
        spv._changed("Evento")
        spv._refresh_all(select={"events": spe["id"]})
        spv.link_session(d, who="")
        assert spv.t_sess.rowCount() == 1 and int(spv.t_sess.item(0, 2).text()) >= 1
        spv.c_faces.setChecked(True)
        assert spv.doc["privacy"]["face_recognition"]      # encendido de fábrica (D-348)
        for i in range(spv.nav.count()):
            spv.nav.setCurrentRow(i)
        spv.save_now()
        assert len(SPS.STORE.load(spv.cfg, spv.doc["id"])["events"][0]["sessions"]) == 1
        spv.undo()
        assert not spv.doc["events"][0]["sessions"]
        sh.switch(ENV_EVENTS)
        assert sh.stack.currentWidget() is sh.events
        # licencias: sin red ni licencia (el build no tiene clave); solo que el módulo y sus diálogos cargan
        assert LIC.decode_token("x.y") is None and len(LIC.fingerprint()) == 32
        LIC._dialog_classes()[0](LIC.Estado(False, "sin_licencia", "prueba")).close()
        import errores
        assert not errores.selftest(log=lambda *_: None), "registro de errores"
        left = _selftest_cleanup(d)
        with open(log, "w", encoding="utf-8") as f:
            f.write(f"OK {__version__} libraw {rawpy.libraw_version} archivos {n}\n" + left)
        return 0
    except Exception:
        with open(log, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        return 1


def _selftest_cleanup(d: str) -> str:
    """Tras un selftest que pasa: borra solo la carpeta que creó (su ruta exacta). Lo que algo aún tenga abierto se
    vuelve a intentar al salir del proceso. Devuelve la línea para el log ("" si se borró entera)."""
    import atexit
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    if not os.path.exists(d):
        return ""
    atexit.register(shutil.rmtree, d, True)
    return f"Carpeta de la prueba aún en uso, se borra al salir: {d}\n"


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--actualizar-con" in sys.argv:  # prueba del build: actualizar con este instalador y reabrir en selftest
        updater.run_setup_and_restart(sys.argv[sys.argv.index("--actualizar-con") + 1], "--selftest")
        sys.exit(0)
    import user_settings
    user_settings.install()                 # D-447: los ajustes de la persona activa (con una, el registro de siempre)
    migrate_old_config()
    try:                                    # modo Nube (D-437): las bases que bajaron, antes de abrirlas
        from storage import mirror as _MR
        _MR.apply_pending(CFG_DIR)
    except Exception:  # noqa: BLE001
        pass
    import errores
    errores.install()                       # informes de errores: solo en este equipo, nada se envía
    app = make_app()
    import errores_ui as EU
    EU.install_qt_handler()
    import shell_theme as ST
    ST.start(QSettings(APP, APP))
    if not LIC.ensure():
        sys.exit(0)
    import usuario_clave_ui as UK           # la clave de este equipo (D-449): sin llave, no hace nada
    if not UK.at_start(CFG_DIR, any(os.path.isfile(a) for a in sys.argv[1:])):
        sys.exit(0)
    m = Shell()
    m.show()
    m._errores = EU.install(m)              # avisos, y el del cierre en seco de la vez anterior
    try:
        SF.register()  # doble clic en «<sesión>.phootflow» abre la sesión
    except OSError:
        pass
    from visor import bridge as VB
    m._visor = VB.install(m, sys.argv)      # «Abrir en…» del Visor, con PhootFlow abierto o recién arrancado (D-284)
    arg = SF.session_arg(sys.argv)
    if arg:
        QTimer.singleShot(0, lambda w=m: w.open_session_file(arg))  # su propia referencia: luego va «del m»
    ws_arg = next((a for a in sys.argv[1:] if not a.startswith("--") and os.path.isfile(a)
                   and WG.workspace_for_file(a)), "")
    if ws_arg:  # documento de un workspace (.pftattoo): por la misma puerta
        QTimer.singleShot(0, lambda w=m: w.open_workspace_file(os.path.abspath(ws_arg)))
    LIC.watch(m)
    code = app.exec()
    errores.closed_well()                   # cierre limpio: se borra la marca de sesión
    del m
    sys.exit(code)


if __name__ == "__main__":
    main()
