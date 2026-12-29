# SCULPT: repaso de cierre

Recorrido con la ventana real y un personaje dibujado de 15 partes: traer el dibujo, profundidad, pinceles, pintar, quitar lo
esculpido, los cuatro estilos de vista, exportar, llevarlo a RENDER y cerrar. «Crear con IA» no se ha llamado de verdad.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Con el disco lleno se perdía lo esculpido** al empezar otra figura, abrir otra, traer un dibujo o volver a una versión | Llenar el disco, esculpir y pulsar «Nueva» | Dice que no se ha podido guardar y pregunta antes de seguir |
| **El STL salía tumbado** en los programas de impresión y al volver a leerlo en PhootFlow | Exportar a STL y traerlo a IMPRESIÓN 3D | Sale de pie, como el 3MF |
| **Volver por el historial perdía lo último** si aún no se había guardado | Un trazo y, enseguida, volver a un paso anterior | Antes se guarda como versión |
| **Una figura dañada no se abría desde LIBRARY** | Dañar su archivo y abrirla desde LIBRARY | Se abre con lo último bueno y se dice |
| **Una figura traída de otro equipo llegaba sin lo esculpido**, sin explicarlo | Copiar la carpeta de una figura y abrirla | Trae lo esculpido y lo pintado. Si solo llega el archivo suelto, dice qué falta |
| Los avisos al exportar no se veían: partes sueltas, partes que se cortan, STL sin color | Exportar a STL una figura de varias partes | Salen al acabar |
| Duplicar con el disco lleno daba un error sin explicar, y algunos salían en inglés | Duplicar sin sitio | En palabras |

También se comprobó, y ya iba bien: quitar lo esculpido respeta lo pintado y se deshace; GLB, OBJ, 3MF y STL vuelven con las mismas
medidas; la figura llega a IMPRESIÓN 3D con su tamaño; la mascota queda en la barra de abajo y no tapa texto.

## Una figura grande

Con 399 000 triángulos en total y el equipo ocupado: subir el detalle, 17 s; un trazo de prueba, 1,6 s; deshacer, 0,1 s; exportar a GLB,
5,4 s (9 MB). Guardar no para la ventana.

## Añadido el 29/12 (tanda 1 de las fichas 3D)

- **Silueta**: un estilo más en «Estilo». Toda la figura en negro sobre blanco, para juzgar la forma.
- **Llevar a IMPRESIÓN 3D**: la figura entera llega como una sola pieza enlazada a un trabajo nuevo, con vuelta aquí. Si ese trabajo ya la
  tiene igual, se enseña ese. No une las partes: eso lo ofrece IMPRESIÓN 3D al revisar.
- **Aristas y huecos** en «Color»: aclara lo que asoma y oscurece lo hundido de la parte elegida (`sculpt/edges.py`). Mover un regulador
  rehace el mismo paso, no añade otro. Va encima de lo pintado y respeta la máscara.

## Añadido el 29/12 (tanda 2)

- **Formas básicas** para empezar sin dibujo o añadirlas: esfera, cubo, cilindro, cápsula, cono, aro y losa. La primera mide 60 mm.
- **Mover, girar, escalar, duplicar y pasar al otro lado** una parte, con el asa común o escribiendo la medida. Mover conserva el enlace con
  su dibujo; girar y escalar le dan malla propia.
- **Pincel «Textura»** (T): escamas, poros, cuero, corteza, piedra, tejido o el relieve de una imagen tuya (`sculpt/texture.py`). «Al pasar»
  llena: insistir no lo engorda y otro trazo igual sigue la misma capa, hasta que cambias algo o usas otro pincel. «Estampa» lo pone una vez,
  tan grande como el pincel. De la imagen se guarda solo el relieve, sin color ni datos. Avisa si la malla es gruesa para ese dibujo.
- **Una sola piel**: «se movió 11 mm» era un fallo de la medida, que contaba puntos de dentro. La superficie de fuera se mueve como mucho
  0,58 mm en la figura de prueba.

Fluidez del pincel «Textura» en una parte de 500 000 triángulos: 5 ms por toque en 2 800 puntos y 10 ms en 7 000, como «Inflar»
(`python tools/medir_sculpt.py 500`, con el equipo ocupado).

## Añadido el 29/12 (tanda 3)

- **Por una línea**: tubo, mechón, cuerda, trenza y cuentas, dibujados sobre la figura (`sculpt/tube.py`). Se cambian después sin volver a
  dibujar, mientras no se esculpan.
- **Doblar y retorcer** una parte con lo que lleva encima, o toda la figura (`sculpt/warp.py`).
- **Separar la zona** de la máscara en otra parte, o **sacarla con grosor**, y **unir, restar o quedarse con lo común** de dos partes
  (`sculpt/cut.py`).

## Añadido el 29/12 (aristas exactas)

- **Unir, restar, lo común y partir**, con el canto exacto (`sculpt/exact.py`, con manifold3d 4.0.0, Apache-2.0; hay versión para Windows y para Mac).
  Lo que no toca el corte conserva sus triángulos, su color, su máscara y lo esculpido. «Partir» da los dos trozos, que encajan.
- **Sin la librería** todo sigue como antes, con triángulos parejos. También se puede elegir quitando «Aristas exactas».
- **Una malla con huecos o caras del revés** no se arregla a escondidas: se dice cuál es y hay que quitar «Aristas exactas» para seguir.

| Dos partes, en total | Restar, exacto | Unir, exacto | Restar, como antes | Unir, como antes |
|---|---|---|---|---|
| 200 000 triángulos, sin pintar | 1,0 s | 5,0 s | 166 s | 146 s |
| 200 000 triángulos, una pintada | 6,6 s | 7,8 s | 175 s | 160 s |
| 1 000 000 triángulos, sin pintar | 5,0 s | 14,7 s | — | — |

Medido con otras sesiones trabajando en el mismo equipo. Las partes son una esfera y una cápsula de distinto color, con relieve.

**A quién más le sirve** (sin hacer):

- **IMPRESIÓN 3D**, sí: «una sola piel» (`print3d.check.repair`) rehace hoy todos los triángulos y mueve un poco la superficie. Uniendo los trozos
  cerrados con `sculpt.exact`, solo cambiaría lo que se cruza. También valdría para partir una pieza que no cabe en la impresora.
- **FORMS**, no para sus sólidos: su motor ya une y resta exacto. Podría servir para mallas traídas de fuera (STL), que ese motor no corta bien.

## Añadido el 29/12 (ventanas interiores)

Solo con el marco nuevo (`sculpt_windows.py`; apagado, las de siempre): «Abrir» enseña cada figura con su dibujo, que sale de `sculpt/picture.py` sin
tarjeta gráfica y se guarda en `<cfg>/sculpt/miniaturas`; «Exportar» dice para qué es cada formato antes de pedir dónde; el color de una parte se
elige con el selector de «Pintar», y los atajos tienen barra para bajar (antes medían 2.000 píxeles de alto). Al mirar lo creado con IA, el último
botón ya no queda debajo de «Atajos». Pruebas en `tests/test_sculpt_frame.py`.

## Cierre del módulo (29/12, tarde)

- Todo pulsado con la ventana real a 1366×768 y a 1920×1080, con figura, con un dibujo y sin figura: `tools/recorrido_sculpt.py`. Ningún error, nada cortado.
- Lo que salió y está arreglado: la fila «Máscara» seguía esculpiendo (ahora coge el pincel de máscara); los cuatro botones de «Unir o restar» se pisaban en una
  ventana baja; «Nueva figura» con «Unir o restar» abierto daba un error; un submenú de «Más» salía encima de lo primero; «Detalle», «Llevar a IMPRESIÓN 3D»,
  «Guardar una versión» y «Duplicar la figura» se apagan cuando no harían nada; «Crear con IA» dice los minutos en vez de miles de segundos.
- Cada pincel, máscara, unión, forma, línea, pintura y cambio de malla: se hace, se deshace y se rehace igual. Guardar, abrir otra y volver: la figura y lo
  pintado, iguales (la forma, a menos de 0,00001 mm).
- Aspecto de día (`sculpt_look.py`): lienzo claro, títulos y reguladores legibles. De noche, igual que antes.
- Capturas: `tools/capturas_sculpt.py`.

## Lo que falta

- El canto se ve vivo: cada triángulo recuerda de qué trozo viene (`patch`) y `mesh.parted` da a cada cara su luz en esa arista, también al
  esculpir encima, guardar, subdividir y llevar a RENDER. Rehacer la malla (Reducir, triángulos parejos) lo olvida: el canto vuelve a verse suave.
  Los cortes guardados antes del 29/12 por la tarde se ven como estaban.
- El .exe con la librería dentro no se ha compilado aún: lo comprobará el build.
- No se ha probado con lápiz, ni cerrar la ventana a mitad de un trazo.
- «Crear con IA» solo está probado con respuestas simuladas.

## Cómo repetirlo

```
python -m unittest tests.test_sculpt_recorrido
```
