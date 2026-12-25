# PORTRAIT: repaso de cierre

Recorrido de punta a punta con la ventana real y una sesión inventada: un book de actriz, 300 fotos sintéticas, planificación,
selección, asistente, retoque, luz y fondo, galería, respuesta de la clienta, entrega y comp card. Google Drive, siempre simulado.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Al mover la carpeta de las fotos se perdía lo enviado y entregado**: había que quitarla y enlazarla otra vez | Enviar, cerrar, mover la carpeta y abrir | «Decir dónde está…» en Fotos. Siguen la selección, el retoque, la galería, lo que contestó el cliente, la entrega y las fotos de la comp card. Si la enlazas como nueva, pregunta si es la misma |
| **Con una carpeta sin encontrar, sus fotos parecían sobrar**: poner al día la galería las quitaba del enlace | Dos carpetas, una en un disco sin conectar | No se envía ni se entrega nada hasta que aparezca, y todas las secciones dicen cuál falta |
| **Repetir la entrega con una foto menos cambiaba los nombres** («Ana 03-2.jpg») y dejaba las antiguas en la carpeta | Preparar, rechazar una y preparar otra vez | Cada foto conserva su número, las nuevas siguen la cuenta y se ofrece mandar a la Papelera las que ya no van |
| **Foto editada o rechazada después de enviarla**: nadie lo decía | Enviar, cambiarla en Studio y volver a Entrega | Se dice cuáles, en la galería y en la entrega |
| **Con una sola foto elegida, el retoque y la luz iban a todas** | Elegir una en Retoque y aplicar | Va solo a esa, y la pregunta la nombra. Sin elegir ninguna, a todas |
| **El Panel olvidaba el retoque y la luz al volver a abrir** | Retocar, cerrar y abrir | Se cuentan siempre, en todas las carpetas |
| **Permiso retirado o caducado con el enlace abierto**: solo se decía una vez | Retirar un permiso y dejar el enlace | Queda en Panel y en Entrega hasta que se cierra |
| **Volver a una versión olvidaba lo entregado y podía devolver un permiso retirado** | Retirar un permiso y abrir una versión de antes | Lo que ya ha pasado y lo que el cliente permite hoy se conservan |
| Entrega se salía por la derecha en una pantalla de portátil | Ventana de 1290 px | Los botones saltan de línea |
| Textos con «(s)», «Shot list» y «sin ficha en LIBRARY»; el Panel no decía qué toca | Mirar las secciones | Corregidos; «Lo siguiente» en el Panel |

También se comprobó, y ya iba bien: cerrar y abrir a mitad, cortar el programa a la mitad de cada etapa, la sesión sensible (solo por
correo, sin IA sin permiso, entrega solo a una carpeta) y que las fotos originales no cambian en ningún paso.

## Tiempos con 300 fotos sintéticas

Pequeñas y sin RAW: con fotos de verdad tardará bastante más. Abrir cualquier sección, 0,3 s o menos. Analizar en Events, 22 s.
Asistente, 24 s. Enviar 38 fotos a la galería (Drive simulado), 5 s. Entrega de 38 fotos en dos medidas, 7 s.

## Lo que falta

- **Comp card abierta en Graphics con cambios sin guardar** al decir dónde está la carpeta: guárdala antes.
- Un fondo de estudio se cambia desde Portrait; en Edits aún no tiene sus propios mandos.
- Álbum de retrato: no es parte de este espacio (se hace en FLOW).

## Lo que solo se sabrá con una sesión real

- Si el retoque Natural, Editorial y Beauty gusta en caras de verdad, y si la lectura de la luz acierta. Con fotos sintéticas no se
  puede juzgar.
- Si las sugerencias del asistente ayudan o estorban.
- El tiempo con RAW de 26 MP: análisis, retoque con vista previa y entrega.
- Drive con una cuenta de verdad, y si el cliente entiende cómo comentar para elegir.
- La comp card y las copias en papel, en una imprenta.

## Cómo repetirlo

`python -m unittest tests.test_portrait_recorrido` (unos 20 s). Cortando el programa a la mitad:
`python tests/recorrido_espacios.py portrait 300`.
