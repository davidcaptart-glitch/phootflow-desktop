"""Escribe archivos XT y contenedores `.sldprt` pequeños para las pruebas: piezas inventadas aquí, nunca archivos de nadie."""
import struct
import zlib

from cad_read.xt import NULL
from cad_read.xt_schema import BASE

CODE = {name: k for k, (name, _) in BASE.items()}
FMT = {"u": ">B", "l": ">B", "n": ">h", "w": ">H", "d": ">i", "t": ">i"}


def index(i):
    return struct.pack(">h", i + 1) if i < 32767 else struct.pack(">hh", -(i % 32767 + 1), i // 32767)


def value(kind, v):
    if kind == "p":
        return index(v)
    if kind == "c":
        return v.encode("latin-1")
    if kind in FMT:
        return struct.pack(FMT[kind], v)
    v = [v] if kind == "f" else v
    return struct.pack(f">{len(v)}d", *v)


class Xt:
    """Nodos sueltos → un flujo XT con esquema incrustado sin cambios."""

    def __init__(self):
        self.nodes = []

    def add(self, name, **fields):
        self.nodes.append((name, fields))
        return len(self.nodes)

    def set(self, i, **fields):
        self.nodes[i - 1][1].update(fields)

    def data(self, what="(partition) "):
        made = f": TRANSMIT FILE {what}created by modeller version 2800209".encode()
        schema = b"SCH_2800209_28002_13006"
        out = [b"PS\0\0", struct.pack(">h", len(made)), made, struct.pack(">i", len(schema)), schema, struct.pack(">hi", 200, 0)]
        seen = set()
        for i, (name, got) in enumerate(self.nodes, 1):
            t = CODE[name]
            fields = BASE[t][1]
            out.append(struct.pack(">h", t) + (b"" if t in seen else b"\xff"))
            seen.add(t)
            if fields[-1][2] < 0:
                out.append(struct.pack(">i", len(got[fields[-1][0]])))
            out.append(index(i))
            for f, kind, n in fields:
                zero = {"c": "+", "f": NULL}.get(kind, [0.0] * 3 if kind in "vh" else 0)
                v = got.get(f, [zero] * max(n, 0) if n else zero)
                out += [value(kind, x) for x in (v if n else [v])]
        return b"".join(out) + struct.pack(">hh", 1, 1)


def text(x: "Xt", schema=b"SCH_2800209_28002_13006", width=80, header=True) -> bytes:
    """La misma pieza escrita como texto (`.x_t`), partida en líneas de 80."""
    made = b": TRANSMIT FILE created by modeller version 2800209"
    out = [b"T%d " % len(made), made, b"%d " % len(schema), schema, b"200 " if schema.count(b"_") == 3 else b"", b"0 "]

    def num(v):
        return b"? " if v == NULL else b"%d " % v if isinstance(v, int) else repr(float(v)).encode() + b" "
    seen = set()
    for i, (name, got) in enumerate(x.nodes, 1):
        t = CODE[name]
        fields = BASE[t][1]
        out.append(b"%d " % t + (b"" if t in seen or schema.count(b"_") < 3 else b"255 "))
        seen.add(t)
        if fields[-1][2] < 0:
            out.append(b"%d " % len(got[fields[-1][0]]))
        out.append(b"%d " % i)
        for f, kind, n in fields:
            zero = {"c": "+", "f": NULL}.get(kind, [0.0] * 3 if kind in "vh" else 0)
            v = got.get(f, [zero] * max(n, 0) if n else zero)
            for one in v if n else [v]:
                if kind == "c":
                    out.append(one.encode())
                elif kind == "l":
                    out.append(b"T" if one else b"F")
                elif isinstance(one, (list, tuple)):
                    out.append(b"".join(num(float(q)) for q in one))
                else:
                    out.append(num(one))
    b, lines = b"".join(out) + b"1 0 ", []
    while b:                                    # un espacio nunca se queda al final de la línea: pasa a la siguiente
        cut = b[:width]
        k = len(cut.rstrip(b" ")) if len(b) > width else len(cut)
        lines.append(b[:k])
        b = b[k:]
    head = b"**ABC**\n**PART1;FORMAT=text;GUISE=transmit;\n**PART2;SCH=X;USFLD_SIZE=0;\n**PART3;\n**END_OF_HEADER****\n" if header else b""
    return head + b"\r\n".join(lines) + b"\r\n"


def solid(points, curves, edges, faces):
    """`edges` = [(curva, principio, fin)], con (None, None) si da la vuelta; `faces` = [(superficie, sentido, [[(arista, ahead)…]…])]."""
    x = Xt()
    body = x.add("BODY", body_type=1, state=1, res_size=1000.0, res_linear=1e-8)
    region = x.add("REGION", body=body, type="S")
    shell = x.add("SHELL", body=body, region=region)
    x.set(region, shell=shell)
    x.set(body, region=region, shell=shell)
    vs = [x.add("VERTEX", point=x.add("POINT", pvec=p), owner=body) for p in points]
    cs = [x.add(k, **f) for k, f in curves]
    es, fins = [], []
    for c, a, b in edges:
        e = x.add("EDGE", curve=cs[c], owner=body)
        go = x.add("FIN", edge=e, sense="+", vertex=0 if b is None else vs[b])
        back = x.add("FIN", edge=e, sense="-", vertex=0 if a is None else vs[a])
        x.set(go, other=back)
        x.set(back, other=go)
        x.set(e, fin=go)
        es.append(e)
        fins.append((go, back))
    last = 0
    for (kind, fields), sense, loops in reversed(faces):
        s = x.add(kind, **fields)
        f = x.add("FACE", surface=s, sense=sense, shell=shell, next=last)
        lp = 0
        for loop in loops:
            ring = [fins[e][0 if ahead else 1] for e, ahead in loop]
            lp = x.add("LOOP", face=f, fin=ring[0], next=lp)
            for q, nxt, prev in zip(ring, ring[1:] + ring[:1], ring[-1:] + ring[:-1]):
                x.set(q, loop=lp, forward=nxt, backward=prev)
        x.set(f, loop=lp)
        last = f
    x.set(shell, face=last)
    return x


def box(a=0.03, b=0.02, c=0.01, slit=False):
    """Con `slit`, la tapa de abajo trae además una línea que sale de una esquina y no separa nada."""
    p = [(x, y, z) for z in (0, c) for x, y in ((0, 0), (a, 0), (a, b), (0, b))]
    pairs = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    curves = []
    for i, j in pairs:
        d = [q - r for q, r in zip(p[j], p[i])]
        n = sum(q * q for q in d) ** 0.5
        curves.append(("LINE", {"pvec": p[i], "direction": [q / n for q in d]}))

    def plane(o, n, x):
        return "PLANE", {"pvec": p[o], "normal": n, "x_axis": x}
    T, F = True, False
    faces = [(plane(0, (0, 0, -1), (1, 0, 0)), "+", [[(3, F), (2, F), (1, F), (0, F)]]),
             (plane(4, (0, 0, 1), (1, 0, 0)), "+", [[(4, T), (5, T), (6, T), (7, T)]]),
             (plane(0, (0, -1, 0), (1, 0, 0)), "+", [[(0, T), (9, T), (4, F), (8, F)]]),
             (plane(1, (1, 0, 0), (0, 1, 0)), "+", [[(1, T), (10, T), (5, F), (9, F)]]),
             (plane(2, (0, -1, 0), (1, 0, 0)), "-", [[(2, T), (11, T), (6, F), (10, F)]]),        # el plano mira al revés
             (plane(3, (-1, 0, 0), (0, 1, 0)), "+", [[(3, T), (8, T), (7, F), (11, F)]])]
    if slit:
        p.append((a / 4, a / 4, 0))
        pairs.append((0, 8))
        curves.append(("LINE", {"pvec": p[0], "direction": [0.5 ** 0.5, 0.5 ** 0.5, 0]}))
        faces[0][2][0].extend([(12, T), (12, F)])
    return solid(p, curves, [(i, *q) for i, q in enumerate(pairs)], faces)


def cylinder(r=0.005, h=0.02):
    """Los dos aros no tienen vértice y la cara de alrededor no trae costura, como en los archivos de verdad."""
    Z, X = (0, 0, 1), (1, 0, 0)
    curves = [("CIRCLE", {"centre": (0, 0, z), "normal": Z, "x_axis": X, "radius": r}) for z in (0, h)]
    faces = [(("PLANE", {"pvec": (0, 0, 0), "normal": (0, 0, -1), "x_axis": X}), "+", [[(0, False)]]),
             (("PLANE", {"pvec": (0, 0, h), "normal": Z, "x_axis": X}), "+", [[(1, True)]]),
             (("CYLINDER", {"pvec": (0, 0, 0), "axis": Z, "x_axis": X, "radius": r}), "+", [[(0, True)], [(1, False)]])]
    return solid([], curves, [(0, None, None), (1, None, None)], faces)


def half_ball(r=0.01):
    Z, X = (0, 0, 1), (1, 0, 0)
    faces = [(("PLANE", {"pvec": (0, 0, 0), "normal": (0, 0, -1), "x_axis": X}), "+", [[(0, False)]]),
             (("SPHERE", {"centre": (0, 0, 0), "axis": Z, "x_axis": X, "radius": r}), "+", [[(0, True)]])]
    return solid([], [("CIRCLE", {"centre": (0, 0, 0), "normal": Z, "x_axis": X, "radius": r})], [(0, None, None)], faces)


def record(data, crc=None, size=None):
    z = zlib.compressobj(6, zlib.DEFLATED, -15)
    packed = z.compress(data) + z.flush()
    return (b"\x14\x00\x06\x00\x08\x00" + struct.pack("<4xIIII", zlib.crc32(data) if crc is None else crc, len(packed),
                                                       len(data) if size is None else size, 4) + b"demo" + packed)


def sldprt(*streams):
    return b"\x01\x02\x03\x04\x00\x00\x00\x04" + b"".join(record(b"\0" * 24 + zlib.compress(s) + b"fin") for s in streams)


def old_sldprt(items):
    """Un archivo compuesto de Microsoft con esos flujos: lo de menos de 4096 bytes, en sectores pequeños."""
    fat, body, mini, links = [], [], b"", []

    def put(data):
        n = (len(data) + 511) // 512
        if not n:
            return 0xFFFFFFFE
        at = len(fat)
        fat.extend([*range(at + 1, at + n), 0xFFFFFFFE])
        body.append(data.ljust(n * 512, b"\0"))
        return at
    rows = []
    for name, data in items.items():
        if len(data) >= 4096:
            first = put(data)
        else:
            n = (len(data) + 63) // 64
            first = len(links) if n else 0xFFFFFFFE
            links.extend([*range(first + 1, first + n), 0xFFFFFFFE] if n else [])
            mini += data.ljust(n * 64, b"\0")
        rows.append((name, 2, first, len(data)))
    rows.insert(0, ("Root Entry", 5, put(mini), len(mini)))
    folder = b""
    for name, kind, first, size in rows:
        w = name.encode("utf-16-le")
        folder += w.ljust(64, b"\0") + struct.pack("<HBB", len(w) + 2, kind, 1) + b"\xff" * 12 + b"\0" * 36 + struct.pack("<IQ", first, size)
    at = put(folder)
    small = put(b"".join(struct.pack("<I", x) for x in links))
    n = 1
    while (len(fat) + n + 127) // 128 > n:
        n += 1
    where = list(range(len(fat), len(fat) + n))
    table = b"".join(struct.pack("<I", x) for x in [*fat, *[0xFFFFFFFD] * n])
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<5H", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 10
    head += struct.pack("<8I", n, at, 0, 4096, small, 1, 0xFFFFFFFE, 0) + b"".join(struct.pack("<I", x) for x in where)
    return head.ljust(512, b"\xff") + b"".join(body) + table.ljust(n * 512, b"\xff")


def nx_prt(*streams):
    """Un `.prt` de NX inventado: su índice con dos entradas y los flujos comprimidos en la de la pieza."""
    part = b"\2\0\0\0" * 6 + b"".join(zlib.compress(s) + b"\1" * 9 for s in streams)
    names, head = (b"/Root/UG_PART/UG_PART", b"/Root/part/attrs"), b"SPLMSSTR\x06" + b"\0" * 16 + b"HEADER\x0f\0\0\0"
    at = len(head) + sum(4 + len(n) + 16 for n in names)
    return head + b"".join(struct.pack("<I", len(n)) + n + struct.pack("<QQ", *w) for n, w in zip(names, ((at, len(part)), (at + len(part), 5)))) + part + b"attrs"
