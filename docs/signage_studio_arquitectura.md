# SIGNAGE STUDIO — Fase 0: auditoría y propuesta técnica

Specialized Workspace de rotulación (núcleo: **Vehicle Wrap Designer**) sobre GRAPHICS y VECTOR. Este documento es
la entrega de la fase 0: diagnóstico del código actual y propuesta. **No se ha tocado código.** Lo marcado como
«estimación» no está medido; lo marcado «a verificar» se comprueba con una prueba corta al empezar la fase que lo usa.

Contexto previo: `docs/hoja_de_ruta/H0-H2_auditoria_arquitectura_matriz.md` (C.3) eligió SIGNAGE como piloto de
workspaces porque reutilizaba ~70 % y **no tenía 3D**. Esta especificación pone el 3D en el centro, así que SIGNAGE deja
de ser el piloto de menor riesgo. Propuesta (§12): hacer primero lo que no es 3D (registro, proyecto, catálogo, láminas
por cara, producción con panelado) para que siga validando el patrón de workspace, y el 3D después sobre el visor de
Fashion extraído.

---

## 1. Auditoría del motor 3D de FASHION

Archivos: `fashion_gl.py` (visor), `fashion_mesh.py` (malla y picking), `fashion_design.py` (arte por pieza),
`fashion_canvas.py` (lienzo 2D), `fashion_materials.py`, `fashion_doc.py`. Leído sobre el árbol actual (que tiene
cambios sin commit de la sesión de Fashion en estos mismos archivos).

### Lo que existe

| Capacidad | Dónde | Notas |
|---|---|---|
| OpenGL 3.3 core en `QOpenGLWidget` | `fashion_gl.GarmentViewer`, `surface_format` | MSAA 4×, PySide6 sin dependencias nuevas |
| Render por piezas | `SceneRenderer.set_scene` / `draw` | Un VAO y una llamada por pieza; vértices sin índice, 48 B/vértice (pos, normal, uv, 4 extra) |
| **Contrato de malla** | `mesh = {"pieces": {id: {pos, nrm, uv, tri, edge_d?, ao?, role?}}, "bbox"}` | `uv` = **milímetros del patrón**, no 0..1. Es justo lo que pide un panel físico |
| Cámara orbital | `Camera` | yaw/pitch/distancia/FOV, `fit(bbox)`, `set_fov` tipo dolly zoom, `ray()` para picking |
| Vistas predefinidas | `VIEWS`, `set_view` | frente, espalda, laterales, 3/4… |
| Luces | `LIGHTS` | 3 direccionales por preset + ambiente; giro de la luz |
| Sombras | mapa de 2048 px ortográfico, PCF 5×5 | profundidad empaquetada en RGBA |
| Escenas de estudio | `SCENES`, `backdrop_geometry`, `GOBOS` | fondo curvo, suelo con sombra, sombras de ambiente |
| Tono | ACES aproximado + gamma 2.2 | |
| Selección resaltada | `uSel` (borde magenta) | una pieza a la vez |
| Picking | `fashion_mesh.pick` | Möller–Trumbore vectorizado con numpy: (pieza, **punto en mm del patrón**, distancia) |
| Arrastrar arte sobre el 3D | `artDragged`, `art_hit` | el punto del patrón mueve la capa |
| Arte por pieza | `fashion_design.render_piece` / `art_textures` → `SceneRenderer.set_art` | capas imagen/texto en mm, matriz T·R·S, recortado al contorno, `uArtRect` en mm |
| Calidad de impresión | `fashion_design.effective_dpi`, `MIN_DPI` | por capa |
| Recursos con huella | `import_asset` (sha, ruta y fecha del original, `original_changed`) | |
| Distorsión | `fashion_mesh.distortion` | razón área 3D / área 2D por triángulo (mediana, p5, p95) |
| Oclusión ambiental | `fashion_mesh.ambient_occlusion` | por vóxeles, horneada en los vértices |
| Render sin ventana | `OffscreenRenderer`, `grab_image` | miniaturas y pruebas |
| Lienzo 2D a escala | `fashion_canvas.PatternCanvas` | reglas en cm, asas, imán, flechas = 1 mm |
| Proyecto | `fashion_doc` | `.pffashion`, versiones, papelera, recuperación |

### Lo que no existe (o es solo de tela)

- **Ningún cargador de mallas desde archivo.** Toda la geometría de Fashion se genera por código a partir del patrón.
  No hay OBJ, glTF ni FBX, y `requirements.txt` no trae librerías 3D.
- **El sombreador solo sabe hacer tela**: punto de malla, costuras, pespuntes, brillo de tela. No hay pintura
  metalizada, barniz (clearcoat), cromo, cristal ni reflejos de entorno (ni mapa de entorno ni IBL). `uOpacity`
  existe, pero no hay ordenación de transparencias.
- **Una sola textura de arte por pieza**, en el sistema de la propia pieza: una capa vive en **una** pieza
  (`layer["piece"]`). No hay continuidad entre piezas, que es lo que pide «puerta + aleta + corredera».
- **Sin visibilidad ni bloqueo por pieza** en el renderizador (solo `selected`).
- **Picking por fuerza bruta** sobre todos los triángulos, sin BVH. Para un vehículo de 100–250 k triángulos debería
  seguir siendo usable (estimación: decenas de ms por clic), pero arrastrar sobre la superficie puede ir justo.
- **Resolución de texturas pensada para prendas**: `PPM_VIEW = 2 px/mm`. Un lateral de 5 m serían 10 000 px de ancho
  por cara; para vehículos la vista previa necesita ~0,2–0,5 px/mm (estimación) y la producción nunca sale del visor.
- **Detalles de prenda dentro del motor**: `KNIT_ID`, `uTwoSided` (cuello), `FM.floor_y`, nombre `GarmentViewer`.
- `fashion_mesh.distortion` mide área, no estiramiento direccional (anisotropía), que es lo que importa al vinilo.

## 2. Viabilidad de reutilizarlo para vehículos

**Sí, sin segundo motor.** El contrato de malla por piezas con `uv` en mm, el picking que devuelve el punto en mm, el
arte por pieza y la cámara son exactamente la base que necesita un vehículo. Lo que falta son **ampliaciones del mismo
visor**, que la hoja de ruta ya prevé como H5(e) («visor 3D común desde `fashion_gl`»):

1. **Extraer el núcleo** a un paquete común (`render3d/`: cámara, renderizador, sombras, escenas, picking, offscreen)
   y dejar `fashion_gl` como fachada que lo usa con su sombreado de tela. Condición: `tests/test_fashion.py` y el
   selftest en verde sin cambiar un solo resultado de Fashion.
2. **Modelos de sombreado por pieza** (`item["shading"]`: `fabric` | `paint` | `vinyl` | `chrome` | `glass` |
   `rubber`): un `uMode` más en el mismo programa, con barniz (dos lóbulos especulares), metalizado y un **entorno de
   estudio procedural** para los reflejos (degradado cielo/suelo + softboxes analíticas: no hace falta HDR).
3. **Arte proyectado**: además del arte en el sistema de la pieza, un modo en el que cada vértice trae coordenadas de
   una **cara** del vehículo (§4) y la textura es de la cara, no de la pieza. Da la continuidad entre paneles gratis.
4. **Visibilidad, bloqueo y selección múltiple** por pieza; cristal al final y ordenado.
5. **Cargador de mallas** (glTF binario y OBJ) escrito con `json` + numpy, sin dependencias nuevas.
6. **BVH** para el picking si las mediciones lo piden (no antes).

Riesgo de coordinación: `fashion_gl.py` y `fashion_mesh.py` tienen ahora cambios sin commit de la sesión de Fashion.
La extracción (1) solo se hace con ese trabajo ya en `main` y avisando a esa sesión.

## 3. Arquitectura del Vehicle Catalog

Igual que las prendas de Fashion (`fashion_garments`: las del usuario mandan por id):

```
assets/signage/vehiculos/<id>/          incluidos (sin marcas ni dimensiones de un modelo comercial)
%APPDATA%\PhootFlow\signage\vehiculos\<id>\   del usuario (importados o medidos), mandan por id
    vehiculo.json      ficha técnica + paneles + caras + precisión + versión
    modelo.glb         geometría (opcional en los paramétricos: se genera)
    plantilla_<cara>.svg   plantilla ortográfica verificada a 1:1 (opcional)
    miniatura.png
```

Tres orígenes de geometría, con la misma ficha:

- **Paramétrico genérico** (recomendado para el catálogo inicial): como Fashion, la malla **sale de parámetros**
  (largo, ancho, alto, batalla, voladizos, altura de techo, inclinación del parabrisas, puertas correderas sí/no,
  portón o puertas traseras…). Cada panel nace con su id, su cara y sus bordes con nombre, así que el UV y la
  proyección se conocen por construcción. Se ofrecen «Furgoneta mediana genérica», «Furgoneta grande techo elevado
  genérica», etc. Nunca con nombre de fabricante.
- **Importado** (glTF/OBJ del usuario o de un proveedor con licencia): se leen los nodos por convención de nombres
  (§7) y se calculan proyección y aplanado.
- **Específico de fabricante** (`oem`): solo con datos y licencia que lo permitan; mismo formato.

El catálogo es datos: añadir un vehículo es añadir una carpeta, sin tocar el workspace. `check_catalog` (como
`fashion_doc.check_catalog`) avisa si un proyecto apunta a un vehículo o versión que ya no está.

**Versionado**: `model_version` (entero que sube con cada cambio de geometría) + `sha256` del `.glb` (o de los
parámetros en los paramétricos). El proyecto guarda id + versión + huella; si el catálogo cambia, el proyecto sigue con
la suya y se ofrece migrar (no se migra solo: el diseño aprobado no cambia sin querer).

## 4. Geometría y mapeado UV

Cada vértice de un panel lleva **dos sistemas de coordenadas en mm**, para dos usos distintos:

| Sistema | Qué es | Para qué |
|---|---|---|
| `proj` (cara) | Proyección ortográfica sobre el plano de su **cara**: lateral izquierdo, lateral derecho, frontal, trasera, techo. Ejes en mm en el marco del vehículo (origen en el suelo, centro entre ejes) | **Espacio de diseño** y de producción. Lo que se dibuja en el lateral pasa por puerta, corredera y aleta sin cortes. Es como trabaja la rotulación: plantillas laterales a escala |
| `uv` (panel) | Panel aplanado en mm (desarrollable: casi plano = proyección; curvo = aplanado conforme LSCM) | Medidas reales del panel, mapa de estiramiento, vista 2D por panel, piezas especiales (paragolpes) |

En el visor, el arte se muestrea por `proj` (modo «arte proyectado» del §2). Un panel que dobla una esquina
(paragolpes, aletas traseras) se asigna en v1 a su cara dominante por normal; el borde entre caras se marca como
**costura de cara** y se ve en 3D y en 2D. El envolvente continuo alrededor de una esquina queda para después.

El aplanado LSCM es nuevo: numpy sin scipy (gradiente conjugado sobre las ecuaciones normales con matrices dispersas a
mano, `np.add.at`). La distorsión se mide por triángulo como **estiramiento direccional** (valores singulares del
jacobiano 3D→2D), no solo por área como hoy `fashion_mesh.distortion`; esa función se amplía en el motor común.

## 5. Superficies y paneles

Jerarquía: **Vehículo → Cara → Panel → Zona**.

- **Cara** (`left`, `right`, `front`, `rear`, `top`): plano de proyección, marco y tamaño en mm, plantilla verificada
  opcional. Es la unidad de diseño (una página de lámina, §6).
- **Panel** (`door_front_l`, `sliding_door_r`, `rear_door_l`, `tailgate`, `hood`, `roof`, `fender_front_l`,
  `bumper_front`…): pieza de la malla con cara, material de base, visible, bloqueado, rotulable, transparencia,
  medidas (caja en `proj` y en `uv`), estiramiento (p5/p50/p95) y profundidad máxima de hundidos.
- **Zona** dentro de un panel o de una cara: `no_print` (cristal, manillas, faros, gomas, molduras, cerraduras),
  `restricted` (hundidos profundos, remaches, curvas fuertes: aviso al poner texto o logos), `glass` (permite vinilo
  microperforado si el material lo admite), `safe` (margen de seguridad respecto a juntas y bordes).
- **Juntas** (separación entre paneles) como polilíneas en `proj`, calculadas de los bordes de los paneles.
- **Obstáculos** (retrovisores, manillas, ruedas, faros) son nodos aparte con `role`: se pintan, se pueden ocultar,
  nunca reciben arte y su contorno proyectado alimenta las zonas `no_print`.

Funciones de §2.3 de la especificación → dónde viven: mostrar/ocultar y bloquear = estado del proyecto que el visor
lee; seleccionar varias = selección múltiple del visor; material y transparencia = `looks` por panel (como Fashion);
dimensiones y restricciones = ficha del panel + medidas calculadas.

## 6. Sincronización 2D/3D

**Una sola fuente de verdad**: la **lámina** del proyecto, un documento con la estructura de Flow (`flow_model`, sin
Qt): una página por cara, cada página con su tamaño real (Flow admite `w`/`h` por página), elementos de Graphics y la
especificación de producción (`doc["production"]`). La plantilla del vehículo (contorno, juntas, zonas `no_print`,
zonas de seguridad) va como **capas técnicas** bloqueadas (`production.tech_elements`, que ya existen) y no se
imprime.

- **2D → 3D**: al cambiar un elemento de una cara, se repinta solo esa cara con el pintor único de Graphics
  (`paint_element`) a la resolución de vista previa (más baja mientras se arrastra, como `PPM_DRAG`), y se sube como
  textura de la cara. Con espera corta y en caché por cara.
- **3D → 2D**: el picking devuelve panel + punto `proj`; arrastrar sobre la carrocería mueve el elemento en la página
  de esa cara con la misma operación que usa el editor 2D. Un solo historial (el del editor).
- **Producción** no se edita: se **deriva** de la lámina (§8) con sus propios ajustes (ancho de bobina, solape,
  exceso). Cambiar el diseño rehace la producción; nunca al revés.

Editor: **no hay editor nuevo**. La página de la cara se edita con la vista de Graphics prestada por el Shell
(`Shell.borrow_view`, como hace Tattoo con Vector) usando `flow_model.page_view` (la página como diseño de Graphics sin
copiar los elementos). **A verificar** al empezar la fase 4: que `GraphicsView` edita bien una `page_view` de Flow
(guardado, historial, imágenes enlazadas). Si no, la alternativa es que la lámina sea un diseño de Graphics de varias
páginas y producción lo convierta a documento de Flow al exportar (el «adaptador» de H5(a)).

## 7. Requisitos de activos 3D

Formato: **glTF 2.0 binario (`.glb`)**; OBJ con grupos como alternativa para importar.

- Unidades en metros (se pasan a mm al cargar), +Y arriba, +X hacia delante, origen en el suelo y centrado entre
  ejes. La escala se comprueba contra la ficha: fuera de ±1 % en largo, ancho o alto, no carga como medido.
- Un nodo por panel con nombre por convención: `panel:<id>`, `glass:<id>`, `obstacle:<id>`, `wheel:<id>`,
  `trim:<id>`. Lo que no siga la convención se carga como decoración sin rotular.
- Triangulado, normales coherentes, bordes de panel limpios a lo largo de las juntas (para aplanar y para las
  juntas 2D). Presupuesto orientativo de 50–250 k triángulos en total (estimación para el picking sin BVH).
- No hacen falta texturas ni UV (se calculan); los materiales los pone PhootFlow.
- En `vehiculo.json`: licencia, autor y fuente del modelo; sin logotipos ni marcas en los genéricos.

## 8. Estrategia de precisión para producción

Principio: **el visor no fabrica nada**. Producción sale de la lámina por cara en mm, a 1:1, nunca de una textura UV.

**Nivel de precisión por vehículo y por cara** (`precision`):

| Nivel | Qué significa | ¿Exporta «listo para producción»? |
|---|---|---|
| `illustrative` | Genérico paramétrico o importado sin verificar | No: exporta como **prueba**, con aviso en el informe y en la marca de página |
| `measured` | Medidas tomadas en el vehículo real (quién, cuándo, valores) dentro de tolerancia | Sí, para las caras medidas |
| `verified_template` | Plantilla ortográfica 1:1 de una fuente verificada o propia | Sí |
| `oem` | Datos del fabricante con permiso | Sí |

El preflight añade errores propios de rotulación (además de los de `production.preflight`):
`unverified_geometry` (cara no verificada), `over_gap` (texto o logo cruzando una junta), `in_no_print`,
`high_stretch` (elemento en zona con estiramiento > umbral del material), `low_dpi_at_size` (ppp efectivo al tamaño
real; en gran formato el mínimo lo fija el perfil, no un número fijo) y `face_seam`.

**Panelado (lo que falta en `production.py`, ya anotado en la hoja de ruta)**: cada cara se divide en tiras según el
**ancho útil de la bobina** del perfil, con **solape** y **exceso** configurables, orden y sentido de colocación,
marcas y numeración por tira. Los valores por defecto no se inventan: vienen del perfil del taller (genérico =
editable, con nota «no es la especificación de ningún fabricante», como ya hace `generic_profile`).

El aplanado UV se usa para **comprobar** (mapa de estiramiento, medidas reales del panel) y para piezas especiales
exportadas aparte con aviso explícito, no como base del archivo de impresión.

## 9. Dependencias con GRAPHICS, VECTOR y motores comunes

**Se usa tal cual**

- GRAPHICS: elementos, pintor único (`paint_element`), mm a 300 ppp (`PRINT_DPI`, `mm_to_px`), textos y fuentes,
  `ImageCache`, quitar fondo, vectorizar (AI Core), la vista prestada como editor.
- VECTOR: logotipos y vinilo de corte (texto a contornos, Buscatrazos, SVG en los dos sentidos); se abre prestada como
  en Tattoo (`Shell.borrow_view(ENV_VECTOR)`) y el resultado entra en la lámina como elemento vectorial.
- `flow_model` (sin Qt): páginas con tamaño propio, `page_view`; `flow_assets`: biblioteca, vínculos ok/modificado/
  perdido; `flow_store`: almacén con autoguardado y versiones (el que Tattoo ya usa).
- `production.py`: perfiles de fabricante, preflight, capas técnicas y CutContour, PDF con TrimBox/BleedBox,
  PDF/SVG/DXF/EPS técnicos, TIFF/JPEG con ICC, paquete ZIP.
- `workspaces.registry`, `entitlements`, `derechos`, `actions` (ids `signage.*`), ACADEMY (`workspaces: ["signage"]`).

**Hay que ampliar (una vez, en el motor común)**

| Ampliación | Motor | Quién más la aprovecha |
|---|---|---|
| Núcleo 3D extraído + sombreados + arte proyectado + visibilidad/bloqueo + cargador glTF/OBJ | `render3d/` desde `fashion_gl` | Fashion, Tattoo 3D, Footwear, Accessory |
| LSCM y estiramiento direccional | `render3d`/geometría | Fashion (sustituye la medida por área) |
| Panelado con solape y exceso; campos de perfil: ancho de bobina, laminado, plóter de corte | `production.py` | Gran formato, DTF, Signage 8.x |
| Producción sobre cualquier documento (H5a) | `production.py` | DTF, Tattoo, Fashion fase 6 |
| `warp` común (cuadrilátero y malla) desde lo que ya hay en `edits_engine` | nuevo módulo común (H5b) | Tattoo, DTF, maquetas de fachada y escaparate |

## 10. Modelo de datos

Separado en piezas que no se mezclan (vehículo, geometría, superficies, diseño, materiales, proyecto, producción).

**Ficha del vehículo** (`vehiculo.json`, del catálogo; el proyecto nunca la modifica):

```json
{"format": "phootflow-vehicle", "schema": 1, "id": "van_mid_generic", "model_version": 3, "sha256": "…",
 "name": "Furgoneta mediana genérica", "maker": null, "category": "van", "subcategory": "medium",
 "generation": null, "body": "cargo", "origin": "parametric",
 "dims_mm": {"length": 4950, "width": 1900, "height": 1950, "wheelbase": 3000},
 "dims_source": "parametric",
 "precision": {"vehicle": "illustrative", "faces": {"left": "illustrative"}},
 "params": {"…": "solo en los paramétricos"},
 "geometry": "modelo.glb",
 "faces": {"left": {"axis": [0, 0, -1], "rect_mm": [-2475, 0, 2475, 1950], "template": null}},
 "panels": {"sliding_door_r": {"face": "right", "printable": true, "base_material": "paint_white"}},
 "zones": [{"id": "handle_sliding_r", "kind": "no_print", "face": "right", "poly_mm": [[0, 0]]}],
 "cameras": {"three_quarter_front_l": {"yaw": 35, "pitch": 8, "fov": 30}},
 "license": {"name": "PhootFlow", "author": "", "source": ""}}
```

(Las dimensiones de este ejemplo son de relleno para mostrar el formato; los genéricos llevan siempre `illustrative`.)

**Proyecto** (`.pfsignage`, en `%APPDATA%\PhootFlow\signage\proyectos\<id>\` con `flow_store`):

```json
{"format": "phootflow-signage", "version": 1, "id": "…", "name": "…", "client": {"name": "", "contact": ""},
 "status": "draft",
 "vehicle": {"id": "van_mid_generic", "model_version": 3, "sha256": "…"},
 "measurements": {"left": {"by": "", "date": 0, "values_mm": {}, "tolerance_mm": 5}},
 "variants": [{"id": "v1", "name": "Propuesta A", "sheet": "lamina_v1.pfflow",
               "panels": {"hood": {"visible": true, "locked": false, "material": "vinyl_gloss", "color": "#FFFFFF"}}}],
 "active_variant": "v1",
 "references": ["<asset_id de flow_assets: fotos del vehículo>"],
 "renders": [], "production": {"profile": "generico", "tiling": {"roll_mm": null, "overlap_mm": null,
                                                                 "excess_mm": null, "direction": "h"}},
 "notes": "", "history": []}
```

Estados: `draft`, `design`, `client_review`, `approved`, `production`, `completed`, `archived`. Pasar a `approved`
guarda una versión congelada; la IA y las migraciones de catálogo nunca tocan una variante aprobada (crean otra).

**Lámina** (`lamina_<variante>.pfflow`): documento de Flow, una página por cara, capas técnicas de la plantilla.

**Materiales y acabados** (`assets/signage/materiales.json` + los del usuario): `{"id", "name", "maker", "ref",
"finish": "gloss|matte|satin|metallic|chrome|translucent|textured|carbon|reflective|clear", "color", "visual":
{"shading", "roughness", "metallic", "clearcoat", "opacity"}, "tech": {…}, "tech_source": ""}`. Lo visual y lo técnico
van separados como en `fashion_materials`; sin datos de fabricante inventados (campos vacíos hasta tener fuente y
permiso).

**Derechos**: `WS_SIGNAGE_ACCESS = "workspace.signage.access"`, fila `WS-SIGNAGE` con `vendible = False`,
`compatibles: {"WS-SIGNAGE": ["PF-DES"]}`, incluido en la composición de PF-ALL; misma paridad con
`servidor_licencias/functions/licencias/derechos.ts` y la migración del catálogo.

## 11. Riesgos y complejidad

| Riesgo | Impacto | Mitigación |
|---|---|---|
| **No hay modelos 3D de vehículos** y los de fabricante cuestan dinero o licencia | Alto | Catálogo inicial paramétrico genérico + importar glTF/OBJ propios; nada con marca sin permiso |
| **Responsabilidad de fabricación**: un vinilo impreso mal medido se paga | Alto | Niveles de precisión, preflight que bloquea «listo para producción» en caras no verificadas, producción solo desde la lámina 1:1 |
| Extraer `fashion_gl` con la sesión de Fashion trabajando en esos archivos | Medio | Extraer solo con su trabajo en `main`, Fashion como fachada, sus pruebas en verde |
| Rendimiento en Python: picking, repintar caras de 5 m, texturas grandes | Medio | Resolución de vista previa baja, caché por cara, BVH solo si hace falta (medir primero) |
| LSCM sin scipy | Medio | Gradiente conjugado propio; los paneles casi planos no lo necesitan |
| Reflejos convincentes sin IBL | Medio | Entorno procedural de estudio; es vista previa, no render final |
| `GraphicsView` editando una página de Flow | Medio | Prueba corta al empezar la fase 4; alternativa en §6 |
| Detección de superficies con IA en fotos: no hay modelo | Medio | v1 manual (cuadriláteros y máscaras con el `warp` común); IA después y siempre corregible |
| Comercial: PF-DES no incluye `production.preflight` | Decisión | Ver decisiones abiertas |
| Mezclar SIGNAGE 8.x (escaparates, gran formato) antes de tiempo | Bajo | Fuera de la primera versión; ya cubierto en parte por Flow + `production` |

Complejidad relativa por fase: 1 S · 2 M (paramétrico) · 3 L (motor 3D común) · 4 M · 5 L (panelado + aplanado) ·
6 M · 7 M · 8 por módulo.

## 12. Plan de implementación incremental

Cada fase termina con pruebas propias (sin fotos reales ni red), las del resto en verde y el selftest.

| Fase | Entrega | Reutiliza | Nuevo |
|---|---|---|---|
| **0** | Este documento | — | — |
| **1 — Base** ✅ | `signage/workspace.py` (registro), derecho y fila `WS-SIGNAGE` no vendible, `SignageView` con Proyectos / Catálogo / Diseñar / Producción, proyecto `.pfsignage` sobre `flow_store`, estados, Ctrl+K, ACADEMY | `workspaces.registry`, `flow_store`, `entitlements`, patrón de Tattoo | `signage/model.py`, `store.py`, `view.py` |
| **2 — Catálogo** ✅ | Esquema de ficha y validación, catálogo incluido/usuario, versionado y `check_catalog`, **generador paramétrico** (1 furgoneta mediana genérica de punta a punta, luego el resto de categorías), caras y paneles, miniaturas | patrón de `fashion_garments` | `signage/catalog.py`, `signage/parametric.py` |
| **2b — Láminas sin 3D** ✅ | Lámina por cara con la plantilla como guías, editada con Graphics prestado; ya se puede diseñar y exportar pruebas en 2D | Graphics (`guide`), `Shell.borrow_view` | `signage/sheet.py` |
| **3 — Visor 3D** | Extraer `render3d/` desde `fashion_gl` (Fashion igual), sombreados `paint`/`vinyl`/`chrome`/`glass`, entorno procedural, visibilidad/bloqueo/selección múltiple, cámaras de la ficha, cargador glTF/OBJ, arte proyectado por cara | `fashion_gl`, `fashion_mesh.pick` | `render3d/` (común) |
| **4 — Herramientas** | Sincronización lámina↔3D, arrastrar sobre la carrocería, editar logo en Vector prestado, capas por cara/panel, materiales y acabados | Graphics, Vector, `flow_assets` | `signage/sync.py`, materiales |
| **5 — Producción 2D** | Vista por panel aplanado, mapa de estiramiento, juntas y zonas, medidas reales, niveles de precisión y mediciones del usuario | geometría común | LSCM, estiramiento direccional |
| **6 — Fotos reales** | Foto del vehículo, cuadriláteros/mallas por zona, máscaras, luz y sombra de la foto sobre el arte; marcada siempre como simulación | `warp` común, máscaras de Edits | `signage/photo.py` |
| **7 — Producción** | Panelado con solape/exceso, perfiles de taller (bobina, laminado, corte), preflight de rotulación, exportación por tira y paquete | `production.py` ampliado (H5a) | campos de perfil, `tile()` |
| **8 — Ampliaciones** | Escaparates, señalética, gran formato, IA (propuestas, adaptar a otro vehículo, detectar superficies) | Flow, `production`, AI Core | por módulo |

Orden recomendado: 1 → 2 → 2b → 7 (panelado) → 3 → 4 → 5 → 6 → 8. Así SIGNAGE produce archivos útiles en 2D antes del
3D, sigue validando el patrón de workspace (lo que pedía el piloto) y el 3D llega sobre un motor común ya extraído.

## Estado de la fase 1 (hecha)

- Derecho `workspace.signage.access` y fila `WS-SIGNAGE` (no vendible, orden 150, exige GRAPHICS + VECTOR;
  complemento de PF-DES, incluido en PF-ALL) en `derechos.py` y en la migración 003. `WS-SIGNAGE` concede solo su
  derecho: lo de `production.preflight` sigue como decisión abierta (1).
- `signage/workspace.py` sustituye la entrada planificada de `workspaces/catalog.py` (estado `development`) y
  hereda su descripción, categoría y ajustes. Sale en «Espacios», Ctrl+K y Academy sin tocar el Shell.
- Proyecto sobre `workspaces.project_store.ProjectStore` (el almacén común de los workspaces, no `flow_store`
  directamente como decía la tabla).
- Catálogo con la estructura completa y **vacío**: el primer vehículo genérico es la fase 2.
- Diseño y Producción se ven y explican qué llega; no fingen funcionar. El panelado ya se guarda, sin valores por
  defecto.

## Estado de la fase 2 (hecha)

- `signage/parametric.py`: cuatro generadores, versión 1 cada uno. La ficha declara todos sus parámetros; si falta
  uno o no encajan entre sí (ruedas que no caben, puertas sobre un paso de rueda, cabina más ancha que la caja…), la
  ficha no carga y el catálogo dice por qué. Nada se completa por defecto.
  - `van` (19 parámetros): corredera derecha/izquierda/ambas/ninguna, dos hojas o portón, ventanas.
  - `car` (20): capó, parabrisas, techo, luna trasera, maletero o portón, 1 o 2 puertas por lado.
  - `box_truck` (16): cabina avanzada, bastidor (no rotulable), caja; dos hojas o persiana (zona `restricted`: el
    vinilo se corta en cada lama).
  - `bus` (17): frontal casi vertical, banda de ventanas, 1 o 2 puertas a la derecha, indicador de destino.
- Al cargar se construyen 5 caras con su contorno, paneles que cubren cada contorno sin huecos (las pruebas lo
  comprueban por superficie en los 10 incluidos), zonas de cristal, no imprimibles, restringidas y obstáculos, y las
  juntas entre paneles vecinos. Todo en mm, en las coordenadas `proj` de §4 (origen en el suelo).
- 10 genéricos incluidos, todos `illustrative`, sin fabricante, con una nota que dice que su silueta y sus medidas no
  son las de ningún vehículo comercial: furgoneta compacta, mediana y grande de techo elevado; turismo compacto,
  berlina y SUV; camión con caja y camión rígido grande; minibús y autobús urbano.
- `signage/drawing.py`: vista previa de cada cara y plantilla SVG a 1:1 en mm con capas (contorno, paneles, juntas,
  zonas, aviso) y los atributos `data-pf-*` del vehículo, su versión, su huella y su precisión. Es la base de la
  lámina de la fase 2b.
- Sin generador todavía: pick-up, camión articulado, deportivo/todoterreno como formas propias, motos, remolques y
  maquinaria (la categoría `future`). El `uv` aplanado y la malla 3D llegan con el visor (fase 3).

## Estado de la fase 2b (hecha)

Verificado al empezar (lo que §6 dejaba «a verificar»): `GraphicsView` no edita una `page_view` de Flow tal cual —guarda
con `G.save` en su carpeta de diseños y su historial es del diseño entero— y un diseño de Graphics tiene **un solo
tamaño para todas sus páginas**, mientras que cada cara mide distinto. Por eso la lámina **no es un documento de
Flow**: es un diseño de Graphics por cara. Producción (fase 7) la leerá desde ahí; si entonces hace falta Flow, se
convierte al exportar (el «adaptador» de H5(a)), sin cambiar lo guardado.

- `signage/sheet.py` (sin Qt al importar): `laminas/<variante>/<cara>.json` (formato de Graphics, `id` = la cara).
  **1 px = 1 mm** (`SHEET_DPI` = 25,4, unidad `mm`): Graphics enseña medidas reales y su PDF sale a tamaño real sin
  redondeos (`export_pdf` no redondea el `dpi`), y una cara de 5 m son 5000 px de lienzo, no 60 000. Página = caja
  `rect_mm` de la cara; x = u − u0, y = v1 − v; el origen usado queda en `d["signage"]["origin"]`.
- Plantilla = 7 capas de elementos `vector` de Graphics (cristales, no imprimible, con restricciones, obstáculos,
  paneles, juntas, contorno) con `guide: True`, `locked` y `sg_template`. Van **encima** del arte. `sync` las rehace con
  la ficha actual y deja el arte en el mismo sitio **del vehículo** aunque cambie la caja; `is_stale` compara la huella.
- Cambio mínimo en Graphics (común): un elemento con `guide` se pinta al editar (`paint_element(editing=True)`), no al
  exportar ni en miniaturas (`editing=False`), y en el lienzo no se elige ni se mueve y deja pasar el clic
  (`ElementItem.sync`). `size_label` usa el `dpi` del diseño. Ningún otro módulo usa `guide` todavía.
- Avisos al diseñar (`zone_hits`, por la caja del elemento, ≥ 1 cm²): arte sobre un cristal, una zona no imprimible o
  con restricciones o un obstáculo. El preflight de rotulación sigue siendo la fase 7.
- `create` nunca pisa una cara que exista; una variante aprobada no crea ni edita; `duplicate` copia la lámina a la
  variante nueva (y no pisa una que exista).
- Vista: página **Diseño** (caras con miniatura, avisos, vista previa recortada al contorno con la plantilla encima,
  «Crear la lámina», «Editar en Graphics», «Rehacer la plantilla», «Exportar PNG…», «Exportar prueba PDF…») y página
  oculta con la vista de Graphics prestada bajo `VK.BorrowBand` («Volver a la lámina», selector de cara). Durante el
  préstamo Graphics guarda en la carpeta de la lámina (`ddir`) y su «Mis diseños» enseña las caras; al devolverla
  recupera su carpeta, el diseño que tenía y la pantalla en que estaba. Su deshacer vale mientras se edita la cara.
- Salida de esta fase, siempre marcada como prueba: `export_proof_pdf` (una página por cara a 1:10 con la plantilla
  encima y «PRUEBA DE DISEÑO — NO APTA PARA PRODUCCIÓN») y `export_face_png`. Exportar desde Graphics da solo el arte
  (sin guías) a tamaño real. Los archivos de producción salen del panelado (fase 7).
- Pendiente para fases siguientes: logotipos editados en Vector prestado y colocados en la lámina (fase 4), vista 3D
  (fase 3) y panelado/preflight (fase 7).

## Estado de las fases 3, 5 y 7 (motores hechos, sin ventanas)

Las ventanas esperan la lámina de Diseño. Todo es sin Qt salvo lo que pinta `production`.

- **Vehículo en 3D** (`signage/vehicle3d.py`, sobre `render3d`): `open_car(cfg, proyecto, variante)` da la escena con la lámina de cada cara a
  escala; `refresh()` vuelve a pintar solo las caras cuya huella cambió. `notes` = avisos. RENDER dice qué caras han cambiado (`link.changed_faces`).
- **Estiramiento** (`signage/stretch.py`): `measure(ficha)` por panel, con dos cuentas. `design` = lo que se alarga el dibujo por mirarse de frente
  (exacto para la malla); `vinyl` = lo que tendría que dar de sí el material aunque se corte a medida (se extiende el panel en plano lo más rígido
  posible, no con el aplanado conforme de §4, que conserva ángulos y no tamaños). Comprobado con un plano, un plano a 45°, un cilindro y un casquete.
  `under` = lo que hay bajo un rectángulo de la lámina, `picture` + `legend` = el mapa. De 1 a 14 s por vehículo (el autobús): en un hilo, con
  `stop`; con `flat=False`, solo el dibujo, mucho más rápido. **Límites, siempre en `limits`**: la forma es la de la ficha; un genérico no tiene
  nervios, hundidos ni bordes doblados; ningún tope de material viene puesto; donde la malla no casa vértice con vértice, `vinyl` sale algo bajo.
- **Producción** (`signage/produce.py`): `check` (no escribe) y `produce` (carpeta nueva, o nada si falla). Sale de la lámina, nunca de la textura 3D.
  Paños con `production.panel_plan`/`export_panels_pdf` (rollo, solape y material de más del proyecto o del taller; si faltan, se dice), corte
  por paño en DXF a tamaño real, cristales y zonas como guía, `informe.txt`/`.json`. Paños de más de 5 m: PDF a 1:10. `state` = si la lámina o
  el vehículo cambiaron después; el registro lo guarda la ventana en `doc["exports"]`.
- **Apta solo si** la precisión de la cara en la ficha de ahora es de producción y no hay errores. Si no: «PRUEBA_» en el nombre, marca en cada paño
  (`export_panels_pdf(mark=)`) y sin archivos de corte.

- **Medir el vehículo** (`signage/survey.py`): `from_generic` o `from_photo` (foto de lado con escala) crean una ficha tuya, origen `measured`; las
  medidas llevan quién y cuándo, y son de ajuste (`fit`) o de comprobación (`check=True`). `todo` = lo que falta, en frases, con las distancias que
  conviene medir. Un panel es apto si las medidas cuadran con la tolerancia del taller (sin valor por defecto), fijan la forma, hay al menos una de
  comprobación y alguien lo confirmó; se recalcula siempre y cualquier cambio lo anula. En una cara a medias solo se fabrica lo comprobado, y se
  corta panel a panel; si hay diseño en lo no comprobado, sale como prueba. `sheet.adopt` pasa el proyecto a esa ficha: el arte sigue en su sitio en
  mm, dice lo que ha quedado fuera y no toca lo aprobado. Escribir «measured» a mano en una ficha ya no vale: hacen falta las medidas.

**Ningún vehículo de los que trae PhootFlow puede salir como apto** hasta medirlo. Solo se comprueban las esquinas de cada panel, no los bordes curvos entre
ellas. Los DXF no se han abierto en un programa de corte. `doc["measurements"]` queda sin uso: las medidas son del vehículo, no del proyecto.

## Decisiones abiertas (de David)

1. ¿`WS-SIGNAGE` incluye `production.preflight` aunque PF-DES no lo tenga, o el preflight de rotulación es parte del
   propio workspace?
2. Fuente del primer vehículo: paramétrico genérico (recomendado), un modelo glTF con licencia o medir uno real.
3. Momento de extraer `render3d/` desde `fashion_gl` en coordinación con la sesión de Fashion.
4. Valores por defecto de panelado (ancho de bobina, solape, exceso): ¿los de tu taller o proveedor de referencia?
