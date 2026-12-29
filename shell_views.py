"""Vistas del Shell: Una, Dividida y Cuatro (sin Qt). Solo el **modelo**; la ventana la hace la sesión de diseño.

Estado (un dict, se guarda tal cual en QSettings con `to_dict`/`from_dict`):

    {"mode": "one" | "split" | "quad",
     "panes": [{"env": "vector", "doc": "C:/…/logo.pfvector" | None, "ws": "ws:tattoo" | None, "readonly": False}, …],
     "active": 0,
     "ratios": [0.5] (dividida: ancho del primero) | [0.5, 0.5] (cuatro: columna y fila)}

Reglas:
- Cada modo tiene sus paneles (`COUNT`): Una = 1, Dividida = 2, Cuatro = 4. Al cambiar de modo se conservan los
  paneles: al crecer se añaden vacíos (el entorno del activo, sin documento); al encoger se queda el activo y los
  que le siguen (de Cuatro a Una queda el activo).
- Un panel muestra un entorno (`env`, de `derechos.APP_ENVIRONMENTS`) o un workspace (`ws`, «ws:<id>»), con o sin
  documento. Abrir pasa por la misma puerta que el Shell (`workspaces.gate.target_access`) si se da `ent`.
- Destinos especiales (`SPECIAL`: «library»): una pantalla del Shell en un panel. No pasan por la licencia (lo que
  se abre desde ella sí, por `Shell.open_in`), nunca llevan documento ni cuentan como editables, están en un solo
  panel (abrirla en otro la mueve) y lo que se abre desde ella va a otro panel (`target_from`).
- Un mismo documento no puede estar en dos paneles **editables**: el segundo se abre de solo lectura o se rechaza
  (`ViewError`). `from_dict` arregla lo que llegue mal (entornos que ya no existen, duplicados) sin fallar.

Todas las funciones devuelven un estado nuevo; nunca cambian el que reciben.
"""
from __future__ import annotations

import copy
import os

import derechos as D

MODES = ("one", "split", "quad")
COUNT = {"one": 1, "split": 2, "quad": 4}
MODE_NAMES = {"one": "Una", "split": "Dividida", "quad": "Cuatro"}
RATIO_MIN, RATIO_MAX = 0.15, 0.85
DEFAULT_ENV = "events"
SPECIAL = frozenset({"library"})


class ViewError(ValueError):
    """No se puede: el mensaje se enseña tal cual."""


# ------------------------------------------------------------------ piezas
def _norm_doc(doc) -> str | None:
    if not doc or not isinstance(doc, str):
        return None
    return os.path.normcase(os.path.normpath(doc))


def pane(env: str = DEFAULT_ENV, doc: str | None = None, ws: str | None = None, readonly: bool = False) -> dict:
    if env in SPECIAL:                      # una pantalla: sin documento, nunca editable ni de solo lectura
        return {"env": env, "doc": None, "ws": None, "readonly": False}
    return {"env": env, "doc": doc or None, "ws": ws or None, "readonly": bool(readonly)}


def _ratios(mode: str, ratios=None) -> list[float]:
    n = {"one": 0, "split": 1, "quad": 2}[mode]
    out = []
    for i in range(n):
        try:
            v = float((ratios or [])[i])
        except (TypeError, ValueError, IndexError):
            v = 0.5
        if v != v:   # NaN
            v = 0.5
        out.append(max(RATIO_MIN, min(RATIO_MAX, v)))
    return out


def new(env: str = DEFAULT_ENV, ws: str | None = None) -> dict:
    return {"mode": "one", "panes": [pane(env, ws=ws)], "active": 0, "ratios": []}


def target_of(p: dict) -> str:
    """Lo que recibe `Shell.switch`: el workspace si lo hay, si no el entorno."""
    return p.get("ws") or p["env"]


def check_target(env: str, ws: str | None = None, ent=None) -> None:
    """¿Existe (y, con `ent`, deja la licencia entrar)? Si no, `ViewError` con el motivo de la puerta."""
    if env in SPECIAL:
        if ws is not None:
            raise ViewError(f"«{env}» no lleva espacio.")
        return                              # sin puerta: lo que se abre desde ahí pasa por la del Shell
    import video_shell as VS
    if ws is None and VS.has(env):          # VIDEO, con su interruptor: la licencia aún no lo conoce
        return
    if env not in D.APP_ENVIRONMENTS:
        raise ViewError(f"No existe el entorno «{env}».")
    if ws is not None:
        if not isinstance(ws, str) or not ws.startswith("ws:"):
            raise ViewError(f"Espacio no válido: {ws!r}")
        from workspaces import registry as R
        if R.get(ws) is None:
            raise ViewError(f"No existe el espacio «{ws[3:]}».")
    if ent is not None:
        from workspaces import gate as G
        acc = G.target_access(ws or env, ent)
        if not acc.ok:
            raise ViewError(acc.message)


def editable_elsewhere(state: dict, doc: str | None, but: int | None = None) -> int | None:
    """Índice del panel que ya tiene `doc` editable (sin contar `but`), o None."""
    d = _norm_doc(doc)
    if d is None:
        return None
    for i, p in enumerate(state["panes"]):
        if i != but and p.get("env") not in SPECIAL and not p.get("readonly") and _norm_doc(p.get("doc")) == d:
            return i
    return None


# ------------------------------------------------------------------ operaciones
def open_in(state: dict, index: int | None, env: str, doc: str | None = None, ws: str | None = None,
            ent=None, readonly: bool = False, allow_readonly: bool = True) -> dict:
    """Abre un módulo (y un documento) en el panel `index` (None = el activo), que pasa a ser el activo.

    Si el documento ya está editable en otro panel: con `allow_readonly` se abre aquí de solo lectura; si no,
    `ViewError`."""
    st = copy.deepcopy(state)
    i = st["active"] if index is None else index
    if not 0 <= i < len(st["panes"]):
        raise ViewError(f"No hay panel {i + 1} en la vista {MODE_NAMES[st['mode']]}.")
    check_target(env, ws, ent)
    if env in SPECIAL:                      # en un solo panel: si ya estaba en otro, se mueve (lo de aquí pasa allí)
        j = next((k for k, p in enumerate(st["panes"]) if k != i and p.get("env") == env), None)
        if j is not None:
            st["panes"][j] = st["panes"][i]
        st["panes"][i] = pane(env)
        st["active"] = i
        return st
    other = editable_elsewhere(st, doc, but=i)
    if other is not None and not readonly:
        if not allow_readonly:
            raise ViewError(f"Ese documento ya se está editando en el panel {other + 1}.")
        readonly = True
    st["panes"][i] = pane(env, doc, ws, readonly)
    st["active"] = i
    return st


def set_mode(state: dict, mode: str) -> dict:
    if mode not in MODES:
        raise ViewError(f"Vista desconocida: {mode!r}")
    st = copy.deepcopy(state)
    n = COUNT[mode]
    panes, a = st["panes"], st["active"]
    if n < len(panes):
        order = [(a + k) % len(panes) for k in range(n)]   # el activo y los que le siguen
        keep = [panes[i] for i in order]
        for i, p in enumerate(keep):   # el que era de solo lectura por otro que ya no se ve, vuelve a editable
            if p.get("readonly") and p.get("doc") and not any(
                    not q.get("readonly") and _norm_doc(q.get("doc")) == _norm_doc(p["doc"])
                    for j, q in enumerate(keep) if j != i):
                p["readonly"] = False
        st["panes"] = keep
        st["active"] = 0
    else:
        base = panes[a] if panes else pane()
        if base["env"] in SPECIAL:          # una pantalla especial no se repite: los nuevos, el de siempre
            base = pane(DEFAULT_ENV)
        while len(st["panes"]) < n:
            st["panes"].append(pane(base["env"], ws=base.get("ws")))
    st["mode"] = mode
    st["ratios"] = _ratios(mode, st.get("ratios"))
    return _fix_editable(st)


def swap(state: dict, i: int, j: int) -> dict:
    """Intercambia dos paneles; el activo sigue a su panel."""
    st = copy.deepcopy(state)
    n = len(st["panes"])
    if not (0 <= i < n and 0 <= j < n):
        raise ViewError("Panel fuera de la vista.")
    st["panes"][i], st["panes"][j] = st["panes"][j], st["panes"][i]
    if st["active"] == i:
        st["active"] = j
    elif st["active"] == j:
        st["active"] = i
    return st


def set_active(state: dict, i: int) -> dict:
    if not 0 <= i < len(state["panes"]):
        raise ViewError("Panel fuera de la vista.")
    st = copy.deepcopy(state)
    st["active"] = i
    return st


def set_ratios(state: dict, ratios) -> dict:
    st = copy.deepcopy(state)
    st["ratios"] = _ratios(st["mode"], ratios)
    return st


def make_editable(state: dict, i: int) -> dict:
    """Pasa el panel `i` a editable; el otro que tuviera el mismo documento editable queda de solo lectura."""
    st = copy.deepcopy(state)
    other = editable_elsewhere(st, st["panes"][i].get("doc"), but=i)
    if other is not None:
        st["panes"][other]["readonly"] = True
    st["panes"][i]["readonly"] = False
    return st


def close_doc(state: dict, i: int) -> dict:
    st = copy.deepcopy(state)
    st["panes"][i]["doc"] = None
    st["panes"][i]["readonly"] = False
    return st


def _fix_editable(st: dict) -> dict:
    seen = set()
    for i in [st["active"]] + [k for k in range(len(st["panes"])) if k != st["active"]]:
        p = st["panes"][i]
        d = _norm_doc(p.get("doc"))
        if d is None or p.get("readonly") or p.get("env") in SPECIAL:
            continue
        if d in seen:
            p["readonly"] = True
        seen.add(d)
    return st


def target_from(state: dict, src: int, last: int | None = None) -> tuple[dict, int]:
    """Dónde se abre lo que se pide desde el panel especial `src` (LIBRARY nunca se sustituye a sí misma):
    `last` (el último enfocado) si es otro y no especial; si no, el primero que no es especial; si solo está ella
    (Una), la vista pasa a Dividida con ella a la izquierda y el destino a la derecha. → (estado, índice)."""
    st = copy.deepcopy(state)
    n = len(st["panes"])
    if last is not None and 0 <= last < n and last != src and st["panes"][last]["env"] not in SPECIAL:
        return st, last
    for i, p in enumerate(st["panes"]):
        if i != src and p["env"] not in SPECIAL:
            return st, i
    if st["mode"] == "one":
        st = set_mode(st, "split")      # ella a la izquierda y el destino al otro lado
        return st, 1
    i = next(k for k in range(n) if k != src)          # Cuatro, todo especial: imposible hoy, pero sin fallar
    return st, i


def _dedupe_special(st: dict) -> dict:
    seen = set()
    for i, p in enumerate(st["panes"]):
        if p["env"] in SPECIAL:
            if p["env"] in seen:
                st["panes"][i] = pane(DEFAULT_ENV)
            seen.add(p["env"])
    return st


def visible(state: dict) -> list[tuple[int, dict]]:
    """(índice, panel) de lo que se ve, en orden de pantalla."""
    return list(enumerate(state["panes"]))


# ------------------------------------------------------------------ guardar y leer
def to_dict(state: dict) -> dict:
    return copy.deepcopy(state)


def from_dict(d, ent=None) -> dict:
    """Lee lo guardado arreglando lo que no valga (nunca falla): un entorno que ya no existe o que la licencia no
    deja → el primero que sí; un workspace que no existe → sin workspace; dos editables con el mismo documento → el
    segundo de solo lectura."""
    if not isinstance(d, dict):
        return new()
    mode = d.get("mode") if d.get("mode") in MODES else "one"
    panes = []
    for p in (d.get("panes") or [])[:COUNT[mode]]:
        if not isinstance(p, dict):
            continue
        env, ws = p.get("env"), p.get("ws")
        try:
            check_target(env if isinstance(env, str) else "", ws if isinstance(ws, str) else None, ent)
        except ViewError:
            try:
                check_target(env if isinstance(env, str) else "", None, ent)
                ws = None
            except ViewError:
                env, ws = _fallback_env(ent), None
        doc = p.get("doc") if isinstance(p.get("doc"), str) else None
        panes.append(pane(env, doc, ws, bool(p.get("readonly"))))
    st = {"mode": mode, "panes": panes or [pane(_fallback_env(ent))], "active": 0, "ratios": []}
    try:
        a = int(d.get("active", 0))
    except (TypeError, ValueError):
        a = 0
    st["active"] = a if 0 <= a < len(st["panes"]) else 0
    st["ratios"] = _ratios(mode, d.get("ratios"))
    if len(st["panes"]) != COUNT[mode]:
        st["mode"] = "one" if len(st["panes"]) == 1 else ("split" if len(st["panes"]) < 4 else "quad")
        if len(st["panes"]) == 3:
            st["panes"] = st["panes"][:2]
            st["active"] = min(st["active"], 1)
        st["ratios"] = _ratios(st["mode"], d.get("ratios"))
    return _fix_editable(_dedupe_special(st))


def _fallback_env(ent) -> str:
    if ent is None:
        return DEFAULT_ENV
    from workspaces import gate as G
    return G.first_allowed(D.ENVIRONMENTS, ent, prefer=DEFAULT_ENV) or DEFAULT_ENV
