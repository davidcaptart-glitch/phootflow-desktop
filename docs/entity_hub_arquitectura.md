# ENTITY HUB — gestión creativa completa de una entidad

Estado: **fase 1 hecha** (motor sin interfaz, `entity_hub/hub.py`). Capa transversal sobre LIBRARY: no es un
entorno ni un workspace, y no tiene entidades, proyectos ni activos propios.

## 1. Auditoría (16/12/2026)

| Pedido | Qué existe | Decisión |
|---|---|---|
| Clientes, empresas, organizaciones, personas | Entidades propias de LIBRARY (`lib:<id>`) | Se usan tal cual. |
| Marcas, FLOW BRAND | `brand_core` (BRAND STUDIO), Flow y Graphics delegan en él | Entidad `brand:<id>` por adaptador; la apariencia del portal sale de su paleta y su logo. |
| FLOW COLLECTIONS, Asset Management | `flow_assets.Library`; LIBRARY indexa con el mismo id | Las áreas consultan LIBRARY. Las colecciones de Flow siguen en Flow. |
| Clubes (SPORTS STUDIO) | `sports/` por adaptador de LIBRARY | Equipos, deportistas, temporadas, competiciones y fotos confirmadas, sin copiar. |
| FASHION, PRODUCT | Product por adaptador; Fashion por tipo de archivo (adaptador en la fase 2 de LIBRARY) | Áreas «Equipaciones», «Prendas», «Productos». |
| PROJECT MANAGEMENT | No hay un sistema común (cada workspace guarda su proyecto) | Proyecto o campaña = entidad de LIBRARY relacionada (`owns`/`has`) con pasos de plantilla. Los proyectos de cada workspace siguen donde están; se relacionan por su carpeta o sus archivos. |
| COLLABORATION, permisos, portales | Diseñado en `docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` (`collab/…`), **sin implementar**; hoy solo `flow_share` (Drive) y el portal de marca de `brand_core/package.py` | ENTITY HUB no crea otro: guarda miembros, roles y revisiones con el **vocabulario de permisos de COLLABORATION** y entrega el portal como `portal_plan` (forma de Share: lista explícita + grants). Publicarlo será de COLLABORATION. |
| Storage Manager | `storage/` (registro, proveedores) | Los activos son referencias; no se mueve ni copia nada. |

## 2. Qué guarda (y qué no)

`%APPDATA%\PhootFlow\entity_hub\entidades\<huella de la ref>.json`: plantilla elegida, áreas ocultas/propias/orden,
miembros, portal, revisiones y registro. Nada más: el nombre, los datos, los proyectos y los archivos son de
LIBRARY (y de los workspaces). JSON dañado → `.dañado-<fecha>` y se empieza vacío.

## 3. Áreas y plantillas

`assets/entity_hub/plantillas.json` (las del usuario en `entity_hub\plantillas\*.json` mandan por id, también al
elegir por tipo): General, Club deportivo, Empresa, Restaurante, Marca de moda, Artista o estudio. Un área es una
consulta (`kind` assets/entities/people/projects/overview/collaboration/activity/archive; `asset_types` con
subtipos, `entity_types`, `predicates`, `workspaces`, `group_by`). Un activo aparece en todas las áreas que
encajan, sin copia; una versión nueva del archivo se ve a la vez en todas. Lo archivado solo sale en «Archivo».
La estructura se cambia por entidad (`set_template`, `customize_areas`: ocultar —nunca el resumen—, añadir,
ordenar).

## 4. Proyectos

`new_project(ref, nombre, plantilla)` crea la entidad de LIBRARY (proyecto o campaña) con los pasos de
`project_templates` (p. ej. «Lanzamiento de equipación»: identidad, camisetas, mockups 3D, sesión, cartelería,
vídeo, publicaciones, producción, aprobación, entrega; cada paso con su workspace y tipos de activo) y la relaciona
con la entidad. `project_status` dice qué activos hay de cada paso.

## 5. Miembros, roles y permisos

`assets/entity_hub/roles.json`: Dirección, Comunicación, Entrenador/a, Deportista, Proveedor de equipaciones,
Fotógrafo/a, Cliente, Solo ver. Permisos = los de COLLABORATION (`view, select, comment, annotate, review,
approve, download.preview|final|original, upload, edit, manage`). **Pertenecer no da nada**: alcance explícito por
áreas, proyectos o entidades (su equipo, él mismo); `extra`/`denied` por miembro. Lo bloqueado por privacidad
(LIBRARY `privacy`: personas sin permiso de publicar, menores sin firma) o marcado `perms.portal = false` solo lo
ve quien gestiona o la persona que sale. `can(ref, miembro, acción, activo|área)` responde con el motivo.

## 6. Revisión, actividad y portal

- `comment` y `decide` (aprobar / pedir cambios / rechazar) con permiso; aprobar pone el activo «aprobado» en
  LIBRARY con rastro. La decisión vale para esa versión: si el archivo cambia, vuelve a «pendiente».
- `activity`: activos nuevos y cambiados, cambios de tipo y estado, entidades y relaciones (historial de LIBRARY
  de todo lo que contiene), proyectos, miembros, permisos, portal y revisiones.
- `set_portal` (áreas, proyectos, archivos sueltos de más o de menos, título, apariencia de la entidad o tuya,
  caducidad manual) y `portal_plan`: elementos explícitos (lo privado, fuera y dicho en `notes`) y un grant por
  miembro limitado a su alcance. `transport = None` hasta COLLABORATION.

## 7. Fases

1. Motor (hecho). Pruebas en `tests/test_entity_hub.py`.
2. Ventana (dentro de `library_ui`: la ficha de una entidad abre su hub; desde un activo, sus entidades).
3. Publicar el portal con COLLABORATION (Drive primero, PhootFlow Cloud si se aprueba); selecciones y anotaciones
   por región vuelven como revisiones.
4. Avisos de actividad y resumen semanal por entidad.
