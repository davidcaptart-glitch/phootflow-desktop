"""Los casos con los que se comprueba el cálculo de resistencia (D-552): qué se calcula, cuánto tiene que dar, de dónde sale y cuánto error se admite.

Los topes se escribieron antes de que existiera el motor. Si uno no se cumple, se arregla el cálculo o se dice que no pasa: el tope no se toca.
`expected()` sale de la fórmula, no de una cifra copiada. Sin Qt ni numpy. `python -m engineering.validation` escribe docs/engineering_validacion.md.
Unidades: N, mm y MPa."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass

DOC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "engineering_validacion.md")
E, NU = 210000.0, .3                   # el material de los casos: el que da LE10
MIT = ("Roylance, MIT", "https://ocw.mit.edu/courses/3-91-mechanical-behavior-of-plastics-spring-2007/b593eef6e37f19f0ea3a7bcc7063f5f8_16_airy.pdf")
TUBE = ("Fórmula de Lamé; el planteamiento, en Roylance, MIT", MIT[1])
LAME = ("Fórmula de Lamé; el problema, en TU Darmstadt", "https://tuprints.ulb.tu-darmstadt.de/16989/7/10.1177_1081286517713243.pdf")
PATCH = ("MacNeal y Harder, 1985", "https://help.altair.com/hwsolvers/os/topics/solvers/os/elements_macneal_harder_solid_patch_test_verification_r.htm")
LE10 = ("NAFEMS LE10, publicado en la guía de Abaqus", "https://ceae-server.colorado.edu/v2016/books/bmk/ch04s02anf10.html")
LE10_FORM = ("su geometría, en Fino", "https://www.seamplex.com/fino/cases/012-nafems-le10")
CORNER = ("COMSOL, singularidades", "https://www.comsol.com/blogs/how-identify-resolve-singularities-model-meshing")
BOOK = ("Fórmula de libro (teoría de vigas)", "")


@dataclass(frozen=True)
class Case:
    id: str
    name: str
    setup: str
    what: str
    unit: str
    limit: float                       # error admitido, en tanto por uno
    kind: str                          # «exact» = fórmula · «public» = valor de referencia publicado
    sources: tuple
    expected: object = None


# ------------------------------------------------------------------ fórmulas
def bar(force=1000.0, side=10.0, length=100.0) -> dict:
    s = force / side ** 2
    return {"stress": s, "move": s * length / E}


def cantilever(force=100.0, b=10.0, h=20.0, length=200.0, at=.5) -> dict:
    """Con el cortante (Timoshenko, 5/6): una viga maciza también se deforma así. La tensión, a mitad del largo: en el empotramiento hay una esquina viva."""
    i, g = b * h ** 3 / 12, E / (2 * (1 + NU))
    return {"stress": force * length * (1 - at) * (h / 2) / i, "move": force * length ** 3 / (3 * E * i) + force * length / (5 / 6 * g * b * h)}


def hole(r, t, a=5.0, far=10.0) -> tuple:
    """Kirsch: (radial, circular, cortante) alrededor de un agujero de radio `a`; `t` desde la dirección en que se tira."""
    q, c, s = (a / r) ** 2, math.cos(2 * t), math.sin(2 * t)
    return (far / 2 * (1 - q) + far / 2 * (1 - 4 * q + 3 * q * q) * c, far / 2 * (1 + q) - far / 2 * (1 + 3 * q * q) * c, -far / 2 * (1 + 2 * q - 3 * q * q) * s)


def cylinder(r, a=50.0, b=100.0, p=10.0) -> dict:
    """Lamé, tubo con presión dentro y sin poder alargarse."""
    k = p * a * a / (b * b - a * a)
    return {"radial": k * (1 - (b / r) ** 2), "hoop": k * (1 + (b / r) ** 2), "move": (1 + NU) * k / E * ((1 - 2 * NU) * r + b * b / r)}


def sphere(r, a=50.0, b=100.0, p=10.0) -> dict:
    """Lamé, esfera hueca con presión dentro."""
    k = p * a ** 3 / (b ** 3 - a ** 3)
    return {"radial": k * (1 - (b / r) ** 3), "hoop": k * (1 + b ** 3 / (2 * r ** 3)), "move": k * r / E * ((1 - 2 * NU) + (1 + NU) * b ** 3 / (2 * r ** 3))}


# ------------------------------------------------------------------ los casos
CASES = (
    Case("parche", "Prueba del parche", "Un cubo de 10 mm con la malla desordenada, estirado por igual: todo él tiene que dar lo mismo", "tensión en cualquier punto",
         "MPa", 1e-6, "exact", (PATCH,), lambda: 10.0),
    Case("barra-tension", "Barra a tracción", "Barra de 10 × 10 × 100 mm, 1000 N, libre para estrecharse", "tensión en el centro", "MPa", .005, "exact", (BOOK,),
         lambda: bar()["stress"]),
    Case("barra-alarga", "Barra a tracción", "La misma", "lo que se alarga", "mm", .005, "exact", (BOOK,), lambda: bar()["move"]),
    Case("viga-tension", "Viga en voladizo", "Viga de 10 × 20 × 200 mm, sujeta por un extremo, 100 N en el otro", "tensión arriba, a mitad del largo", "MPa", .02,
         "exact", (BOOK,), lambda: cantilever()["stress"]),
    Case("viga-dobla", "Viga en voladizo", "La misma", "lo que baja la punta", "mm", .02, "exact", (BOOK,), lambda: cantilever()["move"]),
    Case("agujero", "Placa con agujero", "Agujero de Ø 10 mm; en el borde de la placa se pone la tensión exacta de una placa sin fin estirada a 10 MPa",
         "tensión en el borde del agujero", "MPa", .03, "exact", (MIT,), lambda: hole(5.0, math.pi / 2)[1]),
    Case("tubo-tension", "Tubo con presión", "Radios de 50 y 100 mm, 10 MPa dentro, sin poder alargarse", "tensión circular por dentro", "MPa", .02, "exact", (TUBE,),
         lambda: cylinder(50.0)["hoop"]),
    Case("tubo-abre", "Tubo con presión", "El mismo", "lo que se abre por dentro", "mm", .01, "exact", (TUBE,), lambda: cylinder(50.0)["move"]),
    Case("esfera", "Esfera hueca con presión", "Radios de 50 y 100 mm, 10 MPa dentro", "tensión circular por dentro", "MPa", .03, "exact", (LAME,),
         lambda: sphere(50.0)["hoop"]),
    Case("le10", "NAFEMS LE10, placa gruesa", "Un cuarto de placa elíptica de 600 mm de grueso (semiejes 3250 × 2750 por fuera y 2000 × 1000 por dentro), 1 MPa encima",
         "tensión a lo largo de y en el punto D", "MPa", .05, "public", (LE10, LE10_FORM), lambda: -5.38),
)
# Para cuando se calcule la temperatura (D-553): el tope, escrito ya. Hasta entonces no cuenta entre los que hay que pasar.
LATER = (
    Case("barra-calor", "Barra sujeta por los dos lados y calentada", "Barra de 10 × 10 × 100 mm entre dos paredes que no ceden, libre para ensancharse; 50 °C más que al montarla, "
         "y se estira 0,000012 por grado", "tensión en el centro", "MPa", .005, "exact", (("Fórmula de libro (E·α·ΔT)", ""),), lambda: -E * 12e-6 * 50),
)
MUST_WARN = (
    ("esquina", "Ángulo con la esquina de dentro viva", "La tensión de la esquina crece cada vez que se afina la malla: tiene que avisar y no dar esa cifra por buena", (CORNER,)),
    ("empotrado", "Viga sujeta por una cara entera", "En las esquinas de la sujeción la tensión tampoco se asienta: tiene que avisar", (CORNER,)),
    ("punta", "Fuerza en un solo punto", "Lo mismo, donde se aprieta", (CORNER,)),
    ("suelta", "Pieza sin sujetar", "No hay respuesta posible: tiene que decir qué falta y no calcular", ()),
)


def error(case: Case, got: float) -> float:
    want = case.expected()
    return abs(got - want) / abs(want)


def passes(case: Case, got) -> bool:
    return got is not None and math.isfinite(got) and error(case, got) <= case.limit


def num(v: float) -> str:
    return f"{v:.4g}".replace(".", ",")


def page(results: dict | None = None, engine: str = "", steps: dict | None = None) -> str:
    """La hoja de docs/. `results`: {caso: cifra} y {aviso: True/False}; lo que falta sale como «sin calcular»."""
    res = results or {}
    src = lambda s: "; ".join(f"[{n}]({u})" if u else n for n, u in s) or "—"
    pct = lambda v: f"{v * 100:.6f}".rstrip("0").rstrip(".").replace(".", ",") + " %"
    out = ["# Engineering: en qué se basa el cálculo de resistencia", "",
           "Hoja escrita por `python -m engineering.validation`; no se edita a mano. Los topes de error se fijaron el 30/12/2026, antes de escribir el motor.", "",
           f"**Estado:** {'motor ' + engine if res else 'todavía no hay motor ni resultados. Esta hoja solo dice con qué se va a comprobar.'}", "",
           "Pasar estos casos quiere decir que las cuentas están bien hechas en piezas sencillas de respuesta conocida. **No quiere decir** que el resultado de otra "
           "pieza sea correcto: depende de cómo se sujete, cuánto cargue y el material que se ponga. No es una certificación, ni NAFEMS ha revisado PhootFlow.", "",
           "## Casos con respuesta conocida", "",
           f"Acero de los casos: rigidez {E:.0f} MPa, Poisson {num(NU)}.", "",
           "| Caso | Qué se mira | Tiene que dar | Nos da | Error | Tope | ¿Pasa? | Fuente |", "|---|---|---|---|---|---|---|---|"]
    for c in CASES:
        got = res.get(c.id)
        out.append(f"| **{c.name}.** {c.setup} | {c.what} | {num(c.expected())} {c.unit} | "
                   + (f"{num(got)} {c.unit} | {pct(round(error(c, got), 8))}" if got is not None else "sin calcular | —")
                   + f" | {pct(c.limit)} | {'—' if got is None else 'Sí' if passes(c, got) else '**No**'} | {src(c.sources)} |")
    out += ["", "**Más adelante, con la temperatura** (este cálculo aún no la tiene en cuenta): " + "; ".join(
        f"{c.name.lower()}, {num(c.expected())} {c.unit}, tope {pct(c.limit)}" for c in LATER) + "."]
    if steps:
        out += ["", "Cada caso se calcula con tres mallas, cada una más fina, con el mismo mallador y los mismos elementos que una pieza cualquiera. **Cuenta siempre la última**, "
                "salga como salga. Errores de las tres: " + "; ".join(f"{c.id}, " + " · ".join(pct(round(error(c, v), 4)) for v in steps[c.id])
                                                                          for c in CASES if len(steps.get(c.id, ())) > 1) + ".",
                "", "En LE10, la línea de media altura que no puede subir son los puntos del borde a menos de un tercio de tetraedro de ella: el mallador no deja puntos justo encima. "
                "La malla no sale exactamente igual cada vez: en seis cálculos seguidos de LE10 el error ha ido del 0,65 al 2,7 %."]
    out += ["", "En LE10, la guía de Abaqus publica errores del 1 al 9,5 % con sus elementos de cuatro caras según la malla: el 5 % es un tope exigente, no holgado.", "",
            "Las fórmulas del agujero, el tubo y la esfera se comprueban además con las ecuaciones del equilibrio en `tests/test_engineering_trust.py`.", "",
            "## Casos en los que tiene que avisar", "", "Aquí acertar es no dar por buena la cifra.", "", "| Caso | Qué tiene que pasar | ¿Avisa? | Fuente |", "|---|---|---|---|"]
    for i, n, w, s in MUST_WARN:
        out.append(f"| {n} | {w} | {'sin calcular' if i not in res else 'Sí' if res[i] else '**No**'} | {src(s)} |")
    from engineering import trust as TR
    out += ["", "## Lo que se comprueba en cada cálculo", "", *(f"- {x}" for x in TR.RULES), "", "## Lo que se supone siempre", "", *(f"- {x}" for x in TR.ASSUMES), "",
            "## Lo que no se comprueba", "", *(f"- {x}" for x in TR.UNCHECKED), "", TR.NOTICE, ""]
    return "\n".join(out)


if __name__ == "__main__":
    with open(DOC, "w", encoding="utf-8", newline="\n") as f:
        f.write(page())
    print(DOC)
