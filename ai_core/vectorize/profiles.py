"""Perfiles de vectorizado: modos funcionales del servicio, no del modelo.

Cada perfil dice qué proveedores lo admiten y con qué parámetros, y qué preprocesado y posprocesado aplica el
motor. Ninguno se atribuye a un modelo concreto: el proveedor clásico los hace todos con estrategias explícitas
(ver `classic.py`). Añadir un perfil es añadir una entrada aquí; los consumidores lo ven en `engine.profiles()`.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    description: str
    icon: str = "vector"
    # parámetros por proveedor: {"classic": {...}}; sin entrada = ese proveedor no lo admite
    params: dict = field(default_factory=dict)
    merge_de: float = 0.0       # posprocesado: fundir colores vecinos más parecidos que esto (ΔE en Lab)
    min_fidelity: float = 0.0   # por debajo se avisa «poco fiel»; 0 = el perfil se aparta del original a propósito
    min_ssim: float = 0.0       # lo mismo con la estructura (SSIM en gris, `render.ssim`); 0 = no se avisa
    simplify: float = 1.2       # tolerancia del optimizador en milésimas del lado largo (`optimize.py`); 0 = no

    def supports(self, provider: str) -> bool:
        return provider in self.params

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "description": self.description, "icon": self.icon,
                "providers": sorted(self.params)}


FAITHFUL = "faithful"
SIMPLIFIED = "simplified"
FLAT = "flat"
CARTOON = "cartoon"
LINE_ART = "line_art"
SILHOUETTE = "silhouette"
LOGO = "logo_icon"
HIGH_DETAIL = "high_detail"

PROFILES: dict[str, Profile] = {p.id: p for p in (
    Profile(FAITHFUL, "Fiel al original", "Lo más parecido posible: conserva detalle, formas y colores.",
            "image", {"classic": {"mode": "color", "colors": 12, "detail": 85, "max_side": 1400,
                                  "gradients": True}},
            min_fidelity=80, min_ssim=0.55, simplify=1.0),
    Profile(SIMPLIFIED, "Simplificado", "Menos nodos y formas más limpias, con los colores principales.",
            "polygon", {"classic": {"mode": "color", "colors": 6, "detail": 45, "max_side": 1000, "pre": "smooth"}},
            merge_de=8.0, min_fidelity=70, min_ssim=0.45, simplify=3.0),
    Profile(FLAT, "Ilustración plana", "Colores planos y formas bien definidas, aspecto gráfico.",
            "palette", {"classic": {"mode": "color", "colors": 7, "detail": 55, "max_side": 1200, "pre": "flat"}},
            merge_de=10.0, min_fidelity=65, min_ssim=0.45, simplify=2.0),
    Profile(CARTOON, "Dibujo animado", "Rellenos simplificados con contorno negro encima.",
            "pencil", {"classic": {"mode": "color", "colors": 6, "detail": 50, "max_side": 1200, "pre": "flat",
                                  "outline": True}},
            merge_de=10.0),
    Profile(LINE_ART, "Dibujo de líneas", "Solo trazos y contornos en tinta, sin rellenos.",
            "pen", {"classic": {"mode": "lines", "detail": 70, "max_side": 1600}}),
    Profile(SILHOUETTE, "Silueta", "La forma del sujeto en un solo color.",
            "mask", {"classic": {"mode": "silhouette", "detail": 60, "max_side": 1400}}),
    Profile(LOGO, "Logotipo o icono", "Pocas tintas, formas limpias y escalables, sin fondo.",
            "star", {"classic": {"mode": "color", "colors": 4, "detail": 70, "max_side": 1400, "drop_bg": True,
                                 "pre": "smooth"}},
            merge_de=12.0),
    Profile(HIGH_DETAIL, "Máximo detalle", "Todo el detalle posible; trazados más complejos y archivo mayor.",
            "zoom", {"classic": {"mode": "color", "colors": 16, "detail": 100, "max_side": 2000,
                                 "gradients": True}},
            min_fidelity=85, min_ssim=0.6, simplify=0.6),
)}

DEFAULT = FAITHFUL


def get(profile_id: str) -> Profile:
    try:
        return PROFILES[profile_id]
    except KeyError:
        raise ValueError(f"Perfil de vectorizado desconocido: {profile_id!r}") from None
