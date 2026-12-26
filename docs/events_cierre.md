# EVENTS: repaso de cierre

Recorrido de punta a punta con la ventana real y un torneo inventado, con fotos dibujadas y sus datos de cámara: abrir la carpeta, analizar,
revisar, recortar, estilos, «Entrégame», exportar, personas, cerrar a mitad y volver, volver a exportar y mover la carpeta. Con 14,
300 y 2 000 fotos.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Lo que cambiabas después de exportar no llegaba nunca a la entrega**: ni un recorte, ni un estilo, ni la calidad | Exportar, cambiar el recorte de una foto y volver a exportar | Se rehacen solo las fotos cambiadas. Si cambias un ajuste de toda la sesión, pregunta: «Volver a hacerlas» o «Solo lo nuevo» |
| **Una foto descartada después de exportar seguía en la entrega** | Exportar, descartar una y volver a exportar | Sale de la entrega a la carpeta «Retiradas», sin borrarse. También sale de «Personas», de Drive y de la carpeta sincronizada; si no se puede, lo dice |
| **Un JPG borrado a mano de la entrega no volvía** | Borrar un JPG de «Entrega» y exportar | Se vuelve a hacer |
| **Una foto ya entregada se descartaba sola al volver a abrir la sesión** y, al exportar, su original se iba a «Descartadas» | Solo salió con 2 000 fotos: al apartar las malas sube la nitidez media, y una aprobada justa queda por debajo | Lo ya entregado solo lo descarta una persona |
| **Mover la carpeta obligaba a analizarla entera otra vez** | Cerrar, mover la carpeta y abrirla | Se abre con todo hecho, y exportar no repite nada |
| **Mover la carpeta con la sesión abierta creaba otra vacía** en el sitio de antes, y lo que decidías se quedaba ahí | Mover la carpeta y marcar una favorita | Avisa de que no se ha guardado y no crea nada. Al abrirla en su sitio nuevo, lo decidido va con ella |
| **Un archivo que no se podía leer se trataba como descartado**: se apartaba y, con «Borrar las descartadas», se borraba | Una copia a medias o un JPG dañado en la carpeta | Se queda en su sitio y se dice cuántos son. Solo se aparta si lo descartas tú |
| **Recuperar una descartada después de exportar daba error**: su original ya estaba en «Descartadas» | Exportar, volver a conservar una descartada y exportar | Su original vuelve a la carpeta y la foto entra en la entrega |
| **La carpeta de un «Entrégame» no se podía poner al día** desde su página | Exportar un «Entrégame» y cambiar una de sus fotos | Aparece «Poner al día», que rehace solo esa |
| **Al volver a abrir una sesión exportada no se veían las descartadas**: había que sacarlas a mano de «Descartadas» | Exportar con «Mover las descartadas», cerrar y abrir | Salen en el filtro «Descartadas». Si conservas una, su original vuelve a la carpeta al exportar |
| **La ventana se paraba unos 3 segundos** la primera vez que EVENTS se quedaba quieto, al preparar STUDIO | Abrir una sesión y esperar | Se prepara a trozos: el más largo, unas décimas. Entrar por primera vez en STUDIO tarda la mitad |
| Al volver a exportar sin cambios decía «0 archivos nuevos» | Exportar dos veces | «La entrega ya estaba al día: 171 fotos, nada que rehacer.» |

Un JPG de la entrega que hayas retocado con otro programa no se pierde: si hay que rehacer esa foto, el tuyo se guarda antes en «Retiradas».

También se comprobó, y ya iba bien: analizar no toca los originales, exportar tampoco cambia ni uno, cancelar el análisis o la
exportación y seguir después, volver a la foto donde lo dejaste, y que lo decidido a mano se conserva.

## Tiempos

Con fotos dibujadas pequeñas y el equipo ocupado con otras pruebas a la vez: sirven para comparar 300 con 2 000, no para una sesión real.

| | 300 fotos | 2 000 fotos |
|---|---|---|
| Abrir y analizar | 87 s | 7 min |
| Volver a abrir a mitad de la revisión | 20 s | 26 s |
| Exportar lo que falta tras cancelar | 86 s | 3 min 37 s (843 fotos) |
| Exportar otra vez sin cambios | 2 s | 4 s |
| Exportar tras cambiar tres fotos y borrar un JPG | 4 s | 5 s |
| Abrir la carpeta movida | 17 s | 18 s |

## Lo que falta

- Al volver a abrir, la curva y el color comunes de la sesión se calculan con las fotos que quedan. Una foto que rehagas entonces puede variar
  muy poco respecto a las demás; no se ha medido cuánto.
- Las descartadas de sesiones que ya abriste otra vez con una versión anterior no salen: su análisis se perdió entonces. Siguen en «Descartadas».
- La carpeta de un «Entrégame» conserva las fotos que aceptaste aunque luego descartes alguna en la sesión.

## Lo que solo se sabrá con una sesión real

- Tiempo y memoria con 1 500 o 2 000 RAW de verdad.
- Quitar de Drive una descartada con una cuenta real: aquí se ha probado con un Drive simulado.
- Una carpeta en un disco externo que se desconecta a mitad.

## Cómo repetirlo

`python -m unittest tests.test_events_recorrido tests.test_export_state tests.test_events_pick_ui`.
