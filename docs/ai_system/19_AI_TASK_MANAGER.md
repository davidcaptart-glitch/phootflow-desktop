# 19 · AI TASK MANAGER

Estado: **PROPOSED** sobre `ai_core/jobs.py` (EXISTING, sin persistencia) y el registro de ejecuciones de Academy
(EXISTING, JSONL). Decisión: D-174 (segundo plano solo con PhootFlow abierto).

## 1. Qué es una tarea

Una **tarea** es el trabajo que el usuario pidió («prepara esta imagen para DTF»). Tiene un plan de **pasos**; cada
paso es una llamada a herramienta, un trabajo pesado (`Job` de `ai_core/jobs`), una espera (aprobación, revisión de un
cliente) o un paso manual. Una tarea puede tener **subtareas** (otro plan) con dependencias.

No es un `Job` nuevo: un paso pesado **lanza** un `Job` del motor que ya existe (vectorizar, ampliar, quitar fondo) y
la tarea guarda su `job_id`.

## 2. Registro de cada tarea (prompt §7.2)

| Campo | Contenido |
|---|---|
| `id` | `ait_<fecha>_<hex>` (mismo formato que `jobs.new_id`) |
| `owner` | hoy: «este equipo» (`install_id` local); con IDENTITY: `cuenta_id` + `organizacion_id` (D-52) |
| `project` | referencia a lo abierto: carpeta de sesión, documento (`.pfflow`, `.pfvector`…), entidad de LIBRARY o proyecto de workspace |
| `goal` | la petición del usuario (texto) y el objetivo interpretado |
| `status` | §3 |
| `models` | modelo(s) usados por paso (id del Model Registry) |
| `steps` | lista de pasos con herramienta, parámetros filtrados, estado, `job_id`, resultado, error, checkpoint |
| `depends_on` | ids de tareas o pasos |
| `results` | rutas de archivos creados, ids de LIBRARY, resumen |
| `errors` | errores con su clase (§5) |
| `usage` | consumo por proveedor/modelo (unidades del proveedor + coste estimado) |
| `approvals` | §3 del Approval Engine |
| `created`, `started`, `finished` | fechas |
| `mode` | HYBRID / AI |
| `checkpoints` | token por entorno antes del primer cambio (como `runner.checkpoints`) |

Detalle de tablas en `19_AI_DATA_MODEL.md`.

## 3. Estados

Los nueve del prompt más los que hacen falta de verdad:

| Estado | Cuándo | Nuevo |
|---|---|---|
| CREATED | se recibe la petición | |
| PLANNING | el Orchestrator arma el plan | |
| **NEEDS_INPUT** | faltan datos que solo da el usuario (tamaño de la prenda, a quién se envía) | sí |
| WAITING_APPROVAL | plan o paso esperando el sí | |
| QUEUED | aprobada, esperando hueco (cuota de tareas a la vez) | |
| RUNNING | | |
| **WAITING_EXTERNAL** | espera algo de fuera: revisión del cliente, un trabajo largo, la red | sí |
| PAUSED | la pausa el usuario, caduca una aprobación, o se cierra PhootFlow (§4) | |
| **BLOCKED** | la licencia o un permiso no deja seguir; el motivo y la oferta se ven | sí |
| COMPLETED | | |
| **COMPLETED_WITH_WARNINGS** | hecho, con avisos (preflight con avisos, «poco fiel» del vectorizado) | sí |
| FAILED | | |
| CANCELLED | | |
| **ROLLED_BACK** | el usuario deshizo lo de la IA (checkpoints) | sí |

Transiciones válidas en `19_AI_DATA_MODEL.md` §3.

## 4. Ejecución asíncrona (prompt §7.3)

- **Dónde corre:** en el escritorio, en hilos fuera de la interfaz; las herramientas que tocan Qt se piden al hilo
  principal (`19_AI_TOOL_ACTION_ENGINE.md` §4.2). Sin servidor (D-174).
- **Segundo plano:** la tarea sigue aunque el usuario cambie de entorno o cierre el AI Panel. Al **cerrar PhootFlow**
  la tarea pasa a PAUSED con su estado guardado; al abrir, se ofrece «Seguir» (nunca se reanuda sola una tarea con
  pasos CONFIRM pendientes).
- **Persistencia:** cada cambio de estado se escribe de forma atómica (como `vectorize/store.py`) en
  `%APPDATA%\PhootFlow\ia\tareas\<id>\tarea.json` + `registro.jsonl`.
- **Reanudación:** se retoma desde el primer paso no hecho; los pasos hechos se comprueban con su checkpoint (si el
  documento cambió por fuera, se pregunta).
- **Reintentos controlados:** solo errores transitorios (red, 429/529 de un proveedor, `Job` fallido por memoria): 3
  intentos con espera creciente; nunca se reintenta un paso con efecto `disk`/`external` sin confirmar.
- **Idempotencia:** cada paso lleva `step_key` (hash de herramienta + parámetros + token de partida); un paso ya hecho
  con la misma clave no se repite. Las acciones de disco de PhootFlow ya no pisan.
- **Cancelación:** cooperativa como `Job.cancel()`; lo hecho se puede deshacer con los checkpoints.
- **Recuperación:** al arrancar, las tareas RUNNING se pasan a PAUSED (no a FAILED como el vectorizado), con un aviso
  en la `NoticeBar`.
- **Registro:** cada operación al AI Audit Log.

## 5. Errores

`tool_unknown`, `invalid_params`, `blocked` (licencia), `denied` (política), `no_change`, `engine_failed`,
`provider_error` (con el código del proveedor), `rate_limited`, `budget_exceeded`, `context_too_large`,
`cancelled`, `interrupted`. Cada uno con mensaje en español para el usuario y si se puede reintentar.

## 6. Límites por modalidad

Tareas a la vez, en segundo plano y pasos por plan son **cuotas** (`19_AI_COMMERCIAL_MODEL.md` §2); las cifras las
decide David (D-167). Sin decisión, la propuesta técnica: FREE 1 tarea a la vez; PAID 3.

## 7. Limpieza

Las tareas terminadas se guardan 30 días (como el detalle del historial, D-129); las que crearon archivos guardados
en LIBRARY dejan solo el resumen. Tope de 200 MB para `ia\tareas` (las vistas previas son lo que más pesa).

## 8. Criterios de aceptación

- Cerrar PhootFlow a media tarea y volver a abrir: la tarea aparece PAUSED con sus pasos hechos y sigue sin repetir
  nada.
- Un paso fallido por red se reintenta; uno de disco no.
- La interfaz no se bloquea con 3 tareas en marcha.
