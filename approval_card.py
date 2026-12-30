"""Tarjeta de aprobación común (Qt; maqueta «Tarjeta de aprobación» de la página «Asistente e IA» del lienzo).

`ApprovalCard(view)` pinta un `approval.ApprovalView`: título, qué hará, cambios, archivos, etiquetas (se deshace /
no se deshace, sale del equipo, coste «≈»), «Por qué pregunto» y los botones Aprobar · Cambiar… · Saltar este paso ·
Cancelar la tarea. «Confía en esta tarea» solo aparece si `approval.can_trust` (nunca con las reglas fijas).
`answered(dict)` lleva la respuesta de `approval.response`. Caducada: solo se puede saltar o cancelar.

La usan el AI SYSTEM y Academy («Hazlo por mí»: `approval.from_recipe_step`); `ask(parent, view)` la abre en una
ventana y devuelve la respuesta o None."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

import approval as AP
import settings_link as SL
import theme as T

QSS = f"""
QFrame#apCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-left: 3px solid {T.WARN};
    border-radius: 12px; }}
QFrame#apCard[expired="true"] {{ border-left-color: {T.FAINT}; }}
QLabel#apKicker {{ color: {T.WARN}; font-size: 10.5px; font-weight: 700; letter-spacing: 0.6px; }}
QLabel#apTitle {{ color: {T.lit()}; font-size: 15px; font-weight: 700; }}
QLabel#apText {{ color: {T.TEXT}; font-size: 12.5px; }}
QLabel#apMuted {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#apTag {{ border-radius: 8px; padding: 1px 8px; font-size: 11px; background: {T.SURFACE_3}; color: {T.TEXT}; }}
QLabel#apTag[tone="ok"] {{ color: {T.OK}; background: {T.veil(T.OK, 0.13)}; }}
QLabel#apTag[tone="warn"] {{ color: {T.WARN}; background: {T.veil(T.WARN, 0.14)}; }}
QLabel#apTag[tone="danger"] {{ color: {T.DANGER}; background: rgba(229,72,77,0.14); }}
QFrame#apWhy {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 8px; }}
QPushButton#apLink {{ background: transparent; border: 0; color: {T.MUTED}; padding: 0; font-size: 11.5px; }}
QPushButton#apLink:hover {{ color: {T.TEXT_STRONG}; }}
"""

RULE_TEXT = {"share": "Comparte con otras personas", "send": "Envía algo en tu nombre", "manufacture": "Va a fabricación",
             "delete": "Borra y no se deshace", "cost": "Cuesta dinero", "external": "Sale de este equipo"}


def _label(text: str, name: str, wrap: bool = True) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def _tag(text: str, tone: str = "") -> QLabel:
    lb = QLabel(SL.tr(text))
    lb.setObjectName("apTag")
    lb.setProperty("tone", tone)
    return lb


class ApprovalCard(QFrame):
    answered = Signal(dict)

    def __init__(self, view: AP.ApprovalView, parent: QWidget | None = None, allow_change: bool = True):
        super().__init__(parent)
        self.view = view
        self.setObjectName("apCard")
        self.setStyleSheet(QSS)
        is_expired = AP.expired(view)
        self.setProperty("expired", is_expired)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        kicker = {"plan": "APROBAR EL PLAN", "task_trust": "CONFIANZA EN LA TAREA"}.get(view.scope, "APROBAR ESTE PASO")
        v.addWidget(_label(SL.tr(kicker), "apKicker"))
        v.addWidget(_label(view.title, "apTitle"))
        if view.summary:
            v.addWidget(_label(view.summary, "apText"))
        for c in view.changes[:8]:
            v.addWidget(_label("•  " + c, "apText"))
        if len(view.changes) > 8:
            v.addWidget(_label(SL.tr("…y {n} más").format(n=len(view.changes) - 8), "apMuted"))
        if view.files:
            shown = ", ".join(f.replace("\\", "/").rsplit("/", 1)[-1] for f in view.files[:4])
            more = f" (+{len(view.files) - 4})" if len(view.files) > 4 else ""
            v.addWidget(_label(SL.tr("Archivos: ") + shown + more, "apMuted"))
        tags = QHBoxLayout()
        tags.setSpacing(6)
        tags.addWidget(_tag("Se deshace con Ctrl+Z", "ok") if view.reversible else _tag("No se deshace", "danger"))
        if view.external:
            tags.addWidget(_tag("Sale del equipo", "warn"))
        if view.cost_estimate_eur:
            tags.addWidget(_tag("≈ {c:.2f} €".format(c=view.cost_estimate_eur).replace(".", ","), "warn"))
        for r in view.fixed:
            if r not in ("external", "cost"):
                tags.addWidget(_tag(RULE_TEXT[r], "warn"))
        tags.addStretch(1)
        v.addLayout(tags)
        if view.why:
            why = QFrame()
            why.setObjectName("apWhy")
            wv = QVBoxLayout(why)
            wv.setContentsMargins(10, 8, 10, 8)
            wv.setSpacing(2)
            wv.addWidget(_label(SL.tr("Por qué pregunto"), "apMuted"))
            wv.addWidget(_label(view.why, "apText"))
            v.addWidget(why)
        self.trust = QCheckBox(SL.tr("Confía en esta tarea: no vuelvas a preguntarme esto hasta que acabe"))
        self.trust.setVisible(AP.can_trust(view) and not is_expired)
        v.addWidget(self.trust)
        self.change_box = QLineEdit()
        self.change_box.setPlaceholderText(SL.tr("¿Qué cambio? Escríbelo y pulsa Intro"))
        self.change_box.returnPressed.connect(self._send_change)
        self.change_box.hide()
        v.addWidget(self.change_box)
        if is_expired:
            v.addWidget(_label(SL.tr("Ha caducado: la tarea está en pausa y no hará nada sola."), "apMuted"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.b_approve = QPushButton(SL.tr("Aprobar"))
        self.b_approve.setObjectName("primary")
        self.b_approve.setEnabled(not is_expired)
        self.b_approve.clicked.connect(lambda: self._answer("approve"))
        self.b_change = QPushButton(SL.tr("Cambiar…"))
        self.b_change.setObjectName("ghost")
        self.b_change.setEnabled(not is_expired)
        self.b_change.setVisible(allow_change)
        self.b_change.clicked.connect(self._open_change)
        self.b_skip = QPushButton(SL.tr("Saltar este paso"))
        self.b_skip.setObjectName("ghost")
        self.b_skip.clicked.connect(lambda: self._answer("reject"))
        row.addWidget(self.b_approve)
        row.addWidget(self.b_change)
        row.addWidget(self.b_skip)
        row.addStretch(1)
        self.b_cancel = QPushButton(SL.tr("Cancelar la tarea"))
        self.b_cancel.setObjectName("apLink")
        self.b_cancel.setCursor(Qt.PointingHandCursor)
        self.b_cancel.clicked.connect(lambda: self._answer("cancel_task"))
        row.addWidget(self.b_cancel)
        v.addLayout(row)
        if view.scope == "plan":
            self.b_skip.setText(SL.tr("No, gracias"))
        self.result: dict | None = None

    def _open_change(self) -> None:
        self.change_box.show()
        self.change_box.setFocus()

    def _send_change(self) -> None:
        if self.change_box.text().strip():
            self._answer("change", self.change_box.text().strip())

    def _answer(self, kind: str, text: str = "") -> None:
        self.result = AP.response(self.view, kind, text, trust=self.trust.isChecked())
        for b in (self.b_approve, self.b_change, self.b_skip, self.b_cancel):
            b.setEnabled(False)
        self.answered.emit(self.result)


def ask(parent, view: AP.ApprovalView, allow_change: bool = True) -> dict | None:
    """La tarjeta en una ventana; devuelve la respuesta o None si se cierra sin contestar (la tarea sigue esperando)."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(SL.tr("Aprobar"))
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(12, 12, 12, 12)
    card = ApprovalCard(view, allow_change=allow_change)
    card.answered.connect(lambda _r: dlg.accept())
    lay.addWidget(card)
    dlg.setMinimumWidth(460)
    fc = getattr(parent.window() if parent is not None else None, "frame_c", None)
    if fc is not None and fc.on:                 # el marco nuevo: donde la mascota, y sin ella en el modo IA
        import shell_frame_views as FV
        FV.approval(fc, dlg)
    dlg.exec()
    return card.result
