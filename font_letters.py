"""LETRA, el generador de fuentes de VECTOR (D-527, D-540): los esqueletos propios de cada letra (sin ventanas).

Una letra no es un dibujo: son **trazos con medidas**. Aquí se dice por dónde pasa cada trazo según el grosor, la anchura, la altura de la x… y el
contorno se hace pasando una plumilla por encima (`rough`). Por eso mezclar dos de nuestras fuentes es promediar sus medidas y todas las letras casan.

Unidades de fuente: 1000 por cuadratín, la y hacia arriba y el 0 en la línea de base. Un trazo = {"nodes": [{p, i, o}…] (los nodos de VECTOR), "closed",
"part"}; `part` = la pieza que comparten varias letras (la panza de la b, la d, la p…): moverla en una las cambia todas."""
from __future__ import annotations

import math
import unicodedata

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QTransform

ASC, CAP, DESC = 740, 700, 220
# w grosor · x altura de la x · wd anchura · k curvas (0,5 redondas … 1 cuadradas) · con contraste · sl inclinación · end final de los trazos
BASE = {"w": 88.0, "x": 500.0, "wd": 1.0, "k": .56, "con": 0.0, "sl": 0.0, "end": "flat"}
KINDS = {"palo": {}, "redonda": {"end": "round", "w": 104.0, "k": .6}, "clasica": {"con": .62, "end": "serif", "w": 96.0, "wd": .98},
         "cuadrada": {"k": .9, "w": 84.0}, "estrecha": {"wd": .72, "w": 92.0, "k": .72, "x": 540.0}, "gorda": {"w": 172.0, "wd": 1.16, "k": .62, "x": 530.0}}
NAMES = {"palo": "Palo seco", "redonda": "Redonda", "clasica": "Clásica", "cuadrada": "Cuadrada", "estrecha": "Estrecha", "gorda": "Gruesa"}
ENDS = (("flat", "Recto"), ("round", "Redondo"), ("serif", "Con remate"))
MARKS = {"\u0301": "acute", "\u0300": "grave", "\u0302": "circumflex", "\u0308": "dieresis", "\u0303": "tilde", "\u030a": "ring", "\u0327": "cedilla", "\u030c": "caron",
         "\u0304": "macron"}
LOWER, UPPER, DIGITS = "abcdefghijklmnñopqrstuvwxyz", "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ", "0123456789"
ACCENTED = "áàâäãåāçčéèêëēíìîïīóòôöõōšúùûüūýÿžÁÀÂÄÃÅĀÇČÉÈÊËĒÍÌÎÏĪÓÒÔÖÕŌŠÚÙÛÜŪÝŸŽ"
SIGNS = ".,:;…·•!¡?¿'\"‘’‚“”„«»‹›()[]{}/\\|-–—_+−×÷=<>±*#%&@$€£¥¢§©®™ªº°^~`´¨¸¬¹²³½¼¾ßæÆœŒøØıðÐþÞµ"
CHARS = LOWER + UPPER + DIGITS + ACCENTED + SIGNS
SPANISH = "áéíóúüñçÁÉÍÓÚÜÑÇ¿¡«»ºª"                          # lo que se comprueba en «Tildes, ñ y ç»
DIAGONAL = "kvwxyzAKMNRVWXYZ147"                          # se alargan y se cortan rectas, a ras de las líneas


def mixed(parts) -> dict:
    """La mezcla de verdad: la media de las medidas. `parts` = [(cuál, cuánto)…]."""
    n = sum(q for _k, q in parts) or 1
    all_ = [({**BASE, **KINDS[k]}, q) for k, q in parts]
    out = {f: sum(s[f] * q for s, q in all_) / n for f in ("w", "x", "wd", "k", "con", "sl")}
    ends: dict = {}
    for s, q in all_:
        ends[s["end"]] = ends.get(s["end"], 0) + q
    out["end"] = max(ends, key=ends.get) if ends else "flat"
    return out


# ---------------------------------------------------------------- por dónde pasa cada trazo
def M(x, y): return ("M", x, y)
def L(x, y): return ("L", x, y)
def Q(a, z, x, y): return ("Q", a, z, x, y)               # curva hacia (x, y) con la esquina en (a, z)


def _ring(l, r, b, t):  # noqa: E741
    c, m = (l + r) / 2, (b + t) / 2
    return [M(l, m), Q(l, t, c, t), Q(r, t, r, m), Q(r, b, c, b), Q(l, b, l, m)]


def _sbend(l, r, b, t, m):  # noqa: E741
    c = (l + r) / 2
    return [M(r, t - (t - m) * .45), Q(r, t, c, t), Q(l, t, l, (t + m) / 2), Q(l, m, c, m), Q(r, m, r, (b + m) / 2), Q(r, b, c, b), Q(l, b, l, b + (m - b) * .45)]


def _measures(p: dict) -> dict:
    h, hb, X, wd = p["w"] / 2, p["w"] / 2 * (1 - p["con"]), p["x"], p["wd"]
    W = 440 * wd + p["w"] * .55
    CW = 560 * wd + p["w"] * .5
    N = CW * .86
    return dict(h=h, hb=hb, X=X, W=W, l=h, r=W - h, c=W / 2, b=hb, t=X - hb, m=X / 2, f=W * .72, CW=CW, R=CW - h, C=CW / 2, T=CAP - hb, N=N, rn=N - h, w=p["w"], A=ASC, H=CAP, D=DESC)


def _lower(ch: str, v: dict):
    h, hb, X, W, l, r, c, b, t, m, f, w, A, D = (v[k] for k in "h hb X W l r c b t m f w A D".split())  # noqa: E741
    bowl = ("bowl", _ring(l, r, b, t))
    arch = ("arch", [M(l, m), Q(l, t, c, t), Q(r, t, r, X * .6), L(r, 0)])
    dot = X + 130
    lm = l + (r - l) * .84
    table = {
        "a": lambda: ([[M(l * 1.15, X * .76), Q(l * 1.15, t, c, t), Q(r, t, r, X * .64), L(r, 0)],
                       [M(r, X * .57), L(c, X * .57), Q(l, X * .57, l, X * .29), Q(l, b, c * .94, b), Q(r, b, r, X * .34)]], W),
        "b": lambda: ([[M(l, 0), L(l, A)], bowl], W), "d": lambda: ([[M(r, 0), L(r, A)], bowl], W),
        "p": lambda: ([[M(l, -D), L(l, X)], bowl], W), "q": lambda: ([[M(r, -D), L(r, X)], bowl], W), "o": lambda: ([bowl], W),
        "c": lambda: ([[M(r, X * .7), Q(r, t, c, t), Q(l, t, l, m), Q(l, b, c, b), Q(r, b, r, X * .3)]], W * .96),
        "e": lambda: ([[M(l, m), L(r, m), Q(r, t, c, t), Q(l, t, l, m), Q(l, b, c, b), Q(r * .98, b, r * .98, X * .25)]], W),
        "f": lambda: ([[M(f, A - hb), Q(f * .42, A - hb, f * .42, A - 175), L(f * .42, 0)], [M(0, t), L(f * .95, t)]], f * .95),
        "g": lambda: ([bowl, [M(r, X), L(r, -D * .3), Q(r, -D + hb, c, -D + hb), Q(l * 1.1, -D + hb, l * 1.1, -D * .45)]], W),
        "h": lambda: ([[M(l, 0), L(l, A)], arch], W), "n": lambda: ([[M(l, 0), L(l, X)], arch], W),
        "i": lambda: ([[M(l, 0), L(l, X)], [M(l, dot), L(l, dot + 1 + w * .85)]], 2 * h), "ı": lambda: ([[M(l, 0), L(l, X)]], 2 * h),
        "j": lambda: ([[M(l + 60, X), L(l + 60, -D * .35), Q(l + 60, -D + hb, -20, -D + hb)], [M(l + 60, dot), L(l + 60, dot + 1 + w * .85)]], 2 * h + 60),
        "k": lambda: ([[M(l, 0), L(l, A)], [M(r, X), L(l, X * .34)], [M(l + (r - l) * .3, X * .5), L(r + 6, 0)]], W * .98), "l": lambda: ([[M(l, 0), L(l, A)]], 2 * h),
        "m": lambda: ([[M(l, 0), L(l, X)], [M(l, m), Q(l, t, (l + lm) / 2, t), Q(lm, t, lm, X * .6), L(lm, 0)],
                       [M(lm, m), Q(lm, t, (3 * lm - l) / 2, t), Q(2 * lm - l, t, 2 * lm - l, X * .6), L(2 * lm - l, 0)]], 2 * h + (r - l) * 1.68),
        "r": lambda: ([[M(l, 0), L(l, X)], [M(l, m), Q(l, t, W * .68, t)]], W * .7), "s": lambda: ([_sbend(l, r * .94, b, t, m)], W * .94),
        "t": lambda: ([[M(f * .42, X * 1.3), L(f * .42, X * .32), Q(f * .42, b, f, b)], [M(0, t), L(f, t)]], f),
        "u": lambda: ([[M(l, X), L(l, X * .4), Q(l, b, c, b), Q(r, b, r, m)], [M(r, X), L(r, 0)]], W),
        "µ": lambda: ([[M(l, X), L(l, -D)], [M(l, X * .4), Q(l, b, c, b), Q(r, b, r, m)], [M(r, X), L(r, 0)]], W),
        "v": lambda: ([[M(l * .9, X), L(c, hb * .6), L(W - l * .9, X)]], W), "y": lambda: ([[M(l * .9, X), L(c, hb * .6)], [M(W - l * .9, X), L(W * .3, -D)]], W),
        "w": lambda: ([[M(l * .9, X), L(W * .4, hb * .6), L(W * .75, X * .9), L(W * 1.1, hb * .6), L(W * 1.5 - l * .9, X)]], W * 1.5),
        "x": lambda: ([[M(l, X), L(r, 0)], [M(r, X), L(l, 0)]], W), "z": lambda: ([[M(l * .6, t), L(r, t), L(l, b), L(r + h * .4, b)]], W),
        "ß": lambda: ([[M(l, 0), L(l, A - 170), Q(l, A - hb, c, A - hb), Q(r * .94, A - hb, r * .94, A * .76), Q(r * .94, A * .54, c * .95, A * .54)],
                       [M(c * .95, A * .54), Q(r, A * .54, r, A * .28), Q(r, b, c * .9, b)]], W),
        "ø": lambda: ([bowl, [M(l * .7, -20), L(W - l * .7, X + 20)]], W),
        "ð": lambda: ([bowl, [M(r, m), Q(r, X * 1.15, c * .7, A)], [M(c * .6, X + 60), L(r * 1.02, X + 190)]], W),
        "þ": lambda: ([[M(l, -D), L(l, A)], bowl], W)}
    g = table.get(ch)
    return g() if g else None


def _upper(ch: str, v: dict):
    h, hb, l, b, CW, R, C, T, N, rn, H = (v[k] for k in "h hb l b CW R C T N rn H".split())  # noqa: E741
    mm = H * .5
    table = {
        "A": lambda: ([[M(h * .8, 0), L(C, T), L(CW - h * .8, 0)], [M(CW * .24, H * .28), L(CW * .76, H * .28)]], CW),
        "B": lambda: ([[M(l, b), L(N * .5, b), Q(rn, b, rn, H * .27), Q(rn, H * .53, N * .5, H * .53), L(l, H * .53)],
                       [M(N * .5, H * .53), Q(rn * .94, H * .53, rn * .94, H * .76), Q(rn * .94, T, N * .5, T), L(l, T), L(l, b), L(N * .3, b)]], N),
        "C": lambda: ([[M(R, H * .7), Q(R, T, C, T), Q(l, T, l, mm), Q(l, b, C, b), Q(R, b, R, H * .3)]], CW),
        "D": lambda: ([[M(l, b), L(C * .8, b), Q(R, b, R, mm), Q(R, T, C * .8, T), L(l, T), "Z"]], CW),
        "E": lambda: ([[M(rn, T), L(l, T), L(l, b), L(rn, b)], [M(l, H * .52), L(rn * .9, H * .52)]], N * .95),
        "F": lambda: ([[M(rn, T), L(l, T), L(l, 0)], [M(l, H * .5), L(rn * .9, H * .5)]], N * .92),
        "G": lambda: ([[M(R, H * .72), Q(R, T, C, T), Q(l, T, l, mm), Q(l, b, C, b), Q(R, b, R, H * .3), L(R, H * .45), L(C * 1.05, H * .45)]], CW),
        "H": lambda: ([[M(l, 0), L(l, H)], [M(R, 0), L(R, H)], [M(l, H * .52), L(R, H * .52)]], CW), "I": lambda: ([[M(l, 0), L(l, H)]], 2 * h),
        "J": lambda: ([[M(rn, H), L(rn, H * .3), Q(rn, b, N * .5, b), Q(l, b, l, H * .3)]], N),
        "K": lambda: ([[M(l, 0), L(l, H)], [M(R, H), L(l, H * .34)], [M(CW * .36, H * .5), L(R + 6, 0)]], CW),
        "L": lambda: ([[M(l, H), L(l, b), L(rn, b)]], N * .92), "M": lambda: ([[M(l, 0), L(l, H), L(CW * .6, H * .16), L(CW * 1.2 - h, H), L(CW * 1.2 - h, 0)]], CW * 1.2),
        "N": lambda: ([[M(l, 0), L(l, H), L(R, 0), L(R, H)]], CW), "O": lambda: ([("ring", _ring(l, R + 20, b, T))], CW + 20),
        "P": lambda: ([[M(l, 0), L(l, T), L(N * .5, T), Q(rn, T, rn, H * .7), Q(rn, H * .42, N * .5, H * .42), L(l, H * .42)]], N),
        "Q": lambda: ([("ring", _ring(l, R + 20, b, T)), [M(CW * .6, H * .24), L(R + 20, -30)]], CW + 20),
        "R": lambda: ([[M(l, 0), L(l, T), L(N * .5, T), Q(rn, T, rn, H * .72), Q(rn, H * .45, N * .5, H * .45), L(l, H * .45)], [M(N * .5, H * .45), L(rn, 0)]], N),
        "S": lambda: ([_sbend(l, rn, b, T, mm)], N), "T": lambda: ([[M(0, T), L(N, T)], [M(N / 2, T), L(N / 2, 0)]], N),
        "U": lambda: ([[M(l, H), L(l, H * .36), Q(l, b, C, b), Q(R, b, R, H * .36), L(R, H)]], CW), "V": lambda: ([[M(h * .8, H), L(C, hb), L(CW - h * .8, H)]], CW),
        "W": lambda: ([[M(h * .8, H), L(CW * .38, hb), L(CW * .7, H * .9), L(CW * 1.02, hb), L(CW * 1.4 - h * .8, H)]], CW * 1.4),
        "X": lambda: ([[M(l, H), L(R, 0)], [M(R, H), L(l, 0)]], CW), "Y": lambda: ([[M(h * .8, H), L(C, H * .42), L(CW - h * .8, H)], [M(C, H * .42), L(C, 0)]], CW),
        "Z": lambda: ([[M(l * .6, T), L(rn, T), L(l, b), L(rn + h * .4, b)]], N),
        "Ø": lambda: ([("ring", _ring(l, R + 20, b, T)), [M(l * .7, -20), L(R + 20 + h * .3, H + 20)]], CW + 20),
        "Ð": lambda: ([[M(l + 60, b), L(C * .8 + 60, b), Q(R + 60, b, R + 60, mm), Q(R + 60, T, C * .8 + 60, T), L(l + 60, T), "Z"], [M(0, H * .52), L(C, H * .52)]], CW + 60),
        "Þ": lambda: ([[M(l, 0), L(l, H)], [M(l, H * .78), L(N * .5, H * .78), Q(rn, H * .78, rn, H * .5), Q(rn, H * .22, N * .5, H * .22), L(l, H * .22)]], N),
        "Æ": lambda: ([[M(h * .8, 0), L(CW * .62, T), L(CW * 1.3, T)], [M(CW * .72, T), L(CW * .72, b), L(CW * 1.3, b)], [M(CW * .3, H * .28), L(CW * .72, H * .28)],
                       [M(CW * .72, H * .52), L(CW * 1.22, H * .52)]], CW * 1.3),
        "Œ": lambda: ([[M(CW * .8, T), L(C, T), Q(l, T, l, mm), Q(l, b, C, b), L(CW * .8, b)], [M(CW * 1.38, T), L(CW * .8, T), L(CW * .8, b), L(CW * 1.38, b)],
                       [M(CW * .8, H * .52), L(CW * 1.3, H * .52)]], CW * 1.38)}
    g = table.get(ch)
    return g() if g else None


def _digit(ch: str, v: dict):
    h, W, l, r, c, b, T, H = (v[k] for k in "h W l r c b T H".split())  # noqa: E741
    r95 = l + (r - l) * .95
    table = {
        "0": lambda: ([_ring(l, r + 20, b, T)], W + 20), "1": lambda: ([[M(l * .6, H * .78), L(W * .45, T), L(W * .45, 0)]], W * .45 + h),
        "2": lambda: ([[M(l, H * .7), Q(l, T, c, T), Q(r, T, r, H * .7), Q(r, H * .5, l, b), L(r + h * .4, b)]], W),
        "3": lambda: ([[M(l, H * .78), Q(l, T, c, T), Q(r95, T, r95, H * .76), Q(r95, H * .53, c * .9, H * .53)],
                       [M(c * .9, H * .53), Q(r, H * .53, r, H * .27), Q(r, b, c, b), Q(l, b, l, H * .22)]], W),
        "4": lambda: ([[M(W * .7, 0), L(W * .7, H), L(l * .8, H * .24), L(W + 8, H * .24)]], W + 8),
        "5": lambda: ([[M(r, T), L(l, T), L(l, H * .53), L(c, H * .56), Q(r, H * .56, r, H * .3), Q(r, b, c, b), Q(l, b, l, H * .2)]], W),
        "6": lambda: ([_ring(l, r, b, H * .58), [M(l, H * .3), L(l, H * .46), Q(l, T, c * 1.25, T)]], W), "7": lambda: ([[M(l * .6, T), L(r, T), L(W * .36, 0)]], W),
        "8": lambda: ([_ring(l + (r - l) * .05, r95, H * .53, T), _ring(l, r, b, H * .53)], W),
        "9": lambda: ([_ring(l, r, H * .42, T), [M(r, H * .7), L(r, H * .54), Q(r, b, c * .75, b)]], W)}
    g = table.get(ch)
    return g() if g else None


def _shift(strokes, dx=0.0, dy=0.0, s=1.0):
    def one(o):
        if o == "Z":
            return o
        q = [x * s + (dx if i % 2 == 0 else dy) for i, x in enumerate(o[1:])]
        return (o[0], *q)
    return [(t[0], [one(o) for o in t[1]]) if isinstance(t, tuple) else [one(o) for o in t] for t in strokes]


def _sign(ch: str, v: dict, p: dict):  # noqa: C901
    h, hb, X, W, l, r, c, b, w, CW, H, D, T = (v[k] for k in "h hb X W l r c b w CW H D T".split())  # noqa: E741
    dw = w * 1.02
    dot = lambda x, y: [M(x, y), L(x, y + dw)]  # noqa: E731
    tick = lambda x, y: [M(x + h * .25, y + dw), L(x - h * .45, y - 90)]  # noqa: E731
    quote = lambda x: [M(x, H), L(x, H - 210)]  # noqa: E731
    mid = CAP * .37
    S = 380 * p["wd"] + w * .4                            # el ancho de los signos de cuentas
    sr, sc = S - h, S / 2
    q2 = w * 2.1
    ang = lambda x, y, k: [M(x + k * 130, y + 150), L(x, y), L(x + k * 130, y - 150)]  # noqa: E731
    par = lambda x, k: [M(x + k * 120, ASC + 20), Q(x, H * .75, x, H * .37), Q(x, -H * .01, x + k * 120, -D * .8)]  # noqa: E731
    cur = 230 + w * .5
    pct = W * .62
    simple = {
        ".": lambda: ([dot(l, 0)], w), ",": lambda: ([tick(l, 0)], w), ":": lambda: ([dot(l, 0), dot(l, X - dw)], w), ";": lambda: ([tick(l, 0), dot(l, X - dw)], w),
        "…": lambda: ([dot(l + i * w * 2.1, 0) for i in range(3)], w * 5.2), "·": lambda: ([dot(l, mid - w / 2)], w),
        "•": lambda: ([[M(l * 1.3, mid - w * .8), L(l * 1.3, mid + w * .8)], [M(l * 2.4, mid - w * .8), L(l * 2.4, mid + w * .8)]], w * 1.85),
        "!": lambda: ([dot(l, 0), [M(l, H * .28), L(l, H)]], w), "¡": lambda: ([dot(l, X - dw), [M(l, X - H * .28), L(l, X - H)]], w),
        "?": lambda: ([dot(c * .9, 0), [M(l, H * .74), Q(l, T, c, T), Q(r, T, r, H * .72), Q(r, H * .5, c * .9, H * .44), L(c * .9, H * .28)]], W),
        "¿": lambda: ([dot(W - c * .9, X - dw), [M(W - l, X - H * .74), Q(W - l, X - T, c, X - T), Q(W - r, X - T, W - r, X - H * .72),
                                                  Q(W - r, X - H * .5, W - c * .9, X - H * .44), L(W - c * .9, X - H * .28)]], W),
        "'": lambda: ([quote(l)], w), '"': lambda: ([quote(l), quote(l + q2)], w + q2),
        "’": lambda: ([_shift([tick(l, 0)], 0, H - dw)[0]], w), "‚": lambda: ([tick(l, 0)], w), "‘": lambda: ([[M(l * .55, H - 190), L(l * 1.35, H)]], w),
        "”": lambda: (_shift([tick(l, 0), tick(l + q2, 0)], 0, H - dw), w + q2), "„": lambda: ([tick(l, 0), tick(l + q2, 0)], w + q2),
        "“": lambda: ([[M(l * .55 + i * q2, H - 190), L(l * 1.35 + i * q2, H)] for i in range(2)], w + q2),
        "‹": lambda: ([ang(l * .9, mid, 1)], 130 + w), "›": lambda: ([ang(130 + l * 1.1, mid, -1)], 130 + w),
        "«": lambda: ([ang(l * .9, mid, 1), ang(l * .9 + w + 60, mid, 1)], 190 + 2 * w), "»": lambda: ([ang(130 + l * 1.1, mid, -1), ang(190 + w + l * 1.1, mid, -1)], 190 + 2 * w),
        "(": lambda: ([par(l, 1)], 120 + w), ")": lambda: ([par(120 + l, -1)], 120 + w),
        "[": lambda: ([[M(l + 130, ASC), L(l, ASC), L(l, -D * .7), L(l + 130, -D * .7)]], 130 + l), "]": lambda: ([[M(0, ASC), L(130, ASC), L(130, -D * .7), L(0, -D * .7)]], 130 + l),
        "{": lambda: ([[M(cur, ASC), Q(cur * .5, ASC, cur * .5, ASC * .8), L(cur * .5, H * .5), Q(cur * .5, mid, l * .6, mid), Q(cur * .5, mid, cur * .5, H * .24),
                        L(cur * .5, -D * .3), Q(cur * .5, -D * .75, cur, -D * .75)]], cur),
        "}": lambda: ([[M(0, ASC), Q(cur * .5, ASC, cur * .5, ASC * .8), L(cur * .5, H * .5), Q(cur * .5, mid, cur - l * .6, mid), Q(cur * .5, mid, cur * .5, H * .24),
                        L(cur * .5, -D * .3), Q(cur * .5, -D * .75, 0, -D * .75)]], cur),
        "/": lambda: ([[M(l * .8, -60), L(300 + h, ASC)]], 300 + w), "\\": lambda: ([[M(l * .8, ASC), L(300 + h, -60)]], 300 + w), "|": lambda: ([[M(l, -D), L(l, ASC + 40)]], w),
        "-": lambda: ([[M(0, mid), L(260 * p["wd"], mid)]], 260 * p["wd"]), "–": lambda: ([[M(0, mid), L(480, mid)]], 480), "—": lambda: ([[M(0, mid), L(860, mid)]], 860),
        "_": lambda: ([[M(0, -110), L(500, -110)]], 500), "+": lambda: ([[M(0, mid), L(S, mid)], [M(sc, mid - sc), L(sc, mid + sc)]], S), "−": lambda: ([[M(0, mid), L(S, mid)]], S),
        "±": lambda: ([[M(0, mid + 60), L(S, mid + 60)], [M(sc, mid + 60 - sc * .8), L(sc, mid + 60 + sc * .8)], [M(0, hb), L(S, hb)]], S),
        "×": lambda: ([[M(l, mid - sc * .7), L(sr, mid + sc * .7)], [M(l, mid + sc * .7), L(sr, mid - sc * .7)]], S),
        "÷": lambda: ([[M(0, mid), L(S, mid)], dot(sc, mid + w * 1.1), dot(sc, mid - w * 2.1)], S), "=": lambda: ([[M(0, mid + w * .85), L(S, mid + w * .85)], [M(0, mid - w * .85), L(S, mid - w * .85)]], S),
        "¬": lambda: ([[M(0, mid + 40), L(sr, mid + 40), L(sr, mid - 130)]], S),
        "<": lambda: ([[M(sr, mid + sc), L(l, mid), L(sr, mid - sc)]], S), ">": lambda: ([[M(l, mid + sc), L(sr, mid), L(l, mid - sc)]], S),
        "*": lambda: ([[M(150 + 140 * math.cos(math.radians(a)), H - 150 + 140 * math.sin(math.radians(a))), L(150 - 140 * math.cos(math.radians(a)), H - 150 - 140 * math.sin(math.radians(a)))]
                       for a in (90, 30, 150)], 300),
        "#": lambda: ([[M(W * .28, 0), L(W * .42, H)], [M(W * .68, 0), L(W * .82, H)], [M(0, H * .32), L(W * 1.02, H * .32)], [M(W * .06, H * .68), L(W * 1.08, H * .68)]], W * 1.08),
        "&": lambda: ([[M(CW - h * .5, b * .4), L(CW * .24, H * .64), Q(CW * .12, T, CW * .4, T), Q(CW * .64, T, CW * .6, H * .74), Q(CW * .58, H * .58, CW * .3, H * .46),
                        Q(l, H * .36, l, H * .2), Q(l, b, CW * .4, b), Q(CW * .82, b, CW - h, H * .44)]], CW),
        "$": lambda: ([_sbend(l, r, b, T, H * .5), [M(c, -80), L(c, H + 80)]], W), "¢": lambda: ([_lower("c", v)[0][0], [M(c, -90), L(c, X + 90)]], W * .96),
        "€": lambda: ([_shift(_upper("C", v)[0], 50)[0], [M(0, H * .6), L(CW * .7, H * .6)], [M(0, H * .4), L(CW * .7, H * .4)]], CW + 50),
        "£": lambda: ([[M(r, H * .74), Q(r, T, c * 1.1, T), Q(W * .3, T, W * .3, H * .7), L(W * .3, H * .3), Q(W * .3, b, l * .7, b), L(W, b)], [M(0, H * .44), L(W * .74, H * .44)]], W),
        "¥": lambda: ([*_upper("Y", v)[0], [M(CW * .2, H * .36), L(CW * .8, H * .36)], [M(CW * .2, H * .18), L(CW * .8, H * .18)]], CW),
        "§": lambda: ([_sbend(l, r * .85, H * .36, T, H * .68), _sbend(l, r * .85, -D * .6, H * .36, H * .02)], W * .92),
        "^": lambda: ([[M(l * .8, H - 230), L(150 + h, H - 20), L(300 + w - l * .8, H - 230)]], 300 + w),
        "~": lambda: ([[M(l * .4, mid - 30), Q(l * .4, mid + 80, S * .32, mid + 50), Q(S * .5, mid + 20, S * .68, mid - 40), Q(S - l * .4, mid - 80, S - l * .4, mid + 40)]], S)}
    if ch in simple:
        return simple[ch]()
    small = {"¹": "1", "²": "2", "³": "3", "ª": "a", "º": "o", "°": "o"}
    if ch in small:                                       # más pequeñas, con el trazo a su medida y no reducido sin más
        s = .56 if ch in "ªº°" else .5
        q = {**p, "w": p["w"] * .74 / s, "end": p["end"]}
        g, n = (_lower if ch in "ªº°" else _digit)(small[ch], _measures(q))
        top = CAP - (p["x"] if ch in "ªº°" else CAP) * s
        out = _shift(g, 0, top, s)
        return ([*out, [M(0, top - 90), L(n * s, top - 90)]] if ch in "ºª" else out), n * s
    if ch in "½¼¾":
        a, z = {"½": "¹2", "¼": "¹4", "¾": "³4"}[ch]
        g1, n1 = _sign(a, v, p)
        q = {**p, "w": p["w"] * .74 / .5}
        g2, n2 = _digit(z, _measures(q))
        return [*g1, [M(n1 * .55, 0), L(n1 * .55 + 300, H)], *_shift(g2, n1 + 130, 0, .5)], n1 + 130 + n2 * .5
    if ch == "%":
        R2 = [_ring(l, pct - h, H * .56, T), _ring(pct + 60 + l, 2 * pct + 60 - h, b, H * .44)]
        return [*R2, [M(pct * .55, 0), L(pct * 1.45 + 60, H)]], 2 * pct + 60
    if ch == "@":
        q = CW * 1.35
        return [[M(q * .7, H * .62), Q(q * .7, H * .7, q * .5, H * .7), Q(q * .3, H * .7, q * .3, H * .38), Q(q * .3, H * .1, q * .48, H * .1), Q(q * .7, H * .1, q * .7, H * .3)],
                [M(q * .7, H * .7), L(q * .7, H * .3), Q(q * .7, H * .08, q * .82, H * .08), Q(q - h, H * .08, q - h, H * .4), Q(q - h, T + 30, q * .5, T + 30), Q(l, T + 30, l, H * .36),
                 Q(l, -D * .6, q * .52, -D * .6), Q(q * .7, -D * .6, q * .82, -D * .45)]], q
    if ch in "©®":
        q = CW * 1.3
        g, n = _upper("C" if ch == "©" else "R", _measures({**p, "w": p["w"] * .7 / .5}))
        return [_ring(l, q - h, b, T), *_shift(g, (q - n * .5) / 2, H * .25, .5)], q
    if ch == "™":
        q = _measures({**p, "w": p["w"] * .7 / .45})
        (a, n), (z, k) = _upper("T", q), _upper("M", q)
        return [*_shift(a, 0, H * .55, .45), *_shift(z, n * .45 + 40, H * .55, .45)], (n + k) * .45 + 40
    if ch in "æœ":
        a, n = _lower("a" if ch == "æ" else "o", v)
        e, k = _lower("e", v)
        return [*[x[1] if isinstance(x, tuple) else x for x in a], *_shift(e, n - w, 0)], n - w + k
    if ch in "`´¨¸":
        g, n = _mark({"`": "grave", "´": "acute", "¨": "dieresis", "¸": "cedilla"}[ch], v, 150, X, False)
        return g, 300
    return None


def _mark(kind: str, v: dict, cx: float, top: float, upper: bool):
    """El acento encima (o debajo) de una letra centrada en `cx` y que acaba en `top`."""
    w, h, W = v["w"], v["h"], v["W"]
    y = top + (55 if upper else 90) + h * .3
    a = min(W * .2, 105)
    g = {"acute": lambda: [[M(cx - a * .35, y), L(cx + a * .75, y + 125)]], "grave": lambda: [[M(cx + a * .35, y), L(cx - a * .75, y + 125)]],
         "circumflex": lambda: [[M(cx - a * 1.1, y), L(cx, y + 115), L(cx + a * 1.1, y)]], "caron": lambda: [[M(cx - a * 1.1, y + 115), L(cx, y), L(cx + a * 1.1, y + 115)]],
         "dieresis": lambda: [[M(cx + s * max(a, w * .85), y + 5), L(cx + s * max(a, w * .85), y + 5 + w * .8)] for s in (-1, 1)],
         "tilde": lambda: [[M(cx - a * 1.35, y + 15), Q(cx - a * 1.35, y + 100, cx - a * .6, y + 80), Q(cx, y + 60, cx + a * .6, y + 38), Q(cx + a * 1.35, y + 15, cx + a * 1.35, y + 100)]],
         "ring": lambda: [_ring(cx - 62, cx + 62, y, y + 124)], "macron": lambda: [[M(cx - a * 1.2, y + 50), L(cx + a * 1.2, y + 50)]],
         "cedilla": lambda: [[M(cx, 20), L(cx, -60), Q(cx + a, -60, cx + a, -120), Q(cx + a, -185, cx - a * .7, -185)]]}[kind]()
    return g, w


def _build(ch: str, p: dict):
    v = _measures(p)
    for fn in (_lower, _upper, _digit):
        g = fn(ch, v)
        if g:
            return g
    d = unicodedata.normalize("NFD", ch)
    if len(d) == 2 and d[1] in MARKS:
        got = _build({"i": "ı"}.get(d[0], d[0]), p)
        if got is None:
            return None
        g, w = got
        up = d[0].isupper()
        cx = w * (.52 if d[0] not in "JLEF" else .5)
        kind = MARKS[d[1]]
        thin = {**v, "w": v["w"]}
        return [*g, *_mark(kind, thin, cx, CAP if up else p["x"], up)[0]], w
    return _sign(ch, v, p)


def _bend(k, x0, y0, o):
    _, a, z, x, y = o
    return [x0 + (a - x0) * k, y0 + (z - y0) * k], [x + (a - x) * k, y + (z - y) * k]


def _stroke(ops, k: float, part: str = "") -> dict:
    nodes: list[dict] = []
    closed = ops[-1] == "Z"
    for o in ops[:-1] if closed else ops:
        end = [float(o[-2]), float(o[-1])]
        n = {"p": end, "i": list(end), "o": list(end)}
        if o[0] == "Q" and nodes:
            a, b = _bend(k, *nodes[-1]["p"], o)
            nodes[-1]["o"], n["i"] = a, b
        nodes.append(n)
    if len(nodes) > 3 and math.dist(nodes[0]["p"], nodes[-1]["p"]) < 1e-6:
        nodes[0]["i"] = nodes.pop()["i"]
        closed = True
    return {"nodes": nodes, "closed": closed, "part": part}


def skeleton(ch: str, spec: dict) -> tuple[list[dict], float] | None:
    """(trazos, ancho) de una letra con esas medidas; None si no la sabemos hacer. El espacio no lleva trazos."""
    p = {**BASE, **spec}
    if ch in " \u00a0":
        return [], 230 * p["wd"]
    got = _build(ch, p)
    if got is None:
        return None
    return [_stroke(t[1], p["k"], t[0]) if isinstance(t, tuple) else _stroke(t, p["k"]) for t in got[0]], float(got[1])


# ---------------------------------------------------------------- la plumilla
def qpath(sub: dict) -> QPainterPath:
    ns, q = sub["nodes"], QPainterPath()
    if not ns:
        return q
    q.moveTo(*ns[0]["p"])
    for a, b in zip(ns, ns[1:] + (ns[:1] if sub.get("closed") else [])):
        q.lineTo(*b["p"]) if a["o"] == a["p"] and b["i"] == b["p"] else q.cubicTo(*a["o"], *b["i"], *b["p"])
    if sub.get("closed"):
        q.closeSubpath()
    return q


def _longer(sub: dict, spec: dict, ch: str) -> dict:
    """Las diagonales se alargan por la punta: luego se cortan rectas, a ras de la línea."""
    ns = [dict(n) for n in sub["nodes"]]
    for i, j in ((0, 1), (-1, -2)):
        a, b = ns[i]["p"], ns[j]["p"]
        dx, dy = a[0] - b[0], a[1] - b[1]
        n = math.hypot(dx, dy) or 1
        if abs(dx) > 30 and abs(dy) > 30 and (a[1] < 60 or a[1] > spec["x"] * .9) and not (ch == "y" and 0 <= a[1] < 60):
            p = [a[0] + dx / n * spec["w"], a[1] + dy / n * spec["w"]]
            ns[i] = {"p": p, "i": p, "o": p}
    return {**sub, "nodes": ns}


def rough(ch: str, strokes: list[dict], width: float, spec: dict) -> QPainterPath:
    """El contorno de la letra, sin inclinar. Es el que se ve al arrastrar; el que se guarda pasa además por `font_model.outline`, que lo limpia."""
    p = {**BASE, **spec}
    d = unicodedata.normalize("NFD", ch)
    core = d[0]
    marks = {id(s) for s in strokes[len(strokes) - _n_marks(ch, p):]} if len(d) == 2 else set()
    flat = p["end"] != "round"
    cut = flat and core in DIAGONAL
    sq = max(.05, 1 - p["con"])
    pen = QPainterPathStroker()
    pen.setWidth(p["w"] if ch not in "¹²³½¼¾ªº°§" else p["w"] * .8)
    pen.setCapStyle(Qt.FlatCap if flat else Qt.RoundCap)
    pen.setJoinStyle(Qt.MiterJoin if flat else Qt.RoundJoin)
    pen.setMiterLimit(3)
    pen.setCurveThreshold(.02)
    up, dn = QTransform.fromScale(1, 1 / sq), QTransform.fromScale(1, sq)
    body, tops = QPainterPath(), QPainterPath()
    first = True
    for t in strokes:
        mark = id(t) in marks
        q = dn.map(pen.createStroke(up.map(qpath(_longer(t, p, core) if cut and not mark else t))))
        q.setFillRule(Qt.WindingFill)
        if core == "k" and cut and not first and not mark:
            r = QPainterPath()
            r.addRect(-300, 0, width + 900, p["x"])
            q = q.intersected(r)
        first = False
        if p["end"] == "serif" and not mark and core.isalnum():
            q = q.united(_serifs(t, p, sq))
        if mark:
            tops = tops.united(q)
        else:
            body = body.united(q)
    if cut:
        r = QPainterPath()
        lo = -DESC if core == "y" else 0
        hi = ASC if core == "k" else p["x"] if core.islower() else CAP
        r.addRect(-300, lo, width + 600, hi - lo)
        body = body.intersected(r)
    out = body.united(tops) if not tops.isEmpty() else body
    return out


def _n_marks(ch: str, p: dict) -> int:
    d = unicodedata.normalize("NFD", ch)
    return len(_mark(MARKS[d[1]], _measures(p), 0, 0, False)[0]) if len(d) == 2 and d[1] in MARKS else 0


def _serifs(t: dict, p: dict, sq: float) -> QPainterPath:
    """Los remates: en los palos rectos que acaban en una de las líneas."""
    out, ns = QPainterPath(), t["nodes"]
    if t["closed"] or len(ns) < 2:
        return out
    for i, j in ((0, 1), (-1, -2)):
        a, b = ns[i]["p"], ns[j]["p"]
        if abs(a[0] - b[0]) < 5 and abs(a[1] - b[1]) > 120 and min(abs(a[1] - z) for z in (0, p["x"], ASC, CAP, -DESC)) < 3:
            d, z, tall = (1 if b[1] > a[1] else -1), p["w"] * .5 + 70, p["w"] * sq * .62
            q = QPainterPath()
            q.addRect(a[0] - z, min(a[1], a[1] + d * tall), 2 * z, tall)
            out = out.united(q)
    return out
