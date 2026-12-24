"""Estilos de tatuaje de TATTOO STUDIO: perfiles de trabajo, no filtros (sin Qt).

Un estilo **configura** herramientas y procesos, nunca toca píxeles: grosor de trazo en mm y su margen, remate,
modo de color (B/N, grises, color) y paleta, el perfil de vectorizado de AI Core por defecto y los parámetros de
partida del Stencil Maker (fase 4). Los 14 predefinidos son **valores de partida editables**, no reglas del
oficio: guardarlos crea un estilo propio con el mismo id que sustituye al predefinido (como los ajustes guardados
de Events); borrar ese propio devuelve el predefinido.

Estilos propios en %APPDATA%\\PhootFlow\\tattoo\\estilos\\<id>.json.
"""
from __future__ import annotations

import copy
import json
import os
import trash
import re
import unicodedata

COLOR_MODES = {"bw": "Blanco y negro", "gray": "Escala de grises", "color": "Color"}
CAPS = {"round": "Redondo", "butt": "Plano", "square": "Cuadrado"}
STENCIL_MODES = {"line_art": "Line Art", "outline": "Outline", "fine_line": "Fine Line",
                 "detailed": "Detailed Stencil", "blackwork": "Blackwork Stencil",
                 "simplified": "Simplified Stencil", "custom": "Custom"}
GRAYS = {"remove": "Quitar los grises", "threshold": "Pasar a negro por umbral", "dots": "Convertir en puntos"}

_BW = ["#000000"]
_GRAY = ["#000000", "#4D4D4D", "#8C8C8C"]


def _s(id_, name, stroke, lo, hi, mode, palette, profile, stencil, min_line, min_detail, gray, notes, cap="round"):
    return {"id": id_, "name": name,
            "tools": {"stroke_mm": stroke, "stroke_range_mm": [lo, hi], "cap": cap, "color_mode": mode,
                      "palette": list(palette)},
            "vectorize_profile": profile, "stencil_mode": stencil,
            "stencil": {"min_line_mm": min_line, "min_detail_mm": min_detail, "gray": gray},
            "references": [], "notes": notes}


BUILTIN = [
    _s("fine_line", "Fine Line", 0.3, 0.2, 0.5, "bw", _BW, "line_art", "fine_line", 0.3, 1.0, "remove",
       "Líneas finas y uniformes. Ojo con los detalles de menos de 1 mm a tamaño final."),
    _s("blackwork", "Blackwork", 1.2, 0.6, 3.0, "bw", _BW, "silhouette", "blackwork", 0.5, 2.0, "threshold",
       "Masas de negro sólido y contraste fuerte; el stencil marca contornos de las masas."),
    _s("traditional", "Traditional", 1.0, 0.8, 1.6, "color",
       ["#000000", "#C8102E", "#F2A900", "#1E7B3A", "#1F4E9C"], "flat", "outline", 0.6, 1.5, "remove",
       "Contorno grueso y paleta corta y plana."),
    _s("neo_traditional", "Neo Traditional", 0.9, 0.5, 1.5, "color",
       ["#000000", "#7A1F3D", "#D98E04", "#2E6F5E", "#5B3A8C", "#E8C8A0"], "flat", "outline", 0.5, 1.2,
       "threshold", "Contorno variable y más tonos que el tradicional."),
    _s("realism", "Realism", 0.3, 0.2, 0.8, "gray", _GRAY, "high_detail", "detailed", 0.3, 0.8, "threshold",
       "Mucho tono y poca línea: el stencil guía las zonas, no las dibuja todas."),
    _s("geometric", "Geometric", 0.5, 0.3, 1.0, "bw", _BW, "logo_icon", "line_art", 0.4, 1.0, "remove",
       "Formas exactas: mejor construido en Vector con guías y simetría.", cap="butt"),
    _s("ornamental", "Ornamental", 0.5, 0.3, 1.2, "bw", _BW, "line_art", "detailed", 0.4, 1.0, "dots",
       "Patrones repetidos y simétricos; los sombreados de puntos van aparte."),
    _s("japanese", "Japanese", 1.0, 0.6, 2.0, "color",
       ["#000000", "#B22222", "#1B4F8A", "#E3A21A", "#2F6B3B", "#F2E6D0"], "cartoon", "outline", 0.6, 1.5,
       "remove", "Contorno firme y fondos (viento, agua, nubes) como masas."),
    _s("tribal", "Tribal", 1.5, 0.8, 4.0, "bw", _BW, "silhouette", "blackwork", 0.8, 2.5, "threshold",
       "Formas negras cerradas; el stencil es su contorno."),
    _s("dotwork", "Dotwork", 0.4, 0.2, 0.8, "bw", _BW, "high_detail", "detailed", 0.3, 0.6, "dots",
       "Sombras hechas con puntos; el stencil marca los límites de cada zona."),
    _s("watercolor", "Watercolor", 0.3, 0.2, 0.6, "color",
       ["#000000", "#3FA7D6", "#F26DB4", "#F9C80E", "#7BC67E", "#8E6CEF"], "flat", "simplified", 0.3, 1.5,
       "remove", "Manchas de color sin contorno: el stencil solo lleva lo que se dibuja con línea."),
    _s("chicano", "Chicano", 0.4, 0.2, 1.0, "gray", _GRAY, "high_detail", "detailed", 0.3, 0.8, "threshold",
       "Gris y negro con transiciones suaves y lettering."),
    _s("lettering", "Lettering", 0.6, 0.3, 1.5, "bw", _BW, "logo_icon", "outline", 0.4, 1.0, "remove",
       "Texto pasado a contornos; espacio entre letras suficiente para que no se cierre con los años."),
    _s("minimalist", "Minimalist", 0.35, 0.2, 0.6, "bw", _BW, "simplified", "simplified", 0.3, 1.5, "remove",
       "Pocas líneas y mucho aire."),
]
BUILTIN_IDS = [s["id"] for s in BUILTIN]
DEFAULT = "fine_line"


def _profiles() -> set[str]:
    from ai_core.vectorize import profiles as VP
    return set(VP.PROFILES)


def _num(v, default, lo, hi) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else round(min(hi, max(lo, v)), 3)


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40] or "estilo"


def _hex(c) -> str | None:
    return c.upper() if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else None


def normalize(st: dict, base: dict | None = None) -> dict:
    """Completa con `base` (o Fine Line) y lleva cada valor a su rango. No lanza por valores raros."""
    if not isinstance(st, dict):
        raise ValueError("No es un estilo.")
    b = copy.deepcopy(base or BUILTIN[0])
    t_in = st.get("tools") if isinstance(st.get("tools"), dict) else {}
    s_in = st.get("stencil") if isinstance(st.get("stencil"), dict) else {}
    tb, sb = b["tools"], b["stencil"]
    lo = _num((t_in.get("stroke_range_mm") or [None, None])[0], tb["stroke_range_mm"][0], 0.05, 20)
    hi = _num((t_in.get("stroke_range_mm") or [None, None])[-1], tb["stroke_range_mm"][1], 0.05, 20)
    lo, hi = min(lo, hi), max(lo, hi)
    mode = t_in.get("color_mode") if t_in.get("color_mode") in COLOR_MODES else tb["color_mode"]
    pal = [h for h in (_hex(c) for c in t_in.get("palette") or []) if h] or list(tb["palette"])
    if mode == "bw":
        pal = ["#000000"]
    name = str(st.get("name") or b["name"]).strip()[:60] or b["name"]
    out = {
        "id": slug(str(st.get("id") or name)),
        "name": name,
        "tools": {"stroke_mm": _num(t_in.get("stroke_mm"), tb["stroke_mm"], lo, hi),
                  "stroke_range_mm": [lo, hi],
                  "cap": t_in.get("cap") if t_in.get("cap") in CAPS else tb["cap"],
                  "color_mode": mode, "palette": pal[:16]},
        "vectorize_profile": st.get("vectorize_profile") if st.get("vectorize_profile") in _profiles()
        else b["vectorize_profile"],
        "stencil_mode": st.get("stencil_mode") if st.get("stencil_mode") in STENCIL_MODES else b["stencil_mode"],
        "stencil": {"min_line_mm": _num(s_in.get("min_line_mm"), sb["min_line_mm"], 0.05, 10),
                    "min_detail_mm": _num(s_in.get("min_detail_mm"), sb["min_detail_mm"], 0.1, 50),
                    "gray": s_in.get("gray") if s_in.get("gray") in GRAYS else sb["gray"]},
        "references": [r for r in st.get("references") or [] if isinstance(r, str)][:200],
        "notes": str(st.get("notes") if st.get("notes") is not None else b["notes"])[:2000],
    }
    return out


def styles_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "tattoo", "estilos")
    os.makedirs(d, exist_ok=True)
    return d


def _user(cfg_dir: str) -> dict:
    out = {}
    d = styles_dir(cfg_dir)
    for n in sorted(os.listdir(d)):
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, n), encoding="utf-8") as f:
                st = json.load(f)
            base = next((b for b in BUILTIN if b["id"] == slug(str(st.get("id", "")))), None)
            st = normalize(st, base)
        except (OSError, ValueError, AttributeError):
            continue
        out[st["id"]] = st
    return out


def all_styles(cfg_dir: str) -> list[dict]:
    """Predefinidos (o su versión propia) en su orden y, después, los propios por nombre.
    Cada uno lleva `builtin` (es un predefinido) y `custom` (hay una versión propia guardada)."""
    user = _user(cfg_dir)
    out = []
    for b in BUILTIN:
        st = user.pop(b["id"], None)
        out.append(dict(st or copy.deepcopy(b), builtin=True, custom=st is not None))
    for st in sorted(user.values(), key=lambda s: s["name"].lower()):
        out.append(dict(st, builtin=False, custom=True))
    return out


def get(cfg_dir: str, sid: str) -> dict:
    for st in all_styles(cfg_dir):
        if st["id"] == sid:
            return st
    return dict(copy.deepcopy(BUILTIN[0]), builtin=True, custom=False)


def save_style(cfg_dir: str, st: dict) -> dict:
    """Guarda como estilo propio. Con el id de un predefinido, lo sustituye."""
    base = next((b for b in BUILTIN if b["id"] == slug(str(st.get("id") or st.get("name") or ""))), None)
    clean = normalize({k: v for k, v in st.items() if k not in ("builtin", "custom")}, base)
    path = os.path.join(styles_dir(cfg_dir), clean["id"] + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return clean


def unique_id(cfg_dir: str, name: str) -> str:
    taken = {s["id"] for s in all_styles(cfg_dir)}
    base = sid = slug(name)
    n = 2
    while sid in taken:
        sid, n = f"{base}_{n}", n + 1
    return sid


def duplicate(cfg_dir: str, sid: str, name: str | None = None) -> dict:
    src = get(cfg_dir, sid)
    name = name or src["name"] + " (copia)"
    return save_style(cfg_dir, dict(src, id=unique_id(cfg_dir, name), name=name))


def delete_style(cfg_dir: str, sid: str) -> bool:
    """Borra un estilo propio. Si sustituía a un predefinido, vuelve el predefinido."""
    p = os.path.join(styles_dir(cfg_dir), slug(sid) + ".json")
    if not os.path.exists(p):
        return False
    trash.remove(p)
    return True
