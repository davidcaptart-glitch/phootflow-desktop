"""Cuándo se puede enseñar un resultado de resistencia como fiable y qué tiene que decir siempre el informe (D-552). Sin Qt ni numpy.

`judge` recibe lo que midió el cálculo y devuelve `Verdict`: si algo no pasa, `ok` es False y `why` lo explica; entonces no se dice «no llega a ceder» ni el margen."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

BALANCE = .001        # lo que aguantan las sujeciones frente a lo que se carga
CHANGE = .05          # cuánto puede cambiar la tensión máxima en el último afinado
SETTLING = .8         # cada cambio tiene que ser claramente menor que el anterior; en una esquina viva no baja
SMALL = .01           # lo que se dobla, frente al tamaño de la pieza
NOTICE = "Orientativo: no sustituye la revisión de un técnico competente ni un ensayo."
_pc = lambda v: f"{v * 100:.3g}".replace(".", ",") + " %"
RULES = (
    f"Las sujeciones aguantan justo lo que se carga (diferencia de menos del {_pc(BALANCE)}).",
    f"Se calcula con tres mallas, cada una más fina. Si la tensión máxima cambia más del {_pc(CHANGE)} en la última, no se da por buena; siempre se dice cuánto cambia.",
    "Si lo más cargado cae en una esquina viva hacia dentro, en el borde de una sujeción o donde se aprieta, esa cifra no significa nada: se avisa siempre, aunque al afinar "
    "parezca que se asienta.",
    f"Si la pieza se dobla más del {_pc(SMALL)} de su tamaño o pasa de lo que aguanta el material sin deformarse para siempre, se dice que este cálculo ya no vale.",
    "Si falta la rigidez o el límite del material, se piden: no se inventan.",
)
ASSUMES = ("El material se estira en proporción a la fuerza, igual en todas las direcciones, y vuelve a su sitio.", "La pieza se deforma poco.",
           "La carga está quieta: se pone despacio y no cambia.", "La pieza es de una sola pieza, sin huecos ni defectos por dentro. Una impresa en 3D no es así.")
UNCHECKED = ("Cansancio: cargas que se repiten muchas veces.", "Pandeo: piezas finas que se doblan de golpe al apretarlas.", "Golpes y vibraciones.",
             "Calor, y materiales que ceden con el tiempo.", "Uniones: tornillos, soldaduras, pegamento y el contacto entre piezas.")


@dataclass(frozen=True)
class Verdict:
    ok: bool
    why: tuple = ()
    change: float | None = None        # cuánto cambió la tensión máxima en el último afinado
    margin: float | None = None        # límite del material / tensión máxima; solo si `ok`


@dataclass
class Measured:
    """Lo que midió un cálculo. `peaks`: tensión máxima con cada malla, de la más gruesa a la más fina."""
    loads: tuple                       # suma de fuerzas puestas (N)
    reactions: tuple                   # suma de lo que aguantan las sujeciones (N)
    peaks: tuple
    move: float                        # lo que más se dobla (mm)
    size: float                        # el lado más largo de la pieza (mm)
    limit: float | None                # hasta dónde aguanta el material sin quedarse deformado (MPa)
    applied: float = 0.0               # suma del tamaño de cada fuerza: con dos que se anulan, `loads` es cero
    singular: tuple = field(default=())      # sitios que ya se sabe que no se asientan, con su nombre


def balance(loads, reactions, applied: float = 0.0) -> float:
    size = max(math.hypot(*loads), applied)
    return math.hypot(*(a + b for a, b in zip(loads, reactions))) / size if size > 0 else math.inf


def settles(peaks) -> tuple[bool, float]:
    """(si se asienta, cuánto cambió al final). Hacen falta tres mallas: con dos no se sabe si el cambio va a menos."""
    if len(peaks) < 3 or not all(math.isfinite(p) and p > 0 for p in peaks):
        return False, math.inf
    a, b, c = peaks[-3:]
    last, before = abs(c - b), abs(b - a)
    change = last / c
    quiet = max(last, before) / c <= CHANGE / 5           # ya casi no se mueve: que un cambio mínimo no baje no dice nada
    return change <= CHANGE and (quiet or last <= SETTLING * before), change


def judge(m: Measured) -> Verdict:
    why = []
    numbers = (*m.loads, *m.reactions, *m.peaks, m.move, m.size)
    if not all(math.isfinite(v) for v in numbers) or m.size <= 0 or not m.peaks:
        return Verdict(False, ("El cálculo no ha dado un resultado. Mira si la pieza está bien sujeta.",))
    off = balance(m.loads, m.reactions, m.applied)
    if off > BALANCE:
        why.append("Las sujeciones no aguantan lo mismo que se carga: el cálculo no cuadra." if math.isfinite(off) else "No hay ninguna fuerza puesta.")
    calm, change = settles(m.peaks)
    if m.singular:
        why.append(f"La tensión no se asienta en {', '.join(m.singular)}: ahí la cifra no significa nada. Redondea esa esquina o reparte la sujeción o la fuerza.")
    elif not calm:
        why.append("Al afinar la malla la tensión sigue cambiando" + (f" ({_pc(change)})" if math.isfinite(change) else "") +
                   ". Puede ser una esquina viva, una sujeción o una malla aún gruesa.")
    if m.move > SMALL * m.size:
        why.append("Se dobla demasiado para este cálculo, que solo vale si la pieza se deforma poco.")
    if not m.limit or m.limit <= 0:
        why.append("Falta hasta dónde aguanta el material. Ponlo para saber el margen.")
    elif m.peaks[-1] > m.limit:
        why.append("Pasa de lo que aguanta el material sin quedarse deformado: a partir de ahí este cálculo ya no vale.")
    change = change if math.isfinite(change) else None
    return Verdict(not why, tuple(why), change, m.limit / m.peaks[-1] if not why else None)
