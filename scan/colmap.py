"""COLMAP, el programa aparte que sitúa las cámaras (BSD-3). **Opcional: PhootFlow ni lo trae ni lo descarga.** Si no está, se dice.

    exe = find()                             # None si no está
    folder = locate(work, "fotos", "tapas", tool=exe, focal=1479)       # cameras.txt, images.txt y points3D.txt

Todo con el procesador y dentro de la carpeta de trabajo, con nombres sin acentos: COLMAP no se lleva bien con ellos.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import time

from scan.cameras import ScanError

ENV = "PHOOTFLOW_COLMAP"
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


def locate(work: str, photos: str, covers: str, tool, focal: float = 0.0, size=(0, 0), progress=None, cancelled=None) -> str:
    """Sitúa las fotos de `work/photos` sin mirar lo que tapa `work/covers`. Devuelve la carpeta con el resultado en texto.

    `focal`, en px, si se sabe por los datos de la foto. Todas tienen que ser de la misma cámara y sin tocar el zoom."""
    if not tool:
        raise ScanError(MISSING)
    db, out, log, n = "colmap.db", "situadas", os.path.join(work, "colmap.log"), str(threads())
    for p in (db, db + "-shm", db + "-wal"):                                                 # de un intento a medias
        if os.path.exists(os.path.join(work, p)):
            os.remove(os.path.join(work, p))
    shutil.rmtree(os.path.join(work, out), ignore_errors=True)
    os.makedirs(os.path.join(work, out))
    lens = ["--ImageReader.camera_params", f"{focal:.2f},{size[0] / 2:.1f},{size[1] / 2:.1f},0"] if focal > 0 else []
    steps = {"feature_extractor": ["--database_path", db, "--image_path", photos, "--ImageReader.mask_path", covers, "--ImageReader.single_camera", "1",
                                   "--ImageReader.camera_model", "SIMPLE_RADIAL", *lens, "--FeatureExtraction.use_gpu", "0", "--FeatureExtraction.num_threads", n],
             "exhaustive_matcher": ["--database_path", db, "--FeatureMatching.use_gpu", "0", "--FeatureMatching.num_threads", n,
                                    "--FeatureMatching.guided_matching", "1"],
             "mapper": ["--database_path", db, "--image_path", photos, "--output_path", out, "--Mapper.num_threads", n]}
    for i, (k, text) in enumerate(STAGES[:3]):
        if progress is not None:
            progress(i / 3, text)
        _call(tool, [k, *steps[k]], work, log, cancelled)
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
