# Cómo se enlazan los 7 módulos entre sí y con LIBRARY

Estudio del 16-12-2026, solo de lectura: no se ha cambiado código. Se ha leído en la rama `main`, con el árbol lleno
de cambios de otras sesiones que aún no están guardados. Es una **propuesta para que David la apruebe**. Lo visual
manda la sesión de diseño. Lo que afecta al catálogo se cuadra con el contrato «Cómo se enlaza un módulo» de
`docs/library_arquitectura.md`, que la sesión de Library aún no ha escrito; la §6 dice qué le propongo.

Maquetas (lienzo para aprobar): **https://claude.ai/artifact/KagGzwj6ajFtUbwFNBHwiJ**

Tamaño: **S** = menos de medio día · **M** = 1–3 días · **L** = más de 3 días.

---

## 1. Mapa actual (leído del código)

### 1.1 Las puertas del Shell (`app.py`, `shell_wiring.py`)

Hoy hay **siete puertas distintas** para «llevar algo a otro módulo». Cada una nació para un caso concreto:

| Puerta | Dónde | Qué hace | Quién la usa | Límite |
|---|---|---|---|---|
| `switch(env)` | `app.py:3309` | Cambia de módulo **conservando la carpeta**: Studio y Edits abren la misma carpeta y Graphics la recibe con `set_folder`. Guarda lo del módulo que se deja. Pasa por la licencia (`_can_enter`). | carril, Ctrl+Tab, menú Ver, pestañas de la sesión, Academy («Llévame»), Library | solo pasa la carpeta, no un archivo ni una selección |
| `open_from_flow(env, ruta)` | `app.py:3582` | Abre un archivo en Studio (busca la foto en la tira), Edits, Graphics, Vector o Flow | Flow («Abrir en…», `flow.open_in`), **Library** (`open_asset`), BRAND STUDIO (manual) | se llama «de Flow» aunque ya la usan otros; **no admite Events ni Fashion** |
| `edit_in_studio` / `edit_in_edits` | `app.py:3562-3577` | Desde la revisión de Events: la foto pasa a Studio o Edits con los ajustes de Events (`studio_start`). Al volver, `back_to_review` la aprueba y sigue con la siguiente. | `Main.request_studio` / `request_edits` (revisión y menú Foto) | es el único recorrido de ida y vuelta, y solo existe entre Events y Studio/Edits |
| `studio_to_edits(ruta)` | `app.py:3594` | «Editar en Edits» desde Studio, partiendo del revelado de Studio | botón que pone `edits.attach_studio_button` | — |
| `open_session_file(ruta)` | `app.py:3200` | Un `.phootflow` o una carpeta → Events | doble clic en el Explorador, workspaces | — |
| `open_workspace_file(ruta)` | `app.py:3511` | `.pftattoo`, `.pfdtf`… → su workspace | Fashion → DTF («Abrir el trabajo»), argumentos | — |
| `open_folder_in(carpeta, destino)` | `app.py:3275` | Una carpeta → un módulo o un workspace, con el tipo de sesión y el perfil | «Abrir carpeta» (`ModeDialog` + `workspace_context`) | — |

También están `borrow_view` / `return_views` (`app.py:3527`). Prestan la **misma** VectorView o GraphicsView a un
workspace (Tattoo, Engraving, Signage, Brand), que la muestra debajo de una `BorrowBand` con «Volver». Por ahora
solo se prestan Vector y Graphics.

### 1.2 Pareja a pareja

Columnas: qué se pasa, cómo y desde dónde. «—» = no hay enlace directo (solo por archivo en el disco).

| De → a | Qué se pasa | Cómo | Desde dónde |
|---|---|---|---|
| Events → Studio | la foto + los ajustes equivalentes de Events | `edit_in_studio` → `studio.edit_for_events` | revisión («Retocar en Studio»), menú Foto |
| Studio → Events | la edición de Studio sustituye a la de Events en la entrega (recorte en Entrega, el resto en Formatos) | `_events_override` en el JSON de Studio; Events lo lee al exportar (`export_events`) | volver a la revisión (`back_to_review`) |
| Events → Edits | ídem | `edit_in_edits` → `edits.edit_for_events` | revisión, menú Foto |
| Edits → Events | ídem | `_events_override` en el documento de Edits | volver a la revisión |
| Studio → Edits | la foto partiendo del revelado de Studio | `studio_to_edits`; Edits hace `refresh()` al entrar | botón «Editar en Edits» (`attach_studio_button`) |
| Edits → Studio | — (Edits parte del revelado de Studio, pero no hay botón de vuelta) | — | — |
| Studio/Edits → Events (otras fotos) | la edición de una foto se copia a otras de la sesión | `propagate.Propagator` (grupos de ajustes y capas) | revisión de Events (`app.py:2649`) |
| Events → Graphics | fotos de la sesión ordenadas (nitidez, ojos, caras; la editada de Entrega/Color si existe) | `graphics_magic.session_photos` lee `analisis.json`; `switch` pasa la carpeta | Graphics › «Diseñar con las fotos de la sesión» |
| Events → Flow | fotos con su análisis; capítulos por la hora EXIF y momentos (CLIP) | `flow_assets.scan_events` (usa `graphics_magic`), `flow_story`, `flow_moments` | Flow › biblioteca («Escanear la sesión»), «Maquetar con fotos…» |
| Studio/Edits → Flow | sus resultados como recursos | `flow_assets.scan_studio` / `scan_edits` | Flow › biblioteca |
| Flow → Studio/Edits/Graphics/Vector | el recurso, para editarlo | `open_from_flow` | Flow › clic derecho «Abrir en …» |
| Events → Vector | la foto (el JPG de Entrega o la vista) convertida a SVG | `vectorize_ui.convert_to_vector` (AI Core) | Ctrl+K «Convertir la foto en vector…» |
| Studio → Vector | el revelado convertido a SVG | ídem | botón «Versión ilustrada» |
| Edits → (Edits) | la foto con sus capas, vectorizada como capa de imagen | ídem; se queda en Edits | Capa › Nueva › «Convertir en vector» |
| Graphics ↔ Vector | — no hay enlace. Se pasa por SVG en el disco o por el portapapeles, y cada uno tiene su propio Buscatrazos, importador e historial (`modulos_pendientes` G3) | archivo SVG | — |
| Graphics/Vector → Flow | diseños y vectores como recursos pintados en vector | `flow_assets.scan_graphics` / `scan_vector`, `flow_render` | Flow › biblioteca |
| Graphics ↔ Flow | la marca (paleta y fuentes) | `brand_core.apply` (las dos delegan) | panel Marca / `BrandDialog` |
| * → Fashion | imágenes o SVG del disco, **copiados** a `fashion\recursos` recordando el original (`original_changed`) | `fashion_design.import_asset`; soltar archivos en el patrón | «Imagen…», «Vector…» (vectoriza con AI Core) |
| Graphics → Fashion | — no hay enlace: hay que exportar un PNG y luego importarlo | — | — |
| Fashion → DTF (workspace) | zonas de impresión a 300 ppp, por referencia | `fashion_dtf.send` + `Shell.open_workspace_file` | botón «Enviar a DTF» |
| Fashion → Flow / Graphics | — (las imágenes de producto se guardan en el disco) | `fashion_shots` | «Guardar imagen…» |

**Arrastrar entre módulos**: hoy no hay un formato común.
- Flow usa `application/x-phootflow-asset` (`flow.py:42`), solo para su propia biblioteca.
- Graphics usa `GE_MIME`, que viene de lo descargado de internet, y `CLIP_MIME` para el portapapeles.
- La tira de Edits arrastra URL de archivo (`edits_layout.py:368`).
- Vector tiene un portapapeles propio más SVG.
- Aceptan que les suelten archivos: Flow, Edits, Vector, Fashion y Graphics.
- **Library y Events no dejan arrastrar nada hacia fuera.**

### 1.3 Cada módulo con LIBRARY

LIBRARY (`library/`, `library_ui.py`, `entity_hub/`) **solo lee**. Ningún módulo le escribe:

| Módulo | Entra en Library… | Sale de Library… |
|---|---|---|
| Events | si se indexa la carpeta a mano (`Catalog.index_folder`) o por la biblioteca de Flow | — (ni abrir en Events ni la sesión como entidad) |
| Studio | por la carpeta (archivos) | «Abrir» de una foto → **Studio** (`OPEN_ENV["photo"]`) |
| Edits | por la carpeta | — (las fotos van a Studio) |
| Graphics | por `sync_flow_library` (si Flow lo escaneó) | «Abrir» de un diseño → Graphics |
| Vector | ídem | «Abrir» de un `.pfvector`/SVG → Vector |
| Flow | `sync_flow_library` (botón «Leer la biblioteca de Flow»; mismo id SHA-1 de la ruta) | «Abrir» de `document.layout` → Flow |
| Fashion | por extensión, si se indexa la carpeta | — (`open_from_flow` no admite Fashion) |

Además:
- Library llega a las entidades de los workspaces con adaptadores (`library/adapters.py`: marcas, clubes de SPORTS,
  productos) y las abre «en su espacio» con `switch("ws:…")`.
- Los predicados `derived_from` («sale de») y `used_in` ya existen en `assets/library/relaciones.json`, pero **nadie
  los escribe**.
- La columna `file_ref`, que apunta a `storage/registry`, existe, pero nadie la rellena.
- Library sale del carril (`shell_wiring.open_library`) en una **ventana aparte** (`LibraryWindow`, un QDialog). La
  propuesta C aprobada la pone dentro de la zona de trabajo del Shell, pero eso **aún no está enganchado**.

### 1.4 Piezas comunes que ya enlazan

- **`workspace_context`**: `contexto.json` guarda por carpeta dónde se trabajó (`used`). Es la base para que el
  recorrido se recuerde (§3).
- **`SessionTabs.order`** (`shell_bars.py:258`): el recorrido Events › Studio › … de la sesión. Solo vive en memoria:
  se pierde al cerrar.
- **`actions/`**: tienen registro Shell, Graphics, Vector y Edits; Events, Studio, Flow y Fashion siguen con tuplas.
  No hay ninguna acción «Abrir en…» ni «Enviar a…» en el registro, así que Ctrl+K y las recetas de Academy no
  pueden encadenar módulos (salvo «Llévame», que hace `switch`).
- **Academy `runner`**: `take_me` cambia de entorno. Las recetas ya pueden tener pasos de varios entornos
  (`envs_of`), así que son el sitio natural para un «recorrido guiado».
- **AI Core vectorizar**: el resultado se lleva a 6 destinos (`import_as`: svg, graphics_vector, vector_nodes,
  file_svg, file_png, library). El destino `library` es la biblioteca de `ia\vectores` más `flow_assets`, **no**
  LIBRARY.
- **`brand_core`**: una sola marca para Graphics, Flow y BRAND STUDIO. Es el modelo de «una fuente, muchos
  módulos» que funciona.

### 1.5 Lo que está a medias o duplicado

1. **Tres catálogos de archivos, más cuatro almacenes privados.**
   - Los tres catálogos:
     - `flow\biblioteca.json` (`flow_assets.Library`): el id es el SHA-1 de la ruta;
     - `almacenamiento\registro.db` (`storage/registry`): UUID estable, versiones por SHA-256 y `legacy_id`, que es
       el mismo id que el de Flow;
     - `biblioteca\catalogo.db` (`library/`): el mismo id que Flow, con `file_ref`.
   - Los almacenes privados: Graphics `diseños\subidos` + `enlaces.json`, Fashion `fashion\recursos`, AI Core
     `ia\vectores` y Edits `edits\capas`.
   - Comparten el id de Flow, pero **no se escriben entre sí**: Library tiene que leer a mano la de Flow, y el
     registro no lo usa nadie fuera de Library.
   - El id por ruta se rompe al mover un archivo; justo eso es lo que resuelve el registro.
2. **Siete puertas para abrir** (§1.1). La que usan los demás se llama «de Flow» y le faltan Events y Fashion.
3. **Cuatro formatos para arrastrar** (§1.2). Library y Events no dejan arrastrar.
4. **El recorrido no se guarda.** Las pestañas lo enseñan, pero al reabrir la sesión empieza de cero.
5. **Library en una ventana aparte**, cuando lo aprobado es la pantalla C dentro del Shell.
6. **Exportar**: `export_current` lleva la tabla de 6 módulos y Fashion entra por el nombre de la función; ninguna
   exportación deja rastro de qué salió de qué (`derived_from`).
7. **La ida y vuelta solo existe entre Events y Studio/Edits.** En los demás pasos se va, pero no se vuelve con el
   resultado.
8. Un menú de la ventana anuncia «Vista: Dividida / Cuatro (llega en la fase 3)», que aún no está hecha. La lleva la
   sesión de Vector (`shell_views.py`, `export_visible.py`; todavía no están en el repositorio).

---

## 2. Mapa propuesto

Hay una idea de fondo: **una puerta, una referencia, un notario**.

- **Una puerta**. `Shell.open_in(destino, ref, desde=…, volver=…)` sustituye a `open_from_flow`, `edit_in_*` y
  `studio_to_edits`; las de hoy quedan como alias.
  - `destino` es un módulo, un workspace o «su sitio».
  - `ref` es una ruta, un id de Library o una lista de ellos.
  - Con `volver` hay ida y vuelta: a la vuelta se recibe el resultado, como hoy hace `back_to_review`.
- **Una referencia**. El formato `application/x-phootflow-asset` de Flow pasa a un módulo común (`asset_ref.py`): un
  JSON con `[{aid, path, module, kind}]`, y además las URL de archivo para quien no lo entienda.
  - Todo lo que se arrastra (Library, la tira de Events, Studio y Edits, las páginas de Flow, los elementos de
    Graphics y Vector) lleva ese formato.
  - Todo lo que acepta soltar lo entiende.
- **Un notario**. Es LIBRARY. Los módulos le **avisan**, nunca esperan su respuesta:
  - `record_saved` al guardar un documento;
  - `record_export` con `derived_from` → los originales;
  - `record_placed` con `used_in` → el documento donde se colocó.
  - Library lo guarda en segundo plano: si falla, no pasa nada en el módulo.

```mermaid
flowchart LR
  subgraph SHELL["Shell · carril · pestañas con el recorrido · vista Una / Dividida / Cuatro"]
    direction LR
    EV[Events] -- "Retocar ↔ volver (open_in + volver)" --> ST[Studio]
    ST -- "Editar en Edits ↔" --> ED[Edits]
    EV -- "Retocar ↔" --> ED
    EV -- "Maquetar con fotos / arrastrar" --> FL[Flow]
    ST -- "Versión ilustrada" --> VE[Vector]
    VE -- "Colocar en Graphics / Flow" --> GR[Graphics]
    GR -- "Llevar a una prenda" --> FA[Fashion]
    GR -- "arrastrar / colocar" --> FL
    FA -- "Enviar a DTF" --> DTF((WS DTF))
  end
  LIB[(LIBRARY · notario y buscador)]
  EV & ST & ED & GR & VE & FL & FA -. "record_saved / record_export / record_placed" .-> LIB
  LIB == "Abrir en… · arrastrar (asset_ref) · Dividida" ==> SHELL
  REG[(storage/registry · identidad de bytes y versiones)] --- LIB
  FLJ[(flow biblioteca.json · solo colecciones)] -. "vista sobre Library" .- LIB
```

Las tres capas (decisión D1, §5):

| Capa | Pregunta que responde | Quién la ve |
|---|---|---|
| `storage/registry` | «¿Es este el mismo archivo aunque lo hayas movido? ¿Qué versión?» | nadie directamente |
| `library/` | «¿Qué tengo, de quién es, de qué sale y dónde se usa?» | **el único catálogo visible** (pantalla C, Dividida) |
| `flow_assets` | «¿Qué colecciones y carpetas inteligentes tiene mi álbum?» | Flow, como vista sobre Library |

---

## 3. Recorridos de punta a punta

En las maquetas, la **cinta del recorrido** es la pestaña de la sesión con sus chips (aprobada), con dos añadidos:
- el paso siguiente sugerido, «Seguir en › Flow», en `faint`;
- el recorrido guardado en `contexto.json`, que vuelve al reabrir la carpeta.

### R1 · Boda: Events → Studio/Edits → Flow (álbum) → entrega

| # | Qué ve David | Gesto que lleva al siguiente | Qué queda en Library | ¿Existe? |
|---|---|---|---|---|
| 1 | «Abrir carpeta» → el selector recomienda «Events · Boda» (workspace_context) | doble clic en la tarjeta | entidad **sesión** (`data.folder` = carpeta; en `assets_of` sin una fila por foto) | selector ✔ · entidad ✘ |
| 2 | Events analiza y revisa. Cinta: `Events` | en la revisión, «Retocar en Studio» (o S) | — | ✔ |
| 3 | Studio con la foto y los ajustes de Events. Cinta: `Events › Studio` | «Editar en Edits» o «Volver a la revisión» (aprueba y sigue con la siguiente) | — | ✔ |
| 4 | Edits (piel, licuar). Cinta: `Events › Studio › Edits` | «Volver a la revisión» | — | ida ✔ · **vuelta a Events desde Edits** ✔ · a Studio ✘ |
| 5 | Events › Exportar (Entrega/Color, B/N, Formatos, ZIP) | aviso al terminar: «Seguir en › Flow: maquetar el álbum» | `record_export`: cada JPG de Entrega `derived_from` su original; el ZIP como activo | exportar ✔ · notario ✘ · aviso ✘ |
| 6 | Flow › «Maquetar con fotos…» de la sesión (capítulos por hora, momentos) | página a página; arrastrar desde la tira de la sesión o desde Library en Dividida | `record_placed`: cada foto `used_in` el álbum | Maquetar ✔ · arrastrar desde Library ✘ |
| 7 | Flow › Producción (preflight, PDF del fabricante) o Compartir (Drive, comentarios) | «Exportar lo que ves» → PDF; Compartir | el PDF `derived_from` el `.pfflow`; enlace de Drive en la ficha | ✔ (export_visible en marcha) |
| 8 | Library › la sesión: originales, entrega, álbum, PDF y enlace, todo junto | — | — | ✘ |

**Qué falta**: el notario en Events y Flow (P3); la entidad sesión (Library fase 2); el aviso «Seguir en ›»
(P5); arrastrar desde Library (P2 + P4); y la vuelta de Edits a Studio, que es opcional.

### R2 · Foto → Vector → Graphics

| # | Qué ve | Gesto | Library | ¿Existe? |
|---|---|---|---|---|
| 1 | Studio con la foto revelada | «Versión ilustrada» | — | ✔ |
| 2 | Diálogo común «Convertir en vector» (perfiles, antes/después) | «Abrir en Vector» (destino `vector_nodes`) | el SVG `derived_from` la foto (`process = vectorize`, perfil) | diálogo ✔ · abrir en Vector **desde Studio** ✘ (hoy: biblioteca de IA, SVG o PNG) |
| 3 | Vector: retocar nodos, color, símbolos. Cinta: `Studio › Vector` | «Colocar en Graphics» (Objeto › Colocar en…) | `.pfvector` guardado (`record_saved`) | ✘ |
| 4 | Graphics: el vector como elemento `vector` en la página | — / doble clic = «Abrir en Vector» (`open_in` con `volver`): al volver, el elemento se actualiza | `used_in` el diseño | ✘ (Graphics no lee `.pfvector`; hoy va por SVG) |

**Qué falta**: «Abrir en Vector» como destino de `vectorize_ui` (S); colocar un `.pfvector` en Graphics como
elemento enlazado (M: Vector ya escribe un SVG con los `data-pf-*` y Graphics importa SVG); y la ida y vuelta entre
Graphics y Vector (P1). **No hace falta** unir los motores duplicados (G3) para esto.

### R3 · Diseño de Graphics → Fashion → DTF

| # | Qué ve | Gesto | Library | ¿Existe? |
|---|---|---|---|---|
| 1 | Graphics: el diseño (logo del club, dorsal) | Archivo › «Llevar a una prenda…» o arrastrarlo a Fashion en Dividida | — | ✘ |
| 2 | Fashion: la página de Graphics como capa de arte (PNG a 300 ppp o SVG si es todo vector), **enlazada** al diseño (`original_changed` como hoy) | colocar en el pecho o la espalda (`placements`) | la capa `derived_from` el diseño; el `.pffashion`, `record_saved` | importar archivo ✔ · desde Graphics ✘ |
| 3 | El diseño cambia en Graphics → Fashion avisa: «El diseño cambió: actualizar» | `update_from_original` | — | ✔ (ya avisa con archivos) |
| 4 | «Enviar a DTF» → zonas a 300 ppp → abre el trabajo DTF | botón existente | cada zona PNG `derived_from` la capa y el diseño | ✔ · notario ✘ |

**Qué falta**: «Llevar a una prenda» en Graphics y aceptar `asset_ref` en Fashion (M). Para pintar la página sin
ventana, Graphics ya tiene `paint_element` y `export_raster`.

### R4 · Library como eje: guardar, buscar, abrir y arrastrar

| # | Qué ve | Gesto | ¿Existe? |
|---|---|---|---|
| 1 | Carril › Library: pantalla C **en la zona de trabajo** (no en otra ventana). Cinta: `Library` | — | pantalla ✔ · en el Shell ✘ |
| 2 | Buscar «boda Laura álbum» o elegir la entidad «Laura y Pablo»: proyectos, áreas y archivos | — | ✔ |
| 3 | Panel del archivo → «Abrir en Studio ▾» (menú: Studio, Edits, Events «en su sesión», Graphics, Flow…) | `open_in(destino, aid)` | «Abrir en <su módulo>» ✔ · elegir otro ✘ · Events y Fashion ✘ |
| 4 | Ver › Dividida: Library a la izquierda y el módulo a la derecha (`shell_views`) | arrastrar la ficha a la página de Flow, al lienzo de Graphics o a la prenda | ✘ (P2 + P4) |
| 5 | Lo soltado queda enlazado: en la ficha del activo, «Se usa en: Álbum Laura, pág. 12» | `record_placed` | ✘ |
| 6 | Lo que se guarda o exporta en cualquier módulo aparece en Library sin hacer nada; nada se copia ni se mueve | notario | ✘ |

### R5 · Exportar lo que ves (pieza común)

Vale para todos los recorridos. Desde Exportar en el carril, Archivo › «Exportar lo que ves…» o Ctrl+E se abre un
panel flotante con lo que está a la vista: la foto, la página, la prenda o, en Dividida, cada panel. Lleva
formatos, tamaños, el destino (carpeta o «Junto a la sesión»), «Guardar en Library» (marcado) y una línea `muted`:
«Quedará enlazado a su original». Al terminar: «Abrir la carpeta» y «Ver en Library».

---

## 4. Qué falta

### 4.1 Piezas comunes

| # | Pieza | Tam. | Quién | Depende de |
|---|---|---|---|---|
| P1 | **`Shell.open_in(destino, ref, desde, volver)`**: una puerta que deja las de hoy como alias. Admite Events (abrir la sesión de la foto con la foto elegida) y Fashion; con «su sitio» decide por tipo (tabla de Library `OPEN_ENV`) | M | sesión de diseño (es la parte del Shell en `app.py`) | — |
| P2 | **`asset_ref.py`**: el formato común de arrastrar, que sale de `flow.MIME`; `encode`/`decode` y las URL de archivo de respaldo | S | sesión de Library | — |
| P3 | **Notario**: `library.notify.record_saved/record_export/record_placed` en un hilo con cola, que no bloquea y escribe `derived_from` y `used_in` como **confirmadas** (son hechos, no inferencias) | M | sesión de Library | D1, D3 |
| P4 | **Library dentro del Shell** (pantalla C en el `stack`) y en Dividida (`shell_views`). `LibraryWindow` queda como «Desacoplar» | M | diseño + Vector (`shell_views`) | `shell_views.py` |
| P5 | **Recorrido guardado**: `SessionTabs.order` ← `contexto.json["used"]` (por orden de `first`), más la sugerencia «Seguir en ›» (una tabla de pasos habituales) | S | sesión de diseño | — |
| P6 | **«Exportar lo que ves» registra en Library** (`record_export`) | S | Vector (`export_visible`) | P3 |
| P7 | **Acciones de enlace en el registro**: `shell.open_in.<env>` y `shell.send.<destino>`, para Ctrl+K y para que las recetas de Academy encadenen módulos | S | quien haga P1 | P1 |
| P8 | **Catálogos** según D1: Flow lee y escribe en Library; `biblioteca.json` solo guarda colecciones y carpetas inteligentes; Library rellena `file_ref` con el registro | L | Library + Flow | D1, P3 |

### 4.2 Por módulo

| Módulo | Qué falta | Tam. | Quién | Depende de |
|---|---|---|---|---|
| Events | `record_export` al exportar (Entrega, Formatos, ZIP). Arrastrar desde la rejilla y la tira (`asset_ref`). Abrir una foto de Library «en su sesión». La sesión como entidad (adaptador). `actions/events.py` (T1) | M | sesión de Events (adaptador: Library) | P2, P3; T1 |
| Studio | `record_export`; arrastrar desde la tira (hoy solo Edits); «Volver a Edits» si viene de Edits; la «Versión ilustrada» puede abrir directo en Vector | S | sesión de Studio | P1–P3 |
| Edits | `record_export` y `record_saved` del documento; aceptar `asset_ref` al soltar (como capa de imagen, que ya copia a `edits\capas` → `derived_from`) | S | sesión de Edits | P2, P3 |
| Flow | aceptar `asset_ref` de Library en la página. `record_placed` al colocar. Su panel de biblioteca pasa a ser una vista sobre Library (P8). `open_in` en lugar de `flow.open_in` | M (L con P8) | sesión de Flow | P1–P3, D1 |
| Graphics | colocar un `.pfvector` como elemento enlazado y abrirlo en Vector con doble clic (ida y vuelta). «Llevar a una prenda…». Aceptar `asset_ref`. `record_saved`/`record_export` | M | sesión de Flow (lleva Graphics) | P1–P3 |
| Vector | «Colocar en Graphics / Flow» (Objeto). `record_saved`. Volver a Graphics si vino de allí | S | sesión de Vector | P1, P3 |
| Fashion | entrar en `open_in`; aceptar `asset_ref` y diseños de Graphics como arte enlazado; `record_saved`; las zonas de DTF `derived_from` | M | Fashion está terminado: la retoma quien coordine | P1–P3 |
| AI Core vectorizar | destino `library` → LIBRARY (además de `ia\vectores`); destino «abrir en Vector» desde cualquier módulo | S | sesión de Vectorizar | P3 |

Orden propuesto:
1. P1, P2 y P5, que no dependen de nada.
2. D1 y P3.
3. P4, en cuanto `shell_views` exista.
4. Lo de cada módulo, a la vez, una sesión por módulo.
5. P6, P7 y P8.

---

## 5. Decisiones para David

| # | Decisión | Opciones | Recomendación |
|---|---|---|---|
| **D1** | **¿Unificar los tres catálogos?** | **A** · una sola base que sustituya las tres: L+, rompe Flow y el registro a la vez. **B** · *una cara, tres capas*: Library es el único catálogo que se ve y que reciben los módulos; el registro queda debajo para identidad y versiones; `biblioteca.json` de Flow solo guarda sus colecciones y lee y escribe en Library. **C** · dejarlo como está | **B**. Ya comparten el id, así que es enchufar, no migrar. Tiene una sola puerta de entrada (el notario, P3), y el registro arregla el id por ruta cuando se mueve un archivo. A no compensa: el registro (bytes, versiones, Drive) y Library (significado, entidades) responden a preguntas distintas. |
| D2 | ¿Library en otra ventana o dentro del Shell? | ventana aparte (hoy) / pantalla en la zona de trabajo + Dividida | **Dentro del Shell**, que es lo aprobado (C); «Desacoplar» para un segundo monitor |
| D3 | ¿Qué se registra solo en Library? | todo lo que se abre / lo que se guarda y exporta / nada (a mano) | **Lo que se guarda y se exporta.** La sesión de Events entra como una sola entidad con su carpeta, no 2000 filas; las fotos se ven por `assets_of` |
| D4 | Arrastrar de Library a un módulo: ¿enlace o copia? | enlace / copia | **Enlace.** Solo copian los módulos que ya copian hoy (Fashion `recursos`, Edits `capas`), y dejan `derived_from` hacia el original |
| D5 | Abrir una foto desde Library: ¿dónde? | siempre Studio (hoy) / su sesión de Events si la tiene / preguntar | **Su sesión de Events si la tiene**, con la foto elegida; si no, Studio. «Abrir en ▾» permite elegir siempre |
| D6 | ¿Recordar el recorrido al reabrir la carpeta? | sí / no | **Sí** (ya está en `contexto.json`), y con la sugerencia «Seguir en ›» discreta |
| D7 | Graphics → Fashion: ¿capa viva o imagen enlazada? | volver a pintar el diseño en vivo / PNG o SVG enlazado con aviso «cambió» | **Enlazado con aviso**, como Fashion hace ya con los archivos; vivo es L y obliga a cargar Graphics dentro de Fashion |
| D8 | Graphics ↔ Vector: ¿unir motores (G3) para enlazarlos? | unir / enlazar por `.pfvector` + SVG | **Enlazar**, sin unir los motores; la unión queda opcional para después |

---

## 6. Cuadre con LIBRARY y con la sesión de diseño

- `docs/library_arquitectura.md` todavía no tiene el contrato «Cómo se enlaza un módulo». Este estudio le propone
  tres cosas a la sesión de Library:
  - el notario (P3) como **la** forma en que un módulo le escribe;
  - `asset_ref` (P2) como formato de arrastre;
  - `derived_from` y `used_in` confirmados por hecho, no sugeridos.
- No choca con lo escrito:
  - los activos siguen siendo por referencia y nunca se copian;
  - lo inferido sigue entrando sugerido;
  - las entidades de los workspaces siguen siendo de sus adaptadores.
- Lo visual de las maquetas es **propuesta** para la sesión de diseño. Lo único nuevo que pide en `theme.py` es
  nada: usa `chip`, `card`, `primary`, `ghost`, `segBar`, `banner`, `faint` y los tonos `BI.ACCENT` de los módulos.
  Lo nuevo de la interfaz:
  - el chip «Seguir en ›» de la cinta;
  - la zona de soltar con un borde `ACCENT` discontinuo;
  - el menú «Abrir en ▾» del panel del archivo.
