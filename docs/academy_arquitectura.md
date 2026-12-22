# ACADEMY — diagnóstico y arquitectura (fase A)

Entregable de la fase A de PHOOTFLOW ACADEMY: auditoría del repositorio, piezas reutilizables, lo que falta,
arquitectura, modelo de datos, riesgos y plan por entregas. **No hay código.** La fase B empieza cuando esto quede
revisado.

Leyenda de estado, usada en todo el documento:

- **EXISTE**: está en el código y funciona.
- **PARCIAL**: hay una pieza aprovechable, pero no cubre lo que ACADEMY necesita.
- **PROPUESTA**: no existe; es lo que propone este documento.
- **NO EXISTE**: no hay nada, y no se propone construirlo todavía.

---

## 1. Diagnóstico de la arquitectura actual

La especificación de ACADEMY habla de organizaciones, comunidad, vídeos incrustados, IA que lee tutoriales y
créditos de IA. Esto es lo que hay de verdad en el repositorio (15/12/2026):

| Pregunta de la auditoría | Realidad | Estado |
|---|---|---|
| Plataforma | Programa de escritorio para Windows: Python + **PySide6 6.12 solo `PySide6-Essentials`**, numpy, OpenCV, Pillow y onnxruntime. Sin servidor propio salvo la función de licencias de Supabase. | — |
| Navegación | `Shell` (app.py:2779-3109): un `QStackedWidget` con los 7 entornos creados todos al arrancar, la píldora de entornos, el botón «Espacios» (Specialized Workspaces, carga perezosa), Ctrl+Tab, Ctrl+K y el menú ⚙. No hay `menuBar` global. | EXISTE |
| Abrir «entorno X con recurso Y» | No hay una API general. Lo más parecido es `Shell.open_from_flow(env, path)` (app.py:3179), con un `if` por entorno, y no cubre Events, Flow, Fashion ni los workspaces. | PARCIAL |
| Registro de extensiones | `workspaces/registry.py`: `Workspace` (dataclass congelada), `register()` con validación, `access()` contra los derechos y carga perezosa de la vista. Es **el único patrón de registro** del código. | EXISTE (sin commit) |
| Licencias y derechos | `derechos.py` + `entitlements.py`: catálogo versionado, derechos `environment.<e>.access`, `workspace.<x>.access` y de función (`ai.enhance`, `ai.vectorization`, `production.preflight`). `Entitlements.allowed(code)` y `can_enter(env)`. | EXISTE |
| ¿Se aplican los derechos? | Solo en los workspaces. Los 7 entornos **no** comprueban `can_enter`, y los derechos de función no se consultan en ningún sitio. | PARCIAL |
| Créditos o cuotas de IA | **No existen.** `docs/modelo_comercial.md` §3.5 reserva las tablas `recursos`, `cuotas` y `consumos` y la función `saldo()`, pero no se han hecho. | NO EXISTE |
| Usuarios, organizaciones, permisos entre personas | **No existen.** Hay una persona por equipo y una licencia. «Propiedad por organización» no tiene dónde apoyarse. | NO EXISTE |
| Atajos de teclado | Cada entorno crea sus `QShortcut` desde listas de tuplas escritas en el código (studio.py:475, edits.py:701, vector.py:970, flow.py:771…). Graphics tiene `shortcut_table()` (graphics.py:3167): una sola lista `(teclas, texto, función)` que sirve para atajos y ayuda. Vector reconoce las letras de herramienta a mano en `keyPressEvent`. Nada se guarda en disco ni se puede personalizar. | PARCIAL |
| Paleta de órdenes | `ui.CommandPalette` (ui.py:196) recibe `(icono, nombre, palabras clave, función)`. Solo la llena `Shell.command_palette` con unas 25 órdenes de Shell y Events. Sin ids, sin entorno y sin atajo. | PARCIAL |
| Ayuda dentro del programa | Solo listas de atajos en Edits (edits.py:1046) y Graphics («?»), tooltips y el asistente «¿Cómo editar esta sesión?» de Events. Ningún tutorial, recorrido ni consejo. | NO EXISTE |
| Presets | Cada entorno tiene el suyo: Events `session_presets` (JSON plano sobre `KEYS`), Studio `presets_studio` (dict parcial, importa Lightroom), LUT `luts.py` (`@phootflow/…`), plantillas, marca y estilos de texto de Graphics, perfiles de entrega de Flow, fabricantes de `production.Profiles`, estilos de Events (`styles.py`). Edits no tiene presets. | EXISTE (disperso) |
| Historial y deshacer | Studio `_push_history`/`_set` · Edits `_commit` sobre `EE.snapshot` · Graphics `commit()` sobre `_snap()` · Vector `vector_history` (transacciones, `canvas.do`) · Flow, Fashion y Tattoo `flow_history.History`. **Todos viven en la vista Qt**; las funciones del motor no pasan por el historial. Events no tiene deshacer: tiene `snapshot`/`apply_snapshot`. `propagate.Propagator.apply` escribe en disco sin deshacer. | EXISTE (por entorno) |
| Operaciones sin interfaz | Hay motores sin Qt bien separados: `studio_engine` (`new_settings`, `render`, `save`), `edits_engine` (`add_layer(doc, kind, …)` con `KINDS`), `graphics_engine` (`text_el`, `apply_template`, `apply_brand`…), `vector_ops` (todo con `tx`), `flow_model`, `fashion_doc`. | EXISTE |
| IA | Todo local (onnxruntime): YOLOX, YuNet, SFace, CLIP solo visión con embeddings de texto precalculados, Real-ESRGAN, GFPGAN, MediaPipe. `ai_core/` da `Job`/`JobQueue` genéricos y el motor de vectorizado con proveedores (`VectorProvider`, campo `local`), saneado obligatorio y caché. **Ningún modelo de lenguaje, transcripción ni API de IA en la nube.** | PARCIAL |
| Contenido externo con atribución | `graphics_online.py`: Iconify, Openverse, Pexels y fuentes, con filtro de licencias comerciales, caché local, ficha `.json` por recurso y `el["credit"]`. Es el precedente directo para tutoriales externos. | EXISTE |
| Vídeo | **No hay QtWebEngine ni QtMultimedia** (no vienen en `PySide6-Essentials`). No se puede incrustar YouTube ni reproducir un vídeo dentro del programa sin una dependencia nueva muy grande. No hay ningún código de oEmbed, YouTube ni Instagram. | NO EXISTE |
| Texto enriquecido | `QTextBrowser` (en Essentials) muestra Markdown (`setMarkdown`) y enlaces. Sirve para guías escritas. | EXISTE |
| Biblioteca de recursos | `flow_assets.Library`: referencias (no copias), colecciones, carpetas inteligentes, etiquetas, favoritos. Los ids salen de la ruta y los tipos de la extensión: no admite una URL sin cambiarla. | PARCIAL |
| Compartir | `drive.py`: subir, enlace de comentario, comentarios y respuestas. Sirve para pasar una receta como archivo, no para una comunidad. | PARCIAL |
| Pruebas | ~476 pruebas en `tests/`, sin red ni fotos reales; Qt en `offscreen`; la red se simula con `http.server` local. | EXISTE |

**Aviso de estado del repositorio.** `workspaces/`, `tattoo/`, `vector_snap.py`, los `admin_licencias_comercial*`
y muchos cambios de `app.py` no tienen commit, y otras sesiones trabajan en ellos ahora mismo (el registro de
workspaces es de la sesión de Tattoo). ACADEMY debe tocar `app.py` lo mínimo y vivir en un paquete propio.

### Conclusión del diagnóstico

1. La pieza que más falta **no es de ACADEMY**: es un **registro de acciones** común. Hoy cada entorno sabe lo que
   puede hacer solo dentro de su propio código (tuplas de atajos, menús, `keyPressEvent`). Sin ese registro, una
   receta no puede nombrar «la herramienta real», el gestor de atajos no puede cambiar teclas, la paleta Ctrl+K no
   ve los entornos y las equivalencias con otros programas no se pueden comprobar. Con él, todo lo demás se apoya
   en lo mismo.
2. Vídeo incrustado, IA que lea tutoriales, créditos, organizaciones y comunidad **no tienen base hoy**. No se debe
   prometer nada de eso en las primeras entregas.
3. Lo demás (motores, presets, historial, derechos, saneado de contenido externo, cola de trabajos) existe y se
   puede reutilizar sin duplicarlo.

---

## 2. Componentes reutilizables

| Necesidad de ACADEMY | Se reutiliza | Cómo |
|---|---|---|
| Patrón de registro | `workspaces/registry.py` | Mismo estilo para acciones: dataclass congelada, `register()` que valida, búsqueda por id. |
| Derechos | `derechos.GRANTS`, `entitlements.allowed()`, catálogo versionado, migraciones `00x_*.sql`, paridad con `derechos.ts` | Nuevos códigos `academy.*` en una composición nueva. Nada de licencias paralelas. |
| Acceso a entornos | `Entitlements.can_enter(env)`, `registry.access(ws)` | El ejecutor comprueba antes de abrir un entorno (hoy Shell no lo hace con los 7 entornos). |
| Abrir entorno y recurso | `Shell.switch`, `Shell.open_from_flow`, los `open_path`/`open_photo`/`open_folder` de cada vista | Generalizar `open_from_flow` en una sola función `Shell.open_in(env, recurso)`. |
| Paleta de órdenes | `ui.CommandPalette` | Se llena desde el registro de acciones: sin cambiar su interfaz. |
| Tabla de atajos con ayuda | `graphics.shortcut_table()` | Es el formato de partida del registro. Graphics es el piloto de la migración. |
| Paneles laterales | `ui.SideSheet`, `progress_panel.ExportProgress` (ventana no modal) | Panel del ejecutor y ficha del tutorial sin tapar el proyecto. |
| Guías escritas | `QTextBrowser.setMarkdown` | Tutoriales propios en Markdown, sin dependencias. |
| Historial | `_push_history`/`_set`, `_commit`, `commit`, `canvas.do`, `flow_history` | El ejecutor llama al envoltorio de la vista, nunca al motor directamente. |
| Presets | `session_presets`, `studio_engine` presets, `luts`, `graphics_engine.apply_template/apply_brand`, `graphics_textfx.apply_style`, `flow_render.DELIVERY`, `production.Profiles` | ACADEMY guarda **referencias** (`tipo` + id) y aplica con la función de cada motor. |
| Contenido externo | `graphics_online` (caché, filtro de licencias, ficha por recurso, crédito), `net.urlopen` | Mismo patrón para metadatos de tutoriales externos. |
| Trabajos en segundo plano | `ai_core.jobs.Job`/`JobQueue` | El analizador de tutoriales y la descarga de metadatos van como trabajos cancelables. |
| Proveedor de IA intercambiable | `ai_core/vectorize/provider.py` (`local`, `available()`) + `sanitize.py` | Mismo diseño para `ai_core/tutorials/`: proveedor que devuelve JSON, validado siempre. |
| Persistencia segura | Escritura atómica de `flow_store`/`flow_assets` | Recetas, versiones y marcadores. |
| Compartir archivos | `drive.share_link` | Compartir una receta como archivo `.pfrecipe` (antes de una comunidad). |
| Colecciones y etiquetas | `flow_assets` (colecciones, carpetas inteligentes) | Solo si se amplía con un tipo «url». Propuesta: **no** mezclar; ver §5. |

---

## 3. Componentes que faltan

| Componente | Estado | Comentario |
|---|---|---|
| Registro de acciones (`actions`) | NO EXISTE → PROPUESTA | Base de recetas, atajos, paleta, equivalencias y contexto. |
| API común «abrir en entorno» | PARCIAL → PROPUESTA | Generalizar `open_from_flow`. |
| Puerta de entrada a los 7 entornos | PARCIAL | Prevista en `modelo_comercial.md` §3.4 y sin hacer. ACADEMY la necesita al abrir entornos; conviene hacerla aparte. |
| Biblioteca de tutoriales | NO EXISTE → PROPUESTA | Fase B. |
| Metadatos de vídeos externos | NO EXISTE → PROPUESTA | Solo oEmbed público y datos escritos a mano; ver §7. |
| Reproducción incrustada | NO EXISTE | Se abre en el navegador. No se propone QtWebEngine; ver riesgos. |
| Recetas, versiones y editor secuencial | NO EXISTE → PROPUESTA | Fase C. |
| Ejecutor de recetas | NO EXISTE → PROPUESTA | Fase D. |
| Adaptadores de entorno (aplicar con deshacer) | NO EXISTE → PROPUESTA | Uno por entorno, sobre sus envoltorios de historial. |
| Gestor de atajos y perfiles | NO EXISTE → PROPUESTA | Fase E; necesita migrar cada entorno al registro. |
| Equivalencias con otros programas | NO EXISTE → PROPUESTA | Datos validados contra el registro. |
| Disposición contextual de paneles | NO EXISTE → PROPUESTA | Cada vista tendría que exponer su estado de paneles. |
| Biblioteca de presets unificada | NO EXISTE → PROPUESTA | Un índice de lectura sobre los presets que ya existen, no un sistema nuevo. |
| Analizador de tutoriales con IA | NO EXISTE | No hay modelo de lenguaje. Fase F, con decisión previa. |
| Créditos de IA | NO EXISTE | Previsto en `modelo_comercial.md` §3.5. Requisito de un analizador en la nube. |
| Usuarios, organizaciones y comunidad | NO EXISTE | Fase G; necesita cuentas y servidor que hoy no hay. |

---

## 4. Arquitectura propuesta

ACADEMY no es un entorno ni una aplicación aparte. Son **tres capas**, y solo la de arriba es de ACADEMY:

```
┌───────────────────────────────────────────────────────────────────────┐
│ ACADEMY (paquete academy/)                                            │
│  Biblioteca · Ficha · Recetas · Editor · Ejecutor · Equivalencias     │
│  Atajos (perfiles) · Contexto · Índice de presets · (Analizador IA)   │
└───────────────┬───────────────────────────────────────────────────────┘
                │ solo habla con ids de acción y referencias de preset
┌───────────────▼───────────────────────────────────────────────────────┐
│ Servicios comunes (nuevos, NO de Academy)                             │
│  actions/ (registro + adaptadores por entorno) · Shell.open_in()      │
│  Comprueban derechos con entitlements y deshacen con cada vista       │
└───────────────┬───────────────────────────────────────────────────────┘
                │ envoltorios de historial que ya existen
┌───────────────▼───────────────────────────────────────────────────────┐
│ Entornos y motores (sin cambios de comportamiento)                    │
│  Events · Studio · Edits · Graphics · Vector · Flow · Fashion · ws:*  │
└───────────────────────────────────────────────────────────────────────┘
```

### 4.1. Registro de acciones (`actions/`, servicio común) — PROPUESTA

Sin Qt en el núcleo (`actions/registry.py`), como `workspaces/registry.py`:

```python
@dataclass(frozen=True)
class Action:
    id: str            # "graphics.text.add", "studio.preset.apply", "vector.tool.pen"
    env: str           # "graphics" | … | "ws:tattoo" | "shell"
    name: str          # «Añadir texto» (español, lo que ve el usuario)
    kind: str          # "tool" | "command" | "toggle" | "apply" | "navigate" | "panel"
    keywords: tuple    # para Ctrl+K y para el analizador
    keys: tuple        # atajo por defecto ("T",) o ("Ctrl+Shift+O",)
    scope: str         # "global" | "env" | "tool"
    params: dict       # esquema declarativo: {"amount": {"type": "float", "min": 0, "max": 100}}
    effect: str        # "none" | "view" | "document" | "disk" | "destructive"
    undo: str          # "history" (pasa por el historial) | "snapshot" | "none"
    grant: str | None  # derecho necesario además del entorno ("ai.enhance"…)
```

- Cada entorno declara sus acciones en un módulo `actions/<entorno>.py` (o en su propio archivo, como hace
  `tattoo/workspace.py`), **con el mismo texto que ya usa en menús y atajos**.
- La parte con Qt (`actions/bind.py`) conecta un id con la función de la vista viva cuando la vista existe:
  `bind(action_id, view, fn)`. Así los `QShortcut` de cada entorno se crean desde el registro y no desde tuplas.
- Primer piloto: **Graphics**, porque `shortcut_table()` ya es casi el formato. Después Vector y Studio.
- Lo que consigue: Ctrl+K con todas las acciones de todos los entornos, la ayuda de atajos generada, perfiles de
  teclado y recetas que nombran herramientas reales. Una prueba puede comprobar que **toda acción citada en una
  receta o en una equivalencia existe**.

### 4.2. Adaptadores de entorno — PROPUESTA

Un adaptador por entorno (`actions/adapters/<entorno>.py`) aplica una acción con parámetros **a través del
historial de la vista**:

| Entorno | Camino que deshace | Nota |
|---|---|---|
| Studio | `_push_history(label)` + cambio de `cur.settings`, o `_set(key, value, final=True)` | Aplicar preset = `apply_preset`. |
| Edits | cambiar `self.doc` + `_commit(label)` | `EE.add_layer(doc, kind, …)`, ajustes de `edits_adjust.ADJUSTMENTS`. |
| Graphics | cambiar `self.d` + `commit()`; `_add(el)` ya lo hace | `apply_template`, `apply_brand`, `textfx.apply_style`. |
| Vector | `canvas.do(label, fn(tx))` con `vector_ops` | Ya es transaccional. |
| Flow, Fashion, ws:tattoo | `commit(label, key)` sobre `flow_history` | — |
| Events | **sin deshacer**: `snapshot()` antes, `apply_snapshot()` para volver | Analizar y exportar mueven archivos: `effect="disk"` y confirmación siempre. |
| `propagate` | **sin deshacer**, escribe en disco | `effect="destructive"`: nunca automático. |

Una receta nunca llama a un motor sin interfaz sobre el proyecto activo: siempre al adaptador. Así se respetan
deshacer, guardado automático y versiones.

### 4.3. `Shell.open_in(env, recurso=None)` — PROPUESTA

Una sola función que sustituye el `if` de `open_from_flow` (que pasa a llamarla), comprueba
`can_enter`/`registry.access`, guarda la vista que se deja (como ya hace `switch`) y abre el recurso. La necesitan
Flow, Tattoo y ACADEMY.

### 4.4. Paquete `academy/` — PROPUESTA

| Módulo | Qt | Qué hace |
|---|---|---|
| `academy/model.py` | No | Tutoriales, fuentes, recetas, pasos, versiones, ejecuciones, marcadores. Validación y migración por `schema`. |
| `academy/store.py` | No | Disco: `%APPDATA%\PhootFlow\academy\` + contenido incluido en `assets/academy/`. Escritura atómica. |
| `academy/sources.py` | No | Fuentes externas: reconoce la plataforma por URL, oEmbed público (YouTube), datos manuales, caché. |
| `academy/recipe.py` | No | Valida una receta contra el registro de acciones (ids, parámetros, derechos); degrada pasos desconocidos. |
| `academy/runner.py` | No | Máquina de estados del ejecutor (paso actual, avanzar, volver, pausar, cancelar, registro). No toca Qt. |
| `academy/equivalences.py` | No | Tabla programa → concepto → acciones, con nivel de equivalencia. |
| `academy/shortcuts.py` | No | Perfiles (`action_id → teclas`), conflictos por ámbito, exportar e importar. |
| `academy/presets_index.py` | No | Índice de lectura de los presets que ya existen, con su tipo y su función de aplicar. |
| `academy/ui/library.py` | Sí | Ventana no modal: Descubrir, Tutoriales, Mi aprendizaje, Recetas, Presets, Mis recetas. |
| `academy/ui/card.py` | Sí | Ficha del tutorial (Markdown en `QTextBrowser`, enlace al original, receta asociada). |
| `academy/ui/builder.py` | Sí | Editor secuencial de pasos. |
| `academy/ui/runner_panel.py` | Sí | Panel lateral flotante sobre el entorno activo. |
| `ai_core/tutorials/` | No | Fase F: proveedor de análisis con el diseño de `ai_core/vectorize`. |

**Entrada en la interfaz:** un botón «Academy» en la barra superior, junto a «Espacios», y entradas en Ctrl+K
(«Aprender…», «Reproducir receta…», «¿Dónde está … de Photoshop?»). La biblioteca es una **ventana no modal**, no
una página del `QStackedWidget`: el proyecto actual sigue abierto y visible detrás. El ejecutor es un panel
flotante anclado al lado del entorno activo.

### 4.5. Ejecutor (Workflow Runner) — PROPUESTA

- Tres tipos de paso, exactamente como pide la especificación:
  - **MANUAL**: texto, imagen y, si hay, botón «Llévame» (abre el entorno y la herramienta). No cambia el documento.
  - **ASSISTED**: prepara (entorno, herramienta, panel, parámetros propuestos a la vista) y **el usuario confirma**.
  - **AUTOMATED**: aplica con el adaptador. Solo si la acción tiene `undo="history"` y `effect` ≤ `document`.
- Reglas de seguridad:
  - Antes del primer paso que modifica: aviso de qué proyecto y qué foto o documento se va a tocar.
  - Todo paso con `effect="disk"` o `"destructive"` se degrada a ASSISTED con confirmación explícita, aunque la
    receta diga AUTOMATED.
  - Las recetas que no son propias ni incluidas entran como «no revisadas»: sus pasos automáticos se ejecutan como
    asistidos hasta que el usuario las revise.
  - «Deshacer la receta» vuelve, con el historial de la vista, al punto anterior al primer paso.
- Registro: cada ejecución en `academy\ejecuciones\<fecha>_<id>.jsonl` (paso, acción, parámetros, resultado,
  confirmación). Nunca contiene contenido del proyecto, solo rutas relativas e ids.
- El ejecutor comprueba `can_enter` y el `grant` de cada acción antes de ofrecer el paso. Si falta, explica qué
  producto lo incluye (`entitlements.offered_by`), como hacen los workspaces.

**Cómo quedó en D2 (16/12/2026).**
- «Hazlo por mí» siempre necesita un clic: un paso automático no pregunta, pero tampoco se encadena solo con el
  siguiente. Asistido, `disk` y lo que no se puede deshacer con la receta se preguntan antes.
- Protocolo de historial en `actions.bind`: `bind(env, …, history=objeto)` con `token()` (documento abierto y su
  estado, o None), `rollback(token)` (vuelve a ese estado **como un paso más** del historial de la vista: Ctrl+Z lo
  rehace; False si el documento ya es otro) y `describe()` (para el aviso). Lo ponen los 7 módulos (22/12/2026):
  Graphics (`graphics._RecipeHistory`) y el `RecipeHistory` de `studio_actions`, `edits_actions`, `vector_actions`,
  `fashion_actions`, `flow_actions` y `events_actions`. Events no tiene Ctrl+Z: el suyo guarda las marcas de las
  fotos (conservar, motivo del descarte, favorita) y las devuelve tal cual; sus acciones siguen con `undo="none"`,
  así que sus pasos se preguntan. Un entorno sin historial hace preguntar sus pasos de documento y no se deshacen con
  la receta. Probado con la vista real en `tests/test_academy_doitforme.py`.
- Si la acción no cambió el documento (agrupar sin nada elegido), el paso no se da por hecho y se dice por qué.
- «Deshacer la receta» vuelve al estado de antes del primer cambio: también se pierde lo que el usuario hiciera a
  mano en ese documento mientras tanto (se avisa; Ctrl+Z lo recupera).
- Los parámetros de los pasos todavía no se pasan: ninguna acción del registro los declara (llegará con C3).

### 4.6. Disposición contextual — PROPUESTA

No hay hoy un sistema de paneles. Se propone un protocolo opcional por vista:

```python
def layout_state(self) -> dict      # paneles visibles, pestaña activa, herramienta
def apply_layout(self, d: dict)     # aplica sin guardar en QSettings
```

ACADEMY guarda el estado antes de la receta y lo devuelve al terminar o cancelar. Las preferencias del usuario
(`QSettings`) no se tocan salvo con «Guardar esta disposición». Se hace entorno a entorno, empezando por Graphics.

### 4.7. Atajos y perfiles — PROPUESTA

- Un perfil es un JSON `{"id", "name", "inspired_by", "bindings": {action_id: [teclas]}}`. El perfil «PhootFlow»
  sale de los `keys` del registro; los demás solo guardan **diferencias**.
- Perfiles inspirados en hábitos de Photoshop, Lightroom, Illustrator, Premiere, DaVinci Resolve y Affinity: se
  escriben a mano como equivalencias funcionales de teclas (por ejemplo, la letra de la herramienta pincel). Sin
  nombres de marca en la interfaz más allá de «estilo de teclado parecido a …», sin iconos ni textos copiados.
- Conflictos: dos acciones con la misma tecla en el mismo ámbito (global, entorno, herramienta). Se avisan al
  editar y en una prueba sobre cada perfil incluido.
- Cambiar de perfil vuelve a crear los `QShortcut` desde el registro: las herramientas no cambian.
- Solo cubre las acciones ya migradas al registro. Las demás conservan sus teclas y se marcan como «no
  personalizable todavía».

### 4.8. Equivalencias con otros programas — PROPUESTA

Datos en `assets/academy/equivalencias/*.json`:

```json
{"program": "photoshop", "concept": "Máscara de capa",
 "actions": ["edits.layer.mask.add"], "level": "aproximada",
 "differences": "En Edits la máscara es paramétrica: …", "recipes": ["mascara-retrato"]}
```

- `level`: `exacta`, `aproximada`, `parcial` o `no_existe`. «Exacta» solo cuando se ha comprobado a mano.
- Una prueba falla si una equivalencia cita una acción o receta que no existe: así la tabla **no puede mentir**
  cuando cambia el código.
- `no_existe` es una respuesta válida y útil: alimenta la lista de lo que pide la gente (principio fundamental).

### 4.9. Índice de presets — PROPUESTA

No es otro sistema de ajustes. Es un índice de lectura: `{"type": "studio_preset", "ref": "Retrato cálido"}`,
`{"type": "lut", "ref": "@phootflow/…"}`, `{"type": "graphics_template", "ref": …}`, `{"type": "events_preset",
…}`, `{"type": "production_profile", …}`, `{"type": "flow_delivery", …}`. Cada tipo tiene su función de listar
y su acción de aplicar en el registro. Edits no tiene presets: se queda fuera hasta que los tenga.

### 4.10. Analizador de tutoriales — PROPUESTA (fase F, con decisión previa)

- Entrada: **el texto que pega el usuario** (descripción, notas, transcripción que él tenga) y la URL. El programa
  no descarga vídeos ni transcripciones de plataformas.
- Salida: un borrador de receta en JSON con, por cada dato, `status`: `identificado` (cita literal del texto),
  `inferido` (con razón) o `desconocido`; `confidence` 0–1 y `needs_review: true` siempre.
- El vocabulario está cerrado: la salida solo puede nombrar ids del registro de acciones; lo demás queda como paso
  MANUAL con texto. Validación con `academy/recipe.py`, igual que `sanitize.py` con los SVG.
- Proveedores detrás de un protocolo como `VectorProvider` (`local`, `available()`):
  1. **«Asistido sin IA»** (primero, local, sin dependencias): busca en el texto palabras clave de las acciones y
     números con unidad (`+0,7 EV`, `30 %`, `f/1.8`) y propone pasos que el usuario confirma.
  2. Modelo de lenguaje local (GGUF/ONNX): cientos de MB a varios GB, nueva DLL con Smart App Control. Por
     decidir.
  3. Modelo en la nube: el texto sale del equipo (consentimiento explícito cada vez) y **requiere antes los
     créditos de `modelo_comercial.md` §3.5**.
- El texto externo es dato: nunca se ejecuta nada de lo que diga, y el borrador nunca se ejecuta sin revisión.

---

## 5. Modelo de datos propuesto

Todo es JSON con `schema` y escritura atómica, como el resto de PhootFlow. No se crean usuarios, proyectos,
activos ni presets nuevos: se referencian.

| Entidad (de la especificación) | Propuesta | Dónde |
|---|---|---|
| AcademyTutorial | `{id, schema, title, summary, body_md, level, minutes, result, categories[], envs[], workspaces[], actions[], programs[], sources[], recipes[], author, origin, version, premium}` | `assets/academy/tutoriales/*.json` (incluidos) y `academy\tutoriales\*.json` (propios) |
| TutorialSource | dentro del tutorial: `{url, platform, creator, title, description, thumbnail, duration, embed: "allowed"\|"link_only"\|"unknown", availability, fetched, license_note}` | — |
| TutorialCategory | `{id, name, parent, icon}` en un archivo de datos, **no en el código** | `assets/academy/categorias.json` + propias |
| TutorialStep | Los pasos explicativos son pasos MANUAL de la receta asociada; un tutorial sin receta lleva su texto en `body_md` | — |
| WorkflowRecipe | `{id, schema, name, description, image, tutorials[], envs[], workspaces[], requires: {grants[], min_version}, inputs, result, author, origin, reviewed, created, version}` | `academy\recetas\<id>\receta.json` |
| WorkflowStep | `{id, kind: manual\|assisted\|automated, env, action\|null, params, text_md, confirm, layout\|null, preset\|null}` | dentro de la receta |
| WorkflowVersion | copia íntegra por versión, con límite, como `flow\versiones` | `academy\recetas\<id>\v<n>.json` |
| WorkflowExecution / ExecutionStep | líneas JSONL `{t, recipe, version, step, action, params, result, confirmed}` | `academy\ejecuciones\` |
| ShortcutProfile / ShortcutBinding | `{id, name, inspired_by, bindings{action_id: [teclas]}}` | `assets/academy/atajos/` + `academy\atajos\` |
| ContextualWorkspaceLayout | `{env, panels{…}, tool}`, el que devuelve `layout_state()` | dentro del paso o la receta |
| PresetReference | `{type, ref}` | dentro de pasos y del índice |
| TutorialBookmark | `{tutorial, favorite, later, seen, progress, last}` | `academy\mi_aprendizaje.json` |
| Equivalence | `{program, concept, actions[], level, differences, recipes[]}` | `assets/academy/equivalencias/` |

Relaciones pedidas, todas cubiertas: un tutorial con varias recetas (`recipes[]`) y una receta de varios tutoriales
(`tutorials[]`); varios entornos y workspaces por receta; versiones independientes; presets compartidos por
referencia.

**Propiedad y permisos por organización: NO EXISTE.** Hoy hay un usuario por equipo. Se dejan `author` y `origin`
(`incluida`, `propia`, `importada`, `comunidad`) para no tener que migrar cuando haya cuentas.

**Por qué no meterlo en `flow_assets`.** La biblioteca de Flow es de archivos (ids por ruta, tipo por extensión,
vínculos ok/modificado/falta). Un tutorial es una URL con metadatos y una receta es un documento con versiones.
Forzarlo rompería sus supuestos. ACADEMY usa su propio almacén con el mismo estilo de escritura atómica.

---

## 6. Integraciones necesarias

| Con | Qué hace falta | Toca |
|---|---|---|
| Shell | Botón «Academy», entradas de Ctrl+K desde el registro, `open_in()` | `app.py` (poco, y coordinado con las otras sesiones) |
| Cada entorno | Declarar sus acciones y migrar sus atajos al registro; adaptador con deshacer; `layout_state`/`apply_layout` opcional | Un entorno por entrega |
| Specialized Workspaces | Pueden declarar acciones igual que los entornos (`env="ws:tattoo"`) y recetas con `workspaces[]` | `workspaces/registry.py` (de la sesión de Tattoo): solo un campo opcional `actions` |
| Derechos | Códigos `academy.*` en `derechos.GRANTS`, composición nueva (`@2`), migración `004_academy.sql`, paridad en `derechos.ts`, prueba de paridad | `derechos.py`, `servidor_licencias/` |
| AI Core | `ai_core/tutorials/` con el patrón de proveedores; `Job`/`JobQueue` para metadatos y análisis | Fase F |
| Red | `net.urlopen` para oEmbed; sin red, todo sigue funcionando con lo guardado | `academy/sources.py` |
| Drive | Compartir una receta como archivo (antes de la comunidad) | `drive.share_link` |

### Derechos propuestos (configurables, sin decidir precios)

| Código | Tipo | Para |
|---|---|---|
| `academy.library` | función | Biblioteca y tutoriales incluidos |
| `academy.premium` | función | Tutoriales marcados `premium` |
| `academy.runner` | función | Ejecutor de recetas |
| `academy.builder` | función | Crear y editar recetas |
| `academy.ai_analyzer` | función | Analizador con IA (si hay proveedor de IA real) |
| `academy.publish` | función | Publicar recetas (fase G) |
| `academy.community` | función | Comunidad (fase G) |

Qué producto los incluye se decide en el catálogo, no en el código. Dos decisiones abiertas: (1) los tokens v1
dan hoy **todo**; ¿también ACADEMY? (2) Los derechos de función no se aplican aún en ningún sitio: ACADEMY sería el
primero. Conviene hacer antes (o a la vez) la puerta de los 7 entornos que ya está prevista.

---

## 7. Vídeo, derechos de autor y plataformas

- **No se descarga, copia ni guarda contenido externo.** Se guarda la URL, los metadatos y, como caché de
  visualización, la miniatura que dé el endpoint oficial (a confirmar en las condiciones de cada plataforma antes
  de la fase B; si no está claro, no se guarda miniatura).
- **YouTube:** oEmbed público (`https://www.youtube.com/oembed?url=…&format=json`) sin clave: título, autor,
  miniatura. No da la duración (sería la Data API con clave). Reproducción: se abre en el navegador
  (`QDesktopServices.openUrl`).
- **Instagram:** su oEmbed exige una app de Meta con token y revisión. En la primera versión: **solo enlace** y
  metadatos escritos a mano por quien añade el tutorial (`embed: "link_only"`).
- **Otras plataformas:** `platform: "other"`, enlace y datos manuales.
- **Vídeos propios:** sin QtMultimedia no se reproducen dentro. Se enlazan (por ejemplo a un canal propio) o se
  usan guías escritas con imágenes.
- **Incrustar dentro del programa** necesitaría `PySide6-Addons` (QtWebEngine = Chromium, ~150–200 MB y muchas DLL
  que Smart App Control puede bloquear) y aun así cada plataforma decide si permite incrustar. **No se propone.**
- Atribución siempre visible en la ficha (creador, plataforma, enlace), como `el["credit"]` en Graphics.
- La ficha deja claro qué parte es del creador original y qué parte (la receta) es de PhootFlow.

---

## 8. Riesgos técnicos

| Riesgo | Gravedad | Mitigación |
|---|---|---|
| Migrar los atajos de 7 entornos al registro rompe teclas que ya funcionan | Alta | Un entorno por entrega; prueba que compara las teclas antes y después; Graphics primero. |
| `app.py` está muy tocado y sin commit por otras sesiones | Alta | ACADEMY en su paquete; en `app.py` solo el botón, Ctrl+K y `open_in`; hacerlo cuando esos cambios estén en `main`. |
| El historial vive en las vistas: un ejecutor que llame a motores se salta el deshacer | Alta | Solo adaptadores; prueba por adaptador que «aplicar + deshacer» deja el documento igual. |
| Events y `propagate` no tienen deshacer | Alta | `effect="disk"`/`"destructive"` ⇒ nunca automático; instantánea de Events antes. Respeta las reglas «nunca borrar originales». |
| Prometer IA que no existe | Alta | Analizador en fase F, primero «asistido sin IA»; la interfaz dice lo que se ha identificado y lo que no. |
| Recetas maliciosas o rotas | Media | Formato declarativo sin código ni expresiones; ids cerrados; parámetros validados por esquema; importadas = no revisadas. |
| Equivalencias que dejan de ser verdad | Media | Prueba que comprueba ids; `level` honesto; revisión al cambiar acciones. |
| Contextual UI deja la interfaz en un estado raro | Media | Guardar y restaurar siempre, también al cancelar y al cerrar el programa con una receta a medias. |
| Plataformas que cambian sus condiciones o su oEmbed | Media | Solo enlaces como mínimo garantizado; los metadatos son caché opcional. |
| Licencias: códigos nuevos sin paridad con el servidor | Media | Mismo proceso que `003_catalogo.sql` y `test_derechos.py`. |
| Tamaño del programa | Baja (si se sigue esto) | Ninguna dependencia nueva en las fases B–E. |
| Comunidad sin cuentas ni moderación | Muy alta | No empezar la fase G hasta que existan cuentas en el servidor. |

---

## 9. Dependencias con otros entornos y trabajos

- **Registro de workspaces** (sesión de Tattoo, sin commit): ACADEMY solo le añadiría un campo opcional. Esperar a
  que esté en `main`.
- **Puerta de entrada de los 7 entornos** (`modelo_comercial.md` §3.4, sin hacer): la necesita el ejecutor.
- **H5 «extraer servicios»** de la hoja de ruta: el registro de acciones es un servicio común y encaja ahí, no
  dentro de ACADEMY.
- **Créditos** (`modelo_comercial.md` §3.5): solo para el analizador en la nube.
- **Edits sin presets**: el índice de presets lo deja fuera hasta que existan.
- **Flow** (`docs/flow.md`) y **Fashion** (fase 1): acciones y recetas cuando estabilicen sus interfaces.

---

## 10. Plan por entregas

Cada entrega es pequeña, se prueba sola y no deja nada roto.

| # | Entrega | Contenido | Depende de | Complejidad |
|---|---|---|---|---|
| A | Auditoría y diseño | Este documento | — | Hecha |
| B1 | Modelo y almacén | **Hecho (15/12/2026):** `academy/model.py`, `store.py`, categorías como datos, «Mi aprendizaje»; pruebas | — | Baja |
| B2 | Biblioteca y fichas | **Hecho (15/12/2026):** ventana no modal (Descubrir, Tutoriales, Mi aprendizaje), filtros por entorno, workspace, categoría y nivel, favoritos, «para luego», historial, relacionados; guías en Markdown; botón «Academy» y Ctrl+K | B1 | Media |
| B3 | Fuentes externas | **Hecho (15/12/2026):** `academy/sources.py`: URL canónica sin rastreo, oEmbed público de YouTube y Vimeo (solo título, autor, miniatura de hosts conocidos y duración; nunca el `html`), Instagram, TikTok y otras solo enlace; «Rellenar desde el enlace» en el editor (no pisa lo escrito) y «Actualizar datos» en la ficha, en segundo plano; borrado/privado = «No disponible»; sin red = lo guardado; miniaturas solo en memoria | B1 | Baja-media |
| B4 | Contenido propio inicial | **Hecho (15/12/2026):** 15 guías incluidas sobre funciones que **ya existen** (Events ×5, Studio ×3, Edits ×2, Graphics ×2, Vector ×2 y vectorizar), generadas con `tools/crear_guias_academy.py`; botones, menús y teclas comprobados en el código y, en Graphics, contra el registro; la guía se ve entera en la ficha | B2 | Baja (trabajo editorial) |
| C0 | Registro de acciones | **Hecho (15/12/2026):** `actions/registry.py` + `bind.py`; piloto Graphics (sus atajos, menús y ayuda salen del registro, mismas teclas); Ctrl+K desde el registro | — | Alta |
| C1 | Recetas | **Hecho (15/12/2026):** `academy/recipe.py` (formato con pasos declarativos, validación de acciones, entorno de cada paso y parámetros contra el esquema de la acción; `effective_kind`/`plan` con las reglas de §4.5 —acción desconocida o gesto = manual; disco, destructivo o sin deshacer = asistido; sin revisar = asistido; además, efecto none/view puede ser automático sin historial—; `required_grants`, `too_new`) y recetas en el almacén (`recetas/<id>/receta.json`, últimas 20 versiones en `v<n>.json`, restaurar, duplicar sin «lavar» la confianza, exportar/importar `.pfrecipe` como «importada» sin revisar y sin pisar ids, `recipes_for`); sin interfaz aún (C2) | B1, C0 | Media |
| C2 | Editor secuencial | **Hecho (15/12/2026):** `academy/ui/builder.py` (`RecipeEditor`, `edit_recipe`): datos y tutoriales de la receta, pasos (añadir, duplicar, subir, bajar, quitar, arrastrar), tipo pedido, entorno, acción del registro con buscador, parámetros generados del esquema (`ParamsForm`), texto Markdown, «pedir confirmación» y, por paso, **cómo se hará de verdad** con su motivo; conserva lo que no conoce; no guarda sin nombre y avisa del resto. Estilo de `docs/estilo_comun.md`. Entrada provisional: Ctrl+K «Academy: crear una receta…» (`Shell.new_recipe`); el sitio de recetas en la ventana lo pone la sesión del estilo con la ventana A | C1 | Media |
| C3 | Más entornos en el registro | Vector, Studio, Edits, luego Flow, Fashion, Events y workspaces | C0 | Los 7 módulos hechos; Flow el último (22/12/2026, `actions/flow.py` + `flow_actions.py`); faltan los workspaces |
| D1 | Ejecutor guiado | Máquina de estados, panel flotante, pasos MANUAL y «Llévame» con `Shell.open_in`, derechos | C1 | Hecho (16/12/2026) |
| D2 | Adaptadores con deshacer | Pasos ASSISTED y AUTOMATED para Graphics y Vector primero; deshacer la receta; registro de ejecuciones | D1, C3 | Hecho en los 7 módulos (Graphics 16/12/2026; los demás 22/12/2026) |
| E1 | Gestor de atajos | **Hecho (22/12/2026):** `academy/shortcuts.py` (perfiles incluidos y propios, activo, conflictos al editar, `.pfatajos`, ayuda en vigor), `actions/keymap.py` + `keys_for`, editor `shortcuts_ui.py`. Flow y Fashion ya instalan sus teclas con `keys_for`; Vector (64 teclas `via="host"`), Supr/Retroceso de los lienzos y las del Shell aún no se pueden cambiar | C0, C3 | Media |
| E2 | Perfiles «parecidos a…» | Mapas de teclas escritos a mano y probados sin conflictos | E1 | Media |
| E3 | Equivalencias | Datos + búsqueda «¿Dónde está…?» + prueba de ids | C0 | Media |
| E4 | Índice de presets | Listar y aplicar los presets existentes desde recetas y biblioteca | C0 | Media |
| E5 | Interfaz contextual | `layout_state`/`apply_layout`, Graphics primero | D1 | Alta |
| F1 | Analizador asistido sin IA | **Hecho (22/12/2026):** `academy/analyzer.py` (proveedor «Asistido sin IA»: acciones del registro por nombre o palabras, preferencia por el programa nombrado, números con unidad, validación con `recipe.validate`, borrador importado y sin revisar) y «Desde un tutorial…» en el editor de recetas (`academy/ui/analyze_ui.py`) | C1 | Media |
| F2 | Analizador con IA | Proveedor local o en la nube, tras decidir modelo y créditos | F1, créditos | Muy alta |
| G | Comunidad | Cuentas, publicar, valorar, comentar, seguir, moderar, denunciar | servidor con cuentas | Muy alta |

Orden recomendado: **B1 → B2 → B3 → B4** (algo útil y visible sin tocar los entornos) y, en paralelo cuando
`app.py` esté estable, **C0** (el registro, que vale por sí solo para Ctrl+K y atajos). Después C1–C2, D1, D2.

---

## 11. Decisiones que necesita David antes de la fase B

1. ¿El registro de acciones se hace como servicio común (recomendado, encaja con H5) o se espera y ACADEMY empieza
   solo con guías y recetas manuales?
2. ¿Los tokens v1 dan acceso a ACADEMY como dan acceso a todo lo demás?
3. Vídeo: confirmar «abrir en el navegador» y no incrustar (no añadir QtWebEngine).
4. Analizador: confirmar que la primera versión es local y sin modelo de lenguaje.
5. Nombre en la interfaz: ¿«Academy» o «Academia»? (la interfaz está en español).
