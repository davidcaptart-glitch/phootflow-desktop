# CELEBRATION: repaso de cierre

Recorrido de punta a punta con la ventana real y un evento inventado: una comunión, 300 fotos sintéticas de dos cámaras (la
segunda 1 h 17 min atrasada y con los mismos nombres de archivo), cinco personas y cuatro menores con y sin permiso. Google
Drive, siempre simulado.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Se perdía el trabajo al mover una carpeta.** Solo quedaba quitarla y volver a enlazarla, y con ella se iban las elegidas, el desfase de hora y quién sale | Elegir fotos, cerrar, mover la carpeta de una cámara y volver a «Fotos» | «Decir dónde está…» cambia solo la carpeta. El álbum y la entrega la siguen. Si la enlazas como nueva, pregunta si es la misma |
| **Con una carpeta sin encontrar, sus fotos parecían sobrar**: poner al día la galería o la entrega las quitaba del enlace | Desconectar el disco de una cámara y pulsar «Volver a subirla…» | No se quita ni se cambia nada hasta que aparezca la carpeta, y se dice cuál falta |
| **Las fotos de menores sin firma salían con solo un aviso** | Un menor con «sí» pero sin quién firma, o pendiente, en un momento con fotos | Cuenta como un «no» (D-343): hay que decir en qué fotos sale y esas no van |
| **Permiso retirado después de compartir**: Entrega no decía que esas fotos ya estaban en el enlace, y el Panel tampoco | Enviar galería y entrega; luego poner «no» a alguien en «Privacidad» | Se dice al momento, y queda en Panel, Galería y Entrega con lo que hay que hacer |
| **Poner al día la entrega quitaba la copia para el móvil y el ZIP** | Preparar con las dos, editar una foto y pulsar «Ponerla al día» | Se conservan; solo se rehace la foto cambiada |
| **Volver a una versión anterior olvidaba lo ya enviado y entregado** | Enviar, y abrir una versión de antes | Se conserva: ya ha pasado |
| **Dos «DSC0000» iguales en pantalla**, uno de cada cámara, sin decir de cuál era cada uno | Enlazar dos cámaras que numeran igual | Debajo de la foto se lee la cámara; si son iguales, el fotógrafo o la carpeta |
| **Permiso retirado por segunda vez**: el álbum no avisaba si ya habías visto el primer aviso | «No» a alguien, dar el aviso por visto, «Sí» y otra vez «No» | Vuelve a avisar |
| **Foto editada después de enviarla**: la galería no decía nada, aunque el cliente ya la hubiera elegido | Confirmar un corazón y cambiar esa foto en Studio | La galería avisa y dice si tenía corazón |
| **Tras mover una carpeta, las respuestas del cliente seguían apuntando a la de antes** | Enviar la galería, mover la carpeta, decir dónde está y confirmar un corazón | Lo compartido y las respuestas también cambian de carpeta |
| **Una estrella o un corazón quitaban el revelado a una foto retocada en EDITS** | Retocar en EDITS una foto sin pasar por STUDIO y ponerle una estrella | La valoración ya no cuenta como revelado |
| El Panel no decía cuál es el paso siguiente, solo el próximo momento del día | Abrir el Panel | «Lo siguiente» es el paso; el horario va aparte |
| Textos con «(s)», «sin ficha en LIBRARY» y un filtro cortado | Mirar Panel, Fotos y Galería | Corregidos |

También se comprobó, y ya iba bien: cerrar y abrir a mitad, repetir la entrega sin cambios (no reescribe ni duplica) y que
las fotos originales no cambian en ningún paso.

## Tiempos con 300 fotos sintéticas

Pequeñas y sin RAW: con fotos de verdad tardará más. Abrir cualquier sección, 0,15 s o menos. Analizar en Events, 42 s. Álbum de
31 páginas, 8 s. Enviar 38 fotos a la galería (Drive simulado), 12 s. Entrega de 300 fotos con copia para el móvil y PDF, 90 s.

## Lo que falta

- **Deshacer «Crear el álbum»** quita el álbum de la celebración, pero su documento sigue guardado en FLOW.
- **Álbum abierto en FLOW con cambios sin guardar** al decir dónde está la carpeta: no se toca y se avisa.
- Fases 6 a 8 de `celebration_studio_arquitectura.md` (vídeo, impresos, portal): sin empezar, no son parte de este cierre.

## Lo que solo se sabrá con una celebración real

- Drive con una cuenta de verdad: cortes, límites, y si el cliente entiende cómo comentar para elegir.
- 1500 o 2000 fotos RAW: tiempo del análisis y de la entrega, y espacio en disco.
- Si las propuestas de «Selección» son buenas: con fotos sintéticas no se puede juzgar.
- El PDF del álbum en una imprenta.
- Si es llevadero contestar «¿sale?» con muchos menores sin firma.

## Cómo repetirlo

`python -m unittest tests.test_celebration_recorrido` (unos 50 s). Cortando el programa a la mitad:
`python tests/recorrido_espacios.py celebration 300`.
