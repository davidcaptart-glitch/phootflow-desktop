"""Adjuntos en la ventana del encargo (D-254), sin Qt: entre el lector (`ai_attachments`) y las fichas (`ai_order.File`).

`entry(ruta, cfg)` → lo que lee el lector: un archivo que está en LIBRARY entra por ella, para que valga lo que allí es
privado. `read(entrada, cfg, uso, n)` lee uno (en un hilo). `propose(texto, adjunto)` propone para qué es: «design» solo si
el texto lo dice; si no está claro, «reference». `with_use` cambia el uso (lo marcado «Solo referencia» en Referencias no
cambia) y rehace lo que saldría con su huella. `file_of`/`files_of` = las fichas; el motor puede decir que algo no sale."""
from __future__ import annotations

import copy
import os
import re

import ai_attachments as AT
import ai_order as O

NO_PHOTOS = "Se queda en tu equipo: has elegido «Sin fotos»."
_FIXED = "Está marcada «Solo referencia»"
_ICON = {"image": "image", "text": "text", "table": "archive", "document": "layers", "pdf": "archive", "folder": "folder"}

_REF = re.compile(r"\b(?:de|como|para) (?:referencia|ejemplo|inspiraci[oó]n)\b|\binspir|\bparecid[oa]s? a\b|\bal estilo\b|"
                  r"\bestilo (?:de|como)\b|\bcomo (?:est[ea]|el|la) (?:de la )?(?:foto|imagen|cartel)\b", re.I)
_IMG = r"(?:foto|fotos|imagen|im[aá]genes|logo|logotipo|dibujo|ilustraci[oó]n)"
_USE_IMG = re.compile(rf"\b(?:con|usa|usar|usando|pon|poner|poniendo|mete|incluye|lleva)\b[^.\n]{{0,24}}\b{_IMG}\b|"
                      rf"\b{_IMG}\b[^.\n]{{0,16}}\bde fondo\b", re.I)
_USE_TEXT = re.compile(r"\b(?:con|usa|pon|mete|incluye)\b[^.\n]{0,24}\b(?:texto|textos|datos|lista|nombres|tabla|programa|"
                       r"men[uú]|precios|documento)\b", re.I)


def entry(path: str, cfg_dir: str) -> str:
    """La entrada del lector para una ruta: `library:<id>` si LIBRARY la conoce; si no, la ruta."""
    try:
        from library import catalog as C
        if cfg_dir and os.path.exists(C.default_path(cfg_dir)):
            cat = C.Catalog.for_cfg(cfg_dir, with_adapters=False)
            try:
                aid = C.asset_id(os.path.abspath(path))
                if cat.asset(aid):
                    return "library:" + aid
            finally:
                cat.close()
    except Exception:       # sin LIBRARY se lee el archivo tal cual
        import traceback
        traceback.print_exc()
    return path


def read(item, cfg_dir: str = "", use: str | None = None, n: int = 1) -> AT.Attachment:
    if isinstance(item, str) and not re.match(r"^(library:|ref:|https?://)", item):
        if os.path.isdir(item):
            return AT.Attachment(f"adj{n}", "folder", os.path.basename(os.path.normpath(item)), "Carpeta", ok=False,
                                 why="Una carpeta no se añade entera: elige dentro las fotos o los archivos.",
                                 source="file", local_path=os.path.abspath(item))
        path, item = item, entry(item, cfg_dir)
        a = AT.read(item, cfg_dir or None, n=n)
        if _is_reference(path, cfg_dir):
            a.use_why = _FIXED + " en Referencias: sirve de estilo o información, nunca va dentro."
        return with_use(a, use) if use else a
    return AT.read(item, cfg_dir or None, use=use, n=n)


def _is_reference(path: str, cfg_dir: str) -> bool:
    try:
        from references import model as RM
        return bool(cfg_dir) and RM.is_ref_only(path, cfg_dir)
    except Exception:
        import traceback
        traceback.print_exc()
        return False


def without_photos(atts) -> list:
    """Con «Sin fotos»: las que saldrían se quedan (sirven en el equipo, pero no llevan copia para mandar)."""
    out = []
    for a in atts:
        if a.kind == "image" and a.can_send:
            a = copy.copy(a)
            a.can_send, a.payload, a.sig, a.why = False, None, "", NO_PHOTOS
        out.append(a)
    return out


def fixed(a) -> bool:
    return a.use_why.startswith(_FIXED)


def usable(a) -> bool:
    """¿Se puede poner dentro del diseño?"""
    return a.ok and a.kind in ("image", "text", "table", "document")


def propose(text: str, a, nth: int = 0) -> str:
    """`nth` = qué imagen es de las añadidas: «esta foto» habla de una, la primera; «estas fotos», de todas."""
    if fixed(a) or not usable(a) or _REF.search(text or ""):
        return AT.REFERENCE
    m = (_USE_IMG if a.kind == "image" else _USE_TEXT).search(text or "")
    if m and nth and a.kind == "image" and not re.search(r"\b(?:fotos|im[aá]genes)\b", m.group(0), re.I):
        return AT.REFERENCE
    return AT.DESIGN if m else AT.REFERENCE


def with_use(a, use: str):
    """Otro adjunto igual con ese uso; el mismo si no se puede cambiar."""
    if use not in AT.USES or use == a.use or fixed(a) or (use == AT.DESIGN and not usable(a)):
        return a
    b = copy.copy(a)
    b.use = use
    b.use_why = "Lo has pedido para usarlo en el diseño." if use == AT.DESIGN else \
        "Lo has marcado como referencia: sirve de estilo o información, no va dentro."
    if b.payload is not None:
        b.payload = dict(b.payload, use=use)
        b.sig = AT.payload_sig(b.payload)
    return b


def file_of(a, can_send: bool | None = None, why: str = "", removed: bool = False) -> O.File:
    """La ficha de un adjunto. `can_send`/`why`: lo que diga el motor si no es lo del lector (nunca al revés: lo que el
    lector no deja salir, no sale)."""
    send = a.can_send and can_send is not False
    warn = () if a.kind == "pdf" else tuple(a.warnings)     # su aviso es para quien programa; `why` ya lo dice
    if not a.ok and a.kind != "folder" and a.warnings:
        why = why or a.warnings[0]
        warn = tuple(a.warnings[1:])
    return O.File(a.id, a.title, a.kind, a.summary, a.use, fixed(a) or not usable(a), send, why or a.why, warn, a.ok,
                  a.thumb, removed)


def files_of(atts, photos: bool = True, gone=()) -> tuple:
    return tuple(file_of(a, removed=a.id in gone) if photos or a.kind != "image" or not a.can_send else
                 file_of(a, False, NO_PHOTOS, a.id in gone) for a in atts)


def number(fid: str) -> int:
    m = re.match(r"adj(\d+)$", fid or "")
    return int(m.group(1)) if m else 0


def icon(kind: str) -> str:
    return _ICON.get(kind, "archive")
