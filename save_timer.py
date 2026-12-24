"""El guardado automático: espera a que pares, pero no para siempre. Un QTimer normal vuelve a empezar con cada cambio,
así que quien dibujaba sin parar podía pasar minutos sin guardar y perderlo todo en un corte."""
import time

from PySide6.QtCore import QTimer

MAX_WAIT = 6.0          # s: con cambios seguidos, se guarda al menos con esta frecuencia


class SaveTimer(QTimer):
    def __init__(self, parent=None, interval: int = 1500, timeout=None):
        super().__init__(parent)
        self.setSingleShot(True)
        self.setInterval(interval)
        self._since = 0.0
        if timeout is not None:
            self.timeout.connect(timeout)

    def start(self, ms: int | None = None) -> None:
        now = time.monotonic()
        if not self.isActive():
            self._since = now
        elif now - self._since > MAX_WAIT:
            return                       # ya le toca: otro cambio no lo retrasa más
        super().start(self.interval() if ms is None else ms)
