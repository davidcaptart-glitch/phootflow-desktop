# TATTOO: repaso de cierre

Recorrido entero de la parte de siempre con la ventana y el VECTOR de verdad y dibujos inventados: proyecto, diseños, tamaño real,
retocar en VECTOR, estilos, versiones, duplicar, eliminar y recuperar, carpeta movida, archivo dañado, cerrar y volver. Del 3D solo se
ha comprobado que se entra, se coloca y se vuelve sin perder nada, con números y sobre un tubo. No se ha tocado el cuerpo.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Un dibujo se colocaba más grande de lo que es**: 20 mm dibujados en un papel de 60 salían a 60 mm | Nuevo diseño de 60 × 90, dibujar algo pequeño y probarlo en 3D | Sale a 20 mm. Si escribes el doble en «Tamaño real», sale al doble |
| **Un SVG de 40 mm entraba como de 10,6 mm** | Un SVG con las medidas en milímetros | Mide 40 mm |
| **El cliente de un proyecto pasaba al siguiente** | Dejar el cursor en «Cliente» y crear otro proyecto | Cada proyecto, lo suyo |
| Lo que se estaba escribiendo se perdía al abrir otro proyecto o al cerrar | Cambiar el nombre y abrir otro sin salir del campo | Se guarda en el suyo |
| **Al retocar un SVG, el diseño seguía igual**: lo nuevo quedaba en otro archivo | Añadir un SVG, abrirlo y dibujar | Se retoca una copia dentro del proyecto, y el diseño pasa a ser esa copia. El SVG no cambia |
| **Ctrl+Z, Ctrl+Y y Ctrl+S no hacían nada** al dibujar desde TATTOO | Abrir un diseño y pulsar Ctrl+Z | Son del dibujo |
| Al duplicar con el dibujo abierto, la copia no llevaba lo último | Dibujar y duplicar | Lo lleva |
| Al deshacer algo del proyecto, el dibujo salía como «ha cambiado» | Dibujar, volver y pulsar Ctrl+Z | No sale |
| Si se movía la carpeta había que buscar los archivos uno a uno, y valía cualquiera, hasta un texto | Mover la carpeta de referencias | Buscas uno y encuentra los demás. Lo que no es un diseño no entra |
| **Un proyecto dañado desaparecía de la lista sin decir nada** | Estropear el archivo | Sale con un aviso y se recupera de su última versión. El dañado se guarda al lado |
| Las versiones con nombre se borraban al llegar a 40 | Guardar una y seguir trabajando | Las que tienen nombre no se borran |
| Con dos versiones del mismo minuto y nombre siempre se volvía a la primera | Guardar dos seguidas | Se distinguen |
| Un proyecto traído de otra carpeta seguía usando los dibujos del original | Abrir una copia del proyecto | Trae los suyos |
| Al pasar a otro estilo se perdían los cambios sin avisar. Un color mal escrito desaparecía | Cambiar el trazo y elegir otro estilo | Pregunta si guardarlos. Dice qué color no vale |
| Al volver de otro módulo no se veía lo que había cambiado | Retocar una imagen en EDITS y volver | Se pone al día |
| Añadir 100 imágenes paraba la ventana 12 s | Añadir muchas a la vez | 0,4 s; las miniaturas van saliendo |

## Lo que tienes que decidir

- **Si el dibujo crece, el tatuaje ya colocado conserva su ancho.** Un dibujo de 40 mm que pasa a 60 sigue midiendo 40 en la piel, con
  todo más pequeño. Es lo aprobado (mismo sitio, giro y ancho), pero al empezar con el papel en blanco, como hace el atajo «Tatuaje
  2D + 3D», el primer trazo se estira hasta 80 mm. Propuesta: que lo dibujado conserve sus milímetros. No lo he cambiado.

## Lo que falta

- **Versiones del dibujo.** «Volver a una versión» recupera el proyecto, no el dibujo, y ahora lo dice. Verlas juntas y elegir necesita
  lámina.
- **Composición, hojas de flash y exportar con comprobaciones** siguen como «Próximamente». Necesitan lámina.
- El ancho del stencil, «En espejo», guardar en PNG y «Colocar» ya tenían sus pruebas y siguen pasando.

## Lo que solo se sabrá trabajando

- El stencil impreso: la regla de la hoja tiene que dar 50 mm con tu impresora.
- Los grosores de cada estilo, que son un punto de partida.
- El tacto de la tableta al dibujar desde TATTOO.

## Cómo repetirlo

`python -m unittest tests.test_tattoo_recorrido` (20 s). No usa ni la red, ni tus proyectos, ni ningún cuerpo.
