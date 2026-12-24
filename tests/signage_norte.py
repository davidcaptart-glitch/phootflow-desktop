"""El rótulo inventado de las pruebas de SIGNAGE: «Norte Climatización» sobre la furgoneta genérica (sin fotos ni datos de nadie)."""
import graphics_engine as G
from signage import catalog as C
from signage import model as SM
from signage import sheet as SH
from signage import store as SS

VAN = "van_medium_generic"
DARK, TEAL, LIGHT = "#0B3B4A", "#0FA3B1", "#8FE3D9"
RED = {DARK: "#5B1F2E", TEAL: "#D8573C", LIGHT: "#F4B183"}


def _path(d, nodes, fill, name):
    e = G.path_el(d, [{"nodes": nodes, "closed": True}], fill=fill, stroke="#00000000")
    e["name"] = name
    return e


def _poly(d, pts, fill, name):
    return _path(d, [{"p": list(p), "i": list(p), "o": list(p)} for p in pts], fill, name)


def _wave(d, a, c1, c2, b, th, fill, name):
    down = lambda p, k: [p[0], p[1] + k]  # noqa: E731
    return _path(d, [{"p": a, "i": a, "o": c1}, {"p": b, "i": c2, "o": b}, {"p": down(b, th[1]), "i": down(b, th[1]), "o": down(c2, th[1])},
                     {"p": down(a, th[0]), "i": down(c1, th[0]), "o": down(a, th[0])}], fill, name)


def _text(d, t, x, y, w, s, c, al="left", b=True, name=None):
    e = G.text_el(d, t, x=x, y=y, w=w, size=s, color=c, align=al, bold=b)
    e["name"] = name or t
    return e


def art(d, face):
    """Lo que lleva cada lado, en mm de su lámina."""
    W, H = d["w"], d["h"]
    if face in ("left", "right"):
        lf = face == "left"
        at = lambda x, y: [x if lf else W - x, y]  # noqa: E731
        out = [_wave(d, at(0, 1500 + o), at(1500, 1500 + o), at(3100, 1350 + o), at(5000, 760 + o), th, c, n)
               for th, o, c, n in (((700, 1400), 0, DARK, "Fondo oscuro"), ((135, 200), -120, TEAL, "Franja"), ((80, 100), -190, LIGHT, "Franja fina"))]
        x, al = (1830, "left") if lf else (W - 1830 - 2700, "right")
        return out + [_text(d, "NORTE", x, 170, 2700, 430, DARK, al, name="Logotipo"), _text(d, "Climatización", x, 640, 2700, 190, TEAL, al),
                      _text(d, "600 123 456", 2120 if lf else W - 2120 - 1500, 1330, 1500, 200, "#FFFFFF", al, name="Teléfono")]
    if face == "rear":
        return [_poly(d, [(0, 1330), (W, 1180), (W, H), (0, H)], DARK, "Fondo oscuro"), _poly(d, [(0, 1250), (W, 1100), (W, 1180), (0, 1330)], TEAL, "Franja"),
                _text(d, "NORTE", 1010, 735, 700, 165, DARK, name="Logotipo"), _text(d, "600 123 456", 215, 1400, 700, 105, "#FFFFFF", name="Teléfono"),
                _text(d, "norte-clima.example", 1010, 1420, 720, 72, "#FFFFFF", b=False, name="Web")]
    return [_text(d, "NORTE", 475, 1010, 1000, 170, DARK, "center", name="Logotipo")] if face == "front" else []


def project(cfg, two=True):
    """El proyecto guardado, con su vehículo y sus láminas. Con `two`, también la Propuesta B, en granate y naranja."""
    v = C.Catalog(cfg).get(VAN)
    doc = SM.new_project("Furgoneta Norte", "Norte Climatización")
    SM.set_vehicle(doc, v)
    var = SM.active_variant(doc)
    SM.set_variant(doc, var["id"], notes="Verde azulado")
    SS.STORE.save(cfg, doc)
    SH.create(cfg, doc, var, v)
    for f in SH.faces_of(v):
        d = SH.load_face(cfg, doc["id"], var["id"], f)
        d["elements"] = art(d, f) + d["elements"]
        SH.save_face(cfg, doc["id"], var["id"], d)
    if two:
        b = SM.duplicate_variant(doc, var["id"])
        SM.rename_variant(doc, b["id"], "Propuesta B")
        SM.set_variant(doc, b["id"], notes="Granate y naranja")
        SH.duplicate(cfg, doc["id"], var, b)
        for f in SH.faces_of(v):
            d = SH.load_face(cfg, doc["id"], b["id"], f)
            d["elements"] = _swap(d["elements"], RED)
            SH.save_face(cfg, doc["id"], b["id"], d)
        doc["active_variant"] = var["id"]
    SS.STORE.save(cfg, doc)
    return doc


def _swap(x, colors):
    if isinstance(x, dict):
        return {k: _swap(v, colors) for k, v in x.items()}
    if isinstance(x, list):
        return [_swap(v, colors) for v in x]
    return colors.get(x, x) if isinstance(x, str) else x
