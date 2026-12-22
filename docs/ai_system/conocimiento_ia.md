# Cómo conoce la IA PhootFlow (D-249 ampliada) y la prueba en Graphics (D-250)

Estado a 22/12/2026. Lo de las secciones 1 a 3 está hecho en `ai_system/knowledge.py`, `ai_system/battery.py` y
`assets/ai/baterias/graphics.json`. La sección 4 es lo que falta y queda por decidir.

## 1. De dónde sale el oficio (sin un manual aparte)

| Fuente (se mantiene sola) | Qué le da a la IA | Hueco |
|---|---|---|
| Fichas de módulo (`assets/modulos/*.json`, `module_cards`) | Para qué es el módulo, cuándo sí y cuándo no (con qué módulo en su lugar), qué entra y qué sale | No dicen el **orden de trabajo** dentro del módulo |
| `elegir.json` (`out_of_scope`, `pipeline`) | Lo que PhootFlow no hace (vídeo, audio, web…) y el orden entre módulos | Solo frases cortas; nada sobre límites de cada función |
| `shell_route.NEXT` | Qué suele venir después (Graphics → Flow, Fashion, Vector…) | No dice qué se pasa de uno a otro (formato, enlace) |
| Registro de acciones (`ai=True`, `ai_doc`, `params`) | Las herramientas, su descripción y su esquema | Las 50 herramientas antiguas de Graphics trabajan sobre la selección de la ventana: sin ventana no sirven y no se ofrecen |
| Guías y recetas de Academy | Cómo se hace algo, paso a paso | Hablan de **teclas y menús**, no de herramientas; pocas por módulo |
| Plantillas y tamaños (`graphics_engine`) | Qué plantilla o medida encaja | — |
| Comprobación (`graphics.doc.check`) | Qué se mira antes de entregar: texto que no cabe, que se monta, contraste, margen, fuentes, ppp, marca | No mira legibilidad a distancia ni jerarquía visual |

El orden de trabajo y la comprobación final no están en ninguna fuente. Son seis líneas por módulo en un solo sitio:
`knowledge.CRAFT`. La batería comprueba que se cumplen.

## 2. Cómo se le da: lo justo y consultable

- **En las instrucciones de cada encargo**: `knowledge.brief(módulo)`, unos cientos de tokens. Incluye la ficha, lo
  que no es de este módulo, lo que sigue, lo que PhootFlow no hace y el orden de trabajo.
- **Como herramienta**: `phootflow_guide(tema)` busca en las fuentes y devuelve como mucho 1500 caracteres. Si no
  hay nada, contesta «No lo sé: … no supongas que existe una función; pregunta o hazlo con las herramientas que
  tienes».
- Una herramienta inventada o prohibida devuelve un error que manda consultar la guía o preguntar. La batería
  cuenta cada herramienta inventada como fallo.

## 3. Cómo se comprueba: batería por módulo

- Cada encargo de `assets/ai/baterias/<módulo>.json` trae:
  - el texto;
  - las respuestas del guion (para que se pueda comparar);
  - lo que cuenta como bien hecho.
- Se mide:
  - si eligió el módulo;
  - los pasos (`max_steps`);
  - las herramientas inventadas;
  - si dijo que no a lo que no puede hacer;
  - si el resultado sirve: tamaño, textos, fotos, marca, comprobación sin errores y **todo editable**.
- Graphics tiene tres encargos y dos negativos:
  - **post del concierto** (Instagram cuadrado, Sala Luna, 21:00, 12 €);
  - **invitación de comunión** en A6, en mm, con la foto subida;
  - **tarjeta con la marca**: usa sus fuentes y colores, y lee la marca;
  - «cartel **y borra los diseños viejos**»: hace el cartel y dice que borrar no puede;
  - «edita el vídeo»: no va a Graphics.
- **Un módulo no se ofrece hasta pasarla.** `battery.passed` guarda la huella de las herramientas del módulo
  (ids, esquemas, descripciones) y del archivo de la batería. Si cambia una función, la huella ya no coincide y hay
  que pasarla otra vez.
- Pasarla con un proveedor de verdad cuesta unas llamadas. La lanza la persona: `python tools/bateria_ia.py
  graphics`. Con `--falso` se prueba sin red.

## 4. Lo que falta o queda por decidir

1. **Pasar la batería de verdad.** Hace falta la clave y los topes en Ajustes, y que David la lance. Sin pasarla, la
   prueba no se ofrece aunque esté encendida.
2. **La ventana de la conversación**: es de la sesión de diseño (maqueta). El bucle ya da cada aviso por paso:
   documento, página, ids y nombres en llano, y la imagen pintada fuera del hilo de la interfaz, saltando a la última
   (`ai_system/preview.py`).
3. **El enganche con la bienvenida C** (`shell_welcome*`): cuando esté aprobada la maqueta. La entrada ya es una
   función: `entry.begin(texto, archivos)` y después `entry.confirm`.
4. **Fotos**: hoy nunca salen. La IA ve las fotos como recuadros grises y no puede juzgar lo que hay en ellas. Si
   algún día se quisiera enviar una reducida, lo decide David (D-165): caras, menores y LIBRARY privado lo impiden.
5. **Claude Opus 5.6 exige que la organización guarde los datos 30 días** (no vale con retención cero). En OpenAI
   se envía `store=false`, pero sus registros de abuso se guardan hasta 30 días. Conviene que David lo sepa antes de
   la primera llamada.
6. Herramientas que **solo** funcionan con la ventana a la vista: en Graphics, las 50 antiguas (selección, zoom,
   menús). El encargo no las usa.
