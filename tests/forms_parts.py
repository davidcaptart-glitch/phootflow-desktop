"""Piezas de prueba de FORMS, todas sintéticas, con lo que tienen que medir."""
from __future__ import annotations


from forms import doc as D
from forms import engine as E
from sketch2d import model as M

HAS = E.find() is not None
WHY = "sin el motor de sólidos (PHOOTFLOW_OCCT)"
NEAR = 1e-6


def rect_sketch(x=0.0, y=0.0, w=60.0, h=40.0, dw="ancho", dh="alto", dx=None, dy=None):
    """Rectángulo acotado; con dx, dy su esquina también lleva cota desde un origen fijo."""
    sk = M.new_sketch()
    p = [M.add_point(sk, *q) for q in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
    ln = [M.add_line(sk, p[i], p[(i + 1) % 4]) for i in range(4)]
    for i in (0, 2):
        M.add_constraint(sk, "horizontal", [ln[i]])
        M.add_constraint(sk, "vertical", [ln[i + 1]])
    if dx is None:
        M.add_constraint(sk, "fixed", [p[0]])
    else:
        o = M.add_point(sk, 0, 0, construction=True)
        M.add_constraint(sk, "fixed", [o])
        M.add_dim(sk, "horizontal", [o, p[0]], value={"expr": dx}, driving=True)
        M.add_dim(sk, "vertical", [o, p[0]], value={"expr": dy}, driving=True)
    M.add_dim(sk, "linear", [ln[0]], value={"expr": dw}, driving=True)
    M.add_dim(sk, "linear", [ln[1]], value={"expr": dh}, driving=True)
    return sk, p, ln


def circle_sketch(items):
    """[(x, y, radio | None)] con cotas en cuentas: None = un punto suelto."""
    sk = M.new_sketch()
    o = M.add_point(sk, 0, 0, construction=True)
    M.add_constraint(sk, "fixed", [o])
    ids = []
    for (x0, x), (y0, y), r in items:
        c = M.add_point(sk, x0, y0)
        for kind, e in (("horizontal", x), ("vertical", y)):
            M.add_dim(sk, kind, [o, c], value={"expr": e}, driving=True)
        if r is None:
            ids.append(c)
        else:
            k = M.add_circle(sk, c, r[0])
            M.add_dim(sk, "radius", [k], value={"expr": r[1]}, driving=True)
            ids.append(k)
    return sk, ids


def call(e: E.Engine, doc: dict, **kw) -> dict:
    return e.call("rebuild", {**D.plan(doc), "topology": True, **kw})


def face(r: dict, *names) -> dict:
    got = [f for f in r["topology"]["faces"] if all(n in f["names"] for n in names)]
    assert len(got) == 1, (names, len(got))
    return got[0]


def edge(r: dict, near, kind=None) -> dict:
    """La arista que pasa por `near` con su punto medio."""
    got = [e for e in r["topology"]["edges"]
           if all(abs(a - b) < NEAR for a, b in zip(e["mid"], near)) and kind in (None, e["kind"])]
    assert len(got) == 1, (near, [e["mid"] for e in r["topology"]["edges"]])
    return got[0]


def plate(**over):
    """Placa con un taladro pasante en su cara de arriba y una arista vertical redondeada."""
    d = D.new_part("Placa")
    for k, v in {"ancho": 60, "alto": 40, "grueso": 8, "cx": 20, "cy": 15, "diam": 10, "r": 2, **over}.items():
        D.set_param(d, k, v)
    sk, p, ln = rect_sketch()
    f1 = D.add(d, "sketch", plane="XY", sketch=sk)
    D.add(d, "extrude", sketch=f1, op="new", distance="grueso")
    return d, p, ln


