# 19 · PHOOTFLOW AI ORCHESTRATOR

Estado: **PROPOSED**. Sin código. Se apoya en: recetas y ejecutor de Academy (EXISTING), `workspace_context`
(EXISTING), `shell_open` (EXISTING), Tool & Action Engine (PROPOSED), Task Manager (PROPOSED). Decisiones: D-159,
D-163, D-174.

## 1. Qué hace (prompt §7)

Recibe una intención, la convierte en un **plan de herramientas del registro**, lo enseña, lo ejecuta con el Agent
Runtime y supervisa. Los 15 puntos del prompt se reparten así:

| Prompt §7 | Quién |
|---|---|
| 1–3 Interpretar, objetivo, contexto | LLM (o plantillas) + Context Engine |
| 4 Requisitos que faltan | LLM + reglas de cada herramienta (`params` obligatorios) → estado NEEDS_INPUT |
| 5 Elegir herramientas | LLM sobre la **lista filtrada** del Tool Engine (§8 de ese documento) |
| 6 Elegir modelos | Model Router |
| 7–8 Tareas y dependencias | Plan (§3) |
| 9 Ejecutar | Agent Runtime → Tool Engine |
| 10–12 Supervisar, errores, reintentos | Task Manager |
| 13 Aprobaciones | Approval Engine |
| 14 Presentar | Conversation Interface |
| 15 Historial | AI Audit Log + `history/` |

## 2. Principio: el modelo propone, PhootFlow decide y ejecuta

Como fijó D-116 para la fase sin LLM («el modelo solo **propone** un plan del registro; nunca ejecuta ni afirma
resultados»), y como hace ya `workspace_context` (la fuente «ia» pesa 0,4 y nunca da `auto`). El LLM devuelve **datos
estructurados** (salida con esquema JSON, V en los tres proveedores): un plan, o una llamada a herramienta. PhootFlow
valida y ejecuta. Lo que diga el modelo sobre resultados no cuenta: cuenta el resultado de la herramienta.

## 3. El plan es una receta de Academy ampliada

No se inventa otro formato. Un plan es una **receta** (`academy/recipe.py`, `SCHEMA=1`, EXISTING) con pasos
`{id, kind, env, action, params, text_md, confirm}` y campos nuevos opcionales:

| Campo nuevo | Para qué |
|---|---|
| `depends_on: [step_id]` | dependencias (si falta, lineal como hoy) |
| `wait: approval|review|job` | pasos de espera |
| `model` | el que eligió el Router |
| `estimate` | coste y tiempo estimados |
| `origin: "ai"` | la receta la escribió la IA: **no es de confianza** (`recipe.trusted` = False) hasta que el usuario la apruebe |

Ventajas:

- `recipe.validate` y `recipe.plan` ya comprueban acciones, entornos, parámetros y **rebajan** pasos a manual o asistido
  según riesgo (`recipe.py:144-177,222-259`);
- el usuario puede **guardar** un plan que le gustó como receta propia de Academy («Guardar como receta»): la IA
  enseña a repetir sin IA;
- un plan de la IA y una receta escrita a mano se ejecutan igual.

### 3.1 Presentación del plan (prompt §7.1)

```
OBJETIVO  Preparar esta imagen para DTF (camiseta, espalda, 30 cm de ancho)
 1. Analizar la imagen (tamaño, ppp, transparencia)          leer       ·  sin cambios
 2. Quitar el fondo                                          EDITS     ·  se deshace
 3. Ampliar ×2 (Real-ESRGAN, local)                          AI TO PROD ·  se deshace
 4. Preparar transparencias y bordes (perfil DTF genérico, sin verificar)  DTF  ·  🔒 DTF PRODUCTION (no incluido en tu licencia)
 5. Preflight                                                lectura
 6. Exportar PNG 300 ppp a /Entregas                         disco     ·  pide confirmación
Coste estimado: 0 € (todo local) · Tiempo: ~2 min
[Aprobar] [Cambiar] [Cancelar]   ☐ Confía en esta tarea
```

Lo bloqueado por licencia se ve con el candado y la oferta, como en el selector de destinos; el resto del plan sigue
(o se ofrece una alternativa: «Exportar PNG con transparencia» sin DTF PRODUCTION).

Tareas sencillas (un paso EXECUTE) se ejecutan directamente, sin enseñar el plan, si el usuario lo permite (prompt
§7.1).

## 4. Interpretación sin LLM (siempre disponible)

`local.templates`: `shell_welcome.search` + `INTENTS` + recetas incluidas + `workspace_context`. Cubre «quiero
editar fotos», «vectorizar una imagen», «preparar para imprimir»… con un destino y, si hay receta, su plan. Es lo que
D-116 aprobó y es el modo **sin conexión** y **sin clave** de HYBRID y AI MODE en FREE y en PAID. Cuando no entiende,
lo dice y ofrece Academy (hoy: «No sé qué es eso»).

### 4.1 Elegir módulo: fichas y `module_cards.route` (hecho, 22/12/2026)

Antes de elegir herramientas hay que saber **en qué módulo** se trabaja. Eso ya existe y es la primera pieza del
orquestador:

- **Fichas de módulo** (`assets/modulos/<id>.json`): fuente única para personas y para el modelo. Los siete
  entornos, LIBRARY como lugar común y FORMS, SCULPT y RENDER como «próximamente». Textos en
  `docs/modulos/fichas_modulos.md`, pendientes de aprobar por David.
- **`route(petición, contexto, derechos)`** devuelve un módulo o un plan de pasos en orden, con confianza, motivo y
  alternativas. Si duda, hace una sola pregunta. Si la licencia no lo da o es «próximamente», lo dice y ofrece
  alternativa. Nunca ejecuta nada.
- **Con LLM, el mismo contrato.** `model_request` manda las fichas, los pares que se confunden y el esquema de la
  respuesta, sin rutas ni datos del cliente. `from_model` vuelve a comprobar módulos, licencia y «próximamente». Si
  el modelo falla, siguen las reglas.
- **Batería** de 228 peticiones en `tests/data/elegir_modulo.json`. Sin IA, acierta el 80,6 % y el 83,3 % en las dos
  tandas escritas después de afinar, y el 96,9 % en el conjunto. `tools/medir_elegir_modulo.py` (`measure(model=)`)
  medirá igual cada modelo.
- La bienvenida C y Ctrl+K ya usan `route`. Lo que se describe arriba como `local.templates` empieza aquí.

## 5. Bucle con LLM

```
contexto = ContextEngine.build(scopes autorizados)
tools    = ToolEngine.list_for(contexto, licencia)          # 20–60, nunca 483
mientras no termine:
    respuesta = Router.pick(paso).chat(conversación + contexto + tools, salida=esquema Plan|ToolCall)
    si Plan     → validar (recipe.validate) → Approval → Task Manager
    si ToolCall → ToolEngine.call (puertas) → resultado filtrado a la conversación
    si texto    → mostrar
    límites: nº de vueltas, coste, tiempo (cuotas)
```

- Las vueltas tienen tope (D-167) para que un bucle no gaste sin fin.
- El resultado de una herramienta vuelve al modelo **filtrado** (resumen, medidas, avisos), nunca el archivo.

## 6. Colaboración (prompt §11)

«Envía este diseño al cliente para que lo revise» = plan con herramientas de COLLABORATION, todas EXISTING o
PROPOSED en el 16:

1. comprobar el proyecto y su versión (registro de Storage, `file_version`);
2. comprobar permisos (`collab.policy.decide`);
3. preparar la versión de revisión (`protection.renditions` con el perfil por defecto, D-125);
4. identificar al destinatario **entre las personas que ya existen** en el espacio (`collab.spaces`), o pedirlo
   (NEEDS_INPUT); nunca crea usuarios;
5. crear el Share/la revisión (`collab.shares.plan` → enseñar → `publish`) — **CONFIRM siempre**;
6. avisar al usuario;
7. **consultar el estado** más tarde: `WAITING_EXTERNAL`; el Task Manager pregunta a `flow_share`/`entity_hub`
   (hoy: comentarios de Drive con veredicto **sugerido**, D-20) cada cierto tiempo mientras PhootFlow está abierto;
8. informar cuando haya respuesta;
9. seguir solo si la respuesta es una aprobación registrada por COLLABORATION (no deducida del texto) y el plan lo
   preveía.

Con Cloud (16), la consulta pasa a aviso en vivo (D-58). La IA no duplica nada de COLLABORATION.

## 7. AI TO PRODUCTION (prompt §12)

El Orchestrator **interpreta, planifica y coordina**; AI TO PRODUCTION **ejecuta** (D-103: `ai_core/production/` +
`actions/production.py`). La separación del prompt (generación creativa · edición · transformación · preparación
técnica · validación · exportación) se respeta poniendo cada paso en su motor. El Orchestrator nunca hace un preflight
«a su manera»: llama a `production.preflight` y presenta sus incidencias tal cual (qué, dónde, por qué, cómo
arreglarlo: `production_core.issue`).

## 8. Workspaces (prompt §17)

- Solo los que el usuario puede abrir (`workspaces/gate`); los demás salen con candado y oferta.
- Las reglas y perfiles de cada workspace (perfil de producción de DTF, materiales de ENGRAVING, perfil de marca de
  BRAND) entran como **contexto de solo lectura** y como **parámetros** de sus herramientas; nunca se sustituyen por
  valores genéricos. Un perfil «Genérico (sin verificar)» (D-104) se presenta como tal y nunca da «listo».
- Para que un workspace use la IA hace falta que registre sus acciones `ws:<id>.*` (hoy 0, MISSING): trabajo de cada
  workspace, por fases.

## 9. Criterios de aceptación

- Un plan de la IA pasa `recipe.validate`; uno que no pasa no se ejecuta.
- Sin clave, «quiero vectorizar una imagen» produce destino y plan con plantillas.
- Una petición que necesita un workspace sin licencia devuelve un plan con el paso bloqueado y la oferta, nunca lo
  ejecuta.
- «Guardar como receta» produce una receta de Academy que se vuelve a ejecutar sin IA.
