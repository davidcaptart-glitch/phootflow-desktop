"""Looks nocturnos (sin Qt, NIGHTLIFE N3): 12 colores, 8 texturas (night_fx.TEXTURES) y 15 presets, todos como
ajustes de Studio por foto (decisión 3 de docs/nightlife_studio_arquitectura.md: no destructivos; Events los
exporta con las fotos retocadas en Studio).

Combinables por grupos (`GROUPS`: flash, color, grano, película, textura, tono). Un look solo trae los grupos que
usa, pero cada grupo que trae va **completo** (`group_values`: lo que no dice vuelve a su neutro): aplicar un color
después de otro no deja restos del primero, y aplicar un color no quita el flash ni el grano. Lo demás de la foto
(exposición, recorte, valoración, máscaras…) nunca se toca."""
from __future__ import annotations

import night_fx as NF

# ---------------------------------------------------------------------------------------------------- grupos

_COLOR_KEYS = ("temp", "tint", "vibrance", "saturation", "grade_sh_hue", "grade_sh_sat", "grade_mid_hue",
               "grade_mid_sat", "grade_hi_hue", "grade_hi_sat", "grade_blend", "grade_balance", "lut", "lut_strength",
               "bw", "bw_style") + tuple(f"hsl_{b}_{p}" for b in ("red", "orange", "yellow", "green", "aqua", "blue",
                                                                  "purple", "magenta") for p in ("h", "s", "l"))
GROUPS = {
    "flash": NF.FLASH_KEYS,
    "color": _COLOR_KEYS,
    "tone": ("contrast", "highlights", "shadows", "whites", "blacks", "curve_highlights", "curve_lights",
             "curve_darks", "curve_shadows", "clarity", "dehaze", "vignette"),
    "grain": ("grain", "grain_model", "grain_mask") + tuple(c[0] for c in NF.GRAIN_CTRLS),
    "film": ("halation", "halation_radius", "bloom", "bloom_radius", "glow_threshold", "chroma_ab", "film_age"),
    "texture": ("film_texture", "film_texture_amount"),
}
GROUP_NAMES = {"flash": "Flash", "color": "Color", "tone": "Tono", "grain": "Grano", "film": "Película y óptica",
               "texture": "Textura"}


def _neutral(key: str):
    import studio_engine as SE
    return SE.DEFAULTS.get(key, 0)


def group_values(group: str, **over) -> dict:
    """Todas las claves del grupo en su neutro, con `over` encima (claves de otro grupo: error)."""
    keys = GROUPS[group]
    bad = set(over) - set(keys)
    if bad:
        raise KeyError(f"{sorted(bad)} no son del grupo {group}")
    out = {k: _neutral(k) for k in keys}
    out.update(over)
    return out


def groups_of(look: dict) -> list[str]:
    return [g for g, keys in GROUPS.items() if any(k in look for k in keys)]


# ---------------------------------------------------------------------------------------------------- colores (12)

COLORS = {
    "Neón magenta": dict(temp=-8, tint=18, grade_sh_hue=300, grade_sh_sat=30, grade_hi_hue=325, grade_hi_sat=14,
                         hsl_purple_s=20, hsl_magenta_s=25, vibrance=10),
    "Cian de club": dict(temp=-25, tint=-4, grade_sh_hue=195, grade_sh_sat=35, grade_hi_hue=185, grade_hi_sat=10,
                         hsl_aqua_s=25, hsl_blue_s=10),
    "Cian y magenta": dict(tint=8, grade_sh_hue=195, grade_sh_sat=32, grade_hi_hue=320, grade_hi_sat=24,
                           vibrance=12),
    "Luz de sodio": dict(temp=45, tint=6, grade_sh_hue=30, grade_sh_sat=25, hsl_orange_s=20, saturation=-10),
    "Tungsteno cálido": dict(temp=30, grade_sh_hue=25, grade_sh_sat=10, grade_hi_hue=40, grade_hi_sat=20),
    "Verde fluorescente": dict(tint=-20, grade_sh_hue=120, grade_sh_sat=25, grade_hi_hue=90, grade_hi_sat=10,
                               saturation=-10),
    "Ultravioleta": dict(temp=-30, tint=25, grade_sh_hue=265, grade_sh_sat=35, grade_hi_hue=280, grade_hi_sat=20,
                         hsl_blue_s=25, hsl_purple_s=30),
    "Rojo de escenario": dict(temp=10, grade_sh_hue=355, grade_sh_sat=30, grade_hi_hue=10, grade_hi_sat=20,
                              hsl_red_s=25),
    "Azul hielo": dict(temp=-35, grade_hi_hue=205, grade_hi_sat=15, saturation=-15),
    "Teal & orange nocturno": dict(grade_sh_hue=190, grade_sh_sat=30, grade_hi_hue=30, grade_hi_sat=25,
                                   grade_balance=10, vibrance=10),
    "Flash blanco frío": dict(temp=-12, saturation=-8),
    "Sucio desaturado": dict(saturation=-35, grade_sh_hue=90, grade_sh_sat=8),
}


def color_look(name: str) -> dict:
    return group_values("color", **COLORS[name])


# ---------------------------------------------------------------------------------------------------- presets (15)

def _organic(amount, **kw):
    return group_values("grain", grain=amount, grain_model="organic", **kw)


def _compose(*parts: dict) -> dict:
    out: dict = {}
    for p in parts:
        out.update(p)
    return out


def _fl(mode, amount, **kw):
    return group_values("flash", flash_mode=mode, flash=amount, **kw)


def _film(**kw):
    return group_values("film", **kw)


def _tex(kind, amount=50):
    return group_values("texture", film_texture=kind, film_texture_amount=amount)


def _tone(**kw):
    return group_values("tone", **kw)


PRESETS = {
    "Flash directo de club": _compose(_fl("direct", 70), color_look("Flash blanco frío"),
                                      _tone(contrast=20, whites=10, blacks=-15, vignette=-15), _organic(30)),
    "Sobreflash de afterparty": _compose(_fl("overflash", 75, hl_recover=20), _tone(contrast=25, blacks=-20),
                                         _organic(40, grain_size=1.4), _film(halation=30)),
    "Compacta de los 2000": _compose(_fl("compact", 80), color_look("Flash blanco frío"), _tone(contrast=15),
                                     _organic(35, grain_color=30), _tex("dust", 40)),
    "Snapshot desechable": _compose(_fl("snapshot", 75), _tone(contrast=10, vignette=-20),
                                    _organic(50, grain_size=1.6, grain_color=35), _film(film_age=40),
                                    _tex("light_leak", 35)),
    "Neón y bloom": _compose(color_look("Neón magenta"), _tone(contrast=15, blacks=-10),
                             _film(bloom=50, halation=30), _organic(20)),
    "Cian y magenta": _compose(color_look("Cian y magenta"), _tone(contrast=18, blacks=-12),
                               _film(bloom=30), _organic(25)),
    "Concierto rojo": _compose(color_look("Rojo de escenario"), _tone(contrast=20, highlights=-15, blacks=-20),
                               _film(halation=40), _organic(30)),
    "Luz de sodio": _compose(color_look("Luz de sodio"), _tone(contrast=10, curve_shadows=12),
                             _organic(45, grain_size=1.3), _film(film_age=20)),
    "Rave ultravioleta": _compose(color_look("Ultravioleta"), _tone(contrast=20, blacks=-15),
                                  _film(bloom=40, chroma_ab=30), _organic(30)),
    "Festival teal & orange": _compose(color_look("Teal & orange nocturno"), _tone(contrast=15, highlights=-20),
                                       _film(halation=25), _organic(20)),
    "B/N de flash": _compose(_fl("direct", 60), group_values("color", bw=True, bw_style="Noir"),
                             _tone(contrast=25, blacks=-10), _organic(50, grain_size=1.3)),
    "Flyer fotocopia": _compose(group_values("color", bw=True, bw_style="Noir"), _tone(contrast=30),
                                _tex("photocopy", 80), group_values("grain")),
    "VHS de discoteca": _compose(color_look("Cian de club"), _tone(contrast=10, blacks=10),
                                 _film(chroma_ab=40, bloom=20), _tex("vhs", 60), _organic(20)),
    "Película caducada": _compose(_tone(contrast=5, curve_shadows=15), _film(film_age=60, halation=20),
                                  _organic(45, grain_color=40), _tex("light_leak", 40)),
    "Lateral con sombra dura": _compose(_fl("side", 70, flash_shadow=80, flash_angle=20),
                                        color_look("Sucio desaturado"), _tone(contrast=25, blacks=-20, vignette=-20),
                                        _organic(30)),
}


def preset(name: str) -> dict:
    """Copia del preset (los ajustes parciales que Studio mezcla con los de la foto)."""
    import copy
    return copy.deepcopy(PRESETS[name])


def apply(settings: dict, look: dict) -> dict:
    """Los ajustes de la foto con el look encima (lo que el look no trae se conserva)."""
    out = dict(settings)
    out.update(look)
    return out
