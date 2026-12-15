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
