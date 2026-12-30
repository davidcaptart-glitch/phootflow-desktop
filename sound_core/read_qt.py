"""Sacar el sonido de un archivo (vídeo o música) con QtMultimedia, sin ventana. El resultado queda en la caché común (`sound_core.files`)."""
from __future__ import annotations

import os

import numpy as np

from sound_core import RATE
from sound_core.files import SoundError, cache_path, settle
from sound_core.speaker import STUCK, ready, wait_ready  # noqa: F401  (`ready`: para quien ya la pedía aquí)

QUIET_MS = 20000            # sin noticias en este tiempo, se deja


class Cancelled(Exception):
    pass


def _channels(path: str) -> int:
    """Cuántos canales trae, mirando su primer trozo; 0 = no se sabe. Qt baja 3 dB lo de uno solo si se le pide en dos: ese se pide en uno."""
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtMultimedia import QAudioDecoder
    loop, dec, got = QEventLoop(), QAudioDecoder(), [0]

    def read():
        if not got[0]:
            got[0] = dec.read().format().channelCount()
        loop.quit()
    dec.bufferReady.connect(read)
    dec.finished.connect(loop.quit)
    dec.error.connect(lambda _e: loop.quit())
    dec.setSource(QUrl.fromLocalFile(path))
    QTimer.singleShot(0, dec.start)
    QTimer.singleShot(QUIET_MS, loop.quit)
    loop.exec()
    dec.stop()
    return got[0]


def decode(path: str, cfg: str, progress=None, cancelled=None) -> str:
    """Deja en la caché el sonido entero a 48 kHz y devuelve su ruta (archivo vacío = no tiene sonido). Espera a acabar:
    en un hilo que no sea el de la ventana, o en el proceso que saca el vídeo. Necesita una QCoreApplication.
    Lanza `SoundError` si no se puede leer y `Cancelled` si se para."""
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat
    out = cache_path(cfg, path)
    if os.path.exists(out):
        try:
            os.utime(out)                   # usado ahora: `prune` quita antes lo demás
        except OSError:
            pass
        return out
    if not wait_ready():
        raise SoundError(STUCK)
    one = _channels(path) == 1
    tmp = f"{out}.{os.getpid()}-{id(path):x}.part"
    fmt = QAudioFormat()
    fmt.setSampleRate(RATE)
    fmt.setChannelCount(1 if one else 2)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    loop, dec, quiet = QEventLoop(), QAudioDecoder(), QTimer()
    st = {"n": 0, "err": "", "stop": False}
    try:
        with open(tmp, "wb") as f:
            def read():
                quiet.start()
                while dec.bufferAvailable():
                    b = dec.read()
                    if not b.isValid():
                        break
                    at = b.startTime() * RATE // 1_000_000
                    if at > st["n"] + 480:                          # empieza más tarde que la imagen, o un hueco
                        f.write(b"\0\0\0\0" * (at - st["n"]))
                        st["n"] = at
                    d = bytes(b.data())
                    if one:
                        d = np.repeat(np.frombuffer(d, "<i2"), 2).tobytes()
                    f.write(d)
                    st["n"] += len(d) // 4
                if progress and dec.duration() > 0:
                    progress(min(1.0, st["n"] / RATE * 1000 / dec.duration()))
                if cancelled and cancelled():
                    st["stop"] = True
                    loop.quit()

            def failed(code):
                # un vídeo mudo da error de formato, sin una sola muestra: no es un fallo
                if code not in (QAudioDecoder.Error.NoError, QAudioDecoder.Error.FormatError, QAudioDecoder.Error.NotSupportedError) or st["n"]:
                    st["err"] = dec.errorString() or "sonido ilegible"
                loop.quit()
            quiet.setInterval(QUIET_MS)
            quiet.timeout.connect(lambda: (st.update(err="no responde"), loop.quit()))
            dec.bufferReady.connect(read)
            dec.finished.connect(loop.quit)
            dec.error.connect(failed)
            dec.setAudioFormat(fmt)
            dec.setSource(QUrl.fromLocalFile(path))
            QTimer.singleShot(0, dec.start)
            quiet.start()
            loop.exec()
            quiet.stop()
            dec.stop()
        if st["stop"]:
            raise Cancelled()
        if st["err"]:
            raise SoundError(f"No se puede leer el sonido de «{os.path.basename(path)}».")
        settle(tmp, out)
        return out
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
