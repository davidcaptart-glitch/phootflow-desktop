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

## Después

2 ventana · 3 traer de Vector y Graphics, enlazado y por capas · 4 llevar al Editor, exportar, Library, historial, Ctrl+K y Academy.
Más adelante: gráficos de datos, máscaras, composiciones dentro de otras y paquetes de rótulos. Los personajes son de Cinematics.
