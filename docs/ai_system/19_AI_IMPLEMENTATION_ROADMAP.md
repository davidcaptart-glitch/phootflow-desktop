# 19 · Hoja de ruta del AI SYSTEM

Estado: **PROPUESTO** (22/12/2026). Nada de esto está hecho. El orden sigue las dependencias reales del código
(`19_AI_SYSTEM_AUDIT.md`), no el orden de los capítulos del prompt. Cuándo (D-176 A, aprobada, «Base técnica ya»): **la
fase 0 empieza ya**; el asistente con LLM y las cuotas van después del freemium. Las 21 decisiones están aprobadas.

Reglas de todas las fases: nada se presenta como hecho sin pruebas; cada función nueva lleva su aviso y su enlace a
Ajustes (`settings_link`); textos por `SL.tr()` y colores de `theme.py` (inglés y tema claro preparados, sin
implementar); nada de credenciales en el repositorio; la regla 0 manda.

## Fase 0 · Base técnica (empieza ya, D-176)
Sirve a la vez a Ctrl+K, a Academy, a INSIGHTS (18) y al historial (H1–H5). Sin llamadas a ningún proveedor.
Según D-176 incluye además, adelantados de fases posteriores: el **contrato de proveedores** (protocolo `Connector` y
tipos neutros, fase 4.1, sin conectores reales), las **claves cifradas** (`SecretFile` por proveedor, fase 4.2, sin
llamadas), **marcar las acciones `ai`** (campos opcionales de `Action` y primer lote, fase 1.1 y 1.3) y las
**plantillas sin conexión** (intérprete de plantillas, fase 2.2). Lo de abajo son los cimientos de `actions/`.
1. `actions/params.py`: el validador de parámetros de `academy/recipe.check_params`, compartido. `register` valida
   `Action.params`.
2. `actions/bind.run(action_id, params=None)` → resultado (`ToolResult` mínimo: ok, código, mensaje, efecto).
   Hoy devuelve bool y no acepta parámetros.
3. El oyente (`add_listener`) recibe también las teclas `via="host"` (Vector, Fashion, Flow) y los menús de Graphics.
   Las 3 acciones del Shell `via="host"` sin función se enlazan o se quitan.
4. Instalar `history/live` en el Shell (lo pide H2; hoy no se instala en ningún sitio).
5. Ayudante común de descarga de modelos (un bucle en lugar de 10; `app_settings.ensure_model` lo usa).
6. Pexels: la clave pasa a `storage.secrets.SecretFile`; lo hace la sesión que toque Graphics (reparto del coordinador).
**Aceptación.** `tests/test_actions.py` con parámetros y resultados; una prueba por módulo de que una acción de
tecla `host` llega al oyente; `history/live` registra un paso real de Graphics; las pruebas de siempre en verde.

## Fase 1 · Tool & Action Engine (sin proveedores)
Depende de la fase 0 y de AS-05 y AS-06.
1. Campos opcionales en `Action`: `ai`, `ai_doc`, `result`, `cost`, `external`, `approval`, `limits`.
2. `ai_system/tools.py`: `ToolEngine.call` en 9 pasos (existe → derecho (`gate`) → permitida (`ai=True`) →
   parámetros → aprobación → punto de control → ejecutar → resultado → auditoría). Reutiliza `Runner.apply` y los
   `RecipeHistory` de los 7 módulos.
3. Primer lote de `ai=True` (lectura y cambios que se deshacen) en Graphics, Studio y Events; los demás por lotes
   revisados.
4. `ai_system/approval.py` (CONSULT/EXECUTE/CONFIRM, listas fijas «siempre preguntar» y «nunca»).
5. `ai.db` con `ai_tool_call`, `ai_approval` y `ai_audit` (cadena de huellas).
**Aceptación.** Una acción sin `ai=True` no se ejecuta; `disk`/`destructive` piden confirmación siempre; deshacer
devuelve el documento al punto de control en los 7 módulos (con la vista real, como `test_academy_doitforme.py`).

## Fase 2 · HYBRID y AUTONOMOUS sin conexión (plantillas)
Depende de la fase 1 y de AS-14. Funciona en FREE y PAID sin clave.
1. Selector de modo en `MenuStrip.add_right` (`ai/mode` en QSettings): MANUAL / HYBRID / AUTONOMOUS. La primera vez se
   elige en la bienvenida, paso 2, junto al asistente, con HYBRID recomendado (D-172 C).
2. Intérprete de plantillas: el `W.search` de la bienvenida + recetas de Academy + `workspace_context.recommend`
   → plan (receta con `origin="ai"`, sin revisar).
3. `ai_system/runtime.py` = `Runner` extendido (dependencias, esperas, foco único, conflicto con la edición del
   usuario).
4. Panel IA con `fold_panel.Fold` y presentación del plan; «Guardar como receta».
5. Ajustes › «IA y modelos» (sección `ai` que ya existe): modo, aprobación, lo que sale del equipo, memoria.
**Aceptación.** Sin red: «prepara este diseño para DTF» da un plan con pasos reales del registro; MANUAL no muestra
nada de IA; cada paso que cambia algo se deshace.

## Fase 3 · Tareas y Control Center
Depende de la fase 2 y de AS-09, AS-10 y AS-16.
1. `ai_system/tasks.py`: estados, persistencia en `%APPDATA%\PhootFlow\ia\tareas\<id>\`, reintentos solo de lo
   transitorio, `step_key`, recuperación RUNNING→PAUSED al abrir.
2. Control Center como pantalla del Shell (como Library y Ajustes): tareas, aprobaciones pendientes, registro.
3. Cuotas desde el token (`entitlements`), si AS-10 = A.
**Aceptación.** Cerrar PhootFlow a mitad deja la tarea en pausa y se ofrece seguir; FREE no pasa de su cuota de
tareas a la vez.

## Fase 4 · Conectores BYOK (Anthropic y OpenAI)
Depende de la fase 3 y de AS-01, AS-02, AS-04, AS-07 y AS-20. **Bloqueada hasta que David decida AS-01 y AS-02.**
1. `ai_system/connectors/`: protocolo `Connector`, `ChatRequest`/`ChatResult` neutros.
2. Claves con `SecretFile` (`ia\claves\<proveedor>.bin`), comprobar, quitar, filtro de secretos en registros.
3. `anthropic` y `openai`: chat con herramientas y salida con esquema; errores normalizados; reintentos con espera.
4. Registro de modelos (lista de la API del proveedor en caché) y Router (restricciones duras → elección manual →
   automática → plantillas).
5. Usage Manager: medir tokens reales, avisos y límites del usuario.
6. Volver a verificar las APIs y los términos el día que se empiece (la matriz caduca).
**Aceptación.** Con una clave de prueba propia: un plan pedido en lenguaje natural sale con herramientas del registro
y no ejecuta nada sin pasar por el Approval Engine; con la red caída, vuelve a plantillas y lo dice; ningún registro
contiene una clave; una imagen sale con aviso, reducida y sin metadatos, y nunca una de un menor o una cara (D-165 B).

## Fase 4b · Generar imágenes en GRAPHICS y EDITS (D-175 B, aprobada)
Depende de la fase 4. Herramientas `graphics.ai.generate_image` y `edits.ai.generate_image` (nombres propuestos),
`external=True`, siempre CONFIRM por coste; el resultado entra como **elemento o capa nueva**, nunca sustituye un
original, con procedencia `.pfprov.json` + XMP DigitalSourceType (D-112). AI TO PRODUCTION sigue sin generativa
(D-106). Vídeo: solo cuando haya un proveedor verificado.
**Aceptación.** Ninguna herramienta generativa aparece fuera de GRAPHICS y EDITS; toda imagen generada lleva su
procedencia.

## Fase 5 · Asistente visual (HYBRID)
Depende de la fase 2 (no de la 4: funciona con plantillas) y de AS-11, AS-12 y AS-13.
1. Personaje como paquete de datos (estados, animaciones con transparencia, textos) y `ai_avoid_rects()` por vista.
2. 8 estados; OCULTO / A DEMANDA / PROACTIVO; en pantallas pequeñas, solo el panel.
3. Señales proactivas (encendidas por defecto, D-171 B) con los frenos: una cada 10 min por entorno, nunca durante un
   trazo, «No sugerir esto».
**Aceptación.** Nunca tapa lo elegido ni el lienzo activo; en MANUAL no aparece; se apaga del todo desde Ajustes.

## Fase 5b · Voz (D-234 a D-237, diseño en `20_AI_VOICE_INTERFACE.md`)
Va **detrás del asistente por texto** (VZ-11 A): depende de la fase 4 (conectores y conversación con un LLM) y, para la
voz de la mascota en HYBRID, de la fase 5. Sin servidor, sin WebRTC (VZ-01 A). Sub-fases V1–V5 del §13 del documento:
1. V1 · Base local: micrófono con pulsar para hablar y manos libres por sesión (VZ-06 A y B), voz → texto en el equipo
   con faster-whisper (VZ-09 A), voces de Windows (VZ-04 A), la IA no escucha mientras habla (VZ-05 A).
2. V2 · Con el orquestador: lo dicho entra en la misma conversación (`via="voice"`), mismas herramientas `ai=True`;
   en MANUAL, «Preguntar» en Ctrl+K solo con herramientas de consulta, sin ejecutar nada (VZ-10 B).
3. V3 · Turnos sin tecla (smart-turn v3), interrumpir hablando solo con cascos o con el cancelador de eco probado (P-3).
4. V4 · AI MODE: narrar hitos, «para»/«cancela» en local, y la voz nativa de OpenAI como proveedor elegible (VZ-02 C),
   solo pulsando para hablar (VZ-12 A), con medidor de coste.
5. V5 · Afinar (latencia, GPU, inglés).
**Aceptación.** Ninguna regla fija se aprueba de viva voz; un CONFIRM sin reglas fijas, solo con la tarjeta a la vista y
3 s para cancelar, nunca en manos libres (VZ-07 B); el audio no se guarda nunca y las transcripciones se pueden borrar o
no guardar (VZ-08 A); en MANUAL, ninguna petición hablada cambia nada.

## Fase 6 · Gemini y otros
Depende de la fase 4 y de AS-20. Gemini solo con clave de pago; compatible-OpenAI (servidores locales) después.

## Fase 7 · Colaboración desde la IA
**Bloqueada** por IDENTITY (D-22…D-41 sin código) y PhootFlow Cloud. La IA solo prepara: compartir, invitar y pedir
aprobación pasan por COLLABORATION, siempre con CONFIRM.

## Fase 8 · INSIGHTS
Depende del envío de INSIGHTS (FI-24, después del freemium). D-173 A, aprobada: eventos `ia.*` sin texto e informes
de FI-20 B con IA, con la clave de David sobre los agregados. Eventos `ia.*` en una versión nueva del
catálogo y del consentimiento.

## Fuera de la hoja de ruta por ahora
Suscripción y créditos PHOOTFLOW AI (D-161, «Ahora no»), claves de organización (D-177, «Más adelante»),
servidor MCP (D-179, «Más adelante»), LLM local.

## Dependencias en una línea
0 → 1 → 2 → 3 → 4 → 6; 2 → 5; 4 → 5b (la voz de la mascota, también 5); 4 + IDENTITY + Cloud → 7; INSIGHTS enviado → 8.
