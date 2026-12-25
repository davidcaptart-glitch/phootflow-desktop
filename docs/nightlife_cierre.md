# NIGHTLIFE: repaso de cierre

Recorrido de punta a punta con la ventana real y una noche inventada: un club, 40 fotos sintéticas de dos fotógrafos con los
mismos nombres de archivo, dos artistas por horario, descarte, galería, entrega y retirada de fotos. Google Drive, siempre
simulado.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Una foto retirada volvía a salir** al mover su carpeta y enlazarla otra vez. Lo mismo con los menores marcados | Retirar una foto en «Privacidad», mover la carpeta, quitar el enlace y volver a enlazarla | «Decir dónde está…» cambia solo la carpeta. Quitar y volver a enlazar tampoco pierde lo retirado. Si la enlazas como nueva, pregunta si es la misma |
| **Con una carpeta sin encontrar, sus fotos parecían sobrar**: poner al día la galería las quitaba del enlace | Desconectar el disco de un fotógrafo y pulsar «Poner al día la galería…» | No se envía, prepara ni quita nada hasta que aparezca, y se dice cuál falta |
| **Repetir la entrega con una foto menos mezclaba las viejas y las nuevas** (37 archivos en vez de 19) | Preparar, quitar una estrella y volver a preparar | Cada foto conserva su número; la copia que ya no va, a la Papelera. Si alguien cambió una copia, no se toca: la nueva va al lado |
| **Menor marcado después de compartir**: solo lo decía Galería | Enviar galería y entrega; luego marcar en qué fotos sale | Se dice al momento, y queda en Panel, Galería y Entrega con lo que hay que hacer |
| **Tras mover una carpeta, los enlaces y las respuestas seguían con la de antes**: al retirar una foto no se encontraba en Drive | Enviar, mover la carpeta y retirar una foto | Lo compartido y las respuestas también cambian de carpeta. A CELEBRATION le pasaba igual |
| **Una estrella o un corazón quitaban el revelado a una foto retocada en EDITS** | Retocar en EDITS una foto sin pasar por STUDIO y ponerle una estrella | La valoración ya no cuenta como revelado. Pasaba en todo PhootFlow |
| **Foto editada después de enviarla**: la galería no decía nada | Enviar y cambiar esa foto en Studio | La galería avisa |
| Textos con «(s)» y «sin ficha en LIBRARY» | Mirar Panel, Fotos y Entrega | Corregidos |

También se comprobó, y ya iba bien: cerrar y abrir a mitad, repetir la entrega sin cambios y que las fotos originales no cambian
en ningún paso.

## Los presets de noche

No hay página propia ni hace falta lámina: «Fotos» › «Presets de noche…» abre la biblioteca de presets de EVENTS (aprobada, D-398)
sobre la sesión elegida, en «Discoteca», con las elegidas (★) ya marcadas en «Solo en unas fotos…». Una sola biblioteca. Las dos
entradas «Próximamente» se han quitado de la ventana.

De paso, un fallo de EVENTS: **poner otro preset a fotos ya exportadas no las volvía a exportar**. Ahora sí, solo esas.

`nightlife/looks.py` (looks en el revelado de Studio, con flash simulado y halos, que esa biblioteca no pone) queda hecho y probado,
pero ninguna pantalla lo usa.

## Lo que falta

- La biblioteca va por sesión: con dos fotógrafos, el preset se pone una vez en cada una.
- El botón está probado por partes (la biblioteca y el espacio), no el salto completo con la ventana principal.
- **Dos fotógrafos con los mismos nombres**: en las rejillas se ven dos «DSC0006» sin decir de quién es cada una. No se confunden
  por dentro.
- Que proponga looks según la foto (resto de la fase 6) y los flyers y vídeos (fase 9): sin empezar, no son parte de este cierre.

## Lo que solo se sabrá con una noche real

- Si el descarte acierta con el movimiento, el flash y la oscuridad de verdad: los umbrales salen de imágenes sintéticas.
- Si la franja horaria basta para repartir las fotos entre artistas cuando el horario se retrasa.
- Si los looks quedan bien sobre RAW con luz de club, y a qué intensidad.
- Drive con una cuenta de verdad, y 1500 o 2000 RAW: tiempo y espacio.

## Cómo repetirlo

`python -m unittest tests.test_nightlife_recorrido tests.test_nightlife_looks`.
