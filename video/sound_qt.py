"""Sacar el sonido de un archivo, para VIDEO: lo hace `sound_core.read_qt`; aquí solo se dice como un aviso de Video."""
from __future__ import annotations

from sound_core import read_qt
from sound_core.files import SoundError
from sound_core.read_qt import Cancelled, ready  # noqa: F401
from video.model import VideoError


def decode(path: str, cfg: str, progress=None, cancelled=None) -> str:
    try:
        return read_qt.decode(path, cfg, progress, cancelled)
    except SoundError as e:
        raise VideoError(str(e)) from None
