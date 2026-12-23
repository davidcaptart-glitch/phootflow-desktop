"""PORTRAIT STUDIO, selección (sin Qt).

Une tres cosas que ya existen, sin crear otra valoración:
- La **valoración única** de `ratings` (archivo de Studio de cada foto): estrellas, elegida/rechazada, color y
  «elegida por el cliente». Es lo único que esta fase escribe, y siempre con lo que había para deshacer.
- Lo que **Events** sabe de cada foto (`analisis.json`: nitidez, ojos, caras, dHash, avisos, reparaciones;
  `revision.json`: conservar/descartar y favorita). Solo se lee.
- La **expresión** (sonrisa, boca a medias, mirada fuera, ceño, ojos) de los blendshapes de MediaPipe
  (`eyes.expression`), guardada aparte en `<carpeta>/.phootflow/portrait/expresion.json`.

`recommend` propone (elegir / revisar / floja) con sus motivos y **nunca** cambia nada: aceptar las sugerencias
es un paso del fotógrafo (`accept_suggestions`) que se deshace con `undo`. Nada se mueve ni se borra.
"""
from __future__ import annotations

import json
import os
import time

import ratings as RT
from workspaces import photo_sessions as PS

TIERS = {"pick": "Para elegir", "maybe": "Revisar", "weak": "Floja", "unknown": "Sin analizar"}
FILTERS = {"all": "Todas", "pick": "Sugeridas para elegir", "maybe": "Para revisar", "weak": "Flojas",
           "picked": "Elegidas (⚑)", "rejected": "Rechazadas", "stars3": "3 estrellas o más",
           "client": "Elegidas por el cliente", "unrated": "Sin valorar", "issues": "Con avisos de expresión"}
BURST_BITS = 8          # dHash a ≤ 8 bits y seguidas = la misma ráfaga (parecidas)
PICK_SCORE, WEAK_SCORE = 0.62, 0.38
EXPR_DIR = "portrait"
EXPR_FILE = "expresion.json"


# ------------------------------------------------------------------ lectura

def work_dir(s: dict) -> str:
    """Carpeta de trabajo de Events de la sesión (`<salida>/.phootflow`)."""
    return os.path.join(PS.out_dir(s), ".phootflow")


def _json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def expr_path(folder: str) -> str:
    return os.path.join(folder, ".phootflow", EXPR_DIR, EXPR_FILE)


def _sig(path: str) -> str:
    try:
        st = os.stat(path)
        return f"{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        return ""


def load_expressions(folder: str) -> dict:
    """{foto: {"sig", "faces": [expresión | None, …]}}; las de una foto que ha cambiado no valen."""
    return {k: v for k, v in _json(expr_path(folder)).items() if isinstance(v, dict)}


def save_expressions(folder: str, data: dict) -> None:
    p = expr_path(folder)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def photo_rows(s: dict) -> list[dict]:
    """Una fila por foto de la sesión con lo que se sabe de ella (en el orden de Events)."""
    import engine as E
    folder = s["folder"]
    try:
        photos = E.list_photos(folder)
    except OSError:
        return []
    work = work_dir(s)
    analysis = _json(os.path.join(work, "analisis.json"))
    review = _json(os.path.join(work, "revision.json"))
    expr = load_expressions(folder)
    rows = []
    for ph in photos:
        name = os.path.basename(ph.path)
        a = (analysis.get(name) or {}).get("data") or {}
        r = review.get(name) if isinstance(review.get(name), dict) else {}
        thumb = os.path.join(work, name + ".thumb.jpg")
        prev = a.get("preview_path") or ""
        ex = expr.get(name) or {}
        rows.append({
            "name": name, "path": ph.path, "stem": ph.name, "analyzed": bool(a),
            "thumb": thumb if os.path.isfile(thumb) else "",
            "preview": prev if prev and os.path.isfile(prev) else "",
            "sharp": float(a.get("sharp", 0) or 0), "face_sharp": float(a.get("face_sharp", 0) or 0),
            "eyes_open": float(a.get("eyes_open", 1.0) if a.get("eyes_open") is not None else 1.0),
            "faces": int(a.get("faces", 0) or 0), "dhash": int(a.get("dhash", 0) or 0),
            "warn": a.get("warn") or "", "fix": list(a.get("fix") or []),
            "keep": r.get("keep") if "keep" in r else None, "reason": r.get("reason") or "",
            "events_fav": bool(r.get("fav")),
            "expr": ex.get("faces") if ex.get("sig") == _sig(ph.path) else None,
            "marks": RT.read(ph.path),
        })
    return rows


# ------------------------------------------------------------------ recomendar (solo propone)

def _ham(a: int, b: int) -> int:
    return bin((a ^ b) & ((1 << 64) - 1)).count("1")


def bursts(rows: list[dict]) -> list[list[int]]:
    """Grupos de fotos seguidas casi iguales (dHash), por índice en `rows`; solo los de 2 o más."""
    groups, cur = [], []
    prev = None
    for i, r in enumerate(rows):
        if not r["analyzed"] or not r["dhash"]:
            prev = None
            if len(cur) > 1:
                groups.append(cur)
            cur = []
            continue
        if prev is not None and _ham(prev, r["dhash"]) <= BURST_BITS:
            cur.append(i)
        else:
            if len(cur) > 1:
                groups.append(cur)
            cur = [i]
        prev = r["dhash"]
    if len(cur) > 1:
        groups.append(cur)
    return groups


def face_summary(faces) -> dict | None:
    """Expresión de la foto: la sonrisa mayor y los avisos de cualquiera de las caras que se pudieron leer."""
    good = [f for f in (faces or []) if isinstance(f, dict)]
    if not good:
        return None
    issues = list(dict.fromkeys(i for f in good for i in f.get("issues", [])))
    return {"faces": len(good), "smile": max(f.get("smile", 0) for f in good),
            "eyes": min(f.get("eyes", 1) for f in good), "issues": issues}


def _rank(values: list[float]) -> list[float]:
    """Percentil de cada valor dentro de la sesión (0 = la peor, 1 = la mejor)."""
    n = len(values)
    if n <= 1:
        return [1.0] * n
    order = sorted(range(n), key=lambda i: values[i])
    out = [0.0] * n
    for pos, i in enumerate(order):
        out[i] = pos / (n - 1)
    return out


def recommend(rows: list[dict]) -> dict:
    """{foto: {"score" 0..1 | None, "tier", "why": [motivos a favor], "issues": [en contra], "burst"}}.
    Relativo a la sesión. No modifica nada."""
    import eyes
    import engine as E
    idx = [i for i, r in enumerate(rows) if r["analyzed"]]
    sharp = [rows[i]["face_sharp"] if rows[i]["faces"] and rows[i]["face_sharp"] > 0 else rows[i]["sharp"]
             for i in idx]
    rank = dict(zip(idx, _rank(sharp)))
    out = {}
    for i, r in enumerate(rows):
        if not r["analyzed"]:
            out[r["name"]] = {"score": None, "tier": "unknown", "why": [],
                              "issues": ["Sin analizar: analízala en EVENTS para ver la recomendación"], "burst": None}
            continue
        why, issues = [], []
        sc = 0.45 * rank[i]
        if rank[i] >= 0.75:
            why.append("De las más nítidas de la sesión" + (" (la cara)" if r["faces"] else ""))
        elif rank[i] <= 0.2:
            issues.append("De las menos nítidas de la sesión")
        ex = face_summary(r["expr"])
        eyes_open = ex["eyes"] if ex else r["eyes_open"]
        sc += 0.25 * max(0.0, min(1.0, eyes_open))
        if ex:
            bad = [eyes.EXPR_ISSUES[k] for k in ex["issues"] if k in eyes.EXPR_ISSUES]
            issues += bad
            sc += 0.2 * (0.0 if bad else 1.0)
            if ex["smile"] >= eyes.EXPR_SMILE:
                why.append("Sonrisa")
            elif not bad:
                why.append("Expresión sin avisos")
        else:
            sc += 0.1   # sin leer la expresión: neutro
            if eyes_open < eyes.THRESHOLD:
                issues.append("Ojos quizá cerrados")
        if r["keep"] is False:
            issues.append("Events la descartaría" + (f" ({r['reason']})" if r["reason"] else ""))
        else:
            sc += 0.1
        if r["warn"]:
            issues.append(r["warn"])
        for f in r["fix"]:
            if f in E.FIX_LABELS:
                issues.append("Para reparar con IA: " + E.FIX_LABELS[f])
        if r["events_fav"]:
            why.append("Favorita en Events")
        out[r["name"]] = {"score": sc, "tier": "", "why": why, "issues": issues, "burst": None}
    for g in bursts(rows):
        best = max(g, key=lambda i: out[rows[i]["name"]]["score"])
        for i in g:
            rec = out[rows[i]["name"]]
            rec["burst"] = {"size": len(g), "best": rows[best]["name"]}
            if i == best:
                rec["why"].append(f"La mejor de {len(g)} parecidas")
            else:
                rec["score"] -= 0.15
                rec["issues"].append(f"Hay una parecida mejor: {rows[best]['name']}")
    for name, rec in out.items():
        if rec["score"] is None:
            continue
        rec["score"] = round(max(0.0, min(1.0, rec["score"])), 3)
        severe = any(x.startswith(("Ojos", "Events la descartaría")) for x in rec["issues"])
        if rec["score"] >= PICK_SCORE and not rec["issues"]:
            rec["tier"] = "pick"
        elif rec["score"] < WEAK_SCORE or severe:
            rec["tier"] = "weak"
        else:
            rec["tier"] = "maybe"
    return out


def matches(row: dict, rec: dict, key: str) -> bool:
    m = row["marks"]
    return {"all": True, "pick": rec["tier"] == "pick", "maybe": rec["tier"] == "maybe",
            "weak": rec["tier"] == "weak", "picked": m["flag"] == 1, "rejected": m["flag"] == -1,
            "stars3": m["rating"] >= 3, "client": m["client"],
            "unrated": not m["rating"] and not m["flag"],
            "issues": bool(face_summary(row["expr"]) and face_summary(row["expr"])["issues"])}.get(key, True)


def counts(rows: list[dict], recs: dict) -> dict:
    return {k: sum(1 for r in rows if matches(r, recs[r["name"]], k)) for k in FILTERS}


def picked_count(folder: str) -> int:
    """Fotos elegidas (⚑) en la carpeta, contadas en los ajustes de Studio sin abrir las fotos."""
    d = os.path.join(folder, ".phootflow", "studio")
    try:
        names = [n for n in os.listdir(d) if n.endswith(".json")]
    except OSError:
        return 0
    n = 0
    for name in names:
        if RT.clean(_json(os.path.join(d, name)))["flag"] == 1:
            n += 1
    return n


# ------------------------------------------------------------------ valorar (reversible)

def set_marks(rows: list[dict], **marks) -> list:
    """Aplica la valoración a las filas dadas. Devuelve lo necesario para `undo`."""
    entries = []
    for r in rows:
        entries.append((r["path"], RT.write(r["path"], **marks)))
        r["marks"] = RT.read(r["path"])
    return entries


def accept_suggestions(rows: list[dict], recs: dict) -> list:
    """Marca como elegidas (⚑) las sugeridas para elegir que el fotógrafo aún no ha valorado ni marcado."""
    todo = [r for r in rows if recs.get(r["name"], {}).get("tier") == "pick"
            and not r["marks"]["flag"] and not r["marks"]["rating"]]
    return set_marks(todo, flag=1)


def undo(entries: list, rows: list[dict] | None = None) -> None:
    for path, before in reversed(entries):
        RT.restore(path, before)
    for r in rows or []:
        r["marks"] = RT.read(r["path"])


# ------------------------------------------------------------------ expresión (en un hilo)

def _image_for(row: dict):
    """Imagen RGB 0..1 donde leer las caras: la vista previa de Events o, si no es RAW, la propia foto
    reducida. None si no hay ninguna (RAW sin analizar)."""
    import cv2
    import numpy as np
    import engine as E
    src = row["preview"] or ("" if E.is_raw(row["path"]) else row["path"])
    if not src:
        return None
    flag = cv2.IMREAD_COLOR if src == row["preview"] else cv2.IMREAD_REDUCED_COLOR_2
    try:
        data = np.fromfile(src, np.uint8)
        bgr = cv2.imdecode(data, flag)
    except (OSError, ValueError):
        bgr = None
    if bgr is None:
        return None
    return bgr[..., ::-1].astype(np.float32) / 255.0


def default_scorer(rgb01):
    """Expresiones de las caras con el FaceLandmarker (`engine.setup_eyes` antes)."""
    import eyes
    import engine as E
    return eyes.face_expressions(rgb01, E.faces_raw_shared(rgb01))


def analyze_expressions(folder: str, rows: list[dict], scorer=None, progress=None, cancel=lambda: False,
                        force: bool = False) -> dict:
    """Lee la expresión de las fotos que no la tienen (o han cambiado) y la guarda. Devuelve
    {"done", "skipped" (sin imagen donde mirar), "cached"}. `scorer(rgb01) -> [expresión | None]`."""
    scorer = scorer or default_scorer
    data = load_expressions(folder)
    rep = {"done": 0, "skipped": 0, "cached": 0}
    last = time.time()
    for n, r in enumerate(rows):
        if cancel():
            break
        sig = _sig(r["path"])
        old = data.get(r["name"])
        if not force and old and old.get("sig") == sig:
            r["expr"] = old.get("faces")
            rep["cached"] += 1
        else:
            img = _image_for(r)
            if img is None:
                rep["skipped"] += 1
            else:
                faces = [f if isinstance(f, dict) else None for f in (scorer(img) or [])]
                data[r["name"]] = {"sig": sig, "faces": faces}
                r["expr"] = faces
                rep["done"] += 1
        if progress:
            progress(n + 1, len(rows))
        if time.time() - last > 5:
            save_expressions(folder, data)
            last = time.time()
    save_expressions(folder, data)
    return rep
