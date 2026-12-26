"""Lo común de enseñar fotos a los invitados por la nube (`cloud.py`) y por la wifi (`wifi.py`), sin Qt: qué sale, con qué preset y la copia.

- **Qué sale**: las que conservas o solo las favoritas (`session.wall`); nunca lo que no has mirado, lo descartado ni lo quitado de la
  pantalla del evento o de los invitados. **Quién sale**: la regla común (`guests.allowed`).
- **Preset** (`look`): sustituye al de la sesión, no se pone encima. Sin elegir («»), la copia es el JPG de «Directo» tal cual; con otro, la
  foto se vuelve a revelar desde el original con ese look **en lugar** del de la sesión. Las que ya tienen un look propio o un retoque de
  Studio o Edits salen como las dejaste.
"""
from __future__ import annotations

import copy
import dataclasses
import os
import threading
import time

from textos import claro

from . import guests as G

KEPT, FAV = G.KEPT, G.FAV
CLEAN, CORNER = G.CLEAN, G.CORNER
PX, SMALL = 2048, 1600
AGAIN = 20.0                                                # s hasta volver a probar lo que no cupo en el disco


class Trouble(RuntimeError):
    """`code`: event (falta el título o tu nombre), already_open, preset (ya no se encuentra). Nube: auth, folder, shared, box, drive.
    Wifi: net (sin red), public (la red no es privada), busy (otro programa usa el puerto)."""

    def __init__(self, code: str, text: str = ""):
        super().__init__(text or code)
        self.code = code


class Copies:
    """Quien lo usa pone `cfg`, `s` (la sesión), `sec` (su sección de directo.json), `tmp`, `on_change` y su `_loop`."""
    sec = name = ""

    def _begin(self, cfg: str, session, on_change) -> None:
        self.cfg, self.s, self.on_change = cfg, session, on_change
        self.unread: list[str] = []                         # espacios que no se han podido leer: nada nuevo sale
        self.blocked: dict[str, str] = {}                   # foto -> por qué no puede salir
        self.failed: dict[str, tuple] = {}                  # foto -> (versión, motivo): no se puede preparar
        self._lk = threading.RLock()                        # lo que se guarda
        self._go = threading.Lock()                         # una pasada cada vez
        self._stop, self._poke = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None

    def _cannot(self, k: str, w: dict, e: Exception) -> None:
        """Esta no se ha podido preparar. Por el disco lleno se vuelve a probar sola; por lo demás, cuando cambie la foto."""
        from .session import _full
        full = isinstance(e, OSError) and _full(e)
        self.failed[k] = (w["version"], claro(e), time.monotonic() if full else None)

    def _try_again(self) -> None:
        now = time.monotonic()
        for k in [k for k, v in self.failed.items() if v[2] is not None and now - v[2] > AGAIN]:
            self.failed.pop(k, None)

    def _told(self, e: Exception) -> None:
        """Un fallo que nadie esperaba: se dice una vez y el hilo sigue."""
        text = f"Error al preparar lo de los invitados: {claro(e)}"
        if not any(n["kind"] == "internal" and n["text"] == text for n in self.s.notices):
            self.s._notice("internal", text)

    # -------------------------------------------------------------- lo guardado
    def _get(self, k, default=None):
        return self.s.store.get(self.sec, k, default) if self.s.store else default

    def _put(self, **kw) -> None:
        with self._lk:
            for k, v in kw.items():
                self.s.store.put(self.sec, k, v)
            self._flush()

    def _flush(self) -> None:
        try:
            self.s.store.flush()
        except OSError:
            pass

    def _presets(self) -> None:
        import event_presets as EP
        EP.attach(self.s.wd)

    def _keep(self, look: str) -> str:
        """El preset elegido, con su copia en la sesión: sale igual aunque luego se cambie o se borre."""
        import event_presets as EP
        if EP.is_preset(look):
            if EP.spec_of(look) is None:
                raise Trouble("preset")
            EP.remember(self.s.wd, [look])
        return look or ""

    def hide(self, keys, on: bool = True) -> None:
        """Que no salga para los invitados, aunque la conserves (vale también para la wifi y la galería con servidor)."""
        with self._lk:
            for k in keys:
                self.s.store.put("guest_off", k, True if on else None)
            self._flush()
        self.poke()

    # -------------------------------------------------------------- qué debería verse
    def wanted(self) -> dict[str, dict]:
        """{foto: {path, name, version, sources, again}}, sin mirar aún quién sale. `again` = hay que revelarla con el preset."""
        st, which = self.s.store, self._get("which", KEPT)
        off, gone = st.section("guest_off"), set(st.get(G.S, "gone", []) or [])
        out = {}
        for r in self.s.wall("fav" if which == FAV else "kept"):
            k = r["key"]
            ph = self.s.photos.get(k)
            if ph is None or k in off or k in gone:
                continue
            again = self._again(ph)
            v = f"{r['version']}|{self._get('look') if again else ''}|{self._get('mark')}|{self._get('studio')}"
            out[k] = {"path": r["path"], "name": r["name"], "version": v, "again": again, "sources": [ph.path, *ph.extras]}
        return out

    def _again(self, ph) -> bool:
        from . import develop as D
        look = self._get("look", "")
        return bool(look) and not ph.look and look != (self.s.st.look or "Natural") and not D.retouched(self.s.folder, ph.path)

    def _allowed(self, want: dict) -> dict:
        ok, no, self.unread = G.allowed(self.cfg, want)
        for k in want:
            self.blocked.pop(k, None)
        self.blocked.update(no)
        return ok

    # -------------------------------------------------------------- la copia
    def _copy(self, k: str, w: dict) -> str:
        from protection import profiles as PP
        from protection import renditions as R
        src = w["path"]
        if w["again"]:
            src = self._redevelop(k)
        px = self._get("px", PX)
        base = PP.get(self._get("mark", CLEAN), self.cfg)
        prof = dict(base, max_px=min(px, base.get("max_px") or px))
        try:
            return R.render(src, prof, self.tmp, f"{k}|{w['version']}", {"studio": self._get("studio", "")})["path"]
        except R.RenditionError:
            if not os.path.isfile(src):
                raise FileNotFoundError(src) from None
            raise

    def _redevelop(self, k: str) -> str:
        """La foto otra vez desde el original, con el preset de los invitados en lugar del de la sesión: nunca los dos."""
        import event_presets as EP
        from PIL import Image

        from . import develop as D
        look = self._get("look")
        if EP.is_preset(look) and EP.spec_of(look) is None:
            raise Trouble("preset", "El preset elegido ya no se encuentra.")
        with self.s._lk:
            ph, st = copy.copy(self.s.photos[k]), dataclasses.replace(self.s.st)
        ph.look = look
        img = D.develop(ph, st, self.s.folder, self._get("px", PX), f"{ph.path}#{self.name}")
        os.makedirs(self.tmp, exist_ok=True)
        path = os.path.join(self.tmp, "revelada.png")
        Image.fromarray((img * 255 + .5).astype("uint8")).save(path, compress_level=1)
        return path

    # -------------------------------------------------------------- hilo
    def _tell(self) -> None:
        if self.on_change:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001 - la ventana no puede parar la subida
                pass

    def poke(self) -> None:
        self._poke.set()

    def start(self) -> None:
        """En el hilo principal: los detectores de caras no se pueden crear en otro."""
        if self._thread:
            return
        import engine as E
        E.prepare_detectors(1)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="directo-" + self.name, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._poke.set()
        if self._thread:
            self._thread.join()
            self._thread = None
