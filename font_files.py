"""LETRA (D-540): los archivos de fuente. Leer la licencia y los contornos, mezclar varias y escribir la nueva (sin ventanas; fontTools, MIT).

**Licencias.** Solo se parte de una fuente si su propia licencia deja modificarla (`MAY`): OFL, Apache 2.0, MIT o dominio público. Las personales, las dudosas,
las de Windows y las que se usan gratis pero no se pueden tocar (Fontshare…) no, y se dice por qué. De una OFL sale otra OFL, con otro nombre y sin el
nombre reservado. La fuente nueva lleva dentro quién hizo las de partida. El archivo de partida no se toca ni se copia a ningún sitio.

**Mezclar.** Las letras de dos fuentes no tienen los mismos puntos. Se emparejan los que se parecen y, donde falta uno, se añade sin cambiar la forma
(`match`). Si una pareja no encaja no se inventa nada: esa letra sale entera de la fuente que más pesa y queda apuntada en `bad` con el motivo."""
from __future__ import annotations

import io
import math
import os
import re
import time
import unicodedata

import font_letters as F
import font_model as FM
import vector_geom as VG

OWN, OFL, APACHE, MIT, PUBLIC = "own", "OFL-1.1", "Apache-2.0", "MIT", "CC0-1.0"
MAY = (OWN, OFL, APACHE, MIT, PUBLIC)
LIC_NAME = {OWN: "Tuya: úsala y véndela", OFL: "OFL: úsala en todo; suelta no se puede vender", APACHE: "Apache 2.0: úsala en todo", MIT: "MIT: úsala en todo", PUBLIC: "Dominio público"}
LIC_TEXT = {OFL: ("This Font Software is licensed under the SIL Open Font License, Version 1.1. This license is available with a FAQ at: https://openfontlicense.org",
                  "https://openfontlicense.org"),
            APACHE: ("Licensed under the Apache License, Version 2.0", "https://www.apache.org/licenses/LICENSE-2.0"),
            MIT: ("Licensed under the MIT License", "https://opensource.org/license/mit"), PUBLIC: ("CC0 1.0 Universal", "https://creativecommons.org/publicdomain/zero/1.0/")}
STYLES = {"Normal": ("Regular", 400, False), "Negrita": ("Bold", 700, False), "Cursiva": ("Italic", 400, True), "Negrita cursiva": ("Bold Italic", 700, True)}
LIMIT = 0x0250                                            # hasta aquí, el alfabeto latino con sus tildes; de ahí, solo los signos que usamos
MAX_BYTES = 40 << 20


class FontError(ValueError):
    """Con una frase para la persona."""


# ---------------------------------------------------------------- la licencia
def _names(tt) -> dict:
    out = {}
    if "name" in tt:
        for i in (0, 1, 2, 4, 7, 13, 14, 16):
            out[i] = str(tt["name"].getDebugName(i) or "")
    return out


def reserved(*texts: str) -> list[str]:
    """Los nombres reservados (Reserved Font Name) que declara una OFL: la copia no se puede llamar así."""
    out: list[str] = []
    for t in texts:
        for m in re.finditer(r"Reserved Font Names?\s*:?\s*(.{1,160})", t or "", re.I | re.S):
            tail = m.group(1)
            quoted = re.findall(r"[\"“'‘]([^\"”'’]{2,40})[\"”'’]", tail.split("\n")[0])
            got = quoted or [x.strip(" .") for x in re.split(r",|\band\b|&", re.split(r"[.\n;(]", tail)[0])]
            out += [x.strip() for x in got if len(x.strip()) > 1 and x.strip().lower() not in ("s", "none", "is", "as")]
    return list(dict.fromkeys(out))


def licence_of(names: dict, note: str = "", catalog: str = "") -> tuple[str, str]:
    """(licencia, motivo si no se puede). `note` = lo apuntado al añadirla (libre, personal, ?); `catalog` = la que declara el catálogo del que se bajó."""
    t = " ".join(names.get(i, "") for i in (0, 13, 14)).lower()
    if note == "propia":                                   # hecha aquí, solo con lo nuestro
        return OWN, ""
    if note == "personal":
        return "", "Es solo para uso personal: su licencia no deja cambiarla."
    if "microsoft" in t:
        return "", "Es de Microsoft: se puede usar, pero no cambiar."
    if "open font license" in t or "openfontlicense.org" in t or "scripts.sil.org/ofl" in t:
        return OFL, ""
    if re.search(r"\bapache license\b", t) or "apache.org/licenses" in t:
        return APACHE, ""
    if re.search(r"\bmit license\b", t) or "opensource.org/licenses/mit" in t or "opensource.org/license/mit" in t:
        return MIT, ""
    if "creativecommons.org/publicdomain/zero" in t or "cc0 1.0" in t:
        return PUBLIC, ""
    if not t.strip(" .") or not (names.get(13) or names.get(14)):          # la fuente no dice nada: vale lo que declara el catálogo de donde vino
        c = catalog.upper()
        for k, v in (("OFL", OFL), ("APACHE", APACHE), ("CC0", PUBLIC), ("MIT", MIT)):
            if c.startswith(k):
                return v, ""
    if note == "libre" or "ITF" in catalog.upper():
        return "", "Se puede usar gratis, pero no dice que se pueda cambiar."
    return "", "No dice qué licencia tiene. Sin eso no se puede cambiar."


def combined(licences) -> tuple[str, str]:
    """(licencia de la mezcla, motivo si no se pueden mezclar). Lo nuestro y lo de dominio público se mezcla con cualquiera."""
    ls = {x for x in licences if x not in (OWN, PUBLIC)}
    if not ls <= set(MAY) or "" in ls:
        return "", "Una de ellas no se puede cambiar."
    if len(ls) > 1:
        return "", "Sus licencias son distintas y no se pueden juntar en una fuente."
    return (ls.pop() if ls else OWN), ""


# ---------------------------------------------------------------- lo que tarda, a trozos
def run(steps, progress=None, cancelled=lambda: False):
    """Hace de una vez algo que va por pasos (generador que da lo hecho, 0..1, y devuelve el resultado). La ventana lo hace a ratos en su propio hilo
    (`font_start_ui.Turns`): en otro hilo, cada llamada a Qt esperaba su turno y leer una fuente pasaba de 2 a 27 segundos. None = cancelado."""
    while True:
        try:
            v = next(steps)
        except StopIteration as e:
            return e.value
        if progress:
            progress(v)
        if cancelled():
            steps.close()
            return None


# ---------------------------------------------------------------- leer
def _open(path: str):
    from fontTools.ttLib import TTFont
    try:
        if os.path.getsize(path) > MAX_BYTES:
            raise FontError("Es demasiado grande para partir de ella.")
        with open(path, "rb") as fh:                      # a memoria: el archivo queda libre aunque esté dañado
            tt = TTFont(io.BytesIO(fh.read()), lazy=True, fontNumber=0)
        if not {"cmap", "head", "hmtx"} <= set(tt.keys()) or not {"glyf", "CFF ", "CFF2"} & set(tt.keys()):
            raise FontError("No tiene letras que se puedan abrir.")
        return tt
    except FontError:
        raise
    except Exception as e:  # noqa: BLE001 — un archivo dañado puede fallar de cualquier forma
        raise FontError("No se puede leer: el archivo está dañado o no es una fuente.") from e


def _system_dirs() -> list[str]:
    if os.name == "nt":
        return [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts")]
    return ["/System/Library/Fonts", "/Library/Fonts"]


def is_system(path: str) -> bool:
    p = os.path.normcase(os.path.abspath(path))
    return any(p.startswith(os.path.normcase(os.path.abspath(d)) + os.sep) for d in _system_dirs())


def info(path: str, note: str = "", catalog: str = "") -> dict:
    """Lo que hay que saber antes de partir de ella, sin leer sus letras. Nunca falla: si no se puede abrir, lo dice en `why`."""
    out = {"path": path, "family": os.path.splitext(os.path.basename(path))[0], "style": "", "lic": "", "why": "", "rfn": [], "copyright": ""}
    try:
        tt = _open(path)
    except FontError as e:
        return {**out, "why": str(e)}
    try:
        n = _names(tt)
        lic, why = licence_of(n, note, catalog)
        if is_system(path):
            lic, why = "", "Es de las que trae el equipo: se puede usar, pero no cambiar."
        out.update(family=n.get(16) or n.get(1) or out["family"], style=n.get(2, ""), lic=lic, why=why, rfn=reserved(n.get(0, ""), n.get(13, "")), copyright=n.get(0, "").strip()[:400])
    except Exception:  # noqa: BLE001
        out["why"] = "No se puede leer su licencia. Sin eso no se puede cambiar."
    finally:
        tt.close()
    return out


def _pen_class():
    from fontTools.pens.basePen import BasePen

    class Pen(BasePen):
        """Contornos → subtrazados de VECTOR. Las curvas de TrueType pasan a Bézier sin perder nada."""

        def __init__(self, glyphs):
            super().__init__(glyphs)
            self.subs: list[dict] = []
            self.ns: list[dict] = []

        def _moveTo(self, p):
            self.ns = [VGN(p)]

        def _lineTo(self, p):
            self.ns.append(VGN(p))

        def _curveToOne(self, a, b, p):
            self.ns[-1]["o"] = [float(a[0]), float(a[1])]
            self.ns.append(VGN(p))
            self.ns[-1]["i"] = [float(b[0]), float(b[1])]

        def _closePath(self):
            ns = self.ns
            if len(ns) > 1 and math.dist(ns[0]["p"], ns[-1]["p"]) < 1e-6:
                ns[0]["i"] = ns.pop()["i"]
            if len(ns) > 1:
                self.subs.append({"nodes": ns, "closed": True, "part": ""})
            self.ns = []

        _endPath = _closePath
    return Pen


def VGN(p) -> dict:
    q = [float(p[0]), float(p[1])]
    return {"p": q, "i": list(q), "o": list(q)}


def area(sub: dict) -> float:
    """Con signo: positiva si gira al revés que las agujas."""
    pts = []
    for a in VG.segments(sub):
        pts += [VG.cubic_point(a, t / 6) for t in range(6)]
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])) / 2


def reverse(sub: dict) -> dict:
    return {**sub, "nodes": [{"p": n["p"], "i": n["o"], "o": n["i"]} for n in reversed(sub["nodes"])]}


def read(path: str, progress=None) -> dict:
    return run(read_steps(path), progress)


def read_steps(path: str):
    """{letra: {subs, w}} a 1000 por cuadratín, con el contorno de fuera girando siempre igual. Solo letras latinas, cifras y signos."""
    tt = _open(path)
    try:
        cmap, gs = tt.getBestCmap() or {}, tt.getGlyphSet()
        s = 1000 / tt["head"].unitsPerEm
        Pen, out = _pen_class(), {}
        want = [(c, g) for c, g in sorted(cmap.items()) if (0x20 < c < LIMIT and c != 0xA0 or chr(c) in F.CHARS) and unicodedata.category(chr(c)) not in ("Cc", "Cf", "Mn")]
        for i, (c, g) in enumerate(want):
            pen = Pen(gs)
            gs[g].draw(pen)
            subs = [{**x, "nodes": [{k: [v * s for v in n[k]] for k in ("p", "i", "o")} for n in x["nodes"]]} for x in pen.subs]
            if not subs:
                continue
            areas = [area(x) for x in subs]
            if max(areas, key=abs) < 0:
                subs = [reverse(x) for x in subs]
            out[chr(c)] = {"subs": FM._round(_joined(subs)), "w": round(gs[g].width * s, 2)}
            yield i / len(want)
        if " " not in out and 0x20 in cmap:
            out[" "] = {"subs": [], "w": round(gs[cmap[0x20]].width * s, 2)}
    except FontError:
        raise
    except Exception as e:  # noqa: BLE001
        raise FontError("No se han podido leer sus letras: el archivo está dañado.") from e
    finally:
        tt.close()
    if sum(c in out for c in F.LOWER + F.UPPER) < 20:
        raise FontError("No lleva el abecedario latino: no se puede partir de ella.")
    return out


def _joined(subs: list[dict]) -> list[dict]:
    """Muchas fuentes montan unos trozos sobre otros. Entonces se juntan en un contorno limpio; si no, se dejan como vienen, al punto."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainterPath, QTransform
    q = QPainterPath()
    q.setFillRule(Qt.WindingFill)
    for s in subs:
        q.addPath(F.qpath(s))
    big = QTransform.fromScale(4, 4).map(q).simplified()
    whole = sum(_poly(p) for p in big.toSubpathPolygons()) / 16
    if abs(abs(whole) - abs(sum(area(s) for s in subs))) < max(40.0, abs(whole) * .002):
        return subs
    import vector_bool as VB
    out = VB.qpath_to_clean_subs(big, 2.0)
    return nested([{"nodes": [{k: [v / 4 for v in n[k]] for k in ("p", "i", "o")} for n in s["nodes"]], "closed": True, "part": ""} for s in out])


def _poly(poly) -> float:
    pts = [(p.x(), p.y()) for p in poly]
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])) / 2


def own_glyphs(kind: str, progress=None) -> dict:
    return run(own_steps(kind), progress)


def own_steps(kind: str):
    """Una de nuestras fuentes, en contornos, para mezclarla con otra."""
    f = FM.new([(kind, 100)])
    out = {}
    for i, c in enumerate(F.CHARS):
        subs, _w = FM.outline(f, None, c)
        lb, adv = FM.bearings(f, None, c)
        out[c] = {"subs": FM._round(nested([{**s, "nodes": [{k: [n[k][0] + lb, n[k][1]] for k in ("p", "i", "o")} for n in s["nodes"]]} for s in subs])), "w": round(adv, 2)}
        yield i / len(F.CHARS)
    out[" "] = {"subs": [], "w": 230.0}
    return out


# ---------------------------------------------------------------- emparejar los puntos de dos letras
def _dir(a, b):
    d = math.dist(a, b)
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d > 1e-6 else None


def _tangents(ns):
    out = []
    for i, n in enumerate(ns):
        a, z = ns[i - 1], ns[(i + 1) % len(ns)]
        before = _dir(n["i"], n["p"]) or _dir(a["o"], n["p"]) or _dir(a["p"], n["p"]) or (0, 0)
        after = _dir(n["p"], n["o"]) or _dir(n["p"], z["i"]) or _dir(n["p"], z["p"]) or (0, 0)
        out.append((before, after))
    return out


def _spots(ns, box):
    x0, y0, x1, y1 = box
    return [((n["p"][0] - x0) / max(1.0, x1 - x0), (n["p"][1] - y0) / max(1.0, y1 - y0)) for n in ns]


SKIP = .3                                                 # lo que cuesta dejar un punto sin pareja


def _align(pa, ta, pb, tb):
    """Programación dinámica: qué punto de una va con cuál de la otra, en orden. → (coste, [(i, j)…])"""
    n, m = len(pa), len(pb)
    cost = [[math.dist(pa[i], pb[j]) * 1.6 + .22 * (2 - ta[i][0][0] * tb[j][0][0] - ta[i][0][1] * tb[j][0][1] - ta[i][1][0] * tb[j][1][0] - ta[i][1][1] * tb[j][1][1])
             for j in range(m)] for i in range(n)]
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        D[i][0] = i * SKIP
    for j in range(1, m + 1):
        D[0][j] = j * SKIP
    for i in range(1, n + 1):
        row, up, c = D[i], D[i - 1], cost[i - 1]
        for j in range(1, m + 1):
            row[j] = min(up[j - 1] + c[j - 1], up[j] + SKIP, row[j - 1] + SKIP)
    i, j, pairs = n, m, []
    while i and j:
        if abs(D[i][j] - D[i - 1][j - 1] - cost[i - 1][j - 1]) < 1e-9:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif abs(D[i][j] - D[i - 1][j] - SKIP) < 1e-9:
            i -= 1
        else:
            j -= 1
    return D[n][m], pairs[::-1]


def _length(seg) -> float:
    pts = [VG.cubic_point(seg, t / 8) for t in range(9)]
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _section(ns, i0, i1):
    """Los puntos entre dos emparejados, abierto; con la fracción de camino a la que cae cada uno."""
    n = len(ns)
    idx = [i0]
    while True:
        idx.append((idx[-1] + 1) % n)
        if idx[-1] == i1:
            break
    seq = [{k: list(ns[i][k]) for k in ("p", "i", "o")} for i in idx]
    ls = [_length((a["p"], a["o"], b["i"], b["p"])) for a, b in zip(seq, seq[1:])]
    total, at, run = sum(ls) or 1.0, [0.0], 0.0
    for x in ls:
        run += x
        at.append(run / total)
    return seq, at


CLOSE = 130.0                                             # una punta de una contra un corte recto de la otra: el corte cabe en esto


def _put(seq, at, k, f, corner=False, near=0.0, far=0.0, aim=None):
    """Un punto nuevo en el puesto `k`, entre sus dos vecinos y hacia la altura `f` del camino, sin cambiar la forma. Una esquina pegada a otra (`near`, `far` = a
    qué distancia queda de cada extremo) se pone en el mismo sitio que ella: así una punta y un corte recto dan un corte más estrecho, y no uno torcido."""
    a, b = seq[k - 1], seq[k]
    if corner and near < CLOSE and near <= far and k == 1:
        new = VGN(a["p"])
        new["o"], a["o"] = a["o"], list(a["p"])
        seq.insert(k, new)
        at.insert(k, at[k - 1])
        return
    if corner and far < CLOSE and k == len(seq) - 1:
        new = VGN(b["p"])
        new["i"], b["i"] = b["i"], list(b["p"])
        seq.insert(k, new)
        at.insert(k, at[k])
        return
    g, span = (a["p"], a["o"], b["i"], b["p"]), at[k] - at[k - 1]
    t = min(.95, max(.05, (f - at[k - 1]) / (span or 1)))
    if aim and not corner:                                # en una curva, donde va en la misma dirección: lo alto de una con lo alto de la otra
        best = None
        for x in range(1, 16):
            d = _dir(VG.cubic_point(g, x / 16 - .03), VG.cubic_point(g, x / 16 + .03))
            if d:
                c = abs(at[k - 1] + span * x / 16 - f) + .5 * (1 - d[0] * aim[0] - d[1] * aim[1])
                if best is None or c < best[0]:
                    best = (c, x / 16)
        t = best[1] if best else t
    if a["o"] == a["p"] and b["i"] == b["p"]:
        new = VGN([a["p"][0] + (b["p"][0] - a["p"][0]) * t, a["p"][1] + (b["p"][1] - a["p"][1]) * t])
    else:
        l_, r_ = VG.split_cubic(g, t)
        a["o"], b["i"] = list(l_[1]), list(r_[2])
        new = {"p": list(l_[3]), "i": list(l_[2]), "o": list(r_[1])}
    seq.insert(k, new)
    at.insert(k, at[k - 1] + span * t)


def _inner(seq, at):
    """Los puntos de en medio de un tramo: (a qué altura, ¿esquina?, distancia a cada extremo)."""
    return [(f, not VG.is_smooth(n), math.dist(n["p"], seq[0]["p"]), math.dist(n["p"], seq[-1]["p"]), _dir(n["i"], n["o"])) for n, f in zip(seq[1:-1], at[1:-1])]


def match(a: dict, b: dict, boxa, boxb):
    """Dos contornos → los mismos con los mismos puntos, cada uno con su forma exacta; None si no se parecen."""
    na, nb = a["nodes"], b["nodes"]
    pa, pb, ta, tb = _spots(na, boxa), _spots(nb, boxb), _tangents(na), _tangents(nb)
    near = sorted(range(len(nb)), key=lambda j: math.dist(pa[0], pb[j]))[:4]
    best = None
    for j0 in near:                                       # por dónde empieza cada una no es lo mismo: se prueban las más cercanas
        order = [(j0 + k) % len(nb) for k in range(len(nb))]
        c, pairs = _align(pa, ta, [pb[j] for j in order], [tb[j] for j in order])
        if best is None or c < best[0]:
            best = (c, [(i, order[j]) for i, j in pairs])
    c, pairs = best
    if len(pairs) < 2 or c / max(len(na), len(nb)) > .34:
        return None
    outa, outb = [], []
    for (i0, j0), (i1, j1) in zip(pairs, pairs[1:] + pairs[:1]):
        sa, fa = _section(na, i0, i1)
        sb, fb = _section(nb, j0, j1)
        ina, inb = _inner(sa, fa), _inner(sb, fb)
        if len(ina) == len(inb) and all(x[1] == y[1] for x, y in zip(ina, inb)):
            pass                                          # los de en medio, uno a uno
        else:
            both = sorted([(x[0], 0, x) for x in ina] + [(x[0], 1, x) for x in inb], key=lambda x: x[0])
            for k, (_f, whose, x) in enumerate(both, 1):
                _put(*((sb, fb) if whose == 0 else (sa, fa)), k, *x)
        outa.append(sa)
        outb.append(sb)

    def join(parts):
        ns = []
        for k, part in enumerate(parts):
            first = part[0]
            first["i"] = parts[k - 1][-1]["i"]
            ns += part[:-1]
        return {"nodes": ns, "closed": True, "part": ""}
    return join(outa), join(outb)


def _box(subs):
    return VG.subs_bbox(subs)


def _pair_up(sa, sb, boxa, boxb):
    """Qué contorno va con cuál: fuera con fuera, hueco con hueco, y el que está en el mismo sitio."""
    left, out = list(range(len(sb))), []
    mid = lambda s, box: _spots([{"p": [(q[0] + q[2]) / 2, (q[1] + q[3]) / 2]} for q in [_box([s])]], box)[0]  # noqa: E731
    for s in sa:
        same = [j for j in left if (area(sb[j]) > 0) == (area(s) > 0)]
        if not same:
            return None
        j = min(same, key=lambda j: math.dist(mid(s, boxa), mid(sb[j], boxb)))
        left.remove(j)
        out.append(j)
    return out


def _broken(sub: dict, low: float, high: float) -> bool:
    """¿La mezcla se cruza consigo misma, o su tamaño no está entre los de partida?"""
    q = F.qpath({**sub, "nodes": [{k: [v * 4 for v in n[k]] for k in ("p", "i", "o")} for n in sub["nodes"]]})
    from PySide6.QtCore import Qt
    q.setFillRule(Qt.WindingFill)
    signed = abs(area(sub))
    whole = sum(abs(_poly(p)) for p in q.simplified().toSubpathPolygons()) / 16
    return abs(whole - signed) > max(60.0, signed * .02) or not low * .8 <= signed <= high * 1.2


def _mixed_node(u: dict, v: dict, t: float) -> dict:
    n = {k: [u[k][0] * (1 - t) + v[k][0] * t, u[k][1] * (1 - t) + v[k][1] * t] for k in ("p", "i", "o")}
    if VG.is_smooth(u) and VG.is_smooth(v):               # suave en las dos: suave también en la mezcla
        d = _dir(n["i"], n["o"])
        if d:
            for k, s in (("i", -1), ("o", 1)):
                r = math.dist(n["p"], n[k]) * s
                n[k] = [n["p"][0] + d[0] * r, n["p"][1] + d[1] * r]
    return n


def bends(subs: list[dict]) -> float:
    """Cuánto gira el contorno en total, en grados: un pico o un bulto que sobra lo sube."""
    total = 0.0
    for s in subs:
        pts = [VG.cubic_point(g, k / 10) for g in VG.segments(s) for k in range(10)]
        keep = []
        for p in pts:
            if not keep or math.dist(p, keep[-1]) > 1.5:
                keep.append(p)
        an = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(keep, keep[1:] + keep[:1])]
        total += sum(abs((b - a + math.pi) % (2 * math.pi) - math.pi) for a, b in zip(an, an[1:] + an[:1]))
    return math.degrees(total)


MORE_BENDS = 45.0


def blend(items: list[tuple[dict, float]]) -> tuple[dict | None, str]:
    """La misma letra de varias fuentes → una. (letra, motivo si no encaja)"""
    n = sum(q for _g, q in items)
    if len({len(g["subs"]) for g, _q in items}) > 1:
        return None, "no tienen el mismo número de partes"
    base = items[0][0]["subs"]
    if not base:
        return {"subs": [], "w": sum(g["w"] * q for g, q in items) / n}, ""
    cur, done = base, items[0][1]
    for g, q in items[1:]:                                # de dos en dos: lo que sale se mezcla con la siguiente
        ba, bb = _box(cur), _box(g["subs"])
        order = _pair_up(cur, g["subs"], ba, bb)
        if order is None:
            return None, "una lleva huecos donde la otra no"
        t, new = q / (done + q), []
        for s, j in zip(cur, order):
            got = match(s, g["subs"][j], ba, bb)
            if got is None:
                return None, "su dibujo es muy distinto"
            x, y = got
            m = {"nodes": [_mixed_node(u, v, t) for u, v in zip(x["nodes"], y["nodes"])], "closed": True, "part": ""}
            lo, hi = sorted((abs(area(s)), abs(area(g["subs"][j]))))
            if _broken(m, lo, hi):
                return None, "al juntarlas se cruzan las líneas"
            new.append(m)
        if bends(new) > max(bends(cur), bends(g["subs"])) + MORE_BENDS:
            return None, "al juntarlas salen bultos"
        cur, done = new, done + q
    return {"subs": FM._round(cur), "w": round(sum(g["w"] * q for g, q in items) / n, 2)}, ""


def mix(sources: list[tuple[str, dict, float]], progress=None, cancelled=lambda: False) -> tuple[dict, dict]:
    return run(mix_steps(sources), progress, cancelled) or ({}, {})


def mix_steps(sources: list[tuple[str, dict, float]]):
    """[(nombre, letras, cuánto)…] → (letras, {letra: motivo} de las que no encajan). Las que no encajan salen enteras de la que más pesa."""
    sources = [s for s in sources if s[2] > 0]
    top = max(sources, key=lambda s: s[2])
    if len(sources) == 1:
        return top[1], {}
    out, bad = {}, {}
    cs = sorted(set().union(*(s[1] for s in sources)))
    for i, c in enumerate(cs):
        have = [s for s in sources if c in s[1]]
        if len(have) < len(sources):
            pick = top if c in top[1] else max(have, key=lambda s: s[2])
            out[c] = pick[1][c]
            if not c.isspace():
                bad[c] = f"solo está en {' y '.join(s[0] for s in have)}"
        else:
            g, why = blend([(s[1][c], s[2]) for s in sources])
            out[c] = g if g else top[1][c]
            if g is None:
                bad[c] = why
        yield (i + 1) / len(cs)
    return out, bad


# ---------------------------------------------------------------- escribir
def nested(subs: list[dict]) -> list[dict]:
    """Los de fuera en un sentido y los huecos en el otro, como piden las fuentes."""
    qs = [F.qpath(s) for s in subs]
    from PySide6.QtCore import QPointF
    out = []
    for i, s in enumerate(subs):
        p = QPointF(*s["nodes"][0]["p"])
        deep = sum(1 for j, q in enumerate(qs) if j != i and abs(area(subs[j])) > abs(area(s)) and q.contains(p))
        out.append(s if (area(s) > 0) == (deep % 2 == 0) else reverse(s))
    return out


def _glyph_name(c: str) -> str:
    return "space" if c == " " else f"uni{ord(c):04X}" if ord(c) < 0x10000 else f"u{ord(c):X}"


def name_problem(name: str, rfn=(), families=(), taken=()) -> str:
    """Por qué no se puede llamar así, o «». `families` = las de partida; `taken` = las que ya hay (sin contar esta)."""
    n = " ".join(name.split())
    if not n or n.lower() == "sin nombre":
        return "Ponle un nombre."
    if not re.search(r"[A-Za-z0-9]", unicodedata.normalize("NFD", n)):
        return "El nombre necesita alguna letra o cifra."
    low = n.lower()
    for r in rfn:
        if r.lower() in low:
            return f"«{r}» es un nombre reservado por su autor: la copia tiene que llamarse de otra forma."
    if low in {x.lower() for x in families}:
        return "Es el nombre de la fuente de partida: la copia tiene que llevar otro."
    if low in {x.lower() for x in taken}:
        return "Ya tienes una fuente con ese nombre."
    return ""


def file_name(name: str, style: str = "Normal") -> str:
    n = re.sub(r"[^A-Za-z0-9]+", "", unicodedata.normalize("NFD", name)) or "Fuente"
    return f"{n[:40]}-{STYLES[style][0].replace(' ', '')}.otf"


def build(f: dict, glyphs: dict | None, path: str, licence: str = OWN, credits=(), progress=None, cancelled=lambda: False) -> dict:
    got = run(build_steps(f, glyphs, path, licence, credits), progress, cancelled)
    if got is None:
        raise FontError("Cancelado: no se ha guardado nada.")
    return got


def build_steps(f: dict, glyphs: dict | None, path: str, licence: str = OWN, credits=()):
    """Escribe el .otf y lo vuelve a abrir para comprobarlo. → lo que lleva de verdad: {"letters", "pairs", "spanish", "bytes"}."""
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    style, weight, italic = STYLES.get(f.get("style"), STYLES["Normal"])
    cs, shapes, metrics = [], {}, {}
    todo = FM.chars(f, glyphs)
    lo, hi = -250.0, 900.0
    for i, c in enumerate(todo):
        subs, _w = FM.outline(f, glyphs, c)
        if not subs:
            continue
        lb, adv = FM.bearings(f, glyphs, c)
        subs = nested(subs) if FM.is_own(f) or len(subs) > 1 and f["spec"].get("dw") else subs
        pen = T2CharStringPen(round(adv), None)
        for s in subs:
            ns = [{k: (n[k][0] + lb, n[k][1]) for k in ("p", "i", "o")} for n in s["nodes"]]
            pen.moveTo(ns[0]["p"])
            for a, b in zip(ns, ns[1:] + ns[:1]):
                if a["o"] == a["p"] and b["i"] == b["p"]:
                    if b is not ns[0]:
                        pen.lineTo(b["p"])
                else:
                    pen.curveTo(a["o"], b["i"], b["p"])
            pen.closePath()
        box = _box(subs)
        lo, hi = min(lo, box[1]), max(hi, box[3])
        g = _glyph_name(c)
        cs.append(c)
        shapes[g], metrics[g] = pen.getCharString(), (max(0, round(adv)), round(box[0] + lb))
        yield (i + 1) / len(todo) * .9
    if not cs:
        raise FontError("La fuente no tiene ninguna letra.")
    blank = T2CharStringPen(500, None)
    for a, b in (((60, 0), (440, 700)), ((110, 50), (390, 650))):
        pts = [(a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1])]
        pts = pts if a[0] == 60 else pts[::-1]
        blank.moveTo(pts[0])
        [blank.lineTo(q) for q in pts[1:]]
        blank.closePath()
    space = round(FM.bearings(f, glyphs, " ")[1])
    shapes[".notdef"], metrics[".notdef"] = blank.getCharString(), (500, 60)
    shapes["space"], metrics["space"] = T2CharStringPen(space, None).getCharString(), (space, 0)
    order = [".notdef", "space", *[_glyph_name(c) for c in cs]]
    family = " ".join(f["name"].split())
    ps = file_name(family, f.get("style") if f.get("style") in STYLES else "Normal")[:-4]
    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x20: "space", 0xA0: "space", **{ord(c): _glyph_name(c) for c in cs}})
    who = [x for x in dict.fromkeys(str(c.get("copyright") or "").strip() for c in credits) if x]
    names = [str(c.get("family") or "") for c in credits]
    copy_ = " ".join([*who, f"Modificada con PhootFlow a partir de {', '.join(names)}." if names else "Hecha con PhootFlow."])
    fb.setupCFF(ps, {"FullName": f"{family} {style}", "FamilyName": family, "Weight": style}, shapes, {})
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=round(hi), descent=round(lo))
    text = {"copyright": copy_, "familyName": family, "styleName": style, "uniqueFontIdentifier": f"PhootFlow:{ps}:{int(time.time())}", "fullName": f"{family} {style}",
            "psName": ps, "version": "Version 1.000"}
    if licence in LIC_TEXT:
        text["licenseDescription"], text["licenseInfoURL"] = LIC_TEXT[licence]
    fb.setupNameTable(text)
    x, cap = (FM.rough(f, glyphs, c)[0].boundingRect().bottom() for c in "xH")
    fb.setupOS2(sTypoAscender=round(hi), sTypoDescender=round(lo), sTypoLineGap=0, usWinAscent=round(hi), usWinDescent=round(-lo), sxHeight=round(x), sCapHeight=round(cap),
                usWeightClass=weight, fsType=0, fsSelection=(1 if italic else 0) | (32 if weight == 700 else 0) or 64, achVendID="PHFL")
    fb.setupPost(italicAngle=-float(f["spec"].get("sl", 0)), underlinePosition=-110, underlineThickness=50)
    fb.font["head"].macStyle = (1 if weight == 700 else 0) | (2 if italic else 0)
    pairs = FM.kern(f, glyphs, set(cs))
    alike: dict = {}
    for c in cs:
        alike.setdefault(FM.plain(c), []).append(_glyph_name(c))
    rules = [f"  pos {a} {b} {v};" for p, v in pairs.items() for a in alike.get(p[0], ()) for b in alike.get(p[1], ())]
    if rules:
        addOpenTypeFeaturesFromString(fb.font, "languagesystem DFLT dflt;\nlanguagesystem latn dflt;\nfeature kern {\n" + "\n".join(rules) + "\n} kern;\n")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    part = path + ".part"
    try:
        fb.save(part)
        out = check(part, len(pairs))
        if out["letters"] != len(cs):
            raise FontError("La fuente guardada no lleva todas las letras. No se ha cambiado nada.")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    yield 1.0
    return out


def check(path: str, pairs: int = 0) -> dict:
    """Lo que lleva de verdad el archivo, leído otra vez de él."""
    from fontTools.pens.boundsPen import BoundsPen
    tt = _open(path)
    try:
        gs, n, have = tt.getGlyphSet(), 0, set()
        for c, g in (tt.getBestCmap() or {}).items():
            pen = BoundsPen(gs)
            gs[g].draw(pen)
            if pen.bounds:
                n += 1
                have.add(chr(c))
        return {"letters": n, "pairs": pairs if "GPOS" in tt else 0, "spanish": all(c in have for c in F.SPANISH), "missing": "".join(c for c in F.SPANISH if c not in have),
                "bytes": os.path.getsize(path)}
    finally:
        tt.close()
