"""Ajustes › IA y modelos › «Prueba: encargos a la IA en Graphics y Flow» (D-250 puntos 2, 3 y 7).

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
from ai_system import errand as ER
from ai_system import keys as KY
from ai_system import tiers as TI

PROVIDERS = {"anthropic": "Anthropic (Claude)", "openai": "OpenAI", "deepseek": "DeepSeek · solo pruebas"}


def _models(pid: str) -> dict:
    if pid == "openai":
        from ai_system.openai_api import PRICES
    elif pid == "deepseek":
        from ai_system.deepseek_api import PRICES
    else:
        from ai_system.anthropic_api import PRICES
    return PRICES


def build_group(page, settings, cfg_dir: str, aj) -> None:
    if not EN.trial_visible():
        return
    g = page.group("Prueba: encargos a la IA en Graphics y Flow")
    keys = KY.Keys(cfg_dir)
    bud = BU.Budget(cfg_dir)

    todo = aj.label("", "ajDesc")
    todo.setWordWrap(True)
    g.add("Qué falta para encargar", "Lo que hay que hacer, en orden, para que la bienvenida acepte encargos. Nada de "
          "esto gasta.", todo, key="ai_trial_missing")

    def upd():
        todo.setText(missing(settings, cfg_dir) or "Nada: escribe el encargo en la bienvenida.")

    tog = aj.Toggle(EN.trial_on(settings))
    g.add("Encender la prueba", "Solo para probar en este equipo. Lo que escribes en la bienvenida no se envía hasta "
          "que confirmas, viendo qué sale y a quién.", tog, "new", key="ai_trial")
    tog.toggled.connect(lambda on: (settings.setValue(EN.TRIAL_KEY, bool(on)), upd()))

    prov = QComboBox()
    for pid, name in PROVIDERS.items():
        prov.addItem(name, pid)
    prov.setCurrentIndex(max(0, prov.findData(settings.value(EN.PROVIDER_KEY, "anthropic"))))
    model = QComboBox()
    small = aj.label("", "ajDesc")
    g.add("Proveedor y nivel", "Empieza por Económico para ver cómo funciona y lo que cuesta. Precios en US$ por "
          "millón de tokens (entrada / salida), mirados el 22/12/2026 en la página oficial de cada proveedor. Antes "
          "de cada paso se calcula lo que puede costar.", _pair(prov, model, small), key="ai_trial_model")

    from ai_system import deepseek_api as DS
    warn = aj.label(DS.NOTICE, "warn")
    warn.setWordWrap(True)
    ack = aj.Toggle(False)
    g.add("Aviso de DeepSeek", "Solo para pruebas con encargos inventados. Hasta que lo marques como leído, no se le "
          "envía nada.", _pair(warn, ack), "warn", key="ai_trial_notice")
    notice_row = g.rows[-1]

    def show_notice():
        pid = prov.currentData()
        on = pid == "deepseek"
        notice_row.setVisible(on)
        ack.blockSignals(True)
        ack.setChecked(settings.value(EN.NOTICE_KEY + pid, False) in (True, "true", 1, "1"))
        ack.blockSignals(False)
    ack.toggled.connect(lambda on: settings.setValue(EN.NOTICE_KEY + prov.currentData(), bool(on)))

    def show_small():
        pid, tier = prov.currentData(), model.currentData()
        _name, txt = TI.label(pid, tier, _models(pid))
        note = TI.NOTES.get(TI.model_for(pid, tier), "")
        small.setText(txt)
        small.setToolTip(note)

    def fill_models():
        pid = prov.currentData()
        settings.setValue(EN.PROVIDER_KEY, pid)
        model.blockSignals(True)
        model.clear()
        for t in TI.ORDER:
            model.addItem(TI.NAMES[t], t)
        i = model.findData(TI.get(settings))
        model.setCurrentIndex(i if i >= 0 else 0)
        model.blockSignals(False)
        settings.setValue(TI.TIER_KEY, model.currentData())
        show_small()
        show_notice()
        refresh_key()

    def tier_changed(_i):
        settings.setValue(TI.TIER_KEY, model.currentData())
        show_small()
    model.currentIndexChanged.connect(tier_changed)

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
        upd()

    save.clicked.connect(do_save)
    drop.clicked.connect(lambda: (keys.remove(prov.currentData()), refresh_key(), upd()))
    prov.currentIndexChanged.connect(lambda _i: (fill_models(), upd()))

    lim = bud.limits()
    per_task, per_month = _money(lim["per_task"]), _money(lim["per_month"])
    spent = aj.label("", "ajDesc")
    g.add("Topes de gasto", "Por encargo y por mes, en dólares. Al llegar a uno, la IA se para y lo dice. Sin "
          "topes no llama a nadie.", _pair(per_task, per_month, spent), key="ai_trial_budget")

    def save_limits():
        bud.set_limits(per_task.value(), per_month.value())
        spent.setText(f"Este mes: {BU.money(bud.spent_month())}")
        upd()
    per_task.valueChanged.connect(lambda _v: save_limits())
    per_month.valueChanged.connect(lambda _v: save_limits())
    spent.setText(f"Este mes: {BU.money(bud.spent_month())}")

    av = bud.averages()
    if av:
        parts = []
        for t in TI.ORDER:
            a = av.get(t)
            if a:
                parts.append(f"{TI.NAMES[t]}: {BU.money(a['spent'])} de media en {a['n']} encargo"
                             + ("s" if a["n"] != 1 else "") + f", {a['steps']:.0f} pasos")
        txt = " · ".join(parts)
    else:
        txt = "Aún no hay encargos terminados: aquí saldrá lo que cuesta de verdad uno de cada nivel."
    g.add("Lo que cuesta un encargo", "Medido en tus encargos terminados, no supuesto.", aj.label(txt, "ajDesc"),
          key="ai_trial_costs")

    for mod in EN.TRIAL_MODULES:
        ok = BT.passed(cfg_dir, mod)
        name = ER.words(mod)["name"] or mod.capitalize()
        if ok:
            st = BT.last(cfg_dir, mod)
            how = TI.NAMES.get(st.get("tier", ""), "") or st.get("model", "")
            why = "Aprobada con las herramientas de ahora" + (f", con {how}" if how else "") + "."
        else:
            try:
                cost = BT.cost_plan(cfg_dir, mod, EN.provider_for(settings, cfg_dir), TI.get(settings))["text"]
            except Exception:  # noqa: BLE001 — sin clave o sin topes: lo dicen sus filas
                cost = ""
            why = (f"Sin pasar (o cambió alguna herramienta): hasta pasarla, la IA no trabaja en {name}. La lanzas tú "
                   f"con python tools/bateria_ia.py {mod}, que antes de gastar dice cuánto y pide «sí». " + cost).strip()
        g.add(f"Batería de {name}", why, None, key=f"ai_trial_battery_{mod}" if mod != "graphics" else "ai_trial_battery")
    fill_models()
    upd()


def missing(settings, cfg_dir: str) -> str:
    """Lo que falta, en orden, para que la bienvenida acepte encargos (lo mismo que mira `Service.ready`)."""
    out = []
    if not EN.trial_on(settings):
        out.append("encender la prueba")
    pid = str(settings.value(EN.PROVIDER_KEY, "anthropic") or "anthropic")
    if not KY.Keys(cfg_dir).has(pid):
        out.append(f"la clave de {PROVIDERS.get(pid, pid)}")
    if not BU.Budget(cfg_dir).configured():
        out.append("los topes de gasto (por encargo y por mes)")
    if not any(BT.passed(cfg_dir, m) for m in EN.TRIAL_MODULES):
        out.append("pasar la batería de un módulo")
    try:
        import ai_mode as AM
        if AM.get(settings) == AM.MANUAL:
            out.append("salir del modo Manual (Híbrido o IA, en la barra de arriba)")
    except Exception:  # noqa: BLE001
        pass
    return ("Falta: " + "; ".join(out) + ".") if out else ""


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
