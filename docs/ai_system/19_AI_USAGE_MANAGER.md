# 19 · PHOOTFLOW AI USAGE MANAGER

Estado: **PROPOSED**. No existe medición de consumo de IA (no hay IA externa). Decisiones: D-161, D-167, D-173.

## 1. Qué mide (prompt §14)

Una fila por llamada a un modelo (local o externo) en `ai_usage` (`19_AI_DATA_MODEL.md` §5): proveedor, modelo,
usuario (hoy «este equipo»; con IDENTITY la cuenta), organización (con IDENTITY), producto y licencia (familia y
modalidad del token, nunca la clave), tarea, tipo de operación (planificar, conversar, analizar imagen, generar
imagen, herramienta local), **unidades en la medida del proveedor**, coste estimado, coste real si lo hay, créditos
(solo con D-161), resultado y tiempo.

## 2. Unidades

No todos cobran por tokens (matriz §1 · V):

| Proveedor | Unidades que devuelve la API |
|---|---|
| OpenAI | tokens de entrada, salida y caché (`usage`); otras: minutos de audio, caracteres de voz, llamadas de búsqueda |
| Anthropic | `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens` |
| Gemini | `usage_metadata` / `usage.total_*`; por imagen, por segundo, por minuto según el modelo |
| Local | tiempo y memoria (para INSIGHTS y rendimiento); coste 0 |

El Usage Manager guarda **lo que dijo la API**, sin convertir, y calcula euros con la tabla de precios del Model
Registry (escrita por David, con fecha). Si no hay precio, «coste desconocido».

## 3. Coste estimado antes, real después

- **Antes** (para el plan): con `count_tokens` cuando el proveedor lo ofrece (Anthropic · V) o con una estimación por
  tamaño del texto; las herramientas locales, 0 €.
- **Después**: el uso devuelto por la API × precio. El coste real **facturado** solo lo sabe el proveedor; PhootFlow
  lo dice («estimado; tu factura la emite <proveedor>») y enlaza su panel.

## 4. Límites y alertas

| Límite | Quién lo pone | Por defecto |
|---|---|---|
| Por tarea | el plan (lo que se aprobó) | preguntar si se supera un 50 % lo estimado |
| Diario y mensual (€ estimados) | el usuario en Ajustes | sin tope hasta que el usuario lo ponga; aviso a los 5 € del día (propuesto; lo decide David) |
| Vueltas del modelo por tarea | PhootFlow (cuota) | D-167 |
| Tareas a la vez / en segundo plano | PhootFlow (cuota FREE/PAID) | D-167 |
| Del proveedor (tope de gasto del proyecto) | el usuario en el panel del proveedor | — (429 de facturación: no se reintenta · V) |

Alertas al 80 % y parada al 100 % con `NoticeBar` y enlace «Cambiar en Ajustes ›».

## 5. Lo que ve el usuario

Ajustes › «IA y modelos» › **Gasto**: este mes por proveedor y modelo, por entorno y por tarea; las 20 tareas más
caras; exportar CSV. En el plan de cada tarea, el coste estimado; al terminar, el real.

## 6. INSIGHTS (prompt §15, con las reglas del 18)

Solo si el usuario dio permiso de uso (FI-12…FI-16), en el **lote diario**, sin texto, sin ids de tarea, sin
modelo de clave, sin cruzar personas (FI-21). Eventos propuestos para añadir al catálogo del 18 (versión nueva del
catálogo y del texto de consentimiento, regla 5 de `18_TELEMETRY_EVENT_CATALOG.md`):

| Evento | Atributos (todos categóricos o en tramos) | Pregunta que responde |
|---|---|---|
| `ia.modo` | `modo` (manual/hybrid/ai), `asistente` (oculto/demanda/proactivo) | uso de cada modo |
| `ia.consulta` | `modo`, `entorno`, `conector` (`plantillas`/`anthropic`/`openai`/`gemini`/`otro`), `resultado`, `ms` (tramo) | consultas, proveedores |
| `ia.tarea` | `modo`, `pasos` (tramo), `resultado` (completada/fallida/cancelada/deshecha), `ms` (tramo), `aprobaciones` (0/1/2+), `coste` (tramo: 0, <0,10, <1, ≥1 €) | finalización, coste medio, tiempo |
| `ia.herramienta` | `accion` (id del registro), `resultado` | herramientas más invocadas (se puede unir a `accion.ejecutada` con `via="ia"`) |
| `ia.sugerencia` | `tipo`, `aceptada` (sí/no/descartada) | si el proactivo molesta |
| `ia.aprobacion` | `nivel`, `respuesta` (sí/no/cambiar/caducó) | aprobaciones solicitadas |

Nunca: la petición, la conversación, nombres de archivos, el texto de un plan, la clave, el modelo exacto si
identifica a un cliente (solo familia del conector). Conversión FREE↔PAID solo como totales de LICENSING (FI-21).

**IA para interpretar INSIGHTS (FI-20 B, D-173):** el contrato ya está en `18_AUTOMATED_PRODUCT_INSIGHTS.md` §3
(entrada = `informe_reglas.json` + agregados ≥ 10; salida JSON validada; «propuesta por IA»). El 19 propone que use el
**mismo conector** que el resto (BYOK con la clave de David, desde su PC al abrir el panel, sin enviar nada que no
haya pasado el umbral) y que el modelo y la versión de instrucciones queden en el informe. Alternativa: sin IA.

## 7. Criterios de aceptación

- Cada llamada externa deja su fila con las unidades exactas que devolvió la API.
- Al superar el tope diario, ninguna llamada sale hasta que el usuario lo suba o cambie el día.
- INSIGHTS no recibe nada con permiso apagado (prueba del SDK del 18).
