"""Traer un archivo de sonido a la canción: se lee una vez a la caché que comparte con Video y se guarda su ficha. El archivo ni se copia ni se toca."""
from __future__ import annotations

import os

import music.ops as O
from music.model import MusicError
from sound_core import RATE

EXTS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff", ".wma", ".mp4", ".mov")


def take_in(cfg: str, path: str, progress=None, cancelled=None) -> dict:
    """La ficha, con lo que dura de verdad. Espera a leerlo entero: en un hilo que no sea el de la ventana (`sound_core.read_qt.ready` antes, en ella)."""
    import sound_core.read_qt as SQ
    from sound_core.files import SoundError
    if not os.path.isfile(path):
        raise MusicError(f"«{os.path.basename(path)}» ya no está ahí.")
    try:
        n = os.path.getsize(SQ.decode(path, cfg, progress, cancelled)) // 4
    except SoundError as e:
        raise MusicError(str(e)) from e
    if not n:
        raise MusicError(f"«{os.path.basename(path)}» no tiene sonido.")
    return O.record_of(path, n / RATE)


def again(cfg: str, doc: dict, cancelled=None) -> None:
    """Vuelve a leer lo que falte en la caché, que Video recorta cuando crece sin saber qué usa Music. Antes de tocar y de exportar, en un hilo."""
    import sound_core.files as SF
    for m in doc["media"].values():
        if os.path.isfile(m["path"]) and not os.path.exists(SF.cache_path(cfg, m["path"])):
            take_in(cfg, m["path"], None, cancelled)
