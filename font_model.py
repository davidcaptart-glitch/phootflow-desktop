"""LETRA (D-540): el estado de una fuente que se está haciendo, y lo que sale de él (sin ventanas).

Vive en `doc["font"]` de un dibujo de VECTOR: se guarda con él y se deshace con su mismo historial. Nunca se cambia en su sitio: las funciones que
cambian algo devuelven otro dict y quien llama lo pone con `tx.set(doc, "font", …)`. Lo grande (los contornos de una fuente de partida) va aparte, en
`doc["font_base"]`, que solo cambia al elegir de dónde se parte.

- `base` = de dónde sale: {"kind": "own", "mix": [[cuál, cuánto]…]} (nuestros esqueletos) o {"kind": "fonts", "fonts": […]} (contornos, `font_files`).
- `spec` = las medidas de todas las letras. Con contornos de otra fuente: `dw` (más o menos grueso), `wd` y `sl`.
- `moves` = {pieza: [[dx, dy] × 3 por nodo]}: puntos movidos con «Todas las letras». La pieza compartida (la panza) cambia en todas las que la llevan.
- `hand` = {letra: {spec, moves, subs?, w?, flip?}}: «Solo la a». Esa letra ya no sigue a las demás hasta que se suelta.
- `mirror` = la d, la p y la q salen de la b."""
from __future__ import annotations

import copy
import json
import math
import unicodedata

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QTransform

import font_letters as F

VERSION = 1
FILE_SPEC = {"dw": 0.0, "wd": 1.0, "sl": 0.0}
MIRRORED = {"d": (-1, 1), "p": (1, -1), "q": (-1, -1)}     # de la b
GAP = 58.0
PAIRS = [a + b for a, bs in (("A", "TVWYCGOQUvwy"), ("T", "AaceorsuyOCG.,-"), ("V", "AaeoruCGO.,-"), ("W", "Aaeor.,-"), ("Y", "AaeopquCGOS.,-"), ("F", "Aaeor.,"),
                             ("P", "Aaeo.,"), ("L", "TVWYvwyOCG"), ("K", "OCGeovwy"), ("R", "TVWY"), ("D", "AVWY.,"), ("O", "ATVWXY.,"), ("r", "aceoq.,"), ("v", "aeo.,"),
                             ("w", "aeo.,"), ("y", "aeo.,"), ("k", "aeo"), ("f", "aeo.,"), ("7", ".,4"), ("o", "vwxy.,"), ("e", "vwxy"), ("b", "vwxy"), ("p", "vwxy")) for b in bs]
_CACHE: dict = {}


def new(mix=(("palo", 100),), name: str = "Sin nombre") -> dict:
    mix = [[k, float(q)] for k, q in mix]
    return {"v": VERSION, "name": name, "style": "Normal", "base": {"kind": "own", "mix": mix}, "spec": F.mixed(mix), "moves": {}, "hand": {}, "mirror": False,
            "open": "a", "gap": GAP, "step": 50}


def clean(f) -> dict | None:
    """Lo que llega de un archivo: sin lo raro. Lo que no se conoce se conserva."""
    if not isinstance(f, dict) or not isinstance(f.get("base"), dict) or f["base"].get("kind") not in ("own", "fonts"):
        return None
    out = {**new(), **f}
    own = is_own(out)
    base = {**F.BASE, **FILE_SPEC} if not own else F.BASE
    spec = f.get("spec") if isinstance(f.get("spec"), dict) else {}
    out["spec"] = {k: _num(spec.get(k), v) if k != "end" else spec.get(k) if spec.get(k) in dict(F.ENDS) else v for k, v in (F.BASE if own else FILE_SPEC).items() if k in base}
    if own:
        out["base"] = {**f["base"], "mix": [[k, _num(q, 0.0)] for k, q in f["base"].get("mix") or [] if k in F.KINDS] or [["palo", 100.0]]}
    for k in ("moves", "hand"):
        if not isinstance(out[k], dict):
            out[k] = {}
    out["gap"], out["step"] = _num(out["gap"], GAP), int(_num(out["step"], 50))
    out["name"], out["open"] = str(out["name"])[:60], str(out["open"] or "a")
    return out


def _num(x, d: float) -> float:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else d


def is_own(f: dict) -> bool:
    return f["base"]["kind"] == "own"


def chars(f: dict, glyphs: dict | None = None) -> str:
    """Las letras que lleva, en el orden en que se enseñan."""
    if is_own(f):
        return F.CHARS
    have = glyphs or {}
    first = [c for c in F.CHARS if c in have]
    return "".join(first + sorted(c for c in have if c not in F.CHARS and not c.isspace()))


# ---------------------------------------------------------------- los trazos de una letra
def spec_of(f: dict, ch: str) -> dict:
    return (f["hand"].get(ch) or {}).get("spec") or f["spec"]


def source_of(f: dict, ch: str) -> str:
    """La letra de la que sale: con el espejo puesto, la d, la p y la q salen de la b."""
    return "b" if f.get("mirror") and ch in MIRRORED and ch not in f["hand"] else ch


def _key(part: str, ch: str, i: int) -> str:
    return part or f"{ch}:{i}"


def _moved(sub: dict, mv) -> dict:
    if not mv or len(mv) != len(sub["nodes"]):
        return sub
    ns = [{k: [n[k][0] + m[j][0], n[k][1] + m[j][1]] for j, k in enumerate(("p", "i", "o"))} for n, m in zip(sub["nodes"], mv)]
    return {**sub, "nodes": ns}


def letter(f: dict, glyphs: dict | None, ch: str) -> tuple[list[dict], float] | None:
    """(trazos o contornos, ancho) tal como se editan, con lo movido puesto. None = esta fuente no tiene esa letra."""
    h = f["hand"].get(ch) or {}
    if h.get("subs") is not None:
        return copy.deepcopy(h["subs"]), float(h.get("w", 500))
    src = source_of(f, ch)
    got = F.skeleton(src, spec_of(f, src)) if is_own(f) else _file_letter(glyphs, src)
    if got is None:
        return None
    subs, w = got
    mv = h.get("moves") if ch in f["hand"] else None
    subs = [_moved(s, (mv or {}).get(str(i))) if mv is not None else _moved(s, f["moves"].get(_key(s.get("part", ""), src, i))) for i, s in enumerate(subs)]
    if src != ch:
        sx, sy = MIRRORED[ch]
        X = spec_of(f, src).get("x", 500.0) if is_own(f) else _x_height(glyphs)
        subs = [flip(s, sx, sy, w, X) for s in subs]
    if h.get("flip"):
        subs = [flip(s, -1, 1, w, 0) for s in subs]
    return subs, w


def _file_letter(glyphs, ch):
    g = (glyphs or {}).get(ch)
    return (copy.deepcopy(g["subs"]), float(g["w"])) if g else None


def _x_height(glyphs) -> float:
    g = (glyphs or {}).get("x")
    return max((n["p"][1] for s in g["subs"] for n in s["nodes"]), default=500.0) if g else 500.0


def flip(sub: dict, sx: int, sy: int, w: float, X: float) -> dict:
    t = lambda q: [w - q[0] if sx < 0 else q[0], X - q[1] if sy < 0 else q[1]]  # noqa: E731
    return {**sub, "nodes": [{k: t(n[k]) for k in ("p", "i", "o")} for n in sub["nodes"]]}


def with_nodes(f: dict, glyphs: dict | None, ch: str, subs: list[dict], only: bool) -> dict:
    """La fuente con los puntos de esa letra donde los ha dejado la persona. `only` = «Solo la a»; si no, lo que comparten las demás cambia con ella.
    Con puntos nuevos o quitados la letra ya no es la misma pieza: se queda como suya."""
    out = {**f, "moves": dict(f["moves"]), "hand": dict(f["hand"])}
    was = f["hand"].get(ch)
    plain = {**f, "moves": {}, "hand": {k: v for k, v in f["hand"].items() if k != ch}}
    if was:
        plain["hand"][ch] = {"spec": was["spec"]}
    base = letter(plain, glyphs, ch)
    same = base is not None and len(base[0]) == len(subs) and all(len(a["nodes"]) == len(b["nodes"]) and bool(a["closed"]) == bool(b["closed"]) for a, b in zip(base[0], subs))
    if was and was.get("flip"):
        same = False
    w = (letter(f, glyphs, ch) or (None, 500.0))[1]
    if not same or source_of(f, ch) != ch:
        out["hand"][ch] = {"spec": copy.deepcopy(spec_of(f, ch)), "subs": _round(subs), "w": w}
        return out
    mv = [[[round(b[k][0] - a[k][0], 2), round(b[k][1] - a[k][1], 2)] for k in ("p", "i", "o")] for x, y in zip(base[0], subs) for a, b in zip(x["nodes"], y["nodes"])]
    at, per = 0, []
    for s in subs:
        per.append(mv[at:at + len(s["nodes"])])
        at += len(s["nodes"])
    some = lambda m: any(abs(v) > .01 for n in m for q in n for v in q)  # noqa: E731
    if only or was:
        out["hand"][ch] = {"spec": copy.deepcopy(spec_of(f, ch)), "moves": {str(i): m for i, m in enumerate(per) if some(m)}}
        return out
    for i, (s, m) in enumerate(zip(base[0], per)):
        k = _key(s.get("part", ""), ch, i)
        if some(m):
            out["moves"][k] = m
        else:
            out["moves"].pop(k, None)
    return out


def _round(subs):
    return [{"nodes": [{k: [round(n[k][0], 2), round(n[k][1], 2)] for k in ("p", "i", "o")} for n in s["nodes"]], "closed": bool(s["closed"]), "part": s.get("part", "")} for s in subs]


def with_spec(f: dict, glyphs, key: str, value, ch: str | None = None) -> dict:
    """Una medida nueva para todas las letras o, con `ch`, solo para esa (que se queda como suya)."""
    if ch is None:
        return {**f, "spec": {**f["spec"], key: value}}
    f = f if ch in f["hand"] else own_it(f, glyphs, ch)
    h = dict(f["hand"][ch])
    old, h["spec"] = h["spec"], {**h["spec"], key: value}
    if h.get("subs") is not None and is_own(f) and key in ("wd", "x"):      # sus puntos ya no salen del esqueleto: se estiran
        r = value / (old[key] or 1)
        sx, sy = (r, 1) if key == "wd" else (1, r)
        h["subs"] = [{**s, "nodes": [{k: [n[k][0] * sx, n[k][1] * sy] for k in ("p", "i", "o")} for n in s["nodes"]]} for s in h["subs"]]
        h["w"] = h["w"] * sx
    return {**f, "hand": {**f["hand"], ch: h}}


def own_it(f: dict, glyphs, ch: str) -> dict:
    """«Solo la a»: se queda como está y deja de seguir a las demás."""
    if ch in f["hand"]:
        return f
    got = letter(f, glyphs, ch)
    if got is None:
        return f
    src = source_of(f, ch)
    if src != ch:
        h = {"spec": copy.deepcopy(spec_of(f, src)), "subs": _round(got[0]), "w": got[1]}
    else:
        parts = (F.skeleton(ch, f["spec"]) if is_own(f) else _file_letter(glyphs, ch))[0]
        mv = {str(i): m for i, s in enumerate(parts) if (m := f["moves"].get(_key(s.get("part", ""), ch, i)))}
        h = {"spec": copy.deepcopy(f["spec"]), "moves": mv}
    return {**f, "hand": {**f["hand"], ch: h}}


def release(f: dict, ch: str) -> dict:
    """Volver la letra a como sale de las medidas de todas (también los puntos que se movieron en ella)."""
    hand = {k: v for k, v in f["hand"].items() if k != ch}
    moves = {k: v for k, v in f["moves"].items() if not k.startswith(ch + ":")} if ch not in f["hand"] else f["moves"]
    return {**f, "hand": hand, "moves": moves}


def flipped(f: dict, glyphs, ch: str) -> dict:
    got = letter(f, glyphs, ch)
    if got is None:
        return f
    f = own_it(f, glyphs, ch)
    h = dict(f["hand"][ch])
    if h.get("subs") is not None:
        h["subs"] = [flip(s, -1, 1, got[1], 0) for s in h["subs"]]
    else:
        h["flip"] = not h.get("flip")
    return {**f, "hand": {**f["hand"], ch: h}}


def follows(f: dict, ch: str) -> list[str]:
    """Las otras letras que cambian al mover los puntos de esta con «Todas las letras»."""
    if not is_own(f) or ch in f["hand"]:
        return []
    sk = F.skeleton(ch, f["spec"])
    mine = {s["part"] for s in sk[0] if s["part"]} if sk else set()
    out = [c for c in F.LOWER + F.UPPER if c != ch and c not in f["hand"] and mine & {s["part"] for s in F.skeleton(c, f["spec"])[0]}] if mine else []
    if f.get("mirror") and ch == "b":
        out += [c for c in MIRRORED if c not in out and c not in f["hand"]]
    return out


# ---------------------------------------------------------------- el contorno
def _sig(f: dict, ch: str, extra="") -> str:
    h = f["hand"].get(ch)
    src = source_of(f, ch)
    if is_own(f):
        mv = f["moves"]
    else:
        mv = {k: v for k, v in f["moves"].items() if k.startswith(src + ":")}
    return json.dumps([ch, h if h else [spec_of(f, src), mv, src, f["hand"].get(src)], f["base"]["kind"], f["base"].get("sig", ""), extra], sort_keys=True)


def rough(f: dict, glyphs, ch: str) -> tuple[QPainterPath, float]:
    """(contorno para pintar, ancho). Vacío si no tiene esa letra."""
    k = _sig(f, ch)
    if k in _CACHE:
        return _CACHE[k]
    got = letter(f, glyphs, ch)
    if got is None:
        return QPainterPath(), 250.0
    out = shape(f, ch, *got)
    if len(_CACHE) > 4000:
        _CACHE.clear()
    _CACHE[k] = out
    return out


def shape(f: dict, ch: str, subs: list[dict], w: float) -> tuple[QPainterPath, float]:
    """Lo que se ve de unos trazos (también a medio arrastrar)."""
    p = spec_of(f, ch)
    if is_own(f):
        q = F.rough(ch, subs, w, p)
        sl = p["sl"]
    else:
        q = QPainterPath()
        q.setFillRule(Qt.WindingFill)
        for s in subs:
            q.addPath(F.qpath(s))
        if abs(p["dw"]) > .5:
            q = _thicker(q, p["dw"])
        if p["wd"] != 1:
            q, w = QTransform.fromScale(p["wd"], 1).map(q), w * p["wd"]
        sl = p["sl"]
    if sl:
        q = QTransform(1, 0, math.tan(math.radians(sl)), 1, 0, 0).map(q)
    q.setFillRule(Qt.WindingFill)
    return q, w


def _thicker(q: QPainterPath, d: float) -> QPainterPath:
    q = q.simplified()
    q.setFillRule(Qt.WindingFill)
    pen = QPainterPathStroker()
    pen.setWidth(abs(d))
    pen.setJoinStyle(Qt.MiterJoin)
    pen.setMiterLimit(3)
    pen.setCurveThreshold(.02)
    edge = pen.createStroke(q)
    edge.setFillRule(Qt.WindingFill)
    return q.united(edge) if d > 0 else q.subtracted(edge)


def outline(f: dict, glyphs, ch: str) -> tuple[list[dict], float]:
    """El contorno que se guarda: curvas limpias, sin trozos montados. (subtrazados cerrados, ancho)"""
    p = spec_of(f, ch)
    if not is_own(f) and p["wd"] == 1 and not p["sl"] and abs(p["dw"]) <= .5:
        got = letter(f, glyphs, ch)                       # tal cual viene, sin recalcular nada
        return got if got else ([], 250.0)
    k = _sig(f, ch, "limpio")
    if k not in _CACHE:
        import vector_bool as VB
        q, w = rough(f, glyphs, ch)
        s = 4.0
        big = QTransform.fromScale(s, s).map(q).simplified()
        subs = VB.qpath_to_clean_subs(big, 2.0)
        for sub in subs:
            for n in sub["nodes"]:
                for c in ("p", "i", "o"):
                    n[c] = [n[c][0] / s, n[c][1] / s]
        _CACHE[k] = (subs, w)
    return _CACHE[k]


# ---------------------------------------------------------------- el aire entre letras
ROWS = np.arange(-F.DESC, F.ASC + 1, 20.0)


def profile(q: QPainterPath) -> tuple[np.ndarray, np.ndarray]:
    """Por dónde empieza y acaba la letra a cada altura (inf donde no hay nada)."""
    lo, hi = np.full(len(ROWS), np.inf), np.full(len(ROWS), -np.inf)
    for poly in q.toSubpathPolygons():
        a = np.array([[c.x(), c.y()] for c in poly])
        if len(a) < 2:
            continue
        for (x0, y0), (x1, y1) in zip(a, np.roll(a, -1, axis=0)):
            i, j = np.searchsorted(ROWS, min(y0, y1)), np.searchsorted(ROWS, max(y0, y1), "right")
            if j > i:
                x = np.full(j - i, x0) if y1 == y0 else x0 + (ROWS[i:j] - y0) * (x1 - x0) / (y1 - y0)
                np.minimum.at(lo, np.arange(i, j), x)
                np.maximum.at(hi, np.arange(i, j), x)
                if y1 == y0:
                    lo[i:j], hi[i:j] = np.minimum(lo[i:j], x1), np.maximum(hi[i:j], x1)
    return lo, hi


def _prof(f, glyphs, ch):
    k = _sig(f, ch, "perfil")
    if k not in _CACHE:
        q, w = rough(f, glyphs, ch)
        lo, hi = profile(q)
        _CACHE[k] = (lo, hi, w)
    return _CACHE[k]


def _hollow(edge: np.ndarray) -> float:
    """Cuánto hueco deja un lado: 0 un palo recto, más una letra redonda o en diagonal."""
    e = edge[np.isfinite(edge)]
    return float(np.mean(np.minimum(e - e.min(), 110.0))) if len(e) else 0.0


def bearings(f: dict, glyphs, ch: str) -> tuple[float, float]:
    """(aire a la izquierda, avance). Una letra redonda lleva menos aire que un palo: a la vista queda igual."""
    lo, hi, w = _prof(f, glyphs, ch)
    if ch.isspace() or not np.isfinite(lo).any():
        return 0.0, w + (f["gap"] / 2 if is_own(f) else 0.0)
    if not is_own(f):
        return (f["gap"] - GAP) / 2, w + f["gap"] - GAP    # las suyas, y lo que se añada
    g = f["gap"] / 2 * 1.3
    sl = math.tan(math.radians(spec_of(f, ch)["sl"])) * 250     # la inclinación no cambia el aire
    left, right = float(lo[np.isfinite(lo)].min()), float(hi[np.isfinite(hi)].max())
    if sl:
        flat = {**f, "spec": {**f["spec"], "sl": 0.0}, "hand": {c: {**h, "spec": {**h["spec"], "sl": 0.0}} for c, h in f["hand"].items()}}
        return bearings(flat, glyphs, ch)[0] - sl, bearings(flat, glyphs, ch)[1]
    low = f["gap"] * .3 if spec_of(f, ch)["end"] == "serif" else -1e9      # los remates no se tocan
    a = max(low, g - _hollow(lo) * .55)
    b = max(low, g - _hollow(-hi) * .55)
    return a - left, a + (right - left) + b


def kern(f: dict, glyphs, have=None) -> dict[str, int]:
    """Las parejas que de verdad se juntan (AV, To…), en unidades: {pareja: cuánto}. Lo que no llega a notarse no cuenta."""
    have = have if have is not None else set(chars(f, glyphs))
    k = json.dumps([f["spec"], f["moves"], f["hand"], f["gap"], f.get("mirror"), f["base"].get("sig", ""), f["base"].get("mix"), "parejas"], sort_keys=True)
    if k in _CACHE:
        return _CACHE[k]

    def gaps(a, b):
        (la, wa), lb = bearings(f, glyphs, a), bearings(f, glyphs, b)[0]
        g = (wa - la - _prof(f, glyphs, a)[1]) + (_prof(f, glyphs, b)[0] + lb)
        return g[np.isfinite(g)]
    ref = [float(np.mean(np.minimum(g, 220.0))) for p in ("nn", "no", "oo", "HH", "HO") if set(p) <= have and len(g := gaps(*p))]
    out: dict[str, int] = {}
    if ref:
        goal = sum(ref) / len(ref)
        low = f["gap"] * .55
        for p in PAIRS:
            if not set(p) <= have:
                continue
            g = gaps(*p)
            if not len(g):                                # no se cruzan a ninguna altura (la T y el punto): se mete lo justo
                out[p] = -round(min(120.0, spec_of(f, p[0]).get("w", 88.0) * 1.1))
                continue
            d = max((goal - float(np.mean(np.minimum(g, 220.0)))) * .8, low - float(g.min()), -190.0)
            if d <= -8:
                out[p] = round(d)
    _CACHE[k] = out
    return out


_PLAIN: dict = {}


def plain(ch: str) -> str:
    """La letra sin tilde: Á se junta con V igual que A."""
    if ch not in _PLAIN:
        d = unicodedata.normalize("NFD", ch)
        _PLAIN[ch] = d[0] if len(d) == 2 and d[1] in F.MARKS else ch
    return _PLAIN[ch]


def line(f: dict, glyphs, text: str, px: float, slant: float = 0.0) -> tuple[QPainterPath, float]:
    """El texto en px, con la línea base en 0 y la y hacia abajo, con su aire y sus parejas: igual que la fuente guardada."""
    out = QPainterPath()
    out.setFillRule(Qt.WindingFill)
    x, s, ks, prev = 0.0, px / 1000, kern(f, glyphs), ""
    for ch in text:
        x += ks.get(plain(prev) + plain(ch), 0) if prev else 0
        lb, adv = bearings(f, glyphs, ch)
        q = rough(f, glyphs, ch)[0]
        out.addPath(QTransform(s, 0, s * math.tan(math.radians(slant)), -s, (x + lb) * s, 0).map(q))
        x += adv
        prev = ch
    return out, x * s
