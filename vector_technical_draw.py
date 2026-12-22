"""VECTOR · dibujar en la capa técnica (D-216, pieza 3; sin Qt): el motor de las herramientas.

Lo usa `vector_technical_tools` (el lienzo) y se prueba sin ventana. Todo en mm de la capa (y hacia arriba).

- `Draft(tool)`: el dibujo en curso de una herramienta: puntos elegidos, cursor, medida escrita (`fields`) y lo que
  se ve mientras tanto (`preview`). `click(p)` añade un punto y, cuando la entidad está completa, la devuelve.
  Herramientas: línea (encadena: el final de una es el principio de la siguiente), círculo (centro y radio), arco
  (centro, inicio y fin, en el sentido en que se mueve el ratón), elipse (centro, extremo del eje mayor y anchura),
  curva libre (puntos de paso que se acaban con Intro o doble clic; B-spline que pasa por ellos), punto.
- Medida escrita: cada herramienta tiene sus casillas (`FIELDS`); lo escrito manda sobre el ratón; admite cuentas
  sencillas («120/4», «2*(30+5)») con `evaluate` (solo números y + − × ÷ y paréntesis; nunca se ejecuta nada).
- Imán (`snap_at`): el de `sketch2d.snap` sobre el croquis de la capa, con el nombre en palabras (`SNAP_NAMES`).
- `add_entities(tx, doc, layer, ents)`: las entidades terminadas, como nodos de la capa (un paso de deshacer). Los
  puntos sueltos van en `sketch_meta["points"]`.
"""
from __future__ import annotations

import ast
import copy
import math
import operator

import vector_model as VM
import vector_technical as VTE
from sketch2d import snap as SN
from sketch2d import tol as STOL
from sketch2d import vector_bridge as VB

TOOLS = ("tec_line", "tec_circle", "tec_arc", "tec_ellipse", "tec_spline", "tec_point")
NAMES = {"tec_line": "Línea", "tec_circle": "Círculo", "tec_arc": "Arco", "tec_ellipse": "Elipse",
         "tec_spline": "Curva libre", "tec_point": "Punto"}
FIELDS = {"tec_line": [("Largo", "mm"), ("Ángulo", "°")], "tec_circle": [("Radio", "mm")],
          "tec_arc": [("Radio", "mm"), ("Ángulo", "°")],
          "tec_ellipse": [("Semieje mayor", "mm"), ("Semieje menor", "mm")], "tec_spline": [],
          "tec_point": [("X", "mm"), ("Y", "mm")]}
SNAP_NAMES = {"endpoint": "Extremo", "intersection": "Intersección", "midpoint": "Punto medio", "center": "Centro",
              "quadrant": "Cuadrante", "tangent": "Tangente", "perpendicular": "Perpendicular",
              "extension": "Prolongación", "nearest": "Sobre la línea"}
STEPS = {  # lo que pide cada herramienta según cuántos puntos lleva (la pista del lienzo)
    "tec_line": ["Línea: clic en el primer punto", "Clic en el final o escribe el largo (Tab: ángulo) · Esc: acabar"],
    "tec_circle": ["Círculo: clic en el centro", "Clic en el borde o escribe el radio"],
    "tec_arc": ["Arco: clic en el centro", "Clic en el inicio o escribe el radio",
                "Clic en el final o escribe el ángulo (el sentido es el del ratón)"],
    "tec_ellipse": ["Elipse: clic en el centro", "Clic en el extremo del eje mayor o escribe el semieje",
                    "Clic para la anchura o escribe el semieje menor"],
    "tec_spline": ["Curva libre: clic en el primer punto",
                   "Clic en los puntos por los que pasa · Intro o doble clic: acabar · Esc: cancelar"],
    "tec_point": ["Punto: clic donde va, o escribe X y Y desde el cero"],
}
MIN_MM = 1e-6

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def evaluate(text: str) -> float | None:
    """Número escrito, con cuentas sencillas (coma decimal admitida). None si no es una cuenta válida."""
    s = (text or "").strip().replace(",", ".").replace("×", "*").replace("÷", "/")
    if not s:
        return None
    try:
        tree = ast.parse(s, mode="eval")
    except (SyntaxError, ValueError):
        return None

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = ev(n.operand)
            return v if isinstance(n.op, ast.UAdd) else -v
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        raise ValueError
    try:
        v = ev(tree)
    except (ValueError, ZeroDivisionError, OverflowError, RecursionError):
        return None
    return v if math.isfinite(v) else None


def fmt(v: float, unit: str = "mm") -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{s} {unit}" if unit else s


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _len(v):
    return math.hypot(v[0], v[1])


def _polar(c, r, ang):
    return (c[0] + r * math.cos(ang), c[1] + r * math.sin(ang))


class Draft:
    """El dibujo en curso de una herramienta técnica (todo en mm de la capa)."""

    def __init__(self, tool: str, construction: bool = False):
        if tool not in TOOLS:
            raise ValueError(tool)
        self.tool = tool
        self.construction = construction
        self.pts: list[tuple[float, float]] = []
        self.cursor: tuple[float, float] | None = None
        self.fields = ["" for _ in FIELDS[tool]]
        self.active = 0
        self._sweep = 0.0               # arco: ángulo recorrido por el ratón desde el inicio (da el sentido)
        self._last_ang = None

    # ---- estado
    @property
    def busy(self) -> bool:
        return bool(self.pts) or any(self.fields)

    def prompt(self) -> str:
        steps = STEPS[self.tool]
        return steps[min(len(self.pts), len(steps) - 1)]

    def field_specs(self) -> list[tuple[str, str]]:
        return FIELDS[self.tool]

    def typed(self, i: int) -> float | None:
        return evaluate(self.fields[i]) if i < len(self.fields) else None

    def type_char(self, ch: str) -> bool:
        if not self.fields or ch not in "0123456789.,+-*/()× ÷":
            return False
        self.fields[self.active] += ch
        return True

    def backspace(self) -> bool:
        if not self.fields or not self.fields[self.active]:
            return False
        self.fields[self.active] = self.fields[self.active][:-1]
        return True

    def next_field(self) -> None:
        if self.fields:
            self.active = (self.active + 1) % len(self.fields)

    def clear_fields(self) -> None:
        self.fields = ["" for _ in self.fields]
        self.active = 0

    def ref(self):
        """Punto de referencia del imán (tangente, perpendicular): el último elegido."""
        return self.pts[-1] if self.pts else None

    # ---- lo que manda: lo escrito sobre el ratón
    def target(self, cur=None):
        """El punto que se elegiría ahora con el cursor `cur` y lo escrito."""
        cur = cur if cur is not None else self.cursor
        t, n = self.tool, len(self.pts)
        if t == "tec_point" and (self.typed(0) is not None or self.typed(1) is not None):
            x, y = self.typed(0), self.typed(1)
            return (x if x is not None else (cur or (0, 0))[0], y if y is not None else (cur or (0, 0))[1])
        if cur is None or n == 0:
            return cur
        if t == "tec_line":
            a = self.pts[-1]
            d = _sub(cur, a)
            L, A = self.typed(0), self.typed(1)
            ang = math.radians(A) if A is not None else math.atan2(d[1], d[0])
            if L is None:
                L = _len(d) if A is None else d[0] * math.cos(ang) + d[1] * math.sin(ang)
            return _polar(a, L, ang)
        if t == "tec_circle" or (t == "tec_arc" and n == 1) or (t == "tec_ellipse" and n == 1):
            c = self.pts[0]
            R = self.typed(0)
            if R is None:
                return cur
            d = _sub(cur, c)
            return _polar(c, R, math.atan2(d[1], d[0]) if _len(d) > MIN_MM else 0.0)
        if t == "tec_arc" and n == 2:
            A = self.typed(1)
            c, s = self.pts
            r = _len(_sub(s, c))
            a0 = math.atan2(s[1] - c[1], s[0] - c[0])
            if A is not None:
                sweep = math.radians(A) if self._sweep >= 0 else -math.radians(A)
                return _polar(c, r, a0 + sweep)
            d = _sub(cur, c)
            return _polar(c, r, math.atan2(d[1], d[0]))       # el fin, siempre a su radio
        if t == "tec_ellipse" and n == 2:
            b = self.typed(1)
            if b is None:
                return cur
            c, m = self.pts
            u = _sub(m, c)
            L = _len(u) or 1.0
            return (c[0] - u[1] / L * b, c[1] + u[0] / L * b)
        return cur

    def move(self, cur) -> None:
        self.cursor = cur
        if self.tool == "tec_arc" and len(self.pts) == 2 and cur is not None:
            c = self.pts[0]
            ang = math.atan2(cur[1] - c[1], cur[0] - c[0])
            if self._last_ang is None:
                s = self.pts[1]
                self._last_ang = math.atan2(s[1] - c[1], s[0] - c[0])
            d = (ang - self._last_ang + math.pi) % (2 * math.pi) - math.pi
            self._sweep += d
            self._last_ang = ang

    # ---- elegir puntos
    def click(self, p=None) -> list[dict]:
        """Añade el punto (o lo escrito, sin `p`). Devuelve las entidades terminadas (en mm), si las hay."""
        q = self.target(p if p is not None else self.cursor)
        if q is None:
            return []
        q = (float(q[0]), float(q[1]))
        if self.pts and _len(_sub(q, self.pts[-1])) < MIN_MM:
            return []                                   # mismo punto: no hace nada
        self.pts.append(q)
        self.clear_fields()
        return self._finish_if_ready()

    def _finish_if_ready(self) -> list[dict]:
        t, P = self.tool, self.pts
        kw = {"construction": True} if self.construction else {}
        if t == "tec_point":
            self.pts = []
            return [dict({"type": "point", "p": list(P[0])}, **kw)]
        if t == "tec_line" and len(P) == 2:
            self.pts = [P[1]]                            # encadena
            return [dict({"type": "line", "a": list(P[0]), "b": list(P[1])}, **kw)]
        if t == "tec_circle" and len(P) == 2:
            self.pts = []
            return [dict({"type": "circle", "c": list(P[0]), "r": _len(_sub(P[1], P[0]))}, **kw)]
        if t == "tec_arc" and len(P) == 3:
            c, s, e = P
            r = _len(_sub(s, c))
            a0 = math.atan2(s[1] - c[1], s[0] - c[0])
            a1 = math.atan2(e[1] - c[1], e[0] - c[0])
            ccw = self._sweep >= 0
            sweep = (a1 - a0) % (2 * math.pi) if ccw else -((a0 - a1) % (2 * math.pi))
            self.pts, self._sweep, self._last_ang = [], 0.0, None
            if abs(sweep) < 1e-9:
                return []
            return [dict({"type": "arc", "c": list(c), "r": r, "a0": a0, "sweep": sweep}, **kw)]
        if t == "tec_ellipse" and len(P) == 3:
            c, m, w = P
            u = _sub(m, c)
            a = _len(u)
            n = (-u[1] / a, u[0] / a)
            b = abs((w[0] - c[0]) * n[0] + (w[1] - c[1]) * n[1])
            self.pts = []
            if b < MIN_MM:
                return []
            if b > a:                                    # el mayor manda: se intercambian
                u, a, b = (n[0] * b, n[1] * b), b, a
                n = (-u[1] / a, u[0] / a)
            return [dict({"type": "ellipse", "c": list(c), "A": [u[0], u[1], n[0] * b, n[1] * b],
                          "t0": 0.0, "t1": 2 * math.pi}, **kw)]
        return []

    def finish(self) -> list[dict]:
        """Intro o doble clic: acaba la curva libre (o la cadena de líneas)."""
        if self.tool == "tec_spline" and len(self.pts) >= 2:
            try:
                ent = spline_through(self.pts)
            except ValueError:
                self.pts = []
                return []
            if self.construction:
                ent["construction"] = True
            self.pts = []
            return [ent]
        self.pts = []
        self.clear_fields()
        return []

    def cancel(self) -> None:
        self.pts, self._sweep, self._last_ang = [], 0.0, None
        self.clear_fields()

    # ---- lo que se ve mientras tanto (mm)
    def preview(self) -> list[dict]:
        q = self.target()
        t, P = self.tool, self.pts
        if q is None or not P:
            return []
        if t == "tec_line":
            return [{"type": "line", "a": list(P[-1]), "b": list(q)}]
        if t in ("tec_circle",) or (t in ("tec_arc", "tec_ellipse") and len(P) == 1):
            r = _len(_sub(q, P[0]))
            out = [{"type": "line", "a": list(P[0]), "b": list(q), "construction": True}]
            if t != "tec_ellipse" and r > MIN_MM:
                out.append({"type": "circle", "c": list(P[0]), "r": r, "construction": t == "tec_arc"})
            return out
        if t == "tec_arc" and len(P) == 2:
            keep = (self.pts[:], self._sweep, self._last_ang)
            ents = self._finish_if_ready_preview(q)
            self.pts, self._sweep, self._last_ang = keep
            return ents
        if t == "tec_ellipse" and len(P) == 2:
            keep = self.pts[:]
            self.pts = P + [q]
            ents = self._finish_if_ready()
            self.pts = keep
            return ents
        if t == "tec_spline":
            try:
                return [spline_through(P + [q])]
            except ValueError:
                return []
        return []

    def _finish_if_ready_preview(self, q):
        self.pts = self.pts + [q]
        return self._finish_if_ready()

    def measure(self) -> str:
        """La medida que se ve junto al cursor ahora (lo escrito o lo que da el ratón)."""
        q = self.target()
        t, P = self.tool, self.pts
        if q is None:
            return ""
        if t == "tec_point":
            return f"X {fmt(q[0])} · Y {fmt(q[1])}"
        if not P:
            return ""
        d = _sub(q, P[-1])
        if t == "tec_line":
            return f"{fmt(_len(d))} · {fmt(math.degrees(math.atan2(d[1], d[0])) % 360, '°')}"
        if t in ("tec_circle", "tec_arc", "tec_ellipse") and len(P) == 1:
            return f"R {fmt(_len(_sub(q, P[0])))}"
        if t == "tec_arc" and len(P) == 2:
            c, s = P
            a0 = math.atan2(s[1] - c[1], s[0] - c[0])
            a1 = math.atan2(q[1] - c[1], q[0] - c[0])
            sw = (a1 - a0) % (2 * math.pi) if self._sweep >= 0 else (a0 - a1) % (2 * math.pi)
            return fmt(math.degrees(sw), "°")
        if t == "tec_ellipse" and len(P) == 2:
            u = _sub(P[1], P[0])
            a = _len(u)
            b = abs((q[0] - P[0][0]) * (-u[1] / a) + (q[1] - P[0][1]) * (u[0] / a)) if a else 0.0
            return f"{fmt(a)} × {fmt(b)}"
        return ""


def spline_through(pts) -> dict:
    """B-spline cúbica (o de menor grado con pocos puntos) que pasa por los puntos: interpolación con parámetros por
    la distancia entre puntos (cuerda) y nudos de promedios, resuelta exacta (sistema lineal)."""
    P = []
    for p in pts:                                    # sin puntos repetidos (el cursor encima del último)
        q = (float(p[0]), float(p[1]))
        if not P or _len(_sub(q, P[-1])) >= MIN_MM:
            P.append(q)
    n = len(P)
    if n < 2:
        raise ValueError("una curva necesita al menos dos puntos distintos")
    if n == 2:
        return {"type": "bspline", "degree": 1, "poles": [list(P[0]), list(P[1])], "knots": [0, 0, 1, 1],
                "weights": None}
    p = min(3, n - 1)
    d = [0.0] + [_len(_sub(P[i], P[i - 1])) for i in range(1, n)]
    tot = sum(d) or 1.0
    u = [0.0]
    for i in range(1, n):
        u.append(u[-1] + d[i] / tot)
    u[-1] = 1.0
    knots = [0.0] * (p + 1) + [sum(u[j:j + p]) / p for j in range(1, n - p)] + [1.0] * (p + 1)
    from sketch2d import geom as GE
    N = [[_basis(knots, p, j, u[i]) for j in range(n)] for i in range(n)]
    X = _solve(N, [q[0] for q in P])
    Y = _solve(N, [q[1] for q in P])
    _ = GE
    return {"type": "bspline", "degree": p, "poles": [[x, y] for x, y in zip(X, Y)], "knots": knots,
            "weights": None}


def _basis(U, p, i, t):
    """N_{i,p}(t) (Cox–de Boor), con el último nudo cerrado."""
    if p == 0:
        if U[i] <= t < U[i + 1] or (t == U[-1] and U[i] < U[i + 1] == U[-1]):
            return 1.0
        return 0.0
    a = 0.0 if U[i + p] == U[i] else (t - U[i]) / (U[i + p] - U[i]) * _basis(U, p - 1, i, t)
    b = 0.0 if U[i + p + 1] == U[i + 1] else (U[i + p + 1] - t) / (U[i + p + 1] - U[i + 1]) * _basis(U, p - 1, i + 1, t)
    return a + b


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-15:
            raise ValueError("puntos repetidos")
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                if f:
                    M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


# ------------------------------------------------------------------ croquis de la capa e imán

def layer_sketch(doc: dict, layer: dict) -> dict:
    return VTE.sketch_of(doc, layer)[0]


def world_to_mm(layer: dict, wx: float, wy: float) -> tuple[float, float]:
    o = (layer.get("sketch_meta") or {}).get("origin") or (0.0, 0.0)
    return tuple(VB.ap(VB.px_to_mm(o), (wx, wy)))


def mm_to_world(layer: dict, x: float, y: float) -> tuple[float, float]:
    o = (layer.get("sketch_meta") or {}).get("origin") or (0.0, 0.0)
    return tuple(VB.ap(VB.mm_to_px(o), (x, y)))


def snap_at(sk: dict, p, radius_mm: float, ref=None):
    """(punto, nombre, Snap) del mejor imán a menos de `radius_mm`, o (p, "", None)."""
    s = SN.snap(sk, p, radius_mm, ref)
    if s is None:
        return tuple(p), "", None
    return s.p, SNAP_NAMES.get(s.kind, s.kind), s


# ------------------------------------------------------------------ añadir a la capa

def to_node_matrix(doc: dict, layer: dict):
    """mm de la capa → px locales de sus nodos."""
    o = (layer.get("sketch_meta") or {}).get("origin") or (0.0, 0.0)
    return VB.mul(VB.inv(VTE.layer_matrix(doc, layer)), VB.mm_to_px(o))


def add_entities(tx, doc: dict, layer: dict, ents: list[dict]) -> list[str]:
    """Las entidades (en mm) como nodos de la capa técnica; los puntos sueltos, en `sketch_meta["points"]`.
    Devuelve los ids de los nodos nuevos."""
    Mx = to_node_matrix(doc, layer)
    out, points = [], []
    for e in ents:
        px = VB.transform(copy.deepcopy(e), Mx)
        if e["type"] == "point":
            points.append(px)
            continue
        n = VB.entity_node(px, VTE.ink())
        if n is None:
            continue
        if e.get("construction"):
            n["style"]["dash"] = [4.0, 3.0]          # también fuera de la pantalla se ve que es de construcción
        tx.append(layer["children"], n)
        out.append(n["id"])
    if points:
        meta = copy.deepcopy(layer.get("sketch_meta") or {})
        meta.setdefault("points", [])
        meta["points"] += points
        tx.set(layer, "sketch_meta", meta)
    return out


def describe(ent: dict) -> str:
    """Lo que se ha dibujado, para la línea de estado."""
    t = ent["type"]
    if t == "line":
        return f"Línea de {fmt(_len(_sub(ent['b'], ent['a'])))}"
    if t == "circle":
        return f"Círculo de radio {fmt(ent['r'])}"
    if t == "arc":
        return f"Arco de radio {fmt(ent['r'])} y {fmt(abs(math.degrees(ent['sweep'])), '°')}"
    if t == "ellipse":
        A = ent["A"]
        return f"Elipse de {fmt(math.hypot(A[0], A[1]))} × {fmt(math.hypot(A[2], A[3]))}"
    if t == "bspline":
        return f"Curva libre de {len(ent['poles'])} polos"
    return "Punto"


_ = (STOL, VM)
