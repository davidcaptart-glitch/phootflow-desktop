"""Contrato común de los proveedores de modelos (D-250, C1 del plan): el bucle del encargo solo habla con esto.

Un proveedor recibe una `Request` (instrucciones, conversación, herramientas, tope de salida) y devuelve un `Turn`
(texto, llamadas a herramientas, por qué paró y lo que gastó). Cada conector (`ai_system/anthropic_api.py`,
`ai_system/openai_api.py`) traduce a su API; el bucle no sabe de cuál es.

- Mensajes en forma neutra: `Msg(role, parts)` con partes `Text`, `Image` (PNG en bytes, ya reducida y sin metadatos),
  `Call` (lo que pidió el modelo) y `Result` (lo que devolvió la herramienta, con `is_error` y una imagen opcional).
- Errores con un tipo (`ProviderError.kind`) que el bucle sabe tratar; el texto nunca lleva la clave ni el cuerpo
  de la petición.
- Precio por modelo en `Price` ($ por millón de tokens) con su fuente: el tope de gasto (`budget.py`) lo usa para
  estimar antes y contar después.
- `FakeProvider`: guion de turnos para las pruebas; nunca sale nada del equipo.

Sin Qt y sin red aquí.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# --------------------------------------------------------------------------- mensajes
USER, ASSISTANT = "user", "assistant"


@dataclass
class Text:
    text: str


@dataclass
class Image:
    png: bytes                     # PNG ya reducido (`media_out.prepare_image`): nunca un RAW ni el original
    w: int = 0
    h: int = 0


@dataclass
class Call:
    id: str
    name: str                      # nombre para el modelo (`tool_name`), no el id del registro
    args: dict


@dataclass
class Result:
    call_id: str
    text: str                      # JSON o frase; lo que venga de documentos va marcado como datos
    is_error: bool = False
    image: Image | None = None


@dataclass
class Msg:
    role: str
    parts: list


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict                   # JSON Schema del objeto de parámetros


@dataclass
class Request:
    model: str
    system: str
    messages: list
    tools: list = field(default_factory=list)
    max_output: int = 4096
    effort: str = ""               # «low», «medium», «high»… si el proveedor lo admite; vacío = el suyo
    cache: bool = True             # pedir caché del prefijo estable (instrucciones + herramientas)


# --------------------------------------------------------------------------- respuesta
END, TOOLS, LENGTH, REFUSAL, OTHER = "end", "tool_use", "max_tokens", "refusal", "other"


@dataclass
class Usage:
    input: int = 0                 # tokens de entrada sin caché
    output: int = 0
    cache_write: int = 0
    cache_read: int = 0

    def add(self, o: "Usage") -> "Usage":
        return Usage(self.input + o.input, self.output + o.output, self.cache_write + o.cache_write,
                     self.cache_read + o.cache_read)


@dataclass
class Turn:
    text: str = ""
    calls: list = field(default_factory=list)
    stop: str = END
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    raw: object = None             # lo que el conector necesita para devolverlo tal cual en el siguiente turno


# --------------------------------------------------------------------------- errores
AUTH, RATE, OVERLOADED, BAD_REQUEST, NETWORK, SERVER, TOO_LARGE, UNKNOWN = (
    "auth", "rate", "overloaded", "bad_request", "network", "server", "too_large", "unknown")
CREDIT = "credit"       # sin saldo en la cuenta del proveedor (Anthropic y DeepSeek 402; OpenAI 429 credit_balance_exhausted)
SPEND = "spend"         # el tope de gasto puesto en la consola del proveedor (no es el de PhootFlow)
RETRYABLE = (RATE, OVERLOADED, SERVER, NETWORK)

TEXTS = {
    AUTH: "El proveedor no acepta la clave. Revísala en Ajustes › IA y modelos.",
    RATE: "El proveedor pide esperar un poco (demasiadas peticiones o tope de su cuenta).",
    OVERLOADED: "El proveedor está saturado ahora mismo. Se puede volver a intentar en un momento.",
    BAD_REQUEST: "El proveedor no ha aceptado la petición.",
    NETWORK: "No hay conexión con el proveedor.",
    SERVER: "El proveedor ha tenido un error.",
    TOO_LARGE: "La petición es demasiado grande para el proveedor.",
    UNKNOWN: "El proveedor ha devuelto algo que no se esperaba.",
    CREDIT: "Se ha acabado el saldo de tu cuenta del proveedor.",
    SPEND: "Has llegado al tope de gasto que pusiste en la cuenta del proveedor.",
}
# dónde se recarga (leído en la documentación oficial de errores de cada uno el 23/12/2026)
BILLING = {"anthropic": "https://platform.claude.com",        # la página de errores solo enlaza la consola
           "openai": "https://platform.openai.com/settings/organization/billing",
           "deepseek": "https://platform.deepseek.com/top_up"}


class ProviderError(Exception):
    def __init__(self, kind: str, detail: str = "", retry_after: float = 0.0, status: int = 0):
        self.kind = kind
        self.detail = detail[:300]             # el tipo de error del proveedor, nunca la clave ni el cuerpo enviado
        self.retry_after = retry_after
        self.status = status
        super().__init__(TEXTS.get(kind, TEXTS[UNKNOWN]) + (f" ({detail[:120]})" if detail else ""))

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


# --------------------------------------------------------------------------- precio
@dataclass(frozen=True)
class Price:
    input: float                   # $ por millón de tokens
    output: float
    cache_write: float = 0.0
    cache_read: float = 0.0
    source: str = ""               # página oficial y fecha en que se leyó

    def cost(self, u: Usage) -> float:
        return (u.input * self.input + u.output * self.output + u.cache_write * self.cache_write
                + u.cache_read * self.cache_read) / 1_000_000


class Provider:
    """Lo que implementa cada conector.

    También uno **en el propio equipo** (un modelo local), aunque aún no hay ninguno: `local = True`, `needs_key =
    False`, precio 0 (`Price(0, 0, source="en tu equipo")`) y `destination()` = «nadie: se queda en tu equipo». Cada
    conector dice lo que sabe hacer: `vision` (ver imágenes; si no, el bucle no le manda miniaturas ni fotos) y
    `tools` (usar herramientas; sin eso no puede diseñar y no se ofrece). `long` = salto de precio: modelo → (tokens
    de entrada a partir de los que cuesta más, precio por encima)."""
    id = ""
    name = ""
    models: dict = {}              # id del modelo → Price
    default_model = ""
    local = False                  # True = corre en este equipo: no sale nada ni cuesta
    needs_key = True
    vision = True
    tools = True
    long: dict = {}
    test_only = False              # solo para pruebas de David: nunca se ofrece a clientes (DeepSeek, D-258)
    restricted = False             # solo sale el texto del encargo y el diseño de prueba: sin fotos, miniaturas,
                                   # logotipos, adjuntos ni marca (lo comprueba la puerta del bucle antes de enviar)
    notice = ""                    # aviso en llano antes de la primera vez

    def price(self, model: str) -> Price | None:
        return self.models.get(model)

    def price_for(self, model: str, in_tokens: int) -> Price | None:
        lg = self.long.get(model)
        if lg and in_tokens > lg[0]:
            return lg[1]
        return self.price(model)

    def long_limit(self, model: str) -> int | None:
        """A partir de cuántos tokens de entrada esta llamada cuesta más; None si no hay salto."""
        lg = self.long.get(model)
        return lg[0] if lg else None

    def count_tokens(self, req: Request) -> int | None:
        """Tokens de entrada que costaría `req`, si el proveedor lo dice sin cobrar; None si no."""
        return None

    def send(self, req: Request, cancel=None) -> Turn:
        raise NotImplementedError

    def destination(self) -> str:
        """A quién sale lo que se envía, dicho para la persona («Anthropic (api.anthropic.com)»)."""
        return self.name


def rough_tokens(req: Request) -> int:
    """Estimación sin red, por exceso: ≈ 1 token por cada 3 caracteres y 1600 por imagen (tope de 1568 de lado
    reducido a ≤ 1024 px). Solo para el aviso previo cuando el proveedor no cuenta tokens."""
    import json
    chars = len(req.system) + len(json.dumps([t.schema for t in req.tools])) + sum(
        len(t.name) + len(t.description) for t in req.tools)
    images = 0
    for m in req.messages:
        for p in m.parts:
            if isinstance(p, Text):
                chars += len(p.text)
            elif isinstance(p, Image):
                images += 1
            elif isinstance(p, Call):
                chars += len(json.dumps(p.args)) + len(p.name)
            elif isinstance(p, Result):
                chars += len(p.text)
                images += 1 if p.image else 0
    return chars // 3 + 1600 * images + 50


# --------------------------------------------------------------------------- falso
class FakeProvider(Provider):
    """Proveedor de pruebas: devuelve los turnos de `script` en orden (o los que dé `fn(request)`). Guarda las
    peticiones que recibe en `requests` para comprobar qué habría salido del equipo."""
    id = "fake"
    name = "Proveedor de prueba"
    default_model = "fake-1"

    def __init__(self, script=None, fn=None, price: Price | None = None, tokens: int | None = 1000):
        self.script = list(script or [])
        self.fn = fn
        self.requests: list[Request] = []
        self.models = {"fake-1": price or Price(1.0, 5.0, 1.25, 0.1, "prueba")}
        self.tokens = tokens

    def count_tokens(self, req: Request) -> int | None:
        return self.tokens

    def send(self, req: Request, cancel=None) -> Turn:
        self.requests.append(req)
        if cancel is not None and cancel():
            raise ProviderError(NETWORK, "cancelado")
        if self.fn is not None:
            t = self.fn(req)
        elif self.script:
            t = self.script.pop(0)
        else:
            t = Turn(text="(sin guion)", stop=END)
        if isinstance(t, Exception):
            raise t
        t.model = t.model or req.model
        return t

    def destination(self) -> str:
        return "nadie (proveedor de prueba)"
