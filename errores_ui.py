"""Registro de errores en la ventana (fase 2 de docs/registro_errores.md): avisos, «Enviar informe», informes
guardados y el grupo «Informes de errores» de Ajustes › Privacidad.

Sin servidor todavía: «Enviar» solo marca el informe en este equipo (`errores.mark_to_send`); nada sale de aquí.
Los avisos llegan del capturador desde cualquier hilo y se muestran en el principal (`_Bridge`)."""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, Qt, QTimer, Signal, qInstallMessageHandler, QtMsgType
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

import errores

MODULES = {"events": "EVENTS", "studio": "STUDIO", "edits": "EDITS", "graphics": "GRAPHICS", "vector": "VECTOR",
           "flow": "FLOW", "fashion": "FASHION", "library": "LIBRARY", "forms": "FORMS", "sculpt": "SCULPT",
           "render": "RENDER"}
SWITCH = "Diagnóstico técnico (informes de errores)"   # D-148: el mismo permiso que en INSIGHTS
NO_SERVER = ("Todavía no hay servidor: los informes se quedan en este equipo, ya limpios, y puedes verlos y "
             "borrarlos cuando quieras.")
WHAT = ("Cuando algo falla, PhootFlow lo apunta en este equipo para corregirlo en próximas versiones. Con el "
        "interruptor encendido se enviaría: el "
        "tipo de error, en qué parte del código ocurrió, la versión de PhootFlow, Windows y las bibliotecas, qué "
        "módulo usabas y las últimas acciones del programa (sin contenido). No se envía nunca: tus fotos, diseños "
        "ni archivos; nombres de archivos o carpetas; nombres de clientes; correos; lo que escribes; tu licencia. "
        "Las rutas van recortadas (<usuario>\\…\\*.ARW). Responsable: PhootFlow (David). Finalidad: corregir "
        "errores. Base: tu consentimiento (art. 6.1.a RGPD), que retiras aquí en un clic sin perder nada. De cada "
        "error se guarda una muestra y del resto solo cuántas veces sale; los comentarios se borran a los 30 días "
        "y todo lo demás como mucho a los 180. Solo lo ve el equipo de PhootFlow. Para ver o borrar lo enviado, "
        "da tu id de informes.")


def module_name(rep: dict) -> str:
    env = (rep.get("contexto") or {}).get("entorno") or ""
    return MODULES.get(env, "PhootFlow")


def pretty(rep: dict) -> str:
    return json.dumps(rep, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- de cualquier hilo al principal
class _Bridge(QObject):
    report = Signal(dict)


class Host:
    """Lo que `install` deja colgado del Shell: el puente y la ventana de aviso abierta."""

    def __init__(self, parent: QWidget | None):
        self.parent = parent
        self.bridge = _Bridge()
        self.bridge.report.connect(self.show_notice, Qt.QueuedConnection)
        self.notice = None
        self.ask = True                 # pruebas: False = sin diálogos modales

    def on_report(self, rep: dict) -> None:   # desde cualquier hilo
        self.bridge.report.emit(dict(rep))

    def show_notice(self, rep: dict) -> None:
        try:
            if self.notice is not None:
                self.notice.close()
            self.notice = Notice(rep, self.parent, self)
            self.notice.show()
        except Exception:
            pass

    def show_previous_crash(self) -> None:
        rep = errores.previous_crash()
        if rep:
            n = Notice(rep, self.parent, self, crash=True)
            self.notice = n
            n.show()


class Notice(QDialog):
    """Aviso no modal: «Algo ha fallado en Studio» (o el cierre en seco de la vez anterior)."""

    def __init__(self, rep: dict, parent=None, host: Host | None = None, crash: bool = False):
        super().__init__(parent)
        self.rep, self.host = rep, host
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("PhootFlow")
        v = QVBoxLayout(self)
        on = errores.sending()
        if crash:
            title = "PhootFlow se cerró inesperadamente la última vez"
            text = "Ha quedado un informe en este equipo para poder corregirlo."
        else:
            title = "Algo ha fallado en %s" % module_name(rep)
            text = "PhootFlow puede seguir, pero conviene guardar lo que estés haciendo."
        if on:
            errores.mark_to_send(rep["id"])
            text += " Tienes encendido «Diagnóstico técnico»: el informe queda guardado para enviarlo (hoy no sale nada)."
        t = QLabel(title)
        t.setObjectName("h2")
        v.addWidget(t)
        lab = QLabel(text)
        lab.setWordWrap(True)
        v.addWidget(lab)
        row = QHBoxLayout()
        row.addStretch(1)
        self.b_send = QPushButton("Enviar informe")
        self.b_send.setVisible(not on)
        self.b_send.clicked.connect(self._send)
        b_det = QPushButton("Detalles")
        b_det.clicked.connect(lambda: show_json(self.rep, self))
        b_close = QPushButton("Cerrar" if on else "Ahora no")
        b_close.clicked.connect(self.close)
        for b in (self.b_send, b_det, b_close):
            row.addWidget(b)
        v.addLayout(row)

    def _send(self) -> None:
        d = SendDialog(self.rep, self.parent())
        self.close()
        d.show()


class SendDialog(QDialog):
    """«Enviar informe» (§7.3): comentario, contactarme y enviar los próximos. Sin servidor: se marca aquí."""

    def __init__(self, rep: dict, parent=None):
        super().__init__(parent)
        self.rep = rep
        self.setWindowTitle("Enviar informe")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        t = QLabel("Algo ha fallado en %s" % module_name(rep))
        t.setObjectName("h2")
        v.addWidget(t)
        intro = QLabel("¿Nos envías un informe para corregirlo? No incluye tus fotos ni nombres de archivos.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        see = QPushButton("Ver qué se envía")
        see.clicked.connect(lambda: show_json(errores.cola.get(rep["id"]) or rep, self))
        v.addWidget(see, 0, Qt.AlignLeft)
        v.addWidget(QLabel("¿Qué estabas haciendo? (opcional)"))
        self.comment = QPlainTextEdit()
        self.comment.setFixedHeight(80)
        v.addWidget(self.comment)
        hint = QLabel("No escribas nombres, correos ni datos de clientes.")
        hint.setObjectName("muted")
        v.addWidget(hint)
        self.contact = QCheckBox("Podéis contactarme sobre este error (se enviará con mi licencia)")
        self.auto = QCheckBox("Encender «Diagnóstico técnico»: enviar los próximos automáticamente")
        v.addWidget(self.contact)
        v.addWidget(self.auto)
        note = QLabel(NO_SERVER)
        note.setWordWrap(True)
        note.setObjectName("muted")
        v.addWidget(note)
        bb = QDialogButtonBox()
        bb.addButton("Enviar", QDialogButtonBox.AcceptRole)
        bb.addButton("Ahora no", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def accept(self) -> None:
        errores.mark_to_send(self.rep["id"], self.comment.toPlainText(), self.contact.isChecked())
        if self.auto.isChecked():
            errores.set_sending(True, "ventana")
        super().accept()


def show_json(rep: dict | None, parent=None) -> QDialog:
    d = QDialog(parent)
    d.setWindowTitle("Lo que se enviaría")
    d.setAttribute(Qt.WA_DeleteOnClose)
    d.resize(640, 520)
    v = QVBoxLayout(d)
    t = QPlainTextEdit(pretty(rep or {}))
    t.setReadOnly(True)
    v.addWidget(t)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(d.close)
    v.addWidget(bb)
    d.show()
    return d


class ReportsDialog(QDialog):
    """Informes guardados en este equipo: ver cada uno tal cual saldría, borrar uno o todos."""

    def __init__(self, parent=None, ask: bool = True):
        super().__init__(parent)
        self.ask = ask
        self.setWindowTitle("Informes de errores guardados")
        self.resize(760, 520)
        h = QHBoxLayout(self)
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._show)
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_del = QPushButton("Borrar este")
        self.b_del.clicked.connect(self._delete_one)
        self.b_all = QPushButton("Borrar todos…")
        self.b_all.clicked.connect(self._delete_all)
        row.addWidget(self.b_del)
        row.addWidget(self.b_all)
        left.addLayout(row)
        note = QLabel(NO_SERVER)
        note.setWordWrap(True)
        note.setObjectName("muted")
        left.addWidget(note)
        h.addLayout(left, 2)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        h.addWidget(self.text, 3)
        self.reload()

    def reload(self) -> None:
        self.list.clear()
        for r in errores.pending():
            when = (r.get("ultima") or r.get("ocurrido") or "")[:16].replace("T", " ")
            mark = " · para enviar" if r.get("para_enviar") else ""
            it = QListWidgetItem("%s · %s · ×%d · %s%s" % (when, r.get("tipo", "?"), int(r.get("veces", 1)),
                                                           module_name(r), mark))
            it.setData(Qt.UserRole, r["id"])
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.text.setPlainText("No hay informes guardados.")
        self.b_del.setEnabled(self.list.count() > 0)
        self.b_all.setEnabled(self.list.count() > 0)

    def _show(self, it, _prev=None) -> None:
        if it is None:
            return
        self.text.setPlainText(pretty(errores.cola.get(it.data(Qt.UserRole)) or {}))

    def _delete_one(self) -> None:
        it = self.list.currentItem()
        if it is not None:
            errores.delete(it.data(Qt.UserRole))
            self.reload()

    def _delete_all(self) -> None:
        if self.ask and QMessageBox.question(self, "Borrar informes", "¿Borrar todos los informes guardados en "
                                             "este equipo?") != QMessageBox.Yes:
            return
        errores.delete_all()
        self.reload()


# ---------------------------------------------------------------- Ajustes › Privacidad
class SettingsRows(QObject):
    """El grupo «Informes de errores» de Ajustes › Privacidad (sobre `app_settings_ui.Page`)."""

    def __init__(self, page, parent: QWidget | None = None, cfg: str | None = None, on_change=None):
        super().__init__(parent)
        import app_settings_ui as ASU
        self.parent_w, self.cfg, self.on_change = parent, cfg, on_change
        g = page.group("Informes de errores")
        self.toggle = ASU.Toggle(errores.sending(cfg))
        self.toggle.clicked.connect(self._switch)
        self.row = g.add(SWITCH, "Apagado por defecto. Es el mismo permiso que en la bienvenida (no hay otro). "
                         + NO_SERVER, self.toggle, "new", key="errors")
        g.add("Qué se envía y qué no", WHAT, None, key="errors_what")
        w = QWidget()
        hh = QHBoxLayout(w)
        hh.setContentsMargins(0, 0, 0, 0)
        self.l_id = QLabel()
        self.l_id.setObjectName("ajVal")
        self.l_id.setTextInteractionFlags(Qt.TextSelectableByMouse)
        b_copy, b_new = ASU.button("Copiar"), ASU.button("Generar otro")
        b_copy.clicked.connect(self._copy)
        b_new.clicked.connect(self._new_id)
        for x in (self.l_id, b_copy, b_new):
            hh.addWidget(x)
        g.add("Id de informes", "No sale de tu licencia ni de este equipo. Dalo si quieres ver o borrar lo "
              "enviado", w, key="errors_id")
        w2 = QWidget()
        h2 = QHBoxLayout(w2)
        h2.setContentsMargins(0, 0, 0, 0)
        self.l_count = QLabel()
        self.l_count.setObjectName("ajVal")
        b_see, self.b_clear = ASU.button("Ver…"), ASU.button("Borrar…")
        b_see.clicked.connect(self._see)
        self.b_clear.clicked.connect(self._clear)
        for x in (self.l_count, b_see, self.b_clear):
            h2.addWidget(x)
        g.add("Informes guardados en este equipo", "Ya limpios: es exactamente lo que saldría", w2,
              key="errors_saved")
        self.ask = True
        self.refresh()

    def refresh(self) -> None:
        self.toggle.blockSignals(True)
        self.toggle.setChecked(errores.sending(self.cfg))
        self.toggle.blockSignals(False)
        self.toggle.update()
        rid = errores.report_id()
        self.l_id.setText(rid[:8] + "…")
        self.l_id.setToolTip(rid)
        n = len(errores.pending())
        self.l_count.setText("Ninguno" if n == 0 else ("1 informe" if n == 1 else "%d informes" % n))
        self.b_clear.setEnabled(n > 0)

    def _switch(self, on: bool) -> None:
        errores.set_sending(bool(on), "ajustes", self.cfg)
        if self.on_change:
            self.on_change()

    def _copy(self) -> None:
        QApplication.clipboard().setText(errores.report_id())

    def _new_id(self) -> None:
        if self.ask and QMessageBox.question(self.parent_w, "Id de informes", "¿Generar otro id? Los informes "
                                             "anteriores quedarán sueltos.") != QMessageBox.Yes:
            return
        errores.new_report_id()
        self.refresh()

    def _see(self) -> None:
        d = ReportsDialog(self.parent_w, self.ask)
        d.finished.connect(lambda *_: self.refresh())
        d.show()
        self.dialog = d

    def _clear(self) -> None:
        if self.ask and QMessageBox.question(self.parent_w, "Borrar informes", "¿Borrar todos los informes "
                                             "guardados en este equipo?") != QMessageBox.Yes:
            return
        errores.delete_all()
        self.refresh()


# ---------------------------------------------------------------- mensajes de Qt
_prev_qt = None


def _qt_handler(kind, ctx, msg):
    try:
        if kind == QtMsgType.QtFatalMsg:
            errores.qt_message("fatal", msg)
        elif kind == QtMsgType.QtCriticalMsg:
            errores.qt_message("critical", msg)
    except BaseException:
        pass
    if _prev_qt is not None:
        _prev_qt(kind, ctx, msg)
    elif kind != QtMsgType.QtDebugMsg:
        import sys
        try:
            sys.stderr.write(msg + "\n")
        except Exception:
            pass


def install_qt_handler() -> None:
    """Fatales de Qt → informe guardado antes de que Qt aborte; críticos → rastro. Encadena con el anterior."""
    global _prev_qt
    _prev_qt = qInstallMessageHandler(_qt_handler)


def install(parent: QWidget | None = None) -> Host:
    """Avisos en pantalla y el del cierre en seco de la vez anterior (tras arrancar). Lo llama `main()`."""
    host = Host(parent)
    errores.add_listener(host.on_report)
    QTimer.singleShot(1500, host.show_previous_crash)
    return host
