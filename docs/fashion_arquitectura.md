# FASHION — diagnóstico y arquitectura (fase 0)

Primer entregable de la especificación de FASHION: estudio de diseño de prendas dentro de PhootFlow. Aquí no hay
código todavía. La fase 1 empieza cuando esto quede validado.

---

## 1. Diagnóstico de PhootFlow

La especificación da por supuesto que hay frontend web, React, rutas, navegador y usuarios. **En PhootFlow no hay
nada de eso.** Esto es lo que hay de verdad:

| Pregunta de la auditoría | Realidad en el repositorio |
|---|---|
| Tecnologías | Programa de escritorio para Windows: Python 3 + **PySide6 6.12 (solo `PySide6-Essentials`)**, numpy, OpenCV, Pillow y onnxruntime. Sin servidor propio, sin web y sin JavaScript. |
| Navegación | `Shell` (app.py) es un `QStackedWidget` con un botón por entorno (Events, Studio, Edits, Graphics y Vector, que está en curso), más Ctrl+Tab y la paleta Ctrl+K. Un entorno nuevo es un widget y una entrada en `ENVS`. |
| Usuarios y autenticación | No hay cuentas. Hay una sola persona por equipo y **licencias por producto** (`license.py`, Supabase, producto `escritorio`). «Integrarse con usuarios» aquí quiere decir respetar la licencia, y nada más. |
| Proyectos y documentos | Son JSON en `%APPDATA%\PhootFlow\…`. FLOW (`flow_store`) ya resuelve la escritura atómica, el autoguardado aparte, la recuperación, las versiones con límite y la duplicación. Vector usa `.pfvector` con guardado automático. |
| Historial | Hay dos modelos. `flow_history.History` guarda instantáneas JSON, funde los arrastres por `key` y no depende del formato del documento. `vector_history` trabaja con transacciones de operaciones. |
| Recursos y trazabilidad | `flow_assets`: una biblioteca común con escáneres de Events, Studio, Edits, Graphics y Vector. `place()` guarda en el documento una ficha con `mtime` y tamaño, y `check_links()`, `update_link()`, `relink()` y `embed()` detectan si el original cambió o desapareció **sin pisar nada**. Es justo lo que pide el punto 5 («si cambia el logo en VECTOR…»). |
| Capas y composición 2D | Graphics: elementos JSON (texto, forma, imagen, vector, trazado, QR…) que dibuja un único pintor QPainter (`G.paint_element`, con caché de imágenes y RAW). FLOW lo reutiliza y añade `asset` (`flow_render.paint_element`, que pasa a PNG los vectores de VECTOR y los diseños de Graphics). Edits tiene capas raster y paramétricas, y Vector un árbol de nodos. |
| Render 3D | **No existe.** Tampoco hay ningún modelo 3D en `assets/`. |
| Exportación | `export_formats` (JPG, PNG, WebP, AVIF, TIFF de 8/16 bits o CMYK, SVG/PDF/EPS/DXF escritos a mano) y **`production.py`**: perfiles de fabricante, preflight («nunca cambia el diseño»), PDF de imprenta con cajas, capas técnicas (corte…), raster con ICC real, `effective_dpi`, paquete ZIP con informe y la honestidad de no etiquetar como PDF/X lo que no se ha validado. |
| Componentes de interfaz | `theme.py` (negro azulado `#05070F`, degradado magenta→violeta), `ui.py` (chips, `SideSheet`, `CommandPalette`, `FlowLayout`), `icons.py` (SVG propios) y `progress_panel.py`. |
| Restricciones del equipo | **Smart App Control** bloquea DLL nuevas sin firmar: rawpy 0.28 ya cayó. Cada dependencia nueva con binarios es un riesgo real. |

**Aviso de estado:** `flow_*.py`, `production.py` y `vector*.py` **no tienen commit** (otras sesiones siguen
trabajando en ellos) y no hay `flow.py` (la interfaz de FLOW). FASHION se apoya en ellos, así que tienen que quedar
en `main` antes de la fase 3 (composición) y de la fase 6 (producción). La fase 1 solo necesita
`flow_history` y el patrón de `flow_store`.

### Lo que enseña BlankBuilder (referencia conceptual)

- El flujo es modelo → arte (imagen, texto, SVG) → colocar, escalar, girar y recortar → tejido → escena → exportar.
- El arte va **sobre las piezas reales del patrón y a tamaño real** (mm, cm o pulgadas en vivo), con vista dividida
  patrón/3D.
- Ideas que merece la pena tener: «Wrap over seams» (un estampado que sigue en la pieza vecina), «Inside»
  (etiqueta interior), imán a los ejes centrales, «mi camiseta mide otra cosa» (escalar la exportación a una
  anchura medida), semitono para DTF y paneles de sublimación con sangrado de 5, 10 o 15 mm.
- Salidas: PNG de 300 ppp por pieza, SVG/PDF si el original era vector, ficha técnica PDF con tamaño y posición,
  render de catálogo (2000×2500) y vídeo giratorio.
- El visor descansa cuando no se toca y baja la calidad en equipos lentos.
- No tiene colecciones ni variantes. Aquí FASHION puede ir más allá.

---

## 2. Propuesta de integración

- **FASHION es un sexto entorno del `Shell`** (`ENV_FASHION`, botón, Ctrl+Tab y entradas en Ctrl+K), igual que
  Vector, y usa el tema y los componentes de `ui.py`.
- **Escritorio nativo, sin navegador.** Three.js y React Three Fiber no tienen sitio: meterlos obligaría a añadir
  QtWebEngine (PySide6-Addons, unos 300 MB más) y un puente JS↔Python para cada textura. El visor se hace con
  **OpenGL 3.3 a través de las clases `QOpenGL*` que ya trae PySide6-Essentials**. Lo he comprobado en este
  equipo: contexto 3.3 Core en la Radeon RX 6800 y FBO fuera de pantalla válido. **No hace falta ninguna
  dependencia nueva.**
- Reutiliza sin duplicar:
  - El pintor de Graphics y FLOW para componer: los elementos de FASHION *son* elementos de Graphics con
    claves de más.
  - `flow_assets` para la biblioteca y la trazabilidad con los otros módulos.
  - `flow_history.History` para deshacer y rehacer.
  - El esquema de `flow_store` para guardar, autoguardar, recuperar y versionar.
  - `production.py` y `export_formats` para los archivos técnicos.
  - Botones «Editar en Vector», «Editar en Graphics» y «Abrir en Studio» sobre un recurso. FASHION no tiene su
    propio editor vectorial.
- Los motores no usan Qt, salvo el visor y el render, como en el resto del proyecto (`*_engine` y `vector_model`).
  Así se pueden probar con `unittest` sin ventana.

---

## 3. Arquitectura: ocho motores

```
fashion_garments.py   Garment Engine      catálogo, definición de prendas, tallas (sin Qt)
fashion_pattern.py    Pattern Engine      piezas 2D en mm, márgenes, zonas, escalado de tallas (sin Qt)
fashion_mesh.py       (Garment → 3D)      malla generada DESDE el patrón; costuras; validación (sin Qt, numpy)
fashion_gl.py         3D Rendering Eng.   QOpenGLWidget: cámara, luces, sombras, selección por ID (Qt)
fashion_compose.py    Design Composer     capas por pieza/zona, textura por pieza bajo demanda (QPainter)
fashion_materials.py  Material Engine     materiales: parte visual ≠ ficha técnica (sin Qt)
fashion_studio.py     Product Rendering   renders fuera de pantalla (FBO), presets, giratorio (Qt)
fashion_production.py Production Export   archivos por zona, ficha técnica, técnicas, ZIP (usa production.py)
fashion_doc.py        Project Document    modelo, normalize, operaciones (= vector_ops), guardar (sin Qt)
fashion.py / fashion_ui.py                ventana FashionView: paneles, patrón 2D, vista dividida
```

Reglas de interfaz entre motores:

- **El documento es la única fuente de verdad.** La interfaz nunca lo toca directamente. Llama a
  `fashion_doc.ops.*` (mover elemento, cambiar material…), y cada operación hace `History.commit` y devuelve
  qué piezas quedaron «sucias».
- `fashion_compose.piece_texture(doc, garment, piece_id, ppmm)` → QImage de la pieza a la resolución pedida, con
  caché por (pieza, huella del contenido, resolución). Es el **único** sitio donde se rasteriza, y nunca se guarda
  en el documento.
- `fashion_mesh.build(garment_def, size)` → `Mesh` (posiciones, normales, `piece_id`, `uv_mm` por vértice e
  índices) y lo mismo con un maniquí aparte. `fashion_gl` solo pinta mallas y texturas: no sabe qué es una
  camiseta.

---

## 4. Modelo de datos inicial

### Definición de prenda (catálogo; JSON en `assets/fashion/prendas/` y las propias en `%APPDATA%\PhootFlow\fashion\prendas`)

```json
{"id": "tee-classic", "name": "Camiseta clásica", "category": "camisetas", "version": 1,
 "sizes": {"base": "M", "list": ["XS","S","M","L","XL","XXL"],
           "measures_mm": {"M": {"chest": 1040, "length": 720, "shoulder": 460, "sleeve": 200, "neck": 190}},
           "grade": {"chest": 50, "length": 20, "shoulder": 15, "sleeve": 10}},
 "pieces": [
   {"id": "front", "name": "Delantero", "draft": "bodice_front", "params": {"neck_drop": 95},
    "seam_allowance_mm": 10, "grain": [0, 1], "mirror": false, "body": {"surface": "torso", "side": "front"}},
   {"id": "back", "name": "Espalda", "draft": "bodice_back", "...": "..."},
   {"id": "sleeve_l", "name": "Manga izquierda", "draft": "sleeve_set_in", "body": {"surface": "arm", "side": "left"}},
   {"id": "sleeve_r", "...": "..."},
   {"id": "neckband", "name": "Cuello (rib)", "draft": "band", "body": {"surface": "neck"}},
   {"id": "label_in", "name": "Etiqueta interior", "draft": "rect", "params": {"w": 60, "h": 40},
    "body": {"surface": "attached", "to": "back", "at": "neck_center", "inside": true}}],
 "seams": [["front:side_r", "back:side_l"], ["front:shoulder_l", "back:shoulder_r"],
           ["sleeve_l:cap", "front:armhole_l+back:armhole_r"], "..."],
 "zones": [
   {"id": "chest_left", "name": "Pecho izquierdo", "piece": "front", "rect_mm": [-140, 90, 100, 100],
    "anchor": "hps", "safe_mm": 5, "dpi": 300, "techniques": ["dtf","dtg","screen","vinyl","embroidery"]},
   {"id": "back_full", "name": "Espalda completa", "piece": "back", "rect_mm": [-180, 80, 360, 450], "...": "..."}],
 "nonprint": [{"piece": "front", "kind": "seam_band", "mm": 15}, {"piece": "neckband", "kind": "rib"}],
 "materials": ["cotton", "organic_cotton", "blend_cvc", "polyester"],
 "colors": ["#FFFFFF", "#111111", "..."],
 "tech": {"construction": "manga montada, cuello rib 1x1", "stitch": "...", "notes": "..."}}
```

- **Las piezas se generan con fórmulas de patronaje paramétricas** (`draft`: bloque de cuerpo, manga montada,
  manga ranglan, capucha de dos o tres piezas, cuello polo, puño y bajo rib, bolsillo canguro), a partir de las
  medidas de la talla. Así hay **7 prendas con patrones distintos** y no una camiseta genérica repetida, y una
  prenda nueva suele ser solo un JSON nuevo. Si hace falta un corte que las fórmulas no cubren, se añade un `draft`
  nuevo sin tocar el motor.
- Coordenadas de pieza en **mm, con el origen en el centro del cuello** (HPS/CF). Las zonas se anclan ahí, como
  hacen las fichas de estampación reales («8 cm bajo el cuello»).

### Proyecto (`%APPDATA%\PhootFlow\fashion\proyectos\<id>.pffashion`)

```json
{"format": "phootflow-fashion", "version": 1, "id": "...", "name": "Colección Verano 27",
 "season": "SS27", "assets": {"<aid>": {"kind","module","path","mtime","size","embedded"}},
 "designs": {"dsg_1": {"name": "Logo pecho", "elements": [ /* elementos de Graphics */ ]}},
 "garments": [
   {"id": "g1", "name": "Tee blanca logo", "garment": "tee-classic", "garment_version": 1, "size": "M",
    "variant_of": null, "tags": ["camisetas"],
    "material": {"id": "cotton", "color": "#F5F5F0", "overrides": {"roughness": 0.85}},
    "piece_materials": {"neckband": {"id": "rib_cotton", "color": "#111111"}},
    "layers": [
      {"id": "l1", "piece": "front", "zone": "chest_left", "design": "dsg_1",
       "x_mm": -90, "y_mm": 140, "w_mm": 90, "rot": 0, "opacity": 1, "blend": "normal",
       "mask": null, "clip_to_zone": true, "repeat": null, "technique": "dtf", "visible": true, "locked": false},
      {"id": "l2", "piece": "back", "zone": "back_full", "elements": [ /* elementos propios */ ], "...": "..."}],
    "render": {"preset": "ecommerce", "views": ["front","back"], "bg": "#EDEDED"},
    "production": {"profile": "generico", "techniques": {"l1": "dtf"}}}],
 "collections": [{"id": "c1", "name": "Camisetas", "garments": ["g1"]}]}
```

- **Diseño reutilizable** (`designs`): una capa puede *referenciar* un diseño. Si cambia el diseño, cambia en todas
  las prendas que lo usan («mismo diseño en distintos modelos»). Una capa con `elements` propios es local.
- Los recursos de otros módulos entran con `flow_assets.place()`. Al abrir, `check_links()` avisa de «el logo
  cambió en VECTOR, ¿actualizar?». **No se actualiza nada solo.** Si una capa se modificó a mano después de
  importar el recurso, el aviso lo dice y ofrece «Actualizar en esta capa» o «Mantener».
- Una variante es una prenda más con `variant_of`, que hereda capas por referencia a los mismos `designs`.
- La parte visual (`material.overrides`) y la técnica (`production`) van en claves separadas.

---

## 5. Sincronización 2D ↔ 3D (lo central)

**La malla 3D se fabrica a partir del patrón 2D.** No son dos modelos independientes que haya que casar.

1. `fashion_pattern` da cada pieza como polígono en mm (con curvas).
2. `fashion_mesh` triangula el interior de cada pieza (rejilla adaptada al borde, unos 5–10 mm) y guarda en cada
   vértice **su `piece_id` y su `(x_mm, y_mm)` en la pieza**. Esa es la UV: la UV *es* el patrón.
3. Cada pieza se coloca sobre un cuerpo proxy paramétrico (torso superelíptico con pecho, cintura y cadera;
   brazos como conos con el ángulo del hombro; cabeza para la capucha) con una función que conserva la longitud a
   lo largo de la superficie (una cuadrícula de la pieza envuelve el torso sin estirarse a lo ancho).
4. Las costuras se cosen: los bordes emparejados en `seams` tienen la misma longitud por construcción del patrón,
   y la malla funde sus vértices. **Una prueba valida que cada costura cae en la misma posición 3D (±1 mm) y que
   la distorsión de área de cada pieza queda por debajo de un límite.** Así se verifica la correspondencia en vez
   de solo afirmarla.
5. Textura: una por pieza (`piece_texture`), con mm → px a la resolución que toque (vista previa unos 2 px/mm;
   producción 300 ppp ≈ 11,8 px/mm). El shader muestrea la textura de la pieza con `uv_mm` / tamaño de la pieza.

Flujo de edición:

```
Patrón 2D ──ops.move_layer(...)──┐                       ┌──> textura de la pieza (solo las sucias, 250 ms)
                                 ├─> documento + History ─┤
Visor 3D ──clic: búfer de ID ────┘  (piece, x_mm, y_mm)  └──> patrón 2D se repinta
```

- **Elegir y arrastrar en 3D:** un segundo pase pinta en un FBO `piece_id` + `uv_mm` por píxel. Un clic da
  (pieza, x, y) en mm, y arrastrar llama a la misma operación que el patrón 2D. Por eso se edita igual desde las
  dos vistas.
- Mientras se arrastra, la textura baja a la mitad de resolución (como el borrador de Studio y Edits). Al soltar
  vuelve a la completa.
- «Wrap over seams» (fase 3+): una capa con `span: ["front","sleeve_l"]` se dibuja en el espacio desplegado de las
  dos piezas unidas por la costura (traslación y giro del borde) y se reparte entre sus texturas.
- Fase 7 (simulación): mover los vértices con física **no cambia las `uv_mm`**. La correspondencia se mantiene.

---

## 6. Evaluación de tecnologías

| Opción | Veredicto |
|---|---|
| Three.js / React Three Fiber | ✗ Necesitan navegador: QtWebEngine (Addons, unos 300 MB), puente JS y dos lenguajes de render. El resto de PhootFlow no podría reutilizar nada. |
| Qt Quick 3D | ~ Es bueno, pero está en PySide6-Addons y obliga a QML. Las texturas por pieza generadas en Python son más difíciles de manejar. |
| Qt 3D | ✗ Sin futuro en Qt 6. |
| moderngl / PyOpenGL | ✗ Binarios nuevos: riesgo con Smart App Control y con el instalador `source`. |
| **QOpenGLWidget + QOpenGLShaderProgram / Buffer / VAO / FBO (Essentials)** | ✓ **Elegida.** Sin dependencias, GLSL 330 y FBO para renders grandes. Probada en este equipo. |
| WebGPU / Vulkan | ✗ No hay acceso desde PySide6-Essentials. Innecesario. |
| glTF / GLB | ✓ Lector y escritor propios en numpy (GLB es JSON + binario). **Exportar** la prenda a GLB (e-commerce y AR) e **importar** mallas externas solo si traen UV que coinciden con un patrón (fase 2+). |
| Composición 2D | ✓ QPainter y el pintor de Graphics y FLOW (ya probado con fotos, RAW, vectores y textos). |
| Materiales | ✓ Shader propio: difuso + brillo de tela (sheen, como en las telas de glTF), mapa de normales de tejido **generado** (punto jersey, piqué, felpa, malla…) y oclusión. Sombras con *shadow map* sencillo. |
| Vídeo giratorio | ✓ OpenCV mp4v, como `export_video` de Graphics. |

---

## 7. Recursos y modelos 3D necesarios

- **Modelos 3D: ninguno que comprar ni descargar.** Las mallas se generan desde los patrones (punto 5).
  BlankBuilder trae prendas «caídas» modeladas a mano. Aquí la primera versión se verá **más rígida**, como una
  prenda sobre un maniquí liso. La caída y las arrugas llegan en la fase 7.
- **Patrones:** fórmulas de patronaje para 7 bloques (camiseta, oversize con hombro caído, manga larga, sudadera
  con puños y bajo rib, sudadera con capucha y bolsillo canguro, polo con cuello y tapeta, camiseta deportiva
  ranglan). **Hace falta la tabla de medidas real** de los «blanks» que vayas a usar (por ejemplo Stanley/Stella,
  B&C o Gildan publican la suya). Sin ella pongo una tabla estándar y la ficha técnica lo dirá: «medidas
  genéricas, verificar con el proveedor».
- **Maniquí:** un cuerpo proxy paramétrico (el mismo que sirve para colocar las piezas). «Modelo humano»: no en
  las primeras fases. Necesitaría un cuerpo 3D con licencia (MakeHuman exporta CC0) y una pose. Hasta entonces el
  botón no aparece, para no enseñar algo que no funciona.
- **Texturas de tejido:** generadas por código (sin licencias de terceros).
- **Tipos de letra, logos y fotos:** los de PhootFlow (biblioteca de FLOW, Graphics, Vector, Studio y Edits).

---

## 8. Plan por fases

> **Revisado en diciembre de 2026** tras estudiar las referencias de David: el orden de las fases 2–7 que manda es
> el de `docs/fashion_referencias.md` §5 (diseñar sobre las piezas → caída real → herramientas de equipación y
> escena → semitono y DTF → móvil).

| Fase | Entrega (todo funcionando, con pruebas) |
|---|---|
| **0** | Este documento. |
| **1 — Base** | Entorno FASHION en el Shell. Catálogo con las **7 prendas** generadas de sus patrones y tallas XS–XXL. Visor 3D: girar, zoom, desplazar, vistas frontal, trasera y laterales, perspectiva, luces, sombra y vista completa. Color por prenda y por pieza (cuello y puños aparte). Materiales con parámetros visuales y ficha técnica aparte. Proyectos con autoguardado, versiones, recuperación, duplicar, deshacer y rehacer. Pruebas: generación de patrones, costuras cerradas (±1 mm), distorsión, modelo y `normalize`, guardar y recuperar, selftest. |
| **2 — Patrón** | Editor 2D de piezas (medidas, márgenes de costura, zonas seguras, zonas no imprimibles). Vista dividida. Seleccionar una pieza o zona en 3D o en 2D y que se resalte en la otra vista. 12 zonas con medidas, ppp y técnicas. |
| **3 — Composer** | Importar desde la biblioteca, archivos y arrastrar. Capas por zona o pieza: mover, escalar, girar, duplicar, alinear con imán, agrupar, ordenar, opacidad, fusión, máscara, recorte, repetición de patrón. Diseños reutilizables. Manipulación directa en 3D. Avisos de recurso cambiado. «Editar en Vector/Graphics». |
| **4 — Product Studio** | Renders fuera de pantalla hasta 4K, presets (catálogo, e-commerce, editorial, streetwear, lookbook, redes), fondos, luces, prenda suspendida o en maniquí, detalle, vídeo giratorio. Exportar GLB. **Hecho:** 4K y fotos de producto (`fashion_shots.py`), GLB y vídeo girando (`fashion_export3d.py`). |
| **5 — Colecciones** | Colecciones, variantes de color, material y diseño, un diseño en varios modelos, comparación lado a lado, temporada y categoría. **Motor hecho** (`fashion_collection.py`: colecciones con temporada y categoría, prendas y combinaciones, comparación con lo que cambia, miniaturas y hoja PNG). **Vista hecha** (maqueta «A, tabla»): `fashion_collection_ui.py` (`CollectionsPage`, acción `fashion.window.collections`; el sitio en la distribución, `fashion_layout.show_collections`, lo pone diseño). Un diseño en varios modelos: `fashion_transfer.py` (recolocado respecto al escote y la copa de la manga; volver a aplicarlo pone al día las copias). |
| **6 — Producción** | Por zona: PNG transparente a tamaño real, TIFF con ICC, SVG/PDF si es vector, «mi prenda mide…». Ficha técnica PDF (posición desde HPS/CF, tamaño real, ppp efectivos, técnica, material). Reglas por técnica: DTF, DTG, serigrafía (número de tintas), vinilo (solo vector y colores planos), sublimación (poliéster y fondos claros, paneles con sangrado), bordado (**SVG de referencia, no un DST/PES**). Preflight de `production.py` y ZIP. Nunca dice «listo para fabricar»: dice «cumple el perfil X; confirmar con el fabricante». |
| **7 — Simulación** | Caída por dinámica basada en posiciones (numpy, en un hilo) sobre la malla del patrón: gravedad, colisión con el cuerpo, arrugas y ajuste por talla. |

---

## 8 bis. Add-on: motor de producción DTF (dentro de la fase 6)

> **Movido**: DTF es un workspace adicional (WS-DTF), no parte de FASHION. Diseño vigente en `docs/dtf_workspace.md`;
> lo que sigue queda como requisitos de partida.

Se desarrolla en `fashion_dtf.py` (sin Qt) y `fashion_dtf_ui.py` (pestaña PRODUCTION › DTF), sobre `production.py`.

- **Extracción.** Nunca desde el visor 3D. Cada zona se compone otra vez desde sus capas 2D (`fashion_compose`)
  a su tamaño físico (mm o cm) y a la resolución del perfil (300 ppp de partida), con transparencia real.
  - PNG o TIFF de 8/16 bits con ICC (LittleCMS de Pillow, `production.save_icc_raster`).
  - SVG o PDF si todas las capas son vectoriales y el perfil los admite.
  - Orientación normal o en espejo (el espejo lo decide el perfil del RIP, porque cada uno trabaja de una forma).
- **Tinta blanca.** Máscara desde el alfa compuesto.
  - Umbral de alfa, densidad del 0 al 100 % y choke o expansión en mm, pasados a px con morfología de OpenCV.
  - Conservación de detalles: los trazos de menos de X mm no se estrechan.
  - Semitono opcional para las transparencias.
  - Vista previa sobre film y sobre el color de la prenda.
  - **El formato lo pone el perfil del RIP**: «el RIP genera el blanco» (PNG con alfa, el caso habitual),
    «blanco en archivo aparte» (PNG/TIFF en escala de grises) o «canal plano con nombre» en TIFF. Este último
    puede necesitar escribir el TIFF a mano, porque Pillow no guarda canales planos con nombre: hay que
    comprobarlo antes de prometerlo.
- **Constructor de hojas.** Documento `.pfdtfsheet`.
  - Ancho del rollo y largo de la hoja, diseños de varios proyectos (con su vínculo a proyecto, prenda y zona) o
    PNG/SVG sueltos, siempre a tamaño real.
  - Arrastrar, girar (0/90/libre), duplicar con copias, separación mínima.
  - Colocación automática con *MaxRects* o *skyline*, probando giros.
  - Superficie usada y aprovechamiento en %, detección de solapes y de diseños fuera de la hoja, y una etiqueta
    con el identificador de cada estampado (opcional, fuera del área de impresión).
- **Perfiles de producción** (impresora, RIP o proveedor, en `%APPDATA%\PhootFlow\fashion\perfiles_dtf`):
  ancho y largo máximos, resolución, formatos, ICC, modo de blanco y su canal, espejo, márgenes, separación y
  requisitos en texto libre. El perfil «Genérico» no se presenta como la especificación de nadie: el preflight
  pide configurar la del proveedor.
- **Preflight** (error, aviso o recomendación, **sin tocar el diseño**):
  - Resolución efectiva por imagen y dimensiones reales.
  - Si hay transparencia, semitransparencias pequeñas y bordes duros.
  - Elementos fuera de los límites, solapes en la hoja y trazos más finos que el mínimo del perfil.
  - ICC, configuración del blanco y formatos que admite el perfil.
- **Resultados.** Archivo de impresión, vista previa, ficha técnica PDF (medidas, posición en la prenda, perfil,
  identificadores) y ZIP de producción con un informe, todo con el vínculo al proyecto y a la prenda de origen.

Orden dentro de la fase 6:

1. **6a**: perfiles, extracción por zona, blanco, preflight y paquete.
2. **6b**: constructor de hojas. Como también admite PNG o SVG sueltos, se podría adelantar y usar antes de
   tener el compositor si te hace falta para trabajar ya.

## 9. Riesgos y dependencias

- **Dependencias del propio repo:** FLOW (`flow_*`), `production.py` y Vector siguen sin commit y en manos de
  otras sesiones. FASHION no los cambia: los importa. Hay que cerrarlos en `main` antes de las fases 3 y 6.
- **Calidad visual frente a BlankBuilder:** sin simulación, la prenda se verá «planchada sobre un maniquí». Es
  honesto, pero menos vistoso hasta la fase 7. Se puede suavizar con oclusión y un normal map de arrugas
  estático por prenda.
- **Patronaje:** las fórmulas dan piezas coherentes, pero cada marca de «blanks» corta distinto. Las medidas del
  proveedor real son las que hacen que la ficha técnica sirva.
- **GPU en otros equipos:** sin OpenGL 3.3 (drivers antiguos o escritorio remoto), el entorno se abre en modo
  «solo patrón 2D» con un aviso, en vez de fallar. Hay que gestionar bien la memoria de vídeo: texturas por pieza
  limitadas a 4096 px en pantalla, liberadas al cerrar el proyecto y reutilizadas entre variantes iguales.
- **Hilos:** como con los detectores de OpenCV, todo lo de OpenGL se crea y se destruye en el hilo principal. Las
  texturas se componen en un hilo y se suben en el principal.
- **Tamaño de app.py:** FASHION solo añade su entrada al `Shell`. Todo lo demás va en `fashion*.py`.
- **Licencia:** decidir si FASHION entra en el producto `escritorio` o va aparte (el servidor ya separa productos).
- **Bordado y PDF/X:** fuera de alcance validarlos. Se generan referencias y se dice claramente.
