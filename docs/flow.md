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
| 2 Composition | **Hecha en lo básico**: multipágina con dobles páginas, lienzo libre que crece, textos, imágenes, formas, alinear, repartir, imán, márgenes, columnas, cuadrícula, maestras, numeración, maquetar fotos en páginas. Plantillas de documento propias (sección 9). |
| 3 Creative modules | **Casi hecha**: álbumes (cubierta y lomo con el fabricante), presentación a pantalla completa (sección 6), diagramas con conectores (sección 6), BRAND con interfaz (sección 6). STORY: maquetar con fotos por capítulos (sección 9). Pendiente: línea temporal visual. |
| 4 Ecosystem | **Hecha**: Events (con su análisis), Studio, Edits, Graphics y Vector a la biblioteca; vínculos con aviso de cambios; una página a Graphics; abrir un recurso en su módulo (doble clic en el lienzo o «Abrir en…» en la biblioteca; `Shell.open_from_flow`). Pendiente: arrastrar desde otro entorno directamente a Flow. |
| 5 Collaboration | **Hecha con Google Drive** (sección 5): GALLERY (el cliente elige favoritas) y REVIEW (aprueba o pide cambios por página). Sin probar con una cuenta real de Drive. |
| 6 Export & Intelligence | **Hecha la imprenta** (sección 3) **y DELIVERY** para pantalla (sección 6). Sugerencias de composición (`flow_suggest`, sección 10) e IA narrativa (sección 13) hechas. |

Pruebas: `tests/test_flow.py` (27: modelo, historial, guardado y recuperación, biblioteca, vínculos, render y
archivos exportados reales), `tests/test_flow_compose.py` (8: conectores, marca, entrega, presentación, abrir en su
módulo), `tests/test_flow_text.py` (9: marcos enlazados, reparto, estilos, importar texto) y `tests/test_flow_merge.py` (7: texto
alrededor de objetos, combinar datos) y `tests/test_flow_share.py` (6: veredictos, publicar/actualizar/papelera, comentarios,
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

Hecho después: el informe de la revisión en PDF (`flow_review`) y el aviso de comentarios nuevos al abrir
(`flow_notify`, sección 11). Pendiente: probarlo con una cuenta real de Drive (depende de David).

## 6. Diagramas, presentación, marca, entrega y abrir en su módulo

- **Conectores** (`flow_model`: `add_connector`, `connector_points`, `connector_elements`, `refresh_connectors`):
  elemento `connector` con `from`/`to` (ids de la página), estilo recto, en codo o curvo, flechas al inicio y/o al
  fin, discontinuo, color, grosor y etiqueta. En el documento solo se guarda la relación; `flat_elements` lo
  convierte al pintar en vectores de Graphics (línea, flechas, recuadro y texto de la etiqueta, ids `<id>~linea`…),
  así que lienzo, miniaturas, PDF, SVG, entrega y «Abrir en Graphics» lo pintan sin saber nada de conectores. Sigue
  a sus extremos al moverlos; varios entre la misma pareja van en carriles paralelos; borrar un extremo borra sus
  conectores; duplicar página o selección los reasigna a las copias (`remap_ids`). En el lienzo se eligen cerca de
  la línea, no se mueven ni se escalan a mano. Elementos › Diagrama: «Conectar» (dos seleccionados, en el orden en
  que se eligieron) y «Encadenar» (varios, de arriba abajo y de izquierda a derecha). Graphics admite ahora `dash`
  en los trazados vectoriales (múltiplos del grosor).
- **Presentación** (`Presenter`): F5 desde el principio, Mayús+F5 desde la página actual (botón «Presentar»).
  → espacio clic avanzan, ← clic derecho retroceden, Inicio/Fin, N notas, B negro, Esc sale y deja el editor en la
  última página vista. «Avance automático al presentar…» (menú de la página, `page["advance"]` en segundos). Sin
  guías ni capas técnicas; la siguiente se prepara mientras se ve la actual.
- **Marca** (`BrandDialog`, `FM.apply_brand`): marcas de la biblioteca (compartidas entre documentos): nombre,
  paleta, tipografía de títulos y de texto, logotipos (recursos de la biblioteca; «Insertar en la página») y notas
  de uso; «Desde el kit de Graphics» (corregido: lee `title_font`, `body_font` y `logos` de `marca.json`).
  Aplicar: tipografías por el papel de cada texto (`role` al crearlo; los antiguos por tamaño y negrita) y, si se
  marca, colores al más parecido de la paleta (fotos, recursos enlazados, capas técnicas y transparentes no se
  tocan); se puede deshacer. La paleta del documento sale como colores personalizados del selector de color.
- **Entrega para pantalla** (`FR.DELIVERY`, `export_delivery_set`; Exportar › «Entrega para web y redes»): web
  2048 px ≤ 900 KB, web HD 3840 px, Instagram 4:5 y 1:1, historias 9:16, enlace 1200×630, WhatsApp 1600 px y
  correo 1200 px ≤ 400 KB; varios a la vez, una carpeta por perfil. JPEG sRGB con el perfil incrustado; en los de
  proporción fija la página se encaja entera sobre su color de fondo o llena el formato recortando; con peso
  máximo baja la calidad (hasta 60) y avisa si aun así no cabe.
- **Abrir en su módulo** (`flow.open_targets`, `FlowView.open_in` ← `Shell.open_from_flow`): fotos en Studio (o en
  Edits si vienen de Edits), diseños en Graphics, vectores y SVG en Vector. Al volver, el vínculo sale como
  cambiado y «Actualizar vínculo» trae la versión nueva.

STORY hecho (sección 8). Arrastrar desde otro entorno: el lienzo acepta lo que arrastran LIBRARY, la rejilla de
Events, la tira de Studio y el Explorador (rutas + `library.link.MIME`), también en la vista dividida. Fuera a
propósito: conectores que salgan de un lado elegido a mano (el lado lo elige el conector por la posición de las cajas).

## 7. Maquetación de texto: marcos enlazados y estilos (`flow_text.py`)

Funciones de maquetación al estilo de los programas de autoedición (Affinity Publisher, InDesign), con código propio.

- **Historias** (`doc["stories"][id]`): el texto entero de un artículo con sus tramos de formato y su estilo de
  párrafo; lo muestran uno o varios **marcos** de texto en orden (`frames`, de cualquier página). Cada marco es un
  texto normal de Graphics con `story`; `reflow` le pone el trozo que cabe, medido con el mismo QTextLayout que lo
  pinta (líneas enteras), así lienzo, PDF, SVG, entrega y Graphics no saben nada de historias. Se reparte al
  confirmar cada cambio y en vivo al cambiar el tamaño de un marco (solo se maqueta un trozo algo mayor que lo que
  cabe: 100 000 caracteres en 50 marcos ≈ 0,14 s).
- **Desbordado**: si sobra texto, el puerto de salida del último marco sale como + rojo, el panel lo dice y el
  preflight da error `overset`. «Continuar en páginas» añade páginas (misma maestra) con un marco por columna
  dentro de los márgenes hasta que quepa (`autoflow`; tras la primera mide cuánto cabe y añade el resto de golpe).
- **Enlazar**: con el puerto ▸ (abajo a la derecha del marco elegido) y clic en otro marco o en un sitio vacío
  (crea uno igual); o eligiendo varios y «Enlazar marcos» (en el orden en que se eligieron). Lo que tuvieran los
  otros marcos se añade al final, nada se pierde; enlazar en medio de la cadena lo intercala (`link_after`).
  «Desenlazar» saca un marco (el texto pasa a los demás; el último se queda con todo). Borrar un marco no borra
  texto. Duplicar un marco o una página da un texto suelto con lo que mostraba.
- **Colocar texto…**: .txt (UTF-8 o Windows), .md (títulos, listas, **negrita**, *cursiva*) o .docx (párrafos,
  negrita y cursiva; sin tablas ni imágenes) en las columnas de la página, continuando solo.
- **Estilos de párrafo** (`doc["styles"]["para"]`: fuente, tamaño, negrita, cursiva, color, alineación,
  interlineado, espaciado, mayúsculas, lista; `based_on` hereda lo que no define). Básicos Cuerpo, Título,
  Subtítulo, Pie de foto y Cita: en documentos de imprenta en puntos (10 pt el cuerpo, justificado), en los de
  pantalla relativos a la página. Lo que se cambia a mano en un texto con estilo queda como modificación
  (`over`, «+» en el panel, ↺ la quita). Cambiar un estilo cambia todos los textos que lo usan. Borrar uno deja a
  sus textos con su aspecto y a sus hijos heredando de su base. La marca cambia también las fuentes de los estilos.
- **Estilos de carácter** (`["char"]`: negrita, cursiva, subrayado, tachado, color, tamaño relativo), por palabras
  en «Editar artículo…» (doble clic en un marco de artículo: todo el texto, estilo de párrafo e importar).

Límite del motor de texto de Graphics: un marco tiene una sola fuente y un solo tamaño, así que el estilo de
párrafo es del marco o del artículo entero (títulos y destacados van en marcos propios). Fuera a propósito
(es el motor de texto común de GRAPHICS): estilos por párrafo dentro de un mismo artículo. Hechos después: cuadrícula base, tablas, notas al pie, índice, EPUB e IDML.

## 8. Texto alrededor de objetos y combinación de datos

- **Texto alrededor** (panel de propiedades de fotos y formas: «Rodear la caja» o «Rodear la forma», con su
  separación, por defecto 3 mm / 16 px; `el["wrap"]`, `el["wrap_gap"]`). `FT.update_wraps` pone en cada texto de la
  página (`wrap_ex`, coordenadas del texto) los objetos que lo pisan, también los de su maestra; elipses y marcos
  redondos van por su forma. El maquetado de Graphics (`G._text_layout` → `_wrap_slot`) coloca cada línea en el
  hueco libre más ancho y la baja si no queda hueco de al menos 2,5 alturas de letra: un lado por línea, no los dos
  a la vez. Los artículos se reparten de nuevo (el texto pasa al marco siguiente) y los textos sueltos crecen. En
  vivo al mover o redimensionar. Los textos girados no rodean.
- **Combinar datos** (`flow_merge.py`; Elementos › «Combinar datos…» o menú de la página): CSV (coma, punto y coma o
  tabulador; UTF-8 o Windows) o XLSX (primera hoja, leída sin dependencias). `{{Columna}}` en textos y artículos
  (sin distinguir mayúsculas ni espacios; el campo conserva el formato de su tramo) y «Campo de foto» en los marcos
  (`el["field"]`, ruta relativa a la hoja o completa). Plantilla = la página actual o todas por registro; o varios
  registros por página (columnas × filas: el diseño de uno en la primera celda dentro de los márgenes, se repite en
  las demás). Se crea un documento nuevo (la plantilla no cambia) con avisos de campos y fotos que faltan; máximo
  2000 páginas.

## 9. STORY, plantillas de documento e informe de revisión en PDF

- **STORY** (`flow_story.py`, botón «Maquetar con fotos…» en Páginas, `flow_story_ui.StoryDialog`): las fotos
  elegidas se ordenan por la hora EXIF (o el orden de Events, o como están), se parten en capítulos tras una pausa
  (`chapters`, 40 min por defecto) con página de título y `page["section"]`, y se reparten con plantillas de página
  (`LAYOUTS`, 1–4 fotos) eligiendo la que menos recorta (`best_layout`); las mejor puntuadas van solas (`heroes`).
  Antes rellena los marcos vacíos desde la página actual (`fill_frames`, la foto que mejor encaja entre las 4
  siguientes). No toca los archivos. Las páginas en blanco que siguen a la actual se usan antes de añadir otras
  (`reuse_blank`; el resultado dice `reused` y `blank_left`) y la densidad `fit` («Repartir en las páginas en
  blanco», preseleccionada con dos o más) elige los grupos de `FIT_SIZES` con los que las fotos llenan esas páginas
  sin pasarse (`blank_after`, `_fit_density`). Las destacadas son las `heroes` mejores: con empates, solo hasta la
  cuenta (si todas valen igual no van todas solas).
- **Plantillas** (`flow_templates.py`, «Desde plantilla…» en el inicio, `TemplateDialog` con miniaturas y marcos en
  gris): revista y álbum de boda, menú A5, propuesta 16:9, moodboard, tríptico, credenciales 2×4 y diploma (estas dos
  con `{{Campo}}` para combinar datos). Diseños propios, en fracciones de la página, con los estilos de texto.
- **Informe de revisión en PDF** (`flow_review.py`, «Informe de revisión en PDF…» en el menú de la compartición):
  portada con resumen e índice y una página por archivo con su imagen, estado en color y comentarios con
  respuestas; filtro por estado. `preview_pages` pinta lo mismo en QImage (pruebas).

Pruebas: `tests/test_flow_story.py`.

## 10. Índice de contenidos, tablas y sugerencias de composición

Enganche en la ventana: `flow_extras.py`, secciones de Elementos «Índice y tablas» (grupo Texto: «Índice…» con los
niveles y el título, «Actualizar índice» y el aviso «no está al día» con `outdated`; «Tabla…» vacía o desde una hoja,
«Editar tabla…» con celdas, filas, columnas y cabecera) y «Sugerencias de composición» (grupo Diseño: las
distribuciones con su vista previa y lo que recortan; aplicar es un paso de deshacer). Al guardar cada paso
(`FlowView.commit` → `after_change`), lo escrito o movido en el lienzo pasa a su tabla (`sync_from_elements`) y las
tablas borradas se olvidan (`prune`). Pruebas de la ventana en `tests/test_flow_engines_ui.py`.

- `flow_toc.py`: índice generado desde el nombre de sección de las páginas y los textos con estilo «titulo» o
  «subtitulo» (en un artículo, su primer marco). Son textos normales marcados `toc` (entrada con sangría por nivel y
  número a la derecha, `toc_ref` = id de la página: sobrevive a reordenar). `build(doc, i)` lo pone en la página i y
  sigue en páginas nuevas (`toc_page`) si no cabe; `outdated` dice si ha cambiado algo; `update` lo rehace donde
  estaba; `remove` lo quita con sus páginas vacías. `doc["toc"]` guarda sitio y niveles.
- `flow_table.py`: tabla en `doc["tables"][id]` (filas, anchos en fracciones, cabecera, estilo `STYLE`) dibujada
  como un grupo de rectángulos y textos de Graphics marcados `table`/`cell`: la pintan, exportan y llevan al PDF
  todos sin saber de tablas. El alto de cada fila es el del texto más alto. Filas, columnas, celdas, anchos, estilo,
  `from_sheet` (CSV/XLSX con `flow_merge.read_table`), `sync_from_elements` (lo movido o escrito en el lienzo pasa
  a la tabla) y `prune` (tablas sin elementos tras borrar).
- `flow_suggest.py`: para las fotos de una página, otras distribuciones (las de STORY para 1–4, cuadrículas para
  más) con el orden de fotos que menos recorta, dentro del hueco que dejan los textos de arriba o abajo; `loss` y
  `better` frente a lo que hay. `apply` solo cambia la caja de los marcos (encuadre centrado); nada de IA en la nube.

Pruebas: `tests/test_flow_layout_tools.py`.

## 11. Cuadrícula base, EPUB y comentarios sin leer

Enganche en la ventana (`flow_extras.py`): sección «Cuadrícula base» de Elementos (grupo Texto: «Usar» con el paso,
que empieza en `suggest_size`, «Ver» las líneas en el lienzo dentro de los márgenes —no se exportan—, «Ajustar textos
de la página» y «Ajustar estilos de párrafo»; cada cambio es un paso de deshacer); «Libro electrónico EPUB 3 (diseño
fijo)…» en Exportar, con las páginas elegidas; los comentarios de un archivo compartido cuentan como leídos al verlos
en Compartir (`mark_seen`), y al abrir un documento con comparticiones, si Drive ya está conectado (nunca pide
permiso), `check` lee en segundo plano y lo nuevo sale en el estado del documento (`message`).

- `flow_baseline.py`: `doc["layout"]["baseline"]` = {size, offset, show} (`set_grid`, `suggest_size` = paso de
  línea del cuerpo, `lines(doc, i)` para pintarla). `snap_text`/`snap_page` ponen un interlineado múltiplo del paso y
  bajan el marco hasta que la primera línea base cae en la cuadrícula (con estilo, en `over`; una historia, entera);
  `snap_styles` lo hace en los estilos de párrafo; `on_grid` comprueba. Medido con las mismas métricas que pinta
  Graphics (`G._text_layout`: líneas cada alto de fuente × `line`).
- `flow_epub.py`: EPUB 3 de diseño fijo (`pre-paginated`): cada página como JPEG con el pintor del PDF y su texto en
  una capa transparente (buscar, seleccionar, leer en voz alta); índice desde `flow_toc.entries` o las páginas;
  dobles páginas con `page-spread-*`; `doc["epub_id"]` se conserva entre exportaciones. No es refluible.
- `flow_notify.py`: comentarios y respuestas de otros sin leer por compartición (`s["seen"]`; lo que había al
  empezar a vigilar se da por visto), `check(drive, doc)` sincroniza las publicadas y no para si una falla,
  `message` = la línea del aviso, `mark_seen` por compartición o archivo.

Pruebas: `tests/test_flow_extras.py`.

## 12. Línea temporal visual

`flow_timeline.py`: `build(doc, recs, …)` dibuja la jornada como una línea con un hito por momento (capítulos de
STORY por pausas de hora), su hora, su nombre y sus mejores fotos alternando arriba y abajo; elementos normales
marcados `timeline` (y `timeline_page` en sus páginas) y agrupados por hito. En lienzo libre, una página que se
alarga; en los demás, `per_page` hitos por página. `remove` la quita con solo sus páginas. Pruebas en
`tests/test_flow_timeline.py`. En la ventana (`flow_extras`): sección «Línea temporal» de Elementos (grupo Diseño)
con las fotos elegidas en Fotos: título, pausa, momentos por página (no en lienzo libre), fotos por momento y
«Momentos con la IA»; va detrás de la página actual y salta a ella. «Quitar línea temporal» quita la de la selección
(o la última). Desde otro entorno: se arrastra directamente (LIBRARY, Events, Studio, el Explorador).

## 13. IA narrativa

`flow_moments.py`: qué momento del evento cuenta cada foto (`MOMENTS`: preparativos, detalles, ceremonia religiosa o
civil, salida, pareja, familia y amigos, cóctel, banquete, discursos, tarta, primer baile, fiesta, niños, el lugar)
con la IA de escena local de Events (CLIP ViT-B/32, `scene_ai`) y los textos ya calculados en
`assets/flow/momentos_embeddings.*` (se rehacen con `tools/crear_embeddings_momentos.py`). Sin modelo, `classifier`
da None y todo sigue como antes. `analyze(photos, ai)` codifica cada foto a 448 px (de un RAW, su JPEG incrustado;
≈0,1 s por foto) con caché en `%APPDATA%\PhootFlow\flow\momentos.json` por ruta + fecha + tamaño; `chapters` parte
los capítulos de STORY donde el momento cambia de forma sostenida (`MIN_RUN` fotos seguidas tras suavizar) y los
nombra («Ceremonia», «Cóctel»…; solo con media ≥ `NAME_MIN`, si no la hora de siempre; dos seguidos iguales llevan
la hora; los nombres escritos mandan); `hero` elige la foto que abre cada capítulo y `boost` la pone sola en STORY;
`diverse` escoge fotos distintas entre sí. `flow_story.build(…, info=)` y `flow_timeline.build(…, info=)` lo usan si
se les pasa `info` (el resultado de `analyze`). Solo propone: lo que queda en el documento es texto y fotos normales.
En la ventana: casilla «Capítulos por momento (IA)» en «Maquetar con fotos…» (solo con el orden por la hora) y
«Momentos con la IA» en la línea temporal; `flow_extras.analyze_moments` corre `analyze` en un hilo con progreso y
Cancelar (sin el modelo de CLIP de Events lo dice y sigue por la hora). Pruebas en `tests/test_flow_moments.py` y,
de la ventana, en `tests/test_flow_engines_ui.py`.

## 14. Vídeo y tipografías

`flow_media.py`. Vídeo: un vídeo de la biblioteca se coloca como marco de imagen cuyo `path` es su cartel (fotograma
PNG en `%APPDATA%\PhootFlow\flow\carteles`, en caché por archivo + fecha + instante; por defecto al 10 %, como mucho
3 s) con `el["asset"]` = el vídeo y `el["video"]` = {t, loop, muted, autoplay, controls, duration}. Lienzo, PDF,
imprenta y miniaturas pintan el cartel sin saber de vídeo; `relink` del vídeo no toca el cartel (`video_path` lo busca
en `doc["assets"]`). `add_video`, `set_poster`, `refresh_posters` (otro equipo), `videos`, `notices` (en papel sale el
cartel, falta el archivo, formato que el EPUB no abre). El EPUB (`flow_epub`) mete los MP4/WebM y un `<video>` encima
de su cartel. Tipografías: `attach_fonts` anota en `doc["fonts"]` = {familia: recurso} las fuentes de la biblioteca y
las registra en Qt; `load_fonts` al abrir; `used_families`, `available` (para `production.preflight(..., fonts=)`),
`missing`, `unused_fonts` y `collect` (copia los archivos a la carpeta del paquete, sin pisar; la licencia es cosa de
quien entrega). En la ventana (`flow_extras`): sección «Vídeo» de Elementos (grupo Diseño: «Colocar vídeo…» con el
elegido en Fotos o uno del disco, «Cartel y opciones…» con el segundo del cartel, empezar solo, bucle, sonido y
controles; un paso de deshacer) y «Tipografías del documento» (grupo Producción: «Añadir fuentes…» de Fotos o del
disco, «Revisar fuentes» y el aviso de las que faltan). Al abrir, `on_open` = `load_fonts` + `refresh_posters`. El
preflight de la ventana pasa `fonts=` las disponibles y añade los avisos de vídeo (`extra_issues`). «Paquete de
producción» copia las fuentes usadas a `Fuentes/` y las mete en el ZIP (`package_fonts`). En la presentación
(`Presenter`), los vídeos se reproducen en su sitio, encima del cartel, con QtMultimedia (`PySide6-Addons`, en
`requirements.txt` y como `--hidden-import` en el build; el .exe crece ≈10 MB, la carpeta ≈22 MB, la instalación desde
el código ≈100 MB): los de «Empezar solo» al llegar a la página, los demás con un clic, que luego pausa y sigue; al
cambiar de página o salir se paran. Cada reproductor se borra en el acto tras soltar su salida y su archivo
(`_drop`): con `deleteLater`, uno que se borraba mientras otro empezaba abortaba el proceso en el hilo de FFmpeg. Sin
Addons, el clic abre el vídeo con el reproductor del sistema. Pruebas en
`tests/test_flow_media.py` y, de la ventana, `tests/test_flow_engines_ui.py`.

## 15. Notas al pie

`flow_notes.py`. La llamada es un tramo del texto de la historia `{"t": "3", "fn": id, "sup": True}`: Graphics
pinta `sup` volado (`QTextCharFormat.AlignSuperScript` en `_run_format`; `RUN_KEYS` admite `sup` y `fn`, así que
la llamada sobrevive a `clean_runs`). El texto de cada nota va en `s["notes"]` = {id: {text}}; `renumber` numera
por orden de aparición en la historia. `flow_text.reflow`, si la historia tiene notas, mide cada marco con `FN.fit`:
las notas de las llamadas que caen en él van a su pie y el texto cabe en el alto que dejan (tope `MAX_SHARE` del
marco); si una llamada no cabe con su nota, el marco se llena hasta justo antes y la llamada pasa al siguiente.
`place` crea o actualiza un elemento de texto bloqueado `fn_of` = marco (tamaño `NOTE_SCALE` del marco) y una raya
`fn_rule`, y los quita cuando ya no hay notas. Sin notas en ninguna historia, `reflow` no cambia nada (Graphics
tampoco: sin tramos `sup` el maquetado es el de siempre). Una nota cuya llamada desaparece no se borra: `orphans` y
`preflight`. En la ventana: el editor de artículos conserva las llamadas (propiedad `_UP_FN` del formato, volado;
lo que se escribe pegado detrás de una llamada sale como texto normal), con «Nota al pie…» en el cursor y la lista de
notas debajo (doble clic = editar, «Quitar nota» = nota y llamada; los números se rehacen solos); al aceptar,
`flow_extras.store_notes`. Sección «Notas al pie» de Elementos (grupo Texto: abrir el editor del artículo elegido o
«Notas del artículo…» para editar y quitar sin abrirlo) y los avisos de `preflight` en el de la ventana
(`extra_issues`). Pruebas en `tests/test_flow_notes.py` y, de la ventana, `tests/test_flow_engines_ui.py`.

## 16. Álbumes de laboratorio y presupuesto (FLW-13)

`flow_albums.py` (sin Qt) + `flow_albums_ui.py`. Cada perfil de fabricante puede llevar los álbumes de ese
laboratorio **tal como los escribe el usuario**: PhootFlow no trae medidas ni precios de nadie y lo vacío no se
supone. `profile["albums"]` = nombre, página cerrada en mm, páginas mínimo/máximo/de cuántas en cuántas, cubierta,
papel y grosor de hoja (para el lomo, `album_profile` → `production.spine_mm`), precio base con las páginas que
incluye, precio de cada tramo de páginas más y cubierta aparte; `album_extras` (caja, estuche… por álbum, página o
pedido) y `quote` (moneda, impuesto, envío por pedido, descuentos por cantidad `[[desde, %]]`).
`quote(perfil, álbum, páginas, tirada, extras)` sube las páginas al mínimo y al múltiplo (y lo dice), suma, aplica
el descuento, el envío y el impuesto, y sin un precio necesario no da total (dice cuál falta). `new_album_document`
crea el documento con la medida, páginas enfrentadas y el sangrado y zona segura del perfil (`production.album`);
`doc_issues` compara medida y páginas.
En la ventana: filas «Álbumes y presupuesto» en Fabricantes… (`AlbumDialog` para cada álbum, tabla de extras),
«Álbum de laboratorio» en el inicio, «Presupuesto…» en el bloque Imprenta y acciones `flow.file.new_album` y
`flow.file.quote` (Ctrl+K). Los precios no salen del equipo. Pruebas en `tests/test_flow_albums.py`.
Depende de David (con la tarifa de un laboratorio de verdad): el presupuesto en PDF para enviar al cliente (hoy,
texto para copiar) y precios por papel o acabado dentro de un mismo álbum.
