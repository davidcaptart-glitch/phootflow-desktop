# BRAND STUDIO — Auditoría (fase 0) y propuesta técnica

Specialized Workspace de identidad y gestión de marca. Este documento es la **primera entrega** del encargo: no se ha
tocado código. Auditoría hecha sobre el repo el 15/12/2026 (rama `main`, `0cc63b8` + trabajo sin commit de Fashion y
Vector, que no afecta a la marca).

Convención: **[H]** = hecho comprobado en el código (con su archivo y función); **[P]** = propuesta; **[D]** =
decisión que corresponde a David.

---

## 1. Auditoría del BRAND existente

### 1.1 Dónde vive hoy la marca [H]

Hay **tres representaciones de la marca** y **dos funciones de aplicar**, sin enlace entre ellas (ya lo señalaba
`docs/hoja_de_ruta/H0-H2_auditoria_arquitectura_matriz.md` §A.4 y §B.4; se confirma):

| # | Dónde | Formato | Contenido | Quién la usa |
|---|---|---|---|---|
| 1 | **Kit de Graphics** — `%APPDATA%\PhootFlow\diseños\marca.json` (`graphics_engine.load_brand/save_brand`, `brand_path`) | `{"colors", "title_font", "body_font", "logos": [rutas], "palettes": [{"name", "colors"}]}` | Uno solo por equipo (no hay varias marcas) | Graphics: pestaña «Marca» (`GraphicsView._build_brand`), colores de la marca primero en todos los selectores (`graphics.py` ~335–383), fuentes de la marca en los textos nuevos (`graphics.py` ~4237), paletas aplicables con `M.style_from_palette` (`apply_palette`), logos arrastrables al lienzo |
| 2 | **Marcas de la biblioteca de Flow** — `flow\biblioteca.json` → `"brands": [...]` (`flow_assets.Library.brands/brand/save_brand/delete_brand`, `new_brand`) | `{"id", "name", "logos": [ids de recurso], "colors", "fonts": {"title", "body"}, "icons", "patterns", "notes", "created"}` | Varias marcas; logos **por referencia** a recursos de la biblioteca | Flow: `BrandDialog` (`flow.py` ~3494), «Desde el kit de Graphics» (`brand_from_graphics`: **copia**, no enlace), paleta de la marca en el `QColorDialog` (`flow.py` ~2429) |
| 3 | **Copia incrustada en cada `.pfflow`** — `doc["brand"]` | `{"id", "name", "colors", "fonts"}` | La marca tal como se aplicó | `FM.apply_brand` la escribe; `FlowView.refresh_brand` la muestra |

Funciones de aplicar:

- `graphics_engine.apply_brand(d, kit)` — solo fuentes; título = texto ≥ 6 % del lado menor (heurística de tamaño).
- `flow_model.apply_brand(doc, brand, pages, fonts, recolor)` — fuentes por **papel** del texto (`text_role`:
  `el["role"]` o heurística), colores al más cercano de la paleta (`nearest_color`, «redmean»), respeta fotos,
  recursos enlazados, capas técnicas y transparentes, y propaga a estilos de párrafo e historias. Deshacer con
  `commit`. Pruebas: `tests/test_flow_compose.py::BrandTest`, `tests/test_flow_text.py`, `tests/test_all.py`
  (Graphics), `tests/test_graphics_canva.py::BrandTest`.

Consecuencias comprobadas:
- Cambiar un logo o un color en Graphics **no llega** a Flow (la marca de Flow es una copia hecha una vez).
- Un diseño de Graphics **no guarda qué marca usa** (no hay `brand` en el JSON del diseño).
- **Vector** no conoce la marca: solo tiene `doc["swatches"]` por documento (`vector_model`, panel Muestras de
  `vector_studio`). **Fashion** tampoco: `fashion_design.import_asset` **copia** el arte a `fashion\recursos`.
- Las «notas de uso» de la marca de Flow son texto libre: no hay reglas evaluables.

### 1.2 Piezas comunes que ya existen y sirven a BRAND [H]

| Motor del encargo | Qué hay de verdad | Dónde | Grado para BRAND |
|---|---|---|---|
| Asset Management | Biblioteca por referencia, ids por ruta, `tags`, `favorite`, `rating`, `meta` libre (`set_meta`), colecciones anidadas, carpetas inteligentes, duplicados, vínculos ok/modified/missing, `place`/`relink`/`embed` | `flow_assets.py` | Bueno. Sin estado de aprobación, versión, idioma ni marca dueña del recurso. Hay **otros tres almacenes** fuera: «Subidos» de Graphics (`diseños\subidos`, `enlaces.json`), `vectores\recursos`, `fashion\recursos` |
| Document Engine | Documento multipágina `.pfflow` con maestras, dobles páginas, columnas, numeración, historias enlazadas con estilos de párrafo/carácter, texto alrededor de objetos, combinar datos (`{{Campo}}`, `el["field"]`), conectores de diagrama, presentación | `flow_model.py`, `flow_text.py`, `flow_merge.py`, `flow_render.py`, `flow.py` | **Muy bueno**: es el motor del manual de marca |
| Proyectos / almacén | Escritura atómica, autoguardado aparte, recuperación, versiones (`snapshot`, `versions`, `restore_version`) | `flow_store.py` (también `tattoo/store.py` con el mismo patrón) | Bueno; reutilizable para el archivo de marca |
| Export / imprenta | PDF de imprenta con TrimBox/BleedBox, PDF técnico, SVG/EPS/DXF, TIFF/JPEG con ICC CMYK (LittleCMS), paquete ZIP; formatos raster/vector comunes | `production.py`, `export_formats.py` | Muy bueno; `production` está **acoplado al documento de Flow** (sirve, porque el manual será un `.pfflow`) |
| Quality Control / Preflight | `production.preflight(doc, profile, cache)` → incidencias `{level: error/warning/info, code, msg, page, el}`; no modifica el diseño; `summary`, `report_text` | `production.py` | El formato de incidencia es justo el que pide la Consistency Engine |
| Color Management | ICC CMYK real **solo para raster** (`save_icc_raster`, `icc_info`); CMYK «simple» sin perfil en vectores (`export_formats.rgb_to_cmyk`); `nearest_color` | `production.py`, `export_formats.py`, `flow_model.py` | Básico en diseño: no hay espacio de trabajo, prueba en pantalla ni conversión de un color suelto con perfil. **No hay Pantone** (y no debe haber tablas sin licencia) |
| Typography Engine | Catálogo Fontsource + Fontshare, «Mías» con licencia (`licencias.json`: libre/personal/?), instalar por usuario, aviso al exportar con fuente «personal» | `graphics_online.py` | Bueno, pero **dentro de Graphics**; `production.installed_fonts` para el preflight |
| Design System | `theme.py`, `ui.py` (chips, `SideSheet`, `CommandPalette`), `icons.py` | — | Bueno |
| Rendering | Graphics `paint_element`; Vector `vector_render`; Flow `flow_render` (pinta Vector/SVG/diseños de Graphics como vectores) | — | Suficiente para miniaturas y hojas del manual |
| AI Core | Cola de trabajos (`ai_core/jobs.py`) y vectorización (solo proveedor «Clásico») | `ai_core/` | Arquitectura lista; **ninguna IA generativa ni de lenguaje** en el producto |
| Surface Mapping (mockups) | **No existe** como motor: piezas sueltas (`quad` de Edits, patrón↔malla de Fashion, texto curvo de Graphics). `warp` común pendiente (hoja de ruta H5-b) | — | 0 % para mockups de foto; Fashion sirve para prendas 3D |
| 3D | `fashion_gl` (visor OpenGL, `OffscreenRenderer`) | Fashion | Solo prendas |
| Compartir / revisión | GALLERY y REVIEW por Google Drive: carpeta con enlace para comentar, veredictos, responder/resolver, `unshare` | `flow_share.py`, `drive.py` | Base del futuro portal; sin probar con cuenta real |
| Workspaces | Registro `workspaces/registry.py` (`Workspace`, `register`, `access`), puerta única en `Shell.switch` con `_entitlements()`, `Shell.borrow_view/return_views` (Tattoo presta la `VectorView`) | `workspaces/`, `app.py`, `tattoo/` | **Hecho y probado** con TATTOO: es la plantilla de BRAND |
| Licencias | Catálogo versionado con workspaces como filas (`WS-TATTOO`), `workspace_offer`, `compatibles`, `resolve`, token v2; paridad con `derechos.ts` | `derechos.py`, `entitlements.py`, `servidor_licencias/` | Hecho; migración 003 y función **sin desplegar**. **No hay cuotas numéricas** (nº de marcas, colaboradores, almacenamiento) |
| Usuarios / organizaciones | Licencia por clave + huella del equipo; sin usuarios ni organizaciones (aplazado en `modelo_comercial.md` §3.6) | `license.py` | 0 % para permisos por marca |
| ACADEMY | Fichas con `workspaces`, `actions`, `recipes` (lista; recetas reproducibles en la entrega C1); categoría **`branding`** ya en `assets/academy/categorias.json` | `academy/` | Listo para enlazar |

### 1.3 Funcionalidades: implementadas, parciales e inexistentes

**Implementadas [H]**
- Varias marcas con nombre, paleta, fuente de títulos y de texto, logos por referencia y notas (Flow).
- Kit de marca de Graphics con paletas con nombre, logos arrastrables, colores de marca en los selectores, fuentes
  de la marca en textos nuevos.
- Aplicar marca a un documento (fuentes por papel, recolorear a la paleta, por página, deshacer) en Flow; solo
  fuentes en Graphics.
- Diseño de logotipos con herramientas profesionales **en Vector** (nodos, Bézier, Buscatrazos, degradados, texto a
  contornos, simetría, SVG) y en Graphics (pluma, nodos, Buscatrazos, texto curvo, vectorizar).
- Manuales posibles «a mano» como documento de Flow, PDF de imprenta, preflight.
- Biblioteca de recursos por referencia con colecciones y vínculos que detectan cambios en el archivo.
- Compartir y recoger aprobaciones por Drive (GALLERY/REVIEW).
- Puerta de workspaces y catálogo comercial con workspaces.

**Parciales [H]**
- *Color System*: solo HEX; sin nombre, papel, CMYK, referencias, tintes, usos ni restricciones.
- *Typography System*: dos papeles (título/texto); sin jerarquía, pesos, tamaños, interlineado ni licencia ligada.
- *Logo Variations*: lista plana de logos sin tipo de variante, sin fondo de uso, sin tamaño mínimo ni área de
  protección.
- *Brand Guidelines*: el Document Engine existe, pero no hay generador, secciones ni campos ligados a la marca.
- *Brand Applications*: 47 plantillas de Graphics (papelería, redes, impresión…) sin vínculo con una marca.
- *Asset Management para marca*: falta marca dueña, estado (Draft→Archived), versión, idioma, campaña y licencia.
- *Detección de desactualizados*: existe a nivel de **archivo** (`link_status` modified) pero no a nivel de **marca**
  (cambió un color → qué documentos lo usan).
- *Brand Portal*: compartir por Drive existe para documentos de Flow, no para un «paquete de marca».

**Inexistentes [H]**
- Entidad de marca única con versión, relaciones (submarca, línea de producto) y reglas.
- Brand Voice.
- Visual Language (iconografía, patrones, fotografía…) más allá de las listas vacías `icons`/`patterns`.
- Logo Quality Control y Brand Consistency Engine (reglas configurables con severidad).
- Mockup Studio (no hay motor de warp/perspectiva; 3D solo para prendas).
- Marca en Vector y Fashion.
- Multi-brand con permisos, organizaciones y portal.
- Cuotas comerciales (nº de marcas, colaboradores, almacenamiento).
- IA de marca (conceptos, paletas, tipografías, redacción, revisión).

---

## 2. Componentes que se reutilizan (y lo que no se crea)

| Necesidad | Se reutiliza | No se crea |
|---|---|---|
| Diseñar logotipos y símbolos | `VectorView` prestada con `Shell.borrow_view` (como `tattoo/designer.py`), `.pfvector` como fuente del logo | Un editor de logos propio |
| Aplicaciones (papelería, redes, carteles) | Plantillas y lienzo de Graphics; documentos de Flow | Otro editor de páginas |
| Manual de marca | Documento `.pfflow`, `flow_text`, `flow_merge` (campos), maestras, `production.export_print_pdf` | Un segundo motor de documentos |
| Recursos | `flow_assets.Library` (ids por ruta, `meta`, colecciones, carpetas inteligentes, vínculos) | Una segunda biblioteca |
| Archivo de marca, versiones, recuperación | Patrón de `flow_store` / `tattoo/store.py` | Otro sistema de proyectos |
| Revisión de coherencia | Formato de incidencias y panel de `production.preflight` | Otro formato de avisos |
| CMYK de un color | LittleCMS de `production` (ImageCms) con el perfil ICC del fabricante; si no hay perfil, `export_formats.rgb_to_cmyk` marcado como aproximado | Tablas Pantone |
| Fuentes y licencias | `graphics_online` (catálogo, «Mías», `licencias.json`), `production.installed_fonts` | Un catálogo de fuentes propio |
| Compartir con terceros | `flow_share` + `drive.py` | Un servidor de portal (primera versión) |
| Acceso | `workspaces.registry`, `derechos`, `entitlements`, `Shell.switch` | Licencias paralelas |
| Formación | ACADEMY (`workspaces: ["brand"]`, categoría `branding`) | Un sistema de tutoriales propio |

---

## 3. Arquitectura objetivo [P]

Dos piezas, igual que la hoja de ruta propone para la «marca única» (H5-c):

```
brand_core/            SERVICIO COMÚN (sin Qt). La única fuente de verdad de la marca.
  model.py             esquema .pfbrand, normalize/validate, ids, relaciones, variantes de logo, reglas
  store.py             %APPDATA%\PhootFlow\marcas\<id>.pfbrand: atómico, autoguardado, versiones, recuperación,
                       papelera (patrón flow_store); índice ligero para listar
  color.py             hex ↔ RGB/HSL/OkLCh, tintes, contraste WCAG, CMYK con ICC o aproximado (con aviso)
  refs.py              quién usa la marca: documentos de Flow, diseños de Graphics, .pfvector, .pffashion
                       (registro de usos + comparación de la revisión aplicada con la actual)
  apply.py             aplicar marca: UNA implementación (sale de flow_model.apply_brand) con adaptadores
                       Flow / Graphics / Vector (swatches) / Fashion (colores de capa)
  check.py             Consistency Engine: reglas → incidencias con el formato de production._issue
  guidelines.py        generador del manual: secciones → páginas de un documento .pfflow
  migrate.py           kit de Graphics + brands de biblioteca.json → .pfbrand (una vez, sin borrar nada)

brand_studio/          SPECIALIZED WORKSPACE (interfaz; como tattoo/)
  workspace.py         register(Workspace(id="brand", grant=D.WS_BRAND_ACCESS, product="WS-BRAND", ...))
  view.py              BrandStudioView: selector de marca + navegación (Dashboard, Identidad, Logos, Sistema,
                       Manual, Aplicaciones, Recursos, Coherencia, Portal, Ajustes)
  logo_designer.py     banda de BRAND sobre la VectorView prestada (variante en edición, guías de construcción)
  ...                  un módulo Qt por sección; la lógica, siempre en brand_core
```

Regla de oro: **los entornos leen la marca de `brand_core`; el workspace solo la edita y la gestiona.** Graphics,
Flow, Vector y Fashion pueden **usar** marcas sin el derecho del workspace (los motores compartidos no se condicionan,
`modelo_comercial.md`); crear y gestionar el sistema de marca completo (manual, reglas, variantes, portal) es lo
que abre `workspace.brand.access`. [D] Confirmar este reparto (ver §10).

---

## 4. Modelo de datos [P]

Un archivo por marca, `marcas\<id>.pfbrand` (JSON, `format: "phootflow-brand"`, `version: 1`). Los recursos van
**por referencia** a `flow_assets` (ids de recurso); nunca se copian archivos.

```jsonc
{
  "format": "phootflow-brand", "version": 1,
  "id": "br3f9a…", "name": "Estudio Norte", "revision": 14,          // revision sube en cada cambio guardado
  "parent": null, "relation": "",            // submarca / línea de producto / marca relacionada: id del padre
  "org": "",                                 // reservado para organizaciones (sin uso hasta que existan)
  "status": "draft",                         // draft | in_review | approved | published | archived
  "identity": {"tagline": "", "description": "", "story": "", "mission": "", "vision": "",
               "values": [], "personality": []},
  "voice": {"tone": "", "messages": [], "terms": [], "prefer": [], "avoid": [], "boilerplate": ""},
  "logos": [{
      "id": "lg…", "asset": "a1b2…",          // recurso de la biblioteca (.pfvector, SVG, PNG…)
      "variant": "principal",                 // principal, secundario, horizontal, vertical, simbolo,
                                              // monocromo, positivo, negativo, simplificado, responsive
      "background": "light",                  // light | dark | any | color:<id>
      "min": {"mm": 15, "px": 80},            // tamaño mínimo (lo define la marca, no un valor universal)
      "clear_space": {"unit": "x", "value": 1.0, "ref": "x-height"},  // o %, mm
      "construction": [],                     // guías de construcción (líneas/círculos en coords del logo)
      "uses": ["web", "print"], "notes": ""
  }],
  "colors": [{
      "id": "c…", "name": "Azul Norte", "role": "primary",  // primary, secondary, complementary, neutral,
                                                            // support, functional
      "hex": "#1D3B8A", "cmyk": {"c": 100, "m": 80, "y": 0, "k": 10, "source": "icc:<perfil>|manual|aprox"},
      "refs": [{"system": "Pantone", "code": "…", "verified": false}],   // solo lo que escribe el usuario
      "tints": [80, 60, 40, 20], "uses": "", "restrictions": ""
  }],
  "typography": {"families": [{"id": "f…", "family": "Inter", "role": "primary", "weights": [400, 700],
                               "asset": "", "license": "libre|personal|comercial|?"}],
                 "hierarchy": [{"id": "h1", "family": "f…", "weight": 700, "size_pt": 32,
                                "leading": 1.15, "tracking": 0, "uses": "Títulos"}]},
  "visual": {"sections": [{"id": "iconografia", "text": "", "assets": [], "do": [], "dont": []}]},
  "rules": [{"id": "r…", "kind": "colors_only_palette", "params": {"tolerance_de": 3},
             "severity": "warning", "enabled": true}],
  "guidelines": [{"doc": "<ruta .pfflow>", "brand_revision": 12, "status": "approved"}],
  "applications": [{"id": "ap…", "kind": "business_card", "support": "print",
                    "target": {"module": "graphics|flow|vector|fashion|ws:signage", "path": "…"},
                    "brand_revision": 12, "status": "draft"}],
  "created": 0, "modified": 0
}
```

Conceptos del encargo → dónde quedan: Brand Entity = el archivo; Identity = `identity`; Logo System = `logos`; Color
= `colors`; Typography = `typography`; Guidelines = `guidelines` (documentos de Flow); Applications =
`applications` (documentos de otros entornos); Assets = recursos de `flow_assets` con `meta.brand`; Rules = `rules`;
Versions = `revision` + versiones de `store`; Permissions = `org` + estados (permisos reales cuando haya usuarios).

Cambios mínimos fuera de `brand_core` [P]:
- **Recursos** (`flow_assets`): en `meta` (ya existe y es libre) las claves `brand`, `status`, `version`, `lang`,
  `campaign`, `license`, `author`. Sin cambiar el formato de la biblioteca; carpetas inteligentes por esas claves.
- **Documentos que usan la marca** guardan `{"brand": {"id", "revision"}}`: `.pfflow` ya tiene `doc["brand"]` (se
  añade `revision`; la copia de colores y fuentes se conserva como «lo aplicado», útil para saber qué cambió);
  diseños de Graphics y `.pfvector` ganan la misma clave (opcional, los antiguos sin ella siguen abriendo).
- **Desactualizado** = `doc.brand.revision < marca.revision` y la diferencia toca algo que el documento usa
  (color, fuente o logo). **Nunca se reaplica solo**; un documento con `status: approved` se ofrece duplicar en
  versión nueva en vez de modificar.

---

## 5. Integración con GRAPHICS y VECTOR [P]

**Graphics**
- La pestaña «Marca» pasa a elegir una marca de `brand_core` (lista) en vez del kit único; muestra colores con
  nombre, paletas, fuentes por jerarquía y logos por variante. Los selectores de color siguen poniendo la marca
  primero (mismo sitio del código).
- `marca.json` queda como **compatibilidad**: la migración lo convierte en «Marca de Graphics» (`.pfbrand`) y
  Graphics guarda en el kit solo `{"active": "<id de marca>"}`. Si falta la marca, vuelve a leer el kit antiguo.
- `G.apply_brand` y `FM.apply_brand` se unifican en `brand_core.apply` (la de Flow es la buena: por papel del
  texto). Las 47 plantillas se pueden «abrir con la marca X» = plantilla + aplicar.

**Vector**
- Logo Designer = la misma `VectorView` prestada (`Shell.borrow_view`, como Tattoo Designer) bajo una banda de BRAND:
  variante en edición, guías de construcción y área de protección dibujadas como capa técnica no exportable,
  «Guardar como variante» (registra el `.pfvector` en la biblioteca y en `logos`).
- Panel Muestras: un grupo «Marca» de solo lectura con los colores de la marca activa (hoy `doc["swatches"]`).
- Variantes derivadas (monocromo, negativo, positivo) **como propuesta editable**: se generan con las operaciones de
  Vector (`vector_ops`: recolorear relleno/trazo) a un `.pfvector` nuevo; nunca sobre la principal.

**Fashion / Signage**: Fashion pasa a enlazar el arte por id de biblioteca además de su copia por contenido (no se
quita la copia: es su garantía de que el proyecto abre). SIGNAGE STUDIO no existe todavía: el contrato es
`brand_core` + `applications[].target.module = "ws:signage"`.

---

## 6. Integración con Asset Management [P]

- Toda pieza de la marca (logo, icono, patrón, foto, plantilla, documento) es un recurso de `flow_assets` con
  `meta.brand = <id>`; la marca guarda ids. **Sin copias.**
- Vista «Recursos» del workspace = consulta de la biblioteca filtrada por marca (`Library.query` + `meta`), con
  estados Draft → In Review → Approved → Published → Archived y versión; agrupación por categoría, soporte, campaña,
  idioma y estado.
- Evitar mezclar marcas: un recurso tiene **una** marca dueña; usarlo en otra marca pide confirmación y queda como
  referencia compartida (`meta.shared_with`).
- Hueco conocido (no es de BRAND, pero lo sufre): los almacenes de «Subidos» de Graphics, `vectores\recursos` y
  `fashion\recursos` siguen fuera de la biblioteca. BRAND los registra en la biblioteca **por referencia** cuando
  un logo sale de ahí; la unificación de almacenes es otra tarea.

## 7. Integración con el Document Engine [P]

- Manual = documento `.pfflow` (tipo multipágina) generado por `brand_core.guidelines` a partir de una plantilla de
  manual (maestras + secciones). Cada una de las 20 secciones del encargo es un **generador de páginas** (portada,
  paleta con fichas de color, jerarquía tipográfica con muestras reales, variantes del logo sobre sus fondos, área de
  protección dibujada, usos incorrectos generados como transformaciones marcadas «✗», etc.).
- Los datos se enlazan con **campos** (el mecanismo de `flow_merge`: `{{marca.colores.primario.hex}}`, `el["field"]`
  para logos), así que al regenerar el manual se actualizan sin perder lo editado a mano en texto libre.
- Elegir, reordenar y editar secciones = páginas del documento de Flow (todo lo que Flow ya sabe hacer: imágenes,
  diagramas con conectores, anotaciones, previsualizar, presentar, exportar PDF con preflight).
- Manual aprobado = `status: approved` + versión de `flow_store`; con la marca cambiada, «Actualizar el manual»
  crea una versión nueva y muestra qué secciones cambiarían. Nunca sobrescribe.

## 8. Integración con el sistema de licencias [P]

- Nuevo derecho `WS_BRAND_ACCESS = "workspace.brand.access"` y fila de catálogo `WS-BRAND` con `vendible = false`
  hasta que exista (mismo ciclo que WS-TATTOO). Composición nueva del catálogo (v2) y migración `004` con paridad en
  `derechos.ts` y prueba en `tests/test_derechos.py`.
- `requires` del workspace: `("graphics", "vector")` como mínimo. El manual necesita Flow: o se exige `flow` (y
  entonces PF-DES no podría comprarlo, porque PF-DES no tiene Flow) o el manual se desactiva sin Flow con su mensaje.
  **[D]**
- Propuesta comercial del encargo traducida al catálogo: `compatibles = {"WS-BRAND": ["PF-CRV", "PF-DES"]}`
  (opcional), PF-ALL lo incluye en su composición v3 (según la política de COMPLETE). Sin acceso automático en el
  resto. **[D]** si PF-DES entra.
- **Cuotas** (nº de marcas, colaboradores, almacenamiento, IA, exportaciones premium): el catálogo de hoy solo tiene
  derechos sí/no. Hace falta ampliar `derechos` con **límites** por derecho (`{"grant": …, "limit": n}`), con la
  misma regla de unión (el mayor gana) y paridad en TS. Es un cambio del sistema comercial, no de BRAND: se propone
  aparte y BRAND lo consulta con `entitlements.limit("brand.count")`. Hasta entonces, sin límites.

---

## 9. Riesgos técnicos

| Riesgo | Por qué | Mitigación |
|---|---|---|
| Migrar tres representaciones a una | Datos de usuario en `marca.json` y `biblioteca.json`; documentos con `doc["brand"]` copiado | Migración idempotente que **no borra** nada; se deja de escribir en los antiguos solo tras crear el `.pfbrand`; pruebas con kits y bibliotecas sintéticas |
| Romper Graphics y Flow al cambiar `apply_brand` | Dos implementaciones con heurísticas distintas y pruebas en 4 archivos | Extraer la de Flow tal cual, adaptador para Graphics que reproduzca su resultado; las pruebas actuales en verde antes de seguir |
| Color pantalla ↔ imprenta | No hay gestión de color común; CMYK de vectores es aproximado | Guardar el origen del CMYK (`icc`/`manual`/`aprox`) y avisar siempre; nunca presentar un CMYK aproximado como exacto |
| Pantone y referencias | Tablas con licencia; valores no verificables | Solo lo que escribe el usuario, con `verified` explícito |
| Licencias de fuentes | Una fuente «personal» en un manual que se entrega | Reutilizar `licencias.json` de Graphics; incidencia del Consistency Engine y del preflight |
| Mockups | No hay motor de warp/perspectiva; 3D solo prendas | Fase 4 depende de `warp` común (hoja de ruta H5-b); no crear `brand_studio/warp.py` |
| Permisos y portal | No hay usuarios ni organizaciones | Campos reservados (`org`, estados) sin lógica; portal v1 = paquete de solo lectura por Drive (`flow_share`) |
| Tamaño de los archivos Qt | `flow.py` 4 642 líneas, `graphics.py` 5 594 | Toda la lógica en `brand_core` sin Qt; en los entornos solo el mínimo de interfaz |
| IA | No hay modelos de lenguaje ni generativos en el producto; política de IA local | Fase 5 con reglas deterministas; IA solo como propuestas revisables con confianza, más adelante y con decisión de David |
| Coherencia en diseños rasterizados | Detectar logos incorrectos en una imagen exige visión | v1 solo sobre documentos estructurados (Graphics, Flow, Vector), que es donde la comprobación es exacta |
| Préstamo de la `VectorView` | Ya lo hace Tattoo; dos workspaces que la pidan | `Shell.borrow_view` ya devuelve la vista al cambiar de entorno; prueba de ida y vuelta Tattoo ↔ Brand |

## 10. Complejidad por módulo

| Módulo | Complejidad | Notas |
|---|---|---|
| `brand_core` modelo + almacén + migración | Media | Patrón conocido (Tattoo/flow_store); la migración es lo delicado |
| Unificar `apply_brand` | Media | Muchas pruebas existentes que lo protegen |
| Color System (con ICC, tintes, contraste) | Media | LittleCMS ya está; falta la conversión de un color suelto |
| Typography System | Baja-media | Datos + muestras; licencias ya existen en Graphics |
| Logo Variations + Logo Designer (préstamo de Vector) | Media | El préstamo existe; falta la banda y las guías |
| Logo Quality Control | Media | Medidas exactas sobre el vector (cajas, contraste WCAG, tamaño mínimo a resolución) |
| Brand Voice / Visual Language | Baja | Formularios y datos |
| Brand Guidelines (generador sobre Flow) | Alta | 20 generadores de sección, campos enlazados, regenerar sin pisar |
| Brand Applications | Media | Plantillas + aplicar + registro de usos |
| Detección de desactualizados (`refs`) | Media | Escanear documentos y comparar revisiones |
| Consistency Engine (reglas) | Media-alta | Adaptadores por entorno; formato de preflight |
| Mockup Studio 2D | Alta | Depende del motor `warp` común |
| Mockup 3D | Muy alta | Solo prendas hoy (`fashion_gl`) |
| Multi-brand (relaciones, herencia de colores/reglas) | Media | Herencia padre → submarca |
| Permisos por marca / organización | Muy alta | Requiere usuarios en el servidor de licencias |
| Portal (v1 por Drive) | Media | `flow_share` |
| Cuotas comerciales | Media | Cambio del catálogo y de la función, paridad TS |
| IA de marca | Alta | Ningún proveedor hoy |

---

## 11. Plan incremental

Cada fase deja todo en verde (`python -m unittest discover -s tests` y `python app.py --selftest`) y documentado en
`CLAUDE.md`. Nada de fotos reales en las pruebas.

**Fase 1 — Brand Foundation (la marca única)**
> **Estado (15/12/2026): hecha.** `brand_core/` (model, color, store, migrate, kit, apply, logos), Graphics y el
> `BrandDialog` de Flow sobre brand_core, `brand_studio/` (workspace en desarrollo + vista), fila `WS-BRAND` en el
> catálogo y en `003_catalogo.sql`, pruebas en `tests/test_brand_core.py`. Decidido por David (15/12/2026):
> WS-BRAND es complemento de PF-CRV y PF-DES e incluido en PF-ALL (aún `vendible = false`).

1. `brand_core/model.py`, `store.py`, `color.py` (sin Qt) + pruebas.
2. `brand_core/migrate.py`: kit de Graphics y `brands` de la biblioteca → `.pfbrand`; lectura de compatibilidad.
3. `brand_core/apply.py`: una sola aplicación de marca; `FM.apply_brand` y `G.apply_brand` pasan a llamarla
   (mismas pruebas, más las nuevas).
4. Graphics y `BrandDialog` de Flow leen y escriben en `brand_core` (sin rediseñar su interfaz todavía).
5. `brand_studio/workspace.py` + catálogo (`WS-BRAND`, `vendible = false`) + vista mínima: lista de marcas,
   identidad, colores con nombre/papel/CMYK/tintes, tipografías con jerarquía, logos con variante, fondo, tamaño
   mínimo y área de protección; Logo Designer sobre la `VectorView` prestada.
6. Recursos con `meta.brand` y estados; vista «Recursos» filtrada.

**Fase 2 — Brand Guidelines** (**hecha**, 15/12/2026: 15 secciones de 20; faltan como generadores propios
iconografía, fotografía, ilustración, patrones y aplicaciones, que llegan con sus fases): `guidelines.py` (secciones → páginas `.pfflow`, campos enlazados), plantilla de
manual propia, regenerar con versión nueva, «qué cambiaría», PDF con el preflight de siempre.

**Fase 3 — Brand Applications** (**hecha**, 15/12/2026): registro de usos (`refs.py`), plantillas de Graphics «con la
marca», papelería y redes como aplicaciones, avisos de desactualizado en el dashboard (sin reaplicar solo).
Hecho: `brand_core/applications.py` (10 tipos generados + cualquier plantilla de Graphics; cada aplicación es un
diseño de Graphics normal; colores por posición en la paleta aplicada, fuentes por papel, textos y logos enlazados
que solo cambian si nadie los tocó; actualizar solo al pedirlo, con copia de seguridad; aprobada → copia nueva en
borrador), datos de contacto en `identity.contact`, `refs.py` (Graphics y Flow) y la sección «Aplicaciones».
Pendiente: «abrir con la marca X» desde la galería de plantillas de Graphics (toca la interfaz de Graphics: se hará
con la sesión del estilo común), aplicaciones en Flow, Vector y SIGNAGE (`target.module`), y que Vector guarde
`doc["brand"]`.

**Fase 4 — Mockup Studio**: tras el `warp` común de la hoja de ruta (H5-b): plantillas 2D con superficies en
perspectiva; luego prendas con Fashion. Etiqueta visible «Simulación, no válido para producción».

**Fase 5 — Brand Consistency** (**hecha en BRAND STUDIO**, 16/12/2026; falta el botón «Comprobar marca» dentro de
Graphics, Flow y Vector, que toca su interfaz, y unir la lista al preflight de Flow): `check.py` con reglas configurables (colores fuera de paleta con ΔE, fuentes no
permitidas, variante de logo inadecuada para el fondo, tamaño mínimo, área de protección invadida, contraste WCAG,
márgenes, recursos desactualizados), severidad por regla, integrado en el panel de preflight de Flow y en un
«Comprobar marca» de Graphics/Vector. Nunca corrige solo; «Corregir» por incidencia con deshacer.

**Fase 6 — Multi-brand y Portal** (**hecha**, 16/12/2026: herencia por partes con `brand_core/family.py`,
paquete y enlace de Drive con `brand_core/package.py`, sección «Portal»; falta lo que necesita usuarios en el
servidor): relaciones y herencia; paquete de marca (logos aprobados, paleta, manual,
plantillas) compartido por Drive en solo lectura con caducidad manual (`flow_share`, `unshare`). Permisos reales,
cuando el servidor tenga usuarios.

**Fase 7 — Ecosistema**: tutoriales de ACADEMY con `workspaces: ["brand"]` y recetas (C1), Signage y Fashion
leyendo `brand_core`, IA como propuestas revisables (paletas y variantes primero, que pueden ser algorítmicas).
Hecho (23/12/2026) solo lo de las paletas, algorítmico y sin IA: `brand_core/suggest.py` (armonías del color
principal en HSL, neutros con su tono, colores dominantes de los logotipos o de una imagen con k-means en Lab y
variantes del mismo tono que llegan a AA sobre blanco); cada propuesta dice de dónde sale y solo entra en la marca al
aceptarla (`accept`: como paleta nueva o añadiendo los colores que faltan), con Ctrl+Z. Ventana
`brand_studio/suggest_ui.py`, botón «Propuestas…» en Color. Pruebas en `tests/test_brand_suggest.py`.
Hecho también (24/12/2026), sin IA: guía de ACADEMY `brand-marca-en-todo` (`workspaces: ["brand"]`, panel «Marca»,
Mi marca y Mockups) y receta `brand-poner-la-marca` (paleta, letras y comprobar). FASHION y SIGNAGE leen la marca con
`brand_core/ecosystem.py`: en FASHION, botón de paleta en las combinaciones de color = una combinación por color de la
marca (el tejido de ese color y el arte en el color que mejor se lee encima), sin aplicar ninguna; en SIGNAGE, campo
«Marca» del proyecto (`doc["brand"]`) y las láminas nuevas la toman (`d["brand"]`), así el panel «Marca» de Graphics
abre la marca del documento y avisa si cambia. Mockups (D-326) en `brand_core/mockups.py` + `brand_studio/mockups_ui.py`.
Pruebas en `tests/test_brand_ecosystem.py` y `tests/test_brand_mockups.py`. Lo de IA de la fase 7 sigue pendiente.

### Cierre (26/12/2026, `docs/brand_cierre.md`)

- Lo hecho con la marca (`KEEP` = manuales, aplicaciones, portal) no pasa por Ctrl+Z ni por las versiones: `_made` lo apunta y
  guarda; `_keep_made` lo conserva al deshacer. Quitar de la lista y cambiar el estado sí se deshacen (`LIST_STEPS`).
- Huella de la marca (`GL.brand_hash`): sin el portal ni la herencia; el paquete la guarda (`brand_hash`) y `PK.outdated` compara
  con ella, no con la revisión.
- Drive (`_run_drive`): el trabajo va sobre una copia de la marca y al acabar se apunta el enlace en la suya (`PK.put_share`), aunque
  se haya guardado, cambiado de marca o cerrado entretanto. Una carpeta de Drive por enlace; si la subida se corta, a la papelera.
- `brand_studio/open_docs.OpenDocs`: antes de escribir un diseño o un manual abierto en GRAPHICS o FLOW, se guarda lo de allí, y después
  se vuelve a leer.
- `BA.superseded` = aprobadas con copia más nueva: no cuentan como atrasadas. `update_all_apps` = «Actualizar todas…».
- `find_file` = «Decir dónde está…» (conserva el id del archivo: la huella no cambia). `showEvent` relee la marca si cambió fuera.
- `BS.for_others` = la copia .pfbrand sin enlaces, paquetes ni rutas.

---

## 12. Decisiones para David [D]

1. **Orden**: la hoja de ruta pone BRAND detrás de SIGNAGE, TATTOO, DTF y SPORTS, pero su Fase 1 es justo la
   extracción H5-c «marca única» que Signage también necesita. Propuesta: hacer ahora la Fase 1 (servicio común +
   migración) y dejar el resto del workspace en su turno.
2. **Reparto de acceso**: ¿usar marcas (elegir y aplicar) queda libre en Graphics/Flow/Vector y solo la gestión
   completa exige WS-BRAND? (propuesta: sí, como manda `modelo_comercial.md`).
3. **Flow obligatorio**: ¿WS-BRAND exige Flow (no se vendería con PF-DES) o el manual se desactiva sin Flow?
4. **Productos**: ¿PF-DES como complemento además de PF-CRV? ¿PF-ALL lo incluye?
5. **Cuotas**: ¿ampliar ya el catálogo con límites numéricos o esperar a que haya pagos (Stripe)?
