"""ACADEMY: recetas de flujo de trabajo (sin Qt). Diseño en `docs/academy_arquitectura.md` §4.5 y §5.

Una receta es una lista de pasos **declarativos**: nunca lleva código. Cada paso dice qué hacer con palabras
(`text_md`) y, si quiere, qué acción del registro común (`actions`) lo hace, con parámetros que se comprueban
contra el esquema que declara la acción.

    receta = {id, schema, name, description, tutorials[], envs[], workspaces[], requires{grants[], min_version},
              inputs, result, author, origin, reviewed, version, created, modified, steps[]}
    paso   = {id, kind manual|assisted|automated, env, action|None, params{}, text_md, confirm, layout, preset}

Lo que la receta **pide** no es lo que se hace: `effective_kind` lo rebaja con las reglas de seguridad.
- Acción desconocida (de otra versión, o un id mal escrito) → MANUAL: se lee el texto y no se lanza nada.
- Gestos (arrastrar con el ratón) → MANUAL: no se pueden preparar ni aplicar.
- AUTOMATED solo si la acción no toca el documento (`effect` none/view) o lo toca con deshacer (`undo` history).
  Lo que escribe en disco o no se deshace (`disk`, `destructive`) → ASSISTED, con confirmación.
- Receta que no es incluida ni propia y no se ha revisado → AUTOMATED baja a ASSISTED.
Así, una receta importada nunca hace nada sin que el usuario lo vea y lo confirme.
"""
from __future__ import annotations

import re
import time

import derechos as D
from academy import model as M

SCHEMA = 1
KINDS = ("manual", "assisted", "automated")
MANUAL, ASSISTED, AUTOMATED = KINDS
TRUSTED_ORIGINS = ("incluida", "propia")
PARAM_TYPES = ("number", "int", "bool", "str", "choice")
MAX_STEPS = 200
_STEP_ID = re.compile(r"^[a-z0-9][a-z0-9\-_]{0,40}$")
_LISTS = ("tutorials", "envs", "workspaces", "tags")


# ------------------------------------------------------------------ crear y limpiar

def new_step(kind: str = MANUAL, **kw) -> dict:
    s = {"id": kw.pop("id", None), "kind": kind, "env": "", "action": None, "params": {}, "text_md": "",
         "confirm": False, "layout": None, "preset": None}
    s.update(kw)
    return clean_step(s)


def clean_step(s) -> dict | None:
    """Un paso con tipos correctos (conserva las claves que no conoce). None si no es un paso."""
    if not isinstance(s, dict):
        return None
    out = dict(s)
    out["id"] = s["id"] if isinstance(s.get("id"), str) and _STEP_ID.match(s["id"]) else None
    out["kind"] = s.get("kind") if s.get("kind") in KINDS else MANUAL
    out["env"] = s["env"].strip() if isinstance(s.get("env"), str) else ""
    a = s.get("action")
    out["action"] = a.strip() if isinstance(a, str) and a.strip() else None
    out["params"] = dict(s["params"]) if isinstance(s.get("params"), dict) else {}
    out["text_md"] = s["text_md"].strip() if isinstance(s.get("text_md"), str) else ""
    out["confirm"] = bool(s.get("confirm", False))
    out["layout"] = s["layout"] if isinstance(s.get("layout"), dict) else None
    out["preset"] = s["preset"] if isinstance(s.get("preset"), dict) else None
    return out


def new_recipe(name: str, **kw) -> dict:
    now = time.time()
    r = {"id": kw.pop("id", None) or M.make_id(name), "schema": SCHEMA, "name": name.strip(), "description": "",
         "inputs": "", "result": "", "author": "", "origin": "propia", "reviewed": True, "version": 1,
         "requires": {"grants": [], "min_version": ""}, "created": now, "modified": now, "steps": []}
    for k in _LISTS:
        r[k] = []
    r.update(kw)
    return clean_recipe(r)


def migrate(r: dict) -> dict:
    """Pone al día recetas antiguas. Hoy solo hay el esquema 1."""
    r = dict(r)
    r.setdefault("schema", SCHEMA)
    return r


def clean_recipe(r: dict) -> dict:
    """Tipos correctos sin perder claves desconocidas; los pasos sin id (o con uno repetido) reciben uno."""
    r = migrate(r)
    out = dict(r)
    out["id"] = str(r.get("id") or M.make_id(str(r.get("name", ""))))
    for k in ("name", "description", "inputs", "result", "author"):
        out[k] = r[k].strip() if isinstance(r.get(k), str) else ""
    out["origin"] = r.get("origin") if r.get("origin") in M.ORIGINS else "propia"
    out["reviewed"] = bool(r.get("reviewed", False))
    v = r.get("version")
    out["version"] = int(v) if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 1
    for k in ("created", "modified"):
        out[k] = float(r[k]) if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) else time.time()
    for k in _LISTS:
        out[k] = M._str_list(r.get(k))
    req = r.get("requires") if isinstance(r.get("requires"), dict) else {}
    mv = req.get("min_version")
    out["requires"] = {**req, "grants": M._str_list(req.get("grants")),
                       "min_version": mv.strip() if isinstance(mv, str) else ""}
    steps = [s for s in (clean_step(x) for x in (r.get("steps") or [])) if s][:MAX_STEPS]
    used = set()
    for i, s in enumerate(steps, 1):
        if not s["id"] or s["id"] in used:
            n = i
            while f"p{n}" in used or any(o["id"] == f"p{n}" for o in steps[i:]):
                n += 1
            s["id"] = f"p{n}"
        used.add(s["id"])
    out["steps"] = steps
    return out


# ------------------------------------------------------------------ lo que se deduce

def envs_of(r: dict) -> list[str]:
    """Entornos de la receta: los declarados y los de sus pasos, en orden."""
    return list(dict.fromkeys([*r.get("envs", []), *(s["env"] for s in r.get("steps", []) if s.get("env"))]))


def trusted(r: dict) -> bool:
    """Incluida, propia o revisada por el usuario: sus pasos automáticos se pueden hacer solos."""
    return r.get("origin") in TRUSTED_ORIGINS or bool(r.get("reviewed"))


def required_grants(r: dict, lookup=None) -> list[str]:
    """Derechos que hacen falta para seguirla entera: los entornos, los workspaces, los de las acciones y los que
    la receta declara. `lookup(id) -> Action | None` (por defecto, el registro)."""
    lookup = lookup or _registry_lookup()
    out = list(r.get("requires", {}).get("grants", []))
    for env in envs_of(r):
        if env in D.ENVIRONMENTS:
            out.append(D.env_grant(env))
        elif env.startswith("ws:"):
            out.append(f"workspace.{env[3:]}.access")
    out += [f"workspace.{w}.access" for w in r.get("workspaces", [])]
    for s in r.get("steps", []):
        a = lookup(s["action"]) if s.get("action") else None
        if a is not None and a.grant:
            out.append(a.grant)
    return list(dict.fromkeys(out))


def effective_kind(step: dict, action, is_trusted: bool = True) -> tuple[str, str]:
    """(tipo con el que se hará el paso, por qué se rebajó o ""). `action` = la del registro o None."""
    want = step.get("kind", MANUAL)
    if want == MANUAL:
        return MANUAL, ""
    if not step.get("action"):
        return MANUAL, "el paso no tiene acción"
    if action is None:
        return MANUAL, "acción desconocida en esta versión de PhootFlow"
    if action.kind == "gesture":
        return MANUAL, "es un gesto del ratón: hay que hacerlo a mano"
    if want == ASSISTED:
        return ASSISTED, ""
    if action.effect in ("disk", "destructive"):
        return ASSISTED, "escribe en disco o no se puede deshacer: pide confirmación"
    if action.effect == "document" and action.undo != "history":
        return ASSISTED, "cambia el documento sin deshacer: pide confirmación"
    if not is_trusted:
        return ASSISTED, "receta sin revisar: pide confirmación"
    return AUTOMATED, ""


def plan(r: dict, lookup=None) -> list[dict]:
    """Cada paso con el tipo con que se hará: {step, kind, reason, action}. Lo usará el ejecutor (D1)."""
    lookup = lookup or _registry_lookup()
    ok = trusted(r)
    out = []
    for s in r.get("steps", []):
        a = lookup(s["action"]) if s.get("action") else None
        kind, why = effective_kind(s, a, ok)
        if s.get("confirm") and kind == AUTOMATED:
            kind, why = ASSISTED, "la receta pide confirmar este paso"
        out.append({"step": s, "kind": kind, "reason": why, "action": a})
    return out


# ------------------------------------------------------------------ parámetros

def check_params(action, params: dict) -> list[str]:
    """Comprueba `params` contra el esquema de la acción: {nombre: {type, min, max, choices, required}}."""
    schema = getattr(action, "params", None) or {}
    p = [f"parámetro desconocido: {k}" for k in params if k not in schema]
    for k, spec in schema.items():
        if not isinstance(spec, dict):
            continue
        if k not in params:
            if spec.get("required"):
                p.append(f"falta el parámetro {k}")
            continue
        v, t = params[k], spec.get("type", "str")
        if t in ("number", "int"):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or (t == "int" and not isinstance(v, int)):
                p.append(f"{k}: se esperaba un número{' entero' if t == 'int' else ''}")
                continue
            if isinstance(spec.get("min"), (int, float)) and v < spec["min"]:
                p.append(f"{k}: menor que {spec['min']}")
            if isinstance(spec.get("max"), (int, float)) and v > spec["max"]:
                p.append(f"{k}: mayor que {spec['max']}")
        elif t == "bool" and not isinstance(v, bool):
            p.append(f"{k}: se esperaba sí o no")
        elif t == "str" and not isinstance(v, str):
            p.append(f"{k}: se esperaba texto")
        elif t == "choice" and v not in (spec.get("choices") or ()):
            p.append(f"{k}: valor no permitido {v!r}")
    return p


# ------------------------------------------------------------------ validar

def _registry_lookup():
    import actions as A
    return A.get


def _env_ok(env: str) -> bool:
    return env in D.ENVIRONMENTS or env == M.SHELL_ENV or (env.startswith("ws:") and len(env) > 3)


def validate(r: dict, lookup=None, workspaces=None, tutorials=None) -> list[str]:
    """Problemas de una receta (vacía = bien). Lo desconocido se avisa y no se borra (puede llegar en otra
    versión). `lookup(id) -> Action | None`; `workspaces`, `tutorials`: ids que existen (None = no se mira)."""
    lookup = lookup or _registry_lookup()
    p = []
    if not re.match(r"^[a-z0-9][a-z0-9\-]{0,80}$", r.get("id", "")):
        p.append(f"id no válido: {r.get('id')!r}")
    if not r.get("name"):
        p.append("sin nombre")
    if not r.get("steps"):
        p.append("sin pasos")
    for e in r.get("envs", []):
        if not _env_ok(e):
            p.append(f"entorno desconocido: {e}")
    if workspaces is not None:
        p += [f"workspace desconocido: {w}" for w in r.get("workspaces", []) if w not in workspaces]
    if tutorials is not None:
        p += [f"tutorial desconocido: {t}" for t in r.get("tutorials", []) if t not in tutorials]
    for i, s in enumerate(r.get("steps", []), 1):
        tag = f"paso {i}"
        if s["env"] and not _env_ok(s["env"]):
            p.append(f"{tag}: entorno desconocido {s['env']!r}")
        if s["kind"] == MANUAL and not s["text_md"] and not s["action"]:
            p.append(f"{tag}: sin texto ni acción")
        if s["kind"] != MANUAL and not s["action"]:
            p.append(f"{tag}: un paso {s['kind']} necesita una acción")
        if not s["action"]:
            if s["params"]:
                p.append(f"{tag}: parámetros sin acción")
            continue
        a = lookup(s["action"])
        if a is None:
            p.append(f"{tag}: acción desconocida {s['action']}")
            continue
        if s["env"] and a.env != M.SHELL_ENV and a.env != s["env"]:
            p.append(f"{tag}: la acción {a.id} es de {a.env}, no de {s['env']}")
        p += [f"{tag}: {x}" for x in check_params(a, s["params"])]
    return p


def too_new(r: dict, app_version: str) -> bool:
    """La receta pide una versión de PhootFlow posterior a esta."""
    mv = r.get("requires", {}).get("min_version")
    if not mv:
        return False
    try:
        return D._ver(mv) > D._ver(app_version)
    except (ValueError, TypeError):
        return False
