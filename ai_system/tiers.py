"""Niveles de la IA para quien no sabe de modelos: «Económico», «Equilibrado» y «El mejor» (sin Qt).

La persona elige un nivel; el modelo y su precio salen en pequeño. De partida, Económico (decisión de David: empezar
barato para ver cómo funciona y medir lo que cuesta). El nivel se guarda en Ajustes (`ai/tier`) y cada encargo puede
llevar otro (el comparador repite el mismo encargo con otro nivel).

`LONG` de cada conector = el salto de precio por encima de N tokens de entrada (Haiku 5.5: a partir de 100 000, ×5):
el bucle procura que cada llamada quede por debajo (`errand.Runner._shrink`) y avisa si no puede.
"""
from __future__ import annotations

CHEAP, BALANCED, BEST = "cheap", "balanced", "best"
ORDER = (CHEAP, BALANCED, BEST)
NAMES = {CHEAP: "Económico", BALANCED: "Equilibrado", BEST: "El mejor"}
DEFAULT = CHEAP
TIER_KEY = "ai/tier"
# proveedor → nivel → modelo (leídos en su documentación oficial el 22/12/2026; ver los conectores)
MODELS = {
    "anthropic": {CHEAP: "claude-haiku-5-5", BALANCED: "claude-sonnet-5-6", BEST: "claude-opus-5-6"},
    "openai": {CHEAP: "gpt-6-luna", BALANCED: "gpt-6.2-sol", BEST: "gpt-6.3-astra"},
    "local": {CHEAP: "qwen3.5-9b", BALANCED: "qwen3.5-9b", BEST: "qwen3.5-9b"},   # en tu equipo, coste 0
    "deepseek": {CHEAP: "deepseek-flash", BALANCED: "deepseek-v4-pro", BEST: "deepseek-v4-pro"},   # solo pruebas
}
NOTES = {"claude-opus-5-6": "Anthropic pide guardar los datos 30 días para usarlo.",
         "claude-haiku-5-5": "Por encima de 100 000 tokens de entrada por llamada cuesta 5 veces más: se procura no "
                             "llegar.",
         "deepseek-flash": "Solo pruebas: los datos se guardan en China. Precio de punta.",
         "deepseek-v4-pro": "Solo pruebas: los datos se guardan en China. No ve imágenes. Precio de punta.",
         "gpt-6.3-astra": "Por encima de 272 000 tokens de entrada por llamada cuesta el doble."}


def clean(tier) -> str:
    return tier if tier in ORDER else DEFAULT


def get(settings) -> str:
    try:
        return clean(str(settings.value(TIER_KEY, DEFAULT)))
    except Exception:  # noqa: BLE001
        return DEFAULT


def model_for(provider_id: str, tier: str, provider=None) -> str:
    """El modelo de ese nivel. Un proveedor sin niveles (uno local) da su modelo por defecto."""
    m = MODELS.get(provider_id, {}).get(clean(tier))
    if m:
        return m
    return getattr(provider, "default_model", "") if provider is not None else ""


def tier_of(provider_id: str, model: str) -> str:
    for t, m in MODELS.get(provider_id, {}).items():
        if m == model:
            return t
    return ""


def label(provider_id: str, tier: str, prices: dict | None = None) -> tuple[str, str]:
    """(«Económico», «claude-haiku-5-5 · 0,1 / 0,5 US$ por millón») para enseñarlo."""
    m = model_for(provider_id, tier)
    p = (prices or {}).get(m)
    small = m + (f" · {p.input:g} / {p.output:g} US$ por millón de tokens".replace(".", ",") if p else "")
    return NAMES[clean(tier)], small
