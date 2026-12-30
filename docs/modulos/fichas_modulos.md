# Fichas de los módulos de PhootFlow

Generado con `python tools/fichas_modulos.py` desde `assets/modulos/*.json`: se cambia en los JSON. Es la fuente única para las personas (bienvenida, ayuda, Academy) y para la IA (`module_cards.route`, que elige módulo). La licencia va aparte: la decide `workspaces.gate`, nunca la ficha.

## Resumen

| Módulo | Estado | En una frase |
|---|---|---|
| **Library** | Disponible · lugar común | El sitio donde está todo junto: cada archivo de cada módulo, ordenado por cliente, proyecto o marca. |
| **Events** | Disponible | Edita sola una sesión entera de fotos: elige las buenas, las iguala y te deja la entrega hecha. |
| **Studio** | Disponible | Revela y ajusta una foto con calma: luz, color, encuadre y estilo, sin estropear el original. |
| **Edits** | Disponible | Como un Photoshop: trabaja la imagen por capas y píxel a píxel. Retoca, recorta, pinta, quita, añade y mezcla elementos hasta montar la imagen que quieres. |
| **Graphics** | Disponible | Diseña piezas con fotos y texto en minutos: invitaciones, carteles, posts y tarjetas, con plantillas. |
| **Vector** | Disponible | Dibuja logos e ilustraciones que se ven nítidos a cualquier tamaño, de una pegatina a una valla. |
| **Fashion** | Disponible | Pon tu diseño en una prenda y mírala en 3D antes de fabricarla: camisetas, sudaderas, polos y equipaciones. |
| **Flow** | Disponible | Maqueta y prepara para imprenta lo que se fabrica: álbumes, catálogos y revistas, y también cartelería, lonas y rótulos a su medida real. |
| **Forms** | Disponible | Piezas en 3D con medidas exactas, para fabricar o imprimir en 3D. |
| **Sculpt** | Disponible | Convierte un dibujo por capas en una figura 3D y dale forma con pinceles. |
| **Render** | Disponible | Pon un objeto 3D en una escena con luz y materiales, y saca una imagen realista, como si lo hubieras fotografiado. |

## Studio, Edits, Vector y Graphics

**Studio revela la foto, Edits la transforma, Vector dibuja y Graphics compone.**

| Módulo | Con qué trabajas | Para qué | Se parece a |
|---|---|---|---|
| **Studio** | La foto entera, sin capas | Revelar luz, color y encuadre | Lightroom |
| **Edits** | Capas de píxeles | Retocar, pintar y hacer montajes | Photoshop |
| **Vector** | Trazos y formas, sin píxeles | Logos e ilustraciones que se amplían sin perder nitidez | Illustrator |
| **Graphics** | Piezas ya hechas, con fotos, textos y plantillas | Componer un cartel, un post o una invitación | Canva |

## Library

| | |
|---|---|
| En una frase | El sitio donde está todo junto: cada archivo de cada módulo, ordenado por cliente, proyecto o marca. |
| Para qué sirve | No es un módulo de edición: es el lugar común. Reúne las sesiones de Events, las fotos de Studio y Edits, los diseños, dibujos, documentos y prendas, sin moverlos de su carpeta. Busca por nombre o por lo que sale en la foto, dice dónde se usa cada archivo y lo abre en su módulo. |
| Cuándo usarlo | · No sabes dónde guardaste algo.<br>· Quieres ver todo lo de un cliente, una marca o un proyecto.<br>· Quieres saber en qué diseños se usa una foto o un logo.<br>· Quieres recuperar los originales de una sesión archivada. |
| Cuándo no (y cuál entonces) | · Quieres editar o crear algo: Library solo lo abre en su módulo. → **Events** |
| «Quiero…» | · Quiero encontrar las fotos de la boda de Laura y Marcos.<br>· Quiero ver todo lo que he hecho para el club.<br>· Quiero saber dónde he usado este logo.<br>· Quiero buscar fotos en las que salga una tarta. |
| Qué entra | · Lo que ya hay en los módulos y las carpetas que añadas. |
| Qué sale | · Nada nuevo: abre cada archivo en su módulo. |
| Si vienes de… | · **Adobe Bridge**: Ver y buscar todo, pero ordenado por clientes y proyectos y con dónde se usa cada archivo.<br>· **El catálogo de Lightroom**: Lo mismo para todo lo que hace PhootFlow, no solo las fotos. |
| Palabras | que use en, tener a mano, todo lo del proyecto, en que disenos, sale esta foto, donde guarde, todas las cosas de, todo lo de un cliente, encontrar, buscar, busco, donde esta, donde guarde, donde tengo, todo lo de, todo lo que he hecho, archivos del cliente, organizar mis archivos, donde se usa, donde he usado, recuperar originales, recuperar los originales, biblioteca, library, bridge, en las que salga, en las que sale, buscar las fotos, buscar fotos |
| De dónde sale | CLAUDE.md · library/, library_ui.py |

## Events

| | |
|---|---|
| En una frase | Edita sola una sesión entera de fotos: elige las buenas, las iguala y te deja la entrega hecha. |
| Para qué sirve | Para cuando vuelves de una boda, una comunión, un partido o una fiesta con cientos de fotos. Analiza la carpeta, aparta las movidas, desenfocadas, repetidas o con ojos cerrados, corrige luz y horizonte, propone el recorte, aplica el mismo estilo a todas y exporta la entrega en color y en blanco y negro. |
| Cuándo usarlo | · Tienes una carpeta con muchas fotos de una misma sesión (decenas o miles).<br>· Quieres que todas queden con el mismo estilo sin tocarlas una a una.<br>· Necesitas descartar las malas y quedarte con las buenas.<br>· Vas a entregar al cliente: carpetas por tamaño, ZIP de originales, enlace de Drive o XMP para Lightroom. |
| Cuándo no (y cuál entonces) | · Quieres trabajar una o pocas fotos con calma, ajuste a ajuste. → **Studio**<br>· Hay que retocar piel, quitar a alguien del fondo o hacer un montaje. → **Edits**<br>· Quieres hacer un álbum o un libro con las fotos ya editadas. → **Flow** |
| «Quiero…» | · Quiero editar las 800 fotos de la boda del sábado con el mismo estilo.<br>· Quiero quitar las fotos borrosas y las de ojos cerrados de la comunión.<br>· Quiero entregar la sesión al cliente en color y en blanco y negro con un enlace de Drive.<br>· Quiero que las fotos del partido salgan recortadas para Instagram y en horizontal.<br>· Quiero guardar un ZIP con los RAW de las fotos aprobadas. |
| Qué entra | · Una carpeta de fotos: RAW de casi todas las cámaras, JPG, HEIC, TIFF, PNG o WebP. |
| Qué sale | · Entrega en color y en blanco y negro (JPG), otros tamaños y formatos recortados.<br>· XMP para abrirlas en Lightroom con la valoración.<br>· Originales.zip con lo aprobado y enlace de Drive para el cliente. |
| Sigue con | · **Studio**: Afinar a mano las fotos que lo merecen.<br>· **Edits**: Retocar piel o quitar algo en las mejores.<br>· **Flow**: Maquetar el álbum con lo entregado.<br>· **Graphics**: Hacer un post o una invitación con las fotos de la sesión. |
| Si vienes de… | · **Lightroom**: Como sincronizar ajustes en todo un catálogo, pero hecho solo y con descarte automático.<br>· **Imagen AI o Aftershoot**: La misma idea de elegir y editar en lote, en tu PC y sin subir las fotos.<br>· **Photo Mechanic**: La criba rápida, con la revisión foto a foto y las teclas para conservar o descartar. |
| Palabras | sesion, sesiones, evento, eventos, boda, bodas, comunion, bautizo, fiesta, discoteca, cumpleanos, graduacion, reportaje, partido, fotos del partido, salgan recortadas, recortadas para, torneo, todas las fotos, todas mis fotos, cientos de fotos, miles de fotos, muchas fotos, un monton de fotos, toda la sesion, la sesion, la carpeta, carpeta de fotos, descartar, descartes, descarte, borrosas, movidas, desenfocadas, ojos cerrados, repetidas, las mejores, elegir las buenas, criba, cribar, culling, por lotes, en lote, en bloque, de golpe, de una vez, mismo estilo, todas iguales, todas igual, igualar, entregar, entrega, entregar al cliente, zip, originales, xmp, drive, aftershoot, imagen ai, photo mechanic, invitados, sus fotos, aprobadas |
| De dónde sale | CLAUDE.md · engine.py, session_setup.py, people.py |

## Studio

| | |
|---|---|
| En una frase | Revela y ajusta una foto con calma: luz, color, encuadre y estilo, sin estropear el original. |
| Para qué sirve | Para trabajar foto a foto como en Lightroom: exposición, balance de blancos, curvas, máscaras por zonas, corrección de lente y perspectiva, HDR y panorámicas, presets (también los de Lightroom), desenfocar el fondo, color selectivo y grano de película. Cada cambio se puede deshacer y el archivo original no se toca. |
| Cuándo usarlo | · Tienes una o pocas fotos y quieres dejarlas perfectas de luz y color.<br>· La foto está oscura, quemada, torcida o con las verticales inclinadas.<br>· Quieres juntar varias fotos en un HDR o en una panorámica.<br>· Quieres aplicar o crear un preset, o usar los que traías de Lightroom. |
| Cuándo no (y cuál entonces) | · Son cientos de fotos de la misma sesión. → **Events**<br>· Quieres transformar la foto por capas: montajes, pintar encima, quitar cosas o retocar la piel. → **Edits**<br>· Quieres poner la foto en un cartel, una invitación o un post con texto. → **Graphics** |
| «Quiero…» | · Quiero revelar este RAW que salió muy oscuro.<br>· Quiero enderezar el edificio y que las paredes salgan rectas.<br>· Quiero juntar estas tres fotos en un HDR.<br>· Quiero desenfocar el fondo del retrato.<br>· Quiero dejar la foto en blanco y negro con el vestido en color.<br>· Quiero usar mis presets de Lightroom. |
| Qué entra | · Una foto o una carpeta: RAW, JPG, TIFF, PNG, HEIC.<br>· Presets de Lightroom (.xmp, .lrtemplate) y LUT .cube. |
| Qué sale | · JPG o TIFF de 16 bits, en sRGB o en un espacio de color amplio.<br>· Copias virtuales e instantáneas de la misma foto. |
| Sigue con | · **Edits**: Retocar piel, quitar objetos o hacer un montaje.<br>· **Graphics**: Usar la foto en un diseño.<br>· **Vector**: Convertirla en ilustración vectorial. |
| Si vienes de… | · **Lightroom o Camera Raw**: Los mismos paneles: básicos, curvas, HSL, máscaras, geometría, lente y presets.<br>· **Capture One**: Revelado de RAW con perfiles de cámara y prueba de color para imprimir. |
| Palabras | mismo ajuste a, revelar, revelado, raw, arw, nef, dng, lightroom, camera raw, capture one, exposicion, balance de blancos, temperatura, tono, curvas, contraste, luces y sombras, sombras, saturacion, colores, preset, presets, perfil de color, lut, hdr, horquillado, panorama, panoramica, enderezar, torcida, horizonte, verticales, paredes rectas, aberracion, vineteo, ruido, nitidez, desenfocar el fondo, fondo desenfocado, bokeh, color selectivo, en color y el resto, blanco y negro, grano, pelicula, analogico, oscura, oscuro, quemada, subexpuesta, sobreexpuesta, muy clara, foto a foto, una a una, copia virtual, copias virtuales, prueba de color, luz, en color, color, calidez, ajustar la luz, mas luz |
| De dónde sale | CLAUDE.md · studio.py, studio_engine.py, masks.py, lens.py, studio_merge.py |

## Edits

| | |
|---|---|
| En una frase | Como un Photoshop: trabaja la imagen por capas y píxel a píxel. Retoca, recorta, pinta, quita, añade y mezcla elementos hasta montar la imagen que quieres. |
| Para qué sirve | Es el módulo de la imagen hecha de píxeles, como Photoshop: capas de imagen, de pintura, de texto y de ajuste, con máscaras y grupos, para montar una imagen nueva mezclando fotos y elementos, recortar y pegar a alguien en otra foto, pintar encima, quitar lo que sobra o cambiar el fondo. El retoque de piel, ojos y dientes es un uso más. Cada capa se puede mover, ocultar o quitar. Los textos y los dibujos de Vector que colocas se siguen editando desde su origen, pero la imagen final son píxeles: si se amplía mucho, pierde nitidez. |
| Cuándo usarlo | · Quieres montar una imagen con varias fotos o elementos: fotomontaje, cambiar el fondo, pegar a alguien en otra foto.<br>· Necesitas trabajar por capas y con máscaras.<br>· Quieres pintar, clonar o licuar sobre la foto.<br>· Sobra algo en la foto: una persona al fondo, un cable, una papelera.<br>· Hay que retocar piel, ojos, dientes o pelos sueltos. |
| Cuándo no (y cuál entonces) | · Solo quieres revelar la foto entera: luz, color y encuadre, sin capas. → **Studio**<br>· Es un logo o un dibujo que tiene que ampliarse sin perder nitidez: en Edits son píxeles, en Vector son trazos. → **Vector**<br>· Quieres componer una pieza con plantilla, textos y tu marca (post, cartel, invitación). → **Graphics**<br>· Son cientos de retratos de una sesión y basta un retoque suave a todos. → **Events** |
| «Quiero…» | · Quiero hacer un fotomontaje con dos fotos.<br>· Quiero recortar a la novia y ponerla sobre otro fondo.<br>· Quiero pintar unas luces sobre la foto en una capa aparte.<br>· Quiero borrar a la persona que sale detrás.<br>· Quiero mezclar dos fotos en una doble exposición.<br>· Quiero quitar los granos y las ojeras de la novia. |
| Qué entra | · Una foto (también desde Studio o Events).<br>· Imágenes, PNG con transparencia y dibujos de Vector o SVG como capas (siguen enlazados a su origen). |
| Qué sale | · Una imagen de píxeles: JPG, PNG, TIFF y otros formatos, con la opción de ampliar ×2.<br>· El trabajo con sus capas, que se vuelve a abrir. |
| Sigue con | · **Graphics**: Poner la imagen montada en un diseño.<br>· **Flow**: Llevarla a un álbum o un catálogo.<br>· **Studio**: Volver a revelar luz y color. |
| Si vienes de… | · **Photoshop**: Capas, máscaras, grupos, pincel, tampón, licuar y quitar objetos, en tu PC.<br>· **GIMP o Photopea**: Trabajo por capas de píxeles, con herramientas de montaje, fondo y piel ya preparadas.<br>· **Facetune o apps de retrato**: El retoque de piel, ojos y dientes, pero en capas que puedes ajustar. |
| Palabras | que no estaba, texto encima de la foto, encima de la foto, retocar, retoque, retoca, photoshop, photopea, gimp, facetune, piel, granos, granitos, acne, espinillas, arrugas, ojeras, imperfecciones, manchas, dientes, blanquear, labios, maquillaje, pelos sueltos, pelo suelto, quitar, borrar, eliminar, sobra, persona del fondo, persona de detras, sale detras, sale al fondo, cables, objeto, cambiar el fondo, otro fondo, fondo blanco, quitar el fondo, sin fondo, fotomontaje, montaje, montar una imagen, por capas, capas, capa, mascara, mascaras, licuar, adelgazar, clonar, tampon, parche, doble exposicion, mezclar fotos, mezclar dos fotos, juntar dos fotos, pintar sobre la foto, pintar encima, pintar sobre, recortar y pegar, recortar a, pegar a, en otra foto, pixel, pixeles, rayos de luz, retrato, cara, ojos, texto sobre, poner texto, pintar, mezclar, efectos, en la misma foto, cambiar el cielo, otro cielo |
| De dónde sale | CLAUDE.md · edits.py, edits_engine.py, edits_remove.py, edits_smart.py, edits_vector.py |

## Graphics

| | |
|---|---|
| En una frase | Diseña piezas con fotos y texto en minutos: invitaciones, carteles, posts y tarjetas, con plantillas. |
| Para qué sirve | Para el diseño del día a día como en Canva: plantillas de bodas, comuniones, fiestas, deporte, negocio y redes, tu kit de marca, textos con efectos, elementos y fuentes, código QR, animaciones a MP4 o GIF y PDF listo para imprenta. También propone diseños con las fotos de tu sesión. |
| Cuándo usarlo | · Quieres una pieza de una o pocas páginas con fotos y texto.<br>· Necesitas los tamaños de Instagram, Facebook, historias o carrusel.<br>· Vas a imprimir una invitación, un cartel, una tarjeta o un recordatorio.<br>· Quieres partir de una plantilla y cambiar lo tuyo. |
| Cuándo no (y cuál entonces) | · Es un logo o un dibujo que tiene que verse bien a cualquier tamaño, con nodos precisos. → **Vector**<br>· Es un álbum, catálogo o revista de muchas páginas. → **Flow**<br>· Hay que retocar la foto en sí (piel, objetos, fondo). → **Edits** |
| «Quiero…» | · Quiero hacer las invitaciones de la comunión.<br>· Quiero un post para Instagram con la foto del partido.<br>· Quiero un cartel para el concierto del viernes.<br>· Quiero tarjetas de visita con mi logo.<br>· Quiero un carrusel con las mejores fotos de la boda.<br>· Quiero animar el diseño y sacarlo en vídeo. |
| Qué entra | · Fotos, logos, SVG y dibujos de Vector (enlazados).<br>· Fotos de la sesión de Events. |
| Qué sale | · PNG, JPG, WebP, PDF de imprenta (con sangrado y marcas), SVG.<br>· Vídeo MP4, GIF o WebP animado. |
| Sigue con | · **Flow**: Reunir varios diseños en un documento de páginas.<br>· **Fashion**: Llevar el diseño a una prenda.<br>· **Vector**: Afinar un logo o una ilustración. |
| Si vienes de… | · **Canva**: Plantillas, kit de marca, elementos, fuentes y animación, sin depender de internet para diseñar.<br>· **Photoshop o Illustrator para piezas sueltas**: Lo mismo de forma más rápida, con plantillas y tamaños de cada red. |
| Palabras | portada para un video, youtube, canva, invitacion, invitaciones, cartel, carteles, flyer, flyers, folleto, poster, tarjeta de visita, tarjetas de visita, tarjeta, tarjetas, post, posts, publicacion, instagram, stories, story, historia, historias, carrusel, un carrusel, redes, redes sociales, facebook, tiktok, linkedin, plantilla, plantillas, banner, menu, diploma, certificado, felicitacion, postal, recordatorio, recordatorios, kit de marca, animar, animacion, gif, diseno, disenar, diseno grafico, codigo qr, qr, etiqueta, etiquetas, pegatina, pegatinas, anuncio, miniatura de youtube, portada de youtube, poner texto, entradas, cartel del evento, texto sobre, poner el logo, poner mi logo, collage |
| De dónde sale | CLAUDE.md · graphics.py, graphics_templates.py, graphics_magic.py, graphics_elements.py |

## Vector

| | |
|---|---|
| En una frase | Dibuja logos e ilustraciones que se ven nítidos a cualquier tamaño, de una pegatina a una valla. |
| Para qué sirve | Para dibujar como en Illustrator o Affinity: pluma y nodos, formas, combinar formas, pincel vectorial y pintura, simetría en vivo, reglas de perspectiva, degradados, texto en una curva, símbolos y efectos. Convierte una imagen en vector y exporta a SVG, PDF, EPS y DXF para corte o láser. |
| Cuándo usarlo | · Necesitas un logo, un icono o una ilustración que se amplíe sin perder nitidez: aquí son trazos, no píxeles.<br>· Quieres convertir un dibujo o un logo en foto a vector.<br>· Vas a cortar en vinilo, plotter o láser y necesitas trazos limpios.<br>· Quieres dibujar con tableta: pincel, simetría, perspectiva. |
| Cuándo no (y cuál entonces) | · Es un post, un cartel o una invitación con fotos y plantilla. → **Graphics**<br>· Es una foto o una imagen de píxeles que hay que retocar, pintar o montar por capas. → **Edits**<br>· Es un documento de muchas páginas. → **Flow** |
| «Quiero…» | · Quiero diseñar el logo de mi estudio.<br>· Quiero pasar a vector este logo que tengo en JPG.<br>· Quiero dibujar un mandala con simetría.<br>· Quiero un archivo SVG para cortar en vinilo.<br>· Quiero ilustrar un personaje con la tableta. |
| Qué entra | · SVG, imágenes para vectorizar o calcar, PNG y fotos colocadas.<br>· Tableta gráfica (Wacom, XP-Pen, Huion…) con presión. |
| Qué sale | · SVG, PNG, PDF por mesa de trabajo, EPS, PostScript y DXF.<br>· Dibujos .pfvector que se colocan enlazados en Graphics, Flow, Edits y Fashion. |
| Sigue con | · **Graphics**: Usar el logo en tarjetas, carteles o posts.<br>· **Fashion**: Estampar el dibujo en una prenda.<br>· **Flow**: Llevarlo a un manual o un catálogo. |
| Si vienes de… | · **Illustrator**: Pluma, nodos, Buscatrazos, símbolos, texto en trazado, ancho de trazo variable y exportar a SVG, PDF o EPS.<br>· **Affinity Designer**: Modos Vector, Pincel y Exportar, paneles que se acoplan y mesas de trabajo.<br>· **Inkscape**: SVG en los dos sentidos y vectorizar imágenes.<br>· **Procreate**: Pinceles con presión, simetría y perspectiva, pero con el dibujo en vectores. |
| Palabras | no pierda calidad, al ampliarlo, logo, logos, logotipo, isotipo, illustrator, inkscape, affinity, procreate, vector, vectorial, vectorizar, pasar a vector, svg, eps, dxf, icono, iconos, ilustracion, ilustraciones, ilustrar, dibujar, dibujo, pluma, nodos, trazado, trazados, bezier, mandala, simetria, pincel, boceto, calcar, lettering, caligrafia, a cualquier tamaño, sin perder calidad, vinilo, plotter, corte, laser, personaje, mascota de la marca, tableta, wacom, que se amplie, ampliar sin perder, sin perder nitidez, nitido |
| De dónde sale | CLAUDE.md · vector*.py, ai_core/vectorize, draw/ |

## Fashion

| | |
|---|---|
| En una frase | Pon tu diseño en una prenda y mírala en 3D antes de fabricarla: camisetas, sudaderas, polos y equipaciones. |
| Para qué sirve | Para diseñar prendas desde su patrón: siete modelos en tallas XS–XXL, la prenda cae en 3D sobre un cuerpo, el arte se coloca en cada pieza, equipaciones con nombre y número, combinaciones de color, colecciones, ficha técnica en PDF, envío a DTF, fotos de producto en 4K y archivos 3D o vídeo de una vuelta. |
| Cuándo usarlo | · Quieres ver cómo queda un estampado en una camiseta o sudadera.<br>· Vas a hacer equipaciones con el nombre y el número de cada jugador.<br>· Necesitas una ficha técnica para el taller (DTF, serigrafía, bordado, sublimación).<br>· Quieres fotos de producto o un vídeo de la prenda sin fotografiarla. |
| Cuándo no (y cuál entonces) | · Todavía no tienes el dibujo o el texto del estampado. → **Vector**<br>· Quieres un post o un cartel para anunciar la colección. → **Graphics**<br>· Quieres un catálogo de muchas páginas con la colección. → **Flow** |
| «Quiero…» | · Quiero ver mi logo en una sudadera negra.<br>· Quiero las camisetas del equipo con nombre y dorsal.<br>· Quiero la ficha técnica para el taller de serigrafía.<br>· Quiero probar la misma camiseta en tres colores. |
| Qué entra | · Diseños de Graphics (enlazados), dibujos de Vector, SVG, PNG y fotos. |
| Qué sale | · Imágenes 4K y fotos de producto, ficha técnica PDF.<br>· Archivos para DTF, modelo 3D GLB y vídeo MP4 de una vuelta. |
| Sigue con | · **Graphics**: Anunciar la prenda o la colección.<br>· **Flow**: Hacer el catálogo de la colección. |
| Si vienes de… | · **CLO 3D o Browzwear**: La prenda sale del patrón y cae sobre un cuerpo, a una escala más sencilla.<br>· **Mockups de camisetas (Placeit, Photoshop)**: En lugar de una plantilla fija, la prenda real en 3D con tu diseño en su sitio. |
| Palabras | que el taller borde, bordar, camiseta, camisetas, sudadera, sudaderas, en una sudadera, en una camiseta, polo, polos, capucha, prenda, prendas, ropa, moda, equipacion, equipaciones, dorsal, dorsales, nombre y numero, estampado, estampar, dtf, serigrafia, bordado, sublimacion, ficha tecnica, tech pack, patron, patrones, talla, tallas, coleccion, mockup, clo3d, clo 3d, browzwear, merch, merchandising, uniformes, textil |
| De dónde sale | CLAUDE.md · fashion*.py |

## Flow

| | |
|---|---|
| En una frase | Maqueta y prepara para imprenta lo que se fabrica: álbumes, catálogos y revistas, y también cartelería, lonas y rótulos a su medida real. |
| Para qué sirve | Para maquetar como en InDesign y dejarlo listo para fabricar: páginas maestras, dobles páginas, texto que pasa de un marco a otro, estilos, notas al pie, índice, tablas, combinar datos de un Excel y maquetar un álbum solo con las fotos. También cartelería y gran formato a su medida real (lonas, roll-ups, rótulos, vinilos de escaparate, photocalls), con las medidas de imprenta preparadas, revisión de imprenta y PDF con sangrado. Y presentaciones a pantalla completa y galerías y revisiones por Drive para que el cliente comente. |
| Cuándo usarlo | · El resultado tiene muchas páginas: álbum, fotolibro, catálogo, revista, dossier.<br>· Hay que fabricarlo a su medida real: una lona, un roll-up, un rótulo, un vinilo de escaparate.<br>· La misma pieza en varias medidas para la imprenta.<br>· El texto es largo y tiene que fluir entre páginas.<br>· Vas a imprenta y necesitas revisar sangrados, resolución y lomo.<br>· Quieres presentar algo a pantalla completa o que el cliente vea las páginas y comente. |
| Cuándo no (y cuál entonces) | · Es un diseño rápido y suelto con plantilla: un post, una invitación, un cartel para redes. → **Graphics**<br>· Primero hay que editar las fotos de la sesión. → **Events**<br>· Es un logo o una ilustración. → **Vector** |
| «Quiero…» | · Quiero maquetar el álbum de la boda.<br>· Quiero un catálogo de productos a partir de un Excel.<br>· Quiero preparar una lona de 3×1 para la feria.<br>· Quiero rotular el escaparate de la tienda.<br>· Quiero revisar el PDF antes de mandarlo a imprenta.<br>· Quiero que los novios vean el álbum y comenten las páginas. |
| Qué entra | · Fotos de Events, Studio y Edits; diseños de Graphics y dibujos de Vector (por referencia).<br>· Textos .txt, .md o .docx; tablas CSV o Excel; vídeo y fuentes. |
| Qué sale | · PDF de imprenta (con TrimBox y BleedBox), PDF técnico, EPUB, imágenes.<br>· Galería o revisión en Google Drive con comentarios. |
| Sigue con | · **Library**: Tener el documento junto al cliente o el proyecto. |
| Si vienes de… | · **InDesign**: Maestras, marcos enlazados, estilos de párrafo y carácter, preflight y PDF de imprenta.<br>· **Programas de álbumes (Fundy, SmartAlbums)**: Maquetar con las fotos de la sesión y la revisión del cliente.<br>· **PowerPoint o Keynote**: Presentaciones a pantalla completa con vídeo. |
| Palabras | hoja de calculo, album, albumes, fotolibro, libro, revista, catalogo, catalogos, maquetar, maquetacion, indesign, paginas, varias paginas, muchas paginas, presentacion, diapositivas, powerpoint, keynote, moodboard, dossier, portfolio, porfolio, memoria anual, periodico, boletin, diagrama, organigrama, esquema, ebook, epub, indice, notas al pie, combinar datos, excel, csv, galeria, que comente, comentarios, revision del cliente, imprenta, preflight, sangrado, lomo, linea temporal, fundy, smartalbums, lona, lonas, roll up, rollup, roll-up, rotulo, rotulos, rotular, rotulacion, rotulaciones, carteleria, gran formato, vinilo, vinilos, escaparate, photocall, photo call, banderola, senaletica, pancarta, valla publicitaria, medida real, varias medidas, metros, para imprenta, preparar para imprenta |
| De dónde sale | CLAUDE.md · flow*.py, production.py, flow_share.py |

## Forms

| | |
|---|---|
| En una frase | Piezas en 3D con medidas exactas, para fabricar o imprimir en 3D. |
| Para qué sirve | Para diseñar una pieza sólida con sus medidas: dibujas un contorno en el suelo o en una cara, lo empujas para darle volumen y escribes cuánto. Después añades agujeros, ranuras, redondeos, chaflanes, vaciados, copias y simetrías. Cada paso queda en un árbol y sus medidas se cambian cuando quieras. También abre STEP e IGES y trae dibujos de Vector. Necesita un motor de sólidos que se instala aparte; en la versión .exe de PhootFlow aún no funciona. |
| Cuándo usarlo | · Necesitas una pieza con medidas exactas: una carcasa, un soporte, un tablero con agujeros.<br>· Quieres un archivo para la impresora 3D o para el taller.<br>· Tienes un contorno en Vector y quieres darle volumen. |
| Cuándo no (y cuál entonces) | · Es una forma orgánica, como una figura o un personaje. → **Sculpt**<br>· Es una prenda. → **Fashion**<br>· Solo necesitas el plano en 2D, para cortar. → **Vector** |
| «Quiero…» | · Quiero diseñar una carcasa para imprimir en 3D.<br>· Quiero modelar un mueble con sus medidas.<br>· Quiero sacar un STL de una pieza. |
| Qué entra | · Piezas STEP e IGES de otros programas de CAD.<br>· Dibujos de Vector y SVG como contorno (enlazados: si cambian, avisa). |
| Qué sale | · STEP para otros programas de CAD y talleres.<br>· STL y 3MF para imprimir en 3D. |
| Sigue con | · **Render**: Sacar una imagen realista o un giro de 360° de la pieza, con sus materiales.<br>· **Vector**: Cambiar el dibujo del que sale la pieza: Forms avisa y la actualiza.<br>· **Library**: Tener la pieza y lo exportado con su proyecto. |
| Si vienes de… | · **SketchUp**: Dibujas en una cara, empujas y escribes la medida; el resultado es un sólido exacto, no una malla.<br>· **Fusion 360 o FreeCAD**: Cada operación queda en un árbol con sus medidas y parámetros. Aún no hay montajes, planos acotados ni restricciones en el croquis. |
| Palabras | con tapa, medidas reales, estanteria, con sus medidas, que encaje con, encaje con otra, cad, medidas exactas, solido, solidos, sketchup, fusion 360, freecad, solidworks, imprimir en 3d, impresion 3d, dar volumen, darle volumen, impresora 3d, stl, step, carcasa, pieza 3d, mueble, maqueta 3d, modelar una pieza |
| De dónde sale | CLAUDE.md · forms_view.py, forms/, docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md |

## Sculpt

| | |
|---|---|
| En una frase | Convierte un dibujo por capas en una figura 3D y dale forma con pinceles. |
| Para qué sirve | Para dar volumen a un personaje o un logo que ya tienes dibujado: traes el dibujo de Vector o un SVG y cada capa pasa a ser una parte con su grosor. Sculpt propone una profundidad para cada una y tú la corriges viendo el resultado. Después das forma con pinceles: arcilla, dibujar, suavizar, estirar, inflar, aplanar, pellizcar y recortar, con simetría y máscara. También gira un perfil alrededor de un eje, da grosor a un trazo y abre un modelo 3D que ya tengas para esculpirlo. Puedes subdividir, reducir o rehacer la malla. También crea una figura de partida desde una imagen, con IA y en tu equipo (lo de detrás se lo inventa), y pinta color sobre la figura. Aún no une las partes en una sola pieza ni tiene esqueletos o animación. |
| Cuándo usarlo | · Tienes un personaje, una mascota o un logo dibujado por capas y lo quieres en 3D.<br>· Quieres una figura de forma libre, sin medidas exactas.<br>· Tienes un modelo 3D y quieres retocarlo a mano, con pinceles. |
| Cuándo no (y cuál entonces) | · Es una pieza con medidas exactas. → **Forms**<br>· Ya tienes el modelo 3D y quieres una imagen realista. → **Render**<br>· Aún no tienes el dibujo. → **Vector** |
| «Quiero…» | · Quiero pasar mi personaje a 3D.<br>· Quiero esculpir una figura.<br>· Quiero esculpir este logo en 3D.<br>· Quiero crear una figura 3D desde una imagen. |
| Qué entra | · Dibujos de Vector y SVG con capas (enlazados: si cambian, los pones al día sin perder lo esculpido).<br>· Modelos 3D: STL, OBJ, GLB, 3MF y PLY.<br>· Una imagen (PNG, JPG, WebP) de una sola figura, para crearla con IA. |
| Qué sale | · GLB, OBJ y 3MF para otros programas 3D, con el color.<br>· STL, solo la forma. |
| Sigue con | · **Render**: Poner la figura en una escena con luz y sacar imágenes.<br>· **Vector**: Cambiar el dibujo del que sale la figura.<br>· **Library**: Tener la figura y lo exportado con su proyecto. |
| Si vienes de… | · **ZBrush o Blender**: Los pinceles básicos de esculpir, unidos a tus dibujos de Vector, con subdividir y remallar; sin esqueletos ni animación. |
| Palabras | muneco, dar forma a mano, una cara en 3d, plastilina, como si fuera barro, modelar la cabeza, esculpir, escultura, zbrush, blender, figura 3d, personaje 3d, pasar a 3d, convertir en 3d, dar volumen, malla, modelo 3d, 3d, a 3d |
| De dónde sale | CLAUDE.md · sculpt_view.py, sculpt/, docs/SCULPT_V1.md |

## Render

| | |
|---|---|
| En una frase | Pon un objeto 3D en una escena con luz y materiales, y saca una imagen realista, como si lo hubieras fotografiado. |
| Para qué sirve | Para sacar imágenes de un producto a partir de su modelo 3D: trae un GLB o un OBJ, una prenda de Fashion o un vehículo de Signage, ponle materiales de la biblioteca, colócale luces de estudio, elige la cámara y saca la imagen, un giro de 360° o un vídeo entre dos cámaras. Mientras trabajas ves cómo va quedando. |
| Cuándo usarlo | · Tienes el modelo 3D de un producto y necesitas fotos sin tenerlo delante.<br>· Quieres probar el mismo objeto en oro, madera o plástico.<br>· Necesitas un giro de 360° de una pieza para la web. |
| Cuándo no (y cuál entonces) | · Quieres diseñar la prenda o cambiar su estampado. → **Fashion**<br>· Tienes la foto real del producto y quieres mejorarla. → **Studio**<br>· Quieres poner texto y precio sobre la imagen. → **Graphics** |
| «Quiero…» | · Quiero un render realista de este modelo.<br>· Quiero ver la pieza con acabado de madera.<br>· Quiero una imagen del producto en una escena.<br>· Quiero un giro de 360 grados de este anillo. |
| Qué entra | · Modelos GLB y OBJ, prendas de Fashion y vehículos de Signage (enlazados).<br>· Fotos de 360° (.hdr) para la luz del entorno. |
| Qué sale | · Imágenes PNG, también con fondo transparente, JPG y TIFF.<br>· Giro de 360° en fotos o vídeo, y vídeo entre cámaras. |
| Sigue con | · **Graphics**: Poner la imagen en un anuncio o en un post.<br>· **Edits**: Retocar la imagen por capas.<br>· **Flow**: Llevarla a un catálogo. |
| Si vienes de… | · **KeyShot o Blender Cycles**: Arrastras el material a la pieza y la luz alrededor del objeto; con menos opciones y escenas ya preparadas. |
| Palabras | luz de estudio, modelo 3d, como si fuera una foto, acabado de, foto realista, solo tengo en 3d, con buena luz, pieza de metal, en una escena, giro de 360, 360 grados, imagen del producto, render, renderizar, renderizado, fotorrealista, imagen realista, keyshot, cycles, escena 3d, hdri, acabado de madera, materiales |
| De dónde sale | CLAUDE.md · render_view.py, render3d/ |

## Los espacios de foto

Salen al pulsar «?» o F1 dentro del espacio. No puntúan: a qué espacio va una petición está más abajo.

### Celebration Studio

| | |
|---|---|
| En una frase | Bodas, comuniones y cumpleaños: de las fotos del día al álbum y la entrega. |
| Para qué sirve | Ordena las fotos por los momentos del día, te ayuda a elegir, hace el álbum y prepara la galería para que el cliente diga cuáles quiere. Las fotos se editan antes en Events. |
| Cuándo usarlo | · Tienes las fotos de una boda, una comunión, un bautizo o un cumpleaños.<br>· Quieres un álbum que cuente el día en orden.<br>· Trabajáis dos fotógrafos y hay que juntar las fotos.<br>· Quieres que el cliente elija. |
| Cuándo no (y cuál entonces) | · Todavía hay que editar las fotos: luz, color y descartes. → **Events**<br>· Es un álbum o un catálogo que no es de una celebración. → **Flow**<br>· Son las invitaciones o los recordatorios. → **Graphics** |
| «Quiero…» | · Quiero un álbum de boda.<br>· Quiero un álbum de comunión.<br>· Quiero una galería para los novios. |
| Qué entra | · Una o varias sesiones de Events. |
| Qué sale | · Álbum para imprenta en PDF.<br>· Galería en tu Google Drive.<br>· Una carpeta con las fotos acabadas. |
| Sigue con | · **Flow**: Retocar el álbum a mano. |
| Si vienes de… | · **Pixieset o SmartAlbums**: La galería del cliente y el álbum que se maqueta solo. |

### Portrait Studio

| | |
|---|---|
| En una frase | Sesiones de retrato: planificar, elegir, retocar y entregar. |
| Para qué sirve | Lleva una sesión de retrato de principio a fin: las tomas que quieres hacer, la selección, un retoque natural, los permisos y lo que se entrega al cliente. |
| Cuándo usarlo | · Haces retratos de empresa, moda, familia o para un book.<br>· Quieres retocar la piel sin que se note.<br>· Necesitas apuntar para qué te han dado permiso. |
| Cuándo no (y cuál entonces) | · Es una sola foto que quieres ajustar. → **Studio**<br>· Es un montaje o quitar algo de la foto. → **Edits**<br>· Es una boda o una comunión. → **Celebration Studio** |
| «Quiero…» | · Quiero preparar una sesión de retrato.<br>· Quiero hacer un book de fotos.<br>· Quiero retratos corporativos para una empresa. |
| Qué entra | · Fotos de la tarjeta o una sesión de Events. |
| Qué sale | · Fotos acabadas en una carpeta.<br>· Galería para que elija el cliente. |
| Sigue con | · **Edits**: Retocar más a fondo una foto. |
| Si vienes de… | · **Lightroom y Pixieset**: La selección con estrellas y la galería del cliente. |

### Nightlife Studio

| | |
|---|---|
| En una frase | Discotecas, fiestas y conciertos: la noche ordenada y una entrega para cada artista. |
| Para qué sirve | Junta las fotos de la noche con su horario, propone qué quitar sin tirar lo que de noche se hace a propósito, y prepara lo de cada uno: el artista, la sala, la prensa. |
| Cuándo usarlo | · Tienes las fotos de una discoteca, un festival o un concierto.<br>· Cada artista quiere las suyas.<br>· Alguien pide que quites sus fotos. |
| Cuándo no (y cuál entonces) | · Todavía hay que editar las fotos. → **Events**<br>· Es el cartel o el flyer de la fiesta. → **Graphics** |
| «Quiero…» | · Quiero ordenar las fotos de la discoteca.<br>· Quiero mandar las fotos al DJ.<br>· Quiero entregar las fotos de un festival. |
| Qué entra | · Una o varias sesiones de Events. |
| Qué sale | · Galería para cada persona.<br>· Carpetas a la medida de redes o de prensa. |
| Sigue con | · **Studio**: Dar un look de noche a una foto. |
| Si vienes de… | · **Lightroom y Pixieset**: El descarte y la galería. |

### Sports Studio

| | |
|---|---|
| En una frase | Clubes y partidos: de quién es cada foto y las de cada jugador, juntas. |
| Para qué sirve | Guarda el club con sus equipos y jugadores, propone de qué equipo y de quién es cada foto por la camiseta y el dorsal, y saca las de un jugador en una carpeta. |
| Cuándo usarlo | · Haces las fotos de un club o de una liga.<br>· Una familia te pide las fotos de su hijo.<br>· Quieres saber de quién tienes permiso. |
| Cuándo no (y cuál entonces) | · Todavía hay que editar las fotos del partido. → **Events**<br>· Es el cartel de un partido o un post con el resultado. → **Graphics**<br>· Es diseñar la equipación. → **Fashion** |
| «Quiero…» | · Quiero las fotos de un jugador.<br>· Quiero clasificar las fotos del partido.<br>· Quiero separar las fotos por dorsal. |
| Qué entra | · Sesiones de Events.<br>· La plantilla del club en Excel o CSV. |
| Qué sale | · Una carpeta con las fotos de cada deportista. |
| Sigue con | · **Graphics**: Hacer el cartel o el post del partido. |
| Si vienes de… | · **Excel y carpetas a mano**: La plantilla se importa y las fotos se buscan por nombre o dorsal. |

### Product Studio

| | |
|---|---|
| En una frase | Fotos de producto: sin fondo, en una escena y a la medida de cada tienda. |
| Para qué sirve | Quita el fondo, pone el producto en una escena y saca las fotos con la medida que pide cada tienda. El producto sale tal cual. No sube nada: los archivos los subes tú. |
| Cuándo usarlo | · Vendes por internet y necesitas fotos con fondo blanco.<br>· Tienes muchos productos y todos deben verse igual.<br>· Cada tienda te pide una medida distinta. |
| Cuándo no (y cuál entonces) | · Es quitar el fondo de una foto suelta. → **Edits**<br>· Es un catálogo con páginas. → **Flow**<br>· Es un anuncio con texto. → **Graphics**<br>· Es una imagen de un objeto en 3D. → **Render** |
| «Quiero…» | · Quiero fotos para mi tienda.<br>· Quiero fotos de mis productos con fondo blanco.<br>· Quiero fotos para Amazon. |
| Qué entra | · Fotos de tus productos. |
| Qué sale | · JPG a la medida de cada tienda.<br>· Recortes con transparencia.<br>· Lista en CSV. |
| Sigue con | · **Flow**: Hacer un catálogo con todos los productos. |
| Si vienes de… | · **remove.bg y Canva**: Quitar el fondo y poner otro, para todos a la vez. |

### Real Estate Studio

| | |
|---|---|
| En una frase | Fotos de pisos y casas: rectas, con las ventanas bien y listas para la agencia. |
| Para qué sirve | Junta las tomas de cada estancia en una sola foto con buena luz, endereza las paredes y arregla las ventanas quemadas. Con los datos que tú das hace la ficha, el folleto y el plano. No inventa nada del inmueble y avisa en las fotos que cambian algo. |
| Cuándo usarlo | · Fotografías pisos, casas o locales para venderlos o alquilarlos.<br>· Haces varias tomas de cada estancia con distinta luz.<br>· La agencia te pide las fotos numeradas, una ficha y un plano. |
| Cuándo no (y cuál entonces) | · Es arreglar una foto suelta. → **Studio**<br>· Es quitar un objeto de una foto. → **Edits**<br>· Es una revista o un catálogo con muchas páginas. → **Flow** |
| «Quiero…» | · Quiero preparar las fotos de un piso.<br>· Quiero arreglar las ventanas quemadas de un piso.<br>· Quiero la ficha de una casa en venta. |
| Qué entra | · Fotos RAW o JPG de cada estancia.<br>· Un plano en imagen, PDF, SVG o DXF.<br>· Los datos del inmueble. |
| Qué sale | · Fotos para portales y para imprenta.<br>· Ficha y folleto en PDF.<br>· Plano en PDF y en imagen. |
| Sigue con | · **Edits**: Quitar algo que estorba en una foto.<br>· **Graphics**: Cambiar la ficha a tu gusto. |
| Si vienes de… | · **Photomatix y Photoshop**: Juntar las tomas y enderezar, estancia por estancia. |

### Food Studio

| | |
|---|---|
| En una frase | La foto normal de un plato, lista para la carta, las redes y la web. |
| Para qué sirve | Limpia el plato, arregla la luz y el color, cambia el fondo y saca un recorte para cada sitio. También monta la carta del restaurante con sus precios. Nunca añade ni cambia la comida. |
| Cuándo usarlo | · Tienes fotos de platos hechas con el móvil.<br>· El restaurante quiere la carta con fotos y precios.<br>· Necesitas cada plato para la carta, las redes y la web. |
| Cuándo no (y cuál entonces) | · Es un cartel del restaurante. → **Graphics**<br>· Es quitar algo de una foto suelta. → **Edits** |
| «Quiero…» | · Quiero fotos de comida.<br>· Quiero fotos para la carta.<br>· Quiero limpiar las migas de la foto del plato. |
| Qué entra | · Fotos de platos.<br>· Una lista de platos en Excel o CSV. |
| Qué sale | · Fotos para imprenta, redes, historias y web.<br>· La carta en A4 o A5.<br>· PDF para la imprenta. |
| Sigue con | · **Flow**: Cambiar la letra y los colores de la carta.<br>· **Graphics**: Terminar la historia o el anuncio con su texto. |
| Si vienes de… | · **Lightroom y Canva**: Mejorar la foto del plato y ponerla en la carta, sin cambiar de programa. |

## Los que se confunden

Si una petición encaja casi igual en los dos, se hace **una sola pregunta** con sus dos respuestas.

| Pareja | Regla | Pregunta | Respuestas |
|---|---|---|---|
| **Studio / Edits** | Studio revela la foto entera, sin capas: luz, color, encuadre y estilo. Edits la transforma por capas de píxeles: montajes, pintar encima, quitar cosas y retocar la piel. Lo normal es Studio primero y Edits después. | ¿Quieres ajustar la luz y el color, o transformar la foto por capas? | Luz y color → Studio · Capas: retocar o montar → Edits |
| **Graphics / Vector** | Graphics es para piezas con fotos y texto que se usan ya (post, cartel, invitación), con plantillas. Vector es para dibujar lo que tiene que verse nítido a cualquier tamaño (logo, icono, ilustración, corte). | ¿Es una pieza con fotos y texto, o un logo o dibujo? | Fotos y texto → Graphics · Logo o dibujo → Vector |
| **Edits / Vector** | Edits trabaja sobre una foto o imagen de píxeles: si se amplía mucho, pierde nitidez. Vector dibuja con trazos y formas, sin píxeles: un logo o una ilustración se amplían a cualquier tamaño. Un dibujo de Vector colocado en Edits se sigue editando en Vector, pero la imagen final son píxeles. | ¿Es sobre una foto o imagen, o un dibujo que se tiene que ampliar? | Sobre una foto o imagen → Edits · Un dibujo que se amplía → Vector |
| **Graphics / Flow** | Graphics es para diseñar rápido una pieza suelta con plantilla, o para redes. Flow es para fabricarla: muchas páginas que van juntas, gran formato a su medida real (lona, roll-up, rótulo) o la misma pieza en varias medidas, con la revisión de imprenta. | ¿Es un diseño rápido o algo que hay que preparar para la imprenta? | Un diseño rápido → Graphics · Prepararlo para imprenta → Flow |
| **Events / Studio** | Events edita una sesión entera de golpe y con el mismo estilo. Studio trabaja una o pocas fotos a mano. Lo normal es Events para todas y Studio para las que lo merecen. | ¿Son muchas fotos de una sesión o unas pocas? | Muchas de una sesión → Events · Unas pocas → Studio |
| **Graphics / Edits** | Edits retoca la foto (piel, objetos, fondo). Graphics pone la foto en un diseño con texto y plantilla. | ¿Quieres retocar la foto o hacer un diseño con ella? | Retocar la foto → Edits · Hacer un diseño → Graphics |
| **Fashion / Graphics** | Graphics hace el diseño del estampado o el anuncio. Fashion lo pone en la prenda y la prepara para fabricar. | ¿Quieres diseñar el estampado o verlo ya en la prenda? | Diseñar el estampado → Graphics · Verlo en la prenda → Fashion |
| **Forms / Sculpt** | Forms es para piezas con medidas exactas (fabricar, imprimir en 3D). Sculpt es para formas libres que salen de un dibujo (figuras, personajes). | ¿Es una pieza con medidas exactas o una forma libre? | Medidas exactas → Forms · Forma libre → Sculpt |

Sin ninguna pista: «¿Con qué vas a trabajar?» Muchas fotos de una sesión → Events · Una o pocas fotos → Studio · Un diseño (post, cartel, invitación) → Graphics · Un logo o un dibujo → Vector · Un documento de muchas páginas → Flow · Una prenda → Fashion

## Lo que va a un espacio

Si la licencia no abre el espacio, se dice y se ofrece el módulo de al lado.

| Petición | Espacio | Por qué | Si no se abre |
|---|---|---|---|
| rotular la furgoneta, rotular una furgoneta, rotular el coche, rotular un coche… | SIGNAGE STUDIO | Rotular vehículos: plantilla del vehículo por caras, diseño a medida real y producción. | Flow: Flow prepara para imprenta lo que se fabrica a su medida real. |
| album de boda, album de la boda, album para la boda, album para una boda… | CELEBRATION STUDIO | Bodas y celebraciones: las fotos por momentos, el álbum y la entrega. | Flow: Flow maqueta el álbum con tus fotos. |
| sesion de retrato, sesion de retratos, book de fotos, book para… | PORTRAIT STUDIO | Sesiones de retrato: planificar, elegir, retocar y entregar. | Events: Events edita la sesión entera. |
| fotos de la discoteca, fotos de discoteca, fotos de un festival, fotos del festival… | NIGHTLIFE STUDIO | Discotecas, fiestas y conciertos: la noche ordenada y una entrega para cada artista. | Events: Events edita la sesión entera. |
| fotos de un jugador, fotos de cada jugador, fotos del jugador, fotos por jugador… | SPORTS STUDIO | Clubes y partidos: de quién es cada foto y las de cada jugador, juntas. | Events: Events edita las fotos del partido. |
| fotos para mi tienda, fotos para la tienda, fotos para una tienda, fotos de mis productos… | PRODUCT STUDIO | Fotos de producto: sin fondo, en una escena y a la medida de cada tienda. | Edits: Edits quita el fondo de una foto. |
| tatuaje, tatuajes, tattoo, tatuar… | TATTOO STUDIO | Tatuajes: el diseño a su tamaño en la piel, la prueba en el cuerpo y la hoja del stencil. | Vector: Vector dibuja el tatuaje en líneas limpias. |
| dtf, plancha de dtf, transfer dtf, transfers dtf… | DTF PRODUCTION | DTF: los diseños preparados, la tinta blanca y la plancha de film llena, lista para imprimir. | Fashion: Fashion pone el diseño en la prenda y lo manda a DTF. |
| grabar con laser, grabado laser, grabado con laser, laser… | ENGRAVING STUDIO | Grabado y corte láser: la pieza a su medida, el diseño y la foto tramada para la máquina. | Vector: Vector dibuja el diseño en vectores para la máquina. |
| manual de marca, identidad de marca, identidad corporativa, guia de marca… | BRAND STUDIO | Marcas: logotipos, colores y letras en un solo sitio, el manual y la papelería, y que todo siga la marca. | Graphics: Graphics diseña piezas con los colores y letras de la marca. |
| fotos de un piso, fotos de una casa en venta, ficha de una casa, ficha de un piso… | REAL ESTATE STUDIO | Inmuebles: las fotos de cada estancia bien de luz y rectas, con los datos de verdad de la vivienda. | Studio: Studio revela y endereza las fotos. |
| fotos de comida, fotos de platos, foto del plato, fotos del plato… | FOOD STUDIO | Comida: la foto de cada plato limpia y apetecible, sin cambiar la comida, con un recorte para la carta, las redes y la web. | Studio: Studio revela la foto. |
| evento en directo, revelar las fotos en directo, revelar segun llegan, segun van llegando… | LIVE STUDIO | El evento en directo: cada foto se revela según llega y se enseña en la sala. | Events: Events edita la sesión entera después. |
| crear un personaje, disenar un personaje, diseno de personajes, hoja de personaje… | ILLUSTRATION STUDIO | Personajes: empiezas con uno hecho por piezas, cambias medidas, postura, cara y manos con una guía, y lo pintas por capas. | Vector: Vector tiene el mismo lienzo y los mismos pinceles, sin el muñeco ni la guía. |
| imprimir en 3d, impresion 3d, impresora 3d, imprimir la pieza… | IMPRESIÓN 3D | Impresión 3D prepara las piezas: qué puede fallar, en qué postura van y la bandeja para tu programa. | Forms: Forms diseña la pieza y la guarda en 3MF o STL. |
| disenar un anillo, hacer un anillo, anillo de compromiso, anillo… | JOYERÍA | Joyería: un anillo eligiendo dibujos, con los límites de tu taller y las medidas para fundirlo. | Forms: Forms diseña la pieza con medidas, sin tallas, piedras ni avisos de taller. |

## Lo que PhootFlow no hace

| Petición | Se dice | Y se ofrece |
|---|---|---|
| editar un video, editar video, montar un video, montar video… | Editar vídeo aún no está en PhootFlow: llegará con Video. | Graphics: Graphics puede animar un diseño y sacarlo en MP4 o GIF. |
| musica, audio, podcast, cancion… | El audio y la música aún no están en PhootFlow: llegarán con Podcast y Music. | — |
| pagina web, sitio web, wordpress, tienda online… | PhootFlow no hace páginas web ni aplicaciones. | Graphics: Graphics hace las imágenes y banners que luego subes a tu web. |
| factura, facturas, facturar, contabilidad… | PhootFlow no lleva facturas, contabilidad, agenda ni presupuestos. | — |
| enviar un correo, por correo, por email, por mail… | PhootFlow no envía correos ni publica en tus redes: prepara lo que luego compartes tú. | Graphics: Graphics deja el post con el tamaño de cada red, listo para que lo publiques. |
| midjourney, dall e, generar una imagen, crear una imagen de la nada… | Generar imágenes con IA todavía no está en PhootFlow. | — |
| traducir, traduccion, traduce, traduceme… | PhootFlow no traduce textos. | — |
| imprimirmelo, que me lo impriman, comprarlo, comprar copias… | PhootFlow prepara los archivos para imprenta, pero no imprime ni hace pedidos. | Flow: Flow revisa el PDF y lo deja listo para mandarlo a tu imprenta. |

## Cómo se elige (sin IA)

1. Se buscan las palabras de cada ficha en la petición (sin tildes, en plural, con faltas de oído como «imbitación» o «maketar», y una falta de letra en las palabras largas). Nombrar el módulo manda.
2. Lo que PhootFlow no hace se dice y, si hay, se ofrece lo más parecido.
3. Varios trabajos seguidos («…y luego…», «primero…») son un plan, en el orden dicho o en el de siempre: Events → Studio → Edits → Vector → Graphics → Fashion → Flow → Forms → Sculpt → Render.
4. Si dos módulos quedan casi igual, una pregunta; si nada encaja, la pregunta general. Con algo abierto, lo vago («quita el fondo») se hace ahí.
5. Licencia y «próximamente»: se dice y se da alternativa. Elegir módulo nunca ejecuta nada.
6. Con un modelo de IA el contrato es el mismo (`model_request` → `from_model`), y su respuesta se vuelve a comprobar.
