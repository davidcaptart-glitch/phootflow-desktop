"""Ventanas sueltas del Shell (sin Qt). Solo el **modelo**; la ventana es `shell_detach`.

Maqueta aprobada «Varias pantallas · A · Ventanas sueltas». Decisión de David: tantas ventanas como hagan falta,
dentro del programa (Una / Dividida / Cuatro de `shell_views`) o repartidas por los monitores; todo modular.

Estado (un dict; se guarda en QSettings `views/windows` por combinación de pantallas, `remember`/`recall`):

    {"windows": [{"id": "w3", "env": "studio", "screen": "DELL U2720Q@2560x1440",
                  "rect": [x, y, w, h], "max": False, "home": None | {"screen", "rect", "max"}}, …],
     "next": 4}

- `rect` va en coordenadas **de su pantalla** (la esquina de arriba a la izquierda de esa pantalla es 0, 0).
- Una ventana lleva un módulo o una pantalla del Shell (`env`: «studio», «library»…). Las vistas de PhootFlow son
  únicas: un módulo está en una sola ventana (pedirlo otra vez devuelve la que ya hay).
- Pantallas = `Screen(id, x, y, w, h)` del escritorio virtual; `screen_id(nombre, w, h)` las reconoce aunque
  cambien de sitio. `combo_key` = la combinación de monitores conectada.
- Al desconectar una pantalla (`reconcile`), sus ventanas pasan a la principal sin cerrarse y recuerdan su sitio en
  `home`; al volver esa pantalla, vuelven a él.

Todas las funciones devuelven un estado nuevo; nunca cambian el que reciben.
"""
from __future__ import annotations

import copy
from typing import NamedTuple

MIN_W, MIN_H = 480, 320
DEFAULT_FRAC = 0.72            # tamaño de una ventana nueva: 72 % de su pantalla
CASCADE = 32                   # cada ventana nueva en la misma pantalla, un poco más abajo y a la derecha


class Screen(NamedTuple):
    id: str
    x: int
    y: int
    w: int
    h: int


def screen_id(name: str, w: int, h: int) -> str:
    """Un monitor: su nombre y su tamaño (no su posición, que cambia al recolocarlos)."""
    return f"{(name or 'pantalla').strip()}@{int(w)}x{int(h)}"


def combo_key(screens) -> str:
    """La combinación de monitores conectada (en cualquier orden)."""
    return "|".join(sorted({s.id for s in screens})) or "-"


def new() -> dict:
    return {"windows": [], "next": 1}


# ------------------------------------------------------------------ consultas
def find(state: dict, env: str) -> dict | None:
    return next((w for w in state["windows"] if w["env"] == env), None)


def get(state: dict, wid: str) -> dict | None:
    return next((w for w in state["windows"] if w["id"] == wid), None)


def envs(state: dict) -> list[str]:
    return [w["env"] for w in state["windows"]]


def _screen(screens, sid: str) -> Screen | None:
    return next((s for s in screens if s.id == sid), None)


def clamp(rect, scr: Screen) -> list[int]:
    """El rectángulo dentro de la pantalla: nunca más grande que ella ni fuera de ella."""
    try:
        x, y, w, h = (int(v) for v in rect)
    except (TypeError, ValueError):
        x, y, w, h = 0, 0, int(scr.w * DEFAULT_FRAC), int(scr.h * DEFAULT_FRAC)
    w = max(min(MIN_W, scr.w), min(w, scr.w))
    h = max(min(MIN_H, scr.h), min(h, scr.h))
    x = max(0, min(x, scr.w - w))
    y = max(0, min(y, scr.h - h))
    return [x, y, w, h]


def default_screen(state: dict, screens, primary: str) -> Screen:
    """Para una ventana nueva: «otra pantalla» = la que no es la principal con menos ventanas; con un solo monitor,
    la principal (la ventana va encima del programa)."""
    if not screens:
        return Screen(primary or screen_id("", 1920, 1080), 0, 0, 1920, 1080)
    others = [s for s in screens if s.id != primary]
    pool = others or list(screens)
    count = {s.id: sum(1 for w in state["windows"] if w["screen"] == s.id) for s in pool}
    return min(pool, key=lambda s: (count[s.id], pool.index(s)))


def default_rect(state: dict, scr: Screen) -> list[int]:
    n = sum(1 for w in state["windows"] if w["screen"] == scr.id)
    w, h = int(scr.w * DEFAULT_FRAC), int(scr.h * DEFAULT_FRAC)
    off = (n * CASCADE) % max(1, min(scr.w - w, scr.h - h) or 1)
    return clamp([(scr.w - w) // 2 + off, (scr.h - h) // 2 + off, w, h], scr)


def global_rect(win: dict, screens) -> list[int] | None:
    """El rectángulo de la ventana en el escritorio virtual (para Qt), o None si su pantalla no está."""
    scr = _screen(screens, win["screen"])
    if scr is None:
        return None
    x, y, w, h = clamp(win["rect"], scr)
    return [scr.x + x, scr.y + y, w, h]


def locate(screens, gx: int, gy: int, gw: int, gh: int, fallback: str) -> tuple[str, list[int]]:
    """De un rectángulo del escritorio a (pantalla, rect local): la pantalla que tiene su centro (o `fallback`)."""
    cx, cy = gx + gw // 2, gy + gh // 2
    scr = next((s for s in screens if s.x <= cx < s.x + s.w and s.y <= cy < s.y + s.h), None) \
        or _screen(screens, fallback) or (screens[0] if screens else None)
    if scr is None:
        return fallback, [gx, gy, gw, gh]
    return scr.id, clamp([gx - scr.x, gy - scr.y, gw, gh], scr)


# ------------------------------------------------------------------ operaciones
def open_window(state: dict, env: str, screens, primary: str, screen: str | None = None) -> tuple[dict, dict]:
    """Una ventana nueva con `env` (si ya tiene una, esa: las vistas son únicas). `screen` = en qué pantalla;
    si no, `default_screen`. → (estado, ventana)."""
    st = copy.deepcopy(state)
    w = find(st, env)
    if w is not None:
        return st, w
    scr = _screen(screens, screen) if screen else None
    scr = scr or default_screen(st, screens, primary)
    w = {"id": f"w{st['next']}", "env": env, "screen": scr.id, "rect": default_rect(st, scr), "max": False,
         "home": None}
    st["next"] += 1
    st["windows"].append(w)
    return st, copy.deepcopy(w)


def close_window(state: dict, wid: str) -> dict:
    st = copy.deepcopy(state)
    st["windows"] = [w for w in st["windows"] if w["id"] != wid]
    return st


def set_geometry(state: dict, wid: str, screen: str, rect, maximized: bool = False) -> dict:
    """Lo que el usuario hizo con la ventana (moverla, cambiar su tamaño, llevarla a otro monitor): su sitio
    nuevo (ya no hay sitio al que volver)."""
    st = copy.deepcopy(state)
    w = get(st, wid)
    if w is not None:
        w.update(screen=screen, rect=[int(v) for v in rect], max=bool(maximized), home=None)
    return st


def move_to_screen(state: dict, wid: str, screens, screen: str) -> dict:
    """Lleva la ventana a otra pantalla con el mismo tamaño relativo, centrada."""
    st = copy.deepcopy(state)
    w, scr = get(st, wid), _screen(screens, screen)
    if w is None or scr is None:
        return st
    old = _screen(screens, w["screen"])
    fw = w["rect"][2] / old.w if old else DEFAULT_FRAC
    fh = w["rect"][3] / old.h if old else DEFAULT_FRAC
    ww, hh = int(scr.w * fw), int(scr.h * fh)
    w.update(screen=scr.id, rect=clamp([(scr.w - ww) // 2, (scr.h - hh) // 2, ww, hh], scr), home=None)
    return st


def next_screen(screens, current: str) -> str | None:
    """La pantalla siguiente (de izquierda a derecha, y vuelta a empezar), para Ctrl+Mayús+→."""
    order = sorted(screens, key=lambda s: (s.x, s.y))
    if len(order) < 2:
        return None
    ids = [s.id for s in order]
    i = ids.index(current) if current in ids else -1
    return ids[(i + 1) % len(ids)]


def reconcile(state: dict, screens, primary: str) -> tuple[dict, list[str], list[str]]:
    """Las pantallas cambiaron. Las ventanas de una pantalla que ya no está pasan a la principal (nada se cierra) y
    recuerdan su sitio; las que recordaban una pantalla que ha vuelto, vuelven. → (estado, movidas, devueltas)."""
    st = copy.deepcopy(state)
    moved, back = [], []
    prim = _screen(screens, primary) or (screens[0] if screens else None)
    for w in st["windows"]:
        home = w.get("home")
        if home and _screen(screens, home.get("screen")) is not None:
            scr = _screen(screens, home["screen"])
            w.update(screen=scr.id, rect=clamp(home.get("rect"), scr), max=bool(home.get("max")), home=None)
            back.append(w["id"])
            continue
        if _screen(screens, w["screen"]) is None and prim is not None:
            if not home:
                w["home"] = {"screen": w["screen"], "rect": list(w["rect"]), "max": bool(w.get("max"))}
            w["screen"] = prim.id
            w["rect"] = clamp(w["rect"], prim)
            w["max"] = False
            moved.append(w["id"])
    return st, moved, back


def apply_saved(state: dict, saved: dict | None, screens) -> dict:
    """Al llegar a una combinación de monitores ya conocida: cada ventana abierta toma el sitio que tenía su módulo
    en esa combinación (si su pantalla está)."""
    st = copy.deepcopy(state)
    if not saved:
        return st
    for w in st["windows"]:
        old = find(saved, w["env"])
        scr = _screen(screens, old["screen"]) if old else None
        if scr is not None:
            w.update(screen=scr.id, rect=clamp(old["rect"], scr), max=bool(old.get("max")), home=None)
    return st


# ------------------------------------------------------------------ guardar y leer
def to_dict(state: dict) -> dict:
    return copy.deepcopy(state)


def from_dict(d, allowed=None) -> dict:
    """Lee lo guardado arreglando lo que no valga (nunca falla): sin `env` válido o repetido, fuera."""
    if not isinstance(d, dict):
        return new()
    out, seen = [], set()
    nxt = 1
    for w in d.get("windows") or []:
        if not isinstance(w, dict):
            continue
        env = w.get("env")
        if not isinstance(env, str) or env in seen or (allowed is not None and env not in allowed):
            continue
        rect = w.get("rect")
        if not (isinstance(rect, (list, tuple)) and len(rect) == 4):
            rect = [0, 0, 1280, 800]
        try:
            rect = [int(v) for v in rect]
        except (TypeError, ValueError):
            rect = [0, 0, 1280, 800]
        wid = w.get("id") if isinstance(w.get("id"), str) and w.get("id") else f"w{nxt}"
        home = w.get("home") if isinstance(w.get("home"), dict) else None
        out.append({"id": wid, "env": env, "screen": str(w.get("screen") or ""), "rect": rect,
                    "max": bool(w.get("max")), "home": home})
        seen.add(env)
        try:
            nxt = max(nxt, int(wid[1:]) + 1)
        except ValueError:
            pass
    ids = set()
    for w in out:                                   # ids repetidos: uno nuevo
        if w["id"] in ids:
            w["id"] = f"w{nxt}"
            nxt += 1
        ids.add(w["id"])
    try:
        nxt = max(nxt, int(d.get("next", 1)))
    except (TypeError, ValueError):
        pass
    return {"windows": out, "next": nxt}


def remember(layouts: dict, key: str, state: dict) -> dict:
    """Guarda el estado para esa combinación de monitores (dict {combo: estado})."""
    out = copy.deepcopy(layouts) if isinstance(layouts, dict) else {}
    out[key] = to_dict(state)
    return out


def recall(layouts: dict, key: str, allowed=None) -> dict:
    return from_dict((layouts or {}).get(key) if isinstance(layouts, dict) else None, allowed)
