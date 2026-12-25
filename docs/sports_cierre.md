# SPORTS: repaso de cierre

Recorrido de punta a punta con la ventana real y un club inventado: dos equipos, 16 deportistas menores (dos se llaman igual),
dos partidos y 300 fotos sintéticas de dos fotógrafos con los mismos nombres de archivo. Plantilla, clasificar, permisos, copiar
a las familias y piezas del partido.

SPORTS no comparte nada en Drive: lo que entrega son carpetas («Buscar fotos» › «Copiar sus fotos…») y las piezas de
«Preparar las piezas». «Galerías» y «Venta de fotos» siguen en «Próximamente», así que aquí no había Drive que probar.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **A una familia le llegaban fotos con otro menor sin permiso** | Confirmar a dos jugadores en la misma foto, poner «no» a uno y copiar las del otro | Esa foto no se copia, y se dice cuántas y por quién |
| **Las fotos de dos jugadores que se llaman igual acababan en la misma carpeta** | Dos «Lucía García», copiar las de las dos | Cada una tiene la suya, con su dorsal, su equipo o su año. Al asignar a mano también se distinguen |
| **Un permiso retirado no se notaba en las piezas ya preparadas**: su foto y su nombre seguían saliendo para redes | Preparar las piezas de un partido, retirar el permiso de un jugador y volver a abrir o exportar | Se quitan solas su foto y su nombre (queda el dorsal), y se dice. Vale también para lo retocado en GRAPHICS. Si su nombre está en un texto escrito a mano, avisa |
| **Cambiar la foto de una pieza ya retocada en GRAPHICS no hacía nada**: seguía la de antes | Retocar una pieza en GRAPHICS y elegir otra foto en «Fotos» | Llega la nueva, salvo que la hayas cambiado allí a mano |
| **Un permiso retirado después de copiar no decía nada** | Copiar las fotos de un jugador y ponerle «no» | Se dice al momento, en Panel y en «Buscar fotos», y las copias se pueden mandar a la Papelera. Las que alguien ha cambiado no se tocan |
| **Volver a una versión anterior devolvía un permiso retirado** | Retirar un permiso y volver a una versión de antes | El «no» de hoy se conserva |
| **Repetir la copia la duplicaba** (24 archivos, luego 36, luego 48) | Dos cámaras con los mismos nombres y copiar varias veces | No se duplica. Lo exportado otra vez sustituye a lo de antes, y lo que ya no va, a la Papelera |
| **Con la carpeta movida no había salida en «Eventos»**, y Panel no avisaba | Mover la carpeta de un partido | «Decir dónde está…». Lo clasificado, los permisos y las copias siguen valiendo. Si eliges la de otro partido, no la acepta |
| **Con la carpeta movida y la ventana abierta, se creaba otra carpeta vacía** con lo nuevo | Mover la carpeta y confirmar una foto | Dice que no se ha guardado, y no crea nada |
| **Un archivo de clasificación dañado, o de otro partido, se perdía al guardar encima** | Dañar `sports.json`, o enlazar la carpeta en el partido equivocado | Se aparta, no se borra. Si la carpeta vuelve a su partido, se recupera lo suyo |
| «Es otra persona» dejaba la misma foto en la cola | «Buscar fotos» › «Por confirmar» | Pasa a la siguiente |
| Dos «DSC0000» iguales en pantalla | Dos fotógrafos en un partido | Se dice de qué sesión es |
| Textos con «(s)», «1 fotos» y un «Próximamente» del lector de dorsales, que ya existe | Mirar Panel, Clasificar y Buscar fotos | Corregidos |

También se comprobó, y ya iba bien: nada se confirma solo, cerrar y abrir a mitad, y que las fotos originales no cambian en ningún
paso. Clasificar 200 fotos tarda entre 19 y 31 segundos en este equipo; la lista se pinta en menos de uno.

## Lo que falta

- La ficha del club que necesita servidor (D-422): fuera de este repaso.
- «Galerías» y «Venta de fotos»: sin empezar.
- Si en una pieza retocada en GRAPHICS se escribe un nombre en un texto nuevo, SPORTS no lo ve.
- Una foto elegida del disco, de fuera del partido, no se puede comprobar: SPORTS no sabe quién sale.

## Lo que solo se sabrá con un partido real

- Si el color de la camiseta acierta con barro, sombra o equipos de colores parecidos.
- Cuánto acierta el lector de dorsales, y si las caras reconocen bien a niños de la misma edad.
- Si nadie se escapa: una foto solo se aparta si está **confirmado** que sale quien dijo que no.
- Tiempo y espacio con 1500 o 2000 RAW.

## Cómo repetirlo

`python -m unittest tests.test_sports_recorrido tests.test_pack_view`.
