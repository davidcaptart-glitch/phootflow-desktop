"""Perfiles de protección (sin Qt): `assets/protection/perfiles.json` + los del usuario en
`%APPDATA%\\PhootFlow\\proteccion\\perfiles\\*.json`, que mandan por id. Un JSON dañado se ignora; las claves que no
se conocen se conservan."""
from __future__ import annotations

import glob
import json
import os

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "protection")
USER_SUB = os.path.join("proteccion", "perfiles")
MODES = ("none", "corner", "center", "tiled")
CORNERS = ("tl", "tr", "bl", "br")
DOWNLOADS = ("preview", "final", "original")
DEFAULT = "medium"


class ProfileError(ValueError):
    pass


def _num(v, lo, hi, default):
    try:
        return min(hi, max(lo, float(v)))
    except (TypeError, ValueError):
        return default


def clean_mark(m: dict) -> dict:
    m = dict(m or {})
    mode = m.get("mode") if m.get("mode") in MODES else "center"
    out = dict(m)
    out.update(mode=mode, text=str(m.get("text") or ""), logo=str(m.get("logo") or ""),
               opacity=_num(m.get("opacity"), 0.0, 1.0, 0.35), size=_num(m.get("size"), 0.005, 0.5, 0.05),
               angle=_num(m.get("angle"), -90, 90, -30 if mode == "tiled" else 0),
               gap=_num(m.get("gap"), 0.3, 5.0, 1.5), corner=m.get("corner") if m.get("corner") in CORNERS else "br",
               color=str(m.get("color") or "#FFFFFF"), shadow=bool(m.get("shadow", True)))
    return out


def clean_profile(p: dict) -> dict:
    if not isinstance(p, dict) or not str(p.get("id") or "").strip():
        raise ProfileError("Un perfil necesita un id.")
    out = dict(p)
    dl = p.get("download") if isinstance(p.get("download"), dict) else {}
    out.update(id=str(p["id"]).strip(), label=str(p.get("label") or p["id"]), level=int(_num(p.get("level"), 0, 9, 1)),
               max_px=int(_num(p.get("max_px"), 0, 20000, 2048)), quality=int(_num(p.get("quality"), 40, 100, 86)),
               marks=[clean_mark(m) for m in p.get("marks") or [] if isinstance(m, dict)],
               download={k: bool(dl.get(k, False)) for k in DOWNLOADS})
    if out["download"]["original"]:
        out["download"]["final"] = True
    return out


def profiles(cfg_dir: str | None = None) -> dict[str, dict]:
    with open(os.path.join(ASSETS, "perfiles.json"), encoding="utf-8") as f:
        out = {p["id"]: clean_profile(p) for p in json.load(f)["profiles"]}
    if cfg_dir:
        for path in sorted(glob.glob(os.path.join(cfg_dir, USER_SUB, "*.json"))):
            try:
                with open(path, encoding="utf-8") as f:
                    p = clean_profile(json.load(f))
            except (OSError, ValueError):
                continue
            out[p["id"]] = p
    return out


def get(pid: str, cfg_dir: str | None = None) -> dict:
    ps = profiles(cfg_dir)
    if pid not in ps:
        raise ProfileError(f"Perfil de protección desconocido: «{pid}».")
    return ps[pid]


def save(cfg_dir: str, profile: dict) -> dict:
    p = clean_profile(profile)
    folder = os.path.join(cfg_dir, USER_SUB)
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, p["id"] + ".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, p["id"] + ".json"))
    return p
