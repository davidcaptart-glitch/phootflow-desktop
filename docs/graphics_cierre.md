# GRAPHICS: repaso de cierre

Recorrido de punta a punta con la ventana real (`tests/test_graphics_recorrido.py`), todo inventado: un diseño con
una foto sintética y un título. La persona delante del título, un efecto y la onda en el texto, versiones en historia
y cuadrado, guardarlo como plantilla propia y hacer otro desde ella, cerrar y abrir, y exportar todas las versiones en
PNG y en PDF CMYK. Los carteles del club ya entregados no se han tocado ni usado de prueba.

## Lo hecho en estas piezas

| Pieza | Dónde | Qué hace |
|---|---|---|
| Versiones en la ventana | `graphics_versions_ui`, tira de versiones | Otros tamaños del mismo diseño con un solo deshacer; dudas de papel (foto, título…) se preguntan |
| Huecos vacíos | Miniaturas y al exportar | Se ven discontinuos con su nombre; «Hueco vacío (X): no sale en lo exportado» |
| Plantillas propias | Archivo › «Guardar como plantilla…», «Mis plantillas…» | Campos, bloqueos, cambiar la plantilla y elegir qué diseños se ponen al día; «entregado» como elección |
| Catálogo | «Mis plantillas…» › Catálogo | Plantillas por oficio, de solo lectura; «Copiar a mis plantillas» |
| La serie entera | «Para toda la serie…» | Las versiones de todos los equipos en un paso, con copia para deshacer y aviso si un equipo sale más pequeño |
| Lista con 1.100 plantillas | «Mis plantillas…» | Abrir 0,43 s, buscar 0,02 s, cambiar de oficio 0,3 s, desplazar 0,24 s lo peor |
| Copiar y pegar estilo | Edición, Ctrl+Alt+C / Ctrl+Alt+V | Color, letra, efecto, sombra y opacidad de uno a otros; salta lo bloqueado |
| Texto detrás de la persona | Objeto › «Texto detrás de la persona» | Una capa con la persona recortada encima del título, agrupada con su foto |
| La persona sale del marco | Objeto › «La persona sale del marco» | La misma capa, subida hasta un tercio por encima del marco; si la foto no tiene nada encima, dice cómo conseguirlo |
| Palabra con la foto dentro | Objeto › «La foto dentro del texto» | La foto rellena las letras y el texto se sigue escribiendo; «Sacar la foto del texto» la devuelve |
| Más efectos de texto | Panel de efectos y Ctrl+K | Sombra larga, Tinta y Trama de puntos |
| Texto en onda | Objeto › «Texto en onda» | Cada letra sube, baja y se inclina con la onda sin deformarse; «Onda» ya se puede pulsar en el estilo de la serie |

Cada una tiene su acción en el registro (Ctrl+K y recetas), un paso de Ctrl+Z, guarda y vuelve a abrir igual, y lo
exportado (PNG, PDF, PDF CMYK) sale como en el lienzo. Todo sigue editable después.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **En las versiones, la persona delante no caía sobre su foto** | Texto detrás de la persona y crear «Historia» | Va siempre con su foto en cada versión, al verla, al editarla y al volver a la principal |
| **En las versiones, el título que iba detrás de la persona quedaba suelto fuera de la foto** | Texto detrás de la persona y crear «Historia» | Foto, título y persona van como un conjunto: el título sigue a la foto a su escala, dentro de la página |
| Una plantilla leída del disco rellenaba una copia de la página que no se veía | Usar una plantilla guardada | Se rellena la página que se ve |
| «Cambiar la plantilla» contaba 0 diseños por poner al día | Cambiar una plantilla con diseños hechos | Cuenta los pendientes |
| La etiqueta del año perdía su texto en las versiones | Crear versiones de un cartel con etiqueta | El texto va con su forma |
| La serie contaba el tamaño del propio cartel como versión nueva | «Para toda la serie…» con el cuadrado | Ese tamaño sale desactivado («la del cartel») |

## Lo que falta

- La onda y la curva no van juntas: poner una quita la otra. El subrayado y el tachado no siguen la onda.
- La onda tiene sus tres barras en las propiedades del texto (alto, cuántas ondas y dónde empieza), desde el 29/12/2026. Los tres
  efectos nuevos, las suyas en el panel de efectos.
- Una versión de PhootFlow anterior conserva las versiones al guardar, pero lo que añada ahí no tiene fecha: sale
  «Se ha quedado atrás» sin decir cuándo.

## Lo que solo se sabrá con fotos reales

- Cómo recorta la IA a una persona con pelo suelto o con otra detrás: la prueba usa una silueta lisa.
- Si «La persona sale del marco» deja ver lo bastante de la cabeza con los encuadres de David.

## Cierre del módulo entero (29/12/2026)

Cada botón, casilla, menú y ventana pulsado en la ventana real con `python tools/recorrido_graphics.py <carpeta> graphics 1366x768` (y 1920x1080):
unas 1.900 pulsaciones por medida, con su deshacer. Arreglado: varios elegidos se deshacen de una; las versiones y la serie dicen por qué no se
puede; las ventanas caben a 1366 × 768; las filas de «Un cartel por equipo» ya no se pisan; los diseños sin miniatura la dibujan solos; colores de
interfaz por su nombre (aspecto diurno). Capturas de todo, de noche y de día: `python tools/capturas_graphics.py <carpeta> graphics 1920x1080 noche`.
Fuera a propósito: onda y curva a la vez, y subrayado o tachado siguiendo la onda.

- **Una letra que no está en el equipo**: antes la ponía el sistema, cualquiera. Ahora se pinta con una de las nuestras del mismo tipo
  (`graphics_fonts.usable`: con remates, sin remates, manuscrita, estrecha, de cartel o de máquina), el diseño sigue pidiendo la suya, y se dice al
  abrirlo y al exportar. Vale para FLOW, que usa el mismo pintor. VECTOR tiene el suyo (`vector_render.text_font`) y no lo lleva.
- **Los avisos cortos se leen**: «Elige una foto…», «No se pudo guardar…» iban a una etiqueta escondida; salen unos segundos sobre el lienzo.
- **Botón derecho sobre un elemento**: lo elige y da copiar, estilo, orden, agrupar, bloquear y eliminar.
