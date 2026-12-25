# DTF PRODUCTION: repaso de cierre

Recorrido con las ventanas reales: una prenda de FASHION, «Enviar a DTF…», un logo con fondo del cliente, preparar, tinta
blanca, plancha, corte, revisión y exportar; cerrar y reabrir. Todo con dibujos sintéticos.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Lo enviado desde FASHION se perdía** si ese trabajo estaba abierto en DTF: el siguiente cambio lo pisaba | Abrir el trabajo, volver a FASHION, cambiar el arte y enviarlo al mismo trabajo | Entra al volver a DTF, como un paso que se puede deshacer. Si había cambios sin guardar, se juntan |
| **Con corte, la colocación automática daba siempre error**: dejaba 3 mm entre copias y dos cortes a 2 mm se pisan | Marcar «Lleva corte», colocar y revisar | La colocación deja sitio para los dos cortes, y el aviso dice que se pulse ahí |
| **Planchas de largo fijo**: solo creaba una más; el resto del pedido quedaba fuera sin decirlo | 20 copias de 10 cm en un film de 33 × 25 cm | Crea las que hagan falta |
| Un diseño más grande que el film creaba planchas vacías | Un diseño de 42 cm en un film de 33 | Lo dice por su nombre y no crea nada |
| **Un diseño de más de 179 millones de píxeles no se podía usar**, con un aviso en inglés | Un PNG de 15000 × 14000 px | Se abre hasta 400 millones; por encima, dice la medida y el tope |
| Preguntaba «¿Exportar igualmente?» con un archivo perdido, y luego fallaba enseñando una ruta | Borrar un diseño ya colocado y exportar | Dice qué falta y dónde buscarlo, y lleva a la revisión |
| Un error de un diseño de otra plancha frenaba la que se exporta | Dos planchas, un diseño perdido solo en una | Solo cuentan los de las planchas elegidas |
| Textos con «copia(s)», «1 copias» | Mirar cualquier página | «1 copia», «3 copias» |

También se comprobó, y ya iba bien: los originales no cambian, reabrir da lo mismo (diseños, planchas, revisión y
exportaciones), un archivo cambiado avisa y pide revisar otra vez, y volver a enlazar uno perdido deja exportar.

## Tiempos

Diseño de 15000 × 14000 px en un film de 70 cm: preparar 5 s, tinta blanca 2 s, revisar 3 s, exportar 14 s; 3,5 GB de memoria en el
peor momento. Un film de 58 × 300 cm con diseños normales: de 28 a 56 s (medido antes, `tools/medir_exportar_dtf.py`).

## Lo que falta

- La miniatura de la tira de un diseño muy grande sale con un icono; en la página se ve bien.
- Las decisiones de la fase 8 de `dtf_production_auditoria.md`.

## Lo que solo se sabrá con un taller de verdad

- Si su programa (RIP) abre la plancha y la máscara de blanco, y si prefiere el blanco en claro o en oscuro.
- Quién hace el espejo, el ancho útil del film, los márgenes y la separación.
- Cuánto hay que encoger el blanco para que no asome, y si los puntos de los degradados se sostienen.
- Si la cuchilla sigue el archivo de corte (SVG, DXF o PDF) en su sitio respecto a lo impreso.
- El color: sale en RGB, sin perfil de ninguna máquina.
- La medida: imprimir una regla de 10 cm y medirla antes del primer pedido.

## Cómo repetirlo

`python -m unittest tests.test_dtf_recorrido` (unos 10 s).
