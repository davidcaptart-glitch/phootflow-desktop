"""Asistente de PORTRAIT STUDIO (sin Qt): junta lo que ya miden los analizadores locales —selección de Events,
sugerencias de retoque de Edits, lectura de la luz y tono de la piel— en sugerencias por foto que el fotógrafo
acepta una a una o en bloque. Nunca se aplica nada solo, nada borra fotos ni originales y cada sugerencia
aceptada se deshace (`apply` devuelve la entrada para `undo`). Sin IA generativa (decisión de David).

Medidas en caché en `<carpeta>/.phootflow/portrait/asistente.json` (por firma de la foto), junto con las
sugerencias descartadas, que no vuelven a salir.
"""
from __future__ import annotations

import json
import os

import portrait.lighting as LT
import portrait.retouch as RTC
import portrait.selection as SEL
import portrait.skin_color as SC
import ratings as RT
from textos import claro, coma

FILE = "asistente.json"
KINDS = {"pick": "Elegir", "reject": "Marcar como descartada", "retouch": "Retocar", "fill": "Rellenar sombras",
         "skin": "Corregir la piel"}
ORDER = ("pick", "reject", "retouch", "fill", "skin")
# Relación de luz (pasos) por encima de la cual el esquema planificado pide relleno. None = esquema de sombra.
MAX_STOPS = {"flat": 0.8, "butterfly": 1.2, "clamshell": 1.0, "loop": 1.6, "rembrandt": 2.2,
             "split": None, "side": None, "rim": None, "backlit": None}
DEFAULT_MAX_STOPS = 2.0
EYES_CLOSED = 0.3


def _path(folder: str) -> str:
    return os.path.join(os.path.dirname(SEL.expr_path(folder)), FILE)


def load(folder: str) -> dict:
    try:
        with open(_path(folder), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault("photos", {})
    d.setdefault("dismissed", [])
    return d


def save(folder: str, data: dict) -> None:
    p = _path(folder)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


# ------------------------------------------------------------------ medir (en un hilo)

def _slim_light(res: dict) -> dict:
    keep = ("faces", "pattern", "side", "stops", "ratio", "broad", "confidence", "explain")
    return {k: res.get(k) for k in keep if k in res}


def measure(path: str, max_px: int = 1600) -> dict:
    """Lo que el asistente necesita de una foto, leyendo la imagen una vez: luz, retoque y piel."""
    import edits_engine as EE
    out: dict = {}
    img = RTC.base_image(path, max_px)
    try:
        out["light"] = _slim_light(LT.analyze_photo(path, max_px, img=img))
    except Exception as e:  # una foto rara no para la revisión
        out["light"] = {"faces": 0, "pattern": "", "error": str(e)}
    if out["light"].get("faces"):
        try:
            h = EE.retouch_hints(img, path + "#hints")
            out["hints"] = {k: h[k] for k in ("faces", "blemishes", "undereye", "teeth", "texts")}
        except Exception as e:
            out["hints"] = {"faces": 0, "texts": [], "error": str(e)}
        try:
            s = SC.sample_photo(path)
            out["skin"] = s and {k: s[k] for k in ("state", "hue", "chroma", "temp", "tint", "exposure", "raw", "lab") if k in s}
        except Exception:
            out["skin"] = None
    return out


def measure_many(folder: str, rows: list[dict], progress=None, cancel=lambda: False, force: bool = False) -> dict:
    """Mide las filas que no estén ya en caché (o todas con `force`). Devuelve la caché entera."""
    data = load(folder)
    todo = [r for r in rows if force or (data["photos"].get(r["name"]) or {}).get("sig") != SEL._sig(r["path"])]
    for i, r in enumerate(todo):
        if cancel():
            break
        if progress:
            progress(i, len(todo))
        data["photos"][r["name"]] = dict(measure(r["path"]), sig=SEL._sig(r["path"]))
        if i % 10 == 9:
            save(folder, data)
    if progress:
        progress(len(todo), len(todo))
    save(folder, data)
    return data


# ------------------------------------------------------------------ sugerir (no cambia nada)

def _sug(row: dict, kind: str, why: str, **params) -> dict:
    return {"id": f"{row['name']}:{kind}", "photo": row["name"], "path": row["path"], "kind": kind,
            "title": KINDS[kind], "why": why, "params": params}


def advise(row: dict, rec: dict | None, m: dict | None, scheme: str = "", level: str = "natural",
           retouched: str = "", lit: set | None = None) -> list[dict]:
    """Sugerencias de una foto con lo ya medido. `retouched` = nivel de Portrait que ya tiene; `lit` = marcas de luz."""
    out = []
    marks = row["marks"]
    rec = rec or {}
    if not marks["flag"] and not marks["rating"]:
        if rec.get("tier") == "pick":
            out.append(_sug(row, "pick", "Destaca en la sesión: " + (", ".join(rec.get("why") or []) or "nítida")))
        elif rec.get("tier") == "weak" or (row.get("faces") and row.get("eyes_open", 1) < EYES_CLOSED):
            why = ", ".join(rec.get("issues") or []) or "ojos cerrados"
            out.append(_sug(row, "reject", f"Floja frente al resto: {why}. Solo se marca; no se mueve ni se borra."))
    if marks["flag"] == -1 or not m:
        return out
    hints = m.get("hints") or {}
    if hints.get("texts") and not retouched:
        out.append(_sug(row, "retouch", "Pide retoque: " + ", ".join(hints["texts"]) +
                        f". Nivel {RTC.LEVELS[level]['name']}.",
                        level=level))
    light = m.get("light") or {}
    if light.get("pattern") and "fill" not in (lit or set()):
        limit = MAX_STOPS.get(scheme, DEFAULT_MAX_STOPS) if scheme else DEFAULT_MAX_STOPS
        stops = float(light.get("stops") or 0)
        if limit is not None and stops > limit:
            plan = f" para el esquema planificado ({LT.PATTERNS.get(scheme, scheme)})" if scheme else ""
            out.append(_sug(row, "fill", f"La sombra está {coma(stops):.1f} pasos por debajo de la luz; es mucho{plan}. "
                                         "Ajuste fotográfico: solo levanta la sombra.",
                            amount=50 if stops - limit < 1 else 75))
    skin = m.get("skin")
    if skin and skin.get("state") not in (None, "ok"):
        fix = SC.correction(skin) if "chroma" in skin else None
        if fix:
            out.append(_sug(row, "skin", SC.STATE_TEXT[skin["state"]] +
                            f" Temperatura {fix['temp']:+d}, matiz {fix['tint']:+d} en STUDIO.", **fix))
    return out


def suggestions(rows: list[dict], recs: dict, data: dict, scheme: str = "", level: str = "natural") -> list[dict]:
    """Todas las sugerencias vigentes (sin las descartadas), en el orden de la sesión y por tipo."""
    gone = set(data.get("dismissed") or [])
    out = []
    for r in rows:
        m = data["photos"].get(r["name"])
        if m and m.get("sig") != SEL._sig(r["path"]):
            m = None                                # la foto cambió: hay que volver a medirla
        sug = advise(r, recs.get(r["name"]), m, scheme, level, RTC.photo_level(r["path"]), LT.photo_marks(r["path"]))
        out += sorted((s for s in sug if s["id"] not in gone), key=lambda s: ORDER.index(s["kind"]))
    return out


def dismiss(folder: str, ids: list[str]) -> list[str]:
    """No volver a sugerir estas. Devuelve las que eran nuevas (para deshacer con `undismiss`)."""
    data = load(folder)
    new = [i for i in ids if i not in data["dismissed"]]
    data["dismissed"] += new
    save(folder, data)
    return new


def undismiss(folder: str, ids: list[str]) -> None:
    data = load(folder)
    data["dismissed"] = [i for i in data["dismissed"] if i not in set(ids)]
    save(folder, data)


# ------------------------------------------------------------------ aceptar y deshacer

def apply(sug: dict) -> tuple:
    """Acepta una sugerencia. Devuelve (almacén, entrada) para `undo`: marks (Studio), edits o studio."""
    path, p = sug["path"], sug["params"]
    k = sug["kind"]
    if k == "pick":
        return "marks", (path, RT.write(path, flag=1))
    if k == "reject":
        return "marks", (path, RT.write(path, flag=-1))
    if k == "retouch":
        return "edits", RTC.apply_photo(path, p.get("level", "natural"))
    if k == "fill":
        return "edits", LT.apply_photo(path, "fill", float(p.get("amount", 50)))
    if k == "skin":
        return "studio", SC.apply(path, {kk: p[kk] for kk in SC.KEYS if kk in p})
    raise ValueError(f"Sugerencia desconocida: {k}")


def apply_many(sugs: list[dict], progress=None, cancel=lambda: False) -> tuple[list, list]:
    """Acepta varias. Devuelve (entradas para `undo`, [(foto, error)])."""
    done, errors = [], []
    for i, s in enumerate(sugs):
        if cancel():
            break
        if progress:
            progress(i, len(sugs))
        try:
            done.append(apply(s))
        except Exception as e:
            errors.append((s["path"], claro(e)))
    if progress:
        progress(len(sugs), len(sugs))
    return done, errors


def undo(entries: list) -> None:
    """Deshace lo aceptado, de la última a la primera."""
    for store, e in reversed(entries):
        if store == "marks":
            RT.restore(*e)
        elif store == "edits":
            RTC.undo([e])
        elif store == "studio":
            SC.undo([e])
