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

## Lo que falta

- **Seguir un vídeo a medias lo empieza de cero.** Las imágenes ya hechas sí se conservan.
- Las cuatro escenas listas y los materiales pasan sus pruebas, pero en este recorrido no se han mirado una a una.
- Una escena guardada antes sigue diciendo «pieza» hasta que traigas un cambio de BRAND.
- Los nombres de la camiseta son los de la prenda en FASHION.

## Cómo repetirlo

```
python -m unittest tests.test_render_recorrido tests.test_render3d_link
```
