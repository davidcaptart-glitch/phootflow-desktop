# PRODUCT: repaso de cierre

Recorrido entero con la ventana real y un proyecto inventado: productos, fotos, recorte, escena, tienda, cerrar a mitad y seguir,
foto cambiada, carpeta movida, versión anterior, lista y catálogo. Medido con 100 productos y 300 fotos sintéticas.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Lo hecho en Studio y Edits no llegaba** al recorte, a la escena ni a la tienda: salían de la foto sin tocar | Revelar una foto, recortarla y guardarla para la tienda | Todo sale de la foto como la dejaste. Si la cambias después, Recorte y Tienda avisan |
| **La escena retocada en Edits** salía en la tienda sin el retoque | «Abrir en Edits», retocar y guardar | Sale con el retoque, y la revisión lo dice |
| **Al pasar de un producto a otro con la referencia a medio escribir**, acababa en el producto equivocado | Escribir la referencia y pulsar otro producto en la tira | Se apunta en el suyo |
| **Al mover la carpeta**, la tienda se guardaba otra vez con «-2» y el trabajo a medias iba a la carpeta de antes | Mover la carpeta y «Hacer todas» | Se da cuenta, pregunta dónde está y sigue con los mismos archivos |
| Con la carpeta movida, guardar **creaba otra en el sitio de antes** | Mover la carpeta y guardar un recorte | No guarda hasta saber dónde está |
| Volver a una versión de antes de mover la carpeta perdía las fotos | Versión, mover, volver | Usa la carpeta de ahora |
| Había que **recortar las fotos una a una** | Un catálogo de 300 | «Recortar las que faltan», con «Parar» |
| «Usar en todos» **cambiaba sin preguntar** las escenas que ya tenían los demás | Dos productos con escena propia | Pregunta; con «No», solo la pone en los que no tienen |
| Al guardar el recorte, la escena o la tienda, **la ventana se paraba** | Fotos grandes | Sigue viva y dice por cuál va |
| **«Todos los productos» tardaba 10 s** en salir | 100 productos | Alrededor de 1 s; las miniaturas llegan después |
| «Hacer todas» acababa **sin decir cuáles no se habían guardado** | Una foto que se sale del cuadro | Lo dice, con el motivo |
| Mientras hacía todas, un cambio de nombres o un «Encajarlo» se perdía | Cambiarlo con el trabajo en marcha | Se conserva |
| La foto de detalle salía **tumbada** si la cámara la marcó en vertical, y con un RAW fallaba | Foto vertical del móvil o RAW | Sale derecha, y los RAW también |
| La miniatura de un recorte enseñaba el fondo quitado | Ver las fotos del producto | Sobre blanco |
| Catálogo: con dos productos del mismo nombre, los dos llevaban la misma foto; los avisos no se veían | «Catálogo en FLOW» | Cada uno la suya, y los avisos se dicen |
| Lista en CSV abierta en Excel: error sin explicar | Guardar encima | Se explica |
| Textos como «3 foto(s)» o nombres internos de los ajustes | Panel y flujos | En español corriente |

## Tiempos con 100 productos y 300 fotos sintéticas de 800 × 600

Con el equipo muy cargado por otros programas.

| Paso | Tarda | Lo más que se para la ventana |
|---|---|---|
| Pasar a otro producto | 0,1 s | menos de 0,1 s |
| Recortar las 299 que faltan (método clásico) | 94 s | 0,5 s |
| La misma escena en los 100 | 96 s | 1,2 s |
| Todas las fotos de la tienda | 195 s | 2 s |
| Volver a abrir | 2,8 s | 2,5 s |

Con fotos de 24 megapíxeles será bastante más. Falta medirlo.

## Lo que falta

Pide lámina o decisión:

- Comparar variantes lado a lado, galerías y más datos por producto (precio, textos).
- Las secciones «Iluminación virtual», «Variantes», «Visualización 3D» y «Mockups y catálogos», que se ven con candado.
- «Recortar las que faltan» y «Usar en todos» ocupan la ventana mientras trabajan. Se pueden parar y seguir luego. Hacerlo en
  segundo plano, como «Hacer todas», pide decidir cómo se enseña.

## Lo que solo se sabrá con un trabajo real

- El recorte con IA en productos de verdad: cristal, metal, pelo, blanco sobre blanco. En las pruebas solo se ha usado el clásico y
  un modelo simulado.
- Si las medidas de Amazon y las demás tiendas siguen siendo esas: no todas se pudieron comprobar en su página, y se dice.
- Si las tiendas aceptan los archivos al subirlos.

## Cómo repetirlo

`python -m unittest tests.test_product_recorrido`
