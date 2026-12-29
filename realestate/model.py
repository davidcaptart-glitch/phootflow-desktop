"""Propiedad de REAL ESTATE STUDIO (sin Qt). Diseño: docs/real_estate_studio_arquitectura.md.

Una propiedad guarda **datos y relaciones**, no imágenes: cada foto, vídeo, plano o documento es un archivo en su
sitio (la sesión de Events, una carpeta del cliente…) y aquí solo va su ficha de `flow_assets` (ruta, fecha y
tamaño, para saber si cambió o desapareció). Los originales nunca se tocan: lo que se genera (fusión HDR,
perspectiva corregida, staging…) es un archivo nuevo, en la carpeta de la propiedad, que apunta a sus orígenes
(`derived_from`) y dice qué tipo de cambio lleva (`edit`):

    original    la foto tal cual
    photo       corrección fotográfica (exposición, color, HDR, perspectiva, lente): no cambia lo que hay
    composite   composición: staging virtual, cielo sustituido, objetos quitados o añadidos
    generative  generada o rehecha con IA generativa

`composite` y `generative` llevan siempre su aviso (`disclosure`) al entregarse: una modificación virtual no se
presenta nunca como una característica real del inmueble.

Datos del inmueble (`facts`): solo los que da el cliente o un documento, con su fuente. Nada se deduce de las fotos
(ni superficies, ni habitaciones, ni medidas). Cliente y agencia: nombre o alias y notas; no es un CRM.
"""
from __future__ import annotations

import copy
import os
import re
import time
import uuid

import flow_assets as FA
from workspaces import photo_sessions as PS
from textos import coma

FORMAT = "phootflow-property"
VERSION = 1
EXT = ".pfproperty"

TYPES = {"vivienda": "Vivienda", "piso": "Piso", "casa": "Casa", "chalet": "Chalet",
         "local": "Local comercial", "oficina": "Oficina", "nave": "Nave industrial", "hotel": "Hotel",
         "terreno": "Terreno", "edificio": "Edificio", "promocion": "Promoción inmobiliaria"}

STATUSES = {"captacion": "En captación", "sesion": "Sesión de fotos", "edicion": "En edición",
            "entregado": "Material entregado", "publicado": "Publicado", "reservado": "Reservado",
            "vendido": "Vendido", "alquilado": "Alquilado", "retirado": "Retirado"}

# Estancias para clasificar las fotos (a mano o con la IA de escena, siempre revisable)
ROOMS = {"": "Sin clasificar", "salon": "Salón", "comedor": "Comedor", "cocina": "Cocina",
         "dormitorio": "Dormitorio", "bano": "Baño", "recibidor": "Recibidor", "pasillo": "Pasillo",
         "despacho": "Despacho", "terraza": "Terraza", "balcon": "Balcón", "jardin": "Jardín",
         "piscina": "Piscina", "fachada": "Fachada", "vistas": "Vistas", "garaje": "Garaje",
         "trastero": "Trastero", "comunes": "Zonas comunes", "local": "Zona comercial", "otro": "Otro"}
EXTERIOR = {"terraza", "balcon", "jardin", "piscina", "fachada", "vistas"}

KINDS = {"photo": "Fotografías", "video": "Vídeos", "plan": "Planos", "document": "Documentos"}
DOC_EXT = {".pdf", ".doc", ".docx", ".odt", ".txt", ".md", ".xlsx", ".xls", ".csv"}
PLAN_EXT = {".dxf", ".dwg", ".pfvector", ".svg"}

EDITS = {"original": "Original", "photo": "Corrección fotográfica",
         "composite": "Composición virtual", "generative": "Generada con IA"}
DISCLOSURE = {"composite": "Imagen con modificaciones virtuales: no representa el estado actual del inmueble.",
              "generative": "Imagen generada con IA: no representa el estado actual del inmueble."}
STAGING_DISCLOSURE = "Amueblado virtual: el mobiliario no está incluido."

# Datos del inmueble: clave → (etiqueta, unidad, máximo). Vacío = no se sabe (nunca 0 inventado).
FACTS = {"built_m2": ("Superficie construida", "m²", 1e6), "usable_m2": ("Superficie útil", "m²", 1e6),
         "plot_m2": ("Parcela", "m²", 1e8), "bedrooms": ("Dormitorios", "", 500),
         "bathrooms": ("Baños", "", 500), "floors": ("Plantas", "", 300), "year": ("Año de construcción", "", 2100),
         "price": ("Precio", "€", 1e10), "community": ("Gastos de comunidad", "€/mes", 1e6)}
# Etiqueta energética (certificado de eficiencia): una letra, con su fuente. En España un anuncio de venta o alquiler
# tiene que llevarla: si falta, se avisa y se deja entregar.
ENERGY = ("A", "B", "C", "D", "E", "F", "G")
ENERGY_NOTE = "En España, un anuncio de venta o alquiler tiene que llevarla."
# Qué dirección se enseña en la ficha, el folleto y la entrega (la completa nunca sale si no se elige)
ADDRESS_SHOW = {"zone": "Solo la zona", "street": "La calle", "full": "Completa"}
HISTORY_MAX = 400

# Selección: «yes» va a la entrega, «no» se descarta (el archivo no se mueve ni se borra), «» sin decidir
PICKS = {"": "Sin decidir", "yes": "Elegida", "no": "Descartada"}


def new_id(prefix: str = "p") -> str:
    return prefix + uuid.uuid4().hex[:10]


def new_property(name: str = "Propiedad sin título", ptype: str = "piso") -> dict:
    now = time.time()
    d = normalize({"format": FORMAT, "version": VERSION, "id": new_id("re"), "name": name, "created": now,
                   "modified": now, "type": ptype})
    log(d, "Propiedad creada")
    return d


def _num(v, default=None, lo=None, hi=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:
        return default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _s(v, n: int = 400) -> str:
    return str(v or "")[:n]


def _item(x: dict) -> dict | None:
    if not isinstance(x, dict) or not isinstance(x.get("asset"), str):
        return None
    edit = x.get("edit") if x.get("edit") in EDITS else "original"
    out = {"id": x.get("id") if isinstance(x.get("id"), str) else new_id("i"),
           "asset": x["asset"],
           "kind": x.get("kind") if x.get("kind") in KINDS else "photo",
           "name": _s(x.get("name"), 160),
           "room": x.get("room") if x.get("room") in ROOMS else "",
           "room_auto": bool(x.get("room_auto", False)),   # la puso la IA y nadie la ha confirmado
           "edit": edit,
           "derived_from": [s for s in x.get("derived_from") or [] if isinstance(s, str)],
           "process": dict(x["process"]) if isinstance(x.get("process"), dict) else {},
           "pick": x.get("pick") if x.get("pick") in PICKS else ("yes" if x.get("selected") else ""),
           "qc": dict(x["qc"]) if isinstance(x.get("qc"), dict) else {},   # caché del control de calidad
           "rating": int(_num(x.get("rating"), 0, 0, 5)),
           "notes": _s(x.get("notes"), 2000),
           # marcas de privacidad que pone el usuario al revisar (handover.MARKS); nada las busca solo
           "privacy": [m for m in x.get("privacy") or [] if m in ("document", "house_number")],
           "added": _num(x.get("added"), time.time())}
    out["selected"] = out["pick"] == "yes"      # compatibilidad con propiedades guardadas antes
    return out


def normalize(doc: dict) -> dict:
    """Completa y sanea una propiedad leída de disco (o recién creada). No inventa datos ni borra fichas."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es una propiedad de REAL ESTATE STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Esta propiedad es de una versión más nueva de PhootFlow. Actualiza para abrirla.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = d["id"] if isinstance(d.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", d["id"]) \
        else new_id("re")
    d["name"] = _s(d.get("name") or "Propiedad sin título", 120)
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["type"] = d.get("type") if d.get("type") in TYPES else "piso"
    d["status"] = d.get("status") if d.get("status") in STATUSES else "captacion"
    d["address"] = _s(d.get("address"), 300)
    f = d.get("facts") if isinstance(d.get("facts"), dict) else {}
    facts = {}
    for k, (_, _, hi) in FACTS.items():
        v = _num(f.get(k), None, 0, hi)
        if v is not None:
            facts[k] = int(v) if k in ("bedrooms", "bathrooms", "floors", "year") else round(v, 2)
    d["facts"] = facts
    d["facts_source"] = _s(d.get("facts_source"), 300)
    fs = d.get("fact_src") if isinstance(d.get("fact_src"), dict) else {}      # fuente de cada dato
    d["fact_src"] = {k: {"src": _s(v.get("src"), 120), "t": _num(v.get("t"), None)}
                     for k, v in fs.items() if (k in FACTS or k == "energy") and isinstance(v, dict)}
    e = d.get("energy") if isinstance(d.get("energy"), dict) else {}
    d["energy"] = {"letter": e.get("letter") if e.get("letter") in ENERGY else "",
                   "consumption": _num(e.get("consumption"), None, 0, 1e5)}
    d["zone"] = _s(d.get("zone"), 120)
    d["description"] = _s(d.get("description"), 3000)     # el texto de «Por dentro»: lo escribe el usuario
    d["address_show"] = d.get("address_show") if d.get("address_show") in ADDRESS_SHOW else "zone"
    d["features"] = [_s(x, 120) for x in d.get("features") or [] if str(x or "").strip()][:100]
    c = d.get("client") if isinstance(d.get("client"), dict) else {}
    d["client"] = {"name": _s(c.get("name"), 120), "agency": _s(c.get("agency"), 120),
                   "notes": _s(c.get("notes"), 4000)}
    d["assets"] = {k: v for k, v in (d.get("assets") or {}).items()
                   if isinstance(k, str) and isinstance(v, dict) and v.get("path")} \
        if isinstance(d.get("assets"), dict) else {}
    items, seen = [], set()
    for x in d.get("items") or []:
        x = _item(x)
        if x and x["asset"] in d["assets"] and x["id"] not in seen:
            seen.add(x["id"])
            items.append(x)
    ids = {x["id"] for x in items}
    for x in items:
        x["derived_from"] = [s for s in x["derived_from"] if s in ids and s != x["id"]]
    d["items"] = items
    d["sessions"] = [x for x in (PS.clean(s) for s in d.get("sessions") or []) if x]   # sesiones de Events
    for k in ("galleries", "deliveries"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    from realestate import plans as PL                 # planos (F5): saneados aquí también
    d["plans"] = PL.clean(d.get("plans"))
    d["history"] = [h for h in d.get("history") or [] if isinstance(h, dict) and "t" in h][-HISTORY_MAX:]
    d["notes"] = _s(d.get("notes"), 8000)
    return d


def log(doc: dict, text: str) -> None:
    """Historial de la propiedad (qué se hizo y cuándo), con límite."""
    doc["history"].append({"t": time.time(), "text": _s(text, 300)})
    del doc["history"][:-HISTORY_MAX]


# ------------------------------------------------------------------ archivos de la propiedad
def kind_for(path: str) -> str | None:
    ext = os.path.splitext(path)[1].lower()
    if ext in PLAN_EXT:
        return "plan"
    if ext in DOC_EXT:
        return "document"
    k = FA.kind_for(path)
    if k in ("photo", "image"):
        return "photo"
    if k == "video":
        return "video"
    return None


def item(doc: dict, iid: str) -> dict | None:
    return next((x for x in doc["items"] if x["id"] == iid), None)


def item_by_path(doc: dict, path: str) -> dict | None:
    aid = FA.asset_id(path)
    return next((x for x in doc["items"] if x["asset"] == aid), None)


def item_path(doc: dict, x: dict) -> str:
    return doc["assets"][x["asset"]]["path"]


def items(doc: dict, kind: str | None = None, room: str | None = None) -> list[dict]:
    return [x for x in doc["items"] if (kind is None or x["kind"] == kind) and (room is None or x["room"] == room)]


def add_file(doc: dict, path: str, kind: str | None = None, module: str = "file", edit: str = "original",
             derived_from: list | None = None, process: dict | None = None, name: str = "",
             room: str = "") -> dict:
    """Añade un archivo por referencia (no se copia ni se toca). Si ya estaba, devuelve su ficha."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    kind = kind or kind_for(path)
    if kind not in KINDS:
        raise ValueError(f"No se reconoce el tipo de archivo: {os.path.basename(path)}")
    old = item_by_path(doc, path)
    if old is not None:
        return old
    FA.place(doc, FA.asset_record(path, module=module, kind="photo" if kind == "photo" else None))
    x = _item({"asset": FA.asset_id(path), "kind": kind, "edit": edit, "room": room,
               "name": name or os.path.splitext(os.path.basename(path))[0],
               "derived_from": list(derived_from or []), "process": process or {}})
    doc["items"].append(x)
    return x


def add_files(doc: dict, paths, module: str = "file") -> tuple[list[dict], list[str]]:
    """Varios a la vez: (fichas añadidas, avisos de los que no se pudieron añadir)."""
    added, warns = [], []
    before = {x["id"] for x in doc["items"]}
    for p in paths:
        try:
            x = add_file(doc, p, module=module)
        except ValueError as e:
            warns.append(str(e))
            continue
        if x["id"] not in before:
            before.add(x["id"])
            added.append(x)
    if added:
        log(doc, f"Añadidos {count(len(added), 'archivo', 'archivos')}")
    return added, warns


def add_derived(doc: dict, path: str, sources: list[str], edit: str, process: dict, name: str = "") -> dict:
    """Resultado de un proceso (HDR, perspectiva, staging…) hecho a partir de `sources` (ids de fichas)."""
    if edit not in EDITS or edit == "original":
        raise ValueError("Un resultado tiene que decir qué tipo de cambio lleva.")
    src = [item(doc, s) for s in sources]
    if any(s is None for s in src):
        raise KeyError("origen desconocido")
    room = next((s["room"] for s in src if s["room"]), "")
    # la composición o la IA contagian: lo hecho a partir de una foto con staging sigue siendo una composición
    rank = list(EDITS)
    edit = max([edit] + [s["edit"] for s in src], key=rank.index)
    x = add_file(doc, path, kind="photo", module="realestate", edit=edit, derived_from=list(sources),
                 process=process, name=name, room=room)
    log(doc, f"{EDITS[edit]}: {x['name']} ({process.get('op', 'proceso')})")
    return x


def set_item(doc: dict, iid: str, **fields) -> dict:
    x = item(doc, iid)
    if x is None:
        raise KeyError(iid)
    fixed = {k: x[k] for k in ("id", "asset", "added", "derived_from", "process")}
    if "selected" in fields and "pick" not in fields:
        fields["pick"] = "yes" if fields.pop("selected") else ""
    if "edit" in fields and x["derived_from"] and fields["edit"] == "original":
        fields.pop("edit")     # un resultado nunca pasa por original
    new = _item(dict(x, **fields))
    new.update(fixed)
    x.clear()
    x.update(new)
    return x


def remove_item(doc: dict, iid: str) -> bool:
    """Quita la ficha (el archivo sigue en su sitio). Lo que salió de ella conserva el resto de orígenes."""
    x = item(doc, iid)
    if x is None:
        return False
    doc["items"].remove(x)
    for y in doc["items"]:
        if iid in y["derived_from"]:
            y["derived_from"].remove(iid)
            y["process"].setdefault("lost_sources", []).append(x["name"])
    if not any(y["asset"] == x["asset"] for y in doc["items"]):
        doc["assets"].pop(x["asset"], None)
    log(doc, f"Quitado de la propiedad: {x['name']}")
    return True


def links(doc: dict) -> dict:
    """{id de ficha: «ok» | «modified» | «missing»}."""
    return {x["id"]: FA.link_status(doc["assets"][x["asset"]]) for x in doc["items"]}


def relink(doc: dict, iid: str, new_path: str) -> None:
    if not os.path.isfile(new_path):
        raise ValueError(f"No existe el archivo: {new_path}")
    aid = item(doc, iid)["asset"]
    doc["assets"][aid]["path"] = os.path.abspath(new_path)
    FA.update_link(doc, aid)


def moved_root(old_path: str, new_path: str) -> tuple[str, str] | None:
    """(carpeta de antes, carpeta de ahora) de un archivo movido: lo que cambia de su ruta, quitando lo que sigue
    igual por el final (el nombre y las carpetas de dentro). None si es otro nombre de archivo."""
    a = os.path.normpath(os.path.abspath(old_path)).split(os.sep)
    b = os.path.normpath(os.path.abspath(new_path)).split(os.sep)
    if os.path.normcase(a[-1]) != os.path.normcase(b[-1]):
        return None
    n = 0
    while n < min(len(a), len(b)) - 1 and os.path.normcase(a[-1 - n]) == os.path.normcase(b[-1 - n]):
        n += 1
    old, new = os.sep.join(a[:len(a) - n]), os.sep.join(b[:len(b) - n])
    if not old or not new or os.path.normcase(old) == os.path.normcase(new):
        return None
    return old, new


def relink_moved(doc: dict, iid: str, new_path: str) -> tuple[int, str, str]:
    """Volver a enlazar una ficha cuya carpeta se movió: esa y las demás que faltan y están en la carpeta nueva con
    el mismo nombre, el mismo sitio dentro y el mismo tamaño (nunca otra foto). También las sesiones enlazadas y lo
    apuntado de las entregas. Devuelve (cuántas más, carpeta de antes, carpeta de ahora); sin carpeta movida, 0."""
    x = item(doc, iid)
    before = item_path(doc, x)
    relink(doc, iid, new_path)
    roots = moved_root(before, new_path)
    if roots is None:
        return 0, "", ""
    old, new = roots
    n = 0
    for y in doc["items"]:
        rec = doc["assets"].get(y["asset"])
        if y["id"] == iid or not rec or FA.link_status(rec) != "missing":
            continue
        q = PS.rebase(rec["path"], old, new)
        if q != rec["path"] and os.path.isfile(q) and (not rec.get("size") or os.path.getsize(q) == rec["size"]):
            rec["path"] = os.path.abspath(q)          # misma foto: se conserva su fecha y su tamaño apuntados
            n += 1
    for se in doc["sessions"]:
        q = PS.rebase(se["folder"], old, new)
        if q != se["folder"] and os.path.isdir(q):
            se["folder"] = os.path.normpath(q)
            if se.get("out"):
                se["out"] = os.path.normpath(PS.rebase(se["out"], old, new))
    for e in doc.get("deliveries") or []:
        for f in e.get("files") or []:
            if f.get("source"):
                f["source"] = PS.rebase(f["source"], old, new)
    log(doc, f"Carpeta movida: {count(n + 1, 'archivo', 'archivos')} enlazados en «{new}»")
    return n, old, new


def accept_change(doc: dict, iid: str) -> None:
    FA.update_link(doc, item(doc, iid)["asset"])


def originals(doc: dict, iid: str) -> list[dict]:
    """Las fotos originales de las que sale una ficha (recorriendo toda la cadena)."""
    out, todo, seen = [], [iid], set()
    while todo:
        x = item(doc, todo.pop())
        if x is None or x["id"] in seen:
            continue
        seen.add(x["id"])
        if not x["derived_from"]:
            out.append(x)
        todo.extend(x["derived_from"])
    return out


def disclosure(x: dict) -> str:
    """Aviso que acompaña a la imagen al entregarla («» si es una foto real o solo corregida)."""
    if x["edit"] == "composite" and x["process"].get("op") == "staging":
        return STAGING_DISCLOSURE
    return DISCLOSURE.get(x["edit"], "")


# ------------------------------------------------------------------ datos verificados
def set_fact(doc: dict, key: str, value, source: str | None = None) -> None:
    """Pone un dato. `source` = de dónde sale ese dato («Nota simple», «Cliente»…); sin ella vale la general."""
    if key not in FACTS:
        raise KeyError(key)
    v = _num(value, None, 0, FACTS[key][2])
    if v is None or value in ("", None):
        doc["facts"].pop(key, None)
        doc["fact_src"].pop(key, None)
    else:
        doc["facts"][key] = int(v) if key in ("bedrooms", "bathrooms", "floors", "year") else round(v, 2)
        if source is not None:
            doc["fact_src"][key] = {"src": _s(source.strip(), 120), "t": time.time()}


def fact_source(doc: dict, key: str) -> str:
    """De dónde sale un dato: la suya o, si no tiene, la general de la propiedad («» si ninguna)."""
    return (doc["fact_src"].get(key) or {}).get("src") or doc["facts_source"].strip()


def set_energy(doc: dict, letter: str, source: str, consumption=None) -> None:
    letter = (letter or "").strip().upper()
    if letter and letter not in ENERGY:
        raise ValueError("La etiqueta energética es una letra de la A a la G.")
    if letter and not str(source or "").strip():
        raise ValueError("Di de dónde sale (el certificado energético, el cliente…).")
    doc["energy"] = {"letter": letter, "consumption": _num(consumption, None, 0, 1e5) if letter else None}
    if letter:
        doc["fact_src"]["energy"] = {"src": _s(source.strip(), 120), "t": time.time()}
    else:
        doc["fact_src"].pop("energy", None)


def shown_address(doc: dict) -> str:
    """La dirección que se enseña según `address_show`. «Solo la zona» sin zona escrita = nada (no se deduce)."""
    mode = doc["address_show"]
    if mode == "full":
        return doc["address"]
    if mode == "street":
        street = re.split(r"\s*,\s*|\s+(?:n\.?º|nº|num\.?|número)?\s*\d", doc["address"], maxsplit=1)[0]
        return street.strip()
    return doc["zone"]


def fact_lines(doc: dict) -> list[str]:
    """Los datos que hay, para fichas y descripciones. Solo lo introducido; lo que falta no se nombra."""
    out = []
    for k, (label, unit, _) in FACTS.items():
        if k in doc["facts"]:
            v = doc["facts"][k]
            txt = f"{v:,.0f}".replace(",", ".") if isinstance(v, (int, float)) and v >= 1000 and k != "year" \
                else f"{coma(v):g}"
            out.append(f"{label}: {txt}{(' ' + unit) if unit else ''}")
    return out


# ------------------------------------------------------------------ estado del flujo
STEPS = (("property", "Propiedad"), ("photos", "Fotografías"), ("selection", "Selección"),
         ("process", "HDR, perspectiva y luz"),
         ("staging", "Staging"), ("gallery", "Galería"), ("marketing", "Material comercial"),
         ("delivery", "Entrega"))
AVAILABLE = {"property", "photos", "selection", "process", "gallery", "marketing", "delivery"}


def count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def pipeline(doc: dict) -> list[dict]:
    photos = items(doc, "photo")
    done = {"property": bool(doc["address"] or doc["facts"]),
            "photos": bool(photos),
            "selection": bool(photos) and all(x["pick"] for x in photos if x["edit"] == "original"),
            "process": any(x["derived_from"] and x["process"].get("op") in ("hdr", "perspective", "lighting")
                       for x in photos),
            "staging": any(x["process"].get("op") == "staging" for x in photos),
            "gallery": bool(doc["galleries"]),
            "marketing": any(d.get("kind") == "marketing" for d in doc["deliveries"]),
            "delivery": any(d.get("kind") == "delivery" for d in doc["deliveries"])}
    detail = {"property": TYPES[doc["type"]] + (f" · {doc['address']}" if doc["address"] else ""),
              "photos": f"{count(len(photos), 'foto', 'fotos')}" if photos else "Añade las fotos de la sesión",
              "selection": f"{count(sum(x['pick'] == 'yes' for x in photos), 'elegida', 'elegidas')}, "
                           f"{sum(not x['pick'] for x in photos)} sin decidir" if photos else "",
              "process": "", "staging": "", "gallery": "", "marketing": "", "delivery": ""}
    out, nxt = [], False
    for key, label in STEPS:
        if done[key]:
            state = "done"
        elif key not in AVAILABLE:
            state = "unavailable"
        elif not nxt and key != "gallery":             # la galería para que elijan es opcional: nunca «lo siguiente»
            state, nxt = "next", True
        else:
            state = "todo"
        out.append({"key": key, "label": label, "state": state, "detail": detail[key]})
    return out


def summary(doc: dict) -> dict:
    by_edit = {e: 0 for e in EDITS}
    for x in doc["items"]:
        if x["kind"] == "photo":
            by_edit[x["edit"]] += 1
    return {"items": len(doc["items"]), "by_kind": {k: len(items(doc, k)) for k in KINDS}, "by_edit": by_edit,
            "broken_links": sum(1 for s in links(doc).values() if s != "ok")}
