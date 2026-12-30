"""Un DWG mínimo inventado para las pruebas: escribe los mismos campos que lee `sketch2d.dwg`, en 2000, 2004,
2007, 2010, 2013 o 2018. No sirve para guardar dibujos: PhootFlow no escribe DWG."""
from __future__ import annotations

import math
import struct
import zlib

from sketch2d import dwg as W

CODE = {n: k for k, n in W.VERSIONS.items()}
LAYER0, MODEL, PAPER, STANDARD, DIMSTYLE = 0x10, 0x1F, 0x20, 0x11, 0x12


class Out:
    def __init__(self):
        self.s: list[str] = []

    def bits(self, v: int, n: int):
        if n:
            self.s.append(format(v & (1 << n) - 1, f"0{n}b"))
        return self

    def raw(self, b: bytes):
        for c in b:
            self.bits(c, 8)
        return self

    def B(self, *v):
        for x in v or (0,):
            self.bits(int(x), 1)

    def BS(self, v=0):
        self.bits(2, 2) if v == 0 else self.bits(3, 2) if v == 256 else self.bits(1, 2).bits(v, 8) if 0 < v < 256 \
            else self.bits(0, 2).raw(struct.pack("<H", v & 0xFFFF))

    def BL(self, v=0):
        self.bits(2, 2) if v == 0 else self.bits(1, 2).bits(v, 8) if 0 < v < 256 else \
            self.bits(0, 2).raw(struct.pack("<I", v & 0xFFFFFFFF))

    def RD(self, *v):
        for x in v:
            self.raw(struct.pack("<d", x))

    def BD(self, *v):
        for x in v or (0.0,):
            self.bits(2, 2) if x == 0 else self.bits(1, 2) if x == 1 else self.bits(0, 2).RD(x)

    def H(self, v=0, code=5):
        n = (v.bit_length() + 7) // 8
        self.bits(code, 4).bits(n, 4).raw(v.to_bytes(n, "big"))

    @property
    def n(self):
        return sum(map(len, self.s))

    def text(self):
        return "".join(self.s)


def pack(bits: str) -> bytes:
    bits += "0" * (-len(bits) % 8)
    return int(bits or "0", 2).to_bytes(len(bits) // 8, "big")


def modular(v: int, signed=False) -> bytes:
    neg, v = signed and v < 0, abs(v)
    out = []
    while v >= (0x40 if signed else 0x80):
        out.append(v & 0x7F | 0x80)
        v >>= 7
    return bytes(out + [v | (0x40 if neg else 0)])


class _Zeros(W.Bits):
    """Hace de lector y apunta un cero por cada variable: así la cabecera sale con su mismo orden."""

    def __init__(self, units):
        self.o, self.left = Out(), units

    def __getattribute__(self, name):
        o = object.__getattribute__(self, "o") if name in ("B", "BS", "BL", "BD", "RC", "H", "RD2", "BD3", "raw") else None
        if o is None:
            return object.__getattribute__(self, name)

        def f(*_):
            if name == "raw":
                return b""
            if name == "RC":
                o.bits(0, 8)
            elif name == "RD2":
                o.RD(0.0, 0.0)
            elif name == "BD3":
                o.BD(0.0, 0.0, 0.0)
            else:
                getattr(o, name)()
            return 0
        return f


class Dwg:
    def __init__(self, version=2018, units=4):
        self.v, self.units = version, units
        self.objs: dict[int, tuple] = {}
        self.next = 0x100
        self.blocks = {"*Model_Space": (MODEL, (0, 0), []), "*Paper_Space": (PAPER, (0, 0), [])}
        self.layers = {"0": LAYER0}
        self.styles = {"Standard": (STANDARD, "arial.ttf", "Arial", 0)}
        self.where = "*Model_Space"
        self.pending, self.loose = [], []                           # lo suelto: los vértices, con su propia cadena

    def new(self) -> int:
        self.next += 1
        return self.next

    def block(self, name, base=(0, 0)):
        self.blocks[name] = (self.new(), base, [])
        return name

    def _text(self, d, s, txt):
        if self.v >= 2007:
            s.BS(len(txt))
            s.raw(txt.encode("utf-16-le"))
        else:
            raw = txt.encode("cp1252")
            d.BS(len(raw))
            d.raw(raw)

    def style(self, name, file="", family="", flags=0):
        """Un estilo de texto: su archivo de letra y, si es TrueType, su familia (`flags`: negrita y cursiva)."""
        self.styles[name] = (self.new(), file, family, flags)
        return name

    def _store(self, handle, kind, body, refs, strings=None, extended=b""):
        """Cabecera común + campos + textos + referencias, con el tamaño y la suma de cada versión."""
        head = Out()
        if self.v >= 2010:
            head.bits(0, 2).bits(kind, 8) if kind < 256 else head.bits(2, 2).raw(struct.pack("<H", kind))
        else:
            head.BS(kind)
        tail = Out()
        tail.H(handle, 0)
        if extended:
            tail.BS(len(extended))
            tail.H(1)
            tail.raw(extended)
        tail.BS(0)
        rest = tail.text() + body.text()
        if self.v >= 2007:
            t = strings.text() if strings else ""
            rest += t + (format(int.from_bytes(struct.pack("<H", len(t)), "big"), "016b") + "1" if t else "0")
        if self.v >= 2010:
            data = head.text() + rest
        else:
            size = Out()
            size.raw(struct.pack("<I", head.n + 32 + len(rest)))
            data = head.text() + size.text() + rest
        h = refs.text()
        h += "0" * (-(len(data) + len(h)) % 8)
        self.objs[handle] = (pack(data + h), len(h))

    def _plain(self):
        d = Out()
        d.BL(0)
        if self.v >= 2004:
            d.B(1)
        if self.v >= 2013:
            d.B(0)
        return d

    def add(self, kind, body, layer="0", refs=(), handle=None, listed=True, line=0):
        """Una entidad: `body(Out, Out de textos)` escribe sus campos y `refs` sus referencias."""
        handle = handle or self.new()
        if layer not in self.layers:
            self.layers[layer] = self.new()
        chain = self.blocks[self.where][2] if listed else self.loose
        chain.append(handle)
        self.pending.append((handle, kind, body, layer, refs, line, chain))
        return handle

    def _entity(self, handle, kind, body, layer, refs, line, chain):
        d, s = Out(), Out()
        d.B(0)
        d.bits(2, 2)
        d.s += self._plain().s
        if self.v < 2004:
            d.B(0)                                                  # con la anterior y la siguiente
        d.BS(256)
        d.BD(1.0)
        d.bits(line, 2).bits(0, 2)
        if self.v >= 2007:
            d.bits(0, 2).bits(0, 8)
        if self.v >= 2010:
            d.bits(0, 3)
        d.BS(0)
        d.bits(29, 8)
        body(d, s)
        h = Out()
        if self.v < 2004:
            h.H(0, 3)
            i = chain.index(handle)
            h.H(chain[i - 1] if i else 0, 4)
            h.H(chain[i + 1] if i + 1 < len(chain) else 0, 4)
        h.H(self.layers[layer])
        if line == 3:
            h.H(LAYER0)
        for r in refs:
            h.H(r)
        self._store(handle, kind, d, h, s)

    # ---- dibujo
    def line(self, a, b, layer="0", **k):
        def f(d, s):
            d.B(1)
            for p, q in zip(a, b):
                d.RD(p)
                d.bits(0, 2) if p == q else d.bits(3, 2).RD(q)
            d.B(1, 1)
        return self.add(19, f, layer, **k)

    def circle(self, c, r, layer="0", down=False):
        def f(d, s):
            d.BD(*c, 0.0, r)
            d.B(1)
            d.B(0), d.BD(0.0, 0.0, -1.0) if down else d.s.pop() and d.B(1)
        return self.add(18, f, layer)

    def arc(self, c, r, a0, a1, layer="0"):
        def f(d, s):
            d.BD(*c, 0.0, r)
            d.B(1, 1)
            d.BD(math.radians(a0), math.radians(a1))
        return self.add(17, f, layer)

    def poly(self, pts, bulges=(), closed=False, layer="0"):
        def f(d, s):
            d.BS((512 if closed else 0) | (16 if bulges else 0))
            d.BL(len(pts))
            if bulges:
                d.BL(len(bulges))
            d.RD(*pts[0])
            for p in pts[1:]:
                for x in p:
                    d.bits(3, 2).RD(x)
            d.BD(*bulges) if bulges else None
        return self.add(77, f, layer)

    def old_poly(self, pts, bulges, closed=False, layer="0"):
        vs = []
        for p, b in zip(pts, bulges):
            def f(d, s, p=p, b=b):
                d.bits(0, 8)
                d.BD(*p, 0.0, 0.0, 0.0, b)
                if self.v >= 2010:
                    d.BL(0)
                d.BD(0.0)
            vs.append(self.add(10, f, listed=False))

        def g(d, s):
            d.BS(1 if closed else 0)
            d.BS(0)
            d.BD(0.0, 0.0)
            d.B(1)
            d.BD(0.0)
            d.B(1)
            if self.v >= 2004:
                d.BL(len(vs))
        return self.add(15, g, layer, refs=vs if self.v >= 2004 else (vs[0], vs[-1]))

    def ellipse(self, c, major, ratio, layer="0"):
        def f(d, s):
            d.BD(*c, 0.0, *major, 0.0, 0.0, 0.0, 1.0, ratio, 0.0, math.tau)
        return self.add(35, f, layer)

    def spline(self, fit=(), knots=(), poles=(), slack=0.0, periodic=False, layer="0"):
        def f(d, s):
            d.BL(2 if fit and self.v < 2013 else 1)
            if self.v >= 2013:
                d.BL(1 if fit else 0)
                d.BL(0 if fit else 15)
            d.BL(3)
            if fit:
                d.BD(slack, *[0.0] * 6)
                d.BL(len(fit))
                for p in fit:
                    d.BD(*p, 0.0)
                return
            d.B(0, periodic, periodic)
            d.BD(0.0, 0.0)
            d.BL(len(knots))
            d.BL(len(poles))
            d.B(0)
            d.BD(*knots)
            for p in poles:
                d.BD(*p, 0.0)
        return self.add(36, f, layer)

    def insert(self, name, at, scale=(1.0, 1.0), ang=0.0, grid=None, layer="0", data=(), **k):
        """`data`: los datos del bloque (cajetín), cada uno (etiqueta, texto, punto, alto) o con un quinto: oculto."""
        attrs = [self._attrib(*a, layer=layer) for a in data]

        def f(d, s):
            d.BD(*at, 0.0)
            d.bits(0, 2).RD(scale[0])
            d.bits(3, 2).RD(scale[1])
            d.bits(0, 2)
            d.BD(math.radians(ang), 0.0, 0.0, 1.0)
            d.B(bool(attrs))
            if attrs and self.v >= 2004:
                d.BL(len(attrs))
            if grid:
                d.BS(grid[0])
                d.BS(grid[1])
                d.BD(grid[2], grid[3])
        refs = [self.blocks[name][0]]
        if attrs:
            refs += (attrs if self.v >= 2004 else [attrs[0], attrs[-1]]) + [self.add(6, lambda d, s: None, layer, listed=False)]
        return self.add(8 if grid else 7, f, layer, refs=refs, **k)

    def _attrib(self, tag, txt, at, h, hidden=False, layer="0"):
        def f(d, s):
            self._words(d, s, txt, at, h)
            if self.v >= 2010:
                d.bits(0, 8)
            if self.v >= 2018:
                d.bits(1, 8)
            self._text(d, s, tag)
            d.BS(0)
            d.bits(1 if hidden else 0, 8)
            if self.v >= 2007:
                d.B(0)
        return self.add(2, f, layer, refs=[STANDARD], listed=False)

    def _words(self, d, s, txt, at, h, ang=0.0, to=None, align=(0, 0), wide=1.0, slant=0.0, turn=0):
        flat = [True, to is None, not slant, not ang, wide == 1.0, not turn, not align[0], not align[1]]
        d.bits(sum(1 << i for i, x in enumerate(flat) if x), 8)
        d.RD(*at)
        if to:
            for p, q in zip(at, to):
                d.bits(0, 2) if p == q else d.bits(3, 2).RD(q)
        d.B(1, 1)
        for v in (slant, ang):
            if v:
                d.RD(math.radians(v))
        d.RD(h)
        if wide != 1.0:
            d.RD(wide)
        self._text(d, s, txt)
        for v in (turn, *align):
            if v:
                d.BS(v)

    def text(self, txt="Texto", at=(0.0, 0.0), h=2.5, ang=0.0, to=None, align=(0, 0), wide=1.0, slant=0.0, turn=0,
             style="Standard", layer="0"):
        """TEXT: `to` = punto de alineación, `align` = (horizontal, vertical), los ángulos en grados."""
        return self.add(1, lambda d, s: self._words(d, s, txt, at, h, ang, to, align, wide, slant, turn), layer,
                        refs=[self.styles[style][0]])

    def mtext(self, txt, at=(0.0, 0.0), h=2.5, width=0.0, anchor=1, axis=(1.0, 0.0), spacing=1.0, style="Standard",
              layer="0"):
        """MTEXT, con sus códigos (\\P, \\H…); `anchor` 1–9."""
        def f(d, s):
            d.BD(*at, 0.0, 0.0, 0.0, 1.0, *axis, 0.0, width)
            if self.v >= 2007:
                d.BD(0.0)
            d.BD(h)
            d.BS(anchor)
            d.BS(1)
            d.BD(h, h * len(txt))
            self._text(d, s, txt)
            d.BS(1)
            d.BD(spacing)
            d.B(0)
            if self.v >= 2004:
                d.BL(0)
            if self.v >= 2018:
                d.B(0)
        return self.add(44, f, layer, refs=[self.styles[style][0]])

    def solid(self, a, b, c, e, layer="0"):
        def f(d, s):
            d.B(1)
            d.BD(0.0)
            d.RD(*a, *b, *c, *e)
            d.B(1)
        return self.add(31, f, layer)

    def dim(self, a, b, at, value, text="", block=None):
        """Cota lineal; `block` = el bloque que la dibuja (p. ej. «*D1»)."""
        def f(d, s):
            if self.v >= 2010:
                d.bits(0, 8)
            d.BD(0.0, 0.0, 1.0)
            d.RD(5.0, 6.0)
            d.BD(0.0)
            d.bits(0, 8)
            self._text(d, s, text)
            d.BD(*[0.0] * 6)
            d.BS(5)
            d.BS(1)
            d.BD(1.0, value)
            if self.v >= 2007:
                d.B(0, 0, 0)
            d.RD(0.0, 0.0)
            for p in (a, b, at):
                d.BD(*p, 0.0)
            d.BD(0.0, 0.0)
        return self.add(21, f, refs=[0, self.blocks[block][0] if block else 0])

    def other(self):
        """Algo que el lector no trae: una tolerancia, sin rellenar."""
        return self.add(46, lambda d, s: d.bits(0, 8))

    def leader(self, pts, note=0, tip=True, back=False, curved=False, layer="0"):
        """Flecha con nota; `note`: 0 texto, 3 ninguna; `back`: el texto cae hacia la izquierda."""
        def f(d, s):
            d.B(0)
            d.BS(note)
            d.BS(1 if curved else 0)
            d.BL(len(pts))
            for p in pts:
                d.BD(*p, 0.0)
            d.BD(*pts[0], 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, *[0.0] * 6)
            if self.v < 2010:
                d.BD(2.6, 9.2)
            d.B(back, tip, 0, 0, 0)
        return self.add(45, f, layer, refs=[0, DIMSTYLE])

    def multileader(self, txt, at, h, lines, land, way=(1.0, 0.0), far=8.0, layer="0"):
        """MULTILEADER con una raíz; en el lector hay que decir que la clase 500 lo es."""
        def f(d, s):
            new = self.v >= 2010
            if new:
                d.BS(2)
            d.BL(1)
            d.B(1, 1)
            d.BD(*land, 0.0, *way, 0.0)
            d.BL(0)
            d.BL(0)
            d.BD(far)
            d.BL(len(lines))
            for i, line in enumerate(lines):
                d.BL(len(line))
                for p in line:
                    d.BD(*p, 0.0)
                d.BL(0)
                d.BL(i)
                if new:
                    d.BS(1)
                    self._color(d)
                    d.BL(0)
                    d.BD(4.0)
                    d.BL(0)
            if new:
                d.BS(0)
            d.BD(1.0, 0.0, 0.0, 0.0, h, 4.0, 2.0)
            for _ in range(4):
                d.BS(1)
            d.B(1)
            self._text(d, s, txt)
            d.BD(0.0, 0.0, 1.0, *at, 0.0, 1.0, 0.0, 0.0, 0.0, 50.0, 0.0, 1.0)
            d.BS(1)
            self._color(d)
            d.BS(1)
        return self.add(500, f, layer)

    def _color(self, d):
        d.BS(0)
        if self.v >= 2004:
            d.BL(0xC0000000)
            d.bits(0, 8)

    # ---- archivo
    def _tables(self):
        for name, h in self.layers.items():
            d, s = self._plain(), Out()
            self._text(d, s, name)
            self._store(h, 51, d, Out(), s)
        d, s = self._plain(), Out()                                  # un estilo de cota, con punta de 1,5 × 2
        self._text(d, s, "ISO-25")
        if self.v < 2007:
            d.B(0)
        d.BS(0)
        if self.v < 2007:
            d.B(0)
        self._text(d, s, "")
        self._text(d, s, "")
        d.BD(2.0, 1.5)
        self._store(DIMSTYLE, 69, d, Out(), s)
        for name, (h, file, family, flags) in self.styles.items():
            d, s = self._plain(), Out()
            self._text(d, s, name)
            if self.v < 2007:
                d.B(0)
            d.BS(0)
            if self.v < 2007:
                d.B(0)
            d.B(0, 0)
            d.BD(0.0, 1.0, 0.0)
            d.bits(0, 8)
            d.BD(2.5)
            self._text(d, s, file)
            self._text(d, s, "")
            more = b"" if not family else b"\0" + struct.pack("<H", len(family)) + family.encode("utf-16-le") \
                if self.v >= 2007 else bytes([0, len(family), 0, 30]) + family.encode("cp1252")
            if flags:
                more += b"\x47" + struct.pack("<I", flags)
            self._store(h, 53, d, Out(), s, more)
        for name, (h, base, ents) in self.blocks.items():
            d, s = self._plain(), Out()
            self._text(d, s, name)
            if self.v < 2007:
                d.B(0)
            d.BS(0)
            if self.v < 2007:
                d.B(0)
            d.B(0, 0, 0, 0, 0)
            if self.v >= 2004:
                d.BL(len(ents))
            d.BD(*map(float, base), 0.0)
            self._text(d, s, "")
            d.bits(0, 8)
            r = Out()
            r.H(1, 4)
            if self.v < 2004:
                r.H(0, 3)
            r.H(0)
            r.H(0, 3)
            for e in ents if self.v >= 2004 else (ents[0], ents[-1]) if ents else (0, 0):
                r.H(e, 4)
            self._store(h, 49, d, r, s)

    def data(self) -> bytes:
        for e in self.pending:
            self._entity(*e)
        self._tables()
        body, at = bytearray(b"\xca\x0d\0\0"), {}
        base = 0x400 if self.v == 2000 else 0
        for h, (raw, hbits) in sorted(self.objs.items()):
            at[h] = base + len(body)
            one = struct.pack("<H", len(raw)) + (modular(hbits) if self.v >= 2010 else b"") + raw
            body += one + struct.pack("<H", W.crc16(one))
        body += bytes(8)
        maps, lh, ll = bytearray(), 0, 0
        for h, loc in sorted(at.items()):
            maps += modular(h - lh) + modular(loc - ll, True)
            lh, ll = h, loc
        table = struct.pack(">H", len(maps) + 2) + maps + b"\0\0" + b"\0\2\0\0"
        z = _Zeros(self.units)
        dr = W._Drawing.__new__(W._Drawing)
        dr.v = self.v
        dr._walk(z)
        o = Out()
        if self.v >= 2013:
            o.bits(0, 3)
        o.BD(412148564080.0)
        bits = o.text() + z.o.text()[:-2]                            # sin las unidades, que van detrás
        o = Out()
        o.BS(self.units)
        hv = W._SENTINEL_VARS + bytes(4 if self.v < 2007 else 8 if self.v < 2018 else 12) + pack(bits + o.text()) + bytes(8)
        return {2000: self._r15, 2007: self._r21}.get(self.v, self._r18)(body, table, hv)

    def _r15(self, body, table, hv):
        out = bytearray(b"AC1015".ljust(0x15, b"\0"))
        a = 0x400 + len(body)
        out += struct.pack("<I", 3) + struct.pack("<BII", 0, a, len(hv)) + struct.pack("<BII", 1, a, 0) + \
            struct.pack("<BII", 2, a + len(hv), len(table))
        return bytes(out.ljust(0x400, b"\0") + body + hv + table)

    def _r18(self, body, table, hv):
        out, pages, info = bytearray(0x100), [], b""
        P = 0x7400

        def put(blob):
            pages.append((len(pages) + 1, len(blob)))
            out.extend(blob)

        def squeeze(b):                                             # solo literales: vale para el lector
            n = len(b) - 3 - 0x0F
            return (b"\0" + b"\0" * ((n - 1) // 255) + bytes([(n - 1) % 255 + 1]) + b if n > 0 else
                    bytes([len(b) - 3]) + b) + b"\x11\0\0"
        secs = [("AcDb:AcDbObjects", bytes(body)), ("AcDb:Handles", table), ("AcDb:Header", hv)]
        for name, data in secs:
            rows = b""
            for i in range(0, len(data), P):
                c = squeeze(data[i:i + P].ljust(P, b"\0"))
                size = (32 + len(c) + 31) // 32 * 32
                head = [0x4163043B, 1, len(c), size, i, 0, 0, zlib.adler32(c, 0)]
                m = 0x4164536B ^ len(out)
                rows += struct.pack("<IIQ", len(pages) + 1, len(c), i)
                put((struct.pack("<8I", *(x ^ m for x in head)) + c).ljust(size, b"\0"))
            info += struct.pack("<QIIIIII", len(data), len(rows) // 16, P, 1, 2, 1, self.locked) + \
                name.encode().ljust(64, b"\0") + rows
        info = struct.pack("<5I", len(secs), 2, P, 0, len(secs)) + info

        def system(kind, b):
            c = squeeze(b)
            h = struct.pack("<4I", kind, len(b), len(c), 2)
            blob = h + struct.pack("<I", zlib.adler32(c, zlib.adler32(h + bytes(4), 0))) + c
            return blob.ljust((len(blob) + 31) // 32 * 32, b"\0")
        put(system(0x4163003B, info))
        info_id = len(pages)
        at = len(out)
        rows = b"".join(struct.pack("<ii", *p) for p in pages) + struct.pack("<ii", info_id + 1, 32)
        out.extend(system(0x41630E3B, rows))
        head = bytearray(0x6C)
        head[:12] = b"AcFssFcAJMB\0"
        struct.pack_into("<Q", head, 0x54, at - 0x100)
        struct.pack_into("<I", head, 0x5C, info_id)
        out[:6] = CODE[self.v]
        out[0x0B] = 6
        struct.pack_into("<I", out, 0x18, self.locked)
        out[0x80:0xEC] = bytes(a ^ b for a, b in zip(head, W._mask()))
        return bytes(out)

    def _r21(self, body, table, hv):
        """Sin comprimir y con la paridad a cero: el lector comprueba la suma, no corrige."""
        out, pages, info = bytearray(0x480), [], b""

        def coded(b, k):
            n = -(-len(b) // k)
            b = b.ljust(n * k, b"\0")
            q = bytearray(n * 255)
            for i in range(n):
                q[i:n * k:n] = b[i * k:(i + 1) * k]
            return bytes(q).ljust((n * 255 + 31) // 32 * 32, b"\0")

        def put(blob):
            pages.append((len(blob), len(pages) + 1))
            out.extend(blob)
        pad = lambda b: b + bytes(-len(b) % 8)
        for name, data in (("AcDb:AcDbObjects", bytes(body)), ("AcDb:Handles", table), ("AcDb:Header", hv)):
            rows = b""
            for i in range(0, len(data), 0x800):
                c = data[i:i + 0x800]
                rows += struct.pack("<7Q", i, len(c), len(pages) + 1, len(c), len(c), W._check21(c), 0)
                put(coded(pad(c), 251))
            nm = (name + "\0").encode("utf-16-le")
            info += struct.pack("<8Q", len(data), 0x800, self.locked, 0, len(nm), 0, 4, len(rows) // 56) + nm + rows
        put(coded(pad(info), 239))
        where = len(out) - 0x480
        rows = b"".join(struct.pack("<qq", *p) for p in pages)
        out.extend(coded(pad(rows), 239))
        h = [0] * 34
        h[7], h[10], h[11], h[3] = where, len(rows), len(rows), 1
        h[24], h[22], h[25], h[27] = len(pages), len(info), len(info), 1
        head = struct.pack("<3Q2i34Q", 0, 0, 0, -0x110, 0, *h)
        out[0x80:0x80 + 765] = coded(head.ljust(717, b"\0"), 239)[:765]
        out[:6] = CODE[self.v]
        struct.pack_into("<I", out, 0x18, self.locked)
        return bytes(out)

    locked = 0
