"""Agrupar las caras de un evento en directo, solo para el fotógrafo (sin Qt). Apagado mientras no se encienda en ese evento.

Son datos biométricos. Hacen falta dos permisos: el del equipo (`engine.faces_enabled`, «Reconocer caras») y el de este evento
(`turn_on`). Con el del evento apagado no se calcula nada, aunque «Personas» esté encendida en Events. Se calculan al final de
todo, cuando no queda nada por revelar, a partir de la vista previa (sin abrir otra vez el RAW).

Cada foto suma sus caras a los grupos que hay (`people.People.add`), sin rehacerlos ni perder lo corregido a mano. Los grupos
van en el `personas.json` de la sesión; no se usan ni se aprenden nombres de otras sesiones. `turn_off` y el cierre borran los
vectores y los grupos de este evento; si se va la luz a medias, el borrado se termina al volver a abrir.
"""
from __future__ import annotations

import copy
import os

SAVE_EVERY = 5.0


class Faces:
    def __init__(self, session):
        self.s = session
        self.on = False
        self.people = None                  # people.People
        self.grown: dict[str, int] = {}     # persona -> fotos nuevas desde que se miró
        self._tried: set[str] = set()       # ya miradas (con o sin caras)
        self._from: dict[str, str] = {}     # foto -> la que había antes y es la misma (JPG -> su RAW)
        self._busy: set[str] = set()
        self._run = 0                       # sube al encender y al apagar: lo que estuviera a medias no se guarda
        self._dirty, self._saved_at = False, -1e9

    # ---- encender y apagar
    def allowed(self) -> bool:
        import engine as E
        return bool(E.FACES["ready"]) and E.faces_enabled()

    def open(self) -> None:
        state = self.s.store.get("meta", "faces")
        if state == "erase":
            self._erase()
        elif state == "on":
            self._start()

    def turn_on(self) -> bool:
        """False si no se puede: falta el modelo o está apagado «Reconocer caras» en el equipo."""
        with self.s._lk:
            if self.on:
                return True
            if not self.allowed():
                return False
            self.s.store.put("meta", "faces", "on")
            self.s.store.flush()
            self._start()
            self.s._wake.notify_all()
            self.s._touch()
            return True

    def _start(self) -> None:
        import people as P
        self.on, self._run = True, self._run + 1
        phs = [p for p in self.s.photos.values() if p.people and not p.live.get("out")]
        self.people = P.People().build(phs, P.load(self.s.wd))
        self._tried = {os.path.basename(p.path) for p in phs}
        self.grown, self._from, self._dirty = {}, {}, True

    def turn_off(self) -> None:
        """Apaga y borra las caras de este evento."""
        with self.s._lk:
            if not self.on:
                return
            self.s.store.put("meta", "faces", "erase")
            self.s.store.flush()
            self._erase()

    def _erase(self) -> None:
        import engine as E
        import people as P
        self.on, self._run, self.people = False, self._run + 1, None
        self.grown, self._tried, self._from, self._dirty = {}, set(), {}, False
        E.forget_faces(list(self.s.photos.values()))
        P.forget_session(self.s.wd)
        try:                                                # una escritura a medias también tiene caras
            os.remove(os.path.join(self.s.wd, P.FILE + ".tmp"))
        except FileNotFoundError:
            pass
        self.s._dirty = True
        self.s._save_all()                                  # analisis.json entero, sin vectores, y fuera el diario
        if not self.s._dirty:                               # sin sitio en el disco: se termina la próxima vez
            self.s.store.put("meta", "faces", None)
            self.s.store.flush()
        self.s._touch()

    # ---- una foto
    def _next(self) -> str | None:
        s = self.s
        if not self.on or not self.allowed() or s.paused or s.hold or s.watch.lost or s._stop.is_set():
            return None
        for k, p in s.photos.items():
            if k not in self._tried and k not in self._busy and p.thumb and not p.error \
                    and (s.rec.get(k) or {}).get("state") == "done":
                return k
        return None

    def work_one(self) -> bool:
        import engine as E
        s = self.s
        with s._lk:
            key = self._next()
            if key is None:
                return False
            ph, run = s.photos[key], self._run
            c = copy.copy(ph)
            self._busy.add(key)
        try:
            if not c.people:
                c = E.face_pass(c)
        finally:
            with s._lk:
                self._busy.discard(key)
                if self.on and run == self._run and s.photos.get(key) is ph and ph.dhash == c.dhash:
                    self._tried.add(key)
                    ph.people = c.people
                    for pid in self.people.add(ph, self._from.pop(key, "")):
                        self.grown[pid] = self.grown.get(pid, 0) + 1
                    s._dirty = self._dirty = True
                    s._touch()
        s._tell()
        return True

    def lost(self, key: str) -> None:
        """El archivo es ahora otro: sus caras se miran de nuevo."""
        self._tried.discard(key)
        if self.on:
            self.people.drop(key)
            self._dirty = True

    def gone(self, key: str, now: str = "") -> None:
        """La foto ya no está, o es ahora `now`: lo corregido a mano en ella pasa a la nueva."""
        self._tried.discard(key)
        if not self.on:
            return
        if now:
            self._from[now] = key
        else:
            self.people.drop(key)
            self._dirty = True

    # ---- para la ventana
    def status(self) -> dict:
        left = sum(1 for k, p in self.s.photos.items()
                   if k not in self._tried and p.thumb and not p.error and not p.live.get("out")) if self.on else 0
        return {"on": self.on, "allowed": self.allowed(), "left": left}

    def groups(self) -> list[dict]:
        """Personas con dos fotos o más, o con nombre: {id, name, photos, face, box, new}."""
        with self.s._lk:
            if not self.on:
                return []
            out = []
            for pid in self.people.groups():
                f = self.people.sample(pid)
                out.append({"id": pid, "name": self.people.names.get(pid, ""), "photos": sorted(self.people.photos_of(pid)),
                            "face": f, "box": list(self.people.faces[f]["box"]), "new": self.grown.get(pid, 0)})
            return out

    def seen(self, pid: str) -> None:
        with self.s._lk:
            self.grown.pop(pid, None)
            self.s._touch()

    def edit(self, what: str, *args) -> None:
        """Corregir a mano: merge(queda, otra), remove_face(cara), move_face(cara, persona), rename(persona, nombre)."""
        if what not in ("merge", "remove_face", "move_face", "rename"):
            raise ValueError(what)
        with self.s._lk:
            if self.on:
                getattr(self.people, what)(*args)
                self._dirty = True
                self.save(now=True)
                self.s._touch()

    def regroup(self) -> None:
        """Agrupado completo con todas las caras; se conserva lo que tiene nombre o se ha corregido a mano."""
        import people as P
        with self.s._lk:
            if self.on:
                phs = [p for p in self.s.photos.values() if p.people and not p.live.get("out")]
                self.people = P.People().build(phs, self.people.to_json(), regroup=True, keep_hand=True)
                self.grown, self._dirty = {}, True
                self.save(now=True)

    def save(self, now: bool = False) -> None:
        with self.s._lk:
            if self.on and self._dirty and (now or self.s.clock() - self._saved_at > SAVE_EVERY):
                try:
                    self.people.save(self.s.wd)
                except OSError:                             # no se pierde: sigue en memoria para el próximo intento
                    if now:
                        raise
                    return
                self._dirty, self._saved_at = False, self.s.clock()
