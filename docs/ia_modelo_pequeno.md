# El modelo pequeño en el PC: por qué falla y qué se hace (29-12-2026)

Qwen3.5-4B con el LoRA de Kaggle (uso personal, D-361/D-362), servido por llama.cpp en el PC. Solo Kaggle gratis y el
PC de David: nada alquilado ni de pago. Los ejemplos son inventados o los genera nuestro código; nunca son respuestas
de otra IA (D-178).

## 1 · Tanda v8 de Kaggle (28-12)
- Partió de Qwen sin afinar, no de la v6. El cuaderno no encontró `estado/registro.json` en la entrada del propio
  cuaderno (sí encontró los del dataset). Arreglado en el generador del cuaderno: busca siguiendo enlaces y, en modo
  día, si no hay estado lo dice en `problems`.
- Sobre los 40 turnos de siempre: 0,83, frente al 0,8167 de la v6 (+0,013, dentro del ruido). Sobre los 120 nuevos:
  0,6689 → 0,7994, con una mejora clara frente a su punto de partida.
- En el PC, aparte, como `lora-v8-2026-12-28-f16.gguf`; `mejor-lora-f16.gguf` no cambia. Cuál es mejor lo dirá el
  examen del PC.

## 2 · Los 42 encargos que no valen (examen de Graphics del 25-12)
4B + LoRA: 4 útiles de 46, 34 acabados, 181 llamadas mal hechas. `python tools/causas_examen.py` da la tabla
(principal = la primera que encaja; lo que impide terminar va primero).

| causa | principal | sale en | única |
|---|---|---|---|
| herramientas mal llamadas: se rinde sin diseño | 1 | 1 | 1 |
| fuente no instalada: no le deja terminar | 5 | 5 | 1 |
| queda texto de ejemplo de la plantilla | 6 | 9 | 1 |
| medida o soporte equivocado | 9 | 10 | 3 |
| menos páginas de las pedidas | 0 | 2 | 0 |
| falta algún dato pedido | 17 | 32 | 12 |
| no usa la marca | 0 | 1 | 0 |
| no dice lo que no puede hacer o lo pedido aparte | 0 | 2 | 0 |
| pasa del tope de pasos | 0 | 1 | 0 |
| más de 2 avisos (sin eso valdría) | 4 | 7 | 4 |

- **Lo que más pesa son los datos:** en 32 de los 42 falta algún dato pedido, y en 12 es lo único que falla. Son
  fechas, nombres y precios que el modelo no copia, o que copia en un texto que luego oculta.
- **Los 12 parados** se quedaron sin poder terminar: 5 por una fuente que no está en el equipo, 6 por texto de ejemplo
  de la plantilla sin cambiar y 1 por llamadas mal hechas, que lo dejaron sin diseño.
- **Las 181 llamadas mal hechas** se reparten así: 103 en los acabados y 78 en los parados. Por encargo: 5 sin
  ninguna, 19 con 1–3, 18 con 4–6 y 4 con 7 o más. El informe del 25-12 no guarda de qué tipo fue cada una; desde
  383a6ca la batería guarda la conversación de cada encargo.
- **Medida:** 10 encargos acaban con la medida o el soporte equivocado, 5 de ellos vagos («cartel», «post»): el modelo
  pregunta, le contestan y elige el contrario.

Arreglado desde entonces, **sin medir todavía** (el examen está parado desde el 25-12):
- fuentes: 454bc00, la lista de fuentes con sus estilos y plantillas con una fuente instalada;
- texto de ejemplo: 65f83a7 y f69f6a3, `hide_examples` y la salida del bucle con `_safe_repair`;
- datos: 75f234c, la ayuda de datos literales;
- medida: 3694b3e, la medida pedida la resuelve el programa.

## 3 · Llamadas obligadas por el esquema (30f14db)

**No lo estaban.** El 4B en llama-server con `--jinja` y `tool_choice=required` no cumple el esquema de cada
herramienta. Probado en el PC: aceptó `role="subtitulo"` fuera de la lista, contestó con texto en vez de llamada y
escribió argumentos que no eran JSON. Además, el servidor rechaza juntar herramientas y una gramática propia:
«Cannot use custom grammar constraints with tools».

**Ahora sí lo están**, con un camino que deja la gramática como el texto de siempre:
- `ai_system/tool_grammar.py` escribe una gramática GBNF con el formato `<tool_call>` de Qwen 3.5. Solo deja nombrar
  herramientas y parámetros que existen. Cada valor va con su tipo: lista cerrada, número, entero, sí/no, texto o JSON.
  Antes de la llamada se admiten como mucho 160 letras de texto libre; sin ese tope, 2 de 8 pruebas se enrollaron
  hasta el máximo de tokens sin llamar a nada.
- `Local` pide el texto exacto del encargo a `/apply-template` (con sus herramientas) y genera con `/completion` y
  esa gramática.
- Con imágenes, si el servidor no puede o si se pasa `--sin-gramatica`, va por el camino de antes.

Con la gramática no hubo ni un valor fuera de su lista ni de otro tipo. Lo único que queda es un parámetro obligatorio
que falta; eso lo frena `_small_refuse`, como antes.

En 3 encargos de prueba (`flyer-taller`, `menu-dia`, `post-cafe`), los 85 turnos fueron por la gramática y ninguno
por el camino de antes. Medida en el examen entero, con y sin gramática: §5.

## 4 · Un paso grande en Graphics (6f7176b)

En el paso de rellenar, el modelo pequeño tenía que encadenar varias llamadas: `templates.slots`, `page.fill` (con «-»
para lo que no va), `hide_examples` y `add_text` con coordenadas. Ahí se perdían datos y quedaba texto de ejemplo.
Ahora el primer paso es **`graphics.page.write`** (title, lines: una línea por dato):
- el título va al hueco de título;
- cada línea va a los huecos que siguen, en orden de lectura;
- lo que sobra se junta en el último hueco, que crece hacia abajo sin montarse en lo de debajo y baja la letra lo justo;
- los textos de ejemplo que no se usan se ocultan (siguen en Capas);
- sin huecos de texto, crea un texto nuevo bajo el título.

En 20 plantillas, con un título y 5 datos, 16 quedan sin ningún error de comprobación. Las otras 4 son plantillas con
textos especiales que tampoco arregla `page.fill`; los avisos que quedan los arregla el paso siguiente, como siempre.
Los modelos grandes la tienen como una herramienta más y no pierden ninguna.
**La LoRA nunca la ha visto:** el profesor (`teacher.py`) aún enseña el camino largo. Pasarlo a `page.write` es lo
siguiente para la tanda de Kaggle.

## 5 · Examen con y sin gramática

Examen de Graphics (46 encargos), el 4B con `mejor-lora`, código de 6f7176b, 29-12:

| | 25-12 | con gramática | sin gramática |
|---|---|---|---|
| utilizables | 4 | **21** | **21** |
| terminados | 34 | 36 | 36 |
| llamadas mal hechas | 181 | 308 | 327 |
| encargos sin ninguna mal hecha | 5 | 5 | 1 |
| pasos por encargo | 13,4 | 15,5 | 13,9 |
| tiempo total | 2 845 s | 3 996 s | 3 046 s |
| usan `page.write` | — | 21 encargos (21 veces) | 29 encargos (72 veces) |

- **De 4 a 21, pero no por una sola cosa.** Desde el 25-12 cambiaron también las herramientas:
  - `graphics.page.write` en el paso de rellenar;
  - las fuentes, con 454bc00;
  - el texto de ejemplo, con 65f83a7 y f69f6a3;
  - los datos literales, con 75f234c;
  - la medida, con 3694b3e.

  La subida es de todo junto. No es un examen con las mismas herramientas que el del 25-12.
- **La gramática no cambia los utilizables:** 21 y 21, pero no son los mismos.
  - 14 valen en las dos pasadas.
  - 7 valen solo con gramática: story-rebajas, youtube-mini, linkedin-oferta, banner-web, dos-idiomas,
    tres-formatos y ex-pinterest-receta.
  - 7 valen solo sin ella: certificado, vago-cumple, vago-oferta, roll-up, pide-borrar, ex-medida-propia y
    ex-pide-imprimir.

  Con 46 encargos, eso es ruido.
- **Lo que sí cambia con la gramática:**
  - hay más encargos limpios (5 en vez de 1);
  - hay algo menos de llamadas mal hechas (308 en vez de 327);
  - tarda un 31 % más.

  Esas llamadas ya no son de esquema: preguntas de más, parámetros obligatorios que faltan y errores de la
  herramienta.
- **Lo que queda en la pasada con gramática** (`tools/causas_examen.py`):
  - falta algún dato pedido en 11 encargos, en 3 como única causa;
  - más de 2 avisos en 6, en 5 como única causa;
  - medida o soporte equivocado en 4;
  - se rinde sin diseño por llamadas mal hechas en 2;
  - 10 parados.
- **LoRA v8 con gramática** (tercera pasada, mismo código):

  | | v8 | mejor (v6) |
  |---|---|---|
  | utilizables | 19 | 21 |
  | terminados | 38 | 36 |
  | llamadas mal hechas | 246 | 308 |
  | encargos limpios | 7 | 5 |
  | pasos por encargo | 12,3 | 15,5 |
  | tiempo total | 3 147 s | 3 996 s |

  14 valen con las dos LoRA, 5 solo con v8 y 7 solo con la mejor. 19 contra 21 es ruido con 46 encargos.
  v8 se equivoca menos y es más rápida, pero no da más encargos que valgan. Se queda `mejor-lora`; v8 sigue guardada
  aparte.
- **Decisión pendiente:** dejar la gramática encendida. Cuesta un 31 % más de tiempo, no quita utilizables y deja
  encargos más limpios, que es lo que sirve para la práctica de noche (§6). Para medir de verdad hacen falta más
  pasadas; las que hay no lo deciden.

## 6 · Práctica de noche en el PC (4430b2e)

`python tools/practicar_ia.py --modelo … --lora … --horas 7`, con `ai_system/train/practice.py`:
- por cada encargo inventado de Graphics (los mismos filtros que los ejemplos de Kaggle), el modelo del PC lo intenta
  hasta 3 veces por el encargo de verdad, y PhootFlow lo puntúa: utilizable para el examen y sin llamadas mal hechas;
- se guarda el primer intento bueno, marcado `source = "propio"`;
- si no sale ninguno, se guarda el recorrido del profesor de PhootFlow sobre la misma petición, marcado
  `source = "profesor"`.

Nunca entran respuestas de otra IA. Tampoco entra nada del examen ni parecido (su huella no cambia: `test_ai_exam`
pasa), nada del juego apartado ni de días anteriores, ni nada con rutas del equipo. Lo practicado va a
`ia/kaggle/practica/<día>/`, no a `subir/`: juntarlo con los ejemplos de Kaggle lo decide David.

**Cuántos caben en una noche.** Un encargo del examen tarda 62 s de media; los que se atascan, hasta 340 s. Con 3
intentos, en 7 horas caben:

| sale bien | encargos por noche |
|---|---|
| 10 % | ≈ 150 |
| 15 % | ≈ 157 |
| 30 % | ≈ 185 |

Hoy sale bien ≈ 10 % (5 de 46 sin ninguna llamada mal hecha). Por eso casi todo lo de la primera noche sería del
profesor y solo unos 15–20 encargos «propios». Tienen más valor que su número: enseñan cómo lo hace el propio modelo
cuando acierta (lo que en RL se llama *rejection sampling* o *expert iteration*). Con el PC ocupado no se puede pasar
el examen ni otra batería.

## 7 · Aprendizaje por refuerzo, sobre el papel

No se ha descargado ni instalado nada. Las cifras de memoria y tiempo son estimaciones y hay que comprobarlas antes de
gastar una tanda.

**TRL (GRPO) en la T4 de Kaggle.** TRL es la biblioteca de Hugging Face (`pip install trl`, PyPI, unos MB). Su
`GRPOTrainer` aprende de varias respuestas a la misma pregunta, puntuadas por una función nuestra. Unsloth, que ya usa
el cuaderno, trae GRPO preparado y tiene ejemplos con modelos de 4B en una T4 de 16 GB.
- **Qué cabe.** El modelo en 4 bits ocupa unos 3 GB, más la LoRA. Con prompts de unos 3 500 tokens (6 500 como mucho)
  y 4 respuestas por pregunta, la memoria va justa, pero cabe.
- **Qué falla en la T4.** No tiene bf16 ni FlashAttention 2, así que va en fp16 y más despacio. La generación rápida
  con vLLM (`pip install vllm`, PyPI, ≈ 400 MB con sus dependencias) puede no soportar aún la arquitectura de
  Qwen 3.5 en la versión que funcione en Kaggle: comprobarlo antes.
- **Qué se puede hacer: RL de un turno.** De cada turno de los ejemplos que ya tenemos, el modelo escribe la siguiente
  llamada y la nota sale sin abrir PhootFlow:
  - +1 si la gramática y el esquema la aceptan;
  - más nota si el motor de Graphics la acepta (cuesta milisegundos en Kaggle, sin ventana);
  - más nota si coincide con lo que hizo el profesor o mete los datos de la petición.

  Estimación: unos 300 turnos por hora, así que una tanda de 3 h ronda los 900 turnos.
- **Qué no conviene aún: RL del encargo entero.** Haría falta todo el bucle de PhootFlow dentro de Kaggle y unos 60 s
  por intento. En la T4 sería demasiado lento.

**Recomendación:** primero la práctica de noche (§6) y la tanda con `page.write`. GRPO de un turno, cuando las
llamadas mal hechas sean ya la minoría de los fallos; hoy la gramática ya quita buena parte de lo que GRPO enseñaría.

**GEPA, más adelante.** No entrena pesos: mejora los textos de ayuda (HINT de cada paso) probando variantes contra el
examen. Va en DSPy o en el paquete `gepa` (PyPI). Para reescribir los textos necesita un modelo que reflexione; tendría
que ser el nuestro, porque usar otra IA iría contra D-178. Y se mediría contra el examen, así que hay que apartar un
juego propio para no gastar su huella.

**ART, no por ahora.** El Agent Reinforcement Trainer de OpenPipe (GitHub `OpenPipe/ART`, PyPI `openpipe-art`) hace
RL de encargos enteros. Pide una GPU más grande o su servicio de pago, y esta noche solo vale Kaggle gratis y el PC.

## 8 · Lo que falla en las tres pasadas y qué ejemplos necesita el próximo Kaggle

Se juntan las tres pasadas del 29-12 (con gramática, sin ella y v8 con gramática). **16 encargos no valen en
ninguna de las tres.** Por orden, las causas que más encargos salvarían:

| # | causa | encargos (de los 16) | de qué es |
|---|---|---|---|
| 1 | **falta un dato pedido**: «9», «20», «6 de junio», «setas», «Kiwi», «Óliver», «huerto» | 11 (6 en las tres) | entrenamiento |
| 2 | **medida equivocada en lo vago**: no pregunta para qué es y deja Instagram cuadrado | 6 (vago-mercadillo, vago-clases, vago-boda, ex-vago-perro, ex-vago-jubilacion, ex-vago-podcast) | receta y entrenamiento |
| 3 | **se para sin poder arreglarlo**: error que el modelo no puede quitar, o pocas páginas | 5 (cartel-y-post, varias-paginas, ex-tres-paginas, ex-faltas-cartel, datos-cruzados) | herramienta |

Lo demás sale una o dos veces cada cosa: no usa la marca (marca-cafe), no dice lo que no puede hacer (ex-pide-video)
y una pide para móvil y no lo dice (a4-para-movil).

**Arreglado ya en la herramienta (dc94be5), sin medir:**
- El fondo y el oscurecido que pinta PhootFlow ya no dan error de resolución en carteles grandes. Paraba cartel-y-post
  en las tres pasadas y ex-faltas-cartel en una.
- La comprobación cuenta las páginas pedidas («dos páginas», «tres diapositivas») y da el error con su arreglo
  (`graphics.page.add`). Es lo de varias-paginas y ex-tres-paginas.

**Por qué faltan los datos.** En los encargos vagos, el dato llega en la respuesta a una pregunta, no en la petición.
El generador de ejemplos (`requests.make`) no lo hace nunca: en lo vago la respuesta solo dice el uso. Y el profesor
mete todo en un solo texto con `page.fill`/`add_text`; nunca usa `page.write`.

**Ejemplos nuevos que necesita el próximo Kaggle** (todo inventado por código, nada parecido al examen):
1. **El profesor con `graphics.page.write`**: el título y *una línea por dato*, tal cual. Tiene que salir en todos los
   encargos con plantilla. Es lo que la LoRA no ha visto nunca.
2. **Datos que llegan en la respuesta**: en lo vago, la respuesta trae el uso *y* uno o dos datos («para la puerta
   del colegio; son 9 euros»). El profesor los copia en `page.write`, y antes en el resumen del encargo (`brief`).
3. **Preguntar la medida en lo vago**, en vez de elegir: sin uso dicho, la primera llamada es la pregunta, y la
   medida elegida es la de la respuesta, nunca Instagram por defecto. La mitad con respuestas de papel (puerta,
   escaparate, buzón) y la otra mitad de pantalla.
4. **Varias páginas** («de dos páginas», «tres diapositivas»): `page.add` y un `page.write` por página con lo suyo.
   Hoy el generador no las hace.
5. **Arreglar con el `fix` de cada aviso**: después de `doc.check`, llamar a la herramienta que trae el aviso
   (`el.hide`, `page.add`) en vez de volver a `finish`. En el examen, el modelo repetía `finish` hasta 6 veces con
   el mismo error.
6. **Lo que no puede hacer** (vídeo, enviar, imprimir): decirlo en el resumen del final y hacer el resto. Ya existe
   (`no-puede`), con poco peso: subirlo a 0,25.

Cantidad: los 40 de cada día, con la mitad de esos tipos (`focus`). Antes de subir, comprobar que la huella del examen
no cambia (`test_ai_exam`) y que nada se parece a sus encargos (`exam.too_close`). La práctica de noche (§6) se queda
para la noche que viene.

**Hecho el 29-12 (4587046):**
- `subir-2026-12-29.zip` lleva 48 encargos y 449 turnos: 6 con un dato en la respuesta, 8 vagos, 4 de varias páginas
  y 11 con algo que no puede hacer. Todos los de Graphics usan `page.write`.
- `graphics.page.add` entra en el paso de rellenar del modelo pequeño: no lo tenía.
- Si `finish` dice que falta un dato, el profesor lo añade.
- Pasos para lanzarlo y qué nota decide: `kaggle_29-12.md` de las notas de coordinación. Parte de la v6.

## 9 · Tanda v9 de Kaggle (29-12) y lo que falla todavía

- Kaggle, versión 389877115: 200 min, 614 ejemplos, 77 vueltas. Nota de los 120 apartados 0,7994 → 0,8356; los 40
  de siempre 0,83 → 0,8383. Se queda (`kept`), pero **la diferencia no es clara**: 0,036 con un margen del 95 % de
  0,040 (19 encargos mejoran, 4 empeoran).
- `lora-v9-2026-12-29-f16.gguf` en `%APPDATA%\PhootFlow\ia\kaggle\modelo\`: 42 485 440 bytes, GGUF v3, 256 tensores,
  SHA-256 `f6a9efa2…c81089ef` (en `lora-v9.sha.txt`). Distinto de la v6 (`mejor-lora-f16.gguf`, que sigue ahí) y de
  la v8. Apuntado en el registro con `ciclo_ia.py apuntar`.

**Fallos de los 120 apartados, después (39 fallos):** 16 eligen otra plantilla en `templates.slots`, 6 miran otra
plantilla o crean el documento antes que el profesor, 5 cambian la plantilla o el fondo en `doc.new`, 5 ponen el
relleno en otro orden de huecos, 2 ocultan un texto en vez de cambiar la letra, 2 comprueban en vez de acabar y **1**
falla en las medidas de `add_text` (antes de la v9 eran 12: lo de las medidas ya está casi resuelto).

**Por qué falla la plantilla:** el profesor no elige con una regla. Mira hasta tres plantillas **al azar** entre las
de la medida pedida (`teacher._start`: `rng.shuffle`). Los 1 090 encargos de entrenamiento llevan 8 671 llamadas a
`templates.slots` y 1 603 a `doc.new` con una plantilla que el modelo no puede adivinar. No es que aprenda mal: no hay
nada que aprender.

**Propuesta 1, el corrector (sin cambiarlo antes de medir con el de siempre):** dar por buena en `templates.slots`
una plantilla que existe y es de la medida pedida (o cualquiera, si la medida no tiene). Con los fallos de la v9: 13
de los 16 pasan; la nota sube 0,043 **antes y después por igual** (0,7994 → 0,843; 0,8356 → 0,879), así que no
cambia qué versión gana, pero quita ruido y la comparación tendría más opciones de salir clara. Para «mirar otra /
crear ya» y la plantilla de `doc.new` haría falta mirar la conversación (qué plantillas ya vio y si tenían fotos): se
puede, pero lo dejaría para después de la propuesta 2.

**Propuesta 2, los ejemplos:** que el profesor elija con una regla que el modelo ve: las plantillas de la medida en
el orden de la lista (o la que más se parece a la petición por grupo y nombre) y la primera sin fotos. Entonces sí
hay que **rehacer los ejemplos que nombran plantillas** (todos los de Graphics: son de código, se rehacen en el PC sin
GPU) y el apartado con la misma regla. La nota de la próxima tanda no se compara con las de antes, pero el cuaderno
mide antes y después sobre el mismo apartado, así que la decisión de quedarse sigue valiendo. Ninguna plantilla que
nombran los ejemplos ha desaparecido ni ha cambiado de medida.

**Las 197 plantillas:** en este árbol `graphics.templates.list` da 56 (los ejemplos viejos, 48; los del 29-12, 56).
Si llegan a 197, la lista sola pasaría de ≈7 200 a ≈25 000 caracteres y ningún encargo cabría. Antes de que lleguen,
`templates.list` debería admitir la medida y devolver solo las suyas.

**Subir el largo:** no se puede en lo gratuito. La prueba del 25-12 ya lo midió: en las dos T4 cabe hasta 4 864, y
6 144 no (pico 11,6 GB de 14,6 a 4 864). Lo que compensa es acortar los encargos: la respuesta de
`templates.list` es el 56 % de los caracteres de la conversación (mediana 7 184 de 13 085; 2 879 son la lista de
medidas). Con solo las plantillas de la medida y sin la lista de medidas, casi todos cabrían enteros en 4 864.
Esto cambia una herramienta: se haría después del examen de la v9 y entraría en los ejemplos rehechos.

**Esta noche:** `noche_29-30.ps1` en las notas de coordinación (carpeta `kaggle`): comprueba la huella de la v9,
pasa el examen de Graphics (≈65 min; pasa con más de 21/46, de 19 a 23 es lo mismo) y luego la práctica de 7 h
(≈150 encargos). `-SinExamen` = solo la práctica.

## 10 · Plantillas que se ven, ejemplos rehechos y el corrector con dos notas (29-12, tarde)

**El interruptor** (`graphics_ai_templates`, variable `PHOOTFLOW_IA_PLANTILLAS=1`; apagado por defecto: el examen de
esta noche va con la herramienta de siempre):
- `graphics.templates.list` pide la medida (`size`) y de qué va (`query`) y da como mucho 10 de esa medida, con
  cuántos marcos de foto lleva cada una (`photos`): primero las que más palabras de `query` tienen (nombre, grupo,
  oficio y etiquetas), luego las que no llevan fotos, luego por nombre. Sin la lista de medidas.
- Entran las 197 del catálogo de «Mis plantillas». Por qué daba 56: la IA solo miraba `G.TEMPLATES` (las de
  `graphics_templates`, funciones); las de `template_kit` viven aparte, como datos, en
  `assets/graphics/plantillas/*.json` (20 + 27 + 78 + 72), y solo las leía la ventana de «Mis plantillas». Su
  medida se deduce del tamaño (187 son «Instagram vertical 4:5»). `templates.slots`, `doc.new` y `use_template`
  las montan con `G.reflow`; los nombres que chocan llevan el oficio detrás.
- El profesor: `templates.list` con el título del encargo como `query`, la primera con `photos` 0, sus huecos y
  `doc.new`; si ninguna, de cero. Lo puede ver y aprender.
- Rellenar va sin `page.fill`, `templates.slots`, `doc.read` y `page.hide_examples` (`FILL_BY_SIZE_DROP`): con
  `page.write` no se usan y sus esquemas son ≈ 1 300 caracteres en cada encargo.
- `graphics_ai_templates.set_on` lo cambia en marcha (vuelve a registrar `graphics.templates.list`).

**Cuántos caben enteros en 4 864 tokens** (los caracteres de cada encargo entero, con la proporción que da los 388
de 545 que midió Kaggle en la v9):

| ejemplos de Graphics | caben enteros |
|---|---|
| los de antes (24 al 29-12) | 387 de 545 (71 %) |
| rehechos, solo con la lista nueva | 182 de 450 (40 %) |
| rehechos, con la lista nueva y rellenar sin lo que sobra | 370–392 de 450 (82–87 %) |

La lista larga no era lo que no cabía: en la conversación solo va entera justo después de pedirla, luego va
recortada. Lo que creció desde el 25-12 son las herramientas de rellenar (`page.write`, `page.add` y
`page.hide_examples`) y la pista del paso: ≈ 420 tokens en cada encargo, con la mediana justo en el límite. Sin las
de rellenar que sobran, la mediana baja de 4 708 a 4 350. El rango sale de dos cuentas: con la proporción de Kaggle
(3,09 caracteres por token) y con la de `simular_trozos.py` (3,00, la prudente). FLOW y VECTOR siguen sin caber
enteros (0 de 103): van por trozos, como hasta ahora. El apartado nuevo: 26 de 40 enteros.

**Ejemplos rehechos** (`tools/rehacer_ejemplos_ia.py`): lo de antes, entero, en `subir-antes-2026-12-29/`. Nuevo
apartado de 40 encargos y 450 de Graphics en `entrenar-rehecho-2026-12-29.jsonl`; de los archivos de antes quedan
solo los de FLOW (61) y VECTOR (42), con su nombre, para que Kaggle los cuente como vistos. La nota de la próxima
tanda no se compara con las anteriores (otro apartado), pero el cuaderno mide antes y después sobre el mismo.

**El corrector con dos notas** (`crear_cuaderno.py`, en las notas de coordinación; copia de la v9 en
`crear_cuaderno.v9.bak.py`): además de `score`, cada medida da `score_eq` (y `score_eq_40`, `scores_eq`,
`plantilla_equivalente`): una plantilla de la última lista que vio, de la misma medida que la esperada y, si la lista
dice cuántas fotos lleva, con las mismas, vale como la esperada (en `doc.new`, lo demás se corrige igual).
`comparacion_eq` y `antes_eq`/`despues_eq` en «decidido» son solo para mirar: **quedarse o no sigue con `score`**.

## 11 · Preguntar antes de empezar, la ayuda de la mascota y uno o varios aprendizajes (30-12)

**Examen de la v9 (con gramática, interruptor apagado): 29 de 46, antes 21; llamadas mal, de 308 a 59.** De los 17
que fallan, **6 son por no preguntar** (`vago-cumple`, `vago-mercadillo`, `vago-boda`, `vago-presentacion`,
`ex-vago-perro`, `ex-vago-podcast`: 0 preguntas). Al no preguntar, además, se queda sin la medida y sin el dato que
traía la respuesta: en 4 de esos 6 la medida es equivocada y en 4 falta un dato. Un séptimo, `ex-vago-jubilacion`,
pregunta pero no usa la respuesta para la medida. El resto: 3 no dicen lo que no se puede hacer (`a4-para-movil`,
`cartel-y-post`, `ex-pide-imprimir`), 4 por datos que sí estaban en la petición (`datos-cruzados`, `ex-cv`,
`ex-pide-video`, `ex-tres-paginas`), 1 sin la marca y 2 parados.

**Preguntar o no** (`requests.Spec.ask`, `_date_missing`, `_use_said`; el profesor en `teacher._brief`):
- *falta-dato*: nombra la pieza y el título, pero no la fecha. El profesor la pregunta («¿Qué día es y a qué
  hora?»), la respuesta la trae y el caso exige que salga (`asked_min` 1, `strict`).
- *sin-preguntar*: no nombra la pieza, pero dice dónde se usará («va en las historias», «lo dejaré en el
  mostrador»). La medida sale de ahí y **no** se pregunta (`asked_max` 0).
- Lo vago de siempre sigue preguntando. Nada se parece al apartado ni al examen (`avoid`, `too_close`).
- `tools/ejemplos_preguntar_ayuda.py` los escribe en `kaggle\proximos\`, no en `subir\`. Hechos el 30-12: 120
  encargos (23 con la fecha que falta, 22 que no tienen que preguntar, 33 vagos de siempre); 3 descartados por el
  propio profesor.

**Ayuda de la mascota (D-538)** (`ai_system/train/help_teacher.py`):
- El profesor es `assistant_help.ask`: registro de acciones, recetas y guías de Academy y fichas de módulo, con una
  carpeta de Academy vacía (solo lo incluido).
- El modelo llama a `phootflow_help` (lo preguntado, dicho como lo llama PhootFlow, y el módulo abierto) y contesta
  solo con lo que devuelve: la frase, los pasos numerados, las dudas como opciones y «Hazlo» si se puede.
- 886 cosas que el profesor encuentra por su nombre (780 acciones, 97 guías, 9 recetas). Las preguntas se dicen como
  lo diría la gente («copiar» por «duplicar», «voltear» por «reflejar»), con alguna falta.
- 1 de cada 6 son funciones que PhootFlow no tiene: la respuesta es «no lo sé». Se comprueba que el profesor de
  verdad no las encuentra (`tests/test_ai_train_preguntar.py`).
- Hechas el 30-12: 600 para aprender (510 que sabe, 69 «no lo sé», 21 con dudas) en `ayuda-entrenar-2026-12-30.jsonl`.
- Juego apartado propio (`ayuda-apartado.jsonl`, 80: 69, 10 y 1): lo elige la huella del nombre, así que nunca se cruza con lo
  de aprender aunque se rehaga.
- Se mide con `phootflow_help` bien llamada (lo devuelto es lo esperado) y con la respuesta que no añade nada fuera
  de lo devuelto, sobre todo en «no lo sé».
- **Hueco:** la mascota aún no llama a ninguna IA (`assistant_help` contesta solo). Falta el enganche, y la
  herramienta `phootflow_help` es una propuesta.

### Propuesta: ¿un aprendizaje o uno por oficio?

Tres oficios sobre el mismo Qwen3.5-4B: diseñar en Graphics; la ayuda de la mascota; FLOW y VECTOR. Este último no
cabe entero en 4 864 tokens (0 de 103) y va por trozos.

| | **Uno para todo** | **Uno por oficio** (adaptadores sobre la misma base) |
|---|---|---|
| Kaggle | Una tanda de ≈ 3,5 h por ronda. El presupuesto se reparte entre oficios y la ayuda (cortas, ≈ 0,4 K tokens) apenas gasta. | ≈ 3,5 h por oficio y ronda: 2–3 veces más. Con 30 h a la semana (≈ 10 h 12 min gastadas con la de hoy) caben ≈ 5 tandas más esta semana. |
| Disco | 42 MB | 42 MB por oficio (≈ 130 MB los tres). La base, 4,5 GB, es una sola. |
| Cambiar en el PC | Nada | `llama-server` puede cargar varios adaptadores y elegir uno por petición. Si nuestra versión no lo hace, reiniciar con otro `--lora` son ≈ 20–40 s. **Sin probar aquí.** |
| Riesgo | Lo que se aprende de un oficio empeora otro (ya se vio: más Graphics, FLOW igual). Cada tanda hay que medirla en todos. | Cada uno se mide y se queda o no por su cuenta; uno malo no tumba a los otros. |
| Cómo se mide | Una nota por oficio en el mismo informe. Se queda solo si ninguna baja más que el margen. | Graphics: el examen congelado (46) y su apartado. Ayuda: su apartado de 80. FLOW/VECTOR: su apartado y su examen cuando lo haya. |

**Recomendación: dos, no tres.**
- **Graphics + FLOW + VECTOR juntos.** Comparten herramientas de diseño y la forma de trabajar (ficha, ideas,
  plantilla, rellenar, comprobar). Hoy van juntos, y separarlos triplica el gasto sin saber si ayuda.
- **La ayuda de la mascota, aparte.** Es otra cosa: una pregunta, una consulta y una respuesta corta. Va siempre
  encendido en Híbrido, mientras que diseñar es solo a veces. Si cambia algo del programa, se rehace en una tanda
  corta (≈ 1 h; sus ejemplos son ≈ 10 veces más cortos) sin tocar el de diseñar.
- Antes de decidir, probar en el PC si `llama-server` cambia de adaptador por petición. Si no lo hace, uno para todo
  con una nota por oficio sigue siendo razonable.

## 12 · Examen de la v10 en el PC (30-12)

Examen congelado de Graphics, 46 encargos con gramática. La misma v9 de referencia y el mismo programa.

| | utilizables | llamadas mal | terminados | por no preguntar | falta un dato | parados |
|---|---|---|---|---|---|---|
| v9, interruptor apagado | 29 | 59 | 44 | 6 | 7 | 2 |
| v10, interruptor apagado | **22** | 31 | 45 | 3 | 9 | 1 |
| v10, interruptor encendido | **31** | 26 | 42 | **0** | 4 | 4 |

- **Con el interruptor encendido**, como aprendió, la v10 gana 6 a la v9 y pierde 4.
  - Gana: vago-cumple, vago-mercadillo, vago-presentacion, ex-medida-propia, ex-pide-imprimir, ex-muchos-datos.
  - Pierde: cartel-a3-cerrado, que pasa de 30 pasos y se para; flyer-taller y vago-oferta, que dejan fuera un dato;
    ex-faltas-cartel, con un texto que se sale.
  - **31 contra 29 cabe en el ruido** (±2: de 19 a 23 contaba como igual).
  - Lo que sí cambia: ya no falla ninguno por no preguntar (de 6 a 0) y las llamadas mal bajan de 59 a 26.
  - Ahora pregunta, pero en 4 vagos no usa la respuesta para la medida: vago-boda, ex-vago-perro, ex-vago-jubilacion
    y ex-vago-podcast. Por ejemplo, sale un 4:5 de Instagram cuando se pedía un flyer.
- **Con el interruptor apagado, la v10 empeora claramente** (22 contra 29).
  - Aprendió con la lista por medida y el rellenar corto, y con las herramientas de antes escribe mal en
    `page.write`. En flyer-taller pone el título «sábado 14» y una sola línea «10:00».
  - Es decir: la v10 solo vale con `PHOOTFLOW_IA_PLANTILLAS=1`.
- La subida de Kaggle (0,8933 → 0,9094 con el apartado nuevo; 40: 0,8883 → 0,8900) también es pequeña.
- El tiempo no cuenta: el PC estaba ocupado (2 950 s encendido contra 2 625 s de la v9).
- **No se ha cambiado el modelo que usa PhootFlow** ni se ha lanzado nada. Si se queda la v10, tiene que ir con el
  interruptor encendido.
- Lo siguiente, para la próxima tanda:
  - ejemplos de usar la respuesta para la medida en lo vago;
  - los datos que se quedan fuera (los 120 de preguntar de `proximos\` ya exigen que salga la fecha).
