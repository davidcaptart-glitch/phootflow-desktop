"""Las descargas de la entrada (lámina EntradaPhootFlow, paneles 10 y 11; sin Qt). Nada baja hasta pulsar
«Descargar». Se eligen por uso (`PACKS`), en orden, con «Parar» y «Seguir». Si se corta Internet, lo ya bajado se
conserva. Si se cierra PhootFlow a medias, lo pendiente queda en `entrada_descargas.json` y sigue al volver
(`resume`). Antes de empezar se comprueba el sitio: «Hacen falta 208 MB y quedan 90 MB» y no empieza.

Cada modelo se baja con la función de siempre de su módulo (`app_settings.ensure_model`, con su SHA-256).
"""
from __future__ import annotations

import json
import os
import threading

import app_settings as AS

# (id, nombre, qué hace, modelos); «basic» va marcado y lleva las caras (D-348)
PACKS = (("basic", "Lo básico para fotos", "Encuadra a la gente, reconoce caras, ve ojos cerrados y mejora fotos",
          ("yolox", "upscale", "selfie", "eyes", "clip", "sface")),
         ("remove", "Borrar cosas de una foto", "Quita cables, manchas o personas", ("lama",)),
         ("cutout", "Recortar productos", "Separa un objeto de su fondo", ("isnet",)),
         ("faces", "Restaurar caras", "Arregla caras borrosas o pequeñas", ("gfpgan",)))
HIDDEN = (("sface", "Reconocer caras", "Agrupa las fotos por persona", ("sface",)),)   # «Falta descargar 39 MB»
FILE = "entrada_descargas.json"
MB = 1 << 20


def pack(pid: str):
    return next(p for p in PACKS + HIDDEN if p[0] == pid)


def _model(mid: str):
    return next(m for m in AS.MODELS if m.id == mid)


def missing(cfg_dir: str, pid: str) -> list[str]:
    """Los modelos del paquete que faltan en este equipo."""
    return [m for m in pack(pid)[3] if AS.model_state(_model(m), cfg_dir, True)[0] not in ("descargado", "incluido")]


def size_mb(cfg_dir: str, pid: str, only_missing: bool = True) -> int:
    ms = missing(cfg_dir, pid) if only_missing else pack(pid)[3]
    return round(sum(_model(m).mb for m in ms))


def faces_missing(cfg_dir: str) -> int:
    """MB que faltan para reconocer caras (0 = ya está)."""
    m = _model("sface")
    return 0 if AS.model_state(m, cfg_dir, True)[0] == "descargado" else round(m.mb)


def no_room(cfg_dir: str, pids) -> str | None:
    """None si cabe; si no, la frase de la lámina."""
    from storage import setup as SU
    need = sum(size_mb(cfg_dir, p) for p in pids)
    free = SU.free_space(AS.models_dir(cfg_dir))
    if free is None or free >= (need + 50) * MB:
        return None
    return f"Hacen falta {need} MB y quedan {free // MB} MB. No empieza la descarga que no cabe."


class Downloads:
    """Una cola por PhootFlow. `state(pid)` = (estado, %, texto): wait · running · done · stopped · error."""

    def __init__(self, cfg_dir: str, ensure=None):
        self.cfg = cfg_dir
        self.ensure = ensure or AS.ensure_model
        self.queue: list[str] = []
        self.st: dict[str, tuple[str, int, str]] = {}
        self.lock = threading.Lock()
        self.thread = None
        self.stop_flag = False
        self.listeners = []

    # ---------------------------------------------------------- guardar lo pendiente
    def _path(self) -> str:
        return os.path.join(self.cfg, FILE)

    def _save(self) -> None:
        pend = [p for p in self.queue if self.st.get(p, ("",))[0] != "done"]
        try:
            if pend:
                os.makedirs(self.cfg, exist_ok=True)
                with open(self._path(), "w", encoding="utf-8") as f:
                    json.dump({"pending": pend}, f)
            elif os.path.exists(self._path()):
                os.remove(self._path())
        except OSError:
            pass

    def pending_saved(self) -> list[str]:
        try:
            with open(self._path(), encoding="utf-8") as f:
                ids = {p[0] for p in PACKS + HIDDEN}
                return [p for p in json.load(f).get("pending", []) if p in ids]
        except (OSError, ValueError, AttributeError):
            return []

    # ---------------------------------------------------------- avisos
    def _set(self, pid: str, state: str, pct: int = 0, text: str = "") -> None:
        with self.lock:
            self.st[pid] = (state, pct, text)
        for fn in list(self.listeners):
            try:
                fn(pid)
            except Exception:  # noqa: BLE001 - una ventana cerrada no para la descarga
                pass

    def state(self, pid: str) -> tuple[str, int, str]:
        with self.lock:
            if pid in self.st:
                return self.st[pid]
        return ("done", 100, "Listo, comprobado") if not missing(self.cfg, pid) else ("", 0, "")

    # ---------------------------------------------------------- mandar
    def start(self, pids) -> str | None:
        """Añade a la cola y empieza. Devuelve el motivo si no cabe (y entonces no empieza)."""
        pids = [p for p in pids if missing(self.cfg, p)]
        why = no_room(self.cfg, pids)
        if why:
            return why
        for p in pids:
            if p not in self.queue or self.st.get(p, ("",))[0] in ("stopped", "error"):
                if p not in self.queue:
                    self.queue.append(p)
                self._set(p, "wait", 0, "En espera, va después")
        self._save()
        self._run()
        return None

    def resume(self) -> list[str]:
        """Al volver a abrir: sigue lo que quedó a medias."""
        pend = self.pending_saved()
        if pend:
            self.start(pend)
        return pend

    def stop(self, pid: str) -> None:
        with self.lock:
            st = self.st.get(pid, ("",))[0]
        if st in ("wait", "running"):
            if st == "running":
                self.stop_flag = True
            self._set(pid, "stopped", 0, "Parado. Lo bajado se conserva")
            self._save()

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def _run(self) -> None:
        if self.running():
            return
        self.thread = threading.Thread(target=self._loop, name="entrada-descargas", daemon=True)
        self.thread.start()

    def _loop(self) -> None:
        while True:
            with self.lock:
                nxt = next((p for p in self.queue if self.st.get(p, ("",))[0] == "wait"), None)
            if nxt is None:
                return
            self.stop_flag = False
            self._one(nxt)
            self._save()

    def _one(self, pid: str) -> None:
        todo = missing(self.cfg, pid)
        total = sum(_model(m).mb for m in todo) or 1
        done_mb = 0.0
        for mid in todo:
            if self.stop_flag:
                return
            mb = _model(mid).mb

            def prog(a, b, mb=mb, base=done_mb):
                if self.stop_flag:
                    raise _Stopped()
                if b:
                    got = base + mb * a / b
                    pct = int(got * 100 / total)
                    left = max(0.0, total - got)
                    mins = max(1, round(left / 3 / 60)) if left > 1 else 0
                    self._set(pid, "running", pct, f"Bajando · {round(got)} de {round(total)} MB"
                              + (f" · queda alrededor de {mins} minuto{'s' if mins != 1 else ''}" if mins else ""))
            try:
                self._set(pid, "running", int(done_mb * 100 / total), f"Bajando · {round(done_mb)} de {round(total)} MB")
                self.ensure(mid, self.cfg, prog)
            except _Stopped:
                return
            except Exception:  # noqa: BLE001 - sin red, suma que no cuadra…
                self._set(pid, "error", 0, "Se cortó Internet. Lo bajado se conserva")
                return
            done_mb += mb
        self._set(pid, "done", 100, "Listo, comprobado")


class _Stopped(Exception):
    pass


_ONE: dict[str, Downloads] = {}


def shared(cfg_dir: str) -> Downloads:
    """La cola de este PhootFlow (la misma para la entrada y para Ajustes)."""
    d = _ONE.get(cfg_dir)
    if d is None:
        d = _ONE[cfg_dir] = Downloads(cfg_dir)
    return d
