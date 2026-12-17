# Cómo se enlazan los 7 módulos entre sí y con LIBRARY

Estudio del 16-12-2026, solo de lectura: no se ha cambiado código. Se ha leído en la rama `main`, con el árbol lleno
de cambios de otras sesiones que aún no están guardados. Es una **propuesta para que David la apruebe**. Lo visual
manda la sesión de diseño. Lo que afecta al catálogo sigue el contrato «Cómo se enlaza un módulo» de
`docs/library_arquitectura.md` §8 (commits 1f1ba0e y 61c87c4, ya aprobado por la coordinadora): **los módulos no
escriben en LIBRARY, LIBRARY lee lo que cada uno guarda**. Revisado el 16-12 con la sesión de Library (§6).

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

**Arrastrar entre módulos**: hoy no hay un formato común entre los módulos; el que sirve para todos es la ruta
de archivo (`text/uri-list`).
- Library arrastra rutas más `application/x-phootflow-library` (`library.link.MIME`, §1.3).
- Flow usa `application/x-phootflow-asset` (`flow.py:42`), solo para su propia biblioteca: son ids de su
  `biblioteca.json`, y uno que no tenga no se coloca.
- Graphics usa `GE_MIME`, que viene de lo descargado de internet, y `CLIP_MIME` para el portapapeles.
- La tira de Edits arrastra URL de archivo (`edits_layout.py:368`).
- Vector tiene un portapapeles propio más SVG.
- Aceptan que les suelten archivos: Flow, Edits, Vector, Fashion (solo imágenes) y Graphics. Studio no.
- Events no deja arrastrar nada hacia fuera.

### 1.3 Cada módulo con LIBRARY (contrato §8 de `docs/library_arquitectura.md`)

Decisión aprobada por la coordinadora: **los módulos no escriben en LIBRARY**. LIBRARY lee lo que cada uno ya guarda
(`library/modules.py`, solo lectura, caché por firma) y de ahí deduce las altas, las versiones y las relaciones
confirmadas. Así ningún módulo tiene que acordarse de avisar y nada se desincroniza.

| Módulo | LIBRARY lee… | Relaciones que deduce | Abrir desde LIBRARY (`library.link.open_target`) |
|---|---|---|---|
| Events | `analisis.json`, `revision.json`, `ajustes.json`, `Entrega/` de las sesiones conocidas | foto `belongs_to` sesión; entrega `derived_from` foto | la sesión con `open_session_file` ✔ |
| Studio | `.phootflow/studio/<foto>.json` | revelado y valoración en la ficha de la foto | foto → Studio ✔ |
| Edits | `.phootflow/edits/<foto>.json` | imagen de capa `used_in` foto | foto con capas → Edits: **falta** que el Shell abra la carpeta antes de la foto (§8.4) |
| Graphics | `diseños\*.json` (`el["path"]`) | foto `used_in` diseño; diseño `belongs_to` marca | diseño → Graphics ✔ |
| Vector | `vectores\*.pfvector` (nodos `image`) | imagen `used_in` vector | `.pfvector`/SVG → Vector ✔ |
| Flow | `flow\documentos\*.pfflow` (`doc["assets"]`, `el["path"]`) | recurso `used_in` documento | `.pfflow` → Flow ✔ |
| Fashion | `fashion\proyectos\*.pffashion` (capas `orig`/`src`) | arte `used_in` proyecto | **falta** `FashionView.open_path` y la rama en el Shell (§8.4); hoy lo abre Windows |

Además:
- Arrastrar desde LIBRARY ya está hecho: lleva las rutas (`text/uri-list`), que bastan para Graphics, Flow, Vector,
  Edits y Fashion (solo imágenes), y `application/x-phootflow-library` con `{"v":1,"assets":[{id, ref, path, type,
  name, module}]}` para quien quiera saber qué es (`library.link.read_payload`).
- Las entidades de los workspaces llegan por adaptadores (marcas, clubes, productos) y se abren «en su espacio»
  con `switch("ws:…")`.
- Lo que **no** se lee: lo exportado fuera de las carpetas de los módulos (un PNG de Graphics en el escritorio).
  Entra si se añade esa carpeta a LIBRARY.
- La columna `file_ref`, que apunta a `storage/registry`, existe, pero está vacía mientras Storage siga en pausa.
- Library sale del carril (`shell_wiring.open_library`) en una **ventana aparte** (`LibraryWindow`). La propuesta C
  aprobada la pone dentro de la zona de trabajo del Shell; eso **aún no está enganchado**.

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
  LIBRARY (LIBRARY lo verá si lee esa carpeta).
- **`brand_core`**: una sola marca para Graphics, Flow y BRAND STUDIO. Es el modelo de «una fuente, muchos
  módulos» que funciona.

### 1.5 Lo que está a medias o duplicado

1. **Tres catálogos de archivos, más cuatro almacenes privados.**
   - Los tres catálogos, con el **mismo id** (sha1 de la ruta, comprobado en `tests/test_library_link.py`):
     - `flow\biblioteca.json` (`flow_assets.Library`): colecciones y carpetas inteligentes de Flow;
     - `almacenamiento\registro.db` (`storage/registry`): UUID estable, versiones por SHA-256 y `legacy_id`; en pausa;
     - `biblioteca\catalogo.db` (`library/`): lee a los demás y a los módulos, no escribe en ellos.
   - Los almacenes privados: Graphics `diseños\subidos` + `enlaces.json`, Fashion `fashion\recursos`, AI Core
     `ia\vectores` y Edits `edits\capas`.
   - El id por ruta se rompe al mover un archivo; justo eso es lo que resolverá el registro cuando se retome.
2. **Siete puertas para abrir** (§1.1). La que usan los demás se llama «de Flow» y le faltan Fashion y la carpeta
   de Edits.
3. **Varios formatos para arrastrar** (§1.2). La ruta de archivo es lo único que entienden todos; Studio no acepta
   soltar y Events no deja arrastrar.
4. **El recorrido no se guarda.** Las pestañas lo enseñan, pero al reabrir la sesión empieza de cero.
5. **Library en una ventana aparte**, cuando lo aprobado es la pantalla C dentro del Shell.
6. **Exportar**: `export_current` lleva la tabla de 6 módulos y Fashion entra por el nombre de la función. Lo que se
   exporta fuera de las carpetas de los módulos no queda enlazado a su original.
7. **La ida y vuelta solo existe entre Events y Studio/Edits.** En los demás pasos se va, pero no se vuelve con el
   resultado.
8. Un menú de la ventana anuncia «Vista: Dividida / Cuatro (llega en la fase 3)», que aún no está hecha. La lleva la
   sesión de Vector (`shell_views.py`, `export_visible.py`; todavía no están en el repositorio).

---

## 2. Mapa propuesto

Hay una idea de fondo: **una puerta, un arrastre, una lectura**.

- **Una puerta**. `Shell.open_in(destino, ref, desde=…, volver=…)` sustituye a `open_from_flow`, `edit_in_*` y
  `studio_to_edits`; las de hoy quedan como alias. LIBRARY la usará cuando exista (`hasattr`).
  - `destino` es un módulo, un workspace o «su sitio» (el que da `library.link.open_target`).
  - `ref` es una ruta, un id de Library o una lista de ellos.
  - Con `volver` hay ida y vuelta: a la vuelta se recibe el resultado, como hoy hace `back_to_review`.
- **Un arrastre**. El de LIBRARY: rutas de archivo más `application/x-phootflow-library`
  (`library.link.drag_payload` / `read_payload`). Si se quiere un formato único para todo PhootFlow, es **ese**:
  los demás módulos lo ponen al arrastrar (la tira de Studio y Edits, la rejilla de Events, los elementos de
  Graphics y Vector) y quien suelta lo lee cuando quiera saber qué es (un `.pfvector` como documento y no como
  imagen). No se reutiliza el MIME de Flow, que son ids de su biblioteca.
- **Una lectura**. LIBRARY lee lo que cada módulo guarda (§1.3); los módulos no le avisan. Queda un hueco: lo
  exportado **fuera** de las carpetas de los módulos. Para eso, y solo si David lo quiere (D3), un
  `record_export(ruta, derived_from)` **opcional** en una cola que nunca bloquea; lo usaría sobre todo «Exportar lo
  que ves».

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
  LIB[(LIBRARY · lee y busca)]
  EV & ST & ED & GR & VE & FL & FA -. "lo que guardan (library/modules.py, solo lectura)" .-> LIB
  EXP[Exportar lo que ves] -. "record_export opcional (solo fuera de las carpetas)" .-> LIB
  LIB == "Abrir en… · arrastrar (x-phootflow-library) · Dividida" ==> SHELL
  REG[(storage/registry · identidad y versiones · en pausa)] -. "file_ref" .- LIB
  FLJ[(flow biblioteca.json · colecciones)] -. "mismo id" .- LIB
```

Las tres capas (decisión D1, §5):

| Capa | Pregunta que responde | Quién la ve |
|---|---|---|
| `storage/registry` | «¿Es este el mismo archivo aunque lo hayas movido? ¿Qué versión?» | nadie directamente (en pausa) |
| `library/` | «¿Qué tengo, de quién es, de qué sale y dónde se usa?» | **el catálogo que se ve** (pantalla C, Dividida) |
| `flow_assets` | «¿Qué colecciones y carpetas inteligentes tiene mi álbum?» | Flow |

---

## 3. Recorridos de punta a punta

En las maquetas, la **cinta del recorrido** es la pestaña de la sesión con sus chips (aprobada), con dos añadidos:
- el paso siguiente sugerido, «Seguir en › Flow», en `faint`;
- el recorrido guardado en `contexto.json`, que vuelve al reabrir la carpeta.

La columna «Library» dice qué **deduce LIBRARY leyendo** (§1.3); ningún paso le escribe.

### R1 · Boda: Events → Studio/Edits → Flow (álbum) → entrega

| # | Qué ve David | Gesto que lleva al siguiente | Library (leyendo) | ¿Existe? |
|---|---|---|---|---|
| 1 | «Abrir carpeta» → el selector recomienda «Events · Boda» (workspace_context) | doble clic en la tarjeta | entidad **sesión** (`session:<huella>`) cuando la sesión es conocida | ✔ |
| 2 | Events analiza y revisa. Cinta: `Events` | en la revisión, «Retocar en Studio» (o S) | fotos `belongs_to` la sesión | ✔ |
| 3 | Studio con la foto y los ajustes de Events. Cinta: `Events › Studio` | «Editar en Edits» o «Volver a la revisión» (aprueba y sigue con la siguiente) | revelado en la ficha de la foto | ✔ |
| 4 | Edits (piel, licuar). Cinta: `Events › Studio › Edits` | «Volver a la revisión» | capas en la ficha | ida ✔ · vuelta a Events ✔ · a Studio ✘ |
| 5 | Events › Exportar (Entrega/Color, B/N, Formatos, ZIP) | aviso al terminar: «Seguir en › Flow: maquetar el álbum» | cada JPG de Entrega `derived_from` su foto | exportar ✔ · lectura ✔ · aviso ✘ |
| 6 | Flow › «Maquetar con fotos…» de la sesión (capítulos por hora, momentos) | página a página; arrastrar desde la tira de la sesión o desde Library en Dividida | cada foto `used_in` el álbum | Maquetar ✔ · arrastrar desde Library ✔ (rutas) · Dividida ✘ |
| 7 | Flow › Producción (preflight, PDF del fabricante) o Compartir (Drive, comentarios) | «Exportar lo que ves» → PDF; Compartir | el PDF solo si queda en una carpeta leída, o con `record_export` (D3) | ✔ (export_visible en marcha) |
| 8 | Library › la sesión: originales, entrega, álbum y PDF, todo junto | — | — | ✔ salvo el PDF fuera de carpeta |

**Qué falta**: el aviso «Seguir en ›» (P5); la vista Dividida (P4); el PDF exportado fuera (D3); y la vuelta de
Edits a Studio, que es opcional.

### R2 · Foto → Vector → Graphics

| # | Qué ve | Gesto | Library (leyendo) | ¿Existe? |
|---|---|---|---|---|
| 1 | Studio con la foto revelada | «Versión ilustrada» | — | ✔ |
| 2 | Diálogo común «Convertir en vector» (perfiles, antes/después) | «Abrir en Vector» (destino `vector_nodes`) | — | diálogo ✔ · abrir en Vector **desde Studio** ✘ (hoy: biblioteca de IA, SVG o PNG) |
| 3 | Vector: retocar nodos, color, símbolos. Cinta: `Studio › Vector` | «Colocar en Graphics» (Objeto › Colocar en…) | el `.pfvector` | ✘ |
| 4 | Graphics: el vector como elemento `vector` en la página | doble clic = «Abrir en Vector» (`open_in` con `volver`): al volver, el elemento se actualiza | `used_in` el diseño | ✘ (Graphics no lee `.pfvector`; hoy va por SVG) |

**Qué falta**: «Abrir en Vector» como destino de `vectorize_ui` (S); colocar un `.pfvector` en Graphics como
elemento enlazado (M; también al soltarlo desde Library, §8.3 opcional); y la ida y vuelta entre Graphics y Vector
(P1). Que LIBRARY sepa que el `.pfvector` sale de la foto necesita que Vector guarde de dónde vino (hoy
`g["vectorized"]` lleva el trabajo y su origen) y que `library/modules.py` lo lea. **No hace falta** unir los
motores duplicados (G3) para esto.

### R3 · Diseño de Graphics → Fashion → DTF

| # | Qué ve | Gesto | Library (leyendo) | ¿Existe? |
|---|---|---|---|---|
| 1 | Graphics: el diseño (logo del club, dorsal) | Archivo › «Llevar a una prenda…» o arrastrarlo a Fashion en Dividida | — | ✔ (menú; soltar el .json en el patrón también) |
| 2 | Fashion: la página de Graphics como capa de arte (SVG si es todo vector, si no PNG a 300 ppp; sin el fondo de la página), **enlazada** al diseño (`original_changed` como hoy) | colocar en el pecho o la espalda (`placements`) | el arte `used_in` el proyecto | ✔ (`fashion_design.import_design`, `design_is_vector`) |
| 3 | El diseño cambia en Graphics → Fashion avisa: «El diseño de Graphics ha cambiado» | `update_from_original` (lo vuelve a pintar) | — | ✔ (solo si cambia lo que se ve de esa página: `design_sig`) |
| 4 | «Enviar a DTF» → zonas a 300 ppp → abre el trabajo DTF | botón existente | lo leerá el adaptador de DTF (Library fase 2) | ✔ |

**Hecho** (D7): «Llevar a una prenda…» en Graphics (`graphics.file.to_garment`, por `Shell.open_in` con vuelta),
Fashion acepta SVG saneado y diseños `.json` al soltar; la página va como SVG (textos en contornos) si es todo vector
y si no se pinta con `G.render_image` a 300 ppp. **Queda**: que Library lea el arte como `used_in` (sesión de Library).

### R4 · Library como eje: buscar, abrir y arrastrar

| # | Qué ve | Gesto | ¿Existe? |
|---|---|---|---|
| 1 | Carril › Library: pantalla C **en la zona de trabajo** (no en otra ventana). Cinta: `Library` | — | pantalla ✔ · en el Shell ✘ |
| 2 | Buscar «boda Laura álbum» o elegir la entidad «Laura y Pablo»: proyectos, áreas y archivos | — | ✔ |
| 3 | Panel del archivo → «Abrir en Studio ▾» (menú: Studio, Edits, Events «en su sesión», Graphics, Flow…) | `open_target` + `open_in` | «Abrir en <su módulo>» ✔ · Edits con otra carpeta y Fashion ✘ (§8.4) · elegir otro ✘ (`open_choices`, si se aprueba) |
| 4 | Ver › Dividida: Library a la izquierda y el módulo a la derecha (`shell_views`) | arrastrar la ficha a la página de Flow, al lienzo de Graphics o a la prenda | arrastrar ✔ · Dividida ✘ (P4) |
| 5 | Lo soltado queda enlazado: en la ficha del activo, «Se usa en: Álbum Laura, pág. 12» | se deduce al leer el documento guardado | ✔ |
| 6 | Lo que se guarda en cualquier módulo aparece en Library sin hacer nada; nada se copia ni se mueve | lectura | ✔ (lo de fuera de las carpetas, D3) |

### R5 · Exportar lo que ves (pieza común)

Vale para todos los recorridos. Desde Exportar en el carril, Archivo › «Exportar lo que ves…» o Ctrl+E se abre un
panel flotante con lo que está a la vista: la foto, la página, la prenda o, en Dividida, cada panel. Lleva
formatos, tamaños y el destino (carpeta o «Junto a la sesión»). Si el destino es una carpeta que LIBRARY ya lee, no
hace falta nada más. Si es otra y David acepta D3, la casilla «Guardar en Library» (marcada) hace `record_export`
con su original, y una línea `muted` lo dice: «Quedará enlazado a su original». Al terminar: «Abrir la carpeta» y
«Ver en Library».

---

## 4. Qué falta

### 4.1 Piezas comunes

| # | Pieza | Tam. | Quién | Depende de |
|---|---|---|---|---|
| P1 | **`Shell.open_in(destino, ref, desde, volver)`**: una puerta que deja las de hoy como alias. Cubre lo que falta en §8.4: Edits abre la carpeta de la foto y Fashion abre un `.pffashion`; con «su sitio» pregunta a `library.link.open_target` | M | sesión de diseño (parte del Shell en `app.py`) + Fashion (`open_path`) | — |
| P2 | **Un arrastre**: los módulos que arrastran ponen también `application/x-phootflow-library` (`library.link`); Studio acepta soltar (abre la carpeta y elige la foto) | S | cada sesión de módulo; formato de Library | — |
| P3 | **`record_export(ruta, derived_from)` opcional**, solo para lo exportado fuera de las carpetas leídas, en cola que no bloquea | S | sesión de Library | D3 |
| P4 | **Library dentro del Shell** (pantalla C en el `stack`) y en Dividida (`shell_views`). `LibraryWindow` queda como «Desacoplar» | M | diseño + Vector (`shell_views`) | `shell_views.py` |
| P5 | **Recorrido guardado**: `SessionTabs.order` ← `contexto.json["used"]` (por orden de `first`), más la sugerencia «Seguir en ›» (una tabla de pasos habituales) | S | sesión de diseño | — |
| P6 | **«Exportar lo que ves»**: usa P3 cuando el destino no es una carpeta leída | S | Vector (`export_visible`) | P3 |
| P7 | **Acciones de enlace en el registro**: `shell.open_in.<env>` y `shell.send.<destino>`, para Ctrl+K y para que las recetas de Academy encadenen módulos | S | quien haga P1 | P1 |
| P8 | **«Abrir en ▾»**: `library.link.open_choices(cat, aid)` con la lista ordenada (incluida «su sesión de Events») | S | sesión de Library | maquetas aprobadas, D5 |

### 4.2 Por módulo

| Módulo | Qué falta | Tam. | Quién | Depende de |
|---|---|---|---|---|
| Events | arrastrar desde la rejilla y la tira (rutas + MIME de Library); `actions/events.py` (T1) | S | sesión de Events | T1 |
| Studio | aceptar soltar una foto (§8.3); arrastrar desde la tira; «Volver a Edits» si viene de Edits; la «Versión ilustrada» puede abrir directo en Vector | S | sesión de Studio | P1 |
| Edits | opcional: un `.pfvector`/SVG soltado como capa vectorizada | S | sesión de Edits | — |
| Flow | `open_in` en lugar de `flow.open_in` | S | sesión de Flow | P1 |
| Graphics | colocar un `.pfvector` como elemento enlazado (también al soltarlo) y abrirlo en Vector con doble clic (ida y vuelta); «Llevar a una prenda…» | M | sesión de Flow (lleva Graphics) | P1 |
| Vector | «Colocar en Graphics / Flow» (Objeto); volver a Graphics si vino de allí; opcional: un `.pfvector` soltado = pegar su contenido | S | sesión de Vector | P1 |
| Fashion | ✅ `FashionView.open_path` (§8.4); ✅ aceptar SVG al soltar; ✅ diseños de Graphics como arte enlazado | M | hecho | P1 |
| AI Core vectorizar | destino «abrir en Vector» desde cualquier módulo | S | sesión de Vectorizar | P1 |
| Library | leer el origen de un vectorizado (`g["vectorized"]`, `el["vectorized"]`) como `derived_from`; adaptador de DTF (fase 2) | S | sesión de Library | — |

Orden propuesto:
1. P1 (con §8.4), P2 y P5, que no dependen de nada.
2. P4, en cuanto `shell_views` exista.
3. Lo de cada módulo, a la vez, una sesión por módulo.
4. D3 → P3 y P6; P7; P8 si se aprueba «Abrir en ▾».

---

## 5. Decisiones para David

**Aprobadas por David el 16-12-2026** (las 8, tal como se recomiendan; versión d4c0a5c).

| # | Decisión | Opciones | Recomendación | Estado |
|---|---|---|---|---|
| **D1** | **¿Unificar los tres catálogos?** | **A** · una sola base que sustituya las tres: L+, rompe Flow y el registro a la vez. **B** · *conviven con el mismo id, y LIBRARY es el que se ve*: LIBRARY lee y no escribe, `biblioteca.json` sigue siendo de Flow (sus colecciones) y el registro queda debajo para identidad y versiones cuando se retome Storage. **C** · además, que el panel de biblioteca de Flow pase a ser una vista sobre LIBRARY | **B** (coincide con la sesión de Library y ya está así). Comparten el id, así que no hay nada que migrar. A no compensa: el registro (bytes, versiones, Drive) y Library (significado, entidades) responden a preguntas distintas. C es decisión de Flow y de David, para más adelante. | ✅ Aprobada (16-12-2026) |
| D2 | ¿Library en otra ventana o dentro del Shell? | ventana aparte (hoy) / pantalla en la zona de trabajo + Dividida | **Dentro del Shell**, que es lo aprobado (C); «Desacoplar» para un segundo monitor | ✅ Aprobada (16-12-2026) |
| D3 | ¿Cubrir lo exportado fuera de las carpetas de los módulos? | no: se añade la carpeta a Library a mano (hoy) / `record_export` opcional, usado por «Exportar lo que ves» | **`record_export` opcional**, solo para ese hueco; lo demás sigue leído | ✅ Aprobada (16-12-2026) |
| D4 | Arrastrar de Library a un módulo: ¿enlace o copia? | enlace / copia | **Enlace** (como ya hace). Solo copian los módulos que ya copian hoy (Fashion `recursos`, Edits `capas`) | ✅ Aprobada (16-12-2026) |
| D5 | Abrir una foto desde Library: ¿dónde? | Studio, o Edits si tiene capas (hoy) / su sesión de Events si la tiene / preguntar | **Lo de hoy por defecto**, y en «Abrir en ▾» la opción «en su sesión de Events» con la foto elegida | ✅ Aprobada (16-12-2026) |
| D6 | ¿Recordar el recorrido al reabrir la carpeta? | sí / no | **Sí** (ya está en `contexto.json`), y con la sugerencia «Seguir en ›» discreta | ✅ Aprobada (16-12-2026) |
| D7 | Graphics → Fashion: ¿capa viva o imagen enlazada? | volver a pintar el diseño en vivo / PNG o SVG enlazado con aviso «cambió» | **Enlazado con aviso**, como Fashion hace ya con los archivos; vivo es L y obliga a cargar Graphics dentro de Fashion | ✅ Aprobada (16-12-2026) |
| D8 | Graphics ↔ Vector: ¿unir motores (G3) para enlazarlos? | unir / enlazar por `.pfvector` + SVG | **Enlazar**, sin unir los motores; la unión queda opcional para después | ✅ Aprobada (16-12-2026) |

---

## 6. Cuadre con LIBRARY y con la sesión de diseño

- Revisado con la sesión de Library contra su contrato (§8 de `docs/library_arquitectura.md`, commits 1f1ba0e y
  61c87c4). La primera versión de este estudio proponía un «notario» (los módulos avisando a Library) y un
  formato de arrastre sacado del de Flow; **las dos cosas chocaban con lo aprobado** y se han cambiado:
  - los módulos no escriben en LIBRARY; LIBRARY lee. Solo queda `record_export` opcional para el hueco de lo
    exportado fuera (D3);
  - el arrastre común es el de LIBRARY (`application/x-phootflow-library` + rutas), no el de Flow.
- Coinciden: los activos por referencia, el mismo id en todas partes, lo inferido entra sugerido, las entidades
  de los workspaces vienen de sus adaptadores y la decisión de abrir de `open_target`.
- Lo visual de las maquetas es **propuesta** para la sesión de diseño. No pide nada nuevo en `theme.py`: usa
  `chip`, `card`, `primary`, `ghost`, `segBar`, `banner`, `faint` y los tonos `BI.ACCENT` de los módulos.
  Lo nuevo de la interfaz:
  - el chip «Seguir en ›» de la cinta;
  - la banda de ida y vuelta («Volver a la revisión / Aprobar y siguiente»);
  - la zona de soltar con un borde `ACCENT` discontinuo;
  - el menú «Abrir en ▾» del panel del archivo.
