# MOTION: rótulos, logos y gráficos que se mueven

Módulo del entorno Video (D-509), detrás de su mismo interruptor, apagado de fábrica. Paquete `motion/`.

## Motor (pieza 1, hecha)

- `model` (sin Qt): proyecto `.pfmotion`, capas `el` (elemento de Graphics), `node` (nodo de Vector) y `group`; puntos por posición, tamaño, giro y
  opacidad; tiempos exactos con las funciones de `video.model`. La duración es la de sus capas.
- `moves` (sin Qt): curvas = Béziers (recta, suave, rebote o a mano) y los seis movimientos (deslizar, aparecer, crecer, girar, letra a letra,
  dibujarse) al entrar, mientras está y al salir. Las seis animaciones de `graphics_engine.ANIMS` son casos de estos (`GRAPHICS`, `graphics_state`):
  `anim_state` llama aquí, y una prueba compara los vídeos de Graphics, imagen a imagen, con las cuentas de antes: iguales al píxel.
- `ops`: todo cambio pasa por aquí; `Editor` es el de Video (`video.ops.Editor`) con el modelo de Motion.
- `paint.Painter.frame(doc, t, w, h)`: un instante con transparencia. Es la única función que pinta: lienzo, miniatura y exportación. Cada capa la
  pinta una vez su pintor de siempre y luego solo se coloca; si crece, se vuelve a pintar más grande. Un grupo que se apaga, se apaga entero.
  Un `Painter` por hilo.
- `store`: `%APPDATA%\PhootFlow\motion\`, con autoguardado, versiones y papelera.

Medir: `python tools/medir_motion.py [carpeta]`. Rótulo de ocho capas en el PC de David (29/12/2026): 1080p, 3,5 ms por imagen (p95 7,6;
la peor, 35, al pintar las capas por primera vez); a 25 imágenes por segundo hay 40. Exportar con transparencia, 7,8 ms por imagen, sin comprimir.

Pruebas: `tests/test_motion_engine.py`.

## Ventana (pieza 2, hecha)

- `video/room.py` (`Room`) = la forma común de los módulos de Video: grupos, panel, línea de tiempo, avisos, guardar, abrir y cerrar. La usan
  `video.view.VideoView` y `motion.view.MotionView`; el siguiente módulo del entorno parte de ahí.
- `stage`: arrastrar mueve, las esquinas cambian el tamaño, el punto de arriba gira (asa común `forms_grip`; imán `snap_core`; pasos de
  `render3d.gizmo`). El recorrido se ve a rayas y sus rombos se arrastran. Clic = el grupo; doble clic = dentro. Ctrl: sin imán; Mayús: recto.
- `timeline.Lanes`: una fila por capa y, de la elegida, una por cada cosa con puntos. `curve.Curve`: la curva, para tirar de ella.
- La imagen se pinta en la propia ventana al pedirla (`MotionView.im`) y solo si cambia algo; las fotos se leen en un hilo (`player.Photos`).
- En el marco: `video_frame.MotionDeck`. Los signos de la barra los hace diseño; las claves son las de `motion.view.TASKS`.
- Encenderla: el interruptor de VIDEO (`video_shell.ENVS`). Sola: `PHOOTFLOW_VIDEO=1 python -m motion`.

Pruebas: `tests/test_motion_view.py`. Capturas: `python tools/captura_motion.py <carpeta>`.

## Traer de Vector y Graphics (pieza 3, hecha)

- `link` (sin ventanas): `read` hace piezas de un `.pfvector`, un SVG o un diseño de Graphics; `add` las pone como un grupo con `link`, y cada capa
  lleva `piece` = cómo estaba en el original. Lo que solo se ve bien junto (recortes, fusiones, máscaras) o pasa de 60 piezas viene entero.
- El original no se toca. `look` mira si ha cambiado (en un hilo; al abrir, al volver a la pantalla o al programa) y `refresh` lo trae solo cuando la
  persona lo pide: cambia lo que cambió allí, los movimientos y los puntos se quedan, y un texto cambiado aquí también. Un paso de Ctrl+Z.
- El papel de un dibujo de Vector viene como capa «Fondo» escondida; el de un diseño de Graphics, a la vista.
- Pinturas y fotos dentro de un dibujo de Vector entran como PNG en `motion/traido`. Las fotos de un diseño de Graphics siguen siendo su archivo.
- `brought.Brought`: la columna «Traído». Si no cabe, lo mismo está en el botón derecho de la capa y en el aviso de arriba.
- «Editar en Vector» o «en Graphics» va por `Shell.open_in`, con vuelta.

Pruebas: `tests/test_motion_link.py`.

## En el Editor, exportar, Library, historial y Academy (pieza 4, hecha)

- **Al Editor**: la tarea «Al Editor» (`MotionView.to_editor`) la pone encima del vídeo abierto, donde está el cursor, con su transparencia
  (`video/over.py`). El proyecto de vídeo guarda **una copia fija** en `proyectos/<id>/animaciones/<huella>.pfmotion` y recuerda de cuál salió: nada
  cambia solo. Si cambia en Motion, avisa; si vas a cambiarla desde el Editor («Editar en Motion» o doble clic), al volver ya está puesta al día, en un
  paso de Ctrl+Z. Al borrar el original, se vuelve a hacer desde la copia. La pinta el mismo `Painter`, a la medida en que se ve.
- **El vídeo detrás**: al venir desde el Editor, su imagen se ve detrás del lienzo, sin la animación, solo para guiarse; nunca sale.
- **Exportar** (`motion/export.py`, en el proceso de `video.export`): MP4 sin sonido (lo transparente, en negro, y se dice antes), MOV con transparencia
  (`motion/mov.py`: imágenes PNG dentro de un QuickTime escrito aquí, sin codificador) o carpeta de PNG. Provisional, comprobado y sin pisar nada. El MOV
  lo abre el reproductor de Qt con su transparencia; **sin comprobar en Premiere, Resolve ni Final Cut**. OpenCV no lo abre: por eso no vuelve a
  entrar en el Editor (para eso está «Al Editor»). Ocupa mucho: con fotos llenas de grano, unos 65 MB por segundo a 1080p.
- **Versión gratuita** (D-274): se pinta ya a su medida y pasa por la puerta de todos (`free_export.finish`, en `video.export._once`); los PNG, uno a uno.
  Del MOV se mira la medida en su propio índice: la puerta común lo abre con OpenCV, que no sabe leerlo.
- **Library** (`MotionAdapter`, tipo `motion.project`), portada (`motion/cover.py`), «Duplicar», historial de abajo y Ctrl+K (`actions/motion.py`,
  `motion_actions.py`). Con el interruptor apagado no se ve nada de esto. Guía de Academy: `motion-rotulo-en-tu-video`.
- Lo primero que se trae al Editor le da su forma si es vertical o cuadrado, y una animación por estrenar toma la del vídeo abierto.

Muchas fotos grandes (`python tools/medir_motion_fotos.py 60 26 exportar`, PC de David, 29/12/2026): 60 fotos de 26 MP se leen en 13 s, aparte y sin
parar la ventana. Antes solo se guardaban diez y cada foto nueva paraba la reproducción 0,2–0,3 s; ahora caben unas 70 (`PHOTOS_MB`): 7 ms por imagen,
la peor 32, y 920 MB de memoria en total. Con 150 no caben todas: la ventana lee las de los tres segundos siguientes (`_look_ahead`); si el disco no
llega, puede haber un tirón al saltar. Exportar 31 s: MP4, 47 s.

Pruebas: `tests/test_motion_editor.py`. Recorrido entero con un vídeo «de móvil» dibujado: `python tools/captura_video_entero.py <carpeta>`.

## Después

Más adelante: gráficos de datos, máscaras, composiciones dentro de otras y paquetes de rótulos. Los personajes son de Cinematics.
