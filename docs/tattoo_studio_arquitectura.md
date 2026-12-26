# TATTOO STUDIO — auditoría y propuesta de arquitectura (fase 1)

Estado: **fases 2 y 3 hechas** (15/12/2026): registro de workspaces con su puerta de derechos, proyecto, estilos,
ventana con Proyecto, Diseños y Estilos (§11) y Designer sobre la VectorView del Shell con simetría en vivo y grosor
en mm en Vector (§12). Primer espacio especializado de PHOOTFLOW DESIGN (PF-DES).

---

## 1. Qué hay de verdad (auditoría)

El encargo habla de backend, organizaciones, usuarios, FeatureGrants y Three.js. PhootFlow es **una app de
escritorio** (Python + PySide6) sin servidor propio salvo el de licencias. Lo que se puede reutilizar:

| Pide el encargo | Qué existe | Dónde | Estado |
|---|---|---|---|
| GRAPHICS | Diseños JSON por páginas, un único pintor (`G.paint_element`), texto rico, máscaras/recortes con formas (`cut_image`), plantillas, PDF de imprenta, vectorizado clásico (`G.vectorize`, `vectorize_design`) | `graphics*.py` | Con commit |
| VECTOR | Documento `.pfvector` (nodos paramétricos, trazados Bézier, capas, grupos, texto), historial por transacciones, Buscatrazos (`vector_bool`), SVG en los dos sentidos, lápiz con ajuste de Schneider | `vector*.py` | **Cambios sin commit** |
| Asset Management | `flow_assets.Library`: biblioteca común, escáneres por módulo, colecciones, carpetas inteligentes, duplicados, vínculos ok/modificado/perdido (`place`, `check_links`, `relink`, `embed`) | `flow_assets.py` | **Sin commit** |
| Documentos, historial, versiones | `flow_store` (escritura atómica, autoguardado aparte, recuperación, 30 versiones), `flow_history` (instantáneas) | `flow_store.py`, `flow_history.py` | **Sin commit** |
| Proyectos | No hay «sistema de proyectos» común: cada entorno guarda los suyos (Flow `.pfflow`, Fashion `.pffashion`, Vector `.pfvector`) | — | Patrón, no servicio |
| AI CORE | Cola de trabajos (`jobs.py`) y **solo** vectorización clásica local (8 perfiles, `LINE_ART` incluido); saneado SVG en lista blanca; trazabilidad por trabajo (job.json, raw.svg, clean.svg) | `ai_core/` | **Sin commit** |
| Export Engine | `export_formats` (PNG, TIFF 8/16/CMYK, PDF, SVG, EPS, DXF a mano) y `production.py` (perfiles de fabricante configurables, preflight que no toca el diseño, `effective_dpi`, PDF con TrimBox/BleedBox) | ídem | `production.py` **sin commit** |
| Color Management | ICC reales en `production` (TIFF/JPEG), CMYK simple en vectores | — | Parcial |
| Typography | Fuentes de Windows + Fontsource/Fontshare + «Mías» con licencia; texto en Vector y Graphics | `graphics_online.py` | Con commit |
| 3D | Visor OpenGL 3.3 con `QOpenGL*` de PySide6-Essentials, sin dependencias nuevas; cámara, luces, render fuera de pantalla | `fashion_gl.py` | **Sin commit**, Fashion no está en el `Shell` |
| FeatureGrant | **No existe.** Solo hay una comprobación binaria (`license.ensure()`: todo o nada). Hay una propuesta aprobable en `docs/modelo_comercial.md` (`derechos`, `productos`, `composiciones`, token v2, `entitlements.py`) sin implementar | `license.py` | Falta |
| Usuarios, organizaciones, roles | **No existen.** Una licencia = una persona = N equipos | — | Falta (y se propuso aplazar) |
| Navegación | `Shell` (app.py) con `ENVS` = 6 entornos, Ctrl+Tab, Ctrl+K | `app.py:2757` | Con commit |
| Design System | `theme.py`, `ui.py` (chips, `SideSheet`, `CommandPalette`, `FlowLayout`), `icons.py` | — | Con commit |

### Conclusiones que condicionan todo

1. **TATTOO STUDIO no puede cumplir «autorización desde el sistema central» hasta que exista**. Necesita las fases
   2 y 3 de `modelo_comercial.md` (catálogo + `derechosEfectivos` + token v2 + `entitlements.py`). **Decidido
   (15/12): derechos primero.** Los implementa la sesión «Modelo comercial modular» (`derechos.py`,
   `servidor_licencias/functions/licencias/derechos.ts`, migración `003_catalogo.sql`); Tattoo solo consume su API.
2. **«Backend» = el token firmado.** No hay servidor de datos: los proyectos de tatuaje viven en el equipo. El
   aislamiento entre organizaciones no aplica (no hay organizaciones ni datos en la nube). Lo honesto: derechos
   firmados con Ed25519 y comprobados en la puerta del espacio, nunca solo ocultando botones; y la advertencia de
   `modelo_comercial.md` §3.5 (en la instalación «source» el código es legible) sigue en pie.
3. **Hay mucho trabajo de otras sesiones sin commit** (Vector, Flow, AI Core, producción, Fashion). Tattoo se
   apoya en todo eso: tiene que quedar en `main` antes de la fase 3.
4. **Lo que falta en los motores y Tattoo necesita** (se añade al motor, no a Tattoo, porque sirve a todos):
   simetría en vivo en Vector (hoy solo «voltear»), grosor de trazo en mm y perfiles de vectorizado para stencil
   en AI Core, una deformación de imagen (perspectiva + malla) y un cargador de modelos 3D.

---

## 2. Qué es un «espacio especializado»

No es un séptimo entorno con motor propio: es **una capa de flujo de trabajo** sobre los entornos que ya hay.

```
workspaces/registry.py   Workspace(id, nombre, icono, derecho, entornos_requeridos, crear_vista)
        │                 → el Shell pinta una sección «Espacios» y consulta entitlements antes de abrir
        ▼
tattoo/  (paquete)        modelo, motores y vistas propios de tatuaje; usa Vector, Graphics, flow_assets,
                          flow_store, ai_core, production y export_formats por su API
```

- El `Shell` gana **una entrada genérica** («Espacios» en la barra y en Ctrl+K) que lista lo registrado. Añadir un
  segundo espacio (p. ej. «Papelería de bodas») = registrar otro `Workspace`, sin tocar los motores ni el `Shell`.
- La puerta (API ya hecha por la sesión del modelo comercial):
  `entitlements.current().allowed(derechos.WS_TATTOO_ACCESS)` **y** `can_enter("graphics")` y `can_enter("vector")`.
  Si no, el espacio se ve con candado y «Disponible en …» sale de `derechos.workspace_offer(derechos.catalog_v1(),
  "WS-TATTOO")` (`{"PF-DES": "opcional", "PF-ALL": "incluido"}`), no de `offered_by`, que solo lista productos
  vendibles que lo incluyen. Con token v1 (servidor sin migrar) todo está permitido. Las subfunciones
  (`workspace.tattoo.stencil`…) se dan de alta en `GRANTS`, en la composición v2 de WS-TATTOO y de PF-ALL y en una
  migración solo cuando existan. La
  comprobación está en `Shell.switch`/`open_workspace`, que es por donde entran botón, Ctrl+K y doble clic en un
  `.pftattoo`, no en los `import`.
- **Comercial**: lo fija `modelo_comercial.md` §3.1 bis y aquí no se cambia. WS-TATTOO es una fila de
  `productos` (`categoria = 'workspace'`, composición `workspace.tattoo.access`, `requiere` GRAPHICS y VECTOR).
  En `compatibilidades` es **opcional con PF-DES** e **incluido en PF-ALL** (la sesión del modelo comercial ya lo
  puso en la composición v1 de PF-ALL). PF-FSH, PF-CRV y PF-PHO no lo tienen, aunque los dos primeros tengan GRAPHICS y VECTOR,
  porque la compatibilidad es comercial y no técnica. Si se cancela PF-DES, sus derechos quedan latentes. Hasta
  la fase 10 está en el catálogo con `vendible = false`. Ningún precio en código: va en `planes`.
- Lo que **nunca** se condiciona: abrir o importar un SVG, PNG o PDF de tatuaje desde Vector o Graphics; los
  archivos ya exportados.

---

## 3. Modelo de datos: qué es propio y qué se queda compartido

Regla: **Tattoo guarda relaciones y parámetros; el contenido gráfico vive en los formatos que ya existen.**

| Entidad propuesta | ¿Se crea? | Decisión |
|---|---|---|
| `TattooProject` | **Sí** | `<proyecto>.pftattoo` (JSON) con `flow_store` (atómico, autoguardado, versiones, recuperación). Carpeta del proyecto en `%APPDATA%\PhootFlow\tattoo\proyectos\<id>\` |
| `TattooDesign` | **No** | Un diseño *es* un `.pfvector` o un diseño de Graphics. El proyecto guarda solo su ficha de `flow_assets` (id, ruta, mtime) + metadatos de tatuaje (estilo, zona prevista, tamaño en mm, estado: idea/aprobado/descartado) |
| `TattooStencil` | **Sí, ligero** | Registro `{origen: asset_id, modo, parámetros, perfil_transferencia, resultado: .pfvector}`. El resultado es un documento de Vector normal (editable); el registro permite **regenerarlo** si cambia el original (`check_links` lo detecta) sin pisar retoques manuales: se ofrece «regenerar como variante» |
| `TattooBodyMapping` + `TattooComposition` | **Sí, una sola** | `BodyMap`: un soporte (foto de referencia, plantilla anatómica o modelo 3D) + colocaciones `{asset_id, zona, transformación, deformación}`. Una composición (manga, espalda) es un `BodyMap` con varias colocaciones y zonas; las **variantes** son copias del mapa. Nada se aplana |
| `TattooCollection` | **No** | Colecciones, etiquetas, favoritos y carpetas inteligentes de `flow_assets.Library`, con `module="tattoo"` y `kind` nuevos (`stencil`, `flash`, `bodymap`) |
| `TattooStylePreset` | **Sí** | JSON en `%APPDATA%\PhootFlow\tattoo\estilos\` (predefinidos + propios), ver §4.2 |
| Flash sheet | **No** | Un diseño de Graphics (o documento multipágina de Flow) generado por la maqueta automática, con `meta.tattoo = {flash: true, items: [...]}` |
| Perfil de transferencia | **Sí** | Reutiliza `production.Profiles` (mismo cargador/validador) en una carpeta propia: `tattoo\transferencia\*.json` |

Proyecto (borrador del esquema):

```json
{"format": "phootflow-tattoo", "version": 1, "id": "...", "name": "...", "created": 0, "modified": 0,
 "client": {"alias": "", "notes": ""},
 "privacy": {"body_photos": [], "consent": null, "ai_allowed": false},
 "designs": [{"asset": "<flow_assets id>", "style": "fine_line", "zone": "forearm_inner",
              "size_mm": [80, 120], "status": "idea", "origin": {"kind": "manual|import|ai", "job": null}}],
 "stencils": [{"id": "...", "source": "<asset>", "mode": "fine_line", "params": {}, "transfer": "<perfil>",
               "result": "<asset .pfvector>", "source_mtime": 0}],
 "bodymaps": [{"id": "...", "name": "Manga A", "support": {"kind": "photo|template|model3d", "ref": "..."},
               "placements": [{"asset": "...", "zone": "...", "M": [1,0,0,1,0,0], "warp": null, "opacity": 0.9}],
               "variant_of": null}],
 "exports": [{"path": "...", "kind": "stencil", "profile": "...", "when": 0, "preflight": "ok|warnings"}],
 "assets": {}}
```

`assets` usa exactamente las fichas de `flow_assets.place()`; así la trazabilidad (original modificado o perdido)
es la de Flow, no una segunda.

### Separación de capas (como el resto del proyecto)

| Capa | Módulos (sin Qt salvo la vista) |
|---|---|
| Modelo documental | `tattoo/model.py` (proyecto, normalizar, migrar), `tattoo/styles.py` |
| Geometría | `tattoo/warp.py` (perspectiva, malla, curvatura cilíndrica), Buscatrazos y `vector_geom` de Vector |
| Procesamiento | `tattoo/stencil.py` (imagen → líneas), perfiles nuevos en `ai_core/vectorize/profiles.py` |
| Renderizado | `vector_render`, `G.paint_element`, `flow_render`; 3D con el `SceneRenderer` de `fashion_gl` (pasado a un módulo común `gl_viewer.py`) |
| Exportación | `tattoo/export.py` = `production.preflight` + `export_formats` + reglas de tatuaje |
| Interfaz | `tattoo/ui_*.py` (`TattooView` y sus secciones) |

---

## 4. Módulos funcionales

### 4.1 Tattoo Designer — sin motor propio

- Un diseño nuevo o importado **se abre en la misma instancia de `VectorView`** (o `GraphicsView` si es un montaje
  con fotos) dentro del espacio Tattoo: la vista se toma del `QStackedWidget` del `Shell` y se devuelve al salir,
  con una banda superior de Tattoo (proyecto, estilo activo, «Volver al proyecto», «Crear stencil»). Si ese
  reparentado da problemas, plan B: cambiar al entorno Vector con la misma banda. En ningún caso un segundo editor.
- Lo que Tattoo aporta al editor son **ajustes, no herramientas nuevas**: el estilo activo fija grosores en mm,
  paleta (B/N, grises, color) y el perfil de vectorizado por defecto.
- Se añade **a Vector** (sirve a todos): simetría en vivo (eje vertical, horizontal o radial de N; las copias
  son instancias que siguen al original y se «expanden» en trazados al pedirlo), unidades mm en el grosor de trazo
  y guías de referencia por imagen bloqueada en una capa de plantilla.
- Lettering: texto de Vector + fuentes del catálogo existente; «Convertir a contornos» para el stencil.

### 4.2 Tattoo Styles — perfiles de trabajo, no filtros

Un estilo es un JSON que **configura**, nunca modifica píxeles:

```json
{"id": "fine_line", "name": "Fine Line", "builtin": true,
 "tools": {"stroke_mm": 0.35, "stroke_range_mm": [0.2, 0.6], "cap": "round", "color_mode": "bw",
           "palette": ["#000000"]},
 "vectorize_profile": "stencil_fine", "stencil_mode": "fine_line",
 "stencil": {"min_line_mm": 0.3, "min_detail_mm": 1.0, "gray": "remove"},
 "references": [], "notes": "Líneas finas uniformes; evitar detalles por debajo de 1 mm a tamaño final."}
```

Los 14 del encargo van como predefinidos con valores **de partida, editables** (no reglas del oficio que yo
invente como verdades). «Guardar como estilo» desde el estado actual; los propios sustituyen a un predefinido con
el mismo id, como `session_presets`. Las referencias de un estilo son fichas de la biblioteca.

### 4.3 Stencil Maker — la pieza central

Nunca toca el original: produce un **`.pfvector` nuevo** (editable en Vector) y lo registra en el proyecto.

Dos caminos según el origen:

1. **Origen vectorial** (`.pfvector`/SVG): geométrico, sin pasar a píxeles. Rellenos → contornos
   (`vector_bool`), trazos a un grosor mínimo/máximo en mm, quitar formas por debajo de `min_detail_mm`
   (área de la caja), grises → umbral o se quitan, texto → contornos. Resultado exacto.
2. **Origen raster** (foto, boceto escaneado, PNG): `tattoo/stencil.py` (OpenCV, sin modelos):
   escala de grises → contraste (CLAHE + niveles) → según el modo: bordes XDoG/Canny (Outline, Fine Line),
   umbral adaptativo (Line Art), posterizado en 2–3 tonos con tramado de puntos opcional (Detailed, Dotwork),
   masas negras (Blackwork) → limpieza (apertura morfológica, quitar componentes < `min_detail_mm²`) → grosor
   (esqueleto + trazo a `line_mm`, o dilatar) → **vectorizar con `ai_core`** con los perfiles nuevos
   `stencil_line`, `stencil_fine`, `stencil_fill` (parámetros del proveedor «Clásico»; nada de segundo vectorizador).

Modos: Line Art, Outline, Fine Line, Detailed, Blackwork, Simplified y Custom (todos los reguladores a la vista:
contraste, umbral, grosor en mm, detalle mínimo en mm, suavizado, simplificación de nodos, grises
quitar/umbral/puntos). Todo se mide **en mm al tamaño final**, que es lo único que tiene sentido para la piel.

Vista: antes/después con cortina, superposición del stencil sobre el original, aviso en vivo de líneas por debajo
del mínimo del perfil de transferencia. «Separar elementos»: cada componente conexo o grupo a su capa.

**Perfiles de transferencia** (`tattoo\transferencia\*.json`, mismo validador que `production.Profiles`): ancho y
alto útil en mm o rollo continuo, resolución nativa (ppp), espejo sí/no, solo negro puro / admite grises,
margen, orientación, formato de salida (PDF a tamaño real, PNG/TIFF a N ppp), grosor mínimo de línea que el
equipo marca bien. Se incluyen **dos plantillas genéricas marcadas como ejemplo** (impresora de oficina A4 300 ppp;
impresora térmica de 216 mm, a rellenar por el usuario). No invento especificaciones de marcas concretas.

### 4.4 Body Mapping 2D

- **Soporte**: foto de referencia (del cliente, con las reglas de §6) o plantilla anatómica. Plantillas: las 13
  zonas del encargo como **siluetas vectoriales propias** (`.pfvector` dibujados para PhootFlow, con zonas
  marcadas y medidas orientativas en cm) en varias complexiones; no hay fotos de cuerpos con licencia en el repo
  y no se suben fotos reales (regla del proyecto). Se pueden añadir plantillas propias.
- **Colocación**: el diseño se pinta con `vector_render`/`G.paint_element` a una imagen con alfa y se deforma con
  `tattoo/warp.py`: matriz afín (mover, escalar, girar), perspectiva de 4 esquinas (`cv2.getPerspectiveTransform`),
  **curvatura cilíndrica** (brazo, pierna: un parámetro de radio y eje, el diseño se comprime hacia los bordes) y
  malla libre 4×4 con Bézier para el resto. Fusión «multiplicar» con la piel y opacidad, para que lea como tinta.
- Escala real: con dos puntos en la foto y la medida en cm que da el tatuador, el diseño se muestra a su tamaño.
- Comparar alternativas: variantes del mapa lado a lado.
- Rótulo fijo en la vista y en lo exportado: «Simulación orientativa; el resultado sobre la piel puede variar».

### 4.5 Tattoo Composer

Es el `BodyMap` con varias colocaciones: zonas de la plantilla como límites (aviso si un diseño se sale o se
solapa con otro), proporciones bloqueadas, espaciado con el imán de Graphics, capas y variantes. Cada colocación
apunta a su diseño: editarlo en Vector y volver actualiza la composición (vínculo de `flow_assets`). Exportar la
composición = render con todos los diseños + hoja con medidas por zona.

### 4.6 Flash Designer

Genera un **diseño de Graphics** (o un documento multipágina de Flow si son varias láminas) con una maqueta
automática: N diseños elegidos → rejilla o empaquetado por tamaño (estantes), título, descripciones y precio
opcional como textos normales, plantillas de lámina (A4, A3, 11×17 in, Instagram 4:5). Después se edita en
Graphics con todo lo que ya tiene; exportar con el PDF de imprenta de `production`.

### 4.7 Collections

`flow_assets.Library` tal cual, con un panel filtrado a lo de tatuaje (diseños, stencils, flash, mapas, estilos,
referencias). Etiquetas, favoritos, búsqueda, duplicar, archivar (colección «Archivado»), versiones
(`flow_store.versions` del proyecto y de cada `.pfvector`), importar/exportar un proyecto como ZIP (proyecto +
recursos incrustados con `embed`), **sin** las fotos corporales salvo que se marquen.

### 4.8 Export y preflight

`tattoo/export.py` sobre `production.preflight` (reutiliza sus niveles Error/Aviso/Recomendación y su informe)
con comprobaciones propias:

- Resolución efectiva a tamaño físico (`effective_dpi`) frente al perfil.
- Dimensiones dentro del área útil; orientación; márgenes.
- Grosor de línea mínimo en mm medido en el vector (trazo × escala) o en el raster (transformada de distancia).
- Grises o color en un perfil que solo admite negro; transparencia donde el formato no la admite.
- Elementos fuera de la mesa de trabajo; texto sin convertir; imágenes enlazadas perdidas.
- Formatos: PNG (transparente o con fondo), TIFF, SVG (con `vector_svg`), PDF a tamaño real; B/N, grises o color.
  Espejo cuando el perfil lo pida (y aviso si el diseño lleva texto).

Lo exportado se apunta en `project.exports` con el resultado del preflight.

---

## 5. Inteligencia artificial

AI CORE hoy es **solo vectorización clásica local**. Lo que entra en Tattoo con lo que hay:

| Función del encargo | Con lo existente | Cómo |
|---|---|---|
| Vectorización, simplificación, contornos, limpieza de líneas | **Sí** | Perfiles nuevos de stencil en AI Core + `stencil.py` |
| Convertir una referencia en ilustración | Parcial | Perfiles `line_art`/`cartoon`/`flat` existentes |
| Conceptos, variaciones, elementos complementarios (generativa) | **No** | Necesita un proveedor nuevo detrás de `ai_core` |

Para la generativa, evaluación de proveedores (sin decidir, para la fase 8):

- **Local** (difusión con onnxruntime): sin coste ni envío de datos, pero modelos de 2–7 GB, lento sin GPU
  NVIDIA, y Smart App Control en el PC de David bloquea DLL nuevas sin firmar (ya pasó con rawpy). Riesgo alto.
- **En la nube** (API de imagen de terceros): calidad y velocidad, pero coste por imagen, clave del usuario o
  cuenta de David, condiciones de uso de cada proveedor y **envío de datos fuera**: nunca fotos corporales.
- Ningún modelo único hace bien los 14 estilos; se diría por estilo qué se admite.

Siempre: el resultado de IA entra como recurso nuevo con `origin = {kind: "ai", provider, job, prompt}` y se
edita en Vector/Graphics; nunca sustituye al original.

---

## 6. Privacidad y seguridad

- **Datos de cliente mínimos**: alias y notas libres. Ni teléfono, ni documento, ni datos de salud (alergias,
  etc. son del consentimiento en papel del estudio, no de esta app).
- **Fotos corporales**: se copian a `proyecto\privado\`, **fuera de los escáneres** de la biblioteca común; para
  añadir la primera se pide registrar el consentimiento (fecha, para qué: «propuesta», «portfolio»); el portfolio
  (Flow, exportar fuera del proyecto) solo con ese ámbito marcado. «Eliminar fotos del cliente» borra la carpeta,
  sus miniaturas, versiones y autoguardados del proyecto (borrado real, con confirmación), y deja constancia sin
  imagen en el proyecto. **Nunca** se envían a una IA en la nube ni se usan para entrenar nada.
- **Archivos importados**: SVG siempre por `ai_core/vectorize/sanitize.py` (lista blanca, sin DOCTYPE/entidades,
  sin enlaces externos) antes de `vector_svg.parse_svg`; imágenes con los límites de `load_source` (300 MB,
  100 MP); modelos 3D con límites de tamaño y de triángulos, sin rutas fuera de su carpeta.
- **Recursos de terceros**: crédito y licencia en la ficha (`el["credit"]`, como en Graphics); exportar avisa si
  hay recursos con licencia personal.
- **Permisos**: los da el token firmado (§2); no hay otro backend. Organizaciones: no existen y no se inventan.

---

## 7. Body Mapping 3D (fase 7) — evaluación

> **Sustituido el 15/12 por §13** (Body Mapping 3D Pro): la calcomanía proyectada queda como respaldo; el método
> principal es una malla humana real con UV, *morphs* y esqueleto, colocación por mapa geodésico horneada a UV y
> tinta bajo la piel.

- **Three.js / React Three Fiber: no.** Obligaría a QtWebEngine (PySide6-Addons, ~300 MB) y a un puente
  JS↔Python; y, como dice el encargo, solo pintan: la deformación sobre piel no la resuelven. Misma decisión que
  Fashion.
- **OpenGL con `QOpenGL*`** (ya probado en este equipo en Fashion): se saca de `fashion_gl.py` un `gl_viewer.py`
  común (cámara, luces, FBO fuera de pantalla) y Tattoo añade:
  - **Proyección del diseño como calcomanía**: textura proyectada desde una cámara virtual (posición, rotación,
    escala, profundidad) en el *shader*, con atenuación por el ángulo de la normal. Se ve la curvatura real del
    modelo sin UV; es una aproximación (no estira como la piel), y se rotula como tal.
  - Vistas: frente, espalda, lados, libre.
- **Modelos**: ninguno en el repo. Formatos a leer: OBJ (lector propio, sencillo) y glTF 2.0 binario
  (`.glb`, lector JSON + búferes en numpy). Fuente candidata de cuerpos de distintas complexiones: exportaciones de
  MakeHuman (los modelos exportados son CC0 según su proyecto; **verificar** antes de incluir nada). Varios cuerpos
  y proporciones; el usuario puede añadir los suyos.

---

## 8. Interfaz

`TattooView` con el tema y los componentes de siempre; barra lateral propia con las ocho secciones, cada una
una herramienta real:

| Sección | Qué hace |
|---|---|
| Proyecto (panel) | Lista de proyectos + el proyecto abierto como **tira de pasos** (Diseño → Composición → Cuerpo → Stencil → Validar → Exportar) con su estado real y el siguiente paso pendiente; nada de tarjetas decorativas |
| Diseño | Diseños del proyecto; abrir en Vector/Graphics (§4.1); estilo activo |
| Stencil | Modos, reguladores en mm, antes/después, perfil de transferencia |
| Cuerpo | Body Mapping 2D (y 3D en fase 7) |
| Composición | Varias colocaciones, zonas, variantes |
| Flash | Selección + maqueta → Graphics |
| Colecciones | Biblioteca filtrada |
| Exportar | Preflight + formatos + perfiles |

Ctrl+K gana «Tattoo: …» para cada sección; Ctrl+Tab no entra en los espacios (son destinos, no entornos).

---

## 9. Plan por fases (ajustado a lo que hay)

| Fase | Entrega | Depende de | Pruebas |
|---|---|---|---|
| 0 | Commit en `main` de Vector, Flow, AI Core, `production` (trabajo de otras sesiones) | David | Las suyas |
| 1 | Este documento | — | — |
| 2 | `workspaces/registry.py`, entrada «Espacios» en el `Shell` con la puerta de `entitlements.py` (de la sesión del modelo comercial), `tattoo/model.py` + `styles.py`, `TattooView` con Proyecto | 0 y derechos | Modelo, migración, estilos, registro, puerta cerrada/abierta con tokens de prueba |
| 3 | Designer: reparentado de `VectorView`, banda Tattoo, simetría en vivo y grosor en mm **en Vector** | 2 | Simetría y unidades en `test_vector.py` |
| 4 | Stencil Maker (vectorial y raster), perfiles de AI Core, perfiles de transferencia, comparación | 3 | Imágenes sintéticas: grosor mínimo, detalle mínimo, sin grises, original intacto, regenerar |
| 5 | Collections (filtro sobre `flow_assets`) y Flash Designer → Graphics | 2 | Maqueta (sin solapes, dentro de márgenes), recursos y vínculos |
| 6 | Body Mapping 2D: plantillas vectoriales, `warp.py`, escala real, privacidad de fotos | 4 | Deformaciones con casos conocidos, borrado completo de fotos |
| 7 | Composer y Body Mapping 3D (`gl_viewer.py` común, OBJ/GLB, calcomanía proyectada) | 6 | Lectores con mallas sintéticas, proyección en *offscreen* |
| 8 | AI: proveedor generativo **si David elige uno**; lo demás ya está en 4 | decisión | Trazabilidad del origen |
| 9 | Export + preflight de tatuaje | 4 | Cada comprobación con un caso que la dispara y otro que no |
| 10 | Integración comercial: WS-TATTOO `vendible`, composición v2 de PF-ALL con `workspace.tattoo.access`; pruebas PF-DES sin/con complemento, PF-DES cancelado (latente), PF-ALL, PF-PHO, PF-FSH/PF-CRV (sin acceso) | fases 2–3 de `modelo_comercial.md` | Matriz de acceso |

Documentación en cada fase: este archivo, `CLAUDE.md` y `docs/tattoo_api.md` (API de `tattoo/` para otros
espacios).

## 10. Decisiones que necesita David

1. ~~Orden~~: **decidido, derechos primero** (15/12).
2. ~~Producto~~: **resuelto por `modelo_comercial.md` §3.1 bis**: opcional con PF-DES, incluido en PF-ALL.
3. ~~IA generativa~~: **aplazada** (15/12). La fase 8 queda fuera del plan; la IA de Tattoo es la de la fase 4
   (vectorizar, limpiar, simplificar con AI Core).
4. ~~Fase 0~~: **commit del trabajo pendiente de Vector, Flow, AI Core y producción** (15/12).

---

## 11. Fase 2: lo que hay

- `workspaces/` (sin Qt): `Workspace` (id, nombre, icono, derecho, producto, entornos que necesita, vista
  `"módulo:Clase"`, extensión), `register` (comprueba que el derecho esté en `derechos.GRANTS` y los entornos en
  `ENVIRONMENTS`), `get("tattoo"|"ws:tattoo")`, `all_workspaces()` y `access(ws, entitlements)` →
  `Access(ok, missing, message, offer)`. El mensaje sale del catálogo (`workspace_offer`), nunca escrito en la UI.
- `Shell` (app.py): botón «Espacios» junto a los entornos (menú con candado y el motivo si no hay derecho),
  `switch("ws:<id>")` con la puerta antes de crear nada, vista creada al entrar por primera vez, guardado al salir
  y al cerrar, «Ir a TATTOO STUDIO» en Ctrl+K. `Shell._entitlements()` es el único sitio que pregunta a la
  licencia (el selftest lo sustituye para probar puerta cerrada y abierta).
- `tattoo/model.py`: proyecto `.pftattoo` (JSON con `format`/`version`; `normalize` descarta lo que no es del
  modelo). Diseños **por referencia** con las fichas de `flow_assets` (vínculo ok/cambiado/perdido, aceptar
  cambio, buscar el archivo), estilo, zona, tamaño real en mm, estado y origen. `new_vector_design` crea un
  `.pfvector` con la mesa del tamaño en mm dentro del proyecto. `pipeline` da el estado real de cada paso; los que
  no existen salen como «no disponible».
- `tattoo/store.py`: `%APPDATA%\PhootFlow\tattoo\proyectos\<id>\` (proyecto + `disenos\`), autoguardado y
  recuperación, versiones (cada 5 min y con nombre, 40 como mucho), duplicar (sin el consentimiento ni `privado\`),
  eliminar = mover a `tattoo\papelera`, recuperar sin pisar.
- `tattoo/styles.py`: 14 estilos predefinidos (grosores, remate, color, paleta, perfil de AI Core y punto de partida
  del stencil) y los propios en `tattoo\estilos\*.json`; uno propio con el id de un predefinido lo sustituye y
  borrarlo lo devuelve al de fábrica.
- `tattoo/thumbs.py`: miniaturas en caché (`.pfvector` con `vector_render`, SVG **saneado** con AI Core, imágenes
  con Pillow). `tattoo/view.py`: `TattooView` (Proyecto con los pasos, alias —«no guardes datos personales»—,
  notas y estilo; Diseños con miniaturas y propiedades, «Abrir en Vector/Graphics/Edits» por el `open_from_flow`
  del Shell; Estilos con editor). Deshacer con `flow_history.History`.
- Pruebas: `tests/test_tattoo.py` (35: matriz de acceso con derechos simulados —token v1, sin licencia, sin el
  workspace, sin VECTOR, vencido—, modelo, almacenamiento, estilos, miniaturas con SVG peligroso y la vista) y el
  selftest (puerta cerrada y abierta, proyecto con un diseño de Vector guardado y deshacer).
- Sin hacer (fases 4+): stencil, body mapping, composer, flash, colecciones, exportar
  con preflight y fotos corporales (el modelo ya tiene `privacy`, aún sin interfaz: no se guarda ninguna foto).

## 12. Fase 3: lo que hay

- **Designer sin editor propio** (`tattoo/designer.py`): «Abrir en Vector» de un diseño vectorial pide la vista al
  Shell (`borrow_view("vector", holder)`): la saca de su `QStackedWidget` y la pone bajo la banda de Tattoo (volver al
  proyecto, nombre, estilo, tamaño y zona, grosor en mm, «Crear stencil» desactivado hasta la fase 4). El estilo fija
  el trazo de lo que se dibuje (grosor en mm, remate, primer color de la paleta, sin relleno); al salir se devuelve el
  estilo de dibujo que tenía Vector. `return_views()` la devuelve al cambiar de entorno, al cerrar y desde «Volver al
  proyecto» (`holder.release_view`: guarda y acepta el cambio del archivo). Plan B (cambiar al entorno Vector) no ha
  hecho falta; sin Shell, se abre en el entorno como antes.
- Los diseños nuevos llevan la paleta del estilo como muestras y el grosor en mm (`view.stroke_unit`).
- **En Vector, para todos**: simetría en vivo (`vector_symmetry.py` + `vector_symmetry_ui.py`; eje vertical,
  horizontal, los dos, radial de N y caleidoscopio; centro en la mesa o en lo elegido, ángulo, expandir en objetos)
  y unidad del grosor px/mm/pt en el panel Trazo y la barra de contexto. Acordado con la sesión de Vector: ella hará
  que pincel, lápiz y pluma dibujen sabiendo de la simetría (hoy ya se repite todo lo que entra en la capa).
- Pendiente de §4.1: guías de referencia por imagen bloqueada en capa de plantilla (se puede hacer ya con una capa
  bloqueada; sin comando propio).
- Pruebas: `tests/test_vector_symmetry.py` (15: matrices, ejes, expandir, pintado real de las copias, no se eligen,
  SVG de ida y vuelta, deshacer, unidad mm y menú en una VectorView) y el selftest (Designer con la VectorView del
  Shell, trazo del estilo y devolución al cambiar de entorno).

---

### 12.1 Repaso de cierre (26/12/2026)

- **Medidas**: `size_mm` de un diseño = la mesa entera; `placement.place` mide lo dibujado con esa escala. `TM.drawing_mm` = la medida del
  archivo (el SVG, con su unidad) y «Usar la medida del dibujo» las iguala; si coincidían antes de retocar, `_after_design` la sigue.
- **SVG**: `TM.svg_to_vector` crea el `.pfvector` del proyecto y cambia el diseño y sus colocaciones; el SVG no se toca.
- **Cambiar de proyecto o cerrar** pasa por `TattooView._settle` (lo escrito, el dibujo prestado y guardar). En el Designer, las teclas de
  TATTOO se apagan (`_undo_keys`). `TM.keep_links`: deshacer no convierte lo ya visto en «ha cambiado».
- **Archivos**: `TM.relink` arrastra a los demás de la carpeta movida; `TS.import_file` trae los dibujos propios; `TS.damaged` y
  `TS.repair` recuperan de la última versión buena; las versiones con nombre no se borran.

Tabla de fallos y lo pendiente en `docs/tattoo_cierre.md`; prueba en `tests/test_tattoo_recorrido.py`.

## 13. Body Mapping 3D Pro — ampliación del encargo (15/12), propuesta

> **22/12/2026 (D-207).** David confirma este encargo: cuerpo 3D de distintas complexiones donde proyectar el tatuaje y ver
> los pliegues de las articulaciones. El cuerpo es un motor común con Personajes y animación y con FASHION. El visor y el
> lector GLB ya existen en `render3d/`: sustituyen a `gl_viewer.py` y `tattoo/gltf.py`. Las poses (7f) y la complexión (7e)
> suben de prioridad, junto a 7a y 7b. Ver `docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md`, anexo A.5.

Objetivo: que el tatuador enseñe al cliente un tatuaje sobre un cuerpo 3D, lo gire y se acerque hasta ver la piel.
No es una calcomanía sobre un maniquí: es tinta **bajo** una piel creíble, que sigue el volumen sin estirarse,
con cuatro niveles de zoom. **Cambia la decisión de §7.** La calcomanía proyectada sin UV deforma y no da
continuidad entre zonas. El encargo pide además *morph targets*, poses y validar con modelos y texturas reales
(§12). Por eso la base es una **malla humana real** y la proyección queda como respaldo.

### 13.1 Lo que ya hay y sirve

- `fashion_gl.py`: visor OpenGL 3.3 probado en este equipo. Tiene cámara, sombras PCF, tono ACES, FBO fuera de
  pantalla, escenas y fondos (`SCENES`), sombras de ambiente (`GOBOS`) y arte mezclado en el *shader*. Se saca a
  `gl_viewer.py` común (ya previsto en §7). Hay que hacerlo **con la sesión de Fashion**, que lo está cambiando.
- `fashion_sim.BodyShape`: un cuerpo por secciones elípticas. Sirve de colisión, pero no da una piel creíble.
- `fashion_design.art_textures`: convierte capas en mm en una textura por pieza. Es el mismo esquema que «capas de
  tatuaje → textura de tinta».
- `vector_render`: los diseños son vectoriales, así que se pueden repintar a la resolución que pida el zoom.
- `flow_history.History`: deshacer por instantáneas. Lo usa Fashion.
- **No hay**:
  - lectores glTF ni OBJ;
  - esqueleto, *morphs* ni piel;
  - mallas de cuerpo, manos o pies;
  - texturas de piel con licencia.

### 13.2 Modelos y *asset pipeline* (§1, §6, §10)

- **Formato: glTF 2.0 binario (`.glb`)**. Trae malla, UV, normales, materiales y texturas (base, normal,
  rugosidad), *morph targets*, esqueleto con pesos y varios niveles de detalle. Lector propio en numpy
  (`tattoo/gltf.py`, sin Qt). Es lo que cada pieza del encargo necesita, sin dependencias nuevas. Se sanea al leer:
  - tamaño máximo;
  - índices dentro de rango;
  - sin URI externas ni `data:` que no sean imagen;
  - número de vértices acotado.
- **Ficha de modelo** (`tattoo/bodies.py`, como datos y sin Qt). Un modelo sin ficha completa no entra en el
  catálogo. La ficha guarda (§10):
  - `id`, `version`, `category` (cuerpo completo, mano, pie…);
  - `variants`, `lods` (resoluciones disponibles);
  - `materials` (texturas base, normal y rugosidad);
  - `landmarks` (puntos anatómicos con nombre: acromion, epicóndilo, estiloides…);
  - `zones` (§13.3), `morphs`, `skeleton` y `poses`;
  - `compat` (versión mínima de PhootFlow y del lector);
  - `license` (texto, URL, autor; con `verified: true` puesto a mano tras revisarla);
  - `sha256` del archivo.
- **Dónde se guardan**:
  - catálogo en `%APPDATA%\PhootFlow\tattoo\modelos\<id>\<versión>\`;
  - los del usuario, con el mismo esquema;
  - modelos grandes descargados con SHA-256, como YOLOX y SFace (no van en el repo).
- **Fuente del primer modelo: es la decisión clave**. La mejor candidata es **MakeHuman**: malla base con UV
  limpias, cientos de *targets* (complexión, músculo, proporciones de brazo, pierna y torso) y esqueleto. Su
  proyecto publica la base, los *targets* y lo exportado como **CC0**; **hay que verificarlo en la versión
  concreta** antes de incluir nada (§10 «comprobar licencias»). Alternativas:
  - modelos comprados con licencia de redistribución dentro de una aplicación (hay que leer cada licencia; muchas
    lo prohíben);
  - mallas propias.
- **Texturas de piel reales** (§2, §12): hacen falta texturas escaneadas para la piel de cerca. Las mejores son de
  pago y casi nunca permiten redistribuirlas dentro de una app; hay que buscar CC0 (Poly Haven y similares) y
  verificar. Mientras tanto, el detalle de poro procedural (§13.4) cubre el macro sin texturas.
- **Variantes corporales (§6)**: son *morphs* con un regulador cada uno:
  - ancho del brazo y largo del antebrazo;
  - bíceps y tríceps;
  - hombros y torso;
  - piernas y proporciones generales.

  Un *morph* mueve vértices, **no cambia las UV**, así que el tatuaje horneado en UV sigue en su sitio. Al mover
  un regulador se vuelve a hornear (§13.5) para corregir la escala.
- **Partes independientes (§1)**: brazo, hombro, bíceps, tríceps, antebrazo interior y exterior, muñeca, mano,
  dedos, pecho, espalda, abdomen, costillas, cuello, muslo, rodilla, pantorrilla, gemelo, tobillo y pie. Son
  **zonas del mismo cuerpo** (conjuntos de caras con nombre, encuadre de cámara y medida en cm), no mallas sueltas.
  Así un diseño del brazo al antebrazo es continuo. «Elegir una parte» = aislar la zona y encuadrarla. Mano y pie
  tienen su propio nivel de detalle más denso.
- Vistas de cuerpo completo (frontal, trasera, lateral, tres cuartos): cámaras guardadas en la ficha.
- **Tonos de piel**: parámetros físicos (melanina, hemoglobina, subtono) que tiñen la textura base, con una escala
  de referencias. Nunca se usan nombres de etnia.

### 13.3 Poses (§7)

- Esqueleto del glTF con **skinning lineal** (LBS) en el *shader*. Las poses son datos: rotaciones por hueso en
  `assets/tattoo/poses/*.json`:
  - brazo extendido, flexionado y relajado;
  - mano abierta y cerrada;
  - pierna extendida y flexionada;
  - giros de torso.
- El tatuaje está horneado en UV, así que **acompaña a la piel** al cambiar de postura, sin volver a calcularlo.
- LBS estrecha el codo y la muñeca muy doblados. Se puede corregir con *dual quaternion* o *morphs* correctivos más
  adelante. La arquitectura (huesos, pesos, poses como datos) ya deja sitio a articulaciones y deformación de malla
  (§7: «no hace falta animación avanzada en la primera entrega»).

### 13.4 Piel realista (§2) y modos de apariencia (§5)

- **Material de piel** en el *shader*:
  - textura base teñida por el tono;
  - mapas de normales y rugosidad del modelo;
  - **detalle procedural a escala real** encima: poros de ≈0,05–0,2 mm, microrrelieve y variación de rugosidad,
    con ruido celular y fBm en mm de la superficie.

  El detalle es procedural, así que no se pixela en el nivel macro.
- **Iluminación**:
  - especular GGX con dos lóbulos (brillo fino de la grasa y otro ancho) y Fresnel;
  - **subsurface scattering** aproximado: difuso con *wrap* y perfil por canal, más rojo en la penumbra. Más
    adelante, desenfoque en pantalla guiado por la profundidad si el equipo lo aguanta;
  - sombras PCF de Fashion.
- **Tinta bajo la piel**, para que no parezca una pegatina:
  - el pigmento entra en el **albedo** de forma sustractiva y lo atenúa la epidermis según el tono (en una piel
    oscura el negro pierde contraste y los colores se apagan);
  - **encima** quedan los poros, el relieve, la rugosidad y el brillo, que no cambian;
  - la línea se difunde unos micrones según la calidad.
- **Modos de apariencia**:
  - **A. Cicatrizado** (por defecto): lo de arriba, sin relieve.
  - **B. Reciente, simulación**: enrojecimiento regulable alrededor de la tinta, inflamación opcional muy sutil
    (solo normal, sin geometría) y más brillo. Rótulo fijo: «Simulación visual orientativa, no es una predicción
    médica».
  - **C. Superposición de diseño**: el diseño plano con opacidad, contornos, guías, referencias y zonas de
    colocación.
  - **D. Detalle de piel**: iluminación rasante y cámara macro sobre el borde del diseño.

### 13.5 Integración del tatuaje (§3) y Composer (§11)

- **Colocación sin estirar: mapa exponencial discreto**.
  - Desde el punto de colocación se calculan geodésicas por la superficie (Dijkstra sobre la malla con el marco
    transportado) y cada vértice cercano recibe sus coordenadas en mm sobre la piel.
  - El diseño se coloca ahí a su **tamaño real**, con giro y escala.
  - El mapa sigue la superficie, no la cámara, así que cruza sin cortes las uniones de UV y de zonas (brazo →
    antebrazo, hombro → pecho).
  - Lo que se deforma de verdad (curvatura de hombro y codo) se mide por triángulo y se avisa.
- **Horneado a UV**: cada colocación se pinta (con `vector_render`, desde el original vectorial) en una textura de
  tinta en el espacio UV del modelo. Así el *shader* solo lee una textura, y *morphs* y poses no la mueven. Las
  costuras de UV se rellenan con un margen (*dilation*).
- **Capas**:
  - varias colocaciones por propuesta, cada una con opacidad visual, variación de pigmento, mezcla y orden;
  - mover, editar o borrar una no toca las demás;
  - las líneas y las sombras del diseño se integran con la misma tinta.
- **Proyecto común con Composer (§11)**: es el `BodyMap` de §3, ampliado. La propuesta corporal guarda:
  `{model: id+versión, morphs, pose, skin, appearance, lighting, camera_views, placements: [{design: ref +
  versión, zone, anchor: {tri, bary}, scale_mm, rotation, transform, layers, opacity}]}`.
  - el ancla es una posición en la malla (triángulo + baricéntricas), así que sobrevive a *morphs* y poses;
  - varias propuestas por proyecto son copias del mapa (§3);
  - el diseño original sigue vinculado (`flow_assets`): editarlo en Vector y volver vuelve a hornear.

### 13.6 Zoom extremo (§4, prioritario)

- **Cuatro niveles**, con cámaras automáticas y transiciones suaves:
  1. vista general;
  2. anatómica (zona elegida);
  3. primer plano (encuadre del diseño);
  4. macro (unos cm de piel).

  Clic en una zona o en un tatuaje → la cámara va sola. Cámara libre en todo momento.
- **Tinta**: textura virtual con teselas en UV, varios niveles y caché LRU. Al acercarse se repinta solo lo visible
  desde el vector, hasta ~40 px/mm, con prioridad a lo que entra en pantalla y un borrador mientras se mueve (como
  `PPM_DRAG`/`PPM_VIEW` de Fashion).
- **Piel**: texturas del modelo con *mipmaps* y anisótropo. El macro lo da el detalle procedural.
- **Geometría**:
  - niveles de detalle de la ficha;
  - normales suaves;
  - teselado o malla más densa solo en la zona encuadrada si hace falta;
  - plano cercano de la cámara que sigue a la distancia.
- **Rendimiento**: objetivo de 60 fps en la vista general y ≥30 fps en el macro en este equipo, medido con una
  herramienta de rendimiento como `tools/bench_draw.py`.

### 13.7 Iluminación y presentación (§8)

- **Modos de luz** como datos, sobre las luces y escenas de `gl_viewer`: neutra, estudio fotográfico, lateral,
  frontal, suave, contraste y detalle (rasante).
- **Presentación**:
  - fondo y giro del modelo;
  - cámaras y vistas guardadas en la propuesta;
  - capturas y render de presentación a alta resolución con el FBO fuera de pantalla, en teselas si pasa del
    máximo de la GPU;
  - exportar con `export_formats`, con el rótulo «Simulación orientativa».

### 13.8 Referencia corporal del cliente (§9): solo arquitectura, futuro

- Fotos del cliente con las reglas de §6:
  - consentimiento antes de importar;
  - aisladas en el proyecto (`privado/`);
  - borrado completo;
  - nunca para entrenar IA.
- **Ajuste aproximado del modelo**: *morphs* a partir de medidas o de puntos marcados en la foto.
- **Comparar**: la foto con el render desde la misma cámara, superpuestos.
- **Transferir el diseño**: entre el modelo y la foto con el `warp.py` de la fase 6.
- Reconstrucción desde varias fotos o escáner: solo evaluación. Si llega, se rotula como **aproximación, no
  réplica anatómica**.

### 13.9 Criterios de aceptación (§12) y cómo se prueban

| # | Criterio | Cómo |
|---|---|---|
| 1–2 | Elegir modelo y zona | Ficha validada; zona → encuadre (pruebas sin Qt de fichas y zonas) |
| 3–4 | Importar y colocar | Diseño de `flow_assets` → colocación con ancla (prueba de modelo) |
| 5 | Sigue la curvatura | Cuadrado de 50 mm sobre un cilindro y una esfera sintéticos: lados de 50 ± 1 mm en geodésica; distorsión medida |
| 6–7 | Girar y primer plano | Render fuera de pantalla en los 4 niveles |
| 8–9 | Piel visible, no pegatina | Captura macro: varianza de alta frecuencia dentro de la tinta ≈ fuera (los poros siguen sobre la tinta) |
| 10–11 | Propuestas y editabilidad | Copiar propuesta; editar el vector y volver a hornear |
| 12 | Rendimiento | Herramienta de rendimiento con el modelo real |

Las mallas sintéticas sirven para las pruebas automáticas (el repo es público y no lleva modelos grandes). **La
validación de calidad del §12 se hace con el modelo y las texturas reales** del catálogo, en este equipo, con
capturas en el documento.

### 13.10 Fases (sustituyen a la 7), por la prioridad del §13

| Fase | Entrega | Prioridad |
|---|---|---|
| 7a | `gl_viewer.py` común (con Fashion); `tattoo/gltf.py` y fichas de modelo; primer modelo real con licencia verificada; zonas y cámaras; girar y encuadrar | Alta |
| 7b | Colocación por mapa exponencial, horneado a UV, capas, propuestas en el proyecto (Composer) | Alta |
| 7c | Piel: material con mapas del modelo + poro procedural + GGX doble + SSS aproximado; tinta bajo la piel; modo cicatrizado | Alta |
| 7d | Zoom en 4 niveles con teselas de tinta virtuales y LOD; rendimiento medido | Alta |
| 7e | *Morphs* (variantes corporales), tonos de piel, modos reciente/superposición/detalle | Media |
| 7f | Esqueleto y poses (LBS) | Media |
| 7g | Iluminación de presentación, vistas guardadas, render y exportación | Media |
| futuro | Referencia del cliente (§13.8), reconstrucción, escáner, deformación dinámica | Futura |

Depende de la fase 3 (diseños vectoriales), **no** de Stencil ni de Body Mapping 2D: se puede adelantar.

### 13.11 Decisiones para David

1. **Orden**: ¿Body Mapping 3D (7a–7d) antes que Stencil (fase 4)?
2. **Primer modelo**: ¿MakeHuman (verificando la licencia CC0 de la versión concreta), un modelo comprado (con
   licencia que permita distribuirlo dentro de PhootFlow) o mallas propias? Sin modelo real no se cumple §12.
3. **Texturas de piel reales**: ¿buscar CC0 verificadas o comprar con licencia de redistribución?
4. **Dónde viven los modelos**: descarga a `%APPDATA%` con SHA-256 (como YOLOX/SFace) en vez de dentro del
   instalador. Es lo que propongo.

---

## 14. Character & Animation Tattooing — auditoría y arquitectura (15/12), propuesta

Extiende §13 a personajes humanos y ficticios en 3D, ilustraciones 2D y personajes animados. Es **el mismo
motor** que el Body Mapping 3D con más tipos de soporte, no una herramienta aparte. Aquí está la auditoría que pide
el §9 del encargo, hecha sobre el código y sobre las librerías instaladas de verdad (15/12).

### 14.1 Auditoría (§9)

| Capacidad | Hay | Falta / no verificado |
|---|---|---|
| Visor 3D | `fashion_gl.py`: OpenGL 3.3 core con `QOpenGLWidget` (PySide6-Essentials), sombras, ACES, escenas, FBO fuera de pantalla, textura de arte por pieza en el *shader* | Cargar mallas ajenas, materiales PBR con texturas, *skinning* |
| Geometría | Fashion genera sus mallas (patrón → 3D, cada vértice con su punto en mm); `distortion`, `pick`, normales, AO por vóxeles | Mallas importadas, geodésicas, desenrollado UV |
| Lectores 3D | **Ninguno** (ni OBJ, ni glTF, ni FBX). No hay `trimesh`, `pygltflib`, `pyassimp`, Qt3D, QtQuick3D ni QtWebEngine | Todo |
| Rig y animación | Fashion: postura por construcción (`POSES`), no esqueleto | Huesos, pesos, LBS, reproducir clips |
| Composición 2D | Edits: capas con máscara, recorte (`clip`), transformación libre de 4 esquinas (`quad`), licuar, 20 modos de fusión (`edits_adjust.BLEND_MODES`/`blend`). Vector y Graphics: el diseño vectorial y su pintor. `perspective.py`: homografías | Malla de deformación libre (prevista en `warp.py`, fase 6), mapa de sombreado del dibujo |
| Exportación | `export_formats`: PNG, TIFF 8/16, WebP, PDF… | PSD por capas (sin librería), glTF escrito, texturas por motor |
| Activos y versiones | `flow_assets.Library` (referencias, vínculos ok/modified/missing), `ProjectStore` (versiones, recuperación), `flow_history` | Tipo «personaje» |
| Librerías útiles | numpy, scipy (dispersas: LSCM, Dijkstra), OpenCV, Pillow | — |

**Three.js / React Three Fiber**: **no**, por lo mismo de §7. Exigen QtWebEngine (~300 MB, no está instalado) y
un puente JS↔Python, y no resuelven UV, colocación ni horneado: solo pintan.

**Formatos** (§3, verificado):

- **glTF 2.0 / GLB**: abierto y bien especificado (JSON + búferes). Trae malla, UV, PBR, esqueleto, pesos,
  *morphs* y animaciones. Blender, Unity (glTFast) y Unreal (Interchange) lo leen y escriben. **Formato nativo**:
  lector y escritor propios en numpy, sin dependencias nativas.
- **OBJ (+ MTL)**: trivial, solo malla, UV y material simple. Lector propio.
- **FBX: no directamente**. El SDK de Autodesk tiene licencia propietaria y no está en pip. `pyassimp` necesita una
  DLL nativa, y en el PC de David **Smart App Control** ya bloqueó una (rawpy 0.28). La vía real es convertir con
  Blender (gratuito, importa FBX y exporta glTF): PhootFlow puede lanzar el Blender instalado en segundo plano con
  un script de conversión, como hace con el Adobe DNG Converter. Si no está, se le dice al usuario cómo exportar a
  GLB.

**Lo que «importar un modelo» NO da (§9)**, y cómo se cubre:

- **UV que se solapan**: en personajes de juego es habitual reflejar las UV (los dos brazos comparten textura) o
  apilar piezas. Un tatuaje horneado en esas UV aparecería en los dos brazos. Se **detecta** (rasterizando los
  triángulos en UV y contando solapes) y, si toca la zona del tatuaje, se genera **un segundo juego de UV**
  (`TEXCOORD_1`) solo para la capa de tatuaje con **LSCM** (mínimos cuadrados conformes, con las dispersas de
  scipy) por islas. La textura original no se toca.
- **Sin UV**: el mismo LSCM, en toda la malla.
- **Sin rig**: el tatuaje se ve y se exporta igual; lo de animación no aplica.
- **Mallas sin cerrar, normales malas o escalas raras**: se avisa en la ficha del modelo (unidades a mm por la
  escala del glTF o por la estatura que dé el usuario).

### 14.2 Character Tattoo Engine (§2): un modelo de colocación, varios soportes

```
tattoo/character/            (sin Qt)
  placement.py   Placement: diseño (ref flow_assets + versión), soporte, ancla, escala en mm, giro, deformación,
                 color (tinte, saturación), opacidad, modo de fusión, capa, variante. Nunca guarda píxeles del
                 diseño: se vuelve a pintar desde el vector (vector_render / G.paint_element).
  surface3d.py   Soporte 3D: mapa exponencial discreto (geodésicas) desde el ancla → coordenadas en mm en la piel
                 → horneado en el juego de UV elegido (UV0, o UV1 del LSCM), margen en las costuras, distorsión.
  uv.py          Detección de solapes, LSCM por islas, empaquetado.
  illus2d.py     Soporte 2D: malla de deformación (warp.py de la fase 6) + perspectiva (perspective.py) +
                 integración con el dibujo (abajo).
  bake.py        Textura de tinta por capa y compuesta, teselas para el zoom (§13.6).
  gltf.py        Lector/escritor glTF 2.0 (también skin, morphs y animaciones). obj.py: lector OBJ.
  export.py      Paquetes por destino (§14.6).
```

- **No se toca el original.** El modelo o la ilustración se referencian (`flow_assets`, con SHA-256 para detectar
  cambios). El tatuaje es la lista de `Placement` del proyecto. Lo horneado es caché y se puede regenerar.
- **Ancla estable** = triángulo + baricéntricas en 3D, o punto en el lienzo 2D. Sobrevive a *morphs*, poses y
  animación porque va pegada a la malla.
- **Se comparte, no se duplica** (§8 del encargo):
  - Designer (Vector), Styles, Stencil (fase 4) y Composer (§13.5: una propuesta = lista de colocaciones);
  - AI Core (vectorizar referencias);
  - `flow_assets` y `ProjectStore` (versiones);
  - `gl_viewer.py` (el visor sacado de Fashion);
  - `export_formats`;
  - `edits_adjust.blend` (fusiones).

### 14.3 Personajes 3D importados (§3)

- Abrir glTF, GLB u OBJ (FBX vía Blender) → ficha del personaje con lo que de verdad trae: malla, UV (solapes),
  materiales, texturas, rig y clips. Lo que falta se dice, no se finge.
- **Regiones**:
  - en humanos con las zonas de §13.2 (o con los grupos o materiales del archivo);
  - en cualquier personaje, pintando la región con un pincel sobre la malla (conjunto de caras con nombre).
- Colocación interactiva:
  - clic en la superficie = ancla;
  - asas de escala, giro y deformación en el plano tangente;
  - capas, variantes y el zoom de §13.6.
- Materiales del personaje **conservados**: la tinta va en una capa aparte en el *shader* (albedo × tinta antes de
  la iluminación, como §13.4). En estilos no realistas (*toon*, *cel*), la tinta se compone en el color base sin
  inventar piel.

### 14.4 Ilustración 2D (§4)

- **Documento de Edits como soporte**, que ya da capas, máscaras, recorte, fusiones, historial y exportación:
  - la ilustración va en una capa **bloqueada** que nunca se modifica (o varias capas si viene por capas: PSD de
    entrada por la misma librería que falta, ver §14.6);
  - cada tatuaje es una capa nueva **vinculada** a su diseño vectorial y a su `Placement`.
- **Zona corporal a mano**: selección o máscara con las herramientas de Edits (lazo, varita, pincel). El tatuaje se
  recorta a ella.
- **Adaptación**:
  - perspectiva (4 esquinas, ya existe `quad`);
  - malla libre 4×4 Bézier y curvatura cilíndrica (`warp.py` de la fase 6);
  - inclinación y proporciones.
- **Integración con el dibujo**:
  - **modo de fusión** (multiplicar por defecto; los 20 de Edits);
  - **sombreado del dibujo**: la luminancia de la ilustración suavizada, normalizada en la zona, modula la tinta
    (las sombras del dibujo oscurecen el tatuaje y las luces lo aclaran);
  - **línea encima**: una máscara de las líneas del dibujo (umbral de oscuridad + grosor) recorta la tinta, para
    que el entintado del personaje quede por encima como en el cómic. Todo ajustable y por capa.
- **Exportación**: la composición plana (PNG/TIFF con alfa por `export_formats`), el tatuaje solo con transparencia
  y el formato por capas (§14.6).

### 14.5 Animación (§5): preparar, no animar

- No hay motor de animación propio. Como la tinta está **horneada en el espacio UV** del modelo, la deforma el
  *skinning* del motor externo igual que la piel: sigue articulaciones y *morphs* sin desplazarse. Es la forma
  estándar de llevar un tatuaje a Blender, Unity o Unreal.
- **Comprobación real en PhootFlow**:
  - el visor reproduce los clips del glTF con LBS en el *shader* (muestreo de canales de animación);
  - se puede recorrer el clip y ver que la tinta no se mueve respecto a la piel;
  - prueba automática: un punto de la tinta mapeado a su vértice sigue a ese vértice en todos los fotogramas.
- Riesgos verificables:
  - estiramiento en articulaciones muy dobladas (es del rig, no del tatuaje: se avisa con el mapa de distorsión por
    fotograma);
  - UV solapadas (resueltas con UV1, §14.1). Si el motor de destino no admite un segundo juego de UV en ese
    material, se exporta el color base compuesto en UV0 **solo si no hay solape** en la zona; si lo hay, se avisa.

### 14.6 Exportación (§7)

- **3D**:
  - textura de tinta RGBA (color + alfa) en la resolución elegida (2K, 4K, 8K);
  - color base compuesto (original + tinta);
  - máscara de tinta;
  - UV1 si se creó;
  - **GLB modificado**: copia del original con el material ampliado (textura compuesta, o capa extra con
    `KHR_texture_transform`/UV1), sin tocar el archivo de partida.
- **Paquetes por motor**:
  - Blender: GLB, más un script `.py` opcional que monta el nodo de mezcla;
  - Unity: PNG y un `.mat` orientativo para URP/HDRP con el *decal* o la capa;
  - Unreal: PNG con la convención de nombres e instrucciones del Material Instance.

  Hay que **probarlos de verdad** en cada programa antes de anunciarlos (criterio del encargo: nada simulado).
- **2D**: PNG y TIFF con alfa, composición plana y tatuaje solo.
- **Por capas**:
  - **OpenRaster (`.ora`)**: zip de PNG + XML, abierto, lo abren Krita, GIMP y MyPaint; se escribe y se verifica
    leyéndolo;
  - **PSD**: no hay librería instalada. Se propone un escritor propio mínimo (capas RGBA sin comprimir o RLE,
    nombres, opacidad, fusión): el formato está documentado por Adobe. Se valida abriéndolo en Photoshop o
    Photopea antes de darlo por hecho;
  - la alternativa es `psd-tools` (MIT, Python puro para leer; escribir capas es limitado).
- **Animación**: lo de 3D (textura y UV1 en el GLB, compatibles con el rig) más un informe de qué incluye el
  paquete.

### 14.7 Biblioteca de personajes (§6)

- `flow_assets.Library` con `kind="character"`, más una ficha en `tattoo\personajes\<id>\`:
  - origen (ref + SHA-256);
  - tipo 3D/2D;
  - versión;
  - lo verificado (UV, solapes, rig, clips, materiales, texturas);
  - licencia y procedencia (**obligatorias**: un personaje sin ellas no se exporta, porque puede ser propiedad de
    otro estudio);
  - proyecto.
- Las propuestas de tatuaje de un personaje viven en los proyectos `.pftattoo`, así se pueden recuperar,
  versionar (`ProjectStore`) y hacer variantes.
- Texturas y mapas generados en `tattoo\personajes\<id>\horneado\` (caché regenerable).

### 14.8 Fases (las del §10 del encargo, sobre las de §13.10)

| Fase del encargo | Fases internas | Notas |
|---|---|---|
| 1 Human 3D | 7a–7d (§13.10) | El motor de colocación nace general: el modelo humano es el primer soporte |
| 2 Personajes 3D importados | 8a `gltf.py` escritor + `obj.py`; 8b UV: solapes, LSCM, UV1; 8c regiones pintadas, materiales conservados, *toon*; 8d exportación de texturas y GLB; conversión FBX con Blender | Cada exportación, probada en Blender |
| 3 Ilustración 2D | 9a `warp.py` (compartido con Body Mapping 2D, fase 6) + soporte Edits; 9b integración con el dibujo; 9c OpenRaster y PSD | PSD solo si se valida en Photoshop o Photopea |
| 4 Animación | 10a esqueleto, LBS y clips en el visor; 10b comprobación de seguimiento y distorsión por fotograma; 10c paquetes Unity/Unreal probados | Sin motor de animación propio |

### 14.9 Criterios de aceptación (§11) y cómo se prueban

| Criterio | Prueba |
|---|---|
| Importar personaje 3D | GLB sintético con UV, rig y clip, generado por la prueba (sin modelos en el repo); archivos rotos rechazados |
| Región y aplicar | Región pintada → caras; colocación → textura de tinta no vacía solo dentro de la región |
| Adaptado a la geometría | Cuadrado de 50 mm en un cilindro y una esfera: 50 ± 1 mm en geodésica |
| Girar con continuidad | Diseño sobre una costura UV: sin salto de color a los dos lados (render fuera de pantalla) |
| Zoom | Nitidez de línea de 0,3 mm en primer plano |
| Modelo original intacto | SHA-256 del archivo y bytes de las texturas originales iguales tras colocar y exportar |
| Exportar texturas | GLB exportado → se vuelve a leer con nuestro lector y con Blender en segundo plano si está instalado |
| Ilustración 2D | Capa de la ilustración idéntica píxel a píxel tras trabajar; exportación por capas que se relee |
| Animación | El punto de tinta sigue a su vértice en todos los fotogramas del clip |

### 14.10 Decisiones para David

1. **FBX**: ¿vale «a través de Blender instalado» (sin dependencia nativa), o hace falta FBX directo (assimp, con
   el riesgo de Smart App Control)?
2. **PSD**: ¿escritor propio validado en Photoshop o Photopea, o basta OpenRaster de entrada?
3. **Licencia de personajes**: exigir procedencia y licencia en la ficha antes de exportar (propuesta: sí).
4. Lo de §13.11 sigue abierto (orden respecto a Stencil y el primer modelo humano real).
