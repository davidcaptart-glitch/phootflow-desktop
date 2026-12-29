# RENDER: repaso de cierre

Recorrido con la ventana real y una figura traída de SCULPT: escena, luces, materiales, cámaras, imagen, giro, vídeo entre cámaras,
cancelar, cerrar a medias y seguir. Todo con objetos; ninguna persona.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Con el disco lleno se perdía la escena** al empezar, abrir o duplicar otra, y no se volvía a intentar guardar | Llenar el disco, mover una luz y pulsar «Nueva» | Pregunta antes de seguir, y lo sigue intentando cada 20 s |
| **Un vídeo cortado por falta de sitio se daba por bueno** | Llenar el disco durante un vídeo | Se comprueba que se lee hasta el final. Si no, se quita y se dice |
| **Al fallar un vídeo o una imagen, el aviso solo decía su nombre** | Provocar un fallo al renderizar | Dice el motivo |
| **Una escena dañada no se abría desde LIBRARY** | Dañar su archivo y abrirla desde LIBRARY | Se abre su última versión y se dice |
| **Las partes de una maqueta de BRAND se llamaban todas «pieza»** | Traer la taza o el portátil | Taza, Asa, Café, Marco, Pantalla… En escenas de antes, lo que habías cambiado se conserva al actualizar |
| Sin sitio, «Renderizar» fallaba sin decir nada | Llenar el disco y renderizar | Lo dice |

También se comprobó, y ya iba bien: cancelar o cerrar a mitad no deja archivos a medias; lo pendiente aparece al volver y se puede
seguir; un trabajo que falla no para los demás.

## Tiempos

Un vídeo entre dos cámaras de 2 s en Normal, a 1920 × 1080, tardó 59 s con el equipo ocupado. Es el tamaño más grande del vídeo.

## Añadido el 29/12 (tanda 1 de las fichas 3D)

- **Fondo degradado**, hacia arriba o desde el centro, con tus dos colores.
- **Brillo donde toques**: tocas la pieza y la luz elegida se coloca para que su reflejo caiga ahí.
- **Sombra de tu imagen**: un logotipo o una ventana propios delante de un sol o de un foco. La imagen se copia en la escena.
- **Halo** alrededor de lo que brilla más que el blanco, en «Exposición». Lo pinta el motor de Studio (`night_fx`).
- **«Dibujo» en los materiales a tamaño real no hacía nada**: ahora agranda o encoge la veta. En los demás iba al revés (más era más
  pequeño) y ya dice el tamaño. Las escenas guardadas se ven igual.

Con todo lo nuevo apagado, 27 imágenes de referencia salen iguales al píxel.

## Añadido el 29/12 (tanda 2)

- **A qué piezas da cada luz**: en «Luz elegida», quitar a una pieza su luz, su brillo o su sombra.
- **Tu foto detrás**: cada cámara puede llevar la suya, con el producto encima y su sombra sobre ella. Los vídeos entre cámaras van sin foto.
- **Sombra en el PNG transparente**: «Su sombra», junto a «Fondo transparente».
- **Materiales con tus fotos**: con una foto suelta se hace que repita sin juntas y se calcula un relieve aproximado; de una textura con varias
  imágenes, eligiendo una vienen las demás. Se dice cuánto mide y sale a su tamaño. El regulador «Transparente» se llama ahora «Cristal».

## Añadido el 29/12 (tanda 3)

- **PSD por capas**: la imagen, cada objeto, las luces, las sombras y la profundidad, para retocar en EDITS o en Photoshop
  (`render3d/layers.py`).
- **Despiece y corte**, por cámara, también en el giro y en el vídeo (`render3d/exploded.py`).
- **Acabados** con nombre, y todos renderizados de una vez (`render3d/finishes.py`).
- **Giro para la web**: un archivo .html que se gira con el dedo, con las fotos dentro (`render3d/webturn.py`). Probado en el navegador con el
  ratón y las flechas simulados; no en un móvil de verdad.

Las 27 imágenes de referencia siguen iguales al píxel sin usar nada de esto.

## Lo que falta

- **Seguir un vídeo a medias lo empieza de cero.** Las imágenes ya hechas sí se conservan.
- Las cuatro escenas listas y los materiales pasan sus pruebas, pero en este recorrido no se han mirado una a una.
- Una escena guardada antes sigue diciendo «pieza» hasta que traigas un cambio de BRAND.
- Los nombres de la camiseta son los de la prenda en FASHION.

## Cómo repetirlo

```
python -m unittest tests.test_render_recorrido tests.test_render3d_link
```
