"""La cámara manda las fotos sola a este PC por la red del local, con su función de envío por FTP (sin Qt, sin SDK; D-346).

    r = Receiver(sesion.inbox(), clave, on_event=…); r.start(); r.address, r.port, USER; r.stop()

- Sin nada de la marca: vale para la cámara que tenga «Transferencia FTP» en sus menús. Qué cámara está probada, en
  `docs/PHOOTFLOW_LIVE.md`; que tenga el menú no quiere decir que lo esté.
- Solo recibe fotos: no enseña las que hay, no deja bajar ninguna y no borra. Cada una se escribe aparte y aparece entera en la bandeja; de
  ahí a la carpeta del evento pasa con copia comprobada (`ingest.Source`).
- Solo en una red privada, con contraseña y conexiones de datos solo de la misma cámara. **FTP no va cifrado**: quien esté en la misma Wi-Fi
  podría ver pasar las fotos. Por eso, con la Wi-Fi del fotógrafo y no con la del local.
- `Session` y `Receiver` son el mismo protocolo que la app del móvil (`FtpServer.java`): se prueban con el mismo guion.
"""
from __future__ import annotations

import hmac
import os
import re
import shutil
import socket
import threading
import time

from . import ingest as G
from . import watch as W

USER, PORT = "phootflow", 2121
MOST_CONN, IDLE, DATA_WAIT = 12, 300, 20
STRIKES, BLOCK = 8, 300.0                                   # contraseñas malas por cámara y cuánto espera
SMALL = 4096                                                # los archivos de prueba de la cámara, no más
MOST = 1 << 30
TEMP = (".tmp", ".part", ".partial", ".filepart")           # nombres de paso: algunas cámaras cambian el nombre al acabar
VIDEO = (".mp4", ".mov", ".mxf", ".avi", ".mts", ".crm", ".nev")


def new_password() -> str:
    """Se escribe con los botones de la cámara: 8 cifras (con el freno por intentos, 100 millones de combinaciones bastan)."""
    import secrets
    return "".join(secrets.choice("0123456789") for _ in range(8))


def _clean(part: str) -> str:
    p = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", part).strip(" .")[:80]
    return "_" + p if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", p.split(".")[0]) else p


class Receiver:
    def __init__(self, inbox: str, password: str, on_event=None, address: str = "", port: int = PORT, min_free: int = 1 << 30,
                 now=time.monotonic):
        from scan.receive import lan_address
        self.inbox, self.password, self.on_event = inbox, password, on_event or (lambda _kind, _d: None)
        self.address, self.port, self.min_free, self.now = address or lan_address(), port, min_free, now
        self.lk = threading.Lock()
        self.bad: dict[str, tuple[int, float]] = {}
        self.cameras: dict[str, dict] = {}                  # dirección -> {photos, bytes, at, online}
        self.conns: set[Session] = set()
        self.sock: socket.socket | None = None

    def start(self) -> None:
        from scan.receive import is_home
        if not is_home(self.address):
            raise OSError("Este PC no está en una red privada")
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if os.name == "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((self.address, self.port))
            s.listen(16)
        except OSError:
            s.close()
            raise
        self.sock, self.port = s, s.getsockname()[1]
        self._old_parts()
        threading.Thread(target=self._loop, args=(s,), daemon=True, name="directo-ftp").start()

    def _old_parts(self) -> None:
        """Las que se quedaron a medias hace días: la cámara ya no va a seguirlas."""
        for d, _dirs, names in os.walk(os.path.join(self.inbox)):
            for n in names:
                p = os.path.join(d, n)
                try:
                    if n.startswith(".") and n.endswith(G.PART) and time.time() - os.path.getmtime(p) > 2 * 86400:
                        os.remove(p)
                except OSError:
                    pass

    def stop(self) -> None:
        s, self.sock = self.sock, None
        if s is not None:
            s.close()
        with self.lk:
            left = list(self.conns)
        for c in left:
            c.kill()
        for c in left:
            c.thread.join(5)

    def _loop(self, s: socket.socket) -> None:
        while self.sock is s:
            try:
                c, addr = s.accept()
            except OSError:
                return
            with self.lk:
                full = len(self.conns) >= MOST_CONN
                if not full:
                    x = Session(self, c, addr[0])
                    self.conns.add(x)
            if full:
                try:
                    c.sendall(b"421 Hay demasiadas conexiones\r\n")
                finally:
                    c.close()
            else:
                x.thread.start()

    def blocked(self, ip: str) -> bool:
        with self.lk:
            n, until = self.bad.get(ip, (0, 0.0))
            return n >= STRIKES and self.now() < until

    def check(self, ip: str, password: str) -> bool:
        ok = hmac.compare_digest(password.encode("utf-8", "replace"), self.password.encode())
        with self.lk:
            if ok:
                self.bad.pop(ip, None)
            else:
                n, until = self.bad.get(ip, (0, 0.0))
                self.bad[ip] = (1 if n >= STRIKES and self.now() >= until else n + 1, self.now() + BLOCK)
        return ok

    def note(self, ip: str, kind: str, **d) -> None:
        with self.lk:
            c = self.cameras.setdefault(ip, {"photos": 0, "bytes": 0, "at": 0.0, "online": 0})
            if kind == "photo":
                c["photos"] += 1
                c["bytes"] += d["size"]
                c["at"] = time.time()
            elif kind in ("on", "off"):
                c["online"] += 1 if kind == "on" else -1
        try:
            self.on_event(kind, dict(d, camera=ip))
        except Exception:                                   # la ventana no puede cortar a la cámara
            pass


class Session:
    """Una conexión de la cámara."""

    def __init__(self, r: Receiver, conn: socket.socket, ip: str):
        self.r, self.c, self.ip = r, conn, ip
        self.user, self.ok, self.cwd = "", False, []
        self.pasv: socket.socket | None = None
        self.active: tuple[str, int] | None = None
        self.data: socket.socket | None = None
        self.rest, self.rename, self.dead = 0, None, False
        self.held: dict[str, str] = {}                      # nombre de paso -> archivo
        self.sent: dict[str, int] = {}                      # lo ya entregado: hay cámaras que preguntan el tamaño al acabar
        self.thread = threading.Thread(target=self.run, daemon=True, name="directo-ftp-camara")

    def kill(self) -> None:
        self.dead = True
        for s in (self.data, self.pasv, self.c):
            if s is not None:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                s.close()

    def say(self, line: str) -> None:
        self.c.sendall(line.encode("utf-8") + b"\r\n")

    def run(self) -> None:
        try:
            self.c.settimeout(IDLE)
            self.c.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            if self.r.blocked(self.ip):
                self.say("421 Demasiadas contraseñas equivocadas. Espera unos minutos")
                return
            self.say("220 PhootFlow")
            f = self.c.makefile("rb")
            while not self.dead:
                raw = f.readline(4097)
                if not raw or len(raw) > 4096:
                    return
                raw = raw.lstrip(b"\xff\xf4\xf2")            # el «interrumpe» de telnet que va delante de ABOR
                try:
                    line = raw.decode("utf-8")
                except UnicodeDecodeError:
                    line = raw.decode("latin-1")
                cmd, _, arg = line.rstrip("\r\n").partition(" ")
                if self.do(cmd.upper(), arg.strip() if cmd.upper() != "PASS" else arg):
                    return
        except (OSError, ValueError):
            pass
        finally:
            for p in self.held.values():
                self._drop(p)
            self.kill()
            if self.ok:
                self.r.note(self.ip, "off")
            with self.r.lk:
                self.r.conns.discard(self)

    # -------------------------------------------------------------- órdenes
    def do(self, cmd: str, arg: str) -> bool:
        if cmd == "QUIT":
            self.say("221 Adiós")
            return True
        if cmd == "USER":
            self.user = arg
            self.say("331 Contraseña")
        elif cmd == "PASS":
            if self.user.strip().lower() == USER and self.r.check(self.ip, arg):
                if not self.ok:
                    self.ok = True
                    self.r.note(self.ip, "on")
                self.say("230 Dentro")
            else:
                self.r.check(self.ip, "") if self.user.strip().lower() != USER else None
                self.r.note(self.ip, "password")
                time.sleep(0.5)
                self.say("530 Usuario o contraseña equivocados")
                return self.r.blocked(self.ip)
        elif cmd in ("AUTH", "PROT", "PBSZ"):
            self.say("502 Sin cifrado: elige FTP, no FTPS")
        elif cmd == "FEAT":
            self.c.sendall(b"211-Funciones\r\n UTF8\r\n EPSV\r\n PASV\r\n SIZE\r\n REST STREAM\r\n211 Fin\r\n")
        elif cmd == "SYST":
            self.say("215 UNIX Type: L8")
        elif cmd in ("NOOP", "OPTS", "ALLO", "SITE", "CLNT"):
            self.say("200 Vale")
        elif not self.ok:
            self.say("530 Falta la contraseña")
        else:
            f = getattr(self, "c_" + cmd.lower(), None)
            if f is None:
                self.say("502 Esto no se usa aquí")
            else:
                f(arg)
                if cmd not in ("REST", "PASV", "EPSV", "PORT", "EPRT", "TYPE"):
                    self.rest = 0
                if cmd != "RNFR":
                    self.rename = None
        return False

    def c_type(self, _a):
        self.say("200 Vale")

    def c_mode(self, a):
        self.say("200 Vale" if a.upper() == "S" else "504 Solo S")

    def c_stru(self, a):
        self.say("200 Vale" if a.upper() == "F" else "504 Solo F")

    # las carpetas de la cámara son de mentira: sirven para no mezclar dos numeraciones iguales
    def _path(self, a: str) -> list[str]:
        out = [] if a.startswith(("/", "\\")) else list(self.cwd)
        for p in re.split(r"[/\\]+", a):
            if p == "..":
                out = out[:-1]
            elif p not in ("", "."):
                out.append(_clean(p) or "_")
        return out[:8]

    def c_pwd(self, _a):
        self.say(f'257 "/{"/".join(self.cwd)}"')
    c_xpwd = c_pwd

    def c_cwd(self, a):
        self.cwd = self._path(a)
        self.say("250 Vale")

    def c_cdup(self, _a):
        self.cwd = self.cwd[:-1]
        self.say("250 Vale")

    def c_mkd(self, a):
        self.say(f'257 "/{"/".join(self._path(a))}"')
    c_xmkd = c_mkd

    def c_rest(self, a):
        self.rest = int(a) if a.isdigit() and len(a) < 12 else 0
        self.say(f"350 Desde {self.rest}")

    def _listen(self) -> int:
        if self.pasv:
            self.pasv.close()
        self.active = None
        self.pasv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.pasv.bind((self.r.address, 0))
        self.pasv.listen(1)
        self.pasv.settimeout(1)
        return self.pasv.getsockname()[1]

    def c_pasv(self, _a):
        p = self._listen()
        self.say(f"227 Modo pasivo ({self.r.address.replace('.', ',')},{p >> 8},{p & 255})")

    def c_epsv(self, a):
        if a.upper() == "ALL":
            return self.say("200 Vale")
        self.say(f"229 Modo pasivo (|||{self._listen()}|)")

    def _to(self, ip: str, port: int) -> None:
        if ip != self.ip or not 1024 <= port <= 65535:       # solo a la propia cámara: que no sirva para llamar a otros
            return self.say("501 Dirección no válida")
        if self.pasv:
            self.pasv.close()
        self.pasv, self.active = None, (ip, port)
        self.say("200 Vale")

    def c_port(self, a):
        n = [int(x) for x in a.split(",")] if re.fullmatch(r"\d{1,3}(,\d{1,3}){5}", a) else [0] * 6
        self._to(".".join(map(str, n[:4])), n[4] * 256 + n[5])

    def c_eprt(self, a):
        m = re.fullmatch(r"\|1\|([\d.]+)\|(\d{1,5})\|", a)
        self._to(m[1], int(m[2])) if m else self.say("522 Solo |1|")

    def _open(self) -> socket.socket | None:
        """La conexión de datos, solo con la misma cámara."""
        p, a, self.pasv, self.active = self.pasv, self.active, None, None
        if p is None and a is None:
            self.say("425 Falta PASV o PORT")
            return None
        self.say("150 Adelante")
        try:
            if p is None:
                self.data = socket.create_connection(a, DATA_WAIT, source_address=(self.r.address, 0))
            else:
                end = time.monotonic() + DATA_WAIT
                while self.data is None and time.monotonic() < end and not self.dead:
                    try:
                        c, addr = p.accept()
                    except TimeoutError:
                        continue
                    if addr[0] == self.ip:
                        self.data = c
                    else:
                        c.close()
                if self.data is None:
                    raise TimeoutError
        except OSError:
            self.say("425 No se ha podido abrir la conexión de datos")
            return None
        finally:
            if p:
                p.close()
        self.data.settimeout(60)
        return self.data

    def _shut(self) -> None:
        d, self.data = self.data, None
        if d:
            d.close()

    def _list(self, text: str) -> None:
        d = self._open()
        if d:
            try:
                d.sendall(text.encode("utf-8"))
                self._shut()
                self.say("226 Hecho")
            finally:
                self._shut()

    def c_list(self, _a):
        self._list("")                                      # lo que ya hay no se enseña
    c_nlst = c_mlsd = c_list

    # -------------------------------------------------------------- recibir
    def _dir(self, parts: list[str]) -> str:
        return os.path.join(self.r.inbox, "camara " + self.ip, "-".join(parts)[:120] or "raiz")

    def _file(self, a: str) -> str:
        *d, name = self._path(a) or ["_"]
        return os.path.join(self._dir(d), name)

    @staticmethod
    def _part(dst: str) -> str:
        d, n = os.path.split(dst)
        return os.path.join(d, "." + n + G.PART)

    @staticmethod
    def _drop(path: str) -> None:
        try:
            os.remove(path)
        except OSError:
            pass

    def c_size(self, a):
        f = self._file(a)
        try:                                                # de una foto a medias, lo que hay: así la cámara sigue donde iba
            self.say(f"213 {self.sent[f] if f in self.sent else os.path.getsize(self._part(f))}")
        except OSError:
            self.say("550 No está")

    def c_dele(self, _a):
        self.say("250 Vale")                                # la de prueba no se guarda y las fotos no se borran: nada que hacer
    c_rmd = c_xrmd = c_dele

    def c_abor(self, _a):
        self.say("226 Hecho")

    def c_stor(self, a, keep_from: int | None = None):
        dst = self._file(a)
        name = os.path.basename(dst)
        photo, temp = W.is_photo(name), name.lower().endswith(TEMP)
        if name.lower().endswith(VIDEO):
            self.r.note(self.ip, "refused", name=name)
            return self.say("553 Solo fotos: quita los vídeos del envío")
        part, start = self._part(dst), self.rest if keep_from is None else keep_from
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if start > have:
            return self.say(f"554 Solo hay {have}")
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if shutil.disk_usage(self.r.inbox).free < self.r.min_free:
                self.r.note(self.ip, "full")
                return self.say("452 No queda sitio en el PC")
        except OSError:
            return self.say("451 No se puede guardar en el PC")
        d = self._open()
        if d is None:
            return
        n, why, whole = start, "", False
        try:
            with open(part, "r+b" if start else "wb") as f:
                f.truncate(start)
                f.seek(start)
                while True:
                    b = d.recv(1 << 18)
                    if not b:
                        whole = True
                        break
                    n += len(b)
                    if n > (MOST if photo or temp else SMALL):
                        why = "552 Solo fotos"
                        break
                    if photo or temp:
                        f.write(b)
                f.flush()
                os.fsync(f.fileno())
        except TimeoutError:
            why = "426 La cámara ha dejado de enviar"
        except OSError as e:
            why = "452 No queda sitio en el PC" if e.errno == 28 or getattr(e, "winerror", 0) in (39, 112) else "426 Se ha cortado"
        finally:
            self._shut()
        if whole and not why:
            if temp:
                self.held[dst] = part
            elif photo:
                why = self._land(part, dst, n)
            else:
                self._drop(part)
        elif not (photo or temp):
            self._drop(part)
        if not self.dead:
            self.say(why or "226 Recibida")

    def _land(self, part: str, dst: str, size: int) -> str:
        """Aparece entera en la bandeja. Si está a medias lo dirá la comprobación de siempre (`integrity`)."""
        try:
            os.replace(part, dst)
        except OSError:
            return "451 No se puede guardar en el PC"
        self.sent[dst] = size
        self.r.note(self.ip, "photo", name=os.path.basename(dst), size=size)
        return ""

    def c_appe(self, a):
        part = self._part(self._file(a))
        self.c_stor(a, os.path.getsize(part) if os.path.exists(part) else 0)

    def c_rnfr(self, a):
        f = self._file(a)
        self.rename = f if f in self.held else None
        self.say("350 ¿Con qué nombre?" if self.rename else "550 No está")

    def c_rnto(self, a):
        old, dst = self.rename, self._file(a)
        if not old:
            return self.say("503 Falta RNFR")
        if not W.is_photo(os.path.basename(dst)):
            return self.say("553 Solo fotos")
        part = self.held.pop(old)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        self.say(self._land(part, dst, os.path.getsize(part)) or "250 Vale")
