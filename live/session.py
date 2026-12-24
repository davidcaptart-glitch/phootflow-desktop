"""Sesión en directo: cada foto que llega a la carpeta se analiza y se revela sola (sin Qt).

    s = LiveSession(carpeta, salida, ajustes)      # Settings de Events con un estilo elegido
    s.open()                                       # en el hilo principal (crea los detectores de caras)
    s.start() … s.pause() / s.resume() / s.decide(foto, keep=False) … s.close()

Sin `start()` también funciona a mano: `tick()` mira la carpeta una vez y `work_one()` hace el siguiente trabajo.

Qué se decide foto a foto: exposición, giro, caras, recorte con el tipo de sesión y brillo igualado con las anteriores. Solo
se apartan las quemadas, las negras sin arreglo y las que no se pueden leer; las movidas, con ojos cerrados o repetidas se
**proponen** (`proposals`). Tras el cierre se sigue mirando la carpeta un rato: lo que llega se apunta como «tardía» (`late`) y se avisa, sin revelarlo ni
meterlo en la entrega hasta `add_late`. La curva y el color de la sesión salen de las primeras `CAL_N` y ya no cambian hasta el cierre
(`live.closing`). Lo decidido a mano manda siempre y se guarda al momento en el `revision.json` de Events.

El JPG del directo va a `<salida>/Directo/`, nunca a Entrega. El análisis es el de Events (misma caché): al abrir después la
carpeta en Events no se repite nada. Los originales no se tocan. Al volver a abrir sigue donde estaba: una foto solo consta
como hecha cuando su JPG ya está en el disco.
"""
from __future__ import annotations

import copy
import ctypes
import dataclasses
import datetime as dt
import errno
import hashlib
import json
import os
import shutil
import threading
import time

from . import develop as D
from . import faces as LF
from . import ingest as G
from . import store as ST
from . import watch as W
from textos import claro, coma

DIR = "Directo"
QUEUED, WORKING, DONE, ASIDE, FAILED, SKIPPED = "queued", "working", "done", "aside", "failed", "skipped"
LATE, LEFT = "late", "left"  # llegó tras el cierre: sin decidir, o se decidió dejarla fuera
LATE_WHY = "Llegó después de cerrar"
ASK, ADD, STOP = "ask", "add", "stop"   # qué hacer con las tardías: avisar, añadirlas o no mirar más
CAL_N = 12                  # fotos con las que se fija la curva y el color de la sesión
EQ_PREV = 15                # anteriores con las que se iguala el brillo
WINDOW = 40                 # vecinas en el tiempo para proponer descartes
OLD_EVERY = 4               # uno de cada cuatro trabajos es el más antiguo: en una ráfaga nadie se queda sin hacer
MIN_FREE = 2 << 30          # por debajo de esto no se escribe
TRIES = 2
NOW, NEW, REDO = 0, 1, 2    # prioridad: pedida a mano, normal, rehacer
UNREADABLE = "No se pudo leer"
HAND = ("keep", "best", "look", "bw_style", "lut_strength", "bokeh", "speed", "retouch", "fav", "enhance")


def keep_awake(on: bool) -> None:
    """Que Windows no suspenda el equipo (cuenta para el hilo que lo llama, mientras viva)."""
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
        except Exception:
            pass


class _Stop(Exception):
    """Se ha parado o la foto ha cambiado mientras se hacía."""


def _sync(path: str) -> None:
    try:
        with open(path, "r+b") as f:
            os.fsync(f.fileno())
    except OSError:
        pass


def _whole_jpeg(b: bytes) -> bool:
    return b[:2] == b"\xff\xd8" and b[-2:] == b"\xff\xd9"


def _when(ph):
    return (ph.when or dt.datetime.min, ph.name)


def _full(err: OSError) -> bool:
    return isinstance(err, G.NoSpace) or err.errno == errno.ENOSPC or getattr(err, "winerror", 0) in (39, 112)


class LiveSession:
    def __init__(self, folder: str, out_dir: str = "", st=None, version: str = "", workers: int = 0,
                 long_side: int = D.LONG_SIDE, poll: float = 1.0, settle: float = 1.5, give_up: float = 60.0,
                 min_free: int = MIN_FREE, on_change=None, clock=time.monotonic):
        import engine as E
        self.folder = os.path.abspath(folder)
        self.out = os.path.abspath(out_dir or os.path.join(self.folder, "Editadas"))
        self.wd = os.path.join(self.out, ".phootflow")
        self.dir = os.path.join(self.out, DIR)
        self.stage = os.path.join(self.wd, "directo")          # JPG a medio hacer
        self.version, self.long_side, self.poll, self.min_free = version, long_side, poll, min_free
        self.on_change, self.clock = on_change, clock
        self._watch_kw = dict(settle=settle, give_up=give_up, clock=clock)
        self.st = self._own(st or E.Settings())
        self.workers = workers or max(1, min(2, self.st.workers))
        self.photos: dict[str, object] = {}                    # archivo -> engine.Photo
        self.rec: dict[str, dict] = {}                         # archivo -> lo que consta (store «photos»)
        self.rows: dict[str, dict] = {}                        # archivo -> lo decidido a mano (revision.json)
        self.proposals: dict[str, str] = {}                    # archivo -> por qué se propone descartarla
        self.notices: list[dict] = []
        self.sources: list[G.Source] = []
        self.paused, self.hold = False, ""                     # `hold`: parada por poco disco
        self.propose = True                                    # proponer descartes (movidas, ojos cerrados, repetidas)
        self.fixed = False                                     # curva y color de la sesión ya fijos
        self.suggested = ""                                    # tipo de evento que parece
        self.seconds = 0.0                                     # media por foto
        self._heirs: set[str] = set()                          # RAW recién llegados de una foto que ya estaba
        self._groups: dict[str, list] = {}                     # nombre -> fotos (plantillas de engine)
        self._stems: dict[str, set] = {}                       # nombre -> archivos listos
        self._queue: dict[str, tuple[int, int]] = {}           # archivo -> (prioridad, orden de llegada)
        self._gen: dict[str, int] = {}
        self._busy: set[str] = set()
        self._saved_files: dict[str, tuple] = {}
        self._seq = 0
        self._n = self._picks = self._notice_id = 0
        self._dirty = False                                    # hay análisis por pasar a analisis.json
        self._rows_stat = None
        self._review_meta: dict = {}
        self._retouch: dict = {}
        self._retouch_at = self._saved_at = self._told_at = -1e9
        self._changed = False
        self.now = time.time                                   # hora de verdad (las pruebas la cambian)
        self.faces = LF.Faces(self)
        self._undo: list[list] = []                            # [archivo, fila antes, fila después]
        self._free: int | None = None
        self._lk = threading.RLock()
        self._wake = threading.Condition(self._lk)
        self._save_lk = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._poke = threading.Event()
        self.store: ST.Store | None = None

    # ------------------------------------------------------------------ ajustes
    def _own(self, st):
        import styles as S
        self.auto = st.style_name in ("", S.AUTO)
        lut = {k: v for k, v in (st.style or {}).items() if k in ("cube", "cube_strength")}    # el LUT elegido vale igual
        base = dict(S.BASE, **lut) if self.auto else dict(st.style or S.PRESETS.get(st.style_name) or S.BASE)
        self._base = base
        return dataclasses.replace(st, style=dict(base), cache_dir=os.path.join(self.wd, "previas"))

    def _base_sig(self) -> str:
        d = [self._base, self.st.uniform, self.st.camera_look, self.st.camera_profile]
        return hashlib.sha1(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def set_settings(self, st) -> None:
        """Cambia los ajustes a mitad: lo ya revelado se vuelve a hacer con ellos, detrás de lo que llegue."""
        import engine as E
        with self._lk:
            again = (st.straighten, st.ev_comp) != (self.st.straighten, self.st.ev_comp)
            self.st = self._own(st)
            E.set_camera_profile(self.st.camera_profile)
            if again:                               # cambia el propio análisis
                for ph in self.photos.values():
                    ph.thumb = b""
            self._calibrate()
            self._redo_changed()
            self._touch()

    # ------------------------------------------------------------------ abrir y cerrar
    def open(self) -> "LiveSession":
        import engine as E
        if not os.path.isdir(self.folder):
            raise FileNotFoundError(f"No está la carpeta {self.folder}")
        self.store = ST.Store(self.wd).open()
        try:
            E.set_camera_profile(self.st.camera_profile)
            if threading.current_thread() is threading.main_thread():
                E.prepare_detectors(self.workers + 1)
            if self.store.recovered:
                self._notice("recovered", self.store.recovered)
            if os.path.isdir(os.path.join(self.wd, "entrada")):    # lo que llegó y no dio tiempo a pasar
                self.inbox()
            shutil.rmtree(self.stage, ignore_errors=True)       # solo JPG nuestros a medias
            self.watch = W.FolderWatch(self.folder, **self._watch_kw)
            files = self.store.section("files")
            self.watch.prime(files)
            self._saved_files = {k: tuple(v.values()) for k, v in files.items()}
            self.rec = self.store.section("photos")
            self._seq = max((r.get("seq", 0) for r in self.rec.values()), default=0)
            self._read_rows(first=True)
            self._cached = self._cached_names()
            for f in self.watch.files.values():
                if f.sha:
                    self._stems.setdefault(os.path.splitext(f.name)[0].lower(), set()).add(f.name)
            with self._lk:
                self._regroup(set(self._stems), restoring=True)
                self._restore()
                self.faces.open()
        except BaseException:
            self.store.close()
            raise
        return self

    def _cached_names(self) -> set[str]:
        """Fotos con análisis de Events de antes del directo."""
        import engine as E
        try:
            with open(os.path.join(self.wd, "analisis.json"), encoding="utf-8") as f:
                names = set(json.load(f))
        except (OSError, ValueError):
            names = set()
        return names | set(E._read_journal(self.wd))

    def _restore(self) -> None:
        import engine as E
        phs = list(self.photos.values())
        E.load_session(phs, self.st, self.wd)
        for ph in phs:
            if ph.thumb and not _whole_jpeg(ph.thumb):          # un apagón la dejó a medias
                ph.thumb = b""
        self._calibrate(restoring=True)
        for key, ph in self.photos.items():
            r, row = self.rec.get(key) or {}, self.rows.get(key) or {}
            if r.get("state") in (LATE, LEFT) and not self._is_out(key) and not (row.get("reviewed") and row.get("keep")):
                self.rows[key] = dict(row, live=dict(row.get("live") or {}, out=LATE_WHY))      # la fila se perdió
            if self._is_out(key):
                E.apply_review_row(ph, self.rows[key])
                if r.get("state") not in (LATE, LEFT):
                    self._put(key, state=LATE, reason=LATE_WHY)
                continue
            if r.get("state") == SKIPPED:
                continue
            if r.get("sha") != self._sha(ph) or not ph.thumb:
                if r.get("state") == ASIDE and r.get("sha") == self._sha(ph) and r.get("reason") == UNREADABLE:
                    ph.error, ph.keep, ph.reason = UNREADABLE, False, UNREADABLE
                    continue
                self._add(key, NEW)
                continue
            self._rules(ph, r)
            if not ph.keep and not r.get("out"):
                self._put(key, state=ASIDE, reason=ph.reason)
            elif not self._out_ok(r):
                self._add(key, NEW)
            elif r.get("sig") != self._sig(ph):
                self._add(key, REDO)
            elif r.get("state") != DONE:
                self._put(key, state=DONE, reason="")
        for ph in sorted(self.photos.values(), key=_when)[::max(1, WINDOW // 2)]:
            if ph.thumb:
                self._propose(ph)
        self.store.flush()

    def _out_ok(self, r: dict) -> bool:
        try:
            with open(os.path.join(self.dir, r["out"]), "rb") as f:
                if f.seek(0, 2) != r.get("size"):
                    return False
                f.seek(-2, 2)
                return f.read() == b"\xff\xd9"
        except (OSError, KeyError, TypeError):
            return False

    def close(self) -> None:
        """Para (la foto a medias vuelve a la cola), guarda todo y suelta la carpeta."""
        self.stop()
        if self.store is None:
            return
        try:
            self._save_all()
        finally:
            self.store.close()
            self.store = None

    # ------------------------------------------------------------------ hilos
    def start(self) -> None:
        if self._threads:
            return
        import edits_engine  # noqa: F401                       # aquí, en el hilo principal: ver `deliver.py`
        self._stop.clear()
        self._threads = [threading.Thread(target=self._watch_loop, name="directo-carpeta", daemon=True)]
        self._threads += [threading.Thread(target=self._work_loop, name=f"directo-{i}", daemon=True)
                          for i in range(self.workers)]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._stop.set()
        self._poke.set()
        with self._lk:
            self._wake.notify_all()
        for t in self._threads:
            t.join()
        self._threads = []

    def poke(self) -> None:
        """Algo ha cambiado (un aviso del sistema): mirar ya la carpeta."""
        self._poke.set()

    def _watch_loop(self) -> None:
        awake = None
        while not self._stop.is_set():
            self._poke.clear()
            if awake != self.watching():                        # con el equipo dormido no se recibe nada
                awake = self.watching()
                keep_awake(awake)
            try:
                more = self.tick()
            except Exception as e:                              # nunca deja de mirar
                self._notice("internal", f"Error al mirar la carpeta: {claro(e)}")
                more = False
            self._poke.wait(0.01 if more else self.poll)

    def _work_loop(self) -> None:
        while not self._stop.is_set():
            try:
                did = self.work_one()
            except Exception as e:
                self._notice("internal", f"Error en el directo: {claro(e)}")
                did = False
            if not did:
                with self._lk:
                    if not self._stop.is_set():
                        self._wake.wait(0.5)

    def pause(self) -> None:
        """No empieza más fotos; las que llegan se siguen apuntando."""
        with self._lk:
            self.paused = True
            self._touch()

    def resume(self) -> None:
        with self._lk:
            self.paused = False
            self._wake.notify_all()
            self._touch()

    def cancel_pending(self) -> int:
        """Quita de la cola lo que espera. No se pierde: `retry()` lo vuelve a poner."""
        with self._lk:
            keys = [k for k in self._queue if k not in self._busy]
            for k in keys:
                self._queue.pop(k)
                self._put(k, state=SKIPPED, reason="Cancelada")
            self._flush()
            self._touch()
            return len(keys)

    def retry(self, keys=None) -> int:
        """Vuelve a poner en la cola las canceladas y las que fallaron (o las que se digan)."""
        with self._lk:
            todo = [k for k in (keys if keys is not None else list(self.rec))
                    if k in self.photos and (self.rec.get(k) or {}).get("state") in (SKIPPED, FAILED, ASIDE)
                    and (keys is not None or self.rec[k]["state"] != ASIDE)]
            for k in todo:
                self.rec[k].pop("tries", None)
                self.photos[k].error = ""
                self._add(k, NEW)
            self._flush()
            return len(todo)

    def first(self, key: str) -> None:
        """Esta foto, delante de todas."""
        with self._lk:
            if key in self._queue:
                self._add(key, NOW)

    # ------------------------------------------------------------------ mirar la carpeta
    def add_source(self, root: str) -> G.Source:
        """Una tarjeta u otra carpeta de la que traer fotos (con copia comprobada) a la de la sesión."""
        G.clean_parts(self.folder)
        s = G.Source(root, self.folder, self.store, min_free=self.min_free, **self._watch_kw)
        with self._lk:
            self.sources.append(s)
        self.poke()
        return s

    def inbox(self) -> str:
        """La bandeja donde deja fotos la cámara por FTP o el móvil (`live/ftp.py`, `live/phone.py`): de ahí pasan a la carpeta con
        la misma copia comprobada que las de una tarjeta, y la bandeja se vacía."""
        d = os.path.join(self.wd, "entrada")
        with self._lk:
            if not any(s.own for s in self.sources):
                os.makedirs(d, exist_ok=True)
                G.clean_parts(self.folder)
                self.sources.append(G.Source(d, self.folder, self.store, min_free=self.min_free, own=True, **self._watch_kw))
        return d

    def tick(self) -> bool:
        """Una mirada: archivos nuevos, copias de las tarjetas, sitio en el disco y guardado. True = hay más ya."""
        watching = self.watching()
        events = self.watch.scan() if watching else []
        with self._lk:
            for e in events:
                if e.kind in (W.FOLDER_LOST, W.FOLDER_BACK):
                    self._folder_event(e, self.folder)
                elif e.kind == W.DAMAGED:
                    self._notice(W.DAMAGED, f"{e.name}: {e.reason}", e.name, file=e.name, reason=e.reason)
                elif e.kind == W.MISSING:
                    self._notice(W.MISSING, f"{e.name} ya no está en la carpeta", e.name, file=e.name)
            self._arrived([e for e in events if e.kind in (W.NEW, W.REPLACED)])
            for n in [n for n in self.notices if n["kind"] == W.DAMAGED]:       # la que se cortó y luego llegó entera
                f = self.watch.files.get(n["about"].lower())
                if f is not None and f.status == W.READY:
                    self._clear(W.DAMAGED, n["about"])
            self._save_files()
            self._room()
            self._sync_rows()
            self._sync_retouch()
            self._flush()
            if self._queue:
                self._wake.notify_all()
            idle = self._dirty and not self._queue and not self._busy
            save = idle and self.clock() - self._saved_at > 60
        more = watching and (self._copy_some() or self.watch.more)
        if save:
            self._save_all()
        self.faces.save()
        self._tell()
        return more

    # ------------------------------------------------------------------ después de cerrar
    def closed(self) -> bool:
        return bool(self.store and self.store.get("meta", "closed_at"))

    def watching(self) -> bool:
        """¿Se sigue mirando la carpeta? Tras el cierre, solo durante el rato acordado."""
        return not self.closed() or self.now() < (self.store.get("meta", "late_until") or 0)

    def reopen(self) -> None:
        """«Seguir en directo» tras un cierre: lo que llegue desde ahora entra como siempre."""
        with self._lk:
            for k in ("closed_at", "late_until", "late_mode"):
                self.store.put("meta", k, None)
            self._flush()
            self._touch()
        self.poke()

    def _is_out(self, key: str) -> bool:
        """Tardía sin aceptar (y nadie la ha aceptado tampoco en la revisión de Events)."""
        r = self.rows.get(key) or {}
        return bool((r.get("live") or {}).get("out")) and not (r.get("reviewed") and r.get("keep"))

    def late(self) -> list[str]:
        """Las que han llegado después de cerrar y esperan a que alguien decida."""
        with self._lk:
            return [k for k in self.photos if (self.rec.get(k) or {}).get("state") == LATE]

    def _hold_late(self, keys: list) -> None:
        """Apunta unas fotos como tardías: ni se analizan, ni se revelan, ni las entrega Events."""
        import engine as E
        for k in keys:
            row = self.rows.setdefault(k, {})
            row["live"] = dict(row.get("live") or {}, out=LATE_WHY)
            self._queue.pop(k, None)
            self._gen[k] = self._gen.get(k, 0) + 1
            self.proposals.pop(k, None)
            self._put(k, state=LATE, reason=LATE_WHY)
        self._write_rows()
        for k in keys:
            E.apply_review_row(self.photos[k], self.rows[k])
        self._tell_late()

    def _tell_late(self) -> None:
        waiting = self.late()
        if waiting:
            self._notice("late", f"{len(waiting)} fotos han llegado después de cerrar", count=len(waiting), files=waiting)
        else:
            self._clear("late")

    def add_late(self, keys=None) -> int:
        """«Añadirla al evento»: se revela como las demás. Entra en la entrega con el siguiente cierre."""
        with self._lk:
            self._sync_rows()
            todo = [k for k in (self.late() if keys is None else keys) if k in self.photos and self._is_out(k)]
            for k in todo:
                self._let_in(k)
            if todo:
                self._write_rows()
                self._tell_late()
                self._flush()
            return len(todo)

    def _let_in(self, key: str) -> None:
        row = self.rows.get(key) or {}
        live = {a: b for a, b in (row.get("live") or {}).items() if a != "out"}
        row = {a: b for a, b in row.items() if a != "live"}
        if live:
            row["live"] = live
        self._set_row(key, row or None)
        ph = self.photos[key]
        ph.live, ph.keep, ph.reason = live, True, ""
        self._add(key, NEW)

    def leave_out(self, keys=None) -> int:
        """«Dejarla fuera»: sigue en la carpeta, sin entregar, y no se vuelve a preguntar."""
        with self._lk:
            todo = [k for k in (self.late() if keys is None else keys)
                    if (self.rec.get(k) or {}).get("state") == LATE]
            for k in todo:
                self._put(k, state=LEFT, reason=LATE_WHY)
            self._tell_late()
            self._flush()
            return len(todo)

    def _folder_event(self, e, what: str) -> None:
        if e.kind == W.FOLDER_LOST:
            self._notice(W.FOLDER_LOST, f"{e.reason}. Se sigue solo cuando vuelva", what, folder=what, source=what != self.folder)
        else:
            self._clear(W.FOLDER_LOST, what)

    def _copy_some(self, budget: float = 1.0) -> bool:
        """Trae fotos de las tarjetas durante un rato; el resto, en la próxima mirada."""
        t0, more = time.monotonic(), False
        for s in list(self.sources):
            for e in s.scan():
                if e.kind in (W.FOLDER_LOST, W.FOLDER_BACK):
                    self._folder_event(e, s.root)
                else:
                    self._notice(W.DAMAGED, f"{os.path.basename(e.name)}: {e.reason}", e.name,
                                 file=os.path.basename(e.name), reason=e.reason)
            ok = not self.hold
            while s.todo and not self.hold and not self._stop.is_set() and time.monotonic() - t0 < budget:
                src = s.todo[0][0].path(s.todo[0][1])
                try:
                    r = s.copy_next()
                except OSError as e:
                    if _full(e):
                        self._no_room()
                    else:
                        self._notice("copy", f"No se ha podido copiar {os.path.basename(src)}: {e.strerror or e}. "
                                             "Se vuelve a intentar", src, file=os.path.basename(src),
                                     reason=str(e.strerror or e))
                        s.skip()
                    ok = False
                    break
                self._clear("copy", src)
                self._clear(W.DAMAGED, src)
                if r and r["renamed"]:
                    self._notice("renamed", f"{os.path.basename(src)} entra como {r['name']}: ya había otra foto con ese "
                                            "nombre", r["name"], file=os.path.basename(src), now=r["name"])
            more |= ok and s.more
        with self._lk:
            self._flush()
        return more

    def _save_files(self) -> None:
        now = {}
        for f in self.watch.files.values():
            if f.sha or f.status == W.BROKEN:
                d = f.saved()
                now[f.name] = tuple(d.values())
                if self._saved_files.get(f.name) != now[f.name]:
                    self.store.put("files", f.name, d)
        for name in self._saved_files.keys() - now.keys():
            self.store.put("files", name, None)
        self._saved_files = now

    def _sha(self, ph) -> str:
        f = self.watch.files.get(os.path.basename(ph.path).lower())
        return f.sha if f else ""

    def _arrived(self, events: list) -> None:
        import engine as E
        if not events:
            return
        self.store.put("meta", "last_arrival", time.time())
        stems = set()
        for e in reversed(events):                              # vienen de más nueva a más antigua
            stem = os.path.splitext(e.name)[0].lower()
            self._stems.setdefault(stem, set()).add(e.name)
            stems.add(stem)
            if e.kind == W.REPLACED and e.name in self.photos:
                self._replaced(e.name)
        before = set(self.photos)
        self._heirs = set()
        self._regroup(stems)
        fresh = [k for k in self.photos if k not in before]
        old = [self.photos[k] for k in fresh if k in self._cached]
        if old:                                                 # ya analizadas en Events: no se repite
            E.load_session(old, self.st, self.wd)
        if self.closed() and self.store.get("meta", "late_mode") != ADD:
            # el RAW de una foto que ya estaba no es otra foto: sigue su camino
            late = [k for k in fresh if k not in self._heirs]
            fresh = [k for k in fresh if k in self._heirs]
            if late:
                self._hold_late(late)
        order = {e.name: i for i, e in enumerate(reversed(events))}
        for k in sorted(fresh, key=lambda k: order.get(k, -1)):
            self._add(k, NEW)

    def _replaced(self, key: str) -> None:
        """El archivo es ahora otro (o el mismo con cambios): se analiza de nuevo; `_same_shot` decide si vale lo decidido."""
        import engine as E
        old = self.photos[key]
        E._SIZES.pop(old.path, None)
        E._CAMS.pop(old.path, None)
        E._DNG_OF.pop(old.path, None)
        self.photos[key] = E.Photo(path=old.path, extras=old.extras, name=old.name, same_name=old.same_name)
        self.faces.lost(key)
        if self._is_out(key):
            return E.apply_review_row(self.photos[key], self.rows[key])
        self._add(key, NEW)

    def _regroup(self, stems: set, restoring: bool = False) -> None:
        """Rehace qué archivos son la misma foto con las reglas de Events, y los nombres de salida."""
        import engine as E
        gone: dict[str, str] = {}                               # JPG que ahora acompaña a su RAW -> el RAW
        new = {}
        for s in stems:
            paths = [os.path.join(self.folder, n) for n in sorted(self._stems.get(s, ()))]
            g = E._same_name_photos(paths)
            for t in self._groups.get(s, ()):
                k = os.path.basename(t.path)
                if all(os.path.basename(x.path) != k for x in g):
                    host = next((x for x in g if t.path in x.extras), None)
                    gone[k] = os.path.basename(host.path) if host else ""
            self._groups[s] = g
            new.update({os.path.basename(t.path): t for t in g})
        groups = [[E.Photo(path=t.path, extras=t.extras) for t in g] for g in self._groups.values()]
        E._name_photos(groups, self.folder, set(self._groups))
        named = [ph for g in groups for ph in g]
        taken = {ph.name.lower() for ph in named}
        for t in named:                                         # un nombre con extensión ya usado se conserva
            old = self.rec.get(os.path.basename(t.path), {}).get("name", "")
            E._sticky_name(t, old, taken)
        for k, t in new.items():
            ph = self.photos.get(k)
            if ph is None:
                self.photos[k] = E.Photo(path=t.path, extras=list(t.extras))
            elif ph.extras != t.extras:
                ph.extras = list(t.extras)
                if ph.thumb and E._foreign_twin(ph) and E.FOREIGN_TWIN not in ph.warn:
                    ph.warn = (ph.warn + " · " if ph.warn else "") + E.FOREIGN_TWIN
        for t in named:
            k = os.path.basename(t.path)
            ph, changed = self.photos[k], self.photos[k].name not in ("", t.name)
            ph.name, ph.same_name = t.name, t.same_name
            if changed and not restoring:
                self._rename_out(k)
        for k, host in gone.items():
            self._joined(k, host)

    def _joined(self, k: str, host: str) -> None:
        """El JPG `k` tenía foto propia y ha llegado su RAW: la foto es ahora la del RAW, con lo decidido."""
        self._queue.pop(k, None)
        self._gen[k] = self._gen.get(k, 0) + 1
        self.photos.pop(k, None)
        self.proposals.pop(k, None)
        r = self.rec.pop(k, None) or {}
        self.store.put("photos", k, None)
        if not host:
            return self.faces.gone(k)
        self.faces.gone(k, host)
        if not self._is_out(k):
            self._heirs.add(host)
        if k in self.rows and host not in self.rows:
            self.rows[host] = dict(self.rows[k])
            for u in self._undo:                                # deshacer sigue valiendo para la misma foto
                if u[0] == k:
                    u[0] = host
            self._write_rows()
        mine = self.rec.setdefault(host, {})
        if "seq" in r:
            mine["seq"] = r["seq"]
        if r.get("out") and not mine.get("out"):
            mine.update(out=r["out"], size=r.get("size"), jpg_first=True)
            self._put(host)

    # ------------------------------------------------------------------ lo que consta
    def _put(self, key: str, **kw) -> None:
        r = self.rec.setdefault(key, {})
        r.update(kw)
        if "seq" not in r:                                      # orden de llegada: dos cámaras pueden no tener la misma hora
            self._seq += 1
            r["seq"] = self._seq
        if key in self.photos:
            r["name"] = self.photos[key].name
        self.store.put("photos", key, r)

    def _still_there(self) -> None:
        """Con el disco o la tarjeta fuera no se crea otra carpeta vacía en su sitio: al volver taparía la de verdad."""
        if not os.path.isdir(self.folder):
            raise FileNotFoundError(errno.ENOENT, "La carpeta del evento no responde")

    def _flush(self) -> None:
        try:
            self.store.flush()
        except OSError as e:
            if not _full(e):
                raise
            self._no_room()

    def _add(self, key: str, prio: int) -> None:
        self._n += 1
        self._gen[key] = self._gen.get(key, 0) + 1
        old = self._queue.get(key)
        self._queue[key] = (min(prio, old[0]) if old else prio, old[1] if old and prio != NOW else self._n)
        self._put(key, state=QUEUED, reason="")
        self._wake.notify_all()
        self._touch()

    def _next(self) -> str | None:
        if self.paused or self.hold or self.watch.lost or self._stop.is_set():
            return None
        ready = []
        for k, (p, n) in self._queue.items():
            f = self.watch.files.get(k.lower())
            if k not in self._busy and f and f.status == W.READY and not f.gone:
                ready.append((p, n, k))
        if not ready:
            return None
        best = min(p for p, _, _ in ready)
        ready = [r for r in ready if r[0] == best]
        self._picks += 1
        oldest = best == REDO or (best == NEW and self._picks % OLD_EVERY == 0)
        return (min if oldest else max)(ready, key=lambda r: r[1])[2]

    # ------------------------------------------------------------------ una foto
    def work_one(self) -> bool:
        """Hace la siguiente foto de la cola. False si no hay nada que hacer ahora."""
        import engine as E
        with self._lk:
            key = self._next()
        if key is None:
            return self.faces.work_one()                        # lo último de todo, y solo si está encendido
        with self._lk:
            if key in self._busy or key not in self._queue or key not in self.photos:
                return True
            ph, gen = self.photos[key], self._gen[key]
            job = E.Photo(path=ph.path, extras=list(ph.extras), name=ph.name, same_name=ph.same_name)
            f = self.watch.files[key.lower()]
            stamp, need, prio = (f.size, f.mtime_ns, f.sha), not ph.thumb, self._queue[key][0]
            self._busy.add(key)
            self.rec[key]["state"] = WORKING                   # en el disco sigue «en cola»
            self._touch()
        t0 = time.perf_counter()
        try:
            self._do(key, gen, job, stamp, need)
            if prio != REDO:
                s = time.perf_counter() - t0
                self.seconds = s if not self.seconds else 0.8 * self.seconds + 0.2 * s
        except _Stop:
            self._back(key, gen)
        except Exception as e:                                  # una foto que falla no para las demás
            self._failed(key, gen, job, e)
        finally:
            with self._lk:
                self._busy.discard(key)
                if key in self._queue and self.rec.get(key, {}).get("state") == WORKING:
                    self.rec[key]["state"] = QUEUED
                self._flush()
                self._touch()
            self._tell()
        return True

    def _back(self, key, gen) -> None:
        with self._lk:
            if key in self.rec and self.rec[key].get("state") == WORKING:
                self.rec[key]["state"] = QUEUED

    def _failed(self, key, gen, job, e) -> None:
        with self._lk:
            if gen != self._gen.get(key) or key not in self.photos:
                return
            if isinstance(e, OSError) and _full(e):
                self._no_room()
                return self._back(key, gen)
            if not os.path.exists(job.path):                    # se ha ido la carpeta o la foto: lo dirá el vigilante
                self.watch.files[key.lower()].gone += 1
                return self._back(key, gen)
            r = self.rec[key]
            r["tries"] = r.get("tries", 0) + 1
            if r["tries"] < TRIES:
                return self._back(key, gen)
            self._queue.pop(key, None)
            self._put(key, state=FAILED, reason=str(e) or type(e).__name__)
            self._notice("failed", f"{job.name}: no se ha podido revelar ({e})", key, file=key, reason=str(e))

    def _check(self, key, gen) -> None:
        if self._stop.is_set() or self._gen.get(key) != gen or key not in self.photos:
            raise _Stop

    def _do(self, key, gen, job, stamp, need) -> None:
        import engine as E
        if need:
            E.analyze(job, self.st, people=False)               # las caras, si acaso, detrás del revelado
            try:
                now = os.stat(job.path)
            except OSError:
                raise RuntimeError("La foto ya no está") from None
            if (now.st_size, now.st_mtime_ns) != stamp[:2]:     # ha cambiado mientras se leía
                raise _Stop
            if job.error and self.rec[key].get("tries", 0) + 1 < TRIES:
                raise RuntimeError(job.error)
            with self._save_lk:
                E.forget_saved(self.wd, key)
                if not job.error:
                    E.save_session([job], self.st, self.wd, partial=True)
                    _sync(os.path.join(self.wd, key + ".thumb.jpg"))
                    _sync(job.preview_path)
        with self._lk:
            self._check(key, gen)
            ph = self.photos[key]
            if need:
                job.people = ph.people
                keep = {"extras": ph.extras, "name": ph.name, "same_name": ph.same_name}
                ph.__dict__.update({k: v for k, v in job.__dict__.items() if k not in keep})
                self._dirty = True
            r = self.rec[key]
            before, r["sha"] = r.get("sha", ""), stamp[2]
            if ph.error:
                self._queue.pop(key, None)
                self._put(key, state=ASIDE, reason=UNREADABLE)
                self._notice("aside", f"{ph.name}: no se pudo leer", key, file=key, reason=ph.error)
                return
            if need:
                was, r["id"] = r.get("id"), [f"{ph.dhash:x}", ph.when.isoformat() if ph.when else ""]
                if before != stamp[2]:
                    r.pop("ev", None)
                    self._same_shot(key, ph, r, was if before else None)
                    if (self.rec.get(key) or {}).get("state") == LATE:
                        return
            self._calibrate()
            self._rules(ph, r)
            self._propose(ph)
            if not ph.keep:
                self._queue.pop(key, None)
                self._put(key, state=ASIDE, reason=ph.reason)
                return
            c, st, s = copy.copy(ph), dataclasses.replace(self.st), self._sig(ph)
            self._put(key)
        if not self._room():
            raise G.NoSpace(errno.ENOSPC, "No queda sitio en el disco")
        img = D.develop(c, st, self.folder, self.long_side, f"{c.path}#{stamp[2][:12]}")
        exif = E.build_exif(c, self.version) if st.keep_exif else b""
        tmp = os.path.join(self.stage, key + ".jpg")
        try:
            size = D.save(img, tmp, exif)
        except OSError:
            for p in (tmp, tmp + ".part"):                      # a medias por falta de sitio: no lo ocupa
                if os.path.exists(p):
                    os.remove(p)
            raise
        del img
        with self._lk:
            self._check(key, gen)
            name = self._out_name(key)
            self.store.put("outs", name, key)                   # antes de escribirlo ya consta que es nuestro
            self.store.flush()
            self._still_there()
            os.makedirs(self.dir, exist_ok=True)
            os.replace(tmp, os.path.join(self.dir, name))
            old = r.get("out")
            if r.pop("jpg_first", None):
                self._notice("redone", f"{ph.name}: ha llegado el RAW y se ha rehecho con él", key, file=key)
            r.pop("tries", None)
            self._queue.pop(key, None)
            self._put(key, state=DONE, reason="", out=name, size=size, sig=s,
                      at=dt.datetime.now().isoformat(timespec="seconds"))
            self.store.flush()
            if old and old != name:
                self._drop_out(old)
            if s != self._sig(ph):                              # ha cambiado algo mientras se revelaba
                self._add(key, NEW)

    def _sig(self, ph) -> str:
        # hasta fijar el color de la sesión cuenta solo el estilo: las primeras se rehacen una vez, al fijarlo
        st = self.st if self.fixed else dataclasses.replace(self.st, style=self._base)
        return D.sig(ph, st, self.folder, self.long_side)

    # ------------------------------------------------------------------ archivos de «Directo»
    def _out_name(self, key: str) -> str:
        """`<foto>.jpg`; si ahí hay un archivo que no es nuestro, `<foto>-2.jpg`."""
        base, i = self.photos[key].name, 1
        owners = self.store.data.get("outs", {})
        while True:
            name = f"{base}.jpg" if i == 1 else f"{base}-{i}.jpg"
            owner = owners.get(name)
            used = owner not in (None, key) and (self.rec.get(owner) or {}).get("out") == name
            if not used and (owner is not None or not os.path.exists(os.path.join(self.dir, name))):
                return name
            i += 1

    def _rename_out(self, key: str) -> None:
        r = self.rec.get(key) or {}
        old = r.get("out")
        if not old:
            return
        name = self._out_name(key)
        if name == old:
            return
        self.store.put("outs", name, key)
        self.store.flush()
        try:
            os.replace(os.path.join(self.dir, old), os.path.join(self.dir, name))
        except OSError:
            self._add(key, NEW)
            return
        self._put(key, out=name)
        self.store.put("outs", old, None)
        self._notice("same_name", f"{old} se llama ahora {name}: hay otra foto con el mismo nombre", key, file=key,
                     before=old, now=name)

    def _drop_out(self, name: str) -> None:
        """Quita un JPG del directo que ya no es de nadie (nunca un original: solo los que hicimos nosotros)."""
        if name in self.store.data.get("outs", {}) and not any(r.get("out") == name for r in self.rec.values()):
            try:
                os.remove(os.path.join(self.dir, name))
            except FileNotFoundError:
                pass
            except OSError:
                return
            self.store.put("outs", name, None)

    # ------------------------------------------------------------------ reglas foto a foto
    def _scene(self, ph=None) -> str:
        import engine as E
        import styles as S
        if self.st.style_name in S.PRESETS:
            return self.st.style_name
        return self.suggested or (E.photo_scene(ph) if ph else "")

    def _analysed(self) -> list:
        return [p for p in self.photos.values() if p.thumb and not p.error]

    def _calibrate(self, restoring: bool = False) -> None:
        """Curva y color de la sesión: se afinan con las primeras fotos y quedan fijos con `CAL_N`."""
        import engine as E
        import styles as S
        sig, saved = self._base_sig(), self.store.get("meta", "calibration") or {}
        self.fixed = saved.get("base") == sig
        if self.fixed:
            self.suggested = saved.get("scene", "")
            self.st.style = dict(self._base, **saved["values"])
            return
        ok = self._analysed()
        if len(ok) < 3:
            self.st.style = dict(self._base)
            return
        ok = sorted(ok, key=_when)[:CAL_N]
        tmp = [copy.copy(p) for p in ok]
        self.suggested = S.detect_scene(tmp)[0]
        st = dataclasses.replace(self.st, style=dict(self._base))
        values = E.calibrate_session(tmp, st)
        self.st.style = dict(self._base, **values)
        if len(ok) >= CAL_N:
            self.fixed = True
            self.store.put("meta", "calibration", {"base": sig, "values": values, "scene": self.suggested})
            if self.auto:
                self._notice("scene", f"Parece {self.suggested}. Se revela con el estilo básico hasta que elijas uno",
                             scene=self.suggested)
            if not restoring:
                self._redo_changed()

    def _redo_changed(self) -> None:
        """Pone a rehacer, detrás de lo demás, las que ya no salen igual (o sin analizar)."""
        for k, ph in self.photos.items():
            r = self.rec.get(k) or {}
            if not ph.thumb and not ph.error:
                if k not in self._queue and r.get("state") not in (SKIPPED, LATE, LEFT):
                    self._add(k, NEW)
            elif r.get("state") == DONE and k not in self._busy:
                self._rules(ph, r)
                if r.get("sig") != self._sig(ph):
                    self._add(k, REDO)

    def _rules(self, ph, r: dict) -> None:
        import engine as E
        key = os.path.basename(ph.path)
        scene = self._scene(ph)
        if scene and ph.crop_scene != scene:
            E.replan_crop(ph, scene)
        if not self.st.smart_crop and "Original" in ph.crops:
            ph.best = "Original"
        if "ev" not in r:
            r["ev"] = self._even(ph)
        ph.ev = r["ev"]
        one = copy.copy(ph)                                     # quemada o negra sin arreglo: solo depende de ella
        E.cull([one], dataclasses.replace(self.st, cull_focus=False, cull_dupes=False, cull_eyes=False))
        ph.keep, ph.reason, ph.reviewed = one.keep, one.reason, False
        if key in self.rows:
            E.apply_review_row(ph, self.rows[key])

    def _even(self, ph) -> float:
        """Exposición igualada con las `EQ_PREV` fotos anteriores (las de después no la cambian)."""
        import engine as E
        if not self.st.uniform:
            return ph.ev_auto
        prev = sorted((p for p in self._analysed() if p is not ph and _when(p) < _when(ph)), key=_when)[-EQ_PREV:]
        me = copy.copy(ph)
        me.ev = me.ev_auto
        E.equalize_exposure([copy.copy(p) for p in prev] + [me])
        return round(me.ev, 4)

    def _propose(self, ph) -> None:
        """Propone (no aparta) movidas, ojos cerrados y repetidas, comparando con las vecinas en el tiempo."""
        import engine as E
        if not self.propose:
            return
        near = sorted(self._analysed(), key=_when)
        i = next((j for j, p in enumerate(near) if p is ph), 0)
        near = near[max(0, i - WINDOW // 2):i + WINDOW // 2 + 1]
        cs = [copy.copy(p) for p in near]
        E.cull(cs, dataclasses.replace(self.st, cull_eyes=True))    # aquí solo se propone, así que los ojos también
        for p, c in zip(near, cs):
            k = os.path.basename(p.path)
            p.fix = c.fix
            if c.keep or p.reviewed or not p.keep:
                self.proposals.pop(k, None)
            else:
                self.proposals[k] = c.reason

    def set_propose(self, on: bool) -> None:
        """Proponer descartes o no. Al apagarlo se quitan las propuestas; al encenderlo se miran otra vez todas."""
        with self._lk:
            if on == self.propose:
                return
            self.propose = on
            self.proposals.clear()
            if on:
                for ph in self._analysed()[::WINDOW // 2] + self._analysed()[-1:]:
                    self._propose(ph)
            self._touch()

    # ------------------------------------------------------------------ lo decidido a mano
    def decide(self, key: str, crop=None, **kw) -> None:
        """Lo que decide la persona: keep, best, look, bw_style, lut_strength, bokeh, speed, retouch, fav, enhance; `crop` =
        recorte «Personalizado». Se guarda al momento, aunque la foto aún no se haya analizado."""
        import engine as E
        bad = set(kw) - set(HAND)
        if bad:
            raise ValueError(f"No se puede decidir {', '.join(sorted(bad))}")
        with self._lk:
            ph = self.photos[key]
            self._sync_rows()
            if self._is_out(key) and "keep" in kw:
                if not kw["keep"]:
                    self.leave_out([key])
                    return
                self.add_late([key])                            # aceptarla es añadirla al evento
            row = dict(self.rows.get(key) or {}, **kw)
            if crop is not None:
                row["crop"], row["best"] = [float(v) for v in crop], kw.get("best", E.CUSTOM_CROP)
            if "best" in kw or crop is not None:
                row["live"] = dict(row.get("live") or {}, hand=["best"])    # el recorte es suyo: el cierre no lo cambia
            if "keep" in kw:
                row["reviewed"] = True
                row["reason"] = "" if kw["keep"] else (ph.reason or "Descartada a mano")
            before = copy.deepcopy(self.rows.get(key))
            self.rows[key] = row
            try:
                self._write_rows()
            except OSError:                                     # no se ha guardado: tampoco consta como decidido
                self._set_row(key, before)
                raise
            self._undo = self._undo[-199:] + [[key, before, copy.deepcopy(row)]]
            self._apply_row(key)

    def _set_row(self, key: str, row: dict | None) -> None:
        if row is None:
            self.rows.pop(key, None)
        else:
            self.rows[key] = copy.deepcopy(row)

    def undo(self) -> str | None:
        """Deshace la última decisión tomada aquí y devuelve su foto (None si no hay). Si esa foto se ha decidido después
        en otro sitio (la revisión de Events) o el archivo es ya otra foto, se salta."""
        import engine as E
        with self._lk:
            self._sync_rows()
            while self._undo:
                key, before, after = self._undo[-1]
                if key not in self.photos or self.rows.get(key) != after:
                    self._undo.pop()
                    continue
                self._set_row(key, before)
                try:
                    self._write_rows()
                except OSError:
                    self._set_row(key, after)
                    raise
                self._undo.pop()
                ph = self.photos[key]
                if ph.thumb and not ph.error:
                    ph.crops.pop(E.CUSTOM_CROP, None)
                    ph.best = E.suggested_crop(ph)
                    E.apply_review_row(ph, {})                  # como si nadie hubiera decidido; luego, su fila
                    self._apply_row(key)
                    self._propose(ph)
                self._touch()
                return key
            return None

    def can_undo(self) -> bool:
        with self._lk:
            return bool(self._undo)

    def _apply_row(self, key: str) -> None:
        """Lleva a la foto lo que hay en su fila y, si cambia cómo sale, la vuelve a revelar."""
        ph, r = self.photos.get(key), self.rec.get(key)
        if ph is not None and r and r.get("state") in (LATE, LEFT) and not self._is_out(key):
            self._let_in(key)                                   # aceptada en la revisión de Events
            self._write_rows()
            self._tell_late()
            return
        if ph is None or r is None or not ph.thumb or ph.error:
            return
        self._rules(ph, r)
        if ph.reviewed:
            self.proposals.pop(key, None)
        state = r.get("state")
        if ph.keep and (state == ASIDE or (state == DONE and r.get("sig") != self._sig(ph))):
            self._add(key, NOW)
        elif not ph.keep and state == QUEUED and key not in self._busy:
            self._queue.pop(key, None)
            self._put(key, state=DONE if r.get("out") and r.get("sig") else ASIDE, reason=ph.reason)
        elif state == ASIDE:
            self._put(key, reason=ph.reason)
        self._flush()
        self._touch()

    def _same_shot(self, key: str, ph, r: dict, was) -> None:
        """¿Vale para esta foto lo que se decidió de la que había antes con su nombre o su contenido?"""
        import engine as E
        if was:
            same = was[1] == r["id"][1] and bin(int(was[0], 16) ^ ph.dhash).count("1") <= 6
            if not same and self.rows.pop(key, None):
                self._write_rows()
                self._notice(W.REPLACED, f"{ph.name}: hay otra foto con el mismo nombre. Lo que decidiste de la anterior no "
                                         "se le aplica", key, file=key)
            if not same and self.closed() and self.store.get("meta", "late_mode") != ADD:
                return self._hold_late([key])                   # otra foto con su nombre: también ha llegado tarde
        if r.get("jpg_first") and key in self.rows and E._foreign_twin(ph):
            self.rows.pop(key)
            self._write_rows()
            self._notice(W.REPLACED, f"{ph.name}: el JPG es de otra cámara. Lo que decidiste de él no se aplica al RAW", key,
                         file=key)
        for k, o in list(self.rec.items()):                     # ¿es una a la que han cambiado el nombre?
            if k != key and o.get("sha") == r["sha"] and k in self.photos and not os.path.exists(self.photos[k].path):
                if k in self.rows and key not in self.rows:
                    self.rows[key] = self.rows.pop(k)
                    for u in self._undo:
                        if u[0] == k:
                            u[0] = key
                    self._write_rows()
                self.faces.gone(k, key)
                self._forget(k)
                break

    def _forget(self, key: str) -> None:
        stem = os.path.splitext(key)[0].lower()
        self._queue.pop(key, None)
        self._gen[key] = self._gen.get(key, 0) + 1
        self.photos.pop(key, None)
        self.proposals.pop(key, None)
        r = self.rec.pop(key, {})
        self.store.put("photos", key, None)
        self.watch.files.pop(key.lower(), None)
        self._stems.get(stem, set()).discard(key)
        self._groups[stem] = [t for t in self._groups.get(stem, ()) if os.path.basename(t.path) != key]
        if not self._stems.get(stem):
            self._stems.pop(stem, None)
            self._groups.pop(stem, None)
        if r.get("out"):
            self._drop_out(r["out"])
        self._clear(W.MISSING, key)

    def _rows_path(self) -> str:
        return os.path.join(self.wd, "revision.json")

    def _read_rows(self, first: bool = False) -> list[str]:
        """Lee lo decidido si otro (la revisión de Events) lo ha guardado. Devuelve las fotos que cambian."""
        try:
            s = os.stat(self._rows_path())
            stat = (s.st_size, s.st_mtime_ns)
        except OSError:
            return []
        if stat == self._rows_stat:
            return []
        try:
            with open(self._rows_path(), encoding="utf-8") as f:
                d = json.load(f)
            rows = {k: v for k, v in d.items() if k != "_meta" and isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            if first:
                self._notice("review", "No se puede leer lo decidido en la revisión (el archivo está dañado)")
            return []
        self._rows_stat = stat
        self._review_meta = dict(d.get("_meta") or {})
        changed = [k for k, v in rows.items() if self.rows.get(k) != v]
        self.rows.update(rows)
        return changed

    def _sync_rows(self) -> None:
        for k in self._read_rows():
            self._apply_row(k)

    def _write_rows(self) -> None:
        import engine as E
        self._still_there()
        os.makedirs(self.wd, exist_ok=True)
        meta = {k: v for k, v in self._review_meta.items() if k not in ("saved_at", "reviewed")} or {"stage": "revisando"}
        touched = [self.photos[k] for k in self.rows if k in self.photos]
        if os.path.exists(self._rows_path()) and self._rows_stat is None:
            # estaba dañado: se aparta antes de escribir encima
            os.replace(self._rows_path(), self._rows_path() + ".dañado")
        E.save_review(touched, self.wd, meta, rows_of=self.rows)
        s = os.stat(self._rows_path())
        self._rows_stat = (s.st_size, s.st_mtime_ns)

    def _sync_retouch(self) -> None:
        """Un retoque guardado en Studio o en Edits se nota mirando sus archivos cada pocos segundos."""
        if self.clock() - self._retouch_at < 3:
            return
        self._retouch_at = self.clock()
        now = {}
        for sub in ("studio", "edits"):
            try:
                with os.scandir(os.path.join(self.folder, ".phootflow", sub)) as it:
                    for e in it:
                        if e.name.endswith(".json"):
                            now[sub, e.name[:-5]] = e.stat().st_mtime_ns
            except OSError:
                pass
        old, self._retouch = self._retouch, now
        for k in {k for k, _ in now.items() ^ old.items()}:
            r = self.rec.get(k[1]) or {}
            if k[1] in self.photos and r.get("state") == DONE and r.get("sig") != self._sig(self.photos[k[1]]):
                self._add(k[1], NOW)

    # ------------------------------------------------------------------ disco
    def _room(self) -> bool:
        try:
            free = self._free = shutil.disk_usage(self.wd).free
        except OSError:
            return not self.hold
        if free < self.min_free:
            self._no_room(free)
        elif self.hold and free >= self.min_free * 1.05:
            with self._lk:
                self.hold = ""
                self._clear("disk")
                self._wake.notify_all()
        return not self.hold

    def _no_room(self, free: int | None = None) -> None:
        with self._lk:
            if not self.hold:
                left = f" (quedan {coma(free / 2 ** 30):.1f} GB)" if free is not None else ""
                self.hold = f"Queda poco sitio en el disco{left}: el directo espera y sigue solo cuando haya sitio"
                self._notice("disk", self.hold, free=free, need=self.min_free)

    def _save_all(self) -> None:
        """Pasa el análisis al `analisis.json` completo, que es el que leen Events y los demás módulos."""
        import engine as E
        if not self._dirty:
            return
        with self._save_lk:
            with self._lk:
                phs = []
                for p in self.photos.values():
                    c = copy.copy(p)
                    c.ev, c.crops = p.ev_auto, {k: v for k, v in p.crops.items() if k != E.CUSTOM_CROP}
                    if c.best not in c.crops:                   # lo del directo no va en el análisis
                        c.best = E.suggested_crop(c)
                    phs.append(c)
                self._dirty = False
            try:
                self._still_there()
                E.save_session(phs, self.st, self.wd)
                self._saved_at = self.clock()
            except OSError as e:
                self._dirty = True
                if not _full(e):
                    raise
                self._no_room()

    # ------------------------------------------------------------------ lo que se cuenta
    # de más a menos grave; «paused» no es un aviso guardado: lo da `alert()` mientras dure la pausa
    ORDER = (W.FOLDER_LOST, "disk", "review", "recovered", "internal", "copy", "failed", W.DAMAGED, "aside", "late", W.MISSING,
             "paused", W.REPLACED, "renamed", "same_name", "redone", "scene")
    LASTING = (W.FOLDER_LOST, "disk", "late")                           # siguen mientras dure la causa, aunque se hayan visto

    def _notice(self, kind: str, text: str, about: str = "", **data) -> None:
        """`kind` y `data` son para la ventana, que pone sus palabras; `text` es para registros y pruebas."""
        with self._lk:
            self.notices = [n for n in self.notices if (n["kind"], n["about"]) != (kind, about)]
            self._notice_id += 1
            self.notices.append({"id": self._notice_id, "kind": kind, "text": text, "about": about, "data": data,
                                 "at": dt.datetime.now().isoformat(timespec="seconds"), "seen": False})
            if len(self.notices) > 300:                         # las vistas, fuera primero
                drop = next((i for i, n in enumerate(self.notices) if n["seen"]), 0)
                self.notices.pop(drop)
            self._touch()

    def _clear(self, kind: str, about: str = "") -> None:
        with self._lk:
            self.notices = [n for n in self.notices if (n["kind"], n["about"]) != (kind, about)]
            self._touch()

    def ack(self, notice_id: int) -> None:
        with self._lk:
            for n in self.notices:
                if n["id"] == notice_id:
                    n["seen"] = True
            self._touch()

    def alert(self) -> dict | None:
        """El único aviso que hay que enseñar, el más grave sin ver: {id, kind, data, …}, o None."""
        with self._lk:
            un = [n for n in self.notices if not n["seen"] or n["kind"] in self.LASTING]
            if self.paused:
                un.append({"id": 0, "kind": "paused", "text": "En pausa", "about": "", "at": "", "seen": False,
                           "data": {"waiting": len(self._queue)}})
            rank = {k: i for i, k in enumerate(self.ORDER)}
            return dict(min(un, key=lambda n: (rank.get(n["kind"], 99), -n["id"]))) if un else None

    def status(self) -> dict:
        """Cifras para la pantalla."""
        with self._lk:
            states = [r.get("state") for k, r in self.rec.items() if k in self.photos]
            n = {s: states.count(s) for s in (QUEUED, WORKING, DONE, ASIDE, FAILED, SKIPPED)}
            files = self.watch.files.values()
            left = n[QUEUED] + n[WORKING]
            last = self.store.get("meta", "last_arrival") if self.store else None
            return dict(n, photos=len(self.photos), to_review=sum(self._to_review(k, p) for k, p in self.photos.items()),
                        last_arrival=last, last_age=max(0.0, time.time() - last) if last else None,
                        free=self._free, room_for=self._room_for(), proposed=len(self.proposals),
                        kept=sum(p.keep for p in self.photos.values()),
                        favourites=sum(p.fav for p in self.photos.values()),
                        arriving=sum(f.status == W.WAITING for f in files),
                        damaged=sum(f.status == W.BROKEN for f in files),
                        missing=sum(f.gone >= 2 for f in files),
                        copying=sum(len(s.todo) for s in self.sources), paused=self.paused, hold=self.hold,
                        late=states.count(LATE), closed=self.closed(), watching=self.watching(),
                        to_deliver=self._new_since_close(), faces=self.faces.status(),
                        folder_lost=self.watch.lost, scene=self.suggested, seconds=round(self.seconds, 2),
                        eta=round(left * self.seconds / max(1, self.workers), 1), alert=self.alert())

    def _new_since_close(self) -> int:
        """Añadidas después del último cierre: esperan a otro cierre para entrar en la entrega."""
        if not self.store or not self.closed():
            return 0
        done = self.store.data.get("closed", {})
        return sum(k not in done and not p.error and not p.live.get("out") for k, p in self.photos.items())

    @staticmethod
    def _why_code(reason: str) -> str:
        """blurry, eyes o repeated: el motivo de `engine.cull` sin su frase."""
        for start, code in (("Desenfocada", "blurry"), ("Ojos", "eyes"), ("Ráfaga", "repeated"), ("Casi", "repeated")):
            if reason.startswith(start):
                return code
        return ""

    def _to_review(self, key: str, ph) -> bool:
        """Ya se puede ver y nadie ha decidido."""
        r = self.rec.get(key) or {}
        return bool(ph.thumb) and not ph.reviewed and (bool(r.get("out")) or r.get("state") == ASIDE)

    def _room_for(self) -> int | None:
        """Para cuántas fotos como las de hoy queda sitio antes de parar (None si aún no se sabe)."""
        if self._free is None or not self.photos:
            return None
        files = sum(f.size for f in self.watch.files.values() if f.sha and f.size > 0)
        outs = [r["size"] for r in self.rec.values() if r.get("size")]
        # lo que ocupa la foto, su JPG del directo y ~0,5 MB de vista previa y miniatura
        each = files / len(self.photos) + (sum(outs) / len(outs) if outs else 0) + 512 * 1024
        return max(0, int((self._free - self.min_free) / each))

    def wall(self, which: str = "kept") -> list[dict]:
        """Fotos para la pantalla del evento, en orden de toma: «kept» = conservadas a mano o favoritas, «fav» = favoritas,
        «all» = también las que no se han mirado, salvo las que se propone descartar. Nunca descartadas, apartadas, tardías ni
        las quitadas con `wall_hide`. Son los JPG de «Directo»; nada sale del equipo. `version` cambia si se vuelve a revelar."""
        ok = {"kept": lambda k, p: p.reviewed or p.fav, "fav": lambda k, p: p.fav,
              "all": lambda k, p: p.reviewed or p.fav or k not in self.proposals}[which]
        with self._lk:
            off = self.store.data.get("wall_off", {}) if self.store else {}

            def want(k, p):
                return p.keep and not p.error and k not in off and ok(k, p) and self.rec[k].get("state") not in (
                    ASIDE, FAILED, LATE, LEFT)
            return [{"key": k, "name": p.name, "path": os.path.join(self.dir, self.rec[k]["out"]), "fav": p.fav,
                     "version": self.rec[k].get("at", "")}
                    for k, p in sorted(self.photos.items(), key=lambda kv: _when(kv[1]))
                    if (self.rec.get(k) or {}).get("out") and want(k, p)]

    def wall_hide(self, key: str, on: bool = True) -> None:
        """Quita una foto de la pantalla del evento (o la devuelve). No la descarta: solo deja de salir en la sala."""
        with self._lk:
            self.store.put("wall_off", key, True if on else None)
        try:
            self.store.flush()
        except OSError:                                         # vale ya; llega al disco con lo siguiente que se guarde
            pass

    def wall_hidden(self) -> list[str]:
        with self._lk:
            return [k for k in self.store.data.get("wall_off", {}) if k in self.photos] if self.store else []

    def listing(self) -> list[dict]:
        """Las fotos en orden de toma, con su estado y lo que se propone; `seq` = el orden en que llegaron."""
        with self._lk:
            return [{"key": k, "name": p.name, "state": (self.rec.get(k) or {}).get("state", QUEUED),
                     "reason": (self.rec.get(k) or {}).get("reason", ""), "keep": p.keep, "fav": p.fav,
                     "reviewed": p.reviewed, "version": (self.rec.get(k) or {}).get("at", ""),
                     "seq": (self.rec.get(k) or {}).get("seq", 0), "proposal": self.proposals.get(k, ""),
                     "proposal_code": self._why_code(self.proposals.get(k, "")),
                     "out": os.path.join(self.dir, self.rec[k]["out"]) if (self.rec.get(k) or {}).get("out") else ""}
                    for k, p in sorted(self.photos.items(), key=lambda kv: _when(kv[1]))]

    def idle(self) -> bool:
        with self._lk:
            return not self._queue and not self._busy and not self.watch.waiting() and not self.watch.more \
                and not any(s.more for s in self.sources)

    def _touch(self) -> None:
        self._changed = True

    def _tell(self) -> None:
        """Avisa a la ventana como mucho cuatro veces por segundo, desde el hilo que sea."""
        with self._lk:
            if not self.on_change or not self._changed or self.clock() - self._told_at < 0.25:
                return
            self._changed, self._told_at = False, self.clock()
        try:
            self.on_change()
        except Exception:                                       # la ventana no puede parar el directo
            pass
