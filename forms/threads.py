"""Roscas y tornillos como datos (sin Qt ni OCCT). Medidas en mm.

Solo entra una fila si coincide en dos fuentes publicadas o en una fuente y la fórmula de su norma (`SOURCES`, leídas el
22-12-2026); las normas de pago no se han leído. Fuera por eso: Tr con paso 8 (las fuentes dan holguras distintas), G 1/16,
1 3/8, 1 5/8, 1 7/8, 3 1/4 y 3 3/4, 9/16-18 y 5/8-18 UNF (broca publicada menor que la rosca), UNC y UNF de más de 1″ (sin broca) y los pasantes de más de M10 (no coinciden).
"""
from __future__ import annotations

import math

SOURCES = {
    "M": ("ISO 261 / ISO 262", ("https://en.wikipedia.org/wiki/ISO_metric_screw_thread",
                                "https://get-it-made.co.uk/resources/metric-thread-chart",
                                "https://amesweb.info/Screws/metric-tap-drill-chart.aspx")),
    "G": ("ISO 228", ("https://en.wikipedia.org/wiki/British_Standard_Pipe",
                      "https://www.engineeringtoolbox.com/iso-228-pipe-threads-d_2037.html")),
    "UN": ("ASME B1.1", ("https://en.wikipedia.org/wiki/Unified_Thread_Standard",
                         "https://www.engineeringtoolbox.com/unified-screw-threads-unc-unf-d_1809.html")),
    "Tr": ("ISO 2904", ("https://amesweb.info/Screws/trapezoidal-thread-chart.aspx",
                        "https://www.engineeringtoolbox.com/trapezoidal-metric-screw-threads-d_2042.html")),
    "screw": ("ISO 273, ISO 4762 e ISO 10642", ("https://optimas.com/technical-resources/tapping-sizes/",
                                                "https://amesweb.info/Screws/Metric-Counterbore-Hole-Dimensions-Chart.aspx",
                                                "https://www.fasten.it/es/norms/norm/din_en_iso_4762",
                                                "https://www.westfieldfasteners.co.uk/Standards/ScrewBolt-SHCsk-M.html")),
}
KINDS = {"M": "Métrica", "MF": "Métrica fina", "G": "Tubo G", "UNC": "UNC", "UNF": "UNF", "Tr": "Trapezoidal"}

# diámetro, paso, broca
_M = ((1, .25, .75), (1.2, .25, .95), (1.4, .3, 1.1), (1.6, .35, 1.25), (1.8, .35, 1.45), (2, .4, 1.6), (2.5, .45, 2.05),
      (3, .5, 2.5), (3.5, .6, 2.9), (4, .7, 3.3), (5, .8, 4.2), (6, 1, 5), (7, 1, 6), (8, 1.25, 6.8), (10, 1.5, 8.5),
      (12, 1.75, 10.2), (14, 2, 12), (16, 2, 14), (18, 2.5, 15.5), (20, 2.5, 17.5), (22, 2.5, 19.5), (24, 3, 21),
      (27, 3, 24), (30, 3.5, 26.5), (33, 3.5, 29.5), (36, 4, 32), (39, 4, 35), (42, 4.5, 37.5), (45, 4.5, 40.5),
      (48, 5, 43), (52, 5, 47), (56, 5.5, 50.5), (60, 5.5, 54.5), (64, 6, 58))
_MF = ((1, .2, .8), (1.2, .2, 1), (1.4, .2, 1.2), (1.6, .2, 1.4), (1.8, .2, 1.6), (2, .25, 1.75), (2.5, .35, 2.15),
       (3, .35, 2.65), (3.5, .35, 3.15), (4, .5, 3.5), (5, .5, 4.5), (6, .75, 5.2), (7, .75, 6.2), (8, 1, 7), (8, .75, 7.2),
       (10, 1.25, 8.8), (10, 1, 9), (12, 1.5, 10.5), (12, 1.25, 10.8), (14, 1.5, 12.5), (16, 1.5, 14.5), (18, 2, 16),
       (18, 1.5, 16.5), (20, 2, 18), (20, 1.5, 18.5), (22, 2, 20), (22, 1.5, 20.5), (24, 2, 22), (27, 2, 25), (30, 2, 28),
       (33, 2, 31), (36, 3, 33), (39, 3, 36), (42, 3, 39), (45, 3, 42), (48, 3, 45), (52, 4, 48), (56, 4, 52), (60, 4, 56),
       (64, 4, 60))
# nombre, hilos por pulgada, diámetro mayor, menor, broca
_G = (("1/8", 28, 9.728, 8.566, 8.8), ("1/4", 19, 13.157, 11.445, 11.8), ("3/8", 19, 16.662, 14.950, 15.25),
      ("1/2", 14, 20.955, 18.631, 19), ("5/8", 14, 22.911, 20.587, 21), ("3/4", 14, 26.441, 24.117, 24.5),
      ("7/8", 14, 30.201, 27.877, 28.25), ("1", 11, 33.249, 30.291, 30.75), ("1 1/8", 11, 37.897, 34.939, 35.3),
      ("1 1/4", 11, 41.910, 38.952, 39.25), ("1 1/2", 11, 47.803, 44.845, 45.25), ("1 3/4", 11, 53.746, 50.788, 51.1),
      ("2", 11, 59.614, 56.656, 57), ("2 1/4", 11, 65.710, 62.752, 63.1), ("2 1/2", 11, 75.184, 72.226, 72.6),
      ("2 3/4", 11, 81.534, 78.576, 78.9), ("3", 11, 87.884, 84.926, 85.3), ("3 1/2", 11, 100.330, 97.372, 97.7),
      ("4", 11, 113.030, 110.072, 110.4))
# nombre, diámetro en pulgadas, (hilos, broca en pulgadas) de UNC y de UNF
_UN = (("#0", .06, None, (80, 3 / 64)), ("#1", .073, (64, .0595), (72, .0595)), ("#2", .086, (56, .07), (64, .07)),
       ("#3", .099, (48, .0785), (56, .082)), ("#4", .112, (40, .089), (48, .0935)), ("#5", .125, (40, .1015), (44, .104)),
       ("#6", .138, (32, .1065), (40, .113)), ("#8", .164, (32, .136), (36, .136)), ("#10", .19, (24, .1495), (32, .159)),
       ("#12", .216, (24, .177), (28, .182)), ("1/4", .25, (20, .201), (28, .213)), ("5/16", .3125, (18, .257), (24, .272)),
       ("3/8", .375, (16, 5 / 16), (24, .332)), ("7/16", .4375, (14, .368), (20, 25 / 64)),
       ("1/2", .5, (13, 27 / 64), (20, 29 / 64)), ("9/16", .5625, (12, 31 / 64), None),
       ("5/8", .625, (11, 17 / 32), None), ("3/4", .75, (10, 21 / 32), (16, 11 / 16)),
       ("7/8", .875, (9, 49 / 64), (14, 51 / 64)), ("1", 1.0, (8, .875), (12, 59 / 64)))
_TR = ((8, (1.5,)), (9, (2, 1.5)), (10, (2, 1.5)), (11, (3, 2)), (12, (3, 2)), (14, (3, 2)), (16, (4, 3, 2)), (18, (4, 3, 2)),
       (20, (4, 3, 2)), (22, (5, 3)), (24, (5, 3)), (26, (5, 3)), (28, (5, 3)), (30, (6, 3, 10)), (32, (6, 3, 10)),
       (34, (6, 3, 10)), (36, (6, 3, 10)), (38, (7, 3, 10)), (40, (7, 3, 10)))
# tornillo: pasante medio, cajeado (ancho, hondo) recomendado, avellanado a 90° (ancho)
SCREWS = {"M3": (3.4, 6.5, 3, 6.72), "M4": (4.5, 8.25, 4, 8.96), "M5": (5.5, 9.75, 5, 11.2), "M6": (6.6, 11.25, 6, 13.44),
          "M8": (9, 14.25, 8, 17.92), "M10": (11, 17.25, 10, 22.4)}


def _row(kind: str, size: str, d: float, pitch: float, drill: float, label: str, fam: str, angle: float) -> dict:
    """`d` = diámetro nominal, `minor` = el de las crestas de la tuerca, `major` = el fondo de su rosca."""
    major = d
    if fam == "G":
        minor = d - 1.280654 * pitch
    elif fam == "Tr":
        minor, major = d - pitch, d + 2 * (.15 if pitch == 1.5 else .25 if pitch <= 5 else .5)
    else:
        minor = d - 1.25 * math.sqrt(3) / 2 * pitch
    return {"kind": kind, "size": size, "d": float(d), "pitch": float(pitch), "drill": round(float(drill), 4), "minor": minor,
            "major": major, "label": label, "angle": angle, "norm": SOURCES[fam][0]}


def _build() -> list[dict]:
    out = [_row("M", f"M{d:g}", d, p, b, f"M{d:g}", "M", 60) for d, p, b in _M]
    out += [_row("MF", f"M{d:g}", d, p, b, f"M{d:g} × {p:g}", "M", 60) for d, p, b in _MF]
    out += [_row("G", f"G {n}", d, 25.4 / t, b, f"G {n}", "G", 55) for n, t, d, _, b in _G]
    for k, i in (("UNC", 2), ("UNF", 3)):
        out += [_row(k, r[0], r[1] * 25.4, 25.4 / r[i][0], r[i][1] * 25.4, f"{r[0]}-{r[i][0]} {k}", "UN", 60)
                for r in _UN if r[i]]
    out += [_row("Tr", f"Tr {d}", d, p, d - p, f"Tr {d} × {p:g}", "Tr", 30) for d, ps in _TR for p in ps]
    return out


ROWS = _build()


def sizes(kind: str) -> list[str]:
    return list(dict.fromkeys(r["size"] for r in ROWS if r["kind"] == kind))


def pitches(kind: str, size: str) -> list[float]:
    """Los pasos de una medida; el primero, el habitual."""
    return [r["pitch"] for r in ROWS if (r["kind"], r["size"]) == (kind, size)]


def find(kind: str, size: str, pitch: float | None = None) -> dict:
    """La fila de una rosca (sin paso, el habitual). `ValueError` si no está: nunca se da otra parecida."""
    for r in ROWS:
        if (r["kind"], r["size"]) == (kind, size) and (pitch is None or abs(r["pitch"] - pitch) < 1e-6):
            return dict(r)
    raise ValueError(f"No tengo la rosca {size}" + (f" de paso {pitch:g} mm" if pitch else ""))
