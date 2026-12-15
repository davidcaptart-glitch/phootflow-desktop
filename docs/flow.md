# FLOW — composición y producción

Sexto entorno de PhootFlow (Events, Studio, Edits, Graphics, Vector, **Flow**). Combina lo que producen los demás
en documentos de varias páginas, lienzos, presentaciones, diagramas y experiencias, y prepara archivos para
imprentas y talleres con un motor de producción compartido.

## 1. Auditoría (diciembre de 2026)

| Lo que pedía el encargo | Lo que hay en el repositorio | Decisión |
|---|---|---|
| React, TypeScript, Next.js, backend, base de datos | Programa de escritorio Python + PySide6; todo en archivos locales (JSON) en `%APPDATA%\PhootFlow` y en la carpeta de cada sesión. Supabase solo para licencias. | FLOW en Python/PySide6, persistencia en JSON con escritura atómica. Sin tecnologías nuevas. |
| Navegación y módulos | `Shell` (app.py): cabecera con píldora de entornos, `QStackedWidget`, Ctrl+Tab, paleta Ctrl+K, `switch()` | `ENV_FLOW` y `FlowView` en la pila, como Vector. |
| Proyectos | Sesión = carpeta (Events/Studio/Edits); diseños de Graphics en `diseños/*.json`; Vector en `vectores/*.pfvector` | Documentos FLOW en `flow/documentos/*.pfflow`; biblioteca común en `flow/biblioteca.json`. |
| Almacenamiento de recursos | Events: `analisis.json`, `revision.json`, `Entrega/Color`; Studio: `<carpeta>/Studio`; Edits: `<carpeta>/Edits`; Graphics: `diseños`, `recortes` | Lectores por módulo en `flow_assets` (reutiliza `graphics_magic.session_photos`). Referencias, no copias. |
| Componentes compartidos | `graphics_engine` (elementos, pintor, PDF de imprenta, alinear, imán), `export_formats` (raster, PDF/EPS/SVG/DXF a mano), `theme`, `ui`, `icons`, `ImageCache` | El documento FLOW usa los elementos de Graphics: el mismo pintor dibuja lienzo y exportación y las páginas pasan a Graphics sin conversión. |
| Comunicación entre módulos | Llamadas directas desde `Shell` (`edit_in_studio`, `studio_to_edits`…) y archivos en disco | FLOW lee los archivos de cada módulo y vigila su fecha/tamaño (vínculos). |
| Autenticación y permisos | Licencia por equipo (`license.py`); sin usuarios ni permisos dentro de la app | Sin cambios. Colaboración (Review, Gallery) necesitará decidir cómo compartir: ver pendientes. |
| IA disponible | Local: YuNet, SFace (personas), CLIP (tipo de escena), MediaPipe (ojos), saliencia y YOLOX (recorte), Real-ESRGAN/GFPGAN (mejorar), dHash | Ningún proveedor nuevo. Ya se usa: orden por calidad de Events, duplicados por dHash, maquetación automática. |
| Color | Graphics exporta PDF en CMYK con la conversión de Qt (sin perfil); Pillow trae LittleCMS | Conversión ICC real en TIFF/JPEG con el perfil del fabricante. |
| Herramientas PDF | No hay pikepdf, Ghostscript, QtPdf ni validador PDF/X | No se etiqueta nada como PDF/X. Cajas y comprobación de estructura escritas a mano. |

## 2. Arquitectura

Motor sin interfaz (se prueba sin ventanas) y vista aparte:

| Pieza | Archivo | Qué hace |
|---|---|---|
| Document Model + Layout | `flow_model.py` | Tipos (multipágina, lienzo libre, presentación, diagrama, experiencia), preajustes, páginas y maestras, dobles páginas, márgenes interior/exterior, columnas y medianil, cuadrícula e imán, numeración `{pagina}`, `{paginas}`, `{seccion}`, `{documento}`, elementos de Graphics + `asset`, grupos, orden, alinear/repartir, lienzo que crece. |
| History Engine | `flow_history.py` | Deshacer/rehacer por instantáneas JSON con nombre; los pasos seguidos de un arrastre se funden; «cambios sin guardar». |
| Persistencia | `flow_store.py` | Guardado atómico, autoguardado aparte (no pisa lo guardado), recuperación tras cierre inesperado, versiones automáticas (cada 5 min al guardar, 30 como mucho) y con nombre, duplicar, quitar sin perder (va a versiones). |
| Asset Manager (COLLECTIONS) | `flow_assets.py` | Biblioteca de todos los módulos con ids estables por ruta, favoritos, valoración, etiquetas, búsqueda y filtros, colecciones y subcolecciones, carpetas inteligentes, duplicados (huella + dHash), vínculos ok/cambiado/falta, actualizar, reemplazar, incrustar; marcas (BRAND, modelo de datos). |
| Rendering + Composition | `flow_render.py` | Página = fondo + maestra + elementos; VECTOR, SVG y diseños de Graphics se pintan como vectores (no se rasterizan); foto con la caché de Graphics; recurso perdido marcado en rojo. Raster, SVG y miniaturas. |
| GALLERY + REVIEW | `flow_share.py` | Compartir por Google Drive (sección 5): carpeta con enlace «cualquiera puede comentar», subida incremental, lectura de comentarios, veredicto por archivo, respuestas y resolver, dejar de compartir. |
| Export + Production | `production.py` | Servicio compartido de imprenta y fabricación (sección 3). |
| Interfaz | `flow.py` | Inicio, editor (barra superior, Biblioteca/Páginas/Colecciones/Elementos/Compartir, lienzo, propiedades), preflight, exportar, perfiles de fabricante. |

## 3. Motor de producción (`production.py`)

- Medidas físicas exactas en mm (también cm, m, in, pt), documentos a escala (una valla de 8×3 m se diseña a 1:10 y
  la resolución se mide a tamaño real), sangrado, zona segura, marcas de corte y de plegado.
- Catálogo de productos por categorías (impresión comercial, gran formato, editorial, packaging, textil, espacios)
  como **punto de partida**: lo que manda es el perfil del fabricante.
- Perfiles de fabricante (`flow/fabricantes/*.json`): formatos, medidas admitidas, sangrado, zona segura, color
  y perfil ICC, resolución mínima y recomendada, escala, páginas múltiplo de y máximo, transparencias, texto y
  línea mínimos, corte (obligatorio, nombre de tinta, grosor), papel (grosor de hoja), encuadernación (añadido de
  lomo, tapa, doblez, bisagra), acabados, exportación y notas. Plantillas y fichas técnicas importadas como
  referencia (de un PDF se leen sus medidas). El perfil «Genérico» avisa siempre de que no es de nadie.
- Capas técnicas como elementos con `tech`: corte, hendido, perforado, taladro, plegado y guía. Contorno de corte
  automático alrededor de lo opaco de un PNG, a la distancia elegida (pegatinas).
- Álbumes: lomo = hojas × grosor de hoja del fabricante + su añadido; cubierta abierta con doblez y bisagras; sin
  datos del fabricante no se calcula.
- Preflight: medidas, páginas, escala, formato aceptado, sangrado, filo blanco en el corte, zona segura, fuera de
  página, resolución efectiva real, fuentes que faltan, texto y líneas finas, transparencias, vínculos cambiados
  o perdidos, ICC ilegible o no CMYK, contornos de corte abiertos, rellenos o fuera, corte obligatorio que falta,
  tintas planas en imagen. Errores, avisos y recomendaciones. **No modifica nada** (está probado).
- Exportación: PDF de imprenta (vectorial, fotos a la resolución del perfil, fuentes incrustadas, marcas, TrimBox y
  BleedBox añadidas por actualización incremental, texto a contornos opcional, ampliar al sangrado solo si se
  elige), PDF técnico escrito a mano con una tinta plana (Separation) y una capa PDF por tipo con los nombres del
  perfil (p. ej. «CutContour»), SVG y DXF R12 en mm, EPS, TIFF/JPEG CMYK con ICC real (LittleCMS) y paquete ZIP
  con informe, perfil e inspección de cada archivo.
- Comprobación de lo exportado (`inspect_pdf`, `inspect_raster`): tablas xref, objetos, páginas, cajas, fuentes
  incrustadas, tintas y capas; modo, perfil y resolución de las imágenes.

Lo que **no** hace, a propósito:

- **PDF/X-4 y PDF/X-1a**: no se generan ni se etiquetan. Exigen OutputIntent con el perfil y una validación
  independiente (callas pdfToolbox, Acrobat Preflight) que no hay en este equipo. En Exportar aparecen como no
  disponibles con el motivo.
- El PDF de arte va en CMYK con la conversión de Qt (sin el perfil ICC del fabricante); con perfil, TIFF/JPEG.
- El DXF/SVG de corte es geometría para el taller, no un archivo de máquina CNC (herramientas, velocidades y orden
  de corte los pone el taller).

## 4. Estado por fases

| Fase | Estado |
|---|---|
| 1 Foundation | **Hecha**: módulo en la navegación, modelo, lienzo, elementos, capas, biblioteca, guardado, autoguardado, recuperación, historial, versiones. |
| 2 Composition | **Hecha en lo básico**: multipágina con dobles páginas, lienzo libre que crece, textos, imágenes, formas, alinear, repartir, imán, márgenes, columnas, cuadrícula, maestras, numeración, maquetar fotos en páginas. Faltan plantillas de documento propias de FLOW (hoy: preajustes + «Abrir en Graphics»). |
| 3 Creative modules | **Parcial**: álbumes (cubierta y lomo con el fabricante), presentación/diagrama/experiencia como tipos de documento. Pendiente: STORY (secuencias, capítulos, línea temporal), BRAND con interfaz (el modelo de marca existe), conectores de diagrama, modo presentación a pantalla completa. |
| 4 Ecosystem | **Hecha en lectura y vínculos**: Events (con su análisis), Studio, Edits, Graphics y Vector a la biblioteca; vínculos con aviso de cambios; una página a Graphics. Pendiente: arrastrar desde otro entorno directamente, abrir un recurso en su módulo con doble clic. |
| 5 Collaboration | **Hecha con Google Drive** (sección 5): GALLERY (el cliente elige favoritas) y REVIEW (aprueba o pide cambios por página). Sin probar con una cuenta real de Drive. |
| 6 Export & Intelligence | **Hecha la parte de imprenta** (sección 3). Pendiente: DELIVERY con perfiles de calidad para web/redes, sugerencias de composición e IA narrativa con los modelos locales. |

Pruebas: `tests/test_flow.py` (27: modelo, historial, guardado y recuperación, biblioteca, vínculos, render y
archivos exportados reales) y `tests/test_flow_share.py` (6: veredictos, publicar/actualizar/papelera, comentarios,
respuestas, favoritas a la biblioteca, guardado en el documento, peticiones de `drive.py` y la pestaña, con un Drive
en memoria). Selftest del build: documento con foto y vector enlazados, versión, PDF con TrimBox, PDF técnico con
«CutContour», preflight y el módulo de compartir.

## 5. GALLERY y REVIEW por Google Drive (`flow_share.py`, pestaña «Compartir»)

Decisión de David (diciembre de 2026): se comparte por **Google Drive**, con la misma conexión OAuth de Events
(`drive.py`, credencial «App de escritorio» en `%APPDATA%\PhootFlow\client_secret.json`). Nada pasa por Supabase.

- **Qué es**: cada compartición (`doc["shares"]`, guardada en el `.pfflow`) es una carpeta en *Mi unidad* con el
  enlace «cualquiera con el enlace puede comentar». Galería = fotos de la biblioteca (las seleccionadas o las que se
  ven), JPG de 2048 px. Revisión = páginas del documento (todas o las elegidas, por id de página) a ~2400 px.
- **El cliente** abre el enlace: ve sin cuenta y comenta cada archivo en el visor de Drive; **para comentar necesita
  iniciar sesión con Google** (es como funciona Drive, no se puede evitar con este enfoque).
- **Comentarios**: «Comentarios» los trae todos; `verdict` los clasifica por el texto (aprueba: «perfecta», «sí»,
  «❤»…; pide cambios: «cambia», «quita», «no me gusta»…; si no, nota). Estado de cada archivo = el último
  comentario con veredicto; un cambio resuelto ya no cuenta. Es heurístico: clic derecho → «Marcar: …» lo fija a mano
  (sobrevive a republicar). Responder y «Resolver» escriben en Drive.
- **Publicar otra vez** solo sube lo nuevo, **sustituye el contenido** de lo que cambió (mismo archivo: el cliente
  conserva el enlace y los comentarios) y manda a la **papelera de Drive** (recuperable) lo que se quitó.
- **Dejar de compartir** quita el permiso «cualquiera con el enlace»; no borra nada. «Quitar de Flow» no toca Drive.
- **Favoritas**: «Más» → marcarlas con ★ y la etiqueta «cliente: <nombre>» en la biblioteca, o crear una colección.
- Las comparticiones **no entran en deshacer ni al restaurar una versión** (se perderían los ids de Drive y se
  duplicarían archivos); cada operación guarda el documento al momento.
- La red va en un hilo; los JPG se hacen antes en el hilo de la interfaz (Qt pinta ahí).

Pendiente: probarlo con una cuenta real de Drive; un PDF de la revisión además de los JPG; aviso de comentarios
nuevos sin pulsar el botón.
