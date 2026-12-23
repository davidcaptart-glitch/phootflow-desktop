"""Archivos inventados para probar el Visor: un RAW (DNG sin comprimir, con su vista previa), imágenes, dibujos y mallas."""
import io
import os
import struct
import zipfile

import numpy as np
from PIL import Image


def picture(w=600, h=400) -> np.ndarray:
    """Cielo, monte y sol: se sabe dónde está cada cosa (arriba azul, abajo oscuro, sol a la derecha)."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.stack([90 + 120 * y / h, 130 + 60 * y / h, 210 - 60 * y / h], -1)
    a[y > h * (.7 + .06 * np.sin(x / w * 9))] = (40, 60, 45)
    a[(x - w * .75) ** 2 + (y - h * .3) ** 2 < (h * .09) ** 2] = (255, 240, 190)
    return a.astype(np.uint8)


def jpeg(a: np.ndarray, quality=92, **kw) -> bytes:
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG", quality=quality, **kw)
    return b.getvalue()


def dng(path: str, w=900, h=600, preview=300, turn=1) -> str:
    """Un RAW de verdad para LibRaw: CFA RGGB de 16 bits y, si `preview`, el JPEG de la cámara (con ese lado largo)."""
    a = (picture(w, h).astype(np.float32) / 255) ** 2.2
    cfa = np.empty((h, w), np.float32)
    cfa[0::2, 0::2], cfa[0::2, 1::2] = a[0::2, 0::2, 0], a[0::2, 1::2, 1]
    cfa[1::2, 0::2], cfa[1::2, 1::2] = a[1::2, 0::2, 1], a[1::2, 1::2, 2]
    raw = (cfa * 15000 + 500).astype("<u2").tobytes()
    thumb = jpeg(np.asarray(Image.fromarray(picture(w, h)).resize((preview, preview * h // w)))) if preview else b""

    def rat(vals, signed=False):
        return b"".join(struct.pack("<ii" if signed else "<II", round(v * 10000), 10000) for v in vals)
    out = bytearray(b"II*\0\0\0\0\0")

    def put(b: bytes) -> int:
        at = len(out)
        out.extend(b + b"\0" * (len(b) % 2))
        return at

    def ifd(tags) -> int:
        """tags = (número, tipo, cuántos, datos)."""
        rows = []
        for n, typ, c, b in sorted(tags):
            rows.append(struct.pack("<HHI", n, typ, c) + (b.ljust(4, b"\0") if len(b) <= 4 else struct.pack("<I", put(b))))
        return put(struct.pack("<H", len(rows)) + b"".join(rows) + b"\0\0\0\0")

    def short(*v):
        return 3, len(v), struct.pack(f"<{len(v)}H", *v)

    def long(*v):
        return 4, len(v), struct.pack(f"<{len(v)}I", *v)

    def text(s):
        b = s.encode() + b"\0"
        return 2, len(b), b
    at = put(raw)
    sub = ifd([(254, *long(0)), (256, *long(w)), (257, *long(h)), (258, *short(16)), (259, *short(1)), (262, *short(32803)),
               (273, *long(at)), (277, *short(1)), (278, *long(h)), (279, *long(len(raw))), (284, *short(1)),
               (33421, *short(2, 2)), (33422, 1, 4, bytes([0, 1, 1, 2])), (50714, *short(500)), (50717, *long(15500))])
    exif = ifd([(33434, 5, 1, struct.pack("<II", 1, 250)), (33437, 5, 1, struct.pack("<II", 56, 10)), (34855, *short(200)),
                (36867, *text("2026:12:14 18:02:00")), (37386, 5, 1, struct.pack("<II", 35, 1)),
                (42036, *text("16-55 mm F2.8"))])
    main = [(271, *text("PhootFlow")), (272, *text("PhootFlow Prueba")), (274, *short(turn)), (330, *long(sub)), (34665, *long(exif)),
            (50706, 1, 4, bytes([1, 4, 0, 0])), (50708, *text("PhootFlow Prueba")),
            (50721, 10, 9, rat([3.2406, -1.5372, -.4986, -.9689, 1.8758, .0415, .0557, -.204, 1.057], True)),
            (50728, 5, 3, rat([1, 1, 1])), (50778, *short(21))]
    if thumb:
        t = put(thumb)
        main += [(254, *long(1)), (256, *long(preview)), (257, *long(preview * h // w)), (258, *short(8, 8, 8)), (259, *short(7)),
                 (262, *short(6)), (273, *long(t)), (277, *short(3)), (278, *long(preview * h // w)), (279, *long(len(thumb)))]
    out[4:8] = struct.pack("<I", ifd(main))
    with open(path, "wb") as f:
        f.write(out)
    return path


SVG = """<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 200 200" width="200" height="200">
<style>.s{fill:#1E4A73}</style><script>alert(1)</script>
<circle class="s" cx="100" cy="100" r="95"/><circle cx="100" cy="100" r="84" fill="none" stroke="#F2B84B" stroke-width="5"/>
<path d="M35 135 80 72l22 28 20-24 45 59z" fill="#fff"/><circle cx="140" cy="60" r="14" fill="#F2B84B"/>
<rect x="60" y="150" width="80" height="6" rx="3" fill="#F2B84B"/>{extra}</svg>"""


def svg(path: str, extra="") -> str:
    with open(path, "w", encoding="utf-8") as f:
        f.write(SVG.replace("{extra}", extra))
    return path


def box(w=120.0, d=60.0, h=80.0):
    """Los 12 triángulos de una caja con Z arriba (mm)."""
    v = np.array([[x, y, z] for z in (0, h) for y in (0, d) for x in (0, w)], float)
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return v, np.array([t for a, b, c, e in q for t in ((a, b, c), (a, c, e))])


def models(folder: str) -> dict:
    """La misma caja en los cinco formatos de malla."""
    from render3d import loaders as LD
    v, t = box()
    out = {k: os.path.join(folder, f"caja.{k}") for k in ("glb", "obj", "stl", "ply", "3mf")}
    LD.write_glb(out["glb"], {"caja": {"pos": v[:, [0, 2, 1]] * [.001, .001, -.001], "tri": t}})
    with open(out["obj"], "w") as f:
        f.write("mtllib caja.mtl\nusemtl rojo\n" + "".join("v %g %g %g\n" % (x, z, -y) for x, y, z in v)
                + "".join("f %d %d %d\n" % tuple(i + 1) for i in t))
    with open(os.path.join(folder, "caja.mtl"), "w") as f:
        f.write("newmtl rojo\nKd 0.8 0.1 0.1\n")
    rec = np.zeros(len(t), np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["v"] = v[t]
    with open(out["stl"], "wb") as f:
        f.write(b"caja".ljust(80) + struct.pack("<I", len(t)) + rec.tobytes())
    with open(out["ply"], "w") as f:
        f.write(f"ply\nformat ascii 1.0\nelement vertex {len(v)}\nproperty float x\nproperty float y\nproperty float z\n"
                f"element face {len(t)}\nproperty list uchar int vertex_indices\nend_header\n"
                + "".join("%g %g %g\n" % tuple(p) for p in v) + "".join("3 %d %d %d\n" % tuple(i) for i in t))
    xml = ('<?xml version="1.0"?><model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
           '<object id="1" type="model"><mesh><vertices>' + "".join('<vertex x="%g" y="%g" z="%g"/>' % tuple(p) for p in v)
           + "</vertices><triangles>" + "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(i) for i in t)
           + '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    with zipfile.ZipFile(out["3mf"], "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship '
                                  'Target="/3D/3dmodel.model" Id="r" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", xml)
    return out


def recipe(kind="part") -> dict:
    """El documento de FORMS de la misma caja."""
    from forms import doc as D
    from tests.test_forms_combine import box as add
    d = D.new_form("Caja")
    add(D.first(d), 0, 0, 120, 60, 80)
    d["kind"] = kind
    return d


def forms(path: str, step=b"", png=True, stale=False) -> str:
    """Un archivo de FORMS como los que se guardan: con el STEP y la miniatura que se le den."""
    from forms import package as PK
    folder = os.path.dirname(path)
    b = io.BytesIO()
    Image.fromarray(picture(300, 200)).save(b, "PNG")
    PK.write(path, recipe({".pfweld": "weld"}.get(os.path.splitext(path)[1], "part")), folder, step or None, b.getvalue() if png else None)
    if stale:                                  # cambian la receta y el STEP se queda atrás
        import json
        with zipfile.ZipFile(path) as z:
            all_ = {n: z.read(n) for n in z.namelist()}
        doc = json.loads(all_[PK.DOC])
        doc["name"] = "Otra"
        all_[PK.DOC] = json.dumps(doc).encode()
        with zipfile.ZipFile(path, "w") as z:
            for n, v in all_.items():
                z.writestr(n, v)
    return path


def step(path: str) -> str:
    """La misma caja en STEP, escrita por el motor de FORMS; "" si no está en el equipo."""
    from tests import forms_parts as P
    if not P.HAS:
        return ""
    from forms import engine as FE
    from forms import export as FX
    e = FE.Engine()
    try:
        FX.export(e, P.plate(ancho=120, alto=60, grueso=80)[0], path)
    finally:
        e.close()
    return path
