"""Lo que enseñan las capturas y las pruebas de CINEMATICS y ENGINEERING, dibujado aquí: `demo` = un frasco de muestra en una escena de Render; `gearbox` = un
reductor de dos ruedas de Forms. Las capturas: `python tools/capturas.py cinematics` y `… engineering`."""
import math


def lathe(profile, n: int = 96):
    """Una pieza de torno: [(radio, alto)] en mm, con sus cantos vivos."""
    import numpy as np
    from render3d import scene as SC
    pos, nrm, uv, tri = [], [], [], []
    for (r0, y0), (r1, y1) in zip(profile, profile[1:]):
        d = math.hypot(r1 - r0, y1 - y0) or 1
        nr, ny, base = (y1 - y0) / d, (r0 - r1) / d, len(pos)
        for i in range(n + 1):
            a = 2 * math.pi * i / n
            c, s = math.cos(a), math.sin(a)
            for r, y in ((r0, y0), (r1, y1)):
                pos.append((r * s, y, r * c))
                nrm.append((nr * s, ny, nr * c))
                uv.append((i / n, y / 100))
        for i in range(n):
            k = base + 2 * i
            tri += [(k, k + 2, k + 3), (k, k + 3, k + 1)]
    return SC.prim(np.array(pos), np.array(tri), np.array(nrm), np.array(uv))


def demo(cfg: str) -> dict:
    """Un frasco y su caja en un pedestal, con luz de producto y dos cámaras: una escena de RENDER guardada."""
    import numpy as np
    from render3d import lights as LT
    from render3d import scene as SC
    from render3d import scene_doc as SD
    from render3d import shots as SH
    doc = SD.new_doc("Frasco Alba")
    blobs = SD.STORE.blobs(cfg, doc["id"])
    sc = SC.new_scene()

    def put(prim, name, at, **mat):
        prim["mat"] = SC.add_material(sc, SC.material(name=name, **mat))
        m = np.eye(4)
        m[:3, 3] = at
        SC.add_object(sc, prim, name, m)
    put(lathe([(0, 0), (120, 0), (120, 38), (118, 40), (0, 40)]), "Pedestal", (0, 0, 0), color="#C9B7A6", roughness=.8)
    put(lathe([(0, 0), (30, 0), (33, 3), (33, 78), (28, 88), (12, 92), (12, 100), (0, 100)]), "Frasco", (-28, 40, 10), color="#2F7F6B", roughness=.12, metallic=0.0)
    put(lathe([(0, 0), (15, 0), (15, 30), (13, 32), (0, 32)]), "Tapón", (-28, 138, 10), color="#D9B36A", roughness=.25, metallic=1.0)
    put(lathe([(0, 0), (22, 0), (22, 52), (20, 54), (0, 54)]), "Bálsamo", (52, 40, 38), color="#E8E2D6", roughness=.45)
    put(lathe([(0, 0), (22.6, 0), (22.6, 14), (21, 16), (0, 16)]), "Tapa del bálsamo", (52, 94, 38), color="#D9B36A", roughness=.25, metallic=1.0)
    SD.add_scene(doc, sc, blobs)
    now, _n = SD.resolve(doc, blobs)
    LT.apply(doc, now, blobs, "product")
    now, _n = SD.resolve(doc, blobs)
    a = SH.new(now, "General", [1920, 1080], 50)
    c = SH.camera(a)
    c.yaw, c.pitch = -32, 14
    a["view"] = c.state()
    b = SH.new(now, "Detalle", [1920, 1080], 85)
    c = SH.camera(b)
    c.yaw, c.pitch, c.dist, c.target = 28, 8, c.dist * .5, np.array([-24, 120, 10.0])
    b["view"], b["fstop"] = c.state(), 2.8
    SH.add(doc, a)
    SH.add(doc, b)
    SD.STORE.save(cfg, doc)
    return doc


def gearbox(cfg: str) -> dict:
    """Un ensamblaje de FORMS de muestra: piñón de 20 dientes, rueda de 48 con una palanca fija a ella, y un tope en su camino."""
    from forms import assembly as A
    from forms import doc as D
    from forms import engine as E
    from forms import gear_asm as GA
    from forms import gear_pair as GP
    from forms import store as ST
    from tests.test_forms_combine import box
    eng = E.Engine(test=True)
    try:
        s = A.Assembly(eng, cfg)
        s.doc["name"] = "Reductor"

        def piece(name, color, *b, **k):
            d = D.new_form(name)
            box(D.first(d), *b, **k)
            D.first(d)["color"] = color
            ST.STORE.save(cfg, d)
            return s.add_form(d["id"])
        (small, big), _j = s.change("Engranajes", lambda d: GA.add_pair(cfg, d, s.folder, {**GP.fresh("spur"), "z2": 48}))
        x = next(c for c in s.doc["copies"] if c["id"] == big)["m"][3]
        names = {}
        for name, color, b, z in (("Palanca", "#d8a13a", (x - 9, -9, 109, 18, 8), 26.0), ("Tope", "#c8553d", (x + 45, -88, 14, 14, 52), -12.0), ("Base", "#3f4656", (-40, -100, 250, 200, 8), -20.0)):
            names[name] = piece(name, color, *b, z=z)
        s.join("fixed", {"copy": big}, {"copy": names["Palanca"]})
        s.join("fixed", {"copy": names["Base"]}, {"copy": names["Tope"]})
        s.change("Quieta", lambda d: A.item(d, "copies", names["Base"]).update(fixed=True))
        A.STORE.save(cfg, s.doc)
        return s.doc
    finally:
        eng.close()
