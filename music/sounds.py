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


def again(cfg: str, doc: dict, cancelled=None, strict: bool = True) -> None:
    """Vuelve a leer lo que se oye y falte en la caché, que se recorta cuando crece. Lo llaman el reproductor y la exportación (`mix.fill`), en su hilo.
    `strict` = lanza si uno no se puede leer, y `sound_core.read_qt.Cancelled` si se para; al tocar, no: suena lo demás."""
    import music.mix as X
    import sound_core.files as SF
    from sound_core.read_qt import Cancelled
    for m in X.used(doc).values():
        if os.path.isfile(m["path"]) and not os.path.exists(SF.cache_path(cfg, m["path"])):
            try:
                take_in(cfg, m["path"], None, cancelled)
            except MusicError:
                if strict:
                    raise
            except Cancelled:
                if strict:
                    raise
                return
