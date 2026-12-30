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


FIGURE = {"hips": (0, 910, 0), "chest": (0, 1230, 0), "neck": (0, 1450, 0), "head": (0, 1590, 8), "s": (185, 1400, 0), "e": (300, 1150, -10), "h": (385, 915, 20),
          "p": (90, 880, 0), "k": (100, 480, 8), "a": (105, 80, -10), "t": (110, 40, 130)}


def person(sc, name: str = "Nico", size: float = 22) -> str:
    """Una figura de pie, de una sola pieza, con la ropa por colores (cada color, un trozo de la malla que comparte sus bordes)."""
    import manifold3d as MF
    import numpy as np
    from render3d import scene as SC
    ball = lambda at, r: MF.Manifold.sphere(r, 40).translate([float(v) for v in at])
    link = lambda a, b, ra, rb: MF.Manifold.batch_hull([ball(a, ra), ball(b, rb)])
    j = {k: np.array(v, float) for k, v in FIGURE.items()}
    all_ = [link(j["hips"], j["chest"], 135, 165), link(j["chest"], j["neck"] - [0, 60, 0], 160, 90), link(j["neck"] - [0, 40, 0], j["head"], 58, 60), link(j["head"], j["head"] + [0, 70, 0], 105, 112)]
    for s in (1, -1):
        q = {k: v * [s, 1, 1] for k, v in j.items()}
        all_ += [link(q["s"], q["e"], 72, 52), link(q["e"], q["h"], 50, 40), link(q["h"], q["h"] + [s * 20, -70, 10], 48, 38), link(q["p"], q["k"], 100, 68), link(q["k"], q["a"], 66, 48),
                 link(q["a"] - [0, 20, 0], q["t"], 56, 40)]
    m = MF.Manifold.batch_boolean(all_, MF.OpType.Add).refine_to_length(size).to_mesh()
    pos, tri = np.array(m.vert_properties)[:, :3].astype(float), np.array(m.tri_verts).astype(np.int64)
    c = pos[tri].mean(1)
    x, y = np.abs(c[:, 0]), c[:, 1]
    part = np.select([y < 105, y < 900, (x > 285) & (y < 1190), y < 1470, y < 1660], [0, 1, 2, 3, 2], 4)
    normal = np.zeros_like(pos)
    f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    for i in range(3):
        np.add.at(normal, tri[:, i], f)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12
    prims = []
    for i, (word, color) in enumerate((("Zapatos", "#F1E9DC"), ("Pantalón", "#2C3550"), ("Piel", "#E9B08C"), ("Camiseta", "#3E7CC4"), ("Gorro", "#D8543F"))):
        used, t = np.unique(tri[part == i], return_inverse=True)
        prims.append(SC.prim(pos[used], t.reshape(-1, 3), normal[used], None, SC.add_material(sc, SC.material(name=word, color=color, roughness=.7))))
    return SC.add_object(sc, prims, name)


def walker(cfg: str) -> dict:
    """Una figura de pie sobre una tarima, y una pelota: la escena de RENDER de «Paseo de Nico»."""
    import numpy as np
    from render3d import lights as LT
    from render3d import scene as SC
    from render3d import scene_doc as SD
    from render3d import shots as SH
    doc = SD.new_doc("Paseo de Nico")
    blobs, sc = SD.STORE.blobs(cfg, doc["id"]), SC.new_scene()
    person(sc)
    for name, pts, color, at in (("Tarima", [(0, 0), (620, 0), (620, 52), (610, 60), (0, 60)], "#C9B7A6", (0, -60, 0)),
                                 ("Pelota", [(130 * np.sin(a), 130 - 130 * np.cos(a)) for a in np.linspace(0, np.pi, 40)], "#E8A93A", (430, 0, 120))):
        prim = lathe([(float(x), float(y)) for x, y in pts])
        prim["mat"] = SC.add_material(sc, SC.material(name=name, color=color, roughness=.7))
        m = np.eye(4)
        m[:3, 3] = at
        SC.add_object(sc, prim, name, m)
    SD.add_scene(doc, sc, blobs)
    now, _n = SD.resolve(doc, blobs)
    LT.apply(doc, now, blobs, "product")
    now, _n = SD.resolve(doc, blobs)
    a = SH.new(now, "General", [1920, 1080], 50)
    c = SH.camera(a)
    c.yaw, c.pitch = 38, 8
    a["view"] = c.state()
    SH.add(doc, a)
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


def lever(cfg: str) -> dict:
    """Una pieza de FORMS de muestra: una palanca de 140 × 30 × 10 mm con un agujero."""
    from forms import doc as D
    from forms import store as ST
    from tests.test_forms_combine import box, rod
    d = D.new_form("Palanca")
    box(D.first(d), 0, 0, 140, 30, 10)
    rod(D.first(d), "XY", 7, 40, at=(70, 15), start=-10, op="cut")
    D.first(d)["color"] = "#d8a13a"
    ST.STORE.save(cfg, d)
    return d
