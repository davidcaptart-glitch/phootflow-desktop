"""La hoja del personaje (sin ventanas): sus posturas, sus caras, sus colores y, si hay algo pintado, tu dibujo.

Es un documento de VECTOR aparte, que se rehace cada vez; nunca lleva guías."""
from __future__ import annotations

import copy

import vector_model as VM
from illustration import anatomy as AN
from illustration import face as F
from illustration import figure as FG
from illustration import scene as SC
from illustration.ink import INK, box, mix

W, H = 2970.0, 2100.0         # A4 apaisado: 10 px por mm
GAP = 90.0
MAX_POSES, MAX_FACES = 5, 6


def clean(s: dict | None) -> dict:
    """{poses: [id o postura], moods: [gesto], colors, drawing}."""
    s = s if isinstance(s, dict) else {}
    ids = {p["id"] for p in AN.poses()}
    ps = [p if isinstance(p, str) else AN.clean_pose(p) for p in (s.get("poses") if isinstance(s.get("poses"), list) else
                                                                 ["de-pie", "saludar", "andar", "correr"])
          if isinstance(p, dict) or p in ids]
    ms = [m for m in (s.get("moods") if isinstance(s.get("moods"), list) else ["normal", "risa", "sorpresa", "enfado", "dormida"])
          if m in F.MOODS]
    return {"poses": ps[:MAX_POSES], "moods": list(dict.fromkeys(ms))[:MAX_FACES], "colors": bool(s.get("colors", True)),
            "drawing": bool(s.get("drawing", True))}


def _label(txt: str, x: float, y: float, size=42.0, weight=400, align="center") -> dict:
    return VM.text(txt, x, y, VM.style(fill=INK if weight > 500 else "#5B6070"), "", size=size, weight=weight, align=align)


def build(name: str, char: dict | None, sheet: dict, drawing: str = "") -> dict:
    """`drawing` = PNG sin fondo de lo que hay en el lienzo; se pone el primero si se pide."""
    import vector_geom as VG
    s = clean(sheet)
    vd = VM.new_document(W, H, name)
    vd["artboards"][0].update(name="Hoja del personaje", bg=SC.PAPER)
    title = VM.group([_label(name, GAP, 150, 76, 700, "left")], "Título", layer=True)
    row, h = [], 1050.0
    floor = 1370.0
    figs = []
    if char:
        for p in s["poses"]:
            pose = AN.pose_by(p) if isinstance(p, str) else p
            c = dict(copy.deepcopy(char), pose=AN.clean_pose(pose))
            g = FG.draw(c, h, 0, 0, pose["name"] or "Mi postura")
            figs.append((g, _box(g)))
    if drawing and s["drawing"]:
        from PIL import Image
        with Image.open(drawing) as im:
            iw, ih = im.size
            x0, y0, x1, y1 = (im.getchannel("A").getbbox() if "A" in im.getbands() else None) or (0, 0, iw, ih)
        k = (h * 1.05) / (y1 - y0)                                 # del alto de lo dibujado, no del papel vacío de alrededor
        g = VM.group([VM.image(drawing, -(x0 + x1) / 2 * k, -y1 * k, iw * k, ih * k, "Mi dibujo")], "Mi dibujo")
        figs.insert(0, (g, (-(x1 - x0) * k / 2, -(y1 - y0) * k, (x1 - x0) * k / 2, 0)))
    if figs:                                                       # en fila, todos a la misma escala, para que quepan
        total = sum(b[2] - b[0] for _g, b in figs)
        room = W - 2 * GAP - 50 * (len(figs) - 1)
        tall = max(b[3] - b[1] for _g, b in figs)
        k = min(1.0, room / total, (floor - 230) / tall)
        gap = (W - 2 * GAP - total * k) / max(1, len(figs))
        x = GAP + gap / 2
        floor = (230 + 1370 + tall * k) / 2                        # la fila, centrada en su hueco
        for g, b in figs:
            g["transform"] = VG.mul([k, 0, 0, k, x - b[0] * k, floor], g["transform"])
            row += [g, _label(g["name"], x + (b[2] - b[0]) * k / 2, floor + 84)]
            x += (b[2] - b[0]) * k + gap
    faces = []
    if char:
        for i, m in enumerate(s["moods"]):
            c = dict(copy.deepcopy(char), face=dict(F.clean(char["face"]), mood=m, amount=1.0, yaw=0.0, pitch=0.0))
            c["look"]["with"] = [e for e in c["look"]["with"] if e in ("gafas", "barba")]
            x = GAP + 170 + i * 330
            head = FG.draw_head(c, 270, x, 1770)
            low = VG.node_bbox(head)[3]                            # el pelo largo no pisa el nombre
            faces += [head, _label(F.MOODS[m][0], x, max(2030, low + 40))]
    cols = []
    if char and s["colors"]:
        cs = FG.colors(char["look"], char["style"])
        x0 = W - GAP - len(cs) * 118
        if s["moods"]:
            x0 = max(x0, GAP + 170 + len(s["moods"]) * 330 - 100)
        step = min(118, (W - GAP - x0) / len(cs))
        for i, (_k, n, c) in enumerate(cs):
            cols += [box(x0 + i * step, 1690, step - 18, step - 18, 20, c, 3, n, mix(c, "#000000", .3)),
                     _label(n, x0 + i * step + (step - 18) / 2, 1690 + step + 26, 28)]
    vd["root"]["children"] = [title] + [VM.group(k, n, layer=True) for k, n in ((row, "Posturas"), (faces, "Caras"), (cols, "Colores")) if k]
    return VM.normalize(vd)


def _box(g: dict) -> tuple:
    """Lo que ocupa un grupo suelto, con la línea."""
    import vector_geom as VG
    d = VM.new_document(10, 10, "")
    d["root"]["children"] = [VM.group([g], "x", layer=True)]
    b = VG.visual_bbox(d, g["id"])
    return tuple(b)
