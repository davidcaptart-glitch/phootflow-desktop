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

## Después

4 llevar al Editor, exportar, Library, historial, Ctrl+K y Academy.
Más adelante: gráficos de datos, máscaras, composiciones dentro de otras y paquetes de rótulos. Los personajes son de Cinematics.
