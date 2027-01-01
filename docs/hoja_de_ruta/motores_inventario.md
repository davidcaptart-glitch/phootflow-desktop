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
