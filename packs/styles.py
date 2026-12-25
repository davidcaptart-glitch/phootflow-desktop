"""El ESTILO de un pack, como datos y separado de los huecos (sin Qt, D-406).

Un estilo dice **cómo se ve** cada pieza: colores, letras y dónde va cada hueco. Qué huecos hay y qué dato los llena es
del tipo de pack (`packs.kinds`); los datos, del partido. Por eso un estilo nuevo vale para las cinco piezas y las tres
medidas **sin tocar código**: basta un JSON.

    {"format": "phootflow-pack-style", "version": 1, "id", "name", "description", "kind": "match",
     "origin": "builtin" | "user" | "imported", "based_on": id del que se duplicó,
     "palette": {"bg", "ink", "accent", ...: "#RRGGBB"},
     "club_colors": {"bg": 0, "accent": 1},     # qué color de la paleta toma cada color del club (si el club los tiene)
     "fonts": {"display": {"family", "bold", "italic", "fallback": [...]}, "text": {...}},
     "optional": {hueco u opción: encendido de fábrica},  # se enciende o apaga con un clic en cada pack
     "pieces": {pieza: {"post": [capas], "story": [capas], "poster": [capas]}}}

Cada medida es opcional salvo «post»: la que falta usa las capas de «post» a su tamaño (van en 0..1). Una capa:

    {"type": "rect" | "ellipse" | "triangle" | "line" | "text" | "photo" | "crest" | "score" | "list" | "pitch"
             | "rays" | "dots" | "confetti" | "grid" | "figure" (dibujos de `packs.shapes`),
     "when" / "unless": la capa va solo si ese hueco u opción («sepia») está encendido / apagado (`optional`;
       una lista = todos),
     "grad": degradado en un rectángulo {"c1", "a1", "c2", "a2", "angle"}, "adj": retoque de la foto,
     "start": en una lista, desde qué fila (dos columnas),
     "slot": hueco que pinta (None = adorno), "box": [x, y, w, h] en 0..1 de la pieza, "rot": grados,
     "color" / "fill": clave de la paleta o «#RRGGBB», "opacity",
     # texto
     "font": "display" | "text" | ..., "size": fracción del ancho de la pieza, "align", "upper", "line", "fit": bool
     (una línea que se encoge si no cabe), "format": «{value}» (p. ej. «contra {value}»), "part": us | them | sep
     (en un marcador), "item": «{number}  {label}» (en una lista), "max": líneas, "index": n.º de foto}

Las letras: los estilos de fábrica usan letras que **ya trae Windows** (Impact, Georgia, Segoe UI, Arial Black): no
se incluye ningún archivo de letra. Un estilo del usuario puede nombrar otra; si no está instalada, se usa `fallback`.

Los incluidos están en `assets/packs/estilos/*.json`; los del usuario en `%APPDATA%\\PhootFlow\\packs\\estilos\\
<id>.json` y mandan por id (borrar el archivo devuelve el incluido). `.pfestilo` para llevarlos a otro equipo. La
ventana para crearlos llevará su lámina; aquí está todo lo que necesitará.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
import uuid

from packs import kinds as K

FORMAT = "phootflow-pack-style"
VERSION = 1
EXT = ".pfestilo"
ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "packs", "estilos")
TYPES = ("rect", "ellipse", "triangle", "line", "text", "photo", "crest", "score", "list", "pitch",
         "rays", "dots", "confetti", "grid", "figure")             # las cinco últimas: packs.shapes
SIZES = ("post", "story", "poster")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
DEFAULT_FONT = {"family": "Segoe UI", "bold": False, "italic": False, "fallback": ["Arial"]}


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "packs", "estilos")


# ------------------------------------------------------------------ sanear
def _layer(x) -> dict | None:
    if not isinstance(x, dict) or x.get("type") not in TYPES:
        return None
    L = copy.deepcopy(x)
    box = L.get("box")
    try:
        L["box"] = [float(v) for v in box][:4] if isinstance(box, list) and len(box) == 4 else [0.0, 0.0, 1.0, 1.0]
    except (TypeError, ValueError):
        L["box"] = [0.0, 0.0, 1.0, 1.0]
    L["slot"] = str(L["slot"]) if L.get("slot") else None
    for k, lo, hi in (("rot", -360, 360), ("opacity", 0, 1), ("size", 0.002, 1.0)):
        if k in L:
            try:
                L[k] = min(max(float(L[k]), lo), hi)
            except (TypeError, ValueError):
                L.pop(k)
    return L


def normalize(st: dict) -> dict:
    """Sanea un estilo; conserva las claves que no conoce (un estilo de una versión más nueva no pierde nada)."""
    if not isinstance(st, dict) or st.get("format") not in (None, FORMAT):
        raise ValueError("No es un estilo de pack de PhootFlow.")
    if int(st.get("version") or VERSION) > VERSION:
        raise ValueError("Este estilo es de una versión más nueva de PhootFlow.")
    s = copy.deepcopy(st)
    s.update(format=FORMAT, version=VERSION)
    s["id"] = str(s.get("id") or "").lower()
    if not _ID.match(s["id"]):
        s["id"] = "estilo-" + uuid.uuid4().hex[:8]
    s["name"] = str(s.get("name") or "Estilo sin nombre")[:80]
    s["description"] = str(s.get("description") or "")[:300]
    op = s.get("optional") if isinstance(s.get("optional"), dict) else {}
    s["optional"] = {str(k): bool(v) for k, v in op.items()}       # huecos que se encienden con un clic
    s["kind"] = str(s.get("kind") or "match")
    s["origin"] = s.get("origin") if s.get("origin") in ("builtin", "user", "imported") else "user"
    s["palette"] = {str(k): str(v) for k, v in (s.get("palette") or {}).items() if isinstance(v, str) and _HEX.match(v)}
    s["palette"].setdefault("bg", "#FFFFFF")
    s["palette"].setdefault("ink", "#05070F")
    cc = s.get("club_colors") if isinstance(s.get("club_colors"), dict) else {}
    s["club_colors"] = {str(k): int(v) for k, v in cc.items() if isinstance(v, int) and 0 <= v < 4}
    fonts = s.get("fonts") if isinstance(s.get("fonts"), dict) else {}
    s["fonts"] = {str(k): dict(DEFAULT_FONT, **v) for k, v in fonts.items() if isinstance(v, dict) and v.get("family")}
    s["fonts"].setdefault("text", dict(DEFAULT_FONT))
    pieces = s.get("pieces") if isinstance(s.get("pieces"), dict) else {}
    s["pieces"] = {}
    for pid, sizes in pieces.items():
        if isinstance(sizes, dict):
            s["pieces"][str(pid)] = {sz: [L for L in map(_layer, sizes[sz] or []) if L]
                                     for sz in SIZES if isinstance(sizes.get(sz), list)}
    s["modified"] = float(s.get("modified") or 0)
    return s


def problems(st: dict) -> list[dict]:
    """Lo que impide o afea usar el estilo, con frase: {"level": error|warn, "piece", "text"}. Un estilo con errores
    no se guarda; con avisos, sí."""
    out = []
    try:
        kind = K.kind(st.get("kind", "match"))
    except KeyError:
        return [{"level": "error", "piece": "", "text": f"No hay packs de tipo «{st.get('kind')}»."}]
    names = K.slot_names(kind["id"])
    groups = {g for sz in (st.get("pieces") or {}).values() for v in sz.values() for L in v
              for k in ("when", "unless") if isinstance(L, dict)
              for g in (L.get(k) if isinstance(L.get(k), list) else [L.get(k)])}
    for sid in st.get("optional") or {}:
        if sid not in names and sid not in groups:
            out.append({"level": "warn", "piece": "", "text": f"«{sid}» no es un hueco: no se puede encender ni apagar."})
    pal, fonts = st.get("palette", {}), st.get("fonts", {})
    for pc in kind["pieces"]:
        sizes = st.get("pieces", {}).get(pc["id"])
        if not sizes or not sizes.get("post"):
            out.append({"level": "error", "piece": pc["id"], "text": f"Falta cómo es «{pc['name']}» en post."})
            continue
        for sz, layers in sizes.items():
            placed = {L["slot"] for L in layers if L.get("slot")}
            fields = {f for L in layers for f in re.findall(r"{(\w+)}", str(L.get("format", "")) + str(L.get("text", "")))}
            for L in layers:
                if L.get("slot") and L["slot"] not in names:
                    out.append({"level": "error", "piece": pc["id"],
                                "text": f"«{pc['name']}» ({sz}) pinta un hueco que no existe: «{L['slot']}»."})
                for key in ("color", "fill"):
                    c = L.get(key)
                    if c and not str(c).startswith("#") and c not in pal:
                        out.append({"level": "error", "piece": pc["id"],
                                    "text": f"«{pc['name']}» usa el color «{c}», que no está en la paleta."})
                if L["type"] in ("text", "score", "list", "pitch") and L.get("font", "text") not in fonts:
                    out.append({"level": "error", "piece": pc["id"],
                                "text": f"«{pc['name']}» usa la letra «{L.get('font')}», que no está en el estilo."})
            for s in pc["slots"]:
                if s["required"] and s["id"] not in placed and s["bind"] not in fields and sz == "post":
                    out.append({"level": "warn", "piece": pc["id"],
                                "text": f"«{pc['name']}» no enseña «{s['id']}», que es obligatorio."})
    return out


def valid(st: dict) -> bool:
    return not any(p["level"] == "error" for p in problems(st))


# ------------------------------------------------------------------ biblioteca
def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return normalize(json.load(f))
    except (OSError, ValueError, TypeError, KeyError):
        return None


def builtin() -> dict[str, dict]:
    out = {}
    for f in sorted(os.listdir(ASSET_DIR)) if os.path.isdir(ASSET_DIR) else []:
        if f.endswith(".json"):
            s = _read(os.path.join(ASSET_DIR, f))
            if s:
                s["origin"] = "builtin"
                out[s["id"]] = s
    return dict(sorted(out.items(), key=lambda kv: (kv[1].get("order", 99), kv[1]["name"].lower())))


def all_styles(cfg_dir: str | None = None, kind: str = "match") -> list[dict]:
    """Los de fábrica y los tuyos (los tuyos mandan por id), en el orden de fábrica y luego los tuyos por nombre."""
    out = builtin()
    order = list(out)
    if cfg_dir and os.path.isdir(user_dir(cfg_dir)):
        mine = []
        for f in os.listdir(user_dir(cfg_dir)):
            if f.endswith(".json"):
                s = _read(os.path.join(user_dir(cfg_dir), f))
                if s:
                    if s["id"] not in out:
                        mine.append(s["id"])
                    out[s["id"]] = s
        order += sorted(mine, key=lambda i: out[i]["name"].lower())
    return [out[i] for i in order if out[i]["kind"] == kind]


def get(style_id: str, cfg_dir: str | None = None) -> dict:
    for s in all_styles(cfg_dir):
        if s["id"] == style_id:
            return s
    raise KeyError(f"No hay ningún estilo «{style_id}».")


def is_builtin(style_id: str) -> bool:
    return style_id in builtin()


def save(cfg_dir: str, st: dict) -> str:
    """Guarda un estilo tuyo. Con errores no se guarda (ValueError con la primera frase)."""
    s = normalize(st)
    bad = [p for p in problems(s) if p["level"] == "error"]
    if bad:
        raise ValueError(bad[0]["text"])
    if s["origin"] == "builtin":
        s["origin"] = "user"
    s["modified"] = time.time()
    os.makedirs(user_dir(cfg_dir), exist_ok=True)
    path = os.path.join(user_dir(cfg_dir), s["id"] + ".json")
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def _free_id(cfg_dir: str, base: str) -> str:
    taken = set(builtin())
    if os.path.isdir(user_dir(cfg_dir)):
        taken |= {f[:-5] for f in os.listdir(user_dir(cfg_dir)) if f.endswith(".json")}
    base = re.sub(r"[^a-z0-9_-]+", "-", base.lower()).strip("-")[:30] or "estilo"
    i, sid = 2, base
    while sid in taken:
        sid, i = f"{base}-{i}", i + 1
    return sid


def duplicate(cfg_dir: str, style_id: str, name: str = "") -> dict:
    """Una copia tuya para cambiarla (de fábrica o tuya). Se guarda al momento."""
    s = copy.deepcopy(get(style_id, cfg_dir))
    s["based_on"] = style_id
    s["name"] = name or f"{s['name']} (copia)"
    s["id"] = _free_id(cfg_dir, s["name"])
    s["origin"] = "user"
    save(cfg_dir, s)
    return s


def delete(cfg_dir: str, style_id: str) -> bool:
    """Quita un estilo tuyo. Si tenía el id de uno de fábrica, vuelve el de fábrica."""
    path = os.path.join(user_dir(cfg_dir), style_id + ".json")
    if not os.path.exists(path):
        return False
    os.remove(path)
    return True


def export(cfg_dir: str, style_id: str, path: str) -> str:
    s = get(style_id, cfg_dir)
    s = dict(s, origin="imported")
    if not path.lower().endswith(EXT):
        path += EXT
    with open(path, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    return path


def import_file(cfg_dir: str, path: str) -> dict:
    """Trae un `.pfestilo`: nunca pisa uno que ya tengas (si el id existe, entra con otro)."""
    with open(path, encoding="utf-8") as f:
        s = normalize(json.load(f))
    s["origin"] = "imported"
    if any(x["id"] == s["id"] for x in all_styles(cfg_dir)):
        s["id"] = _free_id(cfg_dir, s["name"])
    save(cfg_dir, s)
    return s


# ------------------------------------------------------------------ usar
def palette(st: dict, club_colors: list[str] | None, use_club: bool = True) -> dict:
    """La paleta con los colores del club puestos donde el estilo dice («Los colores cambian con el club»)."""
    p = dict(st["palette"])
    if use_club and club_colors:
        for key, i in st.get("club_colors", {}).items():
            if i < len(club_colors):
                p[key] = club_colors[i]
    return p


def color(pal: dict, c: str | None, default: str = "#000000") -> str:
    if not c:
        return default
    return c if str(c).startswith("#") else pal.get(c, default)


def layers(st: dict, piece: str, size: str) -> tuple[list[dict], bool]:
    """(capas, propias): las de esa medida o, si no las hay, las de «post» (propias = False: hay que recolocarlas)."""
    sizes = st["pieces"].get(piece) or {}
    if sizes.get(size):
        return copy.deepcopy(sizes[size]), True
    return copy.deepcopy(sizes.get("post", [])), size == "post"
