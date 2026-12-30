"""Conversor CAD (D-519, D-521; sin Qt): entra el archivo de otro programa, Parasolid, STEP o IGES y sale STEP, IGES o STL, en milímetros.

    convert("soporte.sldprt", "soporte.step", "step") → informe {source, path, format, unit, solids, volume, area, box, lost, …}
    convert(…, "stl", quality="fine")      STL son triángulos: la precisión se elige entre `QUALITY`
    convert_many([…], carpeta, "iges") → {done: [informe…], failed: [{source, code, why}…]}

Escribe con lo que ya tiene FORMS, en su proceso. Lo escrito se vuelve a leer y se compara sólido a sólido con lo
leído; si no cuadra no se entrega nada. El original solo se lee y nunca se pisa un archivo.
"""
from __future__ import annotations

import os
import shutil

import temporales
from forms import doc as D
from forms import engine as FE
from forms import importer as IM
from forms import out
from forms.export import ExportError

from . import registry as R
from . import solid, xt_write
from .errors import CadError, cancelling

FORMATS = {"step": (".step", ".stp"), "iges": (".igs", ".iges"), "stl": (".stl",), "parasolid": (".x_t",)}
QUALITY = {"draft": (0.1, 20.0), "normal": (0.02, 8.0), "fine": (0.005, 4.0)}      # lo que un triángulo se separa de la curva: mm y grados
LOST = ("operaciones con las que se hizo", "cotas, tolerancias y notas", "colores y materiales", "nombres y propiedades")
SLOW = 600.0                                     # s: medir punto a punto un engranaje de 4500 aristas lleva 250
REL, SIZE = 1e-5, 0.01                           # diferencia admitida: volumen y área (proporción) y medidas (mm)


def convert(source: str, target: str, format: str = "step", config: int | None = None, engine=None, progress=None, cancel=None,
            quality: str = "normal", version: str = "") -> dict:
    """`version` = la de salida, en los formatos que van por versiones; sin decirla, la más antigua de las probadas."""
    with cancelling(cancel):
        return _convert(source, target, format, config, engine, progress, cancel, quality, version)


def _convert(source, target, format, config, engine, progress, cancel, quality, version) -> dict:
    """`config` (desde 1) elige la configuración si el archivo trae varias formas distintas; sin decirla, se pregunta con un error."""
    version = _target(target, format, version)
    if quality not in QUALITY:
        raise CadError("bad_quality", str(quality))
    _free(target)
    groups = _read(source)
    if config is None and len(groups) > 1:
        raise CadError("configs", str(len(groups)))
    if config is not None and not 1 <= config <= len(groups):
        raise CadError("no_config", f"{config} de {len(groups)}")
    return _make(source, groups[(config or 1) - 1], target, format, engine, progress, cancel, quality, version) | {"config": config or 1, "configs": len(groups)}


def convert_many(sources: list[str], folder: str, format: str = "step", progress=None, cancel=None, quality: str = "normal",
                 version: str = "") -> dict:
    with cancelling(cancel):
        return _many(sources, folder, format, progress, cancel, quality, version)


def _many(sources, folder, format, progress, cancel, quality, version) -> dict:
    """Uno detrás de otro; que uno falle no para a los demás. Un archivo con varias configuraciones da uno por cada una."""
    done, failed = [], []
    version = _target("x" + FORMATS.get(format, (str(format),))[0], format, version)
    if quality not in QUALITY:
        raise CadError("bad_quality", str(quality))
    if not os.path.isdir(folder):
        raise CadError("no_folder", folder)
    engine = FE.Engine()
    try:
        for n, source in enumerate(sources):
            if cancel is not None and cancel.is_set():
                failed += [{"source": s, "code": "cancelled", "why": str(CadError("cancelled"))} for s in sources[n:]]
                break
            if progress:
                progress(n / len(sources), os.path.basename(source))
            try:
                groups = _read(source)
            except CadError as e:
                failed.append({"source": source, "code": e.code, "why": str(e)})
                continue                        # si es que se ha cancelado, la vuelta siguiente apunta los que quedan
            stem = os.path.splitext(os.path.basename(source))[0]
            for k, got in enumerate(groups, 1):
                name = stem if len(groups) == 1 else f"{stem} (configuración {k} de {len(groups)})"
                try:
                    done.append(_make(source, got, _unused(folder, name, FORMATS[format][0]), format, engine, None, cancel, quality, version) | {"config": k, "configs": len(groups)})
                except CadError as e:
                    failed.append({"source": source, "config": k, "code": e.code, "why": str(e)})
    finally:
        engine.close()
    return {"done": done, "failed": failed}


def _target(path: str, format: str, version: str = "") -> str:
    """Lo que se puede escribir, y en qué versión. Todo va a la puerta del registro, que hoy rechaza los formatos de otros programas."""
    named = [R.KNOWN[format]] if format in R.KNOWN else R.of("x." + str(format).lstrip("."))
    for p in named + R.of(path):
        R.require(p.id, R.WRITE)
    if format not in FORMATS:
        raise CadError("bad_format", str(format))
    if R.extension(path) not in FORMATS[format]:
        raise CadError("bad_format", f"{os.path.basename(path)} · {format.upper()}")
    return R.version(format, version)


def _free(path: str) -> None:
    if not os.path.isdir(os.path.dirname(os.path.abspath(path))):
        raise CadError("no_folder", os.path.dirname(path))
    if os.path.lexists(path):
        raise CadError("exists", os.path.basename(path))


def _unused(folder: str, name: str, ext: str) -> str:
    n, path = 1, os.path.join(folder, name + ext)
    while os.path.lexists(path):
        n += 1
        path = os.path.join(folder, f"{name}-{n}{ext}")
    return path


def _read(source: str) -> list[list[dict]]:
    """Lo que trae el archivo, por configuración: piezas neutras, o la ruta si es STEP o IGES y lo abre el propio motor."""
    programs = R.of(source)
    if not programs:
        raise CadError("bad_source", os.path.basename(source))
    if len(programs) > 1:                       # .prt y .asm son de dos programas: si ninguno se lee, se dicen los dos
        ready = [p for p in programs if R.state(p.id, R.READ) == R.ON]
        if not ready:
            raise CadError("no_reader", " o ".join(p.name for p in programs))
        programs = ready
    p = R.require(programs[0].id, R.READ)
    if R.extension(source) in p.assemblies:
        raise CadError("assembly", os.path.basename(source))
    try:
        if p.id == "parasolid":
            return [solid.read_parasolid(source)]
        if p.id in R.NEUTRAL:
            open(source, "rb").close()
            return [source]
        return solid.read_configs(source)
    except OSError as e:
        raise CadError("no_file", e.strerror or "") from None


def _make(*a) -> dict:
    """Como `_once`; si el motor se cae a mitad, otra vez con uno recién arrancado: tras un archivo enorme va cargado de memoria."""
    try:
        return _once(*a)
    except CadError as e:
        if getattr(e.__cause__, "code", "") != "crashed":
            raise
    return _once(*a)


def _once(source: str, neutral: list[dict] | str, target: str, format: str, engine, progress, cancel, quality: str, version: str = "") -> dict:
    work = temporales.carpeta("pf_cad_")
    own = engine or FE.Engine()
    try:
        r = _open(neutral, work) if isinstance(neutral, str) else solid.build(neutral, work)
        bad = [i for i, s in enumerate(r["solids"], 1) if not s["ok"]]
        if bad:
            raise CadError("not_sound", f"{len(bad)} de {len(r['solids'])}")
        name = os.path.splitext(os.path.basename(source))[0]
        doc = D.new_form(name)
        for s in r["solids"]:
            got = IM.look(own, s["path"], cancel=cancel)
            if len(got["bodies"]) != 1 or not got["bodies"][0]["valid"]:
                raise CadError("not_sound", "al pasarla al motor")
            IM.bring(D.first(doc), got, 0, work, op="new")
        made = os.path.join(work, "salida" + R.extension(target))
        fine, angle = QUALITY[quality]
        tree = out.tree(doc, work)
        lost, extra = list(LOST), {}
        if format == "stl":                     # `out` ya lo ha vuelto a leer: cerrado, con sus medidas y su volumen
            said = out.save(own, tree, made, fine, angle, progress=progress, cancel=cancel)
            back = r["solids"]
            real = sum(s["volume"] for s in back)
            off = {"volume": abs(said["back"] / real - 1), "area": None, "size": fine}
            extra = {"quality": quality, "deviation": fine, "angle": angle, "tris": said["tris"]}
            lost += ["las curvas exactas: son triángulos", "la unidad: STL no dice que está en milímetros"]
        elif format == "parasolid":             # el nuestro: se vuelve a leer con nuestro lector y se mide punto a punto en los dos sentidos
            ours = [s["path"] for s in r["solids"]]
            with open(made, "wb") as f:
                f.write(xt_write.write(solid.run({"neutral": ours}, work)["parts"], version))
            again = os.path.join(work, "vuelta")
            os.mkdir(again)
            back = solid.build(solid.read_parasolid(made), again)["solids"]
            off = compare(r["solids"], back)
            off["apart"] = max(solid.run({"apart": [ours, [s["path"] for s in back]]}, work, SLOW)["apart"])
            if off["apart"] > SIZE:
                raise CadError("not_same", f"se separa {off['apart']:.2g} mm")
        else:                                   # el escritor de FORMS, pero comprobado aquí: `out` compara el volumen que da OCCT, que
            #                                     en un engranaje falla y rechaza una copia buena
            w = own.call("write", {"format": format, "name": tree["name"], "parts": tree["parts"], "copies": None}, IM.SECONDS, progress, cancel)
            if w["failed"]:
                raise CadError("not_same", "el motor no ha podido escribir una parte")
            shutil.copyfile(os.path.join(w["dir"], w["file"]), made)
            back = solid.run({"path": made}, work)["solids"]
            off = compare(r["solids"], back)
        _deliver(made, target, format)
        return {"source": source, "path": os.path.abspath(target), "format": format, "version": version, "unit": "mm", "solids": len(back),
                "volume": sum(s["volume"] for s in r["solids"]), "area": sum(s["area"] for s in r["solids"]),
                "box": _box(r["solids"]), "difference": off, "approx": max(s.get("approx", 0.0) for s in r["solids"]), "lost": lost, **extra,
                "bytes": os.path.getsize(target)}
    except FE.EngineError as e:
        raise CadError("cancelled" if e.code == "cancelled" else "engine", str(e)) from e
    except ExportError as e:
        raise CadError("not_same", str(e)) from e
    finally:
        if engine is None:
            own.close()
        shutil.rmtree(work, ignore_errors=True)


def _open(path: str, work: str) -> dict:
    """Los sólidos de un STEP o un IGES."""
    r = solid.run({"path": path, "save": True}, work)
    if not r["solids"]:
        raise CadError("no_solid")
    for i, s in enumerate(r["solids"]):
        if s["ok"]:                             # `run` reutiliza la carpeta: con otro nombre no se pisa
            s["path"] = os.path.join(work, f"entrada-{i}.brep")
            os.replace(os.path.join(work, f"{i}.brep"), s["path"])
    return r


def _box(solids: list[dict]) -> list[float]:
    return [(min if k < 3 else max)(s["box"][k] for s in solids) for k in range(6)]


def compare(want: list[dict], got: list[dict]) -> dict:
    """Lo escrito contra lo leído, sólido a sólido. Devuelve la mayor diferencia; si pasa de lo admitido, `CadError`."""
    if len(want) != len(got):
        raise CadError("not_same", f"salen {len(got)} sólidos y eran {len(want)}")
    left, worst = list(got), {"volume": 0.0, "area": 0.0, "size": 0.0}
    for w in want:
        def far(g, w=w):
            return max(abs(a - b) for a, b in zip(w["box"], g["box"]))
        g = min(left, key=far)
        left.remove(g)
        now = {"volume": abs(abs(g["volume"]) / w["volume"] - 1), "area": abs(g["area"] / w["area"] - 1), "size": far(g)}
        if not g["valid"] or g["open"] or now["volume"] > REL or now["area"] > REL or now["size"] > SIZE:
            raise CadError("not_same", f"volumen {now['volume']:.2g}, área {now['area']:.2g}, medidas {now['size']:.2g} mm"
                           + ("" if g["valid"] and not g["open"] else ", y no se lee como un sólido cerrado"))
        worst = {k: max(worst[k], now[k]) for k in worst}
    return worst


def _deliver(made: str, target: str, format: str) -> None:
    """El último paso, y el único que escribe en la carpeta del usuario: vuelve a pasar por la puerta y nunca pisa."""
    _target(target, format)
    try:
        f = open(target, "xb")
    except FileExistsError:
        raise CadError("exists", os.path.basename(target)) from None
    except OSError as e:
        raise CadError("cannot_write", e.strerror or "") from None
    try:
        with f, open(made, "rb") as g:
            shutil.copyfileobj(g, f)
    except OSError as e:
        os.remove(target)
        raise CadError("cannot_write", e.strerror or "") from None
