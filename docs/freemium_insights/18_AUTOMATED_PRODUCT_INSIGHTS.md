# 18 · Informes automáticos de producto

Estado: **propuesta**. Hoy no existe ningún LLM en la app ni en el servidor (D-116: PHOOTFLOW AI usa plantillas). La
IA que se pueda añadir aquí depende del PROMPT 19. Decisión de David (FI-20, 22/12/2026): «A como base pero plantear
la B también». La base son **reglas deterministas** que no cuestan nada ni ven datos de nadie (§1–2). Además queda
**diseñada** la IA que interpreta los agregados (§3), lista para que el PROMPT 19 elija modelo y sitio.

## 1. Qué produce

Un informe por semana (lunes por la mañana, `pg_cron` → función SQL `insights.informe_semana()`, o la función
`admin` cuando se abre el panel), guardado en `insights.informes`. Cada hallazgo tiene cuatro partes **separadas**:

| Parte | Qué es | Ejemplo |
|---|---|---|
| **Observado** | Cifras de esta semana, con fuente, cobertura y n | «GRAPHICS: 1.240 instalaciones activas (+18 % frente a la media de 4 semanas; n = 3.100 que comparten Uso).» |
| **Tendencia** | Si el cambio supera el umbral estadístico de la regla, durante cuánto tiempo | «Cuarta semana seguida por encima de la banda (± 2 desviaciones).» |
| **Hipótesis** | Posibles causas, marcadas como tales y con lo que haría falta para comprobarlas | «Puede coincidir con la versión 0.13.0 (plantillas nuevas). Para comprobarlo: comparar instalaciones con 0.12 y 0.13.» |
| **Recomendación** | Qué mirar o qué decidir, nunca un cambio automático | «Revisar el embudo `graphics.diseño` en 0.13.» |

Reglas de redacción:
- No hay verbos causales («porque», «provoca», «hace que») en «observado» ni en «tendencia».
- Toda hipótesis empieza con «Puede…» o «Una posible explicación…».
- Toda cifra lleva su n. Si n < 10 o la cobertura es < 20 %, el hallazgo no se emite.

## 2. Reglas v1 (`reglas_version = 1`)

| Regla | Detecta | Cálculo |
|---|---|---|
| R1 crecimiento | entorno, acción o workspace que crece | media semanal frente a la media de 4 semanas, con la banda de ± 2 σ y al menos 2 semanas seguidas |
| R2 caída | lo mismo a la baja | igual |
| R3 abandono | paso de un embudo con caída > X % y que empeora | tasa de paso frente a la de las 4 semanas anteriores |
| R4 regresión | versión con más fallos o más lenta que la anterior | proporción de `error` por acción, p90 de `ms`; prueba de proporciones con el mínimo de n |
| R5 poco uso | acción del registro con < 1 % de los activos de su entorno en 90 días | se cruza con `actions/registry.py` |
| R6 repetición | n-grama largo y frecuente, o acción repetida > 5 veces seguidas | candidatas a simplificar o a receta de ACADEMY |
| R7 interés | workspace o función con «Me interesa» + búsquedas + intentos por encima de la mediana | **interés**, nunca «demanda» |
| R8 frontera FREE | denegaciones `otra_familia` altas en una familia | ¿la familia por defecto encaja con el uso? |
| R9 cobertura | categoría con < 20 % de los activos estimados | aviso: «las cifras de esta semana son poco representativas» |

Ejemplos del prompt traducidos a reglas: «GRAPHICS está aumentando» (R1); «VECTOR tiene abandono alto en una
operación» (R3); «una herramienta crece rápido» (R1); «uso muy bajo» (R5); «secuencia que podría simplificarse»
(R6); «interés en DTF PRODUCTION» (R7); «una versión con más errores» (R4).

## 3. IA para interpretar (opción B de FI-20, diseñada; la implementa el PROMPT 19)

Contrato con el PROMPT 19 (lo que este documento fija y lo que deja abierto):

- **Entrada:** `informe_reglas.json` (la salida de R1–R9 con sus cifras y etiquetas) + las tablas agregadas de la
  semana que ya pasaron el umbral de 10, versión del catálogo y periodo. Nada más.
- **Salida:** JSON validado `{resumen, hipotesis: [{texto, regla_origen?, evidencia: [cifras citadas]}], preguntas}`;
  cada cifra citada se comprueba contra la entrada y la que no coincide se descarta. Se guarda junto al informe de
  reglas con `modelo`, `version_instrucciones` y `revisado_por_david`.
- **Interfaz:** en el panel, pestaña «Lectura con IA» al lado del informe de reglas, con la etiqueta «propuesta por
  IA» en cada hipótesis; nunca sustituye al informe de reglas.
- **Lo abierto (PROMPT 19):** modelo, si corre en local o con la clave de David (BYOK, D-105), coste y cuándo se lanza.
- **Si no hay IA:** el panel funciona igual con las reglas.


- **Qué ve:** solo el JSON del informe de reglas y las tablas agregadas que ya pasaron el umbral de 10. Nunca ids,
  `instalaciones_mes`, consentimientos, respuestas ni nada de LICENSING por persona.
- **Qué hace:** redacta un resumen legible y propone hipótesis **adicionales**, marcadas «propuesta por IA». No cambia
  las cifras ni las etiquetas observado/tendencia.
- **Dónde corre:** lo decide el PROMPT 19. Opciones: un modelo local en el PC de David al abrir el panel (sin coste,
  sin enviar datos fuera) o un proveedor con la clave de David (BYOK, D-105) y contrato de encargado ⚖.
  Recomendación: local o sin IA hasta que el PROMPT 19 decida.
- **Control:** cada informe con IA lleva el modelo y la versión del texto de instrucciones. David lo marca como
  revisado.

## 4. Lo que no hace

- No toma decisiones de producto ni cambia nada del programa.
- No envía correos ni avisos a usuarios.
- No presenta correlaciones como causas.
- No estima ingresos ni «demanda» con datos de interés.
- No se usa para medir a personas (ni usuarios ni miembros del equipo).
