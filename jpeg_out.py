"""Guardar JPEG sin que falle por el grano (sin Qt, común a todos los módulos).

Pillow reserva para el JPEG tantos bytes como píxeles tiene la foto. Con `optimize` (o progresivo) necesita que quepa
entero, y una foto con mucho grano o ruido a calidad 90-92 no cabe: «broken data stream when writing image file» y la
foto se queda sin exportar. `save` lo intenta como siempre y, solo si pasa eso, la guarda sin optimizar: los mismos
píxeles y la misma calidad, con un archivo algo mayor. Cualquier otro error (disco lleno, permisos) sale tal cual.
"""
from __future__ import annotations

_NO_FIT = ("broken data stream", "encoder error -2")


def save(im, out, **kw) -> None:
    """`im.save(out, "JPEG", **kw)`; `out` = ruta o búfer en memoria."""
    start = out.tell() if hasattr(out, "tell") else None
    try:
        im.save(out, "JPEG", **kw)
    except OSError as e:
        if not (kw.get("optimize") or kw.get("progressive")) or not any(t in str(e) for t in _NO_FIT):
            raise
        if start is not None:
            out.seek(start)
            out.truncate()
        im.save(out, "JPEG", **{**kw, "optimize": False, "progressive": False})
