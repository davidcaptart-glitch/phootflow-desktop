# PRODUCT STUDIO — auditoría y arquitectura

Specialized Workspace de fotografía y producción visual de producto. No es un entorno ni un producto comercial
propio: es una capa de flujo de trabajo sobre STUDIO, EDITS, GRAPHICS, FLOW (y FASHION para el 3D), igual que
TATTOO STUDIO (`docs/tattoo_studio_arquitectura.md`). Aprobado por David el 15/12/2026 con las 7 decisiones
recomendadas (§4).

## 1. Qué se reutiliza (auditoría, fase 0)

| Necesidad | Qué existe | Estado |
|---|---|---|
| Registro de workspace | `workspaces/registry.py` (`Workspace`, `access`, puerta única `Shell.switch("ws:<id>")`) | listo |
| Proyectos con versiones | `workspaces/project_store.ProjectStore` (común a los workspaces) | listo |
| Recursos por referencia | `flow_assets` (id por ruta, vínculos ok/modified/missing, dHash, colecciones, marcas) | listo |
| Revelado, color, nitidez, ruido, perspectiva, lente | STUDIO (`studio_engine.render`, `dcp`, `cropview`, Geometría) | listo (se abre con `Shell.open_from_flow`) |
| Capas, máscaras, transformación libre, efectos, grupos | EDITS (`edits_engine`, `Compositor`, `new_canvas`) | **motor de composición fotográfica** |
| Volver a iluminar | `edits_adjust.relight` (un foco, relieve por luminancia) | ampliar a varias fuentes |
| Rayos, partículas, destellos, efectos | capa `rays`, `fx_engine` | listo para la biblioteca de elementos |
| Armonizar | `edits_engine.harmonize` (Lab) | listo |
| Quitar fondo | `graphics_engine.remove_background` (liso / persona MediaPipe / GrabCut), `edits_engine.subject_alpha` | **falta un modelo de objeto saliente** |
| Saliencia y proporciones | `smartcrop.saliency`, `SC.plan`, `RATIOS` | listo |
| Profundidad | `bokeh.depth_map` (heurístico) | falta modelo (opcional, fase 4) |
| Texto, precios, plantillas, marca | GRAPHICS (`G.reflow`, efectos de texto, `marca.json`) | listo |
| Catálogos y fichas | FLOW (`flow_merge` CSV/XLSX, historias, maestras, `production.preflight`, PDF) | listo |
| Entrega web/redes | `flow_render.DELIVERY`, `export_formats` | perfiles fijos → configurables |
| 3D con luz real | `fashion_gl.SceneRenderer`/`OffscreenRenderer` (sombras PCF, fondo curvo, GOBOS, ACES) | generalizar (fase 7) |
| Trabajos de IA | `ai_core/jobs.py`, patrón proveedor + perfiles de `ai_core/vectorize` | listo como estructura |
| Licencias | `derechos.py` (`GRANTS`, `CATALOGO_V1`, `compatibles`), `entitlements` | se añade una fila al validar |

No existen (y no se dan por hechos): Automation Engine (solo el `Worker` de Events y `ai_core.jobs`), BRAND
STUDIO (marcas en Graphics y `flow_assets.new_brand`), gestión de color más allá de etiquetar sRGB e ICC en
producción, un Document Engine común (Flow y Graphics), IA generativa de imágenes, importadores 3D, mockups y nada
específico de producto o ecommerce.

## 2. Arquitectura

- **`product/`** (como `tattoo/`): `model.py` (proyecto `.pfproduct`), `store.py` (sobre `ProjectStore`),
  `profiles.py` (perfiles de categoría), `workspace.py` (registro) y `view.py` (`ProductView`).
- **Fotos en una carpeta elegida por el usuario** (decisión 5): `doc["folder"]`; las importadas se copian a
  `<carpeta>/Originales/<producto>/` (el original no se toca). Así STUDIO y EDITS guardan sus ajustes en
  `<carpeta>/Originales/<producto>/.phootflow/` como siempre. El `.pfproduct`, sus versiones y la papelera, en
  `%APPDATA%\PhootFlow\product\` con el almacén común de los workspaces. Eliminar un proyecto no toca las fotos.
- **Producto**: nombre, SKU, categoría (perfil), atributos, variantes e imágenes. Cada imagen lleva su ficha de
  `flow_assets`, un **papel** (principal, secundaria, detalle, escala, uso, comparativa, características,
  promocional, referencia), la variante, el ángulo y un **origen** (`photo`, `edited`, `generated`, `render3d`,
  `approx3d`): lo generado nunca pasa por documental.
- **Perfiles de categoría como datos** (`assets/product/categorias.json`; los del usuario en
  `%APPDATA%\PhootFlow\product\categorias\<id>.json` mandan por id): requisitos de imagen, proporciones, tomas
  recomendadas, escenas, luces, perfiles de exportación y reglas de preflight. Sin código por categoría.
- **Escena = documento de EDITS** (`new_canvas`) con capas nuevas en el mismo `Compositor` (fases 3–4): `backdrop`
  (sólido, degradado, estudio, superficie, imagen, placa 3D) con plano de suelo; producto como capa de imagen con su
  alfa y efectos `contact`, `cast` y `reflect`; **una luz de escena común** (`doc["light"]`) que siguen sombras,
  fondo, rim y relight; relight con varias fuentes dentro de la máscara del producto, rotulado «iluminación
  simulada 2D»; presets creativos como JSON que crean fondo + luces + elementos + colocación.
- **Fidelidad**: la capa del producto está bloqueada para la IA (lo generado va detrás o alrededor) y el preflight
  compara la zona del producto con el original.
- **Ecommerce**: perfiles de exportación configurables (Shopify/WooCommerce/Amazon como plantillas «orientativas»),
  proporciones con `SC.plan` sobre el alfa, `export_formats`. Preflight con las incidencias de `production`.
- **Catálogos**: los productos se pasan como tabla a `flow_merge` sobre plantillas de Graphics y Flow.

## 3. Licencias

Fila `WS-PRODUCT` con `workspace.product.access`, **no vendible**: opcional en PF-PHO e incluido en PF-ALL; PF-CRV
por evaluar (no está). Es el mismo trato que CELEBRATION, DTF, NIGHTLIFE y SIGNAGE: el registro de workspaces exige
que un workspace con código tenga su derecho en el catálogo, así que el plan inicial de registrarlo «sin derecho»
no era posible. `requires=("studio", "edits")` (PF-PHO no incluye Graphics ni Flow; sus motores se usan para
renderizar porque los motores compartidos nunca se condicionan, y lo que se cierra son los botones de «abrir en
Graphics/Flow»). Migración 003 actualizada, sin desplegar.

## 4. Decisiones (aprobadas)

1. Recorte de objetos: BiRefNet-lite (MIT), IS-Net general (Apache-2.0) o U²-Netp (Apache-2.0); RMBG fuera (no
   comercial). Licencia y SHA-256 comprobados antes de integrarlo. Las transparencias reales piden retoque manual.
2. Profundidad: Depth Anything V2 Small (Apache-2.0; Base/Large no comerciales), opcional, fase 4.
3. Fondos v1 procedurales y 3D; la IA generativa irá detrás de un `SceneProvider` (proveedor y coste por decidir).
4. Licencias: §3.
5. Fotos en una carpeta de proyecto elegida por el usuario.
6. Almacén común: ya lo había hecho otra sesión (`workspaces/project_store.ProjectStore`) y se usa ese.
7. 3D: GLB/glTF y OBJ con lector propio sobre el renderer de Fashion generalizado; FBX fuera (convertir a GLB).

## 5. Roadmap

| Fase | Contenido | Criterios |
|---|---|---|
| 1. Gestión | workspace, `.pfproduct`, `ProjectStore`, perfiles de categoría, Panel y Productos, importar fotos, abrir en Studio/Edits | v1: 1, 2, 3, 10 |
| 2. Fotografía | flujos por tipo como presets de Studio, modelo de recorte de objeto, refinado de borde y pincel | v1: 4, 5 · ext: 1, 2 |
| 3. Escena | `backdrop` con suelo, sombras de contacto y proyectada, reflejo, luz común, fondos y elementos | v1: 6, 7 · ext: 3, 6–9 |
| 4. Iluminación | relight con varias fuentes, presets por categoría, presets creativos, profundidad opcional | ext: 4, 5 |
| 5. Ecommerce | perfiles de exportación, varias proporciones, lote, preflight con fidelidad | v1: 8, 9 · ext: 10 |
| 6. Variantes | comparativas, galerías, plantilla a varias | |
| 7. 3D | `SceneRenderer` generalizado, GLB/glTF/OBJ, materiales, placas 3D | |
| 8. Mockups y catálogos | `quad` + máscaras + 3D; catálogos y fichas con `flow_merge` | |
| 9. IA y automatización | `SceneProvider`, lotes auditables sobre `ai_core.jobs`, textos y clasificación | |

Riesgos: calidad del recorte en cristal y joyería; rendimiento del relight a resolución completa (por franjas).

## 6. Fase 1 (hecha)

- `product/model.py`: proyecto (`marca`, `cliente`, `colección`, `categoría`, notas), productos (SKU, categoría,
  atributos, variantes, etiquetas, notas) e imágenes por referencia con papel, origen, variante y ángulo;
  `import_photos` copia a `Originales/<producto>/` sin pisar ni repetir; `rebase` si la carpeta se mueve; `edit_state` dice si la foto tiene ajustes de Studio o
  capas de Edits; `pipeline` con el estado real de cada paso (los de fases futuras, «no disponible»).
- `product/profiles.py` + `assets/product/categorias.json`: 20 categorías.
- `product/view.py`: Panel (datos del proyecto, pasos, proyectos recientes) y Productos (lista, ficha, atributos,
  variantes, imágenes con miniatura, abrir en Studio o Edits); Categorías (perfil de cada una, solo lectura).
- Pruebas: `tests/test_product.py`.

## 7. Fase 2 (hecha): flujos y recorte del producto

- **Flujos por tipo = ajustes de Studio** (`assets/product/flujos.json`, `product/workflows.py`): catálogo, fondo
  blanco, detalle, macro, publicitaria, lifestyle, premium y editorial, cada uno con unas pocas claves de
  `studio_engine.DEFAULTS` (las pruebas lo comprueban). `apply` escribe solo esas claves en el archivo de Studio de la
  foto y devuelve lo anterior; `restore` lo deshace. No duplica Studio: la foto se afina allí. En la ficha de la
  foto: «Flujo» (por defecto, el primero de la categoría) + «Aplicar en Studio» (pide confirmación si ya tenía
  revelado) y deshacer en la sesión; `im["workflow"]` recuerda cuál.
- **Recorte** (`product/cutout.py`, sin Qt): máscara de partida con **IS-Net general** (Apache-2.0, ONNX de las
  releases de rembg, 179 MB con SHA-256; se descarga solo si se pide) o, sin IA, el quitar fondo de Graphics
  (`G.remove_background`: color del fondo de estudio o GrabCut). Caché de la máscara en `.phootflow/product/mascaras/`
  junto a la foto (por tamaño y fecha). Refinado `refine`: borde con el filtro guiado de `bokeh.subject_alpha`,
  objeto principal (piezas ≥ 5 % se conservan), tapar motas (`bokeh.fill_enclosed`, ≤ 0,3 %), suavizar, crecer o
  encoger y difuminar, en px a 1000 px de lado largo. Pincel añadir/quitar en coordenadas 0..1 (`im["cutout"]`,
  `PM.clean_cutout`).
- **Fidelidad**: el recorte solo da la transparencia; el color de cada píxel visible es el de la foto (prueba
  `test_save_derived_never_touches_original`). Cristal y líquidos: a mano.
- **Resultados derivados**: `cutout.save` escribe `<carpeta>/Recortes/<producto>/<foto>-recorte.png` y/o
  `-fondo-blanco.jpg` y los registra con `PM.add_derived` (`derived_from`, `process="cutout"`, origen «editada»;
  rehacer reutiliza la ficha y el archivo). Nunca escribe en `Originales/`; un resultado no se vuelve a recortar.
  En el progreso del proyecto los resultados no cuentan como fotos.
- **Página «Recorte»** (`product/cutout_ui.py`, kit común): producto y foto, vista previa sobre cuadros o blanco,
  antes/después, pincel con tamaño, ajustes y «Guardar recorte» (PNG y/o JPG). Cálculo en un hilo con contador de
  generación; la vista previa nunca pregunta: sin el modelo enseña la foto y «Descargar el modelo…».
- Pendiente para la fase 3 (escenas): sombra de contacto y fondos; el catálogo mantiene «Escenas y fondos» como
  planificado. Pruebas en `tests/test_product_cutout.py`.

## 8. Fase 3 (hecha): escena del producto

- **Motor propio sin Qt** (`product/scene.py`), no un documento de Edits: la escena se calcula a partir del recorte
  PNG y se guarda como **imagen derivada** del recorte (`process="scene"`) en `<carpeta>/Escenas/<producto>/
  <recorte>-escena.png`. Esa imagen se abre en Edits para retocarla. Así no se tocan `edits_engine` ni el
  `Compositor` (los comparten otros módulos) y la escena no se mezcla con la edición de la foto. Pasar la escena a
  capas de Edits (`backdrop`, `contact`, `cast`, `reflect`) queda para cuando la luz común la usen también el relight
  y el 3D (fases 4 y 7).
- **Fondo**: el motor común `backdrops.py` (de PORTRAIT: papel, degradado, foco, pintado, liso; procedurales, sin IA)
  y «Blanco puro» para tienda online. Proporciones 1:1, 4:5, 3:4, 2:3, 4:3 y 16:9.
- **Una luz de escena** (`azimuth`, `elevation`, `softness`, `intensity`) que siguen el fondo (más claro del lado de
  la luz) y la sombra proyectada: la silueta se proyecta en el suelo opuesta a la luz, más larga cuanto más baja
  (`MAX_SHADOW` = 2,5 altos), aplastada por la perspectiva del suelo (`PERSPECTIVE`) y cada vez más difusa y clara
  lejos de la base. Sombra de contacto con `backdrops.contact_shadow`. Reflejo = la silueta volteada bajo la base,
  que se desvanece (`reflect`, `reflect_fade`).
- **Fidelidad**: el producto se coloca a su tamaño, **sin remuestrear**, y se compone encima de todo con su alfa; el
  lienzo sale de `scale` (alto del producto en el encuadre) y la proporción. `fidelity` mide la diferencia en la zona
  opaca del producto y `save` no guarda si no es 0 (PNG sin pérdida; el JPG de la tienda es de la fase 5). Ajustes
  saneados con `clean` y guardados en el recorte (`im["scene"]`) para rehacerla: rehacer reutiliza archivo y ficha.
- **Página «Escena»** (`product/scene_ui.py`, kit común): producto y recorte, vista previa con el recorte reducido
  (y el tamaño real que saldrá), fondo, proporción, tamaño, posición, suelo, luz, sombras y reflejo; «Guardar escena»
  y «Abrir en Edits». En la ficha de un recorte, «Poner en escena». Catálogo: «Escenas y fondos» en desarrollo.
- **Pendiente (fase 4)**: los «elementos» de escena (podios, atrezo, rayos y partículas de `fx_engine`) llegan con
  los presets creativos que crean fondo + luces + elementos + colocación; el relight del propio producto también.
- Pruebas en `tests/test_product_scene.py`.

## 9. Fase 5 (hecha): fotos para tiendas (D-332) y luz a prueba

- **Perfiles de tienda como datos** (`assets/product/tiendas.json`; los tuyos en `%APPDATA%\PhootFlow\product\tiendas\
  <id>.json`, mandan por id): Amazon, Shopify, WooCommerce, Etsy, eBay, Instagram y «Portada de la web», cada uno con
  su **página oficial** (`url`), la **fecha** en que se comprobó (`checked`, 23-12-2026) y `verified` = lo confirmado
  en esa página. Lo demás se ve «sin comprobar» en la tarjeta y en la revisión (`shop.unverified`/`checked_text`).
  Amazon entera sin comprobar: su página de requisitos pide iniciar sesión en Seller Central. WooCommerce: la medida
  la decide el tema. Instagram: el ancho (1080) sí; la proporción 4:5, no en esa página.
- **Motor** `product/shop.py` (sin Qt): `sources` = qué foto va en cada papel (principal = recorte sobre blanco puro
  con el relleno de la categoría; secundaria y promocional = las escenas rehechas en la proporción de la tienda;
  detalle = la foto). `plan` = producto × tienda × papel (varias tiendas y proporciones a la vez). `make` reduce al lado
  largo de la tienda y **nunca amplía**. `review`: tamaño (aviso), blanco puro en las esquinas, cuánto ocupa contra la
  categoría, producto cortado por el cuadro y **fidelidad** con el recorte reducido igual (estos dos **impiden
  guardar**). Guardado en `<carpeta>/Tienda/<tienda>/<SKU>_<papel>.jpg` (sRGB, `jpeg_out`), apuntado en
  `.phootflow_tienda.json`; **nunca pisa lo que no hizo PhootFlow** («-2»). `Batch` = lote con cancelar y reanudar,
  `outdated` = lo guardado cuya foto, recorte o escena cambió (se avisa, nada se rehace solo), `csv_rows`/`write_csv`.
  **Nada se sube** a ninguna tienda.
- **Página «Tienda»** (`product/shop_ui.py`, lámina «ProductLuzTienda» vistas 4–6): tiendas y fotos, revisión una a
  una («Guardar las N» guarda solo las que se pueden), todos los productos (lote con Parar/Seguir, «Rehacer / Dejarlos»,
  «Lista en CSV…», «Abrir la carpeta», «Catálogo en FLOW»). Catálogo: «Recursos para tienda online» en desarrollo.
- **Escenas preparadas** (`scene.PREPARED`: Natural, Minimal, Beauty, Lujo, Corporativo; `prepared`): solo fondo,
  luz, sombras y reflejo de la escena de siempre; selector en la página «Escena».
- **Luz, solo como prueba** (sin sección en la ventana): `python tools/medir_luz_producto.py [--isnet] [--guardar
  CARPETA] [--fotos CARPETA]`. Fotos sintéticas con su verdad: caja mate, botella brillante, vaso de cristal, planta,
  taza blanca y anillo. Medido el 23-12-2026 (recorte clásico / IS-Net, IoU): caja 100/80, botella 100/100, **vaso
  0/26** (IS-Net lo deja opaco con el fondo viejo dentro), planta 97/98, taza blanca 91/98, anillo 49/100; la sombra
  cae siempre al lado contrario de la luz y el producto sale igual (fidelidad 0). La escena **no vuelve a iluminar el
  producto**: si la foto tiene la luz por un lado y la escena por el otro, se nota (el guion lo dice).

## 10. Variantes y catálogo (fases 6 y 8): lo hecho sin lámina nueva

- «Plantilla a varias»: `product/catalog.apply_scene` = la escena en el recorte principal de cada producto (botón
  «Usar en todos» de la página Escena; los que no tienen recorte se dicen).
- Catálogo en FLOW: `catalog.build` = documento de FLOW A4 con 2 × 2 productos por página por «Combinar datos» sobre
  `products_table` (foto = la principal de la tienda, si no el recorte, si no la foto); se abre en FLOW. Necesita
  QApplication, como todo FLOW.
- **Pendiente (lámina o decisión)**: comparativas de variantes (imagen lado a lado: composición y textos), galerías
  (¿por `flow_share` como PORTRAIT, sin exigir FLOW?), fichas de producto con más campos, las secciones «Variantes» y
  «Mockups y catálogos» de la ventana, y el relight (fase 4) para que la luz de la escena ilumine el producto.

## 11. Cierre (26-12-2026)

Repaso entero en `docs/product_cierre.md`; prueba en `tests/test_product_recorrido.py`.

- `cutout.load` = la foto con lo hecho en Studio y Edits (también para COMIDA); `cutout.look` = su huella; `im["made_from"]` =
  la huella con la que se hizo un recorte o una escena; `cutout.stale`, `cutout.pending`.
- Tienda: `shop._here` busca lo apuntado en la carpeta de ahora si el proyecto se movió; `shop.keep` guarda y apunta en el acto;
  `_change` = todo cambio del apunte, con candado (la ventana y el lote a la vez). Una escena retocada en Edits es
  `kind="retouched"`: sin comparar con el recorte.
- `product/work.py` (`WorkMixin`): `work(texto, trabajos, fn)` en otro hilo con progreso y «Parar»; `background` = lo mismo sin ocupar la ventana (`WorkBar`; `PM.put_derived` lo apunta); `folder_ok` antes de escribir.
