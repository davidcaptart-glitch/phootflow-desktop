"""Un personaje inventado para las pruebas de SCULPT: «Brote», un duende de huerto. Dibujado en capas, sin nada de nadie."""
from __future__ import annotations

import math

import vector_geom as VG
import vector_model as VM

W, H = 900.0, 1200.0


def _smooth(pts, closed=True) -> list[dict]:
    """Una curva suave que pasa por los puntos."""
    n, out = len(pts), []
    for i, (x, y) in enumerate(pts):
        (ax, ay), (bx, by) = pts[(i - 1) % n if closed else max(i - 1, 0)], pts[(i + 1) % n if closed else min(i + 1, n - 1)]
        dx, dy = (bx - ax) / 6, (by - ay) / 6
        out.append({"p": [x, y], "i": [x - dx, y - dy], "o": [x + dx, y + dy]})
    return [{"nodes": out, "closed": closed}]


def fill(c, **kw):
    return VM.style(fill=c, stroke=None, **kw)


def line(c, w):
    return VM.style(fill=None, stroke=c, stroke_w=w, cap="round", join="round")


def layer(name, *nodes):
    return VM.group(list(nodes), name=name, layer=True)


def character() -> dict:
    """El dibujo de frente. Brazo, pierna, ojo, ceja y mejilla están dibujados una vez: el otro sale por simetría."""
    d = VM.new_document(W, H, "Brote")
    leaf = _smooth([(450, 40), (505, 120), (500, 200), (450, 250), (400, 200), (395, 120)])
    side = _smooth([(470, 235), (540, 150), (640, 130), (610, 215), (540, 260)])
    head = _smooth([(450, 210), (585, 240), (660, 350), (640, 480), (550, 560), (450, 580), (350, 560), (260, 480), (240, 350), (315, 240)])
    body = _smooth([(450, 540), (560, 580), (625, 720), (640, 860), (560, 950), (450, 970), (340, 950), (260, 860), (275, 720), (340, 580)])
    stripes = [VM.path(_smooth([(230, y), (450, y + 34), (670, y)], False), line("#F4E3B2", 30), "Raya") for y in (660, 760, 860)]
    for s in stripes:
        s["clip"] = True
    jersey = VM.path(body, fill("#2F8F6B"), "Jersey")
    arm = VM.path(_smooth([(330, 640), (230, 700), (165, 800)], False), line("#2F8F6B", 84), "Manga")
    leg = VM.path(_smooth([(375, 930), (365, 1010), (362, 1075)], False), line("#7A4A2B", 104), "Pierna")
    boot = VM.path(_smooth([(300, 1090), (350, 1050), (430, 1068), (440, 1140), (370, 1160), (270, 1160), (250, 1125)]), fill("#C8452F"), "Bota")
    ear = VM.path(_smooth([(285, 330), (190, 260), (120, 270), (160, 370), (270, 430)]), fill("#A9D27A"), "Oreja")
    pocket = [{"nodes": [VM.corner(395, 800), VM.corner(505, 800), VM.corner(505, 850), VM.corner(450, 900), VM.corner(395, 850)], "closed": True}]
    buckle = VM.path(VG.ellipse_subs(450, 600, 62, 46) + VG.ellipse_subs(450, 600, 30, 20), fill("#E9B23C", fill_rule="evenodd"), "Broche")
    d["root"]["children"] = [
        layer("Pierna", leg), layer("Bota", boot), layer("Oreja", ear), layer("Cuerpo", jersey, *stripes),
        layer("Bolsillo", VM.path(pocket, fill("#E9B23C"), "Bolsillo")), layer("Brazo", arm),
        layer("Mano", VM.ellipse(150, 838, 52, 56, fill("#A9D27A"), "Mano")), layer("Cabeza", VM.path(head, fill("#A9D27A"), "Cabeza")),
        layer("Brote", VM.path(side, fill("#5FA83B"), "Hoja"), VM.path(leaf, fill("#6FBF44"), "Hoja")),
        layer("Broche", buckle),
        layer("Mejilla", VM.ellipse(315, 460, 40, 26, fill("#E88F6A"), "Mejilla")),
        layer("Ojo", VM.ellipse(362, 385, 34, 44, fill("#FFFFFF"), "Blanco"), VM.ellipse(368, 392, 19, 26, fill("#22252B"), "Pupila")),
        layer("Ceja", VM.path(_smooth([(315, 318), (355, 298), (400, 312)], False), line("#3F6B2A", 16), "Ceja")),
        layer("Nariz", VM.ellipse(450, 440, 36, 30, fill("#8FBC60"), "Nariz")),
        layer("Boca", VM.path(_smooth([(385, 500), (450, 528), (515, 500)], False), line("#6B2F2A", 13), "Boca")),
    ]
    return VM.normalize(d)


SCALE = 180.0 / H                                    # 18 cm de alto

# Lo que decide quien esculpe: ni esto ni nada parecido sale del dibujo.
RECIPES = {
    "Pierna": {"mirror": 0.0, "thickness": 17}, "Bota": {"mirror": 0.0, "thickness": 24, "depth": 4, "back": 0.8},
    "Oreja": {"mirror": 0.0, "thickness": 7, "inflate": 0.7}, "Cuerpo": {"thickness": 48},
    "Bolsillo": {"thickness": 3, "inflate": 0.25}, "Brazo": {"mirror": 0.0, "thickness": 14, "depth": 3, "seat": "plane"},
    "Mano": {"mirror": 0.0, "thickness": 15, "depth": 4, "seat": "plane"}, "Cabeza": {"thickness": 54, "seat": "plane", "depth": 2},
    "Brote": {"thickness": 9, "inflate": 0.8, "seat": "plane"}, "Broche": {"thickness": 4, "seat": "surface", "depth": 1},
    "Mejilla": {"mirror": 0.0, "thickness": 2.4}, "Ojo": {"mirror": 0.0, "thickness": 6}, "Ceja": {"mirror": 0.0, "thickness": 3.6, "depth": 0.6},
    "Nariz": {"thickness": 13, "depth": 1}, "Boca": {"thickness": 2.4},
}


def model(folder: str, detail: float | None = None):
    """El personaje guardado como dibujo en `folder`, traído a SCULPT y con sus recetas."""
    import os

    from sculpt import doc as D
    from sculpt import source as S
    path = os.path.join(folder, "brote" + VM.EXT)
    VM.save(character(), path)
    d = S.read(path, SCALE)
    doc, tex = D.from_drawing(d, "Brote")
    if detail:
        doc["detail"] = detail
    for p in doc["parts"]:
        r = dict(RECIPES[p["name"]])
        for k in ("thickness", "inflate", "back"):
            if k in r:
                p["recipe"][k] = r.pop(k)
        p.update(r)
    doc = D.normalize(doc)
    return D.Model(doc, tex), d


def ids(m) -> dict:
    return {p["name"]: p["id"] for p in m.doc["parts"]}


def circle(r, c=(0.0, 0.0), n=120):
    return [[c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)] for k in range(n)]
