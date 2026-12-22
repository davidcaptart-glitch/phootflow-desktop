# 19 · Matriz de compatibilidad de proveedores de IA

Comprobado el **22/12/2026** en la documentación oficial de cada proveedor (sin abogado). **V** = leído ese día en la
página citada. **UNVERIFIED** = no encontrado o no confirmado en una página oficial: **no se promete**. Las APIs
cambian rápido (en 2026 cerraron Sora y la vista previa de Veo): **se vuelve a comprobar todo antes de implementar
cada conector** y la matriz lleva fecha.

Las webs de documentación se han movido: OpenAI → `developers.openai.com`; Anthropic → `platform.claude.com`;
Gemini API → `aistudio.google.com/docs`.

## 1. Resumen

| Capacidad | OpenAI API | Anthropic (Claude API) | Google Gemini API (clave de AI Studio) |
|---|---|---|---|
| Autenticación | `Authorization: Bearer <clave>`; cabeceras opcionales de organización y proyecto · V | `Authorization: Bearer` (o `x-api-key`), `anthropic-version` obligatoria · V | cabecera `x-goog-api-key`; clave de un proyecto de Google Cloud · V |
| Claves con permisos | proyecto con permisos All/Restricted/Read Only, lista de IP · V | por workspace u organización, caducidad al crearlas, desactivar/borrar, lista de IP en beta · V | restringibles a la API y por IP/web/app; desde 28/05/2026 solo «auth keys» ligadas a una cuenta de servicio · V |
| OAuth para que el usuario traiga su cuenta | «Sign in with ChatGPT» con uso del plan, **vista previa**, pensado para apps abiertas o locales · V | «Claude Platform OAuth» + *linked billing*, **beta**, solo clientes que pagan directamente · V | no presentado · UNVERIFIED |
| Texto / chat | `/v1/responses`, `/v1/chat/completions` · V | `POST /v1/messages` · V | `POST /v1beta/interactions` (por defecto) y `models/{m}:generateContent` · V |
| Listar modelos | `GET /v1/models` · V | `GET /v1/models` (con objeto de capacidades) · V | `GET /v1beta/models` · V |
| Herramientas (function calling) con esquema JSON | sí, `strict`, llamadas en paralelo desactivables · V | sí, uso estricto, forzado, paralelo · V | sí, en paralelo y compuestas, modos auto/any/none/validated · V |
| Salida estructurada (JSON Schema) | sí · V | sí · V | sí, con palabras del esquema que no se aplican · V |
| Entrada de imagen | PNG, JPEG, WEBP, GIF fijo · V | sí · V | sí (mencionado) · V parcial |
| Entrada PDF / documentos | Responses: PDF + doc/xlsx/pptx/csv/txt; Chat: PDF · V | PDF, Files API · V | PDF hasta 50 MB / 1.000 páginas · V |
| Entrada de audio | sí · V | no figura · UNVERIFIED | sí, hasta 9,5 h · V |
| Entrada de vídeo | «video understanding» sin detalle · UNVERIFIED | no figura · UNVERIFIED | sí, hasta 2 GB con File API · V |
| Generar imágenes | Images API y herramienta `image_generation` (modelos gpt-image) · V | no figura · UNVERIFIED (ausencia) | modelos nativos de imagen, todas con SynthID · V; Imagen · UNVERIFIED |
| Generar vídeo | **Sora / Videos API cerrada el 24/09/2026** · V | no · UNVERIFIED (ausencia) | **Veo 3.1 Preview cerrado el 22/10/2026**; modelo «Omni» por segundo · V |
| Streaming | SSE · V | SSE · V | SSE · V |
| Batch (descuento) | `/v1/batches`, 50 %, 24 h · V | Message Batches, 50 % · V | Batch API, 50 %, 24 h · V |
| Caché de prompt | automática, `cached_tokens` · V | 5 min por defecto, 1 h opcional · V | implícita por defecto; explícita en 2.5 y 3 · V |
| Uso en la respuesta | tokens de entrada/salida/caché · V | `input_tokens`, `output_tokens`, `cache_*` · V | `usage_metadata` / `usage.total_*` · V |
| Unidades de facturación | tokens; también por minuto, por caracteres, por llamadas, por GB·día · V | tokens; ejecución de código aparte · V (unidades extra UNVERIFIED) | tokens; por imagen, por segundo de vídeo/audio, por minuto, por 1.000 búsquedas · V |
| Límites: cabeceras | `x-ratelimit-*`, `x-request-id`, `Retry-After`, `x-should-retry` · V | `anthropic-ratelimit-*`, `retry-after` · V | no documentadas · UNVERIFIED |
| Errores de saturación | 429 (también crédito agotado o tope de gasto: no reintentar), 503 sobrecarga · V | 429 (también tope de gasto, sin `retry-after`), **529** sobrecargado, 413 demasiado grande · V | 429 y 503 reintentables, 402 sin crédito prepago, 403 clave filtrada/bloqueada · V |
| Uso de datos para entrenar | no por defecto · V | no sin permiso expreso (Commercial Terms §B) · V | **gratis: sí, con revisión humana**; de pago: no · V |
| Retención por defecto | hasta 30 días (abuso); `store` de Responses ≥ 30 días · V | no se retiene por defecto salvo «Covered Models» (30 días) · V | de pago: periodo limitado sin cifra; Interactions guarda por defecto 55 días (pago) / 1 día (gratis) · V |
| Retención cero (ZDR) | con aprobación de ventas · V | por organización, con ventas · V | Vertex sí con varias condiciones; Developer API · UNVERIFIED |
| Agentes y MCP | herramienta `computer`; herramienta MCP remota (`require_approval`) · V | computer use, browser use, conector MCP en Messages API · V | Computer Use · V; MCP remoto · UNVERIFIED (solo fragmento de búsqueda) |

## 2. Términos que afectan a PhootFlow

| Tema | OpenAI | Anthropic | Google Gemini API |
|---|---|---|---|
| Ofrecer una app a usuarios finales con la API | permitido (Services Agreement §2.2) · V | permitido (Commercial Terms A.1) · V | uso de empresa, no de consumo · V |
| **Revender** acceso | prohibido revender o alquilar la cuenta (§3.1); prohibido comprar, vender o transferir claves (§3.3(g)) · V | no revender salvo aprobación expresa (D.4(a)) · V | cláusula general · UNVERIFIED |
| Cláusula específica sobre BYOK (el usuario pega su propia clave) | **UNVERIFIED** (no hay) | **UNVERIFIED** (no hay) | **UNVERIFIED**; sí «no expongas las claves en el cliente» · V |
| Responsable de lo que hagan los usuarios | el titular de la cuenta (§3.2) · V | el titular (D.5) · V | — |
| Edad | — | — | **usuarios mayores de 18**, apps no dirigidas a menores · V |
| Usuarios en el EEE, Suiza y Reino Unido | — | — | **solo servicios de pago** · V |
| Agentes que se saltan la confirmación humana | — | — | prohibido saltarla automáticamente · V |

Consecuencias directas:

1. **Gemini gratis no sirve en España/EEE**: con una clave sin facturación, el usuario incumpliría los términos y sus
   datos podrían usarse para mejorar productos. El conector de Gemini debe **exigir que la clave sea de pago** o, si no
   se puede comprobar por API (UNVERIFIED), avisar y pedir confirmación.
2. **Una «PHOOTFLOW AI SUBSCRIPTION» con las claves de PhootFlow** está limitada por las cláusulas de reventa de
   OpenAI (§3.1) y Anthropic (D.4(a)). Necesita revisión jurídica y probablemente un acuerdo con el proveedor
   (D-161). Las vías OAuth (OpenAI vista previa, Anthropic beta) hacen que pague el usuario sin que PhootFlow guarde
   su clave, pero ninguna es estable todavía.
3. **BYOK en el escritorio**: «no expongas la clave en el cliente» (Google) se refiere a apps web/móviles donde la
   clave es **del desarrollador**. En BYOK la clave es **del usuario** y vive en su propio equipo cifrada con DPAPI.
   Interpretación, no verificada con un abogado → se pide revisión jurídica junto con D-90/FI-23.
4. **Proveedores de vídeo**: los dos más conocidos de la lista cerraron en 2026. Ninguna capacidad de vídeo se
   promete.

## 3. Otros proveedores (prompt §4)

| Tipo | Estado en PhootFlow | Proveedor externo | Verificación |
|---|---|---|---|
| Modelos locales (visión, ampliar, segmentar, rellenar) | EXISTING (10 modelos, `19_AI_SYSTEM_AUDIT.md` §2.1) | — | código |
| LLM local (GGUF/ONNX) | MISSING; descartado por calidad en el 17 (AP-14 b) | p. ej. llama.cpp, Ollama | UNVERIFIED (no evaluado) |
| Vectorización con IA | EXISTING solo Clásico local; HTTP previsto en `vectorize/provider.py` | Unlimited-SVG u otros | UNVERIFIED; D-105 |
| Generación 3D | MISSING | — | UNVERIFIED |
| Voz (dictar al asistente, leer respuestas) | MISSING | OpenAI audio · V; Gemini audio · V | — |
| Proveedores compatibles con la API de OpenAI (vLLM, servidores propios del cliente) | MISSING | — | **UNVERIFIED** cada uno; el conector «OpenAI-compatible» no garantiza nada |
| Vertex AI (Google en la empresa) | MISSING | autenticación con clave en «express mode» o cuenta de servicio; datos sin entrenar; caché 24 h desactivable · V | cabecera · UNVERIFIED |

## 4. Fuentes (22/12/2026)

OpenAI: `developers.openai.com/api/reference/overview`, `/api/docs/guides/function-calling`,
`/structured-outputs`, `/images-vision`, `/file-inputs`, `/audio`, `/image-generation`, `/video-generation`,
`/streaming-responses`, `/batch`, `/prompt-caching`, `/pricing`, `/error-codes`, `/your-data`,
`/tools-computer-use`, `/tools-connectors-mcp`; `developers.openai.com/siwc/quickstart`;
`help.openai.com/en/articles/8867743`; `openai.com/policies/services-agreement/`.

Anthropic: `platform.claude.com/docs/en/api/overview`, `/api/rate-limits`, `/api/errors`,
`/manage-claude/api-keys`, `/manage-claude/oauth-apps/overview`, `/manage-claude/oauth-apps/linked-billing`,
`/build-with-claude/overview`, `/manage-claude/api-and-data-retention`, `/agents-and-tools/mcp-connector`,
`/agents-and-tools/tool-use/computer-use-tool`; `anthropic.com/legal/commercial-terms`.

Google: `aistudio.google.com/docs/api-key`, `/interactions-overview`, `/function-calling`, `/structured-output`,
`/document-processing`, `/video-understanding`, `/audio`, `/image-generation`, `/video`, `/batch-api`, `/caching`,
`/pricing`, `/troubleshooting`, `/terms`, `/computer-use`; `aistudio.google.com/api-reference`;
`docs.cloud.google.com/vertex-ai/generative-ai/docs/start/api-keys`, `/data-governance`.

## 5. Cómo se mantiene

- Cada conector guarda `verified_on` y la URL de cada capacidad en su ficha (`19_AI_MODEL_REGISTRY.md` §3).
- La lista de modelos sale **del endpoint de cada proveedor** (`GET /v1/models`), nunca escrita a mano; las
  capacidades que la API no declara se marcan «no declarada» hasta probarlas.
- Una capacidad UNVERIFIED nunca se ofrece en la interfaz.
