"""Llamadas del modelo local obligadas por el esquema de cada herramienta (gramática GBNF de llama.cpp), sin Qt.

Con `--jinja`, llama-server da las herramientas a Qwen 3.5 por su plantilla, pero no obliga a cumplir el esquema:
medido el 29-12-2026 (build 13368), con `tool_choice="required"` el 4B contestaba con texto, inventaba valores fuera del
`enum` y dejaba JSON roto. Además el servidor no deja juntar herramientas y una gramática propia («Cannot use custom
grammar constraints with tools»). Así que `Local` (local_api.py), con el modelo pequeño:
1. pide a `/apply-template` el texto exacto de la conversación con sus herramientas (el mismo formato que se aprende
   en Kaggle);
2. genera con `/completion` y `grammar(tools)`: una o más `<tool_call>` del formato de Qwen, solo con nombres de
   herramienta y de parámetro que existen y cada valor de su tipo (enum, número, entero, sí/no, lista u objeto JSON);
3. lee la respuesta con `parse(texto, tools)`, como lo haría el servidor.

Que falte un parámetro obligatorio lo sigue mirando el bucle (`errand._small_refuse`): la gramática deja los
parámetros en cualquier orden. Un texto no puede llevar «</» (cierra el parámetro).
"""
from __future__ import annotations

import json
import re

OPEN, CLOSE = "<tool_call>", "</tool_call>"
PREFIX = 160                     # letras de texto antes de la llamada, como mucho (si no, se va por las ramas)
_JSON = r'''
json-value ::= json-object | json-array | json-string | json-number | ("true" | "false" | "null")
json-object ::= "{" ws ( json-string ws ":" ws json-value ( ws "," ws json-string ws ":" ws json-value )* )? ws "}"
json-array ::= "[" ws ( json-value ( ws "," ws json-value )* )? ws "]"
json-string ::= "\"" ( [^"\\\x7F\x00-\x1F] | "\\" ( ["\\/bfnrt] | "u" [0-9a-fA-F]{4} ) )* "\""
json-number ::= "-"? [0-9]+ ( "." [0-9]+ )? ( [eE] [-+]? [0-9]+ )?
ws ::= [ \t\n]*
text-value ::= ( [^<] | "<" [^/] )*
int-value ::= "-"? [0-9]+
bool-value ::= "True" | "False" | "true" | "false"
'''


def _lit(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def _rule(name: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", name.lower()) or "x"


def _type(schema: dict) -> str:
    t = (schema or {}).get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), None)
    if t is None and isinstance(schema, dict):
        for k in ("anyOf", "oneOf"):
            if schema.get(k):
                return "any"
    return t or "any"


def value_rule(schema: dict) -> str:
    """La regla del valor de un parámetro, tal como lo escribe la plantilla (texto sin comillas, lo demás en JSON)."""
    schema = schema or {}
    if schema.get("enum"):
        alts = [str(v) if isinstance(v, str) else ("True" if v is True else "False" if v is False
                                                   else json.dumps(v, ensure_ascii=False)) for v in schema["enum"]]
        return " | ".join(_lit(a) for a in alts)
    t = _type(schema)
    return {"string": "text-value", "number": "json-number", "integer": "int-value", "boolean": "bool-value",
            "array": "json-array", "object": "json-object"}.get(t, "text-value")


def grammar(tools: list) -> str:
    """GBNF: texto opcional sin «<» y luego una o más llamadas. `tools` = lista de {name, schema} (PV.ToolSpec vale)."""
    lines, calls = [], []
    for i, t in enumerate(tools):
        name = getattr(t, "name", None) or t["name"]
        schema = getattr(t, "schema", None) if not isinstance(t, dict) else (t.get("schema") or t.get("parameters"))
        props = (schema or {}).get("properties") or {}
        r = f"t{i}-{_rule(name)}"
        if props:
            params = []
            for j, (k, ps) in enumerate(props.items()):
                pr = f"{r}-p{j}"
                lines.append(f'{pr} ::= "<parameter=" {_lit(k)} ">\\n" ( {value_rule(ps)} ) "\\n</parameter>\\n"')
                params.append(pr)
            lines.append(f"{r}-param ::= " + " | ".join(params))
            body = f"{r}-param*"
        else:
            body = ""
        lines.append(f'{r} ::= "<function=" {_lit(name)} ">\\n" {body} "</function>\\n"')
        calls.append(r)
    head = [f'root ::= [^<]{{0,{PREFIX}}} call ( "\\n" call )*',
            f'call ::= {_lit(OPEN)} "\\n" ( {" | ".join(calls) or "[^<]*"} ) {_lit(CLOSE)}']
    return "\n".join(head + lines) + _JSON


_CALL = re.compile(r"<tool_call>\s*<function=([^>\n]+)>\n?(.*?)</function>\s*</tool_call>", re.S)
_PARAM = re.compile(r"<parameter=([^>\n]+)>\n?(.*?)\n?</parameter>", re.S)


def _value(raw: str, schema: dict):
    t = "string" if (schema or {}).get("enum") and all(isinstance(v, str) for v in schema["enum"]) else _type(schema)
    if t == "string":
        return raw
    if t == "boolean" or raw in ("True", "False"):
        return raw in ("True", "true") if raw in ("True", "False", "true", "false") else raw
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def parse(text: str, tools: list) -> tuple[str, list[tuple[str, dict]]]:
    """(texto de antes de la primera llamada, [(herramienta, argumentos)]): lo mismo que daría el servidor."""
    schemas = {}
    for t in tools:
        name = getattr(t, "name", None) or t["name"]
        sch = getattr(t, "schema", None) if not isinstance(t, dict) else (t.get("schema") or t.get("parameters"))
        schemas[name] = (sch or {}).get("properties") or {}
    first = text.find(OPEN)
    prefix = (text if first < 0 else text[:first]).strip()
    calls = []
    for m in _CALL.finditer(text):
        name = m.group(1).strip()
        props = schemas.get(name, {})
        args = {k.strip(): _value(v, props.get(k.strip(), {})) for k, v in _PARAM.findall(m.group(2))}
        calls.append((name, args))
    return prefix, calls
