"""«Hacer un vídeo» con lo que ya tienes: qué fotos y vídeos hay en una sesión de Events y cómo se reparte el tiempo. Sin Qt.

De la sesión solo se lee; las descartadas no salen. De cada foto se usa la editada (Entrega) si está hecha. El resultado es un montaje
normal: todo se cambia después."""
from __future__ import annotations

import json
import os
from fractions import Fraction as F

import video.media as MD
import video.model as M
import video.ops as O

MIN_PHOTO = F(4, 5)         # s: menos no da tiempo a verla
VIDEO_WEIGHT = 2            # un vídeo, el doble que una foto


def _json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def sessions(cfg: str) -> list[str]:
    """Las sesiones de Events que conoce Library y siguen en su sitio, la más reciente primero."""
    from library import modules as LM
    out = []
    for d in LM.known_sessions(cfg):
        try:
            out.append((os.path.getmtime(os.path.join(LM.session_out(d), ".phootflow")), d))
        except OSError:
            pass
    return [d for _t, d in sorted(out, reverse=True)]


def from_session(folder: str) -> list[dict]:
    """[{path, name, kind, fav, thumb}] en el orden de la toma: fotos no descartadas y los vídeos de la carpeta."""
    import engine as E
    from library import modules as LM
    out = LM.session_out(folder)
    work = os.path.join(out, ".phootflow")
    review, info, items = _json(os.path.join(work, "revision.json")), _json(os.path.join(work, "analisis.json")), []
    for ph in E.list_photos(folder):
        base = os.path.basename(ph.path)
        r = review.get(base) or {}
        if r.get("keep") is False or (r.get("live") or {}).get("out"):
            continue
        done = [p for p in (os.path.join(out, E.DELIVERY_DIR, d, ph.name + ".jpg") for d in (E.COLOR_DIR, E.BW_DIR)) if os.path.isfile(p)]
        small = os.path.join(work, base + ".thumb.jpg")
        items.append({"path": done[0] if done else ph.path, "name": base, "kind": "photo", "fav": bool(r.get("fav")),
                      "when": str((info.get(base) or {}).get("when") or ""), "thumb": done[0] if done else small if os.path.isfile(small) else ""})
    for n in sorted(os.listdir(folder)):
        p = os.path.join(folder, n)
        if MD.kind_of(p) == "video" and os.path.isfile(p):
            items.append({"path": p, "name": n, "kind": "video", "fav": False, "when": _stamp(MD._video_taken(p)), "thumb": ""})
    return sorted(items, key=lambda i: (not i["when"], i["when"][:19], i["name"].lower()))


def _stamp(t: float | None) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(t).isoformat() if t else ""


def share(kinds: list[tuple[str, F]], seconds: F, rate: F) -> list[F]:
    """Cuánto dura cada uno para que sumen `seconds`: a partes iguales, los vídeos el doble y sin pasarse de lo que duran. Si no caben a
    `MIN_PHOTO`, el vídeo sale más largo."""
    weight = [VIDEO_WEIGHT if k == "video" else 1 for k, _d in kinds]
    top = [d if k == "video" else None for k, d in kinds]
    got: list = [None] * len(kinds)
    left, w = seconds, sum(weight)
    while w:                                                       # lo que le sobra a un vídeo corto, a los demás
        short = [i for i, g in enumerate(got) if g is None and top[i] is not None and top[i] <= left * weight[i] / w]
        if not short:
            break
        for i in short:
            got[i] = top[i]
        left, w = max(F(0), seconds - sum(g for g in got if g is not None)), sum(x for x, g in zip(weight, got) if g is None)
    each = max(MIN_PHOTO, left / w) if w else F(0)
    out, carry = [], F(0)
    for i, g in enumerate(got):                                    # en imágenes enteras, sin perder el resto por el camino
        d = (each * weight[i] if g is None else g)
        if top[i] is not None:
            d = min(d, top[i])
        n = max(1, round((d + carry) * rate))
        if top[i] is not None:
            n = max(1, min(n, int(top[i] * rate)))
        out.append(n / rate)
        carry += d - out[-1]
    return out


def make(recs: list[dict], seconds, name: str = "", fmt: str = "16:9") -> dict:
    """Un proyecto nuevo con esos archivos, en ese orden. De un vídeo largo se coge el centro. `seconds` None = 4 s por foto y los vídeos
    enteros."""
    doc = M.new_project(name, fmt)
    seen = [r for r in recs if r["kind"] != "audio"]
    fps = next((M.fps_near(float(r.get("fps") or 0)) for r in seen if r["kind"] == "video"), doc["fps"])
    doc["fps"] = fps
    durs = share([(r["kind"], F(r["duration"])) for r in seen], F(seconds), M.fps_of(doc)) if seconds else [None] * len(seen)
    for r, d in zip(seen, durs):
        mid = O.add_media(doc, r)
        pos = M.snap(doc, max(F(0), (F(r["duration"]) - d) / 2)) if d and r["kind"] == "video" else F(0)
        O.add_clip(doc, mid, None, d, pos)
        doc["fps"] = fps
    for r in recs:
        if r["kind"] == "audio":
            O.add_sound(doc, O.add_media(doc, r), F(0))
    return doc
