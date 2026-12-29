"""Bienvenida de la primera vez en tres pasos (aprobada por David: maqueta «Bienvenida la primera vez · A» de la página
«Asistente e IA»). Pantalla en la zona de trabajo del Shell, como la bienvenida; al acabar, la bienvenida de siempre.

1. Cómo empezar: el estilo de la bienvenida (tarjetas A, lista B, buscar C).
2. Tu asistente: el modo (Híbrido recomendado y elegido, D-172 C) y la mascota (Pula elegida; las que no tienen sus
   animaciones dicen «Animaciones en preparación», D-169).
3. Tus datos: el permiso de INSIGHTS (FI-13): cuatro permisos apagados y tres botones del mismo tamaño. Se guarda solo en
   este equipo; no se envía nada.

Cada paso se puede saltar y todo se cambia después en Ajustes (enlaces «Cambiar en Ajustes ›»)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

import ai_mode as AM
import first_run as FR
import insights_consent as IC
import mascots as MS
import settings_link as SL
import shell_welcome as W
import shell_inside_old as OLD
import theme as T

QSS = f"""
QWidget#firstRun {{ background: {T.SURFACE}; }}
QLabel#frKicker {{ color: {T.ACCENT_HOVER}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#frTitle {{ color: #FFFFFF; font-size: 26px; font-weight: 800; }}
QLabel#frLead {{ color: {T.MUTED}; font-size: 13px; }}
QLabel#frSection {{ color: {T.TEXT}; font-size: 13px; font-weight: 700; }}
QLabel#frStep {{ color: {T.FAINT}; font-size: 12px; }}
QLabel#frStep[on="true"] {{ color: {T.TEXT_STRONG}; font-weight: 700; }}
QLabel#frStep[done="true"] {{ color: {T.OK}; }}
QFrame#frDot {{ background: {T.LINE}; border-radius: 4px; }}
QFrame#frDot[on="true"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
QFrame#frChoice {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 12px; }}
QFrame#frChoice:hover {{ border-color: {T.FAINT}; }}
QFrame#frChoice[on="true"] {{ border: 2px solid {T.ACCENT}; }}
QLabel#frChoiceTitle {{ color: #FFFFFF; font-size: 14px; font-weight: 700; }}
QLabel#frChoiceText {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#frBadge {{ color: {T.ACCENT_HOVER}; background: rgba(245,13,138,0.14); border-radius: 8px; padding: 1px 7px;
    font-size: 10.5px; font-weight: 700; }}
QFrame#frPerm {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QLabel#frNote {{ color: {T.FAINT}; font-size: 11.5px; }}
QPushButton#frEqual {{ min-width: 170px; padding: 9px 14px; border-radius: 8px; background: {T.SURFACE_3};
    border: 1px solid {T.LINE}; color: {T.TEXT_STRONG}; font-weight: 600; }}
QPushButton#frEqual:hover {{ border-color: {T.FAINT}; }}
QPushButton#frEqual:checked {{ border: 2px solid {T.ACCENT}; }}
QPushButton#frSkip {{ background: transparent; border: 0; color: {T.MUTED}; }}
QPushButton#frSkip:hover {{ color: {T.TEXT_STRONG}; }}
"""

STYLE_TEXT = {"cards": ("A · Tarjetas", "¿Qué quieres hacer hoy? Tarjetas grandes, lo reciente y tus perfiles."),
              "list": ("B · Lista", "Una pestaña de inicio compacta: todo en listas, rápida de leer."),
              "diary": ("C · Diario", "Lo que has hecho, día a día: elige un trabajo y sigue por donde ibas.")}


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lb = QLabel(SL.tr(text))
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _repolish(w, **props) -> None:
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)


class Choice(QFrame):
    """Tarjeta que se elige con un clic (estilo y modo)."""

    picked = Signal(str)

    def __init__(self, key: str, title: str, text: str, badge: str = "", parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("frChoice")
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(_label(title, "frChoiceTitle"))
        if badge:
            h.addWidget(_label(badge, "frBadge"))
        h.addStretch(1)
        v.addLayout(h)
        v.addWidget(_label(text, "frChoiceText", True))
        v.addStretch(1)

    def set_on(self, on: bool) -> None:
        _repolish(self, on=on)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.picked.emit(self.key)
        super().mouseReleaseEvent(e)


class FirstRunScreen(QWidget):
    """Los pasos que tocan (`first_run.steps`). `finished()` al acabar o saltarlo todo."""

    finished = Signal()

    def __init__(self, settings, cfg_dir: str, steps=None, parent=None):
        super().__init__(parent)
        self.s = settings
        self.cfg = cfg_dir
        self.steps = list(steps if steps is not None else FR.steps(settings, cfg_dir)) or ["style"]
        self.answered = False
        self.perms = IC.none()
        self.style_key = W.style_of(settings.value(W.STYLE_KEY, W.DEFAULT_STYLE))
        self.mode = AM.get(settings)
        self.mascot = MS.chosen(settings)
        self.setObjectName("firstRun")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(56, 36, 56, 28)
        root.setSpacing(18)
        root.addLayout(self._progress())
        self.stack = QStackedWidget()
        build = {"style": self._page_style, "assistant": self._page_assistant, "insights": self._page_insights}
        for k in self.steps:
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.NoFrame)
            sc.setWidget(build[k]())
            self.stack.addWidget(sc)
        root.addWidget(self.stack, 1)
        foot = QHBoxLayout()
        self.skip = QPushButton(SL.tr("Saltar este paso"))
        self.skip.setObjectName("frSkip")
        self.skip.setCursor(Qt.PointingHandCursor)
        self.skip.clicked.connect(self.next)
        foot.addWidget(self.skip)
        foot.addStretch(1)
        self.back = QPushButton(SL.tr("Atrás"))
        self.back.setObjectName("ghost")
        self.back.clicked.connect(self.prev)
        foot.addWidget(self.back)
        self.go = QPushButton()
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.next)
        foot.addWidget(self.go)
        root.addLayout(foot)
        self._show(0)
        OLD.wear(self, "inicio")

    # ------------------------------------------------------------------ cabecera
    def _progress(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(10)
        names = dict(FR.STEPS)
        self.step_lbl, self.step_dot = [], []
        for i, k in enumerate(self.steps):
            dot = QFrame()
            dot.setObjectName("frDot")
            dot.setFixedSize(28, 6)
            lb = _label(f"{i + 1}. " + names[k], "frStep")
            h.addWidget(dot)
            h.addWidget(lb)
            h.addSpacing(10)
            self.step_dot.append(dot)
            self.step_lbl.append(lb)
        h.addStretch(1)
        return h

    def _head(self, v: QVBoxLayout, kicker: str, title: str, lead: str) -> None:
        v.addWidget(_label(kicker, "frKicker"))
        v.addWidget(_label(title, "frTitle"))
        lb = _label(lead, "frLead", True)
        lb.setMaximumWidth(760)
        v.addWidget(lb)
        v.addSpacing(10)

    # ------------------------------------------------------------------ paso 1
    def _page_style(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self._head(v, "BIENVENIDO A PHOOTFLOW", "¿Cómo quieres empezar cada día?",
                   "Al abrir PhootFlow verás una bienvenida con lo reciente y lo que sueles hacer. Elige cómo te "
                   "gusta verla; puedes cambiarla cuando quieras.")
        row = QHBoxLayout()
        row.setSpacing(14)
        self.style_cards = {}
        for key, _n, _t in W.STYLES:
            title, text = STYLE_TEXT[key]
            c = Choice(key, title, text, "Recomendada" if key == W.DEFAULT_STYLE else "")
            c.setMinimumHeight(120)
            c.picked.connect(self._pick_style)
            row.addWidget(c, 1)
            self.style_cards[key] = c
        v.addLayout(row)
        v.addSpacing(6)
        v.addWidget(SL.link(SL.tr("Cambiar en Ajustes ›"), "general", "welcome_style"), 0, Qt.AlignLeft)
        v.addStretch(1)
        self._pick_style(self.style_key)
        return w

    def _pick_style(self, key: str) -> None:
        self.style_key = W.style_of(key)
        for k, c in self.style_cards.items():
            c.set_on(k == self.style_key)

    # ------------------------------------------------------------------ paso 2
    def _page_assistant(self) -> QWidget:
        import mascots_ui as MU
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self._head(v, "TU ASISTENTE", "¿Cómo quieres trabajar con la IA?",
                   "Lo cambias cuando quieras arriba, junto a Espacio (Ctrl+Alt+H). La IA solo hace lo que se puede "
                   "deshacer sin preguntarte; compartir, enviar, borrar o lo que cuesta dinero siempre lo pregunta.")
        row = QHBoxLayout()
        row.setSpacing(14)
        self.mode_cards = {}
        for key, name, desc in AM.MODES:
            c = Choice(key, name, desc, "Recomendado" if key == AM.DEFAULT else "")
            c.setMinimumHeight(96)
            c.picked.connect(self._pick_mode)
            row.addWidget(c, 1)
            self.mode_cards[key] = c
        v.addLayout(row)
        v.addSpacing(16)
        v.addWidget(_label("Tu compañero en el modo Híbrido", "frSection"))
        v.addWidget(_label("Te acompaña en una esquina: pregunta, sugiere y te avisa. En Manual no aparece y en IA "
                           "es un indicador pequeño junto a la tarea.", "frLead", True))
        mrow = QHBoxLayout()
        mrow.setSpacing(14)
        self.mascot_cards = {}
        for m in MS.all_mascots(self.cfg):
            c = MU.MascotCard(m, m.id == self.mascot, 170)
            c.chosen.connect(self._pick_mascot)
            mrow.addWidget(c)
            self.mascot_cards[m.id] = c
        mrow.addStretch(1)
        v.addLayout(mrow)
        v.addSpacing(6)
        v.addWidget(SL.link(SL.tr("Mascota, tono y sugerencias · Cambiar en Ajustes ›"), "assistant", "ai_mascot"),
                    0, Qt.AlignLeft)
        v.addStretch(1)
        if self.mascot not in self.mascot_cards and self.mascot_cards:
            self.mascot = next(iter(self.mascot_cards))
        self._pick_mode(self.mode)
        self._pick_mascot(self.mascot)
        return w

    def _pick_mode(self, key: str) -> None:
        self.mode = AM.clean(key)
        for k, c in self.mode_cards.items():
            c.set_on(k == self.mode)

    def _pick_mascot(self, mid: str) -> None:
        if mid in self.mascot_cards:
            self.mascot = mid
        for k, c in self.mascot_cards.items():
            c.set_on(k == self.mascot)

    # ------------------------------------------------------------------ paso 3
    def _page_insights(self) -> QWidget:
        from app_settings_ui import Toggle
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self._head(v, "TUS DATOS", IC.TITLE, IC.LEAD)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.perm_toggles = {}
        for i, (key, title, text) in enumerate(IC.PERMS):
            f = QFrame()
            f.setObjectName("frPerm")
            h = QHBoxLayout(f)
            h.setContentsMargins(14, 12, 14, 12)
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(_label(title, "frChoiceTitle"))
            col.addWidget(_label(text, "frChoiceText", True))
            h.addLayout(col, 1)
            t = Toggle(False)
            t.toggled.connect(lambda on, k=key: self._set_perm(k, on))
            h.addWidget(t, 0, Qt.AlignTop)
            self.perm_toggles[key] = t
            grid.addWidget(f, i // 2, i % 2)
        v.addLayout(grid)
        v.addSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.answer_btns = {}
        group = QButtonGroup(self)
        for key, text in (("all", "Compartir todo"), ("choose", "Elegir…"), ("none", "No compartir")):
            b = QPushButton(SL.tr(text))
            b.setObjectName("frEqual")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._answer(k))
            group.addButton(b)
            row.addWidget(b)
            self.answer_btns[key] = b
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(6)
        v.addWidget(_label("Se guarda solo en este equipo, con la versión del texto y la fecha. Si no contestas, "
                           "todo queda apagado y no te lo volvemos a preguntar.", "frNote", True))
        v.addWidget(SL.link(SL.tr("Cambiar en Ajustes › Privacidad ›"), "privacy", "insights_usage"), 0, Qt.AlignLeft)
        v.addStretch(1)
        return w

    def _set_perm(self, key: str, on: bool) -> None:
        self.perms[key] = on
        self.answered = True
        for k, b in self.answer_btns.items():
            b.setChecked(k == "choose")

    def _answer(self, kind: str) -> None:
        """Los tres botones iguales: todo sí, elegir (los interruptores mandan) o todo no."""
        self.answered = True
        if kind in ("all", "none"):
            on = kind == "all"
            for k, t in self.perm_toggles.items():
                t.blockSignals(True)
                t.setChecked(on)
                t.blockSignals(False)
                self.perms[k] = on
        for k, b in self.answer_btns.items():
            b.setChecked(k == kind)

    # ------------------------------------------------------------------ navegación
    def _show(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        for j, (lb, dot) in enumerate(zip(self.step_lbl, self.step_dot)):
            _repolish(lb, on=j == i, done=j < i)
            _repolish(dot, on=j <= i)
        last = i == len(self.steps) - 1
        self.go.setText(SL.tr("Empezar") if last else SL.tr("Siguiente"))
        self.back.setVisible(i > 0)
        self.skip.setText(SL.tr("Saltar" if last else "Saltar este paso"))

    def current(self) -> str:
        return self.steps[self.stack.currentIndex()]

    def prev(self) -> None:
        self._show(max(0, self.stack.currentIndex() - 1))

    def next(self) -> None:
        i = self.stack.currentIndex()
        if self.sender() is self.go:
            self._apply(self.steps[i])
        if i + 1 < len(self.steps):
            self._show(i + 1)
        else:
            self.finish()

    def _apply(self, step: str) -> None:
        if step == "style":
            self.s.setValue(W.STYLE_KEY, self.style_key)
        elif step == "assistant":
            AM.put(self.s, self.mode)
            MS.choose(self.s, self.mascot)
        elif step == "insights" and self.answered:
            IC.save(self.cfg, self.perms, "ventana")

    def finish(self) -> None:
        FR.finish(self.s, self.cfg, IC.load(self.cfg) is not None)
        self.finished.emit()
