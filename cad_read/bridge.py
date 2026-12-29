"""El enganche con el «Abrir» de FORMS (sin Qt): abre un archivo de otro programa o de Parasolid y contesta **lo mismo** que
`forms.importer.look` con un STEP, así que `importer.bring` y todo lo de después valen sin cambios.

    if bridge.takes(ruta): r = bridge.look(engine, ruta, progress, cancel)

Solo devuelve cuerpos comprobados (válidos, cerrados y con las caras del archivo); si algo no cuadra, `CadError` (un `ValueError`)
con una frase para la persona y su `code`. Un archivo con varias configuraciones trae el cuerpo de cada una, con su número.
"""
from __future__ import annotations

import hashlib
import os
import shutil

import temporales
from forms import importer as IM

from . import registry as R
from . import solid
from .errors import CadError, cancelling

OWN = ("step", "iges")                          # estos los abre FORMS por su cuenta


def programs() -> list[R.Program]:
    """Los que hoy se pueden abrir por aquí."""
    return [p for p in R.KNOWN.values() if p.id not in OWN and R.state(p.id, R.READ) == R.ON]


def extensions() -> tuple[str, ...]:
    """Para el filtro del diálogo: las extensiones de pieza que se abren."""
    return tuple(e for p in programs() for e in p.parts)


def takes(path: str) -> bool:
    """Si el archivo es de los de aquí, se sepa abrir o no: al que no, `look` le dice por qué."""
    return any(p.id not in OWN for p in R.of(path))


def look(engine, path: str, progress=None, cancel=None) -> dict:
    say = progress or (lambda *_: None)
    path = os.path.abspath(path)
    with cancelling(cancel):
        p = _program(path)
        say(0.05, "Leyendo el archivo…")
        try:
            sha = _sha(path)
            groups = [solid.read_parasolid(path)] if p.id == "parasolid" else solid.read_configs(path)
        except OSError as e:
            raise CadError("no_file", e.strerror or "") from None
        stem, bodies, total = os.path.splitext(os.path.basename(path))[0], [], sum(map(len, groups))
        work = temporales.carpeta("pf_cad_")
        try:
            for k, group in enumerate(groups, 1):
                say(0.4 + 0.5 * len(bodies) / total, "Construyendo la pieza…")
                made = solid.build(group, work)["solids"]
                bad = sum(not s["ok"] for s in made)
                if bad:
                    raise CadError("not_sound", f"{bad} de {len(made)}")
                for n, s in enumerate(made, 1):
                    r = IM.look(engine, s["path"], cancel=cancel)
                    if len(r["bodies"]) != 1 or not r["bodies"][0]["valid"]:
                        raise CadError("not_sound", "al pasarla al motor")
                    b = r["bodies"][0]
                    name = stem + (f" · configuración {k}" if len(groups) > 1 else "") + (f" · cuerpo {n}" if len(made) > 1 else "")
                    bodies.append({**b, "name": name, "file": os.path.join(r["dir"], b["file"])})      # ruta entera: cada uno en su carpeta
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return {**r, "bodies": bodies, "path": path, "format": p.name, "source_sha": sha, "unit": "mm"}


def _program(path: str) -> R.Program:
    ps = [p for p in R.of(path) if p.id not in OWN]
    if not ps:
        raise CadError("bad_source", os.path.basename(path))
    ready = [p for p in ps if R.state(p.id, R.READ) == R.ON]
    if not ready and len(ps) > 1:
        raise CadError("no_reader", " o ".join(p.name for p in ps))
    p = R.require((ready or ps)[0].id, R.READ)
    if R.extension(path) in p.assemblies:
        raise CadError("assembly", os.path.basename(path))
    return p


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
