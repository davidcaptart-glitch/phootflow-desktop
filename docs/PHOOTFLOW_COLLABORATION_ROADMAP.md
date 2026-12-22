# PHOOTFLOW · Roadmap técnico de COLLABORATION

Estado: **aprobado el 17/12/2026** (C0, C1 —89738d2— y P1 —218a669— hechas; C2 espera aviso al coordinador).
**Ajustado el 17/12/2026 a la regla 0** y al estudio de escala aprobado (`docs/PHOOTFLOW_ESCALA.md`, ES-15/ES-16):
K1 sin bucket, K2 desde el almacenamiento del cliente, K5 solo en el perfil «máximo» (arquitectura §14). El trabajo
en equipo con cuenta (organizaciones, Workspaces, PDM) va en las fases W0–W8 de
`PhootFlow Capture Live/docs/16_COLLABORATION_IMPLEMENTATION_PLAN.md`. Arquitectura en
`docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md`; etapas de Storage (S…) y Protection (P…) en
`docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` §4 y `docs/hoja_de_ruta/plan_almacenamiento_S4.md`.

Criterio de orden (prioridad de David): **los 7 módulos + LIBRARY primero** (Library, Events y Flow al
principio); los Specialized Workspaces, después y solo por adaptadores. Lo local antes que Cloud (D-03).
Respecto al orden F1…F7 del encargo: la protección básica (F7) **se adelanta** antes de compartir más (hoy ya se
comparten fotos de clientes sin marca), y los portales (F5) van **después** de Cloud porque sin servidor no hay
permisos por persona.

| Fase | Contenido | Equivale a | Depende de | Tamaño | Transporte |
|---|---|---|---|---|---|
| C0 | Auditoría y arquitectura (estos documentos) | F0 | — | — | — |
| C1 | Núcleo `collab/` sin Qt: `model`, `store` (SQLite), `refs` (LIBRARY + registro, alta perezosa de versiones), `policy` (con motivos y casos JSON), `spaces`, `shares` (resolución a lista, `follow`), `activity` | F1 | S1 (hecho) | M | — |
| P1 | `protection/`: perfiles BASIC…MAXIMUM como datos, marca de agua (central, repetida, logo de `brand_core`, texto), renditions por versión con caché, política de descarga | F7 (básica) | S1 | M | — |
| C2 | Transporte Drive único (`collab/transport/drive.py` sobre `flow_share`); Events deja `Worker.upload` (fin del enlace público eterno); Flow y `brand_core.package` por el mismo camino; caducidad que cumple PhootFlow; migración de `doc["shares"]`; estado «Compartido» para LIBRARY | F2 | C1, P1, S3 (hecho) | L | Drive |
| C3 | Selección y vuelta: `selection` con propósito; comentarios de Drive → sugerencias en la bandeja (`inbox`, generaliza `flow_notify`); confirmar → solo `ratings.client` (conservar/descartar de Events, las estrellas y la marca del fotógrafo no se tocan; decidido el 22/12/2026), tareas «retocar» con la versión comentada; un texto que dice las dos cosas no sugiere nada; LIBRARY «Seleccionadas por el cliente» | F3 (selección) | C2 | M | Drive |
| C4 | Revisión y aprobación: `review_request`, participantes, modos any/all/quorum, estados DRAFT…ARCHIVED, aprobación por `version_id`, `FINAL` bloquea en el registro; adaptadores de Flow (migración de estados), Brand, Signage, Tattoo; informe PDF común (`flow_review`); comentarios sin ancla con hilos, menciones, resolver/reabrir | F4 + F3 (comentarios) | C3 | L | Drive (sin verificar) |
| C5 | ENTITY HUB sobre `collab` (D-14): miembros → participants, revisiones → `collab.review`, `portal_plan` → `collab.shares.plan`; publicar el portal por Drive como carpetas por rol (limitado, dicho en la interfaz) | F5 (parcial) | C4 | M | Drive |
| C6 | Contextual en los 7 módulos: acción `shell.share` y panel de colaboración en el registro de acciones; `ShareSource` de Events, Studio, Edits, Graphics, Vector, Flow, Fashion; pantalla COLLABORATION HUB en el Shell; visor de revisión con antes/después | — | C4 | L | Drive |
| K1 | PhootFlow Cloud (D-03 sin Storage de clientes, ES-15): migraciones `006_organizaciones` y `007_colaboracion` (ID-14; `organizacion_id not null` en todo, organización personal ES-04, cuotas de coordinación ES-05), función `compartir` (política en TS con paridad; devuelve metadatos y **enlaces del firmante** A/B/C por lotes, estado «galería en pausa»; **sin bucket**: las renditions con marca se suben al almacenamiento del cliente), invitaciones por enlace mágico emitido por COLLABORATION (D-48), revocación inmediata, caducidad en el servidor y contraseña, actividad; transporte `cloud` | F2 (invitados) | C6, D-17, D-18 | XL | Cloud (metadatos) |
| K2 | Portal web (`PhootFlow-Mobile/apps/portal`): galería con selección real que **carga imágenes y descargas desde el almacenamiento del cliente** (URL firmada), comentarios y anotaciones por región (anclas §7.5), aprobación verificada, descargas por política; portales de ENTITY HUB con apariencia de marca y secciones configurables | F5 + F3 (anotaciones) | K1 | XL | Cloud (metadatos) |
| K3 | Notificaciones fuera de PhootFlow: correo transaccional desde la función, preferencias por persona y proyecto, resumen diario/semanal; **Broadcast desde la base en canales privados** para la bandeja (ES-10) | F6 (parte) | K1, D-17 | M | Cloud |
| K4 | Team Workspace: miembros con cuenta en la organización, tareas con responsable y fecha ligadas a activos/revisiones/pasos de ENTITY HUB, equipos | F6 | K1 | L | Cloud |
| K5 | Protección avanzada: marca dinámica por invitado **solo en el perfil «máximo»** y con aviso del coste para el cliente (una vista por invitado en su almacenamiento; ES-16, R-16), código de prueba, id de proyecto, registro de descargas, sesiones | F7 | K2 | M | Cloud (metadatos) |
| H1–H5 | Historial, hitos y ramas de cada archivo (arquitectura §15, `16_PDM_HISTORY_AND_BRANCHES.md` §10): H1 motor `history/` sobre `storage/registry` + importar versiones de Flow/Fashion/workspaces; H2 panel común y adaptadores de los 7 módulos; H3 ramas (y Studio); H4 proponer alternativas al cliente; H5 en Workspaces (ramas con la reserva del archivo entero, D-99) | — | S1 (H1), maqueta (H2), C4 (H4), W4 (H5) | L | Local (H5: Workspace) |
| W | Workspaces por `ShareSource` (Sports, Celebration, Portrait, Nightlife, Brand, Signage, DTF, Product, Tattoo, Real Estate, Engraving…) | F8 | C6 (local) / K2 | S c/u | Los dos |

## Criterios de aceptación por fase

| Fase | Se da por hecha cuando |
|---|---|
| C1 | Prueba: un grant nunca alcanza nada fuera de `share_item`; compartir una carpeta con subcarpeta y archivo privados no los incluye; mover el archivo no rompe la referencia (registro); motivos de `policy` en español; casos JSON listos para la paridad |
| P1 | Marca repetida/central/logo sobre sintéticas; rendition ≤ tamaño del perfil; original con el mismo hash; caché por (versión, perfil) |
| C2 | Galería de Events con marca, sin descarga en el visor, revocable; ninguna llamada a `share_link` fuera de `collab/transport`; los Shares de Flow antiguos siguen con sus comentarios tras migrar; caducidad cumplida al abrir PhootFlow y dicha en la ventana |
| C3 | Comentario «elegida» en Drive falso → sugerencia en la bandeja → confirmar → `ratings.client` visible en Studio, XMP, Flow y LIBRARY; deshacer lo devuelve |
| C4 | Reexportar una foto aprobada deja la aprobación en la versión vieja y el elemento «Listo para revisión»; modo `all` con dos aprobadores; `FINAL` bloquea la versión; informe PDF de una revisión de Events |
| C5 | `tests/test_entity_hub.py` sigue verde con ENTITY HUB sobre `collab`; miembros y decisiones antiguos migrados; el botón de Library publica de verdad o dice por qué no |
| C6 | «Compartir…» desde los 7 módulos con el mismo diálogo; el panel muestra comentarios y revisión del objeto; abrir desde la bandeja lleva al módulo con `Shell.open_in` |
| K1 | Invitado sin cuenta de Google comenta y selecciona; revocar corta en la siguiente petición; caducidad y contraseña en servidor; paridad de política Python/TS; aislamiento entre dos organizaciones probado con RLS; **ningún byte de un cliente pasa por Cloud** (almacén de ensayo que registra quién escribe); prueba de carga con 1.000 usuarios sintéticos y monitorización con alertas antes de abrir (ES-13) |
| K2 | Los flujos A, B y C completos con Cloud falso + uno real; anotación por región en foto, por elemento en Graphics y en el patrón en Fashion |
| K3 | Correo de invitación y de «selección recibida» con preferencias respetadas |
| K4 | Tarea asignada a un miembro ligada a una revisión, visible en su bandeja |
| K5 | Con el perfil «máximo», marca distinta por invitado y trazable a él, avisando del coste; con los demás perfiles, una vista por versión y perfil; registro de descargas |

## Qué hace cada sesión (para no pisarnos)

| Pieza | Dueño |
|---|---|
| `collab/`, `protection/`, `collab_ui/` (nuevos) | Sesión de COLLABORATION |
| Enganche en `app.py` (Events: `Worker.upload` → `collab`) | Sesión de Events, con la función de `collab` |
| Pestaña «Compartir» de `flow.py` | Sesión de Flow |
| `library_ui.py` (estado compartido, filtros, botón de portal) | Sesión de Library, con `collab.status_many` |
| `entity_hub/hub.py` (C5) | Sesión de ENTITY HUB/Library, con `collab` |
| `storage.status`, SyncManager | Sesión de Storage (S4) |
| Distribución visual del HUB y del panel | Sesión de diseño «Photoflow UI design inspirado en Affinity» |
| Migraciones 006/007 (ID-14), función `compartir` | Sesión de COLLABORATION con aprobación expresa de David (nunca tocar 003) |

## Decisiones que bloquean

- **C1–C6**: ninguna nueva salvo aprobar esta arquitectura y D-13, D-14, D-15, D-16, D-20. D-05 (`drive.file`)
  conviene en C2: todo lo compartido lo crea la app.
- **H1–H5**: CO-21…CO-28 aprobadas el 17/12/2026 (D-95…D-102); **CO-29…CO-35** (historial por acciones y ramas automáticas
  al deshacer, arquitectura §15) aprobadas el 17/12/2026 (D-127…D-133): cambian H1 (acciones, puntos cada 50 + deltas, limpieza con detalle 30 días) y H2 (nombres de Graphics).
- **K1+**: D-17 (correo), D-18 (portal), D-21 (retención: por ES-17 queda solo para metadatos y actividad) y el
  precio. D-19 quedó resuelta por D-48; las cuotas son de coordinación (ES-05).
