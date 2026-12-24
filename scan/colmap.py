"""COLMAP, el programa aparte que sitúa las cámaras (BSD-3). **Opcional: PhootFlow ni lo trae ni lo descarga.** Si no está, se dice.

    exe = find()                             # None si no está
    folder = locate(work, "fotos", "tapas", exe, {"0001.jpg": (1536, 2040, 1479)})       # cameras.txt, images.txt y points3D.txt

Todo con el procesador y dentro de la carpeta de trabajo, con nombres sin acentos: COLMAP no se lleva bien con ellos.
"""
from __future__ import annotations

import contextlib
import glob
import os
import shutil
import sqlite3
import subprocess
import sys
import time

from scan.cameras import ScanError

ENV = "PHOOTFLOW_COLMAP"
DB, LIST = "colmap.db", "lista.txt"
MISSING = "Falta COLMAP, el programa que calcula desde dónde se hizo cada foto. Es gratuito y se instala aparte."
STAGES = (("feature_extractor", "Buscando detalles en las fotos"), ("exhaustive_matcher", "Emparejando las fotos"), ("mapper", "Situando las cámaras"),
          ("model_converter", "Situando las cámaras"))


def tools_dir() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhootFlow", "herramientas", "colmap")


def find(path: str = "") -> str | None:
    """El que se diga, el de la variable `PHOOTFLOW_COLMAP`, el de la carpeta de herramientas o el del sistema."""
    for p in (path, os.environ.get(ENV, "")):
        if p and os.path.isfile(p):
            return p
    got = sorted(glob.glob(os.path.join(tools_dir(), "**", "colmap.exe" if os.name == "nt" else "colmap"), recursive=True), key=len)
    return got[0] if got else shutil.which("colmap")


def _call(tool, args: list[str], cwd: str, log: str, cancelled=None) -> None:
    cmd = [*([tool] if isinstance(tool, str) else tool), *args]
    env = {**os.environ, "OMP_NUM_THREADS": str(threads())}
    with open(log, "ab") as f:
        try:
            p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=env,
                                 creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        except OSError as e:
            raise ScanError(f"COLMAP no arranca: {e.strerror or e}.") from None
        try:
            while p.poll() is None:
                if cancelled is not None:
                    cancelled()
                time.sleep(0.05)
        finally:                                                                             # al cancelar, nuestro proceso no se queda trabajando
            if p.poll() is None:
                p.kill()
                p.wait()
    if p.returncode:
        raise ScanError("COLMAP no ha podido con estas fotos." if args[0] != "mapper" else "COLMAP no ha podido situar las cámaras.")


def threads() -> int:
    return max(1, min(6, (os.cpu_count() or 2) - 2))


def forget(work: str) -> None:
    for p in ("", "-shm", "-wal"):
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(work, DB + p))


def _known(work: str) -> dict[str, int]:
    """Las fotos que COLMAP ya ha mirado, con su cámara. Con una base a medias o dañada se empieza de cero."""
    p = os.path.join(work, DB)
    if not os.path.isfile(p):
        return {}
    try:
        with contextlib.closing(sqlite3.connect(p)) as c:
            return {n: int(k) for n, k in c.execute("select i.name, i.camera_id from images i join descriptors d on d.image_id = i.image_id")}
    except sqlite3.Error:
        forget(work)
        return {}


def locate(work: str, photos: str, covers: str, tool, shots: dict[str, tuple], progress=None, cancelled=None) -> str:
    """Sitúa las fotos de `work/photos` sin mirar lo que tapa `work/covers`. Devuelve la carpeta con el resultado en texto.

    `shots`: nombre → (ancho, alto, focal en px o 0). Las del mismo tamaño y focal son de la misma cámara: no se puede tocar el zoom.
    Llamado otra vez con más fotos, solo mira y empareja las nuevas; situarlas sí se hace con todas."""
    if not tool:
        raise ScanError(MISSING)
    out, log, n = "situadas", os.path.join(work, "colmap.log"), str(threads())
    known, groups = _known(work), {}
    for k, v in sorted(shots.items()):
        groups.setdefault(tuple(v), []).append(k)
    shutil.rmtree(os.path.join(work, out), ignore_errors=True)
    os.makedirs(os.path.join(work, out))

    def run(i: float, name: str, *args) -> None:
        if progress is not None:
            progress(i / 3, dict(STAGES)[name])
        _call(tool, [name, *args], work, log, cancelled)

    for j, ((w, h, focal), names) in enumerate(groups.items()):
        new = [k for k in names if k not in known]
        if not new:
            continue
        with open(os.path.join(work, LIST), "w", encoding="ascii", newline="\n") as f:
            f.write("\n".join(new) + "\n")
        cam = next((known[k] for k in names if k in known), 0)
        lens = ["--ImageReader.existing_camera_id", str(cam)] if cam else ["--ImageReader.single_camera", "1", "--ImageReader.camera_model", "SIMPLE_RADIAL"]
        if not cam and focal > 0:
            lens += ["--ImageReader.camera_params", f"{focal:.2f},{w / 2:.1f},{h / 2:.1f},0"]
        run(j / len(groups), "feature_extractor", "--database_path", DB, "--image_path", photos, "--image_list_path", LIST, "--ImageReader.mask_path", covers, *lens,
            "--FeatureExtraction.use_gpu", "0", "--FeatureExtraction.num_threads", n)
    run(1, "exhaustive_matcher", "--database_path", DB, "--FeatureMatching.use_gpu", "0", "--FeatureMatching.num_threads", n, "--FeatureMatching.guided_matching", "1")
    run(2, "mapper", "--database_path", DB, "--image_path", photos, "--output_path", out, "--Mapper.num_threads", n)
    best, most = None, 0
    for d in sorted(os.listdir(os.path.join(work, out))):                                    # a veces salen varios trozos sueltos: vale el que tiene más fotos
        rel = os.path.join(out, d)
        full = os.path.join(work, rel)
        if not os.path.isdir(full):
            continue
        if not os.path.isfile(os.path.join(full, "images.txt")):
            _call(tool, ["model_converter", "--input_path", rel, "--output_path", rel, "--output_type", "TXT"], work, log, cancelled)
        with open(os.path.join(full, "images.txt"), encoding="utf-8") as f:
            k = sum(1 for x in f if not x.startswith("#")) // 2
        if k > most:
            best, most = full, k
    if best is None:
        raise ScanError("No se ha podido situar ninguna cámara. Suele faltar dibujo alrededor: pon el objeto sobre una hoja de periódico.")
    return best
