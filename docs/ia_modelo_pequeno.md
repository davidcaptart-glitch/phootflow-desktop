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
