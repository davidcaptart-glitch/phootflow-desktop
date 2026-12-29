# IMPRESIÓN 3D: repaso de cierre

Recorrido con la ventana real (sin enseñarla) y piezas inventadas: una pieza de FORMS partida en dos, una figura de SCULPT, un
anillo de JOYERÍA y archivos sueltos; revisar, arreglar, orientar, llenar la bandeja, sacar 3MF y STL y volver a leerlos, cerrar y
abrir, mover la carpeta, llenar el disco y dañar archivos. Con resina y con filamento.

Las pruebas están en `tests/test_print3d_recorrido.py`.

## Lo que sale es lo que se ve

- Los 3MF y STL se volvieron a leer: mismas medidas (menos de 0,01 mm de diferencia) y mismo volumen que la bandeja.
- El programa de la impresora se simuló con otro proceso que solo recibe el archivo: lo lee en milímetros y con todas las copias.
  Al cerrar PhootFlow, abrirlo y repetirlo, recibe lo mismo.
- Si Windows no tiene ningún programa para los 3MF, lo dice y da la carpeta donde está el archivo.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Una pieza a la que le faltaba una cara cambiaba de medida al traerla**: una caja de 40 mm pasaba a 40,24 y perdía las esquinas | Un STL de una caja sin un triángulo | Se pone la cara que falta y lo demás no se mueve. Si el agujero no es plano se rehace, como antes, y se dice |
| **La cera de una joya se podía vaciar**, y un STL de JOYERÍA preguntaba las unidades | Guardar el archivo para imprimir en JOYERÍA y añadirlo | Se reconoce, aunque cambies el nombre: en milímetros y sin vaciar. Solo en el equipo donde se guardó |
| **Con el disco lleno, crear o abrir otro trabajo perdía lo último** | Llenar el disco, cambiar algo y pulsar «Nuevo trabajo» | Pregunta antes. Lo que no se pudo guardar se sigue intentando |
| **Abrir desde la lista el mismo trabajo que ya estaba abierto deshacía lo último** | Cambiar las copias y abrirlo antes de un segundo | Se guarda primero |
| **Con la carpeta movida se creaba otra vacía**, sin las piezas | Mover la carpeta con el trabajo abierto y tocar algo | Avisa y no crea nada. Si vuelve a su sitio, se guarda |
| **Un trabajo dañado desaparecía de la lista** | Cortar el archivo del trabajo | Sale como «dañado» y al abrirlo vuelve a lo último bueno; el dañado se aparta |
| **Un trabajo traído de otro PC llegaba sin las piezas** | Copiar la carpeta y abrir el archivo | Vienen con él. Si solo se copió el archivo, dice qué piezas faltan |
| **Una pieza con su malla dañada se quedaba en «Revisando la pieza…»**, y volver a añadirla no la arreglaba | Cortar un archivo de la carpeta «mallas» | Se dice, con un botón para quitarla. Al añadirla otra vez, se arregla |
| **Revisar un anillo tardaba unos dos minutos** | Añadir un anillo de 90 000 triángulos | 17 segundos, con los mismos avisos |
| Nada avisaba de que la pieza original había cambiado | Cambiar en FORMS una pieza ya añadida | «El original ha cambiado». La de aquí no se toca |
| Si no cabía, no se decía qué hacer | Una pieza de 300 mm en una cama de 130 | Propone otra postura, hacerla más pequeña o traerla en trozos |
| **«Exportar», arriba a la derecha, daba error** y no hacía nada | Pulsarlo en Impresión 3D | Menú con todo lo que se puede sacar: abrir en tu programa, 3MF, STL y, con resina, las capas |
| Con cinco trabajos, un tercio de la pantalla de inicio quedaba vacío | Tener cinco trabajos | Los trabajos llenan el ancho |
| Guardar una versión o preparar el archivo con el disco lleno fallaba sin decirlo | Disco lleno | Lo dice |

## Cada botón, pulsado

`tools/recorrido_print3d.py` pulsa cada control de cada pantalla con la ventana real (sin enseñarla), con resina y con filamento, vacío y sin
piezas; `tools/capturas_print3d.py` hace las capturas.

## Lo que falta

- **Ninguna impresora ni ningún programa de verdad**: no se ha abierto un 3MF en Chitubox, OrcaSlicer o Cura, ni se ha impreso nada.
- **La joya no llega con un botón**: hay que guardar el archivo en JOYERÍA y añadirlo.
- **Partir una pieza no tiene botón en ningún sitio.** El motor de FORMS sabe hacerlo, también con encajes para volver a unirla, y lo que
  parte llega aquí en trozos (probado así), pero su ventana no lo ofrece.
- **Una pieza cambiada en FORMS no se pone al día sola**: hay que quitarla y añadirla.
- El tiempo de revisar se midió con el equipo ocupado por otras tareas.
