"""Sacar fotos acabadas y enseñárselas a alguien: lo común de PORTRAIT, CELEBRATION y NIGHTLIFE (sin Qt).

- **El acabado** de una foto: `finished` (Edits > Studio > la entrega de Events > el revelado de partida) y `render`.
  Una fila = {path, name, stem, session}.
- **Las medidas**: `fit` recorta y reduce según un perfil {box, ratio, long_px, head, turn, credit}; `write_files` escribe
  una entrega entera (nunca pisa lo que no hizo ella o alguien cambió, y una foto rota no para las demás).
- **Lo compartido**: `links`, `answers`, `decide`, `confirm_chosen` y `hearts`, sobre los enlaces y la bandeja de
  COLLABORATION. Mirar no crea nada.

Los originales no se tocan. Quién puede salir y con qué permiso lo decide cada espacio antes de llamar aquí."""
from __future__ import annotations

import os
import re
import shutil

import temporales
import ratings as RT
from workspaces import photo_sessions as PS
from textos import claro

HOW = {"edits": "con el retoque de Edits", "studio": "con el revelado de Studio", "events": "con la edición de Events",
       "base": "con el revelado de partida"}
BASE_NOTE = ("{n} sin editar todavía: salen con el revelado de partida. Expórtalas en Events o revélalas en Studio "
             "antes de enviarlas.")


class NotAllowed(ValueError):
    """No sale, y por qué (`reasons`)."""

    def __init__(self, reasons):
        self.reasons = [reasons] if isinstance(reasons, str) else list(reasons)
        super().__init__(" ".join(self.reasons))


# ------------------------------------------------------------------ el acabado de cada foto
def _mtime(p: str) -> float:
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def _developed(settings: dict | None) -> bool:
    """¿Hay revelado de Studio de verdad, o el archivo solo guarda la valoración?"""
    import studio_engine as SE
    skip = {*RT.MARK_KEYS, "ws"}
    return any(k in SE.DEFAULTS and k not in skip and v != SE.DEFAULTS[k] for k, v in (settings or {}).items())


def finished(row: dict) -> tuple[str, str]:
    """(cómo, archivo) del mejor acabado: Edits > Studio > la entrega de Events > el revelado de partida. La entrega de
    Events vale por las de arriba si ya las lleva dentro (`_events_override`) y es más nueva."""
    import edits_engine as EE
    import engine as E
    import studio_engine as SE
    path = row["path"]
    folder = os.path.dirname(path)
    ent = E.delivery_path(PS.out_dir(row["session"]), row.get("stem") or os.path.splitext(row["name"])[0], "max", False,
                          ["max"])
    t = _mtime(ent)
    doc = EE.load(folder, path)
    if EE.has_edits(doc):
        if t and doc.get("_events_override") and t >= max(_mtime(EE.doc_path(folder, path)),
                                                          _mtime(SE.settings_file(folder, path))):
            return "events", ent
        return "edits", path
    st = SE.load(folder, path)
    if _developed(st):
        if t and st.get("_events_override") and t >= _mtime(SE.settings_file(folder, path)):
            return "events", ent
        return "studio", path
    return ("events", ent) if t else ("base", path)


def signature(row: dict) -> str:
    """Huella del acabado de una foto: cambia si se edita o si cambia el archivo. Las estrellas y el ♥ no son una edición."""
    import edits_engine as EE
    how, src = finished(row)
    try:
        st = os.stat(src)
        out = f"{how}:{st.st_size}-{st.st_mtime_ns}"
    except OSError:
        return f"{how}:falta"
    if how in ("edits", "studio"):
        out += _hash(RT.settings_path(row["path"]), RT.MARK_KEYS)
        out += _hash(EE.doc_path(os.path.dirname(row["path"]), row["path"]))
    return out


def _hash(path: str, drop=()) -> str:
    import hashlib
    import json
    try:
        with open(path, encoding="utf-8") as f:
            d = {k: v for k, v in json.load(f).items() if k not in drop}
    except (OSError, ValueError, AttributeError):
        return ""
    return "-" + hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()[:12]


def render(row: dict, dest: str, long_side: int | None = None, quality: int = 95) -> str:
    """La foto acabada en `dest` (JPG). Devuelve cómo (`HOW`)."""
    import cv2
    import edits_engine as EE
    import engine as E
    import studio_engine as SE
    how, src = finished(row)
    path = row["path"]
    folder = os.path.dirname(path)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if how == "edits":
        img, alpha = EE.render_final(folder, path, EE.load(folder, path), long_side)
        if alpha is not None:                                      # un JPG no lleva transparencia: sobre blanco
            img = img[..., :3] * alpha[..., None] + (1 - alpha[..., None])
        E._save(img.clip(0, 1), dest, quality)
    elif how in ("studio", "base"):
        SE.export(path, SE.load(folder, path) or dict(SE.DEFAULTS), dest, quality=quality, long_side=long_side)
    else:
        a = _read(src)
        if long_side and max(a.shape[:2]) > long_side:
            f = long_side / max(a.shape[:2])
            _write(cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), dest, quality)
        else:
            shutil.copyfile(src, dest)
    return how


def _read(path: str):
    """RGB uint8 ya girado según su orientación."""
    import numpy as np
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        return np.array(ImageOps.exif_transpose(im).convert("RGB"))


def _write(rgb, dest: str, quality: int) -> None:
    """JPG sRGB sin metadatos (ni la cámara ni el sitio de la foto)."""
    import engine as E
    E._save(rgb.astype("float32") / 255.0, dest, quality)


# ------------------------------------------------------------------ recortar para un perfil
def crop_box(w: int, h: int, ratio: tuple[int, int] | None, face=None, head: float = 0.0) -> tuple[int, int, int, int]:
    """Recorte (x0, y0, x1, y1) de la proporción pedida. Con `face` = (x, y, ancho, alto) queda dentro y a la altura de
    los ojos (tercio alto); con `head`, la cara ocupa esa parte del alto. Nunca se sale de la foto."""
    if not ratio:
        return 0, 0, w, h
    r = ratio[0] / ratio[1]
    ch = min(h, w / r)                                               # el mayor que cabe
    if face is not None and head:
        ch = min(ch, max(face[3] / head, face[3] * 1.2, face[2] * 1.2 / r))
    cw = ch * r
    if face is not None:
        cx, cy = face[0] + face[2] / 2, face[1] + face[3] / 2
        x0, y0 = cx - cw / 2, cy - ch * 0.42
    else:
        x0, y0 = (w - cw) / 2, (h - ch) * 0.35                        # sin cara: centrado y algo alto
    x0, y0 = min(max(0.0, x0), w - cw), min(max(0.0, y0), h - ch)
    return int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch))


def find_face(rgb) -> tuple | None:
    """La caja que encierra las caras (YuNet, detección local; no reconoce a nadie). None si no hay."""
    import engine as E
    try:
        f = E.faces_raw_shared(rgb)
    except Exception:  # noqa: BLE001 - sin detector: recorte centrado
        return None
    if f is None or not len(f):
        return None
    big = [x for x in f if x[2] >= 0.45 * max(y[2] for y in f)]      # las pequeñas del fondo no cuentan
    x0, y0 = min(x[0] for x in big), min(x[1] for x in big)
    x1, y1 = max(x[0] + x[2] for x in big), max(x[1] + x[3] for x in big)
    return float(x0), float(y0), float(x1 - x0), float(y1 - y0)


def fit(rgb, spec: dict, face=None):
    """La foto con la medida del perfil: (imagen, aviso). Nunca se amplía."""
    import cv2
    h, w = rgb.shape[:2]
    box = spec.get("box")
    if box and spec.get("turn") and w > h:
        box = [max(box), min(box)]
    x0, y0, x1, y1 = crop_box(w, h, tuple(box) if box and spec.get("ratio") else None, face, spec.get("head", 0.0))
    out = rgb[y0:y1, x0:x1]
    ch, cw = out.shape[:2]
    lim = max(box) if box else spec.get("long_px") or 0
    note = ""
    if lim and max(ch, cw) > lim:
        size = tuple(box) if box and spec.get("ratio") else (round(cw * lim / max(ch, cw)), round(ch * lim / max(ch, cw)))
        out = cv2.resize(out, size, interpolation=cv2.INTER_AREA)
    elif box and max(ch, cw) < lim * 0.98:
        note = f"sale a {cw} × {ch} px: la foto no da para los {box[0]} × {box[1]} px del perfil"
    return out, note


# ------------------------------------------------------------------ escribir
def _clean_name(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", s).strip(" .")[:80]


def same_file(f: dict) -> bool:
    """El archivo sigue siendo el que se generó (nadie lo cambió ni puso otro en su sitio)."""
    try:
        st = os.stat(f["path"])
    except OSError:
        return False
    return st.st_size == f.get("size") and abs(st.st_mtime - (f.get("mtime") or 0)) < 2


def _equal(a: str, b: str) -> bool:
    """El mismo JPG, sin contar la fecha del perfil de color (cambia cada vez que se abre el programa)."""
    def data(p: str) -> bytes:
        with open(p, "rb") as f:
            d = bytearray(f.read())
        i = d.find(b"ICC_PROFILE\0", 0, 65536)
        if i >= 0:
            for x, y in ((24, 36), (84, 100)):                      # fecha y huella, tras los 14 bytes de la marca
                d[i + 14 + x:i + 14 + y] = bytes(y - x)
        return bytes(d)
    try:
        return os.path.getsize(a) == os.path.getsize(b) and data(a) == data(b)
    except OSError:
        return False


def _free(path: str, known: dict, source: str, taken: set, ready: str = "") -> str:
    """Una ruta donde escribir sin pisar nada: la misma si la hizo esta entrega para la misma foto y sigue intacta. `ready` =
    lo que se va a poner, ya hecho: si ahí hay justo eso (una entrega que se cortó antes de apuntarse), también vale."""
    base, ext = os.path.splitext(path)
    n = 1
    while True:
        p = path if n == 1 else f"{base}-{n}{ext}"
        k = os.path.normcase(p)
        old = known.get(k)
        if k not in taken and (not os.path.exists(p) or old and old.get("source") == source and same_file(old)):
            return p
        if k not in taken and not old and ready and _equal(ready, p):
            return p
        n += 1


def write_files(rows: list[dict], specs: dict, dest, known: dict, faces=None, progress=None, cancel=lambda: False) -> dict:
    """Escribe cada foto en cada medida. `specs` = {id: perfil}; `dest(fila, posición, id)` = la ruta que se quiere (si
    está ocupada por algo que no hizo esta entrega, va al lado); `known` = {ruta normalizada: ficha} de lo ya hecho;
    `faces` localiza caras para encuadrar (None = no se miran). {files, notes, errors, cancelled}."""
    import free_export as FE
    res = {"files": [], "notes": [], "errors": [], "cancelled": False}
    taken, base, total = set(), 0, len(rows) * len(specs)
    if rows and specs:
        import disco
        each = sum(min(disco._size(r["path"]) or 12e6, 12e6) for r in rows)
        disco.require(os.path.dirname(dest(rows[0], 0, next(iter(specs)))), each * len(specs), "la entrega")
    tmp = temporales.carpeta("pf_fotos_")
    try:
        for i, r in enumerate(rows):
            if cancel():
                res["cancelled"] = True
                break
            try:
                full = os.path.join(tmp, "foto.jpg")
                how = render(r, full, quality=97)
                base += how == "base"
                rgb = face = None
                for j, (pid, spec) in enumerate(specs.items()):
                    if rgb is None:
                        rgb = _read(full)
                        face = faces(rgb) if faces and any(x.get("ratio") for x in specs.values()) else None
                    img, note = fit(rgb, spec, face)
                    part = os.path.join(tmp, "lista.jpg")
                    _write(img, part, 95)
                    FE.finish("studio", [part])                 # versión gratuita, como lo demás que se exporta
                    if spec.get("credit"):
                        put_credit(part, **spec["credit"](r))
                    path = _free(dest(r, i, pid), known, r["path"], taken, part)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    shutil.copyfile(part, path + ".part")       # entera o nada: un corte no deja media foto
                    os.replace(path + ".part", path)
                    if note:
                        res["notes"].append(f"{os.path.basename(path)}: {note}.")
                    st = os.stat(path)
                    taken.add(os.path.normcase(path))
                    res["files"].append({"path": path, "source": r["path"], "profile": pid, "size": st.st_size,
                                         "mtime": st.st_mtime, "how": how})
                    if progress:
                        progress(i * len(specs) + j + 1, total)
            except Exception as e:  # noqa: BLE001 - una foto rota no tumba la entrega
                res["errors"].append((r["name"], claro(e)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if base:
        res["notes"].insert(0, BASE_NOTE.format(n=base))
    return res


def put_credit(path: str, author: str, credit: str = "", caption: str = "") -> None:
    """Escribe el crédito dentro del JPG (EXIF y XMP, lo que leen las redacciones) sin volver a comprimirlo."""
    from xml.sax.saxutils import escape

    from PIL import Image
    ex = Image.Exif()
    ex[0x013B], ex[0x8298] = author, f"© {author}"
    if caption:
        ex[0x010E] = caption
    exif = ex.tobytes()
    exif = exif if exif.startswith(b"Exif") else b"Exif\0\0" + exif
    a, c, t = escape(author), escape(credit or author), escape(caption)
    xmp = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
           'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
           'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" '
           f'photoshop:Credit="{c.replace(chr(34), "&quot;")}"><dc:creator><rdf:Seq><rdf:li>{a}</rdf:li></rdf:Seq>'
           f'</dc:creator><dc:rights><rdf:Alt><rdf:li xml:lang="x-default">© {a}</rdf:li></rdf:Alt></dc:rights>'
           f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{t}</rdf:li></rdf:Alt></dc:description>'
           '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>').encode("utf-8")
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"\xff\xd8":
        raise ValueError("No es un JPG.")
    at = 2
    if data[2:4] == b"\xff\xe0":                                   # tras la cabecera JFIF
        at = 4 + int.from_bytes(data[4:6], "big")
    seg = b"".join(b"\xff\xe1" + (len(x) + 2).to_bytes(2, "big") + x
                   for x in (exif, b"http://ns.adobe.com/xap/1.0/\0" + xmp))
    with open(path + ".part", "wb") as f:
        f.write(data[:at] + seg + data[at:])
    os.replace(path + ".part", path)


# ------------------------------------------------------------------ lo compartido y lo que contestan
def _db(cfg: str) -> bool:
    return os.path.isfile(os.path.join(cfg, "colaboracion", "colab.db"))


def links(cfg: str, module: str, refs) -> list[dict]:
    """Los enlaces de esas referencias con su estado (`status`)."""
    from collab.transport import drive as LD
    if not _db(cfg):
        return []
    ln = LD.Links.for_cfg(cfg)
    try:
        recs = [ln.find(module, ref) for ref in refs]
    finally:
        ln.close()
    return [dict(r, status=LD.status(r)) for r in recs if r]


def answers(cfg: str, module: str, link_ids, states=None) -> list[dict]:
    """Lo que han escrito en esos enlaces (por defecto, lo que está por decidir)."""
    from collab import inbox as IB
    ids = set(link_ids)
    if not ids:
        return []
    box = IB.Inbox.for_cfg(cfg)
    try:
        return [it for it in box.items(states or IB.OPEN, origin=module) if it["link_id"] in ids]
    finally:
        box.close()


def decide(cfg: str, iid: str, action: str | None = None):
    """«select» = elegida (♥ en la foto original), «retouch» = pide un cambio, «dismiss» = no cuenta; None = lo que
    propone la bandeja."""
    from collab import inbox as IB
    box = IB.Inbox.for_cfg(cfg)
    try:
        return box.dismiss(iid) if action == "dismiss" else box.confirm(iid, action)
    finally:
        box.close()


def confirm_chosen(cfg: str, found: list[dict]) -> int:
    """Confirma las que el texto dice claramente que eligen; lo dudoso se queda por decidir."""
    from collab import inbox as IB
    todo = [it["id"] for it in found if it["suggestion"] == IB.SELECT and it["path"]]
    for iid in todo:
        decide(cfg, iid)
    return len(todo)


def hearts(rows: list[dict]) -> set:
    """Claves de las fotos que el cliente ha elegido (ya confirmadas)."""
    return {r["key"] for r in rows if RT.read(r["path"])["client"]}


def moved(cfg: str, old: str, new: str) -> int:
    """Una carpeta de fotos está ahora en `new`: lo apuntado de lo compartido y de las respuestas (por ruta) la sigue. Si no,
    una foto que hay que quitar no se encontraría en los enlaces y una elección se escribiría en la carpeta de antes."""
    if not _db(cfg):
        return 0
    from collab.transport import drive as LD
    pre, n = os.path.normcase(os.path.abspath(old)) + os.sep, 0
    ln = LD.Links.for_cfg(cfg)
    try:
        have = {r["name"] for r in ln.st.q("select name from sqlite_master where type = 'table'")}
        with ln.st.tx() as db:
            for table, col in (("drive_file", "path"), ("inbox_item", "path"), ("inbox_item", "shown"),
                               ("selection_item", "path"), ("task", "path"), ("task", "shown")):
                if table not in have:
                    continue
                for (rid, p) in [tuple(r) for r in db.execute(f"select rowid, {col} from {table} where {col} <> ''")]:
                    low = os.path.normcase(p)
                    if low.startswith(pre):
                        to = os.path.join(os.path.abspath(new), p[len(pre):])
                        n += db.execute(f"update or ignore {table} set {col} = ? where rowid = ?",
                                        (os.path.normcase(to) if p == low else to, rid)).rowcount
    finally:
        ln.close()
    return n


def close(cfg: str, drive, rec: dict, why: str) -> None:
    """Quita el acceso (enlace o cada persona). Aquí no se borra nada."""
    from collab.transport import drive as LD
    ln = LD.Links.for_cfg(cfg)
    try:
        ln.take_down(rec, drive, why)
    finally:
        ln.close()
