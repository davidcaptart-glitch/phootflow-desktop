# PhootFlow 2027–2030 · H0 auditoría, H1 mapa de arquitectura y H2 matriz de funcionalidades

Estado: **primera versión, 15/12/2026.** Este documento no cambia código. Es la base de los cuatro documentos vivos
de la hoja de ruta:

| Documento vivo | Dónde | Estado |
|---|---|---|
| Master Roadmap | `docs/hoja_de_ruta/` (este archivo abre la serie) | Empieza aquí |
| Technical Architecture | §A de este archivo; se separará en `docs/hoja_de_ruta/arquitectura.md` cuando cambie el primer motor | Borrador |
| Workspace Specifications | `docs/tattoo_studio_arquitectura.md`, `docs/dtf_workspace.md`, más uno por workspace | 2 de 12 |
| Product & Licensing Matrix | `docs/modelo_comercial.md` (ya existe; no se toca aquí) | Fases 2–4 hechas, sin desplegar |

Método: lectura del repo en `main` (commit `3e7cb9c`) **más el árbol de trabajo sin commit** (23 archivos
modificados, 5 nuevos, de varias sesiones a la vez), los documentos de `docs/` y una ejecución completa de
`python -m unittest discover -s tests` en offscreen. Donde algo depende de trabajo sin commit se marca con *(sin commit)*.

---

## A. Mapa técnico real (H1)

### A.1 Tamaño y forma

- 85 módulos `.py` en la raíz + `ai_core/` (paquete). ≈ 65 000 líneas. Sin paquetes por entorno: todo es plano en la
  raíz, con prefijo por entorno (`graphics_*`, `vector_*`, `flow_*`, `fashion_*`).
- Regla que sí se cumple: **motor sin Qt + vista con Qt** en casi todo (`*_engine.py`, `vector_model/geom/ops`,
  `flow_model/store/assets`, `fashion_pattern/mesh/doc`, `production`, `derechos`). Es lo que permite probar sin
  ventana y lo que hace viable la hoja de ruta.
- Monolitos de interfaz: `graphics.py` (5 609), `edits.py` (3 977), `app.py` (3 359), `flow.py` (3 338),
  `studio.py` (2 847). No son deuda urgente, pero cada workspace que se cuelgue de ellos debe hacerlo por API del
  motor, no heredando la vista (ver la decisión de Tattoo de «reparentar `VectorView`»).

### A.2 Los 7 entornos

Todos están en el `Shell` (`app.py`, `ENVS` = events, studio, edits, graphics, vector, flow, fashion). Cada uno
tiene **una sola instancia** creada en `Shell.__init__`.

| Entorno | Vista | Motor (sin Qt) | Documento propio | Historial | Estado |
|---|---|---|---|---|---|
| EVENTS | `app.Main`, `review.py`, `people_ui.py`, `session_setup_ui.py`, `progress_panel.py` | `engine.py`, `smartcrop.py`, `people.py`, `styles.py`, `session_*.py`, `dcp.py`, `luts.py`, `scene_ai.py`, `eyes.py`, `bokeh.py` | sesión en `<salida>/.phootflow/` + `<sesión>.phootflow` | n/a (revisión guardada) | Producción (uso real de David) |
| STUDIO | `studio.py`, `cropview.py`, `zoomview.py` | `studio_engine.py`, `masks.py`, `fx_engine.py`, `bokeh.py` | `.phootflow/studio/<foto>.json` | propio (en la vista) | Funcional, primera versión |
| EDITS | `edits.py`, `edits_ui.py` | `edits_engine.py`, `edits_adjust.py`, `masks.py`, `fx_engine.py` | `.phootflow/edits/<foto>.json` | propio | Funcional |
| GRAPHICS | `graphics.py` + 10 `graphics_*` de UI | `graphics_engine.py`, `graphics_textfx.py`, `graphics_magic.py`, `graphics_templates.py`, `graphics_online.py` | `diseños/*.json` | `undo_st` (instantáneas JSON en la vista) | Funcional, el más completo |
| VECTOR | `vector.py`, `vector_canvas.py`, `vector_gradient_ui.py` | `vector_model/geom/ops/history/render/svg/bool/paint/snap.py` | `.pfvector` | `vector_history` (transacciones) | Funcional *(snap, guías y capas arrastrables sin commit)* |
| FLOW | `flow.py` | `flow_model/history/store/assets/render/share.py`, `production.py` | `.pfflow` | `flow_history` (instantáneas) | Parcial (ver `docs/flow.md` §4) |
| FASHION | `fashion.py`, `fashion_gl.py` | `fashion_pattern/garments/mesh/materials/doc.py` | `.pffashion` | `flow_history` reutilizado | Fase 1 de 7, **ya en el Shell** |

Pasarelas entre entornos (todas en `Shell`): Events → Studio/Edits (`request_studio`, `request_edits`), Studio →
Edits (`attach_studio_button`), Flow lee la carpeta de Events, Graphics lee el análisis de Events
(`graphics_magic`), «Convertir en vector» desde Events, Studio, Edits, Graphics y Vector (`vectorize_ui`).

### A.3 Servicios core de la hoja de ruta: qué hay de verdad

| Servicio core | Qué existe | Dónde | Grado | Duplicidad / hueco |
|---|---|---|---|---|
| **Asset Management** | Biblioteca por referencia, ids por ruta, colecciones, carpetas inteligentes, duplicados (hash + dHash), vínculos ok/modified/missing, `place`/`relink`/`embed` | `flow_assets.py` | Bueno, pero **vive dentro de Flow** | Sin escáner de FASHION (`MODULES` no lo tiene). Graphics tiene su propia biblioteca de «Subidos» (`diseños/subidos`, `enlaces.json`) y Vector sus `recursos`: tres almacenes de recursos |
| **Identity & Access** | Licencia por clave + huella del equipo; token Ed25519, 7 días sin conexión | `license.py`, Edge Function `licencias` | Funciona | Sin usuarios ni organizaciones (aplazado con razón en `modelo_comercial.md` §3.6) |
| **Licensing / Entitlements** | Catálogo versionado, `resolve`, token v2, `entitlements.allowed/can_enter`, administración | `derechos.py`, `entitlements.py`, `admin_licencias_comercial*.py`, migración 003 | Motor hecho *(sin commit)* | **No está conectado al Shell** (fase 6 de `modelo_comercial.md`): hoy ningún entorno ni workspace consulta `entitlements`. Migración y función sin desplegar |
| **History (deshacer)** | Cuatro implementaciones | `graphics.py` (`undo_st`), `flow_history.py` (Flow y Fashion), `vector_history.py` (transacciones), Studio y Edits (propias) | Funcionan | **Duplicado ×4–5.** `vector_history` es el mejor diseño (transacciones, `merge`); `flow_history` el más reutilizado |
| **Document Store / versiones** | Escritura atómica, autoguardado aparte, recuperación, 30 versiones | `flow_store.py` | Bueno | `fashion_doc.py` reimplementa versiones/eliminados/recuperación; `vector_model.save/load` y `graphics_engine.save/load` no tienen versiones. **Duplicado ×2, ausente ×2** |
| **Color** | Perfiles DCP de cámara, LUT .cube, ICC reales al exportar raster, CMYK «simple» en vectores y PDF | `dcp.py`, `luts.py`, `production.save_icc_raster`, `export_formats`, `graphics_engine` | Fuerte en foto, básico en diseño | No hay gestión de color común (espacio de trabajo, prueba en pantalla, intención). Tres caminos a CMYK |
| **Typography** | Catálogo Fontsource + Fontshare, «Mías» con licencia, instalar por usuario, aviso de fuente «personal» | `graphics_online.py` (solo Graphics) | Bueno en Graphics | Vector usa solo fuentes de Qt/Windows; `production.installed_fonts` para el preflight. **No es un servicio**: es parte de Graphics |
| **AI Core** | Cola de trabajos, vectorización (proveedor Clásico, 8 perfiles), saneado SVG, biblioteca | `ai_core/` *(sin commit en parte)* | Arquitectura buena, un solo motor | La IA «de verdad» (YOLOX, YuNet, SFace, CLIP, MediaPipe, Real-ESRGAN, GFPGAN, segmentación) **no pasa por AI Core**: está en `engine`, `smartcrop`, `people`, `scene_ai`, `eyes`, `fx_engine`, `masks`, cada una con su descarga de modelo |
| **Export** | Raster (JPG…AVIF, TIFF 16 bits/CMYK), animado, vector (SVG/PDF/EPS/DXF escritos a mano) | `export_formats.py` | Bueno | Graphics (`G.export_svg/pdf`), Vector (`vector_svg`) y Production (`export_tech_*`) escriben sus propios SVG/PDF/DXF. **Cuatro escritores de SVG y tres de PDF** |
| **Preflight / Production** | Perfiles de fabricante, preflight sin tocar el diseño, `effective_dpi`, TrimBox/BleedBox, tintas planas (CutContour), DXF/SVG/EPS técnicos, TIFF/JPEG con ICC, paquete ZIP | `production.py` | Muy bueno | **Acoplado al documento de Flow** (`import flow_model`, opera sobre `doc` de Flow/Graphics). Fashion, DTF, Tattoo y Signage lo necesitan sobre otros documentos |
| **3D** | Visor OpenGL 3.3 core, sombras, render fuera de pantalla | `fashion_gl.py` | Bueno | Propio de Fashion; Tattoo pide un `gl_viewer` común (su §7) |
| **Compartir / revisión** | GALLERY y REVIEW por Google Drive | `flow_share.py`, `drive.py` | Hecho, sin probar con cuenta real | Events sube a Drive por su lado (`drive.py` directo) |
| **Design System** | Tema, chips, `SideSheet`, `CommandPalette`, iconos SVG | `theme.py`, `ui.py`, `icons.py` | Bueno | — |
| **Workspaces (registro)** | **No existe.** Diseñado en `docs/tattoo_studio_arquitectura.md` §2 (`workspaces/registry.py`) | — | 0 % | Es la pieza que falta para todo lo de §4.1 |

### A.4 Motores de la §5 de la hoja de ruta

#### Drawing & Illustration Engine
- **Existe:** Vector (modelo de nodos paramétricos, Bézier p/i/o, pluma, lápiz con ajuste de Schneider, Buscatrazos
  `vector_bool`, trazado compuesto, degradados, texto a contornos, SVG en los dos sentidos, imán y guías
  *(sin commit)*); Graphics (pluma y nodos, Buscatrazos `G.pathfinder`, texto curvo, `svg_to_vector`);
  Edits (capas de pintura con pincel, borrador y presión de tableta, pinceles de medios naturales).
- **Falta:** simetría en vivo, grosor y unidades en mm en Vector (lo pide Tattoo), ancho variable de trazo,
  pincel vectorial, fusión de formas a mano alzada, perspectiva/cuadrícula isométrica.
- **Duplicado:** formato de nodos compartido (bien), pero **dos Buscatrazos, dos importadores SVG, dos
  exportadores SVG, dos imanes, dos historiales** entre Graphics y Vector (ver §A.5).

#### 3D Product Engine
- **Existe:** `fashion_mesh` (malla desde el patrón, costuras ≤ 0,1 mm, maniquí, oclusión), `fashion_gl`
  (visor, `OffscreenRenderer`), materiales visuales (`fashion_materials`).
- **Falta:** cargador OBJ/GLB, exportar GLB (Fashion fase 4), simulación de tela (fase 7), objetos que no son
  prendas (zapatillas, gorras, tazas, packaging: FOOTWEAR, ACCESSORY, PRODUCT).
- **Duplicado:** nada todavía; **riesgo** de que Tattoo cree su propio visor si no se extrae antes `fashion_gl` a un
  visor común.

#### Surface Mapping Engine
- **Existe por piezas:** patrón 2D ↔ malla 3D en Fashion (cada vértice guarda su pieza y su punto en mm),
  transformación libre de 4 esquinas en Edits (`quad`, Ctrl+T), texto curvo en Graphics, recorte con forma
  (`G.cut_image`), «Armonizar» (Lab) en Edits.
- **Falta:** deformación por malla (warp) y por perspectiva **como motor común**, calcomanía proyectada sobre una
  malla, mockups (fachada, escaparate, camiseta plana, cuerpo). Tattoo planea `warp.py`; Signage y DTF necesitan lo
  mismo.
- **Duplicado:** no hay; hay que evitar `tattoo/warp.py` y crearlo como motor compartido.

#### Production Engine
- **Existe:** `production.py` (ver §A.3) y `export_formats.py`. Presets de gran formato ya incluidos (valla 8×3 m,
  lona PVC, roll-up, rótulo, vinilo de escaparate y de suelo, mural, PLV) y tintas técnicas (corte, hendido, etc.).
- **Falta:** desacoplarlo del documento de Flow (una «orden de producción» genérica: piezas a tamaño real + perfil),
  panelado/mosaico de gran formato con solape, marcas de ojales y bastidor, impresión en espejo, máscara de blanco
  (DTF), semitono, constructor de hojas (DTF), PDF/X validado (fuera de alcance: no hay validador).
- **Duplicado:** escritores de PDF/SVG/DXF propios dentro de `production.py` además de los de `export_formats.py`.

#### Photography Workflow Engine
- **Existe y es lo más maduro:** revelado RAW + DCP + filmic (`engine`, `dcp`), análisis (exposición, giro, nitidez,
  caras, ojos, escena), descarte, recorte inteligente con composición explicada, personas (SFace, conocidas entre
  sesiones), estilos aprendidos, LUT, B/N, bokeh, retrato, «Mejorar con IA», XMP, ZIP, Drive, revelado no
  destructivo de Studio, capas de Edits, propagación entre fotos.
- **Falta:** sesión de 2000 fotos sin probar; Drive con cuenta real sin probar; dorsales/números de jugador.
- **Duplicado:** menor. Studio y Events revelan por el mismo camino (`load_linear` + `tone`); las descargas de
  modelos están repartidas (`E.setup_detector`, `E.setup_faces`, `fx_ui.ensure_enhance_models`).

#### Brand & Presentation Engine
- **Existe:** kit de marca de Graphics (`diseños/marca.json`: colores, paletas, fuentes de título y cuerpo, logos;
  `G.load_brand/save_brand`, `M.style_from_palette`), marcas de Flow (`flow_assets` `brands`, `new_brand`,
  `brand_from_graphics`) y `flow_model.apply_brand` (fuentes por papel del texto, colores), 47 plantillas, «Estilos»
  y «Diseñar con las fotos de la sesión», tipos de documento presentación/diagrama/experiencia en Flow, GALLERY y
  REVIEW.
- **Falta:** BRAND con interfaz en Flow (`docs/flow.md` §4), modo presentación a pantalla completa, STORY,
  DELIVERY, marca en Vector y Fashion, reglas de marca (zona de respeto del logo, tamaños mínimos) en el preflight.
- **Duplicado:** **tres representaciones de la marca**: el kit de Graphics, la marca de la biblioteca de Flow
  (copiada del kit, no enlazada) y la copia incrustada en cada `.pfflow` (`doc["brand"]`). Cambiar el logo en Graphics
  no llega a Flow.

### A.5 GRAPHICS frente a VECTOR (solapes)

Los dos son entornos distintos y deben seguir siéndolo (Canva + Illustrator «ligero» frente a ilustración de
precisión). Lo que se solapa son **motores**, no pantallas:

| Capacidad | GRAPHICS | VECTOR | Propuesta |
|---|---|---|---|
| Nodos Bézier | `el["nodes"]` p/i/o, `nodes_to_d`/`d_to_nodes` | el mismo formato p/i/o (bien) | Mantener el formato común; `vector_geom` como única librería de geometría |
| Booleanas | `G.pathfinder` | `vector_bool` (QPainterPath a 4000 u + reajuste de curvas) | Graphics llama a `vector_bool` |
| SVG entrada | `graphics_elements.svg_to_vector` (Iconify) | `vector_svg` (CSS, herencia, use/symbol, arcos, `<!ENTITY>` rechazado) | `vector_svg` como único lector; Graphics convierte de su resultado |
| SVG salida | `G.export_svg` | `vector_svg` | Uno |
| Texto a contornos | `text_color_paths` | `VR.text_qpath` | Uno |
| Imán/guías | propio | `vector_snap` *(sin commit)* | Compartir el cálculo (sin Qt) |
| Deshacer | instantáneas JSON | transacciones | `vector_history` como modelo común a medio plazo |
| Degradados | no | `vector_paint` | Graphics los gana gratis si usa `vector_paint` |
| Vectorizar | `G.vectorize` (es el motor del proveedor Clásico) | por `ai_core` | Ya unificado por AI Core |

Ya hay dependencias cruzadas: `vector_render` importa `graphics_engine`, y Flow pinta los `.pfvector` con
`vector_render`. El sentido correcto es **Vector = motor de geometría; Graphics = composición y plantillas**.

### A.6 Deuda técnica

1. **El paquete de código de `build.yml` no está al día.** La lista `Copy-Item` del paso «Paquete de código» no
   lleva 28 módulos: `vector*.py` (13), `flow*.py` (7), `fashion*.py` (7), `production.py` y `vectorize_ui.py`;
   tampoco copia la carpeta `ai_core/`. Como `Shell.__init__` hace `import vector`, `import flow` e
   `import fashion`, una instalación «source» **no arrancaría**. La comprobación del propio paso lo detecta
   (`Faltan en el paquete de código…`), así que **la próxima etiqueta `v*` fallará en CI**. Además esa comprobación
   solo mira `*.py` de la raíz: no vería que falta `ai_core/`. El `.exe` de PyInstaller sí recoge los imports
   aunque falten de `--hidden-import`.
   **Corregido el 15/12/2026 (H3, sin commit):** el paso copia ahora todos los `*.py` de la raíz menos
   `admin_licencias*`, más cada carpeta con `__init__.py` (hoy `ai_core/`, `workspaces/`, `tattoo/`) sin `__pycache__`; comprueba que no falte ninguno (también en subcarpetas) y que
   la administración no se cuela; e importa los 84 módulos desde la carpeta del paquete con `python -I -B`, de modo
   que un módulo nuevo no puede volver a quedarse fuera. Simulado en local con Windows PowerShell: 92 archivos `.py`,
   ningún `.pyc`, importa bien; y si falta un módulo, falla.
2. **Pruebas:** ver §A.7.
3. **Trabajo sin commit de varias sesiones** (Vector, Flow, AI Core, modelo comercial, Fashion): 23 archivos
   modificados y 5 nuevos. La fase 0 de Tattoo y el §9 de Fashion piden cerrarlo en `main` antes de seguir.
4. **`entitlements` sin conectar.** Mientras el Shell no consulte los derechos, ningún workspace puede venderse
   aparte. Es la dependencia de todo lo de §B.2.
5. **`production.py` acoplado a Flow** y **marca triplicada** (arriba).
6. **IA fuera de AI Core**: cada modelo con su descarga, su caché y su hilo.

### A.7 Pruebas (ejecución del 15/12/2026, offscreen, árbol de trabajo con los cambios sin commit)

- **424 pruebas, todas en verde** (1 omitida), en 72 s. `CLAUDE.md` todavía dice 397.
- Ruido que no hace fallar pero conviene limpiar: 4 `RuntimeError: Internal C++ object … already deleted` de
  temporizadores que se disparan después de cerrar la vista (`graphics.Canvas.fit`, `vector_canvas.fit_all`),
  `ResourceWarning` de archivos sin cerrar en `tests/test_all.py` y los avisos de TensorFlow Lite de MediaPipe.
  Lo primero es un fallo real en pequeño: un `QTimer.singleShot` sobre un widget ya destruido. En la app puede
  pasar al cerrar un documento muy rápido.
- Es una foto del momento: hay sesiones cambiando Vector y Flow a la vez, y otras sesiones han visto pruebas de
  Vector rotas a lo largo del día.
- No hay pruebas de: el Shell con los 7 entornos a la vez (solo el selftest), el paquete «source» (lo que habría
  detectado §A.6.1 antes de la CI) ni la puerta de derechos en el Shell (no existe aún).

---

## B. Matriz de funcionalidades (H2)

Leyenda: ✅ hecho · 🟡 parcial · ⬜ pendiente · — no aplica.

### B.1 Por entorno

| Entorno | Hecho | Parcial | Pendiente (según sus documentos) |
|---|---|---|---|
| EVENTS | Análisis, descarte, estilos por tipo y aprendidos, LUT, B/N, DCP, recorte inteligente con composición, personas, retrato, bokeh, IA de mejora, XMP, ZIP, reanudar, Drive, ajustes guardados, panel «¿Cómo editar?», «Convertir en vector» | Drive (sin cuenta real), HEIC/NEF HE (dependen de librerías/converter) | Sesión de 2000 fotos probada; dorsales |
| STUDIO | Revelado no destructivo, máscaras combinables, color selectivo, presets (y de Lightroom), IA, bokeh/velocidad, recorte y nivel, «Versión ilustrada» | Fórmulas «por afinar con LightCraft» (CLAUDE.md, Estado) | — |
| EDITS | Capas paramétricas, retoque de retrato automático, fotomontaje, pintura, máscaras por partes con IA, ajustes tipo Photoshop actual, ampliar ×2 | — | — |
| GRAPHICS | Multipágina estilo Canva, texto enriquecido y efectos, plantillas (47), marca, elementos en línea, fuentes, animación/vídeo, PDF de imprenta, vectorizar | — | Usar los motores de Vector (§A.5) |
| VECTOR | Modelo, formas, pluma, lápiz, texto, Buscatrazos, compuestos, degradados, SVG, convertir en vector | Imán, guías, reglas, capas arrastrables *(sin commit; sus pruebas pasan hoy)* | Simetría en vivo, unidades en mm, ancho variable |
| FLOW | Foundation, composición básica, álbumes con lomo, biblioteca y vínculos, GALLERY/REVIEW, imprenta | Fase 3 (conectores de diagrama *(sin commit)*), plantillas propias | STORY, BRAND con interfaz, presentación a pantalla completa, DELIVERY, IA narrativa |
| FASHION | Fase 1: 7 prendas, tallas, visor 3D, materiales, proyectos con versiones, en el Shell | — | Fases 2–7 (patrón, composer, Product Studio, colecciones, producción, simulación) |

### B.2 Por workspace del catálogo (§4.1 de la hoja de ruta)

«Base» = cuánto de lo que el workspace necesita ya existe en los motores comunes (estimación por capacidades, no
por líneas). «Huecos» = lo que tendría que añadirse **al motor común**, no al workspace.

| Workspace | Diseño | Código | Base | Qué reutiliza | Huecos en motores comunes |
|---|---|---|---|---|---|
| **TATTOO** | ✅ `docs/tattoo_studio_arquitectura.md` | ⬜ | ~55 % | Vector, Graphics, AI Core (perfil `LINE_ART`), flow_assets, production | Registro de workspaces, puerta de derechos, simetría y mm en Vector, warp, visor 3D común |
| **SIGNAGE** | ⬜ | ⬜ | **~70 %** | Flow/Graphics (composición), presets de gran formato y CutContour de `production`, DXF/SVG/EPS, preflight, vectorizar, Vector | Panelado con solape, ojales/bastidor, documento a escala (1:10), maqueta en fachada (warp/perspectiva), orden de producción genérica |
| **ILLUSTRATION** | ⬜ | ⬜ | ~50 % | Vector, pintura de Edits, AI Core | Pincel vectorial, ancho variable, simetría, lienzo infinito |
| **FOOTWEAR** | ⬜ | ⬜ | ~15 % | Visor 3D, materiales, Vector | Modelos 3D de calzado (no son prendas: no salen de un patrón 2D actual), cargador GLB |
| **ACCESSORY** | ⬜ | ⬜ | ~20 % | Visor 3D, Vector, production | Modelos 3D (gorras, bolsos, tazas), calcomanía proyectada |
| **REAL ESTATE** | ⬜ | ⬜ | ~45 % | Events/Studio (revelado, enderezar), Graphics (fichas), Flow (dossier), GALLERY | HDR/fusión de horquillado, corrección de verticales, cielo, plano |
| **PRODUCT** | ⬜ | ⬜ | ~35 % | Edits (quitar fondo, sombras), Graphics (fichas de tienda), visor 3D | Fondo/sombra de catálogo en lote, packaging 3D, mockups |
| **FOOD** | ⬜ | ⬜ | ~45 % | Studio/Edits (color, retoque), Graphics (menús), production (imprenta) | Plantillas de carta, alérgenos, precios en lote (datos → plantilla) |
| **SPORTS** | ⬜ | 🟡 en Events | ~60 % | Ver §B.3 | Dorsales/OCR, equipos y plantillas, equipaciones en Fashion |
| **BRAND** | 🟡 modelo en Flow | 🟡 | ~50 % | Ver §B.4 | Marca única, reglas de marca en preflight, manual de marca en Flow |
| **DTF** | ✅ `docs/dtf_workspace.md` | ⬜ | ~40 % | production (preflight, ICC, perfiles), fx_engine (ampliar), masks/quitar fondo, vectorizar, export_formats (SVG/DXF) | Máscara de blanco, semitono, umbral de alfa/choke, constructor de hojas con colocación automática, producción desacoplada de Flow |
| **ENGRAVING** | ⬜ | ⬜ | ~45 % | Vector, vectorizar (`LINE_ART`), DXF/SVG de `export_formats`, tintas técnicas | Trazados de un solo trazo, perfiles de láser (potencia/velocidad por color), dithering para foto |

### B.3 SPORTS: lo que ya hay en Events

- **Detección de pelota:** YOLOX-tiny, clase 32 de COCO (`smartcrop.py`: `BALL`, umbral flojo 0,15 que `plan`
  filtra).
- **Recorte deportivo:** en «Deporte» el núcleo es la pelota + los jugadores que la disputan, área mínima 16 %,
  no se fuerza a meter entero a quien está pegado (es la jugada), ancla de composición en la pelota y mirada del
  jugador más cercano (`smartcrop._focus`, `_anchor`, `RULES["Deporte"]`).
- **Estilo:** preset «Deporte» (`styles.py`: contraste 0,32, saturación 1,10, enfoque 0,75, ruido 0,9) y detección
  heurística por velocidad, teleobjetivo, verde y pocas caras; tipo de sesión «deporte» (`session_setup.TYPES`) y
  CLIP (`scene_ai`).
- **Alrededor:** Personas con «una carpeta por persona» (sirve por jugador), 4 plantillas de Graphics («Resultado
  del partido», «Jugador del partido», «Próximo partido», equipo), prenda «deportiva» en Fashion.
- **Falta para un workspace:** dorsales (detección + lectura de números), plantilla/equipo (roster) como dato,
  entrega por jugador y por equipo, plantillas que se rellenan con datos del partido, equipaciones con nombre y
  número en Fashion. Conclusión: SPORTS **no necesita motor nuevo** salvo el OCR de dorsales; es un flujo que une
  Events + People + Graphics + Fashion.

### B.4 BRAND: modelo de marca

- Kit de Graphics: `diseños/marca.json` (colores, paletas con nombre, fuente de título y de cuerpo, logos).
- Biblioteca de Flow: `brands` con `new_brand` y `brand_from_graphics` (copia, no enlace).
- Documento de Flow: `doc["brand"]` con copia de colores y fuentes; `apply_brand` aplica por papel del texto.
- Propuesta: **una sola marca en un servicio común** (`brand.py`, sin Qt) con id estable y referencia (no copia)
  desde Graphics, Flow, Vector y Fashion, más «Comprobar marca» en el preflight. El workspace BRAND sería entonces
  la interfaz (manual de marca, plantillas, entrega), no otro modelo de datos.

### B.5 DTF

- Decisión vigente: **workspace aparte (WS-DTF)**, `docs/dtf_workspace.md`. El §8 bis de
  `docs/fashion_arquitectura.md` queda como requisitos de partida (ya lo dice su nota).
- Lo de `production.py` que sirve tal cual: perfiles, preflight sin tocar el diseño, `effective_dpi`,
  `save_icc_raster`, `inspect_raster`, paquete ZIP, tintas técnicas.
- Lo que no sirve sin cambiar: todo lo que recibe un `doc` de Flow. WS-DTF trabaja con imágenes sueltas y hojas
  (`.pfdtfsheet`): necesita la «orden de producción» genérica de §A.4.
- Pendiente comercial: `WS-DTF` no está en `derechos.CATALOGO_V1` ni en la migración (lo dice su propio documento).

### B.6 TATTOO STUDIO y FASHION

- **TATTOO:** fase 1 (documento) hecha; decisiones de David cerradas (derechos primero, opcional con PF-DES e
  incluido en PF-ALL, IA generativa aplazada). Ningún código. Su fase 2 crea `workspaces/registry.py`, que es
  **infraestructura común** y no de Tattoo.
- **FASHION:** fase 1 hecha y en el Shell; pruebas en `tests/test_fashion.py`. No usa `flow_store` (tiene su propio
  versionado en `fashion_doc`) y no está en la biblioteca común. PF-FSH sigue `vendible = false` y así debe seguir
  hasta la fase 6 (producción).

### B.7 Contradicciones con documentos existentes

| Documento | Dice | Realidad |
|---|---|---|
| `docs/modelo_comercial.md` §1 | FASHION «No existe como entorno… No está en el `Shell`» | Está en el Shell (`ENV_FASHION`, `Shell.__init__` crea `FashionView`) |
| `docs/tattoo_studio_arquitectura.md` §1 | `ENVS` = 6 entornos; Fashion «no está en el Shell»; FeatureGrant «No existe… sin implementar» | 7 entornos; `derechos.py`/`entitlements.py` existen (sin commit, sin conectar al Shell) |
| `docs/modelo_comercial.md` §1 | Licencia por producto con «3 licencias reales» (§6 fase 7) frente a «5 licencias: 3 escritorio, 1 lite, 1 pro» (§1) | Coherente si se lee como «3 de PC»; conviene decirlo igual en los dos sitios |
| `docs/modelo_comercial.md` §6 | Tabla de fases en orden 1, 2, 3, 3 bis, 4, —, 6, 7, 5, 8 | Pagos (5) va después de 7: el número no indica el orden. Renumerar evitaría errores |
| `docs/fashion_arquitectura.md` §8 fase 6 | DTF dentro de Fashion | Movido a WS-DTF (lo dice el §8 bis, pero la tabla de fases no) |
| `docs/fashion_arquitectura.md` §9 | «decidir si FASHION entra en el producto escritorio o va aparte» | Decidido: PF-FSH en el catálogo (`modelo_comercial.md`) |
| `CLAUDE.md`, Comandos | «397 pruebas» | 424 (§A.7) |
| `CLAUDE.md`, `ai_core` | «Falta la fase 3 (Graphics, Edits, Studio, Events, Flow y Fashion…)» | Graphics, Edits, Studio y Events ya tienen su acción *(sin commit)*; faltan Flow y Fashion |
| Hoja de ruta 2027–2030 | Habla de «7 entornos» y núcleo compartido como si existiera | El núcleo existe repartido dentro de entornos (Asset Management en Flow, tipografía en Graphics, 3D en Fashion). Hay que **extraerlo**, no crearlo |

---

## C. Propuesta de prioridades

### C.1 Criterios (§7 de la hoja de ruta, aplicados)

Orden de desempate: (1) reutilización: crecer en capacidades, no en duplicidades; (2) desbloquea a otros
(número de workspaces que dependen); (3) riesgo técnico bajo y probable con imágenes sintéticas; (4) valor para el
uso real de David (fotógrafo de eventos y deporte); (5) vendible sin prometer lo que no existe.

### C.2 Orden propuesto

Indicación de David (15/12/2026): **primero la capa de workspaces a nivel de código y después los workspaces
uno a uno.** El plan sigue esa regla:

| Hito | Qué | Por qué ahora |
|---|---|---|
| **H0 ✓** | Esta auditoría | — |
| **H3 — Cierre** | Commit en `main` del trabajo pendiente de cada sesión (cada una lo suyo); arreglar el paquete de `build.yml` (**hecho**, §A.6.1); dejar las pruebas en verde | Sin esto, la próxima versión no se publica y los workspaces se construyen sobre arena |
| **H4 — Núcleo de workspaces** | `workspaces/registry.py` (diseño de Tattoo §2, generalizado), entrada «Espacios» en el Shell y Ctrl+K, **conectar `entitlements` al Shell** (fase 6 de `modelo_comercial.md`), un workspace vacío de prueba solo en las pruebas | Es lo que pide David y lo que necesitan los 12 |
| **H5 — Extraer servicios del núcleo** | Por orden de necesidad: (a) orden de producción genérica sobre `production.py` (DTF, Signage, Tattoo, Fashion fase 6); (b) `warp` común (Signage, Tattoo, DTF, mockups); (c) marca única (BRAND, Signage, Flow); (d) `flow_store` como almacén común (Fashion y Vector lo adoptan); (e) visor 3D común desde `fashion_gl` (Tattoo 3D, Footwear, Accessory). Cada extracción con las pruebas del entorno de origen en verde | Cada pieza se hace **una vez**, cuando la pide el primer workspace, no antes |
| **H6 — Piloto** | **SIGNAGE STUDIO** (ver C.3) | Valida el patrón con la mayor reutilización |
| **H7…** | Uno a uno: **TATTOO** (ya diseñado y con decisiones cerradas) → **DTF** (diseñado; reutiliza la orden de producción y el warp) → **SPORTS** (casi todo en Events; vale para David) → **BRAND** → ENGRAVING → FOOD → REAL ESTATE → PRODUCT → ILLUSTRATION → ACCESSORY → FOOTWEAR | De más reutilización a menos; los que piden 3D nuevo, al final |

Cada workspace sigue el mismo ciclo: documento de especificación (Workspace Specifications) → fila en el catálogo
con `vendible = false` → código solo sobre los motores comunes → pruebas de acceso (con y sin derecho) → vendible.

### C.3 Piloto: se confirma SIGNAGE STUDIO

A favor:
- **Mayor base existente (~70 %)**: los presets de gran formato, la tinta CutContour, los PDF técnicos, el DXF, el
  preflight y la composición multipágina ya están hechos y probados.
- **Fuerza las extracciones correctas** sin crear un motor nuevo: orden de producción genérica, `warp` para la
  maqueta en fachada y marca única. Las tres sirven después a TATTOO, DTF y BRAND.
- **Sin 3D, sin IA nueva, sin modelos que descargar**: el riesgo está en la arquitectura, que es lo que un piloto debe
  probar.
- Encaja con un producto existente (PF-DES / PF-CRV) sin tocar los motores de foto.

Alternativas consideradas:
- **TATTOO**: es el más avanzado en diseño, pero necesita más motor nuevo (simetría, mm, warp, 3D) y ya hay una
  sesión con él. Hacerlo piloto mezclaría «probar el patrón» con «construir motores». Va segundo y aprovecha lo que
  deje SIGNAGE. **Coordinación:** su fase 2 (`workspaces/registry.py`) pasa a ser H4, común; Tattoo solo registra
  su workspace.
- **SPORTS**: el de más valor inmediato para David, pero casi todo vive dentro de Events y su hueco principal
  (OCR de dorsales) es IA nueva: no prueba bien el patrón de workspace sobre motores compartidos. Buen tercero o
  cuarto.
- **DTF**: diseñado y con demanda clara, pero depende de la orden de producción genérica y de máscara de blanco y
  semitono, que son motor nuevo.

### C.4 Lo que este documento no decide

- Precios y fechas de venta (los pone David en `planes`).
- Si SPORTS sube por delante de DTF por el uso propio de David.
- Cuándo desplegar la migración 003 y la función (`modelo_comercial.md` fase 7).

## Storage, Collaboration y Content Protection (auditoría del 15/12/2026)

Auditoría completa y arquitectura propuesta en `docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md`; decisiones en
`docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`. Resumen: Drive PARTIAL (`drive.py`, alcance completo, token en claro, sin
probar con cuenta real), GALLERY/REVIEW PARTIAL (`flow_share`, solo Flow), Events sube a Drive por su cuenta con enlace
público sin caducidad, id de recurso por ruta (NEEDS REFACTOR), sin usuarios ni backend de datos, marca de agua /
previsualización protegida / control de descargas / revocación por invitado MISSING. Nada implementado: pendiente de
aprobación (D-03 PhootFlow Cloud).
