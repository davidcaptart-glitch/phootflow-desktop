# COMIDA: repaso de cierre

Recorrido entero con la ventana real y 300 fotos sintéticas de un plato inventado: mejorar, limpiar, fondo, recortes, lo mismo
en las otras, guardar todas, la carta completa en FLOW, precio nuevo, PDF, carpeta movida y vuelta a abrir.

## Lo nuevo: la carta completa

En el Panel, tarjeta «La carta». Los platos se escriben uno a uno, salen de las fotos o se traen de una lista de Excel. Se monta en
FLOW en A4 o A5, con secciones, precios y fotos; se pone al día sin pisar lo que cambiaste allí a mano; y sale en PDF tras una
revisión previa. Dice qué platos no tienen precio o alérgenos y nunca los rellena.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **Cambiar de foto mientras guardaba perdía el apunte** de lo guardado; la siguiente vez salía otra copia, «… 2.jpg» | «Guardar todo» y pulsar otra foto | Guardar acaba siempre y se apunta foto a foto, también si cierras a mitad |
| **La ventana se paraba** al abrir una foto por primera vez y, con «Hacer lo mismo en las otras», hasta acabar todas | Muchas fotos | Se miran en segundo plano y se ve por cuál va |
| Había que guardar los platos **uno a uno** | Una carta de 30 platos | «Guardar todas las fotos», con «Parar». Las «por revisar», solo si lo dices |
| **«Oscuro y borroso» no usaba el recorte del plato**: volvía a buscar el sujeto por su cuenta, más lento y con otro borde | Ese fondo en cualquier foto | Usa el mismo recorte que el resto |
| Una foto cambiada después de guardarla seguía diciendo «lista» | Guardar, cambiar el nivel | «cambiada: guárdala otra vez» |
| **Fotos movidas de carpeta**: había que quitarlas y empezar | Mover la carpeta | «Decir dónde están…»: sigue lo mejorado, lo guardado y la carta |
| **Ctrl+Z después de guardar olvidaba lo guardado** | Guardar y deshacer un ajuste | Los archivos guardados y la carta montada no se olvidan |
| Se guardaban versiones, pero **no se podía volver a una** | Ctrl+S | «Volver a una versión…» |
| **Lo repasado en EDITS no se veía ni se guardaba**: la foto salía como antes de repasarla | «Repasar en EDITS», volver y guardar | Se trabaja sobre la foto como la dejaste en Studio o Edits, y la guardada pide guardarse otra vez |
| Con 300 platos, **cambiar uno tardaba un segundo** (17 con el disco ocupado) | Una carta muy larga | Una décima |
| Una foto dañada dejaba a todas sin miniatura | Un JPG roto en la carta | Solo falla esa, y se dice |

## Lo que falta

- Más tamaños en los recortes: otra tarjeta no cabe sin rehacer la pantalla, así que se ha quitado el botón «Añadir tamaño», que
  no hacía nada.
- La carta tiene un diseño sobrio, sin estilos para elegir. Letra y colores se cambian en FLOW. Elegir entre varios diseños pide
  lámina.
- La tarjeta «La carta» usa las piezas comunes; Diseño puede darle su lámina.

## Lo que solo se sabrá con un trabajo real

- Si acierta con fotos de platos de verdad: qué es miga y qué es comida, el tono del plato y el borde del recorte.
- Guardar una foto grande: 24 MP tardaba unos 25 s con el equipo a plena carga por otros programas. Falta medirlo en calma.
- La carta impresa: tamaño de letra, tono de las fotos y si el restaurante la entiende.

## Cómo repetirlo

`python -m unittest tests.test_food_recorrido tests.test_food_menu`
