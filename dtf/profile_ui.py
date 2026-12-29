"""DTF PRODUCTION · Perfil DTF del taller (Qt). Lógica en dtf/profile.py.

Un cuadro con los valores que decide el taller. Cada uno tiene su «sin decir»: entonces PhootFlow usa su punto de
partida y lo enseña al lado. Nada de lo que hay aquí es la especificación de ninguna impresora ni de ningún RIP.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget)

import dtf.profile as DPF
import dtf.white as DW
import workspaces.view_kit as VK
from textos import coma

UNSAID = "Sin decir"
WHITE_ROWS = {"alpha_threshold": (1, 0, ""), "lpi": (5, 0, " lpp"), "angle": (7.5, 1, "°"),
              "choke_mm": (0.05, 2, " mm"), "min_line_mm": (0.05, 2, " mm"), "density": (5, 0, " %")}


class _NoWheel(QObject):
    """La rueda desplaza el cuadro; no «dice» un valor del taller al pasar por encima."""

    def eventFilter(self, w, e):
        if e.type() == QEvent.Wheel and not w.hasFocus():
            e.ignore()
            return True
        return False


class OptSpin(QDoubleSpinBox):
    """Número que puede no estar dicho: un paso por debajo del mínimo se lee «Sin decir · se usa N»."""

    def __init__(self, lo, hi, step, dec, suffix, start):
        super().__init__(decimals=dec, singleStep=step)
        self.setKeyboardTracking(False)
        self._unit = 10.0 ** -dec
        self.setRange(lo - self._unit, hi)
        self.setSuffix(suffix)
        self.setSpecialValueText(UNSAID + (f" · se usa {coma(start):g}{suffix}" if start is not None else ""))
        self.setMinimumWidth(210)

    def said(self) -> float | None:
        return None if self.value() < self.minimum() + self._unit / 2 else self.value()

    def put(self, v) -> None:
        self.setValue(self.minimum() if v is None else v)


class ProfileDialog(QDialog):
    """Edita la sección `dtf` de un perfil. `result_section()` = lo que se guarda."""

    def __init__(self, profile: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        self.setWindowTitle("Perfil DTF del taller")
        self.resize(680, min(760, self.screen().availableGeometry().height() - 60))       # a 768 no se sale por abajo
        self.profile = profile
        s = DPF.section(profile)
        v = QVBoxLayout(self)
        v.addWidget(VK.note("Pregunta estos valores a quien imprime. Lo que se queda «Sin decir» usa un punto de "
                            "partida de PhootFlow, que no es una norma.", "muted"))
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setSpacing(12)
        forms = {}
        head = VK.Card("Taller")
        f = QFormLayout()
        self.name = QLineEdit(profile.get("name") or "")
        f.addRow("Nombre del perfil", self.name)
        self.texts = {}
        for k, text in DPF.TEXTS.items():
            if k == "requirements":
                continue
            self.texts[k] = QLineEdit(s[k])
            self.texts[k].setPlaceholderText(UNSAID)
            f.addRow(text, self.texts[k])
        head.add(f)
        lay.addWidget(head)
        for g, title in DPF.GROUPS.items():
            c = VK.Card(title)
            forms[g] = QFormLayout()
            c.add(forms[g])
            lay.addWidget(c)
        self.nums: dict[str, OptSpin] = {}
        for k, (g, text, lo, hi, step, dec, suf, _start, tip) in DPF.NUMBERS.items():
            bare = dict(profile, dtf={})                 # el punto de partida, no lo que ya haya dicho
            w = self.nums[k] = OptSpin(lo, hi, step, dec, suf, DPF.get(bare, k))
            w.setToolTip(tip)
            w.put(s[k])
            forms[g].addRow(text, w)
        self.choices: dict[str, QComboBox] = {}
        for k, (g, text, opts, start) in DPF.CHOICES.items():
            forms[g].addRow(text, self._combo(k, opts, start, s[k]))
        forms["white"].addRow(DPF.label("semi"), self._combo("semi", DW.SEMI_MODES, DW.DEFAULTS["semi"],
                                                             s["white"].get("semi")))
        self.white: dict[str, OptSpin] = {}
        for k, (step, dec, suf) in WHITE_ROWS.items():
            lo, hi = DW.LIMITS[k]
            w = self.white[k] = OptSpin(lo, hi, step, dec, suf, DW.DEFAULTS[k])
            w.put(s["white"].get(k))
            forms["white"].addRow(DPF.label(k), w)
        req = VK.Card("Lo que pide el taller")
        self.texts["requirements"] = QPlainTextEdit(s["requirements"])
        self.texts["requirements"].setPlaceholderText("Formato, nombres de archivo, separación entre pedidos…")
        self.texts["requirements"].setMaximumHeight(90)
        req.add(self.texts["requirements"])
        self.verified = QCheckBox("Comprobado: hemos impreso una prueba con estos valores y ha salido bien")
        self.verified.setChecked(s["verified"])
        req.add(self.verified)
        req.add(VK.note("PhootFlow no ha probado ninguna impresora ni ningún RIP. Márcalo solo después de hacer una "
                        "prueba.", "warn"))
        lay.addWidget(req)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setWidget(body)
        v.addWidget(area, 1)
        bb = QDialogButtonBox()
        ok, no = VK.button("Guardar perfil", "primary"), VK.button("Cancelar", "ghost")
        bb.addButton(ok, QDialogButtonBox.AcceptRole)
        bb.addButton(no, QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self._wheel = _NoWheel(self)
        for w in (*self.nums.values(), *self.white.values(), *self.choices.values()):
            w.setFocusPolicy(Qt.StrongFocus)
            w.installEventFilter(self._wheel)
        row = QHBoxLayout()
        row.addWidget(bb)
        v.addLayout(row)

    def _combo(self, key: str, opts: dict, start: str, cur) -> QComboBox:
        w = self.choices[key] = QComboBox()
        w.addItem(f"{UNSAID} · se usa «{opts[start]}»", None)
        for k, text in opts.items():
            w.addItem(text, k)
        w.setCurrentIndex(max(0, w.findData(cur)) if cur else 0)
        return w

    def result_section(self) -> dict:
        out = dict(self.profile.get("dtf") or {})              # conserva lo que no conoce
        out.update({k: w.said() for k, w in self.nums.items()})
        out.update({k: w.currentData() for k, w in self.choices.items() if k != "semi"})
        for k, w in self.texts.items():
            out[k] = (w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()).strip()
        out["white"] = {k: w.said() for k, w in self.white.items() if w.said() is not None}
        if self.choices["semi"].currentData():
            out["white"]["semi"] = self.choices["semi"].currentData()
        out["verified"] = self.verified.isChecked()
        return DPF.clean(out)

    def result_profile(self) -> dict:
        return dict(self.profile, name=self.name.text().strip() or "Taller DTF", dtf=self.result_section())
