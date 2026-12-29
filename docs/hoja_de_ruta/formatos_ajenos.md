# Formatos de otros programas (D-431)

Plan corto de la línea «abrir y guardar archivos de la competencia». La lleva la sesión de FLOW (composición), que
también lleva la pieza común; PSD lo hace la sesión de EDITS y PDF/AI la de VECTOR, las dos con la pieza común.

Reglas de todas las piezas:

- **Un archivo de fuera es un dato sin confianza.** XML sin DOCTYPE ni entidades, ZIP con topes y sin rutas que
  salgan, ningún enlace a internet, nada fuera de la carpeta del archivo (y de su «Links»).
- **El original no se toca.** Abrir crea un documento nuevo de PhootFlow; guardar escribe un archivo nuevo, nunca
  encima de otro sin preguntar.
- **Nada se pierde en silencio**: cada pieza devuelve un informe «Conservado · Cambiado · No se ha podido».
- Solo con lo instalado: biblioteca estándar, Qt, OpenCV, Pillow y, con el sí de David, `psd-tools` 1.29.0 (con
  `attrs`) y `pypdfium2` 5.16.0 (en requirements.txt, tools/compilar.py y assets/TERCEROS.md; cargan con Smart App
  Control). Nada más. Sin ingeniería inversa de formatos cerrados (D-242) ni código GPL.
- Las pruebas usan archivos escritos por nosotros; cada informe dice si se ha probado con archivos reales del otro
  programa (`NOT_TESTED`). La carpeta `00 - GESTION/` guarda los de David para probar a mano: nunca van al repositorio.

## 1. Lo que abre y guarda hoy cada módulo (comprobado en el código, 25/12/2026)

| Módulo | Abre (documento propio y lo que entra) | Guarda / exporta |
|---|---|---|
| EVENTS | RAW de LibRaw, JPEG, PNG, TIFF 16 bits, WebP, BMP, AVIF, HEIC/HIF (`engine.RAW_EXT`, `IMG_EXT`); NEF HE vía Adobe DNG Converter | JPG de entrega, XMP para Lightroom (nunca pisa uno existente), `Originales.zip`, `.phootflow` |
| STUDIO | Las mismas fotos; presets de Lightroom `.xmp`/`.lrtemplate` (`SE.lightroom_to_settings`), LUT `.cube`, perfiles ICC | JPG, TIFF 16 bits con ICC, presets propios `.json` |
| EDITS | Foto + capas de imagen JPEG/PNG/WebP; `.pfvector` y SVG como capa (`edits_vector`) | `EE.FORMATS`: JPG, PNG, WebP, AVIF, TIFF 16, TIFF CMYK, PDF de imagen, GIF; vectorizado SVG/PDF/EPS/DXF |
| GRAPHICS | Diseño `.json`; fotos y RAW, SVG (`svg_to_vector`, untrusted), `.pfvector` enlazado | `EXPORT_FORMATS`: PDF vectorial de imprenta, SVG, PNG, JPG, WebP, AVIF, TIFF (CMYK), GIF, PDF de imagen, MP4, BMP; vectorizado SVG/PDF/EPS/DXF |
| VECTOR | `.pfvector`; SVG (`vector_svg.parse_svg(untrusted=True)`), DXF (`vector_technical_dxf`), fotos | SVG, PNG, PDF (`vector_pdf`), EPS, PS y DXF (`vector_export`), DXF de la capa técnica |
| FLOW | `.pfflow`; texto `.txt .md .docx` (`flow_text.read_text_file`), CSV/XLSX (`flow_merge`), fotos, `.pfvector`, SVG, diseños de Graphics, vídeo, fuentes; perfiles de taller con referencias PDF/SVG/DXF/AI/EPS (solo se guardan, no se interpretan) | PDF de imprenta con TrimBox/BleedBox (`production`), PDF técnico, SVG/EPS/DXF técnicos, paños, PNG/JPEG/TIFF con ICC, EPUB 3, entrega web, paquete |
| FASHION | `.pffashion`; imágenes, SVG (saneado), diseños de Graphics | PNG 4K, GLB, MP4, ficha técnica PDF, zonas PNG/SVG/PDF para DTF |

Nadie abre todavía IDML, PSD, AI ni PDF como documento editable: lo de fuera entra como imagen o como vector
suelto. **Desde este commit FLOW abre IDML** (ver §4).

## 2. Por formato: a qué módulo va y qué pasa

| Formato | Módulo | Queda editable | Se convierte en imagen | Se pierde (va al informe) | Pieza, quién |
|---|---|---|---|---|---|
| **IDML** (InDesign; Affinity lo exporta) | FLOW | Páginas y medidas (también de otro tamaño), sangrado, márgenes, columnas, páginas enfrentadas, maestras izq./dcha., marcos de texto enlazados = historias, estilos de párrafo y carácter con herencia, colores con nombre (CMYK y Lab guardados), fotos enlazadas, formas, líneas y curvas, grupos, giro, opacidad, ocultos/bloqueados, número de página | PDF/EPS/página colocados (como imagen de su archivo) | Sombras y efectos, modos de fusión, sesgo y reflejo, sangrías y espacio entre párrafos, tracking, varias columnas en un marco, varias fuentes en un marco, tablas (a texto con tabuladores), notas al pie (entre corchetes), objetos anclados, texto en trazado, capas (al orden de la página), degradados (al primer color), objetos interactivos | `interchange/idml_read.py` (hecho); guardar = `idml_write.py` (segunda pieza) — FLOW |
| **PSD / PSB** | EDITS (foto con capas); GRAPHICS (maquetas y diseños) | Capas de píxeles con su nombre, orden, visibilidad, opacidad, modo de fusión y máscara; grupos. Los textos y efectos de capa: `psd-tools` los da como datos, así que al abrir se pueden rehacer como capa de texto o efecto de PhootFlow cuando haya equivalente | Capas de ajuste y objetos inteligentes sin equivalente; textos y efectos sin equivalente (con su imagen ya pintada del PSD) | **Al guardar PSD, `psd-tools` no edita textos ni efectos**: se escriben como capas de píxeles ya pintadas (se dice en el informe); lo que no lea `psd-tools` | **Hecho (25/12/2026):** `interchange/psd_read.py` y `psd_write.py`; EDITS abre y guarda (`edits_psd`, `edits_psd_ui`), GRAPHICS abre (`graphics_psd`; no guarda PSD). Sombra, resplandor, trazo y color encima, con código propio. Sin `scipy` (no se instala), las curvas, el tono y los degradados que van dentro de un grupo hecho imagen no se pintan, y el informe lo dice. Probado con 681 archivos de verdad (§4 ter) |
| **PDF** y **AI** con PDF dentro | VECTOR (una página = una mesa); FLOW para documentos de varias páginas más adelante | Trazados, rellenos y trazos, texto como texto (si la fuente se reconoce) | Imágenes y sombreados complejos | Capas de Illustrator, efectos «en vivo», tintas especiales sin nombre | `interchange/pdf.py` con `pypdfium2` 5.16 — lo reparte la coordinadora (VECTOR) |
| **SVG** | VECTOR, GRAPHICS, EDITS, FASHION | Ya hoy (`vector_svg` untrusted, `svg_to_vector`) | Filtros, máscaras complejas | Ya se cuentan como ignorados: pasar ese recuento al informe común | Repaso — FLOW / VECTOR |
| **EPS** | VECTOR | Solo lo que escribimos nosotros (sin intérprete PostScript) | — | Se dirá «abre el EPS en su programa y expórtalo a PDF o SVG» | Repaso |
| **DXF** | VECTOR (capa técnica) | Ya hoy (`sketch2d.dxf`, unidades preguntadas) | — | Ya lleva informe propio: pasarlo al común | Repaso |
| **XMP, .lrtemplate** | STUDIO | Ya hoy | — | Ya cuenta lo ignorado | Repaso + catálogos de Lightroom (`.lrcat`, SQLite) y estilos de Capture One (`.costyle`, XML) |
| **OpenRaster `.ora`, Krita `.kra`** | EDITS | ZIP + XML documentado: capas de píxeles | — | Lo que no sea píxeles | Después |
| **GIMP `.xcf`, Sketch** | EDITS / GRAPHICS | Según su documentación pública | — | — | Después |
| **DWG** | VECTOR | Por el programa del usuario (ODA File Converter o su CAD) → DXF | — | — | Después |
| Cerrados: Affinity, CorelDRAW, Figma, Clip Studio | — | Por su exportación: Affinity → IDML/PSD/PDF/SVG; Corel → PDF/SVG/AI; Figma → SVG/PDF; Clip Studio → PSD | — | — | Textos de ayuda «cómo traerlo» |

## 3. Pieza común (sin Qt): `interchange/`

**Lo que usa cada pieza nueva (PSD, PDF/AI, y las que vengan):** leer el archivo con `safe` (o, si lo abre la
biblioteca, comprobar antes tamaño y ruta con `safe`), construir el documento del módulo de destino con sus propias
funciones, rellenar un `report.Report` y devolver `(documento, Report)`; la ventana enseña el informe con
`interchange_ui.show_report`. Abrir nunca escribe junto al original; guardar escribe un archivo nuevo.

- `interchange/report.py` — `Report(source, fmt, direction="open"|"save")` con `kept(qué, n, how, where)`,
  `changed(qué, cómo, n, where)`, `failed(qué, por qué, n, where)` y `note(texto)`. Agrupa lo igual con su número,
  guarda hasta `WHERE_MAX` sitios («página 3»), `summary()`, `lines()` (texto llano por apartados), `to_dict()`
  (para la IA y las pruebas), `clean`. Las mismas palabras en todos los formatos.
- `interchange/safe.py` — `SafeZip` (topes de entradas, tamaño por entrada, total y relación de compresión; nombres
  con «..», absolutos o con unidad se rechazan; nunca extrae al disco), `parse_xml` (rechaza DOCTYPE/ENTITY antes de
  leer), `resolve_link(uri, carpeta)` (solo dentro de la carpeta o su «Links»; internet y otras carpetas = motivo
  escrito), `UnsafeFile`.
- `interchange_ui.py` — `ReportDialog`/`show_report`: diálogo provisional con estilos comunes (`h`, `muted`,
  `warn`, `primary`); la ventana definitiva la dibuja la sesión de diseño.
- Cada formato es un módulo `interchange/<formato>_read.py` / `_write.py` que construye el documento **del
  módulo de destino con sus propias funciones** (`flow_model`, `flow_text`, `edits_engine`, `vector_model`…) y
  devuelve `(documento, Report)`. Lo que ya existe se reutiliza: `vector_svg.parse_svg(untrusted=True)` y
  `ai_core.vectorize.sanitize` para SVG, `sketch2d.dxf` para DXF, `production`/`pdf_cmyk` para escribir PDF,
  `flow_text` para estilos e historias.

## 4. Primera pieza: IDML → FLOW (hecha)

- `interchange/idml_read.py`, `read(ruta, fonts=None) -> (doc, Report)`; solo `zipfile` + `xml.etree`.
- Medidas: puntos → px del documento de imprenta (300 ppp), documento en mm. Cada pliego trae sus páginas con
  `ItemTransform`; cada objeto se lleva de su sistema al de la página donde cae su centro (lo de la mesa de montaje
  va a la más cercana y se dice). Giro y escala salen de la matriz; sesgo y reflejo se quitan y se dicen.
- Maestras: una maestra de FLOW por página de la maestra («A-Maestra · izquierda/derecha»); cada página toma la de
  su lado. `<?ACE 18?>` → `{pagina}`; otros caracteres especiales se quitan y se cuentan.
- Texto: los marcos enlazados (`PreviousTextFrame`/`NextTextFrame`) forman una historia de FLOW con sus marcos en
  orden; el estilo de párrafo de la historia es el más usado; tamaño, negrita, cursiva, color, subrayado, tachado,
  volado y estilo de carácter van por tramos (`runs`, `cs`). Las inserciones dentro del marco (inset) achican la caja.
  Con una QApplication viva se aplican estilos y se reparte el texto; si no, lo hace FLOW al abrirlo.
- Estilos: solo los del IDML (más «[Sin estilo de párrafo]»), con `based_on`; interlineado = absoluto / tamaño.
- Colores: RGB, CMYK (sin perfil: aproximado, los valores originales en `doc["interchange"]["colors"]`), Lab, tintes;
  degradados al primer color.
- Fotos: `Link/@LinkResourceURI` solo si el archivo está en la carpeta del IDML o en `Links/`; si no, marco vacío
  con su nombre y aviso. Encuadre centrado (el de InDesign no se traslada aún).
- Fuentes: con `fonts` (familias instaladas) se dicen las que faltan; sin ella, lo que diga `Fonts.xml`.
- En FLOW: Abrir… acepta «InDesign o Affinity (IDML)»; `FlowView.import_idml` crea el documento nuevo, lo guarda en
  los documentos de FLOW y enseña el informe.
- **Probado con archivos de verdad (29/12/2026)**, de proyectos con licencia libre en
  `C:\Proyectos\PhootFlow Pruebas Formatos` (solo en local, nunca en el repositorio): los 39 IDML de SimpleIDML (BSD)
  e idml-to-pdf (MIT). **Abren los 39** (antes 32: los 7 que no traen «[No paragraph style]» caían, 8b6ac9fb).
  Comparados con su PDF (página pintada con PDFium al mismo tamaño; diferencia media 0–255 y % de píxeles que se
  apartan más de 32):

  | Archivo (idml-to-pdf) | PDF de referencia | Medida | Dif. media | % > 32 | Lo que se ve |
  |---|---|---|---|---|---|
  | 4pages (4 páginas) | el de **InDesign** | 210 × 297 igual | 2,2–2,3 | 4,4 | igual; el texto con otra fuente (la del archivo no está instalada) |
  | rectangle | el de idml-to-pdf | igual | 6,3 | 7,7 | igual de forma |
  | font_loading | idml-to-pdf | igual | 7,6 | 13,0 | fuentes sustituidas |
  | open_path | idml-to-pdf | igual | 9,4 | 9,9 | forma igual; **arreglado**: los trazados abiertos perdían el relleno (0f285b36) |
  | textframe | idml-to-pdf | igual | 15,4 | 15,5 | colores como dice el IDML; fuentes sustituidas |
  | basic_shapes | idml-to-pdf | igual | 16,2 (antes 21,0) | 2,4 (antes 8,1) | ver abajo |
  | plain_text | — (no trae PDF) | — | — | — | abre |

  Ojo: los PDF «expected» de idml-to-pdf los pinta ese programa, no InDesign, y a veces se equivoca: en open_path el
  IDML dice trazo rojo oscuro de 4 pt y relleno naranja (como sale en FLOW); su PDF lo pinta azul y fino. Lo único
  pintado por InDesign es 4pages (en textframe pasa igual: el IDML dice fondo cian claro y borde azul oscuro, como sale
  en FLOW). Visto en las imágenes y **arreglado** (29/12/2026): las mayúsculas de estilo (`Capitalization="AllCaps"`,
  también en el tramo; si solo es una parte, se escribe en mayúsculas), lo que el párrafo y los tramos tienen en común
  (alineación, tamaño, fuente, negrita) pasa al marco y a `over` de la historia, el fondo y el borde de los marcos de
  texto, y lo pegado dentro de un marco (el grupo de basic_shapes; sin recortar al marco, y el informe lo dice). Con
  esto basic_shapes pasa de 21,0 a 16,2 (% > 32: de 8,1 a 2,4). Queda:
  - Una fuente que no está instalada la sustituye Qt por cualquiera (aquí Raleway → «3ds Light», fina: la negrita no se
    ve). Es del pintor de texto común de GRAPHICS; pasado a su sesión.
  - Con esa fuente sustituida, la segunda línea de los títulos no cabe en el marco y queda desbordada.
  - El color de fondo de la página sale con otro tono (CMYK sin perfil, fórmula simple).
  - Sin partición de palabras ni el interlineado exacto de InDesign.
  SimpleIDML no trae PDF: de esos 32 solo se ha comprobado que abren.

## 4 bis. PDF y AI → VECTOR (hecha, 25/12/2026)

- Motor `interchange/pdf.py` (PDFium), textos y medida en `vector_pdf_open.py`, ventana en `vector_pdf_open_ui.py`.
- Cada página, una mesa a su tamaño ya cortado. Exacto: trazados, trazos, opacidad, recortes, grupos, capas con nombre,
  imágenes. Los degradados y las fusiones se reconocen por lo que PDFium pinta y se comprueban; lo que no se reconoce
  (tramas, máscaras suaves complejas) entra como imagen de esa zona.
- Textos: editables si la fuente está instalada; si no, contornos o editables con otra parecida.
- Al abrir se pintan las primeras 6 páginas y se comparan con PDFium; el informe dice el parecido.
- GRAPHICS y FLOW: la página elegida se guarda como dibujo de VECTOR nuevo y se coloca.
- No se puede: AI sin PDF dentro, EPS, lo propio de Illustrator (efectos «en vivo», mallas), tintas planas y CMYK (entran
  en RGB), miter de los trazos y regla de relleno de los recortes (PDFium no los da).
- **Probado con dos AI de verdad (29/12/2026)**: `android/components.ai` y `ios/components.ai` de nativeBaseSketch (MIT),
  una mesa de 3995 × 3009 px cada uno, con su PDF dentro. Comparados con su propia vista (la página pintada por PDFium):

  | Archivo | Abrir | Objetos | Igual (`same`) | Dif. media | Lo dibujado que coincide (`ink`) | Informe |
  |---|---|---|---|---|---|---|
  | android | 6,7 s | 222 trazados, 245 rect., 315 textos, 155 imágenes, 332 grupos | 98,6 % | 1,7 | 98,3 % | 23 cambios |
  | ios | 24,3 s | 510 trazados, 155 rect., 16 textos, 168 imágenes | 98,5 % | 1,8 | 97,9 % | 474 cambios |

  Mirado al lado: igual salvo **las miniaturas redondas, que salen cuadradas** (se pierde el recorte circular de la
  imagen) y textos con otra fuente. Sin archivos de InDesign, Affinity ni Corel exportados a PDF todavía.

## 4 ter. PSD y PSB con archivos de verdad (29/12/2026)

Los 681 PSD/PSB de psd-tools (MIT, su batería de pruebas: casi todos son archivos pequeños hechos para probar una cosa
concreta) y los 2 de nativeBaseSketch (MIT), en `C:\Proyectos\PhootFlow Pruebas Formatos`, solo en local. Cada uno se
construye en EDITS (`edits_psd.import_psd` + `render_final`) y en GRAPHICS (`graphics_psd.import_psd` +
`render_image`) y se compara con la imagen acoplada que el propio archivo lleva dentro (`Psd.merged`, sobre blanco):
diferencia media 0–255.

- **Abren 680 de 681.** El que no: `4x4_16bit_multichannel.psd`, multicanal, con su aviso claro.
- 20 no llevan imagen acoplada (no hay con qué comparar). **658 comparados**, sin un solo error al construir.

| | Mediana | Media | ≤ 2 | ≤ 8 | > 20 |
|---|---|---|---|---|---|
| EDITS | 1,7 | 12,6 | 338 (51 %) | 444 (67 %) | 116 (18 %) |
| GRAPHICS | 1,9 | 12,7 | 332 (50 %) | 443 (67 %) | 116 (18 %) |

GRAPHICS sale casi igual que EDITS porque construye a partir de él. Los 20 peores, mirados al lado de su imagen:
- **Modos de fusión sobre lo transparente** (`blend-modes`, 31 archivos, media 48): tres elipses de forma con modo
  «Tono», «Color», «Superponer»… sobre un lienzo vacío. Photoshop las enseña tal cual donde no hay nada debajo; en
  PhootFlow casi desaparecen. Era un fallo de la mezcla de EDITS; **corregido** (media 48,6 → 3,6).
- **Cortar a través** (knockout, 5 de los 20; `transparency`, media 45): no se tiene; sale el color de la capa.
- **Mezclador de canales y corrección selectiva**: hechos (30/12/2026). En RGB, a 0,17 y 0,19 de media de lo que guardó
  Photoshop. En un archivo CMYK sus números son de tintas: no se traen, el informe lo dice y la capa oculta «Como lo
  guardó Photoshop» está para compararlo. Siguen sin tenerse la consulta de colores (LUT) y el mapa de degradado.
- **Luz intensa y mezcla definida**: hechas. Solo fallaban en 0 y en 255; `rgb-blend-modes` queda a 0,20 de media. Las
  capas guardadas antes se ven igual que siempre (`blend_v`).
- **Lab** (`lab-color-swatches`): sale en blanco y negro.
- **Doble trazo de efecto** (`double-stroke-effects`): no sale nada de la forma ni de los dos trazos.
- `clipping-alpha` (6 de los 20): la imagen acoplada que traen es **magenta plano**; no sirve de referencia, no cuenta
  como fallo nuestro.

**Los dos de nativeBaseSketch, diseños de interfaz de verdad** (iOS 6485 × 5096 y Android 7882 × 5097, cientos de capas, textos y efectos): EDITS 0,002 y 0,11, GRAPHICS 0,55 y 0,55 (≈ 0,1 % de píxeles que se apartan): **iguales**. Tardaban 13–15 min cada uno construyendo en los dos módulos seguidos; desde el 30/12/2026, en EDITS 67 s el de iOS y entre 110 y 160 s el de Android, y en GRAPHICS 51 s el de iOS (el de Android no se ha medido).

Ningún archivo de David hecho en Photoshop todavía.

## 5. Siguiente

1. Guardar IDML desde FLOW (`idml_write.py`): páginas, maestras, historias enlazadas, estilos, colores y fotos
   enlazadas; ida y vuelta FLOW → IDML → FLOW en las pruebas; informe de guardar (lo que FLOW tiene y InDesign no:
   efectos de texto, tablas de FLOW, conectores, vídeo).
2. Encuadre de las fotos del IDML (matriz de la imagen dentro del marco → `zoom`, `fx`, `fy`).
3. Pasar al informe común los recuentos que ya hacen SVG, DXF y los presets de Lightroom.
4. Probar con IDML reales de David (`00 - GESTION/`), sin subirlos.
