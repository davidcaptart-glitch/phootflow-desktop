"""Conector con la API de OpenAI (Responses), sin SDK: solo `urllib` (D-250, C3).

Leído en la documentación oficial el 22/12/2026 (developers.openai.com/api/…; platform.openai.com redirige allí):
- POST https://api.openai.com/v1/responses con `Authorization: Bearer` (…/reference/overview). Es la API que
  recomiendan para llamar funciones (…/docs/guides/function-calling).
- `instructions` (no se arrastra con `previous_response_id`; aquí no se usa), `input` = lista de elementos: mensajes
  con `input_text` / `input_image` (data URL), `function_call` y `function_call_output` (cuyo `output` puede ser una
  lista con `input_text` e `input_image`), `tools` de tipo function (`parameters`), `tool_choice` auto,
  `max_output_tokens` (incluye el razonamiento) (…/reference/resources/responses/methods/create).
- `store: false`: la respuesta no se guarda en OpenAI (por defecto sí, 30 días); para seguir la conversación sin
  guardar se vuelve a enviar todo, con `include: ["reasoning.encrypted_content"]` para devolver el razonamiento
  (…/docs/guides/your-data: los registros de abuso se guardan hasta 30 días salvo retención cero aprobada).
- Respuesta: `status` (completed, incomplete…), `output` con los elementos, `usage.input_tokens`,
  `input_tokens_details.cached_tokens` / `cache_write_tokens`, `output_tokens`.
- Errores `{"error": {message, type, code, param}}`; se reintenta 429 (salvo cuota o gasto), 500 y 503, respetando
  `x-should-retry`, `retry-after-ms` y `retry-after` (…/docs/guides/rate-limits, …/error-codes).
- Contar tokens: POST /v1/responses/input_tokens (mismo cuerpo) → `{input_tokens}`; la doc no dice su precio.
- Precios ($ por millón, nivel estándar, ≤ 272 000 tokens de entrada; …/docs/pricing): `PRICES`. Por encima,
  la tarifa de contexto largo para toda la petición (Astra: 16 / 0,80 / 60).
"""
from __future__ import annotations

import base64
import json
import random
import time
import urllib.error

from ai_system import anthropic_api as AA
from ai_system import providers as PV

URL = "https://api.openai.com/v1/responses"
COUNT_URL = "https://api.openai.com/v1/responses/input_tokens"
SOURCE = "developers.openai.com/api/docs/pricing (22/12/2026)"
# Escritura en caché: solo se ha leído la de Astra (10 $ a 30 min); en los demás se cuenta como entrada (por exceso).
PRICES = {
    "gpt-6.3-astra": PV.Price(8.0, 40.0, 10.0, 0.40, SOURCE),
    "gpt-6.2-sol": PV.Price(2.0, 10.0, 2.0, 0.10, SOURCE),
    "gpt-6-luna": PV.Price(0.10, 0.50, 0.10, 0.01, SOURCE),
}
LONG = {"gpt-6.3-astra": (272_000, PV.Price(16.0, 60.0, 20.0, 0.80, SOURCE))}
RETRY_STATUS = (429, 500, 502, 503, 504)
NO_RETRY_CODES = ("insufficient_quota", "credit_balance_exhausted")
MAX_RETRIES = 2
TIMEOUT = 300


class OpenAI(PV.Provider):
    id = "openai"
    name = "OpenAI"
    default_model = "gpt-6.3-astra"

    def __init__(self, key_fn, transport=None, sleep=time.sleep):
        self.key_fn = key_fn
        self.transport = transport or AA._http
        self.sleep = sleep
        self.models = dict(PRICES)

    def destination(self) -> str:
        return "OpenAI (api.openai.com)"

    long = LONG

    @staticmethod
    def _image(img: PV.Image) -> dict:
        return {"type": "input_image", "detail": "auto",
                "image_url": "data:image/png;base64," + base64.b64encode(img.png).decode("ascii")}

    def _input(self, msgs) -> list:
        out = []
        for m in msgs:
            if m.role == PV.ASSISTANT and m.parts and isinstance(m.parts[0], dict) and "raw" in m.parts[0]:
                out.extend(m.parts[0]["raw"])                     # razonamiento y llamadas tal cual llegaron
                continue
            content = []
            for p in m.parts:
                if isinstance(p, PV.Text):
                    content.append({"type": "input_text" if m.role == PV.USER else "output_text", "text": p.text})
                elif isinstance(p, PV.Image):
                    content.append(self._image(p))
                elif isinstance(p, PV.Call):
                    out.append({"type": "function_call", "call_id": p.id, "name": p.name,
                                "arguments": json.dumps(p.args, ensure_ascii=False)})
                elif isinstance(p, PV.Result):
                    o = [{"type": "input_text", "text": p.text or "(sin texto)"}]
                    if p.is_error:
                        o[0]["text"] = "ERROR: " + o[0]["text"]
                    if p.image is not None:
                        o.append(self._image(p.image))
                    out.append({"type": "function_call_output", "call_id": p.call_id, "output": o})
            if content:
                out.append({"role": m.role, "content": content})
        return out

    def body(self, req: PV.Request, count: bool = False) -> dict:
        b = {"model": req.model, "input": self._input(req.messages), "store": False}
        if req.system:
            b["instructions"] = req.system
        if req.tools:
            b["tools"] = [{"type": "function", "name": t.name, "description": t.description[:1024],
                           "parameters": t.schema} for t in req.tools]
            b["tool_choice"] = "auto"
        if count:
            return b
        b["max_output_tokens"] = max(16, int(req.max_output))
        b["include"] = ["reasoning.encrypted_content"]
        if req.effort:
            b["reasoning"] = {"effort": req.effort}
        return b

    def headers(self) -> dict:
        return {"content-type": "application/json", "authorization": "Bearer " + self.key_fn()}

    def _post(self, url: str, body: dict, cancel=None):
        if not self.key_fn():
            raise PV.ProviderError(PV.AUTH, "falta la clave")
        tries = 0
        while True:
            if cancel is not None and cancel():
                raise PV.ProviderError(PV.NETWORK, "cancelado")
            try:
                status, hdr, payload = self.transport(url, body, self.headers(), TIMEOUT)
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                status, hdr, payload = 0, {}, {"error": {"type": "network", "message": type(e).__name__}}
            if 200 <= status < 300:
                return payload
            err = (payload or {}).get("error") or {}
            etype, code = str(err.get("type") or ""), str(err.get("code") or "")
            if "spend_limit" in code or "usage_limit" in code:
                kind = PV.SPEND                   # el tope de la consola (su type puede ser también insufficient_quota)
            elif code == "credit_balance_exhausted" or etype == "insufficient_quota":
                kind = PV.CREDIT                  # …/guides/error-codes: 429 «Credit balance exhausted»
            elif status in (401, 403):
                kind = PV.AUTH
            elif status == 429:
                kind = PV.RATE
            elif status == 503:
                kind = PV.OVERLOADED
            elif status == 0:
                kind = PV.NETWORK
            elif status >= 500:
                kind = PV.SERVER
            else:
                kind = PV.BAD_REQUEST
            retry = (status == 0 or status in RETRY_STATUS) and hdr.get("x-should-retry") != "false" \
                and code not in NO_RETRY_CODES and kind not in (PV.CREDIT, PV.SPEND) and tries < MAX_RETRIES
            if not retry:
                raise PV.ProviderError(kind, code or etype or f"HTTP {status}", status=status)
            wait = 0.0
            try:
                if hdr.get("retry-after-ms"):
                    wait = float(hdr["retry-after-ms"]) / 1000
                elif hdr.get("retry-after"):
                    wait = float(hdr["retry-after"])
            except ValueError:
                wait = 0.0
            wait = wait or min(8.0, 0.5 * (2 ** tries)) * (0.75 + random.random() / 2)
            tries += 1
            self.sleep(min(wait, 60))

    def count_tokens(self, req: PV.Request) -> int | None:
        try:
            return int(self._post(COUNT_URL, self.body(req, count=True)).get("input_tokens"))
        except (PV.ProviderError, TypeError, ValueError):
            return None

    def send(self, req: PV.Request, cancel=None) -> PV.Turn:
        p = self._post(URL, self.body(req), cancel)
        items = p.get("output") or []
        text = "".join(c.get("text", "") for it in items if it.get("type") == "message"
                       for c in (it.get("content") or []) if c.get("type") == "output_text")
        calls = []
        for it in items:
            if it.get("type") == "function_call":
                try:
                    args = json.loads(it.get("arguments") or "{}")
                except ValueError:
                    args = {"_invalid_json": True}
                calls.append(PV.Call(it.get("call_id", ""), it.get("name", ""), args if isinstance(args, dict) else {}))
        status = p.get("status", "")
        reason = (p.get("incomplete_details") or {}).get("reason", "")
        if calls:
            stop = PV.TOOLS
        elif status == "completed":
            stop = PV.END
        elif reason == "max_output_tokens":
            stop = PV.LENGTH
        elif reason == "content_filter":
            stop = PV.REFUSAL
        else:
            stop = PV.OTHER
        u = p.get("usage") or {}
        det = u.get("input_tokens_details") or {}
        cached = int(det.get("cached_tokens") or 0)
        cw = int(det.get("cache_write_tokens") or 0)
        total_in = int(u.get("input_tokens") or 0)
        usage = PV.Usage(max(0, total_in - cached - cw), int(u.get("output_tokens") or 0), cw, cached)
        return PV.Turn(text=text, calls=calls, stop=stop, usage=usage, model=p.get("model", req.model),
                       raw={"raw": items})
