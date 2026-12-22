"""Parámetros de las acciones (sin Qt): el esquema común para recetas de Academy y para la IA.

Una acción del registro puede declarar `params` = {nombre: spec}. Cada spec:

    type      number | int | bool | str | choice        (obligatorio)
    label     nombre para la persona («Detalle»)
    help      una frase de ayuda (también la lee el modelo)
    required  True = sin él no se ejecuta
    default   valor si no se da (tiene que cumplir el propio spec)
    min, max  en number e int
    choices   en choice: lista de valores permitidos (texto, número o sí/no)
    max_len   en str: largo máximo

Lo usaban solo las recetas (`academy.recipe.check_params`, que ahora llama a `check`); la IA lo necesita igual
(`19_AI_TOOL_ACTION_ENGINE.md` §3). Aquí no se ejecuta nada: solo se describe y se comprueba.

- `spec_problems(schema)`: lo que está mal en un esquema (lo usa `registry.register`).
- `check(schema, params)`: lo que está mal en unos valores, en español, como siempre lo dijo Academy.
- `fill(schema, params)`: los valores con los `default` que falten.
- `json_schema(schema)`: el esquema en JSON Schema, para mandárselo a un modelo (sin nada del equipo).
"""
from __future__ import annotations

TYPES = ("number", "int", "bool", "str", "choice")
KEYS = ("type", "label", "help", "required", "default", "min", "max", "choices", "max_len")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def spec_problems(schema) -> list[str]:
    """Problemas del propio esquema (vacío = vale). Un esquema vacío o None vale: la acción no lleva parámetros."""
    if schema in (None, {}):
        return []
    if not isinstance(schema, dict):
        return ["params debe ser un dict {nombre: spec}"]
    out = []
    for name, spec in schema.items():
        if not isinstance(name, str) or not name.isidentifier():
            out.append(f"nombre de parámetro no válido: {name!r}")
            continue
        if not isinstance(spec, dict):
            out.append(f"{name}: el spec debe ser un dict")
            continue
        extra = set(spec) - set(KEYS)
        if extra:
            out.append(f"{name}: claves desconocidas {sorted(extra)}")
        t = spec.get("type")
        if t not in TYPES:
            out.append(f"{name}: type={t!r} no es uno de {TYPES}")
            continue
        for k in ("min", "max"):
            if k in spec and (t not in ("number", "int") or not _num(spec[k])):
                out.append(f"{name}: {k} solo en number o int, y numérico")
        if _num(spec.get("min")) and _num(spec.get("max")) and spec["min"] > spec["max"]:
            out.append(f"{name}: min mayor que max")
        if t == "choice":
            ch = spec.get("choices")
            if not isinstance(ch, (list, tuple)) or not ch:
                out.append(f"{name}: choice necesita choices")
            elif len(set(map(repr, ch))) != len(ch):
                out.append(f"{name}: choices repetidas")
        elif "choices" in spec:
            out.append(f"{name}: choices solo en choice")
        if "max_len" in spec and (t != "str" or not isinstance(spec["max_len"], int) or spec["max_len"] < 1):
            out.append(f"{name}: max_len solo en str, entero ≥ 1")
        if "required" in spec and not isinstance(spec["required"], bool):
            out.append(f"{name}: required debe ser sí o no")
        for k in ("label", "help"):
            if k in spec and not isinstance(spec[k], str):
                out.append(f"{name}: {k} debe ser texto")
        if "default" in spec and check({name: spec}, {name: spec["default"]}):
            out.append(f"{name}: el default no cumple su propio spec")
    return out


def check(schema, params) -> list[str]:
    """Lo que está mal en `params` según `schema` (vacío = vale). Los mismos textos que daba Academy."""
    schema = schema or {}
    if not isinstance(params, dict):
        return ["los parámetros deben ser un dict"]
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
            if not _num(v) or (t == "int" and not isinstance(v, int)):
                p.append(f"{k}: se esperaba un número{' entero' if t == 'int' else ''}")
                continue
            if _num(spec.get("min")) and v < spec["min"]:
                p.append(f"{k}: menor que {spec['min']}")
            if _num(spec.get("max")) and v > spec["max"]:
                p.append(f"{k}: mayor que {spec['max']}")
        elif t == "bool" and not isinstance(v, bool):
            p.append(f"{k}: se esperaba sí o no")
        elif t == "str":
            if not isinstance(v, str):
                p.append(f"{k}: se esperaba texto")
            elif isinstance(spec.get("max_len"), int) and len(v) > spec["max_len"]:
                p.append(f"{k}: más de {spec['max_len']} caracteres")
        elif t == "choice" and v not in (spec.get("choices") or ()):
            ch = list(spec.get("choices") or ())
            p.append(f"{k}: valor no permitido {v!r} (vale: {', '.join(map(str, ch[:20]))}{'…' if len(ch) > 20 else ''})")
    return p


def fill(schema, params: dict | None = None) -> dict:
    """`params` con los `default` que falten (no comprueba nada: eso es `check`)."""
    out = dict(params or {})
    for k, spec in (schema or {}).items():
        if isinstance(spec, dict) and k not in out and "default" in spec:
            out[k] = spec["default"]
    return out


def json_schema(schema) -> dict:
    """El esquema en JSON Schema (objeto con `properties` y `required`), para un modelo de IA. Solo lo declarado:
    nombres, tipos, límites, opciones y la ayuda; nada del equipo ni del documento."""
    props, req = {}, []
    for k, spec in (schema or {}).items():
        if not isinstance(spec, dict):
            continue
        t = spec.get("type", "str")
        if t == "choice":
            d = {"enum": list(spec.get("choices") or [])}
        else:
            d = {"type": {"number": "number", "int": "integer", "bool": "boolean", "str": "string"}[t]}
        for src, dst in (("min", "minimum"), ("max", "maximum"), ("max_len", "maxLength"), ("default", "default")):
            if src in spec:
                d[dst] = spec[src]
        desc = " · ".join(x for x in (spec.get("label", ""), spec.get("help", "")) if x)
        if desc:
            d["description"] = desc
        props[k] = d
        if spec.get("required"):
            req.append(k)
    out = {"type": "object", "properties": props, "additionalProperties": False}
    if req:
        out["required"] = req
    return out
