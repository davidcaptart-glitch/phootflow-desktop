"""E9: prueba de RAW que LibRaw no sabe revelar (NEF «High Efficiency», CR3/cámaras nuevas) con un archivo real.

La hace David en su PC (el repositorio es público: aquí no hay fotos reales):

    python tools/probar_nef.py D:/fotos/DSC_0001.NEF [más archivos o una carpeta]
    python tools/probar_nef.py D:/fotos/DSC_0001.NEF --sin-dng   # como si no estuviera el Adobe DNG Converter

Cada RAW se **copia** a una carpeta temporal y se trabaja con la copia: nada se escribe junto a los originales
(la caché `.phootflow/dng` del conversor queda en la carpeta temporal). De cada uno dice:

- si LibRaw (rawpy) lo revela directamente o con qué error;
- si lleva JPEG incrustado y de qué tamaño;
- dónde está el Adobe DNG Converter (`engine.dng_converter`) y si la conversión a DNG 1.4 funciona y cuánto tarda;
- el estilo de imagen leído de las MakerNotes del original (`engine.camera_style`) y el perfil DCP que tocaría;
- el análisis de Events (`engine.analyze`): tiempo, avisos (¿sale el de «RAW no compatible»?), tamaño;
- la exportación (`engine.export`): tamaño del JPG de entrega.

Al final escribe `informe_nef.md` en la carpeta temporal y lo enseña. Devuelve 1 si alguno no se pudo trabajar.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine as E  # noqa: E402


def _files(args: list[str]) -> list[str]:
    out = []
    for a in args:
        if os.path.isdir(a):
            out += [os.path.join(a, f) for f in sorted(os.listdir(a)) if E.is_raw(os.path.join(a, f))]
        elif os.path.isfile(a):
            out.append(a)
        else:
            print(f"No existe: {a}")
    return out


def probe(src: str, work: str, use_dng: bool = True) -> dict:
    """Prueba un RAW (copiado a `work`). Devuelve las medidas y `ok`."""
    import rawpy
    r = {"archivo": os.path.basename(src), "MB": round(os.path.getsize(src) / 1e6, 1), "ok": False}
    d = os.path.join(work, os.path.splitext(os.path.basename(src))[0])
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, os.path.basename(src))
    shutil.copy2(src, path)
    r["cámara"] = " ".join(E.camera_of(src)).strip() or "?"
    r["estilo"] = E.camera_style(src) or "(ninguno)"
    try:
        prof = E.camera_profile_for(src, E.dcp.AUTO)
        r["perfil DCP"] = getattr(prof, "name", "") or ("(sin perfiles de esta cámara)" if prof is None else "?")
    except Exception as e:
        r["perfil DCP"] = f"error: {e}"
    t = time.perf_counter()
    try:
        with rawpy.imread(path) as raw:
            raw.postprocess(half_size=True, use_camera_wb=True)
        r["LibRaw"] = f"revela ({time.perf_counter() - t:.1f} s)"
    except Exception as e:
        r["LibRaw"] = f"NO: {type(e).__name__}: {e}"
    prev = E._raw_preview(path, True)
    r["JPEG incrustado"] = "no" if prev is None else f"{prev.shape[1]}×{prev.shape[0]} (a media resolución)"
    exe = E.dng_converter() if use_dng else ""
    r["DNG Converter"] = exe or ("(desactivado con --sin-dng)" if not use_dng else "no instalado")
    real_conv = E.dng_converter
    if not use_dng:
        E.dng_converter = lambda: ""
    try:
        if exe and not r["LibRaw"].startswith("revela"):
            t = time.perf_counter()
            dng = E.converted_dng(path)
            r["conversión"] = (f"{os.path.basename(dng)} {os.path.getsize(dng) / 1e6:.1f} MB en "
                               f"{time.perf_counter() - t:.1f} s") if dng else "falló"
        st = E.Settings(ratios=["4:5"], sizes=["max"], cache_dir=os.path.join(d, "previas"), workers=1)
        ph = E.list_photos(d)[0]
        t = time.perf_counter()
        E.analyze(ph, st)
        r["análisis"] = f"{time.perf_counter() - t:.1f} s" + (f" · error: {ph.error}" if ph.error else "")
        r["calidad"] = "—" if ph.error else ("vista previa JPEG (PREVIEW_ONLY)" if ph.path in E.PREVIEW_ONLY else
                        "DNG convertido" if ph.path in E._DNG_OF else "RAW completo")
        r["aviso"] = "sí: " + E.PREVIEW_WARN[:40] + "…" if E.PREVIEW_WARN in (ph.warn or "") else (ph.warn or "—")
        if not ph.error:
            ph.keep = True
            out = os.path.join(d, "Editadas")
            t = time.perf_counter()
            files = E.export(ph, st, out)
            jpg = next((f for f in files if f.lower().endswith(".jpg")), "")
            if jpg:
                from PIL import Image
                with Image.open(jpg) as im:
                    size = f"{im.width}×{im.height}"
                r["exportar"] = f"{time.perf_counter() - t:.1f} s · {size} · {os.path.getsize(jpg) / 1e6:.1f} MB"
                r["ok"] = True
            else:
                r["exportar"] = "no escribió ningún JPG"
    except Exception as e:
        r["error"] = f"{type(e).__name__}: {e}"
    finally:
        E.dng_converter = real_conv
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Prueba RAW que LibRaw no revela (NEF «HE»…) con archivos reales.")
    ap.add_argument("raws", nargs="+", help="archivos RAW o carpetas")
    ap.add_argument("--sin-dng", action="store_true", help="como si no estuviera el Adobe DNG Converter")
    ap.add_argument("--keep", action="store_true", help="no borrar la carpeta temporal")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    files = _files(a.raws)
    if not files:
        print("Ningún RAW que probar.")
        return 1
    work = tempfile.mkdtemp(prefix="phootflow_nef_")
    E.prepare_detectors(1)
    rows = []
    for f in files:
        print(f"· {f}", flush=True)
        rows.append(probe(f, work, not a.sin_dng))
    keys = ["archivo", "MB", "cámara", "estilo", "perfil DCP", "LibRaw", "JPEG incrustado", "DNG Converter",
            "conversión", "análisis", "calidad", "aviso", "exportar", "error"]
    md = ["# Prueba de RAW no compatibles con LibRaw (E9)", "", f"Carpeta temporal: {work}", ""]
    for r in rows:
        md.append(f"## {r['archivo']} — {'bien' if r['ok'] else 'MAL'}")
        md += [f"- **{k}**: {r[k]}" for k in keys if k in r and k != "archivo"]
        md.append("")
    text = "\n".join(md)
    rep = os.path.join(work, "informe_nef.md")
    with open(rep, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    if not a.keep:
        keep = os.path.join(tempfile.gettempdir(), "informe_nef.md")
        shutil.copyfile(rep, keep)
        shutil.rmtree(work, ignore_errors=True)
        print(f"Informe copiado a {keep}")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
