# 19 · AI APPROVAL ENGINE

Estado: **PROPOSED**. Se apoya en reglas que ya existen en Academy (`academy/recipe.effective_kind`,
`academy/runner.mode`, EXISTING) y en la política de COLLABORATION (`collab/policy.decide`, EXISTING). Decisiones:
D-164 (política por defecto), D-171 (proactivo).

## 1. Niveles (prompt §10)

| Nivel | La IA puede | Equivale hoy a |
|---|---|---|
| **1 · CONSULT** | Leer el contexto autorizado, explicar, recomendar, proponer un plan. No ejecuta nada | Academy «manual» + «Llévame» (`runner.take_me`, solo acciones none/view) |
| **2 · EXECUTE** | Ejecutar herramientas dentro de los permisos y del nivel de riesgo permitido, sin preguntar cada vez | Academy `AUTO` (`runner.mode`) |
| **3 · CONFIRM** | Preparar la operación y **esperar** el sí del usuario antes de hacerla | Academy `CONFIRM` + `QMessageBox` del `RunnerPanel` |

El nivel se calcula **por operación**, no por tarea: una misma tarea puede tener pasos EXECUTE y pasos CONFIRM.

## 2. Cálculo del nivel de una operación

```
nivel = max(
  nivel_por_riesgo(tool.effect, tool.undo, tool.external, coste),   # tabla del Tool Engine §5
  tool.approval,                       # la acción puede endurecer, nunca relajar
  política_del_usuario(tool, entorno), # Ajustes › IA y modelos (§4)
  autorización_de_la_tarea,            # lo que el usuario aprobó al aprobar el plan (§3)
  modo,                                # HYBRID: todo lo que cambia el documento, CONFIRM salvo «hazlo tú» explícito
  CONSULT si la tarea viene de algo no confiable (§5)
)
```

Reglas fijas que el usuario **no** puede bajar (§3.1 del Tool Engine y prompt §10):

- Siempre CONFIRM: compartir con terceros, publicar, enviar archivos o correos, invitar, solicitar aprobación a otra
  persona, enviar a fabricación (`ws:dtf.*` de envío, «Enviar a DTF»), sobrescribir, borrar, operaciones con coste por
  encima del umbral, cambiar permisos.
- Siempre con **aviso visible** (D-165 B, sin preguntar): mandar una imagen o un documento a un proveedor externo
  (reducido, sin metadatos; nunca RAW, originales, menores, caras ni lo privado).
- Nunca (ni con confirmación de la IA; lo hace el usuario a mano): licencias, pagos, compras, claves, borrar
  originales, ajustes de privacidad.

## 3. Autorización por tarea (al aprobar el plan)

Cuando el Orchestrator presenta un plan (`19_AI_ORCHESTRATOR.md` §3), el usuario ve cada paso con su nivel y puede:

- **Aprobar el plan**: los pasos EXECUTE corren solos; los CONFIRM se paran a preguntar.
- **«Confía en esta tarea»** (solo PAID o con la cuota que diga D-167): los pasos `document` con deshacer y los
  `disk` que no pisan pasan a EXECUTE **solo dentro de esta tarea**. Los fijos del §2 siguen en CONFIRM.
- **Modificar** (quitar, reordenar, cambiar parámetros) o **cancelar**.

La autorización se guarda en la tarea (`ai_task.approvals`), con fecha, alcance y quién (la cuenta cuando exista
IDENTITY; hoy, «este equipo»).

## 4. Políticas generales (Ajustes › «IA y modelos»)

| Ajuste | Valores | Por defecto propuesto |
|---|---|---|
| Qué puede hacer la IA sin preguntar | Nada (solo CONSULT) · Cambios que se deshacen · Cambios y guardar archivos nuevos | **Cambios que se deshacen** |
| Enviar imágenes o documentos a un proveedor externo | Nunca · Preguntar cada vez · Con aviso | **Con aviso** (D-165 B) |
| Tope de gasto por tarea / día / mes (estimado) | € | Por tarea: preguntar si supera lo mostrado en el plan |
| Sugerencias proactivas | Apagadas · Discretas · Normales | **Normales** (D-171 B), con los frenos de `19_AI_CONVERSATION_INTERFACE.md` §6 |
| Tareas en segundo plano | Permitidas / no | Permitidas mientras PhootFlow esté abierto |

Cada ajuste lleva su enlace «Cambiar en Ajustes ›» desde el aviso que lo use (regla de David).

## 5. Origen no confiable (protección frente a prompt injection)

Una petición, o una parte de ella, que no la escribió el usuario en ese momento — texto dentro de un archivo, un
comentario de un cliente en Drive, una receta importada sin revisar, el nombre de una capa, metadatos — **nunca sube
el nivel de autonomía**. Se aplica la regla que ya tiene Academy (`recipe.trusted`: receta importada sin revisar →
pasos `assisted`). Detalle en `19_AI_SECURITY_SPECIFICATION.md` §5.

## 6. Human-in-the-loop (prompt §10.1)

`WAITING_APPROVAL` es un estado de tarea y de paso (`19_AI_TASK_MANAGER.md`). Una aprobación pendiente:

- aparece en el AI Panel / Control Center y en la burbuja del asistente (estado `WAITING_APPROVAL` del personaje);
- tiene **vista previa** de lo que va a pasar (archivo exportado, lista de destinatarios, coste estimado);
- caduca (por defecto, 24 h en la sesión; nunca se ejecuta sola al caducar: la tarea pasa a `PAUSED`);
- se responde Sí / No / Cambiar.

Las aprobaciones **de otra persona** (el cliente aprueba un diseño) no son del Approval Engine: son de COLLABORATION
(`entity_hub.decide`, `flow_share` veredictos; Cloud más adelante). La IA solo **crea la solicitud** (con CONFIRM del
usuario) y **consulta el estado** (`19_AI_ORCHESTRATOR.md` §6).

## 7. Audit log (prompt §10.2)

Cada operación deja una línea en el AI Audit Log (`19_AI_DATA_MODEL.md` §4): petición, plan, modelo, herramienta,
parámetros **filtrados** (sin rutas completas fuera del proyecto, sin texto de clientes, sin claves), cambios
(token antes/después del `RecipeHistory`), archivos afectados, aprobaciones, resultado, error, coste. Con eso se
reconstruye qué hizo la IA y se puede «Deshacer lo de la IA» hasta el checkpoint.

## 8. Criterios de aceptación

- Ninguna operación de la lista fija del §2 se ejecuta sin una respuesta del usuario registrada.
- Bajar la política global nunca convierte en EXECUTE algo de la lista fija.
- Contenido no confiable no cambia el nivel (prueba con un archivo que contiene instrucciones).
- Cada CONFIRM muestra qué, dónde y cuánto cuesta antes de pedir el sí.
