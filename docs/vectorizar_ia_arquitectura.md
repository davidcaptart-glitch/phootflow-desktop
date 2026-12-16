# AI VECTORIZATION ENGINE — auditoría y arquitectura (fase 0)

Este es el primer entregable de la especificación «AI Vectorization Engine». **Todavía no hay código.** La fase 1
(servicio central + VECTOR) empieza cuando este diseño quede validado.

Resumen en cinco líneas:

1. PhootFlow es un programa de escritorio (Python + PySide6). No tiene backend, HTTP ni cuentas. La «API» del
   motor será un módulo Python con trabajos asíncronos. No hay endpoints REST, salvo que más adelante se
   monte un servidor de inferencia aparte.
2. Unlimited-SVG tiene licencia MIT y el modelo tiene buena pinta. Pero **solo funciona en Linux con GPU NVIDIA**,
   y el PC de David tiene una **AMD Radeon RX 6800 con Windows**. Hoy no hay forma de usarlo en local.
3. Por eso el motor nace con dos proveedores: **«Clásico»**, que ya existe (`graphics_engine.vectorize`) y
   funciona en cualquier equipo, y **«Unlimited-SVG remoto»**, que se conecta a un servidor vLLM en una máquina
   con NVIDIA (alquilada o propia). Un tercero local vía GGUF + Vulkan queda por investigar.
4. La validación y limpieza del SVG es lo más urgente: hoy `vector_svg.parse_svg` **lee archivos locales** si un
   `<image href>` apunta a una ruta del disco. Con un SVG que genera un modelo, eso no se puede permitir.
5. Ya existen piezas que se reutilizan: `VectorizeDialog` (Graphics), el importador de VECTOR y la biblioteca
   `flow_assets`. No hay que escribir siete integraciones: hay un diálogo común y un adaptador fino por módulo.

---

## 1. Auditoría del sistema actual

| Pregunta | Realidad en el repositorio |
|---|---|
| ¿Existe un «AI CORE»? | **No como módulo.** Hay IA local repartida: `fx_engine` (Real-ESRGAN, GFPGAN), `masks.segment` (persona), `smartcrop` (YOLOX), `scene_ai` (CLIP), `people` (SFace), `edits_engine.ensure_lama`. Todas siguen el mismo patrón: ONNX descargado con SHA-256 a `%APPDATA%\PhootFlow\modelos`, `onnxruntime` en CPU y sesión compartida por hilos. **No hay registro común de modelos ni cola de trabajos.** |
| GPU y aceleración | `onnxruntime` solo ofrece `CPUExecutionProvider`. `nvidia-smi` falla: no hay NVIDIA. La GPU es una Radeon RX 6800 de 16 GB (se vio al auditar FASHION), con OpenGL 3.3 disponible. |
| Vectorizado actual | `graphics_engine.vectorize(rgb, mode="color"/"bw", colors, detail, drop_bg, curves, max_side, invert)` hace k-medias en Lab o Otsu, apila capas sin rendijas y devuelve `{"viewbox", "paths":[{fill, d}]}`. Lo usan `VectorizeDialog` (graphics.py:1767; vista original/vector, y en modo `export_only` guarda SVG, PDF, EPS o DXF), Graphics › Vectorizar (graphics.py:5118), «Vectorizado para imprenta» y Edits › «Vectorizar para imprenta…». `export_formats` escribe SVG, PDF, EPS y DXF a mano. |
| Importar en VECTOR | `vector_svg.parse_svg` / `import_svg_file` convierte rect, circle, ellipse, line, polyline, polygon, path (gramática completa, arcos → cúbicas), image, g, use/symbol, estilos (atributos, `style=""`, `<style>` por clase), herencia, transformaciones anidadas y unidades. Los **degradados se quedan con su primera parada**; texto, filtros y máscaras se cuentan como ignorados en `ImportReport`. Rechaza `<!ENTITY` (pero solo lo busca en los primeros 4 KB). |
| Riesgos del importador con SVG no fiables | (a) `_Importer.image` acepta `href` con ruta absoluta o `file:` y **mete el archivo local en el documento**. (b) La comprobación de entidades solo mira los primeros 4 KB. (c) No hay límites de tamaño, de número de nodos ni de profundidad. Hoy no importa porque los SVG vienen del usuario. Con un modelo como fuente, sí importa. |
| Biblioteca de recursos | `flow_assets.Library` + `asset_record(path, module, kind, **meta)`, `place`, `check_links`, `relink` y `embed`, con escáneres por módulo (Events, Studio, Edits, Graphics y Vector). Ya existe la trazabilidad original → derivado que pide el punto 9. **Sin commit** (lo trabajan otras sesiones). |
| Módulos consumidores | VECTOR (`vector*.py`, sin commit, en curso), Graphics, Edits, Studio y Events existen. **FLOW** tiene motor (`flow_*.py`, sin commit) pero no interfaz (`flow.py` no existe). **FASHION** es solo un documento (`docs/fashion_arquitectura.md`). |
| Usuarios y permisos | No hay cuentas. Una persona por equipo y licencia por producto (`license.py`). «Autenticación y autorización» aquí significa: la función de IA solo con licencia válida, y el servidor remoto protegido con su propia clave. |
| Restricciones del equipo | **Smart App Control** bloquea DLL nuevas sin firmar. Meter torch, CUDA o vLLM dentro del proceso de PhootFlow queda descartado por partida doble. |

---

## 2. Arquitectura de integración

```
 Módulos (consumidores)                PHOOTFLOW AI CORE (ai_core/)                    Proveedores
 ─────────────────────                 ────────────────────────────                    ───────────
 VECTOR  ─┐                            ai_core/jobs.py      cola, estados, cancelar    ┌─ ClassicProvider
 GRAPHICS ─┤   vectorize_ui.           ai_core/vectorize/                              │   (graphics_engine.vectorize
 EDITS   ─┤──▶ ConvertToVectorDialog ─▶   engine.py   submit/status/import/cancel ─────┤    + preprocesado por perfil)
 STUDIO  ─┤   (un diálogo común)          profiles.py perfiles → estrategia           │
 EVENTS  ─┤                               sanitize.py validar, limpiar, optimizar     ├─ UnlimitedSvgRemote
 FLOW    ─┤   + adaptador fino            store.py    trabajos en disco, biblioteca   │   (HTTP a vLLM, API OpenAI,
 FASHION ─┘     por módulo: «insertar»    provider.py interfaz VectorProvider         │    en máquina Linux+NVIDIA)
                                                                                     └─ (futuro) GGUF local, otros
```

**Principios**

- **`ai_core/` es un paquete nuevo y no depende de Qt** (como `engine.py`). Hoy tendrá solo `jobs.py` y
  `vectorize/`. Los futuros generación, mejora, recorte de fondo, segmentación y reconocimiento colgarán de ahí con
  la misma cola. Las IA que ya existen no se mueven ahora: no se toca lo que funciona.
- **Ninguna inferencia pesada dentro del proceso de PhootFlow.** El proveedor clásico es numpy + OpenCV (ya está en
  el proceso y tarda segundos) y corre en un hilo de la cola. Unlimited-SVG corre siempre fuera: en un servidor vLLM
  (otra máquina o WSL2 con NVIDIA), al que se habla por HTTP. Así no entra torch en PhootFlow, Smart App Control no
  interviene y un fallo de memoria de la GPU no tumba la ventana.
- **Los módulos solo conocen** `engine.submit(...)`, el objeto `Job` y `engine.import_as(...)`. No saben qué modelo
  hay detrás.
- **No sustituye nada automáticamente.** El original nunca se toca, en línea con la regla de PhootFlow de no borrar
  originales.

**Interfaz de proveedor**

```python
class VectorProvider(Protocol):
    id: str                 # "classic", "unlimited-svg-remote"
    name: str               # texto para la interfaz
    model: str; version: str
    def available(self) -> tuple[bool, str]          # (sí/no, motivo: «sin servidor configurado»…)
    def supports(self, profile: str) -> bool
    def run(self, img: np.ndarray, profile: Profile, params: dict,
            progress: Callable[[float, str], None], cancel: Event) -> RawResult  # svg bruto + métricas
```

`engine` elige el proveedor según el perfil y la preferencia («Automático», «Solo local» o uno concreto). Si
el preferido no está disponible, usa el siguiente y **lo dice** en el trabajo: «Hecho con Clásico: el
servidor de Unlimited-SVG no responde».

---

## 3. Evaluación de Unlimited-SVG

Fuentes: README de GitHub, ficha de Hugging Face y LICENSE, leídos el 12-12-2026. **Ninguna de las cifras de
calidad o latencia de abajo está medida por nosotros todavía.**

| Aspecto | Lo publicado | Consecuencia para PhootFlow |
|---|---|---|
| Qué hace | Imagen → SVG. Prompt fijo `"<image> SVG:"`. No hay texto → SVG ni modos de estilo. | Los 8 perfiles **no son nativos**: se implementan con preprocesado y posprocesado (sección 5). |
| Modelo | Basado en DeepSeek-OCR. MoE de ~3 B de parámetros, ~0,5 B activos por token. BF16, safetensors, `custom_code`. | Unos 6–7 GB de pesos en BF16 (estimación por tamaño, por confirmar). Hay ~38 cuantizaciones de la comunidad sin documentar. |
| Entrada | Lado largo a 2048, relleno gris hasta 2048×2048, sin mosaico. El alfa se compone sobre blanco. | Una foto de 26 MP baja a 2048. Hay que enviar el recorte del objeto, no la foto entera. La transparencia se pierde: hay que recuperarla en el posprocesado con el alfa original. |
| Salida | Hasta 30 000 tokens. Greedy por defecto. Recomiendan temperatura 0–0,3 en diagramas y gráficos y 0,5–0,8 en fotos «para evitar bucles». | Puede repetirse o cortarse a mitad. **La validación tiene que contar con SVG truncados.** |
| Plataforma | «x86-64 Linux», GPU NVIDIA con BF16, `uv`. El script HF llama a `.cuda()`. vLLM 0.33 con cuDNN cu13. VRAM y CPU no se mencionan. | **No funciona en este PC** (Windows + AMD). En CPU, un modelo de 3 B generando hasta 30 000 tokens tardaría de decenas de minutos a horas por imagen (estimación, por medir). No vale para uso interactivo. |
| Servidor | `infer_vllm.py`: servidor compatible con OpenAI en el puerto 10000, `--max-num-seqs 1`, parche a `deepseek_ocr.py` (BASE_SIZE/IMAGE_SIZE 2048). | Encaja con un proveedor HTTP: PhootFlow manda la imagen en base64 y recibe texto. Una petición cada vez por GPU, así que la cola es nuestra. |
| Calidad y latencia | Ninguna métrica publicada. Solo dicen «1024 tokens de visión» y «generación en tiempo real más allá de 10 000 tokens». | **No se da por apto para producción** hasta pasar la batería de la sección 14. |
| Madurez | Publicado el 01-12-2026 (hace 11 días), 8 commits. 4,9 k estrellas en GitHub y 36,8 k descargas al mes en HF. | Es muy joven. Conviene fijar la versión del modelo (hash del commit de HF) en cada trabajo. |

**Opciones para ejecutarlo**, de mejor a peor encaje:

| Opción | Pros | Contras |
|---|---|---|
| A. **Servidor vLLM en una GPU alquilada** (RunPod, Vast, Lambda… con RTX 4090/L4 de 24 GB), encendido a demanda | Sigue la receta oficial. No toca el PC de David. Coste por uso | Las fotos salen del equipo (privacidad de clientes), coste mensual, latencia de red, arranque en frío |
| B. **PC o servidor propio con NVIDIA** (Linux o WSL2) en la red local | Privado, sin coste por uso | Hay que comprar hardware |
| C. **GGUF de la comunidad + llama.cpp con Vulkan** en la RX 6800 | Local, en este PC | **Sin verificar:** hay que confirmar que llama.cpp soporta la arquitectura DeepSeek-OCR/`deepseek_vl_v2` con visión y que la calidad aguanta la cuantización. Supondría otro proceso con binarios sin firmar (Smart App Control) |
| D. ROCm/DirectML en Windows | — | La RX 6800 (RDNA2) no tiene PyTorch-ROCm oficial en Windows y el código usa `.cuda()`. Descartada |
| E. CPU | Funciona en cualquier sitio | Demasiado lenta para uso interactivo. Como mucho, una cola nocturna «diferida» |

**Recomendación:** fase 1 con el proveedor Clásico (ya funciona) + el proveedor remoto A/B detrás de una URL
configurable. Hacer en paralelo un pico de 1 día sobre C: si funciona, pasa a ser el proveedor local por defecto.

---

## 4. Análisis de licencias

| Pieza | Licencia | Uso comercial |
|---|---|---|
| Código de Unlimited-SVG | MIT («Copyright (c) 2026 Baidu») | Sí. Hay que conservar el aviso de copyright si se redistribuye código |
| Pesos de Unlimited-SVG | `mit` en los metadatos de HF. No hay licencia de pesos aparte ni política de uso | Sí, según lo publicado. **Hay que guardar copia** de la ficha y de la licencia en el momento de adoptarlo, porque es un repo de 11 días y puede cambiar |
| DeepSeek-OCR (modelo base) | La ficha de Unlimited-SVG no lo dice. Según lo que conozco, DeepSeek-OCR se publicó con MIT, **pero está por confirmar** en su repositorio | Confirmar antes de vender |
| vLLM / torch / transformers | Apache-2.0 / BSD-3 / Apache-2.0 | Sí. No se distribuyen con PhootFlow: viven en el servidor |
| GGUF de la comunidad (opción C) | Variable por repositorio | Revisar uno a uno |
| SVGO | MIT, pero es Node.js | **No se usa**: no hay Node en el stack. El optimizador será Python propio (sección 7) |

PhootFlow **no redistribuye** el modelo: el servidor lo descarga de HF. El repositorio es público, así que no se suben
pesos ni imágenes de prueba reales (regla del proyecto: las pruebas son sintéticas).

Con el proveedor remoto alquilado, las fotos de clientes salen del equipo. Hace falta un aviso claro la primera vez
y una opción «Solo local» por defecto en Events.

---

## 5. Perfiles: qué los hace realmente

Cada perfil es una **estrategia explícita** de tres pasos: preprocesado → proveedor → posprocesado. Así ninguno
se atribuye a Unlimited-SVG.

| Perfil | Preprocesado | Clásico | Unlimited-SVG | Posprocesado |
|---|---|---|---|---|
| FAITHFUL TRACE | — | `colors=12, detail=85` | temperatura según el tipo (foto 0,5 / gráfico 0,1) | limpieza estándar |
| SIMPLIFIED VECTOR | suavizado bilateral | `colors=6, detail=45` | igual que Faithful | simplificar trazados (Douglas-Peucker sobre los nodos), fusionar colores cercanos (ΔE < 6) |
| FLAT ILLUSTRATION | suavizado fuerte + posterizado | `colors=6–8, detail=55` | igual | fusionar colores, quitar trazados < 0,05 % del área |
| CARTOON | suavizado + bordes (Canny engrosado) | relleno a 6 colores + capa de contornos en negro (modo `bw` sobre los bordes) | igual + capa de contornos clásica encima | ordenar: rellenos debajo, contornos encima |
| LINE ART | bordes / umbral adaptativo | `mode="bw"`, `invert` según el fondo | **no se ofrece** al principio (rellena, no traza líneas): pasa a Clásico | sin rellenos, solo tinta |
| SILHOUETTE | `masks.segment` (persona) o GrabCut por saliencia (`bokeh.subject_lowres`) → máscara | `mode="bw"` sobre la máscara | no hace falta | un color, un trazado |
| LOGO / ICON | quitar fondo si es plano + recorte ajustado | `colors=2–5, detail=70, drop_bg` | temperatura 0–0,2 | simplificar, rectas y arcos limpios, fusionar colores |
| HIGH DETAIL | — | `colors=16, detail=100, max_side=2000` | temperatura 0,5, `max_tokens` máximo | solo limpieza de seguridad, sin simplificar |

`profiles.py` guarda cada perfil como datos (`id`, nombre, descripción, proveedores admitidos, parámetros por
proveedor, pasos de pre y posprocesado). Añadir uno nuevo no toca a los consumidores. `GET /profiles` se
traduce en `engine.profiles()`.

---

## 6. Interfaz: «Convertir en vector»

Un único diálogo en `vectorize_ui.py`: `ConvertToVectorDialog(parent, source, module, actions)`. **Evoluciona el
`VectorizeDialog` actual** (lo sustituye y deja un alias para Graphics y Edits). No es un segundo diálogo.

- Izquierda: original. Derecha: resultado. Barra para comparar antes/después y zoom compartido.
- Perfil (tarjetas con icono y una frase, como el panel de sesión de Events), proveedor («Automático», «Clásico»,
  «Unlimited-SVG») y ajustes del perfil (colores, detalle, quitar fondo, simplificación).
- Resolución de entrada (lado largo: 1000 / 1400 / 2048) y aviso cuando el proveedor la reduce.
- Estado, barra de progreso (Unlimited-SVG transmite tokens: progreso aproximado por tokens / máximo) y **Cancelar**.
- Debajo: nº de trazados, nodos, colores, peso del SVG, avisos del saneado («3 imágenes externas quitadas») y qué
  no se podrá editar en el destino (`ImportReport`).
- Acciones al terminar. Cada módulo decide cuáles muestra: **Abrir en VECTOR · Insertar aquí · Guardar en la
  biblioteca · Sustituir (solo si se pide, con confirmación) · Guardar SVG… · Guardar PNG de vista previa…**
- No es modal mientras procesa: se puede cerrar y el trabajo sigue en la cola. «Trabajos de IA» en Ctrl+K los
  vuelve a abrir (mismo patrón que `ExportProgress`).

---

## 7. Validación, saneado y optimización

`ai_core/vectorize/sanitize.py`, **sin Qt y siempre antes de pintar o importar nada**. Ningún SVG generado llega
a `QSvgRenderer`, a `parse_svg` ni a disco como «limpio» sin pasar por aquí.

1. **Extraer**: el primer `<svg …>…</svg>`. Si viene truncado (lo normal con un tope de tokens), cerrar etiquetas
   abiertas y quitar el último elemento incompleto, con un aviso «resultado incompleto, n % de los tokens».
2. **Límites antes de parsear**: tamaño ≤ 20 MB, sin `<!DOCTYPE` ni `<!ENTITY` en **todo** el texto (no solo
   los primeros 4 KB), sin instrucciones de proceso.
3. **Parsear** con `xml.etree` (expat sin resolución de entidades externas) y con límites de profundidad (≤ 64) y
   de elementos (≤ 200 000).
4. **Lista blanca** de elementos: svg, g, path, rect, circle, ellipse, line, polyline, polygon, defs,
   linearGradient, radialGradient, stop, clipPath, title y desc. Todo lo demás se quita y se cuenta (script,
   foreignObject, iframe, animate*, set, use externo, image no `data:`, style con `@import`/`url(` externos…).
5. **Lista blanca de atributos**: geometría, `fill`, `stroke*`, `opacity`, `fill-opacity`, `fill-rule`,
   `transform`, `id`, `class`, `style` (reescrito solo con propiedades permitidas) y `href`/`xlink:href` solo
   como `#id` interno. Fuera `on*`, `javascript:`, `file:`, `http(s):` y rutas.
6. **Dimensiones**: `viewBox` válido y finito (si falta, se calcula de la caja de los trazados). `width`/`height`
   del tamaño del original.
7. **Geometría**: `d` parseable con el parser de `vector_svg`. Se quitan trazados vacíos, degenerados (área 0) y
   con NaN/Inf.
8. **Optimizar** (solo en la copia «optimizada»): números a 2 decimales, colores a `#RRGGBB`, fusionar
   trazados contiguos del mismo estilo, quitar grupos vacíos y atributos por defecto, y simplificar según el
   perfil.
9. **Recuperar la transparencia**: si el original tenía alfa, recortar con él (máscara vectorizada del alfa como
   clipPath, o quitar el fondo plano que el modelo pintó en gris/blanco).
10. **Comprobar el render**: pintar con QtSvg a PNG (fuera de pantalla, en el hilo principal) y medir la
    similitud con el original (SSIM a 256 px). Debajo de un umbral se avisa «poco fiel».
11. Guardar `raw.svg` (lo que devolvió el proveedor, tal cual, sin abrir nunca) y `clean.svg` (saneado y
    optimizado). El informe va en `job.json`.

Además, **se refuerza `vector_svg.parse_svg`** con un modo `untrusted=True`: imágenes solo `data:`, entidades en
todo el texto y los mismos límites. Esto también protege al usuario que importa SVG de internet.

---

## 8. Conversión a documento editable

- **VECTOR**: `vector_svg.parse_svg(clean_svg, untrusted=True)` → grupo nativo dentro de una capa nueva
  «Vectorizado — <perfil>». Ya funcionan path, g, rect, circle, ellipse, polygon, line, fill, stroke, opacity y
  transform. **Hay que añadir**: (a) degradados reales en el modelo de VECTOR (hoy se quedan con la primera
  parada; Unlimited-SVG los usa en fotos), con «degradados → color plano» como aviso mientras tanto; (b)
  `clipPath` como grupo de recorte o, si no se admite, aplanado con Buscatrazos en el importador.
- **Lo que no se puede editar** se dice en el diálogo («12 degradados simplificados al primer color») y en el
  nodo. El SVG limpio se adjunta siempre: el grupo importado guarda `src_svg` y `job_id`, y «Volver al SVG
  original» rehace la importación.
- **Graphics**: elemento `vector` (ya existe: `{"viewbox", "paths"}`) para lo sencillo. Para lo que lleva
  degradados, un elemento `svg` nuevo pintado con QtSvg desde `clean.svg`. Se usa el adaptador de
  `graphics_online.svg_to_vector`, que ya pasa degradados y máscaras a PNG.
- **Edits**: capa de imagen con el PNG renderizado a la resolución de la foto + el SVG como recurso vinculado. «Abrir
  en VECTOR» para editarlo.
- **FLOW**: elemento `asset` que apunta al `.pfvector`/SVG de la biblioteca (`flow_assets.place`), con lo que se
  mantiene el vínculo al original.
- **FASHION**: lo mismo que FLOW, colocado en la zona de impresión. Para serigrafía y vinilo, el perfil LOGO o
  SILHOUETTE da colores planos sin degradados, y `production.py` hace el preflight (nº de tintas, trazos finos).

---

## 9. Modelo de datos

Trabajos en `%APPDATA%\PhootFlow\ia\vectorizar\<job_id>\`:

```
job.json        ficha del trabajo (abajo)
input.png       la imagen que se mandó al proveedor (ya recortada/reducida)
raw.svg         salida del proveedor, intacta
clean.svg       saneada y optimizada
preview.png     render de clean.svg (vista previa y miniatura)
```

```json
{
  "id": "vz_20261212_104512_3f9a",
  "status": "queued | running | done | failed | cancelled",
  "progress": 0.0,
  "created": "2026-12-12T10:45:12", "started": "...", "finished": "...",
  "user": "local",  "license_product": "escritorio",
  "module": "vector | graphics | edits | studio | flow | fashion | events",
  "source": {"path": "...", "asset_id": "...", "mtime": 0, "size": 0, "crop": [x, y, w, h], "studio_settings_hash": "..."},
  "profile": "logo_icon", "params": {"colors": 4, "detail": 70, "input_side": 2048},
  "provider": "unlimited-svg-remote", "model": "baidu/Unlimited-SVG", "model_version": "<hash commit HF>",
  "metrics": {"seconds": 0, "tokens": 0, "paths": 0, "nodes": 0, "colors": 0, "bytes_raw": 0, "bytes_clean": 0, "ssim": 0},
  "warnings": ["resultado incompleto (30 000 tokens)", "2 imágenes externas quitadas"],
  "error": null,
  "outputs": {"raw": "raw.svg", "clean": "clean.svg", "preview": "preview.png"},
  "imported_into": [{"module": "vector", "doc": "...", "node": "..."}],
  "saved_to_library": "asset_id | null"
}
```

- «Guardar en la biblioteca» copia `clean.svg` + `preview.png` a `%APPDATA%\PhootFlow\ia\vectores\` y lo registra
  con `flow_assets.asset_record(path, module="ai_vector", kind="vector", source=…, job=…, profile=…)`. La
  trazabilidad original ↔ vector se queda en los dos sentidos.
- **Caché**: clave = hash(imagen de entrada) + perfil + params + proveedor + versión. Si se repite, el resultado
  sale al momento.
- **Limpieza**: los trabajos no guardados en la biblioteca ni importados se borran a los 14 días. Los fallidos o
  cancelados, a las 24 h. Al arrancar, los que estaban en `running` pasan a `failed` («se cerró PhootFlow») y se
  pueden reintentar. Los temporales del proveedor remoto no se guardan en el servidor.

---

## 10. Contrato de la API (adaptado a escritorio)

Los endpoints de la especificación se traducen a llamadas de `ai_core.vectorize.engine`. Si algún día hay servidor
o app móvil, estas mismas funciones se pueden exponer por HTTP sin tocar a los consumidores.

| Especificación | PhootFlow |
|---|---|
| `POST /api/ai/vectorize` | `engine.submit(source, profile, module, params=None, provider="auto") -> Job` (`source` = ruta, `asset_id` o `np.ndarray` con su procedencia) |
| `GET /api/ai/vectorize/{id}` | `engine.get(job_id) -> Job` + señales `progress(job_id, f, texto)` / `finished(job_id)` (puente Qt en `vectorize_ui`, el motor usa callbacks) |
| `POST …/{id}/import` | `engine.import_as(job_id, target)` con `target` ∈ `vector_nodes`, `graphics_element`, `png_layer`, `asset`, `file_svg`, `file_png` → objeto listo para que el módulo lo inserte |
| `POST …/{id}/cancel` | `engine.cancel(job_id)` (el clásico comprueba `cancel` entre capas; el remoto cierra el flujo HTTP) |
| `GET …/profiles` | `engine.profiles(module=None)` → perfiles disponibles con el proveedor que usarían ahora |

**Validación de entrada**: formatos de `engine.IMG_EXT` + RAW (se revelan con `load_rgb`), lado mínimo 32 px,
máximo 100 MP, archivo ≤ 300 MB, el `asset_id` tiene que existir y el original no se abre en escritura.

**Autorización**: la función exige licencia válida (`license.ensure` ya corre al arrancar). El servidor remoto exige
su propia clave en la cabecera (guardada en `%APPDATA%\PhootFlow\ia\remoto.json`, **nunca en el repo**), HTTPS o
red local, y nada de la URL por defecto.

**Concurrencia**: una cola, un trabajo remoto a la vez por servidor (`--max-num-seqs 1`) y un trabajo clásico en
un hilo. Timeout de 10 min por trabajo remoto y 2 reintentos solo en errores de red (no en errores del modelo).

---

## 11. Plan por módulos

El diálogo es uno. Lo que cambia por módulo es **dónde aparece** la acción y **qué hace «Insertar aquí»**.

| Módulo | Dónde aparece | «Insertar aquí» | Coste |
|---|---|---|---|
| VECTOR | Objeto › Convertir en vector (imagen seleccionada), Archivo › Vectorizar imagen…, clic derecho en imagen | sustituye la imagen por el grupo (si se pide) o lo coloca encima | fase 2 |
| Graphics | La acción actual «Vectorizar» pasa al diálogo nuevo (sin cambios visibles salvo más opciones) | elemento `vector`/`svg` | pequeño |
| Edits | Capa › Convertir en vector (capa o selección; la selección da la máscara → SILHOUETTE automático) | capa de imagen + recurso | pequeño |
| Studio | Exportar › «Versión ilustrada…» sobre el revelado (`SE.render` del proxy) | guarda en biblioteca / abre en VECTOR (no toca los ajustes) | pequeño |
| Events | Menú contextual de la miniatura: «Convertir en vector…» con la foto de Entrega/Color si existe | biblioteca / Graphics (para álbumes) | pequeño, **fuera del flujo de exportación** |
| FLOW | Cuando exista `flow.py`: clic derecho en imagen | `asset` vinculado | cuando haya interfaz |
| FASHION | Cuando exista: «Convertir en estampado» | sobre la zona de impresión | cuando haya módulo |

---

## 12. Riesgos y limitaciones

| Riesgo | Mitigación |
|---|---|
| **Sin GPU NVIDIA en el PC de David**: Unlimited-SVG no corre en local | Proveedor clásico siempre disponible, remoto configurable y pico GGUF/Vulkan |
| Las fotos de clientes salen del equipo con el proveedor alquilado | «Solo local» por defecto, aviso la primera vez y nada se guarda en el servidor |
| Modelo de 11 días, sin métricas publicadas, puede cambiar | Fijar el hash del modelo, copia de la licencia y batería propia antes de darlo por bueno |
| SVG truncados o en bucle (30 000 tokens) | Reparación al extraer, temperatura por tipo y aviso visible |
| SVG malicioso o que lee archivos locales | Saneado con lista blanca + `parse_svg(untrusted=True)` |
| Degradados y recortes que VECTOR no edita | Aviso + SVG original adjunto. Degradados en VECTOR como trabajo aparte |
| `vector*`, `flow_*` y `flow_assets` sin commit (otras sesiones) | La fase 1 depende de `vector_svg` y `flow_assets`: tienen que estar en `main` antes |
| Coste y arranque en frío de la GPU alquilada | Encender a demanda, caché por hash, lotes |
| La «calidad» de los 8 perfiles con el clásico es limitada (k-medias) | Es la base. El valor de la IA se mide contra ella en la batería |

---

## 13. Estimación de fases

| Fase | Contenido | Esfuerzo |
|---|---|---|
| 0 | Este documento + **pico de 1 día**: GGUF/Vulkan en la RX 6800 y Unlimited-SVG en una GPU alquilada con 10 imágenes | 1–2 días |
| 1 | `ai_core/jobs.py`, `vectorize/{engine, provider, profiles, sanitize, store}`, ClassicProvider con los 8 perfiles, UnlimitedSvgRemote, `parse_svg(untrusted)`, pruebas (sintéticas + SVG maliciosos + truncados) | 5–7 días |
| 2 | `ConvertToVectorDialog`, integración con VECTOR, comparación y batería de 10 imágenes | 3–4 días |
| 3 | Graphics, Edits, Studio y Events (adaptadores). FLOW y FASHION cuando existan sus interfaces | 2–3 días + 1 por módulo futuro |
| 4 | Optimizador avanzado, degradados en VECTOR, métricas, caché y proveedor local si el pico sale bien | 4–6 días |

**Batería de la sección 14** (fase 2): imágenes sintéticas en `tests/` (logo sencillo y complejo, icono, dibujo,
ilustración, texto, transparencia) + las fotos reales de David **solo en su equipo** (`%APPDATA%`, nunca en el
repo). Medidas: SSIM, trazados, nodos, colores, bytes, segundos, memoria e importación en VECTOR («se puede mover,
recolorear y editar nodos»).

---

## Decisiones

- **12-12-2026, David: «Solo Clásico».** Por ahora no hay proveedor de Unlimited-SVG, ni remoto ni local. La
  interfaz `VectorProvider` lo deja listo para añadirlo sin tocar a los consumidores. Todo se procesa en el
  equipo y ninguna foto sale de él.
- La fase 1 (`ai_core/`) no toca `vector*.py` ni `flow_*.py`, que siguen sin commit y en manos de otras sesiones.
  El refuerzo `parse_svg(untrusted=True)` y la integración con VECTOR quedan para la fase 2, cuando estén en `main`.
  Mientras tanto, el SVG que sale del motor ya está saneado: sin referencias externas, imágenes ni entidades.
- **15-12-2026, fase 2 hecha:** `vectorize_ui.ConvertToVectorDialog` (común) y VECTOR (Archivo › Convertir en
  vector, Ctrl+Mayús+T; «Insertar encima» o «Sustituir la imagen», que se deshace con Ctrl+Z). El
  `VectorizeDialog` de Graphics sigue igual hasta la fase 3, cuando pase a usar el diálogo común.
- **15-12-2026, fase 3 (parte):** Graphics, Edits, Studio y Events usan el diálogo común (ver tabla de la
  sección 11; Events por Ctrl+K, porque la rejilla no tiene menú contextual). **Flow y Fashion quedan
  pendientes**: otras sesiones los están cambiando ahora mismo.
- **16-12-2026, fase 3, Flow:** `flow_vectorize.py` (como Graphics): la foto elegida en el lienzo, con el
  encuadre de su marco, pasa por el diálogo común y entra como elemento `vector` encima de ella o en su lugar,
  con caja, giro y opacidad, y `el["vectorized"]` = trabajo, origen (y recurso de la biblioteca) y perfil; un paso
  del historial. Atajo Ctrl+Mayús+T con `attach(view)`; el menú lo pone la sesión que rehace la ventana de Flow.
  Desde la biblioteca de Flow está además «Convertir en vector…» que coloca el SVG como recurso. Pruebas en
  `tests/test_flow_vectorize.py`.
- **16-12-2026, fase 3, Fashion:** botón «Vector…» en el panel Arte (`FashionView.add_vectorized`): una foto o un
  logo del disco pasa por el diálogo común con el perfil «Logo o icono» (quita el fondo, para estampar) y, con
  «Colocar en la prenda», el SVG se guarda en la biblioteca de vectores de AI Core y entra como capa de imagen en
  la pieza (`fashion_design.import_asset` lo copia al proyecto). Con esto la fase 3 llega a los siete módulos.
- **16-12-2026, fase 2 cerrada: batería de la sección 14.** `ai_core/vectorize/battery.py` dibuja 10 imágenes
  sintéticas (logo sencillo y complejo, icono, dibujo a línea, ilustración plana, texto, transparencia, dibujo
  animado, silueta y degradados con ruido) y mide cada conversión: SSIM en gris a 256 px, parecido ΔE, trazados,
  nodos, colores, bytes, segundos, memoria de pico (`tracemalloc`) y si VECTOR puede moverla, recolorearla y editar
  sus nodos. `tools/bateria_vectorizar.py` la pasa (o una carpeta de fotos de David, que se quedan en su equipo) y
  guarda informe y resultados en `%APPDATA%\PhootFlow\ia\bateria\<fecha>`. Resultado con el Clásico, cada imagen
  con su perfil: **10/10 convertidas y editables en VECTOR, SSIM medio 0,928, 4 s en total** (la más lenta,
  «Degradados y ruido» con Máximo detalle: 1 s, 8 890 nodos, 291 KB). Lo que enseñó:
  - **Arreglado**: con transparencia, «Logo o icono» tomaba el color más grande por fondo y lo quitaba (el logo
    perdía el naranja; SSIM 0,89 → 0,98). Si el borde es transparente ya no se quita nada (`classic._clear_border`).
  - La silueta sin modelo de personas (GrabCut) muerde un poco los bordes; su SSIM (0,66) es bajo a propósito: el
    fondo texturado pasa a blanco.
  - En fotos con degradados el Clásico hace escalones de color y SVG grandes: es lo que la fase 4 tiene que mejorar.
  Los umbrales de SSIM por imagen quedan en `tests/test_vectorize_battery.py` (lo medido menos ~0,04).
- **16-12-2026, fase 4 · F4.1: SSIM en cada trabajo.** `render.ssim` (salió de la batería) se mide sobre la vista
  previa y se guarda en `metrics["ssim"]` junto al parecido de color. Los perfiles que deben parecerse llevan
  `min_ssim` además de `min_fidelity` (Fiel 0,55, Simplificado y Plano 0,45, Máximo detalle 0,6): basta con que
  falle uno para avisar «Poco fiel al original (color …, forma …)». Son umbrales bajos a propósito: una foto con
  mucho ruido saca 0,59–0,64 y no debe avisar; avisan las conversiones rotas. El diálogo enseña los dos parecidos.
- **16-12-2026, fase 4 · F4.2: optimizador de trazados** (`ai_core/vectorize/optimize.py`, sin Qt; paso 8 de
  `sanitize(…, simplify=)`). Por trazado: quita segmentos vacíos, pasa a recta las curvas que lo son, junta rectas
  casi alineadas (Douglas–Peucker) y, en cada tramo sin esquinas (giro ≤ 25°), junta curvas vecinas mientras la
  nueva pase a menos de la tolerancia de las que sustituye, medido en los dos sentidos contra las polilíneas
  (De Casteljau al revés o mínimos cuadrados con las tangentes fijas y dos pasos de reparametrización, como
  Schneider; hasta 16 curvas en una). Escribe el `d` compacto (relativo, sin letras repetidas, 1 decimal desde
  100 unidades), calculado desde los puntos ya redondeados: el redondeo no se acumula. Con arcos el trazado se
  queda como venía. La tolerancia es de cada perfil (`Profile.simplify`, milésimas del lado largo: Fiel 1, Máximo
  detalle 0,6, Plano 2, Simplificado 3, el resto 1,2) y la versión del optimizador entra en la clave del caché.
  Graphics solo lee «M x y C … L … Z» absoluto: `svg_to_graphics_vector` lo devuelve así (`optimize.to_abs`);
  VECTOR, QtSvg y el respaldo de Graphics (`graphics_online.svg_to_vector`) leen el compacto. `stats["nodes_in"]`
  = nodos antes de optimizar. En la batería, frente a la fase 2: **nodos −44 %, bytes −62 % de media, SSIM como
  mucho −0,0018**; 10/10 siguen editables. Coste: 1,8 s con 8 890 nodos (el Clásico, ~1 s). Se descartó usar
  `vector_geom.fit_curve` tal cual: junta algo más pero tarda el triple con miles de nodos. Ojo: los segundos del
  informe de la batería salen inflados, porque `tracemalloc` encarece el código Python.
- **16-12-2026, fase 4 · F4.3: degradados en el Clásico** (`ai_core/vectorize/gradients.py`, sin Qt). Con
  `gradients` (Fiel y Máximo detalle por defecto; casilla «Degradados» en el diálogo; no en Plano —su estilo es
  de colores planos— ni en Dibujo animado): se rasteriza cada trazado (`path_mask`, par-impar) y se saca la zona
  que se ve de cada capa (son acumuladas: su trazado menos los de encima). En cada zona, color en Lab ~ lineal en
  (x, y); dirección = la de más cambio (primer vector singular del jacobiano); 5 paradas por tramos a lo largo de
  ella (SVG interpola en sRGB: con 3 se notaba). Solo si gana ≥ 2,5 ΔE de media al color plano y recorre ≥ 8 ΔE.
  Lo que más aporta es **fundir franjas**: el k-medias parte un degradado en bandas, y quitar una capa deja ver
  la de debajo en su zona, así que se quita si un degradado sobre las dos zonas explica el color casi igual
  (`MERGE_SLACK` 1,5 ΔE). SVG: `linearGradient` en `userSpaceOnUse`. VECTOR lo recibe como degradado nativo
  (`vector_paint`), editable con su editor; Graphics no tiene degradados en sus vectores: `svg_to_graphics_vector`
  pone el color medio de las paradas y lo cuenta (`flat_gradients`), y el diálogo lo avisa. Proveedor versión 2
  (no reutiliza cachés anteriores). Resultados: un cielo con sol pasa de 12 trazados y 5 KB a 2 trazados y 1 KB,
  con SSIM de 0,957 a 0,991; en la batería, «Degradados y ruido» de SSIM 0,869 a 0,888, de 32 a 18 trazados y
  −43 % de bytes; las demás no cambian. La meta de 0,92 no se alcanza en esa imagen: su ruido no es vectorizable
  y domina el SSIM; el umbral de la prueba sube a 0,85.
- **16-12-2026, fase 4 · F4.5: tope de la caché.** `Store.cleanup` además de la edad (14 días; fallidos 1 día)
  pone un tope de 1 GB (`MAX_BYTES`) a los trabajos temporales: si se pasa, borra los de último uso más antiguo
  (un acierto de la caché toca `job.json`, así que cuenta como uso). Nunca borra lo importado como vector editable
  (Graphics, VECTOR), lo guardado en la biblioteca ni lo que está en cola o en marcha; la entrada de la caché de un
  trabajo borrado desaparece con él. Se llama al crear el motor.
- **16-12-2026, fase 4 · F4.4: `vector_svg.parse_svg(…, untrusted=True)`** (el refuerzo del §7; avisada antes la
  sesión de VECTOR). Sin el parámetro todo sigue igual. Con él: DOCTYPE y entidades rechazados en todo el texto
  (no solo en los primeros 4 KB), límites de 20 MB, 200 000 elementos y 64 niveles (`_check_untrusted`, sin
  recursión) e imágenes solo dentro del SVG (`data:`): una ruta o `file:` nunca se lee del disco y queda en el
  informe como «imagen externa». El motor lo usa en `import_as("vector_nodes")`, aunque el SVG ya venga saneado.
  Propuesto a VECTOR para el SVG pegado del portapapeles (`vector_canvas`), que es suyo. Pruebas en
  `tests/test_vector_svg_untrusted.py`. **Con esto la fase 4 queda cerrada** (F4.1–F4.5).
- **16-12-2026, degradados en Graphics (tanda A).** El elemento `vector` de Graphics admite un degradado por
  trazado: `sp["grad"]` = {type linear (x1, y1, x2, y2) o radial (cx, cy, r, fx, fy), stops [{o, c}]} en
  coordenadas del viewbox (sigue al escalar y voltear sin más); `sp["fill"]` guarda siempre el color medio, que usa
  lo que no sabe de degradados (Buscatrazos, contornos, comprobar marca, versiones anteriores). Lo pinta
  `graphics_engine.path_brush` en `paint_element`, así que llega a lienzo, PNG/JPG, PDF, SVG y Flow; un `grad` mal
  formado vuelve al color plano. `G.set_path_fill(sp, color)` = color plano sin degradado. El vectorizado ya no los
  aplana: `svg_to_graphics_vector` los pasa a `grad` (métrica `gradients`) y el diálogo deja de avisar.
  Tanda B (cuando Graphics esté partido en G12): usar `set_path_fill` donde hoy se cambia el relleno de un trazado
  (propiedades, paletas, Estilos, Marca).
- **16-12-2026, degradados en Graphics (tanda B, tras G12).** Elegir un color para un trazado en Propiedades
  (`graphics_view_props._set_path`, con «(degradado)» junto al color si lo tiene) o con la Marca
  (`graphics_view_brand.apply_color`) usa `G.set_path_fill`: color plano, sin degradado. Los Estilos y paletas
  (`graphics_magic._walk_colors`) recolorean también las paradas del degradado, que así cambia con el resto.
  `brand_core` (apply, applications, logos, check) no toca los trazados de un vector de Graphics: no hace falta.
- **16-12-2026, Iconify con degradados.** `graphics_online.svg_to_vector` ya no rasteriza los gráficos con un
  degradado lineal o radial simple en el relleno: `_svg_gradients` los lee (paradas con color, opacidad y estilo,
  href heredado, objectBoundingBox o userSpaceOnUse, gradientTransform) y `_grad_for_graphics` los pasa a
  `sp["grad"]` en el viewbox (lineal exacto con cualquier afín; radial solo sin deformar), con `fill` = color medio.
  Siguen a PNG: máscaras, recortes, filtros, degradados en el trazo, `spreadMethod` reflect/repeat y radiales
  deformados. Pruebas en `tests/test_graphics_online_gradients.py` (QtSvg contra `paint_element`).

