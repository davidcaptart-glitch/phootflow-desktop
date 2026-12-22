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
6. Los 7 módulos (hecho, `library/modules.py`) y su enlace (hecho del lado de LIBRARY, `library/link.py`):
   ver §8.

## 8. Cómo se enlaza un módulo

Decisión (16/12/2026): **los módulos no escriben en LIBRARY**. LIBRARY lee lo que cada uno ya guarda
(`library/modules.py`, solo lectura, caché por firma) y deduce altas, versiones y «derivada de» / «se usa en». Así un
módulo no tiene que acordarse de avisar y nada se desincroniza. Lo que sí toca a cada módulo es poco: **aceptar lo
que se arrastra desde LIBRARY** (casi todos ya lo hacen) y **dejarse abrir** desde LIBRARY por el Shell.

### 8.1 Ids

Un archivo tiene el mismo id en todas partes: `library.catalog.asset_id(ruta)` = `flow_assets.asset_id(ruta)` =
`storage.registry.legacy_asset_id(ruta)` (sha1 de la ruta normalizada; lo comprueba `tests/test_library_link.py`).
En las relaciones se escribe `asset:<id>`. Las entidades de un módulo: la sesión de Events = `session:<huella de la
carpeta>` (`library.adapters.session_ref`). Ningún módulo tiene que guardar estos ids.

### 8.2 Qué lee LIBRARY de cada módulo (hecho, `library/modules.py`)

| Módulo | Produce (tipo en LIBRARY) | Consume | Cómo lo sabe LIBRARY | Relaciones que deduce |
|---|---|---|---|---|
| Events | sesión (`session`), fotos `photo.*` del análisis, entregas JPG `photo.jpeg` | RAW/JPG de la tarjeta | `analisis.json`, `revision.json`, `ajustes.json`, `Entrega/` | foto `belongs_to` sesión; entrega `derived_from` foto; revisión en `meta["events"]` |
| Studio | la misma foto con su revelado | fotos | `.phootflow/studio/<foto>.json` | `meta["studio"]` (editada, valoración de `ratings`) |
| Edits | la misma foto con capas; imágenes colocadas | fotos, imágenes | `.phootflow/edits/<foto>.json` | imagen de capa `used_in` foto (y `derived_from` si es la foto vectorizada); `meta["edits"]` |
| Graphics | diseño `design` (`diseños\*.json`) | fotos, imágenes, SVG | `el["path"]` de los elementos | foto `used_in` diseño; diseño `belongs_to` su marca; `derived_from` la foto vectorizada (`el["vectorized"]`) |
| Vector | `vector` (`vectores\*.pfvector`) | imágenes | nodos `image` (`href`) | imagen `used_in` vector; `derived_from` la foto vectorizada (`g["vectorized"]`) |
| Flow | `document.layout` (`flow\documentos\*.pfflow`, también solo autoguardado) | todo lo de su biblioteca | `doc["assets"]` y `el["path"]` | recurso `used_in` documento; su marca; `derived_from` la foto vectorizada |
| Fashion | `garment` (`fashion\proyectos\*.pffashion`) | imágenes, SVG | capas de las prendas (`orig`/`src`) | arte `used_in` proyecto |

Sesiones de Events que se leen: las de `biblioteca\sesiones_events.json` (se añaden al «Añadir carpeta» de LIBRARY,
`modules.add_sessions_under`) y las carpetas de fotos indexadas con trabajo de Events. Lo exportado fuera de estos
sitios (un PNG de Graphics guardado en el escritorio) entra si su carpeta se añade a LIBRARY; no hay más «alta».

### 8.3 Arrastrar desde LIBRARY (hecho del lado de LIBRARY)

LIBRARY arrastra un `QMimeData` con:

- `text/uri-list`: las rutas locales que existen (`QUrl.fromLocalFile`). **Basta con esto**: los lienzos de
  Graphics (`graphics_canvas.Canvas.dropEvent`), Flow (`flow.py`, `import_files` le da el mismo id), Vector
  (`vector_canvas`), Edits (`edits.py`) y Fashion (`fashion_canvas`, solo imágenes) ya aceptan archivos.
- `application/x-phootflow-library` (`library.link.MIME`): JSON `{"v": 1, "assets": [{"id", "ref", "path", "type",
  "name", "module"}]}`. Opcional: quien quiera saber qué es (p. ej. abrir un `.pfvector` como documento y no como
  imagen) lo lee con `library.link.read_payload(bytes(md.data(MIME)))`. No usar el MIME de Flow
  (`application/x-phootflow-asset`): son ids de *su* biblioteca y uno que no tenga no se coloca.

Pendiente en los módulos (de cada sesión, en sus archivos; ninguno es obligatorio para que funcione):

| Módulo | Qué falta | Tamaño |
|---|---|---|
| Events | nada: no tiene lienzo que reciba | — |
| Studio | soltar una foto = abrir su carpeta y elegirla (hoy no acepta soltar) | S |
| Edits | nada (acepta archivos); opcional: un `.pfvector`/SVG soltado como capa vectorizada | S |
| Graphics | nada; opcional: un `.pfvector` soltado como elemento `vector` y no como imagen | S |
| Vector | nada (coloca imágenes); opcional: un `.pfvector` soltado = pegar su contenido | S |
| Flow | nada (importa a su biblioteca con el mismo id) | — |
| Fashion | aceptar también SVG (hoy solo `DZ.IMAGE_EXT`) si se quiere arte vectorial | S |

### 8.4 Abrir desde LIBRARY (`library.link.open_target` / `entity_target`)

LIBRARY decide dónde se abre y llama al Shell; los módulos no llaman a LIBRARY:

| Qué | Destino | Llamada al Shell | Estado |
|---|---|---|---|
| foto (`photo.*`) | Studio; Edits si ya tiene capas (`meta["edits"]`) | `open_from_flow("studio"/"edits", ruta)` | Studio hecho; **Edits falta** |
| imagen recortada `image.cutout` | Edits | `open_from_flow("edits", ruta)` | **falta** |
| diseño `.json` | Graphics | `open_from_flow("graphics", ruta)` | hecho |
| `.pfvector` / `.svg` | Vector | `open_from_flow("vector", ruta)` | hecho |
| `.pfflow` | Flow | `open_from_flow("flow", ruta)` | hecho |
| `.pffashion` | Fashion | `open_from_flow("fashion", ruta)` | **falta** |
| sesión de Events (entidad) | Events | `open_session_file(archivo .phootflow o carpeta)` | hecho (ya existía) |
| marca, club, producto… | su espacio | `switch("ws:<id>")` | hecho |
| PDF, PNG exportado, otros | su programa de Windows | `os.startfile` | hecho |

Lo que falta en el Shell (`app.Shell.open_from_flow`, de la sesión de diseño) y en dos módulos:

1. **Edits** (S, Shell): antes de `self.edits.open_photo(path)`, abrir su carpeta como hace la rama de Studio:
   `self.edits.open_folder(os.path.dirname(path))`; hoy `open_photo` devuelve False si la foto no es de la carpeta
   abierta.
2. **Fashion** (S, Fashion + Shell): `FashionView.open_path(ruta)` que lea el `.pffashion` (su `id`) y llame a
   `load_project(id)`; en el Shell, `elif env == ENV_FASHION: self.fashion.open_path(path)` y el atributo
   `opens_fashion = True` en el Shell. Hasta que exista ese atributo, LIBRARY abre el `.pffashion` con Windows en
   lugar de cambiar a Fashion sin abrir nada.

Pruebas del lado de LIBRARY: `tests/test_library_link.py` (destinos, arrastre, ids) y `tests/test_library_ui.py`
(arrastre desde la rejilla, sesión abierta en Events).

### 8.5 Lo exportado fuera de lo que LIBRARY lee (D3, hecho del lado de LIBRARY)

`library.exports.record_export(ruta, derived_from=ruta_o_lista, module="graphics", workspace="")`: una sola llamada
tras guardar el archivo exportado, para lo que va **fuera** de las carpetas de §8.2 (el escritorio, la carpeta del
cliente; la usará «Exportar lo que ves»). Cola con un hilo y su propia conexión al catálogo: nunca bloquea ni lanza;
lo que falla queda en `exports.errors()`. Alta por referencia + `derived_from` **confirmada** (fuente «Al exportar»).
Llamarla para algo que LIBRARY ya lee no hace daño (mismo id). `exports.flush()` al cerrar o en pruebas. Pruebas en
`tests/test_library_exports.py`.

### 8.6 La ficha de una sesión de Events (decisión de David: en LIBRARY se ve lo editado)

`library.sessions` (sin Qt) + `library_ui.SessionSheet`: una entidad `session` no se pinta con áreas ni proyectos,
sino con lo **editado** delante (`Entrega/Color`; chips «Blanco y negro» y, solo si quedan en la carpeta,
«Originales» conservados). Las descartadas nunca se enseñan: solo se cuentan en la cabecera. Sin nada exportado, se
ven los originales conservados. Banda «Originales archivados (N, tamaño)» leída del índice de `Originales.zip` (mismas
rutas que `engine.originals_zip`/`_existing_zip`; rápido con 10 000 fotos) con cuántos están solo en el ZIP, y
«Recuperar originales» = `engine.restore_originals` en un hilo (con su fecha de antes, sin pisar nada); después,
LIBRARY se pone al día (la firma de la sesión incluye su carpeta). Pruebas en `tests/test_library_sessions.py`.

### 8.7 Library en Ctrl+K y en Academy

`actions/library.py`: acciones `library.*` del Shell (env «shell», sin teclas: abrir, buscar en todo, por decidir,
añadir carpeta o archivos, nueva entidad, repetidos, volver a leer). `library_actions.attach(shell)` las enlaza:
cada una enseña la pantalla (`shell_wiring.show_library`) y hace lo suyo. La llama `LibraryScreen` al crearse; para
que estén en Ctrl+K desde el arranque, el Shell debe llamarla una vez al instalarse (`shell_wiring.install`).
Guía de Academy `library-todo-junto` (en `tools/crear_guias_academy.py`). Pruebas en `tests/test_library_actions.py`
y `tests/test_academy_guides.py`.

### 8.8 Rendimiento con sesiones de 10 000 fotos (`python tools/bench_library.py [N]`)

Sesión sintética de 10 000 fotos (8 000 entregadas, 2 000 descartadas): primera lectura de los módulos (en el hilo)
25 s → ≈6–9 s, siguientes 1,4 → ≈0,8 s; abrir la sesión en la pantalla 12 s → ≈0,9 s. Cómo: los activos que traen los
módulos se escriben por lotes (`catalog.BATCH` por transacción, `_tx` anidable) y un activo sin cambios no se
reescribe; la ficha de la sesión no calcula el resumen de ENTITY HUB y lee con `Catalog.briefs` (solo las columnas y
claves de `meta` que usa, con `json_extract`); la rejilla pide miniaturas solo de lo que se ve (`want_visible`, pila
LIFO del cargador) y guarda en memoria como mucho `THUMB_CACHE`.

### 8.9 Arrastrar entre módulos y «Dónde se usa» (R3)

- **Arrastrar** (`library_drag.py`): la rejilla de Events y la tira de Studio arrastran rutas + `link.MIME` con
  `link.path_payload` (la ficha sin catálogo: id por la ruta, tipo por la extensión). Studio acepta lo soltado de
  LIBRARY, de otro módulo o del Explorador: elige la foto si es de su carpeta (o la añade a la tira), abre la carpeta
  si es de otra y abre una carpeta soltada. Nunca copia ni mueve.
- **Dónde se usa**: lo colocado en una prenda de Fashion (`FashionAdapter.used`) «se usa en» el `.pffashion`: el
  original (diseño de Graphics, imagen, SVG) o, si ya no está, la copia de `fashion/recursos`; la copia `derived_from`
  el original. `Catalog.usage(ref)` = `used_in` (documentos que lo usan) y `uses` (lo que usa), también en
  `asset_card`; el panel del archivo lo enseña en «DÓNDE SE USA» / «LO QUE USA» (clic = abrirlo en su módulo).

### 8.10 Sugerencias por carpeta, fecha y escena (`library/suggest.py`)

Lo ya confirmado enseña lo que falta: si al menos `MIN_SUPPORT` archivos de una carpeta, o del mismo día de captura
(`meta["captured"]`), son de X con `belongs_to` confirmado a mano y son la mayoría de los decididos (`MIN_SHARE`), los
demás se proponen como de X; la escena que vio la IA de Events (`meta["scene"]`, la más probable de `scene_ai`) suma
`SCENE_BONUS`, nunca basta sola. Fuentes «folder», «date», «scene», confianza ≤ `MAX_SCORE`, motivo en la nota.
Nunca entidades sensibles, nunca la sesión (eso ya es la carpeta), nada se confirma solo, lo rechazado no vuelve y
sin confirmaciones no propone nada. `proposals` = solo mirar; `suggest` = crearlas. En la pantalla: «Proponer por
carpeta y fecha» en Por decidir; en Ctrl+K, `library.suggest`.

### 8.11 Buscar por contenido: EXIF y etiquetas de la IA local (`library/content.py`)

Tras cada puesta al día, `library_ui.ContentThread` recorre en un hilo las fotos e imágenes locales que faltan
(`pending`: la firma `content_sig` = tamaño y fecha del archivo de ahora + `VERSION` + con o sin IA) y guarda en `meta`
cámara, objetivo, fecha y hora de captura, ancho, alto, orientación y `exif` (iso, diafragma, velocidad, focal), y con
CLIP las etiquetas `content` (hasta `MAX_LABELS`, cada una con ≥ `MIN_P`) y sus probabilidades. El modelo de imagen es
el de `scene_ai` y solo se usa si ya está descargado (Events lo descarga al pedir la IA de escena): LIBRARY nunca
descarga nada y sin él lee solo el EXIF (cuando aparezca el modelo, la firma cambia y se completan). Los textos de las
38 etiquetas están calculados de antemano (`tools/crear_embeddings_contenido.py`). Nombre, sinónimos, cámara y
objetivo entran en el texto de búsqueda, así que «puesta de sol», «piscina» o «ILCE-6700» encuentran las fotos sin más;
`find_by_content` busca por la clave. Leer no cuenta como modificar (`update_asset(touch=False)`), no toca el archivo
y nada sale del equipo.
