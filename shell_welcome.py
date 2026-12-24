"""Bienvenida al abrir PhootFlow (sin Qt): qué quieres hacer, lo reciente, tus perfiles, Academy y buscar.

Tres estilos de pantalla aprobados (lienzo «Estilo común», página Bienvenida), y cada usuario elige el suyo, que
queda guardado (`STYLE_KEY` en QSettings): «cards» (A · tarjetas de intención), «list» (B · pestaña de inicio
compacta) y «search» (C · describe o suelta). Lo que hace cada opción lo decide el Shell (`shell_welcome_ui`):
aquí solo los datos.

- `INTENTS`: lo que se puede querer hacer y a dónde lleva (`open` = lo que recibe `Shell.switch`, o una acción).
  La licencia lo decide con `workspaces.gate.target_access` (`availability`): lo que no abre sale con candado.
- `recent(cat, folder)`: lo último de LIBRARY (documentos de los módulos, no los archivos sueltos) y la sesión de
  Events abierta.
- `search(texto, …)`: opciones, espacios, perfiles de trabajo y tutoriales de Academy que encajan con lo escrito;
  delante, lo que elige `module_cards.route` con las fichas de módulo (`_routed`).
- Al abrir: `start_env` = «welcome» (por defecto, también sin nada guardado), «» (la última pantalla) o un entorno;
  «No volver a mostrar» guarda «» (`wants_welcome`)."""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field

STYLES = (("cards", "Tarjetas", "A · ¿Qué quieres hacer hoy?: tarjetas grandes, lo reciente y tus perfiles"),
          ("list", "Lista", "B · Pestaña de inicio compacta: todo en listas, rápida de leer"),
          ("search", "Buscar", "C · Describe o suelta: escribe lo que quieres o suelta una carpeta"))
STYLE_KEY = "welcome_style"
DEFAULT_STYLE = "cards"
WELCOME = "welcome"            # valor de start_env


@dataclass(frozen=True)
class Intent:
    id: str
    title: str
    text: str
    where: str                 # lo que se dice debajo («→ Events · Celebration Studio»)
    icon: str                  # módulo o «ws:<id>» (brand_icons) o «print»
    open: str = ""             # entorno o «ws:<id>»: lo que comprueba la licencia
    action: str = "switch"     # switch / folder / social / soon
    words: str = ""            # para buscar
    extra: tuple = field(default_factory=tuple)


INTENTS: tuple[Intent, ...] = (
    Intent("event", "Un evento de fotos", "Boda, comunión, fiesta: revisar, editar y entregar cientos de fotos",
           "Events · elige la carpeta", "events", "events", "folder",
           "evento sesion boda comunion bautizo fiesta cumpleanos discoteca deporte revisar entregar cientos fotos"),
    Intent("edit", "Editar unas fotos", "Revelar y retocar una a una, como Lightroom y Photoshop",
           "Studio · Edits", "studio", "studio", "switch",
           "editar revelar retocar foto fotos lightroom photoshop piel color exposicion"),
    Intent("tattoo", "Un tatuaje", "Diseño a tamaño real, estilo de línea y stencil", "Tattoo Studio", "ws:tattoo",
           "ws:tattoo", "switch", "tatuaje tattoo stencil brazo antebrazo pierna fine line blackwork"),
    Intent("design", "Un diseño gráfico", "Invitaciones, carteles, tarjetas… con plantillas y tu marca",
           "Graphics", "graphics", "graphics", "switch",
           "diseno grafico invitacion cartel flyer tarjeta poster plantilla canva imprenta"),
    Intent("social", "Algo para redes sociales", "Post, historia o carrusel con los tamaños de cada red",
           "Graphics · plantillas de redes", "graphics", "graphics", "social",
           "redes sociales instagram post historia story carrusel facebook tiktok linkedin"),
    Intent("vector", "Un logo o una ilustración", "Vector con pluma, pincel, simetría y vectorizar", "Vector",
           "vector", "vector", "switch", "logo ilustracion vector dibujo pluma pincel svg icono vectorizar"),
    Intent("album", "Un álbum o un catálogo", "Maquetar páginas con tus fotos y llevarlo a imprenta", "Flow",
           "flow", "flow", "switch", "album catalogo revista libro maquetar paginas presentacion imprenta"),
    Intent("garment", "Una prenda", "Camiseta o sudadera en 3D con tu diseño, lista para DTF", "Fashion",
           "fashion", "fashion", "switch", "prenda camiseta sudadera ropa moda 3d estampado dtf equipacion"),
    Intent("production", "Preparar para producción…", "Revisa y prepara un archivo para DTF, imprenta, corte o láser",
           "AI TO PRODUCTION · próximamente", "print", "", "soon",
           "produccion preparar imprimir imprenta dtf corte laser preflight"),
)
INTENT = {i.id: i for i in INTENTS}

# Módulo de las fichas (module_cards) → la opción que lo abre. Edits, Render, Forms y Sculpt no tienen tarjeta propia: su opción solo existe
# para la búsqueda (no está en INTENTS, así que no sale como tarjeta) y la abre igual que las demás.
MODULE_INTENT = {"events": "event", "studio": "edit", "graphics": "design", "vector": "vector", "flow": "album",
                 "fashion": "garment", "edits": "mod:edits", "render": "mod:render",
                 "forms": "mod:forms", "sculpt": "mod:sculpt"}
INTENT["mod:edits"] = Intent("mod:edits", "Retocar una foto", "Piel, quitar objetos, fondo y montajes con capas",
                             "Edits", "edits", "edits", "switch", "retocar retoque piel fondo montaje photoshop")
INTENT["mod:render"] = Intent("mod:render", "Una imagen de un objeto 3D", "Materiales, luz y cámara para una foto realista",
                              "Render", "render", "render", "switch", "render 3d realista materiales luz escena producto glb")
INTENT["mod:forms"] = Intent("mod:forms", "Una pieza con medidas exactas", "Dibujar, empujar y sacar un STEP o un STL para fabricarla",
                             "Forms", "forms", "forms", "switch", "pieza 3d cad solido medidas imprimir stl step carcasa soporte")
INTENT["mod:sculpt"] = Intent("mod:sculpt", "Una figura 3D de tu dibujo", "Dar volumen a un personaje o un logo y darle forma con pinceles",
                              "Sculpt", "sculpt", "sculpt", "switch", "esculpir escultura figura personaje 3d inflar volumen dibujo")


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


# ------------------------------------------------------------------ al abrir
def wants_welcome(start_env) -> bool:
    """¿Se abre con la bienvenida? Sin nada guardado (None), sí: es la pantalla por defecto."""
    return start_value(start_env) == WELCOME


def start_value(start_env) -> str:
    """Lo guardado en QSettings, con «nada guardado» = bienvenida."""
    return WELCOME if start_env is None else str(start_env)


def style_of(value) -> str:
    v = str(value or "")
    return v if v in {k for k, _, _ in STYLES} else DEFAULT_STYLE


# ------------------------------------------------------------------ licencia
def availability(intent: Intent, ent) -> tuple[str, str]:
    """(«ok» | «lock» | «soon», motivo) de una opción con estos derechos."""
    if intent.action == "soon" or not intent.open:
        return "soon", "Próximamente"
    if ent is None:
        return "ok", ""
    try:
        import workspaces.gate as WG
        acc = WG.target_access(intent.open, ent)
    except Exception:
        return "ok", ""
    return ("ok", "") if acc.ok else ("lock", acc.message or "No está en tu licencia.")


# ------------------------------------------------------------------ recientes
@dataclass
class Recent:
    name: str
    sub: str
    icon: str                  # módulo o «ws:<id>»
    when: float
    path: str = ""
    ref: str = ""              # id de LIBRARY (lo abre `Shell.open_in(None, ref)`)
    kind: str = "doc"          # doc / session / order (un encargo a la IA: `ref` = su id)


MODULE_NAMES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
                "flow": "Flow", "fashion": "Fashion", "render": "Render", "forms": "Forms",
                "sculpt": "Sculpt"}


def recent(cat=None, folder: str = "", limit: int = 6) -> list[Recent]:
    """Lo último en que se trabajó: la sesión de Events abierta y los documentos de los módulos según LIBRARY
    (los archivos sueltos que LIBRARY indexa, no: no son «trabajo»). Nunca lanza."""
    out: list[Recent] = []
    if folder and os.path.isdir(folder):
        try:
            when = os.path.getmtime(folder)
        except OSError:
            when = 0.0
        out.append(Recent(os.path.basename(folder.rstrip("\\/")) or folder, "Sesión de Events", "events", when,
                          folder, "", "session"))
    if cat is not None:
        try:
            rows = cat.find(sort="modified", limit=limit * 4)
        except Exception:
            rows = []
        seen = set()
        for r in rows:
            mod = r.get("module") or ""
            path = r.get("path") or ""
            if mod not in MODULE_NAMES or not path or path in seen or not os.path.exists(path):
                continue
            seen.add(path)
            ws = r.get("workspace") or ""
            icon = f"ws:{ws}" if ws else mod
            out.append(Recent(r.get("name") or os.path.basename(path), MODULE_NAMES[mod], icon,
                              float(r.get("modified") or 0), path, r.get("id") or "", "doc"))
            if len(out) >= limit:
                break
    return out[:limit]


def when_text(ts: float, now: float) -> str:
    if not ts:
        return ""
    d = max(0.0, now - ts)
    if d < 3600:
        return "hace un momento" if d < 120 else f"hace {int(d // 60)} min"
    if d < 86400:
        return f"hace {int(d // 3600)} h"
    if d < 2 * 86400:
        return "ayer"
    if d < 7 * 86400:
        return f"hace {int(d // 86400)} días"
    import time
    return time.strftime("%d/%m/%Y", time.localtime(ts))


# ------------------------------------------------------------------ buscar
@dataclass
class Hit:
    kind: str                  # intent / space / profile / tutorial
    id: str
    title: str
    sub: str
    icon: str
    score: float
    state: str = "ok"          # ok / lock / soon


def _score(query_words: list[str], hay: str) -> float:
    """Cuántas palabras de lo escrito están (o empiezan) en el texto; 0 si ninguna."""
    words = hay.split()
    s = 0.0
    for q in query_words:
        if len(q) < 2:
            continue
        if q in words:
            s += 1.0
        elif any(w.startswith(q) or (len(q) >= 4 and q[:-1] in w) for w in words):
            s += 0.7
    return s


def search(text: str, ent=None, spaces=(), profiles=(), tutorials=(), limit: int = 6) -> list[Hit]:
    """Lo que encaja con lo escrito («un tatuaje para un antebrazo»): opciones, espacios, perfiles y tutoriales,
    del más parecido al menos. `spaces` = workspaces del registro; `profiles` = dicts de workspace_context.profiles;
    `tutorials` = dicts de academy."""
    q = [w for w in norm(text).split() if w not in _STOP]
    if not q:
        return []
    hits: list[Hit] = _routed(text, ent)
    taken = {h.id for h in hits}
    for it in INTENTS:
        if it.id in taken:
            continue
        s = _score(q, norm(it.title + " " + it.words))
        if s:
            st, _why = availability(it, ent)
            hits.append(Hit("intent", it.id, it.title, it.where, it.icon, s + 0.3, st))
    by_intent = {it.open for it in INTENTS if it.open.startswith("ws:")}
    for w in spaces:
        wid = w.id if w.id.startswith("ws:") else "ws:" + w.id
        if getattr(w, "state", "active") == "planned" or wid in by_intent or wid in taken:   # «Un tatuaje» ya lo lleva
            continue
        s = _score(q, norm(f"{w.name} {getattr(w, 'keywords', '')}"))
        if s:
            st = "ok"
            if ent is not None:
                try:
                    import workspaces.registry as R
                    st = "ok" if R.access(w, ent).ok else "lock"
                except Exception:
                    st = "ok"
            hits.append(Hit("space", wid, _nice(w.name), "Espacio de trabajo", wid, s + 0.2, st))
    for p in profiles:
        s = _score(q, norm(" ".join(str(p.get(k, "")) for k in ("name", "desc", "category", "target", "tags"))))
        if s:
            hits.append(Hit("profile", p.get("id", ""), f"Perfil «{p.get('name', '')}»",
                            p.get("desc", "") or "Perfil de trabajo", _profile_icon(p), s + 0.1))
    for t in tutorials:
        s = _score(q, norm(" ".join([t.get("title", ""), t.get("summary", "")] + list(t.get("envs", [])))))
        if s:
            mins = t.get("minutes")
            hits.append(Hit("tutorial", t.get("id", ""), f"Tutorial: «{t.get('title', '')}»",
                            "Academy" + (f" · {mins} min" if mins else ""), "academy", s * 0.8))
    hits.sort(key=lambda h: (-h.score, h.kind != "intent"))
    return hits[:limit]


def _routed(text: str, ent=None) -> list[Hit]:
    """Lo que dice `module_cards.route` (las fichas de módulo), como opciones de siempre y delante: el módulo con su
    motivo, el primer paso de un plan, las dos opciones de una duda o lo que hay mientras llega lo «próximamente».
    Lo que PhootFlow no hace no da opción. Nunca lanza."""
    try:
        import module_cards as MC
        r = MC.route(text, ent=ent)
    except Exception:
        return []
    cs = MC.cards()

    q = [w for w in norm(text).split() if w not in _STOP]

    def hit(mod: str, title: str, sub: str, state: str, score: float):
        iid = MODULE_INTENT.get(mod)
        if iid is None:                       # LIBRARY y lo «próximamente» no se abren desde aquí
            return None
        same = [(_score(q, norm(it.title + " " + it.words)), it.id) for it in INTENTS if it.open == mod]
        best = max(same, default=(0.0, iid))
        if best[0] > 0:                       # «un post para Instagram» → la opción de redes de Graphics
            iid = best[1]
        return Hit("intent", iid, title, sub, mod, score, "lock" if state == "lock" else "ok")

    out = []
    if r.kind in ("module", "locked") and r.module:
        st = r.steps[0].state if r.steps else "ok"
        out.append(hit(r.module, cs[r.module]["name"], r.message or r.reason, st, 9.0))
    elif r.kind == "workspace" and r.steps:           # un espacio; sin licencia, delante el módulo de al lado
        st = r.steps[0]
        own = next((it for it in INTENTS if it.open == r.module), None)   # «Un tatuaje» ya abre TATTOO: esa opción
        if own is not None:
            out.append(Hit("intent", own.id, own.title, r.reason if st.state == "ok" else r.message, r.module,
                           9.0 if st.state == "ok" else 7.0, "ok" if st.state == "ok" else "lock"))
        else:
            out.append(Hit("space", r.module, _nice(MC.space_name(r.module)), r.reason if st.state == "ok" else
                           r.message, r.module, 9.0 if st.state == "ok" else 7.0, "ok" if st.state == "ok" else "lock"))
        for a in r.alternatives[:1]:
            out.append(hit(a.module, cs[a.module]["name"], a.why, a.state, 8.0))
    elif r.kind == "plan" and r.steps:
        first = r.steps[0]
        title = " → ".join(cs[s.module]["name"] for s in r.steps)
        out.append(hit(first.module, title, f"Empieza en {cs[first.module]['name']}. {r.reason}", first.state, 9.0))
    elif r.kind == "ask" and len(r.options) == 2:     # la pregunta general (sin pistas) la dejan las demás opciones
        for n, o in enumerate(r.options):
            out.append(hit(o.module, o.label, f"{cs[o.module]['name']} · {r.question}", o.state, 8.0 - n * 0.1))
    if r.kind in ("soon", "locked"):
        for a in r.alternatives[:2]:
            out.append(hit(a.module, cs[a.module]["name"], f"{r.message} {a.why}".strip(), a.state, 7.0))
    return [h for h in out if h is not None]


_STOP = set("un una unos unas el la los las de del para por con en a y o que quiero hacer algo mi mis me".split())


def _nice(name: str) -> str:
    if not name.isupper():
        return name
    return " ".join(x if len(x) <= 3 else x.title() for x in name.split())


def _profile_icon(p: dict) -> str:
    t = p.get("target", "")
    if t.startswith("ws:"):
        return t
    if t.startswith("env:"):
        return t[4:]
    return "events"
