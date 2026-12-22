# 19 · Decisiones del AI SYSTEM (AS-01…AS-21 = D-159…D-179)

Estado: **todas propuestas, decide David** (22/12/2026). Se presentan una a una por el coordinador. Numeración:
AS-nn = D-(158 + nn). Añadidas al registro (`docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`) como «Propuesta, decide David».

Decisiones previas que condicionan estas: D-49 (regla 0), D-105 (nube solo con la clave del usuario, nunca por
PhootFlow Cloud), D-106 (sin IA generativa en AI TO PRODUCTION), D-112 (procedencia), D-116 (PHOOTFLOW AI sin LLM en
fase 1; LLM «decisión aparte»), D-118 (derechos de función sin comprobar en la app), FI-02/FI-05 (FREE con 7 entornos
e IA local), FI-06 (workspaces solo sobre PAID), FI-12…FI-21 (INSIGHTS), FI-20 (IA de informes: «lo abierto» al 19).

| AS | D | Tema | Recomendación | Tipo |
|---|---|---|---|---|
| AS-01 | D-159 | ¿Modelo de lenguaje? | A: LLM externo con la clave del usuario (BYOK) + plantillas de siempre como respaldo | De David |
| AS-02 | D-160 | Por dónde van las llamadas | A: directas del escritorio al proveedor | De David |
| AS-03 | D-161 | Suscripción PHOOTFLOW AI (PhootFlow paga a los proveedores) | A: ahora no; solo diseño | De David |
| AS-04 | D-162 | Primeros proveedores | A: Anthropic y OpenAI a la vez; Gemini después | De David |
| AS-05 | D-163 | Base del Tool & Action Engine | A: ampliar el registro de acciones y el Runner de Academy | Técnica |
| AS-06 | D-164 | Qué puede hacer la IA sin preguntar | A: lista de permitidas + «cambios que se deshacen» | De David |
| AS-07 | D-165 | Qué sale del equipo | A: solo texto; imágenes preguntando cada vez | De David |
| AS-08 | D-166 | Memoria de conversaciones | A: local, 30 días, borrable | De David |
| AS-09 | D-167 | FREE vs PAID en la IA | A: limitar autonomía, no consultas; cifras después | De David |
| AS-10 | D-168 | Dónde se comprueban las cuotas de IA | A: en la app, desde el token | Técnica (toca D-118) |
| AS-11 | D-169 | Personaje del asistente | A: Pula en la v1; DIXI y MALL-E después; revisar MALL-E | De David |
| AS-12 | D-170 | Imágenes del personaje y animación | A: versión final de un ilustrador + animación con transparencia | De David |
| AS-13 | D-171 | Sugerencias proactivas | A: apagadas por defecto; asistente «a demanda» | De David |
| AS-14 | D-172 | Modo por defecto | A: HYBRID con el asistente a demanda | De David |
| AS-15 | D-173 | IA en INSIGHTS | A: eventos `ia.*` sin texto + IA de informes con la clave de David | De David |
| AS-16 | D-174 | Tareas en segundo plano | A: solo con PhootFlow abierto | De David |
| AS-17 | D-175 | Generar imágenes (y vídeo) con proveedores | A: no en la v1 | De David |
| AS-18 | D-176 | Cuándo entra en el plan | A: después del freemium; la fase 0 técnica puede adelantarse | De David |
| AS-19 | D-177 | Claves de organización | A: más adelante, con IDENTITY y Cloud | De David |
| AS-20 | D-178 | Términos de datos de los proveedores | A: excluir Gemini gratis en el EEE y proveedores que entrenen; revisión jurídica | De David ⚖ |
| AS-21 | D-179 | Exponer PhootFlow por MCP | A: más adelante | De David |

---

### AS-01 (D-159) · ¿Modelo de lenguaje?
**Contexto.** D-116 aprobó PHOOTFLOW AI con plantillas sobre el registro de acciones y dejó el LLM como «decisión
aparte». El prompt 19 pide conectar Claude, ChatGPT y Gemini. Hoy no hay ningún LLM en el código.
**Opciones.**
- **A.** LLM externo con la clave del propio usuario (BYOK). Las plantillas siguen siendo el modo sin conexión y sin
  clave, en FREE y en PAID.
- **B.** LLM local (varios GB por equipo, calidad limitada en español técnico; el 17 lo descartó).
- **C.** Sin LLM: solo plantillas (D-116 tal cual). Los tres modos existen, pero la IA solo entiende lo que esté en las
  listas.
**Recomendación: A.** Cumple el prompt sin coste para PhootFlow, sin servidor y con la regla 0. El modelo solo
**propone**: ejecutan las herramientas de PhootFlow.
**Consecuencias.** Conectores, Ajustes de claves, Approval Engine y Usage Manager. Sin clave, todo sigue igual que con
D-116.

### AS-02 (D-160) · Por dónde van las llamadas
**Contexto.** Regla 0 (D-49): PhootFlow no aloja archivos de clientes. D-105: la nube «solo opcional con la cuenta y
la clave del usuario, nunca por PhootFlow Cloud».
**Opciones.**
- **A.** Directas del escritorio al proveedor con la clave del usuario. PhootFlow no ve nada.
- **B.** Por un proxy de PhootFlow (Edge Function), que guardaría las claves o pondría las suyas.
**Recomendación: A.** Coherente con D-49 y D-105, sin coste de servidor y sin ser encargado del tratamiento. B solo
tiene sentido si se aprueba AS-03 B.
**Consecuencias.** Las aprobaciones de terceros y los créditos (si llegan) necesitarán Cloud aparte.

### AS-03 (D-161) · Suscripción PHOOTFLOW AI
**Contexto.** El prompt §5.2 pide estudiar créditos y cuotas pagadas a PhootFlow. Requiere que PhootFlow pague a los
proveedores y revenda el acceso. OpenAI prohíbe revender la cuenta y transferir claves (§3.1, §3.3(g)). Anthropic
prohíbe revender salvo aprobación expresa (D.4(a)). Verificado el 22/12/2026. Además, choca con D-105 y, si pasan
imágenes, con la regla 0.
**Opciones.**
- **A.** Ahora no: queda diseñada (`19_AI_COMMERCIAL_MODEL.md` §6) y se decide con los precios (D-84), con revisión
  jurídica y, si hace falta, un acuerdo con el proveedor.
- **B.** Sí, con proxy propio y solo texto (sin imágenes), créditos por organización.
- **C.** Nunca: solo BYOK.
**Recomendación: A.** Sin costes medidos no hay precio, y los términos de reventa hay que verlos con un abogado.

### AS-04 (D-162) · Primeros proveedores
**Contexto.** Los tres permiten herramientas y salida con esquema JSON (V). Gemini gratis no se puede usar en el EEE
(sus términos · V), y su API Interactions guarda datos por defecto.
**Opciones.**
- **A.** Anthropic y OpenAI a la vez (dos formatos distintos prueban la interfaz común desde el principio); Gemini
  después, con la comprobación de clave de pago.
- **B.** Solo uno al principio (el que David use).
- **C.** Los tres a la vez.
**Recomendación: A.**

### AS-05 (D-163) · Base del Tool & Action Engine (técnica)
**Contexto.** Hay 483 acciones con id, efecto, deshacer y derecho, y un ejecutor de recetas con puntos de control y
«Deshacer la receta» en los 7 módulos. Les faltan parámetros, resultado y que el oyente vea teclas `host` y menús.
**Opciones.**
- **A.** Ampliar `actions/` (campos opcionales `ai`, `ai_doc`, `result`, `external`, `params` con el validador de
  Academy) y extender `academy/runner.Runner` como runtime.
- **B.** Catálogo nuevo de herramientas de IA aparte.
**Recomendación: A.** Una sola fuente para teclado, menús, Ctrl+K, recetas, INSIGHTS, historial e IA. Corregir el
oyente sirve a la vez al 18 (contar acciones) y al historial (`history/live`, sin instalar).

### AS-06 (D-164) · Qué puede hacer la IA sin preguntar
**Opciones.**
- **A.** Solo las acciones marcadas `ai=True` (lista de permitidas, se abren por lotes revisados). Por defecto, sin
  preguntar solo «cambios que se deshacen». Siempre se pregunta: disco, destructivo, compartir, enviar, publicar,
  invitar, fabricar, coste. Nunca: licencias, pagos, claves, permisos, privacidad, borrar originales.
- **B.** Todas las acciones con `palette=True`, con las mismas confirmaciones.
- **C.** Solo CONSULT por defecto: la IA propone y el usuario pulsa cada cosa.
**Recomendación: A.**

### AS-07 (D-165) · Qué sale del equipo
**Opciones.**
- **A.** Por defecto, solo texto (petición, resumen del contexto, lista de herramientas). Una imagen o documento solo
  sale si el usuario dice que sí **cada vez** (o «para este proyecto»), reducido y sin metadatos. Nunca: RAW,
  originales, menores, caras, privados de LIBRARY.
- **B.** Permitir imágenes por defecto con aviso.
- **C.** Nunca imágenes.
**Recomendación: A.**

### AS-08 (D-166) · Memoria de conversaciones
**Opciones.**
- **A.** Local, por proyecto, 30 días (ajustable), «Borrar conversaciones». Las decisiones del proyecto como datos
  estructurados en la carpeta (`.phootflow/ia.json`).
- **B.** Sin memoria entre sesiones.
- **C.** Memoria sin caducidad.
**Recomendación: A** (igual que el detalle del historial, D-129).

### AS-09 (D-167) · FREE vs PAID en la IA
**Contexto.** El prompt pide los tres modos en FREE y PAID, con límites distintos y sin inventar cifras. Con BYOK, las
consultas las paga el usuario.
**Opciones.**
- **A.** Limitar **autonomía**, no consultas: cuotas de tareas a la vez, en segundo plano, pasos por plan, vueltas del
  modelo y aprobaciones de COLLABORATION. Las cifras, con los precios (D-84). Propuesta técnica para empezar: FREE 1
  tarea a la vez, PAID 3.
- **B.** Además, limitar consultas en FREE (por posicionamiento comercial, no por coste).
- **C.** Igual para todos.
**Recomendación: A.**

### AS-10 (D-168) · Dónde se comprueban las cuotas de IA (técnica, toca D-118)
**Contexto.** D-118: los derechos de función viajan en el token y no se comprueban en la app.
**Opciones.**
- **A.** Las cuotas de IA (AS-09) sí se comprueban en la app, leyéndolas del token (como `can_enter`). Los derechos de
  función siguen sin comprobarse.
- **B.** No comprobar nada en la app (las cuotas serían solo informativas).
**Recomendación: A.** Sin comprobación, AS-09 no existe. En modo «source» se puede saltar, como todo lo local.

### AS-11 (D-169) · Personaje del asistente
**Contexto.** David dejó tres candidatos (Pula, DIXI, MALL-E) y una votación. Pula ya tiene hoja de personaje con los
8 estados del ADDENDUM. MALL-E recuerda a WALL·E (Pixar/Disney) por el nombre y el aspecto, y a DALL·E (OpenAI) por el
nombre.
**Opciones.**
- **A.** Pula en la v1 (HYBRID); DIXI y MALL-E después como personajes que el usuario elige. MALL-E solo tras revisar
  marcas y con otro nombre si el asesor lo ve arriesgado.
- **B.** Los tres desde el principio (el triple de animaciones).
- **C.** Esperar al resultado de la votación.
**Recomendación: A.**

**Indicaciones de David (22/12/2026, no cierran la decisión).**
- «la idea es que el usuario en la bienvenida, pueda seleccionar uno de los dos y quede predeterminado su asistente, pudiendolo cambiar en cualquier momento»: la mascota se elige en la bienvenida la primera vez (QSettings `ai/mascot`) y se cambia en Ajustes › Asistente.
- «Dejemos preparados también esas dos mascotas pero aún hay que generar los vídeos»: DIXI y MALL-E quedan como paquetes de datos (`assets/ai/mascotas/<id>/mascota.json`, `19_AI_API_CONTRACTS.md` §7.1), sin vídeos todavía.
- Pula tiene 6 vídeos y la guía visual con bocadillos; las maquetas son de la sesión de diseño.
- Siguen en pie los avisos: el nombre MALL-E recuerda a WALL·E y DALL·E, y los derechos de las imágenes generadas con IA no están verificados (AS-12).

### AS-12 (D-170) · Imágenes del personaje y animación
**Contexto.** Las referencias parecen generadas con IA. Su protección por derechos de autor y las condiciones de la
herramienta que las generó están UNVERIFIED. Los vídeos son MP4 de 1280×720 sin transparencia.
**Opciones.**
- **A.** Que un ilustrador o animador haga la versión final a partir de las referencias (propiedad clara) y exportar
  cada estado como animación corta con transparencia (WebP/APNG o sprites, < 1 MB), reproducida con Qt sin
  dependencias nuevas.
- **B.** Usar las imágenes generadas tal cual.
- **C.** Personaje dibujado en vector dentro de PhootFlow (más ligero, menos expresivo).
**Recomendación: A.**

### AS-13 (D-171) · Sugerencias proactivas
**Opciones.**
- **A.** El asistente viene «a demanda»; las sugerencias proactivas, apagadas hasta que el usuario las active (y
  entonces como mucho una cada 10 minutos por entorno, nunca durante un trazo ni en MANUAL).
- **B.** Proactivo encendido por defecto, con las mismas reglas.
**Recomendación: A** (el ADDENDUM pide que sea poco invasivo y que se pueda apagar del todo).

### AS-14 (D-172) · Modo por defecto
**Opciones.**
- **A.** HYBRID con el asistente a demanda: funciona sin clave (plantillas) y se ve que existe.
- **B.** MANUAL: nada de IA hasta que el usuario la active.
- **C.** Preguntarlo en la bienvenida, junto a la pregunta de privacidad (FI-13).
**Recomendación: A.**

**Indicación de David (22/12/2026, no cierra la decisión):** «siempre en el modelo hybrid evidentemente»: la mascota y su nube solo aparecen en HYBRID; en MANUAL no hay nada de IA y en AUTONOMOUS manda el Control Center.

### AS-15 (D-173) · IA en INSIGHTS
**Contexto.** FI-20 dejó al 19 el modelo, dónde corre, el coste y cuándo de la IA que interpreta los informes.
**Opciones.**
- **A.** Añadir al catálogo del 18 los eventos `ia.modo`, `ia.consulta`, `ia.tarea`, `ia.herramienta`,
  `ia.sugerencia` e `ia.aprobacion`, sin texto, en tramos y con el mismo permiso. La IA de informes usa el mismo
  conector con **la clave de David**, desde su PC al abrir el panel, solo sobre los agregados.
- **B.** Los eventos, pero la IA de informes no (solo reglas).
- **C.** Nada de IA en INSIGHTS.
**Recomendación: A.** Exige una versión nueva del catálogo y del texto de consentimiento (regla 5 del 18).

### AS-16 (D-174) · Tareas en segundo plano
**Opciones.**
- **A.** Siguen mientras PhootFlow esté abierto (aunque se cambie de entorno o se cierre el panel). Al cerrar, pasan a
  pausa y se ofrece seguir al abrir.
- **B.** Un servicio de Windows o la nube que siga con PhootFlow cerrado.
**Recomendación: A.** B necesita servidor o servicio, y no hay motivo hasta que existan tareas de horas.

### AS-17 (D-175) · Generar imágenes (y vídeo) con proveedores
**Contexto.** La IA generativa la decide David. D-106 la dejó fuera de AI TO PRODUCTION. OpenAI y Gemini generan
imágenes (V). Sora y la vista previa de Veo cerraron en 2026 (V).
**Opciones.**
- **A.** No en la v1. La capacidad `image.generate` queda en el diseño del conector, apagada.
- **B.** Sí, con BYOK, solo en GRAPHICS y EDITS. Cada imagen se marca con procedencia (D-112) y nunca sustituye a un
  original.
- **C.** Nunca.
**Recomendación: A.** El dragón japonés del ejemplo del prompt necesita B. Se puede abrir después sin rehacer nada.

### AS-18 (D-176) · Cuándo entra en el plan
**Contexto.** Regla vigente: primero terminar los 7 módulos y LIBRARY. El freemium va antes que el envío de INSIGHTS
(FI-24).
**Opciones.**
- **A.** Después del freemium. La **fase 0 técnica** puede adelantarse, porque mejora ya Ctrl+K, Academy, INSIGHTS e
  historial: parámetros en las acciones, oyente completo, instalar `history/live` y un ayudante común de descargas de
  modelos.
- **B.** Justo después de LIBRARY, antes del freemium.
- **C.** Después de Cloud.
**Recomendación: A.**

### AS-19 (D-177) · Claves de organización
**Opciones.**
- **A.** Más adelante, con IDENTITY y Cloud, en un almacén del servidor. Eso exige proxy (revisar con D-105 y la
  regla 0).
- **B.** Nunca: cada persona trae su clave.
**Recomendación: A.**

### AS-20 (D-178) · Términos de datos de los proveedores ⚖
**Contexto.** Gemini sin facturación usa los datos para mejorar sus productos, con revisión humana, y en el EEE solo
se puede usar el servicio de pago (V). OpenAI y Anthropic no entrenan por defecto (V). Ningún proveedor tiene una
cláusula explícita sobre BYOK (UNVERIFIED).
**Opciones.**
- **A.** El Router excluye a los proveedores que entrenan con los datos cuando la tarea lleva archivos de clientes. Una
  clave de Gemini se acepta solo si es de pago (y si no se puede comprobar, avisar y pedir confirmación). Texto
  informativo antes de la primera clave. Revisión jurídica de BYOK junto con D-90 y FI-23.
- **B.** Solo avisar; que el usuario decida.
**Recomendación: A.**

### AS-21 (D-179) · Exponer PhootFlow por MCP
**Contexto.** OpenAI y Anthropic admiten servidores MCP remotos en sus APIs (V). Un servidor MCP local dejaría que
agentes de fuera (Claude Desktop, otros) usen las herramientas de PhootFlow con las mismas puertas.
**Opciones.**
- **A.** Más adelante: el diseño lo permite (mismo Tool Engine).
- **B.** En la v1.
- **C.** Nunca.
**Recomendación: A.**

## Preguntas para David, en orden

1. AS-01 (D-159), 2. AS-02 (D-160), 3. AS-03 (D-161), 4. AS-07 (D-165), 5. AS-20 (D-178), 6. AS-06 (D-164),
7. AS-09 (D-167), 8. AS-10 (D-168), 9. AS-04 (D-162), 10. AS-17 (D-175), 11. AS-14 (D-172), 12. AS-13 (D-171),
13. AS-11 (D-169), 14. AS-12 (D-170), 15. AS-08 (D-166), 16. AS-16 (D-174), 17. AS-15 (D-173), 18. AS-18 (D-176),
19. AS-19 (D-177), 20. AS-21 (D-179), 21. AS-05 (D-163, técnica).
