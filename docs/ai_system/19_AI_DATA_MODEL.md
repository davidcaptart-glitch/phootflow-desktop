# 19 · Modelo de datos del AI SYSTEM

Estado: **PROPOSED**. Nada de esto existe. **Todo es local** en la v1 (D-160, D-174): una base SQLite en
`%APPDATA%\PhootFlow\ia\ia.db` (WAL, como `colab.db`, `registro.db` e `historial.db`) más archivos por tarea. Ninguna
tabla de usuarios, permisos ni licencias propia: se usan los identificadores de lo que ya existe (instalación local
hoy; `cuenta_id`/`organizacion_id` de IDENTITY cuando exista, D-22, D-52). No se crean migraciones en esta fase.

## 1. Mapa

```
ai_session (conversación por proyecto) ─┬─< ai_message
                                         └─< ai_task ─┬─< ai_step ──< ai_tool_call
                                                      ├─< ai_approval
                                                      └─< ai_usage
ai_audit (solo añadir; referencia task/step/tool_call)
ai_project_memory (en la carpeta del proyecto, JSON)
ai_connector / ai_model (caché del registro, JSON)
claves: SecretFile por proveedor (fuera de la base)
```

## 2. Tablas

### `ai_session`
| Campo | Tipo | Nota |
|---|---|---|
| `id` | TEXT PK | `ais_<fecha>_<hex>` |
| `owner` | TEXT | `install:<id>` hoy; `account:<uuid>` con IDENTITY |
| `org` | TEXT NULL | `organizacion_id` con IDENTITY |
| `project_ref` | TEXT | `folder:<huella>`, `doc:<ruta relativa>`, `asset:<id LIBRARY>`, `ws:<id>:<proyecto>` |
| `mode` | TEXT | manual/hybrid/ai (último usado) |
| `created`, `updated` | TEXT ISO | |
| `expires` | TEXT | `updated` + días de memoria (30 por defecto) |

### `ai_message`
`id`, `session_id`, `role` (user/assistant/tool_result/system_note), `text` (para tool_result: el **resumen**
filtrado), `origin` (typed/untrusted_data), `connector`, `model`, `created`. Sin adjuntos: si el usuario autorizó
mandar una imagen, se guarda solo la referencia y el hash.

### `ai_task`
`id`, `session_id`, `owner`, `org`, `project_ref`, `goal_text`, `goal` (JSON interpretado), `mode`, `status`
(§3), `plan` (JSON = receta de Academy ampliada), `models` (JSON), `results` (JSON), `errors` (JSON), `checkpoints`
(JSON por entorno), `trusted` (bool: aprobado por el usuario), `created`, `started`, `finished`, `quota_class`
(free/paid).

### `ai_step`
`id`, `task_id`, `step_key` (idempotencia), `order`, `depends_on` (JSON), `kind` (tool/job/wait/manual), `env`,
`action`, `params_filtered` (JSON), `level` (consult/execute/confirm), `status`, `job_id`, `token_before`,
`token_after` (huellas, no el documento), `result` (JSON), `error`, `attempts`, `started`, `finished`.

### `ai_tool_call`
`id`, `step_id`, `proposed_by` (model/template/user), `action`, `params_filtered`, `gate` (ok/blocked/denied),
`decision` (executed/rejected/waiting), `reason`, `created`.

### `ai_approval`
`id`, `task_id`, `step_id` NULL (NULL = el plan), `scope` (plan/step/task_trust), `summary`, `preview_ref`,
`cost_estimate`, `requested`, `expires`, `answer` (yes/no/change/expired), `answered`, `by` (install/account).

### `ai_usage`
`id`, `task_id` NULL, `session_id`, `connector`, `model`, `op` (plan/chat/vision/image.generate/tool_local),
`units` (JSON tal cual de la API), `cost_est_eur`, `cost_real_eur` NULL, `credits` NULL, `ms`, `result`,
`provider_request_id`, `family`, `modality` (free/paid), `created`.

### `ai_audit` (solo añadir, disparadores que impiden UPDATE/DELETE salvo la limpieza por fecha)
`id`, `ts`, `task_id`, `step_id`, `event` (request/plan/approve/tool/change/result/error/cost/blocked/
injection_suspect/rollback), `data` (JSON filtrado), `prev_hash`, `hash` (cadena para detectar manipulación local).

## 3. Estados y transiciones de `ai_task`

```
CREATED → PLANNING → {NEEDS_INPUT ↔ PLANNING} → WAITING_APPROVAL → QUEUED → RUNNING
RUNNING ↔ {WAITING_APPROVAL, WAITING_EXTERNAL, PAUSED, BLOCKED}
RUNNING → COMPLETED | COMPLETED_WITH_WARNINGS | FAILED
cualquiera no final → CANCELLED
COMPLETED* | FAILED | CANCELLED → ROLLED_BACK (si hay checkpoints)
al arrancar PhootFlow: RUNNING/QUEUED → PAUSED
```

Pasos: `PENDING, READY, WAITING_APPROVAL, RUNNING, WAITING_EXTERNAL, DONE, NO_CHANGE, SKIPPED, BLOCKED, FAILED`
(amplía `PENDING/DONE/SKIPPED` de `academy/runner.py:35`).

## 4. Archivos

| Ruta | Contenido |
|---|---|
| `%APPDATA%\PhootFlow\ia\ia.db` | tablas del §2 |
| `%APPDATA%\PhootFlow\ia\tareas\<id>\` | vistas previas, `registro.jsonl` (como Academy) |
| `%APPDATA%\PhootFlow\ia\claves\<proveedor>.bin` | `SecretFile` (DPAPI) |
| `%APPDATA%\PhootFlow\ia\modelos.json` | caché de modelos por conector |
| `<carpeta del proyecto>\.phootflow\ia.json` | memoria de proyecto (claves de una lista + texto corto) |
| `%APPDATA%\PhootFlow\ia\vectorizar\…` | ya existe (vectorizado) |

## 5. Retención

Conversaciones y tareas: 30 días (ajustable); audit: con su tarea; resúmenes de tareas que crearon archivos: con el
archivo en LIBRARY. Tope 200 MB para `ia\tareas`. «Borrar todo lo de la IA» en Ajustes (a la Papelera, regla de
siempre).

## 6. Con Cloud (más adelante, no se diseña la migración aquí)

Si un día hay aprobaciones de terceros por COLLABORATION Cloud o créditos de PhootFlow (D-161), las únicas tablas que
irían al servidor serían `ai_credit_ledger` (organización, movimiento, motivo, fecha) y las cuotas en la composición
del producto (003 ampliada, FI-01). Conversaciones, tareas, claves y audit **siguen en local**. Toda tabla de servidor
con `organizacion_id not null` y RLS (D-52), en el proyecto del plano de control (D-54).
