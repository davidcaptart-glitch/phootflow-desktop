"""Versiones dentro del mismo diseño de GRAPHICS (D-433, lámina «VersionesPlantillas»): otra medida del mismo cartel
sin hacer otro archivo. Sin Qt.

El diseño de siempre es la versión principal: su contenido (textos, fotos, colores, efectos, capas) es **común**. Cada
versión guarda solo lo suyo:

    d["versions"] = [{"id", "name", "w", "h",
                      "place": {id_elemento: {x, y, w, h, rot, size, …, hidden}},   # sitio y tamaño propios
                      "own":   {id_elemento: {"text", "runs"}},                     # «Solo en esta» (texto propio)
                      "seen":  [ids que la versión ya tenía colocados],
                      "created", "updated"}]
    d["version_added"] = {id_elemento: fecha}   # cuándo entró algo en el diseño (para decir «lo añadiste a las…»)

Un diseño sin `versions` se abre y se guarda igual que antes. Una versión antigua de PhootFlow no conoce la clave:
la carga y la guarda tal cual (`G.load`/`G.save` no la tocan) y abre la principal. Si allí se añade o se borra
algo, aquí la versión lo nota (`status`): lo nuevo «se ha quedado atrás» y lo borrado se olvida (`clean`).

Una versión se queda atrás cuando el diseño tiene algo que ella aún no ha colocado (el patrocinador añadido
después). «Ponerla al día» (`update`) coloca solo eso y no mueve nada de lo que ya estaba.
"""
from __future__ import annotations

import copy
import time

# lo que es sitio y tamaño (de cada versión); todo lo demás es contenido (de todas)
GEO_KEYS = ("x", "y", "w", "h", "rot", "size", "size_max", "fit_h", "stroke_w", "radius", "outline_w", "crop",
            "hidden")
OWN_KEYS = ("text", "runs")             # lo que puede ser «Solo en esta»
MAIN = None                             # id de la versión principal (el diseño de siempre)


def _now() -> float:
    return round(time.time(), 1)


def _elements(d: dict) -> list:
    """Todos los elementos de todas las páginas (la página activa es la de `d["elements"]`)."""
    pages = d.get("pages") or []
    if not pages:
        return list(d.get("elements") or [])
    cur = d.get("page", 0)
    out = []
    for i, pg in enumerate(pages):
        out.extend((d.get("elements") or []) if (i == cur and "elements" in d) else (pg.get("elements") or []))
    return out


def _by_id(d: dict) -> dict:
    return {e["id"]: e for e in _elements(d) if e.get("id")}


def label(e: dict) -> str:
    """Cómo se llama un elemento para una persona («el patrocinador», «el título»…)."""
    if e.get("name"):
        return e["name"]
    if e.get("type") == "text" and (e.get("text") or "").strip():
        t = " ".join(e["text"].split())
        return f"«{t[:24]}…»" if len(t) > 25 else f"«{t}»"
    return {"image": "una foto", "shape": "una forma", "vector": "un gráfico", "qr": "el QR"}.get(e.get("type"),
                                                                                                 "un elemento")


def geometry(e: dict) -> dict:
    return {k: copy.deepcopy(e[k]) for k in GEO_KEYS if k in e}


# ------------------------------------------------------------------ lista

def versions(d: dict) -> list:
    if not isinstance(d.get("versions"), list):
        d["versions"] = []
    return d["versions"]


def get(d: dict, vid) -> dict | None:
    return next((v for v in d.get("versions") or [] if v.get("id") == vid), None)


def _new_id(d: dict) -> str:
    import graphics_engine as G
    used = {v.get("id") for v in d.get("versions") or []}
    while True:
        i = G.new_id()
        if i not in used:
            return i


def note_added(d: dict, ids=None, when: float | None = None) -> None:
    """Apunta cuándo entró algo nuevo en el diseño (lo llama la ventana al añadir; sin versiones no hace falta)."""
    if not d.get("versions"):
        return
    known = d.setdefault("version_added", {})
    for i in ids if ids is not None else _by_id(d):
        known.setdefault(i, when or _now())


def default_placer(d: dict, w: float, h: float) -> dict:
    """Colocación de partida en otra medida: «Cambiar tamaño mágico» (`G.reflow`) sobre una copia. Devuelve
    {id: geometría}. La pieza 2 (recolocar por formato) lo sustituye."""
    import graphics_engine as G
    c = copy.deepcopy(d)
    c.pop("versions", None)
    G.reflow(c, w, h)
    return {e["id"]: geometry(e) for e in _elements(c) if e.get("id")}


def add(d: dict, name: str, w: float, h: float, placer=None) -> dict:
    """Versión nueva de otra medida, colocada con `placer(d, w, h)` → {id: geometría}."""
    places = (placer or default_placer)(d, float(w), float(h))
    ids = list(_by_id(d))
    v = {"id": _new_id(d), "name": name, "w": round(float(w), 2), "h": round(float(h), 2),
         "place": {i: dict(places.get(i) or {}) for i in ids if i in places},
         "own": {}, "seen": [i for i in ids if i in places], "created": _now(), "updated": _now()}
    versions(d).append(v)
    note_added(d, ids, when=0.0)                 # lo que ya estaba no cuenta como «añadido después»
    return v


def remove(d: dict, vid) -> bool:
    vs = d.get("versions") or []
    n = len(vs)
    d["versions"] = [v for v in vs if v.get("id") != vid]
    if not d["versions"]:
        d.pop("versions", None)
        d.pop("version_added", None)
    return len(d.get("versions") or []) != n


def rename(d: dict, vid, name: str) -> None:
    v = get(d, vid)
    if v is not None and name.strip():
        v["name"] = name.strip()


def clean(d: dict) -> list[str]:
    """Olvida lo de elementos que ya no existen (borrados en la principal, quizá en otra versión de PhootFlow)."""
    ids = set(_by_id(d))
    gone = set()
    for v in d.get("versions") or []:
        for k in ("place", "own"):
            for i in [i for i in v.get(k) or {} if i not in ids]:
                gone.add(i)
                del v[k][i]
        v["seen"] = [i for i in v.get("seen") or [] if i in ids]
    for i in [i for i in d.get("version_added") or {} if i not in ids]:
        del d["version_added"][i]
    return sorted(gone)


# ------------------------------------------------------------------ ver y editar una versión

def view(d: dict, vid) -> dict:
    """La versión como un diseño entero (para el lienzo, exportar y miniaturas): el contenido común con su sitio,
    tamaño y textos propios. Lo que aún no ha colocado no sale (se queda atrás). `vid` = MAIN → una copia del
    diseño de siempre."""
    import graphics_engine as G
    G.sync_page(d)
    out = copy.deepcopy(_main(d))
    out.pop("versions", None)
    out.pop("version_added", None)
    out.pop("version_active", None)
    if vid is MAIN:
        return out
    v = get(d, vid)
    if v is None:
        raise KeyError(vid)
    out["w"], out["h"] = v["w"], v["h"]
    out["version_of"] = {"id": v["id"], "name": v["name"]}
    place, own = v.get("place") or {}, v.get("own") or {}
    for pg in out["pages"]:
        kept = []
        for e in pg["elements"]:
            i = e.get("id")
            if i not in place:
                continue                          # se queda atrás: no se inventa dónde va
            e.update(copy.deepcopy(place[i]))
            if i in own:
                e.update(copy.deepcopy(own[i]))
            kept.append(e)
        pg["elements"] = kept
    out["elements"] = out["pages"][out.get("page", 0)]["elements"]
    _front_follows(out)
    return out


def _front_follows(d: dict) -> None:
    """La persona delante (graphics_subject) va con su foto en cada versión."""
    import graphics_subject as GSB
    GSB._follow_if_any(d)


def capture(d: dict, vid, edited: dict) -> dict:
    """Lo que se ha cambiado en la vista de una versión vuelve al diseño: el sitio y el tamaño, a esa versión; el
    contenido, a todas (salvo el texto marcado «Solo en esta», que queda en la versión). Lo añadido en la vista
    entra en el diseño común con su sitio aquí y queda pendiente en las demás. Devuelve {"place", "content",
    "own", "added", "removed"} con los ids tocados."""
    import graphics_engine as G
    G.sync_page(d)
    if vid is MAIN:
        raise ValueError("la principal se edita directamente")
    v = get(d, vid)
    if v is None:
        raise KeyError(vid)
    base = _by_id(d)
    mine = {e["id"]: e for e in _elements(edited) if e.get("id")}
    changed = {"place": [], "content": [], "own": [], "added": [], "removed": []}
    for i, e in mine.items():
        if i not in base:                         # nuevo, añadido en esta versión
            page = _page_of(edited, i)
            new = {k: copy.deepcopy(x) for k, x in e.items()}
            _pages(d)[min(page, len(_pages(d)) - 1)]["elements"].append(new)
            v.setdefault("place", {})[i] = geometry(e)
            v.setdefault("seen", []).append(i)
            changed["added"].append(i)
            continue
        geo = geometry(e)
        if geo != (v.get("place") or {}).get(i):
            v.setdefault("place", {})[i] = geo
            changed["place"].append(i)
        b = base[i]
        if i in (v.get("own") or {}):
            o = {k: copy.deepcopy(e.get(k)) for k in OWN_KEYS if k in e}
            if o != v["own"][i]:
                v["own"][i] = o
                changed["own"].append(i)
            skip = set(GEO_KEYS) | set(OWN_KEYS)
        else:
            skip = set(GEO_KEYS)
        diff = {k: copy.deepcopy(x) for k, x in e.items() if k not in skip and b.get(k) != x}
        gone = [k for k in b if k not in skip and k not in e]
        if diff or gone:
            b.update(diff)
            for k in gone:
                del b[k]
            changed["content"].append(i)
    for i in [i for i in (v.get("place") or {}) if i not in mine]:
        v["place"][i] = dict(v["place"][i], hidden=True)      # quitado de esta versión: solo deja de verse aquí
        changed["removed"].append(i)
    if changed["added"]:
        note_added(d, changed["added"])
    v["updated"] = _now()
    _resync(d)
    return changed


def set_own_text(d: dict, vid, el_id: str, on: bool, edited: dict | None = None) -> None:
    """«Solo en esta»: el texto de ese elemento pasa a ser propio de la versión (con lo que tiene ahora) o vuelve a
    ser el de todas (se pierde el propio)."""
    v = get(d, vid)
    if v is None:
        raise KeyError(vid)
    if on:
        src = next((e for e in _elements(edited) if e.get("id") == el_id), None) if edited else None
        src = src or _by_id(d).get(el_id) or {}
        v.setdefault("own", {})[el_id] = {k: copy.deepcopy(src[k]) for k in OWN_KEYS if k in src}
    else:
        (v.get("own") or {}).pop(el_id, None)


def own_texts(d: dict, vid) -> list[str]:
    """Ids con texto propio en esa versión (para marcarlos)."""
    v = get(d, vid)
    return sorted((v or {}).get("own") or {})


def set_shown(d: dict, vid, el_id: str, shown: bool) -> None:
    """«Enseñarlo en esta versión»."""
    v = get(d, vid)
    if v is not None and el_id in (v.get("place") or {}):
        v["place"][el_id]["hidden"] = not shown


# ------------------------------------------------------------------ editar una versión en el propio diseño

def active(d: dict):
    """La versión que se está viendo y editando (MAIN = la principal)."""
    st = d.get("version_active")
    return st.get("id") if isinstance(st, dict) else MAIN


def activate(d: dict, vid) -> None:
    """La ventana edita una versión en el mismo diseño (un solo historial, un solo deshacer): se ponen en los
    elementos el sitio, el tamaño y los textos propios de la versión, la medida pasa a la suya y lo que aún no ha
    colocado se oculta. Lo de la principal queda en `d["version_active"]` hasta `deactivate`."""
    import graphics_engine as G
    if active(d) == vid:
        return
    deactivate(d)
    if vid is MAIN:
        return
    v = get(d, vid)
    if v is None:
        raise KeyError(vid)
    G.sync_page(d)
    place, own = v.get("place") or {}, v.get("own") or {}
    hold = {"id": vid, "w": d["w"], "h": d["h"], "place": {}, "own": {}, "absent": []}
    for e in _elements(d):
        i = e.get("id")
        if not i:
            continue
        hold["place"][i] = geometry(e)
        if i in own:
            hold["own"][i] = {k: copy.deepcopy(e[k]) for k in OWN_KEYS if k in e}
            for k in OWN_KEYS:
                e.pop(k, None)
            e.update(copy.deepcopy(own[i]))
        if i in place:
            e.update(copy.deepcopy(place[i]))
        else:
            hold["absent"].append(i)            # se queda atrás: no se ve hasta ponerla al día
            e["hidden"] = True
    d["w"], d["h"] = v["w"], v["h"]
    d["version_active"] = hold
    _front_follows(d)


def deactivate(d: dict) -> None:
    """Lo editado en la versión activa vuelve a ella y el diseño vuelve a la principal. Lo añadido mientras tanto
    entra en la principal a escala (y las demás versiones lo verán pendiente)."""
    import graphics_engine as G
    hold = d.get("version_active")
    if not isinstance(hold, dict):
        d.pop("version_active", None)
        return
    G.sync_page(d)
    v = get(d, hold.get("id"))
    k = min(hold["w"] / max(1e-6, d["w"]), hold["h"] / max(1e-6, d["h"]))
    added = []
    for e in _elements(d):
        i = e.get("id")
        if not i:
            continue
        absent = i in hold.get("absent", [])
        if v is not None and not absent:
            v.setdefault("place", {})[i] = geometry(e)
            if i not in v.setdefault("seen", []):
                v["seen"].append(i)
            if i in (v.get("own") or {}):
                v["own"][i] = {kk: copy.deepcopy(e[kk]) for kk in OWN_KEYS if kk in e}
        if i in hold["place"]:
            if i in hold.get("own", {}):
                for kk in OWN_KEYS:
                    e.pop(kk, None)
                e.update(copy.deepcopy(hold["own"][i]))
            elif v is not None and i in (v.get("own") or {}) and i not in hold.get("own", {}):
                # «Solo en esta» se marcó mientras se editaba: la principal conserva el texto de antes
                pass
            e.update(copy.deepcopy(hold["place"][i]))
        else:                                    # nuevo mientras se editaba la versión
            for kk in ("x", "y", "w", "h"):
                e[kk] = e[kk] * k
            for kk in ("size", "size_max", "fit_h", "stroke_w", "radius", "outline_w"):
                if isinstance(e.get(kk), (int, float)):
                    e[kk] *= k
            added.append(i)
    d["w"], d["h"] = hold["w"], hold["h"]
    d.pop("version_active", None)
    if v is not None:
        v["updated"] = _now()
    if added:
        note_added(d, added)
    _resync(d)
    _front_follows(d)


def set_own_text_active(d: dict, el_id: str, on: bool) -> None:
    """«Solo en esta» con la versión abierta en el diseño: el texto que se ve pasa a ser solo de ella (la principal
    y las demás conservan el de antes) o vuelve a ser el de todas."""
    hold = d.get("version_active")
    if not isinstance(hold, dict):
        return
    v = get(d, hold["id"])
    e = _by_id(d).get(el_id)
    if v is None or e is None:
        return
    if on:
        v.setdefault("own", {})[el_id] = {k: copy.deepcopy(e[k]) for k in OWN_KEYS if k in e}
        hold.setdefault("own", {}).setdefault(el_id, {k: copy.deepcopy(e[k]) for k in OWN_KEYS if k in e})
    else:
        (v.get("own") or {}).pop(el_id, None)
        back = hold.get("own", {}).pop(el_id, None)
        if back is not None:                     # vuelve el texto de todas
            for k in OWN_KEYS:
                e.pop(k, None)
            e.update(back)


def stored(d: dict) -> dict:
    """Lo que se guarda en el disco: siempre con la principal puesta (una versión antigua de PhootFlow abre la
    principal, no la versión que estuviera abierta)."""
    out = copy.deepcopy(d)
    deactivate(out)
    return out


def _main(d: dict) -> dict:
    return stored(d) if isinstance(d.get("version_active"), dict) else d


# ------------------------------------------------------------------ al día o atrás

def status(d: dict, vid) -> dict:
    """{"state": "ok"|"behind", "text", "missing": [{"id", "label", "when"}]}: qué tiene el diseño que esta versión
    aún no ha colocado, y por qué."""
    d = _main(d)
    v = get(d, vid)
    if v is None:
        raise KeyError(vid)
    base = _by_id(d)
    seen = set(v.get("seen") or []) | set(v.get("place") or {})
    added = d.get("version_added") or {}
    missing = [{"id": i, "label": label(e), "when": added.get(i) or None}
               for i, e in base.items() if i not in seen]
    if not missing:
        return {"state": "ok", "text": "Al día", "missing": []}
    return {"state": "behind", "text": "Se ha quedado atrás", "missing": missing}


def reason(item: dict) -> str:
    """«Falta el patrocinador: lo añadiste al diseño a las 12:08, después de hacer esta versión…»."""
    when = item.get("when")
    hour = time.strftime(" a las %H:%M", time.localtime(when)) if when else ""
    return (f"Falta {item['label']}: lo añadiste al diseño{hour}, después de hacer esta versión. No lo pongo "
            "solo, para no mover lo que ya está colocado en ella.")


def behind(d: dict) -> list[dict]:
    """Las versiones que se han quedado atrás."""
    return [v for v in d.get("versions") or [] if status(d, v["id"])["state"] == "behind"]


def update(d: dict, vid, placer=None) -> list[str]:
    """«Ponerla al día»: coloca solo lo que falta (con `placer`, como al crearla) y no mueve nada más. Devuelve los
    ids colocados."""
    was = active(d)
    deactivate(d)
    v = get(d, vid)
    if v is None:
        raise KeyError(vid)
    st = status(d, vid)
    ids = [m["id"] for m in st["missing"]]
    if not ids:
        if was is not MAIN:
            activate(d, was)
        return []
    places = (placer or default_placer)(d, v["w"], v["h"])
    done = []
    for i in ids:
        if i in places:
            v.setdefault("place", {})[i] = dict(places[i])
            v.setdefault("seen", []).append(i)
            done.append(i)
    v["updated"] = _now()
    if was is not MAIN:
        activate(d, was)
    return done


# ------------------------------------------------------------------ comprobación D-426

def only_geometry(before: dict, after: dict) -> list[dict]:
    """Lo que cambió que no es sitio ni tamaño entre dos vistas del mismo diseño (D-426: recolocar solo puede
    cambiar sitio y tamaño). Lista vacía = bien. Cada aviso: {"id", "label", "keys"} o {"id", "label", "lost":
    True} si desapareció."""
    a, b = _by_id(before), _by_id(after)
    out = []
    for i, e in a.items():
        if i not in b:
            out.append({"id": i, "label": label(e), "lost": True})
            continue
        keys = sorted(k for k in set(e) | set(b[i]) if k not in GEO_KEYS and e.get(k) != b[i].get(k))
        if keys:
            out.append({"id": i, "label": label(e), "keys": keys})
    for i in b:
        if i not in a:
            out.append({"id": i, "label": label(b[i]), "keys": ["añadido"]})
    return out


# ------------------------------------------------------------------ internas

def _pages(d: dict) -> list:
    import graphics_engine as G
    G.ensure_pages(d)
    return d["pages"]


def _page_of(d: dict, el_id: str) -> int:
    for n, pg in enumerate(d.get("pages") or [{"elements": d.get("elements") or []}]):
        if any(e.get("id") == el_id for e in pg.get("elements") or []):
            return n
    return d.get("page", 0)


def _resync(d: dict) -> None:
    d["elements"] = _pages(d)[d.get("page", 0)]["elements"]
