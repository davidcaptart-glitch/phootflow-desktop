# El marco nuevo (dirección C, «Tu trabajo a toda pantalla»)

Decisiones D-493 y D-494. Código en `shell_frame.py`, pruebas en `tests/test_shell_frame.py` y `tests/test_shell_frame_low.py`. **Apagado de fábrica.**

## Encenderlo

- **Ajustes › General › «Imagen nueva»** (apagada de fábrica): se cambia al momento, sin cerrar nada. También la quita el menú Ventana.
- Para probar: variable de entorno `PHOOTFLOW_MARCO_C=1` antes de abrir el programa (`0` lo apaga aunque esté guardado).
- El panel de cada módulo recuerda si está fijado (`Deck.pinned`); la primera vez, lo que diga su `PIN`.
- Guardado: QSettings `shell/marco_c` = true, o `shell_frame.set_on(shell, True)` con el programa abierto.
- **«Volver a <módulo>»** (`shell_frame_back`): con un viaje de ida y vuelta pendiente, junto al nombre de lo abierto, en módulos, espacios y Library; guarda y vuelve. Si el módulo ya
  pide decidir algo en su banda (Studio y Edits desde Events, Forms desde Joyería), manda ella; lo que decían las de Studio y Vector va en una nota con aspa.
- Para volver: Ventana › «Volver a la imagen de siempre» (solo sale con el marco encendido).

Aún no hay casilla en Ajustes: apagado, el programa es exactamente el de siempre.

## Por dónde va

| Trozo | Qué | Estado |
|---|---|---|
| 1 | La P (módulos, Inicio, Library, Academy, Ajustes, entorno, espacio, menús, cuenta), el nombre con lo abierto y «Seguir en», Vista, modo, Exportar, Tab, Fijar, F6 | Hecho |
| 2 | Historial, Atajos y Colaboración, apartando la foto; deshacer y rehacer; los últimos trabajos, dentro del nombre (D-500) | Hecho |
| 3 | Dividida, Cuatro y ventanas sueltas con su dibujo (`shell_frame_views`) | Hecho; las tareas solo en el panel enfocado, con cada módulo (trozo 5) |
| 4 | Lápiz al lado contrario de la mano, táctil, modos y mascota | Hecho en el marco; las tareas y el panel de cada módulo, con el trozo 5 |
| 5 | STUDIO entero: tareas abajo, panel, «queda solo el ajuste que tocas» (`shell_frame_tasks`, `studio_frame`) | Hecho |

## Lo que hay que saber

- **Franja o flotando.** Una vista con `marco_flota = True` ocupa toda la ventana y los grupos van encima. Las demás tienen
  botones propios arriba: se les deja una franja de 62 px arriba y otra abajo para no taparlos. STUDIO ya flota; las demás, aún en la franja.
- **Lo de abajo** pulsa la barra de siempre (`history_ui.HistoryBar`, escondida pero viva) y copia su estado: abierto, número de novedades,
  apagado. «Inicio» está en la barra de módulos. Deshacer y rehacer son `<módulo>.edit.undo`/`redo`; Events no los tiene y no salen.
- **El trabajo se aparta.** El Historial lo levanta (`strip_h`: más baja si el módulo no cabría; nunca agranda la ventana) y Colaboración lo
  estrecha (`Host.fit_floating`). Si el módulo no cabe al lado (1366), Colaboración va encima de su panel derecho, como hoy.
- Por debajo de 1500 px, los botones de abajo se quedan en su dibujo. La mascota (`Assistant.perch`) mide 88 px a la vista (72 por debajo de 1500; Ajustes › Asistente › Tamaño: ×0,75 y ×1,3), también sobre un lienzo, y se sienta encima del grupo de la derecha: una barra la sube, un panel la corre de lado y solo si no cabe se encoge, nunca por debajo de 44. Si el puntero, el lápiz o un arrastre entran en su zona mientras se trabaja, se desvanece y los clics pasan al dibujo; vuelve al salir o al parar. Con el marco apagado, como siempre.
- Con Tab, en una vista de franja, la P queda sobre la esquina de su barra; al flotar deja de pasar.
- La barra fijada solo reserva sitio con 1280 px o más: por debajo impediría encoger la ventana.
- **Botones** (D-497): dos estilos en `shell_buttons`. **Marco** (`FrameButton`): pequeño, una línea y con su dibujo; el valor («Una»,
  «Ratón») va en la ayuda, en el menú y para el lector de pantalla. **Tarea** (`WordButton`): la palabra y su valor; aún no se usa, es para
  las tareas de los módulos (trozo 5): palabra, valor (texto o función que lo lee), clave del módulo y `samples` (fija el ancho).
- **Forma del marco**: redonda, con la esquina de abajo a la derecha cortada (`frame_path`: 13 en los grupos, 10 en Exportar).
- **Color** (D-496, `color_of`): lo elegido, en el del módulo o espacio que se ve; en la barra, cada uno el suyo. Magenta: solo la P, Exportar
  y el número de Colaboración; Inicio, Library, Ajustes y «Fijado», en claro.
- **Paneles y ventanas sueltas** (`shell_frame_views`): viste las cabeceras de `shell_panes` y `shell_detach` con un grupo del marco; las funciones
  son las mismas y las de siempre quedan escondidas detrás. Lo enfocado lleva un borde de 3 en el color de su módulo (Library, en claro) y dice
  «enfocado». El borde se pinta en `paintEvent`, no con la hoja de estilo: así un clic no vuelve a vestir el módulo entero. F6 pasa por los paneles.
- **Lápiz**: los dos grupos de abajo van juntos al lado contrario de la mano (`HAND_KEY`, «right» de fábrica; se elige en el panel del modo, solo
  con el lápiz). La barra de módulos y Colaboración no cambian de lado.
- **Mascota**: 104 (80 por debajo de 1500; 58 si además hay tira o Colaboración), encima del grupo. Sobre un lienzo sigue encogiéndose junto al grupo.
  Lo que hay que aprobar (`approval_card.ask`) sale abajo a la derecha; en IA, sin mascota.
- **Letra** (D-498, `theme.ui_font` y `ui_css`): Red Hat Text, solo en el marco por ahora. No cambia la del programa ni la de ningún
  documento; si falta el archivo, la de siempre. Oxanium, para tareas y títulos.
- Dentro de la tira del Historial y de los paneles de Colaboración y Atajos, el contenido es el de hoy; la forma, el título y la letra son los del
  marco (`shell_buttons.skin`, que se quita al apagarlo).
- Los dibujos del marco son propios (`assets/interfaz/signos/`, `shell_buttons.sign`). La barra de módulos sigue con los de `icons` en Inicio,
  Library, Academy y Ajustes: sus signos no están dibujados.
- El nombre (`shell_name.NamePanel`): buscar, filtrar por módulo y fecha, lo abierto, «Seguir en», «Abrir…» y «Nuevo» (solo donde el módulo tiene
  uno). `shell.works.show` (Ctrl+K) lo abre. Sin tecla propia.
- El entorno (`EnvButton`, D-501) va el primero de la barra de módulos y abre su lista (`open_pop("env")`): los cuatro entornos con sus
  módulos, Video y Music en gris, y el espacio de trabajo. Con un espacio elegido la barra enseña los módulos de su ficha (`requires` +
  `optional_envs`), también mientras se trabaja en uno de ellos; elegir un entorno, «Sin espacio» o abrir un módulo que no usa lo sueltan.
  Impresión 3D y Joyería llevan los suyos en `SPACE_BAR`: su
  ficha no puede nombrar los módulos 3D, y no se toca porque manda en la licencia. Entorno y
  espacio se recuerdan.
- Siempre hay un entorno (D-504; «todos», de antes, se lee como ninguno: la casa del último módulo). Al cambiarlo nada se cierra: si lo que está
  delante no es suyo, pasa a lo último abierto de él o a Inicio. Abrir algo de otro entorno cambia a aquel en que se trabajó por última vez
  (`marco_entornos.json`, en este equipo) o a la casa del módulo (`home_of`). No toca la licencia: lo que no se tiene sigue con su candado.
- En Inicio no salen Exportar ni Historial, y el nombre dice «Abrir un trabajo».
- «Decisión» (`WordButton(decision="yes"|"no")`): verde o rojo con su signo delante; aún no lo usa ningún módulo.
- La × de «Abiertos ahora» quita de la lista, como la de las pestañas de hoy: no cierra ni borra. Events, Studio y Edits no la
  llevan porque hoy tampoco tienen pestaña propia.

- Color por entorno (D-503): la tabla es `brand_icons.BY_ENV`; `color_of(módulo, entorno)` y los logos (`env=`) salen de ella. Se ve en la barra, el
  nombre, su panel y los botones del marco. **Aún con los colores de antes:** el interior de los módulos y los logos de los
  espacios (que no cambian por ahora). Fuera del marco, los logos lo preguntan en `brand_icons.SCHEME` (Inicio, Library, los últimos trabajos y
  «Tus atajos»): cada trabajo, el del entorno en que se trabajó o el de su casa. Con el marco apagado, `SCHEME` es None: como siempre.

## STUDIO (trozo 5)

- `Deck` (`shell_frame_tasks`) es lo común para los módulos que vengan: barra, panel, «queda solo», Tab, lápiz, dedo y qué pasa a «Más». **Presta** los widgets
  del módulo (`take`, `put`) y al apagar los devuelve (`drop`); no hay vistas ni estados nuevos. `StudioDeck` (`studio_frame`) dice qué va dónde.
- Solo en la ventana, tareas y panel cuelgan de la raíz, junto a los grupos; en la dividida o en una ventana suelta, de la vista de Studio. En la dividida, solo en el panel enfocado.
- Dónde está lo de antes: histograma y datos de la toma, arriba de Luz, Color y Detalle; Auto, en la cabecera de Luz; Presets e Instantáneas, tarea «Presets»; pincel, borrar,
  cuentagotas, ver y activar la máscara, arriba de Máscaras; estrellas y marcas, en la tira «Fotos», bajo la foto elegida; el navegador sale solo al ampliar; la banda
  «Volver a…», en una píldora arriba que Tab no esconde; el zoom, en Vista; lo demás, en «Más». La lista propia de historial de Studio no sale: es la común.
- El panel suelto se cierra al tocar la foto, menos en Máscaras, Recortar y Referencias, o con el pincel o el cuentagotas en la mano: se trabaja sobre ella.
- El velo y las guías de la máscara solo se ven en Máscaras: al pasar a otro panel se esconden y al volver siguen como estaban. Con el marco apagado, como siempre: en todos los paneles.
- Selector de arriba (D-505): `Deck.parts` = (clave, palabra, tareas). Solo sale si el módulo tiene más de `MANY` (10) tareas; lo que no está en ninguna parte se ve siempre. Studio:
  «Revelar» (Presets, Luz, Color, Efectos, Detalle) y «Retocar» (Recortar, Máscaras, Pincel, IA); siempre, Fotos, Mover y Más. Va centrado a la altura del marco; si no cabe,
  se estrecha, acorta el nombre de lo abierto y acaba en un botón con las demás partes en su desplegable (`Deck.dress`); solo si ni así, encima de las tareas.
  Con el dedo, si no caben todas, las tareas acortan sus huecos (`touch_slim`) antes de pasar a «Más». Al moverse una fila, la mascota busca sitio al momento (`Deck._nudge`). Una tecla de otra parte lo cambia sola (`Deck.open`); se recuerda por módulo (`marco/<módulo>/part`); Tab lo esconde, F6 y Ctrl+K llegan.
  Con un panel abierto, al cambiar de parte se abre el último de esa parte; Recortar nunca se enciende solo.
- Al mover un regulador, el panel se queda en ese renglón con una máscara (`Deck.lone`): esconder el panel de verdad cortaría el arrastre.
- Al recortar, la foto se mete entre los mandos para poder coger las esquinas.
- `tests/test_studio_frame.py` repasa mando a mando que todo sigue y que al apagar cada widget vuelve a su sitio.

## EVENTS (trozo 6)

- `EventsDeck` (`events_frame`). Selector: «Revisar» (Lupa, Rejilla, Comparar, Revisar, Aprobar, Descartar) · «Ajustar» (Esta foto, Recorte, Enderezar, B/N, Mejorar, Presets) ·
  «Entregar» (Entrégame, Exportar, A Drive, Carpeta). Cada tarea pulsa lo de siempre (`events_layout`).
- Sin analizar, la barra solo enseña «Analizar» y «Procesar todo» (o «Abrir carpeta»); trabajando, «Progreso» y «Cancelar» (`away`).
- Aprobar y Descartar (D-499): lleno, el de la decisión. Una foto que el análisis conserva y nadie ha revisado está sin decidir: ninguno lleno. Descartada enseña su motivo.
- El panel «Esta foto» vale en cualquier parte. Lleva los ajustes de la sesión, como en el dibujo, y lo dice: cambian todas las fotos.
- La tira va en su grupo con ✓ o × en cada foto; en Rejilla la misma lista ocupa la pantalla, con los filtros encima (con la tira, en «Más › Qué fotos se ven»).
- «Presets» y «Entrégame» ocupan la pantalla: el marco les deja su franja y las tareas se esconden. Los botones de cada paso de Entrégame (su pie) salen en la barra de abajo
  (`sync_steps`) y pulsan los de siempre; en la dividida se quedan en su sitio. Los de Presets siguen junto a la vista previa: cambian con el preset elegido.
- Deshacer es el de Events (`EventsDeck.undo`): no tiene rehacer. Con el marco encendido, la Lupa y la Rejilla tienen también las teclas de la revisión (A, R, B, I, C, E, Mayús+E, \, Ctrl+C, Ctrl+V) y la revisión, P y X.

### Por dentro: «Adelanto» y «Entrégame 120» (`shell_inside.py`)

- `shell_inside` es la pieza común de lo que hay **dentro** de una pantalla en la dirección C, para cualquier módulo. `dress(w, clave, entorno,
  modo)` viste todo lo que cuelga de `w` (`""` lo devuelve como estaba) y el color de lo elegido es el del módulo. Piezas: `Side` (el panel
  de la derecha, tan alto como lo que lleva) y `aside` (trabajo + panel), `title`, `section`, `text`, `pair`, `row`, `button` (normal,
  `inMain`, `inQuiet`), `step` (un paso para la barra de abajo: palabra, valor y dónde estás), `check`, `Segments`, `Slider`, `Level`,
  `card`, `notice` (signo y frase, nunca solo color), `Photo` y `Wall` (las fotos enteras, en filas, lo más grandes que quepan).
- El trabajo manda: las fotos al centro también al entregar, un solo panel (320; 300 por debajo de 1500) y los pasos en la barra de abajo.
- `events_pick_ui.framed()` dice si va vestido. Con el marco apagado, las páginas de siempre. Encenderlo o apagarlo rehace la página abierta.
- Capturas: `python tools/captura_adelanto.py <carpeta> marco 1366x768` y `python tools/captura_entregame.py <carpeta> marco 1366x768`.
  Pruebas en `tests/test_shell_inside.py` y `tests/test_events_frame.py`.

### Las ventanas de antes (`shell_inside_old.py`)

- `OLD.wear(self)` al final del `__init__` de una ventana de antes la pone en la dirección C sin tocar su código: letra, campos de 34 (36 con lápiz, 46-48 con el dedo), títulos en
  minúscula y el color del módulo desde el que se abre, con tinta oscura encima. Con el marco apagado no hace nada; al apagarlo, todo vuelve a como estaba.
- Lo que cada ventana pinta con código o mide con un ancho fijo va en su `retone(tono)` (`""` = apagado), con `OLD.wide(self, antes, ahora, dedo)` y `OLD.tone(w)`. El botón que exporta lleva
  `setProperty("exports", True)`: es el único que sigue en magenta.
- Hechas en Events: revisión, abrir carpeta (perfiles, reglas, lo aprendido), «¿Cómo quieres editar?», personas, progreso, compartir y enlaces, Drive, hoja ⚙ y «Aprender mi estilo».
- **Avisos, preguntas y menús**: nadie los viste a mano. El marco lo hace al abrirse (`Frame.eventFilter` → `OLD.ask`): Sí / No, pedir un nombre, progreso, color y el botón derecho.
  Una ventana propia sí llama a `OLD.wear(self)`. `OLD.fit` la hace crecer lo que necesite con la letra nueva, sin salirse de la pantalla.
- Hecho en Studio: exportar, copiar la edición a otras fotos, HDR y panorama, «Convertir en vector» (común a varios módulos) y el aviso sin fotos, con su botón.
- Una pantalla que no es ventana suelta se viste con `OLD.wear(w, clave)` y se quita con `take_off`; `again()` la pone al día al encender el marco o cambiar de ratón a dedo.
  Lo llevan Library, Ajustes, Inicio, Historial, Colaboración, Referencias y todas las páginas de los espacios (`workspaces/view_kit._wear`; la vista prestada de un módulo, no).
- Lo que pinta a mano toma el color con `OLD.tone(self)`, nunca `theme.ACCENT`. La opción elegida (`#chip`) va llena del color del espacio.
- Preguntar a una pantalla por algo que quizá no tiene: `_own(w, nombre)`, no `getattr` (Ajustes rellenaba sus secciones).
- Capturas: `python tools/captura_interiores.py <carpeta> <módulo> [1366x768] [touch|pen]`. Pruebas en `tests/test_shell_inside_old.py`.

### «Convertir un cartel en diseño» (GRAPHICS, D-510)

- `flat_reader.py` = la única puerta al lector de textos (Windows.Media.Ocr con los `winrt` opcionales; en Mac o sin español, `why()` lo dice y se marca a mano;
  `use(...)` en pruebas). `flat_poster.py` (sin Qt) = abrir, esquinas de una foto, leer dos veces, dudas (`rules`, `Doubt`), tinta y color, fondo (`clean`: liso o
  degradado exacto; si no, LaMa si ya está bajado; si no, relleno simple con aviso) y `build`. `flat_fonts.py` = las tres letras más parecidas y el texto de GRAPHICS con la
  tinta en su sitio; **solo en el hilo principal**. `flat_poster_ui.py` = la pantalla (`FlatPage`, en `GraphicsView.root_stack`) y el aviso al soltar (`Offer`).
- Una pantalla de un módulo que llega a los bordes con sus grupos propios: `marco_flota` encendido y, en el `place()` de su reparto, el sitio libre (`Deck.area`) para
  que se coloque sola (`graphics_frame.flat_room` → `FlatPage.room`). Con el marco apagado o en la dividida, `room(None)`: los mismos grupos dentro de la vista.
- Un texto que solo salió en una lectura y no parece una palabra (`Piece.ghost`) se queda en la imagen mientras nadie diga que es texto. Lo que queda por mirar no impide
  crear el diseño, pero se dice. Pruebas en `tests/test_flat_poster.py` y `tests/test_flat_poster_ui.py`.

### «Antes y después», junto a la foto (`compare_dock.py`, D-511)

- La misma pieza en EVENTS, STUDIO y EDITS, en el mismo sitio: arriba a la derecha de la foto, a la izquierda del panel. «Antes» (pulsado = mientras
  aprietas; un clic = se queda), cortina vertical y cortina horizontal; otro clic en lo elegido lo quita. Las teclas `\` e `Y` son las de siempre.
- La da `Deck.photo()` (el lienzo con su `cmp`) y `Deck.can_compare()`; el módulo que los tenga la recibe sin nada más. La foto le deja su franja
  (si quedan 400 px de foto). No sale al recortar, en Rejilla, en Comparar ni en la encuesta, y se aparta si se arrastra encima.
- El «Antes» de la barra de STUDIO y EDITS se ha quitado; sigue en Más › «Antes y después», como en EVENTS.
- Los letreros ANTES y DESPUÉS van por debajo de los grupos de arriba (`CompareState.top`).
- Capturas: `python tools/captura_antes.py <carpeta> 1366x768 [events|studio|edits] [touch|pen]`. Pruebas en `tests/test_compare_dock.py`.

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

**Lienzos que se pintan sin tarjeta gráfica** (29/12/2026, 1920 × 1080, sin pantalla; mediana / 95 % de cada imagen al arrastrar, en ms). Los
grupos se volvían a pintar enteros en cada imagen. Ahora, mientras el lienzo se mueve, salen de su última imagen y se rehacen cada
0,1 s, de uno en uno (`shell_frame.Kept`); el que se usa, siempre al momento:

| Módulo | Sin el marco | Marco, antes | Marco, ahora |
|---|---|---|---|
| Edits | 5 / 7 | 17–19 / 24–35 | 5 / 9 |
| Vector | 24 / 40 | 42–44 / 65–83 | 18 / 36 |
| Graphics | 5–7 / 9 | sin medir | 12 / 25 |
| Flow | 4 / 6 | sin medir | 5 / 12 |

Graphics y Flow pintan además más superficie: ocupan toda la ventana. El equipo no estaba libre: las cifras bailan.

Sin medir: escenas muy pesadas, otra tarjeta gráfica y un Mac.

## Visto de paso

- Arreglado, también con el marco apagado: en Lápiz y Táctil «Inicio», «Últimos trabajos» y «Atajos» salían cortados.
- Sin arreglar, con el marco apagado: en Táctil las dos filas de arriba (modos, espacio, vista) también se cortan. Con el marco no salen.
- Sin arreglar: en Táctil, los botones de dentro de la tira del Historial siguen siendo pequeños (26 px).
- Arreglado, también con el marco apagado: en Studio, Color y Efectos salían cortados por la derecha al abrir «Color selectivo» o «Desenfocar fondo».
- Arreglado, también con el marco apagado: «Ver el antes» y la ventanilla tiraban el hilo que revela en Studio (pedía `persp_focal`, que no tiene valor de fábrica).

Comprobado en Windows a 1920×1080, 1366×768 y al 125 %. Sin probar al 150 % ni en Mac.

## EDITS (trozo 7)

`edits_frame.EditsDeck` (dibujo `final/edits.png`). Nueve tareas, sin selector: caben a 1366.
- **Tareas:** los seis grupos de siempre (Retoque, Pintar, Selección, Fotomontaje, Texto, Efectos), Fotos y Más. Debajo de cada una, su última herramienta;
  al volver a la tarea se recupera. Pulsar otra vez la que está puesta esconde o trae el panel.
- **Herramientas** (`Tool`): en una segunda fila, encima de las tareas, con su tecla (la del perfil de atajos). Con el lápiz, en columna junto a las tareas; con lápiz, dedo o
  en un panel estrecho, sin las teclas. Los colores frontal y de fondo, al final de la fila de Pintar.
- **Panel «Capas»** (fijado de fábrica): lista, ＋ Capa, ＋ Ajuste, Máscara, Grupo, Efectos, fusión y opacidad; debajo, un apartado con lo de la herramienta y otro con las
  propiedades de la capa elegida (y el historial de la foto). Con poca altura solo queda abierto el de lo último tocado (`_sections`) y se ven tres capas a la vez.
- Exportar (formato, tamaño, calidad) y Referencias son otras páginas del panel, en «Más». Los menús Filtro, Capa, Imagen, Selección y Texto también están en «Más».
- Con el lápiz y el panel cerrado, los reguladores verticales del pincel siguen junto a las herramientas.
- Sin foto, un mensaje con su botón (`shell_frame_tasks.Blank`, común con Events).

## FLOW (trozo 8)

`flow_frame.FlowDeck` (dibujo `final/flow.png`). Tres partes en el selector: Maquetar (Elegir, Marco, Conectar, Fotos, Texto, Diseño), Imprenta (Revisar, Taller, Técnicas,
Medidas, Precio) y Compartir (Galería, Revisión, Comentarios, Presentar). Páginas y Más, siempre.
- **Dos paneles:** a la izquierda la tarea (`v.fl_lstack`, el de siempre, con solo sus secciones); a la derecha lo elegido (medidas, alinear, lo propio de la foto o el texto,
  imprenta y exportar). Si no caben los dos, se ve el último que has tocado (`tight`).
- La página se encaja en el hueco que dejan los paneles (`canvas.mc_pad`) mientras no la hayas ampliado tú.
- Mover la vista está en «Elegir ▾» y en «Más». Taller y Precio abren las ventanas de siempre.
- «Revisar» enseña los avisos de imprenta en el panel, con «Ir al sitio». «N marcos vacíos · Rellenar» sale solo mientras los haya.
- Doble página, Cuadrícula, Imán y Vista previa, en Vista (`view_marks`). El inicio de Flow no lleva mandos; sus tarjetas van de dos en dos si no caben tres.
- Arreglado, también con el marco apagado: «Dentro del sangrado» decía siempre «correcto».
- El panel de lo elegido es solo de «Maquetar»: en Imprenta y Compartir se cierra. En la dividida estrecha, el panel de la tarea empieza cerrado (`_narrow`).
- La resolución se dice igual en los dos sitios: «mínimo 150» o «recomendado 300» en el panel; las dos cifras en Revisar.
- Arreglado en todo el programa: de Táctil o Lápiz a Ratón, los mandos con su alto puesto lo recuperan (`shell_bars._keep_heights`/`_own_heights`; Qt lo dejaba en 0).

## GRAPHICS (trozo 9)

`graphics_frame.GraphicsDeck` (`v.mc`). Un solo módulo nuevo: no cambia ningún `graphics*.py`; presta sus piezas y las devuelve.

- Arriba, **Diseñar** (Plantillas, Elementos, Texto, Fotos, Dibujar) · **Estilo** (Marca, Estilos, Fondo, Efectos) · **Adaptar** (Medida, Versiones, Serie, Animar, Vista previa). Siempre Elegir, Páginas, Capas y Más.
- A la derecha, un panel. Las bibliotecas son las de siempre (`view.tabs`) con lo que les falta debajo; Fondo, Efectos, Medida, Animar y Páginas son páginas propias; Versiones y Serie, sus bandas puestas en columna; Capas lleva debajo las Propiedades.
- Junto a lo elegido, su barra corta (`near`: la de contexto de `graphics_layout.build_ctx`); «···» enseña el resto y en un hueco estrecho guarda lo que no cabe. Va encima y centrada; si tapa a otro, debajo; con algo grande, dentro y abajo; nunca detrás del panel ni de las barras.
- La página se encaja en el hueco libre (`fit_page`); si la has ampliado tú, no se mueve. El inicio de Graphics no lleva mandos.
- «Equipo», «Llevar a una prenda…», Retícula, Pantalla completa, Atajos e Información de la capa, en Más. «Vista avanzada», también. Imán, en Vista.
- Lo que Graphics abre por su cuenta (`GL.select`, `toggle_right`, `show_pages`) abre la tarea que le toca.
- Arreglado también con el marco apagado: «+ Añadir una página» sale con «Páginas», no siempre (`v.gl_pagebar` apuntaba a la tira de versiones).
- Entornos: con la licencia gratuita, elegir otro pasa antes por `entorno_gratuito_ui.pick` (`Frame._pick_env`); con las demás no cambia nada.

## VIDEO (trozo 10), apagado de fábrica

- `video_shell.py` es el único interruptor (`video/encendido` en los ajustes o `PHOOTFLOW_VIDEO=1`; se mira al abrir el programa). Apagado, ninguna lista lo nombra y no se carga.
- Encendido: entorno propio «Video» (código `PF-VID`, azul `#4FB0FF`), solo en la aplicación: `derechos` y el servidor aún no lo conocen, así que lo abre su interruptor y no la licencia.
- `video_frame.VideoDeck`: las tareas de `video.view.TASKS`, el panel con las mismas páginas y la línea de tiempo encima de la barra. Nombre, Exportar y deshacer, los del marco; lo del vídeo entero (nombre, nuevo, los de antes), en Más.
- Su panel no lleva «Fijar»: no se cierra al tocar el vídeo ni la línea de tiempo.
- «Hacer un vídeo con esta sesión…» en Más de Events y en Ctrl+K.
- Sin hacer: abrir un `.pfvideo` desde el Explorador o Library, la tira del Historial y su tarjeta en Inicio.

## VECTOR (trozo 11)

- `vector_frame.VectorDeck`. Selector Dibujo · Técnico: va con la capa elegida, y al elegir una parte se pasa a una capa de esa clase si la hay.
- Encima de las tareas, la fila de la que está abierta (`ROWS`). Si no cabe, primero se quitan las teclas y luego lo último pasa a «···». Abrir una tarea no mueve el dibujo.
- Técnico sin capa técnica: al coger la primera herramienta se crea; lo primero que se dibuja y la capa quedan en un solo Ctrl+Z, y si no se dibuja, se quita.
- Panel: Capas (lista, lo elegido, las opciones de la herramienta y las ayudas), Color (color, trazo, degradado, muestras y efectos), Contornos y los paneles acoplados de siempre (`PAGES`): Ventana › y las teclas los abren ahí. El modo Exportar abre «Exportar por lotes».
- Las reglas van por dentro de los grupos; sin reglas, el lienzo llega a los bordes. Encajar deja la mesa en el hueco libre (`VectorCanvas.pad`, a cero sin el marco).
- El verde de lo activo pasa al color del módulo solo con el marco puesto.
- No sale en la barra y sigue en Más: Objeto (fusión, máscaras y el resto), alinear, reglas de perspectiva, importar, PDF o AI, convertir en vector y Comprobar marca.

## LIBRARY (trozo 12)

- `library_frame.LibraryDeck`. No es un módulo: es la pantalla `shell.library_screen`, y `shell_frame_tasks._view` la busca ahí. Su color es el claro; el del módulo solo sale en «Abrir en…».
- Las tareas cambian de página: Entidades, Explorar, Por decidir (con cuántas esperan) y Modelos 3D. Buscar y Filtros llevan a Explorar y abren su panel; al salir de Explorar se cierran.
- El panel empieza fijado y enseña el archivo elegido (el `AssetPanel` de siempre). Sin archivo, una frase; en un hueco estrecho, nada.
- La columna de la izquierda queda en el árbol y su buscador, solo en Entidades. «Dónde está» (con la nube en marcha) pasa a Filtros.
- Fichas grandes (`Cards`): la imagen, el logo del módulo que lo abre, el nombre y qué es. Las miniaturas se leen a 420 px y se guardan 300 en memoria en vez de 1500 (parecida memoria); sin el marco, 132 px y 1500, como siempre.
- En Más: Nueva entidad, Archivo elegido, Liberar espacio, Enlaces compartidos, Volver a leer y lo que no quepa en la barra.
- Lo de VECTOR, GRAPHICS y FLOW enseña su dibujo entero (`ThumbLoader.docs`, pintado como en «Diario», después de las fotos y otra vez si cambia); en blanco o dañado, su icono.
- Las barras de la nube encima de la rejilla, el tablero de la entidad y Por decidir se ven como hoy.

## FASHION (trozo 13)

- `fashion_frame.FashionDeck`. Selector: Prenda (Modelo, Tela, Color, Talla, Caída) · Estampado (Elegir, Imagen, Texto, Dorsal, Formas, Técnica, Capas) · Producción (Medidas, Ficha, DTF, Foto, Colecciones, Móvil). Ver y Más, siempre.
- La prenda llega hasta los bordes y queda centrada en el hueco libre (`Hole`: la cámara de siempre, desplazada solo al pintar y al tocar; las imágenes que se guardan no cambian). El patrón, a su derecha; el reparto se puede arrastrar.
- La talla, el material, «Aplicar a», los colores, la técnica y los ajustes del texto salen en dos páginas: la pieza es una y va a la que esté abierta.
- Los puntos con número de cada pieza solo salen en Estampado, que es donde sirven.
- La barra de arriba, la de abajo y la caja de herramientas de Fashion se esconden: lo suyo está en las tareas, en Ver y en Vista (zoom). GLB, vídeo girando, RENDER, versiones y proyectos, también en Más.
- Colecciones ocupa la zona de trabajo; cualquier otra tarea vuelve a la prenda.
- Dividida y estrecha: el patrón se queda pequeño con el panel abierto; al cerrarlo recupera el sitio.
- Arreglado de paso, también sin el marco: pasar Fashion de Dividida a Una (o soltarla en otra ventana) cerraba el programa, porque Qt estrena contexto de dibujo (`GarmentViewer.initializeGL`).

## FORMS (trozo 14)

- `forms_frame.FormsDeck`. Selector por tipo: Pieza · Chapa · Soldada · Ensamblaje. Se enciende solo el del archivo abierto (Chapa, si la pieza tiene pestañas). Pulsar otro enseña una tarjeta («Nueva…», «Abrir una…» y, en Ensamblaje, «Nuevo con esta pieza») y no toca lo abierto.
- Abajo, las tareas de cada tipo (`ROWS`): cada una abre su fila de herramientas y dice la última usada o cuántas hay. Más: repetir, gemas, acabar y lo que no cabe.
- Junto al nombre, las vistas: 3D, planta, alzado, perfil, iso y las cuatro a la vez.
- Con un croquis abierto, su barra propia y «Cancelar» / «Terminar» en el sitio del selector. Igual al editar una pieza dentro de su ensamblaje.
- El árbol y las medidas, en un panel a la derecha, fijado de fábrica en los cuatro. Es el panel de siempre, prestado: las medidas van en una columna, no en las dos del dibujo.
- El modelo llega hasta los bordes y se encaja en el hueco libre. Con cuatro vistas, el desplegado o una tabla debajo, la zona de trabajo se queda entre los grupos.
- FORMS tiene dos juegos de piezas (la pieza y el ensamblaje): `_mount` / `_unmount` prestan y devuelven las del que se ve.
- Un nombre largo se acorta con «…» (entero al pasar por encima) para que el selector siga arriba; si no quedaría sitio ni para unas letras (a 1366 px), el selector baja y el nombre se queda entero.
- El árbol crece con sus operaciones; lo de debajo conserva un tercio. Material, Color y Parámetros se pliegan (`Section`, plegados de fábrica) y se quedan como los dejas; con el bote en la mano, los colores se abren solos.
- El cubo de las vistas se aparta del panel con `Viewer.cube_off` (0, 0 sin el marco).

## RENDER (trozo 15)

- `render_frame.RenderDeck`. Selector: Escena (Elegir, Colocar, Piezas, Luces, Materiales, Entorno) · Imagen (Cámara, Tamaño, Enfoque, Exposición, Salida, Calidad, Resultados). Renderizar y Más, siempre.
- Encima de la barra, la fila de Colocar (mover, girar, escalar, medir), la de proporciones y la de calidad; y, mientras se hace un render, el porcentaje con Pausar y Cancelar.
- El panel «Escena», fijado de fábrica: el árbol y, debajo, lo elegido, sea pieza, luz, entorno o cámara. Las páginas son las de siempre, repartidas: las cajas `boxes` pasan de una a otra.
- Planta, Alzado, Perfil e Isométrica salen antes de la cámara del render, que no se mueve; «3D» vuelve a ella (D-502).
- Mirando por la cámara, el encuadre se ve entero entre los grupos: `Viewer.clear` (0, 0 sin el marco) solo cambia lo que se ve alrededor, nunca la toma.
- Las vistas junto al nombre y cómo se encaja la escena en el hueco son las de `forms_frame`. Con cuatro vistas, la zona de trabajo se queda entre los grupos.
- Dividida y estrecha: el panel tapa parte de la escena; se cierra con × o Tab.
- Arreglado de paso, también sin el marco: `video_to_share` podía contestar varias veces con el equipo cargado.

## SCULPT (trozo 16)

- `sculpt_frame.SculptDeck`. Selector: Esculpir (Pinceles, Caída) · Construir (Crear, Profundidad, Malla) · Pintar (Color, Borde). Máscara, Tamaño, Fuerza y Simetría valen al esculpir y al pintar; Partes y Más, siempre.
- El selector va con el pincel: una tecla de color lleva a Pintar y una de esculpir a Esculpir. Por dentro siguen las pestañas de siempre (`TAB`).
- Encima de la barra, los pinceles, los de color, los de máscara o las seis maneras de crear. Tamaño, Fuerza, Caída y Borde abren la misma página, «Pincel».
- El panel «Partes», fijado de fábrica. «Profundidad» lleva el paso guiado y los reguladores de siempre; «Color», la paleta entera.
- «Crear en 3D con IA» tapa la zona de trabajo: mientras está delante, las tareas se esconden.
- Mate, Arcilla, Alambre y Rayos X, en «Vista». Pose no se pone: aún no existe.
- Lo común con RENDER está en `render_frame.Stage`: el hueco libre, las filas (si no caben pierden las teclas y, si aún no, van en dos líneas) y las vistas.
- `shell_frame_tasks.Deck`: al volver a un módulo sus tareas se colocan solas (`_Shown`), y las vistas junto al nombre son solo las suyas.

## Espacios de trabajo (`space_frame.py`)

- Los quince espacios con el esqueleto común (`WorkspaceFrame`) enseñan sus apartados abajo. La navegación de siempre sigue viva y escondida: cada tarea la mueve.
- «Panel» va al final. En Más: lo que no quepa, lo que viene («Próximamente») y la ayuda del espacio.
- Celebration lleva el selector de su lámina, Preparar · Entregar, y sus valores reales. Los de recorrido (DTF, Product…) dicen «Hecho» en los pasos terminados; los demás, solo la palabra.
- La cabecera del espacio y sus paneles de los lados se quedan como están. Arriba, el nombre del trabajo abierto.
- Con un módulo prestado delante (el dibujo de un tatuaje, la lámina de un vehículo) mandan las tareas de ese módulo; antes no salía ninguna.
- Live, sin probar aquí: aún no está registrado como espacio.
- Cambiar entre Ratón, Lápiz y Táctil: de unos 20 s con ocho espacios abiertos a menos de 1 s (Studio, alrededor de 1). La hoja del modo ya no va en la aplicación (`shell_bars.spread`): la lleva cada zona que se ve, y lo demás la toma al enseñarse. `shell_frame_tasks.sync` tampoco toca las tareas de los módulos que no se ven.

## «¿En qué vas a trabajar?» (`env_choice.py`)

- Sale una vez, al abrir y con el marco encendido: detrás de la entrada de la primera vez, si toca, y delante de Inicio. Quien ya usaba
  PhootFlow también la ve una vez. Después, «Entorno». Elegirlo ahí también cuenta como contestado.
- Se elige uno (D-504). Los que no están en la licencia salen apagados y lo dicen; Video y Music, «Próximamente». Con uno solo posible no
  se pregunta.
- Con la regla de un solo entorno gratuito, aún apagada, dice «Gratis eliges uno» y el cambio lo pregunta y lo pide `entorno_gratuito_ui`.
  Si no hay conexión, la pantalla sigue ahí.
- **Falta «Ver precios» y «Añadir»** de la lámina: el programa no tiene aún a dónde llevar. Se ponen al abrir la venta.

## Iconos con su nombre en la barra de abajo (D-512)

- Pieza común: `shell_buttons.task_icon` + `WordButton.set_task_icon`; los dibujos, en `assets/interfaz/barra` (su `LEEME.md` dice cómo son).
- Un módulo los enciende con `icons = {tarea: dibujo}` en su `Deck`; sin eso, su barra sigue con palabras. `short(tarea, valor)` resume lo que va junto al dibujo: el valor entero queda en la ayuda y en el nombre accesible.
- El nombre se ve siempre, con ratón, lápiz y dedo. Aprobado para todos los módulos. Hechos: Events, Studio, Edits, Graphics, Vector, Flow, Fashion, Render, Sculpt, Video, Motion, Library, los espacios y Forms: todos. Las herramientas de la fila de encima, `B.ToolButton`: dibujo, nombre y tecla en una línea.

## La mascota y su bocadillo (D-538)

- **Vídeos:** `mascots.Mascot.route` encadena las transiciones por postura; `Assistant._go_pose` acaba el que está a medias y vuelve a mirar adónde ir. Con movimiento reducido, sin transiciones y puntos fijos.
- **`assistant_bubble.Bubble`** solo enseña (los colores se leen de `theme` al enseñarlo y al pintar); **`assistant_chat.Chat`** lleva la conversación; **`assistant_help.ask`** (sin Qt) contesta con el registro de acciones, las guías y recetas de Academy y las fichas de módulo. Si no llega a `ENOUGH`, propone lo parecido; si no hay nada, «no lo sé». No llama a ningún modelo ni proveedor.
- **«Hazlo»** = `academy.runner.Runner` con sus aprobaciones; varios pasos seguidos que se deshacen van con un solo clic, los demás preguntan. «Parar» corta entre pasos. «Deshacer» pregunta si se ha seguido trabajando.
- Abierto a propósito no mueve a la mascota de su sitio; a sus lados se puede seguir pulsando.
- Capturas: `python tools/capturas.py mascota`. Pruebas: `tests/test_assistant.py` y `tests/test_assistant_help.py`.
