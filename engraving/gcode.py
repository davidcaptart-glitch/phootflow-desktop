"""El archivo para un láser de diodo con GRBL (sin ventanas) y **un lector propio que lo comprueba**.

Aquí solo se escribe un archivo en el disco: no hay conexión, ni USB, ni puerto serie. Y **no se ha probado en ninguna
máquina**: `UNTESTED` lo dice, y va también dentro del archivo.

`write(plan)` → texto. Reglas que cumple y que `read` vuelve a comprobar leyendo el resultado, sin fiarse del que lo escribió:

- empieza con M5 y acaba con S0, M5, vuelta al cero y M2;
- M4 (potencia que baja sola al frenar) en todo; M3 solo en los cortes y si el perfil de la máquina lo pide (`cut_m3`);
- **todo desplazamiento lleva su S0 en la misma línea**: no se confía en que lo apague el modo láser de la máquina;
- ninguna línea sale de la mesa, pasa de la potencia máxima ni enciende el láser parado;
- solo caracteres sencillos: «?», «!» y «~» son órdenes inmediatas para GRBL aunque vayan en un comentario.

`save` escribe, vuelve a leer **del disco**, compara movimiento a movimiento con el plan y solo entonces deja el archivo."""
from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass, field

import numpy as np

from engraving import materials as MT

UNTESTED = "Este archivo no se ha probado en ninguna máquina. Haz antes una prueba en un trozo que te sobre, sin irte de delante."
EXT = ".gcode"
MAX_LINE = 80                   # lo que cabe en la memoria de línea de GRBL
TOL = .0011                     # se escriben milésimas de mm


class Unsafe(ValueError):
    """No se escribe, y por qué."""

    def __init__(self, reasons):
        self.reasons = [reasons] if isinstance(reasons, str) else list(reasons)
        super().__init__(" ".join(self.reasons))


def _plain(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9 .,:_/%+-]", " ", t)[:MAX_LINE - 4].strip()


def _n(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _power(s: np.ndarray, top: float) -> np.ndarray:
    """De 0..1 a la escala de la máquina, en enteros: nunca más que el máximo, y lo encendido no se queda en cero."""
    v = np.minimum(np.round(s * top), np.floor(top))
    return np.where(s > 0, np.maximum(v, 1), 0).astype(int)


def write(plan, title: str = "", only: str = "") -> str:
    """El programa. `only` = una sola operación (su id). Lanza `Unsafe` si el plan tiene algún error."""
    bad = [i["text"] + ". " + i["detail"] for i in plan.issues if i["level"] == "error"]
    legs = [x for x in plan.legs if not only or x.op["id"] == only]
    if bad or not legs:
        raise Unsafe(bad or "No hay nada que grabar.")
    mc = plan.machine
    from engraving import toolpath as TP
    out = [f"; PhootFlow - {_plain(title)}", "; Laser de diodo con GRBL. SIN PROBAR EN NINGUNA MAQUINA",
           f"; {_plain(TP.time_text(sum(x.seconds for x in legs)))} calculado, no medido",
           "; Cero: esquina de abajo a la izquierda", "G21", "G90", "G94", "M5"]
    for n, leg in enumerate(legs, 1):
        o = leg.op
        on = "M3" if o["kind"] == "cut" and mc["cut_m3"] else "M4"
        out += [f"; {n} de {len(legs)}: {_plain(o['name'])} - {_plain(MT.KINDS[o['kind']])}", f"{on} S0"]
        s = _power(leg.moves[:, 2], mc["s_max"])
        xy = np.round(leg.moves[:, :2], 3) + 0.0
        feed, px, py, ps = f" F{_n(o['speed'])}", None, None, 0
        for (x, y), p, g in zip(xy.tolist(), s.tolist(), leg.moves[:, 3].tolist()):
            t = ("" if x == px else f" X{_n(x)}") + ("" if y == py else f" Y{_n(y)}")
            if not t:
                continue
            if g:
                out.append(f"G1{t}{'' if p == ps else f' S{p}'}{feed}")
                feed, ps = "", p
            else:
                out.append(f"G0{t} S0")
                ps = 0
            px, py = x, y
        out += ["S0", "M5"]
    out += ["; Fin: laser apagado y vuelta al cero", "G0 X0 Y0 S0", "M5", "M2"]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ el lector
@dataclass
class Burn:
    """Lo que haría la máquina con el archivo."""
    moves: np.ndarray = field(default_factory=lambda: np.zeros((0, 6)))   # x, y, potencia que quema (S), g, avance, línea
    problems: list = field(default_factory=list)                          # [(línea, motivo)]
    ended: bool = False

    @property
    def safe(self) -> bool:
        return not self.problems


def read(text: str, machine: dict) -> Burn:
    """Interpreta el archivo como lo haría GRBL, con su propio estado y sin usar nada de `write`. Lo que no entiende es un
    problema, no algo que saltarse. Pone el láser en lo peor: no cuenta con que el modo láser lo apague solo."""
    b = Burn()
    x = y = 0.0
    motion, feed, power, beam, unit, absolute = "", None, 0.0, "", None, None
    moves, seen = [], False

    def bad(why):
        if len(b.problems) < 200:
            b.problems.append((num, why))
    num = 0
    for num, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip("\r")
        if len(line) > MAX_LINE:
            bad("línea demasiado larga")
        if any(c in "?!~" or ord(c) > 126 or ord(c) < 32 for c in line):
            bad("carácter que la máquina tomaría como una orden inmediata")
        code = re.sub(r"\([^)]*\)", "", line.split(";", 1)[0]).replace(" ", "").upper()
        if not code:
            continue
        if b.ended:
            bad("hay órdenes después del final")
        words = re.findall(r"([A-Z])([-+]?(?:\d+\.?\d*|\.\d+))", code)
        if "".join(a + v for a, v in words) != code:
            bad(f"no se entiende «{line[:40]}»")
            continue
        nx = ny = None
        turned_on = False
        for a, v in words:
            f = float(v)
            if a == "G" and f in (0, 1):
                motion = f"G{int(f)}"
            elif a == "G" and f in (20, 21):
                unit = 25.4 if f == 20 else 1.0
            elif a == "G" and f in (90, 91):
                absolute = f == 90
            elif a == "G" and f in (94, 17, 54):
                pass
            elif a == "M" and f in (3, 4):
                beam, turned_on = f"M{int(f)}", True
            elif a == "M" and f == 5:
                beam, seen = "", True
            elif a == "M" and f in (2, 30):
                if beam:
                    bad("el archivo acaba con el láser encendido")
                b.ended, beam = True, ""
            elif a == "S":
                power = f
                if f < 0 or machine.get("s_max") and f > machine["s_max"]:
                    bad(f"potencia S{f:g} por encima del máximo")
            elif a == "F":
                feed = f * (unit or 1.0)
            elif a == "X":
                nx = f
            elif a == "Y":
                ny = f
            else:
                bad(f"orden que PhootFlow no usa: {a}{v}")
        if turned_on and not seen:
            bad("enciende el láser sin haberlo apagado antes")
        if nx is None and ny is None:
            if beam and power > 0:
                bad("láser encendido con la máquina parada")
            continue
        if unit is None or absolute is None:
            bad("se mueve sin haber dicho las unidades")
        k = unit or 1.0
        tx = x if nx is None else nx * k + (0 if absolute else x)
        ty = y if ny is None else ny * k + (0 if absolute else y)
        lit = power if beam else 0.0
        if motion == "G0" and lit > 0:
            bad("desplazamiento con el láser encendido")
        if motion == "":
            bad("se mueve sin decir cómo")
        if motion == "G1" and not feed:
            bad("graba sin velocidad")
        W, H = machine.get("w_mm"), machine.get("h_mm")
        if W and H and not (-TOL <= tx <= W + TOL and -TOL <= ty <= H + TOL):
            bad(f"se sale de la mesa: X{tx:g} Y{ty:g}")
        if motion == "G1" and lit > 0 and tx == x and ty == y:
            bad("láser encendido con la máquina parada")
        x, y = tx, ty
        moves.append((x, y, lit, 1.0 if motion == "G1" else 0.0, feed or 0.0, num))
    if not b.ended:
        bad("no dice que ha terminado")
    if beam:
        bad("se queda con el láser encendido")
    if moves and (moves[-1][0], moves[-1][1]) != (0.0, 0.0):
        bad("no vuelve al punto de partida")
    b.moves = np.array(moves, float).reshape(-1, 6)
    return b


def compare(plan, burn: Burn, only: str = "") -> list[str]:
    """¿El archivo hace exactamente lo que dice el plan? Lista de diferencias (vacía = igual)."""
    top, got = plan.machine["s_max"], burn.moves[:-1]
    want = []
    prev = np.array([np.nan, np.nan])
    for leg in plan.legs:
        if only and leg.op["id"] != only:
            continue
        m = np.c_[np.round(leg.moves[:, :2], 3), _power(leg.moves[:, 2], top), leg.moves[:, 3],
                  np.full(len(leg.moves), leg.op["speed"])]
        same = (np.vstack([prev, m[:-1, :2]]) == m[:, :2]).all(1)          # lo que no llega a una milésima no se escribe
        want.append(m[~same])
        prev = m[-1, :2]
    w = np.vstack(want) if want else np.zeros((0, 5))
    if len(w) != len(got):
        return [f"El archivo tiene {len(got)} movimientos y tendrían que ser {len(w)}."]
    out = []
    if len(w) and np.abs(w[:, :2] - got[:, :2]).max() > TOL:
        out.append("Hay movimientos que no van a su sitio.")
    if (w[:, 2] != got[:, 2]).any():
        out.append("Hay potencias distintas de las pedidas.")
    if (w[:, 3] != got[:, 3]).any():
        out.append("Hay desplazamientos cambiados por grabado, o al revés.")
    g = w[:, 3] > 0
    if (np.abs(w[g, 4] - got[g, 4]) > TOL).any():
        out.append("Hay velocidades distintas de las pedidas.")
    return out


def check(text: str, plan, only: str = "") -> None:
    """Lo lee con el lector propio y lo compara con el plan. Lanza `Unsafe` si algo no cuadra."""
    b = read(text, plan.machine)
    why = [f"Línea {n}: {w}." for n, w in b.problems[:5]] + compare(plan, b, only)
    if why:
        raise Unsafe(["El archivo no ha pasado la comprobación y no se ha guardado."] + why)


def locked() -> str:
    """Por qué no se puede guardar con esta licencia ("" = se puede)."""
    import free_export as FE
    return FE.blocked("vector", FE.PRINT, "El archivo para el láser")


def save(doc: dict, plan, path: str, only: str = "") -> dict:
    """Escribe el archivo solo si está bien: se lee del disco y se compara antes de darle su nombre. Queda en
    `doc["exports"]`. En la versión gratuita no sale: es un formato de taller (D-274)."""
    import free_export as FE
    if why := FE.blocked("vector", FE.PRINT, "El archivo para el láser"):
        raise PermissionError(why)
    if not path.lower().endswith((".gcode", ".nc", ".gc")):
        path += EXT
    part = path + ".part"
    try:
        with open(part, "w", encoding="ascii", newline="\n") as f:
            f.write(write(plan, doc["name"], only))
        with open(part, encoding="ascii", newline="") as f:
            check(f.read(), plan, only)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    legs = [x for x in plan.legs if not only or x.op["id"] == only]
    rec = {"path": os.path.abspath(path), "format": "gcode", "units": "mm", "when": time.time(),
           "size_mm": [round(v, 3) for v in plan.size], "machine": plan.machine["name"], "place": list(plan.place),
           "seconds": round(sum(x.seconds for x in legs)), "operations": [x.op["name"] for x in legs]}
    doc["exports"].append(rec)
    return rec


def save_each(doc: dict, plan, folder: str, base: str) -> list[dict]:
    """Un archivo por operación, numerados en su orden. Cada uno empieza y acaba con el láser apagado."""
    return [save(doc, plan, os.path.join(folder, name), x.op["id"]) for name, x in zip(each_names(plan, base), plan.legs)]


def each_names(plan, base: str) -> list[str]:
    return [f"{base} {n} {_plain(x.op['name']).replace('/', ' ').replace(':', ' ')}{EXT}" for n, x in enumerate(plan.legs, 1)]


# ------------------------------------------------------------------ contra el dibujo
def against_design(doc: dict, vd: dict, plan, burn: Burn, px_mm: float = 10.0) -> dict:
    """Pinta el diseño con el pintor de Vector (que no sabe nada del recorrido) y lo quemado según el archivo leído, y mide
    en mm lo que se separan: {extra_mm: lo quemado más lejos del dibujo, missing_mm: lo dibujado más lejos de lo quemado}."""
    import copy
    import cv2
    import vector_model as VM
    import vector_render as VR
    from engraving import operations as OP
    from engraving import products as PR
    kinds = {x.op["key"]: x.op["kind"] for x in plan.legs}
    d = PR.strip_guides(copy.deepcopy(vd))
    thin = 0.1 * PR.MM_PX
    for lay in VM.layers(d):
        for n, _p, _i in VM.walk(lay):
            if n.get("type") in ("image", "raster"):
                n["visible"] = n.get("visible", True) and "image" in kinds
                continue
            st = n.get("style")
            if not st:
                continue
            f, s = OP._hex(st.get("fill")), OP._hex(st.get("stroke")) if (st.get("stroke_w") or 0) > 0 else None
            kf, ks = kinds.get(f"fill:{f}"), kinds.get(f"line:{s}")
            full = f and kf == "fill" or s and ks == "fill"
            edge = f and kf in ("line", "cut") or s and ks in ("line", "cut")
            st.update(fill="#000000" if full else None, stroke="#000000" if edge else None, stroke_w=thin)
            st.pop("width", None)
    d["artboards"][0]["bg"] = "#FFFFFF"
    q = VR.render_image(d, 0, px_mm / PR.MM_PX).convertToFormat(VR.QImage.Format_Grayscale8)
    ink = np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width()] < 128
    h, w = ink.shape
    lit = np.zeros((h, w), np.uint8)
    m = burn.moves
    p = np.vstack([[0, 0], m[:-1, :2]])
    on = m[:, 2] > 0
    s = (np.stack([p[on], m[on, :2]], 1) - (plan.place[0], plan.place[1] + plan.size[1])) * (px_mm, -px_mm) - .5
    cv2.polylines(lit, list(np.round(s * 16).astype(np.int32)), False, 255, 1, cv2.LINE_8, 4)
    lit = lit > 0

    def far(a, b):
        if not a.any():
            return 0.0
        if not b.any():
            return float("inf")
        dist = cv2.distanceTransform((~b).astype(np.uint8), cv2.DIST_L2, 5)
        return float(dist[a].max()) / px_mm
    return {"extra_mm": far(lit, ink), "missing_mm": far(ink, lit)}
