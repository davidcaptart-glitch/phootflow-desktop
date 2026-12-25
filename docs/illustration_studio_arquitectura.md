# ILLUSTRATION STUDIO — auditoría y propuesta técnica (fase 0)

Specialized Workspace de ilustración digital y concept art sobre GRAPHICS y VECTOR, con un **Drawing & Illustration
Engine** compartido. Este documento es el entregable de la fase 0: no se ha tocado código. Leyenda en las tablas:
**✔ existe** · **◐ parcial** · **✚ propuesto**.

---

## 1. Auditoría: qué hay de verdad

### 1.1 VECTOR — el mejor punto de partida para el *trazo*

| Capacidad | Estado | Dónde |
|---|---|---|
| Pincel vectorial con presión, velocidad, afilado de extremos, plumilla de caligrafía, 7 presets | ✔ | `vector_brush.py` (nodo `brush`: línea central `[[x, y, p]]` + `size` + ajustes) |
| Estabilizador (media móvil que termina en el último punto) y simplificar al soltar | ✔ | `VB.Stabilizer`, `VB.simplify` |
| Entrada de tableta **bien hecha**: `tabletEvent` aceptado (sin ratón sintético), presión real | ✔ | `vector_canvas.py:2036` |
| Inclinación, rotación del lápiz, presión tangencial, punta borrador del lápiz | ✘ | no se leen (`xTilt`, `rotation`, `pointerType`) |
| Curva de presión por dispositivo | ◐ | solo `gamma` por pincel |
| Retoque de línea: borrador por zona / línea / hasta el cruce, corregir grosor, simplificar | ✔ | `vector_retouch.py` — ya es «limpieza de entintado» |
| Relleno de cubo sobre line art con cierre de huecos | ✔ | `vector_fill.py` (raster OpenCV → curvas) |
| Simetría en vivo (ejes, radial, caleidoscopio) también mientras se dibuja | ✔ | `vector_symmetry.py`, `VectorCanvas.symmetry_screen` |
| Reglas, guías, cuadrícula, imán | ✔ | `vector_snap.py`, `doc["guides"]`, `doc["grid"]` |
| Rotar la **vista** del lienzo | ✘ | solo se giran objetos |
| Perspectiva (1/2/3 puntos) | ✘ | — |
| Historial por transacciones (set/ins/del), un arrastre = un paso, 300 pasos | ✔ | `vector_history.py` |
| Capas = grupos hijos de la raíz, arrastrables; opacidad | ✔ | `vector_model`, `LayerTree` |
| Modos de fusión por capa, máscaras de capa, píxeles | ✘ | es un modelo vectorial puro |
| Pintor único (QPainter) para lienzo y PNG | ✔ | `vector_render.py` |

**Conclusión:** VECTOR ya tiene un *entintado* digno (cómic/tattoo), pero no puede pintar: no hay píxeles, ni mezcla
de color, ni texturas, ni modos de fusión. Sirve como capa de **tinta vectorial** y de contornos precisos; no como
motor de pintura.

### 1.2 EDITS — el único sistema de capas de píxeles

| Capacidad | Estado | Dónde |
|---|---|---|
| Capas con opacidad, 15 modos de fusión, máscara de capa, máscara de recorte (`clip`), grupos (`parent`), efectos de capa (`fx`) | ✔ | `edits_engine.py` + `edits_adjust.BLEND_MODES` / `blend` |
| Capa `paint`: trazos `{c, r, h, o, erase, b, pts: [[x, y, p]]}` en 0..1 | ✔ | `edits_engine.py:23`, `paint_rgba` |
| Pinceles de medios naturales: redondo, acuarela, óleo, carboncillo, aerógrafo, rotulador | ◐ | `BRUSHES` + `_brush_texture`: textura aplicada **al alfa del trazo entero** después de rasterizarlo, no toque a toque; sin mezcla de color, sin flujo, sin dinámicas |
| Caché incremental de la capa (solo se pinta el trazo nuevo) | ✔ | `_PAINT_CACHE` (6 capas) |
| Presión | ◐ | `EditsCanvas.tabletEvent` guarda la presión y deja pasar el ratón sintético; caduca a 0,2 s (`edits.py:381`). Funciona, pero pierde muestras y no tiene inclinación |
| Lienzos en blanco | ✔ | `new_canvas`, `edits/lienzos/` (fuera de Events) |
| Selecciones (rect, elipse, lazo, varita), bote de pintura, parche, corrector | ✔ | `selection_mask`, `wand_mask` |
| Compositor con caché por prefijo y `focus` | ✔ | `Compositor` (`edits_engine.py:2049`) |
| Resolución de trabajo | ◐ | vista de 2048 px; la pintura se rehace a resolución de exportación al exportar. Imagen entera en **float32 RGBA** |
| Historial | ◐ | instantáneas completas del documento (`EE.snapshot`), sin límite de memoria propio |
| Texto, logo, imagen con transformación libre | ✔ | capas `text`, `logo`, `image` (`quad`) |

**Conclusión:** EDITS tiene **el** modelo de capas que hay que reutilizar (fusión, máscaras, recorte, grupos,
efectos), pero su forma de guardar la pintura —todos los trazos como puntos, rehechos sobre una imagen float32
entera— no escala a una ilustración: 3 000 trazos sobre 5 000 × 7 000 px son ~560 MB por capa en float32 y un
cambio debajo obliga a repintar todos. Está pensado para retocar fotos con unas decenas de trazos.

### 1.3 GRAPHICS

| Capacidad | Estado |
|---|---|
| Pluma de nodos, formas, texto enriquecido, efectos de texto, plantillas, kit de marca | ✔ |
| Elemento `vector` (paths con viewBox) y elemento `image`; vectorizar | ✔ |
| Dibujo a mano alzada, pinceles, presión | ✘ |
| Páginas, exportación PNG/JPG/PDF de imprenta/SVG/vídeo | ✔ |

**Conclusión:** GRAPHICS es **consumidor** de ilustraciones (carteles, composiciones), no un sitio donde dibujar.

### 1.4 Servicios compartidos

| Servicio pedido | Lo que hay | Estado |
|---|---|---|
| Asset Management | `flow_assets.Library`: referencias por ruta, colecciones, carpetas inteligentes, vínculos ok/modified/missing, marcas | ✔ (falta el tipo `illustration` y `brush`) |
| Document Engine / versiones | patrón repetido en `flow_store`, `tattoo/store`, `fashion_doc`: autoguardado, recuperación, versiones, papelera | ✔ como patrón, no como módulo común |
| History | `vector_history` (transacciones), `flow_history` (instantáneas), Edits (instantáneas) | ◐ ninguno sirve para píxeles grandes |
| Rendering | `vector_render` (QPainter), `edits_engine.compose` (numpy), `flow_render` | ◐ |
| Color Management | ICC solo al exportar (`engine`, `export_formats`, `production`, `flow_render`); internamente todo sRGB | ◐ |
| Typography | Graphics (Fontsource, fuentes del usuario), Vector `text` | ✔ |
| Export / Preflight | `export_formats` (JPG, PNG, WebP, AVIF, TIFF 8/16/CMYK, PDF, SVG, EPS, DXF), `production.py` | ✔ |
| AI Core | `ai_core/jobs` (cola, progreso, cancelar), vectorizar (Clásico), Real-ESRGAN, GFPGAN, segmentación de personas, GrabCut | ◐ (sin generación) |
| Licencias / workspaces | `derechos.py` (catálogo versionado), `entitlements`, `workspaces.registry` con `access()` | ✔ |
| Acciones y atajos | `actions/` (registro común; Graphics de piloto) | ✔ |
| Academy | `academy/` B1+B2: tutoriales, categorías como datos, `recipes` en la ficha | ✔ |
| Préstamo de vistas del Shell | `Shell.borrow_view` / `return_views` (Tattoo Designer usa la VectorView) | ✔ |

---

## 2. Capacidades actuales de dibujo (resumen)

- **Se puede entintar hoy** en VECTOR con presión, estabilizador, simetría, retoque de línea y relleno de cubo.
- **Se puede pintar poco** en EDITS: pincel redondo con dureza y opacidad, cinco texturas simuladas, borrador; sin
  flujo, espaciado, dispersión, ángulo, mezcla, difuminar ni pinceles propios.
- **No hay**: motor de toques (*dab*), puntas de imagen, granos, dinámicas mapeables, difuminar/mezclar, rotación
  de la vista, perspectiva, biblioteca de pinceles, capas raster por teselas, deshacer por regiones.

## 3. Sistema de capas: se amplía VECTOR (decisión de David, 15-12-2026)

Hay **tres** modelos de capas (Edits, Vector, Graphics/Flow por elementos). El encargo pide no crear un cuarto.
**Decisión: el documento de ilustración es un documento de VECTOR (`.pfvector`) ampliado con píxeles.** No hay
documento `.pfillust` ni esquema de capas de Edits en Illustration: tinta vectorial, pintura, texto, imágenes de
referencia, mesas de trabajo, guías, simetría e historial viven en el mismo documento y en la misma VectorView.

### 3.1 Lo que se gana

- **Un solo documento para boceto, tinta y color**: el trazo de pincel vectorial (`brush`) y la pintura raster
  conviven en la misma pila y el mismo historial; «Convertir a contornos», Buscatrazos, SVG y el retoque de líneas
  siguen valiendo para la tinta.
- **Mesas de trabajo = vistas de un personaje**: una ficha (frontal, lateral, trasera, ¾, expresiones) puede ser un
  solo documento con varias mesas, y el panel Exportación (mesas × PNG en varios tamaños) ya la entrega.
- **Ya hechos**: capas arrastrables, simetría en vivo (un grupo con simetría repite también lo pintado en él, sin
  más código, porque las copias se pintan al renderizar), reglas, guías, cuadrícula, imán, modos de interfaz
  (`PERSONAS`), paneles acoplables, pinceles con presión, el préstamo de la vista al workspace (como Tattoo).

### 3.2 Lo que hay que añadir a VECTOR

| Pieza | Qué | Estado |
|---|---|---|
| Nodo `raster` | `{"type": "raster", "id", "x", "y", "px": [ancho, alto], "scale", "transform", "opacity", "blend", "lock_alpha", "role", "tiles": "<carpeta>"}`; píxeles en teselas `draw.raster.TileSurface`, dispersas y crecen al pintar fuera | ✚ |
| `blend` en cualquier nodo | 11 modos con `QPainter.CompositionMode` (multiplicar, trama, superponer, oscurecer, aclarar, sobreexponer, subexponer, luz fuerte, luz suave, diferencia, exclusión); tono/saturación/color/luminosidad con `edits_adjust.blend` (numpy) sobre la caja del grupo | ✚ |
| Grupos **aislados** | hoy la opacidad de un grupo se multiplica en cada hijo (`vector_render.paint_node`): dos trazos que se solapan dentro de una capa al 50 % se ven más oscuros en el cruce. Un grupo con opacidad < 1, fusión, máscara o recorte se pinta en una imagen aparte y se compone entera | ✚ (corrige también un defecto actual) |
| Máscara de capa | `mask`: nodo `raster` en escala de grises (pintable) o forma vectorial; se aplica con `DestinationIn` | ✚ |
| Recorte a la de debajo | `clip: true` (como Edits): el nodo solo se ve dentro del alfa del de debajo | ✚ |
| Bloquear alfa, capas de construcción | `lock_alpha`; `role` (`sketch`, `construction`, `ink`, `color`, `light`, `reference`) — las de construcción y referencia no se exportan | ✚ |
| Historial | operación nueva `("tiles", superficie, {tesela: (antes, después)})` en `vector_history.Transaction`, con presupuesto de memoria y volcado a disco; un trazo = una transacción | ✚ |
| Pintor y caché del lienzo | hoy `VectorCanvas.paintEvent` guarda **un** pixmap de toda la escena y lo rehace entero con cualquier cambio, mover o zoom. Para pintar hace falta caché en tres partes (debajo de la capa activa / la capa activa / encima), pirámide de mipmaps por nodo raster y repintar solo el rectángulo sucio | ✚ (el trabajo más delicado) |
| Rotar la vista | `view()` con giro (afecta a `to_world`, reglas, imán, cursores) | ✚ |
| Perspectiva | guías de 1/2/3 puntos en `doc["guides"]` con imán de dirección | ✚ |
| Selección de píxeles | lazo/rectángulo/varita sobre un raster (máscara temporal), mover/transformar lo elegido, rellenar | ✚ (puede reutilizar `edits_engine.wand_mask`) |
| Cubo sobre tinta raster | `vector_fill.line_art` ya rasteriza la tinta; añadir el alfa de los raster de la capa | ◐ |
| Ajustes no destructivos (curvas, niveles…) | nodo `adjust` con `edits_adjust` sobre lo de debajo: **después** (coste alto en el lienzo) | ✚ tardío |

Todas las operaciones existentes que recorren nodos tienen que saber qué hacer con `raster`: `vector_geom`
(cajas = límites de las teselas pintadas), `hit_test` (por alfa), `vector_ops` (alinear, agrupar, transformar: la
matriz cambia sin tocar los píxeles hasta «Aplicar transformación»), Buscatrazos/retoque/simplificar (lo ignoran),
portapapeles, `vector_svg` (sale como `<image>` PNG con `data-pf-type="raster"` y vuelve a entrar como raster) y
`flow_render` (Flow y Graphics ya pintan documentos de Vector). Esa lista es una tarea de la fase 2 con pruebas.

### 3.3 Lo que se pierde frente a la alternativa (capas de Edits)

Los efectos de capa (`fx`), las capas de ajuste y los retoques de foto de Edits no están en Vector; los ajustes se
dejan para una fase tardía y los efectos se piden cuando hagan falta. Edits sigue con su capa `paint` para
retocar fotos; a medio plazo usa los pinceles de `draw/` (misma biblioteca), no el documento de Vector.

## 4. Viabilidad del Drawing & Illustration Engine

**Viable en Python + numpy + OpenCV, sin dependencias nuevas, con una condición que se mide primero** (puerta de la
fase 1): el bucle de toques debe aguantar el ritmo de una tableta.

Razonamiento: cada toque es una mezcla de un sello (la punta, ≤ su diámetro²) sobre una región; numpy lo hace en
decenas de µs para puntas pequeñas y ~1 ms para puntas de 500 px. Una tableta manda 130–200 muestras/s y con
espaciado del 10–25 % salen ~200–1 000 toques/s en trazos rápidos de punta pequeña: justo. Las salidas, por orden:
1. Pintar en el hilo de la interfaz solo una **vista previa** del trazo en curso (QPainter, como ya hace Vector) y
   rasterizar el trazo de verdad en un hilo aparte (numpy suelta el GIL en las operaciones grandes).
2. Agrupar los toques de cada evento en una sola operación vectorizada por tesela.
3. Si aún no basta: `numba` **opcional** (como `pillow-heif`), justificándolo con las medidas. No se propone de
   entrada.

Lo que no es viable con calidad profesional sin mucho trabajo: mezcla húmeda real (óleo que arrastra pigmento con
dirección y carga), acuarela con difusión física. Se proponen aproximaciones conocidas (*smudge* con muestreo del
lienzo y carga del pincel; acuarela por capa húmeda que se seca) y se avisa de que son las fases más arriesgadas.

## 5. Arquitectura del Brush Engine

Paquete nuevo **`draw/`** (sin Qt salvo `draw/qt_input.py`), al lado de `ai_core/`. El primer cliente es VECTOR (y
con él Illustration y Tattoo, que usan la misma VectorView); después Edits (sustituye `_stroke_alpha`/
`_brush_texture`), Fashion y Graphics. El nodo `raster` de Vector es una `TileSurface` de `draw/raster.py`.

```
draw/
  input.py      Sample(x, y, p, tilt_x, tilt_y, rot, t, device) · Device(capacidades) · PressureCurve (LUT)
  qt_input.py   QTabletEvent/QMouseEvent/QTouchEvent → Sample (único sitio que sabe de Qt)
  stabilize.py  el Stabilizer de Vector movido aquí (+ modo «cuerda» y predicción) — Vector lo importa
  brush.py      BrushDef (JSON) · validar · params_of · migración de los presets de Vector y Edits
  dynamics.py   mapeos entrada → parámetro (presión/tilt/velocidad/dirección/aleatorio/fade) con curvas
  tips.py       puntas: redonda/elíptica procedural con dureza, imagen PNG (gris), caché por tamaño y ángulo
  grain.py      textura de papel/grano en espacio del lienzo o del trazo
  dabs.py       espaciado → lista de toques (x, y, tamaño, ángulo, opacidad, flujo, color, dispersión)
  raster.py     TileSurface: teselas 256² uint8 RGBA premultiplicado, sucio por tesela, copia en escritura
  paint.py      mezcla de un toque: normal, borrar, detrás, multiplicar…; smudge/mezcla con carga de color
  ribbon.py     motor «cinta» = el contorno de vector_brush (para tinta vectorial y trazos editables)
  composite.py  fusiones que QPainter no tiene (tono, saturación, color, luminosidad) con edits_adjust, por caja
  history.py    deshacer por teselas (antes/después de las teselas sucias), con presupuesto y volcado a disco
  library.py    biblioteca de pinceles: colecciones, favoritos, buscar, importar/exportar, packs
```

**Dos motores de trazo, una definición de pincel.** `BrushDef.engine` = `dab` (raster: lápiz, grafito, carboncillo,
tinta raster, rotulador, pincel seco/húmedo, acuarela, óleo, aerógrafo, partículas) o `ribbon` (vector: las 7
plumas de hoy). Los parámetros pedidos (tamaño, opacidad, flujo, dureza, espaciado, ángulo, rotación, dispersión,
textura, dinámica, mezcla) son campos de `BrushDef`; las dinámicas son una lista de `{entrada, parámetro, curva,
mín, máx}` para no fijar combinaciones.

```json
{"schema": 1, "id": "pf.charcoal.soft", "name": "Carboncillo blando", "engine": "dab",
 "tip": {"kind": "image", "src": "tips/charcoal_01.png", "hardness": 0.6, "ratio": 1.0, "angle": 0},
 "grain": {"src": "grains/paper_cold.png", "scale": 1.0, "depth": 0.7, "space": "canvas"},
 "size": 24, "opacity": 1.0, "flow": 0.35, "spacing": 0.12, "scatter": 0.05, "jitter": {"angle": 8},
 "blend": "normal", "mix": {"wet": 0, "load": 1, "pull": 0},
 "dynamics": [{"in": "pressure", "out": "size", "curve": [[0, 0.3], [1, 1]]},
              {"in": "pressure", "out": "flow", "curve": [[0, 0.1], [1, 1]]},
              {"in": "tilt", "out": "angle"}],
 "stab": 2, "origin": "incluido", "pack": "pf.basico", "license": "propia", "premium": false}
```

**Preset ≠ definición:** el preset es una definición más tus cambios (`based_on` + `over`, como los estilos de
párrafo de Flow). Los propios en `%APPDATA%\PhootFlow\pinceles\` (uno con el id de un incluido lo sustituye, como
en Academy y Graphics); los incluidos en `assets/pinceles/` (puntas y granos propios, PNG pequeños).

**Importar:** formato propio `.pfbrush` / `.pfbrushpack` (zip con JSON + PNG). De otros programas solo lo que es
documentable y libre: puntas de imagen de `.abr` (Photoshop, sección de muestras), `.brushset`/`.brush` de
Procreate (zip con `Shape.png` y `Grain.png`; los ajustes se traducen los que tengan equivalente y el resto se
cuenta como ignorado, como `SE.lightroom_to_settings`), puntas `.gbr`/`.gih` de GIMP y recursos de Krita (`.kpp`
lleva la punta en PNG). Nunca se distribuyen pinceles de terceros sin licencia que lo permita (`license` en la
ficha, como `el["credit"]` en Graphics).

## 6. Presión y tabletas

- **Una capa de abstracción** (`draw/input.py`): todo lo que dibuja recibe `Sample`, nunca eventos de Qt. `Device`
  dice qué trae (`pressure`, `tilt`, `rotation`, `tangential`, `eraser`, `touch`) a partir de
  `QPointingDevice.capabilities()`; lo que falta se rellena (presión 1 o por velocidad, como hace Vector con ratón).
- **Cualquier marca, sin SDK de ningún fabricante.** Wacom, XP-Pen, Huion, Gaomon, Veikk, lápices de pantallas
  táctiles (Surface Pen, lápices activos de portátiles) entran por las vías estándar de Windows, no por código de
  cada marca:
  - **Windows Ink** (WM_POINTER), la vía que Qt 6 usa por defecto: la dan todos los drivers actuales y los lápices
    integrados. Qt entrega la presión ya normalizada a 0..1, sea de 2 048, 8 192 o 16 384 niveles.
  - **WinTab**, como alternativa: la traen los drivers de Wacom, XP-Pen y Huion; algunos modelos dan con ella mejor
    latencia, rotación del lápiz o presión más estable. Se deja como opción avanzada (interruptor de Qt para
    WinTab) y **no** se asume que vaya mejor: lo decide la prueba con cada tableta.
- **Perfil por dispositivo, no por marca.** `Device` guarda lo que el dispositivo dice que trae
  (`QPointingDevice.capabilities()`: presión, inclinación, rotación, presión tangencial) **y** lo que de verdad llega
  en los primeros trazos (hay drivers que declaran inclinación y mandan 0). Se identifica por nombre e id del
  dispositivo y lleva su curva de presión, su umbral de inicio (la presión mínima a la que empieza a pintar, que
  varía mucho entre marcas) y qué hacen sus botones.
- **Diferencias conocidas que el diseño absorbe sin casos por marca:** sin inclinación o sin rotación → esas
  dinámicas se quedan neutras; borrador como punta trasera (`PointerType.Eraser`) o como botón del lápiz → los dos
  se pueden asignar a «borrador»; botones laterales que el driver convierte en clic derecho o en teclas → se
  configuran en PhootFlow (clic derecho = cuentagotas por defecto); presión con escalones o con ruido → curva y
  suavizado de presión del perfil; tabletas que mandan eventos de ratón además del lápiz → el lienzo acepta el
  `tabletEvent` y descarta el ratón sintético (como ya hace Vector).
- **Panel del driver:** Wacom, XP-Pen y Huion tienen una casilla «Windows Ink» (global o por aplicación). Si está
  desactivada para PhootFlow, solo llega ratón; PhootFlow lo detecta (trazos sin presión con un dispositivo de
  lápiz) y lo avisa una vez con la explicación.
- **Pruebas:** las automáticas usan muestras sintéticas por perfil (con y sin inclinación, borrador por punta y por
  botón, presión con escalones); la de la fase 1a se repite con cada tableta real que haya (Wacom de David y una
  XP-Pen si está disponible) y guarda un informe de lo que llega.
- **Patrón de Vector, no el de Edits:** aceptar `tabletEvent` en el lienzo de dibujo (sin ratón sintético,
  sin caducidad de 0,2 s) y usar `QTabletEvent` con historial de puntos cuando Qt lo dé (más de una muestra por
  evento a 60 Hz de refresco).
- **Curvas de presión por dispositivo** (`PressureCurve`: 4 puntos de Bézier → LUT de 256), con una prueba de
  calibración «traza suave y fuerte» que propone la curva, guardadas en `%APPDATA%\PhootFlow\dibujo\dispositivos.json`
  por nombre de dispositivo. La curva por pincel (`gamma` de Vector) se mantiene encima.
- **Pantallas táctiles:** dos dedos = mover/zoom/rotar la vista, un dedo = no pinta por defecto (rechazo de la
  palma) salvo que se active; toque con dos dedos = deshacer (opcional). Punta de borrador del lápiz = herramienta
  borrador mientras se use.

## 7. Rendimiento esperado

Cifras **estimadas** para el PC de David; la fase 1 empieza con una prueba que las mide y decide.

| Situación | Objetivo | Cómo |
|---|---|---|
| Latencia del trazo en curso | < 16 ms (un fotograma) | vista previa con QPainter en el hilo de la interfaz; la rasterización real va detrás |
| Toques/s, punta 20 px | > 2 000 | toques agrupados por tesela con numpy |
| Toques/s, punta 300 px con grano | > 150 | sellos en caché por tamaño/ángulo cuantizados |
| Lienzo A4 300 ppp (2 480 × 3 508) · 20 capas | memoria ≈ 35 MB/capa llena (uint8), teselas vacías no ocupan | `TileSurface` dispersa |
| Lienzo A3 600 ppp (7 016 × 9 921) | posible, ≈ 280 MB/capa llena; aviso a partir de cierto total | presupuesto de memoria + volcado de teselas a disco |
| Mover/zoom/rotar la vista | 60 fps | pirámide de mipmaps del compuesto (1/2, 1/4…) por tesela |
| Deshacer un trazo | instantáneo | teselas «antes» del trazo; 50–100 pasos con presupuesto (p. ej. 1 GB) y el resto a disco |
| Guardar | incremental | solo las teselas cambiadas desde el último guardado |

Comparado con Edits hoy: allí cada trazo nuevo es barato (caché incremental) pero cambiar un trazo antiguo o
borrar repinta todo, y la capa ocupa float32 a tamaño completo. Comparado con Vector hoy: cualquier cambio, mover
o zoom rehace la escena entera en un solo pixmap; eso vale para vectores pero no para pintar a 60 fps sobre
raster grandes, de ahí la caché en tres partes de §3.2.

## 8. Arquitectura de documentos

- **El documento es un `.pfvector`** (JSON, `vector_model`, guardado automático de Vector). Se sube a `VERSION` 2:
  nodos `raster`, `blend`, `mask`, `clip`, `lock_alpha`, `role`, y la vista con giro. Un `.pfvector` 1 se abre igual;
  uno 2 en una versión antigua de PhootFlow no debe abrirse a medias (aviso, como los JSON dañados).
- **Píxeles fuera del JSON**: `vectores\recursos\<id del documento>\<id del nodo>\<tx>_<ty>.png` (teselas de 256 px
  sin pérdidas, solo las no vacías), al lado de las imágenes colocadas que Vector ya copia a `vectores\recursos`.
  Guardar escribe solo las teselas cambiadas; al borrar el documento se mueven con él.
- **Paquete para llevarse el documento**: `.pfvectorpkg` (zip con el JSON y sus recursos) en Archivo › Exportar e
  importar; también sirve para las versiones.
- **Versiones y recuperación**: Vector guarda solo; falta la carpeta de versiones y la papelera. Se recomienda
  sacar el patrón de `tattoo/store`/`flow_store`/`fashion_doc` a un `doc_store.py` común en la fase 2 y que Vector
  lo use, en vez de copiar un quinto almacén.
- **Proyecto de ilustración** (como `tattoo/model`): `.pfillustproj` con referencias (`flow_assets`) a `.pfvector`,
  tableros y fichas; etapa de cada pieza (referencias → … → presentación), variantes y notas. El workspace abre
  cada pieza en la VectorView prestada (`Shell.borrow_view`) con una banda propia, como Tattoo Designer.
- **Reference Board, Character Sheet, Concept presentation:** **no** se crean editores nuevos. Son documentos de
  **FLOW** (tipo «lienzo libre» para tableros y moodboards; multipágina con plantillas para fichas y hojas de
  exploración; «presentación» para la entrega), con los recursos por referencia. Una ficha sencilla también puede
  ser un `.pfvector` con una mesa por vista. Lo que aporta Illustration son plantillas (frontal, lateral, trasera,
  ¾, expresiones, poses, paleta) y «abrir esta pieza en el lienzo».
- **Exportar:** lo que ya hace Vector (PNG por mesas en varios tamaños, SVG) más `export_formats` (JPEG, TIFF 8/16,
  WebP, AVIF, PDF) y PSD por capas (✚, escribirlo es abordable sin dependencias; leerlo no se promete); imprenta con
  `production.py` (preflight, sangrado, ICC). Las capas `construction` y `reference` no se exportan.

## 9. Integración con otros entornos

| Destino | Cómo (sin duplicar) |
|---|---|
| VECTOR | **es** el editor: Illustration añade un modo de interfaz «Pintar» a `vector_studio.PERSONAS` (herramientas de pintura, Pinceles, Color, Capas con fusión) y su banda de proyecto; Vector sin licencia de Illustration sigue teniendo el nodo `raster` y los pinceles (el motor no se condiciona) |
| GRAPHICS | Graphics y Flow ya pintan documentos de Vector; con `vector_render` pintando `raster`, una ilustración entra como diseño vinculado (modified/missing de `flow_assets`) |
| EDITS | la capa `paint` pasa a usar `draw/dabs` + `draw/paint` (la misma biblioteca de pinceles); sigue siendo su propio modelo de capas, que no se toca |
| TATTOO | ya abre `.pfvector` en la VectorView prestada: hereda la pintura sin más; boceto raster → tinta vectorial → Stencil Maker |
| FASHION | `fashion_design.import_asset` ya acepta PNG y SVG; añadir «desde Illustration» con el vínculo |
| FLOW | tableros, fichas y presentaciones (ver §8) |
| ACADEMY | tutoriales con `workspaces: ["illustration"]` y `actions` del registro; recetas = secuencias de acciones |
| AI CORE | trabajos en la cola común (`ai_core/jobs`); vectorizar un raster ya existe (`VectorView.insert_vectorized`) |

Las acciones nuevas (pintura) van en el registro común (`actions/vector.py` cuando Vector pase al registro;
mientras, con sus atajos actuales) para que Ctrl+K y la ayuda las vean.

## 10. Modelo de datos (conceptos pedidos → sitio real)

| Concepto | Sitio | Estado |
|---|---|---|
| Illustration Document | `.pfvector` versión 2 + teselas en `vectores\recursos` | ◐ |
| Canvas | mesa de trabajo de Vector (`w`, `h`) + `dpi`, `orientation`, `bg` y `color: {"space": "sRGB", "icc": null}` en la mesa | ◐ |
| Brush Definition | `draw/brush.py`, JSON `schema` 1 | ✚ (hoy: `VB.PRESETS`, `EE.BRUSHES`) |
| Brush Preset | `based_on` + `over`, en `%APPDATA%\PhootFlow\pinceles` | ✚ |
| Layer / Layer Group | capa = grupo hijo de la raíz (ya), con `blend`, `mask`, `clip`, aislamiento | ◐ |
| Stroke | en `raster`: horneado en teselas (+ registro opcional de los últimos trazos para «repetir con otro pincel»); tinta: nodo `brush` editable (ya) | ◐ |
| Reference Board | documento de Flow «lienzo libre» + colección de `flow_assets` | ◐ |
| Character Sheet | Flow multipágina con plantilla, o `.pfvector` con una mesa por vista | ◐ |
| Illustration Project | `.pfillustproj` (como `tattoo/model`) | ✚ |
| Illustration Version | versiones del `.pfvector` con el `doc_store` común | ✚ |

Nodo `raster`:

```json
{"type": "raster", "id": "r_7f3a", "name": "Color base", "x": 0, "y": 0, "px": [2480, 3508], "scale": 1.0,
 "transform": [1, 0, 0, 1, 0, 0], "opacity": 1.0, "blend": "multiply", "lock_alpha": false, "clip": false,
 "role": "color", "tiles": "r_7f3a", "bounds": [0, 0, 2480, 3508]}
```

`x`, `y` y `scale` colocan el píxel (0, 0) y el tamaño de un píxel en unidades del documento; mover, girar o
escalar cambia `transform` sin tocar los píxeles hasta «Aplicar transformación» (que remuestrea). `bounds` son los
píxeles pintados, para cajas, imán y exportar; crece al pintar fuera. `role` da las fases del encargo (capas de
construcción que no se exportan, entintado sobre boceto).

## 11. Riesgos técnicos

1. **Rendimiento del bucle de toques en Python** (alto). Mitigación: prueba de la fase 1 antes de seguir; vista
   previa en QPainter; `numba` opcional como último recurso.
2. **Memoria** en lienzos grandes con muchas capas y deshacer (alto). Teselas dispersas uint8, presupuesto y volcado
   a disco, aviso de tamaño al crear el lienzo.
3. **Mezcla húmeda / acuarela creíbles** (alto en calidad, no en estabilidad). Se dejan para la fase 3 y se juzgan
   con la vista de David, no con pruebas.
4. **Tocar el corazón de Vector** (alto): nodo nuevo en todas las operaciones, grupos aislados (cambia cómo se ve
   la opacidad de un grupo con solapes: corrección visible en documentos que ya existen) y caché del lienzo nueva.
   Mitigación: las 65 + 15 pruebas de Vector deben seguir pasando; pruebas nuevas por operación con un `raster`;
   el aislamiento solo cambia grupos con opacidad < 1 y solapes, y se aplica a todos los documentos (decisión 6),
   también al exportar PNG y en lo que Graphics y Flow pintan de Vector.
5. **Fusiones que QPainter no tiene** (medio): tono, saturación, color y luminosidad van por numpy y la caja del
   grupo; pueden ir más lentas en el lienzo. Una prueba compara QPainter con `edits_adjust.blend` en los 11 comunes.
6. **Tabletas en Windows** (medio): Windows Ink vs. WinTab, saltos de presión, eventos a baja frecuencia. Probar con
   el dispositivo real; `Device` registra lo que llega.
7. **Gestión de color**: hoy todo es sRGB y el ICC solo se aplica al exportar (bajo/medio). Trabajar en sRGB 8 bits
   por tesela y exportar con ICC/CMYK de `production`; 16 bits y espacios amplios, después.
8. **Alcance** (alto): Character Design, Concept Art e IA son grandes; se apoyan en Flow para no crecer en editores.
9. **IA generativa** (alto, decisión): no hay modelos generativos locales en el proyecto; generar conceptos exige un
   proveedor externo o un modelo pesado. Sin entrenar con obra del usuario, siempre.
10. **Importar pinceles de terceros**: formatos no documentados y licencias (medio). Solo lo documentable; se cuenta
   lo ignorado.

## 12. Complejidad por fase

| Fase | Contenido | Complejidad | Depende de |
|---|---|---|---|
| 1 Drawing Engine | `draw/input`, `stabilize`, `tips`, `dabs`, `raster`; nodo `raster` en Vector (pintar, borrar, deshacer con la operación `tiles`), caché del lienzo en tres partes, rotar la vista; lápiz, tinta, aerógrafo, borrador; prueba de rendimiento | **L** (la más crítica) | — |
| 2 Layers & Painting | `blend`, grupos aislados, máscaras, `clip`, bloquear alfa, `role`; el nodo `raster` en todas las operaciones de Vector (cajas, selección, transformar, portapapeles, SVG, Flow); color (rueda HSV/OkLCh, paletas, cuentagotas, cubo sobre tinta raster); `.pfvector` 2, `doc_store` común; workspace registrado | **L** | 1 |
| 3 Brush Library | `BrushDef` completo, dinámicas, granos, smudge/mezcla, acuarela, óleo, partículas, biblioteca, `.pfbrush`, importar `.abr`/Procreate/GIMP; Edits pasa a usar el motor | **L–XL** | 1 |
| 4 Illustration Workflow | modo «Pintar» de la interfaz, boceto → entintado (nodos `brush` encima del raster, limpieza de `vector_retouch`), selección de píxeles, perspectiva 1/2/3 puntos (simetría, reglas y guías ya existen) | **M–L** | 2 |
| 5 Character Design | plantillas de Flow (vistas, expresiones, poses, paleta), proyecto con variantes, exportar fichas | **M** | 2, Flow |
| 6 Concept Art | tableros y moodboards en Flow, etapas, comparar variantes lado a lado, anotaciones, presentación | **M** | 5 |
| 7 AI Integration | locales ya disponibles: vectorizar, ampliar, quitar fondo, paleta por k-means, limpiar boceto (umbral + adelgazar + `vector_retouch`); generativas según decisión | **M** (locales) / **XL** (generativas) | 2 |
| 8 Cross-Workspace | Tattoo, Graphics/Flow (diseño vinculado), Fashion, Edits con los pinceles de `draw/`, Academy, registro de acciones | **M** | 2–4 |

## 13. Plan incremental

1. **Fase 1a — prueba de viabilidad** (lo primero): `draw/` mínimo sin interfaz y un lienzo de prueba; medir
   toques/s, latencia y memoria con la tableta de David. **Puerta:** si no se alcanzan los objetivos de §7 con
   numpy, decidir `numba` opcional antes de seguir.
2. **Fase 1b**: en VECTOR, nodo `raster` y herramienta de pintura con entrada por `Sample`, 4 pinceles básicos,
   deshacer con la operación `tiles`, caché del lienzo en tres partes y **rotar la vista**. Mover `Stabilizer` a
   `draw/` con Vector importándolo (sin cambio de comportamiento).
3. **Fase 2**: fusión, grupos aislados, máscaras y recorte; el `raster` en todas las operaciones; color; `.pfvector`
   2 y `doc_store`; workspace `illustration` en `workspaces.registry` y derecho en `derechos.py` (sin vender hasta
   que exista, como WS-TATTOO).
4. **Fases 3–8** en el orden de §12, cada una con sus pruebas (sintéticas, sin obra real) y su sección en `CLAUDE.md`.

## 14. Licencias (propuesta, sin tocar el catálogo todavía)

- Fila nueva **WS-ILLUSTRATION** (Specialized Workspace) con el derecho `workspace.illustration.access`, que
  requiere `environment.graphics.access` y `environment.vector.access` (como Tattoo). `compatibles`: PF-DES
  (complemento) y PF-CRV; incluida en la composición de PF-ALL. Nada automático en PF-PHO ni PF-FSH.
- Distinciones pedidas como derechos del mismo catálogo, no licencias aparte: `illustration.brushpack.<pack>`
  (packs premium), `illustration.advanced` (si se decide separar herramientas avanzadas), `ai.generation` (IA
  generativa, si llega), `storage.*` (nube) y las exportaciones de imprenta ya cubiertas por `production.preflight`.
- **El Drawing Engine no se condiciona nunca** (regla de `derechos.py`: los motores compartidos son libres); lo
  que se vende es el workspace, los packs y la IA.

## 15. Decisiones que necesita David

1. ~~Base de capas~~ — **decidido: ampliar VECTOR** (15-12-2026).
2. **PF-CRV:** ¿«compatibilidad comercial» significa complemento opcional (como PF-DES) o incluido?
3. **IA generativa:** solo herramientas locales por ahora (recomendado, como la decisión de Unlimited-SVG), o
   preparar un proveedor externo para conceptos y variantes.
4. **Tableta:** **Wacom**, y compatible con cualquier marca (XP-Pen, Huion…) por Windows Ink/WinTab, sin SDK de
   fabricante (15-12-2026; §6). El 15-12-2026 no había ninguna tableta conectada a este PC ni driver instalado. Para
   la fase 1a: conectar la tableta, instalar el driver oficial de su marca y dejar activado «Windows Ink» para
   PhootFlow en su panel. La prueba anota el dispositivo que detecte y qué datos llegan (presión, inclinación,
   rotación, borrador).
5. ~~`numba`~~ — **no hace falta por ahora**: la fase 1a cumple el presupuesto con numpy + OpenCV (§16).
6. ~~Grupos aislados~~ — **decidido: también en los documentos que ya existen** (15-12-2026). La opacidad de una
   capa o grupo se aplica al conjunto en todos los `.pfvector`; no depende de la versión del archivo.

## 16. Fase 1a: lo que hay (15-12-2026)

Núcleo mínimo de `draw/`, sin interfaz ni cambios en Vector:

- `draw/input.py`: `Sample`, `PressureCurve` (Bézier → LUT, `soft`/`firm`, calibración `from_strokes`),
  `DeviceProfile` (declarado frente a observado: un dato declarado que no cambia en `OBSERVE_MIN` muestras deja de
  usarse; umbral de inicio; borrador por punta o por botón; botones) y `DeviceStore`
  (`<cfg>/dibujo/dispositivos.json`). Sin casos por marca.
- `draw/tips.py`: punta redonda/elíptica con dureza y antialias, subpíxel a 1/4 px; en caché. Por encima de 16 px de
  radio, radio al 1 % y sin subpíxel (la caché acierta casi siempre).
- `draw/dabs.py`: `DabPath` reparte toques con el espaciado del pincel (igual en una llamada o en muchas); presión →
  tamaño y flujo; `BASIC` = lápiz, tinta, aerógrafo y borrador.
- `draw/raster.py`: `TileSurface` (256 px, RGBA uint8 premultiplicado, dispersa, coordenadas negativas).
- `draw/paint.py`: `Stroke` con búfer de trazo (la opacidad es tope del trazo entero, el flujo se acumula),
  borrar, bloquear alfa, `flush` por fotograma y `Edit` (teselas antes/después) para deshacer y rehacer. La mezcla
  va con `cv2.blendLinear` en uint8: medido 0,33 ms por tesela frente a 5,5 ms con numpy float32.
- Pruebas: `tests/test_draw.py` (24, sintéticas). Medida: `python tools/bench_draw.py [--json f]`.

**Medida** (PC de David: AMD Family 25 —Zen 3—, 12 hilos, Python 3.11.9, numpy 2.4.6; tableta simulada a 200
muestras/s, trazo en curva a 1 500 px/s con presión que sube y baja; «fotograma» = las muestras de 1/60 s + `flush`;
presupuesto 8 ms, la mitad de un fotograma):

| Pincel | Toques/s | Fotograma p50 | p95 | máx (3 pasadas) | Deshacer | Memoria del deshacer |
|---|---|---|---|---|---|---|
| lápiz 4 px | ~47 000 | 0,9 ms | 1,6 ms | 2–5 ms | 0,4 ms | 3,5 MB |
| tinta 12 px | ~40 000 | 0,7 ms | 1,2–1,8 ms | 1,4–23 ms | 0,7 ms | 3,5 MB |
| pincel 40 px | ~12 000 | 0,6 ms | 1,5 ms | 2,5–14 ms | 0,6 ms | 3,8 MB |
| pincel 120 px | ~5 500 | 0,4 ms | 1,0–1,8 ms | 1,7–35 ms | 0,5 ms | 4,2 MB |
| aerógrafo 300 px | ~2 650 | 1,2 ms | 1,6–4,7 ms | 6–8 ms | 2 ms | 8,0 MB |
| pincel 500 px | ~520 | 0,03 ms | 3–7,8 ms | 14–31 ms | 1,3 ms | 10,2 MB |

Antes de usar `cv2.blendLinear` y la caché gruesa de puntas grandes, el aerógrafo de 300 px daba p95 de 14 ms y el
pincel de 500 px de 29 ms.

**Puerta de la fase 1a: superada sin `numba`.** El percentil 95 de todos los pinceles cabe en el presupuesto,
incluso con 500 px; el trabajo va de 2 a 20 veces más rápido que el tiempo real. Quedan picos sueltos de 15–35 ms
(recolector, sistema, primera tesela de una zona) que, con el diseño de §4 (vista previa del trazo con QPainter en
la interfaz y el pintado real en otro hilo), no se notarán en el lápiz. Memoria medida por cálculo: A4 a 300 ppp =
140 teselas, 35 MB por capa llena; A3 a 600 ppp = 1 092 teselas, 273 MB por capa llena. Falta la medida con
tabletas reales (Wacom de David y, si hay, XP-Pen): llega en la fase 1b con `draw/qt_input.py`.

## 17. Fase 1b: lo que hay (15-12-2026)

Pintura de píxeles dentro de VECTOR, sin workspace propio todavía:

- **Nodo `raster`** (`vector_raster.py`, sin Qt salvo el pintor): `x`, `y` = dónde cae el píxel (0, 0) en
  coordenadas locales, `scale` = unidades por píxel, `px` = lienzo nominal (la mesa al crearlo), `bounds` = lo
  pintado, `rev`, `blend`, `lock_alpha`, `role`, `src` = carpeta de teselas. Los píxeles viven en una
  `draw.raster.TileSurface` por nodo (`pixels(n)`, se leen del disco al usarse) y se guardan en
  `vectores\recursos\raster\<id>\<tx>_<ty>.png` con alfa normal (±1–2 al volver a leer); solo las teselas
  cambiadas, y las vacías se borran. Un duplicado escribe en la carpeta de su propio id. Caja, selección por lo
  pintado (alfa > 16), `baked` no lo hornea (los píxeles no se remuestrean: la escala queda en la matriz), el
  Buscatrazos, el degradado y el relleno K lo ignoran, y el SVG lo exporta como `<image data-pf-type="raster">`
  con el PNG incrustado (aún no se vuelve a leer como raster).
- **Historial**: operación nueva `("fn", deshacer, rehacer)` en `vector_history` (`tx.custom`); cada trazo
  repone sus teselas de antes (`draw.paint.Edit`) y cambia `bounds` y `rev` con `tx.set`, así el lienzo repinta.
- **Herramienta Pintar** (Mayús+B, `vector_paint_tool.RasterTool`): lápiz, tinta, aerógrafo y borrador de
  `draw.dabs.BASIC`; tamaño en píxeles de la pintura, opacidad (tope) y flujo en la barra de contexto; color =
  relleno actual; `[`/`]`. Pinta en el `raster` más alto de la capa activa o crea «Pintura» del tamaño de la mesa
  en el mismo paso. Durante el trazo, **caché en tres partes**: lo de debajo y lo de encima del nodo se pintan una
  vez al empezar y cada fotograma solo se repinta el nodo (`paint_live`).
- **Tableta** (`draw/qt_input.py`): presión, inclinación, rotación, punta de borrar y botones por el perfil del
  dispositivo (`DeviceStore`), de cualquier marca vía Windows Ink/WinTab de Qt. El estabilizador vive en
  `draw/stabilize.py` (Vector lo reimporta).
- **Girar la vista** (`VectorCanvas.rotation`, Ctrl+Alt+← / → de 15° en 15°, Ctrl+Alt+0 endereza, menú Ver):
  vista = giro alrededor del centro del lienzo · zoom y desplazamiento. Mesas, cuadrícula y guías se dibujan en el
  plano sin girar con el pintor girado; las reglas se ocultan con la vista girada; el marco de selección elige por
  la caja que contiene el rectángulo girado; el navegador dibuja el rombo visible.

Pendiente: pegar pintura de un nodo nunca guardado entre documentos (llega vacía), reabrir el SVG exportado como
raster, modos de fusión y aislamiento de grupos (fase 2), y la prueba con tabletas reales.

## 18. Fase 2: en curso (15-12-2026)

Hecho (motor, sin interfaz todavía; la interfaz la coordina la sesión de diseño de Vector):
- `vector_compose.py`: grupos aislados (opacidad < 1, fusión o máscara → imagen aparte del tamaño de su caja,
  también en documentos existentes), 16 modos de fusión (12 con QPainter, tono/saturación/color/luminosidad con
  `edits_adjust.blend`), máscara `mask` (forma o raster; `invert`), recorte `clip` a la base (también entre capas).
  En PDF/impresora no hay capas aparte: máscaras y recortes de forma son trazados de recorte (sigue siendo vector).
- `vector_layer_ops.py` (sin Qt, con deshacer): `set_blend`, `set_clip`, `set_lock_alpha`, `add_paint_mask`,
  `mask_from_shape`, `remove_mask`, `invert_mask`, `set_mask_visible`. `RasterTool.mask_mode` pinta en la máscara.
- Raster en las operaciones: duplicar/pegar sin guardar copia los píxeles (`pix_of`); el SVG exportado vuelve a
  abrirse como raster (`data-pf-type="raster"`).
- Pruebas: `tests/test_vector_compose.py`.

Falta: registrar el workspace (ya está planificado en `workspaces/catalog.py`; el derecho espera la decisión de
PF-CRV), interfaz (fusión, recorte, máscara en Capas), color, `.pfvector` 2 y `doc_store`.

## 19. Fase 3a: definición de pincel y biblioteca (16-12-2026)

La fase 3 se reparte en tres entregas: **3a** definición, dinámicas, grano, puntas de imagen y biblioteca (hecha);
**3b** mezcla húmeda (smudge, acuarela, óleo, carga de color), que se juzga con la vista de David; **3c** importar
pinceles de otros programas (`.abr`, Procreate, GIMP, Krita) y que Edits use el motor.

- `draw/brush.py` (sin Qt): `BrushDef` como dict JSON `schema` 1 (§5), `clean` (corrige límites, conserva claves
  desconocidas, avisa), `resolve` (preset = `based_on` + `over`), `params_of` (parámetros planos del trazo; los
  dicts de la fase 1 con `min_size`/`min_flow` se leen como dinámicas de presión y dan los mismos toques).
  Dinámicas `{in, out, curve, min, max}`: entradas presión, velocidad, inclinación, dirección de la inclinación,
  dirección del trazo, giro del lápiz, aleatorio y desvanecer; salidas tamaño, flujo, redondez y dispersión
  (multiplican) y ángulo (suma grados). `jitter`, `scatter`, `count`, `blend` normal/erase.
- `draw/dabs.py`: `DabPath(brush, seed)` evalúa las dinámicas por toque; lo aleatorio sale de un generador con
  semilla (el mismo trazo da los mismos toques). `Dab.ratio` por toque.
- `draw/tips.py`: puntas de imagen (`image_tip_at`: PNG/JPG en gris, blanco = tinta, `invert`; con alfa, el alfa
  es la forma) y generadas sin distribuir imágenes (`BUILTIN_TIPS`: tiza, cerdas, salpicadura, plana). Diámetro
  cuantizado al 2 % y ángulo a 2°, caché de 4096 puntas y la reducción con área hecha una vez por tamaño.
- `draw/grain.py`: grano del papel en el espacio del lienzo, repetible sin costura (ruido filtrado por FFT;
  imagen del usuario fundiendo sus bordes); `BUILTIN` papel, acuarela grano fino, rugoso, lienzo y arena. El toque
  se multiplica por `1 − profundidad · (1 − grano)`.
- `draw/library.py`: `Library(cfg_dir)` con los incluidos de `assets/pinceles/*.json` (pack «Básicos»: 12
  pinceles, con los 4 de la fase 1 como `pf.pencil`, `pf.ink`, `pf.airbrush`, `pf.eraser`), los propios en
  `pinceles\<id>.json` (uno con el id de un incluido lo sustituye; borrarlo lo restaura; dañado → `.dañado`),
  recursos en `pinceles\recursos\<sha16>.<ext>`, favoritos/recientes/activo en `pinceles\_estado.json`,
  `duplicate`, `make_preset`, `search`, `categories`. `.pfbrush`/`.pfbrushpack` = zip con `pack.json` y sus
  imágenes; al importar, «importado», sin pisar ids, solo PNG/JPG dentro del zip, tamaño limitado.
- VECTOR: `RasterTool` toma los pinceles de la biblioteca de la ventana (`cfg_dir`); las claves de la fase 1 siguen
  valiendo (`ALIASES`, la barra de hoy no cambia); `brush_choices()` para el selector que ponga la sesión de diseño,
  `reset_brush()`. Sin ventana (pruebas) no escribe recientes.
- Medida (200 muestras/s, 1500 px/s): todos los incluidos ≤ 6 ms de p95 por fotograma.
- Pruebas: `tests/test_draw_brushes.py`.

## 20. Fase 3b: pintura húmeda (22-12-2026)

- `draw/wet.py`: `MixStroke` (pinceles con `mix` = {`load`, `pull`}) lee bajo la punta el color medio pesado por la
  punta, lo mezcla con lo que el pincel ya lleva (`pull`) y con la pintura nueva (`load`: 0 = difuminar, 1 = opaca)
  y lo escribe toque a toque (repasar acumula, como la pintura real; sin tope de opacidad del trazo). `WaterStroke`
  (`water` = {`edge`, `bleed`, `multiply`}): se acumula como el trazo normal, se compone **multiplicando** y al
  soltar se seca sobre todo el trazo a la vez: sangrado (`bleed` en diámetros) y pigmento hacia el borde (`edge`).
- `draw.paint.make_stroke` elige el trazo por el pincel (borrar siempre es el normal) y `vector_raster.begin` lo usa:
  la herramienta Pintar de VECTOR pinta con los tres sin más cambios; el deshacer son las teselas de siempre.
- Incluidos en «Básicos», categoría «Mezcla»: `pf.smudge` (Difuminar), `pf.oil` (Óleo) y `pf.watercolor` (Acuarela).
- Lo que no hace: no hay capa húmeda que siga mezclándose entre trazos ni secado con el tiempo; la calidad se juzga
  con la vista de David.
- Pruebas: `tests/test_draw_wet.py`.

## 21. Fase 3c: pinceles de otros programas (22-12-2026)

- `draw/foreign.py` (sin Qt ni dependencias nuevas; `read(ruta)` → `Foreign` con el pincel y la punta/grano en PNG):
  Photoshop `.abr` v1/v2 (muestra y calculados: diámetro, dureza, redondez, ángulo, espaciado) y v6/7/10 (sección
  `samp`, 8 o 16 bits, sin comprimir o PackBits, con los desplazamientos que usa GIMP; nombres de `desc` solo si
  salen tantos como puntas); Procreate `.brush`/`.brushset` (`Shape.png` = punta, `Grain.png` = grano, nombre del
  `Brush.archive` con `plistlib`); GIMP `.gbr` (gris o RGBA), `.gih` (primera celda) y `.vbr` (paramétrico).
  Puntas a ≤ `MAX_TIP` px. Errores = `ValueError` con motivo.
- `Library.import_file` los reconoce por la extensión (`import_foreign`): recursos con huella, «importado», `pack`
  = nombre del archivo, ids nuevos (nunca pisa). En VECTOR, «Importar» del panel Pinceles los ofrece.
- No se leen: dinámicas y ajustes de la sección `desc` de Photoshop ni los del `Brush.archive` de Procreate (se
  queda la forma y se retoca en PhootFlow); Krita `.kpp`; que Edits pinte con el motor sigue pendiente.
- Probado con archivos sintéticos escritos con la estructura de cada formato (no hay pinceles reales en el
  repositorio): falta probarlo con los de David. Pruebas: `tests/test_draw_foreign.py`.

## 22. El espacio, primera parte: personajes (24-12-2026, D-357)

Lámina aprobada `Ilustracion`. Paquete `illustration/`, espacio en desarrollo (`workspace.illustration.access`).

- **Motor, sin ventana.** `anatomy` (medidas en cabezas, postura con ángulos y límites por articulación: pasarse
  avisa, no lo impide), `face`, `hands`, `ink`, `figure` (el personaje por piezas, como grupo de VECTOR), `guide`
  (el muñeco azul), `scene` (el dibujo con sus capas Personaje · Guía · Boceto · Color · Sombras · Tinta), `sheet` (la
  hoja), `model` (proyecto y exportar) y `store`. Posturas y personajes son datos (`assets/illustration/`).
- **La guía nunca sale.** Su capa lleva `pf_role = "ilu_guide"`, está en `vector_model.SCREEN_ONLY` y
  `vector_model.out_layers` la quita en PNG, SVG, EPS/DXF y PDF, también si se exporta desde VECTOR.
- **Lo pintado a mano no se mueve.** `scene.rebuild` solo rehace Personaje y Guía; las demás capas no se tocan.
  Si hay algo pintado, Medidas y Posturas lo dicen con los nombres de las capas.
- **Ventana** (`view`, `parts`, `paint_page`). Pintar pide prestada la VectorView; mientras tanto se esconden su barra
  y su paleta (botón «Herramientas» para verlas) y queda abierto Capas. Al salir se deja como estaba.
- **Usarlo en otro módulo**: el `.pfvector` del personaje, enlazado, por `shell_open.place_in` (ahora también Fashion).
- **Cómic** (D-374). `comic` pinta el personaje por piezas con línea de grosor desigual, sombra de borde duro y fondo
  de puntos; `char["style"]`, `ink`, `shade`, `back`. Veinte personajes. Página «Colores» para la ropa, los colores con su
  sombra, la línea y la sombra. El fondo es una capa aparte (`ilu_back`) que solo sale si se marca «Con su fondo».
- **Modelo 3D para calcar** (D-365, D-374). `tracing` = estado (`doc["model"]`), puntos que se arrastran, luz y
  `Painter`, sobre el cuerpo común `body3d` y el pintor de `render3d`: **siempre vestido y solo adulto**. Va en la capa
  «Modelo 3D» (`ilu_model`, con candado, debajo de lo dibujado, en `SCREEN_ONLY`: nunca sale). `model_page` es la
  ventana en tres pasos. Vestirlo con FASHION espera a que FASHION vista al cuerpo común.
- **Del dibujo al cuerpo común** (D-380). `body` nombra cada punto del muñeco con el hueso de `body3d` y busca la
  postura 3D que, vista desde el lado del dibujo, pone cada miembro en el mismo ángulo; `match` dice qué casa. Las ocho
  posturas y sus espejos van calculadas en `assets/illustration/posturas_3d.json`
  (`python tools/crear_posturas_ilustracion.py` si cambian).
- **Proporciones de cómic en el cuerpo común** (D-387). `body3d.toon`: `spec["toon"]` = cuántas veces lo de una persona
  mide cada parte (cabeza, cuello, hombros, caderas, tronco, brazos, manos, piernas, pies). Cada hueso estira lo suyo sobre
  la malla de siempre: mismos puntos, esqueleto, pesos y prenda base; la altura pedida no cambia. No admite medidas de
  muñeco (`HEADS`, `LEGS`) y `wear.model(bare=True)` lo rechaza: siempre vestido. `illustration.body.like` saca esas veces
  del dibujo y `tracing.follow` las pone al día (`doc["model"]["like"]`; en la ventana, «De mi personaje» o «De persona»).
- **Por hacer**: estilo Realista, viñetas y páginas de cómic (necesitan lámina), personaje en 3D con su ropa y animación.
- Pruebas: `tests/test_illustration.py` (con la VectorView de verdad) y `tests/test_illustration_body.py`.
