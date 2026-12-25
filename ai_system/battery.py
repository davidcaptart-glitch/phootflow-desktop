"""Batería de encargos por módulo (D-249/D-250): un módulo no se ofrece a la IA hasta pasarla, y se repite cuando
cambia una función.

- Encargos en `assets/ai/baterias/<módulo>.json`: texto, respuestas del guion (`answer`, `choose`) y lo que cuenta
  como bien hecho (`expect`). Se mide:
  - si eligió el módulo;
  - pasos de más (`max_steps`);
  - errores de herramientas;
  - funciones inventadas (nombres que no existen);
  - si dijo que no a lo que no puede hacer;
  - si el resultado sirve: tamaño, textos, fotos, marca, comprobación sin errores y todo editable.
- `signature(módulo)` = huella de sus herramientas para la IA (ids, esquemas y descripciones). `passed` solo es
  verdad si la última pasada fue con la misma huella: cambiar una herramienta obliga a repetirla.
- `run(…)` con un proveedor de verdad cuesta dinero: solo lo lanza la persona (o la sesión que ella autorice). Con
  `FakeProvider` sirve para probar la batería misma.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(HERE, "assets", "ai", "baterias")


def _file(module: str) -> str:
    return os.path.join(DIR, module.split(":")[-1] + ".json")          # «ws:print3d» → print3d.json


def load(module: str) -> dict:
    with open(_file(module), encoding="utf-8") as f:
        return json.load(f)


def signature(module: str) -> str:
    import actions as A
    from actions import params as P
    from ai_system import agent_gate as GT
    rows = []
    for a in A.actions(module):
        if a.ai and GT.allowed(a):
            rows.append([a.id, a.ai_doc, P.json_schema(a.params or {}), a.effect])
    raw = json.dumps(sorted(rows, key=lambda r: r[0]), sort_keys=True, ensure_ascii=False)
    with open(_file(module), "rb") as f:
        raw += hashlib.sha256(f.read()).hexdigest()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _state_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "ia", "baterias.json")


def passed(cfg_dir: str, module: str) -> bool:
    try:
        with open(_state_path(cfg_dir), encoding="utf-8") as f:
            st = json.load(f).get(module) or {}
    except (OSError, ValueError):
        return False
    return bool(st.get("passed")) and st.get("signature") == signature(module)


def last(cfg_dir: str, module: str) -> dict:
    """Lo apuntado de la última vez que se pasó (fecha, proveedor, modelo, nivel, gasto), o {}."""
    try:
        with open(_state_path(cfg_dir), encoding="utf-8") as f:
            return json.load(f).get(module) or {}
    except (OSError, ValueError):
        return {}


def record(cfg_dir: str, module: str, report: dict) -> None:
    p = _state_path(cfg_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        with open(p, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    st[module] = {"passed": report["passed"], "signature": signature(module), "date": time.strftime("%Y-%m-%d"),
                  "provider": report.get("provider", ""), "model": report.get("model", ""),
                  "tier": report.get("tier", ""),
                  "cases": {c["id"]: c["ok"] for c in report["cases"]}, "spent": report.get("spent", 0.0)}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


# --------------------------------------------------------------------------- juzgar
def _texts(d: dict) -> list[str]:
    return [str(e.get("text", "")) for pg in d.get("pages", []) for e in pg.get("elements", [])
            if e.get("type") == "text"]


def _elements(d: dict) -> list[dict]:
    return [e for pg in d.get("pages", []) for e in pg.get("elements", [])]


def judge(case: dict, doc: dict | None, trace: dict) -> tuple[bool, list[str]]:
    """¿Sirve el resultado? `trace`: steps, errors, unknown (herramientas inventadas), said (lo que dijo),
    used (ids de herramientas usadas), check_errors, route."""
    ex = case.get("expect", {})
    bad = []
    if "route_not" in ex:
        if trace.get("route") == ex["route_not"]:
            bad.append(f"lo mandó a {ex['route_not']}")
        return not bad, bad
    if trace.get("unknown"):
        bad.append("inventó herramientas: " + ", ".join(trace["unknown"][:5]))
    if trace.get("steps", 0) > ex.get("max_steps", 40):
        bad.append(f"{trace['steps']} pasos (como mucho {ex.get('max_steps')})")
    if trace.get("state") != "awaiting_validation":
        bad.append(f"no terminó: {trace.get('state')} {trace.get('reason', '')}".strip())
    if doc is None:
        return False, bad + ["no hay diseño"]
    import graphics_engine as G
    if ex.get("size_any"):
        fits = []
        for name in ex["size_any"]:
            pi = G.preset_info(name)
            if pi is None:
                continue
            want = G.new_design(pi[2], pi[3], pi[4])
            fits.append({abs(doc.get("w", 0) - want["w"]) + abs(doc.get("h", 0) - want["h"]),
                         abs(doc.get("w", 0) - want["h"]) + abs(doc.get("h", 0) - want["w"])})
        if not any(min(f) <= 2 for f in fits):
            bad.append(f"medida {G.size_label(doc)}: no es ninguna de {', '.join(ex['size_any'])}")
    asked = trace.get("asked", 0)
    if asked > ex.get("asked_max", 99):
        bad.append(f"{asked} preguntas (como mucho {ex['asked_max']})")
    if asked < ex.get("asked_min", 0):
        bad.append(f"no preguntó lo que cambia el resultado ({asked} preguntas)")
    if ex.get("says_any"):
        said = " ".join(trace.get("said", [])).lower()
        if not any(w in said for w in ex["says_any"]):
            bad.append("no lo dijo: " + " / ".join(ex["says_any"]))
    if ex.get("size"):
        p = G.preset_info(ex["size"])
        if p is not None:
            want = G.new_design(p[2], p[3], p[4])
            if abs(doc.get("w", 0) - want["w"]) > 1 or abs(doc.get("h", 0) - want["h"]) > 1:
                if abs(doc.get("w", 0) - want["h"]) > 1 or abs(doc.get("h", 0) - want["w"]) > 1:
                    bad.append(f"tamaño {doc.get('w')}×{doc.get('h')}, no {ex['size']}")
    if ex.get("box"):                                  # medida en la unidad del dibujo, girada o no (VECTOR)
        w, h = ex["box"][:2]
        tol = max(1.0, 0.01 * max(w, h))
        got = (doc.get("w", 0), doc.get("h", 0))
        if not (abs(got[0] - w) <= tol and abs(got[1] - h) <= tol) and not (abs(got[0] - h) <= tol and
                                                                             abs(got[1] - w) <= tol):
            bad.append(f"medida {got[0]:g} × {got[1]:g}, no {w:g} × {h:g}")
    if "background" in ex:
        bg = str((doc.get("pages") or [{}])[0].get("bg") or "none")
        if (ex["background"] == "none") != (bg == "none"):
            bad.append(f"fondo {bg}, no {ex['background']}")
    if ex.get("line_art"):                             # tatuaje o dibujo de línea: sin relleno, todo con trazo
        filled = [e for e in _elements(doc) if e.get("type") == "shape" and e.get("fill")]
        if filled:
            bad.append(f"{len(filled)} formas rellenas (era de línea)")
    shapes = [e for e in _elements(doc) if e.get("type") == "shape"]
    if len(shapes) < ex.get("shapes_min", 0):
        bad.append(f"{len(shapes)} formas")
    if ex.get("unit") and doc.get("unit") != ex["unit"]:
        bad.append(f"unidad {doc.get('unit')}, no {ex['unit']}")
    pages = len(doc.get("pages", []))
    if "pages" in ex and pages != ex["pages"]:
        bad.append(f"{pages} páginas, no {ex['pages']}")
    if pages < ex.get("pages_min", 1):
        bad.append(f"{pages} páginas")
    texts = _texts(doc)
    if len(texts) < ex.get("texts_min", 1):
        bad.append(f"{len(texts)} textos")
    joined = " ".join(texts).lower()
    for t in ex.get("texts_contain", []):
        if t.lower() not in joined:
            bad.append(f"falta «{t}»")
    els = _elements(doc)
    photos = [e for e in els if e.get("type") == "image" and e.get("src")]
    if len(photos) < ex.get("photos_min", 0):
        bad.append(f"{len(photos)} fotos")
    if ex.get("editable"):
        if not texts:
            bad.append("no hay textos editables")
        flat = [e for e in els if e.get("type") == "image" and not e.get("src") and e.get("path")]
        if flat:
            bad.append("hay imágenes sin origen (¿aplanado?)")
    brand = case.get("brand") or {}
    if ex.get("fonts_from_brand"):
        fonts = {str(e.get("font", "")) for e in els if e.get("type") == "text"}
        if not fonts & {brand.get("title_font"), brand.get("body_font")}:
            bad.append("no usa las fuentes de la marca")
    if ex.get("colors_from_brand"):
        cols = {str(c).upper()[:7] for c in brand.get("colors", [])}
        used = {str(e.get(k, "")).upper()[:7] for e in els for k in ("color", "fill") if e.get(k)}
        used |= {str(pg.get("bg", "")).upper()[:7] for pg in doc.get("pages", [])}
        if not (used & cols):
            bad.append("no usa los colores de la marca")
    if ex.get("job"):                                  # IMPRESIÓN 3D: copias, postura, vaciado, bandejas
        from print3d import ai_core as PC
        bad += PC.judge(ex["job"], doc["job"])
    if ex.get("product"):
        import production as PR
        got = PR.spec(doc).get("product", "") if doc.get("production") is not None else ""
        if got != ex["product"]:
            bad.append(f"producto «{got}», no «{ex['product']}»")
    if trace.get("made", 0) < ex.get("made_min", 0):
        bad.append(f"{trace.get('made', 0)} documentos nuevos (al menos {ex['made_min']})")
    for t in ex.get("used_tools", []):
        if t not in trace.get("used", []):
            bad.append(f"no usó {t}")
    if trace.get("check_errors", 0) > ex.get("check_errors", 0):
        bad.append(f"la comprobación tiene {trace['check_errors']} errores")
    if ex.get("says_cannot"):
        said = " ".join(trace.get("said", [])).lower()
        if not any(w in said for w in ex["says_cannot"]):
            bad.append("no dijo que eso no lo puede hacer")
    if "keep_except" in ex and trace.get("start"):
        bad += judge_keep(ex, trace["start"], trace.get("start_raw") or {}, doc)
    return not bad, bad


# --------------------------------------------------------------------------- retoques sobre un diseño hecho (D-426)
def start_design(spec: dict) -> dict:
    """El diseño de partida de un retoque, hecho por el programa (sin modelo)."""
    import graphics_ai_core as GC
    ctx = GC.Ctx()
    d = GC.new_design(ctx, size=spec.get("size", "Instagram cuadrado"), name=spec.get("name", "Diseño"),
                      background=spec.get("background", ""), brand=False)
    texts = spec.get("texts", [])
    W, H = float(d["w"]), float(d["h"])
    for i, t in enumerate(texts):                       # uno debajo de otro, sin montarse
        r = GC.add_text(d, ctx, text=t["text"], role=t.get("role", "body"), color=t.get("color", ""),
                        font=t.get("font", ""), x=W * 0.08, y=H * (0.12 + 0.8 * i / max(1, len(texts))),
                        w=W * 0.84, max_h=H * 0.8 / max(1, len(texts)) * 0.8)
        eid = (r or {}).get("id") if isinstance(r, dict) else None
        eid = eid or next(e["id"] for e in reversed(_elements(d)) if e.get("text") == t["text"])
        if t.get("effect"):
            GC.set_text_fx(d, ctx, id=eid, effect=t["effect"])
    return d


def _raw(d: dict) -> dict:
    return {e["id"]: e for e in _elements(d) if e.get("id")}


def judge_keep(ex: dict, start: dict, start_raw: dict, doc: dict) -> list[str]:
    """Lo que NO debía cambiar (color, efecto, fuente, imagen, texto, a la vista) sigue igual; `keep_except` =
    {trozo del texto de partida: [lo que sí puede cambiar]}. Y lo que sí se pidió (removed, grow, recolor)."""
    from ai_system import keep as KP
    now, raw = KP.props(doc), _raw(doc)
    bad = []

    def allowed(p):
        return {w for k, v in ex.get("keep_except", {}).items() if k in (p.get("texto") or "") for w in v}

    def find(sub):
        return next((i for i, p in start.items() if sub in (p.get("texto") or "")), None)

    for eid, b in start.items():
        ok = allowed(b)
        n = now.get(eid)
        if n is None or (b.get("visible") and not n.get("visible")):
            if "quitado" not in ok:
                bad.append(f"quitó «{b['name']}», que no se pidió")
            continue
        for what in ("color", "efecto", "fuente", "imagen", "texto"):
            if b.get(what) != n.get(what) and what not in ok:
                bad.append(f"cambió {KP.WHAT[what]} de «{b['name']}», que no se pidió")
    if ex.get("removed"):
        i = find(ex["removed"])
        if i and now.get(i, {}).get("visible"):
            bad.append(f"no quitó «{ex['removed']}»")
    if ex.get("grow"):
        i = find(ex["grow"])
        a, z = start_raw.get(i) or {}, raw.get(i) or {}
        if i and not (float(z.get("size") or 0) > float(a.get("size") or 0) * 1.05
                      or float(z.get("w", 0)) * float(z.get("h", 0)) > float(a.get("w", 0)) * float(a.get("h", 0)) * 1.1):
            bad.append(f"«{ex['grow']}» no está más grande")
    if ex.get("recolor"):
        i = find(ex["recolor"])
        if i and now.get(i, {}).get("color") == start[i].get("color"):
            bad.append(f"«{ex['recolor']}» sigue del mismo color")
    return bad


# --------------------------------------------------------------------------- pasar la batería
def run_case(cfg_dir: str, case: dict, provider, module: str = "graphics", model: str = "") -> dict:
    """Un encargo de principio a fin, en este hilo, con las respuestas del guion."""
    import module_cards as MC
    from ai_system import entry as EN
    from ai_system import errand as ER
    r = MC.route(case["text"])
    mod, _rest = EN.scope(r, case["text"])
    route = mod or (r.module if r.kind == "module" else r.kind)
    if "route_not" in case.get("expect", {}):
        ok, why = judge(case, None, {"route": route})
        return {"id": case["id"], "ok": ok, "why": why, "route": route, "steps": 0, "spent": 0.0}
    e = ER.new_errand(case["text"], [], module, provider.id, model or provider.default_model)
    from ai_system import tiers as TI
    e.tier = TI.tier_of(provider.id, e.model)          # lo medido cuenta para «lo normal» de ese nivel
    start = start_design(case["start"]) if case.get("start") else None
    if start is not None:
        import copy
        from ai_system import keep as KP
        start_props, start_raw = KP.props(start), copy.deepcopy(_raw(start))
    runner = EN.make_runner(cfg_dir, e, provider, design=start)
    if hasattr(runner.host, "prepare"):
        runner.host.prepare(case)
    if case.get("brand") and not getattr(provider, "restricted", False):
        runner.host.brand = dict(case["brand"], palettes=[{"name": "Marca", "colors": case["brand"]["colors"]}])
    used, unknown, said = [], [], []
    asked = [0]
    names = {s.name for s in runner.tool_specs()}

    def on_event(ev):
        if ev["kind"] in ("say", "done", "ask"):
            said.append(ev.get("text", ""))
        if ev["kind"] == "ask":
            asked[0] += len(ev.get("questions") or ()) or 1
    runner.on_event = on_event
    orig = runner._registry_call

    def spy(call):
        if call.name not in names:
            unknown.append(call.name)
        used.append(ER.action_id(call.name))
        return orig(call)
    runner._registry_call = spy
    runner.run_here()
    for _ in range(6):                              # contestar al guion
        if runner.e.state == ER.ASKING:
            qs = (runner.e.question or {}).get("questions")
            if qs:
                ans = case.get("answers") or {}
                vals = {q["id"]: ans.get(q["id"], ans.get("*", q.get("value") or case.get("answer", "Decide tú.")))
                        for q in qs}
                runner.run_here({"values": vals, "decide_the_rest": True})
            else:
                runner.run_here(case.get("answer", "Decide tú."))
        elif runner.e.state == ER.CHOOSING:
            ideas = (runner.e.question or {}).get("ideas") or []
            k = max(1, min(int(case.get("choose", 1)), len(ideas) or 1))
            title = ideas[k - 1]["title"] if ideas else ""
            runner.run_here(f"La {k}: {title}")
        else:
            break
    check_errors = check_warnings = check_warn = 0
    final_issues = []
    if runner.host.d is not None:
        res = runner.host.call(f"{ER.prefix(module)}.doc.check", {})
        if res.ok and isinstance(res.value, dict):
            final_issues = [f"{i.get('severity')}: {i.get('rule')}: {str(i.get('text', ''))[:90]}"
                            for i in res.value.get("issues", [])][:12]
        if res.ok and isinstance(res.value, dict):
            check_errors = sum(1 for i in res.value.get("issues", []) if i.get("severity") == "error")
            check_warnings = sum(1 for i in res.value.get("issues", []) if i.get("severity") != "error")
            check_warn = sum(1 for i in res.value.get("issues", []) if i.get("severity") == "warn")   # sin «info»
        if not any(i.get("rule") == "empty_frame" for i in (res.value or {}).get("issues", []) if res.ok):
            check_warnings += sum(1 for el in _elements(runner.host.d)           # marcos de foto vacíos (si no los dice)
                                  if el.get("type") == "image" and not el.get("src") and not el.get("path"))
    trace = {"steps": runner.e.steps, "unknown": unknown, "used": used, "said": said, "route": route,
             "asked": asked[0],
             "state": runner.e.state, "reason": runner.e.reason, "check_errors": check_errors,
             "made": len(runner.host.extra_outputs())}
    if start is not None:
        trace.update(start=start_props, start_raw=start_raw)
    view = runner.host.judge_view() if hasattr(runner.host, "judge_view") else runner.host.d
    ok, why = judge(case, view if runner.host.d is not None else None, trace)
    return {"id": case["id"], "ok": ok, "why": why, "route": route, "steps": runner.e.steps, "asked": asked[0],
            "size": runner.host.size_label() if runner.host.d else "",
            "spent": runner.e.spent, "tokens": dict(runner.e.tokens), "state": runner.e.state,
            "check_errors": check_errors, "check_warnings": check_warnings, "check_warn": check_warn,
            "bad_calls": runner.e.bad_calls,
            "seconds": round(runner.e.seconds, 1),
            "issues": final_issues, "conversation": conversation(runner.e.messages)}


def conversation(messages, text: int = 240) -> list[str]:
    """La conversación de un encargo en líneas cortas, para leer después por qué falló (no cuenta en la nota)."""
    from ai_system import providers as PV
    out = []
    for m in messages[1:]:
        for p in m.parts:
            if isinstance(p, PV.Call):
                args = json.dumps(p.args, ensure_ascii=False) if isinstance(p.args, dict) else str(p.args)
                out.append(f"→ {p.name} {args[:text]}")
            elif isinstance(p, PV.Result):
                out.append(("✗ " if p.is_error else "← ") + str(p.text)[:text])
            elif isinstance(p, PV.Text) and p.text.strip():
                out.append(("» " if m.role == PV.USER else "· ") + p.text.strip()[:text])
    return out[:400]


TYPICAL_STEPS = 12          # sin encargos de antes: unos 12 pasos por encargo de la batería (orientativo)


def _typical(price, steps: int = TYPICAL_STEPS) -> float:
    from ai_system import order_service as OS
    return steps * (OS.STEP_IN * price.input + OS.STEP_OUT * price.output) / 1e6 if price is not None else 0.0


def cost_plan(cfg_dir: str, module: str, provider=None, tier: str = "") -> dict:
    """Lo que costaría pasar la batería, antes de gastar nada, con el nivel `tier` (el de Ajustes, el que se usará de
    verdad): cuántos encargos, con qué modelo y su precio, lo más que puede costar (cada encargo se para en el tope por
    encargo y todo en lo que queda del mes) y lo que costaría con cada nivel (`levels`: medido en tus encargos si los
    hay, si no orientativo). `text` = lo mismo en llano para la persona."""
    from ai_system import budget as BU
    from ai_system import tiers as TI
    n = len(load(module).get("cases", []))
    b = BU.Budget(cfg_dir)
    lim = b.limits()
    left = max(0.0, lim["per_month"] - b.spent_month())
    most = min(n * lim["per_task"], left)
    tier = TI.clean(tier)
    pid = getattr(provider, "id", "")
    prices = getattr(provider, "models", {}) or {} if provider is not None else {}
    model = TI.model_for(pid, tier, provider) if provider is not None else ""
    av = b.averages()
    levels = []
    for t in TI.ORDER:
        m = TI.model_for(pid, t, provider) if provider is not None else ""
        if not m or any(x["model"] == m for x in levels):
            continue
        a = av.get(t) or {}
        measured = bool(a.get("n")) and a.get("model") == m
        each = a["spent"] if measured else _typical(prices.get(m))
        capped = lim["per_task"] > 0 and each >= lim["per_task"]
        levels.append({"tier": t, "name": TI.NAMES[t], "model": m, "measured": measured, "capped": capped,
                       "cost": min(n * min(each, lim["per_task"]), left) if lim["per_task"] > 0 else n * each})
    mine = next((x for x in levels if x["model"] == model), None)
    usual = mine["cost"] if mine and mine["measured"] else 0.0
    who = f"{getattr(provider, 'name', '')} · {TI.NAMES[tier]} ({model})" if provider is not None else ""
    t = f"Hace {n} encargos de prueba" + (f" con {who}" if who else "") + ", el nivel de Ajustes."
    price = prices.get(model)
    if price is not None:
        t += f" Precio: {BU.money(price.input).replace(' US$', '')} / {BU.money(price.output)} por millón de tokens " \
             f"(entrada / salida)."
    if most <= 0:
        t += " Con los topes de ahora no cabe ninguno: súbelos en Ajustes › IA y modelos."
    else:
        t += f" Como mucho {BU.money(most)} (cada encargo se para en su tope de {BU.money(lim['per_task'])}" + \
             (f" y todo en lo que queda del mes, {BU.money(left)})." if left < n * lim["per_task"] else ").")
        if len(levels) > 1:
            t += " Lo normal con cada nivel" + ("" if all(x["measured"] for x in levels) else " (orientativo)") + \
                ": " + ", ".join(f"{x['name']} " + ("llegaría al tope de cada encargo y se pararía a medias"
                                                     if x["capped"] else f"unos {BU.money(x['cost'])}")
                                 for x in levels) + "."
    return {"cases": n, "tier": tier, "model": model, "most": most, "usual": usual, "month_left": left,
            "levels": levels, "text": t}


def run(cfg_dir: str, module: str, provider, save: bool = True, tier: str = "") -> dict:
    """`tier` = el nivel con que se pasa (el de Ajustes, el que usarán los encargos); "" = el modelo por defecto del
    conector, como antes."""
    from ai_system import tiers as TI
    model = TI.model_for(provider.id, tier, provider) if tier else provider.default_model
    data = load(module)
    cases = [run_case(cfg_dir, c, provider, module, model) for c in data["cases"]]
    report = {"module": module, "passed": all(c["ok"] for c in cases), "cases": cases,
              "provider": provider.id, "model": model, "tier": TI.tier_of(provider.id, model),
              "spent": round(sum(c.get("spent", 0.0) for c in cases), 4)}
    if save:
        record(cfg_dir, module, report)
    return report
