"""Piezas de Inventor inventadas para las pruebas: el bloque ASM se escribe aquí, registro a registro, y se mete en su contenedor."""
import struct
import zlib

import xt_maker as M


class R(int):
    """El número de otro registro."""


class W(str):
    """Una palabra del formato."""


class P(tuple):
    """Un punto o una dirección."""


NONE = R(-1)


def value(v) -> bytes:
    if isinstance(v, W):
        return {"{": b"\x0f", "}": b"\x10"}.get(v) or b"\x0d" + bytes([len(v)]) + v.encode()
    if isinstance(v, str):
        return b"\x07" + bytes([len(v)]) + v.encode()
    if isinstance(v, bool):
        return b"\x0a" if v else b"\x0b"
    if isinstance(v, R):
        return b"\x0c" + struct.pack("<i", v)
    if isinstance(v, int):
        return b"\x04" + struct.pack("<i", v)
    if isinstance(v, float):
        return b"\x06" + struct.pack("<d", v)
    return b"\x13" + struct.pack("<3d", *v)


class Asm:
    """Los registros, en orden; `put` devuelve el número del nuevo y `rows[n]` se puede cambiar después."""

    def __init__(self, mm: float = 10.0):
        self.mm, self.rows = mm, [["asmheader", NONE, -1, "226.0.3.65535"]]

    def put(self, name: str, *data) -> R:
        self.rows.append([name, NONE, -1, NONE, *data])
        return R(len(self.rows) - 1)

    def block(self, end: str = "End-of-ASM-data") -> bytes:
        out = b"ASM BinaryFile4" + bytes(16) + value("Prueba") + value("ASM 226") + value("hoy") + b"".join(map(value, (self.mm, 1e-6, 1e-10)))
        for name, *data in self.rows:
            words = name.split("-")
            out += b"".join(b"\x0e" + bytes([len(w)]) + w.encode() for w in words[:-1]) + b"\x0d" + bytes([len(words[-1])]) + words[-1].encode()
            out += b"".join(map(value, data)) + b"\x11"
        words = end.split("-")
        return out + b"".join(b"\x0e" + bytes([len(w)]) + w.encode() for w in words[:-1]) + b"\x0d" + bytes([len(words[-1])]) + words[-1].encode() + b"\x11"

    def data(self) -> bytes:
        return file(self.block())

    # ------------------------------------------------------------------------------------------------- piezas
    def body(self, faces: list) -> R:
        """`faces` = [(superficie, al revés, [contorno…])]; un contorno = [(arista, va en su sentido)…]. Una arista puede usarse más
        de dos veces: `ring[arista]` da el orden de sus usos dando la vuelta."""
        b = self.put("body", NONE, NONE, NONE)
        lump = self.put("lump", NONE, NONE, b)
        shell = self.put("shell", NONE, NONE, NONE, lump)
        self.rows[b][4], self.rows[lump][5] = lump, shell
        self.uses, last = {}, None
        for surface, flip, loops in faces:
            f = self.put("face", NONE, NONE, shell, NONE, surface, flip, False)
            if last is None:
                self.rows[shell][6] = f
            else:
                self.rows[last][4] = f
            last, before = f, None
            for loop in loops:
                lp = self.put("loop", NONE, NONE, f)
                if before is None:
                    self.rows[f][5] = lp
                else:
                    self.rows[before][4] = lp
                before, first = lp, len(self.rows)
                for k, (e, ahead) in enumerate(loop):
                    c = self.put("coedge", R(first + (k + 1) % len(loop)), R(first + (k - 1) % len(loop)), NONE, e, not ahead, lp, 0, NONE)
                    self.uses.setdefault(int(e), []).append(c)
                self.rows[lp][5] = R(first)
        for cs in self.uses.values():
            self.around(cs)
        return b

    def around(self, cs: list) -> None:
        for k, c in enumerate(cs):
            self.rows[c][6] = cs[(k + 1) % len(cs)]

    def vertex(self, p) -> R:
        return self.put("vertex", NONE, 0, self.put("point", P(p)))

    def line(self, a, b) -> R:
        p, q = (self.rows[self.rows[v][6]][4] for v in (a, b))
        n = sum((y - x) ** 2 for x, y in zip(p, q)) ** 0.5
        c = self.put("straight-curve", P(p), P((y - x) / n for x, y in zip(p, q)), False, False)
        return self.put("edge", a, 0.0, b, n, NONE, c, False, "unknown")

    def ring(self, c, start) -> R:
        """Una arista que da la vuelta entera."""
        v = self.vertex(start)
        return self.put("edge", v, 0.0, v, 6.283185307179586, NONE, c, False, "unknown")

    def plane(self, p, n, x) -> R:
        return self.put("plane-surface", P(p), P(n), P(x), False, False, False, False, False)


def prism(a: Asm, points, h: float) -> list:
    """Las caras de un prisma recto: la base en z = 0, vista desde arriba en sentido antihorario."""
    n = len(points)
    low, top = ([a.vertex((*p, z)) for p in points] for z in (0.0, h))
    el, et = ([a.line(v[k], v[(k + 1) % n]) for k in range(n)] for v in (low, top))
    up = [a.line(low[k], top[k]) for k in range(n)]
    faces = [(a.plane((*points[0], 0.0), (0, 0, -1), (1, 0, 0)), False, [[(e, False) for e in reversed(el)]]),
             (a.plane((*points[0], h), (0, 0, 1), (1, 0, 0)), False, [[(e, True) for e in et]])]
    for k in range(n):
        (x, y), (u, v) = points[k], points[(k + 1) % n]
        d = ((u - x) ** 2 + (v - y) ** 2) ** 0.5
        faces.append((a.plane((x, y, 0.0), ((v - y) / d, (x - u) / d, 0), ((u - x) / d, (v - y) / d, 0)), False,
                      [[(el[k], True), (up[(k + 1) % n], True), (et[k], False), (up[k], False)]]))
    return faces


def rod(a: Asm, r: float, h: float, ratio: float = 1.0) -> list:
    """Un cilindro de pie en el origen, redondo u ovalado."""
    e = [a.ring(a.put("ellipse-curve", P((0, 0, z)), P((0, 0, 1)), P((r, 0, 0)), ratio, False, False), (r, 0, z)) for z in (0.0, h)]
    side = a.put("cone-surface", P((0, 0, 0)), P((0, 0, 1)), P((r, 0, 0)), ratio, False, False, 0.0, 1.0, r, False, False, False, False, False)
    return [(a.plane((0, 0, 0), (0, 0, -1), (1, 0, 0)), False, [[(e[0], False)]]), (a.plane((0, 0, h), (0, 0, 1), (1, 0, 0)), False, [[(e[1], True)]]),
            (side, False, [[(e[0], True)], [(e[1], False)]])]


def file(*blocks: bytes) -> bytes:
    """Un `.ipt`: cada bloque, comprimido en su flujo."""
    return M.old_sldprt({f"B{k}": bytes.fromhex("9ec22ba4") + bytes(14) + zlib.compress(b) for k, b in enumerate(blocks)})
