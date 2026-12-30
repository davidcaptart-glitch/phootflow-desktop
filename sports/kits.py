"""Color de equipación de SPORTS STUDIO (sin Qt, sin biometría).

Solo mira la **ropa**: el torso de cada persona que detecta YOLOX en el análisis de Events (`ph.objects`), nunca la
cara. Los colores de cada equipo salen del texto que el usuario ya escribe en la ficha («rojo y blanco», «azulgrana»,
«#0A2A6C») y del rival del evento (`rival_colors`). El resultado es una **sugerencia** de equipo por persona; quien
decide es la persona (`sports.assign`).

Distancia: Lab con la luminosidad a la mitad (las sombras y la luz de pabellón cambian mucho L y poco a/b).
"""
from __future__ import annotations

import re
import unicodedata

import cv2
import numpy as np

# colores por nombre en sRGB (los habituales en equipaciones)
NAMES = {
    "blanco": "#F2F2F2", "negro": "#151515", "gris": "#808080", "plata": "#B8B8B8", "plateado": "#B8B8B8",
    "rojo": "#C8102E", "granate": "#7A1F2B", "grana": "#7A1F2B", "burdeos": "#6D1A2A", "rosa": "#F08CB4",
    "fucsia": "#D61F84", "naranja": "#F26B1D", "amarillo": "#F7D417", "dorado": "#C9A23A", "oro": "#C9A23A",
    "verde": "#1E8A3C", "verde claro": "#7CC243", "verde oscuro": "#0E4D2A", "turquesa": "#1BB3B0",
    "celeste": "#74B5E4", "azul claro": "#74B5E4", "azul cielo": "#74B5E4", "azul": "#1F4FB4",
    "azul marino": "#13254F", "marino": "#13254F", "azul oscuro": "#13254F", "morado": "#5B2C83",
    "violeta": "#5B2C83", "lila": "#A98BC6", "purpura": "#5B2C83", "marron": "#6B4226", "beige": "#D8C7A0",
    "crema": "#EDE3C8",
}
# compuestos de la jerga deportiva
COMPOUNDS = {
    "azulgrana": ("azul", "grana"), "blaugrana": ("azul", "grana"), "rojiblanco": ("rojo", "blanco"),
    "rojiblanca": ("rojo", "blanco"), "blanquiazul": ("blanco", "azul"), "blanquiazules": ("blanco", "azul"),
    "verdiblanco": ("verde", "blanco"), "verdiblanca": ("verde", "blanco"), "albiceleste": ("blanco", "celeste"),
    "rojinegro": ("rojo", "negro"), "rojinegra": ("rojo", "negro"), "blanquinegro": ("blanco", "negro"),
    "albinegro": ("blanco", "negro"), "aurinegro": ("amarillo", "negro"), "rojiazul": ("rojo", "azul"),
    "blanquivioleta": ("blanco", "violeta"), "blanquirrojo": ("blanco", "rojo"), "merengue": ("blanco",),
}
_HEX = re.compile(r"#([0-9a-fA-F]{6})\b")
KIT_MAX = 30.0         # distancia por encima de la cual no se parece a ningún equipo
KIT_MARGIN = 6.0       # ventaja mínima sobre el segundo equipo para sugerir
MIN_PERSON_H = 0.18    # personas más pequeñas (alto relativo de la foto) no se miran
MIN_PERSON_P = 0.40
MAX_PERSONS = 8


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def hex_to_lab(h: str) -> np.ndarray:
    h = h.lstrip("#")
    rgb = np.array([[[int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]]], np.float32)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[0, 0]


def hex_colors(text: str) -> list[str]:
    """Colores «#RRGGBB» del texto de la ficha, en el orden en que se escriben (el primero = el principal)."""
    t = _plain(text)
    found: list[tuple[int, str]] = []
    for m in _HEX.finditer(str(text or "")):
        found.append((m.start(), "#" + m.group(1)))
    taken = []                                         # tramos ya usados (para que «azul marino» no dé también «azul»)
    for word, parts in COMPOUNDS.items():
        for m in re.finditer(r"\b" + word + r"\b", t):
            taken.append((m.start(), m.end()))
            for i, p in enumerate(parts):
                found.append((m.start() + i, NAMES[p]))
    for name in sorted(NAMES, key=len, reverse=True):
        for m in re.finditer(r"\b" + re.escape(name) + r"(s|es|a|as)?\b", t):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append((m.start(), NAMES[name]))
    out, seen = [], set()
    for _, h in sorted(found):
        if h.upper() not in seen:
            seen.add(h.upper())
            out.append(h)
    return out


def parse_colors(text: str) -> list[np.ndarray]:
    """Los mismos colores, en Lab."""
    return [hex_to_lab(h) for h in hex_colors(text)]


def distance(a: np.ndarray, b: np.ndarray) -> float:
    d = np.asarray(a, np.float32) - np.asarray(b, np.float32)
    return float(np.sqrt((0.5 * d[0]) ** 2 + d[1] ** 2 + d[2] ** 2))


def torso_box(box) -> tuple[float, float, float, float]:
    """Torso de una caja de persona (normalizada): centro del ancho, del 18 % al 52 % del alto."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return x0 + 0.25 * w, y0 + 0.18 * h, x1 - 0.25 * w, y0 + 0.52 * h


def persons(objects, min_h: float = MIN_PERSON_H) -> list[tuple[float, tuple]]:
    """[(confianza, (x0, y0, x1, y1))] de las personas que cuentan, las más grandes primero."""
    out = []
    for o in objects or []:
        if len(o) >= 6 and o[0] == "persona" and float(o[1]) >= MIN_PERSON_P and (o[5] - o[3]) >= min_h:
            out.append((float(o[1]), tuple(float(v) for v in o[2:6])))
    out.sort(key=lambda p: -(p[1][3] - p[1][1]) * (p[1][2] - p[1][0]))
    return out[:MAX_PERSONS]


def kit_colors(rgb01: np.ndarray, box, k: int = 3) -> list[tuple[np.ndarray, float]]:
    """Colores dominantes del torso: [(Lab, parte 0..1)] de mayor a menor. Vacío si el recorte es diminuto."""
    hgt, wid = rgb01.shape[:2]
    x0, y0, x1, y1 = torso_box(box)
    c = rgb01[max(0, int(y0 * hgt)):min(hgt, int(y1 * hgt)), max(0, int(x0 * wid)):min(wid, int(x1 * wid))]
    if c.shape[0] < 6 or c.shape[1] < 6:
        return []
    if max(c.shape[:2]) > 64:
        s = 64 / max(c.shape[:2])
        c = cv2.resize(c, (max(2, int(c.shape[1] * s)), max(2, int(c.shape[0] * s))), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(np.ascontiguousarray(c, np.float32), cv2.COLOR_RGB2LAB).reshape(-1, 3)
    k = min(k, len(lab))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    cv2.setRNGSeed(1)
    _, lbl, centers = cv2.kmeans(lab, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(lbl.ravel(), minlength=k) / float(len(lbl))
    order = np.argsort(-share)
    return [(centers[i], float(share[i])) for i in order if share[i] >= 0.15]


def match(colors: list[tuple[np.ndarray, float]], palettes: dict[str, list[np.ndarray]]) -> tuple[str, float, float]:
    """Equipo cuya paleta se parece más a los colores del torso: (ref, puntuación 0..1, distancia). ("", 0, inf) si
    ninguno pasa el umbral o dos equipos se parecen igual (p. ej. los dos de blanco)."""
    usable = {r: p for r, p in palettes.items() if p}
    if not colors or not usable:
        return "", 0.0, float("inf")
    tot = sum(s for _, s in colors[:2]) or 1.0
    dists = {}
    for ref, pal in usable.items():
        # cada color del torso contra el más parecido de la paleta, ponderado por su parte
        dists[ref] = sum(s * min(distance(c, p) for p in pal) for c, s in colors[:2]) / tot
    best = sorted(dists.items(), key=lambda kv: kv[1])
    ref, d = best[0]
    if d > KIT_MAX:
        return "", 0.0, d
    margin = best[1][1] - d if len(best) > 1 else KIT_MAX
    if margin < KIT_MARGIN:
        return "", 0.0, d
    score = (1.0 - d / KIT_MAX) * min(1.0, margin / (2 * KIT_MARGIN))
    return ref, round(float(score), 3), d
