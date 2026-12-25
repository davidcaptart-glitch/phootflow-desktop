"""Publicar para los invitados desde la carpeta en directo (sin Qt; D-346, D-350). La web y el servidor van aparte, en
`PhootFlow Capture Live` (contrato en su `docs/CONTRATO.md`).

    g = Guests(cfg, sesion); g.open({"title": …, "studio": …}); g.start(); g.link(); g.state(); g.stop()

- **Apagado** sin `server` en `%APPDATA%\\PhootFlow\\invitados.json`: `enabled()` False y nada sale a la red (solo https, salvo este
  equipo, para pruebas).
- **Qué sale** (`set_which`): las que conservas (de fábrica), solo las favoritas o solo las elegidas una a una (`choose`). Nunca lo que no
  has mirado, ni lo descartado, apartado o quitado de la pantalla del evento (`session.wall`).
- **Quién sale**: antes de cada tanda, la regla común de compartir (`collab.transport.module_share.plan`) sobre el original y su gemelo.
  Con un «no» no sube, y si ya estaba se retira. Si un espacio no se puede leer, no sube nada nuevo.
- **Qué sube**: tres copias reducidas sin metadatos (480, 1600 y 2048 px) hechas del JPG de «Directo». El original no sale nunca.
- **Marca de agua**: pequeña en la esquina de fábrica; cambiarla vuelve a subir las copias. Las fotos de los invitados no la llevan: no son tuyas.
- **Sin cobertura**: espera y sigue; todo lo publicado consta en `directo.json`, así que al reabrir no se repite ni se olvida.
- El enlace y la clave de publicar van cifrados con DPAPI (`directo\\invitados\\<huella>.bin`), nunca en `directo.json` ni en el registro.
- `answer`, `look` y `accept` usan la red: la ventana los llama en un hilo.
- **Peticiones de retirar** y **fotos de los invitados** (`inbox`): las decides tú (`answer`, `accept`). Lo retirado a petición queda además
  «no compartir» en LIBRARY. Lo aceptado se guarda en `<salida>/Invitados`, aparte de tus fotos, y sale como una más.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import secrets as pysecrets
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import store as ST

KEPT, FAV, HAND = "kept", "fav", "hand"
CLEAN, CORNER, TILED = "clean", "basic", "high"            # perfiles de `protection`; el pequeño de la esquina, de fábrica (D-375)
WHICH = (KEPT, FAV, HAND)
SIZES = (("mini", 480, 80), ("media", 1600, 84), ("grande", 2048, 88))
DAYS = 30                                                   # D-124, D-350
WARN_DAYS = 3                                               # desde cuándo se avisa de que se van a borrar
BATCH = 8                                                   # fotos por tanda: las primeras se ven enseguida
ASK_EVERY = 30.0                                            # cada cuánto se miran peticiones y fotos de invitados
CHECK_EVERY = 60.0                                          # y si ha aparecido un «no» en algo ya publicado
MAX_REPLY, MAX_PHOTO = 4 << 20, 9 << 20
MAX_SIDE = 4096
S, P = "guests", "guest_photos"                             # secciones de directo.json
TIMEOUT = 30


class GuestError(RuntimeError):
    def __init__(self, code: str, status: int = 0):
        super().__init__(code)
        self.code, self.status = code, status


class Offline(GuestError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def config_path(cfg: str) -> str:
    return os.path.join(cfg, "invitados.json")


def _ends_path(cfg: str) -> str:
    return os.path.join(cfg, "directo", "invitados", "plazos.json")


_ends_lk = threading.Lock()


def _ends(cfg: str) -> dict:
    try:
        with open(_ends_path(cfg), encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("until"), (int, float))}
    except (OSError, ValueError, AttributeError):
        return {}


def _note_end(cfg: str, who: str, row: dict | None) -> None:
    """Apunta (o quita) hasta cuándo dura una galería, para avisar sin tener abierto el evento. Sin enlaces ni claves."""
    with _ends_lk:
        d = _ends(cfg)
        if d.get(who) == row:
            return
        d.pop(who, None)
        if row:
            d[who] = row
        try:
            os.makedirs(os.path.dirname(_ends_path(cfg)), exist_ok=True)
            tmp = _ends_path(cfg) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, _ends_path(cfg))
        except OSError:
            pass                                            # se queda sin aviso; la galería no depende de esto


def days_left(until: float, now: float | None = None) -> int:
    """Días de calendario: 0 = hoy, 1 = mañana."""
    now = time.time() if now is None else now
    return max(0, (dt.date.fromtimestamp(until) - dt.date.fromtimestamp(now)).days)


def expiring(cfg: str, days: float = WARN_DAYS, now: float | None = None) -> list[dict]:
    """Las galerías que se borran en `days` días, la primera la que antes: {title, folder, until, left (días de calendario)}."""
    now = time.time() if now is None else now
    rows = [dict(v, left=days_left(v["until"], now)) for v in _ends(cfg).values() if now < v["until"] <= now + days * 86400]
    return sorted(rows, key=lambda r: r["until"])


def server(cfg: str) -> str:
    """La dirección del servidor, o «» si no hay o no es segura."""
    try:
        with open(config_path(cfg), encoding="utf-8") as f:
            url = str(json.load(f).get("server") or "").strip().rstrip("/")
    except (OSError, ValueError, AttributeError):
        return ""
    u = urllib.parse.urlsplit(url)
    if u.username or u.query or u.fragment or not u.hostname:
        return ""
    return url if u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")) else ""


def enabled(cfg: str) -> bool:
    return bool(server(cfg))


def _secret() -> str:
    return pysecrets.token_urlsafe(32)                      # 256 bits, 43 letras


def _slug(text: str, used) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower().translate(str.maketrans("áéíóúüñ", "aeiouun"))).strip("-")[:24] or "g"
    out, n = base, 2
    while out in used:
        out, n = f"{base}-{n}", n + 1
    return out


def moment_at(moments: list[dict], when: dt.datetime | None, first: dt.datetime | None) -> str:
    """El momento de una foto por su hora: el último que ya había empezado. Las horas van en orden y, si una es menor que la anterior,
    es del día siguiente (el baile a las 00:30)."""
    if not when or not first:
        return ""
    day, prev, got = first.date(), None, ""
    for m in moments:
        try:
            t = dt.time.fromisoformat(m.get("from") or "")
        except ValueError:
            continue
        if prev is not None and t < prev:
            day += dt.timedelta(days=1)
        prev = t
        if dt.datetime.combine(day, t) <= when.replace(tzinfo=None):
            got = m["id"]
    return got


def allowed(cfg: str, want: dict) -> tuple[dict, dict, list[str]]:
    """(lo que puede salir, {foto: motivo}, espacios que no se han podido leer). `want` = {foto: {sources: [original, gemelo]}}. La regla es la
    común de compartir; aquí solo se le pregunta. Vale para el servidor, la nube y la wifi."""
    from collab.transport import module_share as MS
    items = [MS.Item(p, os.path.basename(p), key=k, source=p) for k, w in want.items() for p in w["sources"] if os.path.isfile(p)]
    lost = {k for k, w in want.items() if not any(os.path.isfile(p) for p in w["sources"])}
    plan = MS.plan(cfg, items) if items else {"blocked": [], "blocked_why": [], "errors": []}
    no = {}
    for it, why in zip(plan["blocked"], plan["blocked_why"]):
        no.setdefault(it.key, why)
    return {k: w for k, w in want.items() if k not in no and k not in lost}, no, list(plan["errors"])


class Guests:
    def __init__(self, cfg: str, session, account=None, on_change=None, opener=None):
        """`account()` = cabeceras con que el servidor sabe que este fotógrafo puede abrir galerías (la cuenta PhootFlow, cuando se
        encienda); se piden solo al crear la galería."""
        from storage.secrets import SecretFile
        self.cfg, self.s, self.account, self.on_change = cfg, session, account, on_change
        import net
        self._opener = opener or urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=net.context()))
        who = hashlib.sha256(os.path.normcase(session.out).encode("utf-8")).hexdigest()[:24]
        self.who = who
        self.keys = SecretFile(os.path.join(cfg, "directo", "invitados", who + ".bin"))
        self.tmp = os.path.join(session.wd, "invitados")    # copias mientras suben; no queda ninguna
        self.dir = os.path.join(session.out, "Invitados")   # las fotos de los invitados que aceptas
        self.offline = False
        self.error = ""
        self.unread: list[str] = []                         # espacios que no se han podido leer: nada nuevo sale
        self.blocked: dict[str, str] = {}                   # foto -> por qué no puede salir
        self._asked = self._checked = -1e9
        self._sum = None
        self._lk = threading.RLock()                        # lo que se guarda
        self._go = threading.Lock()                         # una pasada cada vez
        self._stop, self._poke = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None

    # -------------------------------------------------------------- lo guardado
    def _get(self, k, default=None):
        return self.s.store.get(S, k, default) if self.s.store else default

    def _put(self, **kw) -> None:
        with self._lk:
            for k, v in kw.items():
                self.s.store.put(S, k, v)
            self._flush()
            if {"until", "closed", "closing", "event", "let"} & set(kw):
                on = self.is_open() and not self._get("closing") and self._get("let") != self._get("until")
                _note_end(self.cfg, self.who, {"until": self._get("until"), "title": self._get("event", {}).get("title", ""), "folder": self.s.folder} if on else None)

    def _flush(self) -> None:
        try:
            self.s.store.flush()
        except OSError:
            pass                                            # llega al disco con lo siguiente que se guarde

    def is_open(self) -> bool:
        return bool(self._get("opened")) and not self._get("closed")

    # -------------------------------------------------------------- lo que decide el fotógrafo
    def open(self, event: dict, days: int = DAYS, download: bool = True, upload: bool = False, which: str = KEPT,
             mark: str = CORNER, moments=(), groups=()) -> None:
        """Abre la galería (sin red, en cuanto la haya). `event`: title, date, place, studio, contact. `mark` = perfil de marca de agua."""
        if not enabled(self.cfg):
            raise GuestError("off")
        if self.is_open():
            raise GuestError("already_open")
        ev = self._clean_event(event)
        if not ev["title"] or not ev["studio"]:
            raise GuestError("event")
        self.keys.write({"enlace": _secret(), "clave": _secret()})
        with self._lk:
            for k in self.s.store.section(S):
                self.s.store.put(S, k, None)
            for k in self.s.store.section(P):
                self.s.store.put(P, k, None)
        self._put(opened=time.time(), until=time.time() + max(1, min(366, days)) * 86400, event=ev, download=bool(download),
                  upload=bool(upload), which=which if which in WHICH else KEPT, mark=mark, moments=[], groups=[], dirty=True)
        if moments or groups:
            self.configure(moments=moments, groups=groups)
        self.poke()

    @staticmethod
    def _clean_event(d: dict) -> dict:
        return {k: str(d.get(k) or "").strip()[:120] for k in ("title", "date", "place", "studio", "contact")}

    def configure(self, **kw) -> None:
        """event, days (desde hoy), download, upload, which, mark, cover, moments [{name, from «HH:MM»}], groups [nombre]."""
        out = {}
        if "event" in kw:
            ev = self._clean_event(dict(self._get("event", {}), **kw["event"]))
            if not ev["title"] or not ev["studio"]:
                raise GuestError("event")
            out["event"] = ev
        if "days" in kw:
            out["until"] = time.time() + max(1, min(366, int(kw["days"]))) * 86400
        for k in ("download", "upload"):
            if k in kw:
                out[k] = bool(kw[k])
        if kw.get("which") in WHICH:
            out["which"] = kw["which"]
        for k in ("mark", "cover"):
            if k in kw:
                out[k] = str(kw[k] or "")
        for k in ("moments", "groups"):
            if k in kw:
                had = self._get(k, [])
                old, ids, used, rows = {r["name"]: r["id"] for r in had}, {r["id"] for r in had}, set(), []
                for r in kw[k]:
                    r = r if isinstance(r, dict) else {"name": r}
                    name = str(r.get("name") or "").strip()[:60]
                    if not name or any(x["name"] == name for x in rows):
                        continue
                    i = r.get("id") if r.get("id") in ids else old.get(name)      # con su id se cambia el nombre sin soltar sus fotos
                    if not i or i in used:
                        i = _slug(name, used | ids)
                    used.add(i)
                    rows.append({"id": i, "name": name, **({"from": r["from"]} if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(r.get("from") or "")) else {})})
                out[k] = rows
        self._put(**out, dirty=True)
        self.poke()

    def extend(self, days: int = DAYS) -> None:
        """Alargar: tantos días más de los que ya tenía."""
        now = time.time()
        self._put(until=min(max(self._get("until"), now) + days * 86400, now + 366 * 86400), dirty=True)
        self.poke()

    def let_go(self) -> None:
        """«Dejar que se borre»: no se vuelve a avisar, salvo que se cambie la fecha."""
        self._put(let=self._get("until"))

    def choose(self, keys, on: bool = True) -> None:
        """Elige fotos una a una (para «solo las elegidas»)."""
        self._mark("hand", keys, on)

    def hide(self, keys, on: bool = True) -> None:
        """Que no salga para los invitados, aunque la conserves."""
        self._mark("off", keys, on)

    def _mark(self, what: str, keys, on: bool) -> None:
        with self._lk:
            for k in keys:
                self.s.store.put(f"guest_{what}", k, True if on else None)
            self._flush()
        self.poke()

    def tag(self, keys, group: str = "", moment: str | None = None, on: bool = True) -> None:
        """Pone o quita una mesa o grupo, o pasa la foto a otro momento («» = ninguno; None = lo que diga la hora con `on=False`)."""
        with self._lk:
            for k in keys:
                t = self.s.store.get("guest_tags", k, {})
                if group:
                    g = [x for x in t.get("g", []) if x != group] + ([group] if on else [])
                    t["g"] = g
                if moment is not None:
                    t["m"] = moment
                elif not on and not group:
                    t.pop("m", None)
                self.s.store.put("guest_tags", k, {a: b for a, b in t.items() if b or a == "m"} or None)
            self._flush()
        self.poke()

    def new_link(self) -> None:
        """Otro enlace: el de antes deja de valer en cuanto haya red."""
        if not self.is_open():
            raise GuestError("not_open")
        d = self.keys.read() or {}
        self.keys.write(dict(d, nuevo=d.get("nuevo") or _secret()))
        self._put(dirty=True)
        self.poke()

    def link(self) -> str:
        """La dirección para el QR. Mientras un cambio de enlace no haya llegado al servidor, «»: el nuevo aún no vale."""
        try:
            d = (self.keys.read() or {}) if self.is_open() else {}
        except Exception:                                   # de otro usuario de Windows, o dañado
            d = {}
        return "" if not d or d.get("nuevo") or not self._get("id") else f"{server(self.cfg)}/#{d['enlace']}"

    def close(self) -> None:
        """Cierra la galería: el servidor borra las copias. Sin red queda pendiente y se reintenta."""
        if self.is_open():
            self._put(closing=True)
            self.poke()

    # -------------------------------------------------------------- qué debería verse
    def wanted(self) -> dict[str, dict]:
        """{foto: {path, version, when, sources}}, sin mirar aún quién sale."""
        which, st = self._get("which", KEPT), self.s.store
        off, hand, gone = st.section("guest_off"), st.section("guest_hand"), set(self._get("gone", []))
        out = {}
        for r in self.s.wall("fav" if which == FAV else "kept"):
            k = r["key"]
            if k in off or k in gone or (which == HAND and k not in hand):
                continue
            ph = self.s.photos.get(k)
            if ph is not None:
                out[k] = {"path": r["path"], "version": self._version(r["version"]), "mark": self._get("mark", CLEAN), "when": ph.when, "sources": [ph.path, *ph.extras]}
        for k, u in st.section("guest_uploads").items():    # las de los invitados que has aceptado
            path = os.path.join(self.dir, u["file"])
            if k not in off and k not in gone and os.path.isfile(path):
                out[k] = {"path": path, "version": "1", "mark": CLEAN, "when": dt.datetime.fromtimestamp(u["at"]), "sources": [path]}
        return out

    def _version(self, developed) -> str:
        """Lo que hace que una copia ya no valga: otro revelado, otra marca u otro nombre en ella."""
        mark = self._get("mark", CLEAN)
        return str(developed) if mark == CLEAN else f"{developed}|{mark}|{self._get('event', {}).get('studio', '')}"

    def _allowed(self, want: dict) -> tuple[dict, dict]:
        ok, no, self.unread = allowed(self.cfg, want)
        return ok, no

    # -------------------------------------------------------------- red
    def _call(self, method: str, path: str, body=None, headers=None, raw: bool = False):
        url = server(self.cfg)
        if not url:
            raise GuestError("off")
        data = body if isinstance(body, bytes) or body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url + "/api/p" + path, data=data, method=method)
        req.add_header("Content-Type", "image/jpeg" if isinstance(body, bytes) else "application/json")
        for k, v in (headers if headers is not None else {"Authorization": "Estudio " + (self.keys.read() or {}).get("clave", "")}).items():
            req.add_header(k, v)
        limit = MAX_PHOTO if raw else MAX_REPLY
        try:
            with self._opener.open(req, timeout=TIMEOUT) as r:
                got = r.read(limit + 1)
        except urllib.error.HTTPError as e:
            if e.code >= 500 or e.code == 429:
                raise Offline("server", e.code) from None
            try:
                code = str(json.loads(e.read(4096)).get("error") or "")[:40]
            except (OSError, ValueError, AttributeError):
                code = ""
            raise GuestError(code or "server", e.code) from None
        except (OSError, TimeoutError, ValueError):         # URLError es OSError
            raise Offline("offline") from None
        except Exception as e:                              # http.client.HTTPException: se cortó a medias
            raise Offline(type(e).__name__) from None
        if len(got) > limit:
            raise GuestError("too_big")
        if raw:
            return got
        try:
            return json.loads(got)
        except ValueError:
            raise Offline("reply") from None                # un portal de wifi que contesta con su página

    # -------------------------------------------------------------- una pasada
    def sync(self) -> bool:
        """Deja el servidor como debe estar. True si ha hecho algo. Se puede cortar en cualquier punto: la siguiente lo acaba."""
        with self._go:
            if not self.is_open():
                return False
            before = (self.offline, self.error)
            did = False
            try:
                did = self._sync()
                self.offline, self.error = False, ""
            except Offline:
                self.offline = True
            except GuestError as e:
                self.offline, self.error = False, e.code
                if e.code == "cerrada":                     # caducó allí
                    self._ended()
            if did or before != (self.offline, self.error):
                self._tell()
            return did

    def _ended(self) -> None:
        self._put(closed=time.time(), closing=None)
        with self._lk:
            for k in self.s.store.section(P):
                self.s.store.put(P, k, None)
            self._flush()
        self.keys.delete()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _sync(self) -> bool:
        did = False
        if self._get("closing"):
            if self._get("id"):
                self._call("POST", "/cerrar", {})
            self._ended()
            return True
        if not self._get("id"):
            did = self._create()
        if self._get("dirty"):
            self._configure_server()
            did = True
        # primero se retira, después se añade
        want = self.wanted()
        have = self.s.store.section(P)
        now = time.monotonic()
        new = [k for k, w in want.items() if (have.get(k) or {}).get("version") != w["version"]]
        if new or now - self._checked > CHECK_EVERY or not want:
            allowed, no = self._allowed(want) if want else ({}, {})
            self._checked, self.blocked = now, no
        else:
            allowed = {k: w for k, w in want.items() if k not in self.blocked}
        out = [k for k in have if k not in want or k in self.blocked]
        if out:
            self._withdraw(out)
            did = True
        if not self.unread:
            todo = [k for k in new if k in allowed]
            for i in range(0, len(todo), BATCH):
                if self._stop.is_set():
                    return did
                self._publish({k: allowed[k] for k in todo[i:i + BATCH]})
                did = True
                self._tell()
            did = self._retag(allowed) or did
        if now - self._asked > ASK_EVERY or self._asked < 0:
            did = self._ask() or did
            self._asked = now
        return did

    def _create(self) -> bool:
        d = self.keys.read()
        if not d:
            raise GuestError("keys")
        r = self._call("POST", "/galerias", dict(self._settings(), enlace=d["enlace"], clave=d["clave"]),
                       headers=dict(self.account() if self.account else {}))
        self._put(id=str(r["id"]))
        return True

    def _settings(self) -> dict:
        ev = self._get("event", {})
        cover = (self.s.store.get(P, self._get("cover", "") or "-") or {}).get("id", "")
        return {"ev": {"titulo": ev.get("title", ""), "fecha": ev.get("date", ""), "lugar": ev.get("place", ""),
                       "estudio": ev.get("studio", ""), "contacto": ev.get("contact", ""), "portada": cover},
                "cierra": int(self._get("until") * 1000), "bajar": self._get("download", True), "subir": self._get("upload", False),
                "momentos": [{"id": m["id"], "nombre": m["name"], **({"desde": m["from"]} if m.get("from") else {})}
                             for m in self._get("moments", [])],
                "grupos": [{"id": g["id"], "nombre": g["name"]} for g in self._get("groups", [])]}

    def _configure_server(self) -> None:
        self._put(dirty=None)                               # si cambia algo mientras se manda, vuelve a marcarse
        d = self.keys.read() or {}
        try:
            self._call("PATCH", "", dict(self._settings(), **({"enlace": d["nuevo"]} if d.get("nuevo") else {})))
        except GuestError:
            self._put(dirty=True)
            raise
        if d.get("nuevo"):
            self.keys.write({"enlace": d["nuevo"], "clave": d["clave"]})

    def _withdraw(self, keys: list[str]) -> None:
        ids = [r["id"] for k in keys if (r := self.s.store.get(P, k))]
        for i in range(0, len(ids), 200):
            self._call("POST", "/publicar", {"quitar": ids[i:i + 200]})
        with self._lk:
            for k in keys:
                self.s.store.put(P, k, None)
            self._flush()

    def _info(self, k: str, w: dict, first) -> dict:
        t = self.s.store.get("guest_tags", k, {})
        moments = self._get("moments", [])
        groups = {g["id"] for g in self._get("groups", [])}
        when = w["when"] or dt.datetime.fromtimestamp(os.path.getmtime(w["path"]))
        return {"t": when.strftime("%Y-%m-%dT%H:%M"), "m": t["m"] if "m" in t else moment_at(moments, when, first),
                "g": [g for g in t.get("g", []) if g in groups]}

    def _first(self):
        whens = [p.when.replace(tzinfo=None) for p in list(self.s.photos.values()) if p.when]
        return min(whens) if whens else None

    def _publish(self, batch: dict) -> None:
        import numpy as np
        from PIL import Image
        from protection import profiles as PP
        from protection import renditions as R
        studio = self._get("event", {}).get("studio", "")
        fotos, rows, first = {}, {}, self._first()
        try:
            for k, w in batch.items():
                if self._stop.is_set():
                    break
                old = self.s.store.get(P, k) or {}
                i = old.get("id") or pysecrets.token_urlsafe(16)
                if not old.get("id"):                       # apuntado antes de subir: si se corta aquí, no queda suelto allí
                    self.s.store.put(P, k, {"id": i, "n": 0, "version": "", "info": {}})
                    self._flush()
                src = w["path"]
                stamp = f"{k}|{w['version']}"
                base = PP.get(w["mark"], self.cfg)
                try:
                    for size, px, q in SIZES:
                        top = base.get("max_px") or px
                        prof = dict(base, max_px=min(px, top), quality=q, marks=base["marks"] if size != "mini" else [])
                        r = R.render(src, prof, self.tmp, stamp, {"studio": studio})
                        with open(r["path"], "rb") as f:
                            self._call("PUT", f"/foto/{i}/{size}", f.read())
                        if size == "mini":
                            with Image.open(r["path"]) as im:
                                c = np.asarray(im.convert("RGB").resize((1, 1), Image.Resampling.BOX))[0, 0]
                            shape = r["width"], r["height"]
                except (R.RenditionError, FileNotFoundError):
                    continue                                # la están revelando otra vez: a la próxima
                except GuestError as e:
                    if e.code != "retirada":
                        raise
                    self._gone([k])                         # se retiró a petición de alguien: no vuelve
                    continue
                info = self._info(k, w, first)
                fotos[i] = dict(info, w=shape[0], h=shape[1], c="#%02x%02x%02x" % tuple(int(x) for x in c), n=int(old.get("n") or 0) + 1)
                rows[k] = {"id": i, "n": fotos[i]["n"], "version": w["version"], "info": fotos[i]}
            if not fotos:
                return
            # las copias tardan en subir: puede haberse quitado alguna mientras tanto
            now = self.wanted()
            for k in [k for k in rows if k not in now]:
                fotos.pop(rows.pop(k)["id"])
            r = self._call("POST", "/publicar", {"fotos": fotos})
            bad, gone = set(r.get("faltan") or []), set(r.get("retiradas") or [])
            with self._lk:
                for k, row in rows.items():
                    if row["id"] not in bad and row["id"] not in gone:
                        self.s.store.put(P, k, row)
                if rows and not self._get("first"):
                    self.s.store.put(S, "first", time.time())
                self._flush()
            self._gone([k for k, row in rows.items() if row["id"] in gone])
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _retag(self, allowed: dict) -> bool:
        """Lo que solo cambia de hora, momento o grupo no vuelve a subir."""
        first, fotos, rows = self._first(), {}, {}
        for k, w in allowed.items():
            r = self.s.store.get(P, k)
            if r and r["version"] == w["version"]:
                info = dict(r["info"], **self._info(k, w, first))
                if info != r["info"]:
                    fotos[r["id"]], rows[k] = info, dict(r, info=info)
        if not fotos:
            return False
        self._call("POST", "/publicar", {"fotos": fotos})
        with self._lk:
            for k, r in rows.items():
                self.s.store.put(P, k, r)
            self._flush()
        return True

    def _gone(self, keys: list[str]) -> None:
        if keys:
            with self._lk:
                self._put(gone=sorted(set(self._get("gone", [])) | set(keys)))
                for k in keys:
                    self.s.store.put(P, k, None)
                self._flush()

    # -------------------------------------------------------------- lo que llega de los invitados
    def _ask(self) -> bool:
        r = self._call("GET", "/avisos")
        by_id = {v["id"]: k for k, v in self.s.store.section(P).items()}
        rows = {}
        for p in (r.get("peticiones") or [])[:2000]:
            rows["p:" + str(p["id"])] = {"kind": "remove", "id": str(p["id"]), "photo": by_id.get(p.get("foto"), ""), "ref": str(p.get("foto")),
                                         "why": p.get("motivo") if p.get("motivo") in ("yo", "menor") else "otro",
                                         "note": str(p.get("nota") or "")[:500], "contact": str(p.get("contacto") or "")[:120],
                                         "at": float(p.get("desde") or 0) / 1000, "hidden": bool(p.get("oculta"))}
        for u in (r.get("subidas") or [])[:2000]:
            rows["u:" + str(u["id"])] = {"kind": "upload", "id": str(u["id"]), "name": str(u.get("nombre") or "")[:60],
                                         "at": float(u.get("desde") or 0) / 1000, "w": int(u.get("w") or 0), "h": int(u.get("h") or 0)}
        old = self.s.store.section("guest_inbox")
        if rows == old:
            return False
        with self._lk:
            for k in set(old) - set(rows):
                self.s.store.put("guest_inbox", k, None)
            for k, v in rows.items():
                self.s.store.put("guest_inbox", k, v)
            self._flush()
        return True

    def inbox(self) -> list[dict]:
        """Peticiones de retirar (primero) y fotos por mirar, con su `key`."""
        rows = [dict(v, key=k) for k, v in self.s.store.section("guest_inbox").items()] if self.s.store else []
        return sorted(rows, key=lambda r: (r["kind"] != "remove", r["at"]))

    def _row(self, key: str, kind: str) -> dict:
        r = self.s.store.get("guest_inbox", key)
        if not r or r["kind"] != kind:
            raise GuestError("not_found")
        return r

    def _done(self, key: str) -> None:
        with self._lk:
            self.s.store.put("guest_inbox", key, None)
            self._flush()
        self._tell()

    def answer(self, key: str, remove: bool) -> None:
        """Decide una petición (con red). Quitarla: fuera del servidor, de la pantalla del evento y «no compartir» en LIBRARY; tu foto
        no se toca."""
        r = self._row(key, "remove")
        with self._go:
            if remove and r["photo"]:                       # aquí primero: pase lo que pase con la red, ya no vuelve a salir
                self._put(gone=sorted(set(self._get("gone", [])) | {r["photo"]}))
                if r["photo"] in self.s.photos:
                    self.s.wall_hide(r["photo"])
                self._no_share(r["photo"])
            self._call("POST", f"/peticion/{r['id']}", {"quitar": bool(remove)})
            if remove:
                self._gone([r["photo"]] if r["photo"] else [])
            self._done(key)

    def _no_share(self, key: str) -> None:
        from library import catalog as C
        ph = self.s.photos.get(key)
        u = self.s.store.get("guest_uploads", key)
        paths = [ph.path, *ph.extras] if ph is not None else [os.path.join(self.dir, u["file"])] if u else []
        cat = C.Catalog.for_sharing(self.cfg)
        try:
            for p in paths:
                a = cat.by_path(p) or cat.add_asset(p, module="events")
                if a:
                    cat.update_asset(a["id"], perms={"share": False})
        finally:
            cat.close()

    def look(self, key: str) -> bytes:
        """La foto que ha mandado un invitado, para mirarla antes de decidir (con red): JPEG comprobado."""
        import io

        from PIL import Image
        r = self._row(key, "upload")
        b = self._call("GET", f"/subida/{r['id']}", raw=True)
        try:
            with Image.open(io.BytesIO(b)) as im:
                if im.format != "JPEG" or max(im.size) > MAX_SIDE:
                    raise GuestError("photo")
                im.load()
        except GuestError:
            raise
        except Exception:                                   # viene de fuera: cualquier cosa rara es «no vale»
            raise GuestError("photo") from None
        return b

    def accept(self, key: str, yes: bool) -> str:
        """Acepta (se guarda en «Invitados» y sale en la galería) o rechaza (se borra allí) una foto de un invitado. Devuelve su nombre."""
        r = self._row(key, "upload")
        with self._go:
            name = ""
            if yes:
                b = self.look(key)
                os.makedirs(self.dir, exist_ok=True)
                name = "invitado-" + re.sub(r"[^\w-]", "", r["id"])[:16] + ".jpg"
                ST.write_atomic(os.path.join(self.dir, name), b)
                with self._lk:
                    self.s.store.put("guest_uploads", "invitado:" + r["id"], {"file": name, "at": r["at"], "who": r["name"]})
                    self._flush()
            self._call("POST", f"/subida/{r['id']}", {"si": bool(yes)})
            self._done(key)
        self.poke()
        return name

    # -------------------------------------------------------------- para la ventana
    def state(self) -> dict:
        st = self.s.store
        if not st or not self._get("opened"):
            return {"open": False, "closed": False, "enabled": enabled(self.cfg)}
        have, want = st.section(P), self.wanted() if self.is_open() else {}
        box = st.section("guest_inbox").values()
        return {"open": self.is_open(), "enabled": enabled(self.cfg), "closing": bool(self._get("closing")), "until": self._get("until"),
                "closed": bool(self._get("closed")), "created": bool(self._get("id")), "first": self._get("first"), "mark": self._get("mark", CLEAN),
                "expired": self.is_open() and time.time() >= self._get("until"),
                "ends_soon": self.is_open() and time.time() >= self._get("until") - WARN_DAYS * 86400 and self._get("let") != self._get("until"),
                "published": sum(bool(r["version"]) for r in have.values()), "waiting": sum((have.get(k) or {}).get("version") != w["version"] and k not in self.blocked
                                                       for k, w in want.items()),
                "blocked": dict(self.blocked), "unread": list(self.unread), "offline": self.offline, "error": self.error,
                "requests": sum(r["kind"] == "remove" for r in box), "uploads": sum(r["kind"] == "upload" for r in box),
                "which": self._get("which", KEPT), "event": self._get("event", {}), "moments": self._get("moments", []),
                "groups": self._get("groups", []), "download": self._get("download", True), "upload": self._get("upload", False)}

    def listing(self) -> list[dict]:
        """Las fotos que conservas, en orden: {key, name, path, version, moment, groups, guest, state, why}. `state`: out (publicada), queue
        (en cola), pick (falta elegirla), off (quitada de la galería), wall (quitada de la pantalla), gone (la pidieron quitar) o blocked
        (no puede salir, con su `why`)."""
        st, s = self.s.store, self.s
        if not st:
            return []
        have, tags = st.section(P), st.section("guest_tags")
        off, hand, gone = st.section("guest_off"), st.section("guest_hand"), set(self._get("gone", []))
        which, moments, first = self._get("which", KEPT), self._get("moments", []), self._first()
        groups = {g["id"] for g in self._get("groups", [])}
        rows = [dict(r, guest=False) for r in s.wall("fav" if which == FAV else "kept")]
        for k in s.wall_hidden():
            ph, out = s.photos.get(k), (s.rec.get(k) or {}).get("out")
            if ph is not None and out and ph.keep and (ph.fav or (ph.reviewed and which != FAV)):
                rows.append({"key": k, "name": ph.name, "path": os.path.join(s.dir, out), "version": s.rec[k].get("at", ""), "guest": False, "wall": True})
        for k, u in st.section("guest_uploads").items():
            rows.append({"key": k, "name": u.get("who") or "", "path": os.path.join(self.dir, u["file"]), "version": "1", "guest": True, "at": u["at"]})
        out = []
        for r in rows:
            k = r["key"]
            ph = s.photos.get(k)
            when = ph.when if ph is not None else dt.datetime.fromtimestamp(r["at"]) if r["guest"] else None
            t, sent = tags.get(k, {}), have.get(k) or {}
            want = "1" if r["guest"] else self._version(r["version"])
            state = ("gone" if k in gone else "off" if k in off else "wall" if r.get("wall") else "blocked" if k in self.blocked else
                     "pick" if which == HAND and not r["guest"] and k not in hand else "out" if sent.get("version") == want else "queue")
            out.append({"key": k, "name": r["name"], "path": r["path"], "version": str(r["version"]), "guest": r["guest"], "state": state,
                        "why": self.blocked.get(k, ""), "moment": t["m"] if "m" in t else moment_at(moments, when, first),
                        "groups": [g for g in t.get("g", []) if g in groups], "when": when.replace(tzinfo=None) if when else None})
        return sorted(out, key=lambda r: r["when"] or dt.datetime.max)

    def _tell(self) -> None:
        if self.on_change:
            try:
                self.on_change()
            except Exception:                               # la ventana no puede parar la publicación
                pass

    # -------------------------------------------------------------- hilo
    def poke(self) -> None:
        self._poke.set()

    def start(self) -> None:
        if self._thread or not enabled(self.cfg):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="directo-invitados", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._poke.set()
        if self._thread:
            self._thread.join()
            self._thread = None

    def _loop(self) -> None:
        fails = 0
        while not self._stop.is_set():
            self._poke.clear()
            try:
                self.sync()
                fails = fails + 1 if self.offline else 0
            except Exception as e:                          # nada de aquí puede parar el directo
                self.error, fails = type(e).__name__, fails + 1
            self._poke.wait(min(60, 3 * 2 ** min(fails, 5)) if fails else 3)
