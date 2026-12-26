"""Lo que la ventana del directo necesita y no es de una foto (sin Qt): los eventos recientes, el nombre y el estilo de cada
uno, y los ajustes guardados de Events convertidos en `engine.Settings`.

El nombre y el estilo van en `directo.json` del evento (`Store`, «meta»/«event»). La lista de recientes, en
`%APPDATA%\\PhootFlow\\directo\\recientes.json`: solo carpetas de este equipo; quitar una de la lista no toca sus fotos.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time

from textos import claro

from . import store as ST

MAX = 30


def _path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "directo", "recientes.json")


def recent(cfg_dir: str) -> list[dict]:
    """Los últimos eventos, el más reciente primero: {folder, name, preset, values, at}. Un archivo dañado = ninguno."""
    try:
        with open(_path(cfg_dir), encoding="utf-8") as f:
            d = json.load(f)
        return [e for e in d if isinstance(e, dict) and isinstance(e.get("folder"), str)][:MAX]
    except (OSError, ValueError, TypeError):
        return []


def _write(cfg_dir: str, rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(_path(cfg_dir)), exist_ok=True)
    ST.write_atomic(_path(cfg_dir), json.dumps(rows, ensure_ascii=False, indent=1).encode("utf-8"))


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def remember(cfg_dir: str, folder: str, info: dict) -> None:
    rows = [e for e in recent(cfg_dir) if not _same(e["folder"], folder)]
    _write(cfg_dir, ([dict(info, folder=os.path.abspath(folder), at=time.time())] + rows)[:MAX])


def saved(folder: str) -> dict:
    """{name, preset, values, propose} de un evento que ya empezó en esa carpeta (la han movido, o viene de otro PC); {} si no. Solo lee."""
    s = ST.Store(os.path.join(folder, "Editadas", ".phootflow"))
    for full, journals in ((".json", (".jsonl",)), (".ant.json", (".ant.jsonl", ".jsonl"))):
        s.data = s._read_full(s._p(full)) or {}
        if s.data:
            for j in journals:
                s._replay(s._p(j))
            info = s.get("meta", "event")
            return info if isinstance(info, dict) and isinstance(info.get("values"), dict) else {}
    return {}


def forget(cfg_dir: str, folder: str) -> None:
    _write(cfg_dir, [e for e in recent(cfg_dir) if not _same(e["folder"], folder)])


def default_name(folder: str) -> str:
    """El nombre de la carpeta; si es una genérica dentro de la del evento («Llegan», «RAW»), el de la de arriba."""
    folder = os.path.abspath(folder)
    base = os.path.basename(folder)
    if base.lower() in ("llegan", "raw", "fotos", "directo", "entrada", "dcim", "originales", "jpg"):
        base = os.path.basename(os.path.dirname(folder)) or base
    return base or folder


def check_folder(folder: str) -> dict:
    """{ok, why, free}: si la carpeta existe y se puede escribir de verdad (se prueba y no deja nada), y el sitio libre."""
    if not folder or not os.path.isdir(folder):
        return {"ok": False, "why": "Esa carpeta no está", "free": None}
    try:
        fd, p = tempfile.mkstemp(prefix=".phootflow-", dir=folder)
        os.close(fd)
        os.remove(p)
        return {"ok": True, "why": "", "free": shutil.disk_usage(folder).free}
    except OSError as e:
        return {"ok": False, "why": f"No se puede escribir ahí: {claro(e)}", "free": None}


def settings_from(values: dict, cfg_dir: str = ""):
    """`engine.Settings` con las claves de `session_presets` (lo mismo que hace `Main.settings` con los controles de Events)."""
    import engine as E
    import styles as SY
    v, st = dict(values or {}), E.Settings()
    name = v.get("style") or SY.AUTO
    known = SY.all_styles(cfg_dir) if cfg_dir else SY.PRESETS
    style = {} if name == SY.AUTO else dict(known.get(name, SY.BASE))
    if v.get("lut"):
        style = dict(style or SY.BASE, cube=v["lut"], cube_strength=float(v.get("lutk", 100)) / 100)
    st.style_name, st.style = name, style
    for key, attr in (("look", "look"), ("nr", "nr"), ("sens", "sensitivity"), ("bw_style", "bw_style"), ("bokeh", "bokeh"),
                      ("undereye", "undereye"), ("cam_prof", "camera_profile")):
        if isinstance(v.get(key), str) and (v[key] or key == "bokeh"):
            setattr(st, attr, v[key])
    for key, attr in (("straight", "straighten"), ("uniform", "uniform"), ("cam", "camera_look"), ("focus", "cull_focus"),
                      ("exp", "cull_exposure"), ("dup", "cull_dupes"), ("eyes", "cull_eyes"), ("bw", "bw"),
                      ("portrait", "portrait"), ("crop", "smart_crop"), ("enhance", "auto_enhance"), ("exif", "keep_exif"),
                      ("xmp", "write_xmp"), ("zip", "archive_originals"), ("orig", "export_original_ratio")):
        if key in v:
            setattr(st, attr, bool(v[key]))
    st.camera_match = st.feature_sharp = bool(v.get("cam_match"))
    if "evc" in v:
        st.ev_comp = float(v["evc"])
    if "quality" in v:
        st.quality = int(v["quality"])
    if v.get("sizes"):
        st.sizes = list(v["sizes"])
    if "ratios" in v:
        st.ratios = [r for r in v["ratios"] if r in E.RATIOS]
    st.ratios = st.ratios + [r for r in style.get("formats", []) if r in E.RATIOS and r not in st.ratios]
    return st                                                   # borrar o mover nunca: eso se confirma en Events


def base_values() -> dict:
    """Las claves de `session_presets` con los valores de partida de Events."""
    import session_setup as SS
    import styles as SY
    return dict(SS.propose(SS.AUTO), style=SY.AUTO)
