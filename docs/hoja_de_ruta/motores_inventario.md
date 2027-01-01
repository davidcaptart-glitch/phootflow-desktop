# Inventario de los 12 motores (2-1-2027)

Solo lectura, sobre `main` local: 1 520 archivos de programa (sin pruebas ni herramientas), 583 000 líneas. Base: D-562, D-568 a D-573.
Cuenta conexiones escritas en el código (`import`), no lo que se usa de verdad al trabajar. El reparto de archivos por motor es de la
coordinación y puede afinarse. «Repetido» quiere decir que hay varias versiones; no que den resultados distintos: eso hay que medirlo.

## 1. Los motores

| Motor | Archivos | Líneas | Piezas principales | Estado |
|---|---|---|---|---|
| Fotografía | 29 | 19 700 | `engine`, `studio_engine`, `edits_engine`, `masks`, `bokeh`, `fx_engine` | Común. Quitar el fondo está en varios sitios |
| Gráfico y vector | 69 | 25 700 | `vector_*`, `graphics_engine`, `draw/`, `brand_core/` | Común en parte: Graphics y Vector tienen cada uno su documento y su pintor |
| 3D | 250 | 72 000 | `forms/`, `sculpt/`, `render3d/`, `sketch2d/`, `body3d/`, `cad_read/` | El más compartido: un visor para casi todos; Fashion usa sus piezas con pintor propio |
| Vídeo | 28 | 7 500 | `video/`, `motion/`, `vfx/` | Común a Video, Motion, Podcast, Cinematics y Broadcast. Fuera: el vídeo de Graphics, Fashion, Render y la marca de agua |
| Música | 15 | 3 100 | `music/` | Uno solo, sobre el de sonido |
| Sonido y voz | 11 | 2 000 | `sound_core/`, `video/sound`, `video/voice` | Uno solo. Faltan voz natural y efectos (D-566) |
| Texto y tipografía | 13 | 4 400 | `graphics_engine`, `flow_text`, `font_*` | Dos formas de escribir: la de Graphics (Qt) y la de Pillow (Edits, Video, Broadcast, planos, marca de agua) |
| Color | 8 | 1 600 | `color_spaces`, `color_cmyk`, `dcp`, `luts`, `softproof` | El menos usado: 27 archivos llevan la cuenta del color escrita a mano |
| Producción | 43 | 16 200 | `production`, `export_formats`, `print3d/`, `dtf/`, `engraving/` | Repartido por oficio; el DXF se escribe en cuatro sitios |
| IA | 110 | 29 300 | `ai_system/`, `ai_core/`, `actions/` | Uno solo |
| Archivos, enlaces e historial | 115 | 32 700 | `library/`, `storage/`, `history/`, `collab/`, `references/` | Lo usan casi todos, pero unos 50 archivos guardan a su manera |
| Recursos | 9 | 1 600 | `gpu`, `disco`, `sistema`, `ai_core/jobs`, `video/light` | **No existe como motor:** piezas sueltas |

## 2. Lo repetido, por orden de provecho

1. **Trabajos en marcha:** 150 archivos lanzan los suyos y ninguno sabe de los demás. Una docena decide por su cuenta cuántos núcleos usar.
   `gpu.py` solo lo usa Fotografía.
2. **Guardar un archivo:** unas 50 versiones de «escribir sin dejarlo a medias» y 17 almacenes.
3. **Color:** la misma cuenta (sRGB ↔ lineal) a mano en 27 archivos.
4. **Texto:** dos motores de escritura; el mismo rótulo puede no salir igual en Graphics y en Video.
5. **Quitar el fondo:** Graphics, Edits, Producto, grupos y escaneo.
6. **Vídeo:** seis sitios lo escriben.
7. **DXF y piezas para imprimir:** cuatro y tres sitios.

No es repetición, aunque lo parezca: los pinceles de Sculpt (mueven una superficie) y los de `draw/` (pintan).

## 3. Cómo se relacionan

- Hay 37 pasos directos escritos de un módulo a otro. Los que más reciben: Vector, Render, Graphics y Flow.
- No he visto ninguno escrito así hacia Events, Forms ni Broadcast. Puede haber otros por menú o por Library: se comprueba en D-560.
- **Motores que casi no se hablan:** Música y Sonido con 3D, Fotografía y Gráfico; Color con Vídeo (una conexión); Texto con 3D.
- Módulos que toman piezas de la ventana de otro, y deberían tomarlas del motor: Forms de Render (37), Engineering de Cinematics (15),
  Events y Noche de Bodas (9 y 9), Forms de Joyería (8).

## 4. Las seis normas (D-571), hoy

| Norma | Hoy |
|---|---|
| Un trabajo antiguo no cambia | Casi todos los documentos llevan versión de formato, pero no con qué motor se hicieron. Edits sí conserva los trazos antiguos |
| Una sola cola | No |
| Pausar, cancelar y seguir | A trozos: Events, la nube, Cinematics y Render |
| Un fallo no cierra el programa | Aparte: exportar vídeo, Forms, escaneo, cálculo, visor. El resto, dentro |
| La IA puede usarlos todos | Los módulos sí (1 247 órdenes contadas sin los apagados de fábrica). De los 20 espacios, solo he visto órdenes en tres: Impresión 3D, Cinematics y Podcast |
| Un examen por motor | Hay pruebas y algunas medidas sueltas, no un examen común |

## 5. Orden propuesto

1. **Recursos:** mirar el equipo, una cola y seguir donde se quedó. Primero Vídeo y Fotografía.
2. **Archivos:** una sola forma de guardar y que todo lo enviado quede vinculado (D-560). Recorrido «negocio nuevo» (D-573).
3. **Color y Texto:** son pequeños y los notan todos. Cada cambio, con la misma imagen antes y después.
4. **IA en los espacios.**
5. **Quitar el fondo, escribir vídeo y DXF**, al tocar cada uno.

Regla: de uno en uno, y ninguno se da por unido hasta comprobar que el resultado sale igual.

## 6. Ideas añadidas (D-575), de un documento que trajo David

1. **Una puerta por motor.** Cada motor tiene una lista corta de lo que recibe y lo que devuelve; los módulos entran por ahí y nunca por la
   ventana de otro. Hoy hay 96 casos de módulo que usa una ventana de otro y 13 de motor que llama a una ventana. Una prueba cuenta los que
   quedan y no deja que suban; bajan al tocar cada motor.
2. **Cadenas de trabajo.** Un recorrido entero se guarda: diseño → prenda → foto → vídeo. Si cambia el principio, se dice qué pasos hay
   que rehacer y se rehacen al pedirlo. La cadena dice el orden; Recursos lo ejecuta. Se apoya en los enlaces (D-560), las recetas de Academy
   y los encargos de la IA por varios módulos: no es otro sistema.
3. **Tiempo y movimiento comunes.** Cinematics y Motion llevan cada uno sus fotogramas clave y su línea de tiempo, y Video la suya. Una
   sola cuenta del tiempo y de las curvas de movimiento para los tres, la música y los personajes. Núcleo de la base, no parte de
   Vídeo (corregido en D-576): también lo usan el 3D y los personajes. Las pantallas siguen siendo distintas.
4. **Geometría común.** La cuenta de curvas está en diez archivos. `sketch2d` y `vector_geom` son la referencia.
5. **Cubierta común de los documentos.** Cada módulo conserva su formato, pero todos dicen igual qué son, con qué versión del motor se
   hicieron, de qué dependen y quién depende de ellos. Es lo que hace falta para «un trabajo antiguo no cambia».
6. **Resultados patrón.** Por motor, unas entradas fijas inventadas con su resultado guardado: se comparan antes y después de unir. En
   Sonido y Música, además: tiempos exactos, sin cortes y misma canción al abrirla y al exportarla.
7. **Medir lo que se usa de verdad**, no solo lo que está escrito: al abrir y usar cada módulo con ejemplos inventados, en este equipo.

Descartado: partir Music en cinco módulos (en contra del encargo 28 y de D-546), dejar fuera el motor de Archivos y enlaces, poner Bodas,
Deporte o Retrato en Style (son de Photography), llamar a Motion «el editor de vídeo» (es Video › Montar), separar Color, Texto y
Recursos a la vez como motores y como servicios, y catorce documentos nuevos.

## 7. Los tres niveles (D-576)

| Nivel | Qué hay |
|---|---|
| 3. Lo que ve la persona | Entornos, módulos y espacios |
| 2. Motores que crean | Fotografía, Gráfico y vector, 3D, Vídeo, Música, Sonido y voz, Producción |
| 1. Base para todos | Recursos, Archivos y enlaces, Color, Texto, IA; y tres núcleos: **Geometría**, **Movimiento** y **Cadenas de trabajo** |

**Regla:** cada nivel usa los de abajo, nunca los de arriba. Entre motores del nivel 2, solo por su puerta. La IA maneja los de arriba por el
registro de acciones, sin depender de ellos. Hoy no se cumple del todo: Archivos llama a motores que crean en unos 60 sitios (Library
los necesita para leer documentos); lo correcto es que cada motor le diga cómo se leen los suyos.

Los núcleos son piezas pequeñas, no motores 13, 14 y 15: no tienen pantalla ni documento propio.
- **Geometría:** de `sketch2d` y `vector_geom`. Las operaciones de sólidos siguen en el 3D.
- **Movimiento:** tiempo, fotogramas clave, curvas de movimiento y esqueletos. Simular para que parezca real (Cinematics) y calcular para
  saber si aguanta (Engineering) comparten el tiempo, nunca los resultados ni los avisos.
- **Cadenas:** dice qué va detrás de qué y qué hay que rehacer; lo ejecuta Recursos.

Gráfico y vector sigue siendo un solo motor con dos puertas: separarlos del todo repetiría trazados, color y texto.
