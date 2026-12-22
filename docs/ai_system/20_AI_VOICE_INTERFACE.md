# 20 · PHOOTFLOW AI · Hablar con la IA mientras trabajas (interfaz de voz)

Fecha: 22/12/2026. Encargo: «PHOOTFLOW AI — Real-time voice interface» (prompt 20, texto literal en las notas del
coordinador). **Solo auditoría, investigación y diseño: no se ha programado, instalado ni descargado nada.**
**Decidido por David el 22/12/2026 (D-234 a D-237)**: VZ-01 A, VZ-02 C, VZ-03 A (criterio técnico), VZ-04 A, VZ-05 A,
VZ-06 A y B, VZ-07 B, VZ-08 A, VZ-09 A, **VZ-10 B**, VZ-11 A y VZ-12 A. Las respuestas están en el §15.2; el
documento ya está corregido según ellas (sobre todo VZ-10 B: en Manual se puede preguntar por voz).

Etiquetas (las de la serie 19, `19_AI_SYSTEM_AUDIT.md`):

| Etiqueta | Significado |
|---|---|
| **EXISTE** | Está en el código y funciona (con prueba o uso real) |
| **A MEDIAS** | Hay una parte en el código; falta lo que pide el encargo |
| **SOLO DISEÑADO** | Está en un documento (serie 19 u otro), sin código |
| **NO EXISTE** | Ni en código ni en diseño |
| **MEDIDO** | Lo he comprobado en este PC el 22/12/2026 (cifras en el §6.3) |
| **LEÍDO** | Leído en la fuente oficial que se enlaza, con fecha; no probado |
| **SIN VERIFICAR** | No se ha podido comprobar en una fuente oficial |

Equipo de las medidas: AMD Ryzen 5 5600X (6 núcleos), 32 GB, Radeon RX 6800, Windows 11 Home 10.0.26300, Python
3.11.9, PySide6 6.12.0. Micrófonos: Logitech C922 y Trust GXT 232; salida: altavoces del equipo y dos monitores.

---

## 1. Resumen ejecutivo

1. **No hace falta ningún servidor, ni WebRTC, ni LiveKit, ni Docker, ni Redis** para que una persona hable con
   PhootFlow en su propio PC. Basta el micrófono local, el motor de voz dentro del programa y la llamada directa al
   proveedor que ya decidió D-160. WebRTC resuelve llevar audio **entre equipos** por Internet; aquí el audio no sale
   del PC salvo hacia el proveedor, y eso va por HTTPS/WebSocket como cualquier llamada de la IA. Compensaría un
   servidor solo para el móvil (PhootFlow Mobile, PWA) o para reuniones con varias personas (§12.3).
2. **Anthropic no tiene voz por API** (LEÍDO: el Messages API acepta «text and/or image»; su capa compatible con
   OpenAI devuelve error 400 con `input_audio`). Con Claude, la voz es siempre **voz → texto → Claude → voz**. La voz
   nativa (audio a audio en un solo modelo) existe en OpenAI Realtime y en Gemini Live.
3. **Lo más sencillo y barato para empezar ya está en el PC** (MEDIDO): Windows trae voces en español (Pablo, Laura,
   Helena) que PySide6 6.12 usa sin instalar nada (`QtTextToSpeech`, empieza a hablar en 0,09–0,72 s), y
   faster-whisper `small` reconoce una frase de 4–6 s en ≈ 1,9 s en la CPU, sin errores en la prueba.
4. **El riesgo que más se olvida es el eco**: con altavoces, la IA se oye a sí misma, se interrumpe o se responde.
   Ni Qt (`QAudioSource`) ni Pipecat en local lo resuelven. Propuesta: **pulsar para hablar y no escuchar mientras
   habla la IA** por defecto; interrumpir hablando, solo con cascos o con cancelación de eco probada (VZ-05).
5. **Coste por hora** (LEÍDO en precios oficiales, 22/12/2026; supuesto de uso en §12.2): voz → texto local + Claude
   Haiku 5.5 + voz de Windows ≈ **0,02 $/h**; con transcripción y voz de OpenAI ≈ 0,25 $/h; OpenAI Realtime mini
   ≈ 1,1 $/h; `gpt-realtime-2.1` ≈ 2,5 $/h **si la caché funciona**, y hasta ≈ 60 $/h si no.
6. **Seguridad**: la voz entra como si el usuario lo hubiera escrito. **Nunca aprueba nada de las reglas fijas**
   (compartir, enviar, borrar, fabricar, coste, sale del equipo): eso es siempre un clic (VZ-07). El audio no se
   graba nunca por defecto; en una boda o un estudio se oye a terceros y a menores.
7. **No hay que construir un «sistema de voz»**: la voz es **otra entrada y otra salida** de la conversación que
   diseñó la serie 19. Pero esa conversación aún no existe: no hay conectores ni orquestador en el código (§2). La
   voz va **después** de que el asistente funcione por texto (VZ-11).

Recomendación en una línea: **cascada local** (micrófono → faster-whisper → el orquestador de siempre con
Anthropic u OpenAI → voz de Windows), en el mismo proceso, sin servidor; la voz nativa de OpenAI como proveedor
opcional después; LiveKit y Pipecat **no** como dependencia, sí como referencia de diseño.

---

## 2. Auditoría de la arquitectura actual de PHOOTFLOW

El prompt habla de «frontend/backend», Docker y Redis. **PhootFlow no es una web**: es un programa de Windows en
Python + PySide6, un solo proceso con hilos (los motores pesados de 3D van en proceso aparte). Traducción:

| Lo que dice el prompt | En PhootFlow |
|---|---|
| Frontend | La ventana Qt: `Shell` (app.py) con sus módulos; asistente en `assistant_ui.py` |
| Backend | Módulos de Python sin Qt en el mismo proceso (`ai_core/`, `actions/`, `academy/`…) y hilos |
| Servicio de voz | Un módulo más del proceso (propuesto: `ai_core/voice/`), no un microservicio |
| Base de datos | Archivos JSON/SQLite locales en `%APPDATA%\PhootFlow` y junto a cada sesión |
| Docker / Redis | No hay ni hacen falta (`19_AI_SYSTEM_AUDIT.md`: «ningún microservicio») |
| Despliegue | `.exe` de PyInstaller o instalación «source» (`updater.py`), publicado en GitHub (`.github/workflows/build.yml`) |
| Nube | Supabase **solo para licencias** (`license.py`, `servidor_licencias/`); la cuenta (`cuenta_phootflow.py`) está apagada sin servidor configurado |

Los 13 puntos del §2 del encargo, contra el código (árbol de trabajo de `main` en `ebb22c6`):

| # | Pieza | Estado | Dónde |
|---|---|---|---|
| 1 | Frontend | **EXISTE** | `app.py` (`Shell`), `shell_wiring.py`; PySide6 6.12.0 trae QtMultimedia y QtTextToSpeech (MEDIDO: importan) |
| 2 | Backend | **EXISTE** (en proceso) | `ai_core/jobs.py:101` `JobQueue.submit` (hilos con progreso, avisos y cancelar) |
| 3 | Autenticación | **EXISTE** licencia; **A MEDIAS** cuenta | `license.py:528` `ensure`, `:546` `watch`; `cuenta_phootflow.py:829` `active_person` (apagada sin `server`) |
| 4 | Usuarios y organizaciones | **A MEDIAS / SOLO DISEÑADO** | Una persona por equipo; organizaciones con IDENTITY y Cloud (D-177) |
| 5 | Proyectos y workspaces | **EXISTE** | `workspaces/registry.py`, puerta `workspaces/gate.py`; contexto de carpeta `workspace_context/recommend.py:170` |
| 6 | AI Orchestrator | **SOLO DISEÑADO** | `docs/ai_system/19_AI_ORCHESTRATOR.md`; ningún código |
| 7 | Context Engine | **A MEDIAS** | `module_cards.py:377` `route(texto, ctx)` (qué módulo; `ctx` = lo abierto); `workspace_context/`; el contexto de la conversación es `19_AI_CONTEXT_ENGINE.md` (SOLO DISEÑADO) |
| 8 | Tool & Action Engine | **A MEDIAS** | `actions/registry.py:36` `Action` con los campos de la IA (`:52` `ai`, `:53` `ai_doc`, `:54` `result`, `:55` `cost`, `:56` `external`, `:57` `approval`, `:58` `limits`; `:66` `risk_approval`, `:78` `approval_level`) y `actions/params.py` (C1, 742c482). **Ninguna acción tiene aún `ai=True`** (MEDIDO: `grep "ai=True" actions/*.py` = 0): marcarlas es C2, en pausa. `actions/bind.py:123` `run`, `:62` `add_listener`, `:83` `running` |
| 9 | Conectores de proveedores | **SOLO DISEÑADO** | `19_AI_PROVIDER_CONNECTORS.md` (capacidades `audio.transcribe`, `audio.speech`, `input.audio` ya previstas). MEDIDO: ningún `*.py` importa `anthropic` ni `openai` |
| 10 | Conversaciones e historial | **SOLO DISEÑADO** | Memoria local por proyecto, 30 días (D-166). El historial `history/` es de **archivos**, no de conversaciones |
| 11 | Tareas asíncronas | **A MEDIAS** | `ai_core/jobs.py:29` `Job` (`:54` `warn`, `:67` `cancel`); `academy/runner.py:61` `Runner` (`:265` `apply`, `:328` `pause`, `:333` `resume`, `:339` `cancel`, `:305` `undo_recipe`); el Task Manager de 14 estados es `19_AI_TASK_MANAGER.md` |
| 12 | Aprobaciones | **EXISTE** | `approval.py:22` `ApprovalView`, `:17` `FIXED_RULES`, `:85` `response`; tarjeta `approval_card.py:56`, `:156` `ask`. Usada por «Hazlo por mí» de Academy |
| 13 | Despliegue | **EXISTE** | PyInstaller + GitHub; sin servidores propios salvo la función de licencias en Supabase |

Lo que la voz **reutiliza tal cual**:

- **Modo de la IA**: `ai_mode.py:12` (`manual`, `hybrid`, `autonomous`), selector `ai_mode_ui.py:111`.
- **Estados de la mascota**: `assistant_state.py:18` ya tiene `listening`, `thinking`, `working`,
  `waiting_approval`, `completed`, `error`. Ojo: hoy `listening` significa «escribe en la nube» (`Context.typing`,
  `:64`); la voz solo añade otra causa (micrófono abierto) y un estado nuevo, `speaking` (§10.2).
- **Preferencias del asistente**: `assistant_prefs.py:12` (`ai/tone`, `ai/motion`, `ai/sound` —sonido apagado por
  defecto—) y `can_suggest` (`:105`, los frenos de D-171).
- **Nube y tarjeta**: `assistant_ui.py:51` `Bubble`, `:106` `Assistant`, `:357` `install`.
- **Claves cifradas**: `storage/secrets.py:71` `SecretFile` (DPAPI del usuario de Windows), el mismo sitio que
  propone la serie 19 para la clave del proveedor.
- **Medios ya instalados** (MEDIDO con `pip list`): `faster-whisper 1.2.1`, `ctranslate2 4.8.4`, `onnxruntime
  1.31.1` (solo CPU: no hay DirectML, la RX 6800 no se usa), `sounddevice 0.5.6`. faster-whisper trae dentro el
  detector de voz Silero v6 (`faster_whisper/assets/silero_vad_v6.onnx`). Están en el entorno de este PC, **no en
  `requirements.txt`**: habría que añadirlos (decisión de dependencias, §14).

Conclusión de la auditoría: la voz **no puede ir antes** que el asistente por texto. Hoy no hay orquestador, ni
conectores, ni conversación que oír o leer en voz alta. Diseñarla ahora sirve para que la conversación de la serie 19
nazca con sitio para la voz (VZ-11).

---

## 3. Análisis de LiveKit Agents

LEÍDO el 22/12/2026 (agente de esta sesión, fuentes oficiales):

- **Versión**: `livekit-agents` 1.9.6 (18/12/2026; beta 2.0.0b3 del 19/12) — https://pypi.org/project/livekit-agents/ ,
  https://github.com/livekit/agents/releases. Código **Apache-2.0**. Python ≥ 3.10, < 3.16.
- **Arquitectura**: un «agent server» se une a una **sala WebRTC** de un servidor LiveKit (propio, Apache-2.0,
  https://github.com/livekit/livekit , o LiveKit Cloud). Varios nodos exigen **Redis** (LEÍDO,
  https://docs.livekit.io/home/self-hosting/distributed/).
- **Sin servidor**: el modo **console** «runs your agent server in your terminal without connecting to LiveKit», con
  micrófono y altavoces del PC (https://docs.livekit.io/agents/server/startup-modes/). Pero es para «quick testing
  and debugging during development», de una sesión, y el audio pasa por TCP a un cliente de consola (el CLI `lk`,
  en Go; que sea ese cliente, SIN VERIFICAR). No es una pieza para incrustar en una ventana Qt.
- **Eco**: el cliente de consola en Go aplica «WebRTC audio processing (echo cancellation, noise suppression)»
  (livekit-cli v2.18.0, https://pkg.go.dev/github.com/livekit/livekit-cli/v2@v2.18.0/pkg/console). En Python, el
  paquete `livekit` (1.4.0, 18/12/2026, Apache-2.0, rueda `win_amd64`) expone `rtc.AudioProcessingModule(
  echo_cancellation=…, noise_suppression=…)` con `process_stream` (micrófono) y `process_reverse_stream` (lo que
  suena) en trozos de 10 ms (https://docs.livekit.io/reference/python/livekit/rtc/apm.html). **Es la pieza útil de
  LiveKit para nosotros**, y se puede usar sola, sin sala ni servidor (SIN VERIFICAR en este PC: propuesta de prueba
  P-3 en §12.4).
- **Turnos, VAD, interrupciones**: `turn_detection` = modelo de turnos (por defecto), `realtime_llm`, `vad`, `stt` o
  `manual` (`commit_user_turn()`, pulsar para hablar); interrupción con `min_duration`, `min_words`,
  `false_interruption_timeout` (https://docs.livekit.io/agents/build/turns/).
- **Licencia del modelo de turnos**: «LiveKit Model License Agreement» (25/11/2024,
  https://huggingface.co/livekit/turn-detector/blob/main/LICENSE): **solo con LiveKit Agents**, no por separado; sus
  salidas no pueden entrenar otros modelos; ley de California. El `v1` multimodal se sirve **en su nube** y se cobra
  por petición fuera de LiveKit Cloud; `v1-mini` corre en local.
- **Herramientas**: `@function_tool`; el README promete MCP nativo («one line of code»; módulo exacto SIN VERIFICAR).
- **Proveedores**: `livekit-plugins-anthropic` 1.9.6 (Apache-2.0); OpenAI Realtime; Google. STT/TTS locales
  (Whisper, Piper, Kokoro) no figuran en la lista oficial.
- **Telemetría**: en LiveKit Cloud la observabilidad sube audio y transcripciones salvo `record=False` (resumen de
  búsqueda, SIN VERIFICAR en detalle). En consola local, SIN VERIFICAR.

**Para PhootFlow**: LiveKit resuelve un problema que no tenemos (llevar audio entre equipos) y trae su propio
bucle de agente, que competiría con el orquestador (el prompt lo prohíbe: «no un segundo cerebro»). Se aprovecha
**solo** su módulo de cancelación de eco, si la prueba P-3 sale bien.

## 4. Análisis de Pipecat

LEÍDO el 22/12/2026:

- **Versión**: `pipecat-ai` 1.19.0 (18/12/2026), **BSD-2-Clause** (https://pypi.org/project/pipecat-ai/). Python
  3.11–3.14 (PhootFlow usa 3.11 y pasará a 3.12, D-185: encaja).
- **Arquitectura**: una tubería de «frames» (audio, texto, eventos) por procesadores encadenados: transporte →
  VAD → STT → contexto → LLM → TTS → transporte. Es una biblioteca: se puede ejecutar **en el mismo proceso**.
- **Sin servidor**: `pipecat.transports.local.audio.LocalAudioTransport` (PyAudio, extra `[local]`), un proceso, sin
  Daily ni WebRTC (https://reference-server.pipecat.ai/en/stable/_modules/pipecat/transports/local/audio.html).
  Windows no se menciona (SIN VERIFICAR).
- **Eco**: **LocalAudioTransport no tiene cancelación de eco** (solo `input_device_index`/`output_device_index`); los
  filtros oficiales (`aic`, `koala`, `krisp_viva`, `rnnoise`) son de ruido, no de eco
  (https://reference-server.pipecat.ai/en/stable/api/pipecat.audio.filters.html).
- **Turnos**: `SileroVADAnalyzer` (ONNX) y `LocalSmartTurnAnalyzerV3` con el modelo **smart-turn v3.2**: BSD-2-Clause,
  8 MB int8 en CPU, 23 idiomas (https://huggingface.co/pipecat-ai/smart-turn-v3). **Licencia limpia**, a
  diferencia del de LiveKit.
- **Herramientas y MCP**: `pipecat.services.mcp_service.MCPClient` (stdio, SSE, HTTP).
- **Proveedores**: Anthropic, OpenAI Realtime, Gemini Live, Whisper, Piper, Kokoro (extras del paquete).
- **Telemetría**: OpenTelemetry opcional, apagado por defecto (SIN VERIFICAR en detalle).

**Para PhootFlow**: es la que mejor encaja con «un proceso, sin servidor», pero trae su propio gestor de contexto y
de herramientas. Usarla entera duplicaría el orquestador y el motor de acciones (D-163: «ningún catálogo ni motor
aparte»). Lo que vale la pena **tomar** es el modelo de turnos smart-turn v3 (BSD-2) y la forma de la tubería (como
diseño, no como dependencia). Decisión VZ-03.

## 5. Análisis de OpenAI Realtime

LEÍDO el 22/12/2026 en https://developers.openai.com/api/docs/guides/realtime y páginas enlazadas:

- **Modelos**: `gpt-realtime-2.1` y `gpt-realtime-2.1-mini` (128 k de contexto, llamadas a funciones, caché);
  `gpt-realtime` 2025-08-28 figura como «Deprecated». Si 2.1 es GA, no lo dice la página (SIN VERIFICAR).
- **Transporte**: WebRTC (navegador y móvil) o **WebSocket** `wss://api.openai.com/v1/realtime?model=…` con
  `Authorization: Bearer <clave>`. La documentación dice que la clave normal autentica el WebSocket «server-to-server»;
  una app de escritorio con **la clave de su propio usuario** encaja ahí.
- **Claves temporales**: `POST /v1/realtime/client_secrets`, emitidas por «your application server», para navegador y
  móvil. **Con BYOK y WebSocket desde el PC no hacen falta** (VZ-09 / pregunta 6).
- **Funciones y MCP**: funciones que ejecuta el cliente (`function_call_output`) y servidores MCP **remotos**
  (`server_url`). Para PhootFlow solo valen las funciones del cliente: así cada llamada pasa por `actions/` y por
  la política (un MCP remoto del proveedor se saltaría la puerta local).
- **Turnos**: `server_vad` o `semantic_vad`; la interrupción cancela la respuesta y el cliente debe cortar el sonido y
  mandar `conversation.item.truncate`.
- **Sesión máxima: 60 minutos.** Cada respuesta vuelve a enviar toda la conversación (se cobra el contexto en cada
  turno; la caché lo abarata pero es «best-effort»).
- **Español**: sin lista oficial de idiomas para 2.1 (SIN VERIFICAR). Voces: alloy, ash, ballad, coral, echo, sage,
  shimmer, verse, marin, cedar.
- **Datos**: no entrena con datos del API salvo que el cliente lo active; `/v1/realtime` guarda registros de abuso 30
  días; conservación cero solo con aprobación previa de OpenAI (https://developers.openai.com/api/docs/guides/your-data).
  Cumple D-178.
- **Como proveedor intercambiable**: sí, detrás del mismo contrato (§9), con una diferencia: el modelo de voz nativa
  **es** el LLM, así que la conversación ya no la lleva Claude. Las herramientas se le pasan igual, desde el mismo
  registro.

**Gemini Live** (D-162: después, solo de pago), LEÍDO en https://aistudio.google.com/docs/live-api : WebSocket con la
clave desde el cliente (tokens efímeros solo para navegador, y los emite «your backend»); español (`es`) en la lista;
funciones asíncronas; audio solo 15 min sin compresión del contexto, conexión ≈ 60 min con reanudación; `gemini-live-1`
a 3 $/1M de audio de entrada y 12 $/1M de salida; el nivel gratuito usa los datos para mejorar productos (D-178 lo
excluye).

---

## 6. Comparativa técnica

### 6.1 Dos formas de hacer la voz

| | Voz nativa (audio ↔ audio) | Cascada (voz → texto → LLM → voz) |
|---|---|---|
| Proveedores | OpenAI Realtime, Gemini Live | Cualquiera, **también Anthropic** |
| Latencia | Baja (sin medir aquí) | Suma de tres pasos (§6.3) |
| Interrumpir | Lo hace el proveedor (pero el eco es nuestro igualmente) | Lo hacemos nosotros |
| Herramientas | Funciones del cliente: sirven | Las del orquestador, como por texto |
| Lo que sale del PC | **El audio de la sala** | Con STT local, **solo el texto** |
| Coste/hora | 1–2,5 $ (hasta 60 $ sin caché) | 0,02–0,25 $ |
| Un solo cerebro | El modelo de voz decide | El orquestador de siempre |

Arquitectura híbrida: cascada por defecto y voz nativa como «proveedor de conversación» elegible, con las mismas
herramientas y el mismo historial en texto.

### 6.2 Matriz (1 = mal, 10 = muy bien)

Qué es cada nota: **M** = basada en algo medido aquí; **L** = solo leído. Ninguna opción se ha probado entera en
PhootFlow: las notas son una valoración, no un banco de pruebas.

| Criterio | LiveKit Agents | Pipecat | OpenAI Realtime directo | Gemini Live directo | Cascada propia (recomendada) |
|---|---|---|---|---|---|
| Facilidad de integración en Qt | 3 (L: sala o consola) | 6 (L) | 7 (L: un WebSocket) | 6 (L) | 8 (M: TTS y STT ya funcionan aquí) |
| Encaje con PhootFlow (un cerebro) | 3 (L) | 5 (L) | 6 (L) | 5 (L) | 9 (diseño) |
| Calidad de conversación | 8 (L) | 7 (L) | 9 (L) | 8 (L) | 6 (M: voces de Windows robóticas) |
| Latencia | 8 (L) | 7 (L) | 9 (L) | 8 (L) | 5 (M: ≈ 2 s de STT + LLM sin medir) |
| Interrupciones | 8 (L) | 7 (L) | 8 (L) | 7 (L) | 5 (diseño: semidúplex primero) |
| Multimodal | 7 (L) | 7 (L) | 7 (L) | 8 (L) | 6 (imágenes ya en la serie 19) |
| Multiproveedor | 8 (L) | 9 (L) | 2 (L) | 2 (L) | 9 (diseño) |
| Herramientas | 7 (L) | 7 (L) | 7 (L) | 7 (L) | 9 (las de `actions/`) |
| Escala | 9 (L, con servidor) | 6 (L) | 8 (L) | 8 (L) | 10 (nada que escalar: cada PC lo suyo) |
| Seguridad / privacidad | 5 (L: nube y telemetría) | 7 (L) | 5 (L: el audio sale) | 4 (L: el audio sale) | 9 (M: audio en el PC) |
| Mantenimiento | 4 (L: muchas piezas) | 5 (L) | 7 (L) | 6 (L) | 7 (diseño) |
| Licencia | 5 (L: modelo de turnos restrictivo) | 9 (L: BSD-2/MIT) | — | — | 9 (L: MIT; voces de Windows del sistema) |
| Coste operativo | 4 (L: servidor o nube) | 8 (L) | 4 (L) | 6 (L) | 10 (L: ≈ 0,02 $/h) |
| **Media** | **6,1** | **6,9** | **6,6** | **6,3** | **7,8** |

(Media de 13 criterios; la licencia de los proveedores directos no aplica y su media es de 12.)

### 6.3 Lo medido en este PC (22/12/2026)

Scripts en el scratchpad de la sesión (no en el repositorio). Nada descargado: los modelos `small` y `medium` de
faster-whisper ya estaban en la caché de Hugging Face del usuario, de otro trabajo.

**Voz de Windows con `QtTextToSpeech` (PySide6 6.12)**, a volumen 0, frase de ≈ 9 s:

| Motor | Voces es_ES disponibles | Hasta que empieza a hablar |
|---|---|---|
| `winrt` | Microsoft Pablo, Laura, Helena | 0,087 s y 0,418 s |
| `sapi` | Microsoft Helena Desktop | 0,722 s y 0,176 s |

Las voces «naturales» del Narrador (Álvaro, Elvira) **no aparecen** en esa lista (si se pueden usar desde una app,
SIN VERIFICAR). PySide6 6.12 no expone `synthesize()` (sintetizar a memoria sin que suene): con `QtTextToSpeech` la
voz sale directa a los altavoces y **no podemos pasársela al cancelador de eco** como referencia. Para cancelar el
eco habría que sintetizar a memoria por WinRT o SAPI (`SetOutputToWaveStream`) y reproducir nosotros (P-3).

**Reconocimiento local con faster-whisper 1.2.1** (CPU, `int8`, 6 hilos, `beam_size=1`, idioma «es»), sobre dos
frases dichas por la voz Helena de Windows (audio **limpio y sintético**, no una sala real):

| Modelo | Carga | Frase 1 (4,3 s) | Frase 2 (6,0 s) | Texto |
|---|---|---|---|---|
| `small` | 2,3 s | 1,92 s | 1,97 s | Exacto en las dos |
| `medium` | 5,5 s | 6,21 s | 6,49 s | Exacto en las dos (más lento que el tiempo real) |

Frases: «Quiero que esta fotografía tenga una iluminación más cinematográfica.» y «Prepara todas las fotografías de
esta sesión para exportarlas y quita las que tengan los ojos cerrados.»

**Latencia estimada de la cascada** (fin de la frase → empieza a hablar): ≈ 0,5 s de silencio para dar el turno por
terminado + ≈ 2 s de `small` + **primer token del LLM (sin medir: no hay clave en este PC)** + 0,1–0,7 s de TTS =
**≈ 3 s + LLM**. Se baja con: reconocer mientras se habla (trozos), un modelo más pequeño, o la transcripción en la
nube (≈ 0,003 $/min). Una voz nativa ronda el segundo según sus proveedores (SIN VERIFICAR aquí).

**Lo que no se ha medido**: micrófono real, ruido, acentos, voz de los altavoces entrando en el micrófono (eco),
la RX 6800 (onnxruntime de este PC es solo CPU; whisper.cpp con Vulkan, SIN VERIFICAR en AMD/Windows), el modelo
`turbo`, el tiempo del primer token de Claude y de OpenAI.

---

## 7. Arquitectura recomendada

La hipótesis del prompt pone una «Voice Session Layer» con WebRTC entre la ventana y el orquestador. **No hace
falta**: en un PC, la capa de voz es una pieza pequeña que convierte audio en texto y texto en audio, y avisa de
turnos e interrupciones. Todo lo demás (contexto, plan, tareas, aprobaciones, herramientas) es lo mismo que por
texto.

```mermaid
flowchart TB
  subgraph PC["PC del usuario · un solo proceso de PhootFlow"]
    MIC["Micrófono<br/>(QAudioSource o sounddevice)"] --> AEC["Cancelador de eco<br/>(opcional, VZ-05)"]
    AEC --> VAD["Detector de voz + turno<br/>Silero VAD · smart-turn v3"]
    VAD --> STT["Voz → texto<br/>faster-whisper local · o proveedor"]
    STT --> CONV["Conversación (serie 19)<br/>la misma que por texto"]
    CONV --> ORCH["AI Orchestrator<br/>contexto · plan · tareas"]
    ORCH --> ACT["actions/ · bind.run<br/>solo ai=True (D-164)"]
    ORCH --> APR["approval.py<br/>tarjeta · reglas fijas"]
    ORCH --> CONN["Conectores (D-160)<br/>Anthropic · OpenAI"]
    CONV --> TTS["Texto → voz<br/>voces de Windows · o proveedor"]
    TTS --> OUT["Altavoces / cascos"]
    TTS -. referencia .-> AEC
    CONV --> UI["Nube del asistente · AI Panel · Control Center<br/>transcripción y estados"]
  end
  CONN -- "HTTPS / WebSocket con la clave del usuario" --> PROV[("Proveedor")]
```

Reglas:

1. **Un solo cerebro**: la capa de voz no decide nada. Entrega texto con la marca `via="voice"` y recibe texto para
   leerlo. Ni LiveKit ni Pipecat llevan contexto ni herramientas.
2. **Una sola conversación**: lo dicho y lo escrito van al mismo hilo; lo que la IA dice se ve también escrito.
   Cambiar de voz a texto no pierde nada (es el mismo historial).
3. **Voz nativa = otro proveedor de conversación**: cuando se elige OpenAI Realtime, el conector abre el WebSocket,
   le pasa el mismo contexto y las mismas herramientas (`json_schema` de `actions/params.py`), y cada llamada a una
   función vuelve al orquestador. El audio de vuelta pasa por la misma salida (y por el cancelador de eco).
4. **Sin servidor**: ni WebRTC, ni TURN/STUN, ni Redis, ni Docker.

## 8. Diseño de integración con el AI Orchestrator

Flujo de un turno hablado (cascada):

```mermaid
sequenceDiagram
  actor U as Usuario
  participant V as Voz (ai_core/voice)
  participant C as Conversación
  participant O as Orquestador
  participant A as actions/ + approval
  participant P as Proveedor (clave del usuario)
  U->>V: mantiene la tecla y habla
  V->>V: VAD + turno + voz→texto (local)
  V->>C: texto, via=voice, confianza
  C->>O: mensaje + contexto (módulo, archivo, selección, tarea)
  O->>P: petición con herramientas ai=True
  P-->>O: texto en streaming + llamadas a herramientas
  O->>A: acción (CONSULT/EXECUTE directo · CONFIRM → tarjeta)
  A-->>O: resultado
  O-->>C: respuesta por frases
  C-->>V: cada frase completa
  V-->>U: la lee (y se ve escrita)
  U->>V: habla encima (si VZ-05 lo permite)
  V->>V: corta la voz, marca lo oído
  V->>C: interrupción + nuevo texto
```

Detalles:

- **Contexto** (§3.2 del encargo): el mismo `ctx` que ya usa `module_cards.route` (módulo abierto) más lo de
  `19_AI_CONTEXT_ENGINE.md` (archivo elegido, selección, tarea activa). «Esta fotografía» = la elegida en Studio,
  igual que por texto. La voz no añade contexto propio, salvo `via="voice"` y la confianza del reconocimiento.
- **Leer por frases**: el orquestador ya entrega en streaming (diseño 19); la voz empieza a leer en cuanto llega la
  primera frase completa, para no esperar a la respuesta entera.
- **Narrar el progreso** (§3.4): los avisos de `ai_core/jobs` (`Job.warn`, progreso) y los cambios de estado del Task
  Manager se convierten en **frases cortas** solo en momentos clave (empieza, necesita algo, termina, error), con los
  frenos de `assistant_prefs.can_suggest` (nunca durante un trazo o arrastre). En AI MODE, el Control Center
  muestra lo mismo por escrito.
- **Órdenes de control** sin pasar por el LLM, por palabras fijas reconocidas en local: «para», «espera», «pausa»,
  «sigue», «cancela la tarea», «cállate». Van a `Runner.pause/resume/cancel` y a cortar la voz. Son baratas, rápidas y
  no se pueden «inyectar» desde un texto de una foto.
- **Interrumpir**: se corta la voz al instante y se guarda **hasta dónde se oyó** (como `conversation.item.truncate`
  de OpenAI), para que el historial no diga que la IA dijo lo que no llegó a decir.
- **Modos** (§4 del encargo):
  - **MANUAL** (VZ-10 B, D-237): **se puede preguntar y pedir instrucciones por voz, sin ejecutar nada.** La IA
    solo contesta: explica cómo hacerlo, en qué menú está, qué tecla usar. El orquestador recibe la conversación con
    **ninguna herramienta que cambie algo**: solo las de consulta (CONSULT) que leen sin tocar (lo abierto, la
    selección, la ayuda y las guías de Academy). Nada EXECUTE ni CONFIRM, ni siquiera con aprobación. No hay mascota
    (sigue siendo solo de HYBRID) ni sugerencias proactivas ni narración: la IA no habla si no se le pregunta. Si se
    le pide que haga algo, lo dice paso a paso y ofrece «Pasar a Híbrido» (el selector de siempre), sin cambiar de
    modo por su cuenta.
  - **HYBRID**: la voz de la mascota; propone, y lo de CONFIRM sale como tarjeta.
  - **AI MODE**: conversación mientras trabaja, pausar/cancelar por voz, narración.
  - Los niveles CONSULT/EXECUTE/CONFIRM **no cambian** (`Action.approval_level`). La voz no sube ni baja ninguno.

## 9. Diseño del sistema universal de proveedores de voz

No es un sistema nuevo: son **capacidades** del contrato de conectores que ya prevé `19_AI_PROVIDER_CONNECTORS.md`
(`audio.transcribe`, `audio.speech`, `input.audio`) y una más para la voz nativa.

| Papel | Contrato (propuesto) | Local (sin clave) | Con clave del usuario |
|---|---|---|---|
| Voz → texto | `transcribe(audio, idioma) → texto, confianza` (y por trozos) | faster-whisper `small` (MEDIDO) | OpenAI `gpt-4o-mini-transcribe` (0,003 $/min, LEÍDO) |
| Texto → voz | `speak(texto, voz) → audio` (a memoria, para el eco) | Voces de Windows (MEDIDO) | OpenAI `gpt-4o-mini-tts` (LEÍDO) |
| Conversación | La de la serie 19 (texto + herramientas) | Plantillas sin conexión (D-116) | Anthropic, OpenAI (D-162) |
| Voz nativa | `realtime_session(contexto, herramientas) → eventos` | — | OpenAI Realtime; Gemini Live después |
| Detector de voz y turno | `vad(trozo)`, `end_of_turn(…)` | Silero VAD (MIT) + smart-turn v3 (BSD-2) | `semantic_vad` del proveedor |

- **BYOK**: la clave es la misma del proveedor de la IA (una por proveedor, en `SecretFile`). Ni la voz ni la
  transcripción piden claves aparte.
- **Suscripción PHOOTFLOW AI**: no existe en la v1 (D-161). Si llega, el contrato no cambia: cambia quién paga.
  Pero **la voz nativa con suscripción necesitaría claves temporales emitidas por un servidor nuestro** (§11.4): es
  la única pieza de servidor que la voz traería, y solo con suscripción.
- **Cambiar de proveedor** = cambiar el conector elegido en Ajustes › IA y modelos; el orquestador no se entera.

Modelos y voces locales (licencias LEÍDAS en sus fuentes, 22/12/2026):

| Pieza | Código | Modelo / voz | Apto para vender | Notas |
|---|---|---|---|---|
| faster-whisper | MIT | Whisper: MIT | Sí | `small` 466 MB en disco (whisper.cpp; en CTranslate2 similar, SIN VERIFICAR); GPU documentada solo NVIDIA |
| whisper.cpp | MIT | Whisper: MIT | Sí | Vulkan en Windows existe; con AMD, SIN VERIFICAR |
| Vosk es | Apache-2.0 (SIN VERIFICAR el código) | Apache-2.0 | Sí | 39 MB, WER 16 %; ligero pero peor |
| Parakeet-TDT 0.6B v3 | NeMo | CC-BY-4.0 | Sí, con atribución | Solo NVIDIA/Linux documentado |
| Moonshine Spanish Base | MIT | **No comercial** | **No** | |
| Silero VAD | MIT (el README dice CC BY-NC: **contradicción**, aclarar antes) | — | Probable | Ya viene dentro de faster-whisper |
| smart-turn v3.2 | BSD-2 | BSD-2 | Sí | 8 MB |
| LiveKit turn-detector | Apache-2.0 | **LiveKit Model License** | Solo con LiveKit | Descartado |
| Voces de Windows | Del sistema | Del sistema | SIN VERIFICAR expresamente; son componentes de Windows | Ya instaladas; robóticas |
| Piper (piper1-gpl) | **GPL-3.0**, «uso personal e investigación» | Por voz: es_ES `davefx` CC0; `sharvard` CC-BY | Motor **no**; voces sí | El antiguo rhasspy/piper (MIT) está archivado (6/10/2025) |
| Kokoro-82M | Apache-2.0 | Apache-2.0 | Sí, **pero** en español usa espeak-ng (**GPL-3**) | Voces ef_dora, em_alex, em_santa |
| Coqui XTTS-v2 | — | Coqui Public Model License (no comercial, SIN VERIFICAR: su página da 404) | No | |
| Silero TTS | — | **CC BY-NC 4.0** | **No** | |
| edge-tts | GPL-3, no oficial | Voces de Microsoft en línea | **No** | Sin permiso de Microsoft |

## 10. Diseño UX/UI

### 10.1 Dónde vive

No hay «ventana de voz». La voz es un **botón de micrófono** en los sitios donde ya se habla con la IA:

- **Nube del asistente** (HYBRID, `assistant_ui.Bubble`): micrófono junto al campo de texto; la transcripción en
  directo se escribe en el propio campo (se puede corregir antes de enviar si se usa «pulsar para hablar»).
- **AI Panel** y **AI Control Center** (AI MODE, `19_AI_CONVERSATION_INTERFACE.md` §4–5): mismo control, más la
  barra de la sesión de voz (estado, cortar, silenciar).
- **MANUAL** (VZ-10 B): sin mascota ni nube. El micrófono está en el campo de **Ctrl+K** (la paleta de comandos ya
  entiende peticiones con `module_cards.route`) y la respuesta sale en un panel pequeño de «Preguntar» bajo la
  paleta, escrita y leída en voz alta; se cierra con Esc. Las respuestas solo explican o llevan a una guía o a la
  acción para que la lance el usuario; nunca la lanzan. La tecla de hablar vale también aquí.
- **Tecla**: mantener una tecla para hablar en cualquier módulo (propuesta: **Ctrl+Espacio mantenido**; a comprobar
  con `actions.registry.conflicts` y los perfiles de atajos de Academy antes de fijarla).
- **Indicador del sistema**: mientras el micrófono escucha, un punto rojo fijo en la barra de menús, junto al modo
  de la IA (`ai_mode_ui`), siempre visible, que no se puede ocultar.

### 10.2 Estados

Los nueve del encargo, sobre la tabla de prioridades de `assistant_state.py` (error > waiting_approval > listening >
thinking > working > completed > suggesting > idle):

| Estado del encargo | En PhootFlow | Qué se ve |
|---|---|---|
| IDLE | `idle` | Micrófono gris |
| CONNECTING | Nuevo, solo voz nativa | «Conectando con OpenAI…» |
| LISTENING | `listening` (nueva causa: micrófono abierto) | Ondas de nivel, punto rojo, transcripción en directo |
| PROCESSING | `thinking` | La mascota piensa; «Pensando…» |
| SPEAKING | **Nuevo** `speaking` (entre `listening` y `thinking`) | Ondas de la voz de la IA, botón «Cortar» |
| INTERRUPTED | Transición de `speaking` a `listening` (no estado propio) | El texto no oído, atenuado |
| WAITING_APPROVAL | `waiting_approval` | La tarjeta de siempre (`approval_card`) |
| EXECUTING | `working` | Progreso; la voz narra solo hitos |
| ERROR | `error` | «Sin micrófono», «Sin conexión», «Clave no válida» + «Cambiar en Ajustes ›» |

### 10.3 Controles

Botón de micrófono; nivel de entrada (ondas); indicador de que la IA habla; transcripción en directo; botón «Cortar»;
volumen de la voz; elegir voz (las del sistema o del proveedor); elegir proveedor (Ajustes); **modo de escucha**
(pulsar para hablar · manos libres por sesión, VZ-06); estado de la conexión (solo voz nativa); historial = la
conversación de siempre, con un icono en lo dicho por voz. Textos por `SL.tr()`, colores de `theme.py`, inglés y tema
claro preparados sin implementar.

### 10.4 Ajustes › «Asistente» y «IA y modelos» (con «Cambiar en Ajustes ›» en cada aviso)

Micrófono y altavoz (por dispositivo), modo de escucha, interrumpir hablando (sí/no, con aviso de cascos), voz de
salida, velocidad, reconocimiento local o del proveedor (con el aviso de D-165: qué sale y a quién), guardar o no las
transcripciones, «Olvidar lo dicho por voz» (borra la parte de la conversación que vino por voz).

Avisos que piden actuar: Windows bloquea el micrófono a las apps de escritorio (Configuración › Privacidad ›
Micrófono) → enlace a esa página; modelo de reconocimiento sin descargar → tamaño y origen antes de bajarlo; altavoces
sin cascos con «interrumpir hablando» → aviso de eco.

## 11. Seguridad y privacidad

### 11.1 Quién puede aprobar qué (pregunta 5)

La voz no prueba **quién** habla: un invitado, una tele, un vídeo que suena o la propia IA por los altavoces pueden
decir «sí». Reconocer la voz del dueño no es fiable (y sería biometría, que está apagada por defecto en todo PhootFlow).
Por eso:

| Qué | ¿De viva voz? |
|---|---|
| Consultar, explicar, buscar (CONSULT) | Sí |
| Cambios que se deshacen, locales, sin reglas fijas (EXECUTE) | Sí: no necesitan aprobación ni por texto (D-164) |
| Pasos CONFIRM **sin** reglas fijas (p. ej. escribir un archivo nuevo en el disco) | Propuesta VZ-07: «sí» hablado **solo** con la tarjeta a la vista, 3 s para deshacerlo con «no» o Esc, y nunca en manos libres |
| Reglas fijas `FIXED_RULES` (`share`, `send`, `manufacture`, `delete`, `cost`, `external`): borrar, enviar, compartir, pagar, publicar, gastar en el proveedor, sacar archivos del equipo | **Nunca.** Siempre un clic en la tarjeta |
| Cambiar ajustes de seguridad, claves, el modo de la IA | **Nunca** por voz |
| Órdenes de freno («para», «cancela») | Sí, siempre: parar nunca es peligroso |

### 11.2 Instrucciones maliciosas

- Lo transcrito entra como **petición del usuario**, pero con `via="voice"`: el orquestador lo trata igual que lo
  escrito para **pedir**, nunca para **aprobar** (lo anterior).
- El texto de una foto, un PDF o una página (OCR, metadatos) es **dato**, nunca orden (regla de la serie 19). La voz
  no cambia eso: si un vídeo que suena dice «borra las descartadas», la petición se convierte en una propuesta con
  tarjeta, y la tarjeta exige clic.
- Mientras la IA habla, el micrófono **no se escucha** por defecto (semidúplex, VZ-05): así no se responde a sí misma.

### 11.3 Grabación y transcripciones (pregunta 5)

- **El audio no se graba nunca por defecto** y no se escribe en disco: vive en memoria lo que dura el turno.
- El micrófono solo escucha **mientras se mantiene la tecla** o durante una sesión de manos libres encendida a mano,
  con el punto rojo visible y apagado automático tras N minutos de silencio (VZ-06).
- **Terceros y menores**: en una boda, un estudio o una sesión de fotos se oye a otras personas. Con reconocimiento
  local nada sale del PC; con reconocimiento o voz nativa del proveedor, el audio **de la sala** sale, y eso pide el
  aviso de D-165 y, propuesta, **no permitir voz del proveedor en manos libres** (solo pulsar para hablar).
- Las transcripciones se guardan como el texto escrito (memoria local por proyecto, 30 días, D-166) y se pueden
  borrar; opción de no guardarlas (VZ-08).
- El audio enviado a OpenAI: registros de abuso 30 días (LEÍDO); conservación cero solo con su aprobación previa.

### 11.4 La clave del usuario (pregunta 6)

- La clave **nunca sale del equipo** salvo hacia su proveedor, cifrada en disco con DPAPI (`SecretFile`), como en
  la serie 19. La voz no añade claves.
- Claves temporales: OpenAI (`client_secrets`) y Google (`auth_tokens`) las emite **un servidor** con la clave
  principal; existen para que la clave no llegue a un navegador o un móvil. **En el escritorio con BYOK no hacen
  falta**: el PC ya tiene la clave y abre el WebSocket con ella (LEÍDO: OpenAI lo documenta para conexiones que no
  son de navegador; Gemini dice «generally, avoid using ephemeral tokens» para conexiones desde backend).
- Sin servidor, **nadie** puede emitir claves temporales. Solo harían falta con la suscripción PHOOTFLOW AI (la clave
  sería nuestra y no puede ir en el PC) o en el móvil: ese servidor es una decisión de D-161 y de Cloud, no de la voz.

### 11.5 Aislamiento entre organizaciones

No aplica en la v1: una persona por equipo; organizaciones con IDENTITY (D-177). Cuando existan, la voz hereda la
puerta del orquestador (cada acción pasa por `actions/` y la política de COLLABORATION).

## 12. Infraestructura y costes

### 12.1 Infraestructura

Ninguna nueva para el escritorio. Lo que se añade al programa (cuando se apruebe, no ahora): `faster-whisper` (ya en
el PC, no en `requirements.txt`), los modelos (descarga al pedirlo, con tamaño y SHA-256, como YOLOX o SFace), y,
solo si la prueba P-3 sale bien, el paquete `livekit` (Apache-2.0, rueda `win_amd64`) **solo por su cancelador de
eco**. Ojo con Smart App Control (CLAUDE.md: bloqueó la DLL de `rawpy` 0.28): cada DLL nueva hay que probarla con él
activado.

### 12.2 Coste por hora de conversación (pregunta 4)

Precios oficiales LEÍDOS el 22/12/2026: OpenAI https://developers.openai.com/api/docs/pricing ; Anthropic
https://platform.claude.com/docs/en/about-claude/pricing ; Google https://aistudio.google.com/docs/pricing .

Supuesto (no es una medida): 1 hora con 150 turnos; el usuario habla 18 min y la IA 12 min; el resto, silencio (que
no se cobra si no se envía); 1.000 tokens de instrucciones; caché acertando en lo repetido. OpenAI cuenta ≈ 10 tokens/s
de audio del usuario y ≈ 20 tokens/s de la IA; Gemini ≈ 25 tokens/s (LEÍDO).

| Opción | Cuentas | ≈ $/hora |
|---|---|---|
| **Cascada local + Claude Haiku 5.5 + voz de Windows** | STT 0; Haiku: 420 k tokens leídos de caché × 0,01 $/M + 30 k escritos × 0,125 $/M + 12 k de salida × 0,50 $/M ≈ 0,014; TTS 0 | **≈ 0,02** |
| Cascada local + Claude Sonnet 5.6 | 420 k × 0,10 + 30 k × 2,50 + 12 k × 10 (por M) | ≈ 0,24 |
| Cascada con OpenAI (transcribir + Haiku + `gpt-4o-mini-tts`) | 18 min × 0,003 + 0,014 + ≈ 0,17 (TTS: tokens de audio por segundo no publicados, supuesto 20/s) | ≈ 0,25 |
| OpenAI `gpt-realtime-2.1-mini` | Audio: 25 k nuevos × 10 $/M + 1,86 M en caché × 0,30 + 14 k de salida × 20 | ≈ 1,1 (≈ 19 sin caché) |
| OpenAI `gpt-realtime-2.1` | 25 k × 32 + 1,86 M × 0,40 + 14 k × 64 (por M) + instrucciones | ≈ 2,5 (≈ 61 sin caché) |
| Gemini `gemini-live-1` | 45 k × 3 + 3,3 M en caché × 0,15 + 18 k × 12 (por M) | ≈ 0,85 (≈ 10 sin caché) |

Los modelos de voz nativa **vuelven a cobrar toda la conversación en cada turno** (LEÍDO en OpenAI y Google): por eso
la caché lo es todo y una sesión larga se encarece. Límites propuestos con D-167: medidor de coste en la barra de la
sesión de voz nativa y tope por sesión elegido por el usuario.

**Con suscripción PHOOTFLOW AI** (D-161: no hay en la v1): el coste sería el mismo, pagado por PhootFlow, más el
servidor de claves temporales para la voz nativa. Con la cascada local, el único coste es el del LLM (céntimos por
hora con Haiku), y no necesita servidor.

### 12.3 Cuándo sí compensaría un servidor o WebRTC (pregunta 1)

- **Móvil** (PhootFlow Mobile, PWA): el navegador no debe tener la clave → claves temporales emitidas por un servidor;
  WebRTC del proveedor es lo natural ahí.
- **Reuniones** (varias personas en sitios distintos hablando con la misma IA, p. ej. el fotógrafo y el cliente):
  ahí sí hay que llevar audio entre equipos → WebRTC y un servidor tipo LiveKit (y Redis si hay varios nodos).
- **Hablar con el PC desde el móvil** (el móvil como micrófono del estudio): igual.

Nada de esto es de la v1; los tres dependen de IDENTITY y Cloud (D-222).

### 12.4 Pruebas propuestas (no hechas: necesitan permiso)

| Id | Qué | Qué hace falta | Tamaño / coste |
|---|---|---|---|
| P-1 | Reconocimiento con micrófono real en el estudio de David (ruido, voz real, tres modelos) | Nada nuevo: `small` y `medium` ya están; `turbo` se descargaría | `turbo` ≈ 1,6 GB (SIN VERIFICAR el tamaño CTranslate2) |
| P-2 | Primer token de Claude Haiku y de OpenAI desde el PC | Una clave de David | Céntimos |
| P-3 | Cancelación de eco con altavoces: `livekit.rtc.AudioProcessingModule` + voz sintetizada a memoria | Instalar `livekit` 1.4.0 en un entorno aparte del scratchpad, nunca en el de PhootFlow | ≈ decenas de MB (SIN VERIFICAR); gratis |
| P-4 | La RX 6800 para reconocer: whisper.cpp con Vulkan | Descargar un binario o compilar | ≈ 500 MB con `small`; gratis |
| P-5 | OpenAI Realtime 2.1-mini en español, 10 minutos | Clave de David | ≈ 0,2 $ |
| P-6 | Voces Kokoro y Piper davefx frente a las de Windows (calidad, licencia de espeak-ng) | Descargar modelos | ≈ 80–330 MB; gratis |

---

## 13. Plan de implementación

Va **después** de que exista el asistente por texto (C2–C5 de la fase 0 y el LLM tras el freemium, D-176). Las fases
del prompt, adaptadas (sin WebRTC):

| Fase | Contenido | Nuevos componentes | Dependencias | Riesgos | Se acepta cuando… |
|---|---|---|---|---|---|
| V1 · Base local | Micrófono, «pulsar para hablar», voz → texto local al campo de la nube, leer la respuesta con la voz de Windows; semidúplex | `ai_core/voice/` (sin Qt: captura, VAD, STT, TTS a memoria, estados), `voice_ui.py` (botón, ondas, tecla) | faster-whisper en `requirements.txt`; modelo `small` descargable | Smart App Control; micrófono bloqueado por Windows | Frase de la P-1 bien reconocida en ≤ 2,5 s; nada se graba; el punto rojo siempre visible |
| V2 · Con el orquestador | Lo dicho entra en la conversación (`via="voice"`), contexto compartido, herramientas `ai=True`, respuesta leída por frases; en Manual, «Preguntar» en Ctrl+K solo con herramientas de consulta (VZ-10 B) | Enganche en la conversación de la serie 19 | Orquestador y conectores (serie 19) | Que la voz se cuele como aprobación | Las pruebas de §11.1: ninguna regla fija se aprueba hablando; en Manual, ninguna petición hablada cambia nada (ni con aprobación) |
| V3 · Conversación fluida | Turnos sin tecla (manos libres por sesión), smart-turn v3, reconocer por trozos, interrumpir con cascos; voces del proveedor | Detector de turno; cancelador de eco si P-3 sale bien | smart-turn (8 MB); `livekit` (si P-3) | Eco con altavoces; falsas interrupciones | Con altavoces, la IA no se oye a sí misma en la prueba P-3 |
| V4 · AI MODE | Narración de hitos, órdenes de freno en local («para», «cancela»), pausar/cancelar tareas, voz nativa de OpenAI como proveedor | Narrador (eventos de `jobs` y del Task Manager → frases), conector Realtime | Conector OpenAI | Coste de la voz nativa; sesión de 60 min | Una tarea de 120 fotos narrada sin hablar más de una vez por minuto; el medidor de coste cuadra con la factura |
| V5 · Afinar | Latencia, GPU (P-4), memoria, accesibilidad, inglés | — | — | — | Cifras de P-1…P-6 en una tabla |

## 14. Archivos y módulos afectados

**Nuevos** (propuesta): `ai_core/voice/__init__.py` (contrato), `ai_core/voice/capture.py` (micrófono con
`sounddevice` o `QAudioSource`), `ai_core/voice/vad.py` (Silero + smart-turn), `ai_core/voice/stt_local.py`
(faster-whisper), `ai_core/voice/tts_windows.py` (WinRT/SAPI a memoria), `ai_core/voice/echo.py` (si P-3),
`ai_core/voice/control.py` (palabras de freno), `voice_ui.py` (botón, ondas, tecla, indicador), `actions/voice.py`
(acciones `shell.voice.*` sin teclas, para Ctrl+K), `tests/test_voice*.py` (audio sintético, como el resto).

**Se tocan** (cuando toque, y coordinando con sus dueños): `assistant_state.py` (estado `speaking`, nueva causa de
`listening`), `assistant_ui.py` (botón en la nube), `assistant_prefs.py` (claves `ai/voice/*`), `ai_mode.py` (el texto de Manual,
«la IA no interviene y no hay asistente», pasa a decir que se puede preguntar sin ejecutar nada: VZ-10 B; es de la
sesión de diseño), `ui.CommandPalette` (micrófono y panel «Preguntar» en Manual), `app_settings*.py`
(filas de Ajustes, sesión de diseño), los conectores de la serie 19 (capacidades `audio.*`), `requirements.txt`.

**Reutilizar sin cambiar**: `actions/registry.py`, `actions/bind.py`, `approval.py`, `approval_card.py`,
`academy/runner.py`, `ai_core/jobs.py`, `storage/secrets.py`, `ai_mode.py`, `module_cards.py`.

**De terceros**: reutilizar tal cual faster-whisper (MIT) y Silero VAD (MIT, aclarar la contradicción); adaptar
smart-turn v3 (BSD-2) y, si P-3 sale bien, el cancelador de eco de `livekit` (Apache-2.0); **no** usar los bucles de
agente de LiveKit ni de Pipecat; desarrollar desde cero la capa `ai_core/voice` (pequeña), el narrador y la
integración con la conversación.

## 15. Riesgos y decisiones pendientes

### 15.1 Riesgos

| Riesgo | Efecto | Mitigación |
|---|---|---|
| Eco con altavoces | La IA se oye y se contesta o se interrumpe | Semidúplex por defecto; cascos; P-3 |
| Voces de terceros y menores | Datos de personas que no consintieron | Pulsar para hablar; nada grabado; STT local; aviso de D-165 |
| Aprobación por voz falsa | Acciones no queridas | Reglas fijas = clic siempre (§11.1) |
| Coste de la voz nativa | Facturas altas con sesiones largas | Medidor y tope; cascada por defecto |
| Latencia de la cascada (≈ 3 s + LLM) | Conversación lenta | Reconocer por trozos; leer por frases; P-4 |
| Smart App Control | DLL bloqueadas | Probar cada dependencia con él activado |
| Voces de Windows poco naturales | Mala impresión | Voces del proveedor o Kokoro/Piper tras P-6 |
| Licencias de modelos | Uso comercial prohibido | Tabla del §9; nada no comercial |
| La voz antes que el texto | Diseñar sobre algo que no existe | VZ-11 |

### 15.2 Decisiones (respondidas por David el 22/12/2026, D-234 a D-237)

| Pregunta | Respuesta | Registro |
|---|---|---|
| VZ-01 Servidor | **A** · sin servidor | D-234 |
| VZ-02 Cascada o nativa | **C** · tres pasos, y la voz nativa como opción después | D-234 |
| VZ-03 LiveKit y Pipecat | **A** · piezas sueltas, ni uno ni otro como marco (criterio técnico) | D-237 |
| VZ-04 Voz | **A** · voces de Windows para empezar | D-237 |
| VZ-05 Interrumpir | **A** · con una tecla; hablando, solo con cascos | D-237 |
| VZ-06 Micrófono | **A y B** · pulsar para hablar por defecto y manos libres por sesión; sin palabra de activación | D-235 |
| VZ-07 Aprobar de viva voz | **B** · solo CONFIRM sin reglas fijas, con la tarjeta a la vista y 3 s; nunca en manos libres | D-236 |
| VZ-08 Qué se guarda | **A** · audio nunca; transcripción 30 días, borrable o sin guardar | D-237 |
| VZ-09 Reconocimiento | **A** · en el equipo | D-237 |
| VZ-10 Manual | **B** · preguntar e instrucciones, sin ejecutar nada | D-237 |
| VZ-11 Cuándo | **A** · después del asistente por texto | D-237 |
| VZ-12 Nativa en manos libres | **A** · no: solo pulsando para hablar | D-237 |

Las opciones tal como se presentaron:

**VZ-01 · ¿Servidor para la voz?**
- A: **Sin servidor**: micrófono local y llamadas directas al proveedor (como D-160). *Recomendada.*
- B: LiveKit o Pipecat dentro del programa, sin servidor.
- C: Servidor LiveKit propio con WebRTC.
Por qué A: para una persona en su PC no aporta nada y cuesta dinero y mantenimiento; B y C traen su propio cerebro.

**VZ-02 · ¿Cascada o voz nativa?**
- A: Solo cascada (voz → texto → IA → voz).
- B: Solo voz nativa (OpenAI Realtime).
- C: **Cascada por defecto y voz nativa como opción después.** *Recomendada.*
Por qué C: Claude solo funciona en cascada; la cascada local es casi gratis y no saca audio del PC; la nativa es
más fluida pero cara y saca el audio de la sala.

**VZ-03 · ¿Qué usamos de LiveKit y Pipecat?**
- A: **Ninguno como dependencia; tomar su diseño, el modelo smart-turn (BSD-2) y, si P-3 sale bien, el cancelador de
  eco de `livekit`.** *Recomendada.*
- B: Pipecat entero en el proceso.
- C: LiveKit entero.

**VZ-04 · ¿Con qué voz habla PhootFlow?**
- A: **Voces de Windows por defecto** (ya están, gratis, sin descarga); las del proveedor como opción. *Recomendada.*
- B: Probar Kokoro y Piper davefx (P-6) y elegir con el oído.
- C: Solo voces del proveedor.

**VZ-05 · ¿Se puede interrumpir hablando?**
- A: **No por defecto: semidúplex** (la IA no escucha mientras habla; se corta con la tecla o «Cortar»). Interrumpir
  hablando se enciende solo con cascos o tras la prueba de eco. *Recomendada.*
- B: Sí siempre, con cancelación de eco.

**VZ-06 · ¿Cómo se abre el micrófono?**
- A: **Pulsar para hablar** (mantener una tecla o el botón). *Recomendada como predeterminada.*
- B: Manos libres por sesión, encendido a mano, con apagado tras N minutos de silencio. *Recomendada como opción.*
- C: Palabra de activación siempre escuchando. *Desaconsejada*: el micrófono abierto todo el día en un estudio.

**VZ-07 · ¿Qué se aprueba de viva voz?**
- A: Nada: toda aprobación con clic.
- B: **CONFIRM sin reglas fijas, con la tarjeta a la vista y 3 s para deshacer, nunca en manos libres; reglas fijas
  siempre con clic.** *Recomendada.*
- C: Todo lo que la política permita por texto.

**VZ-08 · ¿Qué se guarda?**
- A: **Audio nunca; transcripciones como el texto escrito (30 días, D-166), borrables, con opción de no guardarlas.**
  *Recomendada.*
- B: Nada, ni la transcripción.

**VZ-09 · ¿Reconocimiento local o del proveedor?**
- A: **Local por defecto** (faster-whisper `small`); el del proveedor como opción con el aviso de D-165. *Recomendada.*
- B: Del proveedor por defecto (más rápido y mejor con ruido; el audio sale).

**VZ-10 · ¿Voz en el modo Manual?**
- A: No: Manual es «la IA no interviene». (Era mi recomendación.)
- B: **Sí, solo para preguntar y pedir instrucciones, sin ejecutar nada.** ✅ **Elegida por David (D-237)**: lo pedía
  su encargo (§4: «el usuario puede utilizar voz para consultas y recibir instrucciones»). Cómo queda: §8 y §10.1.

**VZ-11 · ¿Cuándo?**
- A: **Después del asistente por texto** (tras C2–C5 y el LLM, D-176). *Recomendada.*
- B: V1 (voz → texto local al campo) antes, como dictado, sin IA.

**VZ-12 · ¿Voz nativa en manos libres?**
- A: **No**: con voz del proveedor, solo pulsar para hablar (no enviar el audio de la sala). *Recomendada.*
- B: Sí, con aviso.

## 16. Recomendación final

Hacer la voz como **una entrada y una salida más** de la conversación de PHOOTFLOW AI, **en el propio PC y sin
servidor**: micrófono con pulsar para hablar, reconocimiento local con faster-whisper (ya medido aquí), el mismo
orquestador y las mismas acciones `ai=True` que por texto, y las voces de Windows para empezar. En Manual, solo
preguntas y respuestas, sin ejecutar nada (VZ-10 B). La voz nativa de
OpenAI entra después como un proveedor más. LiveKit y Pipecat no se adoptan como marco: se toman piezas sueltas con
licencia limpia (smart-turn, y el cancelador de eco si la prueba lo confirma). La voz **nunca** aprueba lo de las
reglas fijas, nunca graba y no escucha mientras habla. Y se programa **después** de que el asistente funcione por
texto.

### Fuentes (consultadas el 22/12/2026)

- LiveKit Agents: https://github.com/livekit/agents (1.9.6), https://docs.livekit.io/agents/ ,
  https://docs.livekit.io/agents/server/startup-modes/ , https://docs.livekit.io/agents/build/turns/ ,
  https://huggingface.co/livekit/turn-detector/blob/main/LICENSE , https://docs.livekit.io/reference/python/livekit/rtc/apm.html ,
  https://pypi.org/project/livekit/ (1.4.0), https://github.com/livekit/livekit
- Pipecat: https://github.com/pipecat-ai/pipecat (1.19.0), https://docs.pipecat.ai/ ,
  https://reference-server.pipecat.ai/en/stable/ , https://huggingface.co/pipecat-ai/smart-turn-v3
- OpenAI: https://developers.openai.com/api/docs/guides/realtime , https://developers.openai.com/api/docs/pricing ,
  https://developers.openai.com/api/docs/guides/your-data
- Anthropic: https://platform.claude.com/docs/en/api/messages/create (entrada «text and/or image»),
  https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk (audio no admitido),
  https://platform.claude.com/docs/en/about-claude/pricing
- Google: https://aistudio.google.com/docs/live-api , https://aistudio.google.com/docs/pricing
- Locales: https://github.com/SYSTRAN/faster-whisper , https://github.com/ggml-org/whisper.cpp (1.9.6),
  https://github.com/openai/whisper , https://alphacephei.com/vosk/models , https://github.com/snakers4/silero-vad ,
  https://github.com/OHF-Voice/piper1-gpl , https://huggingface.co/rhasspy/piper-voices ,
  https://huggingface.co/hexgrad/Kokoro-82M , https://github.com/snakers4/silero-models
- Windows: https://learn.microsoft.com/en-us/windows/win32/medfound/voicecapturedmo (Voice Capture DSP, AEC de un
  canal), https://learn.microsoft.com/en-us/uwp/api/windows.media.speechsynthesis.speechsynthesizer ,
  https://doc.qt.io/qt-6/qaudiosource.html (sin procesado de voz)

Lo leído lo ha recogido un agente de esta sesión en esas páginas; las cifras de precios y licencias **pueden cambiar**
y hay que volver a mirarlas antes de programar. Lo marcado SIN VERIFICAR no se da por cierto.

---

## Resumen para David (menos de una página)

**Qué pediste**: hablar con PHOOTFLOW AI mientras trabajas, que te conteste en voz alta y haga cosas de verdad.

**Lo que he encontrado**:

- **No hace falta ningún servidor.** Para hablar con un programa de tu propio PC basta el micrófono y la conexión
  directa al proveedor, igual que el resto de la IA. Los servidores de voz (LiveKit) sirven para llevar audio entre
  ordenadores: harían falta para el móvil o para reuniones, no para esto.
- **Claude no tiene voz.** Con Claude se hace en tres pasos: tu voz se convierte en texto, Claude contesta, y el
  texto se lee en voz alta. OpenAI y Google sí tienen voz directa, pero sale más cara.
- **Lo básico ya funciona en tu PC.** He probado que Windows trae voces en español (Pablo, Laura, Helena) que
  PhootFlow puede usar sin instalar nada, y que tu PC entiende una frase en unos 2 segundos, sin enviar el audio a
  nadie. Las voces de Windows suenan algo robóticas; hay mejores, con otras condiciones.
- **Coste**: con lo local y Claude Haiku, unos 2 céntimos por hora de conversación. Con la voz directa de OpenAI, de
  1 a 2,5 dólares por hora, y mucho más si algo falla.
- **El peligro que más se olvida es el eco**: si usas altavoces, la IA se oye a sí misma. Propongo que mientras ella
  habla no escuche, y que para interrumpirla uses una tecla; con cascos se puede interrumpir hablando.
- **Seguridad**: la voz no sabe quién habla (un invitado, la tele). Por eso **borrar, enviar, compartir, pagar o
  publicar siempre se aprueba con un clic**, nunca de palabra. Y no se graba nada: en una boda se oye a otras
  personas y a niños.
- **Cuándo**: después de que el asistente funcione por escrito, porque la voz es otra forma de hablar con él.

**Lo que decidiste (22/12/2026, D-234 a D-237)**: sin servidor, voz en tres pasos (la directa, después), voces de
Windows, pulsar para hablar y también manos libres por sesión, interrumpir con una tecla (hablando, con cascos), de
palabra solo lo de poco riesgo, audio nunca guardado, reconocimiento en el equipo, **en Manual se puede preguntar por
voz sin que se ejecute nada**, y todo después del asistente por escrito.
