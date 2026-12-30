"""Notas, tonos y acordes con sus nombres de aquí (Do, Re, Mi…), sin Qt.

`parse("La m7")` → `Chord`; también entiende «Am7», «Lam7» o «Sib». `name_of` escribe siempre igual: «La m», «Do7», «Sol sus4».
Un tono es un acorde mayor o menor («Do», «La m»)."""
from __future__ import annotations

import re
from dataclasses import dataclass

SHARP = ("Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si")
FLAT = ("Do", "Reb", "Re", "Mib", "Mi", "Fa", "Solb", "Sol", "Lab", "La", "Sib", "Si")
KINDS = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10), "maj7": (0, 4, 7, 11), "sus4": (0, 5, 7), "sus2": (0, 2, 7), "6": (0, 4, 7, 9),
         "m6": (0, 3, 7, 9), "9": (0, 4, 7, 10, 14), "dis": (0, 3, 6), "dis7": (0, 3, 6, 9), "m7b5": (0, 3, 6, 10), "aum": (0, 4, 8)}
MAJOR, MINOR = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10)
_ROOT = {"do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11, "c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_SAME = {"M": "", "may": "", "maj": "", "min": "m", "-": "m", "M7": "maj7", "may7": "maj7", "Δ": "maj7", "min7": "m7", "-7": "m7", "dim": "dis", "°": "dis", "o": "dis",
         "dim7": "dis7", "°7": "dis7", "ø": "m7b5", "aug": "aum", "+": "aum", "sus": "sus4"}
# por grados del tono: las de siempre, de nadie
PROGRESSIONS = {"major": (("La de siempre", (1, 5, 6, 4)), ("Nostálgica", (6, 4, 1, 5)), ("Años cincuenta", (1, 6, 4, 5)), ("Tranquila", (1, 4, 1, 5))),
                "minor": (("Épica", (1, 6, 3, 7)), ("Andaluza", (1, 7, 6, -5)), ("Oscura", (1, 4, 1, -5)), ("Que sube", (6, 7, 1, 1)))}


@dataclass(frozen=True)
class Chord:
    root: int                       # 0 = Do
    kind: str = ""
    flat: bool = False              # escribirlo con bemoles

    @property
    def tones(self) -> tuple[int, ...]:
        return KINDS[self.kind]


def parse(text: str) -> Chord | None:
    """El acorde de ese texto, o None si no se entiende."""
    m = re.fullmatch(r"\s*(do|re|mi|fa|sol|la|si|[a-g])\s*([#♯b♭]?)\s*(.*?)\s*", str(text), re.IGNORECASE)
    if not m:
        return None
    root, sign, kind = _ROOT[m[1].lower()], m[2].lower(), m[3].replace(" ", "")
    kind = _SAME.get(kind, kind)
    if kind not in KINDS:
        return None
    return Chord((root + (1 if sign in ("#", "♯") else -1 if sign else 0)) % 12, kind, sign in ("b", "♭"))


def name_of(c: Chord) -> str:
    return (FLAT if c.flat else SHARP)[c.root] + (" " if c.kind[:1].isalpha() else "") + c.kind


def note_name(pitch: int, flat: bool = False) -> str:
    """«La4» para la nota 69."""
    return f"{(FLAT if flat else SHARP)[pitch % 12]}{pitch // 12 - 1}"


# ------------------------------------------------------------------ tonos
def key_of(text: str) -> Chord | None:
    """El tono, con los bemoles que le tocan; None si no es un tono."""
    c = parse(text)
    if c is None or c.kind not in ("", "m"):
        return None
    flats = (5, 10, 3, 8, 1) if c.kind == "" else (2, 7, 0, 5, 10, 3)
    return Chord(c.root, c.kind, c.flat or (c.root in flats and "#" not in str(text)))


def scale(key: Chord) -> tuple[int, ...]:
    """Las siete notas del tono, desde la suya."""
    return tuple((key.root + d) % 12 for d in (MINOR if key.kind == "m" else MAJOR))


def chords_in(key: Chord) -> list[Chord]:
    """Los acordes de tres notas del tono, del primer grado al séptimo."""
    s = scale(key)
    out = []
    for i in range(7):
        t = tuple(sorted((s[(i + j) % 7] - s[i]) % 12 for j in (0, 2, 4)))
        out.append(Chord(s[i], next(k for k in ("", "m", "dis") if KINDS[k] == t), key.flat))
    return out


def progression(key: Chord, degrees) -> list[Chord]:
    """−5 = el quinto en mayor, el que pide volver a un tono menor."""
    own = chords_in(key)
    return [Chord(own[-d - 1].root, "", key.flat) if d < 0 else own[d - 1] for d in degrees]


def fit(pitch: int, key: Chord) -> int:
    """La nota del tono más cercana (a igual distancia, la de abajo)."""
    s = set(scale(key))
    return next(p for d in range(12) for p in (pitch - d, pitch + d) if p % 12 in s)


# ------------------------------------------------------------------ colocar y reconocer
def voicing(c: Chord, before=None, middle: int = 62) -> list[int]:
    """Las notas de un acorde alrededor de `middle`; con las del anterior delante, la postura que menos mueve la mano."""
    pcs = [(c.root + t) % 12 for t in c.tones]
    aim = sorted(before) if before else [middle - 4, middle, middle + 4]
    best = None
    for low in range(middle - 11, middle + 5):
        if low % 12 in pcs:
            i = pcs.index(low % 12)
            got = [low]
            for pc in pcs[i + 1:] + pcs[:i]:
                got.append(got[-1] + ((pc - got[-1]) % 12 or 12))
            far = sum(min(abs(p - q) for q in aim) for p in got) + sum(min(abs(p - q) for p in got) for q in aim) + abs(sum(got) / len(got) - middle) * 0.3
            if best is None or far < best[0]:
                best = (far, got)
    return best[1]


def guess(pitches, flat: bool = False) -> Chord | None:
    """El acorde que forman esas notas, o None si no está claro. La más grave manda si caben dos."""
    ps = sorted(pitches)
    pcs = {p % 12 for p in ps}
    if len(pcs) < 3:
        return None
    for root in [ps[0] % 12] + sorted(pcs - {ps[0] % 12}):
        for k, t in KINDS.items():
            if {(root + x) % 12 for x in t} == pcs:
                return Chord(root, k, flat)
    return None
