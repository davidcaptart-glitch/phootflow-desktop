"""Batería del vectorizador: convierte las 10 imágenes sintéticas (o tus fotos) y guarda el informe.

    python tools/bateria_vectorizar.py                       # las 10, cada una con su perfil
    python tools/bateria_vectorizar.py --perfiles todos      # las 10 con los 8 perfiles
    python tools/bateria_vectorizar.py --fotos "D:/pruebas"  # tus fotos (se quedan en tu equipo)

El informe (informe.md, informe.csv) y, por cada conversión, la entrada y el resultado en PNG van a
`--salida` (por defecto %APPDATA%\\PhootFlow\\ia\\bateria\\<fecha>). Nada de esto va al repositorio.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--perfiles", default="", help="«todos» o ids separados por comas (por defecto, el de cada imagen)")
    ap.add_argument("--fotos", default="", help="carpeta con tus fotos en lugar de las sintéticas")
    ap.add_argument("--salida", default="", help="carpeta del informe")
    ap.add_argument("--solo", default="", help="ids de imágenes sintéticas separados por comas")
    a = ap.parse_args()

    import shutil
    from ai_core.vectorize import battery as B, engine as VE, profiles as VP

    base = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "PhootFlow", "ia")
    out = a.salida or os.path.join(base, "bateria", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)
    profs = list(VP.PROFILES) if a.perfiles == "todos" else [p for p in a.perfiles.split(",") if p] or None
    eng = VE.VectorizeEngine(os.path.join(out, "trabajos"))   # trabajos aparte: no se mezclan con los tuyos
    try:
        rows = B.run(eng, profiles=profs, folder=a.fotos, only=[s for s in a.solo.split(",") if s] or None)
        for r in rows:
            if r.get("job"):
                stem = f"{os.path.splitext(r['sample'])[0]}-{r['profile']}"
                for src, suf in (("input.png", "entrada"), ("preview.png", "vector")):
                    shutil.copyfile(eng.store.path(r["job"], src), os.path.join(out, f"{stem}-{suf}.png"))
                shutil.copyfile(eng.store.path(r["job"], "clean.svg"), os.path.join(out, f"{stem}.svg"))
    finally:
        eng.shutdown()
    md = B.report_md(rows)
    with open(os.path.join(out, "informe.md"), "w", encoding="utf-8") as f:
        f.write(md + "\n")
    with open(os.path.join(out, "informe.csv"), "w", encoding="utf-8-sig", newline="") as f:
        f.write(B.report_csv(rows))
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    print(f"\nInforme en {out}")
    return 0 if all(r.get("status") == "done" for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
