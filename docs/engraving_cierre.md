# GRABADO: repaso de cierre

Recorrido de punta a punta con la ventana real y un trabajo inventado: una placa de 80 × 50 mm con un dibujo hecho en VECTOR, un logotipo
en SVG y una foto. Pieza, diseño y vuelta, foto a puntos, material, rejilla de prueba, operaciones por color, SVG en milímetros, duplicar,
cerrar y abrir, mover la carpeta, abrirlo en otro equipo y archivos dañados. Nada se conecta con ninguna máquina (D-341).

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Un dibujo dañado con el programa cerrado se perdía**: al abrir el trabajo se borraba la última copia buena y se guardaba la dañada | Dañar el `.pfvector` del trabajo y abrirlo | Ofrece volver a la última copia buena. El archivo dañado se aparta. Si dices que no, la copia sigue ahí para la próxima vez. Vale también si el dibujo se ha borrado |
| **Un trabajo con el archivo dañado desaparecía de la lista** sin decir nada | Dañar `proyecto.pfengrave` | Sale en la lista con «Archivo dañado», y al abrirlo ofrece su última versión buena |
| **Con la carpeta de datos en otro sitio, el trabajo no encontraba su dibujo ni sus fotos**, y no se podía exportar | Mover o restaurar la carpeta de datos en otro sitio | Los encuentra en su carpeta |
| **Con una copia de la carpeta y la de partida en el mismo disco, se escribía en la de partida** | Copiar la carpeta de datos y abrir la copia | Cada una usa lo suyo |
| **Un trabajo traído de otro equipo llegaba sin dibujo** | Copiar la carpeta de un trabajo y abrir su archivo en otro equipo | Trae su dibujo y sus fotos |
| **La copia de un trabajo decía que ya estaba exportada** | Exportar y pulsar «Duplicar» | Empieza sin exportaciones |
| Con el dibujo dañado decía «Se ha cambiado fuera» y «Aún sin diseño», y dejaba pulsar Exportar | Dañar el dibujo con el trabajo abierto | Dice que está dañado, y Exportar queda apagado |

También se comprobó, y ya iba bien: lo dibujado en VECTOR vuelve al trabajo; el SVG sale a 80 × 50 mm y sin la guía; exportar dos
veces da el mismo archivo; el valor elegido en la rejilla llega a las operaciones del trabajo; la copia tiene su dibujo y sus fotos; y
ninguna potencia ni velocidad viene puesta de fábrica.

## Joyas

JOYERÍA graba el nombre o el dibujo **en la propia pieza**, en FORMS («Grabar un nombre o un dibujo…»), y comprueba el metal que queda debajo.
Llevar una joya ya fundida a GRABADO con la zona preparada (D-385) **no existe todavía**. Pide una pantalla nueva y saber qué láser se
usaría: el de diodo de D-341 no se da por bueno para oro ni plata.

## Lo que falta

- Lo de las joyas, arriba.
- Si se abre en otro equipo solo el archivo `.pfengrave`, sin la carpeta que lo acompaña, el dibujo no viaja con él. Lo dice y deja buscarlo.
- Si se daña una foto del trabajo, no hay copia: se vuelve a importar.

## Lo que solo se sabrá con una máquina real

- Si los archivos se graban como se ven. No se han probado en ningún láser.
- Si el tono de la foto se parece al de la vista previa: depende del material.
- Si el tiempo previsto se cumple.

## Cómo repetirlo

`python -m unittest tests.test_engraving_recorrido tests.test_engraving tests.test_engraving_gcode tests.test_engraving_laser_page`.
