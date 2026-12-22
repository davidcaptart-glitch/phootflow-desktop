"""Vista previa en directo del encargo (D-251): cada paso pinta la página nueva **fuera del hilo de la interfaz**.

`Painter.request(diseño, página)` guarda solo lo último que se ha pedido. Un hilo lo pinta con las fotos de verdad
(`graphics_host.Host.preview_png`): no sale del equipo. Luego llama a `on_image(png, página, n)` desde ese hilo, y
la ventana lo pasa a su hilo con una señal. Si los pasos van más rápido que el pintado, se salta a la última: nunca
se acumulan.
"""
from __future__ import annotations

import copy
import threading


class Painter:
    def __init__(self, cfg_dir: str, on_image, side: int = 1024, real_cache=None):
        self.cfg = cfg_dir
        self.on_image = on_image
        self.side = side
        self._cache = real_cache
        self._want = None                      # (diseño, página, n): lo último pedido
        self._n = 0
        self._cv = threading.Condition()
        self._stop = False
        self.painted: list[int] = []           # qué peticiones se pintaron (pruebas)
        self._t = threading.Thread(target=self._loop, name="ia-vista-previa", daemon=True)
        self._t.start()

    def request(self, design: dict | None, page: int = -1) -> int:
        if not design:
            return self._n
        with self._cv:
            self._n += 1
            self._want = (copy.deepcopy(design), page, self._n)
            self._cv.notify()
            return self._n

    def stop(self, wait: float = 5.0) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify()
        self._t.join(wait)

    def idle(self, wait: float = 10.0) -> bool:
        """Espera a que no quede nada por pintar (pruebas)."""
        import time
        end = time.time() + wait
        while time.time() < end:
            with self._cv:
                if self._want is None and not self._busy:
                    return True
            time.sleep(0.01)
        return False

    _busy = False

    def _loop(self) -> None:
        from ai_system import graphics_host as GH
        host = None
        while True:
            with self._cv:
                while self._want is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                d, page, n = self._want
                self._want = None
                self._busy = True
            try:
                if host is None:
                    host = GH.Host(self.cfg, None, brand={}, real_cache=self._cache)
                host.d = d
                png = host.preview_png(page, self.side)
                self.painted.append(n)
                self.on_image(png, page, n)
            except Exception:  # noqa: BLE001 — una vista previa que falla no para el encargo
                pass
            finally:
                with self._cv:
                    self._busy = False
