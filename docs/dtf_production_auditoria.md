# DTF PRODUCTION — Fase 0: auditoría y arquitectura propuesta (15/12/2026)

Entregable de la especificación maestra «PHOOTFLOW — DTF PRODUCTION». **No se ha modificado código.** Cada punto
lleva su etiqueta:

- **[Hecho]**: comprobado leyendo el código o los documentos del repositorio (con la ruta).
- **[Propuesta]**: diseño nuevo, pendiente de que David lo apruebe.
- **[Por verificar]**: depende de algo que no se ha podido comprobar aquí (un RIP, una librería, un límite).

---

## 1. Auditoría del trabajo DTF existente

### 1.1 Lo que hay: decisiones y diseño, **ningún código DTF**

| Dónde | Qué contiene | Estado |
|---|---|---|
| `docs/dtf_workspace.md` | Decisión de David: DTF es un **workspace aparte (WS-DTF)**, no parte de FASHION. Repaso de las 20 herramientas de zankstudios.com y cómo entra cada una. Organización en **3 pantallas**: Preparar imagen (pila de pasos no destructivos), Hoja DTF (montaje, perfiles, blanco, espejo, preflight, presupuesto) y Pedrería/vinilo. Reglas: nunca capturas del visor 3D, el original no se toca, ningún formato de RIP único, nada de «listo para imprimir» sin preflight. | [Hecho] diseño |
| `docs/fashion_arquitectura.md` §8 bis | Requisitos de partida (movidos a WS-DTF): extracción por zona desde las capas 2D a tamaño físico; **tinta blanca** desde el alfa compuesto (umbral, densidad 0–100 %, choke/expansión en mm con morfología de OpenCV, conservar trazos finos, semitono opcional); **tres modos de blanco según el RIP** (el RIP lo genera / archivo aparte en grises / canal plano con nombre en TIFF, este último sin verificar con Pillow); constructor de hojas `.pfdtfsheet` con *MaxRects* o *skyline*; perfiles de impresora/RIP/proveedor; lista de comprobaciones del preflight; ficha técnica y ZIP. | [Hecho] diseño |
| `docs/hoja_de_ruta/H0-H2_auditoria_arquitectura_matriz.md` §B.5 y §C | Base reutilizable estimada en **~40 %**. `production.py` sirve en parte; **lo que recibe un `doc` de Flow no sirve sin cambiar**. Orden aprobado: H4 núcleo de workspaces → H5 extraer servicios (primero la **orden de producción genérica**) → H6 piloto **SIGNAGE** → H7 TATTOO → **DTF** → … | [Hecho] plan vigente |
| `docs/modelo_comercial.md` §3.2 | Derecho reservado `fashion.dtf.export` («no se crea hasta que exista la función»). | [Hecho] |
| `assets/academy/categorias.json` | Categoría de Academy `produccion.dtf` («DTF»), probada en `tests/test_academy.py`. Sin tutoriales. | [Hecho] |
| `fashion_garments.py`, `fashion_materials.py` | Solo texto informativo («DTF, DTG, serigrafía…» por prenda y tejido). | [Hecho] |
| `fashion_design.py` | Arte por pieza en mm, `placements`/`place` (posiciones de impresión respecto al escote). Es el origen natural de «Enviar a DTF». | [Hecho] |

Búsqueda de `dtf`, `gang sheet`, `white ink`, `tinta blanca`, `nesting`, `plancha` en todo el repositorio: **no hay
ningún módulo, clase, función, tabla ni prueba de DTF.** No existen `fashion_dtf.py`, `.pfdtfsheet`, perfiles DTF
ni la fila `WS-DTF` del catálogo.

### 1.2 Infraestructura ya hecha que DTF necesita

| Pieza | Ruta | Qué aporta | Encaje |
|---|---|---|---|
| Registro de workspaces | `workspaces/registry.py` | `Workspace` (id, derecho, entornos que necesita, vista perezosa, extensión de archivo), `access()` con el mensaje de oferta | Tal cual. DTF solo se registra (como `tattoo/workspace.py`, 17 líneas) |
| Puerta en el Shell | `app.py` `Shell.switch`, `_entitlements`, `borrow_view` | Entrada por «Espacios», Ctrl+K y doble clic; préstamo de la VectorView (Tattoo Designer) | Tal cual. DTF puede pedir prestadas Graphics y Vector igual que Tattoo |
| Derechos | `derechos.py`, `entitlements.py`, `servidor_licencias/.../derechos.ts`, migración 003 | Catálogo versionado; `compatibles` admite **varias** compras de origen por workspace | Añadir la fila `WS-DTF` (no vendible) en los tres sitios y sus pruebas de paridad |
| Patrón de proyecto de workspace | `tattoo/model.py`, `tattoo/store.py` | Proyecto JSON normalizado, diseños por referencia con `flow_assets`, versiones, recuperación, papelera | Modelo a copiar para el «DTF Job» |
| Biblioteca común | `flow_assets.Library` | Recursos por referencia (id por ruta), vínculo ok/modified/missing, duplicados, colecciones | Tal cual para «Design Asset» |
| Producción | `production.py` | Ver §1.3 | Parcial |
| Exportación raster | `export_formats.save_raster` | PNG con alfa, TIFF LZW 8/16 bits, ppp en metadatos, ICC incrustado en RGB | Tal cual para la salida «el RIP genera el blanco» |
| Exportación vectorial | `export_formats.vector_svg/pdf/eps/dxf` | SVG, PDF/EPS (CMYK real) y DXF en mm | Corte y vinilo |
| Quitar fondo | `graphics_engine.remove_background`, `masks.segment` | Color liso, persona con IA, objeto con GrabCut | Paso «Quitar fondo» |
| Ampliar | `fx_engine.upscale` (Real-ESRGAN x4v3, Lanczos sin modelo) | Mejora de resolución | Asistente de calidad |
| Semitono | `fx_engine._halftone` | Trama de puntos a 45° (privada, pensada como efecto artístico) | Base del semitono DTF; faltan LPI, ángulo, forma y salida en alfa |
| Vectorizar | `ai_core` (`get_engine`, perfiles, SVG saneado) | Vectorización clásica local con diálogo común | Vinilo de corte, contornos |
| Vector | `vector_*` (Buscatrazos, simplificar, SVG en los dos sentidos, texto a contornos) | Preparación de trazados | Vector & Cut Preparation |
| Alinear / imán | `graphics_engine.align`, `distribute`, `snap_lines`, `snap` | Sobre elementos de Graphics | Útil si la plancha usa elementos de Graphics |
| Trabajos en segundo plano | `ai_core/jobs.py` | Cola con progreso, avisos y cancelación | Lotes y automatización |
| Registro de acciones | `actions/` | Ids estables, atajos, Ctrl+K, enlace desde Academy | Las acciones de DTF se declaran aquí |
| Academy | `academy/` | Fichas con `workspaces`/`actions`, categoría `produccion.dtf` | Tutoriales DTF |

### 1.3 `production.py` en detalle

| Función | Depende de Flow | Sirve para DTF |
|---|---|---|
| `Profiles` (`%APPDATA%\PhootFlow\flow\fabricantes`), `normalize_profile`, `generic_profile` | No (solo `FM.new_id`) | Sí, ampliando el perfil con una sección `dtf` (§9) |
| `to_mm`/`from_mm`, `UNITS`, `icc_info`, `inspect_raster`, `_issue`, `summary`, niveles Error/Aviso/Recomendación | No | Sí, tal cual |
| `effective_dpi`, `preflight`, `report_text`, `export_print_pdf`, `export_package`, `export_tech_*`, `cut_contour_from_image` | **Sí**: reciben un `doc` de Flow/Graphics y una `ImageCache` de Qt | El **algoritmo** sí (p. ej. el contorno de corte por dilatación del alfa); la firma no |
| `save_icc_raster` | No | **No para DTF tal cual**: convierte a CMYK y **aplana la transparencia sobre blanco** (línea 1068). En DTF eso destruye justo lo que hace falta |

Conclusión **[Hecho]**: lo que la hoja de ruta llama «orden de producción genérica» (H5a) **no existe todavía**.

### 1.4 Funcionalidades: hechas, parciales y pendientes

| Módulo de la especificación | Estado | Detalle |
|---|---|---|
| Estructura del workspace, acceso | **Parcial** | Registro, puerta y préstamo de vistas hechos (Tattoo). Falta DTF en el catálogo y el registro |
| Dashboard y trabajos | Pendiente | Patrón de proyecto de Tattoo reutilizable |
| Importación PNG/JPEG/TIFF/WebP | **Hecho** (motores) | `engine.py`/Pillow; TIFF 16 bits con `_read_16bit` |
| Importación SVG | **Hecho** (motores) | `vector_svg`, `ai_core/sanitize` |
| Importación PDF | **Pendiente / por verificar** | No se ha encontrado lector de PDF de entrada. Requisito: PySide6 ≥ 6.8 (`requirements.txt`); si QtPdf viene en el paquete instalado, `QPdfDocument` rasteriza [Por verificar] |
| Quitar fondo, ampliar, recortar, girar, espejo | **Hecho** (motores) | Falta la pila no destructiva de DTF |
| Limpiar bordes, semitransparencias, choke/spread | Pendiente | Diseñado en §8 bis; nada escrito |
| Dimensiones físicas y ppp efectivos | **Parcial** | `effective_dpi` existe solo para documentos de Flow |
| Máscara de blanco | Pendiente | Diseñada en §8 bis |
| Semitono DTF | **Parcial** | `fx_engine._halftone` como base |
| Gang sheet manual | Pendiente | Imán/alinear de Graphics reutilizables |
| Nesting | Pendiente | Nada escrito |
| Perfiles | **Parcial** | `production.Profiles` sin campos DTF |
| Preflight DTF | **Parcial** | Formato de incidencias reutilizable; reglas DTF pendientes |
| Exportación PNG con alfa / TIFF / SVG / DXF | **Hecho** (motores) | Falta exportar hojas grandes por franjas (§13) |
| CMYK con alfa, canal blanco con nombre | Pendiente / [Por verificar] | Pillow no lo escribe; haría falta un escritor TIFF propio |
| Automatización y recetas | Pendiente | `ai_core/jobs` como base |
| Tutoriales Academy | Pendiente | Categoría ya creada |
| Licencias | Pendiente | Fila `WS-DTF` |

### 1.5 Duplicidades y deuda técnica detectadas

1. **Tres ubicaciones de perfiles para lo mismo** [Hecho]: `flow\fabricantes` (código), `fashion\perfiles_dtf`
   (§8 bis) y `dtf\perfiles` (`dtf_workspace.md`). Propuesta: **una sola**, la de `production.Profiles`, con la
   sección `dtf` dentro del perfil.
2. **No hay un sistema de proyectos común** [Hecho]: `flow_store`, `fashion_doc` y `tattoo/store` versionan cada uno
   a su manera. La especificación pide «usar el sistema de proyectos existente»: el más cercano es el de Tattoo.
   H5(d) de la hoja de ruta propone unificarlo sobre `flow_store`; no conviene que DTF añada un cuarto.
3. **`production.py` acoplado a Flow** [Hecho] (ya anotado en la auditoría H0-H2).
4. **`save_icc_raster` aplana el alfa** [Hecho]: correcto para imprenta, incorrecto para DTF.
5. **Contradicción de orden** [Hecho]: la hoja de ruta pone DTF después de SIGNAGE (piloto) y TATTOO. Esta
   especificación lo pide ahora. Hay que decidir si DTF adelanta a SIGNAGE (ver §16).
6. **Idioma de los estados**: la especificación usa Draft/Preparation/…; la interfaz de PhootFlow es en español.
   Propuesta: ids internos en inglés, etiquetas en español (Borrador, Preparación, Montaje, Revisión técnica,
   Aprobado, En producción, Terminado, Archivado).

---

## 2. Componentes reutilizables (resumen)

Tal cual: `workspaces.registry`, `Shell.switch`/`borrow_view`, `entitlements`, `flow_assets.Library`,
`export_formats` (raster y vector), `graphics_engine.remove_background`, `masks.segment`, `fx_engine.upscale`,
`ai_core` (vectorizar y cola de trabajos), `vector_*`, `actions`, `academy`, `production.Profiles`, `icc_info`,
`inspect_raster`, formato de incidencias del preflight.

Con cambios: `production.effective_dpi`/`preflight`/`cut_contour_from_image` (sacar el núcleo sin `doc` de Flow),
`fx_engine._halftone` (hacerla pública y paramétrica), `save_icc_raster` (opción de conservar el alfa).

---

## 3. Modelo de datos [Propuesta]

Un trabajo DTF = un archivo `.pfdtf` (JSON) en `%APPDATA%\PhootFlow\dtf\trabajos`, con versiones, recuperación y
papelera como `tattoo/store.py`. Los conceptos de la especificación se mapean así, **sin tablas nuevas en Supabase**
(todo es local, como el resto de documentos):

| Concepto | Dónde vive |
|---|---|
| DTF Job | Raíz del `.pfdtf`: `name`, `client`, `created`, `status`, `profile` (id), `notes`, `exports[]`, `versions` |
| Design Asset | Registro de `flow_assets.Library` (referencia, nunca copia del original) |
| Print Configuration / diseño preparado | `designs[id]`: `asset`, `steps[]` (pila no destructiva), `size_mm`, `rotation`, `mirror`, `qty`, `safe_mm` |
| White Ink Mask | `designs[id].white`: parámetros (no píxeles); la máscara se calcula y se guarda en caché por hash |
| Gang Sheet | `sheets[id]`: ancho, largo (fijo o «crece»), unidad, márgenes, separación, orientación, `locked` |
| Gang Sheet Item | `sheets[id].items[]`: `design`, `x_mm`, `y_mm`, `rot` (0/90/180/270), `locked`, `group` |
| Production Profile | `production.Profiles` + sección `dtf` |
| Preflight Report | `preflight[]` del último análisis (incidencias con `code`, `level`, `where`, `why`, `fix`) |
| Production Export | `exports[]`: ruta, formato, fecha, **versión del trabajo**, hash del perfil, resultado del preflight |
| Production Version | Instantánea del `.pfdtf` en `dtf\versiones` al aprobar y al exportar |

Trazabilidad: original (Library) → pasos → diseño preparado → hoja → archivo exportado, todo con ids y la versión.

Paquete propuesto (sin Qt salvo `ui`): `dtf/model.py`, `dtf/store.py`, `dtf/prep.py`, `dtf/white.py`,
`dtf/nesting.py`, `dtf/preflight.py`, `dtf/export.py`, `dtf/workspace.py`, `dtf/ui/…`. Núcleo común extraído a
`production_core.py` (o dentro de `production.py`, sin importar Flow): ppp efectivos de un raster, contorno por
dilatación, incidencias y perfiles.

---

## 4. Gang Sheet Builder [Propuesta]

- Coordenadas en **mm** en el modelo; píxeles solo al pintar y al exportar (ppp del perfil).
- Lienzo propio y ligero (QGraphicsView) que pinta miniaturas a ≤ 2048 px; nunca la hoja a resolución de impresión.
  Elegir un lienzo propio en vez de prestar el de Graphics: la hoja tiene reglas distintas (rollo que crece,
  separación mínima visible, solapes en rojo, área no imprimible) y el lienzo de Graphics arrastra páginas, texto y
  efectos que aquí sobran. Las funciones puras de `graphics_engine` (alinear, distribuir, imán) se reutilizan si
  los elementos se expresan como cajas.
- Operaciones: añadir, duplicar ×N, borrar, mover, girar 90°, escalar (cambia `size_mm` del diseño, con aviso de
  ppp), agrupar, alinear, distribuir, bloquear, copiar/pegar, cuadrícula, deshacer (`flow_history.History`).
- Métricas siempre visibles: área útil, ocupada (por **píxeles opacos**, no por cajas), desperdiciada, %
  aprovechamiento, largo de film y coste si el perfil tiene precio por metro.

## 5. Viabilidad del nesting [Propuesta]

Colocar piezas en un rollo de ancho fijo minimizando el largo es *strip packing*, NP-difícil: **no se promete el
óptimo**. Dos niveles:

1. **Rectángulos** (cajas del contenido opaco + separación): *MaxRects* (Best Short Side Fit) y *skyline*, giros
   0/90 si el diseño lo permite, varias ordenaciones (área, alto, ancho) y nos quedamos con la más corta. Python
   puro, milisegundos para cientos de piezas. Viable y bien conocido.
2. **Forma real** (para pegatinas y logos irregulares): máscara del alfa a 1–2 mm por celda, dilatada con la mitad
   de la separación; colocación «abajo-izquierda» buscando el primer hueco libre con convolución (numpy FFT o
   `cv2.filter2D`, sin scipy). Viable para decenas o pocos cientos de piezas en segundos; hay que medirlo
   [Por verificar] antes de prometer tiempos.

Siempre: los bloqueados son obstáculos fijos, se respetan márgenes y orientación obligatoria, agrupación por diseño,
cliente o trabajo como orden de colocación, y el resultado es editable a mano. La interfaz dice «propuesta
automática», con su % y el largo, nunca «óptima».

## 6. Arquitectura de la máscara blanca [Propuesta]

Entrada: RGBA del diseño preparado, a la resolución de salida. Parámetros del perfil (editables por trabajo):

1. **Umbral de alfa** (0–255) → qué píxeles llevan blanco.
2. **Semitransparencias**: `umbral` (sólido o nada), `semitono` (trama en el alfa, `_halftone` paramétrica) o
   `conservar` (blanco proporcional; solo si el RIP lo admite).
3. **Choke / spread en mm** → px con el ppp; morfología elíptica de OpenCV. **Conservar trazos finos**: con la
   transformada de distancia, lo más fino que `min_line_mm` no se estrecha.
4. **Densidad** 0–100 % (valor de gris del blanco).
5. **Quitar blanco bajo el color de la prenda** (opcional, prenda oscura): zonas del diseño cercanas al color de la
   prenda sin tinta ni blanco.

Vistas: original, máscara, combinada sobre el color de la prenda o del film, y antes/después. Edición manual =
pincel que suma/resta sobre la máscara, guardado como trazos (no destructivo).

Salida según `profile.dtf.white_mode`: `rip` (PNG con alfa; el RIP genera el blanco), `separate` (PNG/TIFF en
grises aparte), `channel` (TIFF con canal plano con nombre: **[Por verificar]**, Pillow no lo escribe; haría falta un
escritor TIFF propio y probarlo con cada RIP).

## 7. Integración con Production Engine [Propuesta]

1. Extraer de `production.py` un núcleo sin Flow (ppp efectivos de un raster, incidencias, perfiles, contorno de
   corte desde un alfa). Flow sigue llamando a lo de siempre, que pasa a usar ese núcleo; sus pruebas deben seguir en
   verde. Esto es exactamente H5(a) de la hoja de ruta: lo hace DTF si va antes que SIGNAGE.
2. El preflight DTF añade sus reglas y devuelve el mismo formato de incidencia, ampliado con `where`, `why` y `fix`
   (la especificación pide qué, dónde, por qué y cómo).
3. El paquete ZIP de DTF reutiliza la estructura de `export_package` (archivos + informe + perfil usado).

## 8. Integración con Color Management [Propuesta]

- [Hecho] Hoy: ICC incrustado en PNG/TIFF RGB (`save_raster`) y conversión a CMYK con LittleCMS (`save_icc_raster`,
  aplanando el alfa). No hay un servicio de color común.
- Propuesta: espacio de trabajo sRGB; perfil ICC del perfil de producción si lo hay; prueba en pantalla
  (soft-proof) con LittleCMS y aviso de **fuera de gama** (ida y vuelta RGB→perfil→RGB con ΔE > umbral) solo si hay
  un ICC CMYK de la impresora. Texto fijo en la interfaz: «Vista orientativa: el color final depende de la
  impresora, la tinta, el film y el RIP calibrados».

## 9. Arquitectura de perfiles [Propuesta]

Mismo almacén que `production.Profiles` y sección nueva `dtf` (las claves que falten toman el valor del genérico,
como hoy):

```json
"dtf": {"kind": "dtf" , "printer": "", "rip": "", "film": "", "ink": "",
        "roll_width_mm": 600, "max_length_mm": 0, "dpi": 300, "margins_mm": [5, 5, 5, 5], "gap_mm": 5,
        "mirror": false, "white_mode": "rip", "white": {"alpha_threshold": 128, "semi": "threshold",
        "choke_mm": 0.0, "spread_mm": 0.0, "density": 100, "min_line_mm": 0.5},
        "output": {"format": "png", "bit_depth": 8, "icc": "", "max_file_px": 0},
        "price_per_m": 0.0, "cut": {"required": false}, "requirements": ""}
```

El genérico no es la especificación de nadie (igual que hoy) y el preflight lo dice. Los perfiles de fabricante
se importan/exportan como JSON. `kind` deja sitio a DTF UV, vinilo y gran formato (SIGNAGE) sin otro sistema.

## 10. Formatos y compatibilidades verificables

| Salida | Estado |
|---|---|
| PNG RGBA 8 bits con ppp y sRGB | [Hecho] lo escribe `save_raster`; es el caso habitual «el RIP genera el blanco» |
| TIFF RGBA LZW 8 bits | [Hecho] Pillow |
| TIFF RGBA 16 bits | [Por verificar] el soporte de Pillow para 16 bits con alfa es limitado |
| Máscara de blanco aparte (PNG/TIFF en grises) | Viable con Pillow [Propuesta] |
| TIFF con canal plano «White» | [Por verificar] escritor propio + prueba con cada RIP |
| CMYK con alfa | [Por verificar] Pillow no lo guarda de forma fiable |
| PDF con la imagen y el blanco como separación | [Por verificar] hoy las tintas planas solo se escriben para trazos (`export_tech_pdf`) |
| SVG / DXF / PDF / EPS de corte | [Hecho] `export_formats` y `production.export_tech_*` |
| Formatos propios de RIP | Ninguno verificado. No se anuncia compatibilidad con ningún RIP concreto |

## 11. Riesgos técnicos

1. **Memoria de las hojas** [Hecho, cálculo]: 60 cm × 10 m a 300 ppp = 7 087 × 118 110 px ≈ **3,3 GB** en RGBA.
   Imposible en memoria y en un `QImage`. Exportar **por franjas** con un escritor PNG en streaming (zlib por filas)
   o partir la hoja en tramos que diga el perfil (`max_file_px`). Los límites de tamaño de QPainter/QImage y de
   cada RIP [Por verificar].
2. **El blanco depende del RIP**: sin probar con un RIP real no se sabe qué modo usa cada uno.
3. **Nesting por forma**: tiempo con muchas piezas sin medir.
4. **Lectura de PDF** de entrada no disponible hoy.
5. **Acoplamiento de `production.py` a Flow**: extraer sin romper Flow.
6. **Cuarto sistema de proyectos** si no se decide la base común.
7. **Color**: sin cadena calibrada, cualquier vista es orientativa.

## 12. Complejidad por módulo

| Módulo | Complejidad | Por qué |
|---|---|---|
| Registro, catálogo, dashboard, trabajos | Baja | Patrón de Tattoo |
| Preparación (pila, tamaño, ppp, quitar fondo, ampliar) | Media | Motores hechos; falta la pila y la vista |
| Máscara blanca | Media | Morfología conocida; edición manual y vistas |
| Gang sheet manual | Media-alta | Lienzo nuevo, deshacer, métricas |
| Nesting rectangular | Media | Algoritmos conocidos |
| Nesting por forma | Alta | Rendimiento |
| Perfiles | Baja | Ampliar lo existente |
| Preflight DTF | Media | Reglas nuevas, formato hecho |
| Exportación por franjas | Alta | Escritor en streaming, memoria |
| Canal blanco / CMYK+alfa | Alta, con incertidumbre | Depende de RIP reales |
| Vector & Cut | Media | Vector y `cut_contour_from_image` ya hechos |
| Automatización / recetas | Media | `ai_core/jobs` |
| Academy | Baja | Fichas JSON |

## 13. Plan incremental [Propuesta]

Cada fase termina con pruebas sintéticas en verde y sin romper las existentes.

| Fase | Entrega | Reutiliza |
|---|---|---|
| **0** ✓ | Este documento | — |
| **1 — Consolidación** | Fila `WS-DTF` (no vendible; opcional con PF-DES y PF-FSH, incluido en PF-ALL) en `derechos.py`, migración y `derechos.ts` con paridad; `dtf/workspace.py`; `dtf/model.py` + `store.py`; dashboard con trabajos por estado; pruebas de acceso con y sin derecho | registry, Shell, Tattoo |
| **2 — Preparación** | Núcleo de producción sin Flow (ppp efectivos de raster); pila de pasos no destructiva; importar desde disco, Library, Graphics y Vector; tamaño físico, ppp efectivos y avisos; quitar fondo, ampliar, espejo, girar, recortar, umbral de alfa | production, flow_assets, G, fx_engine |
| **3 — Blanco** | `dtf/white.py` y sus vistas; semitono paramétrico | `_halftone`, OpenCV |
| **4 — Hoja** | Lienzo, edición manual, métricas, nesting rectangular; luego por forma (fase 4b, tras medirlo) | graphics_engine, flow_history |
| **5 — Perfiles** | Sección `dtf`, editor, importar/exportar | production.Profiles |
| **6 — Preflight** | Reglas DTF con qué/dónde/por qué/cómo | formato de production |
| **7 — Exportación** | PNG por franjas, máscara aparte, corte SVG/DXF, ZIP con trazabilidad; canal blanco solo tras verificarlo con un RIP | export_formats, production |
| **8 — Automatización e IA** | Recetas, lotes, tutoriales de Academy vinculados a acciones; «Enviar a DTF» desde FASHION | ai_core, actions, academy |

Orden dentro de cada fase: motor sin Qt con pruebas → interfaz → documentación en `CLAUDE.md`.

## 14. Decisiones de David

1. **Orden** — decidido (15/12/2026): **DTF primero**, por delante de SIGNAGE y TATTOO. DTF hace la extracción
   del núcleo de producción sin Flow (H5a) en su fase 2.
2. **Proyectos** — resuelto por el código: mientras se escribía esta auditoría apareció el almacén común de los
   workspaces (`workspaces.project_store.ProjectStore`); DTF lo usa (no hay cuarto sistema).
3. **Compatibilidad comercial** — aplicada la propuesta de la especificación §16, pendiente de confirmar:
   opcional con PF-DES y PF-FSH, incluido en PF-ALL, `vendible = false` hasta que exista.
4. **Primer RIP real** — abierta; hace falta en la fase 7.

### Fase 1 hecha (15/12/2026)

Fila `WS-DTF` y derecho `workspace.dtf.access` en `derechos.py` y la migración 003 (`derechos.ts` lee el catálogo
de la base de datos: no cambia), registro `dtf/workspace.py` (sustituye su entrada planificada de
`workspaces/catalog.py`), `dtf/model.py`, `dtf/store.py`, `dtf/view.py` (Panel, Trabajo, Diseños con tamaño real y
ppp efectivos), selftest y `tests/test_dtf.py`. Siguiente: fase 2, Design Preparation.

### Fase 2 hecha (15/12/2026): Design Preparation

- **Núcleo de producción sin Flow** (`production_core.py`): unidades, ppp efectivos, formato de incidencia
  (nivel, código, qué, dónde, por qué, cómo arreglarlo), estadística del alfa y contorno desde el alfa.
  `production.py` lo importa y sigue exportando los mismos nombres (Flow no cambia: sus pruebas pasan).
- **Pila de pasos no destructiva** (`dtf/prep.py`): el diseño guarda los pasos; el original se lee y se prepara al
  vuelo. Pasos: quitar fondo (motor de Graphics), recortar lo transparente, recortar, girar, reflejar, contraste y
  color, quitar ruido, mejorar resolución (motor de efectos: Real-ESRGAN o Lanczos), transparencias (umbral,
  motas, huecos) y limpiar bordes (encoger + quitar el color del fondo antiguo). Un paso que falla se salta y se
  avisa. La ampliación con IA solo corre en la imagen final.
- **Vectores**: SVG (saneado con AI Core), documentos de Vector y diseños de Graphics entran con su tamaño natural
  y se rasterizan al tamaño de impresión a los ppp recomendados del perfil (DTF imprime píxeles).
- **Avisos** con el formato común, contra `min_dpi`/`rec_dpi` del perfil de producción.
- **Recetas** de pasos con nombre (`%APPDATA%\PhootFlow\dtf\recetas`), aplicables a un diseño o copiables a
  todos los del trabajo.
- **Interfaz**: página «Preparar» y «Añadir desde…» (Biblioteca, Graphics, Vector) en Diseños.

Pendiente de esta fase, a propósito: el PNG final a resolución completa se calcula en el hilo de la ventana (con
IA y fotos grandes puede tardar; pasará a un trabajo de `ai_core.jobs` cuando llegue la exportación, fase 7) y
el umbral de semitransparencias es fijo (8/247) hasta que el perfil DTF lo diga (fase 5). Siguiente: fase 3,
tinta blanca.

### Fase 3 hecha (15/12/2026): tinta blanca

- `dtf/white.py` (sin Qt): máscara desde el diseño preparado con umbral de alfa, semitransparencias como sólido o
  nada, **semitono binario paramétrico propio** (lineatura en lpp y ángulo; `fx_engine._halftone` es una trama
  suave a ángulo fijo, no sirve para tinta) o blanco proporcional; choke/spread en mm con protección de trazos
  finos (lo que no sobrevive a una apertura del grosor mínimo no se estrecha); sin tinta donde el diseño es del
  color de la prenda; retoques a mano como trazos (no píxeles); densidad. Parámetros en mm: la vista previa
  reducida y la imagen final dan lo mismo.
- Ajustes del trabajo y, por diseño, solo lo que cambia; los retoques son siempre del diseño. Los valores por
  defecto se presentan como punto de partida, no como valores universales (spec): el perfil DTF los sustituirá.
- Vistas: sobre la prenda (el color sin blanco debajo se ve apagado), máscara sola y diseño. Avisos con el
  formato común. «Guardar máscara PNG…» en grises con los ppp reales (opción negro = tinta, según el RIP).

Por verificar con un RIP real (fase 7): convención de la máscara (blanco o negro = tinta), si admite blanco
proporcional y el canal de blanco con nombre. La vista combinada es una aproximación, no una prueba de color.

### Fase 4 hecha (16/12/2026): planchas

- `dtf/sheet.py` (sin Qt): plancha = film de ancho fijo y largo fijo o que **crece** hasta un máximo; márgenes y
  separación (punto de partida, no universales); elementos = copias de diseños con posición en mm, giro extra de
  0/90/180/270 y candado. `conflicts` (solapes o menos de la separación, fuera de la zona imprimible, sin tamaño),
  `missing` (copias por colocar según `qty`), edición (añadir, duplicar, mover, girar sobre el centro, alinear,
  repartir, candado, imán a 1 mm) y `metrics` (largo y metros de film, aprovechamiento por cajas y por píxeles con
  tinta de la imagen preparada, coste si el perfil trae `price_per_m`).
- Colocación automática = **propuesta**: MaxRects (borde inferior más alto primero, desempate Best Short Side Fit),
  giros de 90° opcionales, cuatro ordenaciones y la que deja el film más corto. Lo que tiene candado no se mueve y
  hace de obstáculo; «Añadir los que faltan» no mueve nada. Con largo fijo, lo que no cabe se ofrece en otra plancha.
  Medido: 160–230 piezas en ≈0,9 s, sin solapes en pruebas aleatorias, 88–95 % por cajas.
- En el trabajo: `doc["sheets"]` saneado al leer (sin elementos de diseños borrados), `DM.add_sheet` (con los ajustes
  de otra), `remove_sheet`, `sheet`, `designs_by_id`. Deshacer con el historial del trabajo.
- Página «Planchas» (`dtf/sheet_ui.py`, `SheetPage`): lienzo propio QGraphicsScene en mm con miniaturas de ≤ 512 px
  hechas en un hilo (nunca la plancha a resolución de impresión), solapes y salidas en rojo, cifras y lista de lo que
  falta (doble clic = una copia). Teclas: flechas (Mayús ×10), R, Ctrl+D, L, Supr.

Pendiente: encaje por la forma real (máscara del alfa; medir antes de prometer tiempos), agrupar por cliente,
copiar/pegar entre planchas y exportar la plancha (fase 7). Siguiente: fase 5, corte y vector.

### Fase 5 hecha (23/12/2026): perfil del taller y corte

- **Perfil DTF** (`dtf/profile.py`, sección `dtf` de `production.Profiles`; no hay otro almacén): film (ancho útil,
  largo máximo, margen, separación, precio por metro), archivo (ppp, ppp mínimos, lado máximo, umbrales de
  semitransparencia, espejo, convención de la máscara), tinta blanca y corte. Lo que el taller no ha dicho queda en
  `null`; PhootFlow usa entonces un **punto de partida** y la interfaz lo dice («Sin decir · se usa N»). El
  precio y el lado máximo no tienen punto de partida. `verified` lo marca quien haya hecho la prueba.
- Capas del blanco: punto de partida ⊕ perfil ⊕ trabajo ⊕ diseño. El trabajo pasa a guardar solo lo que se cambia
  (`white_own`; en los de antes, lo que seguía en el punto de partida se toma por no decidido).
- **Corte** (`dtf/cut.py`, página «Corte»): contorno desde el alfa preparado con distancia en mm, siguiendo la forma o en
  rectángulo, con o sin huecos, simplificado a una tolerancia en mm. Avisa de trozos y entradas más finos que los límites
  del taller y dice dónde están; en la plancha, de cortes que se pisan o se salen. Guarda SVG, DXF (mm) y PDF con la tinta
  plana de corte usando los escritores de las capas técnicas de Flow (`production.write_tech_*`, separados sin cambiar
  un byte de lo que sale de Flow).
- Una sola cuenta de colocación (`sheet.place_points`: espejo y luego giro) para el corte y la exportación; la miniatura de
  la plancha ya enseña el espejo del diseño.

Por verificar con una máquina real: que la plotter lea estos archivos y las marcas de registro (no se ponen: cada máquina
usa las suyas).

### Fase 6 hecha (23/12/2026): preflight

- `dtf/preflight.py` (sin Qt): junta lo que ya revisa cada parte (preparación, blanco, corte y planchas) y añade lo del
  trabajo (sin diseños o planchas, copias que faltan o sobran, espejos que se anulan, quién hace el espejo, lo que el taller
  no ha dicho, perfil sin comprobar) y lo de la plancha contra el perfil (más ancha que el film, más larga o con más
  píxeles de lo que admite, margen y separación por debajo de lo pedido). Mismo formato de incidencia: qué, dónde, por qué
  y cómo arreglarlo, más `go` = la página donde se arregla. **Nunca cambia nada.** Un diseño que no está en ninguna
  plancha solo avisa.
- El informe queda en `doc["preflight"]` con la huella de lo revisado (`signature`: diseños, archivos en disco, planchas,
  ajustes y perfil): si algo cambia, dice que hay que volver a revisar. No es un paso que deshacer.
- Página «Preflight»: en un hilo, con progreso y Cancelar; «Ir a…» lleva al diseño o la plancha; informe en texto.

### Fase 7 hecha (23/12/2026): exportar la plancha

- `dtf/export.py` (sin Qt en la ventana): sale de los diseños preparados a resolución completa, nunca de miniaturas. Cada
  diseño se lleva una vez a su tamaño × ppp (alfa premultiplicado), se le calcula el blanco a esa resolución y se deja en un
  temporal ya girado; la plancha se escribe por franjas de 256 filas en un PNG que se comprime sobre la marcha, color y
  máscara a la par. Después **se vuelve a leer**: suma de control de cada bloque, medida, ppp, tinta total y dónde cae cada
  copia, al píxel.
- Archivos: `_color.png` (RGBA, ppp, sRGB), `_blanco.png` (grises, clara u oscura según el perfil), `_corte.svg/.dxf/.pdf`,
  `_ficha.txt` (medidas, copias, SHA-256, valores del taller y cuáles son punto de partida) y, si se quiere, un ZIP. La
  plancha entera sale en espejo solo si el perfil lo pide.
- Nunca pisa («-2» en todos a la vez); todo se escribe como `.part` y toma su nombre al final: cancelar o fallar no deja nada.
- Página «Exportar» (también el Exportar del carril): pasa el preflight si hace falta y pregunta si hay errores; en un hilo,
  con progreso y Cancelar. Lo exportado queda en `doc["exports"]` y se cuenta a LIBRARY.
- Medido con `python tools/medir_exportar_dtf.py`: film de 58 × 300 cm a 300 ppp (6850 × 35 433 px, 971 MB sin comprimir),
  64 copias: 28 s con colores planos (7 MB) y 56 s con textura de foto (318 MB); exportar sube el pico de memoria unos
  230 MB, no los 971. El límite está en un solo diseño muy grande, que sí va entero en memoria mientras se prepara.

No se hace: canal de blanco con nombre dentro del archivo (D-115, primer RIP) ni el arte en PDF (los motores comunes no
escriben la imagen con su transparencia y sus tintas como la pide un RIP de DTF; no se inventa).

### Fase 8, lo hecho (23/12/2026)

- El PNG preparado y la máscara sueltos se calculan en un hilo con Cancelar (`DtfView.run_long`) y no quedan a medias
  (`store.save_whole`). Copiar, cortar y pegar copias, también de una plancha a otra (Ctrl+C, X, V).
- Exportar todas las planchas de una vez, receta copiable a todos los diseños y «Enviar a DTF» desde FASHION (ya estaban
  las dos últimas). Guía de Academy `dtf-primera-plancha`. Catálogo de motores y de espacios al día.

**Necesita decisión de David:**

1. **Primer taller y RIP reales** (programa, impresora, un perfil verdadero y una prueba impresa): sin eso siguen «sin
   comprobar» la convención del blanco, el espejo y los ppp, y no se hace el canal de blanco con nombre.
2. **PDF del arte** (con transparencia y tinta plana de blanco): hace falta un escritor nuevo y un RIP con el que probarlo.
3. **Encaje por la forma del dibujo**: ahora se coloca por cajas. Ahorra film con dibujos redondos o irregulares; hay
   que medir cuánto y cuánto tarda antes de prometerlo.
4. **Pedrería, vinilo, marcos y desgaste** (`docs/dtf_workspace.md`): módulos nuevos con su diseño de pantalla.
5. **Marcas de registro** para la plotter: cada marca usa las suyas; hace falta saber la máquina.
6. **Acciones de DTF en Ctrl+K y en las recetas de Academy**: el registro común solo admite entornos y Shell; abrirlo
   a los espacios es de todos ellos, no solo de DTF.
7. **Pasar de «en desarrollo» a «beta» y ponerlo a la venta** (`WS-DTF` sigue sin poderse vender).

### Texto original de las decisiones pendientes

1. **Orden**: ¿DTF adelanta al piloto SIGNAGE y a TATTOO (y hace él la extracción H5a del motor de producción)?
2. **Proyectos**: ¿DTF copia el patrón de `tattoo/store.py` o se unifica antes el almacén común (H5d)?
3. **Compatibilidad comercial**: ¿WS-DTF opcional con PF-DES **y** PF-FSH, incluido en PF-ALL?
4. **Primer RIP real** con el que probar el blanco (sin él, la fase 7 solo garantiza PNG con alfa).
