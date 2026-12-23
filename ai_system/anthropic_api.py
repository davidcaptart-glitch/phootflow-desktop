"""Conector con la API de Anthropic (Messages), sin SDK: solo `urllib` (D-250, C2).

Leído en la documentación oficial el 22/12/2026 (fuentes al lado de cada cosa):
- POST https://api.anthropic.com/v1/messages, cabecera `anthropic-version: 2026-10-21` (platform.claude.com/docs/en/
  api/versioning; esta versión rechaza temperature/top_p/top_k: no se envían) y la clave en `Authorization: Bearer`
  (…/manage-claude/api-keys). Sin cabecera `Origin` (…/manage-claude/authentication).
- `system` como bloques de texto; `tools` con `name`/`description`/`input_schema`; `tool_choice` auto;
  `output_config.effort` (…/api/messages/create, …/build-with-claude/effort; en Opus 5.6 el pensamiento no se apaga
  y su predeterminado es «medium»).
- Bucle de herramientas: se devuelve el `content` del asistente **tal cual** (también los bloques de pensamiento) y
  después un mensaje del usuario con un `tool_result` por cada `tool_use`, primero ellos; `is_error` cuando falla; el
  resultado puede llevar una imagen (…/agents-and-tools/tool-use/handle-tool-calls).
- Caché: `cache_control` arriba del todo = el último bloque que se puede guardar (…/build-with-claude/prompt-caching;
  mínimo 512 tokens en Opus 5.6, Sonnet 5.6 y Haiku 5.5).
- `stop_reason`: end_turn, max_tokens, tool_use, refusal, schema_enforcement_failed (descartar y no ejecutar), …
- Contar tokens: POST /v1/messages/count_tokens, gratis, mismo cuerpo sin max_tokens → `{input_tokens}`.
- Errores: `{"type":"error","error":{type, message, details.error_code}}`; se reintenta 408, 409, 429 y ≥ 500 y los
  fallos de conexión, respetando `x-should-retry` y `retry-after`; si no, espera exponencial de 0,5 a 8 s. Un 429 por
  tope de gasto (`enforced_spend_limit_reached`) no se reintenta (…/api/errors).
- Rechazo de seguridad: en Opus 5.6 se pide el respaldo del servidor (`fallbacks: "default"` con la cabecera beta
  `server-side-fallback-2026-07-01`): si el modelo declina, la API lo repite en el modelo de respaldo en la misma
  llamada. Opus 5.6 necesita que la organización guarde los datos 30 días (no vale con retención cero).
- Precios ($ por millón de tokens, …/about-claude/pricing): abajo, en `PRICES`.

La clave llega en cada llamada desde `keys.Keys` y solo va en la cabecera; nunca en un error ni en un registro.
"""
from __future__ import annotations

import base64
import json
import random
import time
import urllib.error
import urllib.request

from ai_system import providers as PV

URL = "https://api.anthropic.com/v1/messages"
COUNT_URL = "https://api.anthropic.com/v1/messages/count_tokens"
VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = ("claude-opus-5-6",)
SOURCE = "platform.claude.com/docs/en/about-claude/pricing (22/12/2026)"
PRICES = {
    "claude-opus-5-6": PV.Price(4.0, 20.0, 5.0, 0.20, SOURCE),
    "claude-sonnet-5-6": PV.Price(2.0, 10.0, 2.50, 0.10, SOURCE),
    "claude-haiku-5-5": PV.Price(0.10, 0.50, 0.125, 0.01, SOURCE),          # hasta 100 000 tokens de entrada
}
LONG = {"claude-haiku-5-5": (100_000, PV.Price(0.50, 2.50, 0.625, 0.05, SOURCE))}
RETRY_STATUS = (408, 409, 429, 500, 502, 503, 504, 529)
MAX_RETRIES = 2
TIMEOUT = 300
STOPS = {"end_turn": PV.END, "tool_use": PV.TOOLS, "max_tokens": PV.LENGTH, "refusal": PV.REFUSAL,
         "stop_sequence": PV.END, "model_context_window_exceeded": PV.LENGTH}


def _kind(status: int, etype: str, code: str = "") -> str:
    """docs …/api/errors: 402 billing_error; 429 con details.error_code enforced_spend_limit_reached = el tope de la
    consola (DeepSeek, …/quick_start/error_codes: 402 Insufficient Balance)."""
    if status == 402 or etype == "billing_error":
        return PV.CREDIT
    if code == "enforced_spend_limit_reached":
        return PV.SPEND
    if status in (401, 403) or etype in ("authentication_error", "permission_error"):
        return PV.AUTH
    if status == 429 or etype == "rate_limit_error":
        return PV.RATE
    if status == 529 or etype == "overloaded_error":
        return PV.OVERLOADED
    if status == 413:
        return PV.TOO_LARGE
    if status >= 500:
        return PV.SERVER
    return PV.BAD_REQUEST


def _http(url: str, body: dict, headers: dict, timeout: float):
    """(estado, cabeceras en minúsculas, cuerpo JSON). Sin redirecciones; respuestas ≤ 16 MB."""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as r:
            raw = r.read(16 * 1024 * 1024 + 1)
            return r.status, {k.lower(): v for k, v in r.headers.items()}, json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            raw = e.read(1024 * 1024)
            payload = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            payload = {}
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, payload


class Anthropic(PV.Provider):
    id = "anthropic"
    name = "Anthropic"
    default_model = "claude-opus-5-6"

    def __init__(self, key_fn, transport=None, sleep=time.sleep, fallbacks: bool = True):
        """`key_fn()` → la clave (de `keys.Keys.get`); `transport(url, body, headers, timeout)` para las pruebas."""
        self.key_fn = key_fn
        self.transport = transport or _http
        self.sleep = sleep
        self.fallbacks = fallbacks
        self.models = dict(PRICES)

    def destination(self) -> str:
        return "Anthropic (api.anthropic.com)"

    long = LONG
    url, count_url = URL, COUNT_URL

    # ------------------------------------------------------------------ traducir
    @staticmethod
    def _image(img: PV.Image) -> dict:
        return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(img.png).decode("ascii")}}

    def _messages(self, msgs) -> list:
        out = []
        for m in msgs:
            if m.role == PV.ASSISTANT and m.parts and isinstance(m.parts[0], dict) and "raw" in m.parts[0]:
                out.append({"role": "assistant", "content": m.parts[0]["raw"]})        # tal cual llegó
                continue
            content, results = [], []
            for p in m.parts:
                if isinstance(p, PV.Text):
                    content.append({"type": "text", "text": p.text})
                elif isinstance(p, PV.Image):
                    content.append(self._image(p))
                elif isinstance(p, PV.Call):
                    content.append({"type": "tool_use", "id": p.id, "name": p.name, "input": p.args})
                elif isinstance(p, PV.Result):
                    c = [{"type": "text", "text": p.text or "(sin texto)"}]
                    if p.image is not None:
                        c.append(self._image(p.image))
                    r = {"type": "tool_result", "tool_use_id": p.call_id, "content": c}
                    if p.is_error:
                        r["is_error"] = True
                    results.append(r)
            out.append({"role": m.role, "content": results + content})                # tool_result primero
        return out

    def body(self, req: PV.Request, count: bool = False) -> dict:
        b = {"model": req.model, "messages": self._messages(req.messages)}
        if req.system:
            b["system"] = [{"type": "text", "text": req.system}]
        if req.tools:
            b["tools"] = [{"name": t.name, "description": t.description[:1024], "input_schema": t.schema}
                          for t in req.tools]
            b["tool_choice"] = {"type": "auto"}
        if count:
            return b
        b["max_tokens"] = int(req.max_output)
        if req.effort:
            b["output_config"] = {"effort": req.effort}
        if req.cache:
            b["cache_control"] = {"type": "ephemeral"}
        if self.fallbacks and req.model in FALLBACK_MODELS:
            b["fallbacks"] = "default"
        return b

    def headers(self, beta: bool) -> dict:
        h = {"content-type": "application/json", "authorization": "Bearer " + self.key_fn(),
             "anthropic-version": VERSION}
        if beta:
            h["anthropic-beta"] = FALLBACK_BETA
        return h

    # ------------------------------------------------------------------ llamar
    def _post(self, url: str, body: dict, cancel=None):
        if not self.key_fn():
            raise PV.ProviderError(PV.AUTH, "falta la clave")
        beta = "fallbacks" in body
        tries = 0
        while True:
            if cancel is not None and cancel():
                raise PV.ProviderError(PV.NETWORK, "cancelado")
            try:
                status, hdr, payload = self.transport(url, body, self.headers(beta), TIMEOUT)
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                status, hdr, payload = 0, {}, {"error": {"type": "network", "message": type(e).__name__}}
            if 200 <= status < 300:
                return payload
            err = (payload or {}).get("error") or {}
            etype = str(err.get("type", ""))
            code = str((err.get("details") or {}).get("error_code", ""))
            kind = PV.NETWORK if status == 0 else _kind(status, etype, code)
            should = hdr.get("x-should-retry")
            retry = (status == 0 or status in RETRY_STATUS) and should != "false" \
                and kind not in (PV.CREDIT, PV.SPEND) and tries < MAX_RETRIES
            if not retry:
                raise PV.ProviderError(kind, etype or code or f"HTTP {status}", status=status)
            try:
                wait = float(hdr.get("retry-after", "") or 0)
            except ValueError:
                wait = 0
            wait = wait or min(8.0, 0.5 * (2 ** tries)) * (0.75 + random.random() / 2)
            tries += 1
            self.sleep(min(wait, 60))

    def count_tokens(self, req: PV.Request) -> int | None:
        try:
            payload = self._post(self.count_url, self.body(req, count=True))
            return int(payload.get("input_tokens"))
        except (PV.ProviderError, TypeError, ValueError):
            return None

    def send(self, req: PV.Request, cancel=None) -> PV.Turn:
        p = self._post(self.url, self.body(req), cancel)
        content = p.get("content") or []
        text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
        stop_raw = p.get("stop_reason", "")
        calls = [PV.Call(b["id"], b["name"], b.get("input") or {}) for b in content if b.get("type") == "tool_use"]
        if stop_raw == "schema_enforcement_failed":            # la doc: descartar, no ejecutar sus llamadas
            calls, stop = [], PV.OTHER
        else:
            stop = STOPS.get(stop_raw, PV.OTHER)
        u = p.get("usage") or {}
        usage = PV.Usage(int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0),
                         int(u.get("cache_creation_input_tokens") or 0), int(u.get("cache_read_input_tokens") or 0))
        return PV.Turn(text=text, calls=calls, stop=stop, usage=usage, model=p.get("model", req.model),
                       raw={"raw": content})
