# BRAND: repaso de cierre

Recorrido entero con la ventana real y una marca inventada: marca nueva, submarca, logotipos, color, letras, manual en FLOW,
aplicaciones en GRAPHICS, maquetas, coherencia, portal con un Drive simulado, cerrar y abrir, cambiar la marca y ponerlo todo al
día.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **El enlace de Drive se podía perder**: seguía abierto y PhootFlow ya no lo conocía, así que no se podía cerrar | Cambiar algo de la marca mientras sube el paquete | Se apunta siempre, también si cambias de marca o cierras el programa mientras acaba |
| **Ctrl+Z o volver a una versión borraban los enlaces**, los manuales y las aplicaciones de la lista | Compartir y pulsar Ctrl+Z | Deshacen los cambios de la marca, no lo que ya has hecho con ella |
| **Dos enlaces el mismo día usaban la misma carpeta**: al cerrar uno se cerraban los dos | Compartir dos veces | Cada enlace, su carpeta |
| **La copia .pfbrand llevaba los enlaces** y los motivos de privacidad de lo que no se pudo compartir; duplicar una marca, también los enlaces | Exportar una copia o duplicar | No los llevan |
| **Al actualizar una pieza abierta en GRAPHICS** o el manual abierto en FLOW, el programa abierto podía pisar lo nuevo o guardarlo aparte | Dejar el cartel abierto y actualizar | Primero se guarda lo que había allí y luego se ve lo nuevo |
| Preparar un paquete lo dejaba «desfasado» al instante, y al manual también | Preparar paquete | Solo avisa si la marca cambia de verdad |
| Actualizar el manual con algo sin guardar perdía el apunte | Escribir y actualizar enseguida | Queda apuntado |
| Una pieza aprobada pedía otra copia cada vez, para siempre | Aprobar, cambiar la marca y actualizar | Dice que hay una copia más nueva y no pide nada |
| Las piezas se actualizaban de una en una | Diez piezas y un color nuevo | «Actualizar todas…» |
| Si se movía un logotipo había que quitarlo y volver a añadirlo | Mover la carpeta | «Decir dónde está…», y encuentra los demás |
| La submarca abierta no veía los cambios de la principal | Cambiar la principal y volver | Se pone al día al volver |
| Si la subida se cortaba, quedaba una carpeta a medias en Drive | Un fallo a mitad de la subida | Va a la papelera de Drive, si hay conexión; nadie más llega a verla |
| Se podía compartir con una fecha ya pasada | Caduca el 2020-01-01 | Lo dice |
| Con cientos de diseños, el Panel se paraba hasta 6 s la primera vez | 300 diseños | 0,2 s; «Dónde se usa» llega después |
| Textos como «1 avisos», «3 elemento(s)» y el mismo aviso repetido | Coherencia, manual, Panel | En español corriente |

## Tiempos con 60 aplicaciones y 300 diseños

Escribir en la marca: 0,1 s. Actualizar las 60 aplicaciones: 2 s. Volver a abrir: 2 s.

## Lo que falta

Pide lámina o decisión:

- Que los enlaces del Portal salgan también en «Enlaces compartidos» y se cierren solos al caducar, como los de los demás
  módulos. Hoy la fecha es solo un recordatorio.
- Las propuestas con IA, en pausa.

## Lo que solo se sabrá con un trabajo real

- Un Drive de verdad: en las pruebas es simulado.
- El CMYK con el perfil de una imprenta concreta y la papelería impresa.
- Un logotipo complejo de un cliente, con efectos o muchas capas.
- Las maquetas en esta revisión no se han pintado: la prueba comprueba la lista, no la imagen.

## Cómo repetirlo

`python -m unittest tests.test_brand_recorrido`
