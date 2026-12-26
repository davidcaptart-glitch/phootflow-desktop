"""«Por la wifi del local»: los invitados ven las fotos del directo desde este PC, sin internet y sin servidor (sin Qt; D-389, D-398).

    w = Wifi(cfg, sesion); w.open("Boda de Marta y Luis", studio="…", ssid="…", password="…"); w.start(); w.link(); w.state(); w.stop()

- **Solo enseña.** No recibe nada de los móviles (el selfie vendrá al final, y cifrado). Escucha únicamente en la dirección de la red privada
  y con una clave larga en el enlace. Va por `http`, sin cifrar, como cualquier página de una red local: quien esté en esa wifi y tenga
  el código, las ve; se dice en la ventana.
- **Qué sale** y con qué preset: lo de `copies.py`. Copias de `px` píxeles sin metadatos y con tu marca. El original no sale.
- **Quitar una foto** vale en el acto: se mira al servirla, no cuando pase la siguiente vuelta. Lo que alguien ya guardó, lo conserva.
- **Se cierra** al parar: los móviles que siguen en la wifi leen «La fiesta ha terminado» durante `GRACE` y las copias se borran del PC. Si el PC
  se apaga a mitad, al seguir el evento se puede reanudar con los mismos códigos (`resume`): los carteles impresos siguen valiendo.
- **El código lleva la dirección del PC.** Si cambia de red no se abre otra a escondidas: `moved`, y se decide (volver, o `new_address`).
- **Primero el directo**: las copias se preparan de una en una y esperan mientras la sesión está revelando.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import statistics
import threading
import time
from collections import deque

from scan.receive import is_home

from .copies import CLEAN, CORNER, FAV, KEPT, PX, SMALL, Copies, Trouble
from .receive import pc_address

S, P = "wifi", "wifi_photos"                                # secciones de directo.json
PORT = 2190
MINI = 480                                                  # las de la rejilla
GRACE = 600                                                 # s que se dice «ha terminado» después de cerrar
HERE = 35                                                   # s sin saber de un móvil para darlo por ido
CHECK_EVERY, TICK_EVERY = 60.0, 5.0
WAIT_LIVE = 8.0                                             # s que una copia espera al directo antes de colarse
MOST, MOST_EACH = 220, 14                                   # conexiones a la vez: en total y por móvil
SLOW, CROWD = 3.0, 10                                       # s por foto y móviles para decir que va lento
PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "live", "invitados.html")
PHONE = re.compile(r"[a-f0-9]{32}")


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, False
    request_queue_size = 64
    owner: "Wifi"

    def __init__(self, *a):
        self.lk, self.now = threading.Lock(), {}
        super().__init__(*a)

    def verify_request(self, _request, address) -> bool:
        with self.lk:
            n = self.now.get(address[0], 0)
            if n >= MOST_EACH or sum(self.now.values()) >= MOST:
                return False                                # el móvil lo intenta otra vez solo
            self.now[address[0]] = n + 1
        return True

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            with self.lk:
                n = self.now.get(address[0], 1) - 1
                self.now.pop(address[0], None)
                if n > 0:
                    self.now[address[0]] = n

    def handle_error(self, _request, _address):             # se fue a mitad
        pass


class Wifi(Copies):
    sec, name = S, "wifi"

    def __init__(self, cfg: str, session, on_change=None, address=pc_address, port: int = PORT):
        from storage.secrets import SecretFile
        self._begin(cfg, session, on_change)
        self._address, self.port = address, port
        self.tmp = os.path.join(session.wd, "wifi-tmp")
        self.dir = os.path.join(session.wd, "wifi")         # las copias publicadas; se borran al cerrar
        who = hashlib.sha256(os.path.normcase(session.out).encode("utf-8")).hexdigest()[:24]
        self._box = SecretFile(os.path.join(cfg, "directo", "wifi", who + ".bin"))      # la clave del enlace y la de la wifi
        self._keys: dict = {}
        self.srv: _Server | None = None
        self.error, self.moved = "", ""
        self.preparing = ""
        self.running = False                                # abierto y en marcha en esta ejecución
        self.ended = 0.0                                    # cuándo se cerró, mientras se sigue diciendo
        self.last: dict = {}                                # lo que lee quien sigue ahí después de cerrar
        self.phones: dict[str, float] = {}
        self.ever: set[str] = set()
        self.took: deque = deque(maxlen=60)                 # (cuándo, segundos) de las últimas fotos enviadas
        self._saves = 0                                     # guardadas aún sin apuntar en disco
        self._checked = self._ticked = -1e9
        self._list = (0.0, b"", "")
        if self.is_open():
            self._presets()
            self._keys = self._read_keys()
        self._clean()

    # -------------------------------------------------------------- lo guardado
    def _put(self, **kw) -> None:
        with self._lk:
            for k, v in kw.items():
                self.s.store.put(S, k, v)
            self._flush()

    def _rows(self) -> dict:
        with self._lk:
            return dict(self.s.store.section(P)) if self.s.store else {}

    def _row(self, k: str, row: dict | None) -> None:
        with self._lk:
            self.s.store.put(P, k, row)
            self._flush()
            self._list = (0.0, b"", "")

    def _read_keys(self) -> dict:
        try:
            return self._box.read() or {}
        except Exception:  # noqa: BLE001 - dañado o de otro usuario de Windows
            return {}

    def is_open(self) -> bool:
        return bool(self._get("opened")) and not self._get("closed")

    # -------------------------------------------------------------- lo que decide el fotógrafo
    def open(self, title: str, studio: str = "", contact: str = "", ssid: str = "", password: str = "", which: str = KEPT, look: str = "",
             mark: str = CORNER, px: int = PX) -> None:
        title = str(title or "").strip()[:100]
        if not title or (mark != CLEAN and not str(studio or "").strip()):
            raise Trouble("event")
        if self.is_open():
            raise Trouble("already_open")
        look = self._keep(look)
        self._down()
        self.ended, self.last = 0.0, {}
        with self._lk:
            for sec in (S, P):
                for k in list(self.s.store.section(sec)):
                    self.s.store.put(sec, k, None)
        shutil.rmtree(self.dir, ignore_errors=True)
        self._keys = {"token": secrets.token_urlsafe(18), "password": str(password or "")[:63]}
        self.failed, self.blocked, self.phones, self.ever, self._saves = {}, {}, {}, set(), 0
        a = self._where()
        port = self._up(a, (self.port, 0))                  # si no se puede, no queda abierta
        try:
            self._box.write(self._keys)
        except Exception:  # noqa: BLE001 - sin sitio o sin DPAPI: vale mientras siga abierta
            pass
        self._put(opened=time.time(), title=title, studio=str(studio or "").strip()[:80], contact=str(contact or "").strip()[:120],
                  ssid=str(ssid or "").strip()[:32], which=which if which in (KEPT, FAV) else KEPT, look=look, mark=mark,
                  px=px if px in (PX, SMALL) else PX, address=a, port=port)
        self.running = True
        self.poke()

    def resume(self) -> None:
        """«Seguir con los mismos códigos», después de cerrar PhootFlow o de que se apagara el PC."""
        if not self.is_open() or self.running:
            return
        if not self._keys.get("token"):
            raise Trouble("lost", "No se ha podido leer el código de antes: ciérrala y ábrela otra vez.")
        self.running = True
        self.tick(force=True)
        self.poke()

    def configure(self, **kw) -> None:
        """which, look, mark, studio, contact, ssid, password, px. Las copias se rehacen con lo nuevo; hasta entonces se ven las de antes."""
        out = {k: str(kw[k] or "").strip() for k in ("mark", "studio", "contact", "ssid") if k in kw}
        if kw.get("which") in (KEPT, FAV):
            out["which"] = kw["which"]
        if "look" in kw:
            out["look"] = self._keep(kw["look"])
        if kw.get("px") in (PX, SMALL):
            out["px"] = kw["px"]
        if out.get("mark", self._get("mark")) != CLEAN and not (out.get("studio", self._get("studio")) or "").strip():
            raise Trouble("event")
        if "password" in kw and kw["password"] != self._keys.get("password"):
            self._keys = dict(self._keys, password=str(kw["password"] or "")[:63])
            try:
                self._box.write(self._keys)
            except Exception:  # noqa: BLE001
                pass
        self.failed = {}
        self.took.clear()
        self._put(**out)
        self._list = (0.0, b"", "")
        self.poke()

    def smaller(self) -> None:
        """«Enseñarlas más pequeñas»: todas, también las ya publicadas."""
        self.configure(px=SMALL)

    def pause(self, on: bool = True) -> None:
        """No sale ninguna más; las que ya se ven, siguen."""
        self._put(paused=True if on else None)
        self.poke()

    def close(self) -> None:
        """«Parar y cerrar»: en el acto."""
        if not self.is_open():
            return
        self.last = {"state": "ended", "title": self._get("title"), "studio": self._get("studio"), "contact": self._get("contact")}
        self.ended = time.time()
        self._put(closed=self.ended)
        self.running, self._list = False, (0.0, b"", "")
        self.phones, self.moved, self.error = {}, "", ""
        with self._lk:
            for k in list(self.s.store.section(P)):
                self.s.store.put(P, k, None)
            self._flush()
        try:
            self._box.delete()
        except Exception:  # noqa: BLE001
            pass
        self.poke()                                         # las copias las borra el hilo: puede haber una a medio hacer
        self._tell()

    def _clean(self) -> None:
        if not self.is_open() and os.path.isdir(self.dir):
            with self._go:
                shutil.rmtree(self.dir, ignore_errors=True)

    def link(self) -> str:
        """Lo que va en el segundo código; «» si ahora mismo no contesta nadie ahí."""
        return self._url() if self.srv is not None and self.is_open() and self.running and not self.moved else ""

    def _url(self) -> str:
        return f"http://{self._get('address')}:{self._get('port')}/{self._keys.get('token', '')}"

    def wifi(self) -> str:
        """Lo que va en el primer código; «» si no se ha escrito la red."""
        from .pcnet import wifi_code
        return wifi_code(self._get("ssid"), self._keys.get("password", "")) if self._get("ssid") else ""

    # -------------------------------------------------------------- escuchar
    def _where(self) -> str:
        a = self._address()
        if a.startswith("127.") and self._address is pc_address:
            raise Trouble("net")
        if not is_home(a):
            raise Trouble("public")
        return a

    def _up(self, address: str, ports) -> int:
        for i, port in enumerate(ports):
            try:
                srv = _Server((address, port), _Handler)
                break
            except OSError as e:
                if i == len(ports) - 1:
                    raise Trouble("busy", str(e)) from None
        srv.owner, self.host = self, f"{address}:{srv.server_address[1]}"
        self.srv = srv
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="directo-wifi-web").start()
        return srv.server_address[1]

    def _down(self) -> None:
        srv, self.srv = self.srv, None
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    def tick(self, force: bool = False) -> None:
        """¿Sigue este PC donde dicen los códigos?"""
        now = time.monotonic()
        if not force and now - self._ticked < TICK_EVERY:
            return
        self._ticked = now
        if not self.running:
            if self.srv is not None and self.ended and time.time() - self.ended > GRACE:
                self._down()
            return
        was = self.error, self.moved, self.srv is None
        try:
            a = self._where()
            self.moved = a if a != self._get("address") else ""
            self.error = ""
        except Trouble as e:
            a, self.moved, self.error = "", "", e.code
        if a and not self.moved and self.srv is None:
            try:
                self._up(a, (self._get("port"),))           # el puerto va en los carteles: otro no vale
            except Trouble as e:
                self.error = e.code
        elif self.moved:
            self._down()
        if was != (self.error, self.moved, self.srv is None):
            self._tell()

    def new_address(self) -> None:
        """«Imprimir otros»: seguir en la red de ahora. Los códigos de antes dejan de valer."""
        a = self._where()
        self._down()
        self._put(address=a, port=self._up(a, (self._get("port"), 0)))
        self.moved, self.error = "", ""
        self._tell()

    # -------------------------------------------------------------- una pasada
    def _still(self, k: str) -> bool:
        """¿Puede verse ahora mismo? Sin esperar a la siguiente vuelta."""
        ph = self.s.photos.get(k)
        if ph is None or not ph.keep or k in self.blocked:
            return False
        if not (ph.fav or (ph.reviewed and self._get("which") != FAV)):
            return False
        with self._lk:
            d = self.s.store.data
            return k not in d.get("guest_off", {}) and k not in d.get("wall_off", {})

    def sync(self) -> bool:
        with self._go:
            if not self.is_open() or not self.running:
                return False
            was, did = self._mood(), False
            try:
                did = self._sync()
            finally:
                self.preparing = ""
                shutil.rmtree(self.tmp, ignore_errors=True)
                if self._saves:
                    with self._lk:
                        n, self._saves = self._saves, 0
                    self._put(saved=(self._get("saved") or 0) + n)
            if did or was != self._mood():
                self._tell()
            return did

    def _mood(self) -> tuple:
        return dict(self.blocked), list(self.unread), dict(self.failed)

    def _sync(self) -> bool:
        want, have, did = self.wanted(), self._rows(), False
        self._try_again()
        now = time.monotonic()
        fresh = now - self._checked > CHECK_EVERY
        if fresh:
            self._allowed({k: w for k, w in want.items() if k in have})     # un «no» que ha llegado después
            self._checked = now
        for k in [k for k in have if k not in want or k in self.blocked]:
            self._row(k, None)
            self._forget(have.pop(k))
            did = True
        for k in set(self.blocked) - set(want):
            self.blocked.pop(k)
        if self._get("paused"):
            return did
        new = [k for k, w in want.items() if not self._good(have.get(k), w) and self.failed.get(k, ("",))[0] != w["version"] and
               (fresh or k not in self.blocked)]
        for k in new:
            ok = self._allowed({k: want[k]})
            if self.unread:
                break
            if k not in ok:
                continue
            until = time.monotonic() + WAIT_LIVE
            while not self.s.idle() and time.monotonic() < until and not self._stop.is_set():
                self._stop.wait(.2)
            if self._stop.is_set() or self._get("paused") or not self.is_open():
                return did
            if self._publish(k, want[k], have.get(k)):
                did = True
                self._tell()
        return did

    def _good(self, row: dict | None, w: dict) -> bool:
        return bool(row) and row.get("version") == self._version(w) and os.path.isfile(self._file(row["id"], row["v"]))

    def _version(self, w: dict) -> str:
        return f"{w['version']}|{self._get('px')}"

    def _file(self, pid: str, v: str, mini: bool = False) -> str:
        return os.path.join(self.dir, f"{pid}-{v}{'-m' if mini else ''}.jpg")

    def _forget(self, row: dict) -> None:
        for mini in (False, True):
            try:
                os.remove(self._file(row["id"], row["v"], mini))
            except OSError:                                 # la está leyendo un móvil: se borra al cerrar; ya no se sirve
                pass

    def _publish(self, k: str, w: dict, old: dict | None) -> bool:
        from PIL import Image

        import jpeg_out
        self.preparing = k
        self._tell()
        version = self._version(w)
        pid = old["id"] if old else secrets.token_urlsafe(9)
        v = hashlib.sha256(version.encode()).hexdigest()[:10]
        big, mini = self._file(pid, v), self._file(pid, v, True)
        try:
            src = self._copy(k, w)
            os.makedirs(self.dir, exist_ok=True)
            with Image.open(src) as im:
                size = im.size
                im = im.convert("RGB")
                im.thumbnail((MINI, MINI), Image.LANCZOS)   # de la que ya lleva la marca: una sola vez
                jpeg_out.save(im, mini, quality=80, optimize=True)
            os.replace(src, big)
        except FileNotFoundError:
            return False                                    # la están revelando otra vez: a la próxima
        except Exception as e:  # noqa: BLE001 - esta no se puede; las demás siguen
            self._cannot(k, w, e)
            return False
        self.failed.pop(k, None)
        with self._lk:                                      # preparar tarda: puede haberse quitado o cerrado mientras
            now = self.wanted().get(k) if self.is_open() else None
            good = bool(now) and self._version(now) == version
            if good:
                self._row(k, {"id": pid, "v": v, "version": version, "w": size[0], "h": size[1], "at": time.time()})
        if not good:
            self._forget({"id": pid, "v": v})
        elif old and old["v"] != v:
            self._forget(old)
        return good

    # -------------------------------------------------------------- lo que piden los móviles
    def seen(self, phone: str) -> None:
        if PHONE.fullmatch(phone or ""):
            with self._lk:
                self.phones[phone] = time.monotonic()
                new = phone not in self.ever
                if len(self.ever) < 5000:
                    self.ever.add(phone)
                if len(self.phones) > 2000:
                    self.phones = dict(sorted(self.phones.items(), key=lambda kv: kv[1])[-1000:])
            if new:
                self._tell()

    def listed(self) -> tuple[bytes, str]:
        """(JSON, su marca de versión). Igual para todos, y se rehace como mucho cada segundo; quitar o publicar una la rehace ya."""
        if not self.running:
            b = json.dumps(self.last or {"state": "ended"}, ensure_ascii=False).encode()
            return b, "fin"
        at, b, tag = self._list
        if time.monotonic() - at < 1 and b:
            return b, tag
        rows = [(k, r) for k, r in self._rows().items() if self._still(k)]

        def when(k):
            ph = self.s.photos[k]
            return ph.when or dt.datetime.min, ph.name
        rows.sort(key=lambda kr: when(kr[0]))
        photos = [{"id": r["id"], "v": r["v"], "w": r["w"], "h": r["h"], "d": f"{when(k)[0]:%Y-%m-%d}" if self.s.photos[k].when else "",
                   "t": f"{when(k)[0]:%H:%M}" if self.s.photos[k].when else ""} for k, r in rows]
        b = json.dumps({"state": "open", "title": self._get("title"), "studio": self._get("studio"), "contact": self._get("contact"),
                        "ssid": self._get("ssid"), "password": self._keys.get("password", ""), "photos": photos}, ensure_ascii=False).encode()
        tag = hashlib.sha256(b).hexdigest()[:16]
        self._list = (time.monotonic(), b, tag)
        return b, tag

    def photo(self, pid: str, v: str, mini: bool) -> tuple[bytes, str] | None:
        """(JPG, nombre) si ahora mismo puede verse."""
        if not self.running:
            return None
        with self._lk:
            got = next(((k, r) for k, r in self.s.store.data.get(P, {}).items() if r["id"] == pid and r["v"] == v), None)
        if got is None or not self._still(got[0]):
            return None
        try:
            with open(self._file(pid, v, mini), "rb") as f:
                return f.read(), self.s.photos[got[0]].name
        except OSError:
            return None

    def saved(self) -> None:
        with self._lk:
            self._saves += 1

    # -------------------------------------------------------------- lo que se enseña
    def here(self) -> int:
        now = time.monotonic()
        with self._lk:
            return sum(now - t < HERE for t in self.phones.values())

    def slow(self) -> bool:
        """Muchos móviles y cada foto tarda: lo medido en los últimos dos minutos."""
        now = time.monotonic()
        t = [s for at, s in list(self.took) if now - at < 120]
        return self.here() >= CROWD and len(t) >= 20 and statistics.median(t) > SLOW

    def pace(self) -> float | None:
        now = time.monotonic()
        t = [s for at, s in list(self.took) if now - at < 120]
        return statistics.median(t) if len(t) >= 5 else None

    def state(self) -> dict:
        g = self._get
        lst = self.listing() if self.is_open() else []
        return {"open": self.is_open(), "running": self.running, "listening": self.srv is not None and self.running, "opened": g("opened"), "closed": g("closed"),
                "paused": bool(g("paused")), "title": g("title", ""), "studio": g("studio", ""), "contact": g("contact", ""), "ssid": g("ssid", ""),
                "password": self._keys.get("password", ""), "which": g("which", KEPT), "look": g("look", ""), "mark": g("mark", CORNER), "px": g("px", PX),
                "address": g("address", ""), "error": self.error, "moved": self.moved, "phones": self.here(), "ever": len(self.ever),
                "published": sum(r["state"] == "out" for r in lst), "waiting": sum(r["state"] in ("queue", "up") for r in lst),
                "saved": (g("saved") or 0) + self._saves, "slow": self.slow(), "pace": self.pace(), "unread": list(self.unread),
                "blocked": dict(self.blocked), "failed": {k: v[1] for k, v in self.failed.items()}}

    def listing(self) -> list[dict]:
        """`state` = out | up (revelando) | queue | blocked | off | failed, en orden de toma."""
        if not self.s.store:
            return []
        have, want, off, out = self._rows(), self.wanted(), self.s.store.section("guest_off"), []
        for r in self.s.wall("fav" if self._get("which") == FAV else "kept"):
            k = r["key"]
            w = want.get(k)
            state = ("blocked" if k in self.blocked else "off" if k in off else "queue" if not w else "up" if k == self.preparing else
                     "out" if (have.get(k) or {}).get("version") == self._version(w) else
                     "failed" if self.failed.get(k, ("",))[0] == w["version"] else "queue")
            out.append({"key": k, "name": r["name"], "path": r["path"], "version": str(r["version"]), "state": state,
                        "why": self.blocked.get(k) or (self.failed.get(k, ("", ""))[1] if state == "failed" else "")})
        return out

    # -------------------------------------------------------------- hilo
    def _loop(self) -> None:
        while not self._stop.is_set():
            self._poke.clear()
            try:
                self.tick()
                self.sync()
                self._clean()
            except Exception as e:  # noqa: BLE001 - si este hilo muere, no se publica ni se quita nada más y nadie lo sabría
                self._told(e)
            self._poke.wait(1.5)

    def stop(self) -> None:
        """Al cerrar el evento o PhootFlow. No la da por terminada: `resume`."""
        super().stop()
        self._down()
        self.running = False
        self._clean()


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout = "PhootFlow", "", "HTTP/1.1", 12

    def log_message(self, *_a):
        pass

    def _send(self, code: int, body: bytes = b"", kind: str = "application/json; charset=utf-8", more=()) -> None:
        self.send_response(code)
        for k, v in (("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                     ("X-Frame-Options", "DENY"), ("X-Robots-Tag", "noindex"), ("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                                                                               "style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
                                                                               "base-uri 'none'; form-action 'none'"), *more):
            self.send_header(k, v)
        if code != 304:
            self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def _parts(self) -> list[str] | None:
        w = self.server.owner
        if w.srv is not self.server:                        # ya no se escucha: una conexión de antes tampoco vale
            self.close_connection = True
            return None
        parts = self.path.split("?")[0].strip("/").split("/")
        if w._keys.get("token") and self.headers.get("Host", "").strip() == w.host and hmac.compare_digest(parts[0].encode("utf-8", "replace"), w._keys["token"].encode()):
            return parts[1:]
        self.close_connection = True
        self._send(404, b"{}")
        return None

    def do_GET(self):  # noqa: N802
        p = self._parts()
        if p is None:
            return
        w = self.server.owner
        if not p:
            with open(PAGE, "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if p == ["lista"]:
            w.seen(self.headers.get("X-Movil", ""))
            b, tag = w.listed()
            if self.headers.get("X-Tengo") == tag:
                return self._send(200, b'{"same": true}')
            return self._send(200, b, more=(("X-Marca", tag),))
        if len(p) == 3 and p[0] in ("m", "f", "g"):
            got = w.photo(p[1], p[2], p[0] == "m")
            if got is None:
                return self._send(410 if not w.running else 404, b"{}")
            t = time.monotonic()
            name = re.sub(r"[^\w.-]+", "_", got[1], flags=re.ASCII) + ".jpg"
            self._send(200, got[0], "image/jpeg", (("Content-Disposition", f'{"attachment" if p[0] == "g" else "inline"}; filename="{name}"'),))
            if p[0] == "g":
                w.saved()
            if p[0] != "m":
                w.took.append((time.monotonic(), time.monotonic() - t))
            return None
        self._send(404, b"{}")

    def do_POST(self):  # noqa: N802
        """Solo «la he guardado» (en iPhone la guarda el propio móvil y no hay descarga que contar). No se lee nada de lo que manden."""
        p = self._parts()
        if p is None:
            return
        self.close_connection = True
        if p == ["guardada"] and self.server.owner.running and self.headers.get("Content-Length", "0") == "0":
            self.server.owner.saved()
            return self._send(200, b"{}")
        self._send(404, b"{}")
