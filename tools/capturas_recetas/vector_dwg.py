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
    for _ in range(4):
        d.text()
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
    c.save("dwg_abierto", "Un DWG en capas técnicas, con el informe de lo que ha venido y lo que no", True)
    c.over("dwg_sin_unidades", "El archivo no dice en qué medida está: se pregunta, nunca se supone",
           lambda: VDU.open_dxf(v, os.path.join(c.tmp, "Planos", "Sin unidades.dwg")))
