"""El micrófono de verdad, con QtMultimedia (Windows y Mac). `devices()` mira cuáles hay sin abrir ninguno; `Mic(id)` se abre solo en `open`.
En Mac hay que pedir permiso (`ask`): la aplicación lo pregunta la primera vez y el paquete necesita `NSMicrophoneUsageDescription`."""
from __future__ import annotations

from sound_core import RATE
from sound_core.record import MicError, to_int16


def working(s) -> bool:
    """¿Suena, o graba, este `QAudioSink`/`QAudioSource`? Por el nombre: con Qt 6.12 su error es de `QtAudio` y no es igual que `QAudio.Error.NoError`."""
    return s.error().name == "NoError"


def devices() -> list[tuple[str, str]]:
    """(id, nombre), el del sistema primero."""
    from PySide6.QtMultimedia import QMediaDevices
    from sound_core.speaker import wait_ready
    if not wait_ready(3):
        return []
    first = bytes(QMediaDevices.defaultAudioInput().id())
    got = [(bytes(d.id()).decode("utf-8", "replace"), d.description(), bytes(d.id()) != first) for d in QMediaDevices.audioInputs()]
    return [(a, b) for a, b, _c in sorted(got, key=lambda x: x[2])]


def ask(parent, then) -> None:
    """Llama a `then(sí o no)` cuando se sabe si hay permiso; en Windows, al momento."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    try:
        from PySide6.QtCore import QMicrophonePermission
    except ImportError:
        return then(True)
    app, p = QApplication.instance(), QMicrophonePermission()
    st = app.checkPermission(p)
    if st == Qt.PermissionStatus.Undetermined:
        app.requestPermission(p, parent, lambda got: then(got.status() == Qt.PermissionStatus.Granted))
    else:
        then(st == Qt.PermissionStatus.Granted)


class Mic:
    def __init__(self, dev: str = ""):
        self.dev, self.src, self.io = dev, None, None
        self.rate, self.channels, self.kind = RATE, 1, "int16"

    def open(self, give, failed) -> None:
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        from sound_core.speaker import STUCK, wait_ready
        if not wait_ready(3):
            raise MicError(STUCK)
        SF = QAudioFormat.SampleFormat
        d = next((x for x in QMediaDevices.audioInputs() if bytes(x.id()).decode("utf-8", "replace") == self.dev), None)
        if d is None:
            if self.dev:
                raise MicError("Ese micrófono ya no está conectado. Elige otro.")
            d = QMediaDevices.defaultAudioInput()
        if d.isNull():
            raise MicError("No hay ningún micrófono conectado.")
        f = QAudioFormat()
        f.setSampleRate(RATE)
        f.setChannelCount(1)
        f.setSampleFormat(SF.Int16)
        if not d.isFormatSupported(f):                  # como lo dé el aparato: al leerlo pasa a 48 kHz
            f = d.preferredFormat()
        kinds = {SF.Int16: "int16", SF.Int32: "int32", SF.Float: "float", SF.UInt8: "uint8"}
        if f.sampleFormat() not in kinds:
            raise MicError("PhootFlow no entiende el sonido de ese micrófono. Elige otro.")
        self.rate, self.channels, self.kind = f.sampleRate(), f.channelCount(), kinds[f.sampleFormat()]
        self.src = QAudioSource(d, f)
        self.src.setBufferSize(f.bytesForDuration(1_000_000))       # un segundo: si la ventana se entretiene no se pierde nada
        self.io = self.src.start()
        if self.io is None or not working(self.src):
            self.close()
            raise MicError("No se puede abrir el micrófono: puede que lo use otro programa o que el sistema no dé permiso.")
        size = f.bytesPerFrame()

        def read():
            if self.io is not None:
                n = self.io.bytesAvailable() // size * size
                if n:
                    give(to_int16(bytes(self.io.read(n)), self.kind, self.channels))

        def state(s):
            if self.src is not None and s.name == "StoppedState" and not working(self.src):
                failed("Se ha cortado el micrófono. Lo grabado hasta aquí está guardado.")
        self.io.readyRead.connect(read)
        self.src.stateChanged.connect(state)

    def close(self) -> None:
        s, self.src, self.io = self.src, None, None
        if s is not None:
            s.stop()
            s.deleteLater()
