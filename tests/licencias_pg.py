"""Postgres de verdad para las migraciones de LICENSING (005, 008): Docker en WSL con la imagen `postgres:16`, como
tests/test_identidad_sql.py de IDENTITY.

Base: lo mínimo de Supabase de `tests/data/supabase_auth_stub.sql` (roles y `auth`, sin sus tablas falsas de
`licencias`/`ajustes`), las migraciones 001–004 tal cual, una licencia de antes con su clave y la fila
`ajustes.firma_privada` = «no-tocar» (las pruebas comprueban que nada la cambia). Nada de esto toca Supabase.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MIG = os.path.join(ROOT, "servidor_licencias", "migraciones")
DISTRO = os.environ.get("PHOOTFLOW_WSL", "Ubuntu-24.04")
IMAGE = "postgres:16"
LEGADO = "PF-LEGAD-00000-00000-00001"


def _wsl(*args, input_=None, timeout=120):
    return subprocess.run(["wsl", "-d", DISTRO, "--", *args], input=input_, capture_output=True,
                          timeout=timeout, encoding="utf-8", errors="replace")


def available() -> str:
    """'' si se puede; si no, el motivo para saltar las pruebas."""
    if os.name != "nt" or not shutil.which("wsl"):
        return "sin WSL"
    try:
        r = _wsl("docker", "image", "inspect", IMAGE, "--format", "ok", timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return "WSL no responde"
    return "" if r.returncode == 0 and "ok" in r.stdout else "sin Docker o sin la imagen postgres:16"


class PgError(RuntimeError):
    pass


class Session:
    """psql con la sesión abierta. Abrir WSL + Docker + psql cuesta 0,3–0,5 s y antes se pagaba en cada consulta (eran casi
    todo el tiempo de estas pruebas). Cada `run` se porta como una conexión nueva: al acabar deshace la transacción que
    haya quedado abierta y olvida papel, variables y planes; al primer error psql sale (`ON_ERROR_STOP`) y se abre otro."""

    def __init__(self, name: str):
        self.name, self.p, self.err, self.reader = name, None, [], None

    def _open(self) -> None:
        self.p = subprocess.Popen(["wsl", "-d", DISTRO, "--", "docker", "exec", "-i", self.name, "psql", "-U", "postgres",
                                   "-v", "ON_ERROR_STOP=1", "-At", "-q"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE)
        self.err = []
        self.reader = threading.Thread(target=lambda p=self.p, e=self.err: e.extend(p.stderr), daemon=True)
        self.reader.start()

    def run(self, text: str, timeout: float = 120) -> str:
        if self.p is None or self.p.poll() is not None:
            self.close()
            self._open()
        del self.err[:]
        mark, out = "fin-" + uuid.uuid4().hex, []
        guard = threading.Timer(timeout, self.p.kill)
        guard.start()
        try:
            try:
                self.p.stdin.write(f"{text}\n;\nrollback;\ndiscard all;\n\\echo {mark}\n".encode())
                self.p.stdin.flush()
            except OSError:                              # ya había salido por el error: lo cuenta stderr
                pass
            for raw in self.p.stdout:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line == mark:
                    return "\n".join(out).strip()
                out.append(line)
        finally:
            guard.cancel()
        self.p.wait(10)
        self.reader.join(10)
        msg = b"".join(self.err).decode("utf-8", "replace").strip()
        self.close()
        raise PgError(msg)

    def close(self) -> None:
        p, self.p = self.p, None
        if p is None:
            return
        try:
            p.stdin.close()                              # psql acaba solo al quedarse sin entrada
            p.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            p.kill()
            p.wait()
        self.reader.join(5)
        p.stdout.close()
        p.stderr.close()


class Pg:
    def __init__(self, prefijo: str = "pf-licencias"):
        self.name = f"{prefijo}-{uuid.uuid4().hex[:8]}"
        self.session_ = Session(self.name)

    # ---- contenedor
    def start(self) -> None:
        r = _wsl("docker", "run", "-d", "--rm", "--name", self.name, "-e", "POSTGRES_PASSWORD=pruebas", IMAGE)
        if r.returncode != 0:
            raise RuntimeError("no arranca el contenedor: " + r.stderr[:200])
        for _ in range(60):
            if _wsl("docker", "exec", self.name, "pg_isready", "-U", "postgres").returncode == 0:
                try:
                    self.sql("select 1")
                    return
                except PgError:
                    pass
            _wsl("sleep", "0.5")
        raise RuntimeError("Postgres no arranca")

    def stop(self) -> None:
        self.session_.close()
        _wsl("docker", "rm", "-f", self.name)

    # ---- SQL
    def sql(self, text: str) -> str:
        return self.session_.run(text)

    def popen(self, text: str) -> subprocess.Popen:
        """Otra conexión a la vez (para probar los bloqueos)."""
        p = subprocess.Popen(["wsl", "-d", DISTRO, "--", "docker", "exec", "-i", self.name, "psql", "-U", "postgres",
                              "-v", "ON_ERROR_STOP=1", "-At", "-q"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        p.stdin.write(text)
        p.stdin.close()
        p.stdin = None                                  # communicate() ya no lo toca
        return p

    def apply(self, name: str) -> None:
        with open(os.path.join(MIG, name), encoding="utf-8") as f:
            self.sql(f.read())

    def base(self, hasta: str = "008") -> None:
        """Supabase mínimo + 001…004 + una licencia de antes; después 005 y, según `hasta`, la 008, la 010, la 011, la 012, la 013, la 014, la 015 y la 016."""
        with open(os.path.join(HERE, "data", "supabase_auth_stub.sql"), encoding="utf-8") as f:
            stub = f.read().split("-- Tablas de otros dominios")[0]
        self.sql(stub)
        self.apply("001_licencias.sql")
        self.apply("002_productos.sql")
        self.sql(f"insert into public.ajustes values ('firma_privada', 'no-tocar');"
                 f"insert into public.licencias (clave, titular, max_equipos) values ('{LEGADO}', 'Antiguo', 1);")
        self.apply("003_catalogo.sql")
        self.apply("004_identidad.sql")
        self.apply("005_licencia_cuenta.sql")
        if hasta in ("008", "010", "011", "012", "013", "014", "015", "016"):
            self.apply("008_pagos.sql")
        if hasta in ("010", "011", "012", "013", "014", "015", "016"):
            self.apply("010_admin.sql")
        if hasta in ("011", "012", "013", "014", "015", "016"):
            self.apply("011_founder.sql")
        if hasta in ("012", "013", "014", "015", "016"):
            self.apply("012_precios.sql")
        if hasta in ("013", "014", "015", "016"):
            self.apply("013_cestas.sql")
        if hasta in ("014", "015", "016"):
            self.apply("014_gratuita_cuenta.sql")
        if hasta in ("015", "016"):
            self.apply("015_sin_precios.sql")
        if hasta == "016":
            self.apply("016_publicar_tarifa.sql")

    # ---- ayudas de datos
    def user(self, confirmed: bool = True) -> str:
        email = f"{uuid.uuid4().hex[:10]}@ejemplo.test"
        return self.sql(f"insert into auth.users (email, encrypted_password, email_confirmed_at) values "
                        f"('{email}', 'x', {'now()' if confirmed else 'null'}) returning id")

    def session(self, uid: str) -> str:
        return self.sql(f"insert into auth.sessions (user_id) values ('{uid}') returning id")

    def device(self, uid: str) -> str:
        s = self.session(uid)
        self.sql(f"select identidad.registrar_dispositivo('{uid}', '{s}', 'escritorio', 'phootflow-desktop', '1', 'PC')")
        return self.sql(f"select id from public.dispositivos where sesion_id = '{s}'")

    def licence(self, cuenta: str | None = None, max_equipos: int = 1, producto_pf: str | None = None) -> str:
        cid = f"'{cuenta}'" if cuenta else "null"
        lid = self.sql(f"insert into public.licencias (clave, max_equipos, cuenta_id, origen) values "
                       f"(licencia.nueva_clave(), {max_equipos}, {cid}, 'web') returning id")
        if producto_pf:
            self.sql(f"insert into public.contrataciones (licencia_id, producto, composicion_id, origen) "
                     f"select '{lid}', '{producto_pf}', id, 'manual' from public.composiciones "
                     f"where producto = '{producto_pf}' order by version desc limit 1")
        return lid


def huella() -> str:
    return uuid.uuid4().hex + uuid.uuid4().hex
