"""«Llevar a Montar»: un proyecto de VIDEO normal con los cambios ya puestos, sin Qt. Cada plano es un trozo de su cámara, así que se puede alargar, mover o
cambiar; los rótulos son textos y el sonido, la mezcla. Lo que no es una cámara sola (un cartel, dos a la vez) sale del programa grabado.

Todos los archivos empiezan en el mismo instante: el corte va en la misma imagen en todos."""
from __future__ import annotations

import os
from fractions import Fraction as F

import broadcast.finish as FI
import broadcast.plato as P

STYLE = {"font": "Arial", "size": 4.6, "color": "#FFFFFF", "x": .06, "y": .84, "align": "left", "shadow": True}


def shots(rows: list[dict], n: int) -> list[tuple[int, int, str]]:
    """(principio, final, escena), seguidos y sin huecos, de los cambios apuntados."""
    at: dict[int, str] = {}
    for r in rows:
        if r.get("scene") and 0 <= int(r.get("f", -1)) < n:
            at[int(r["f"])] = r["scene"]
    ks = sorted(at)
    out: list[list] = []
    for a, b in zip(ks, [*ks[1:], n]):
        if out and out[-1][2] == at[a]:
            out[-1][1] = b
        else:
            out.append([a, b, at[a]])
    return [tuple(x) for x in out]


def titles(rows: list[dict], n: int) -> list[tuple[int, int, str]]:
    out, on, at = [], "", 0
    for r in [*rows, {"f": n, "title": ""}]:
        if "title" in r:
            f = min(n, int(r["f"]))
            if on and f > at:
                out.append((at, f, on))
            on, at = r["title"], f
    return out


def project(rec: dict) -> dict:
    """`rec` = la ficha de `finish` con su carpeta. Lanza `VideoError` si falta el programa."""
    import video.media as MD
    import video.model as M
    import video.ops as O
    folder, p, rows = rec["folder"], P.normalize(rec["plato"]), FI.changes(rec["folder"])
    doc = M.new_project(rec.get("name") or "Grabación", "16:9", str(rec["fps"]))
    ids, long = {}, {}
    for f in rec["files"]:
        path = os.path.join(folder, f["file"])
        if f["kind"] not in ("program", "cam", "mix") or not os.path.exists(path):
            continue
        r = MD.probe(path)
        if f["kind"] == "mix":
            import wave
            with wave.open(path) as w:
                r["duration"] = F(w.getnframes(), w.getframerate())
        ids[f["kind"], f["id"]] = m = O.add_media(doc, r)
        long[m] = int(doc["media"][m]["duration"] * rec["fps"] + F(1, 100))
    prog = ids.get(("program", ""))
    if prog is None:
        raise M.VideoError("No se encuentra el programa grabado: puede que la carpeta se haya movido.")
    n, d = long[prog], F(1, rec["fps"])
    apart = any(k == "cam" for k, _i in ids)
    burned = []                                                    # donde se ve el programa, el rótulo ya va pintado
    for a, b, scene in shots(rows, n) if apart else ():
        s = P.scene(p, scene)
        m = ids.get(("cam", s["cams"][0])) if s and s["kind"] == "cam" else None
        if m is None or long[m] < b:
            m = prog
            burned.append((a, b))
        O.add_clip(doc, m, dur=(b - a) * d, pos=a * d)
    if not M.main_track(doc)["clips"]:
        O.add_clip(doc, prog)
        burned = [(0, n)]
    mix = ids.get(("mix", ""))
    if mix:
        O.add_sound(doc, mix, F(0), "voice", dur=n * d)
        M.main_track(doc)["mute"] = True                           # el del programa es el mismo: no puede sonar dos veces
    for a, b, i in titles(rows, n):
        t = next((t for t in p["titles"] if t["id"] == i), None)
        for x, y in _outside(a, b, burned) if t else ():
            if y - x >= rec["fps"] // 2:
                O.add_title(doc, "\n".join(s for s in (t["a"], t["b"]) if s), x * d, (y - x) * d, STYLE)
    return doc


def _outside(a: int, b: int, holes: list) -> list[tuple[int, int]]:
    out = []
    for x, y in sorted(holes):
        if y <= a or x >= b:
            continue
        if x > a:
            out.append((a, x))
        a = max(a, y)
    return [*out, (a, b)] if a < b else out
