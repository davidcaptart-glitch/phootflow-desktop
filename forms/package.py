"""El archivo de FORMS que se guarda, se manda o se lleva a otro PC: un ZIP corriente con todo dentro (D-288; sin Qt ni OCCT).

    LEEME.txt            qué es cada cosa, para quien lo abra sin PhootFlow
    manifiesto.json      {"format": "phootflow-package", "version": 1, "kind", "name", "recipe": huella, "step": {…}}
    documento.json       la receta (`forms.doc`): es la que manda
    solido.step          el sólido exacto, en STEP AP242; en el manifiesto, la huella de la receta con la que se hizo
    miniatura.png
    piezas/<sha>.json    en un ensamblaje, la receta de cada pieza tal como se aceptó
    cuerpos/<sha>.brep   lo importado que usan las recetas

Las copias de trabajo de `%APPDATA%` siguen siendo la receta suelta (`forms.store`): se guardan solas cada poco y rehacer el STEP
cada vez costaría segundos. El ZIP se escribe al guardar en una carpeta. Al leer se trata como lo que es, un archivo de fuera: solo entran
los nombres de arriba, con tope de tamaño, y lo que lleva una huella en el nombre tiene que cumplirla. Nada se extrae por su ruta.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile

from . import kinds as K

FORMAT, VERSION = "phootflow-package", 1
DOC, MANIFEST, STEP, PNG, README = "documento.json", "manifiesto.json", "solido.step", "miniatura.png", "LEEME.txt"
EXTRA = re.compile(r"(piezas/[0-9a-f]{64}\.json|cuerpos/[0-9a-f]{64}\.brep)")
MAX_ITEMS, MAX_JSON, MAX_FILE, MAX_ALL = 5000, 64 << 20, 1 << 30, 2 << 30
NOT_RECIPE = ("modified", "created", "autosaved", "version_label", "id")


def is_package(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def recipe_sig(doc: dict) -> str:
    """La huella de lo que da forma al sólido: sin fechas."""
    d = {k: v for k, v in doc.items() if k not in NOT_RECIPE}
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def needs(doc: dict, folder: str) -> list[str]:
    """Los archivos de al lado que usa el documento, por su nombre dentro del ZIP. `ValueError` si falta alguno o está dañado."""
    out, todo = {}, [f for p in doc["parts"] for f in p.get("features") or ()]
    for p in doc["parts"]:
        sig = (p.get("link") or {}).get("sig")
        if sig:
            name = f"piezas/{sig}.json"
            out[name] = 1
            try:
                with open(os.path.join(folder, *name.split("/")), encoding="utf-8") as f:
                    todo += json.load(f)["part"]["features"]
            except (OSError, ValueError, KeyError, TypeError):
                raise ValueError(f"Lo guardado de «{p.get('name')}» falta o está dañado: actualízala desde su original.") from None
    from . import importer as IM
    for f in todo:
        if f.get("type") in ("import", "stick"):
            out.update(dict.fromkeys(IM.files(f), 1))
    for name in out:
        path = os.path.join(folder, *name.split("/"))
        if not EXTRA.fullmatch(name) or not os.path.isfile(path):
            raise ValueError("Falta un cuerpo importado que usa la pieza.")
    return sorted(out)


def _good(name: str, raw: bytes) -> bool:
    """Lo que lleva su huella en el nombre, ¿la cumple? Una pieza aceptada se firma como `forms.assembly`."""
    want = os.path.basename(name)[:64]
    if name.endswith(".brep"):
        return hashlib.sha256(raw).hexdigest() == want
    try:
        got = json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        return False
    return hashlib.sha256(got).hexdigest() == want


def _readme(doc: dict, step: bool, notes: list[str]) -> str:
    k = K.KINDS[K.of(doc)]
    return "\r\n".join([
        f"{doc['name']} · {k.name} de PhootFlow FORMS", "",
        "Este archivo es un ZIP: cámbiale la extensión a .zip y se abre con cualquier programa.", "",
        "solido.step      la geometría exacta, en STEP (AP242). La abre casi cualquier programa de CAD." if step else
        "                 (sin solido.step: al guardar no se pudo hacer)",
        "documento.json   cómo está hecha, paso a paso, en milímetros. Solo la entiende PhootFlow.",
        "piezas, cuerpos  lo que usa documento.json.", "miniatura.png    cómo se ve.", "",
        "Los pasos (redondeos, agujeros, parámetros…) no viajan a otros programas: allí llega el resultado.", *notes, ""])


def write(path: str, doc: dict, folder: str, step: bytes | None = None, png: bytes | None = None, notes: list[str] | None = None) -> dict:
    """Escribe el ZIP, lo vuelve a leer y solo entonces sustituye al que hubiera. Devuelve el manifiesto. `step` = de esta misma receta."""
    names = needs(doc, folder)
    doc = {k: v for k, v in doc.items() if k not in ("autosaved", "version_label")}
    man = {"format": FORMAT, "version": VERSION, "kind": K.of(doc), "name": doc["name"], "id": doc["id"], "units": "mm",
           "recipe": recipe_sig(doc), "step": {"recipe": recipe_sig(doc), "sha256": hashlib.sha256(step).hexdigest()} if step else None,
           "notes": notes or []}
    part = path + ".part"
    try:
        with open(part, "wb") as f:
            with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                z.writestr(README, "\ufeff" + _readme(doc, bool(step), notes or []))
                z.writestr(MANIFEST, json.dumps(man, ensure_ascii=False, indent=1))
                z.writestr(DOC, json.dumps(doc, ensure_ascii=False, indent=1))
                if step:
                    z.writestr(STEP, step)
                if png:
                    z.writestr(PNG, png, zipfile.ZIP_STORED)
                for n in names:
                    z.write(os.path.join(folder, *n.split("/")), n)
            f.flush()
            os.fsync(f.fileno())
        back = read(part)
        if back["doc"] != json.loads(json.dumps(doc)) or sorted(back["files"]) != names or bool(back["step"]) != bool(step):
            raise ValueError("Lo escrito no es igual que lo que hay: no se ha guardado.")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return man


def _take(z: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Un archivo del ZIP sin fiarse del tamaño que dice."""
    if info.file_size > limit:
        raise ValueError("El archivo es demasiado grande.")
    with z.open(info) as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("El archivo es demasiado grande.")
    return raw


def read(path: str, only: tuple = ()) -> dict:
    """{doc, manifest, files: {nombre: bytes}, step, png, stale}. `stale` = el STEP es de otra receta. `only` = leer solo eso de
    («step», «png», «files»); sin él, todo. `ValueError` si está dañado o no es de FORMS."""
    want = only or ("step", "png", "files")
    try:
        with zipfile.ZipFile(path) as z:
            items = z.infolist()
            if len(items) > MAX_ITEMS or sum(i.file_size for i in items) > MAX_ALL:
                raise ValueError("El archivo es demasiado grande.")
            by: dict[str, zipfile.ZipInfo] = {}
            for i in items:
                if i.filename in by:
                    raise ValueError("El archivo está dañado: tiene algo repetido.")
                by[i.filename] = i
            if DOC not in by or MANIFEST not in by:
                raise ValueError("No es un archivo de FORMS.")
            man, doc = (json.loads(_take(z, by[n], MAX_JSON).decode("utf-8")) for n in (MANIFEST, DOC))
            if not isinstance(man, dict) or man.get("format") != FORMAT or not isinstance(doc, dict):
                raise ValueError("No es un archivo de FORMS.")
            if not isinstance(man.get("version"), int) or man["version"] > VERSION:
                from . import doc as D
                raise D.Newer("Este archivo es de una versión más nueva de PhootFlow.")
            out = {"doc": doc, "manifest": man, "files": {}, "step": None, "png": None, "stale": False}
            if "files" in want:
                for n, i in by.items():
                    if EXTRA.fullmatch(n):
                        raw = _take(z, i, MAX_FILE)
                        if not _good(n, raw):
                            raise ValueError("El archivo está dañado: una de sus piezas no es la que dice.")
                        out["files"][n] = raw
            if "png" in want and PNG in by:
                raw = _take(z, by[PNG], 16 << 20)
                out["png"] = raw if raw[:8] == b"\x89PNG\r\n\x1a\n" else None
            st = man.get("step")
            if STEP in by and isinstance(st, dict):
                out["stale"] = st.get("recipe") != recipe_sig(doc)
                if "step" in want:
                    raw = _take(z, by[STEP], MAX_FILE)
                    out["step"] = raw if hashlib.sha256(raw).hexdigest() == st.get("sha256") else None
            return out
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, UnicodeDecodeError, RecursionError) as e:
        raise ValueError("El archivo está dañado o a medias.") from e
    except json.JSONDecodeError:
        raise ValueError("El archivo está dañado o a medias.") from None


def load_json(path: str) -> dict:
    """El documento de un archivo de FORMS sin comprobar su forma: ZIP o receta suelta."""
    if is_package(path):
        return read(path, ("doc",))["doc"]
    if os.path.getsize(path) > MAX_JSON:
        raise ValueError("El archivo es demasiado grande.")
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def put(files: dict[str, bytes], folder: str) -> None:
    """Deja los archivos de al lado en la carpeta del documento. Lo que ya está y está bien no se toca."""
    for n, raw in files.items():
        to = os.path.join(folder, *n.split("/"))
        if os.path.isfile(to):
            with open(to, "rb") as f:
                if f.read() == raw:
                    continue
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with open(to + ".part", "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(to + ".part", to)
