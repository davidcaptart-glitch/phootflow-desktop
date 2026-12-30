"""El motor de FORMS en un Mac con Apple Silicon: montarlo y pasar allí las pruebas que lo usan (D-471).

    python tools/motor_mac.py montar <carpeta>             # lo descarga con `forms.installer`, lo arranca y dice cuánto ocupa y tarda
    python tools/motor_mac.py pruebas 0 2 <registros>      # el trozo 0 de 2; el motor, en PHOOTFLOW_OCCT
    python tools/motor_mac.py resumen <carpeta>            # junta lo de los trozos en Markdown

Lo lanza a mano `.github/workflows/motor_forms_mac.yml`. Es lo único que instala el motor en un Mac mientras `installer.MAC_READY` sea
False; si sale bien, se pone a True y FORMS lo ofrece. Sin motor no hay pruebas: se para, en vez de saltárselas y parecer que van bien."""
from __future__ import annotations

import glob
import json
import os
import platform
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]

import prueba_mac as P  # noqa: E402

OURS = re.compile(r"test_(forms|cad_|jewel|visor|sketch2d)")
USES = re.compile(r"forms_parts|forms\.engine|from forms import|import forms\b")


def modules() -> list[str]:
    """Las pruebas de FORMS y las de quien usa su motor."""
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        name = os.path.basename(p)[:-3]
        with open(p, encoding="utf-8") as f:
            if OURS.match(name) or USES.search(f.read()):
                out.append(name)
    return out


def _mb(folder: str) -> int:
    return round(sum(os.path.getsize(p) for d, _s, fs in os.walk(folder) for f in fs
                     if not os.path.islink(p := os.path.join(d, f))) / 1e6)


def build(dest: str) -> int:
    from forms import engine as E
    from forms import installer as IN
    last = [""]

    def say(_v, text):
        if text != last[0]:
            last[0] = text
            print(text, flush=True)
    try:
        IN.install(dest, say, trial=True)
    except IN.InstallError as e:
        print(f"NO se ha montado: {e} [{e.code}] {e.detail}")
        P._save("motor.json", {"error": str(e), "detalle": e.detail})
        return 1
    with E.Engine(dest) as eng:
        info, got = eng.start(), eng.call("check")
        data = {"sistema": f"macOS {platform.mac_ver()[0]} {platform.machine()}" if sys.platform == "darwin" else platform.platform(),
                "partes": {p.id: p.version for p in IN.parts()}, "descarga_mb": IN.download_mb(), "ocupa_mb": _mb(dest),
                "arranque_ms": eng.start_ms, "occt": info.get("version"), "volumen": got["volume"], "esperado": got["expected"]}
    P._save("motor.json", data)
    print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


def tests(i: int, n: int, logs: str) -> int:
    from forms import engine as E
    if not E.find() or os.path.abspath(E.find()) != os.path.abspath(os.environ.get(E.ENV, "")):
        print(f"No hay motor en {E.ENV}: sin él, las pruebas se saltarían.")
        return 2
    return P.tests(i, n, logs, modules())


def summary(folder: str) -> str:
    lines = ["# El motor de FORMS en Mac", ""]
    for p in sorted(glob.glob(os.path.join(folder, "**", "motor.json"), recursive=True))[:1]:
        with open(p, encoding="utf-8") as f:
            lines += [f"- {k}: {v}" for k, v in json.load(f).items()] + [""]
    return "\n".join(lines) + P.summary(folder).split("\n", 1)[1]


def main(a: list[str]) -> int:
    if a[:1] == ["montar"] and len(a) == 2:
        return build(os.path.abspath(a[1]))
    if a[:1] == ["pruebas"] and len(a) == 4:
        return tests(int(a[1]), int(a[2]), a[3])
    if a[:1] == ["resumen"] and len(a) == 2:
        sys.stdout.write(summary(a[1]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
