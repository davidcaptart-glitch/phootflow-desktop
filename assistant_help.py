"""La ayuda de la mascota (D-538; sin Qt): a «¿cómo hago…?» contesta con lo que PhootFlow tiene de verdad, y si no lo sabe, lo dice.

Fuentes, las que ya se mantienen solas; aquí no hay otro manual ni otra IA, y nada sale del equipo:
- el registro de acciones (`actions`): la herramienta, sus teclas y si se puede hacer por la persona;
- las recetas y las guías de Academy (`academy.store`): los pasos;
- las fichas de módulo (`module_cards`): en qué módulo se hace y lo que PhootFlow no hace.

`ask(texto, env, store, ent)` → `Answer`: lo que se dice (`text`), los pasos (`steps`, «Dime cómo»), dónde está (`action`, `env`, `guide`,
«Enséñame») y la receta que lo hace (`recipe`, «Hazlo»). La receta la lleva `academy.runner.Runner`, con sus aprobaciones de siempre: una
acción suelta es una receta de un paso, que se pregunta si escribe en el disco, sale del equipo o no se deshace.

Se contesta solo si lo pedido se cubre de sobra (`ENOUGH`); a medias, «quizá te refieres a…» (`MAYBE`). Nunca se inventa una función."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import module_cards as MC
import settings_link as SL

tr = SL.tr
ENOUGH, MAYBE = 0.62, 0.50      # qué parte de lo pedido (por el peso de sus palabras) tiene que estar en lo encontrado
MAX_STEPS = 6
HOW = ("como", "donde", "ensename", "explicame", "dime", "que es", "para que", "ayuda", "se puede", "puedo")      # pregunta, no encargo
STOP = set("""a al algo ahora asi aqui ayuda ayudame bien cada como con cosa cual cuando de del dime donde e el ella en ensename es esa ese eso esta
estan este esto estoy explicame favor fue ha haces hacer hacerlo hacen haga hago han hasta hay haz hazlo hazme la las le les lo los mas me mi mis muy
necesito no nos o otra otro para pero podria poder pon poner pone pongo ponme por porque pueda puede puedes puedo que quien quiero quisiera sabes se sea
ser si sobre solo son su sus tal te cuanto cuanta tener tengo ti todo tu tus un una uno unos unas usar uso va vamos ver voy y ya yo phootflow programa pula""".split())
# Como lo dice la gente → como lo llama PhootFlow. Solo palabras que no están en las fuentes.
SAME = {"agrandar": "grande", "ampliar": "grande", "crecer": "grande", "mayor": "grande", "aumentar": "grande", "achicar": "pequena",
        "encoger": "pequena", "reducir": "pequena", "juntar": "agrupar", "unirlos": "unir", "fusionar": "unir", "letras": "letra",
        "tipografia": "letra", "colores": "color", "voltear": "reflejar", "clonar": "duplicar", "copiar": "duplicar", "eliminar": "borrar",
        "jpg": "exportar", "teclas": "atajos", "guardarlo": "guardar", "enderezar": "enderezar", "bn": "blanco negro", "silueta": "trazado", "pdf": "pdf"}
NOISE = ("ia herramienta",)      # acciones hechas para la IA (piden datos): no son un botón que se pueda enseñar

# Lo que propone al saludar, por módulo: cosas que se sabe contestar (lo comprueba `tests/test_assistant_help.py`).
HINTS = {
    "events": ("Recorte inteligente para redes", "Entregar un número exacto de fotos", "Revisar rápido con el teclado"),
    "studio": ("Pasar una foto a toda la serie", "Desenfocar el fondo de un retrato", "Color selectivo"),
    "edits": ("Retoque de retrato en un clic", "Poner un texto encima", "Nueva capa: Suavizar piel"),
    "graphics": ("Añadir título", "Título con sombra", "Empezar con una plantilla"),
    "vector": ("Unir y poner sombra", "Texto que sigue una curva", "Convertir una foto en ilustración"),
    "flow": ("Página de capítulo", "Un catálogo con datos", "Enviar a revisión"),
    "fashion": ("Rayas delante y detrás", "Una camiseta estampada", "Tallas y combinaciones de color"),
    "forms": ("Una pieza con agujero roscado", "Un bote con su tapa de rosca", "Una chapa doblada al DXF"),
    "sculpt": ("Una cabeza por volúmenes", "De la figura a la impresora 3D", "Pelo en mechones"),
    "render": ("Metal que parece metal", "Tres luces, una a una", "Producto dentro de una foto"),
    "": ("Convertir una foto en ilustración", "Retoque de retrato en un clic", "Empezar con una plantilla"),
}


@dataclass
class Answer:
    kind: str                                    # action / recipe / guide / module / out / maybe / none / chat
    text: str
    steps: list = field(default_factory=list)    # «Dime cómo»
    env: str = ""                                # dónde se hace
    action: str = ""                             # id del registro
    recipe: dict | None = None                   # lo que hace «Hazlo» (con el ejecutor de Academy)
    guide: str = ""                              # id de la guía
    options: list = field(default_factory=list)  # si no está claro: otras preguntas que sí se saben contestar
    score: float = 0.0

    @property
    def knows(self) -> bool:
        return self.kind in ("action", "recipe", "guide", "module")


def _stem(w: str) -> str:
    """Raíz corta: «alinear», «alineo» y «alineado» son lo mismo; «sombras» y «sombra», también."""
    w = SAME.get(w, w)
    if len(w) > 4 and w.endswith("s"):
        w = w[:-2] if w.endswith("es") and w[-3] not in "aeiou" and len(w) > 5 else w[:-1]
    for end in ("andolo", "ando", "iendo", "arlo", "arla", "erlo", "irlo", "ados", "ado", "ada", "ido", "ida", "ar", "er", "ir"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[:-len(end)]
    return w[:-1] if len(w) > 4 and w[-1] in "aeo" else w


def words(text: str) -> list:
    """Las raíces de lo que dice algo, sin repetir y en orden."""
    out = []
    for w in re.findall(r"[a-z0-9]+", MC.fold(text)):
        for x in SAME.get(w, w).split():
            if x not in STOP and (len(x) > 2 or x in ("3d", "bn", "ia")):
                s = _stem(x)
                if s not in out:
                    out.append(s)
    return out


def asks(text: str) -> bool:
    """¿Pregunta cómo se hace (y no encarga que se haga)?"""
    t = MC.fold(text).strip()
    return "?" in text or any(re.search(rf"\b{h}\b", t) for h in HOW)


def plain(md: str) -> str:
    """Una línea de Markdown como se lee."""
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    return re.sub(r"[*`_#]+", "", md).strip()


def sections(md: str) -> list:
    """Las partes «## …» de una guía: [(título, [líneas])]. Lo de antes de la primera va sin título."""
    out = [("", [])]
    for line in (md or "").splitlines():
        if line.startswith("#"):
            out.append((re.sub(r"^\d+[.)]\s*", "", plain(line)), []))
        elif line.strip():
            s = line.strip()
            new = re.match(r"([-*]|\d+[.)])\s+", s)
            if new or not out[-1][1] or not line.startswith(" ") and out[-1][1][-1].endswith((".", ":")):
                out[-1][1].append(plain(s[new.end():] if new else s))
            else:
                out[-1][1][-1] += " " + plain(s)          # la línea sigue en la de abajo
    return [(t, ls) for t, ls in out if ls]


# ------------------------------------------------------------------ lo que hay para contestar
@dataclass
class Doc:
    kind: str
    ref: object
    env: str
    title: list
    more: set
    body: set = field(default_factory=set)


def _shown(a) -> bool:
    return a.palette and a.kind not in ("gesture", "nudge") and not a.never and not a.keywords.startswith(NOISE)


def _docs(store) -> list:
    from actions import registry as R
    out = [Doc("action", a, a.env, words(re.sub(r"^[^:]{3,28}: ", lambda m: m.group(0).replace(":", " "), a.name)), set(words(a.keywords)))
           for a in R.actions() if _shown(a)]
    for r in store.recipes() if store is not None else ():
        out.append(Doc("recipe", r, (r.get("envs") or [""])[0], words(r["name"]), set(words(r.get("description", "")))))
    for t in store.tutorials() if store is not None else ():
        env = next((e for e in t.get("envs") or [] if e != "shell"), "shell")
        out.append(Doc("guide", t, env, words(re.sub(r"^[A-Z][\w ]+: ", "", t["title"])),
                       set(words(t.get("summary", "") + " " + " ".join(t.get("techniques") or []) + " " + t["title"])), set(words(t.get("body_md", "")))))
    return out


_CACHE: dict = {}


def docs(store) -> tuple[list, Counter]:
    """Lo que hay y en cuántos sitios sale cada palabra. Se rehace si cambian las guías, las recetas o el registro."""
    from actions import registry as R
    sig = (id(store), len(R.actions()), store is not None and (len(store.recipes()), len(store.tutorials())))
    if _CACHE.get("sig") != sig:
        ds = _docs(store)
        n = Counter(w for d in ds for w in set(d.title) | d.more | d.body)
        _CACHE.update(sig=sig, got=(ds, n))
    return _CACHE["got"]


def _score(want: list, weight: dict, d: Doc, env: str, named: set) -> tuple[float, float]:
    """(orden, qué parte de lo pedido cubre)."""
    total = sum(weight.values()) or 1.0
    title = set(d.title)
    got = sum(w for k, w in weight.items() if k in title) + 0.85 * sum(w for k, w in weight.items() if k not in title and k in d.more)
    got += (0.45 if d.kind == "guide" else 0.0) * sum(w for k, w in weight.items() if k not in title and k not in d.more and k in d.body)
    s = got / total
    if s <= 0:
        return 0.0, 0.0
    cover = s
    s += 0.10 * len(title & set(want)) / max(1, len(title))                    # el que dice eso y poco más
    s += 0.25 if d.env == env else -0.08 if d.env.startswith("ws:") else 0.0                                          # lo que tienes abierto, primero
    s += (0.25 if d.env in named else -0.25) if named else 0.0                  # «en Vector»: allí
    return s + (0.04 if d.kind == "recipe" else 0.0), cover


def _named(text: str) -> set:
    """Los módulos en los que se pide («en Vector»)."""
    t = " " + re.sub(r"[^a-z0-9]+", " ", MC.fold(text)) + " "
    return {m for m, c in MC.cards().items() if f" en {MC.fold(c['name'])} " in t}


def _of_action(a, env: str) -> Answer:
    from academy import recipe as R
    import actions.bind as AB
    keys = AB.display_keys(AB.keys_for(a.id)[:1])
    place = AB.ENV_NAMES.get(a.env, a.env)
    where = tr("en cualquier sitio de PhootFlow") if a.env == "shell" else tr("en {place}").format(place=place)
    name = a.name.rstrip("…. ")
    text = tr("Eso es «{name}», {where}.").format(name=name, where=where)
    steps = [] if a.env in ("shell", env) else [tr("Ve a {place}.").format(place=place)]
    if a.effect == "document" and a.kind == "command" and not MC.fold(name).startswith(("anadir", "nuev", "crear", "deshacer", "rehacer", "pegar")):
        steps.append(tr("Si es para algo que ya está puesto, elígelo primero."))
    steps.append(tr("Pulsa {keys}, o Ctrl+K y escribe «{name}».").format(keys=keys, name=name) if keys else
                 tr("Pulsa Ctrl+K y escribe «{name}».").format(name=name))
    needs = any(p.get("required") for p in a.params.values() if isinstance(p, dict))
    recipe = None if needs else R.new_recipe(name, id="", steps=[R.new_step(
        "automated", env="" if a.env == "shell" else a.env, action=a.id, text_md=name, confirm=a.approval_level == "confirm")])
    return Answer("action", text, steps, a.env, a.id, recipe)


def _of_recipe(r: dict) -> Answer:
    steps = [plain(s["text_md"]) for s in r["steps"] if s.get("text_md")]
    text = tr("Sé hacer eso: «{name}». {why}").format(name=r["name"], why=r.get("description", "")).strip()
    return Answer("recipe", text, steps, (r.get("envs") or [""])[0], "", r, (r.get("tutorials") or [""])[0])


def _of_guide(t: dict, want: list, weight: dict, env: str) -> Answer:
    best, got = None, 0.0
    for title, lines in sections(t.get("body_md", "")):
        w = set(words(title + " " + " ".join(lines)))
        s = sum(v for k, v in weight.items() if k in w) + 0.5 * sum(v for k, v in weight.items() if k in set(words(title)))
        if s > got:
            best, got = (title, lines), s
    parts = sections(t.get("body_md", ""))
    if best is None and parts:
        best = parts[0]
    title, lines = best or ("", [t.get("summary", "")])
    text = tr("Está en la guía «{name}». {why}").format(name=t["title"], why=t.get("summary", ""))
    return Answer("guide", text, ([title + ":"] if title else []) + lines[:MAX_STEPS], env, guide=t["id"])


def small_talk(text: str) -> str:
    """«Hola» y «gracias» también se contestan."""
    t = re.sub(r"[^a-z ]+", "", MC.fold(text)).strip()
    if t in ("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches", "hey"):
        return tr("¡Hola! Dime qué quieres hacer y te ayudo.")
    if t in ("gracias", "muchas gracias", "vale gracias", "perfecto", "genial", "vale", "ok"):
        return tr("¡A ti! Aquí estoy si necesitas algo más.")
    return ""


def ask(text: str, env: str = "", store=None, ent=None) -> Answer:
    """Lo que se sabe sobre `text` con `env` abierto. `ent`: la licencia (None = no se mira)."""
    if (hello := small_talk(text)):
        return Answer("chat", hello)
    want = words(text)
    named = _named(text)
    want = [w for w in want if w not in {_stem(MC.fold(MC.cards()[m]["name"])) for m in named}] or want
    if not want:
        return Answer("none", tr("Cuéntame un poco más: ¿qué quieres hacer?"))
    ds, n = docs(store)
    total = len(ds)
    weight = {w: math.log((total + 1) / (n.get(w, 0) + 1)) + 0.3 for w in want}
    no = MC.out_of_scope(text)
    ranked = sorted(((*_score(want, weight, d, env, named), -i, d) for i, d in enumerate(ds)), key=lambda x: (-x[0], -x[2]))[:6]
    top, cover, _i, d = ranked[0]
    if no and top < 1.0:
        return Answer("out", no)
    if cover >= ENOUGH:
        a = _of_action(d.ref, env) if d.kind == "action" else _of_recipe(d.ref) if d.kind == "recipe" else _of_guide(d.ref, want, weight, d.env)
        a.score = top
        return _allowed(a, ent)
    r = MC.route(text, {"module": env}, ent)
    if r.kind in ("module", "locked", "soon") and r.module and r.module != env and r.confidence >= 0.8:
        c = MC.cards()[r.module]
        return _allowed(Answer("module" if r.kind == "module" else "out", tr("Eso se hace en {name}: {why}").format(
            name=c["name"], why=c["tagline"]) if r.kind == "module" else r.message, env=r.module, score=r.confidence), ent)
    if r.kind == "out" and r.message:
        return Answer("out", r.message)
    near = [x[3] for x in ranked if x[0] >= MAYBE]
    near = ([x for x in near if x.env == env] or near)[:3]
    if near:
        names = [(d.ref.name if d.kind == "action" else d.ref.get("name") or d.ref.get("title")).rstrip("…. ") for d in near]
        return Answer("maybe", tr("No lo tengo claro. ¿Es algo de esto?"), options=list(dict.fromkeys(names)), score=top)
    return Answer("none", tr("Eso no lo sé: no lo encuentro en PhootFlow. Prueba a decírmelo con otras palabras."))


def _allowed(a: Answer, ent) -> Answer:
    """Si la licencia no lo incluye, se dice y no se ofrece hacerlo."""
    if ent is None or not a.env or a.env == "shell":
        return a
    try:
        import workspaces.gate as WG
        acc = WG.target_access(a.env, ent) if a.env.startswith("ws:") else WG.env_access(a.env, ent)
    except Exception:
        return a
    if not acc.ok:
        return Answer("out", a.text + " " + (acc.message or tr("Tu licencia no lo incluye.")), a.steps, score=a.score)
    return a


def greeting(doc: str = "") -> str:
    """`doc` = lo que dice el historial del módulo («el diseño «Otoño»»): se nombra solo si tiene nombre."""
    m = re.search(r"«(.+)»", doc or "")
    if m and m.group(1).strip() and len(m.group(1)) <= 60:
        return tr("¡Hola! ¿Qué hacemos con «{name}»?").format(name=m.group(1))
    return tr("¡Hola! ¿Qué hacemos hoy?")


def hints(env: str) -> tuple:
    return HINTS.get(env) or HINTS[""]
