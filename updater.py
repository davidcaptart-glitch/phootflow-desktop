"""Actualización automática desde las Releases públicas de GitHub (repo «phootflow-releases»).

Cuatro formas de estar instalado:
- «setup»: instalada con PhootFlow-Setup.exe (lo normal para compañeros). Se descarga el instalador nuevo, se
  verifica y, al cerrar el programa, se ejecuta en silencio encima de la versión instalada y se reabre.
- «exe»: el PhootFlow.exe suelto. Se descarga el .exe nuevo, se verifica y un .bat lo sustituye.
- «source»: copia instalada con instalar.ps1 (Python + código). Se descarga PhootFlow-src.zip, se verifica,
  se cambia todo o nada (si algo falla, vuelve la versión anterior), se actualizan las dependencias si cambiaron y se
  reinicia. Es la vía para PCs con Smart App Control, que bloquea ejecutables sin firmar.
- «dev»: un clon de git. Solo avisa; se actualiza con git pull.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

import net
import zipfile

# El código está en un repo privado; las versiones se publican en este repo público, solo de releases.
REPO = "davidcaptart-glitch/phootflow-releases"
ASSET_EXE = "PhootFlow.exe"
ASSET_SETUP = "PhootFlow-Setup.exe"
ASSET_SRC = "PhootFlow-src.zip"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
_UA = {"User-Agent": "PhootFlow-updater", "Accept": "application/vnd.github+json"}
STAGE, BACK, PLAN = ".phootflow-nueva", ".phootflow-anterior", "plan.json"
LIST, STAMP = "archivos.txt", ".phootflow-completa"
CHECKING = "PHOOTFLOW_COMPROBANDO"
NO_ROOM = "no hay espacio libre suficiente en el disco. Libera un poco y vuelve a intentarlo; no se ha cambiado nada."
CUT = "la descarga se ha cortado. Comprueba la conexión y vuelve a intentarlo; no se ha cambiado nada."
_REQS = {"requirements.txt": [], "requirements-nodeps.txt": ["--no-deps"]}
_KEEP_ON_UPDATE = {".git", "__pycache__", ".venv", "venv"}


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in v.lstrip("v").split(".") if x.isdigit())


def is_newer(remote: str, local: str) -> bool:
    return _ver(remote) > _ver(local)


def mode() -> str:
    if getattr(sys, "frozen", False):
        if os.name != "nt":
            return "none"
        # el instalador deja su desinstalador junto al programa
        return "setup" if os.path.exists(os.path.join(os.path.dirname(sys.executable), "unins000.exe")) else "exe"
    if os.path.isdir(os.path.join(APP_DIR, ".git")):
        return "dev"
    return "source"


def can_self_update() -> bool:
    return mode() in ("setup", "exe", "source")


def latest() -> dict | None:
    """{'version', 'url', 'sha_url', 'notes'} de la última release para este modo, o None."""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers=_UA)
        with net.urlopen(req, timeout=8) as r:
            d = json.load(r)
        assets = {a["name"]: a["browser_download_url"] for a in d.get("assets", [])}
        name = {"setup": ASSET_SETUP, "exe": ASSET_EXE}.get(mode(), ASSET_SRC)
        if name not in assets:
            return None
        return {"version": d["tag_name"].lstrip("v"), "url": assets[name], "name": name,
                "sha_url": assets.get(name + ".sha256"), "notes": d.get("body") or ""}
    except Exception:
        return None


def download(info: dict, progress=None) -> str:
    """Descarga el archivo de la release y comprueba su SHA-256. Devuelve la ruta temporal."""
    if not info.get("sha_url"):
        raise RuntimeError("La versión publicada no trae suma de verificación")
    with net.urlopen(urllib.request.Request(info["sha_url"], headers=_UA), timeout=15) as r:
        expected = r.read().decode().split()[0].strip().lower()
    dest = os.path.join(tempfile.gettempdir(), "PhootFlow_nueva_" + info.get("name", ASSET_EXE))
    h = hashlib.sha256()
    try:
        with net.urlopen(urllib.request.Request(info["url"], headers=_UA), timeout=30) as r, \
                open(dest, "wb") as f:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done, total)
        if total and done < total:
            raise ConnectionError
        if h.hexdigest() != expected:
            raise RuntimeError("La descarga no coincide con la suma de verificación")
    except Exception as e:
        try:
            os.remove(dest)
        except OSError:
            pass
        if isinstance(e, OSError):
            raise RuntimeError(NO_ROOM if e.errno == errno.ENOSPC else CUT) from e
        raise
    return dest


def apply(info: dict, progress=None) -> None:
    """Descarga, verifica, instala y deja lanzado el reinicio. Después hay que cerrar la aplicación."""
    m = mode()
    if m == "setup":
        run_setup_and_restart(download(info, progress))
    elif m == "exe":
        swap_and_restart(download(info, progress))
    elif m == "source":
        install_source(download(info, progress))
        restart_source()
    else:
        raise RuntimeError("Esta copia no se puede actualizar sola (es de desarrollo): usa git pull.")


def install_source(zip_path: str, target: str = APP_DIR) -> None:
    """Cambia el código instalado por el nuevo y actualiza dependencias si cambiaron. O sale entero o se queda como estaba:
    lo nuevo se prepara aparte (en el mismo disco), lo de antes se copia, y solo entonces se cambia archivo a archivo. Si
    algo falla, o la versión nueva no arranca en este equipo, vuelve la anterior; si se corta la luz, `ready` lo
    deshace al abrir."""
    recover(target)
    if os.path.exists(os.path.join(target, BACK, PLAN)):
        raise RuntimeError("otra ventana de PhootFlow ya se está actualizando.")
    _clean(target)
    stage, back = os.path.join(target, STAGE), os.path.join(target, BACK)
    try:
        with zipfile.ZipFile(zip_path) as z:
            for n in z.namelist():  # nada fuera de la carpeta
                if n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/"):
                    raise RuntimeError(f"Paquete de actualización no válido: {n}")
            _room(target, 2 * sum(i.file_size for i in z.infolist()))
            z.extractall(stage)
        entries = os.listdir(stage)
        src = os.path.join(stage, entries[0]) if len(entries) == 1 and os.path.isdir(os.path.join(stage, entries[0])) else stage
        if not os.path.exists(os.path.join(src, "app.py")):
            raise RuntimeError("Paquete de actualización no válido: falta app.py")
        old = {n: _read(os.path.join(target, n)) for n in _REQS}
        files = []
        for root, dirs, names in os.walk(src):
            dirs[:] = [d for d in dirs if d not in _KEEP_ON_UPDATE]
            files += [os.path.relpath(os.path.join(root, f), src) for f in names]
        for rel in files:
            if os.path.exists(os.path.join(target, rel)):
                os.makedirs(os.path.dirname(os.path.join(back, rel)), exist_ok=True)
                shutil.copy2(os.path.join(target, rel), os.path.join(back, rel))
        os.makedirs(back, exist_ok=True)
        added = [rel for rel in files if not os.path.exists(os.path.join(target, rel))]
        with open(os.path.join(back, PLAN), "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "added": added}, f)
            f.flush()
            os.fsync(f.fileno())
        for rel in files:
            os.makedirs(os.path.dirname(os.path.join(target, rel)), exist_ok=True)
            os.replace(os.path.join(src, rel), os.path.join(target, rel))
        for name, extra in _REQS.items():
            path = os.path.join(target, name)
            if os.path.exists(path) and _read(path) != old[name]:
                subprocess.run([_python(console=True), "-m", "pip", "install", "--disable-pip-version-check", "-q",
                                *extra, "-r", path], check=False, creationflags=_NO_WINDOW)
        why = _starts(target)
        if why:
            raise RuntimeError(f"la versión nueva no arranca en este equipo ({why}). Sigues con la que tenías; no se ha perdido nada.")
    except BaseException as e:
        recover(target, force=True)
        if isinstance(e, OSError) and e.errno == errno.ENOSPC:
            raise RuntimeError(NO_ROOM) from e
        raise
    os.remove(os.path.join(back, PLAN))          # desde aquí ya no se deshace
    _clean(target)
    _stamp(target)


def recover(target: str = APP_DIR, force: bool = False) -> bool:
    """Deshace una actualización que se quedó a medias. No toca la que otra ventana esté haciendo ahora."""
    back = os.path.join(target, BACK)
    try:
        with open(os.path.join(back, PLAN), encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError):
        plan = None                               # aún no se había cambiado nada
    if plan is None:
        if force:
            _clean(target)
        return False
    if not force and plan.get("pid") != os.getpid() and _alive(plan.get("pid")):
        return False
    for root, _dirs, names in os.walk(back):
        for f in names:
            rel = os.path.relpath(os.path.join(root, f), back)
            if rel != PLAN:
                os.replace(os.path.join(root, f), os.path.join(target, rel))
    for rel in plan.get("added") or []:
        try:
            os.remove(os.path.join(target, rel))
        except OSError:
            pass
    os.remove(os.path.join(back, PLAN))
    _clean(target)
    return True


def missing(target: str = APP_DIR) -> list[str]:
    """Lo que falta o no es de esta versión, según la lista que trae el paquete (`archivos.txt`: tamaño y ruta)."""
    out = []
    for line in _read(os.path.join(target, LIST)).splitlines():
        size, _, rel = line.partition("\t")
        try:
            if rel and os.path.getsize(os.path.join(target, rel)) != int(size):
                out.append(rel)
        except (OSError, ValueError):
            out.append(rel)
    return out


def ready(target: str = APP_DIR) -> None:
    """Al abrir, antes de cargar nada: una instalación «source» a medias se arregla o se explica. El actualizador de la
    0.12.2 y anteriores copiaba encima sin red: con el disco lleno dejaba mezcladas las dos versiones."""
    if os.environ.get(CHECKING) or mode() != "source":
        return
    if recover(target):
        return restart_source(), sys.exit(0)
    if _read(os.path.join(target, STAMP)) == _read(os.path.join(target, "version.py")) or not missing(target):
        return _stamp(target)
    try:
        saved = os.path.join(tempfile.gettempdir(), "PhootFlow_nueva_" + ASSET_SRC)
        if not _same_version(saved, target):
            info = latest()
            if not info:
                raise RuntimeError("no se ha podido descargar de nuevo.")
            saved = download(info)
        install_source(saved, target)
    except Exception as e:
        _tell(f"La última actualización se quedó a medias y no se ha podido completar: {e}\n\nComprueba que hay internet y "
              "espacio libre en el disco y vuelve a abrir PhootFlow. Tus fotos y tus trabajos no se han tocado.")
        sys.exit(1)
    restart_source()
    sys.exit(0)


def _starts(target: str) -> str:
    """'' si la versión nueva carga; si no, la última línea del error."""
    try:
        r = subprocess.run([_python(console=True), "-c", "import sys; sys.path.insert(0, sys.argv[1]); import app", target], cwd=target,
                           env=dict(os.environ, **{CHECKING: "1"}), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           timeout=300, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return ""                                 # no se ha podido mirar: no es motivo para volver atrás
    lines = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return (lines[-1][:200] if lines else f"código {r.returncode}") if r.returncode else ""


def _room(folder: str, need: int) -> None:
    if shutil.disk_usage(folder).free < need + (50 << 20):
        raise RuntimeError(NO_ROOM)


def _same_version(zip_path: str, target: str) -> bool:
    try:
        with zipfile.ZipFile(zip_path) as z:
            name = next(n for n in z.namelist() if n.replace("\\", "/").split("/")[1:] == ["version.py"])
            return z.read(name).decode("utf-8").split() == _read(os.path.join(target, "version.py")).split() and z.testzip() is None
    except (OSError, ValueError, StopIteration, zipfile.BadZipFile):
        return False


def _stamp(target: str) -> None:
    try:
        text = _read(os.path.join(target, "version.py"))
        if _read(os.path.join(target, STAMP)) != text:
            with open(os.path.join(target, STAMP), "w", encoding="utf-8") as f:
                f.write(text)
    except OSError:
        pass


def _clean(target: str) -> None:
    for d in (STAGE, BACK):
        shutil.rmtree(os.path.join(target, d), ignore_errors=True)


def _alive(pid) -> bool:
    if os.name != "nt" or not isinstance(pid, int):
        return False
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)         # solo preguntar
    if not h:
        return False
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259


def _tell(text: str) -> None:
    """Un aviso sin Qt: puede que lo que falte sea justo la ventana."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "PhootFlow", 0x30)


def restart_source() -> None:
    subprocess.Popen([_python(console=False), os.path.join(APP_DIR, "app.py")], cwd=APP_DIR,
                     creationflags=_DETACHED, close_fds=True)


SETUP_LOG = os.path.join(tempfile.gettempdir(), "phootflow_instalacion.log")


def setup_args(setup: str, relaunch_args: str = "") -> list[str]:
    """Instalación silenciosa encima de la actual. El instalador espera a que el programa se cierre (Restart
    Manager), sustituye los archivos y lo vuelve a abrir él mismo (/RELANZAR=1, ver instalador/PhootFlow.iss)."""
    args = [setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELANZAR=1",
            f"/LOG={SETUP_LOG}"]
    if relaunch_args:
        args.append(f"/ARGS={relaunch_args}")
    return args


def run_setup_and_restart(setup: str, relaunch_args: str = "") -> None:
    """Lanza el instalador nuevo y vuelve: el programa tiene que cerrarse justo después. Sin scripts .bat
    intermedios (no siempre llegaban a ejecutarse). Lanza OSError si Windows no deja abrir el instalador."""
    args = setup_args(setup, relaunch_args)
    flags = _DETACHED
    try:  # fuera del «job» del programa, para que cerrarlo no se lleve el instalador por delante
        subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True)
    except OSError:
        subprocess.Popen(args, creationflags=flags, close_fds=True)


def swap_and_restart(new_exe: str) -> None:
    """Lanza un script que espera a que se cierre el programa, sustituye el .exe y lo reabre."""
    current = sys.executable
    bat = os.path.join(tempfile.gettempdir(), "phootflow_actualizar.bat")
    pid = os.getpid()
    with open(bat, "w", encoding="mbcs") as f:
        f.write(f"""@echo off
:espera
tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul && (timeout /t 1 /nobreak >nul & goto espera)
copy /y "{current}" "{current}.anterior" >nul
move /y "{new_exe}" "{current}" >nul || (move /y "{current}.anterior" "{current}" >nul & exit /b 1)
del "{current}.anterior" >nul 2>&1
start "" "{current}"
del "%~f0"
""")
    subprocess.Popen(["cmd", "/c", bat], creationflags=_NO_WINDOW | 0x00000008, close_fds=True)


_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_DETACHED = (0x00000008 | 0x00000200) if os.name == "nt" else 0


def _python(console: bool) -> str:
    exe = sys.executable
    d, b = os.path.split(exe)
    if os.name == "nt":
        want = "python.exe" if console else "pythonw.exe"
        alt = os.path.join(d, want)
        if os.path.exists(alt):
            return alt
    return exe


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""
