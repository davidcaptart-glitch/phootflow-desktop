# PHOOTFLOW LIBRARY — catálogo universal, entidades y relaciones

Estado: **fase 1 hecha** (motor sin interfaz, `library/`). La ventana entra por `library_ui.open_library(shell)`
(botón «Library» del carril, puesto por la sesión del estilo; mientras no exista el módulo enseña «en desarrollo»).

## 1. Auditoría (16/12/2026)

| Qué existe | Dónde | Qué hace | Decisión |
|---|---|---|---|
| Biblioteca de Flow | `flow_assets.Library`, `flow\biblioteca.json` | Recursos por referencia (id = SHA-1 de la ruta), 6 `kind` fijos, etiquetas, favoritos, colecciones y carpetas inteligentes | Sigue siendo de Flow (colecciones). LIBRARY usa **el mismo id** y la lee con `sync_flow_library` (solo lee). No se toca `flow_assets.py` (tiene dueño). |
| Registro de archivos | `storage/registry.py` | UUID por archivo, versiones por SHA-256, ubicaciones por proveedor, `legacy_id` = id de Flow | Es la capa de almacenamiento. LIBRARY guarda `file_ref` cuando lo conoce; no lo duplica ni lo toca. |
| Marcas | `brand_core` (BRAND STUDIO) | Única gestión de identidad (Flow y Graphics ya delegan) | Entidad `brand:<id>` por adaptador. Logos, recursos y manuales = activos suyos. |
| Clubes | `sports/` (un `.pfsports` por club) | Temporadas, equipos, deportistas con consentimiento, eventos, sesiones, asignaciones foto↔deportista confirmadas | Entidades por adaptador; **solo** las asignaciones confirmadas entran. Nada de caras. |
| Productos | `product/` | Proyectos con carpeta, productos, variantes, imágenes con papel y origen | Entidades por adaptador; las imágenes «muestran» su producto. |
| Clientes, empresas, personas, campañas, proveedores | — | No había un sistema (solo textos sueltos: `client` en Product/Portrait, contactos en Celebration) | Entidades **propias** de LIBRARY (`lib:<id>`). Los textos sueltos no se migran solos. |
| Fashion, Celebration, Portrait, Nightlife, DTF… | sus proyectos | Proyectos de workspace | Fase 2: adaptadores (mismo patrón). Hoy se indexan sus archivos por extensión. |

## 2. Fuente de verdad

- **Activo** = archivo por referencia; nunca se copia, mueve ni borra (`remove_asset` solo quita la ficha).
- **Entidad** = la del workspace donde vive (adaptador, solo lectura: `editable_in`) o propia de LIBRARY.
- **Relación** = guardada en LIBRARY (con estado y rastro) o implícita del workspace (calculada al leer).
  Una relación rechazada en LIBRARY anula la implícita igual («esta foto no es de este equipo»).

`%APPDATA%\PhootFlow\biblioteca\catalogo.db` (SQLite WAL): `asset`, `entity`, `relation`, `trail` (rastro de
clasificaciones y decisiones), `history` (de entidades).

## 3. Tipos como datos

`assets/library/tipos_activo.json`, `tipos_entidad.json`, `relaciones.json`; los del usuario en
`%APPDATA%\PhootFlow\biblioteca\{tipos_activo,tipos_entidad,relaciones}\*.json` mandan por id. Un workspace nuevo
añade sus tipos con un JSON: no se toca código. Subtipos por `parent` (`photo.raw` es una `photo`); metadatos por
tipo (`meta`, heredan del padre y de `meta_from`); `clean_meta` conserva lo que no conoce. Las secciones de cada
tipo de entidad definen su ficha dinámica (`entity_view`). Los «metadatos de deporte» de un activo (club, equipo,
temporada…) **no se copian**: salen de sus relaciones (`asset_card(...)["facets"]`).

## 4. Relaciones y búsqueda

Predicados tipados con sujeto/objeto admitidos (`Schema.allowed`) y `contains` (agrupa: `owns`, `has`). Se
rechazan ciclos de contención. `closure` baja por `contains`; `assets_of` reúne los activos relacionados con todo
eso más los de las carpetas de entidades con `data["folder"]` (sesiones, proyectos), sin una fila por foto.
`find(related=[A, B], any_related, types, text, module, workspace, status, tags, since/until, publishable)`
combina criterios; `find_entities(types, related_to, deep)` para «deportistas de un equipo».

## 5. IA y clasificación

Todo lo inferido entra **sugerido** con fuente y confianza (`suggest`): nunca se confirma solo, lo rechazado no
vuelve, lo confirmado no lo toca. Fase 1: tipo por extensión/contenido, subtipo por palabras de la ruta
(`suggest_type`, solo propone), pertenencia por nombre (`suggest_from_names`, ≤ 0,6, nunca personas sensibles),
duplicados (`duplicates`, solo informa). El tipo puesto a mano queda fijado.

## 6. Privacidad y permisos

`perms.visibility` por activo y entidad (privado por defecto). `privacy(aid)` bloquea publicar si el activo muestra
(relación `depicts` **confirmada**) a alguien sensible sin permiso: deportistas con el consentimiento de
CELEBRATION/SPORTS (`consent_state`), personas propias sin `consent_publish = "si"`. Sin reconocimiento facial.

## 7. Fases

1. Motor (hecho): esquema, catálogo, entidades propias, relaciones, búsqueda, vistas como datos, adaptadores
   Brand/Sports/Product, privacidad. Pruebas en `tests/test_library.py`.
2. Adaptadores Fashion, Celebration, Portrait, Nightlife, DTF, Engraving, Signage; `client`/`brand` de texto de
   Product/Portrait como **sugerencias** hacia entidades.
3. Ventana `library_ui` (búsqueda por relaciones, ficha de entidad, ficha de activo, sugerencias por decidir).
4. Metadatos EXIF y de contenido en segundo plano; CLIP de AI Core para clasificar (siempre sugerido).
5. ENTITY HUB encima (áreas, plantillas, roles, actividad, portal) — ver `docs/entity_hub_arquitectura.md`.
