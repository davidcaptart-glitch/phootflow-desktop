# 19 · AI MODEL REGISTRY y MODEL ROUTER

Estado: **PROPOSED**, con una base **PARTIAL**: el catálogo de modelos locales de Ajustes (`app_settings.Model` +
`MODELS`, `app_settings.py:282-303`) y los 10 `ensure_model` de cada módulo. Decisiones: D-159, D-162, D-165.

## 1. Un solo registro para modelos locales y externos

Hoy cada modelo local tiene su descarga, su comprobación y su carpeta (`19_AI_SYSTEM_AUDIT.md` §2.1). El registro
propuesto los **describe** a todos con la misma ficha, sin reescribir sus motores: para los locales, la ficha apunta a
la función de descarga que ya existe (como hace `app_settings.ensure_model`); para los externos, al conector.

Unificar las 10 descargas en un ayudante común (URL, `.part`, SHA-256, `os.replace`, progreso, cancelar) es deuda
señalada también por el 17. Se propone como tarea técnica previa, independiente de la IA con LLM.

## 2. Ficha de modelo

| Campo | Ejemplo | Origen |
|---|---|---|
| `id` | `anthropic:<modelo>` · `local:realesrgan-x4v3` | conector / `MODELS` |
| `connector` | `anthropic` · `local` | |
| `kind` | `llm` · `vision` · `upscale` · `segment` · `inpaint` · `face` · `embed` · `image.generate` | |
| `caps` | `text.chat`, `tools.call`, `input.image`… | API del proveedor (`GET /v1/models`) + matriz |
| `local` | True/False | |
| `context` | tamaño de contexto | API si lo declara; si no, «no declarado» |
| `units` | `tokens` · `image` · `second` · `minute` · `local` | página de precios (matriz §1) |
| `price` | tabla versionada **escrita a mano por David** con su fecha y URL; nunca se inventa | — |
| `license` | solo locales: la de `assets/TERCEROS.md` | EXISTING |
| `data_policy` | entrena sí/no, retención, ZDR | matriz §1–2 |
| `status` | disponible · sin clave · no descargado · retirado | |
| `verified_on` | 2026-12-22 | |
| `quality_tier` | `rápido` · `equilibrado` · `máximo` (etiqueta para la interfaz; la pone PhootFlow, no el proveedor) | — |

Los modelos de un proveedor **no se escriben a mano**: se listan de su API al comprobar la clave y se guardan en caché
(`%APPDATA%\PhootFlow\ia\modelos.json`). Lo que PhootFlow añade (precio, nivel) se cruza por id; un modelo nuevo
sin precio conocido se muestra «coste desconocido» y pasa por CONFIRM si la tarea tiene tope.

## 3. Ficha de conector

`id`, `name`, `local`, `caps` (solo V), `auth` (`key` / `oauth` / `none`), `verified_on`, `sources` (URL por
capacidad), `terms` (entrena, retención, edad, regiones: Gemini solo de pago en el EEE · V), `status`.

## 4. Model Router (prompt §4.3)

Elige el modelo de cada paso con este orden **estricto**:

1. **Restricciones duras** (filtran, nunca se saltan):
   - preferencias y permisos del usuario: proveedores permitidos, «solo local», «no enviar imágenes»;
   - privacidad de la tarea: si el paso lleva una imagen y el usuario no autorizó enviarla → solo modelos locales;
   - términos: no Gemini gratis en el EEE; no un proveedor que entrene con los datos si hay archivos de clientes;
   - capacidad necesaria (`tools.call`, `input.image`…);
   - licencia de PhootFlow (cuotas, D-167).
2. **Selección manual**: si el usuario fijó proveedor o modelo para la tarea o en Ajustes, se usa ese; si no puede
   (caído, sin capacidad), **se pregunta** antes de cambiar de proveedor (prompt §4.3: «no cambiar de proveedor sin
   respetar las preferencias»).
3. **Selección automática** entre lo que queda: por tipo de tarea (planificar = el LLM elegido; ampliar, segmentar,
   rellenar = **siempre** los locales de AI TO PRODUCTION), calidad pedida (nivel), coste estimado, latencia medida
   (media móvil del Usage Manager) y disponibilidad.
4. **Respaldo**: `local.templates` para interpretar y proponer; nunca se inventa un resultado.

El Router **no** cambia de proveedor a mitad de tarea por su cuenta: un cambio queda en el audit log y, si el usuario
fijó proveedor, se le pregunta.

### 4.1 Reparto típico

| Tarea | Modelo |
|---|---|
| Entender la petición, planificar, explicar, redactar | LLM del proveedor elegido (BYOK) o plantillas |
| Analizar una foto (qué hay, calidad) | primero **local** (CLIP, YuNet, YOLOX, nitidez de Events); LLM con visión solo con permiso |
| Ampliar, quitar fondo, rellenar, vectorizar, preflight, color | **local**, motores de AI TO PRODUCTION (D-105, D-106) |
| Generar una imagen nueva | proveedor con `image.generate`, con la clave del usuario, **solo en GRAPHICS y EDITS**, con procedencia D-112 (D-175 B, aprobada); nunca en AI TO PRODUCTION (D-106) |
| Vídeo | permitido por D-175 en GRAPHICS y EDITS, pero hoy ningún proveedor verificado (los dos conocidos cerraron) |

## 5. Unidades y coste

No todos facturan por tokens (matriz §1: imagen, segundo, minuto, llamadas). El registro guarda `units` y una tabla de
precios con fecha; el Usage Manager convierte el uso real devuelto por la API a euros estimados. Para una
suscripción de PhootFlow (D-161), una segunda tabla convierte a **créditos de PhootFlow**.

## 6. Criterios de aceptación

- Con la clave de un proveedor, la lista de modelos sale de su API, no del código.
- Con «solo local», ningún paso elige un modelo externo (prueba con todas las combinaciones de restricciones).
- Un modelo retirado por el proveedor desaparece del selector y las tareas que lo usaban piden elegir otro.
