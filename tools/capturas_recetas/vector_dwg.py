"""VECTOR abriendo un plano DWG (D-531): un soporte dibujado aquí, el informe de lo traído y la pregunta de unidades."""
import os

ENVIRONMENT, MODULE = "Graphic Design", "Vector DWG"


def plate(units: int = 4) -> bytes:
    from tests.dwg_maker import Dwg
    d = Dwg(2018, units)
    d.poly(((0, 0), (160, 0), (160, 60), (110, 100), (0, 100)), (0, 0, 0, 0, 0), True, "Corte")
    for x, y in ((16, 16), (144, 16), (16, 84)):
        d.circle((x, y), 5.0, "Agujeros")
    d.circle((80.0, 48.0), 22.0, "Corte")
    d.arc((80.0, 48.0), 30.0, 20.0, 160.0, "Grabado")
    d.ellipse((130.0, 45.0), (12.0, 0.0), 0.5, "Agujeros")
    d.line((16.0, 16.0), (144.0, 16.0), "Ejes")
    d.line((16.0, 16.0), (16.0, 84.0), "Ejes")
    d.style("Rotulos", "romans.shx")
    d.text("SOPORTE DE PARED", (26.0, 88.0), 4.5, layer="Grabado")
    d.text("Ø 10 (3 agujeros)", (24.0, 21.0), 3.5, layer="Agujeros")
    d.text("CARA VISTA", (156.0, 22.0), 3.5, ang=90.0, layer="Grabado")
    d.mtext("Acero S235 · 5 mm\\PQuitar rebabas\\PPintura: negro mate", (112.0, 122.0), 3.5, 60.0, style="Rotulos", layer="Notas")

    def size(name, a, b, base, at, value, turn=False):
        d.where = d.block(name)
        put = lambda u, w: (w, u) if turn else (u, w)
        d.line(put(a, base), put(b, base))
        for u, k in ((a, 3.5), (b, -3.5)):
            d.line(put(u, at), put(u, base + (1.5 if base > at else -1.5)))
            d.solid(put(u, base), put(u + k, base + .7), put(u + k, base - .7), put(u + k, base - .7))
        d.mtext(value, put((a + b) / 2, base - (1.2 if turn else -1.2)), 4.0, anchor=8, axis=(0.0, 1.0) if turn else (1.0, 0.0))
        d.where = "*Model_Space"
        d.dim(put(a, at), put(b, at), put(a, base), abs(b - a), block=name)
    size("*D1", 0.0, 160.0, -14.0, 0.0, "160")
    size("*D2", 0.0, 100.0, -14.0, 0.0, "100", True)
    size("*D3", 0.0, 110.0, 110.0, 100.0, "110")
    d.other()
    return d.data()


def run(c) -> None:
    import vector_technical_dxf_ui as VDU
    from tools.capturas import pump
    sh = c.start("PF-CRV")
    sh.switch("vector", quiet=True)
    pump(.8)
    v = sh.made("vector")
    os.makedirs(os.path.join(c.tmp, "Planos"), exist_ok=True)
    for name, u in (("Soporte de pared.dwg", 4), ("Sin unidades.dwg", 0)):
        with open(os.path.join(c.tmp, "Planos", name), "wb") as f:
            f.write(plate(u))
    v.open_path(os.path.join(c.tmp, "Planos", "Soporte de pared.dwg"))
    pump(1.0)
    c.save("dwg_abierto", "Un DWG con sus textos editables y sus cotas, y el informe de lo que ha venido y lo que no", True)
    c.over("dwg_sin_unidades", "El archivo no dice en qué medida está: se pregunta, nunca se supone",
           lambda: VDU.open_dxf(v, os.path.join(c.tmp, "Planos", "Sin unidades.dwg")))
