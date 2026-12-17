# PHOOTFLOW · Flujos de COLLABORATION (validación)

Estado: **propuesta** (Fase 0). Cada flujo dice qué componente actúa, qué existe hoy y en qué fase queda hecho.
Fases en `docs/PHOOTFLOW_COLLABORATION_ROADMAP.md`. «Drive» = transporte sin servidor; «Cloud» = PhootFlow Cloud.

## A · Fotógrafo y cliente

| # | Paso | Componente | Hoy | Hecho en |
|---|---|---|---|---|
| 1 | Sesión en Events (análisis, revisión, exportación) | `engine`, `app.Main` | Sí | — |
| 2 | Las fotos aparecen en LIBRARY como sesión | `library.modules`, `session:<huella>` | Sí | — |
| 3 | «Compartir…» 400 fotos para selección | Diálogo común → `ShareSource` Events → `collab.shares` | Solo `Worker.upload` (todo «Editadas», público) | C2 (Drive), C6 (diálogo) |
| 4 | Privacidad: menores/sin consentimiento fuera | `library.privacy` + Celebration/Sports | Parcial (Portrait/Nightlife no) | C2 |
| 5 | Renditions 2048 px con marca del estudio | `protection` + `brand_core` | No | P1 |
| 6 | Cliente sin licencia abre la galería | Drive (cuenta Google para comentar) / Cloud (enlace mágico) | Drive sí, sin marca | C2 / K1 |
| 7 | El cliente elige 50 y comenta | Drive: comentario «elegida» → sugerencia; Cloud: botón | Deducido del texto | C3 / K1 |
| 8 | El fotógrafo recibe la selección | Bandeja `collab.inbox` + LIBRARY «Seleccionadas por el cliente» | `flow_notify` solo en Flow | C3 |
| 9 | Confirma: vuelven al proyecto original | `on_feedback` Events → `ratings.client` + `revision.json` (favorita del cliente) + tarea «retocar» | No | C3 |
| 10 | Edita en Studio/Edits | `Shell.open_in` desde la bandeja o LIBRARY | Sí (abrir) | C6 |
| 11 | Comparte las 50 finales para aprobación | `review_request` con `version_id` de cada exportación | No | C4 |
| 12 | El cliente aprueba (todas o por foto) | Drive: confirmación del dueño; Cloud: aprobación verificada | No | C4 / K1 |
| 13 | Entrega: Share `delivery` con `download.final`, caducidad | `collab` + `protection` (sin marca) | No (enlace público) | C2 / K1 |
| 14 | Registro: quién aprobó qué versión y cuándo | `approval`, `activity`; versión bloqueada en el registro | No | C4 |

Prueba de extremo a extremo: sesión sintética de 400 imágenes, Drive falso, comentarios simulados, comprobación
de `ratings.client` y de que una foto reexportada vuelve a «Listo para revisión».

## B · Club deportivo

| # | Paso | Componente | Hoy | Hecho en |
|---|---|---|---|---|
| 1 | ENTITY HUB del club (identidad, equipos, fotos, equipaciones) | `entity_hub` + adaptador Sports | Sí (motor y pantalla en Library) | — |
| 2 | Configurar portal: áreas, proyectos, miembros con rol y alcance | `entity_hub.set_portal`, miembros → `collab.participant` | Sí (configuración), sin efecto | C5 (migración D-14) |
| 3 | Publicar el portal | `collab.shares` (`scope_kind = entity`) desde `portal_plan` | No | K2 (Cloud); con Drive, una carpeta por rol (C5, limitado) |
| 4 | Dirección ve todo lo autorizado | grant con alcance `*` | Calculado, no servido | K2 |
| 5 | Comunicación revisa cartelería | `review_request` sobre diseños de Graphics (anclas por elemento) | No | C4 / K2 |
| 6 | Entrenadores ven las fotos de su equipo | alcance `scope_by = team`, solo asignaciones **confirmadas** de Sports | Calculado | K2 |
| 7 | Se aprueba una equipación (Fashion) | `review_request` sobre vistas 3D + anclas en el patrón; `FINAL` bloquea la versión | No | C4 + K2 |
| 8 | El proveedor recibe los archivos de producción autorizados | Share `production` con `download.original` solo de lo `FINAL` (zonas DTF, ficha técnica) | No | C4 + K2 |

Con solo Drive el flujo B se puede hacer a medias (una carpeta por rol, por correo), sin portal con navegación ni
permisos por área: **el flujo B completo necesita Cloud**.

## C · Agencia y marca

| # | Paso | Componente | Hoy | Hecho en |
|---|---|---|---|---|
| 1 | Entidad de la marca (`brand:<id>`) con branding, campañas, activos | Brand Studio + LIBRARY | Sí | — |
| 2 | Propuesta (Graphics / Vector) compartida para revisión | `ShareSource` Graphics/Vector, rendition por página/mesa | Solo Flow comparte | C6 |
| 3 | Anotaciones del cliente sobre elementos | Cloud: anclas `element_id`/`node_id`; Drive: comentarios generales | No | K1/K2 (con ancla), C4 (sin) |
| 4 | Diseño actualizado = versión nueva | `version_id` nuevo; comentarios viejos en la versión anterior; comparar | No | C4 |
| 5 | Aprobación de una versión | `approval` (modo `all` si hay dos aprobadores) | No | C4 / K1 |
| 6 | A producción | `production.preflight` + Share `production` de la versión `FINAL` | Preflight sí | C4 |
| 7 | Entrega final y paquete de marca | Share `delivery`; `brand_core.package` por el mismo transporte | Paquete por Drive aparte | C2 |
| 8 | Coherencia de marca antes de enviar | `brand_core.check` | Sí (Graphics) | — |
