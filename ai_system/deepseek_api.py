"""DeepSeek por su formato compatible con Anthropic (D-258: tercer proveedor, **solo pruebas**, sin datos de clientes).

Leído el 22/12/2026 en la documentación oficial:
- https://api-docs.deepseek.com/quick_start/pricing — `deepseek-flash` (herramientas sí, imágenes sí) y
  `deepseek-v4-pro` (herramientas sí, imágenes no). US$ por millón: caché / sin caché / salida, en punta
  flash 0,006 / 0,30 / 1,20 y pro 0,044 / 1,32 / 3,96; en valle, la mitad. Punta: 01:00–04:00 y 06:00–10:00 UTC,
  de lunes a viernes salvo festivos chinos. **Aquí se cuenta siempre la de punta** (tope y coste): por exceso.
- https://api-docs.deepseek.com/guides/anthropic_api — URL base `https://api.deepseek.com/anthropic`; `x-api-key` o
  `Authorization: Bearer`; `anthropic-version` y `anthropic-beta` se ignoran; `output_config` solo `effort`;
  `cache_control` e `is_error` se ignoran; `tool_use`/`tool_result` y `thinking` sí; `input_tokens` sin lo de caché,
  `cache_read_input_tokens` = lo de caché. No dice nada de `count_tokens` (no se usa) ni de `fallbacks` (no se manda).
  La ruta `/v1/messages` detrás de la URL base es la que añade el SDK de Anthropic; el texto no la escribe.
- Política de privacidad (cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html, 10/02/2026): los datos se
  guardan en China y lo que se escribe puede usarse para entrenar sus modelos.

Por eso: apagado de fábrica, marcado «Solo pruebas», no ve nada (`vision = False`: ni miniaturas) y `restricted`:
solo el texto del encargo y el diseño de prueba. Lo comprueba `errand.Runner` antes de cada envío.
"""
from __future__ import annotations

from ai_system import anthropic_api as AN
from ai_system import providers as PV

BASE = "https://api.deepseek.com/anthropic"
SOURCE = "api-docs.deepseek.com/quick_start/pricing (22/12/2026, precio de punta)"
PRICES = {
    "deepseek-flash": PV.Price(0.30, 1.20, 0.0, 0.006, SOURCE),
    "deepseek-v4-pro": PV.Price(1.32, 3.96, 0.0, 0.044, SOURCE),
}
NOTICE = ("DeepSeek es solo para pruebas con encargos inventados. Lo que le envías se guarda en China y, según su "
          "política de privacidad, puede usarse para entrenar sus modelos. Nunca recibe fotos, miniaturas, "
          "logotipos, documentos adjuntos, nombres de clientes ni nada de tu biblioteca: si un encargo los lleva, "
          "se te dice y eliges otro proveedor.")


class DeepSeek(AN.Anthropic):
    id = "deepseek"
    name = "DeepSeek"
    default_model = "deepseek-flash"
    vision = False                 # flash vería imágenes, pero aquí nunca se le mandan (D-258)
    test_only = True
    restricted = True
    notice = NOTICE
    long = {}
    url = BASE + "/v1/messages"
    count_url = ""

    def __init__(self, key_fn, transport=None, sleep=None):
        import time
        super().__init__(key_fn, transport=transport, sleep=sleep or time.sleep, fallbacks=False)
        self.models = dict(PRICES)

    def destination(self) -> str:
        return "DeepSeek (api.deepseek.com, China) · solo pruebas"

    def count_tokens(self, req: PV.Request) -> int | None:
        return None

    def body(self, req: PV.Request, count: bool = False) -> dict:
        b = super().body(req, count)
        b.pop("cache_control", None)
        b.pop("fallbacks", None)
        return b

    def headers(self, beta: bool) -> dict:
        h = super().headers(False)
        h.pop("anthropic-beta", None)
        return h
