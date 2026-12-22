# 19 · AI AGENT RUNTIME

Estado: **PROPOSED**, reutilizando el ejecutor de Academy (`academy/runner.Runner`, EXISTING) y la cola de
`ai_core/jobs` (EXISTING). Decisión: D-163, D-174.

## 1. Qué es

El **motor que hace avanzar** una tarea: toma el plan aprobado, ejecuta cada paso con el Tool & Action Engine, espera
los trabajos pesados, las aprobaciones y las revisiones, y habla con el modelo cuando hace falta replanificar. Es **un
solo runtime** para todo PhootFlow (no uno por entorno: prompt §16) y para los tres modos.

No es un «agente» con memoria propia ni un proceso aparte: es código del escritorio que corre en hilos, igual que
`JobQueue`.

## 2. Por qué sobre el `Runner` de Academy

El `Runner` ya resuelve lo difícil de ejecutar pasos sobre la interfaz real (`academy/runner.py`):

| Necesidad | En el Runner (EXISTING) |
|---|---|
| Saber si un paso está bloqueado por licencia, con la oferta | `blocked(i)` (L105-121) |
| Decidir AUTO / CONFIRM según riesgo y deshacer | `mode` (L145-157) |
| Avisar antes del primer cambio del documento | `needs_warning` / `arm` (L163-165, 260-263) |
| Punto de control por entorno y no contar un paso que no cambió nada | `apply` (L265-299) |
| Deshacer todo lo hecho | `undo_recipe` (L305-326) |
| Llevar al usuario al sitio y mostrarle la herramienta | `take_me` (L123-140) |
| Registro JSONL de cada ejecución | L188-200 |
| Panel flotante no modal con «Hazlo por mí» | `RunnerPanel` |

Lo que el runtime añade encima:

1. pasos con **parámetros** y **resultado** (cuando `AB.run` los admita, `19_AI_TOOL_ACTION_ENGINE.md` §4.1);
2. pasos de **espera** (`job`, `approval`, `review`) y **dependencias** (no solo lineal);
3. **replanificar**: si un paso falla o devuelve algo inesperado, vuelve al Orchestrator con el resultado;
4. persistencia y reanudación (Task Manager);
5. el Approval Engine en lugar del `QMessageBox` directo;
6. el audit log de IA además del JSONL de Academy.

Se propone **extender** `Runner` (o envolverlo) en `ai_system/runtime.py`, no copiarlo.

## 3. Ciclo de un paso

```
PENDING → (dependencias hechas) → READY
READY   → gate (licencia/política) ── no ──► BLOCKED
        → Approval: CONFIRM? ──────── sí ──► WAITING_APPROVAL ── sí ──► RUNNING
        → RUNNING: checkpoint → ToolEngine.call
             · devuelve job_id → WAITING_EXTERNAL (job) → final del Job
             · devuelve resultado → comprobar token → DONE | NO_CHANGE
             · error transitorio → reintento (≤ 3) · error definitivo → FAILED → replanificar o parar
```

## 4. Hilos y la interfaz

- Un hilo de orquestación por tarea activa (cuota de tareas a la vez).
- Las herramientas que tocan Qt se ejecutan en el hilo principal mediante una señal (`Qt.QueuedConnection`) y el
  runtime espera su respuesta; los motores pesados ya corren en sus hilos (`JobQueue` de un hilo para que los modelos
  no compitan por memoria, `jobs.py:3`).
- **Abrir otros entornos y subventanas (prompt §3.3):** el runtime pide `Shell.switch`/`shell_open.open_in` para
  cambiar de entorno, y puede usar las vistas **Dividida/Cuatro** (`shell_panes`) y las **ventanas sueltas**
  (`shell_detach`) que ya existen para que el usuario vea a la vez, por ejemplo, GRAPHICS y VECTOR. Nunca cambia el
  entorno delante del usuario sin avisar en HYBRID: en HYBRID pide permiso («Voy a abrir VECTOR, ¿vale?»); en AI MODE
  lo hace y lo anota en el Control Center.
- Solo una tarea puede tener el **foco** (la vista que el usuario mira); las demás trabajan con herramientas que no
  necesitan la vista (motores sin Qt) o esperan su turno. Esto evita que dos tareas peleen por la misma ventana.

## 5. Conflictos con el usuario

En HYBRID el usuario sigue trabajando a la vez. Antes de cada paso `document`, el runtime compara el token del
documento con el que esperaba: si el usuario cambió algo, **no pisa**: pausa y pregunta («Has cambiado el diseño
desde que empecé, ¿sigo sobre lo nuevo?»). Las reservas del PDM (D-99) se respetan: la IA trabaja con la reserva del
usuario, no tiene la suya.

## 6. Continuidad entre modos (prompt §3.4)

El estado vive en la **tarea** y en el **contexto de sesión**, no en la ventana:

1. MANUAL → el usuario abre un proyecto (el Shell ya lo sabe: `shell_open.current_ref`, `contexto.json`).
2. HYBRID → pregunta; la conversación se guarda en la sesión de IA de ese proyecto.
3. Pide una operación → tarea con un paso.
4. AI MODE → «haz el resto»: la misma tarea recibe más pasos; el Control Center la abre donde estaba.
5. Vuelve a MANUAL → las tareas siguen (si están permitidas en segundo plano) y la burbuja/indicador lo dice; en
   MANUAL el asistente no habla, solo un indicador discreto de tareas en curso en el carril.

## 7. Criterios de aceptación

- Una receta de Academy existente se ejecuta con el runtime igual que con el `RunnerPanel` (mismas pruebas que
  `tests/test_academy_runner.py` y `test_academy_doitforme.py`).
- Dos tareas a la vez no se pisan la vista.
- Cambiar de modo a media tarea no pierde pasos ni conversación.
