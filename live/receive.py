"""«Recibir fotos» de un evento sin ventana (sin Qt): la cámara por Wi-Fi (`ftp.py`) y los móviles (`phone.py`) a la vez.

    d = Desk(cfg, sesion, nombre, on_change); d.camera(True); d.phone(True); d.state(); d.tick(); d.stop()

- La contraseña de la cámara es del equipo: se escribe en la cámara una vez. El código del móvil es de cada evento: la app espera a que
  esté abierto el suyo. Las dos cosas, cifradas con DPAPI (`directo\\recibir\\*.bin`).
- Qué está encendido va en `directo.json` y al seguir el evento vuelve solo; sin red, o si el PC cambia de Wi-Fi, `tick()` lo rehace.
- `error`: "" · «net» (sin red) · «public» (la red no es privada) · «busy» (otro programa usa el puerto).
"""
from __future__ import annotations

import hashlib
import os
import socket
import time

from scan.receive import is_home, lan_address

from . import ftp as F
from . import phone as P

QUIET = 600                                                 # s sin enviar para decirlo
WARN_FOR = 900                                              # s que se ve un aviso de la cámara


def pc_address() -> str:
    """La dirección en la red del local; también sin salida a internet (la zona Wi-Fi de un móvil sin datos)."""
    a = lan_address()
    if a.startswith("127."):
        try:
            mine = socket.gethostbyname_ex(socket.gethostname())[2]
        except OSError:
            mine = []
        a = next((x for x in mine if is_home(x) and not x.startswith("127.")), a)
    return a


class Desk:
    def __init__(self, cfg: str, session, name: str = "", on_change=None, address=pc_address, ports=(F.PORT, P.PORT), min_free: int = 1 << 30):
        from storage.secrets import SecretFile
        self.s, self.name, self.on_change, self._address, self.ports, self.min_free = session, name, on_change, address, ports, min_free
        who = hashlib.sha256(os.path.normcase(session.out).encode("utf-8")).hexdigest()[:24]
        d = os.path.join(cfg, "directo", "recibir")
        self._pass, self._keys = SecretFile(os.path.join(d, "camara.bin")), SecretFile(os.path.join(d, who + ".bin"))
        self._mem: dict[int, dict] = {}                     # si no se puede guardar, vale mientras esté abierto
        self.cam = self.tel = None                          # receptores en marcha
        self.err = {"camera": "", "phone": ""}
        self.cameras: dict[str, dict] = {}
        self.phones: dict[str, dict] = {}
        self.warned: dict[str, float] = {}                  # aviso de la cámara -> cuándo
        self.tick()

    # -------------------------------------------------------------- lo guardado
    def _want(self, k: str):
        return self.s.store.get("receive", k) if self.s.store else None

    def _put(self, k: str, v) -> None:
        self.s.store.put("receive", k, v)
        try:
            self.s.store.flush()
        except OSError:
            pass

    def _secret(self, f, new, again: bool = False) -> dict:
        got = None
        if not again:
            try:
                got = self._mem.get(id(f)) or f.read()
            except Exception:                               # dañado o de otro usuario de Windows: otro nuevo
                pass
        if not got:
            got = new()
            try:
                f.write(got)
            except Exception:                               # sin sitio o sin DPAPI: vale hasta cerrar
                pass
        self._mem[id(f)] = got
        return got

    @property
    def password(self) -> str:
        return self._secret(self._pass, lambda: {"password": F.new_password()})["password"]

    # -------------------------------------------------------------- encender y apagar
    def camera(self, on: bool) -> None:
        self._put("camera", bool(on))
        self._set_camera(on)

    def phone(self, on: bool) -> None:
        self._put("phone", bool(on))
        self._set_phone(on)

    def first_phone(self) -> None:
        """Al abrir «Del móvil» se enciende, salvo que lo hayas apagado tú."""
        if self._want("phone") is None:
            self.phone(True)

    def new_password(self) -> None:
        self._secret(self._pass, lambda: {"password": F.new_password()}, again=True)
        if self.cam:
            self._set_camera(True)

    def new_code(self) -> None:
        self._secret(self._keys, P.new_keys, again=True)
        if self.tel:
            self._set_phone(True)

    def _where(self, k: str) -> str:
        a = self._address()
        self.err[k] = "" if is_home(a) and (not a.startswith("127.") or self._address is not pc_address) else "net" if a.startswith("127.") else "public"
        return "" if self.err[k] else a

    def _set_camera(self, on: bool) -> None:
        r, self.cam = self.cam, None
        if r:
            r.stop()
            for c in self.cameras.values():
                c["online"] = 0
        self.err["camera"] = ""
        a = self._where("camera") if on else ""
        if a:
            r = F.Receiver(self.s.inbox(), self.password, self._camera_event, a, self.ports[0], self.min_free)
            r.cameras = self.cameras                        # al cambiar de red se sigue contando
            try:
                r.start()
                self.cam = r
            except OSError:
                self.err["camera"] = "busy"
        self._tell()

    def _set_phone(self, on: bool) -> None:
        r, self.tel = self.tel, None
        if r:
            r.stop()
        self.err["phone"] = ""
        a = self._where("phone") if on else ""
        if a:
            keys = self._secret(self._keys, P.new_keys)
            for port in (self.ports[1], 0):                 # el puerto va en el código: si está ocupado vale otro
                r = P.Receiver(self.s.inbox(), keys, P.StoreDone(self.s.store), self.name, self._phone_event, a, port, self.min_free)
                r.phones = self.phones
                try:
                    r.start()
                    self.tel, self.err["phone"] = r, ""
                    break
                except OSError:
                    self.err["phone"] = "busy"
        self._tell()

    def tick(self) -> None:
        """Cada pocos segundos: vuelve a encender lo que debía estarlo y sigue al PC si cambia de red."""
        if self.s.store is None:
            return
        for k, r, fn in (("camera", self.cam, self._set_camera), ("phone", self.tel, self._set_phone)):
            if not self._want(k):
                continue
            a = self._address()
            if r is None or (r.address != a and not (a.startswith("127.") and not r.address.startswith("127."))):
                was = self.err[k]                           # sin red un momento no se tira lo que ya estaba escuchando
                if r is None and was and a.startswith("127.") and self._address is pc_address:
                    self.err[k] = "net"
                    continue
                fn(True)

    def stop(self) -> None:
        for r in (self.cam, self.tel):
            if r:
                r.stop()
        self.cam = self.tel = None

    # -------------------------------------------------------------- lo que pasa
    def _camera_event(self, kind: str, d: dict) -> None:
        if kind in ("password", "refused", "full"):
            self.warned[kind] = time.time()
        elif kind == "on":
            self.warned.pop("password", None)
        if kind == "photo":
            self.s.poke()
        self._tell()

    def _phone_event(self, kind: str, _d: dict) -> None:
        if kind == "photo":
            self.s.poke()
        self._tell()

    def _tell(self) -> None:
        if self.on_change:
            self.on_change()

    def state(self) -> dict:
        now = time.time()
        cams = [dict(c, ip=ip, n=i + 1, quiet=now - c["at"] > QUIET if c["at"] else False)
                for i, (ip, c) in enumerate((k, v) for k, v in list(self.cameras.items()) if v["photos"] or v["online"] > 0)]
        return {"camera": bool(self._want("camera")), "phone": bool(self._want("phone")), "error": dict(self.err),
                "address": self.cam.address if self.cam else "", "port": self.cam.port if self.cam else 0, "user": F.USER, "password": self.password,
                "url": self.tel.url if self.tel else "", "cameras": cams, "phones": [dict(p, n=i + 1) for i, p in enumerate(list(self.phones.values()))],
                "warned": {k for k, t in list(self.warned.items()) if now - t < WARN_FOR}}
