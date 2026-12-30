"""Ejemplos de la ayuda de la mascota (D-538): a «¿cómo hago…?» se consulta lo que PhootFlow tiene y se contesta con eso.

El profesor es `assistant_help.ask`, que ya contesta sin IA con el registro de acciones, las recetas y guías de Academy
y las fichas de módulo, y dice «no lo sé» cuando no lo encuentra. Lo que aprende el modelo:
1. llamar a `phootflow_help` con lo que se pregunta dicho como lo llama PhootFlow (el nombre de la acción, la receta o
   la guía), y el módulo que tienes abierto;
2. contestar solo con lo que devuelve: la frase, los pasos numerados, las dudas como opciones; si no lo sabe, decirlo.

Todo sale de lo incluido en PhootFlow (Academy con una carpeta vacía: nada del usuario). Las preguntas se escriben con
plantillas y alguna falta; las de «no lo sé» son funciones inventadas que PhootFlow no tiene y se comprueba que el
profesor no las encuentra. Juego apartado propio: lo que cae en él por la huella de su id no sale en los de aprender.
"""
from __future__ import annotations

import hashlib
import json
import random
import re

from ai_system.train import requests as RQ

TOOL = {"type": "function", "function": {
    "name": "phootflow_help",
    "description": "Busca en PhootFlow (sus herramientas, las guías y recetas de Academy y las fichas de módulo) cómo se hace "
                   "algo. Devuelve lo que hay: qué es, dónde está y los pasos; o que no lo sabe. Contesta solo con eso.",
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "Lo que se quiere hacer, en pocas palabras"},
        "module": {"type": "string", "description": "El módulo abierto (events, studio, edits, graphics, vector, flow, "
                                                    "fashion…) o vacío"}},
        "required": ["query"]}}}

SYSTEM = ("Eres la mascota de PhootFlow, un programa de escritorio de fotografía y diseño. Ayudas a la persona a saber "
          "cómo se hace algo. Antes de contestar, consulta siempre phootflow_help. Contesta solo con lo que devuelve, en "
          "frases cortas y sin jerga, con los pasos numerados si los hay. Si dice que no lo sabe, dilo tal cual: nunca "
          "inventes un botón, un menú ni una función. No haces nada por tu cuenta: si la persona quiere que lo hagas, "
          "dile que pulse «Hazlo».")

VERB = ["¿Cómo hago para {x}?", "¿Cómo puedo {x}?", "¿Cómo se puede {x}?", "Oye, ¿cómo {x}?", "No encuentro cómo {x}.",
        "¿Me dices cómo {x}?", "¿Se puede {x}?", "Quiero {x}, ¿cómo lo hago?", "¿Qué tengo que hacer para {x}?",
        "¿Hay alguna forma de {x}?", "Necesito {x} y no sé dónde está."]
NOUN = ["¿Dónde está {x}?", "¿Cómo uso {x}?", "¿Cómo se hace {x}?", "Busco {x}.", "¿Hay {x}?", "{X}: ¿dónde lo encuentro?",
        "¿Cómo funciona {x}?"]
# Cómo lo dice la gente (lo contrario de `assistant_help.SAME`, más unos verbos): la pregunta no repite el nombre tal cual.
SAY = {"duplicar": ["copiar", "clonar"], "borrar": ["eliminar", "quitar"], "reflejar": ["voltear", "dar la vuelta a"],
       "agrupar": ["juntar"], "unir": ["juntar", "fusionar"], "exportar": ["sacar", "guardar como"], "añadir": ["poner", "meter"],
       "letra": ["tipografía", "fuente"], "girar": ["rotar", "dar la vuelta a"], "abrir": ["cargar"], "mostrar": ["ver", "enseñar"],
       "ocultar": ["esconder", "quitar de la vista"], "aplicar": ["poner"], "crear": ["hacer"], "nuevo": ["otro"], "nueva": ["otra"]}
WHERE = ["", "", " en {m}", " aquí"]
# Funciones que PhootFlow no tiene (se comprueba que el profesor no las encuentra).
UNKNOWN = ["editar un vídeo de la boda con transiciones", "mandar un SMS a los invitados", "llevar la contabilidad del estudio",
           "hacer la nómina de los ayudantes", "pedir las copias a un laboratorio online", "grabar la pantalla con sonido",
           "traducir el folleto al japonés automáticamente", "componer música para el reel", "chatear con el cliente en directo",
           "subir las fotos directamente a TikTok", "reservar el estudio en el calendario de Google", "hacer un holograma",
           "doblar la voz de un vídeo", "cobrar al cliente con tarjeta", "imprimir directamente en la imprenta online",
           "programar publicaciones en Instagram", "medir la temperatura de color con el móvil", "hacer streaming del evento",
           "firmar el contrato del cliente", "generar una cara que no existe",
           "convertir la foto en un vídeo de 30 segundos con IA", "sacar la factura del pedido", "pasar el Word a Excel"]
MODULES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
           "flow": "Flow", "fashion": "Fashion"}


def held(key: str, part: float = 0.15) -> bool:
    """¿Va al juego apartado? Por la huella de su id: siempre lo mismo, se haga cuando se haga."""
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF < part


def _store():
    import tempfile
    from academy import store as AS
    return AS.Store(tempfile.mkdtemp(prefix="phootflow-ayuda-"))      # vacía: solo lo incluido en PhootFlow


def _name(d) -> str:
    n = d.ref.name if d.kind == "action" else d.ref.get("name") or d.ref.get("title") or ""
    n = re.sub(r"^[A-Z][\w ]{2,28}: ", "", n).rstrip("…. ")
    return n


def items(store=None) -> list[dict]:
    """Lo que el profesor sabe contestar: cada acción, receta y guía que `ask` encuentra por su propio nombre."""
    import assistant_help as AH
    store = store or _store()
    ds, _n = AH.docs(store)
    out = []
    for d in ds:
        name = _name(d)
        if len(name) < 6 or d.env.startswith("ws:"):
            continue
        env = d.env if d.env in MODULES else ""
        key = d.ref.id if d.kind == "action" else d.ref.get("id", name)
        a = AH.ask(name, env, store)
        same = (a.action == key) if d.kind == "action" else (a.kind == d.kind and (a.guide == key or (a.recipe or {}).get("id") == key))
        if a.knows and same:
            out.append({"key": f"{d.kind}:{key}", "kind": d.kind, "name": name, "env": env})
    return out


def answer_json(a) -> dict:
    """Lo que devuelve la herramienta: solo lo que se puede decir (sin la receta entera)."""
    r = {"kind": a.kind, "text": a.text}
    if a.steps:
        r["steps"] = list(a.steps)
    if a.env:
        r["module"] = a.env
    if a.options:
        r["options"] = list(a.options)
    if a.recipe or a.action:
        r["can_do"] = True
    return r


def reply(r: dict) -> str:
    """Lo que dice la mascota con lo devuelto: nada más."""
    out = r["text"]
    if r.get("steps"):
        out += "\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(r["steps"], 1))
    if r.get("options"):
        out += "\n" + "\n".join(f"- {o}" for o in r["options"])
    if r.get("can_do"):
        out += "\nSi quieres, pulsa «Hazlo» y lo hago yo."
    return out


def _say(rng: random.Random, x: str) -> str:
    ws = x.split()
    return " ".join(rng.choice(SAY[w]) if w in SAY and rng.random() < 0.5 else w for w in ws)


def _question(rng: random.Random, what: str, env: str) -> str:
    x = _say(rng, what[0].lower() + what[1:])
    verb = re.match(r"^\w+(ar|er|ir)(se|lo|la|los|las)?\b", x.split()[0] if x else "") is not None
    q = rng.choice(VERB if verb else NOUN).format(x=x, X=x[0].upper() + x[1:])
    where = rng.choice(WHERE).format(m=MODULES.get(env, "PhootFlow")) if env else ""
    if where:
        q = re.sub(r"([?.:])", lambda m: where + m.group(1), q, count=1)
    if rng.random() < 0.25:
        q = RQ.typo(q, rng, 1)
    return q


def _rows(eid: int, q: str, env: str, query: str, r: dict, tags: list) -> list[dict]:
    user = {"role": "user", "content": (f"Tienes abierto: {MODULES[env]}.\n" if env in MODULES else "") + q}
    call = {"id": f"call_{eid}_1", "type": "function", "function": {"name": "phootflow_help", "arguments": json.dumps(
        {"query": query, "module": env}, ensure_ascii=False)}}
    a1 = {"role": "assistant", "content": "", "tool_calls": [call]}
    tool = {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(r, ensure_ascii=False)}
    a2 = {"role": "assistant", "content": reply(r)}
    base = [{"role": "system", "content": SYSTEM}, user]
    meta = {"errand": eid, "of": 2, "tags": tags, "module": "help"}
    return [{"messages": base + [a1], "tools": [TOOL], "step": 0, **meta},
            {"messages": base + [a1, tool, a2], "tools": [TOOL], "step": 1, **meta}]


def generate(n: int, seed: int = 538, apartado: bool = False, store=None) -> dict:
    """`n` preguntas (≈ 1 de cada 6 sin respuesta). `apartado` = solo las del juego apartado; si no, nunca."""
    import assistant_help as AH
    store = store or _store()
    rng = random.Random(seed)
    pool = [it for it in items(store) if held("name:" + it["name"].lower()) == apartado]      # por el nombre: dos con el mismo, al mismo lado
    unknown = [u for u in UNKNOWN if held("unknown:" + u) == apartado]
    out, seen, stats = [], set(), {"knows": 0, "no-lo-sabe": 0, "dudas": 0, "items": len(pool)}
    tries = 0
    while len(seen) < n and tries < n * 6:
        tries += 1
        if unknown and rng.random() < 0.17:
            what, env, kind = rng.choice(unknown), rng.choice(list(MODULES) + [""]), "unknown"
        else:
            it = rng.choice(pool)
            what, env, kind = it["name"], (it["env"] if rng.random() < 0.7 else ""), it["kind"]
        q = _question(rng, what, env)
        if q in seen:
            continue
        a = AH.ask(what, env, store)
        if kind == "unknown" and a.knows:
            continue                                       # resulta que sí lo tiene: no sirve para «no lo sé»
        r = answer_json(a)
        tag = "knows" if a.knows else ("dudas" if a.kind == "maybe" else "no-lo-sabe")
        stats[tag] += 1
        seen.add(q)
        out += _rows(len(seen), q, env, what, r, ["ayuda", tag])
    return {"examples": out, "report": {"errands": len(seen), **stats}}
