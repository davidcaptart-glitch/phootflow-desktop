# ROTULACIÓN (SIGNAGE STUDIO): repaso de cierre

Recorrido con la ventana real, GRAPHICS incluido: proyecto, vehículo, una lámina por cara, editar y volver, propuestas, aprobar y
desbloquear, 3D, paños, revisión, pruebas, archivos del taller, duplicar, cerrar y abrir, mover la carpeta y romper archivos. Rótulo
inventado, sin fotos reales.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Quedaba «aprobado» un dibujo que nadie había aprobado** | Aprobar, desbloquear, cambiar la lámina y Ctrl+Z | La aprobación guarda la huella del dibujo. Si ya no es ese, se quita y se dice |
| **Volver a una versión no traía las láminas**: solo los datos, con el dibujo de ahora | Aprobar, cambiar el rótulo y «Volver a una versión…» | Las versiones con nombre llevan sus láminas. Lo de ahora queda en otra versión |
| **Una cara dañada rompía** Mover, Medir, Revisión, la prueba, editar y aprobar | Un `.json` de `laminas` cortado a mitad | Cada página lo dice y lleva a Diseño: «Recuperar la cara dañada» trae la última copia buena. El dañado se guarda aparte |
| Un proyecto dañado **desaparecía de la lista**, aunque tuviera versiones | Estropear su `.pfsignage` | Sale con ⚠ y, al abrirlo, vuelve a su última versión buena |
| **Abrir un proyecto copiado de otro sitio perdía el dibujo** sin decirlo | Copiar la carpeta a un USB y abrirlo desde ahí | Trae sus láminas. Si no están, lo dice |
| Con un logotipo movido, la prueba, la aprobación y el envío al cliente salían **sin él y sin aviso** | Mover la foto de carpeta | «Decir dónde están…» la busca, también en subcarpetas. Mientras falte no se aprueba ni se envía |
| **Decía «Exportado» sin haber guardado nada** | Guardar la prueba encima de un PDF abierto o protegido | Lo dice, y el archivo que hubiera no se toca |
| El PNG de una cara **no llevaba el aviso** de que no vale para fabricar | «Exportar PNG…» | Va escrito en la imagen |
| Desde GRAPHICS se podía exportar la lámina a tamaño real como si fuera de imprenta | Editar una cara y pulsar Exportar | Avisa de que no es apto para producción, y el nombre empieza por «PRUEBA» |
| Un proyecto duplicado nacía aprobado y con los archivos de taller del otro | Duplicar uno aprobado | Nace en «Diseño», sin aprobar y sin archivos |
| Ctrl+Z después de guardar para el taller **olvidaba lo guardado** | Guardar y deshacer | No se olvida, y tampoco las imágenes ni lo enviado al cliente |
| Diseño avisaba de fondos y franjas que Revisión da por normales: nueve líneas que tapaban el aviso bueno | Un rótulo con fondo y franjas | Avisa de textos, logotipos y piezas pequeñas; del fondo, media línea |
| «Falta la imagen» llevaba a Mover, donde no se puede buscar | Pulsar «Ver» en la revisión | «Buscarla» lleva a esa cara, en Diseño |

Ya iba bien: ir a GRAPHICS y volver (también saliendo por otro módulo), que lo aprobado no se pueda tocar, cambiar de vehículo, los paños,
que nada se pueda guardar para el taller mientras quede algo en rojo, y que sin medir solo salgan pruebas.

## Lo que falta

- Una versión sin nombre (las que se guardan solas) no lleva las láminas, para no llenar el disco. Al volver a ella se dice.
- El proyecto se puede pasar a mano a «En producción» sin nada aprobado. La revisión lo avisa, pero no lo impide.
- Las fotos del vehículo que se mueven salen con ⚠ en Proyecto; hay que quitarlas y añadirlas otra vez.

## Lo que necesita lámina (no está hecho)

- **«Sobre una foto real»**: poner el rótulo sobre una foto del vehículo del cliente. Hoy se ve como «Próximamente».
- **Qué cambió entre dos propuestas**, lado a lado, para ti; el cliente ya las ve juntas en «Enseñar».
- En Proyecto, las propuestas son una lista de nombres. Con una miniatura de cada una se elegiría mejor.

## Lo que solo se sabrá con un vehículo y un taller de verdad

- Si las medidas que se piden bastan para que la plantilla cuadre con la chapa.
- Cuánto se estira el vinilo en curvas, remaches y hundidos.
- El ancho del rollo, el solape, el material de más y el perfil de color: los da el taller.
- Si su programa abre los paños de varios metros y el DXF de corte.
- El envío al cliente por Drive, con una cuenta real.

## Cómo repetirlo

`python -m unittest tests.test_signage_recorrido` (alrededor de un minuto; abre la ventana entera).
