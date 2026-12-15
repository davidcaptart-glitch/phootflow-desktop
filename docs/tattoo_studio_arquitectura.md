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
