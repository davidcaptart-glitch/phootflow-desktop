"""Ajustes › IA y modelos › «Prueba: encargos a la IA en Graphics» (D-250 puntos 2, 3 y 7).

Solo se ve con `PHOOTFLOW_IA_PRUEBA=1` (`entry.trial_visible`): en una instalación normal no aparece. Tiene:
- el interruptor de la prueba;
- el proveedor y el modelo, con su precio, leído en la documentación oficial;
- la clave: se pega y se guarda cifrada. No se vuelve a enseñar: solo «sk-…a1b2», «Cambiar» y «Quitar»;
- los topes de gasto por encargo y por mes, y lo gastado este mes;
- el estado de la batería del módulo.
Nada de esto llama a nadie: guardar la clave no la prueba (probarla costaría una llamada).
"""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLineEdit, QWidget

from ai_system import battery as BT
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import keys as KY

PROVIDERS = {"anthropic": "Anthropic (Claude)", "openai": "OpenAI"}


def _models(pid: str) -> dict:
    if pid == "openai":
        from ai_system.openai_api import PRICES
    else:
        from ai_system.anthropic_api import PRICES
    return PRICES


def build_group(page, settings, cfg_dir: str, aj) -> None:
    if not EN.trial_visible():
        return
    g = page.group("Prueba: encargos a la IA en Graphics")
    keys = KY.Keys(cfg_dir)
    bud = BU.Budget(cfg_dir)

    tog = aj.Toggle(EN.trial_on(settings))
    g.add("Encender la prueba", "Solo para probar en este equipo. Lo que escribes en la bienvenida no se envía hasta "
          "que confirmas, viendo qué sale y a quién.", tog, "new", key="ai_trial")
    tog.toggled.connect(lambda on: settings.setValue(EN.TRIAL_KEY, bool(on)))

    prov = QComboBox()
    for pid, name in PROVIDERS.items():
        prov.addItem(name, pid)
    prov.setCurrentIndex(max(0, prov.findData(settings.value(EN.PROVIDER_KEY, "anthropic"))))
    model = QComboBox()
    g.add("Proveedor y modelo", "Precios en US$ por millón de tokens (entrada / salida), mirados el 22/12/2026 en la página "
          "oficial de precios de cada proveedor. Antes de cada paso se calcula lo que puede costar.",
          _pair(prov, model), key="ai_trial_model")

    def fill_models():
        pid = prov.currentData()
        settings.setValue(EN.PROVIDER_KEY, pid)
        model.blockSignals(True)
        model.clear()
        for mid, price in _models(pid).items():
            model.addItem(f"{mid} · {price.input:g} / {price.output:g} US$", mid)
        cur = settings.value(EN.MODEL_KEY, "")
        i = model.findData(cur)
        model.setCurrentIndex(i if i >= 0 else 0)
        model.blockSignals(False)
        settings.setValue(EN.MODEL_KEY, model.currentData())
        refresh_key()
    model.currentIndexChanged.connect(lambda _i: settings.setValue(EN.MODEL_KEY, model.currentData()))

    key_lbl = aj.label("", "ajDesc")
    key_in = QLineEdit()
    key_in.setEchoMode(QLineEdit.Password)
    key_in.setPlaceholderText("Pega aquí la clave")
    save = aj.button("Guardar")
    drop = aj.button("Quitar")
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    for w in (key_lbl, key_in, save, drop):
        h.addWidget(w)
    g.add("Clave del proveedor", "Se guarda cifrada con tu cuenta de Windows y no se vuelve a enseñar. Nunca va en "
          "un registro ni en un error." if KY.available() else "Este equipo no puede guardarla cifrada.",
          box, key="ai_trial_key")

    def refresh_key():
        pid = prov.currentData()
        has = keys.has(pid)
        key_lbl.setText(f"Guardada: {keys.masked(pid)}" if has else "Sin clave")
        key_in.setVisible(not has)
        save.setVisible(not has)
        drop.setVisible(has)

    def do_save():
        try:
            keys.set(prov.currentData(), key_in.text())
        except Exception as e:  # noqa: BLE001
            key_lbl.setText(keys.scrub(str(e)))
            return
        finally:
            key_in.clear()
        refresh_key()

    save.clicked.connect(do_save)
    drop.clicked.connect(lambda: (keys.remove(prov.currentData()), refresh_key()))
    prov.currentIndexChanged.connect(lambda _i: fill_models())

    lim = bud.limits()
    per_task, per_month = _money(lim["per_task"]), _money(lim["per_month"])
    spent = aj.label("", "ajDesc")
    g.add("Topes de gasto", "Por encargo y por mes, en dólares. Al llegar a uno, la IA se para y lo dice. Sin "
          "topes no llama a nadie.", _pair(per_task, per_month, spent), key="ai_trial_budget")

    def save_limits():
        bud.set_limits(per_task.value(), per_month.value())
        spent.setText(f"Este mes: {BU.money(bud.spent_month())}")
    per_task.valueChanged.connect(lambda _v: save_limits())
    per_month.valueChanged.connect(lambda _v: save_limits())
    spent.setText(f"Este mes: {BU.money(bud.spent_month())}")

    ok = BT.passed(cfg_dir, "graphics")
    g.add("Batería de Graphics", "Aprobada con las herramientas de ahora." if ok else
          "Sin pasar (o cambió alguna herramienta): hasta pasarla, la IA no trabaja en Graphics. Pasarla cuesta "
          "unas llamadas y la lanzas tú: python tools/bateria_ia.py graphics.", None, key="ai_trial_battery")
    fill_models()


def _pair(*ws) -> QWidget:
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    for w in ws:
        h.addWidget(w)
    return box


def _money(v: float) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(0.0, 1000.0)
    s.setDecimals(2)
    s.setSingleStep(0.5)
    s.setSuffix(" US$")
    s.setValue(v)
    return s
