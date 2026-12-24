"""Tope de gasto de la IA (D-250 punto 3): por encargo y por mes, con el coste estimado antes y el real después.

- `Budget(cfg_dir)`: topes en `<cfg>/ia/gasto.json` (`per_task`, `per_month` en dólares; los pone la persona en
  Ajustes) y lo gastado por mes en el mismo archivo (`months[«AAAA-MM»]`, solo cifras: nunca qué se pidió).
- `estimate(price, in_tokens, out_max)` = lo máximo que puede costar una llamada (toda la salida pedida).
- `allow(task_spent, est)` → (sí/no, motivo): antes de cada llamada. Al llegar a un tope se para y lo dice.
- `record(cost)` suma lo real (de `usage` de la respuesta) al mes.

Sin topes puestos, la IA no llama a nadie (`configured`): el primer encargo pide antes ponerlos.
"""
from __future__ import annotations

import json
import os
import threading
import time

from ai_system.providers import Price, Usage

DEFAULTS = {"per_task": 0.0, "per_month": 0.0}
REPLACE_TRIES = 40            # Windows no deja sustituir un archivo que otro está leyendo: se reintenta un momento

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock(path: str) -> threading.RLock:
    """Un candado por archivo para todo el proceso: dos encargos (el comparador) y la ventana leen y apuntan el gasto a
    la vez. Sin él, uno pisaba lo que había sumado el otro (el tope contaba de menos) y, en Windows, sustituir el archivo
    mientras otro hilo lo leía daba «Acceso denegado» y paraba el encargo."""
    k = os.path.normcase(os.path.abspath(path))
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(k, threading.RLock())


def month_key(t: float | None = None) -> str:
    return time.strftime("%Y-%m", time.localtime(t if t is not None else time.time()))


def estimate(price: Price | None, in_tokens: int, out_max: int) -> float:
    """Lo más que puede costar: la entrada entera a precio normal (sin contar caché) y toda la salida pedida."""
    if price is None:
        return float("inf")
    return price.cost(Usage(input=in_tokens, output=out_max))


def money(v: float) -> str:
    if v == float("inf"):
        return "—"
    return (f"{v:.2f}" if v >= 0.1 or v == 0 else f"{v:.3f}").replace(".", ",") + " US$"   # «0,07 US$»: en dólares


def replace_file(tmp: str, dst: str) -> None:
    """`os.replace` que espera un momento si otro (un hilo, otro proceso, LIBRARY leyendo, el antivirus) tiene `dst`
    abierto: en Windows eso da «Acceso denegado» y el encargo se paraba. Si no se puede, quita el temporal y lo dice."""
    for i in range(REPLACE_TRIES):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if i == REPLACE_TRIES - 1:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            time.sleep(0.025)


class Budget:
    def __init__(self, cfg_dir: str, clock=time.time):
        self.path = os.path.join(cfg_dir, "ia", "gasto.json")
        self.clock = clock
        self.lock = _lock(self.path)

    # ------------------------------------------------------------------ archivo
    def _load(self) -> dict:
        with self.lock:
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                return d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                return {}

    def _save(self, d: dict) -> None:
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = f"{self.path}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            replace_file(tmp, self.path)

    # ------------------------------------------------------------------ topes
    def limits(self) -> dict:
        d = self._load()
        out = dict(DEFAULTS)
        for k in DEFAULTS:
            try:
                out[k] = max(0.0, float(d.get(k, 0.0)))
            except (TypeError, ValueError):
                pass
        return out

    def set_limits(self, per_task: float, per_month: float) -> None:
        with self.lock:
            d = self._load()
            d["per_task"] = max(0.0, float(per_task))
            d["per_month"] = max(0.0, float(per_month))
            self._save(d)

    def configured(self) -> bool:
        lim = self.limits()
        return lim["per_task"] > 0 and lim["per_month"] > 0

    # ------------------------------------------------------------------ gasto
    def spent_month(self) -> float:
        return float(self._load().get("months", {}).get(month_key(self.clock()), 0.0))

    def record(self, cost: float) -> float:
        """Suma lo gastado de verdad este mes; devuelve el total del mes."""
        with self.lock:                                 # leer, sumar y guardar de una vez
            d = self._load()
            months = d.setdefault("months", {})
            if not isinstance(months, dict):
                months = d["months"] = {}
            k = month_key(self.clock())
            months[k] = round(float(months.get(k, 0.0)) + max(0.0, cost), 6)
            for old in sorted(months)[:-13]:             # un año de historia como mucho
                months.pop(old, None)
            self._save(d)
            return months[k]

    def allow(self, task_spent: float, est: float) -> tuple[bool, str]:
        """¿Cabe una llamada que puede costar `est` en el encargo (que ya lleva `task_spent`) y en el mes?"""
        lim = self.limits()
        if not self.configured():
            return False, "Antes de usar la IA, pon los topes de gasto en Ajustes › IA y modelos."
        if est == float("inf"):
            return False, "No sé cuánto cuesta este modelo, así que no lo uso."
        if task_spent + est > lim["per_task"]:
            return False, (f"Este encargo llegaría a su tope ({money(lim['per_task'])}): lleva "
                           f"{money(task_spent)} y el paso siguiente puede costar hasta {money(est)}. Me paro aquí.")
        month = self.spent_month()
        if month + est > lim["per_month"]:
            return False, (f"Se llegaría al tope del mes ({money(lim['per_month'])}): van {money(month)}. "
                           "Me paro aquí.")
        return True, ""

    # ------------------------------------------------------------------ lo que cuesta de verdad un encargo
    def record_task(self, tier: str, model: str, spent: float, steps: int, seconds: float) -> None:
        """Un encargo terminado: se suma a lo medido de su nivel (para la media en Ajustes)."""
        d = self._load()
        t = d.setdefault("tasks", {}).setdefault(tier or model or "?", {"n": 0, "spent": 0.0, "steps": 0,
                                                                        "seconds": 0.0, "model": model})
        t["n"] += 1
        t["spent"] = round(t["spent"] + float(spent), 6)
        t["steps"] += int(steps)
        t["seconds"] = round(t["seconds"] + float(seconds), 1)
        t["model"] = model
        self._save(d)

    def averages(self) -> dict:
        """Nivel → {n, spent, steps, seconds, model} de media, medido (solo encargos terminados)."""
        out = {}
        for k, t in (self._load().get("tasks") or {}).items():
            n = max(1, int(t.get("n", 0)))
            out[k] = {"n": int(t.get("n", 0)), "spent": t.get("spent", 0.0) / n, "steps": t.get("steps", 0) / n,
                      "seconds": t.get("seconds", 0.0) / n, "model": t.get("model", "")}
        return out

