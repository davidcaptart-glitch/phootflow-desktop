"""Agrupar las caras de un evento en directo, solo para el fotógrafo (sin Qt). Apagado mientras no se encienda en ese evento.

Son datos biométricos. Hacen falta dos permisos: el del equipo (`engine.faces_enabled`, «Reconocer caras») y el de este evento
(`turn_on`). Con el del evento apagado no se calcula nada, aunque «Personas» esté encendida en Events. Se calculan al final de
todo, cuando no queda nada por revelar, a partir de la vista previa (sin abrir otra vez el RAW).

Cada foto suma sus caras a los grupos que hay (`people.People.add`), sin rehacerlos ni perder lo corregido a mano. Todo va
aparte, en `<salida>/.phootflow/caras_directo/` (`caras.jsonl`, una línea por foto, y `grupos.json`): ni se lee ni se escribe el
`personas.json` de «Personas», ni sus vectores de `analisis.json`, ni las personas conocidas. `turn_off` y el cierre borran esa
carpeta y nada más; si se va la luz a medias, el borrado se termina al volver a abrir.
"""
from __future__ import annotations

import copy
import json
import os
import shutil

from textos import claro

from . import store as ST

DIR, VECTORS, GROUPS = "caras_directo", "caras.jsonl", "grupos.json"
SAVE_EVERY = 5.0


class Faces:
    def __init__(self, session):
        self.s = session
        self.on = False
        self.people = None                  # people.People
        self.grown: dict[str, int] = {}     # persona -> fotos nuevas desde que se miró
        self.data: dict[str, dict] = {}     # foto -> sus caras, como `Photo.people` (vacías si no hay ninguna)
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

    def _dir(self) -> str:
        return os.path.join(self.s.wd, DIR)

    def _photos(self) -> list:
        """Las fotos con las caras del directo puestas (copias: las de Events no se tocan)."""
        out = []
        for k, p in self.s.photos.items():
            if k in self.data and not p.live.get("out"):
                c = copy.copy(p)
                c.people = self.data[k]
                out.append(c)
        return out

    def _start(self) -> None:
        import people as P
        self.on, self._run = True, self._run + 1
        self.data, saved = {}, {}
        try:
            with open(os.path.join(self._dir(), VECTORS), encoding="utf-8") as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        if d["k"] in self.s.photos and d["sha"] == self.s._sha(self.s.photos[d["k"]]):
                            faces = P.unseal(d["people"])
                            if faces:                       # de otro equipo no se pueden leer: se vuelve a mirar
                                self.data[d["k"]] = faces
                    except (ValueError, KeyError, TypeError):   # una línea a medias: esa foto se vuelve a mirar
                        continue
            with open(os.path.join(self._dir(), GROUPS), encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            pass
        self.people = P.People().build(self._photos(), saved if isinstance(saved, dict) else {})
        self.grown, self._from, self._dirty = {}, {}, True

    def turn_off(self) -> None:
        """Apaga y borra las caras que ha calculado el directo en este evento. Lo de «Personas» se queda como está."""
        with self.s._lk:
            if not self.on:
                return
            self.s.store.put("meta", "faces", "erase")
            self.s.store.flush()
            self._erase()

    def _erase(self) -> None:
        self.on, self._run, self.people = False, self._run + 1, None
        self.data, self.grown, self._from, self._dirty = {}, {}, {}, False
        try:
            shutil.rmtree(self._dir())
        except FileNotFoundError:
            pass
        except OSError as e:                                # abierto por otro programa: se termina al volver a abrir
            self.s._notice("faces", f"No se han podido borrar del todo las caras del evento: {claro(e)}")
            return
        self.s.store.put("meta", "faces", None)
        self.s.store.flush()
        self.s._touch()

    # ---- una foto
    def _next(self) -> str | None:
        s = self.s
        if not self.on or not self.allowed() or s.paused or s.hold or s.watch.lost or s._stop.is_set():
            return None
        for k, p in s.photos.items():
            if k not in self.data and k not in self._busy and p.thumb and not p.error \
                    and (s.rec.get(k) or {}).get("state") == "done":
                return k
        return None

    def work_one(self) -> bool:
        import engine as E
        import people as P
        s = self.s
        with s._lk:
            key = self._next()
            if key is None:
                return False
            ph, run, sha = s.photos[key], self._run, s._sha(s.photos[key])
            c = copy.copy(ph)                               # si «Personas» ya las tenía, se aprovechan sin tocarlas
            self._busy.add(key)
        try:
            if not c.people:
                c = E.face_pass(c)
        finally:
            with s._lk:
                self._busy.discard(key)
                if self.on and run == self._run and s.photos.get(key) is ph and s._sha(ph) == sha:
                    c.people = c.people or {"v": 1, "b": [], "e": ""}
                    self.data[key] = c.people
                    for pid in self.people.add(c, self._from.pop(key, "")):
                        self.grown[pid] = self.grown.get(pid, 0) + 1
                    try:
                        os.makedirs(self._dir(), exist_ok=True)
                        with open(os.path.join(self._dir(), VECTORS), "a", encoding="utf-8") as f:
                            f.write("\n" + json.dumps({"k": key, "sha": sha, "people": P.seal(c.people)}) + "\n")
                    except OSError:                         # sin sitio: esta foto se mirará otra vez al reabrir
                        pass
                    self._dirty = True
                    s._touch()
        s._tell()
        return True

    def lost(self, key: str) -> None:
        """El archivo es ahora otro: sus caras se miran de nuevo."""
        self.gone(key)

    def gone(self, key: str, now: str = "") -> None:
        """La foto ya no está, o es ahora `now`: lo corregido a mano en ella pasa a la nueva."""
        self.data.pop(key, None)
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
                   if k not in self.data and p.thumb and not p.error and not p.live.get("out")) if self.on else 0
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
                self.people = P.People().build(self._photos(), self.people.to_json(), regroup=True, keep_hand=True)
                self.grown, self._dirty = {}, True
                self.save(now=True)

    def save(self, now: bool = False) -> None:
        with self.s._lk:
            if self.on and self._dirty and (now or self.s.clock() - self._saved_at > SAVE_EVERY):
                try:
                    os.makedirs(self._dir(), exist_ok=True)
                    ST.write_atomic(os.path.join(self._dir(), GROUPS), json.dumps(self.people.to_json()).encode("utf-8"))
                except OSError:                             # no se pierde: sigue en memoria para el próximo intento
                    if now:
                        raise
                    return
                self._dirty, self._saved_at = False, self.s.clock()
