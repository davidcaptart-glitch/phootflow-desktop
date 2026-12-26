# FASHION: repaso de cierre

Recorrido de punta a punta con la ventana real (`tests/test_fashion_recorrido.py`), todo inventado (club, nombre,
colores y diseño). Pasos:

1. Una camiseta nueva, con texto en el delantero, una forma en la espalda y rayas en una manga.
2. Un diseño de GRAPHICS enlazado como escudo, que luego se cambia en GRAPHICS.
3. Dos combinaciones de color.
4. Dorsal con nombre y número.
5. Pasar el diseño a una sudadera.
6. Una colección con las dos combinaciones y la sudadera.
7. Ficha técnica en PDF.
8. Enviar a DTF, y enviarlo otra vez.
9. GLB.
10. Deshacer y rehacer.
11. Cerrar y volver a abrir.

No se han tocado los cuerpos ni el maniquí.

## Lo que fallaba

Nada de lo recorrido falló:

- el escudo avisa al cambiar en GRAPHICS y «Actualizar» lo pone al día;
- reenviar a DTF no duplica el trabajo;
- el GLB trae una malla por pieza;
- deshacer y rehacer dejan el proyecto exactamente igual;
- al volver a abrir siguen las capas, las combinaciones, el dorsal, el enlace al diseño de GRAPHICS, la colección y la
  copia en la sudadera (con su origen).

## Lo que se ha puesto al día

- Guía de Academy «Una camiseta estampada»: añade **Exportar en 3D (GLB)…** y **Vídeo de la prenda girando…**, que no
  salían en ninguna guía.

## Lo que no se ha podido probar en la prueba automática

- Las fotos de producto necesitan OpenGL 3.3, y las pruebas corren sin pantalla (offscreen). La prueba lo dice y
  sigue.
- Se probaron aparte con la tarjeta gráfica de este equipo: salen frente, perfil y espalda sobre blanco, con el arte.
- El vídeo de la prenda girando, por lo mismo.

## Segunda pasada: lo que se rompía y ya está arreglado

La primera pasada fue un solo recorrido por el camino fácil. En la segunda se buscaron fallos con la ventana real.

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Reenviar a DTF tras quitar una zona mezclaba los estampados**: el de abajo sustituía al de arriba y se imprimía dos veces | Dos textos en el delantero, enviar, borrar el de arriba y enviar al mismo trabajo | Cada zona se reconoce por su arte. Lo que ya no está en la prenda se avisa y se puede quitar del trabajo |
| **Reenviar dejaba las copias en 1** | Pedir 50 copias y reenviar | Se conservan las que hubiera |
| Enviar a otro trabajo cambiaba los archivos del primero | Enviar la misma prenda a dos trabajos | Cada trabajo tiene los suyos |
| **Un degradado salía vacío en el SVG del taller** | Una forma con degradado y «Enviar a DTF» | Sale igual que en el PNG y el PDF |
| **La ficha y DTF daban medidas distintas** | Un PNG con borde vacío: 28,0 × 18,7 cm en la ficha y 18,7 × 9,4 en DTF | La misma medida en la ficha, la ventana de envío y el archivo |
| **Con el disco lleno, cambiar de proyecto perdía los cambios** | Disco lleno y abrir otro proyecto | Pregunta antes, y vuelve a intentar guardar solo |
| **Un proyecto ocupado por otro programa se tomaba por dañado** y se sustituía por una versión antigua | Abrirlo mientras otro programa lo bloquea | No se toca y se dice |
| Con una versión guardada también dañada, o una prenda dañada, el proyecto no se abría | Cortar los archivos | Se recupera la versión anterior que sirva, y solo se pierde la prenda dañada |
| **Abrir un archivo con FASHION cerrado enseñaba otro proyecto**, el último | Doble clic en un .pffashion | Se abre el que se pidió |
| **Ctrl+Z con el arte agarrado deshacía otra cosa**, y el arte se iba con el ratón | Arrastrar y pulsar Ctrl+Z sin soltar | Vuelve a su sitio y no deshace nada más |
| Un clic en el arte borraba lo que se podía rehacer; deshacer cambiaba también la cámara y la postura | Deshacer, girar la prenda y pinchar el arte | Ni una cosa ni la otra |
| **Una imagen perdida o dañada salía en blanco sin avisar**, también a DTF | Borrar o cortar el archivo de `fashion/recursos` | Se recupera sola si el original no ha cambiado. Si no, se dice, se pregunta antes de exportar y no se envía a DTF |
| Las fotos de más de 64 MP no entraban y las verticales de móvil salían tumbadas | Añadir una de cada | Entran y salen derechas. Las que ya estaban en un proyecto se quedan como están |
| **Al pasar por varias prendas, la que mirabas esperaba a todas**: 117 s | Pasar por doce prendas nuevas | Va primero: unos 35 s con el mismo equipo, muy ocupado |
| El fallo al preparar una prenda en 3D salía en inglés, y una miniatura fallida paraba las demás | Un error en la simulación | En palabras, y las demás siguen |
| Al volver de GRAPHICS no se decía que el diseño había cambiado hasta pinchar la capa | Cambiarlo allí y volver | Se dice al volver, y también en la ficha y al enviar |
| Durante el vídeo se podía cambiar la prenda o empezar otro | Exportar el vídeo y tocar la ventana | Espera a que acabe o a que lo canceles |
| «Guardar imagen» fallaba en silencio; un nombre como «Local / Visitante» impedía guardar las fotos de producto | Carpeta sin permiso; ese nombre | Se dice, y la imagen anterior no se pierde |
| La muestra de una combinación enseñaba colores de arte ya borrado | Guardar la combinación y borrar la forma | Solo los que quedan |
| **Una capa creada desde fuera de la ventana iba al bajo de la prenda** | Receta u otro módulo | Va al centro del pecho o de la espalda, como en la ventana. Si se le da sitio o tamaño, se respeta |

## Comprobado: todos dicen lo mismo

Con imagen girada, recortada y transparente, texto en arco, degradado, rayas, camuflaje, ribete y arte que cruza la costura, se
comparó pieza a pieza la textura del visor con el PNG, el SVG y el PDF de DTF. Coinciden; solo cambia el borde, porque en el visor
el arte llega 2 mm más allá de la costura. El GLB usa esa misma textura. El lavado de la tela no va en el GLB, y ahora se dice al
guardarlo.

## Con un proyecto grande

Doce prendas con 25 capas cada una y ocho fotos de 24 MP, con el equipo al 99 %: cambiar de prenda bloquea 0,05 s como mucho,
mover una capa 0,04 s, guardar 0,05 s, ficha 1,7 s, DTF 4,5 s y GLB 0,8 s. Pico de memoria, 0,8 GB.

## Lo que falta

- Si al cerrar PhootFlow el disco sigue lleno, los últimos cambios de FASHION se pierden: el cierre lo lleva la ventana principal
  y no pregunta.
- Con la tarjeta gráfica se han vuelto a sacar las fotos de producto y un vídeo corto, y salen bien. Mover el arte con el ratón
  sobre la prenda en 3D no se ha podido probar.

## Lo que solo se sabrá con prendas reales

- Si las medidas de la ficha y las zonas de DTF cuadran con lo que mide el taller en una prenda impresa.

## Cómo repetirlo

```
python -m unittest tests.test_fashion_recorrido tests.test_fashion_repaso
```
