"""REAL ESTATE STUDIO — selección y control de calidad (sin Qt). docs/real_estate_studio_arquitectura.md §F2.

Por cada foto original se mide (una vez; la medida va a `item["qc"]` con la firma del archivo, y si el archivo cambia se
vuelve a medir):
- nitidez (`engine.sharpness`), relativa a la sesión: una foto es «blanda» si queda muy por debajo de la mediana;
- luces quemadas y sombras empastadas (fracción de píxeles);
- nivel (giro) y verticales que convergen (`perspective.auto`), en grados;
- resolución (lado corto) y dHash para encontrar gemelas.

Nada de esto decide por el fotógrafo: `issues` dice qué revisar y `suggest_picks` solo propone. Las tomas que forman
parte de un HDR (orígenes de un resultado `op = hdr`) no se avisan por exposición ni cuentan como gemelas.

`coverage` compara las estancias de las fotos elegidas con la lista de tomas del tipo de inmueble
(`assets/realestate/tomas.json`; las del usuario en `%APPDATA%\\PhootFlow\\inmobiliaria\\tomas.json` mandan por tipo).
Lo que depende de un número (una por dormitorio, por baño) toma el **dato verificado**; si no se sabe, el mínimo.

`propose_rooms` pone la estancia con la IA de escena local (CLIP) **solo** si hay textos de estancias calculados
(`assets/realestate/estancias_embeddings.npy`, con `tools/crear_embeddings_estancias.py`); sin ellos no hace nada.
Lo que pone la IA queda marcado `room_auto` hasta que alguien lo confirma, y nunca pisa una estancia puesta a mano.
"""
from __future__ import annotations

import json
import os

import numpy as np

import realestate.model as RM

QC_VERSION = 1
MEASURE_PX = 900
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS_FILE = os.path.join(HERE, "assets", "realestate", "tomas.json")
ROOM_EMB = os.path.join(HERE, "assets", "realestate", "estancias_embeddings.npy")

# umbrales (grados, fracciones, píxeles)
TILT_WARN = 0.7          # un interior torcido más de esto se nota
VERTICAL_WARN = 1.5      # verticales que caen
SOFT_REL = 0.55          # nitidez < 55 % de la mediana de la sesión (como el descarte de Events)…
SOFT_ABS = 0.006         # … o por debajo de esto, que a MEASURE_PX ya no tiene nada nítido
CLIP_HI = 0.04           # > 4 % de la foto quemada (las ventanas: es lo que arregla un HDR)
CLIP_LO = 0.25           # > 25 % casi negro
MIN_SIDE = 1600          # lado corto mínimo para portales
TWIN_BITS = 6            # dHash: ≤ 6 bits distintos de 64 = la misma toma
ROOM_MIN_P = 0.45        # la IA solo propone si está bastante segura

ISSUES = {"soft": "Blanda o movida", "tilt": "Torcida", "verticals": "Verticales que caen",
          "burnt": "Luces quemadas", "dark": "Muy oscura", "small": "Poca resolución", "twin": "Gemela de otra"}
# qué se puede arreglar en el propio workspace (y dónde)
FIX = {"tilt": "perspective", "verticals": "perspective", "burnt": "hdr"}


# ------------------------------------------------------------------ medir
def _sig(doc: dict, x: dict) -> list:
    rec = doc["assets"].get(x["asset"], {})
    return [rec.get("size"), rec.get("mtime"), QC_VERSION]


def _full_size(path: str) -> tuple[int, int] | None:
    import engine as E
    if os.path.splitext(path)[1].lower() in E.RAW_EXT:
        return None                                    # un RAW siempre trae el sensor entero
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except (OSError, ValueError):
        return None


def measure_image(lin: np.ndarray) -> dict:
    """Medidas de una imagen lineal (reducida a ~MEASURE_PX)."""
    import engine as E
    import perspective as PV
    y = 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]
    g8 = (np.clip(y, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    gray = g8.astype(np.float32) / 255
    lvl = PV.auto(lin, "level")
    vert = PV.auto(lin, "vertical")
    return {"sharp": round(float(E.sharpness(gray)), 5),
            "burnt": round(float((lin.max(axis=2) >= 0.985).mean()), 4),
            "dark": round(float((y < 0.004).mean()), 4),
            "tilt": round(float(lvl["rotate"]), 2) if lvl.get("ok") else None,
            "vertical": round(float(vert["vertical"]), 2) if vert.get("ok") else None,
            "dhash": format(E._dhash(g8), "016x")}


def measure(doc: dict, x: dict, force: bool = False) -> dict:
    """Mide una ficha de foto (caché en `x["qc"]`). Devuelve las medidas; {} si no se puede leer."""
    sig = _sig(doc, x)
    if not force and x["qc"].get("sig") == sig and "ev" in x["qc"]:     # sin «ev»: medida de antes, sin los EXIF
        return x["qc"]
    path = RM.item_path(doc, x)
    if not os.path.isfile(path):
        return {}
    import realestate.process as RP
    lin = RP.load_linear(path, MEASURE_PX)
    q = measure_image(lin)
    size = _full_size(path)
    q["short"] = min(size) if size else None
    try:
        import stack as ST
        sh = ST.shot(path)
        q["t"], q["ev"] = sh["time"], sh["ev"]
    except Exception:  # noqa: BLE001 - sin EXIF legible no hay horquillado que juntar
        q["t"] = q["ev"] = None
    q["sig"] = sig
    x["qc"] = q
    return q


def measure_all(doc: dict, progress=None, cancel=None) -> int:
    """Mide las fotos originales que falten. Devuelve cuántas midió."""
    todo = [x for x in RM.items(doc, "photo") if x["edit"] == "original" and x["qc"].get("sig") != _sig(doc, x)]
    for i, x in enumerate(todo):
        if cancel and cancel():
            return i
        try:
            measure(doc, x)
        except Exception:      # una foto ilegible no para el resto; se queda sin medidas
            x["qc"] = {"sig": _sig(doc, x), "error": True}
        if progress:
            progress(i + 1, len(todo))
    return len(todo)


# ------------------------------------------------------------------ juzgar
def hdr_sources(doc: dict) -> set[str]:
    return {s for x in doc["items"] if x["process"].get("op") == "hdr" for s in x["derived_from"]}


def _ham(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def twins(doc: dict) -> list[list[str]]:
    """Grupos de fotos originales de la misma toma: casi iguales (dHash) o del mismo horquillado (por los EXIF, aunque
    con tanta diferencia de luz no se parezcan). Dos estancias distintas nunca. Sin las de un HDR ya hecho."""
    skip = hdr_sources(doc)
    pool = [x for x in RM.items(doc, "photo") if x["edit"] == "original" and x["id"] not in skip
            and x["qc"].get("dhash")]
    parent = {x["id"]: x["id"] for x in pool}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    # un horquillado (seguidas y con distinta exposición, por los EXIF que guardó `measure`) es una sola toma
    import stack as ST
    shots = [{"path": x["id"], "time": x["qc"].get("t"), "ev": x["qc"].get("ev")} for x in pool]
    for g in ST.group_brackets(shots):
        for s_ in g[1:]:
            parent[root(s_["path"])] = root(g[0]["path"])
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if a["room"] and b["room"] and a["room"] != b["room"]:
                continue                     # dos estancias distintas nunca son la misma toma (aunque se parezcan)
            if _ham(a["qc"]["dhash"], b["qc"]["dhash"]) <= TWIN_BITS:
                parent[root(a["id"])] = root(b["id"])
    groups: dict[str, list[str]] = {}
    for x in pool:
        groups.setdefault(root(x["id"]), []).append(x["id"])
    return [g for g in groups.values() if len(g) > 1]


def issues(doc: dict) -> dict[str, list[str]]:
    """{id: [claves de ISSUES]} de las fotos originales medidas."""
    photos = [x for x in RM.items(doc, "photo") if x["edit"] == "original" and x["qc"].get("sig")
              and not x["qc"].get("error")]
    sharp = [x["qc"]["sharp"] for x in photos]
    med = float(np.median(sharp)) if sharp else 0.0
    in_hdr = hdr_sources(doc)
    tw = {i for g in twins(doc) for i in g}
    out = {}
    for x in photos:
        q, found = x["qc"], []
        if q["sharp"] < max(SOFT_ABS, SOFT_REL * med if len(sharp) >= 3 else 0.0):
            found.append("soft")
        if q.get("tilt") is not None and abs(q["tilt"]) > TILT_WARN:
            found.append("tilt")
        if q.get("vertical") is not None and abs(q["vertical"]) > VERTICAL_WARN:
            found.append("verticals")
        if x["id"] not in in_hdr:
            if q["burnt"] > CLIP_HI:
                found.append("burnt")
            if q["dark"] > CLIP_LO:
                found.append("dark")
        if q.get("short") and q["short"] < MIN_SIDE:
            found.append("small")
        if x["id"] in tw:
            found.append("twin")
        out[x["id"]] = found
    return out


def best_of(doc: dict, ids: list[str]) -> str:
    """La mejor de un grupo de gemelas: la ya elegida, si no la más nítida y derecha."""
    xs = [RM.item(doc, i) for i in ids]
    chosen = [x for x in xs if x["pick"] == "yes"]
    if chosen:
        return chosen[0]["id"]
    return max(xs, key=lambda x: (x["qc"].get("sharp", 0) - 0.002 * abs(x["qc"].get("tilt") or 0),
                                  x["rating"]))["id"]


def suggest_picks(doc: dict) -> dict[str, str]:
    """Propuesta para las fotos sin decidir: {id: "yes" | "no"}. Descarta las gemelas peores y las blandas sin
    arreglo; el resto, elegidas. No toca lo que ya se decidió a mano."""
    iss = issues(doc)
    worse = set()
    for g in twins(doc):
        best = best_of(doc, g)
        worse |= {i for i in g if i != best}
    out = {}
    for iid, found in iss.items():
        x = RM.item(doc, iid)
        if x["pick"]:
            continue
        out[iid] = "no" if iid in worse or "soft" in found else "yes"
    return out


def apply_picks(doc: dict, picks: dict[str, str]) -> int:
    n = 0
    for iid, v in picks.items():
        x = RM.item(doc, iid)
        if x is not None and v in RM.PICKS and x["pick"] != v:
            RM.set_item(doc, iid, pick=v)
            n += 1
    if n:
        RM.log(doc, f"Selección propuesta aplicada a {RM.count(n, 'foto', 'fotos')}")
    return n


# ------------------------------------------------------------------ lista de tomas
def load_shots(cfg: str | None = None) -> dict:
    with open(SHOTS_FILE, encoding="utf-8") as fh:
        types = dict(json.load(fh)["types"])
    if cfg:
        p = os.path.join(cfg, "inmobiliaria", "tomas.json")
        try:
            with open(p, encoding="utf-8") as fh:
                user = json.load(fh).get("types", {})
            types.update({k: v for k, v in user.items() if isinstance(v, list)})
        except (OSError, ValueError, AttributeError):
            pass
    return types


def coverage(doc: dict, shots: dict | None = None) -> list[dict]:
    """Qué tomas pide el tipo de inmueble y cuántas hay entre las fotos elegidas (o, sin elegir aún, entre las que no
    están descartadas). [{room, label, need, have, optional, note, ok, from_fact}]."""
    shots = shots if shots is not None else load_shots()
    rows = shots.get(doc["type"]) or shots.get("vivienda", [])
    photos = [x for x in RM.items(doc, "photo") if x["pick"] != "no"]
    if any(x["pick"] == "yes" for x in photos):
        photos = [x for x in photos if x["pick"] == "yes"]
    have: dict[str, int] = {}
    for x in photos:
        # una foto y sus resultados cuentan una vez: se cuenta el final de la cadena o el original suelto
        if x["edit"] == "original" and any(x["id"] in y["derived_from"] for y in photos):
            continue
        if x["room"]:
            have[x["room"]] = have.get(x["room"], 0) + 1
    out = []
    for r in rows:
        room = r.get("room")
        if room not in RM.ROOMS:
            continue
        need = int(r.get("min", 1))
        fact = r.get("per")
        from_fact = bool(fact and fact in doc["facts"])
        if from_fact:
            need = max(need, int(doc["facts"][fact]))
        n = have.get(room, 0)
        out.append({"room": room, "label": RM.ROOMS[room], "need": need, "have": n,
                    "optional": bool(r.get("optional")), "note": r.get("note", ""), "ok": n >= need,
                    "from_fact": from_fact})
    return out


def missing(doc: dict, shots: dict | None = None) -> list[dict]:
    return [r for r in coverage(doc, shots) if not r["ok"] and not r["optional"]]


# ------------------------------------------------------------------ estancia con la IA local
def rooms_available() -> bool:
    return os.path.isfile(ROOM_EMB) and os.path.isfile(os.path.splitext(ROOM_EMB)[0] + ".json")


def propose_rooms(doc: dict, ai, progress=None) -> int:
    """Estancia de las fotos sin clasificar con `ai` (un `scene_ai.SceneAI` cargado con ROOM_EMB, cuyas claves son
    las de `RM.ROOMS`). Solo si la probabilidad pasa de ROOM_MIN_P. Devuelve cuántas propuso."""
    todo = [x for x in RM.items(doc, "photo") if not x["room"]]
    n = 0
    import realestate.process as RP
    for i, x in enumerate(todo):
        path = RM.item_path(doc, x)
        if os.path.isfile(path):
            lin = RP.load_linear(path, 448)
            rgb = np.clip(lin, 0, 1) ** (1 / 2.2)
            sc = ai.scores(rgb.astype(np.float32))
            room = max(sc, key=sc.get)
            if room in RM.ROOMS and room and sc[room] >= ROOM_MIN_P:
                RM.set_item(doc, x["id"], room=room, room_auto=True)
                n += 1
        if progress:
            progress(i + 1, len(todo))
    if n:
        RM.log(doc, f"Estancia propuesta por la IA en {RM.count(n, 'foto', 'fotos')} (revisable)")
    return n


def room_ai(cfg_models: str | None = None):
    """El clasificador de estancias, o None si falta el modelo de CLIP o los textos de estancias."""
    if not rooms_available():
        return None
    import scene_ai
    from storage import home
    d = cfg_models or home.data("modelos", fallback="")
    model = os.path.join(d, scene_ai.MODEL_FILE)
    if not os.path.isfile(model):
        return None
    return scene_ai.SceneAI(model, ROOM_EMB)
