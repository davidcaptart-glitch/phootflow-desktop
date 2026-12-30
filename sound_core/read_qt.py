"""Sacar el sonido de un archivo (vídeo o música) con QtMultimedia, sin ventana. El resultado queda en la caché común (`sound_core.files`)."""
from __future__ import annotations

import os

from sound_core import RATE
from sound_core.files import SoundError, cache_path

QUIET_MS = 20000            # sin noticias en este tiempo, se deja


class Cancelled(Exception):
    pass


def ready() -> None:
    """Arranca el sonido de Qt. En el hilo de la ventana y antes de lanzar otro que use `decode`: si los dos lo tocan a la vez por
    primera vez (reproducir recién añadido un vídeo), se esperan el uno al otro y el programa se congela."""
    from PySide6.QtMultimedia import QMediaDevices
    QMediaDevices.audioOutputs()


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
    tmp = f"{out}.{os.getpid()}-{id(path):x}.part"
    fmt = QAudioFormat()
    fmt.setSampleRate(RATE)
    fmt.setChannelCount(2)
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
        os.replace(tmp, out)
        return out
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
