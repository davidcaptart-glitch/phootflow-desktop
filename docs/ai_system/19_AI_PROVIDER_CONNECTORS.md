# 19 · AI PROVIDER CONNECTORS

Estado: **PROPOSED**. No hay ningún conector a un proveedor de IA externo en el código (`19_AI_SYSTEM_AUDIT.md` §0).
Patrones que se reutilizan: `VectorProvider` (`ai_core/vectorize/provider.py`), `StorageProvider` con `CAPS`
(`storage/providers/base.py`), `SecretFile` (`storage/secrets.py`), `net.urlopen` (`net.py`). Decisiones: D-159
(LLM con BYOK), D-160 (directo desde el escritorio), D-162 (primeros proveedores), D-165 (qué sale), D-177 (claves de
organización), D-178 (términos de datos).

## 1. Objetivo

Añadir un proveedor **sin tocar los 7 entornos**: los entornos solo hablan con el Tool & Action Engine y el
Orchestrator; los conectores solo hablan con el Model Router. Sustituir un proveedor no reconstruye nada (prompt §21).

```
entornos ──(acciones del registro)──► Tool & Action Engine ◄── Orchestrator ──► Model Router ──► Conector ──► proveedor
```

## 2. Interfaz común (`ai_system/connectors/base.py`, propuesta)

```python
class Connector(Protocol):
    id: str                 # "openai", "anthropic", "gemini", "local.templates"
    name: str
    local: bool             # True = nada sale del equipo
    caps: frozenset[str]    # §3; solo las VERIFIED en la matriz

    def status(self) -> Status: ...          # sin_clave · comprobando · conectado · error(motivo) · revocado
    def check(self) -> Status: ...           # prueba barata (listar modelos)
    def models(self) -> list[ModelInfo]: ... # de la API del proveedor, con caché
    def chat(self, req: ChatRequest, cancel: Event, on_delta=None) -> ChatResult: ...
    def generate_image(self, req) -> ImageResult: ...   # solo si "image.generate" in caps
    def estimate(self, req) -> Estimate: ...  # unidades previstas → coste con el Model Registry
    def revoke(self) -> None: ...             # borra la clave local
```

- `ChatRequest` es **neutral**: mensajes, herramientas (id + descripción + esquema JSON de `params`), salida
  estructurada opcional, adjuntos (solo los que el Approval Engine dejó salir). Cada conector lo traduce a su formato:
  Responses/Chat Completions (OpenAI), Messages (Anthropic), Interactions/generateContent (Gemini). Los formatos están
  en la matriz como V.
- `ChatResult`: texto, llamadas a herramienta propuestas, uso (en las **unidades del proveedor**), id de petición del
  proveedor, modelo real, tiempo.
- El conector **nunca ejecuta** una herramienta: devuelve la propuesta al Agent Runtime, que la pasa por el Tool &
  Action Engine.

## 3. Capacidades declaradas

`text.chat`, `tools.call`, `output.json_schema`, `input.image`, `input.pdf`, `input.audio`, `input.video`,
`image.generate`, `image.edit`, `video.generate`, `audio.transcribe`, `audio.speech`, `stream`, `batch`,
`cache.prompt`, `count_tokens`, `models.list`.

Cada conector declara **solo** las que la matriz marca V para ese proveedor, y el Model Registry las precisa por
modelo con lo que devuelve la API (Anthropic devuelve un objeto de capacidades en `GET /v1/models` · V). No se supone
que todos hagan lo mismo (prompt §4.1).

## 4. Primeros conectores

| Conector | Estado | Notas |
|---|---|---|
| `local.templates` | PROPOSED sobre lo EXISTING | El intérprete sin LLM de D-116: `shell_welcome.search` + `INTENTS` + recetas de Academy. Siempre disponible, sin conexión, gratis. Es el **respaldo** de todo lo demás |
| `anthropic` | PROPOSED | Messages API, herramientas, salida estructurada, imágenes y PDF (V) |
| `openai` | PROPOSED | Responses API, herramientas, salida estructurada, imágenes, documentos, generación de imágenes (V) |
| `gemini` | PROPOSED | Interactions API o generateContent; **solo con clave de pago en el EEE** (términos, V); Interactions guarda datos por defecto → pedir `store=false` si la API lo admite (UNVERIFIED) |
| `openai_compatible` | PROPOSED, más adelante | Servidores del propio cliente (vLLM…); cada uno UNVERIFIED |
| `local.llm` | MISSING | Descartado en el 17 por calidad; se puede volver a evaluar |

Orden propuesto (D-162): `local.templates` primero (ya casi existe), después **dos** proveedores a la vez
(Anthropic y OpenAI) para que la interfaz común se pruebe con dos formatos distintos desde el principio; Gemini
después, cuando esté resuelto lo de las claves de pago.

## 5. Credenciales (BYOK)

- Una clave por proveedor y por usuario de Windows: `SecretFile(cfg_dir\ia\claves\<proveedor>.bin)` (DPAPI, atómico,
  EXISTING). Nada en `QSettings`, JSON, registro de errores, INSIGHTS ni el audit log.
- La clave se pide en **Ajustes › «IA y modelos»**, con un botón «Comprobar» (`check()` = listar modelos) y el estado.
- **Revocar** en PhootFlow = borrar la clave local; se recuerda al usuario que la revoque también en el panel del
  proveedor (enlace).
- **Rotación**: pegar otra clave sustituye a la anterior; se comprueba antes de guardar.
- **Fuga**: si el proveedor responde «clave filtrada/bloqueada» (Gemini 403 · V) o 401 (OpenAI clave revocada · V),
  el conector pasa a `revocado`, no reintenta y avisa con enlace a Ajustes.
- **Organización** (una clave del equipo): requiere IDENTITY + Cloud y un sitio donde no la vea nadie del equipo →
  más adelante (D-177). Nunca se guarda una clave de usuario en Supabase.
- OAuth de los proveedores (OpenAI «Sign in with ChatGPT», Anthropic *linked billing*): vista previa/beta (V). Se
  diseña el hueco (`auth = "key" | "oauth"`), no se implementa hasta que sean estables.

## 6. Llamadas

- **Directas** del escritorio al proveedor (D-160): nada pasa por servidores de PhootFlow. Cumple la regla 0 (D-49)
  y D-105.
- Con `net.urlopen` (certifi; EXISTING) + un pequeño cliente común con **reintentos y espera** según las cabeceras de
  cada proveedor (`Retry-After`, `x-should-retry` · V) y sin reintentar errores de facturación (429 por tope de gasto,
  402 · V). Sin dependencias nuevas obligatorias; usar el SDK oficial de un proveedor sería una dependencia que hay
  que aprobar (no se instala nada en esta fase).
- Tiempo máximo por llamada configurable; cancelación por `Event` como en `jobs`.
- Siempre `stream` cuando el proveedor lo permita (V para los tres) para que el asistente muestre la respuesta al
  vuelo.

## 7. Estado de conexión, errores, latencia, versiones

- `Status` por conector visible en Ajustes y en el AI Panel (punto verde/ámbar/rojo + texto).
- Errores normalizados: `auth`, `rate_limited`, `overloaded` (Anthropic 529, OpenAI 503 · V), `billing`,
  `too_large` (Anthropic 413 · V), `bad_request`, `network`, `unavailable_model`, `policy`.
- Latencia y uso por llamada al Usage Manager.
- Versión: el modelo real que devuelve el proveedor queda en el audit log; la API se fija por conector
  (`anthropic-version` · V) y se sube a propósito.

## 8. Qué sale del equipo (D-165)

Siempre sale el texto: la petición, el contexto **resumido** (entorno, herramientas disponibles, nombre y medidas del
archivo) y los resultados de herramientas filtrados. Una imagen o documento que la tarea necesita sale **con un aviso
visible** de qué se manda y a qué proveedor (D-165 B, aprobada; Ajustes permite «Preguntar cada vez» o «Nunca»),
reducido al tamaño que la tarea necesita, sin EXIF/GPS (como `protection/renditions` ya hace con las vistas: JPEG sin metadatos), y nunca un RAW ni
un original completo, ni menores, caras, Personas o lo privado de LIBRARY. Se cumple el prompt §13 («solo cuando sea necesario y esté autorizado»).

## 9. Criterios de aceptación

- Quitar un conector no rompe ningún entorno; con todos quitados queda `local.templates`.
- Cambiar el proveedor de una tarea solo cambia el conector usado.
- La clave nunca aparece en archivos legibles, registros ni mensajes de error (prueba que busca la clave en
  `%APPDATA%\PhootFlow` tras usarla).
- Ninguna capacidad sin V en la matriz se ofrece.
