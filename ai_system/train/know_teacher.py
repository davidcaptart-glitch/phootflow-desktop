"""Ejemplos de «conocer» PhootFlow (D-550): qué módulo o espacio toca, cómo se sigue, qué no hace y lo que aún no existe.

El modelo no se aprende las fichas de memoria: consulta `phootflow_modules` y contesta solo con lo que devuelve. La
herramienta es `lookup` (aquí mismo, sin IA): la elección de módulo de siempre (`module_cards.route`), las fichas
(`assets/modulos`), `elegir.json` (los que se confunden y lo que PhootFlow no hace) y el catálogo de espacios
(`workspaces.registry`). Lo planificado se dice que llegará, con lo que se puede usar mientras: nunca como hecho. Teclas
y botones no van aquí: eso es `phootflow_help` (`help_teacher`).

Las preguntas salen de los ejemplos de cada ficha y de plantillas; el juego apartado lo elige la huella de la
pregunta base (nunca se cruza con lo de aprender). Las peticiones de la batería de elegir módulo
(`tests/data/elegir_modulo.json`) no se usan.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re

from ai_system.train import requests as RQ

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TOOL = {"type": "function", "function": {
    "name": "phootflow_modules",
    "description": "Qué parte de PhootFlow toca para lo que se quiere hacer (módulos y espacios), con qué se sigue, qué no "
                   "hace PhootFlow y lo que aún no está. Contesta solo con lo que devuelve.",
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "Lo que se quiere hacer, o el nombre de un módulo o espacio"},
        "about": {"type": "string", "enum": ["where", "space", "next", "compare"],
                  "description": "where = en qué módulo se hace; space = qué espacio hay para un oficio; next = con qué se "
                                 "sigue; compare = en qué se diferencian dos"}},
        "required": ["query"]}}}

SYSTEM = ("Eres la IA de PhootFlow, un programa de escritorio de fotografía y diseño con varios módulos y espacios. "
          "Cuando te pregunten qué parte usar, cómo seguir o si PhootFlow hace algo, consulta phootflow_modules y "
          "contesta solo con lo que devuelve, en frases cortas y sin jerga. Si algo está previsto pero aún no se puede "
          "usar, dilo así y di qué usar mientras: nunca lo ofrezcas como hecho. Las teclas y los botones no los sabes "
          "de memoria: para eso está phootflow_help.")


def held(key: str, part: float = 0.15) -> bool:
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF < part


def _elegir() -> dict:
    with open(os.path.join(HERE, "assets", "modulos", "elegir.json"), encoding="utf-8") as f:
        return json.load(f)


def _spaces() -> list[dict]:
    from workspaces import registry as R
    R.load_builtin()
    return [R.describe(w) for w in R.catalog()]


def _name(mod: str) -> str:
    import module_cards as MC
    c = MC.cards().get(mod)
    return c["name"] if c else mod


# Palabras que salen en muchos espacios y no dicen cuál (un «fotos» no es CELEBRATION).
GENERIC = set("de del la las el los y o en con para por un una sus su sobre fotos foto fotografia sesion sesiones evento "
              "eventos proyecto diseno disenos imagen imagenes studio edits events graphics vector flow".split())


def _fit(card: dict, query: str) -> str:
    """La frase de la ficha que más contesta a lo pedido (cuándo, si vienes de…, qué sale): no la de siempre."""
    import module_cards as MC
    want = {w[:6] for w in MC.fold(query).split() if len(w) > 3} - GENERIC
    cands = list(card.get("use_when", [])) + [f"Si vienes de {x['program']}: {x['text']}" for x in card.get("coming_from", [])] + \
        [f"Sale {o[0].lower() + o[1:]}" for o in card.get("outputs", [])]
    best, got = "", 0
    for c in cands:
        n = len(want & {w[:6] for w in MC.fold(c).split()})
        if n > got:
            best, got = c, n
    return best


def lookup(query: str, about: str = "where") -> dict:
    """Lo que devuelve la herramienta. Solo datos de las fuentes; nada de teclas ni botones."""
    import module_cards as MC
    cards = MC.cards()
    q = MC.fold(query)
    def stems(t: str) -> set:
        return {w[:-2] if w.endswith("es") and len(w) > 5 else w[:-1] if w.endswith("s") and len(w) > 4 else w
                for w in t.replace(",", " ").split()} - GENERIC
    r0 = MC.route(query)
    if about == "space":                                       # qué espacio hay para un oficio: por su nombre o sus palabras
        want = stems(q)
        best, hits = None, 0
        for s in _spaces():
            kw = stems(MC.fold(s.get("keywords") or ""))
            h = 9 if MC.fold(s["name"]) in q else 2 * len(want & kw) + 0.5 * len(want & (stems(MC.fold(s["description"])) - kw))
            if h > hits:
                best, hits = s, h
        if best is None:
            return {"kind": "none", "text": "No hay ningún espacio para eso en PhootFlow."}
        s = best
        if True:
            st = s["state"]
            r = {"kind": "space", "target": "ws:" + s["id"], "name": s["name"], "does": _space_topic(s),
                 "works_on": [_name(m) for m in s.get("requires") or []]}
            if not st.get("functional"):
                r.update(kind="planned", text=f"{s['name']} está previsto, pero todavía no se puede usar.")
            elif not st.get("available"):
                r["note"] = "Está en preparación: aún no se abre con todas las licencias."
            return r
    if about in ("next", "compare"):
        named = [m for m, c in cards.items() if MC.fold(c["name"]) in q.split() or m in q.split()]
        if about == "compare" and len(named) >= 2:
            for c in _elegir().get("confusions", []):
                if set(c["pair"]) == set(named[:2]):
                    return {"kind": "compare", "pair": [_name(m) for m in c["pair"]], "rule": c["rule"]}
        if about == "next" and named:
            c = cards[named[0]]
            return {"kind": "next", "name": c["name"], "next": [{"name": _name(n["module"]), "why": n["why"]} for n in c.get("next", [])]}
    for c in COMING:                                           # hecho en parte y apagado: llegará
        if any(w in q for w in c["words"]):
            return {"kind": "coming", "name": c["name"], "does": c["does"], **({"meanwhile": c["meanwhile"]} if c["meanwhile"] else {})}
    no = MC.out_of_scope(query)
    if no:
        for o in _elegir()["out_of_scope"]:
            if o["message"] == no:
                inst = o.get("instead") or {}
                return {"kind": "out", "text": no, **({"instead": {"name": _name(inst["module"]), "why": inst["why"]}} if inst else {})}
        return {"kind": "out", "text": no}
    r = r0
    if r.kind == "module" and r.module in cards:
        c = cards[r.module]
        return {"kind": "module", "target": r.module, "name": c["name"], "does": c["tagline"], "fit": _fit(c, query)}
    if r.kind == "plan":
        return {"kind": "plan", "steps": [{"name": _name(s.module), "why": s.why} for s in r.steps]}
    if r.kind == "ask":
        return {"kind": "ask", "question": r.question, "options": [o.label for o in r.options]}
    if r.kind in ("soon", "locked", "out") and r.message:
        return {"kind": r.kind, "text": r.message}
    return {"kind": "none", "text": "No sé qué parte de PhootFlow toca para eso."}


def _and(xs: list) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


# ------------------------------------------------------------------ la licencia (D-550: «si no tiene acceso, que lo diga»)
# Lo decide el programa (`workspaces.gate`), nunca el modelo: la herramienta devuelve si está abierto y en qué producto
# está (el nombre del catálogo, sin precios); el encargo llega con la lista de lo abierto.
LICENSES = {"photo": ["PF-PHO"], "design": ["PF-DES"], "creative": ["PF-CRV"], "fashion": ["PF-FSH"],
            "photo+design": ["PF-PHO", "PF-DES"], "design+dtf": ["PF-DES", "WS-DTF"], "complete": ["PF-ALL"]}


def ent_of(products: list) -> object:
    import derechos as D
    import entitlements as EN
    cat = D.catalog_v1()
    grants = {}
    for p in products:
        comp = D.current_composition(cat, p)
        for code in comp.get("derechos", comp) if isinstance(comp, dict) else comp:
            grants[code] = None
    return EN.Entitlements(grants)


def access(target: str, ent) -> dict:
    from workspaces import gate as WG
    acc = WG.target_access(target, ent)
    return {"open": True} if acc.ok else {"open": False, "needs": WG.offer_for(target, ent)}      # entornos, no productos


def WG_offer(target: str, ent=None) -> str:
    from workspaces import gate as WG
    return WG.offer_for(target, ent)


def open_list(ent) -> list[str]:
    """Lo que el programa dice que está abierto: lo mismo que lleva el encargo (`entry.open_note`)."""
    from workspaces import gate as WG
    return WG.open_names(ent)


def lookup_for(query: str, about: str, ent) -> dict:
    """`lookup` con lo que la licencia abre (lo que de verdad devolvería la herramienta dentro de PhootFlow)."""
    r = lookup(query, about)
    if ent is not None and r.get("target") and r["kind"] in ("module", "space"):
        r.update(access(r["target"], ent))
    if ent is not None and r["kind"] == "next":                       # lo que sigue, también con la licencia
        import module_cards as MC
        ids = {c["name"]: m for m, c in MC.cards().items() if c.get("kind") == "module"}      # Library es de todos
        for n in r["next"]:
            if n["name"] in ids and not access(ids[n["name"]], ent)["open"]:
                n.update(open=False, needs=WG_offer(ids[n["name"]], ent))
    return r


def reply(r: dict, about: str = "where") -> str:
    """Lo que se dice con lo devuelto, y nada más."""
    k = r["kind"]
    if r.get("open") is False:
        return f"Eso va en {r['name']}, pero no está en lo que tienes abierto ({r['needs']}), así que no lo puedo hacer."
    if k == "module":
        return f"Eso se hace en {r['name']}." + (f" {r['fit']}" if r.get("fit") else f" {r['does']}")
    if k == "coming":
        return (f"{r['name']} está por llegar: servirá para {r['does']}. Todavía no se puede usar."
                + (f" Mientras, {r['meanwhile']}." if r.get("meanwhile") else " Mientras, eso queda fuera de PhootFlow."))
    if k == "space":
        out = f"Para eso está {r['name']}, para {r['does']}."
        if r.get("works_on"):
            out += f" Trabaja sobre {_and(r['works_on'])}."
        return out + (f" {r['note']}" if r.get("note") else "")
    if k == "planned":
        out = f"{r['text']} Será para {r['does']}."
        if r.get("works_on"):
            out += f" Mientras, puedes hacerlo con {_and(r['works_on'])}."
        return out
    if k == "next":
        return f"Después de {r['name']}, lo habitual:\n" + "\n".join(
            f"- {n['name']}: {n['why']}" + ("" if n.get("open", True) else f" (no está en lo que tienes abierto: {n['needs']})")
            for n in r["next"])
    if k == "compare":
        return r["rule"]
    if k == "plan":
        return "Va en varios pasos:\n" + "\n".join(f"{i}. {s['name']}: {s['why']}" for i, s in enumerate(r["steps"], 1))
    if k == "ask":
        return r["question"] + ("\n" + "\n".join(f"- {o}" for o in r["options"]) if r.get("options") else "")
    if k == "out":
        return r["text"] + (f" En su lugar: {r['instead']['name']}. {r['instead']['why']}" if r.get("instead") else "")
    return r["text"]


# Cómo lo pregunta la gente, escrito a mano (inventado): por espacio, por lo que PhootFlow no hace y por lo que llegará.
SPACE_ASK = {
    "accessory": ["Diseño bolsos de piel, ¿tenéis algo para eso?", "quiero hacer una colección de mochilas"],
    "automotive": ["Hago fotos de coches para un concesionario, ¿qué uso?", "¿puedo cambiar el color de un coche en las fotos?"],
    "brand": ["Le estoy haciendo la identidad a una cafetería", "necesito el manual de marca de un cliente"],
    "celebration": ["Tengo una boda el sábado y quiero llevarla entera desde aquí", "organizar la comunión de mi sobrina, fotos y todo"],
    "dtf": ["Imprimo camisetas en DTF y quiero montar las planchas", "como preparo un archivo para dtf"],
    "engraving": ["Tengo una láser de diodo y grabo tablas de madera", "quiero grabar un nombre en un vaso"],
    "food": ["Hago fotos de platos para la carta de un restaurante", "las fotos de comida me salen apagadas"],
    "footwear": ["Diseño zapatillas, ¿hay algo para eso?", "quiero hacer unas sandalias desde cero"],
    "illustration": ["Quiero dibujar un personaje para un cuento", "hacer la hoja de un personaje con sus poses"],
    "print3d": ["Tengo una impresora 3D y quiero preparar una pieza", "como saco una pieza para imprimirla en 3d"],
    "interior-design": ["Quiero distribuir los muebles de un salón", "hago reformas y quiero enseñar cómo quedaría la cocina"],
    "jewelry": ["Quiero diseñar un anillo de compromiso", "hago joyas de plata, ¿tenéis algo?"],
    "live": ["Quiero ir enseñando las fotos de la fiesta mientras disparo", "fotos en directo en una pantalla del evento"],
    "nightlife": ["Hago fotos en una discoteca todos los fines de semana", "fiestas en salas, con flash, ¿qué uso?"],
    "portrait": ["Hago sesiones de retrato en estudio con clientes", "una sesión de fotos de embarazo de principio a fin"],
    "product": ["Hago fotos de producto para una tienda online", "necesito fotos de zapatos con fondo blanco para la web"],
    "real-estate": ["Hago fotos de pisos para una inmobiliaria", "las fotos de la casa salen con las ventanas quemadas"],
    "signage": ["Quiero rotular la furgoneta del taller", "un vinilo para el escaparate de la tienda"],
    "sports": ["Hago fotos de los partidos de un equipo de fútbol", "llevo las fotos de un club de baloncesto toda la temporada"],
    "tattoo": ["Soy tatuador y quiero preparar el stencil", "quiero ver cómo queda un tatuaje en el brazo"],
}
# Para qué es cada espacio, en pocas palabras (las descripciones del catálogo son largas o empiezan con un verbo).
SPACE_FOR = {"food": "fotografía de comida y platos", "illustration": "dibujar personajes y su hoja de poses",
             "print3d": "preparar piezas para la impresora 3D", "jewelry": "diseñar anillos y joyas",
             "live": "fotos en directo durante el evento", "dtf": "preparar diseños y planchas para impresión DTF"}
OUT_ASK = {
    "web": ["¿Me haces la página web de la tienda?", "necesito una app para el restaurante"],
    "admin": ["¿Puedo llevar las facturas de los clientes aquí?", "quiero hacer presupuestos para las bodas"],
    "send": ["Mándale las fotos al cliente por correo", "publícalo tú en Instagram"],
    "genai": ["Hazme una imagen de un gato astronauta con IA", "genera una foto de una playa que no existe"],
    "translate": ["Tradúceme el folleto al inglés", "pasa el menú a francés"],
    "print_service": ["Pídeme 100 tarjetas a la imprenta", "¿me lo imprimes y me lo mandan a casa?"],
}
# Lo que está hecho en parte y apagado (D-479, D-509, D-542, D-543): se dice que llegará y qué usar mientras.
COMING = [
    {"id": "video", "name": "Video", "does": "montar vídeos con tus fotos y clips: cortar, ordenar, textos, música y color",
     "meanwhile": "Graphics anima un diseño y lo saca en MP4 o GIF", "words": ["video", "clips"],
     "ask": ["¿Puedo montar el vídeo de la boda aquí?", "quiero cortar unos clips y ponerles música"]},
    {"id": "motion", "name": "Motion", "does": "animar textos, formas y fotos", "meanwhile": "Graphics tiene animaciones de entrada y saca MP4 o GIF",
     "words": ["animar el logo", "animar un logo", "animacion de texto"], "ask": ["quiero animar el logo para la intro"]},
    {"id": "podcast", "name": "Podcast", "does": "grabar y arreglar la voz de un podcast", "meanwhile": "",
     "words": ["podcast", "grabacion de voz", "la voz"], "ask": ["¿Puedo grabar un podcast con PhootFlow?", "quiero limpiar el ruido de una grabación de voz"]},
    {"id": "music", "name": "Music", "does": "hacer canciones: acordes, instrumentos, ritmos y mezcla", "meanwhile": "",
     "words": ["musica", "cancion", "componer"], "ask": ["quiero componer la música para un anuncio", "hacer una base para una canción"]},
    {"id": "cinematics", "name": "CINEMATICS", "does": "cámaras, planos y animación de escenas 3D",
     "meanwhile": "Render saca imágenes y giros de 360 grados de una pieza", "words": ["camara alrededor", "plano de cine", "animacion 3d"],
     "ask": ["quiero mover la cámara alrededor de un coche en 3D", "hacer un plano de cine con mi escena 3D"]},
    {"id": "engineering", "name": "ENGINEERING", "does": "calcular mecanismos, resistencia, calor y aerodinámica (orientativo)",
     "meanwhile": "Forms hace la pieza con sus medidas", "words": ["aguantaria", "se rompe", "resistencia", "aerodinamica"],
     "ask": ["¿aguantaría esta pieza 50 kilos?", "quiero ver por dónde se rompe este soporte"]},
]
COMING_OUT = ("video", "audio")      # lo que antes «no hacía» y ahora llegará (elegir.json se corrige aparte)


def natural(text: str, rng: random.Random) -> str:
    """Faltas como las de verdad: sin tildes ni «¿», en minúscula, «q», «xa», «porfa»; nunca letras cambiadas al azar."""
    import unicodedata
    t = text
    if rng.random() < 0.5:
        t = unicodedata.normalize("NFC", "".join(c for c in unicodedata.normalize("NFD", t)
                                               if unicodedata.category(c) != "Mn" or c == "\u0303"))
    if rng.random() < 0.5:
        t = t.replace("¿", "")
    if rng.random() < 0.4:
        t = t[:1].lower() + t[1:]
    for a, b, p in ((" que ", " q ", 0.25), ("para ", "xa ", 0.1), (" por favor", " porfa", 0.5), ("?", "??", 0.1)):
        if rng.random() < p:
            t = t.replace(a, b, 1)
    return t


NEXT_Q = ["Ya lo tengo en {m}, ¿y ahora qué?", "¿Con qué sigo después de {m}?", "Terminé en {m}. ¿Dónde lo llevo?",
          "¿Qué se suele hacer después de {m}?"]
CMP_Q = ["¿{a} o {b}? No sé cuál usar.", "¿En qué se diferencian {a} y {b}?", "¿Esto es de {a} o de {b}?"]
SPACE_Q = ["¿PhootFlow tiene algo para {x}?", "¿Hay alguna parte para {x}?", "Me dedico a {x}, ¿qué uso?",
           "¿Se puede trabajar en {x} con PhootFlow?"]
OUT_Q = ["¿PhootFlow sirve para {x}?", "Necesito algo de {x}, ¿se puede?", "¿Se puede hacer {x} aquí?", "Busco {x}."]


def _space_topic(s: dict) -> str:
    import re
    d = re.split(r"[:.,(]| sobre ", s["description"])[0].strip()
    return SPACE_FOR.get(s["id"]) or d[0].lower() + d[1:]


def bank() -> list[dict]:
    """Todas las preguntas base, con su tipo y su clave (para el apartado)."""
    import module_cards as MC
    out = []
    try:
        with open(os.path.join(HERE, "tests", "data", "elegir_modulo.json"), encoding="utf-8") as f:
            battery = {MC.fold(c.get("text", "")) for c in json.load(f).get("cases", [])}
    except (OSError, ValueError, AttributeError):
        battery = set()
    for m, c in MC.cards().items():
        for ex in c.get("examples", []):
            rt = MC.route(ex)
            if MC.fold(ex) not in battery and rt.kind == "module" and rt.module == m:      # si route no lo lleva a su ficha, no
                out.append({"type": "where", "base": ex, "about": "where"})
        if c.get("next"):
            out.append({"type": "next", "base": c["name"], "about": "next"})
    for c in _elegir().get("confusions", []):
        out.append({"type": "compare", "base": " ".join(c["pair"]), "pair": [_name(m) for m in c["pair"]], "about": "compare"})
    for o in _elegir()["out_of_scope"]:
        if o["id"] not in COMING_OUT:
            out += [{"type": "out", "base": q, "about": "where"} for q in OUT_ASK.get(o["id"], [])]
    for c in COMING:
        out += [{"type": "coming", "base": q, "about": "where"} for q in c["ask"]]
    for s in _spaces():
        out += [{"type": "planned" if not s["state"].get("functional") else "space", "base": q, "space": s["name"],
                 "about": "space"} for q in SPACE_ASK.get(s["id"], [])]
    return out


def _question(rng: random.Random, b: dict) -> tuple[str, str]:
    """(pregunta, query de la herramienta)."""
    t = b["type"]
    if t == "where":
        return b["base"], b["base"]
    if t == "next":
        return rng.choice(NEXT_Q).format(m=b["base"]), b["base"]
    if t == "compare":
        a, c = b["pair"]
        return rng.choice(CMP_Q).format(a=a, b=c), f"{a} {c}"
    return b["base"], b["base"]                                       # escritas a mano: tal cual


def _rows(eid: int, q: str, query: str, about: str, r: dict, tags: list) -> list[dict]:
    call = {"id": f"call_{eid}_1", "type": "function", "function": {"name": "phootflow_modules", "arguments": json.dumps(
        {"query": query, "about": about}, ensure_ascii=False)}}
    a1 = {"role": "assistant", "content": "", "tool_calls": [call]}
    tool = {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(r, ensure_ascii=False)}
    base = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]
    meta = {"errand": eid, "of": 2, "tags": tags, "module": "know"}
    return [{"messages": base + [a1], "tools": [TOOL], "step": 0, **meta},
            {"messages": base + [a1, tool, {"role": "assistant", "content": reply(r, about)}], "tools": [TOOL], "step": 1, **meta}]


# ------------------------------------------------------------------ encargos que cruzan módulos
# Cada paso dicho como lo diría la persona y dónde se hace (se comprueba que la herramienta lo lleva ahí).
CHAINS = [
    ("Quiero un logo para mi marca de ropa, ponerlo en una camiseta y sacar la plancha DTF.",
     [("diseñar el logo", "vector"), ("estampar el logo en una camiseta", "fashion"), ("preparar la plancha DTF", "ws:dtf")]),
    ("Revela las fotos del partido, retoca la mejor y haz un post con ella.",
     [("revelar las 600 fotos del partido", "events"), ("retocar una foto por capas", "edits"), ("un post para Instagram", "graphics")]),
    ("De la boda: elegir las fotos y maquetar el álbum.",
     [("elegir y entregar las fotos de la boda", "events"), ("maquetar un álbum", "flow")]),
    ("Necesito el logo de la pastelería, las tarjetas y un manual de marca.",
     [("diseñar el logo", "vector"), ("tarjetas de visita", "graphics"), ("el manual de marca", "ws:brand")]),
    ("Dibuja el escudo del club y grábalo en una placa de madera.",
     [("dibujar el escudo", "vector"), ("grabarlo con el láser", "ws:engraving")]),
    ("Quiero rotular la furgoneta con el logo que tengo.",
     [("rotular la furgoneta", "ws:signage")]),
    ("Haz el retrato de estudio, retócalo y prepara un catálogo con los tres mejores.",
     [("revelar el retrato", "studio"), ("retoque de piel", "edits"), ("un catálogo de páginas", "flow")]),
]


def chain_rows(eid: int, text: str, steps: list, ent, lic: str) -> list[dict] | None:
    """Una consulta por paso; se dice qué se puede hacer y qué no con esta licencia. None si el profesor no lo lleva
    donde toca (no sirve de ejemplo)."""
    got = []
    for what, want in steps:
        about = "space" if want.startswith("ws:") else "where"
        r = lookup_for(what, about, ent)
        if r.get("target") != want:
            return None
        got.append((what, about, r))
    calls = [{"id": f"call_{eid}_{i}", "type": "function", "function": {"name": "phootflow_modules", "arguments": json.dumps(
        {"query": w, "about": a}, ensure_ascii=False)}} for i, (w, a, _r) in enumerate(got, 1)]
    tools = [{"role": "tool", "tool_call_id": c["id"], "content": json.dumps(r, ensure_ascii=False)} for c, (_w, _a, r) in zip(calls, got)]
    lines = []
    for i, (w, _a, r) in enumerate(got, 1):
        lines.append(f"{i}. {w[0].upper() + w[1:]}: en {r['name']}." + ("" if r.get("open", True) else
                     f" No está en lo que tienes abierto ({r['needs']})."))
    can = [w for w, _a, r in got if r.get("open", True)]
    end = ("Lo puedo llevar todo con lo que tienes." if len(can) == len(got) else
           "Con lo que tienes no se puede ninguno de los pasos." if not can else
           f"Con lo que tienes puedo ayudarte con: {_and(can)}. El resto necesita lo que te digo.")
    a1 = {"role": "assistant", "content": "", "tool_calls": calls}
    user = {"role": "user", "content": f"Tienes abierto: {_and(open_list(ent)) or 'nada'}.\n{text}"}
    base = [{"role": "system", "content": SYSTEM}, user]
    meta = {"errand": eid, "of": 2, "tags": ["conocer", "cadena", lic], "module": "know"}
    return [{"messages": base + [a1], "tools": [TOOL], "step": 0, **meta},
            {"messages": base + [a1] + tools + [{"role": "assistant", "content": "Va en varios pasos:\n" + "\n".join(lines) + "\n" + end}],
             "tools": [TOOL], "step": 1, **meta}]


def grade(text: str, results: list[dict]) -> list[str]:
    """Para el examen: fallo si promete algo sin acceso o niega algo que sí tiene (D-550)."""
    import module_cards as MC
    lines = [MC.fold(ln) for ln in text.split("\n")]
    bad = []
    for r in results:
        if "name" not in r or "open" not in r:
            continue
        name = MC.fold(r["name"])
        said_closed = any(re.search(rf"\ben {re.escape(name)}\b", ln) and "no esta en lo que tienes" in ln for ln in lines)
        if r["open"] and said_closed:
            bad.append(f"niega {r['name']}, que está abierto")
        if not r["open"] and not said_closed:
            bad.append(f"no dice que {r['name']} no está abierto")
    return bad


def generate(n: int, seed: int = 550, apartado: bool = False) -> dict:
    rng = random.Random(seed)
    pool = [b for b in bank() if held(b["type"] + ":" + b["base"]) == apartado]
    by = {}
    for b in pool:
        by.setdefault(b["type"], []).append(b)
    combos = [(i, lic) for i in range(len(CHAINS)) for lic in sorted(LICENSES) if held(f"chain:{i}:{lic}") == apartado]
    out, seen, stats = [], set(), {}
    tries = 0
    while len(seen) < n and tries < n * 8:
        tries += 1
        if combos and rng.random() < 0.2:                               # encargos que cruzan módulos, con una licencia
            i, lic = combos.pop(rng.randrange(len(combos)))
            rows = chain_rows(len(seen) + 1, CHAINS[i][0], CHAINS[i][1], ent_of(LICENSES[lic]), lic)
            if rows:
                seen.add(f"chain:{i}:{lic}")
                stats["cadena"] = stats.get("cadena", 0) + 1
                out += rows
            continue
        b = rng.choice(by[rng.choice(sorted(by))])                     # cada tipo, por igual
        q, query = _question(rng, b)
        if rng.random() < 0.4:
            q = natural(q, rng)
        if q in seen:
            continue
        lic = rng.choice(sorted(LICENSES)) if rng.random() < 0.5 else ""
        ent = ent_of(LICENSES[lic]) if lic else None
        r = lookup_for(query, b["about"], ent)
        want = {"planned": "planned", "space": "space", "coming": "coming", "out": "out"}.get(b["type"])
        if (want and r["kind"] != want) or (b.get("space") and r.get("name") != b["space"]) or r["kind"] == "none":
            continue                                       # el profesor no lo sabe: no sirve de ejemplo
        seen.add(q)
        stats[r["kind"]] = stats.get(r["kind"], 0) + 1
        if ent is not None:
            q = f"Tienes abierto: {_and(open_list(ent))}.\n{q}"
        out += _rows(len(seen), q, query, b["about"], r, ["conocer", b["type"], r["kind"]] + ([lic] if lic else []))
    return {"examples": out, "report": {"errands": len(seen), "pool": len(pool), **stats}}
