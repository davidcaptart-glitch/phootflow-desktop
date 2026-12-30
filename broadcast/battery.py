"""La batería de los aparatos del directo, sin Qt. **Nunca se inventa una cifra**: lo que no se puede leer es «batería desconocida: enchúfala».

Cada lectura es {pct: 0..100 | None, plugged: True | False | None, source: "system" | "app" | "", at: hora}. Hoy se lee la del equipo propio (Windows y Mac);
las de móviles y tabletas llegarán de su app con la misma forma. `Watch` dice cada aviso una sola vez y lo que hay que hacer según para qué sirve el aparato."""
from __future__ import annotations

import re
import subprocess
import sys
import time
from collections import deque

LOW, LAST = 30, 15
KEEP = 20 * 60                              # con lo gastado en los últimos 20 minutos se calcula lo que queda
CLOSE = 4                                   # minutos: se cierra y se guarda antes de que el equipo se apague


def read() -> dict | None:
    """La del equipo. None = no tiene batería (sobremesa)."""
    d = {"pct": None, "plugged": None, "source": "", "at": time.time()}
    try:
        if sys.platform == "win32":
            import ctypes

            class S(ctypes.Structure):
                _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("pct", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
            s = S()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
                return d
            if s.flag != 255 and s.flag & 128:
                return None
            return dict(d, pct=s.pct if s.pct <= 100 else None, plugged={0: False, 1: True}.get(s.ac), source="system")
        if sys.platform == "darwin":
            return parse_mac(subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=5, check=True).stdout, d)
    except (OSError, AttributeError, subprocess.SubprocessError):
        pass
    return d


def parse_mac(text: str, d: dict) -> dict | None:
    m = re.search(r"(\d+)%", text)
    if "InternalBattery" not in text or not m:
        return None
    return dict(d, pct=min(100, int(m[1])), plugged="AC Power" in text, source="system")


class Watch:
    """Un aparato: `put(lectura)` → los avisos nuevos [(clave, texto)]. `role`: «desk» (el que graba), «cam» o «help» (mando, chat o guion)."""

    def __init__(self, name: str = "", role: str = "desk"):
        self.name, self.role = name, role
        self.got: deque = deque()
        self.now: dict | None = None
        self.told: set = set()

    def left(self) -> int | None:
        """Minutos que quedan, solo si hay lecturas para saberlo."""
        if len(self.got) < 2 or self.now is None or self.now["pct"] is None or self.now["plugged"] is not False:
            return None
        (t0, p0), (t1, p1) = self.got[0], self.got[-1]
        if t1 - t0 < 240 or p0 - p1 < 2:
            return None
        return int(p1 * (t1 - t0) / (p0 - p1) / 60)

    def do(self) -> str:
        n = self.left()
        if self.role == "cam":
            return "Pon otra cámara antes de que se apague, o enchúfala."
        if self.role == "help":
            return "Enchúfalo o pasa lo que hace a otro aparato."
        return f"Quedan unos {n} min: ve cerrando o enchúfalo." if n is not None else "Ve cerrando o enchúfalo."

    def put(self, d: dict | None) -> list[tuple[str, str]]:
        was, self.now = self.now, d
        if d is None:
            return []
        out = []

        def tell(key: str, text: str) -> None:
            if key not in self.told:
                self.told.add(key)
                out.append((key, text))
        what = self.name or "Este equipo"
        if d["pct"] is None:
            if d["plugged"] is not True:
                tell("unknown", f"{what}: batería desconocida: enchúfala.")
            return out
        if d["plugged"]:
            self.got.clear()
            self.told -= {"off", "low", "last"}                      # se vuelve a avisar si se desenchufa otra vez
            return out
        self.got.append((d["at"], d["pct"]))
        while self.got[-1][0] - self.got[0][0] > KEEP:
            self.got.popleft()
        if d["pct"] <= LAST:
            self.told.add("low")
            tell("last", f"{what}: {d['pct']} % de batería. {self.do()}")
        elif d["pct"] <= LOW:
            tell("low", f"{what}: {d['pct']} % de batería. {self.do()}")
        if was is not None and was["plugged"] and not out:
            tell("off", f"{what} se ha desenchufado: {d['pct']} % de batería.")
        return out

    def end(self) -> bool:
        """¿Está a punto de apagarse? Hay que guardar ya."""
        d, n = self.now, self.left()
        return bool(d and d["plugged"] is False and d["pct"] is not None and (d["pct"] <= 3 or n is not None and d["pct"] <= LAST and n <= CLOSE))


def lasts(d: dict | None) -> tuple[str, str]:
    """Para la comprobación de antes: (clase, texto)."""
    if d is None:
        return "ok", ""
    if d["pct"] is None:
        return ("ok", "Enchufado") if d["plugged"] else ("warn", "Batería desconocida: enchúfala")
    if d["plugged"]:
        return "ok", f"Enchufado · {d['pct']} %"
    return "warn", f"{d['pct']} % sin enchufar: puede no aguantar, mejor enchúfalo"
