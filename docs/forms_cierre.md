# FORMS: repaso de cierre

Recorrido con la ventana real y el motor de verdad: pieza, croquis, barrido, conjunto, STEP y DXF, planos y lista de
corte, y los viajes a RENDER, SCULPT e IMPRESIÓN 3D con vuelta. Después, a romperlo: cada herramienta con valores
absurdos (vacío, 0, −5, letras, 1/0, 1e9), archivos a ceros, a medias o vacíos, disco lleno, archivo ocupado, carpeta
que ya no está, motor parado a mitad y cerrar mientras calcula.

## Lo que fallaba y ya está arreglado

| Qué pasaba | Cómo repetirlo | Ahora |
|---|---|---|
| **PhootFlow se cerraba de golpe, a veces y sin aviso** (0xC0000005) | Trabajar un rato: Python recogía la basura desde el hilo que estuviera calculando y destruía desde ahí ventanas ya cerradas | La basura se recoge siempre en el hilo principal (`qt_gc.py`), y los trabajos sueltan allí lo que guardan. También en RENDER, SCULPT, JOYERÍA e IMPRESIÓN 3D |
| **Con el disco lleno, abrir otra pieza o hacer una nueva perdía los cambios** | Disco lleno y Ctrl+N | Pregunta antes, lo sigue intentando solo cada 20 s, y al cerrar deja hacer sitio y probar otra vez |
| **Una pieza ocupada por otro programa se tomaba por dañada** y se sustituía por una versión antigua | Abrirla mientras otro programa la bloquea | No se toca y se dice |
| **Un cuerpo importado perdido no se recuperaba** ni con el STEP original delante | Borrar o cortar `cuerpos/` y abrir la pieza | Vuelve solo desde el original o desde el archivo guardado en una carpeta. Si no hay de dónde, se dice qué hacer |
| Las versiones guardadas a mano se tiraban al llegar a 40 | Guardar con Ctrl+S muchas veces | Las que tienen nombre no se tiran nunca |
| **La copia de seguridad en la nube no llevaba las piezas de FORMS** | Regla de copia puesta y guardar | Lleva la pieza y los cuerpos que usa |
| Una pieza traída de otro ordenador no encontraba sus originales | Abrirla en otro equipo | Los busca como los demás módulos |
| **RENDER perdía el material puesto allí al añadir otro cuerpo a la pieza**, y al borrar uno podía pasar al de al lado | Llevar una pieza de un cuerpo, ponerle material en RENDER, hacer otro cuerpo y actualizar | Cada cuerpo sigue siendo el suyo, se llame como se llame |
| Llevar a RENDER con el disco lleno llevaba lo de antes | Disco lleno y «Llevar a RENDER» | No se lleva, y se dice |
| La lista de corte en PDF podía quedar a medias encima de la buena | Disco lleno, o el PDF abierto en otro programa | Se escribe entera o no se toca |
| «Patrón lineal» escondía casillas a 1340 px | Ventana estrecha y patrón en dos direcciones | Las casillas bajan a su propia fila |
| «Otra copia» y «Mover» no decían nada útil con el ensamblaje vacío | Ensamblaje nuevo y pulsarlas | «Todavía no hay piezas: añade antes la primera» |
| Avisos en inglés o con carpetas de paso | Un SVG cortado, exportar encima de un archivo abierto | En palabras y con el nombre del archivo del usuario |

## Lo que se ha comprobado y estaba bien

- Parar el motor a mitad: se dice, el documento sigue intacto y el siguiente cambio lo arranca otra vez.
- STEP e IGES a ceros, vacíos o a medias; piezas y ensamblajes de fuera que no lo son: un aviso y nada cambia.
- Deshacer todo, rehacer todo, guardar y volver a abrir: el mismo volumen.
- STEP de salida: se vuelve a leer y el volumen coincide; entra en un conjunto y el conjunto sale en STEP.
- RENDER: ir otra vez con la pieza cambiada pone al día la misma, no añade otra.
- 37 de las 43 herramientas de la barra con valores absurdos (las otras 6 abren un diálogo o van a otro módulo): ninguna excepción y ningún mensaje en jerga.

## El cierre inesperado, medido

En una pasada de `test_forms_inplace_view`, 52 de las 308 recogidas de basura iban por un hilo de trabajo. Ahora, 0. Con
ventanas en la basura y otro hilo trabajando, el proceso caía 3 de cada 4 veces sin el arreglo y ninguna con él. Las dos
pruebas que caían se han repetido 12 veces cada una con otro hilo haciendo basura sin parar: ninguna caída.

## Transición, Partir y Las dos piezas (26 de diciembre)

Pantallas 6, 8 y 9 de Ordenes3D, con botón, acción en Ctrl+K y guía de Academy (`forms-transicion`, `forms-partir`).

- **Transición** (`forms_loft_card.py`): formas en orden, suave o recta, puntos blancos que se giran y «Enderezar solo».
- **Partir** (`forms_split_card.py`): el plano se arrastra o se escribe; pasadores, cola de milano o corte liso; avisa si
  pisa un agujero o un saliente y lo esquiva.
- **Las dos piezas**: con su nombre, si caben en tu impresora, a IMPRESIÓN 3D, y el trozo de prueba (el encaje y 5 mm más).

Lo que no es igual que la lámina: «A lo ancho» y «Sin encaje» se han añadido; los auxiliares van en una lista y no como
«Plano 1»; las piezas se enseñan de pie, como están dibujadas, y no tumbadas; la holgura de partida es 0,2 mm, la del
motor, y no 0,15; y las tarjetas llevan dibujos planos.

Sin comprobar: imprimirlo de verdad. Las medidas del encaje son un punto de partida, no una norma.

## El modo Croquis (D-514)

- **Entrar** (`forms_sketch_start.py`): «Croquis», o L, R, C, A, Y, pide dónde: una cara plana, un plano auxiliar, Suelo, Frente o Lado, o cualquiera de ellos
  «Separado» unos mm (crea su plano auxiliar en el mismo paso). Con una cara plana ya elegida entra en ella. Una cara curva avisa. Con la pieza vacía se ven los
  tres planos como un rincón.
- **Dentro**: vista de frente y sin perspectiva (`cam.view = "sketch"`), con lo de arriba arriba (`upright`). Girarla la pasa a 3D; «De frente» (o Ctrl+8) la
  devuelve. Abajo solo dibujar, retocar, cota, restricciones e imán. Igual al reabrir con doble clic.
- **Salir**: «Salir del croquis» guarda y «Cancelar» lo deja como estaba (uno nuevo se quita); los dos vuelven a la vista de antes. Uno nuevo y vacío no se queda.
  Si lo pidió Barrido, Transición, Revolución o Doblar, se vuelve a esa herramienta.
- Sin croquis abierto no hay herramientas de dibujo en Pieza, Chapa ni Soldada (las líneas 3D del esqueleto son otra cosa y siguen).

### El croquis como entidad propia (D-514)

- Copiar: clic derecho en el árbol, sus propiedades, o Ctrl+C y Ctrl+V. Se toca la cara o el plano, se arrastra, se gira con el asa (o se escriben centro y giro) y «Colocar».
  Suelta por defecto; «Enlazada» = el mismo dibujo en los dos sitios. En el árbol dice «enlazado» y se suelta con «Soltar el enlace». A otra pieza se pega en números, sin enlace.
- Cambiar de sitio: el mismo croquis a otra cara o plano, con lo que sale de él. Si esa cara se hace más tarde, pasa a ir detrás. No puede apoyarse en una cara que sale de él.
- Un croquis ya usado vale para otra operación: se elige en el árbol y se empuja (P).
- En el archivo: `place` {c, x, y, a} y `twin` en la operación `sketch` (`forms/sketch_place.py`). Los documentos de antes no llevan ninguno y dan lo mismo.

## El croquis abierto y tirar de él (D-507, D-508)

- **Abrirlo**: doble clic en la pieza, en su cara o en su croquis del árbol; al dibujar uno nuevo se queda abierto. Azul = con medida; amarillo a rayas =
  todavía se mueve. Intro termina, Esc cancela (Ctrl+Y recupera lo cancelado). Lo que se dibuja con él abierto va dentro. Motor: `forms/sketch_edit.py`;
  ventana: `forms_sketch_card.py` (`SketchMixin`, sus funciones son las que se llaman desde fuera).
- **Tirar**: de una línea, un punto, un círculo o un arco. Cede la cota que lo sujetaba (la que menos mueve lo demás); si es un parámetro, cambia el
  parámetro. Imán de 1 mm (Ctrl lo quita), Esc deja todo igual, un arrastre es un Ctrl+Z. Mientras se tira se ve la herramienta de su operación; la pieza se
  rehace al soltar. Si algo que se apoya en ello deja de caber, se dice y sale en el árbol.
- **Tirar de las curvas** (cuentas de la elipse y la curva libre en `forms/sketch_curves.py`; el solucionador solo mueve puntos y radios):
  - Arco: pasa por donde se lleva y se ve su radio. Lo demás se queda quieto si se puede: en una esquina redondeada ceden el radio y lo que miden sus dos lados.
  - Elipse: cambia el eje más cercano a donde se coge («Eje mayor · 50 mm»; se puede escribir). No tiene cota que la sujete, y tirando no gira.
  - Curva libre: pasa por el punto al que se lleva; se ven ese punto y su largo. Sus puntas unidas a algo no se mueven, y donde era suave o tangente lo sigue
    siendo. No tiene una medida que escribir.
  - El final de una ranura conserva su radio y la alarga: cede el largo.
  - Una curva libre sigue al punto en el que acaba, también al cambiar una medida (`sketch_curves.follow`, desde `solve`). Un arco de elipse no: si el contorno se
    fuera a abrir, se para y lo dice. Lo que lleva «Fija» no se tira.
- **Tirar con piezas grandes** (`python tools/medir_arrastres.py [pocos cien muchos contorno treinta]`; mediana por imagen, antes → después, en el PC de David
  con otras sesiones trabajando, así que valen como orden de magnitud): 20 agujeros en un croquis 104–148 → 11–18 ms; 100 agujeros 394–723 → 13–23 ms; 300 agujeros
  1 470 → 30–40 ms; contorno de 200 líneas 480–498 → 22–57 ms; pieza de 30 operaciones 40–53 → 4–16 ms. Al coger y cuando entra la pieza nueva hay una imagen más
  larga (100–300 ms con 100 agujeros o más). La pieza entera se rehace aparte, y ahí no se ha ganado nada: 0,8–1,2 s con 100 agujeros y 3–4 s con 300.
  Cómo: la cuenta solo con el trozo del croquis que tiene que ver con lo que se tira (`sketch_edit.near`; `solve` resuelve cada trozo suelto por separado); lo que no
  se mueve se pinta una vez y se guarda (`FormsViewer.still`); la matriz de la cámara se calcula una vez por postura (`gizmo.whole`). Una marca elegida se pinta encima.
- El asa común es `forms_grip.py` (cómo se pinta). **Tirar de una operación ya hecha**: con «Elegir», la operación elegida en el árbol o la de la cara tocada
  enseña su asa. Extrusión = altura; agujero = diámetro y sitio; redondeo y chaflán; revolución = giro; copias en línea y en círculo = cuántas; pestaña = largo
  y ángulo. Cambia la operación que hay, nunca añade otra. Mientras se tira se prueba en el motor con lo último pedido; si no cabe, busca el límite, se queda
  ahí y dice por qué. Cuentas en `forms/grips.py`; ventana y lienzo en `forms_grip_card.py`.
- En una pieza soldada, la línea elegida enseña el asa de su largo en la punta que se movería (`grips.of_line`): va con lo mismo que al escribir su cota. Si esa
  línea no tiene cota, tirar no se la pone.
- En un ensamblaje, la unión cara con cara elegida (pestaña «Unir») enseña el asa de su separación en la pieza que no está quieta (`grips.of_joint`,
  `forms_grip_card.JoinMixin`). Puede ser cero o negativa. Las de eje, ángulo y fija no tienen asa.
- **El árbol** (`forms/tree.py`, sin Qt): cada croquis, dentro de la primera operación que sale de él (suelto si un grupo tiene una y no el otro); el ojo de la
  fila activa y desactiva sin cambiar lo elegido. En un ensamblaje, las copias iguales van juntas y las uniones dentro; debajo solo se ve la elegida, las de la
  pieza elegida y las que no se cumplen. Reordenar arrastrando no está (por encargo).
- **Colores al tirar**: la pieza nueva en su color, lo que se mueve y su cota en verde, la de antes a rayas blancas. Del croquis se rehace la pieza entera en
  cada paso; si la última vez tardó más de `forms_view.WHOLE_MS`, solo se ve lo que añade o quita, también en el color de la pieza.
- **Medidas del panel** (`forms_panels.Measure`): se lee lo que mide y de qué sale («60 mm · = ancho»); al entrar a escribir, lo escrito. `text()` es siempre lo
  escrito.
- Sin asa: lo pasante (no tiene altura), el diámetro de un agujero con rosca (lo dice la rosca), girar alrededor de un auxiliar y las copias en círculo de la
  pieza entera.

## De los contornos de VECTOR a FORMS (29 de diciembre)

- «Llevar a FORMS» del panel Contornos (`vector_technical_contours_ui.to_forms`, acción `vector.tech.to_forms`): guarda el
  dibujo y abre la capa técnica entera en una pieza nueva, con `SR.from_file` de siempre: líneas, arcos y círculos exactos
  en mm, enlazados a su dibujo, con Empujar ya elegido. Apagado mientras haya avisos o nada cerrado, con el motivo debajo.
- Pasa por `Shell.open_in("forms", …, init={"layer", "name"})` → `FormsView.open_drawing`. Banda de vuelta de `trip_band`
  con un solo botón, «Volver a VECTOR».
- Si la pieza abierta ya tiene esa capa, no se crea otra: se pone al día (Ctrl+Z lo deshace), y pregunta antes si el croquis
  se había cambiado en FORMS. Si la pieza abierta es otra, se crea una nueva: no se buscan piezas guardadas con ese dibujo.

## Lo que falta

- **Necesitan lámina**: hélice, inclinar caras y escalar.
- «Equidistancia», «Transportador», «Restricción» y «Componente» estaban en la columna y no hacían nada: quitados (29/12). Las restricciones se ponen dentro del croquis,
  el ángulo entre dos caras planas (o lo que las separa, si son paralelas) lo dice ahora «Medir», y los componentes son las piezas de un ensamblaje. La equidistancia de un croquis no existe: por decidir.
- Una pieza o un ensamblaje enteros van a IMPRESIÓN 3D desde «Archivo» o con Ctrl+K («Llevar a IMPRESIÓN 3D»), enlazados y en un trabajo nuevo.
- Los módulos que no pasan por `qt_gc` quedan protegidos en cuanto se abre FORMS, RENDER, SCULPT, JOYERÍA o IMPRESIÓN 3D.
  Para que lo estén desde el arranque falta una línea en `shell_wiring.install`: `qt_gc.install()`.

## Engranajes (29/12/2026)

- «Engranajes», en Volumen: rectos, cremallera, sinfín y cónicos. Una pareja, una rueda sola o una más que engrana con otra que ya está (se elige o se toca).
  `forms_gear_card.py` (tarjeta y lienzo), `forms/gear_pair.py` (cuentas, sin Qt) sobre `forms/gears.py`.
- La distancia entre ejes se ve en la pieza y en la tarjeta. En los rectos se puede escribir: cambia el módulo y se quedan los dientes.
- Las cuentas se comprueban al momento, sin el motor: lo que no sale se dice antes de calcular. Los cónicos se hacen cara a cara, sin recortar: la pareja de fábrica la hace el motor en unos 3 s (antes, 11) y en la ventana está en unos 5.
- Hechos: doble clic los cambia; asas de ancho, dientes y de qué lado va la segunda. Al borrar la primera, la segunda dice que no encuentra su pareja.
- La holgura sale con la de partida de FORMS (0,2 mm) y así se dice.
- **Cada rueda, su pieza (D-513).** «Hacer la pareja» abre un ensamblaje con las dos, cada una con su nombre, y la unión «Engrane». Si en la pieza ya había algo, entra también y se
  queda quieta. Una rueda sola sigue siendo parte de la pieza. En el ensamblaje: «Engranajes» (pareja, sola o para una que ya está) y «Engrane» (dos ruedas sueltas).
- La unión: `{"type": "gear", "a": {"copy", "gear"}, "b": {"copy", "gear"}, "side"}` en `joints`. Ejes, dientes y módulo se leen de la operación de cada pieza; no se guarda ni la
  reducción ni la fase. `forms/gearing.py` (sin Qt ni OCCT): `mesh` = lo que tienen que cumplir, `turn(doc, carpeta, copia, cuánto)` = dónde queda cada pieza al girar una (grados
  acumulados; una cremallera, mm). Es lo que usará CINEMATICS. `forms/gear_asm.py`: hacer, añadir, cambiar y separar. `forms_gear_asm.py`: la ventana.
- «Girar» tira de una rueda y las demás van a la vez; lo unido con «Fija» gira con la suya. «Cambiar» rehace los dientes en las piezas originales y recoloca el tren entero.
- Las parejas de antes, dentro de una sola pieza, siguen igual y se cambian igual. «Pasar a un ensamblaje» las separa, solo si se pide.
- No entran: engranaje interior, planetarios, ejes que no estén a 90° en cónicos y sinfín, y ruedas apoyadas en una cara inclinada de su pieza (tienen que ir en suelo, frente o lado).
  Al deshacer un cambio de dientes vuelve el ensamblaje, pero las piezas originales conservan el cambio y salen como «ha cambiado».
- Los botones con dibujo de Barrido, Transición y Partir salían aplastados en el marco nuevo: arreglado.

## Ajuste para imprimir (29/12/2026)

- «Ajuste para imprimir», en Combinar: se tocan las dos piezas (dibujadas a medida, tocándose), y a una se le quita la holgura en las paredes por las que
  entra; donde apoya, sigue tocando. Entrada opcional y hacia dónde entra. `forms_fit_card.py` sobre `forms/occt_fit.py`.
- **Ninguna holgura se da por buena**: la de fábrica (0,2 mm) sale como «punto de partida: pruébalo en tu impresora». No hay «apretado», «deslizante» ni «holgado»: no hay fuente.
- Plaquita de prueba (`forms/fit_plate.py`): agujeros de holgura creciente con su número hundido y un pasador, a un trabajo nuevo de IMPRESIÓN 3D. «La que entra
  bien» se guarda en la ficha de la impresora (`fit_gap_mm`) y se usa desde entonces. Partir y las roscas siguen con la suya.
- La fila de herramientas del marco nuevo ya no se queda flotando al irse a otro módulo con una en la mano.

## Seis guías de Academy (29/12/2026)

- Medidas con nombre, pomo torneado, nombre en una pieza redonda, chapa a DXF, pieza a medida de otra y maceta hueca. La maceta va aparte: transición + vaciado sale
  bien. Cada ejemplo se hace entero en la ventana en `tests/test_forms_guides.py`; si cambias un botón o una medida, cambia también su guía.
- Salió un fallo y está arreglado: el sitio de un agujero («Centro X» = `largo / 2`) guardaba solo el número y no seguía al parámetro. Ahora la cuenta va en la
  restricción «fija» del punto (`at` = {"0": [cuenta, lo que daba]}, `forms/solve.py`); si mueves el punto a mano, se queda donde lo dejas.
- «Encajar», sin pieza todavía, enseña también los planos auxiliares.

## Doblar una chapa (29/12/2026)

- «Doblar», en Chapa: se dibuja una línea encima de la chapa y se toca (o varias: una caja sale de una vez). Ángulo, radio interior, hacia arriba o
  hacia abajo, y si la línea queda en medio del pliegue o es donde empieza. «Que gire el otro lado» cambia la parte que se queda quieta. Elegida en el
  árbol, el ángulo se cambia tirando de su asa.
- La franja que se dobla se cuenta igual que en «Desplegar» (giro × (radio + K × espesor), K 0,44 si no se ha puesto otro): abierta, la chapa vuelve a
  medir lo que se dibujó. Es un punto de partida, como ya dice «Desplegar».
- «Desde un perfil»: el canto dibujado con líneas seguidas, sin cerrar. La línea es una cara de la chapa; en cada esquina, un pliegue.
- Las dos se abren con «Desplegar», a VECTOR o a DXF, como una pestaña.
- No se puede: doblar si en la franja cae un agujero o un borde inclinado (se dice, con los mm de la franja), 180° o más, ni un perfil con curvas.
- `forms/occt_bend.py` (operaciones `bend` y `fold`), `forms/sheet.py` (`chain`, `fold_loop`), `forms_bend_card.py`. Pruebas: `tests/test_forms_bend.py` y
  `tests/test_forms_bend_view.py`.

## Rosca por fuera y su tapa (29/12/2026)

- «Rosca por fuera», en Combinar: se toca la pared de un cilindro (el cuerpo de un tornillo, el cuello de un bote) y se pone la rosca de su diámetro, que se puede
  cambiar. Métrica, gas, pulgadas y trapezoidal: las mismas tablas, con su fuente, que las de los agujeros (`forms/threads.py`); ninguna medida nueva.
- «Con su tapa» hace la otra pieza, ya enroscada y en su sitio: pared, techo y estrías. Si cambia la rosca, la tapa va detrás.
- La holgura es una, por cada lado y entre las dos: la que se haya probado en la impresora con la plaquita o, si no, 0,2 mm, que se dice que es un punto de partida.
- «Para el taller» deja el cilindro a su diámetro y la rosca apuntada, sin hélice.
- Se comprueba que quede pared detrás de la rosca (0,8 mm), que salgan al menos dos vueltas y que haya una punta libre.
- Con la hélice de verdad, bote y tapa no comparten nada enroscados, y girados media vuelta sí: está en las pruebas.
- De paso: con algunos largos (14 mm de paso 3, por ejemplo) una rosca modelada no salía, tampoco en los agujeros. Arreglado (`occt_ops._ridge`, `helix`).
- En un ensamblaje, «Choques» compara las piezas sin hélice. Un tornillo y su tuerca, hechos como piezas distintas, ya no salen como si chocaran: si las dos roscas son la
  misma y van por el mismo eje, el aro que comparten no cuenta y salen en «Enroscadas». Si no son la misma (M8 y M6), sigue siendo un choque y se dice. No mira en
  qué vuelta está cada una. Sin probar en una impresora.
- `forms/bolt.py` (cuentas), `forms/occt_thread.py` (operaciones `thread` y `cap`), `forms_thread_card.py`. Pruebas: `tests/test_forms_bolt.py` y
  `tests/test_forms_thread_view.py`.

## Tamaños de una pieza (29/12/2026)

- Una pieza y varias tallas en una tabla: una fila por tamaño y una columna por medida con nombre, con un número o una cuenta. Se abre en «Parámetros», con «Hacerla en
  varios tamaños…» (hace falta haber puesto nombre a alguna medida), o con Ctrl+K «Tamaños de la pieza…».
- «Qué lleva…»: las operaciones que un tamaño no lleva (un agujero, una pestaña). Las que nadie ha hecho variar son de todos.
- «Comprobar todos» hace cada tamaño y dice cuánto mide o qué falla; «Guardar todos…», un archivo por tamaño en la carpeta que se elija, sin pisar ninguno.
- La pieza sigue siendo una: sus medidas son las del tamaño que se está usando, y cambiar una fuera de la tabla también cambia ese tamaño. En el árbol, una lista
  pasa de uno a otro; se deshace como todo. Una pieza sin tabla se guarda igual que antes.
- No se puede aún: poner dos tamaños de la misma pieza en un ensamblaje, ni traer la tabla de una hoja de cálculo.
- `forms/sizes.py` (`part["sizes"]`), `forms_sizes_ui.py`. Pruebas: `tests/test_forms_sizes.py` y `tests/test_forms_sizes_view.py`.

## Medidas con límites (29/12/2026, tanda 3 de las 600 fichas)

Cada medida con nombre puede llevar «Desde» y «Hasta» (botón **Límites**, en PARÁMETROS). Con los dos sale un deslizador: la pieza se rehace mientras se tira
y al soltar queda un solo paso para deshacer. Una medida fuera de sus límites no se acepta y se dice cuáles son. Los límites los pone quien dibuja: FORMS no
calcula solo hasta dónde aguanta la pieza. Una medida que sale de una cuenta tiene límites, pero no deslizador.
Código: `forms/doc.py` (`set_limits`), `forms_limits_ui.py`. Pruebas: `tests/test_forms_limits.py`.

## Uniones con topes y posiciones (29/12/2026, tanda 3)

En un ensamblaje, las uniones con medida («Ángulo» y «Cara con cara») pueden llevar topes: una tapa que se abre hasta 110°, un cajón que no se sale. Se ponen
con **Topes**, debajo de la unión. Con los dos puestos sale un deslizador, y al mover la pieza a mano la medida la sigue y se para en el tope. Sin topes, todo
va como antes: manda la medida. En **POSICIONES** se guarda con nombre cómo está todo («Cerrado», «Abierto») y se vuelve con un clic; cada vuelta se deshace.

Lo que no hace: no frena por choque (eso lo dice «Choques»), «Eje con eje» no tiene topes por sí sola (hace falta un «Ángulo» entre las dos piezas), y una
posición no guarda las piezas que se añadan después: se quedan donde estén.
Código: `forms/assembly.py` (`set_limits`, `_follow`, `save_pose`, `use_pose`; `min`/`max` en la unión y `poses` en el documento), `forms_stops_ui.py`.
Pruebas: `tests/test_forms_stops.py` y `tests/test_forms_stops_view.py`.

## Reparto en planchas (29/12/2026, tanda 3)

En **Piezas para láser › Guardar DXF**, la tercera tarjeta, **Repartidas en planchas**: se escribe la medida de la plancha, lo que queda entre piezas y al
borde, y sale un DXF por plancha con todas las copias colocadas. Se ve cada plancha antes de guardar, cuánto se aprovecha y hasta dónde se llena la última. Con
**Con veta**, el largo de cada pieza va siempre a lo largo de la plancha. Si una pieza no cabe, se dice cuál y no se guarda nada.

Es una propuesta por cajas: reparte por lo que cada pieza ocupa de largo y ancho, con giros de 90°. No mete una pieza en el hueco de otra ni encaja formas
raras. La separación (5 mm) y el borde (10 mm) son un punto de partida: los dice el taller. A VECTOR siguen yendo sin repartir.
Código: `forms/nest.py`, `forms_nest_ui.py`. Pruebas: `tests/test_forms_nest.py` y `tests/test_forms_nest_view.py`.

## Insertos, tornillería y rodamientos (29/12/2026, tanda 3)

En la tarjeta del agujero: **Inserto** (M2 a M6, con el agujero, el largo y la pared mínima que da ruthex) y, en **Cabeza**, **Hueco de tuerca** (M3 a M10) y
**Alojamiento de rodamiento** (623, 624, 625, 608, 688, 6000, 6001, 6200, 6201 y 6202). En un ensamblaje, **Añadir pieza › Tornillería…**: tornillo de cabeza
cilíndrica (M3 a M10, con el largo que escribas), tuerca y rodamiento, ya hechos. Quedan entre tus piezas, con su nombre, y la misma medida no se repite.

De dónde salen las medidas: tornillos ISO 4762, tuercas ISO 4032 y rodamientos, cada una de dos fuentes publicadas que coinciden; los insertos, de las tablas del
fabricante publicadas en su distribuidor (el diámetro del agujero es el de su juego de brocas). Las direcciones, en `SOURCES` de `forms/hardware.py`. Las normas
de pago no se han leído. Quedan fuera el rodamiento 626 (solo una fuente) y los insertos M2,5 y M8 (sin tabla completa).

Es nuestro, no de una norma: los 0,2 mm de holgura de la tuerca y del rodamiento (punto de partida para imprimir) y el agujero de detrás del rodamiento (a media
altura entre el eje y el canto). Las piezas van simplificadas: sin hélice, sin redondeos y sin bolas. No se colocan solas en su agujero: se unen con «Eje con eje»
y «Cara con cara».
Pruebas: `tests/test_forms_hardware.py` (volúmenes medidos en el sólido) y `tests/test_forms_hardware_view.py`.

## Vista en sección y piezas transparentes (29/12/2026, D-523)

**Sección**, en pieza, chapa, soldada y ensamblaje: un plano por Suelo, Frente o Lado, por la cara elegida o a la medida que se escriba, con su flecha para moverlo y dos aros
para girarlo en la vista. Lo cortado se ve macizo, de su color, y rayado en «Técnico». En un ensamblaje se marca qué se queda entero. **Transparencia**, en el
ensamblaje: por pieza, varias a la vez, con regulador y «Opaca».

Es solo una forma de ver (`forms/section.py`, sin Qt): va en `doc["section"]` y `doc["see"]`, fuera de las piezas, así que no cambia su firma, su peso ni lo que se exporta.
Cada cambio es un paso de deshacer que no calcula nada (`Session.look`, `Assembly.look`). El lienzo y los paneles, `forms_section_ui.py`.

El corte lo pinta el mismo código que el de RENDER (`render3d.pbr`, `exploded`). Para FORMS se le ha añadido, y RENDER no lo usa: `sc["full"]` (maciza aunque a su malla le falte
algo), `sc["hatch"]` (el rayado), `sc["rim"]` (el contorno del corte), `sc["see"]` (transparencia por objeto, ordenada también cuando una pieza está dentro de otra) y la
profundidad propia de la cara del corte (`_cap_depth`), para que no asomen por ella las aristas de detrás.

Al tocar: lo quitado no existe; en la cara del corte se elige la pieza y se mide, pero no se dibuja ni se une. A través de una transparente se elige lo de detrás; si ya
está elegida, se toca ella. La sección es un solo plano: ni en ángulo ni en cuarto.
Pruebas: `tests/test_forms_section.py` y `tests/test_forms_section_view.py`.

## Cómo repetirlo

```
python -m unittest tests.test_forms_recorrido    # roturas (con QT_QPA_PLATFORM=windows)
python -m unittest tests.test_forms_viajes       # dentro del Shell: RENDER, SCULPT, IMPRESIÓN 3D, STEP
python -m unittest tests.test_qt_gc              # el cierre inesperado
```

## Cierre de golpe al abrir una ventana 3D (29/12/2026)

- No era la tarjeta gráfica ni su controlador: es PySide6 (6.12.0). `lay.itemAt(i)` crea en Python una ficha del elemento y la guarda mientras viva el `lay`; Qt borra ese
  elemento al quitar, mover o borrar el botón, sin avisar. Si algo nuevo de Qt cae en esa misma memoria, PySide encuentra la ficha vieja y accede a nada (`retrieveMetaObject`, 0xC0000005).
- Se veía al preparar los sombreados porque ahí se crean varios objetos seguidos de ese tamaño, pero puede pasar en cualquier sitio, también en el programa abierto.
- Regla: `qt_gc.widgets(lay)` en vez de `lay.itemAt(i).widget()`; para los `lay` de dentro, `lay.children()`. Hecho en FORMS y en `fold_panel`. Se repite siempre con `tests.test_qt_gc.Fichas` usando `itemAt`.
- Falta en el resto de módulos y en el marco: buscar `itemAt(` (los de listas y árboles no cuentan).
