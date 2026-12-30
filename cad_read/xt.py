"""Leer un flujo Parasolid XT, binario neutro o de texto: cabecera, esquema incrustado y nodos.

Formato: «Parasolid XT Format Reference» (UGS). Todo en big-endian. La primera vez que sale un tipo de nodo, el archivo
dice en qué se diferencia del esquema de partida (`xt_schema.BASE`): así se leen versiones más nuevas que la referencia.
"""
from __future__ import annotations

import re
import struct

from .errors import CadError, untrusted
from .xt_schema import BASE

MAX_NODES = 3_000_000
MAX_VAR = 20_000_000                    # largo de una lista; además, nunca más de lo que queda de archivo
NULL = -3.14158e13                      # «sin valor» en los reales
_WIDTH = {"u": 1, "c": 1, "l": 1, "n": 2, "w": 2, "d": 4, "t": 4, "f": 8, "i": 16, "v": 24, "h": 24, "b": 48}
_REALS = {"i": 2, "v": 3, "h": 3, "b": 6}
_CODE = {"u": "B", "c": "c", "l": "B", "n": "h", "w": "H", "d": "i", "t": "i", "f": "d"}


class Node(dict):
    """Los campos de un nodo por su nombre; los punteros, como números de nodo (0 = ninguno)."""

    __slots__ = ("kind", "id")

    def __init__(self, kind: str, nid: int):
        super().__init__()
        self.kind, self.id = kind, nid


class File:
    """Un flujo ya leído."""

    def __init__(self, version: str, schema: str, what: str, nodes: dict[int, Node]):
        self.version, self.schema, self.what, self.nodes = version, schema, what, nodes

    def get(self, i: int) -> Node | None:
        """Un puntero a un nodo que no está vale como ninguno."""
        return self.nodes.get(i) if i else None

    def chain(self, i: int, step: str = "next"):
        """Los nodos encadenados desde `i`. Una cadena en círculo es un archivo dañado, no un bucle sin fin."""
        seen = set()
        while (n := self.get(i)) is not None:
            if n.id in seen:
                raise CadError("damaged", f"cadena en círculo en {n.kind}")
            seen.add(n.id)
            yield n
            i = n.get(step, 0)


class Reader:
    def __init__(self, b: bytes):
        self.b, self.p, self.kinds = b, 0, {}

    def _take(self, fmt: str):
        s = struct.calcsize(fmt)
        if self.p + s > len(self.b):
            raise CadError("damaged", "se acaba antes de tiempo")
        v = struct.unpack_from(fmt, self.b, self.p)
        self.p += s
        return v[0]

    def _text(self, n: int) -> str:
        if not 0 <= n <= 4096 or self.p + n > len(self.b):
            raise CadError("damaged", "texto fuera de sitio")
        s = self.b[self.p:self.p + n]
        self.p += n
        return s.decode("latin-1")

    def _flag(self) -> int:
        return self._take(">B")

    def _index(self) -> int:
        r = self._take(">h")
        if r < 0:
            return self._take(">h") * 32767 - r - 1
        return r - 1

    # ------------------------------------------------------------------------------------------------ cabecera
    def header(self) -> tuple[str, str, str]:
        if self.b[:4] != b"PS\0\0":
            raise CadError("unknown", "no es XT binario neutro")
        self.p = 4
        return self._head()

    def _head(self) -> tuple[str, str, str]:
        made = self._text(self._take(">h"))
        schema = self._text(self._take(">i"))
        m = re.fullmatch(r"SCH_(\d+)_(\d+)(?:_(\d+))?", schema)
        if not m:
            raise CadError("damaged", "esquema ilegible")
        self.embedded = m[3] is not None
        if (m[3] or m[2]) not in ("13006", "12006"):        # el 12006 es el de la referencia: el que escriben otros programas
            raise CadError("unknown", f"esquema {schema}")
        if self.embedded:
            self._take(">h")            # cuántos tipos de nodo hay como mucho
        if self._take(">i"):
            raise CadError("unknown", "campos de usuario")
        what = "deltas" if "(deltas)" in made else "partition" if "(partition)" in made else "part"
        return made.rsplit(" ", 1)[-1], schema, what

    # ------------------------------------------------------------------------------------------------- esquema
    def _field(self) -> tuple:
        name = self._text(self._take(">B"))
        cls, n = self._take(">h"), self._index()
        kind = "p" if cls else self._text(self._take(">B"))
        sent = self._flag() if n == 1 else 1
        if kind != "p" and kind not in _WIDTH or not 0 <= n <= 4096:
            raise CadError("damaged", "un campo del esquema")
        return name, kind, (-1 if n == 1 else n), bool(sent)

    def _kind(self, t: int) -> tuple:
        """(nombre, campos, si es de largo variable) de un tipo, con lo que el archivo cambie."""
        if t in self.kinds:
            return self.kinds[t]
        name, base = BASE.get(t, (f"NODE_{t}", None))
        base = base and tuple((*f, True) for f in base)
        fields = base
        if self.embedded:
            n = self._take(">B")
            if base is None:
                name = self._text(self._take(">B")).upper()
                self._text(self._take(">B"))
                fields = tuple(self._field() for _ in range(n))
            elif n != 255:
                fields = self._edits(base, n, name)
        if fields is None:
            raise CadError("unknown", f"nodo de tipo {t}")
        if any(f[2] < 0 for f in fields[:-1]):
            raise CadError("damaged", f"el nodo {name} no cuadra")
        out = self.kinds[t] = (name, tuple(f[:3] for f in fields if f[3]), bool(fields) and fields[-1][2] < 0)
        return out

    def _edits(self, base: tuple, n: int, name: str) -> tuple:
        out, i = [], 0
        while (c := self._text(1)) != "Z":
            if c in "CD":
                if i >= len(base):
                    raise CadError("unknown", f"el nodo {name} trae otra base")
                if c == "C":
                    out.append(base[i])
                i += 1
            elif c in "IA":
                out.append(self._field())
            else:
                raise CadError("damaged", f"esquema de {name}")
            if len(out) > n:
                raise CadError("damaged", f"esquema de {name}")
        if len(out) != n:
            raise CadError("damaged", f"esquema de {name}")
        return tuple(out)

    # --------------------------------------------------------------------------------------------------- nodos
    def _values(self, kind: str, n: int):
        if kind == "p":
            return [self._index() for _ in range(n)]
        if n * _WIDTH[kind] > len(self.b) - self.p:
            raise CadError("damaged", "lista más larga que el archivo")
        if kind == "c":
            s = self.b[self.p:self.p + n].decode("latin-1")
            self.p += n
            return s
        k = _REALS.get(kind, 0)
        v = struct.unpack_from(f">{n * (k or 1)}{_CODE.get(kind, 'd')}", self.b, self.p)
        self.p += n * _WIDTH[kind]
        return [v[i:i + k] for i in range(0, n * k, k)] if k else list(v)

    def read(self) -> File:
        version, schema, what = self.header()
        if what == "deltas":
            raise CadError("unknown", "es un historial de cambios, no una forma")
        nodes: dict[int, Node] = {}
        while True:
            t = self._take(">h")
            if t == 1:
                break
            name, fields, var = self._kind(t)
            size = self._take(">i") if var else 0
            if not 0 <= size <= MAX_VAR:
                raise CadError("damaged", f"largo de {name}")
            i = self._index()
            if i <= 0 or i in nodes:
                raise CadError("damaged", f"número de nodo repetido o nulo en {name}")
            if len(nodes) >= MAX_NODES:
                raise CadError("too_big", "demasiados nodos")
            node = nodes[i] = Node(name, i)
            for f, kind, n in fields:
                if n:
                    node[f] = self._values(kind, size if n < 0 else n)
                else:
                    node[f] = self._values(kind, 1)[0]
        return File(version, schema, what, nodes)


class TextReader(Reader):
    """El mismo flujo escrito como texto: cada número acaba en un espacio; las letras y los sí o no, sin él. «?» = sin valor."""

    def __init__(self, b: bytes):
        # los cambios de línea no cuentan, ni los espacios que se añadan al final de cada una
        super().__init__(b"".join(q.rstrip(b" ") for q in b.replace(b"\r", b"\n").split(b"\n")))
        self.escapes = False

    def _word(self) -> bytes:
        if self.b[self.p:self.p + 1] == b"?":              # va suelto: detrás puede venir otra cosa sin espacio
            self.p += 1 + (self.b[self.p + 1:self.p + 2] == b" ")
            return b"?"
        end = self.b.find(b" ", self.p)
        if end < 0 or end - self.p > 40:
            if len(self.b) - self.p > 40:
                raise CadError("damaged", "un número ilegible")
            end = len(self.b)                              # el último número del archivo puede no llevar espacio
        s, self.p = self.b[self.p:end], end + 1
        if not s:
            raise CadError("damaged", "se acaba antes de tiempo")
        return s

    def _take(self, fmt: str) -> int:
        s = self._word()
        return -32764 if s == b"?" else int(s)

    def _index(self) -> int:
        return self._take("")

    def _flag(self) -> int:
        c = self._text(1)
        if c not in "TF":
            raise CadError("damaged", "un sí o no ilegible")
        return c == "T"

    def _text(self, n: int) -> str:
        if not self.escapes:
            return super()._text(n)
        out = []
        for _ in range(n):
            c = super()._text(1)
            if c == "\\":
                c = {"0": "\0", "n": "\n", "r": "\r"}.get(c := super()._text(1), c)
            out.append(c)
        return "".join(out)

    def header(self) -> tuple[str, str, str]:
        if self.b[:1] != b"T":
            raise CadError("unknown", "no es XT de texto")
        self.p, self.escapes = 1, False
        got = self._head()
        self.escapes = int((re.match(r"\d+", got[0]) or ["0"])[0]) >= 1201000       # desde la 12.1
        return got

    def _real(self) -> float:
        s = self._word()
        return NULL if s == b"?" else float(s)

    def _values(self, kind: str, n: int):
        if kind == "c":
            return "".join(self._text(4096 if n - k > 4096 else n - k) for k in range(0, n, 4096))
        if n > len(self.b) - self.p:
            raise CadError("damaged", "lista más larga que el archivo")
        if kind == "l":
            return [self._flag() for _ in range(n)]
        if kind == "f":
            return [self._real() for _ in range(n)]
        k = _REALS.get(kind, 0)
        if k == 2:
            return [(self._real(), self._real()) for _ in range(n)]
        if k:
            return [self._vector(k) for _ in range(n)]
        return [self._take("") for _ in range(n)]

    def _vector(self, k: int) -> tuple:
        if self.b[self.p:self.p + 1] == b"?":              # si falta uno, faltan todos y se escribe una sola vez
            self._word()
            return (NULL,) * k
        return tuple(self._real() for _ in range(k))


END = b"**END_OF_HEADER"


def _reader(b: bytes) -> Reader:
    """El lector que toca, saltando la cabecera legible de los archivos sueltos."""
    if b[:2] == b"**":
        at = b.find(END, 0, 1 << 20)
        line = b.find(b"\n", at) if at >= 0 else -1
        if line < 0:
            raise CadError("damaged", "la cabecera no acaba")
        b = b[line + 1:]
    if b[:4] == b"PS\0\0":
        return Reader(b)
    if b[:1] == b"T":
        return TextReader(b)
    raise CadError("unknown", "XT escrito para una sola clase de ordenador" if b[:1] == b"B" else "no es XT")


@untrusted
def read(b: bytes) -> File:
    return _reader(b).read()


@untrusted
def what(b: bytes) -> str:
    """Qué trae un flujo («part», «partition» o «deltas»), sin leerlo entero."""
    return _reader(b).header()[2]
