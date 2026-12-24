"""E2: prueba de la subida de EVENTS a Google Drive con una cuenta real. **La ejecuta David**, nunca una sesión de
Claude: usa su cuenta y su permiso de Drive (`%APPDATA%\\PhootFlow\\drive_token.bin`).

    python tools/probar_drive.py --carpeta "https://drive.google.com/drive/folders/XXXX"
    python tools/probar_drive.py --carpeta XXXX --mb 2000 --borrar

Hace lo mismo que `app.Worker.upload` («Subir a Google Drive» al exportar) con datos sintéticos:

1. comprueba el permiso (si no hay, abre el navegador para concederlo, como la ventana) y la carpeta destino;
2. crea dentro `PhootFlow · prueba E2 <fecha>` con `Editadas/Entrega/Color`, `Editadas/Entrega/Blanco y negro`
   y `Editadas/Formatos/4x5` (JPG pequeños) y `Originales/Originales.zip` de `--mb` MB (por defecto 300: varios
   trozos de 16 MB de la subida reanudable);
3. saca el enlace «cualquiera con el enlace» de `Editadas` (lo que la ventana copia al portapapeles);
4. comprueba lo subido: tamaños (`metadata`), lista (`children`) y descarga el ZIP para comparar su SHA-256;
5. con `--borrar`, manda la carpeta de prueba a la papelera de Drive (se recupera desde allí 30 días).

Imprime tiempos y velocidad de subida y escribe `informe_drive.md` en %TEMP%. Nada de esto se usa en las pruebas
automáticas (`tests/test_all.Drive` usa un servidor simulado).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import shutil
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import temporales  # noqa: E402


def _cfg_dir() -> str:
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def make_tree(work: str, mb: int) -> tuple[str, str]:
    """Editadas/ con unos JPG sintéticos y un ZIP de `mb` MB (contenido aleatorio: no se comprime)."""
    import numpy as np
    from PIL import Image
    out = os.path.join(work, "Editadas")
    rng = np.random.default_rng(7)
    for sub, n in (("Entrega/Color", 3), ("Entrega/Blanco y negro", 2), ("Formatos/4x5", 2)):
        d = os.path.join(out, *sub.split("/"))
        os.makedirs(d, exist_ok=True)
        for i in range(n):
            a = rng.integers(0, 255, (600, 900, 3), dtype=np.uint8)
            Image.fromarray(a).save(os.path.join(d, f"DSC_{i + 1:04d}.jpg"), quality=85)
    zp = os.path.join(work, "Originales.zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:
        left, k = mb * 1024 * 1024, 0
        while left > 0:
            n = min(left, 64 * 1024 * 1024)
            z.writestr(f"DSC_{k:04d}.ARW", rng.integers(0, 255, n, dtype=np.uint8).tobytes())
            left -= n
            k += 1
    return out, zp


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Prueba la subida de Events a Google Drive con tu cuenta.")
    ap.add_argument("--carpeta", required=True, help="enlace o ID de la carpeta de Drive donde probar")
    ap.add_argument("--mb", type=int, default=300, help="tamaño del ZIP de originales de prueba")
    ap.add_argument("--borrar", action="store_true", help="al acabar, la carpeta de prueba a la papelera de Drive")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import drive as gdrive

    log: list[str] = []

    def say(s):
        print(s, flush=True)
        log.append(s)

    d = gdrive.Drive(_cfg_dir())
    if not d.has_client():
        say("Falta client_secret.json en %APPDATA%\\PhootFlow (se instala desde ⚙ › Nube en la ventana).")
        return 1
    if not d.connected():
        say("Sin permiso de Drive: se abre el navegador para concederlo…")
        d.connect()
    say(f"Permiso: {'cifrado (drive_token.bin)' if os.path.exists(d.secret.path) else '?'}; "
        f"en claro (antiguo): {'sí, ¡revisar!' if os.path.exists(d.token_path) else 'no'}")
    say(f"Ámbito pedido: {gdrive.SCOPE}")
    try:
        q = d.quota()
        say(f"Cuota: {q}")
    except Exception as e:
        say(f"Cuota: no disponible ({e})")
    parent = gdrive.folder_id_from(a.carpeta)
    say(f"Carpeta destino: {d.check_folder(parent)} ({parent})")

    work = temporales.carpeta("phootflow_drive_")
    ok = True
    try:
        t = time.perf_counter()
        out, zp = make_tree(work, a.mb)
        say(f"Datos de prueba: {a.mb} MB de ZIP en {time.perf_counter() - t:.0f} s")
        session = f"PhootFlow · prueba E2 {dt.datetime.now():%Y-%m-%d %H.%M}"
        t = time.perf_counter()
        root = d.ensure_folder(session, parent)
        edited = d.ensure_folder("Editadas", root)
        cache, sizes = {".": edited}, {}
        for r, _dirs, files in os.walk(out):
            for f in files:
                rel, p = os.path.relpath(r, out), edited
                acc = ""
                for part in ([] if rel == "." else rel.split(os.sep)):
                    acc = os.path.join(acc, part)
                    if acc not in cache:
                        cache[acc] = d.ensure_folder(part, p)
                    p = cache[acc]
                fid = d.upload(os.path.join(r, f), p)
                sizes[fid] = os.path.getsize(os.path.join(r, f))
        say(f"JPG subidos: {len(sizes)} en {time.perf_counter() - t:.1f} s")
        orig = d.ensure_folder("Originales", root)
        t = time.perf_counter()
        last = [0]

        def prog(x, n):
            if x - last[0] >= 64 * 2 ** 20 or x == n:
                last[0] = x
                print(f"  ZIP {x / 2 ** 20:.0f}/{n / 2 ** 20:.0f} MB", flush=True)
        zid = d.upload(zp, orig, prog)
        secs = time.perf_counter() - t
        say(f"ZIP subido: {a.mb} MB en {secs:.0f} s ({a.mb / max(secs, 0.01):.1f} MB/s)")
        link = d.share_link(edited)
        say(f"Enlace de Editadas: {link}")
        for fid, size in sizes.items():
            m = d.metadata(fid)
            if int(m.get("size", -1)) != size:
                ok = False
                say(f"MAL: {m.get('name')} mide {m.get('size')} y se subieron {size}")
        say(f"Carpetas de Editadas: {[c.get('name') for c in d.children(edited)]}")
        t = time.perf_counter()
        back = os.path.join(work, "bajado.zip")
        d.download(zid, back)
        same = _sha(back) == _sha(zp)
        ok &= same
        say(f"ZIP descargado en {time.perf_counter() - t:.0f} s: {'idéntico (SHA-256)' if same else 'DISTINTO'}")
        if a.borrar:
            d.trash(root)
            say("Carpeta de prueba enviada a la papelera de Drive.")
        else:
            say(f"La carpeta de prueba se queda en Drive: «{session}» (bórrala a mano o repite con --borrar).")
    except Exception as e:
        ok = False
        say(f"ERROR: {type(e).__name__}: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    say("RESULTADO: " + ("bien" if ok else "MAL"))
    rep = os.path.join(tempfile.gettempdir(), "informe_drive.md")
    with open(rep, "w", encoding="utf-8") as f:
        f.write("# Prueba de Drive con cuenta real (E2)\n\n" + "\n".join(f"- {x}" for x in log) + "\n")
    print(f"Informe: {rep}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
