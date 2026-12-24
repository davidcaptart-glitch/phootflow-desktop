"""«¿Qué hace cada módulo?» sin Qt: lo que enseñan la pantalla, la ficha, «¿Cuál necesito?» y la ayuda del carril.

Todo sale de `module_cards` (las fichas `assets/modulos/*.json` y `elegir.json`): aquí no se escribe ningún texto de
los módulos. Aprobado por David (lámina «¿Qué hace cada módulo?»: A «Escaparate» con el encendido de la B).

- `entries(ent)`: los módulos en el orden de las fichas, con su estado para esta licencia (`ok`, `lock` —se dice el
  motivo, pero la ficha se lee— o `soon`).
- `like_of(ficha)`: «Se parece a…» = su `compare.like`; si no hay, el primer «Si vienes de…»; si no, nada.
- `lit(texto, ent)`: lo que enciende «Quiero…» con `module_cards.route`; nunca abre nada.
- `doubt(route)`: la pregunta corta y sus dos respuestas cuando `route` duda (`kind == "ask"`).
- `tutorial_of(módulo)`: su guía de Academy (la de inicio más completa de las suyas)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import module_cards as MC

HERE = os.path.dirname(os.path.abspath(__file__))
TUTORIALS = os.path.join(HERE, "assets", "academy", "tutoriales")


@dataclass
class Entry:
    module: str
    name: str
    tagline: str
    state: str = "ok"            # ok / lock / soon
    message: str = ""            # por qué no se abre (lock / soon)
    like: str = ""
    place: bool = False          # LIBRARY: un sitio, no un módulo de trabajo


def clean_tagline(text: str) -> str:
    """Sin «Próximamente: » delante (el estado ya lo dice) y con mayúscula."""
    t = text.split(": ", 1)[1] if text.startswith("Próximamente: ") else text
    return t[:1].upper() + t[1:]


def like_of(card: dict) -> str:
    """«Se parece a…»: el `compare.like` de la ficha; si no hay, el primer programa de «Si vienes de…». Nunca se inventa."""
    like = (card.get("compare") or {}).get("like", "")
    if like:
        return like
    for c in card.get("coming_from") or []:
        if isinstance(c, dict) and c.get("program"):
            return c["program"]
    return ""


def entry(module: str, ent=None) -> Entry | None:
    c = MC.card(module)
    if c is None:
        return None
    st, msg = MC.access(module, ent)
    return Entry(module, c.get("name", module), clean_tagline(c.get("tagline", "")), st, msg, like_of(c),
                 c.get("kind") == "place")


def entries(ent=None) -> list[Entry]:
    """Los módulos de trabajo en el orden de las fichas y LIBRARY al final (guarda lo de todos)."""
    out = [entry(m, ent) for m in MC.cards()]
    out = [e for e in out if e is not None]
    return [e for e in out if not e.place] + [e for e in out if e.place]


def filters() -> tuple[str, dict]:
    """Los chips de «¿Con qué vas a trabajar?» (pregunta y {módulo: texto}) de elegir.json."""
    g = MC._load()[1].get("generic_question", {})
    return g.get("question", ""), dict(g.get("options", {}))


@dataclass
class Lit:
    """Lo que enciende lo escrito en «Quiero…»: `modules` encendidos (los demás se atenúan), por qué, y la duda si la
    hay. Vacío = no se atenúa nada."""
    modules: list = field(default_factory=list)
    reason: str = ""
    kind: str = "none"
    route: object = None


def lit(text: str, ent=None, ctx: dict | None = None) -> Lit:
    """`module_cards.route` sobre lo escrito: el módulo (o los pasos de un plan, o las dos opciones de una duda) se
    enciende. Lo que PhootFlow no hace o no se entiende no enciende nada. Nunca abre nada ni lanza."""
    if len(MC.fold(text).split()) < 2:
        return Lit()
    try:
        r = MC.route(text, ctx, ent=ent)
    except Exception:
        return Lit()
    if r.kind == "ask":
        mods = [o.module for o in r.options if o.module in MC.cards()]
        return Lit(mods if len(mods) == 2 else [], r.question, "ask", r)
    if r.kind in ("module", "locked", "soon", "plan"):
        mods = [m for m in r.modules() if m in MC.cards()]
        if r.kind in ("soon", "locked"):
            mods += [a.module for a in r.alternatives[:1] if a.module in MC.cards() and a.module not in mods]
        return Lit(mods, r.message or r.reason, r.kind, r)
    if r.kind == "workspace":                        # se dice el espacio y se enciende el módulo de al lado
        ws = MC.card(r.module) or {}
        text = r.message if r.steps and r.steps[0].state != "ok" else f"{ws.get('name', r.message)}: {r.reason}"
        return Lit([a.module for a in r.alternatives[:1]], text, r.kind, r)
    return Lit([], r.message or r.reason, r.kind, r)


@dataclass
class Doubt:
    question: str
    rule: str
    options: list               # [(módulo, respuesta corta, estado)]


def doubt(route) -> Doubt | None:
    """La pregunta corta con sus dos respuestas, si `route` duda entre dos módulos; la general (más de dos) no."""
    if route is None or getattr(route, "kind", "") != "ask" or len(route.options) != 2:
        return None
    return Doubt(route.question, route.reason, [(o.module, o.label, o.state) for o in route.options])


_TUT: dict = {}


def tutorial_of(module: str) -> dict | None:
    """La guía de Academy de un módulo: de las suyas («<módulo>-…», si no las de su entorno), la de nivel inicial más
    larga. None si no hay."""
    if "all" not in _TUT:
        items = []
        try:
            for f in sorted(os.listdir(TUTORIALS)):
                if f.endswith(".json"):
                    with open(os.path.join(TUTORIALS, f), encoding="utf-8") as fh:
                        items.append(json.load(fh))
        except OSError:
            pass
        _TUT["all"] = items
    guide = (MC.card(module) or {}).get("guide")
    if guide:                                        # un espacio dice cuál es la suya
        return next((t for t in _TUT["all"] if t.get("id") == guide), None)
    own = [t for t in _TUT["all"] if str(t.get("id", "")).startswith(module + "-")]
    if not own:
        own = [t for t in _TUT["all"] if (t.get("envs") or [None])[0] == module]
    own.sort(key=lambda t: (t.get("level") != "inicial", -(t.get("minutes") or 0), t.get("id", "")))
    return own[0] if own else None


# ------------------------------------------------------------------ abrir la pantalla desde fuera (Ctrl+K, bienvenida)
_OPENER = {"fn": None}


def set_opener(fn) -> None:
    """El Shell pone aquí cómo abrir la pantalla: `fn(módulo, página)` (lo hace `shell_wiring.install`)."""
    _OPENER["fn"] = fn


def open_screen(module: str | None = None, page: str | None = None) -> bool:
    """Abre «¿Qué hace cada módulo?» (su ficha o una página: «all», «diff»). Sin Shell no hace nada."""
    fn = _OPENER["fn"]
    return bool(fn(module, page)) if fn is not None else False


def doubt_of(text: str, ent=None) -> "Doubt | None":
    """«¿Cuál necesito?» de una petición escrita: la duda entre dos módulos, o None. Nunca lanza."""
    if len(MC.fold(text).split()) < 2:
        return None
    try:
        return doubt(MC.route(text, ent=ent))
    except Exception:
        return None
