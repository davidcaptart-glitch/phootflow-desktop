# REAL ESTATE STUDIO — auditoría, arquitectura y hoja de ruta

Workspace **WS-REAL-ESTATE** (`real-estate`): fotografía inmobiliaria sobre STUDIO y EDITS. Es un complemento
opcional de PF-PHO, va incluido en PF-ALL y tiene `vendible = false` hasta que esté completo. Necesita `studio` y
`edits`; `events`, `flow` y `graphics` son opcionales. Estado: `development`.

Este documento recoge la fase 0 (auditoría), el plan que David aprobó y lo que ya está hecho. Incluye también la
parte de FOOD STUDIO que comparte motores con este workspace y con PRODUCT STUDIO.

## 1. Decisiones aprobadas

- **Staging 2D con recursos reales, sin IA generativa en la v1.** Un mueble es una capa de imagen de Edits con
  sombra de contacto y la luz de la escena. Una imagen así es `composite` y lleva el aviso
  `STAGING_DISCLOSURE` al entregarla. La IA generativa (local o en la nube) queda para más adelante; su tipo
  `generative` y su aviso ya existen en el modelo.
- **Datos verificados.** Superficie, dormitorios, baños, precio y el resto salen solo del cliente o de un
  documento, con su fuente. Lo que falta se deja en blanco, nunca como un 0 inventado. Nada se deduce de las
  fotos y nada se inventa en fichas ni en descripciones.
- **Cadena de procedencia.** Cada resultado guarda de qué fichas sale (`derived_from`), qué operación se hizo y
  con qué ajustes (`process`), y el tipo de cambio:
  - `original`
  - `photo`: corrección fotográfica (HDR, perspectiva, color)
  - `composite`: staging o cielo
  - `generative`

  El tipo más fuerte se contagia: lo que sale de un staging sigue siendo una composición.
- **Los originales nunca se tocan.** Las fotos se enlazan por referencia (`flow_assets`) y los resultados van a
  `inmobiliaria/proyectos/<id>/resultados/` con un nombre que nunca pisa otro archivo.

## 2. Auditoría (fase 0)

- **Qué hay en el repositorio.** Events tiene el revelado uniforme por sesión, los DCP y `detect_tilt`. Studio
  tiene revelado no destructivo, máscaras, cielo, Volver a iluminar y Borrar neblina. Edits tiene capas,
  transformación libre (`quad`), corrector y relleno. Además:
  - profundidad aproximada de `bokeh`
  - CLIP para la escena (solo el codificador de imagen y los textos ya calculados: las estancias necesitarían
    añadir sus textos con una herramienta)
  - dHash para gemelas
  - `flow_share` y Drive para galerías
  - Graphics y Flow para fichas y folletos
  - `production` para imprenta
- **Qué faltaba.** HDR de horquillados, corrección de lente y perspectiva de arquitectura, apilado de enfoque,
  segmentación de interiores (paredes, suelo, ventanas), IA generativa local y medir distancias en planos.
- **Riesgos.**
  - El staging generativo exige GPU o la nube.
  - `lensfun` es LGPL y Smart App Control podría bloquear su DLL; por eso la lente es un modelo propio (k1).
  - Licencias de modelos: Depth Anything V2 Small es Apache-2.0; SegFormer ADE20K no permite uso comercial.
  - Memoria al fusionar varios RAW de 26 MP: los fotogramas se cargan de uno en uno (`frames` perezosos).

## 3. Arquitectura

```
realestate/model.py     propiedad .pfproperty (sin Qt)
realestate/store.py     ProjectStore en %APPDATA%\PhootFlow\inmobiliaria + resultados, duplicar
realestate/process.py   pegamento: carga lineal, HDR y perspectiva sobre fichas, sesión de Events
realestate/workspace.py registro (WS-REAL-ESTATE, workspace.real-estate.access)
realestate/view.py      RealEstateView: Panel, Propiedad, Fotografías, HDR, Perspectiva
perspective.py          motor compartido de perspectiva y lente (sin Qt)
stack.py                motor compartido de varias tomas: HDR y apilado de enfoque (sin Qt)
```

`perspective.py` y `stack.py` están en la raíz porque no son de este workspace: los usarán Studio, Events,
PRODUCT y FOOD. En `workspaces/engines.py` aparecen como `perspective` y `hdr_merge` (ambos `exists`).

### 3.1 Propiedad (`.pfproperty`)

- **Ficha:** tipo (`TYPES`), estado comercial (`STATUSES`, de captación a retirada), dirección, datos
  verificados `FACTS` con su fuente, características, cliente {nombre, agencia, notas}. No es un CRM.
- **Fichas de archivo** (`items`): foto, vídeo, plano o documento, con estancia (`ROOMS`), tipo de cambio,
  procedencia, valoración y notas. También guarda las sesiones de Events enlazadas (`photo_sessions`).
- **Huecos ya previstos:** galerías y entregas.
- **Historial** limitado a `HISTORY_MAX` entradas.
- **Quitar una ficha** no borra el archivo. Lo que salió de ella anota el origen perdido (`lost_sources`).

### 3.2 Perspectiva (`perspective.py`)

- **Modelo.** Una cámara virtual que gira sobre su centro: H = K·R·K⁻¹, donde el cabeceo corrige las
  verticales, la guiñada las horizontales y el balanceo endereza. La focal sale del equivalente a 35 mm de los
  EXIF; sin EXIF se usan 24 mm. A eso se suman:
  - distorsión radial k1 (inversa por Newton)
  - aspecto ±50 %
  - escala
  - recorte: el mayor rectángulo sin bordes vacíos (`auto`), libre o ninguno
- **Automático.** Segmentos con Canny + HoughLinesP y búsqueda en rejilla de 2° → 0,5° → 0,1° con coste
  acotado. Hay tres modos:
  - `level`: solo endereza, por regresión robusta del balanceo
  - `vertical`
  - `full`: también las horizontales

  Además hay un modo guiado con líneas que dibuja el usuario.
- **Aviso de proporciones.** `proportion_report` mide el estiramiento local (jacobiano en una rejilla de 7×7) y
  avisa a partir de 1,2. Con 12° de cabeceo el estiramiento es de unos 1,19.

### 3.3 HDR y apilado de enfoque (`stack.py`)

1. **Agrupar las series.** `shot` + `group_brackets`: tomas que distan ≤ 3 s entre sí y con exposiciones
   distintas (≥ 0,3 EV). Sin hora en los EXIF no se agrupa nada.
2. **Alinear.** Correlación de fase sobre gradientes y luego homografía ECC a 800 px. Si no mejora la
   correlación de gradientes, se queda como estaba.
3. **Fusionar la radiancia.** Pesos por buena exposición y antifantasmas donde las dos tomas son fiables.
   - La relación de exposición se **mide**.
   - Con EXIF manda el EXIF si la medida se aleja más de 1 EV.
   - Sin EXIF manda la medida.
4. **Mapear tonos.**
   - «Natural»: log con filtro guiado, al estilo Durand.
   - «Fusión»: Mertens sobre tomas sintéticas sacadas de la radiancia ya alineada.
5. **Apilar el enfoque.** Mezcla piramidal de laplacianas con pesos de nitidez.
6. **Guardar.** TIFF sRGB de 16 bits que nunca pisa otro archivo.

## 4. Fase 1 — hecha

- Gestión de propiedades: nueva, abrir `.pfproperty`, duplicar (las rutas de dentro del proyecto pasan a la
  copia), versiones con nombre, papelera y recuperación de cambios sin guardar.
- Ficha con datos verificados. Un valor que no es un número no borra el que había.
- Fotografías:
  - añadir archivos o enlazar una sesión de Events
  - estancia, aviso del tipo de cambio y originales de cada resultado
  - volver a enlazar y quitar
  - abrir en Studio o Edits (`Shell.open_from_flow`)
- HDR: series detectadas o las fotos elegidas, ajustes, vista previa en un hilo y fusión a tamaño completo.
- Perspectiva:
  - automática en tres modos («Enderezar» solo cambia el giro)
  - guiada con líneas
  - reguladores, recorte y antes/después
  - aviso de proporciones
  - guardar a tamaño completo
- Pruebas: `tests/test_realestate.py`, con imágenes sintéticas.

## 4 bis. Fase 2 — hecha (selección y control de calidad)

- **Decisión por foto** (`pick`): elegida, descartada o sin decidir. Descartar solo la aparta de la entrega; el
  archivo no se mueve ni se borra. Las propiedades guardadas antes con `selected` se leen como elegidas.
- **`realestate/qc.py`** (sin Qt) mide cada foto original una vez, a 900 px, y guarda la medida en `item["qc"]`
  con la firma del archivo: si el archivo cambia, se vuelve a medir. Mide:
  - nitidez (`engine.sharpness`), juzgada como en Events: blanda si queda por debajo del 55 % de la mediana de la
    sesión o de un mínimo absoluto;
  - luces quemadas y sombras;
  - giro y verticales con `perspective.auto`;
  - lado corto (los RAW no se miran: traen el sensor entero);
  - dHash.
- **Avisos** (`issues`): blanda, torcida, verticales que caen, quemada, muy oscura, poca resolución y gemela. Los
  orígenes de un HDR no se avisan por exposición ni cuentan como gemelas. Torcida y verticales llevan a
  Perspectiva; quemada, a HDR.
- **Propuesta** (`suggest_picks`): descarta las gemelas peores y las blandas y elige el resto, solo entre las fotos
  sin decidir. Lo decidido a mano no se toca.
- **Lista de tomas por tipo de inmueble** (`assets/realestate/tomas.json`; las del usuario en
  `%APPDATA%\PhootFlow\inmobiliaria\tomas.json` mandan por tipo). `coverage` cuenta las elegidas por estancia,
  una vez por cadena de resultados. «Una por dormitorio» y «una por baño» toman el **dato verificado**; sin él se
  cuenta el mínimo y la página lo dice.
- **Estancia con la IA local** (`propose_rooms`): CLIP con textos de estancias precalculados
  (`assets/realestate/estancias_embeddings.npy`, que genera `tools/crear_embeddings_estancias.py`). Solo propone a
  partir del 45 % de probabilidad, nunca pisa una estancia puesta a mano y la deja marcada «?» (`room_auto`) hasta
  que alguien la confirma. Sin esos textos, el botón queda desactivado y lo explica. Los textos ya van incluidos (18 estancias, 16/12/2026): se calcularon con el codificador de texto
  **cuantizado** de Xenova (MIT). Comparados con los textos de Events, que se hicieron de otra forma, el coseno es de
  0,92–0,96 (mismo espacio). Para rehacerlos: `python tools/crear_embeddings_estancias.py` (descarga ≈66 MB a
  `%APPDATA%\PhootFlow\modelos\clip_texto` la primera vez; la app no los necesita).
- **Página «Selección»**: filtros, P / X / U para elegir, descartar o dejar sin decidir, avisos de la foto con
  «Arreglar en…», lista de tomas con lo que falta y «Analizar fotos» en un hilo sobre una copia del documento.

## 4 ter. Fase 3 — hecha (ventanas, color y cielo)

- **`scene_light.py`** (raíz, sin Qt, común; trabaja en sRGB lineal y nunca toca archivos):
  - `window_mask`: huecos quemados de un interior. Son zonas muy por encima de la sala (6 × la mediana, entre 0,35
    y 0,8), grandes (≥ 0,3 % de la foto) y compactas (≥ 35 % de su caja); una lámpara no entra. Se cierran los
    parteluces, se rellena por dentro y el borde se ajusta con un filtro guiado.
  - `window_pull`: con una **toma más oscura de la misma escena**, la vista se trae de ella (alineada con
    `stack.align`, llevada a una mediana de 0,25–0,8 según «Claridad de la ventana», con rodilla para no quemar):
    es luz real de la toma, así que el resultado es «Corrección fotográfica». Sin toma oscura no hay nada que
    recuperar: solo se suaviza el paso al blanco, y el informe lo dice.
  - `wall_neutral`: el tinte de la luz se mide en superficies lisas y poco saturadas (admite el de 2700 K,
    log(b/g) ≈ −0,45; los objetos de color pesan poco) y se quita **por zonas** (mapa suave a 512 px; donde no hay
    pared cerca, la media de la foto). No llega al 100 % (k = 0,95) y conserva el brillo. Ventanas excluidas.
  - `sky_mask` (el cielo sin IA de `masks._sky`) y `replace_sky` (degradados `SKIES` o una imagen; el brillo sigue
    al del cielo de la toma). `interior` lo hace todo en orden: ventanas → paredes → cielo.
- **`realestate/process.py`**:
  - `dark_candidates`: orígenes de un HDR (los más oscuros primero, por EXIF o por brillo medido) o el resto de su
    serie de horquillado. Sin serie, ninguna: nunca se mezclan escenas.
  - `lighting_preview` y `run_lighting`: TIFF de 16 bits nuevo, origen = la foto + la toma oscura usada.
  - `lighting_edit`: «composite» **solo si de verdad se cambió el cielo** (con su aviso `DISCLOSURE`); si no,
    «photo». Cuenta para el paso «HDR, perspectiva y luz» del flujo.
- **Página «Luz»** (`lighting` del catálogo, ahora `development`): foto (sin las descartadas), recuperar ventanas
  con «Vista de» (propone la toma más oscura), claridad, paredes neutras, cielo y cantidad, ver la original. Vista
  previa en un hilo con contador de generación; el aviso de composición se ve antes de guardar.
- Medido: 24 MP, ≈ 8 s (ventanas con alineado + paredes + cielo).
- Sin probar con fotos reales: los umbrales de ventana y de pared salen de escenas sintéticas.

## 5. Hoja de ruta

| Fase | Contenido |
|---|---|
| F1 | Propiedades, perspectiva y HDR ✓ |
| F2 | Selección y QC: gemelas por dHash, nitidez, horizonte, lista de tomas por tipo de inmueble, estancia propuesta (CLIP con textos de estancias) ✓ |
| F3 | Color y luz de interior: ventanas (máscara + `scene_light`), blanco de paredes, cielo exterior ✓ |
| F4 | Staging 2D: biblioteca de muebles con licencia, `scene_compose` (suelo en perspectiva, sombra de contacto, luz), aviso obligatorio |
| F5 | Planos: importar, calibrar escala, estancias con superficie **medida por el usuario** |
| F6 | Marketing: ficha y folleto en Graphics/Flow (`flow_merge` con los datos verificados), redes |
| F7 | Galería y entrega: `flow_share`/Drive, tamaños para portales, avisos de composición en el pie |
| F8 | Vídeo y recorrido: secuencias con Ken Burns, vertical para redes |
| F9 | IA generativa opcional (decisión aparte: local con GPU o nube, licencias, aviso `generative`) |

## 6. FOOD STUDIO: motores compartidos

FOOD aún no tiene código. Sus cuatro motores se diseñan para PRODUCT y REAL ESTATE a la vez:

- **Textura** (`texture_fx.py`): microcontraste por frecuencia, brillo especular controlado y vapor o humo
  como capa de partículas (a partir de `fx_engine`).
- **Enfoque y profundidad** (`depth_focus.py`): apilado de enfoque de `stack.py` (hecho) y profundidad con
  Depth Anything V2 Small (Apache-2.0, descarga con SHA-256 solo si se pide). Con ella, un desenfoque de
  apertura sobre `bokeh`.
- **Fondo y superficie** (`scene_compose.py`): fondo y mesa como capas de Edits, sombras de contacto y reflejos.
  Es el mismo motor que el staging de F4.
- **Iluminación** (`scene_light.py`, hecho en F3: ventanas, tinte por zonas y cielo): pendiente la luz de
  escena (dirección, temperatura, relleno) para Volver a iluminar de Edits y PRODUCT.

Siguen abiertas dos decisiones para David: con qué producto es compatible FOOD (¿PF-PHO?) y si se permite
descargar Depth Anything.
