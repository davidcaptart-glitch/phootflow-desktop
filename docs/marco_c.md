# El marco nuevo (dirección C, «Tu trabajo a toda pantalla»)

Decisiones D-493 y D-494. Código en `shell_frame.py`, pruebas en `tests/test_shell_frame.py`. **Apagado de fábrica.**

## Encenderlo

- Para probar: variable de entorno `PHOOTFLOW_MARCO_C=1` antes de abrir el programa (`0` lo apaga aunque esté guardado).
- Guardado: QSettings `shell/marco_c` = true, o `shell_frame.set_on(shell, True)` con el programa abierto.
- Para volver: Ventana › «Volver a la imagen de siempre» (solo sale con el marco encendido).

Aún no hay casilla en Ajustes: apagado, el programa es exactamente el de siempre.

## Por dónde va

| Trozo | Qué | Estado |
|---|---|---|
| 1 | La P (módulos, Inicio, Library, Academy, Ajustes, entorno, espacio, menús, cuenta), el nombre con lo abierto y «Seguir en», Vista, modo, Exportar, Tab, Fijar, F6 | Hecho |
| 2 | Historial, Últimos trabajos, Atajos y Colaboración, apartando la foto; deshacer y rehacer | Por hacer |
| 3 | Dividida, Cuatro y ventanas sueltas con su dibujo (hoy funcionan con el de siempre) | Por hacer |
| 4 | Lápiz al lado contrario de la mano, táctil, modos y mascota | Por hacer |
| 5 | STUDIO entero: tareas abajo, panel, «queda solo el ajuste que tocas» | Por hacer |

## Lo que hay que saber

- **Franja o flotando.** Una vista con `marco_flota = True` ocupa toda la ventana y los grupos van encima. Las demás tienen
  botones propios arriba: se les deja una franja de 70 px para no taparlos. Hoy están todas en la franja; STUDIO será la primera en flotar.
- La barra de abajo (Historial, Últimos trabajos, Atajos, Colaboración, Inicio) sigue siendo la de hoy hasta el trozo 2.
- Con Tab, en una vista de franja, la P queda sobre la esquina de su barra; al flotar deja de pasar.
- La barra fijada solo reserva sitio con 1280 px o más: por debajo impediría encoger la ventana.
- **Botones** (D-497, `shell_buttons.WordButton`): la palabra y su valor, sin dibujos. Quien lo usa da palabra, valor (texto o función que
  lo lee), clave del módulo y `samples` (lo que puede llegar a enseñar: fija el ancho). La cara se cambia solo ahí.
- **Color** (D-496, `color_of`): el del módulo o espacio que se ve; en la barra, cada uno el suyo. Magenta: la P, Exportar, los enlaces y
  las pantallas que no son de ningún módulo. Lo elegido va lleno y con la esquina cortada; un valor se aclara hasta leerse sobre foto blanca.
- **Letra** (D-498, `theme.ui_font` y `ui_css`): solo en el marco por ahora. Cada módulo la toma al repartirse. No cambia la del programa ni
  la de ningún documento; si falta el archivo, la de siempre.
- Los grupos miden 54 (68 en táctil), no los 46 y 62 de `NORMAS_C.md`: caben dos líneas.
- La barra de módulos sale fijada al estrenarla y ya no lleva los logos: la palabra y una raya de su color.
- La × de «Abiertos ahora» quita de la lista, como la de las pestañas de hoy: no cierra ni borra. Events, Studio y Edits no la
  llevan porque hoy tampoco tienen pestaña propia.

## Medido (1920×1080, cinco grupos, este PC)

| Lienzo | Sin grupos | Opacos | Al 94 % con sombra | Con el efecto de sombra de Qt |
|---|---|---|---|---|
| OpenGL (cuadro simple) | 0,44 ms | 0,46 | 0,46 | 0,45 |
| Normal, repintado entero | 1,2 ms | 1,1 | 3,5 | 4,6 |

Sobre los visores de verdad, con una camiseta girando y seis grupos encima (mediana por cuadro; el límite para 60 imágenes por
segundo es 16,7 ms). Los grupos no se repintan ni una vez:

| Visor | Sin mandos | Con mandos |
|---|---|---|
| Fashion | 0,65–0,68 ms | 0,70–0,72 |
| Render | 2,58–2,68 | 2,56–2,60 |
| Sculpt | 2,26–2,39 | 2,27–2,88 |

Sin medir: escenas muy pesadas, otra tarjeta gráfica y un Mac.

## Visto de paso (ya pasa hoy, con el marco apagado)

- En táctil, «Inicio», «Últimos trabajos» y «Atajos» salen cortados: la barra de abajo mide 32 px y los botones crecen. Se arregla en
  el trozo 2, que rehace esa barra.

Comprobado en Windows a 1920×1080, 1366×768 y al 125 %. Sin probar al 150 % ni en Mac.
