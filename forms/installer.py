"""Instalar el motor de sólidos desde PhootFlow (sin Qt): dos descargas de su sitio oficial, comprobadas, y nada más.

- Python «embeddable» de python.org (licencia PSF) y OCCT con su enlace, `cadquery-ocp-novtk`, de pypi.org (Apache-2.0 el
  enlace, LGPL-2.1 con excepción OCCT). PhootFlow no los reparte: los baja el usuario cuando lo pide.
- En un Mac con Apple Silicon (`MAC_PARTS`), el mismo OCCT de pypi.org y el Python de python-build-standalone: python.org no
  tiene uno para Mac que se pueda poner en una carpeta sin instalarlo. **Sin probar en ninguno**: mientras `MAC_READY` sea False,
  FORMS lo dice y no se descarga nada; solo lo prueba `tools/motor_mac.py` (`install(trial=True)`).
- Van a `%APPDATA%\\PhootFlow\\motores\\occt`; el Python, dentro, en `python\\`. Así vale igual para el .exe, que no trae uno,
  y para cualquier Python que haya en el equipo; no se instala nada en Windows ni se tocan sus variables.
- Todo se prepara en una carpeta aparte y se arranca de verdad antes de ponerlo en su sitio: si algo falla, se cancela o se
  va la luz, lo que hubiera sigue como estaba.
"""
from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass

from . import engine as E


@dataclass(frozen=True)
class Part:
    id: str
    name: str
    version: str
    url: str
    size: int                    # bytes exactos: también es el tope de lo que se acepta
    sha256: str
    folder: str                  # dónde va, dentro de la carpeta del motor
    licence: str
    home: str


PARTS = (
    Part("python", "Python", "3.13.17", "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embeddable-amd64.zip", 11_441_932,
         "0ba1ee4bfcbdc3a559d27e2e9ce76d04a7839947a23f46375872c755c0d463b8", "python", "PSF License",
         "https://docs.python.org/3/license.html"),
    Part("occt", "Open CASCADE (cadquery-ocp-novtk)", "8.0.1.1.0",
         "https://files.pythonhosted.org/packages/b7/e8/5ddcb4b0633eccd81bda22e9a30d5eaa668088fdcfa65bbd6bc9f501bb1f/"
         "cadquery_ocp_novtk-8.0.1.1.0-cp313-cp313-win_amd64.whl", 47_750_971,
         "7dec43cd08a4600d970ee60a358a4c4e0f88a64261ac38e5fe55a29704f18f81", "", "OCCT: LGPL-2.1 con excepción · enlace: Apache-2.0",
         "https://github.com/Open-Cascade-SAS/OCCT · https://github.com/CadQuery/OCP"),
)
MAC_PARTS = (
    Part("python", "Python", "3.13.18", "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
         "cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz", 22_986_874,
         "d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8", "",         # dentro ya va en `python/`
         "PSF License · preparado por python-build-standalone (MPL-2.0)", "https://github.com/astral-sh/python-build-standalone"),
    Part("occt", "Open CASCADE (cadquery-ocp-novtk)", "8.0.1.2.0",
         "https://files.pythonhosted.org/packages/06/3f/bc891fec90171f2a15100426832cc07d13178d4b0c81cfb1c16a1ce17c0a/"
         "cadquery_ocp_novtk-8.0.1.2.0-cp313-cp313-macosx_11_0_arm64.whl", 67_318_179,
         "8f201cd12f660bd9b8f59faa3cb6d722a867957cc76f2f21d311585a6f028d74", "", "OCCT: LGPL-2.1 con excepción · enlace: Apache-2.0",
         "https://github.com/Open-Cascade-SAS/OCCT · https://github.com/CadQuery/OCP"),
)
MAC_READY = False                # True cuando las pruebas de FORMS pasen en un Mac (`.github/workflows/motor_forms_mac.yml`)
DISK = 600_000_000 if sys.platform == "darwin" else 400_000_000      # lo descargado y lo abierto a la vez, con aire
MAX_OPEN = 600_000_000           # tope de lo que puede ocupar un paquete abierto
CODES = {
    "offline": "No se ha podido descargar. Mira la conexión y vuelve a intentarlo.",
    "changed": "Lo descargado no es lo que se esperaba, así que no se ha instalado.",
    "space": f"No hay sitio en el disco: hacen falta unos {DISK // 1_000_000} MB libres mientras se instala.",
    "disk": "No se ha podido escribir en la carpeta del motor.",
    "busy": "El motor que hay está en uso. Cierra las otras ventanas de PhootFlow y vuelve a intentarlo.",
    "blocked": "El motor se ha descargado bien, pero no arranca en este equipo. Puede que el sistema o el antivirus lo bloqueen.",
    "cancelled": "Cancelado. No se ha instalado nada.",
    "mac": "FORMS todavía no funciona en Mac: su motor está sin comprobar. No se ha descargado nada.",
    "system": "FORMS necesita Windows o un Mac con Apple Silicon. No se ha descargado nada.",
}


class InstallError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(CODES.get(code, code))
        self.code, self.detail = code, detail


def parts() -> tuple[Part, ...]:
    """Lo que hay que descargar en este equipo; nada si no hay motor para él."""
    if sys.platform == "win32":
        return PARTS
    return MAC_PARTS if sys.platform == "darwin" and platform.machine() == "arm64" else ()


def unavailable() -> str:
    """«» si aquí se puede instalar; si no, el código del motivo («mac», «system»). No descarga ni mira nada en la red."""
    if not parts():
        return "system"
    return "mac" if sys.platform == "darwin" and not MAC_READY else ""


def download_mb() -> int:
    return round(sum(p.size for p in parts()) / 1e6)


def install(dest: str | None = None, progress=None, cancel=None, trial: bool = False) -> str:
    """Lo instala en `dest` (por defecto, su sitio) y devuelve la carpeta. `progress(0..1, texto)`; `cancel` = un `Event`.
    `trial`: también donde aún no se ofrece (`MAC_READY`), para probarlo."""
    why = unavailable()
    if why and not (trial and parts()):
        raise InstallError(why)
    dest = os.path.abspath(dest or E.home())
    base = os.path.dirname(dest)
    say = progress or (lambda _v, _t: None)

    def stop() -> None:
        if cancel is not None and cancel.is_set():
            raise InstallError("cancelled")

    new = ""
    try:
        os.makedirs(base, exist_ok=True)
        _sweep(base, dest)
        if shutil.disk_usage(base).free < DISK:
            raise InstallError("space")
        new = tempfile.mkdtemp(prefix="occt.nuevo-", dir=base)
        total, before = sum(p.size for p in parts()), 0
        for p in parts():
            pack = os.path.join(new, p.id + ".part")
            _download(p, pack, lambda n, b=before: say(.8 * (b + n) / total, "Descargando…"), stop)
            before += p.size
            stop()
            say(.8 * before / total, "Preparando…")
            _unpack(pack, os.path.join(new, p.folder), stop)
            os.remove(pack)
        _notes(new)
        say(.92, "Comprobando que funciona…")
        _try(new, cancel)
        stop()
        _swap(new, dest)
        say(1.0, "Listo")
        return dest
    except InstallError:
        raise
    except OSError as e:
        raise InstallError("space" if getattr(e, "winerror", 0) in (39, 112) or e.errno == 28 else "disk", str(e)) from None
    finally:
        if new:
            shutil.rmtree(new, ignore_errors=True)


def _download(p: Part, path: str, got, stop) -> None:
    import net
    stop()
    h, n = hashlib.sha256(), 0
    try:
        req = urllib.request.Request(p.url, headers={"User-Agent": "PhootFlow"})
        with contextlib.closing(net.urlopen(req, 30)) as r:
            with open(path, "wb") as f:
                while True:
                    stop()
                    b = r.read(1 << 18)
                    if not b:
                        break
                    n += len(b)
                    if n > p.size:
                        raise InstallError("changed", f"{p.name}: más grande de lo esperado")
                    f.write(b)
                    h.update(b)
                    got(n)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise InstallError("offline", f"{p.name}: {e}") from None
    except OSError as e:
        if getattr(e, "winerror", None) or e.errno == 28:
            raise                                      # del disco, no de la red
        raise InstallError("offline", f"{p.name}: {e}") from None
    except InstallError:
        raise
    except Exception as e:                             # noqa: BLE001 - http.client: respuesta cortada o rara
        raise InstallError("offline", f"{p.name}: {type(e).__name__}") from None
    if n < p.size:
        raise InstallError("offline", f"{p.name}: descarga a medias ({n} de {p.size})")
    if h.hexdigest() != p.sha256:
        raise InstallError("changed", f"{p.name}: SHA-256 distinto")


def _unpack(pack: str, folder: str, stop) -> None:
    """Abre el ZIP (o el .tar.gz del Mac) sin dejar que nada salga de `folder`."""
    root = os.path.abspath(folder)
    if not zipfile.is_zipfile(pack):
        return _untar(pack, root, stop)
    try:
        with zipfile.ZipFile(pack) as z:
            items = z.infolist()
            if sum(i.file_size for i in items) > MAX_OPEN:
                raise InstallError("changed", "ocupa demasiado")
            for i in items:
                stop()
                to = os.path.abspath(os.path.join(root, i.filename))
                if os.path.commonpath((root, to)) != root:
                    raise InstallError("changed", f"ruta no válida: {i.filename}")
                if i.is_dir():
                    os.makedirs(to, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with z.open(i) as src, open(to, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
    except (zipfile.BadZipFile, ValueError) as e:
        raise InstallError("changed", str(e)) from None


def _untar(pack: str, root: str, stop) -> None:
    """El filtro «data» de Python no deja salir archivos ni enlaces de `root`; conserva qué se puede ejecutar."""
    try:
        with tarfile.open(pack, "r:gz") as t:
            size = 0
            for m in t:
                stop()
                size += m.size
                if size > MAX_OPEN:
                    raise InstallError("changed", "ocupa demasiado")
                t.extract(m, root, filter="data")
    except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile) as e:
        raise InstallError("changed", str(e)) from None


def _notes(folder: str) -> None:
    """Qué es cada cosa, de dónde sale y su licencia."""
    with open(os.path.join(folder, "LICENCIAS.txt"), "w", encoding="utf-8") as f:
        f.write("Motor de sólidos de FORMS. PhootFlow lo ha descargado de estos sitios a petición tuya.\n"
                "Son programas aparte, con su propia licencia; puedes sustituirlos por otra versión compatible.\n")
        for p in parts():
            f.write(f"\n{p.name} {p.version}\n  Licencia: {p.licence}\n  {p.home}\n  {p.url}\n")
    with open(os.path.join(folder, "motor.json"), "w", encoding="utf-8") as f:
        json.dump({"parts": {p.id: p.version for p in parts()}, "installed": time.strftime("%Y-%m-%d %H:%M")}, f, indent=1)


def _try(folder: str, cancel) -> None:
    """Lo arranca y le pide un sólido, con lo descargado y no con otro Python que haya en el equipo."""
    try:
        with E.Engine(folder, seconds=60) as eng:
            if eng.python != E.own_python(folder):
                raise InstallError("changed", "falta el Python del motor")
            got = eng.call("check", cancel=cancel)
            if not got["valid"] or abs(got["volume"] - got["expected"]) > 1e-3:
                raise InstallError("blocked", "la pieza de prueba no sale bien")
    except E.EngineError as e:
        raise InstallError("cancelled" if e.code == "cancelled" else "blocked", str(e)) from None


def _swap(new: str, dest: str) -> None:
    old = ""
    if os.path.isdir(dest):
        old = tempfile.mkdtemp(prefix="occt.viejo-", dir=os.path.dirname(dest))
        try:
            _rename(dest, os.path.join(old, "occt"))
        except OSError as e:                           # Windows no deja mover una carpeta con algo abierto
            shutil.rmtree(old, ignore_errors=True)
            raise InstallError("busy", str(e)) from None
    try:
        _rename(new, dest)
    except OSError:
        if old:
            _rename(os.path.join(old, "occt"), dest)       # si tampoco se puede, se queda ahí: `_sweep` lo devuelve
            shutil.rmtree(old, ignore_errors=True)
        raise
    if old:
        shutil.rmtree(old, ignore_errors=True)


def _rename(a: str, b: str) -> None:
    """El antivirus puede tener un archivo recién escrito abierto un momento."""
    for n in range(10):
        try:
            os.rename(a, b)
            return
        except PermissionError:
            if n == 9:
                raise
            time.sleep(.3)


def _sweep(base: str, dest: str) -> None:
    """Restos de una instalación que se cortó. Las de hace poco pueden ser de otra ventana: se dejan. Si el corte fue al cambiar
    uno por otro, el motor de antes vuelve a su sitio."""
    for d in sorted(os.listdir(base)):
        was = os.path.join(base, d, "occt")
        if d.startswith("occt.viejo-") and os.path.isdir(was) and not os.path.isdir(dest):
            _rename(was, dest)
    for d in os.listdir(base):
        path = os.path.join(base, d)
        if d.startswith(("occt.nuevo-", "occt.viejo-")) and time.time() - os.path.getmtime(path) > 3600:
            shutil.rmtree(path, ignore_errors=True)
