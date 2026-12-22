"""CMYK con el perfil de la imprenta en los PDF vectoriales que escribe Qt (sin Qt; común a Graphics, Flow y Vector).

`QPdfWriter` en modo CMYK solo sabe la fórmula (`color_cmyk.simple`): K = 1 − máx(R, G, B). Para usar el perfil
ICC del fabricante sin dependencias nuevas, `apply_profile` reescribe el PDF ya escrito:

- Colores planos de relleno y trazo (`c m y k scn|SCN|k|K` en los contenidos de las páginas y de los Form XObject)
  y extremos de los degradados (funciones tipo 2 con `/C0` `/C1` de 4 valores): se deshace la fórmula de Qt (es
  exacta: R = (1 − C)(1 − K)…) y se convierte el RGB con el perfil (`color_cmyk.color`: LittleCMS desde sRGB,
  intención relativa con compensación de punto negro).
- **Los grises neutros se quedan en solo K** (C = M = Y = 0 en lo de Qt): el negro de un texto sigue siendo
  0 0 0 1 y no se convierte en un negro de cuatro tintas que la imprenta rechazaría. `keep_gray` lo desactiva.
- Fotos (Image XObject DeviceRGB de 8 bits, en JPEG o Flate): se convierten con el perfil a DeviceCMYK (Flate,
  sin pérdida); su máscara de transparencia (`/SMask`) no cambia. Lo que no reconoce (otros espacios, `/Decode`,
  máscaras) no se toca.
- `/OutputIntents` en el catálogo con el perfil incrustado, para que el RIP sepa para qué se convirtió. **No es
  PDF/X** (no hay validador): solo la intención de salida.

Sin perfil no se llama: el PDF queda como siempre. El archivo se reescribe entero (una sola tabla xref, sin
actualizaciones incrementales), con los mismos números de objeto; se escribe aparte, **se comprueba** (`_validate`:
cada objeto donde dice la tabla, los flujos se descomprimen, las mismas páginas) y solo entonces sustituye al de
antes. `safe_apply` es la entrada de los exportadores: si algo no se puede reescribir con seguridad, deja el PDF de
antes (CMYK con la fórmula) y devuelve el aviso; nunca un PDF roto.
"""
from __future__ import annotations

import io
import os
import re
import zlib

import color_cmyk as CC

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
_NUM = rb"(-?\d*\.?\d+(?:[eE][-+]?\d+)?)"
_OP = re.compile(rb"(?<![\w.\-])" + _NUM + rb"\s+" + _NUM + rb"\s+" + _NUM + rb"\s+" + _NUM
                 + rb"\s+(scn|SCN|k|K)(?![\w])")
_FUNC_C = re.compile(rb"/(C0|C1)\s*\[\s*" + _NUM + rb"\s+" + _NUM + rb"\s+" + _NUM + rb"\s+" + _NUM + rb"\s*\]")


# ------------------------------------------------------------------ lectura del PDF
def _xref(data: bytes) -> tuple[dict, dict]:
    import production as PR
    offs, trailer, _ = PR._xref(data)
    return offs, trailer


def _dict_end(data: bytes, i: int) -> int:
    """Índice justo detrás del `>>` que cierra el diccionario que empieza en `i` (`<<`)."""
    depth = 0
    n = len(data)
    while i < n:
        c = data[i:i + 1]
        if c == b"(":   # cadena literal: puede llevar << >> dentro
            lvl, i = 1, i + 1
            while i < n and lvl:
                ch = data[i:i + 1]
                if ch == b"\\":
                    i += 2
                    continue
                lvl += ch == b"("
                lvl -= ch == b")"
                i += 1
            continue
        if data.startswith(b"<<", i):
            depth += 1
            i += 2
            continue
        if data.startswith(b">>", i):
            depth -= 1
            i += 2
            if depth == 0:
                return i
            continue
        i += 1
    raise ValueError("Diccionario sin cerrar")


class _Obj:
    """Un objeto del PDF: `head` = diccionario (o el valor entero si no es un flujo), `raw` = bytes del flujo."""

    def __init__(self, num: int, gen: int, head: bytes, raw: bytes | None):
        self.num, self.gen, self.head, self.raw = num, gen, head, raw


def _length(head: bytes, data: bytes, offs: dict) -> int:
    m = re.search(rb"/Length\s+(\d+)\s+(\d+)\s+R", head)
    if m:
        off = offs[int(m.group(1))]
        mm = _OBJ.match(data, off)
        return int(re.match(rb"\s*(\d+)", data[mm.end():]).group(1))
    return int(re.search(rb"/Length\s+(\d+)", head).group(1))


def _read(data: bytes, num: int, off: int, offs: dict) -> _Obj:
    m = _OBJ.match(data, off)
    if not m or int(m.group(1)) != num:
        raise ValueError(f"El objeto {num} no está en {off}")
    i = m.end()
    while data[i:i + 1].isspace():
        i += 1
    if data.startswith(b"<<", i):
        e = _dict_end(data, i)
        head = data[i:e]
        j = e
        while data[j:j + 1] in (b" ", b"\t", b"\r", b"\n") and not data.startswith(b"stream", j):
            j += 1
        if data.startswith(b"stream", j):
            j += 6
            if data.startswith(b"\r\n", j):
                j += 2
            elif data[j:j + 1] in (b"\n", b"\r"):
                j += 1
            ln = _length(head, data, offs)
            return _Obj(num, int(m.group(2)), head, data[j:j + ln])
        return _Obj(num, int(m.group(2)), head, None)
    e = data.index(b"endobj", i)
    return _Obj(num, int(m.group(2)), data[i:e].rstrip(), None)


def _decoded(o: _Obj) -> bytes | None:
    f = re.search(rb"/Filter\s*(/\w+|\[[^\]]*\])", o.head)
    if not f:
        return o.raw
    if f.group(1).strip() in (b"/FlateDecode", b"[/FlateDecode]", b"[ /FlateDecode ]") \
            and not re.search(rb"/DecodeParms", o.head):
        try:
            return zlib.decompress(o.raw)
        except zlib.error:
            return None
    return None


def _set_stream(o: _Obj, raw: bytes, extra: dict | None = None) -> None:
    """Sustituye el flujo por `raw` comprimido con Flate y deja /Length directo."""
    head = o.head[2:-2]
    head = re.sub(rb"/Length\s+\d+\s+\d+\s+R|/Length\s+\d+", b"", head)
    head = re.sub(rb"/Filter\s*(/\w+|\[[^\]]*\])", b"", head)
    head = re.sub(rb"/DecodeParms\s*<<[^>]*>>", b"", head)
    for k, v in (extra or {}).items():
        head = re.sub(rb"/" + k.encode() + rb"\s*(/\w+|\d+|\[[^\]]*\])", b"", head)
        head += b"\n/" + k.encode() + b" " + v
    comp = zlib.compress(raw, 6)
    o.head = b"<<" + head.rstrip() + b"\n/Filter /FlateDecode\n/Length " + str(len(comp)).encode() + b"\n>>"
    o.raw = comp


# ------------------------------------------------------------------ colores
class _Conv:
    def __init__(self, icc: str, intent: str, bpc: bool, keep_gray: bool):
        self.icc, self.intent, self.bpc, self.keep_gray = icc, intent, bpc, keep_gray
        self.cache: dict = {}
        self.colors = 0
        self.grays = 0

    def cmyk(self, c: float, m: float, y: float, k: float) -> tuple[float, float, float, float]:
        key = (round(c, 5), round(m, 5), round(y, 5), round(k, 5))
        if key in self.cache:
            return self.cache[key]
        if self.keep_gray and max(c, m, y) < 1e-4:
            out = (0.0, 0.0, 0.0, min(1.0, max(0.0, k)))
            self.grays += 1
        else:
            r, g, b = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
            out = CC.color((min(1, max(0, r)), min(1, max(0, g)), min(1, max(0, b))), self.icc, self.intent, self.bpc)
            self.colors += 1
        self.cache[key] = out
        return out


def _fmt(v: tuple) -> bytes:
    return b" ".join(f"{x:.4f}".rstrip("0").rstrip(".").encode() or b"0" for x in v)


def _content(raw: bytes, conv: _Conv) -> bytes:
    def sub(m):
        v = conv.cmyk(*(float(m.group(i)) for i in range(1, 5)))
        return _fmt(v) + b" " + m.group(5)
    return _OP.sub(sub, raw)


def _image(o: _Obj, conv: _Conv) -> bool:
    """Foto RGB de 8 bits → CMYK con el perfil. False si no es una que se sepa convertir."""
    h = o.head
    if not re.search(rb"/ColorSpace\s*/DeviceRGB", h) or not re.search(rb"/BitsPerComponent\s+8\b", h) \
            or re.search(rb"/ImageMask\s+true|/Decode\s*\[", h):
        return False
    w = int(re.search(rb"/Width\s+(\d+)", h).group(1))
    ht = int(re.search(rb"/Height\s+(\d+)", h).group(1))
    from PIL import Image
    if re.search(rb"/Filter\s*/DCTDecode", h):
        try:
            img = Image.open(io.BytesIO(o.raw))
            img.load()
            img = img.convert("RGB")
        except Exception:  # noqa: BLE001 — un JPEG que PIL no lee se queda como está
            return False
    else:
        raw = _decoded(o)
        if raw is None or len(raw) < w * ht * 3:
            return False
        img = Image.frombytes("RGB", (w, ht), raw[:w * ht * 3])
    if img.size != (w, ht):
        return False
    cm = CC.to_cmyk_image(img, conv.icc, conv.intent, conv.bpc)
    _set_stream(o, cm.tobytes(), {"ColorSpace": b"/DeviceCMYK"})
    return True


# ------------------------------------------------------------------ entrada
def apply_profile(path: str, icc: str, intent: str = "relative", bpc: bool = True, keep_gray: bool = True,
                  output_intent: bool = True) -> dict:
    """Convierte con el perfil CMYK `icc` un PDF escrito por Qt en modo CMYK (ver el docstring del módulo).
    → {colors, grays, functions, images, images_skipped, output_intent}. Lanza ValueError si el perfil no es CMYK
    o el PDF no se puede leer; en ese caso el archivo no cambia."""
    if not CC.is_cmyk_profile(icc):
        raise ValueError(f"El perfil ICC no es CMYK: {os.path.basename(icc or '')}")
    with open(path, "rb") as f:
        data = f.read()
    offs, trailer = _xref(data)
    objs = {n: _read(data, n, off, offs) for n, off in offs.items()}
    conv = _Conv(icc, intent, bpc, keep_gray)
    rep = {"colors": 0, "grays": 0, "functions": 0, "images": 0, "images_skipped": 0, "output_intent": False}
    page_contents = set()
    for o in objs.values():
        if re.search(rb"/Type\s*/Page\b", o.head) and o.raw is None:
            cm = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", o.head)
            if cm:
                page_contents.update(int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", cm.group(1)))
    for o in objs.values():
        if o.raw is None:
            if re.search(rb"/FunctionType\s+2\b", o.head) and re.search(rb"/C0", o.head):
                def fsub(m):
                    v = conv.cmyk(*(float(m.group(i)) for i in range(2, 6)))
                    return b"/" + m.group(1) + b" [" + _fmt(v) + b"]"
                new = _FUNC_C.sub(fsub, o.head)
                if new != o.head:
                    o.head = new
                    rep["functions"] += 1
            continue
        if re.search(rb"/Subtype\s*/Image\b", o.head):
            if re.search(rb"/ColorSpace\s*/DeviceRGB", o.head):
                if _image(o, conv):
                    rep["images"] += 1
                else:
                    rep["images_skipped"] += 1
            continue
        if o.num in page_contents or re.search(rb"/Subtype\s*/Form\b", o.head):
            raw = _decoded(o)
            if raw is None:
                continue
            new = _content(raw, conv)
            if new != raw:
                _set_stream(o, new)
    rep["colors"], rep["grays"] = conv.colors, conv.grays
    size = max(int(trailer.get("Size", b"0").split()[0]), max(objs) + 1)
    if output_intent and "Root" in trailer:
        root = int(trailer["Root"].split()[0])
        cat = objs[root]
        prof = CC.icc_bytes(icc)
        comp = zlib.compress(prof, 6)
        icc_num, oi_num = size, size + 1
        size += 2
        objs[icc_num] = _Obj(icc_num, 0, b"<<\n/N 4\n/Filter /FlateDecode\n/Length " + str(len(comp)).encode()
                             + b"\n>>", comp)
        name = _pdf_text(CC.icc_info(icc).get("name") or os.path.basename(icc))
        objs[oi_num] = _Obj(oi_num, 0, b"<<\n/Type /OutputIntent\n/S /GTS_PDFX\n/OutputConditionIdentifier "
                            + name + b"\n/Info " + name + b"\n/DestOutputProfile " + f"{icc_num} 0 R".encode()
                            + b"\n>>", None)
        head = re.sub(rb"/OutputIntents\s*\[[^\]]*\]", b"", cat.head[2:-2])
        cat.head = b"<<" + head.rstrip() + b"\n/OutputIntents [" + f"{oi_num} 0 R".encode() + b"]\n>>"
        rep["output_intent"] = True
    tmp = path + ".cmyk"
    try:
        _write(tmp, data[:data.index(b"\n") + 1], objs, trailer, size)
        _validate(tmp, len([o for o in objs.values() if re.search(rb"/Type\s*/Page\b", o.head) and o.raw is None]))
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)
    return rep


def _validate(path: str, pages: int) -> None:
    """El PDF reescrito se lee entero: tabla xref, cada objeto, cada flujo Flate y el número de páginas."""
    import production as PR
    ins = PR.inspect_pdf(path)
    if not ins["ok"]:
        raise ValueError("; ".join(ins["errors"]))
    if ins["pages"] != pages:
        raise ValueError(f"{ins['pages']} páginas en lugar de {pages}")
    with open(path, "rb") as f:
        data = f.read()
    offs, _ = _xref(data)
    for n, off in offs.items():
        o = _read(data, n, off, offs)
        if o.raw is not None and re.search(rb"/Filter\s*/FlateDecode", o.head):
            zlib.decompress(o.raw)


# ------------------------------------------------------------------ degradados con opacidad (fallo de Qt)
# Qt escribe la opacidad de un degradado como máscara suave `/SMask << /S /Alpha /G form >>` cuyo grupo solo pinta un
# sombreado gris con la opacidad de cada parada. Con /S /Alpha la máscara toma la cobertura del grupo (siempre 1):
# el degradado sale con una sola opacidad en cualquier lector. Lo que corresponde es /S /Luminosity (el gris del
# sombreado es la opacidad) con el grupo en DeviceGray. Pasa igual en RGB y en CMYK.

_SH_ONLY = re.compile(rb"^\s*(?:q\s+)?/(\w+)\s+sh\s*(?:Q\s*)?$")


def fix_gradient_alpha(path: str) -> int:
    """Corrige en `path` las máscaras de los degradados con opacidad que escribe Qt (ver arriba). Devuelve cuántas;
    nunca lanza: si algo no cuadra, el PDF queda como estaba."""
    try:
        return _fix_gradient_alpha(path)
    except Exception:   # noqa: BLE001
        try:
            os.remove(path + ".alpha")
        except OSError:
            pass
        return 0


def _fix_gradient_alpha(path: str) -> int:
    """Corrige en `path` (actualización incremental) las máscaras de degradados con opacidad que escribe Qt.
    Devuelve cuántas. Solo toca un ExtGState con /S /Alpha cuyo grupo pinta únicamente un sombreado DeviceGray; si
    algo no cuadra, el archivo queda como estaba."""
    import production as PR
    with open(path, "rb") as f:
        data = f.read()
    offs, trailer, start = PR._xref(data)
    objs = {}

    def get(n):
        if n not in objs:
            objs[n] = _read(data, n, offs[n], offs)
        return objs[n]
    new: dict[int, bytes] = {}
    for n in sorted(offs):
        try:
            o = get(n)
        except (ValueError, KeyError):
            continue
        if o.raw is not None or b"/SMask" not in o.head:
            continue
        m = re.search(rb"/S\s*/Alpha\s*/G\s+(\d+)\s+0\s+R", o.head)
        if not m:
            continue
        g = int(m.group(1))
        try:
            form = get(g)
            body = _decoded(form)
        except (ValueError, KeyError, zlib.error):
            continue
        sm = _SH_ONLY.match(body or b"")
        rs = re.search(rb"/" + (sm.group(1) if sm else b"-") + rb"\s+(\d+)\s+0\s+R", form.head)
        if not sm or not rs:
            continue
        try:
            sh = get(int(rs.group(1)))
        except (ValueError, KeyError):
            continue
        if not re.search(rb"/ColorSpace\s*/DeviceGray", sh.head):
            continue
        new[n] = o.head[:m.start()] + b"/S /Luminosity /BC [0] /G " + m.group(1) + b" 0 R" + o.head[m.end():]
        head = form.head
        if g not in new:
            if re.search(rb"/Group\s*<<", head):
                head = re.sub(rb"/Group\s*<<\s*/S\s*/Transparency", b"/Group << /S /Transparency /CS /DeviceGray",
                              head, count=1)
            else:
                head = head[:-2] + b" /Group << /S /Transparency /CS /DeviceGray >> >>"
            new[g] = head + b"\nstream\n" + form.raw + b"\nendstream"
    if not new:
        return 0
    out = io.BytesIO()
    out.write(data if data.endswith(b"\n") else data + b"\n")
    pos = {}
    for n in sorted(new):
        pos[n] = out.tell()
        out.write(f"{n} 0 obj\n".encode() + new[n] + b"\nendobj\n")
    xpos = out.tell()
    out.write(b"xref\n")
    for n in sorted(pos):
        out.write(f"{n} 1\n{pos[n]:010d} 00000 n \n".encode())
    size = max(int(trailer.get("Size", b"0").split()[0]), max(offs) + 1)
    tr = [f"/Size {size}", f"/Prev {start}"]
    for k in ("Root", "Info", "ID"):
        if k in trailer:
            tr.append(f"/{k} {trailer[k].decode()}")
    out.write(("trailer\n<< " + " ".join(tr) + f" >>\nstartxref\n{xpos}\n%%EOF\n").encode())
    tmp = path + ".alpha"
    with open(tmp, "wb") as f:
        f.write(out.getvalue())
    try:
        if not PR.inspect_pdf(tmp)["ok"]:
            raise ValueError("estructura")
    except Exception:   # noqa: BLE001 — si no cuadra, el PDF de antes sigue entero
        os.remove(tmp)
        return 0
    os.replace(tmp, path)
    return sum(1 for body in new.values() if b"/S /Luminosity" in body)


def safe_apply(path: str, icc: str) -> str:
    """`apply_profile` sin riesgo: "" si se convirtió; si no, el PDF queda como estaba (CMYK con la fórmula de Qt)
    y devuelve el aviso para quien exporta."""
    try:
        apply_profile(path, icc)
        return ""
    except Exception as e:  # noqa: BLE001 — cualquier cosa: el PDF de antes sigue ahí, entero
        return (f"El PDF va en CMYK con la conversión simple: no se pudo aplicar el perfil "
                f"«{os.path.basename(icc)}» ({e}).")


def _pdf_text(s: str) -> bytes:
    s = "".join(ch for ch in s if 32 <= ord(ch) < 127 and ch not in "()\\") or "CMYK"
    return f"({s})".encode("ascii")


def _write(path: str, header: bytes, objs: dict, trailer: dict, size: int) -> None:
    """Escribe el PDF entero en `path` (quien llama lo comprueba y lo pone en su sitio)."""
    out = io.BytesIO()
    out.write(header if header.startswith(b"%PDF") else b"%PDF-1.4\n")
    out.write(b"%\xe2\xe3\xcf\xd3\n")
    offs = {}
    for n in sorted(objs):
        o = objs[n]
        offs[n] = out.tell()
        out.write(f"{n} {o.gen} obj\n".encode() + o.head)
        if o.raw is not None:
            out.write(b"\nstream\n" + o.raw + b"\nendstream")
        out.write(b"\nendobj\n")
    xpos = out.tell()
    out.write(f"xref\n0 {size}\n".encode())
    out.write(b"0000000000 65535 f \n")
    for n in range(1, size):
        if n in offs:
            out.write(f"{offs[n]:010d} {objs[n].gen:05d} n \n".encode())
        else:
            out.write(b"0000000000 65535 f \n")
    tr = [f"/Size {size}"]
    for k in ("Root", "Info", "ID"):
        if k in trailer:
            tr.append(f"/{k} {trailer[k].decode('latin-1')}")
    out.write(("trailer\n<< " + " ".join(tr) + f" >>\nstartxref\n{xpos}\n%%EOF\n").encode("latin-1"))
    with open(path, "wb") as f:
        f.write(out.getvalue())


def cmyk_ops(path: str) -> list[tuple[float, float, float, float]]:
    """Los colores CMYK de relleno y trazo de las páginas (para pruebas y para el informe)."""
    with open(path, "rb") as f:
        data = f.read()
    offs, _ = _xref(data)
    out = []
    for n, off in offs.items():
        try:
            o = _read(data, n, off, offs)
        except (ValueError, KeyError):
            continue
        if o.raw is None or re.search(rb"/Subtype\s*/Image|/Length1|/FontFile", o.head):
            continue
        raw = _decoded(o)
        if raw:
            out += [tuple(float(m.group(i)) for i in range(1, 5)) for m in _OP.finditer(raw)]
    return out
