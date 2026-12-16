# WORKSPACE CONTEXT ENGINE — FASE 0: auditoría y plan

Estado: auditoría hecha (15/12/2026); **fase 1 hecha** (ver §10). Este documento responde a las 10 preguntas de la fase 0 y
propone el plan por fases ajustado a lo que **ya existe**. Las decisiones abiertas para David están en §9.

---

## 1. Resumen en cinco líneas

1. El esqueleto ya está: `workspaces/registry.py` (registro + `access()` con licencias), la puerta única
   `Shell.switch`, el menú «Espacios», `entitlements` y el préstamo de vistas (`borrow_view`).
2. **Solo hay un Specialized Workspace real: TATTOO STUDIO.** Los otros 14 de la lista no existen en el código
   ni en el catálogo de derechos; por la regla del encargo («no crear registros ficticios») no se pueden
   recomendar como workspaces todavía.
3. Lo que hoy hace de «workspace contextual» en Events son los **tipos de sesión** (`session_setup.TYPES`:
   boda, comunión, fiesta, discoteca, deporte, retrato, exterior), la **IA de tipo de evento** (CLIP local,
   `scene_ai`, `styles.detect_scene`) y los **ajustes guardados** (`session_presets`). No hay que duplicarlos.
4. Por tanto el motor debe recomendar **destinos**: un workspace registrado, un entorno (Events, Studio,
   Graphics, Flow…) o un tipo de sesión/perfil de Events. Cuando SPORTS o NIGHTLIFE existan, entran solos
   declarando sus señales en su registro.
5. Todo local: no hay organizaciones, ni usuarios múltiples, ni base de datos de proyectos en la app. La IA
   es CLIP en el propio equipo; ninguna foto sale del PC.

---

## 2. Respuestas a las 10 preguntas

### 2.1 ¿Cómo funciona EVENTS al abrir carpetas?

Hay tres caminos, todos en `app.py`:

| Entrada | Recorrido |
|---|---|
| «Abrir carpeta…» / Ctrl+O | `Shell.open_folder` → diálogo de carpeta → **`ModeDialog`** (elige entorno: Events, Studio, Edits, Graphics + combo de «Ajustes de la sesión») → `Main.open_session(d, preset=…)` → si la sesión es nueva, `open_setup(start=True)` abre «¿Cómo quieres editar esta sesión?» |
| Doble clic en `<sesión>.phootflow` | `main()` → `Shell.open_session_file` → `SF.read` → `Main.open_session(src, out)` |
| Cambiar de entorno | `Shell.switch(env)` conserva la carpeta (`self.folder` / `events.src`) y la abre en Studio, Edits o Graphics |

`Main.open_session` (app.py:2495): pone la carpeta, aplica el perfil elegido o el de la sesión
(`<salida>/.phootflow/ajustes.json`), y si hay trabajo guardado (`E.has_saved_work`) relanza el análisis desde la
caché para recuperar revisión, recortes y looks. **Nada se mueve ni se copia al abrir.**

Lo que ya existe y es la base del selector: **`ModeDialog` ya es un selector de entorno al abrir carpeta**, y
**`SessionSetupDialog` ya es un selector de «tipo de trabajo» con preconfiguraciones a la izquierda**. El
selector contextual debe crecer desde ahí, no añadirse como un tercer diálogo.

### 2.2 ¿Cómo está implementado el WorkspaceShell?

No hay una clase `WorkspaceShell`: es `Shell(QMainWindow)` (app.py:2853).
- Cabecera: «Abrir carpeta», píldora de 7 entornos, botón **«Espacios»** (`_workspace_button`, menú que se
  rellena al abrirse con `WS.all_workspaces()` y candado + motivo si `access()` lo niega), Academy, Ctrl+K, ⚙.
- `QStackedWidget` con una vista por entorno; las vistas de workspace se crean al entrar
  (`_workspace_view`, `Workspace.view_class()(CFG_DIR, shell)`).
- **`switch(env)` es la única puerta**: pide `access()` para `ws:<id>`, devuelve vistas prestadas, guarda la
  vista que se deja, abre la carpeta común en el entorno de destino y recuerda `env` en `QSettings`.
- `borrow_view`/`return_views`: un workspace usa la **misma** VectorView/GraphicsView, sin segundo editor.

### 2.3 ¿Existe ya algún sistema de selección de workspaces?

Sí, por piezas, ninguna contextual:

| Pieza | Qué elige | Contextual |
|---|---|---|
| `ModeDialog` | entorno al abrir carpeta + perfil de Events | No (Events siempre destacado) |
| Menú «Espacios» y Ctrl+K | workspace registrado | No |
| `SessionSetupDialog` + `SS.TYPES` + `SS.propose` | tipo de sesión y sus valores | Sí, «Automático» con la IA tras analizar |
| `styles.detect_scene` + `scene_ai` | tipo de evento por voto de fotos | Sí, pero solo después de analizar |
| `QSettings("env")` | último entorno | Memoria mínima, no por proyecto |

### 2.4 ¿Cómo se registran los Specialized Workspaces?

`workspaces.registry.register(Workspace(...))` al importar un módulo listado en `_BUILTIN` (hoy solo
`"tattoo.workspace"`). `Workspace` es un dataclass congelado: `id`, `name`, `icon`, `tip`, `grant`, `product`,
`requires` (entornos), `view` («módulo:Clase», import perezoso), `keywords`, `file_ext` y **`extra` (dict libre,
sin usar)**. `register` valida que el derecho exista en `derechos.GRANTS` y que los entornos existan.
Consecuencia: **un workspace no puede registrarse sin su derecho en el catálogo**, lo que impide de raíz los
registros ficticios.

### 2.5 ¿Cómo se consultan permisos y licencias?

`entitlements.current()` → `Entitlements` desde el token firmado (`license.evaluate()`); preguntas siempre por
derecho: `allowed("workspace.tattoo.access")`, `can_enter("events")`, `environments()`. Para workspaces,
`WS.access(ws, ent)` exige el derecho del workspace **y** el de cada entorno de `requires`, y devuelve el motivo y
la oferta del catálogo (`D.workspace_offer`). Token v1 = todo permitido. En el Shell, `_entitlements()` es el
punto único (el selftest lo sustituye).

No existen: organizaciones, roles, permisos por proyecto ni usuarios múltiples. La licencia es por equipo (huella).

### 2.6 ¿Qué podemos reutilizar?

| Necesidad del encargo | Ya existe | Dónde |
|---|---|---|
| WorkspaceDefinition | `Workspace` | `workspaces/registry.py` |
| WorkspaceAvailability | `Access` + `access()` | idem |
| Puerta de autorización | `Shell.switch` + `_workspace_allowed` | `app.py` |
| Entornos disponibles | `Entitlements.environments()` | `entitlements.py` |
| Clasificación visual | CLIP local, 6 tipos, `scene_ai.SceneAI.scores` / `aggregate` | `scene_ai.py`, `assets/text_embeddings.*` |
| Tipo de sesión por fotos | `styles.detect_scene` (con IA o heurística `scene_scores`) | `styles.py` |
| Resultado del análisis por foto | `Photo.scene_ai`, `feats`, caras, objetos (pelota/personas) | caché `analisis.json` |
| EXIF | `E.read_meta` (cámara, objetivo, fecha, ISO…) | `engine.py` |
| Listado de fotos y formatos | `E.list_photos`, `RAW_EXT`, `IMG_EXT` | `engine.py` |
| Perfiles de configuración de Events | `session_presets` (KEYS, BUILTIN, tuyos en `ajustes_sesion\`, por sesión en `ajustes.json`) | `session_presets.py` |
| Tipos de trabajo con valores propuestos | `SessionType`, `propose`, `type_of` | `session_setup.py` |
| Panel de elegir tipo + preconfiguraciones | `SessionSetupDialog` | `session_setup_ui.py` |
| Estado por proyecto sin copiar fotos | `<salida>/.phootflow/` (análisis, revisión, ajustes, personas) + `<sesión>.phootflow` | `engine.py`, `session_file.py` |
| Activos compartidos por referencia | `flow_assets.Library` (ids por ruta, vínculos) | `flow_assets.py` |
| Almacén de usuario con duplicar/exportar/importar/JSON dañado | `academy.store.Store` (patrón) | `academy/store.py` |
| Aprendizaje local limitado | `people.Known` (recuerdo por equipo con margen) | `people.py` |
| Distribución de interfaz por modo | `vector_interfaz.json`, `DockHost.state` | `vector_studio.py` |
| Atajos y acciones por id | `actions.registry` | `actions/` |
| Componentes visuales | chips, `ComboChips`, `SideSheet`, `CommandPalette`, `FlowLayout`, `icons.icon`, tarjetas del setup | `ui.py`, `icons.py`, `session_setup_ui.py` |

### 2.7 ¿Qué debemos desarrollar?

1. **Señales declaradas por cada destino** (sin tocar el motor al añadir workspaces): campo nuevo en
   `Workspace` (o en `extra`) con palabras clave, tipos de escena, extensiones y entornos.
2. **`workspace_context/` (sin Qt)**: recogida de señales baratas, puntuación, explicación y umbral.
3. **Contexto por proyecto** en disco (`contexto.json`): destinos usados, último, perfil, recomendación.
4. **Perfiles de trabajo** que envuelven lo existente (no un segundo sistema de presets).
5. **Reglas del usuario** y **memoria de elecciones**, locales y desactivables.
6. **Selector contextual** dentro de `ModeDialog` (y una entrada en la barra de Events para cambiar luego).

### 2.8 ¿Cómo hacer Multi-Workspace sin duplicar activos?

Ya ocurre así: la carpeta de la sesión es el único origen; cada entorno guarda **lo suyo** en su sitio por
referencia (`.phootflow/studio/<foto>.json`, `.phootflow/edits/<foto>.json`, análisis y revisión de Events; Tattoo
y Flow guardan rutas en `flow_assets`). Lo que falta es solo **el índice**: un `contexto.json` en
`<salida>/.phootflow/` que diga qué destinos se han usado con esa carpeta, con qué perfil, cuándo, y cuál fue el
último. Al cambiar de destino, `Shell.switch` ya guarda la vista que se deja (`save_now`, `_save_cur`,
`save_on_leave`); el contexto solo se anota. Nunca se copian fotos: los workspaces que tengan proyecto propio
(Tattoo) guardan la ruta de la carpeta, no su contenido.

### 2.9 ¿Cómo almacenar los perfiles personalizados?

Un perfil de trabajo **no duplica** los presets: referencia lo que ya existe y añade solo lo nuevo.

```json
{
  "schema": 1, "id": "concierto-editorial", "name": "Concierto editorial", "desc": "…", "icon": "party",
  "cover": "", "category": "Noche",
  "target": "events",                // entorno o "ws:<id>": dónde se abre
  "origin": "propio",                // incluido | propio | importado
  "events": {"type": "disco", "preset": "Concierto editorial", "values": {"bw": true, "look": "Vivo"}},
  "studio": {"preset": ""},          // nombre de un preset de Studio (opcional)
  "ui": {"favorites": [], "panels": {}},          // ids de actions.registry; vacío = lo de siempre
  "after_open": ["analyze"],         // solo acciones no destructivas de una lista blanca
  "tags": ["concierto"], "version": 1
}
```

- Sitio: `%APPDATA%\PhootFlow\workspaces\perfiles\<id>.json` (como `ajustes_sesion\`, `academy\tutoriales\`).
  Incluidos en `assets/workspaces/perfiles/`; uno propio con el mismo id los sustituye y borrarlo restaura.
- Exportar/importar como `.pfperfil` con el patrón de `academy.store` (importado, sin pisar ids).
- `events.values` usa exactamente `session_presets.KEYS` y se aplica con `Main.apply_snapshot` (las claves que
  faltan no se tocan). Las claves destructivas (`del_disc`, `trash_orig`) **no** pueden venir en un perfil
  importado sin confirmación al exportar, como hoy.
- Un perfil no concede nada: si su `target` no está permitido, se ve con candado y el motivo de `access()`.

### 2.10 ¿Cómo integrar la recomendación sin dependencias innecesarias de IA?

Por niveles, el siguiente solo si el anterior no basta y nunca bloqueando la apertura:

| Nivel | Señales | Coste | Cuándo |
|---|---|---|---|
| 0 | Contexto guardado del proyecto (destino/perfil asignado) | 0 | siempre: si existe, se respeta y no se recomienda nada |
| 1 | Reglas del usuario (nombre, ruta, etiquetas) | µs | siempre; mandan sobre todo lo demás |
| 2 | Nombre de carpeta y de padres, extensiones, número de fotos, orientación por EXIF de una muestra (≤ 24), cámaras, fechas (un día = evento; varios = proyecto), archivos de otros entornos (`.pfvector`, `.pftattoo`, `.pfflow`) | < 300 ms | siempre |
| 3 | Análisis ya guardado (`analisis.json`: `scene_ai`, caras, pelota) | lectura de JSON | si la sesión ya se analizó |
| 4 | CLIP sobre una muestra de miniaturas incrustadas (≤ 16, sin revelar RAW) | ≈ 1–2 s en un hilo | **opcional**, solo si el modelo ya está descargado y la opción está activa; nunca descarga nada |

El motor no importa `scene_ai` en el nivel 0–3; el nivel 4 entra por una función inyectada, así que las pruebas
y el selftest no necesitan modelos.

---

## 3. Funcionalidades ya implementadas (no rehacer)

- Registro, puerta de licencias, menú Espacios, Ctrl+K, préstamo de vistas.
- Clasificación local de tipo de evento (6 clases) y tipo de sesión con valores propuestos.
- Ajustes guardados por perfil y por sesión; «Los de esta sesión» al reabrir.
- Estado por carpeta en `.phootflow` y archivo `.phootflow` con doble clic.
- Último entorno en `QSettings`.

## 4. Lo que falta

Señales por destino, motor de puntuación con motivos, contexto por proyecto multi-destino, perfiles de trabajo que
unan entorno + tipo de sesión + preset, reglas del usuario, memoria de elecciones, selector visual contextual.

## 5. Conflictos y riesgos

1. **Workspaces inexistentes.** NIGHTLIFE, SPORTS, CELEBRATION, PORTRAIT… no existen. Propuesta: mientras no
   existan, el motor recomienda el **tipo de sesión de Events** equivalente (disco, deporte, boda, retrato) y lo
   dice así («Events · Discoteca / noche»). Registrar workspaces vacíos para que salgan en la lista iría contra el
   encargo y contra `register` (exige derecho en el catálogo y migración en Supabase).
2. **Dos selectores al abrir.** `ModeDialog` + `SessionSetupDialog` ya son dos pasos. El selector contextual debe
   **sustituir la fila de botones de `ModeDialog`**, no añadir un tercer diálogo; y con contexto guardado no se
   muestra (se abre directo, como hoy con trabajo guardado).
3. **Perfiles frente a ajustes guardados.** Si un perfil de trabajo copiara las claves de Events, habría dos
   fuentes de verdad. Por eso referencia un preset por nombre o lleva solo diferencias (`values`).
4. **«Organización», «permisos de proyecto», «multitenancy».** No hay nada de eso en la app ni en el servidor
   de licencias. Se deja `origin`/`scope` en los modelos para no cerrar la puerta, sin implementar organizaciones.
5. **CLIP tiene 6 clases.** Comida, interiores, inmobiliaria, producto o concierto no están. Añadirlas exige
   calcular embeddings de texto con el codificador de texto de CLIP (no hay herramienta en `tools/`). Se hará
   cuando el primer workspace que lo necesite exista.
6. **Coste al abrir.** Leer EXIF de 2000 RAW tarda; por eso la muestra limitada y el nivel 4 en segundo plano.
7. **`Shell.switch` y el `QSettings("env")`** ya recuerdan el último entorno globalmente; el contexto por proyecto
   debe tener prioridad al abrir esa carpeta, sin romper el arranque en blanco.

---

## 6. Arquitectura propuesta

```
workspaces/registry.py      (existe)  + campo `context: Signals` opcional en Workspace
workspace_context/          (nuevo, sin Qt)
    signals.py      recoger señales baratas de una carpeta (niveles 2 y 3)
    targets.py      destinos recomendables = entornos + workspaces registrados + tipos de sesión de Events,
                    cada uno con sus Signals y su comprobación de acceso (entitlements)
    engine.py       recommend(carpeta, ent, rules, memory, ai=None) -> Recommendation
    project.py      contexto.json del proyecto (leer/escribir/anotar uso)
    profiles.py     perfiles de trabajo (almacén con incluidos/propios/importados)
    rules.py        reglas del usuario
    memory.py       memoria de elecciones (activar, olvidar)
workspace_context_ui.py     (nuevo, Qt) tarjeta «Recomendado» + catálogo + perfiles, dentro de ModeDialog;
                            editores de perfil y reglas en un SideSheet
```

Puntos de unión, sin reescribir nada:
- `Shell.open_folder` / `open_session_file` → `recommend()` → `ModeDialog` muestra el selector.
- `Shell.switch` → `project.note_use(carpeta, destino, perfil)` y `memory.record(...)`.
- Aplicar un perfil → `Main.apply_snapshot` / `apply_preset` / `SS.propose` (Events), presets de Studio, etc.
- Ctrl+K: «Cambiar de espacio para esta carpeta…».

`Signals` (declaradas por el destino, nunca por el motor):

```python
@dataclass(frozen=True)
class Signals:
    keywords: tuple = ()      # en nombre de carpeta/proyecto (normalizado sin tildes)
    scenes: tuple = ()        # claves de scene_ai / styles.PRESETS («Discoteca / noche»)
    exts: tuple = ()          # extensiones propias (.pftattoo) o típicas
    objects: tuple = ()       # «ball», «person»… del análisis
    weight: float = 1.0
```

## 7. Modelo de datos (adaptado a lo que hay)

| Entidad del encargo | En PhootFlow | Dónde vive |
|---|---|---|
| WorkspaceDefinition | `Workspace` (+ `context`) y, para entornos y tipos de sesión, `Target` de `targets.py` | código |
| WorkspaceAvailability | `Access` de `registry.access` / `Entitlements.can_enter` | memoria |
| WorkspaceProfile + Configuration | un solo JSON de perfil (§2.9) que referencia presets existentes | `%APPDATA%\PhootFlow\workspaces\perfiles\` + incluidos en `assets/` |
| ProjectWorkspaceContext | `contexto.json` | `<salida>/.phootflow/` (junto a `ajustes.json`) |
| WorkspaceRecommendation | dataclass en memoria; la última se guarda en `contexto.json` | — |
| WorkspaceRule | lista ordenada por prioridad | `%APPDATA%\PhootFlow\workspaces\reglas.json` |
| WorkspaceUsagePreference | contadores por señal → destino/perfil, con fecha | `%APPDATA%\PhootFlow\workspaces\memoria.json` |

`contexto.json`:

```json
{"schema": 1,
 "current": {"target": "events", "session_type": "disco", "profile": "concierto-editorial"},
 "used": [{"target": "events", "profile": "concierto-editorial", "first": "2026-12-15", "last": "2026-12-15", "n": 3},
          {"target": "graphics", "profile": "", "first": "…", "last": "…", "n": 1}],
 "recommendation": {"target": "events", "session_type": "disco", "confidence": 0.82, "source": "regla",
                    "reasons": ["La regla «Concierto» coincide con el nombre"], "at": "…"},
 "tags": ["concierto"]}
```

`Recommendation`: `target`, `session_type`, `profile`, `confidence` 0–1, `source`
(`proyecto` | `regla` | `memoria` | `metadatos` | `análisis` | `ia`), `reasons` (frases para la interfaz),
`signals` (lo medido), `alternatives` (lista ordenada con su puntuación) y `auto` (True solo si
`confidence ≥ AUTO_MIN` y la fuente es proyecto o regla).

Puntuación: suma ponderada por destino de (regla 1,0 · memoria 0,6 · palabras clave 0,5 · análisis 0,5 ·
IA 0,4 · metadatos 0,2), normalizada; confianza = margen del primero sobre el segundo × cobertura de señales.
Por debajo de `SUGGEST_MIN` no se recomienda nada: se ve el catálogo con Events destacado, como hoy.

Reglas (`reglas.json`): `{"id", "name", "enabled", "priority", "when": {"name_contains": [...],
"path_contains": [...], "tags": [...], "exts": [...]}, "then": {"target", "session_type", "profile"}}`.
Solo eligen destino/perfil: **nunca ejecutan acciones**.

## 8. Plan por fases

Cada fase deja las pruebas en verde (`python -m unittest discover -s tests`) y el `--selftest` en 0.

| Fase | Archivos | Qué | Pruebas | Aceptación |
|---|---|---|---|---|
| **0** ✓ | este documento | auditoría | — | — |
| **1 Discovery** | `workspaces/registry.py`, `workspace_context/targets.py` | `Signals` opcional en `Workspace`; `targets.available(ent)` = entornos permitidos + workspaces con `access().ok` + tipos de sesión de Events si Events está permitido; los no permitidos aparte con su motivo. Tattoo declara sus señales | `tests/test_workspace_context.py`: con `Entitlements({})`, `(None)` y solo PF-DES; workspace de prueba registrado solo en el test | Nunca sale como disponible algo sin derecho; añadir un workspace no toca el motor |
| **2 Motor** | `workspace_context/signals.py`, `engine.py` | señales de niveles 0–3 con muestra limitada; puntuación, motivos, alternativas, umbrales; nivel 4 por función inyectada | carpetas sintéticas (nombres, extensiones, `analisis.json` falso, EXIF sintético) | Recomienda con motivo; con poca confianza no recomienda; < 300 ms con 2000 archivos falsos |
| **3 Selector en Events** | `workspace_context_ui.py`, `app.py` (`ModeDialog`, `open_folder`, `open_session_file`) | `ModeDialog` muestra «Recomendado» (icono, nombre, motivo, confianza, fuente IA/regla/memoria) + catálogo compacto + perfiles; con contexto guardado no aparece; «Cambiar de espacio…» en Ctrl+K y en la barra de Events | prueba Qt offscreen: el diálogo elige destino y perfil; selftest abre una carpeta sintética | El flujo de abrir no gana pasos; abrir una sesión ya usada no pregunta |
| **4 Multi-destino** | `workspace_context/project.py`, `Shell.switch` | `contexto.json`: `note_use` al cambiar de destino; `current` al reabrir | cambiar Events → Graphics → Events anota sin copiar archivos (comprobar que la carpeta no cambia) | Una carpeta recuerda varios destinos; nada se duplica |
| **5 Perfiles** | `workspace_context/profiles.py`, `assets/workspaces/perfiles/`, editor en `workspace_context_ui.py` | crear, desde un tipo de sesión, duplicar, editar, borrar, restaurar incluido, exportar/importar `.pfperfil`; aplicar vía `apply_snapshot`/presets | almacén como `test_academy`; claves desconocidas se conservan; perfil con destino sin derecho → candado | Perfiles propios y duplicados; ningún perfil concede acceso |
| **6 Reglas** | `workspace_context/rules.py`, editor en ⚙ | condiciones, prioridad, activar/desactivar; mandan sobre la IA | orden de prioridad, regla desactivada, regla a destino sin derecho (se ignora y se avisa) | Reglas manuales por encima de todo salvo el contexto guardado |
| **7 Memoria** | `workspace_context/memory.py` | registrar elección y cambios manuales por señales (palabras, tipo); activar/desactivar; «Olvidar lo aprendido»; nunca toca perfiles | aprender, olvidar, desactivado no escribe | Prioriza lo frecuente; se puede borrar |
| **8 Otros entornos** | según el entorno | API común `recommend(path_o_doc, env=…)`; Flow (documento con recursos de la carpeta), Graphics («Diseñar con las fotos de la sesión»), Tattoo (proyecto ↔ carpeta). Solo donde haya flujo real | por entorno | Sin integraciones vacías |
| **9 Cierre** | CLAUDE.md, este documento | seguridad (rutas, JSON dañado apartado, importados sin claves destructivas), rendimiento con 2000 fotos reales, revisión | suite + selftest | — |

Migraciones: **ninguna** en Supabase en las fases 1–7 (no se crean derechos nuevos). Cada workspace nuevo
(SPORTS, NIGHTLIFE…) seguirá su ciclo ya definido en `docs/hoja_de_ruta/` (fila del catálogo `vendible=false` +
migración + `register`) y aparecerá en el selector sin tocar el motor.

## 9. Decisiones para David

1. ✅ **Decidido (15/12/2026):** mientras no existan NIGHTLIFE/SPORTS/CELEBRATION/PORTRAIT, se recomienda el
   **tipo de sesión de Events** equivalente («Events · Discoteca / noche», «Events · Deporte», «Events · Boda»,
   «Events · Retrato / estudio»). Cuando uno de esos workspaces exista y se registre, sus señales lo pondrán por
   delante del tipo de sesión sin cambiar el motor.
2. ¿Selector dentro de `ModeDialog` (propuesta) o una tarjeta en la propia ventana de Events sin diálogo?
3. Nivel 4 (CLIP al abrir): ¿activado por defecto si el modelo ya está descargado, o solo bajo petición?

---

## 10. Fase 1 hecha (15/12/2026): destinos y descubrimiento

**Cambio de contexto durante la fase.** Mientras se escribía esta auditoría, otras sesiones ampliaron el registro
(`workspaces/registry.py`: estados `planned`/`development`/`beta`/`active`, `functional`, `catalog()`, `state`,
`describe`, `snapshot`, `profile`, `extra`; `workspaces/catalog.py` con 17 planificados; paquetes `dtf/`,
`nightlife/`, `celebration/`, `product/`). La fase 1 se apoya en eso y **no modifica `registry.py`** ni los paquetes
de los workspaces: las señales salen de lo que ya declaran. El campo `Signals` que §6 proponía añadir a
`Workspace` no hace falta: `keywords` + `file_ext` + `tipo_sesion` del perfil + `extra["context"]` (opcional).

Archivos:
- `workspace_context/model.py` — `normalize`, `words`, `Signals`, `Target`, `Availability`.
- `workspace_context/targets.py` — `all_targets`, `get`, `availability`, `discover` → `Discovery`
  (`available`, `locked`, `planned`, `stand_in`, `to_dict`).
- `session_setup.py` — `SessionType.keywords` y `objects` (deporte: `pelota`).
- `tests/test_workspace_context.py` — 17 pruebas: familias completas y sin ids repetidos, extensiones iguales a
  las de sus módulos, sin licencia no se abre nada, licencias completa / PF-PHO / PF-DES / derecho vencido, un
  planificado nunca es disponible, sustituto = tipo de Events (y sin Events no hay), un workspace registrado solo en
  la prueba entra sin tocar el motor, y nada de esto carga Qt.

Con licencia completa hoy: 7 entornos, 7 tipos de sesión, DTF y TATTOO. Sustitutos: CELEBRATION → `events:boda`,
NIGHTLIFE → `events:disco`, PORTRAIT → `events:retrato`, SPORTS → `events:deporte`. Cuando uno de ellos tenga vista,
pasa a `available` solo y deja de necesitar sustituto.

Siguiente: fase 2 (señales de una carpeta y puntuación).

## 11. Fase 2 hecha (15/12/2026): señales de una carpeta y recomendación

- `workspace_context/signals.py` — `collect(carpeta, out_dir, description, tags, deep, sample)` → `FolderSignals`
  (no escribe nada) y `with_ai` (nivel 4, la IA la decide quien llama).
- `workspace_context/recommend.py` — `recommend` y `recommend_folder`; `model.py` gana `Evidence`, `Scored`,
  `Recommendation` y `SOURCE_WEIGHT`.
- Ajustes respecto a §7: la fuente «archivos» (documentos de PhootFlow) pesa 0,6; un destino que solo tiene
  metadatos no se destaca nunca; el workspace y el tipo de sesión de su perfil son una familia (no compiten en la
  confianza); y `missed` dice qué encajaría pero no se puede abrir, en vez de callarlo (REAL ESTATE sin vista,
  TATTOO fuera de la licencia).
- `extra` (lista de `Evidence`) es la entrada de las reglas (fase 6) y la memoria (fase 7); `saved` la del
  contexto del proyecto (fase 4).
- Pruebas: 27 nuevas (44 en total) con carpetas sintéticas: nombres, gemelos RAW+JPG, análisis guardado (también
  dañado), EXIF sintético, nada escrito, 2000 archivos en < 300 ms, sustitutos, bloqueados, documentos, IA nunca
  automática, regla automática, proyecto guardado (también ya no permitido o planificado).

Siguiente: fase 3 (selector en «Abrir carpeta»).

## 12. Fase 3 hecha (15/12/2026): selector en «Abrir carpeta»

- Decisión §9.2 tomada al hacerlo: el selector va **dentro de «Abrir carpeta»** (`ModeDialog`), que está en la
  cabecera común: vale igual desde Events, Studio, Edits o cualquier otro entorno. No se añade ningún diálogo:
  los 4 botones fijos (Events, Studio, Edits, Graphics) se sustituyen por el selector.
- `workspace_context_ui.py` — `ContextPicker`: recomendado arriba (tarjeta `OptionCard` del panel de sesión, motivos,
  confianza y fuente), los demás disponibles en chips por familias, lo que encajaría y no se abre en gris. Nada
  bloqueado ni planificado es elegible. EXIF en un hilo; si cambia la recomendación y el usuario no ha tocado nada,
  se actualiza.
- `app.py` — `ModeDialog(parent, carpeta, derechos)` con «Abrir en …»/«Cancelar»; `Shell.open_folder` →
  `open_folder_in(carpeta, choice, preset, session_type)`. Un tipo de sesión elegido llega ya marcado al panel
  «¿Cómo editar esta sesión?» en las sesiones nuevas; las que tienen trabajo guardado no se tocan.
- Pendiente para la fase 4: si la carpeta ya se trabajó, abrir directamente donde se dejó (`contexto.json` →
  `saved`); hoy se ve el selector con la recomendación.
- Pruebas: `tests/test_workspace_context_ui.py` (18, Qt offscreen).

## 13. Fase 4 hecha (15/12/2026): la carpeta recuerda dónde se trabajó

- Cambio sobre §7: `contexto.json` va en `<carpeta>/.phootflow/` (la de origen, donde Studio y Edits ya guardan
  lo suyo) y no en `<salida>/.phootflow/`: así no se crea «Editadas» para una carpeta que solo se abre en Graphics.
- `workspace_context/project.py`: `load`/`save` (atómico; dañado → `contexto.dañado.json`), `current`, `used`,
  `note_use`, `note_recommendation`, `forget`. Solo índice: no copia ni mueve nada (la prueba comprueba que la
  carpeta solo gana `.phootflow/contexto.json`).
- `app.py`: «Abrir carpeta» con contexto guardado abre directamente (con el sustituto si el workspace aún no se
  abre) y avisa junto al chip de la carpeta; si la licencia ya no da lo guardado, sale el selector con ello
  marcado. `open_folder_in` y `switch` (Events, Studio, Edits, Graphics; no en el arranque) anotan el uso. Ctrl+K
  «Abrir esta carpeta en…» para elegir otro sitio.
- Pruebas: 7 nuevas en `tests/test_workspace_context_ui.py` (`ProjectContextTest`).
- Siguiente: fase 5, perfiles de trabajo.

## 14. Fase 5 hecha (15/12/2026): perfiles de trabajo

- `workspace_context/profiles.py` (sin Qt): como §2.9, con `target` = id de `targets` (`events:disco`,
  `env:studio`, `ws:nightlife`), que ya incluye el tipo de sesión. `Store(cfg_dir)`: `all`, `get`, `save`, `create`,
  `from_session_type` (lo que propone el tipo, sin nube/calidad/hilos), `duplicate`, `delete` (restaura el
  incluido), `export`/`import_file` (`.pfperfil`, sin pisar ids, quita `del_disc` y `trash_orig` y lo dice).
  `access`/`effective_target`: un perfil nunca concede acceso; si su workspace aún no se abre, usa el sustituto.
- 6 incluidos en `assets/workspaces/perfiles/` que solo referencian ajustes guardados que ya existen (Boda, Deporte,
  Entrega rápida, Archivo para Lightroom) o un tipo de sesión con una clave encima (concierto en B/N), y uno de Studio.
- Interfaz (`workspace_context_ui.py`): sección «Perfiles de trabajo» en el selector, «Gestionar perfiles…»
  (`ProfileManager`, `ProfileEditor`: nombre, descripción, dónde se abre, ajustes de Events). Al elegir uno, su
  destino queda elegido y sus ajustes guardados pasan al combo de «Abrir carpeta».
- `app.py`: `ModeDialog.profile`; `open_folder_in(…, profile)` aplica `events.values` solo en sesiones nuevas (con
  trabajo guardado manda lo de la sesión); `contexto.json` anota el perfil (`current.profile`, `used[].profile`).
- Sin hacer todavía (no tienen dónde aplicarse sin tocar otros entornos): `studio.preset`, `ui.favorites` y
  `after_open`. Si vienen en un perfil se conservan, pero no se aplican.
- Pruebas: 9 nuevas en `tests/test_workspace_context_ui.py` (`ProfilesTest`).
- Siguiente: fase 6, reglas del usuario.

## 15. Fase 6 hecha (16/12/2026): reglas del usuario

- `workspace_context/rules.py` (sin Qt), `reglas.json` en `%APPDATA%\PhootFlow\workspaces\`. Condiciones: el nombre
  contiene, la ruta contiene, hay archivos con extensión (OR dentro de cada grupo, AND entre grupos; sin
  condiciones no se aplica). Acción: destino + perfil; nada más. Orden de la lista = prioridad. Interruptor general.
  JSON dañado → `.dañado`; claves desconocidas se conservan.
- Prioridad final: contexto guardado de la carpeta > regla > lo adivinado (archivos, nombre, análisis, IA,
  metadatos). En vez de sumar la regla como una evidencia más (un nombre muy claro podía ganarle), `apply_rule`
  la hace decidir y deja lo adivinado en alternativas.
- Una regla a un destino que la licencia no abre se ignora y se avisa en el selector; a un workspace que aún no
  se abre, va a su sustituto.
- «Abrir sin preguntar» (`direct`): `Shell.open_folder` abre directamente, con el perfil de la regla, y lo dice
  junto a la píldora de la sesión. Sin esa casilla, el selector la trae marcada.
- Interfaz: botón «Reglas…» en la sección de perfiles del selector (`RulesManager`, `RuleEditor`).
- Pruebas: 9 nuevas en `tests/test_workspace_context_ui.py` (`RulesTest`).
- Siguiente: fase 7, memoria de elecciones (hecha, §16).

## 16. Fase 7 hecha (16/12/2026): memoria de elecciones

- `workspace_context/memory.py` (sin Qt), `%APPDATA%\PhootFlow\workspaces\memoria.json`:
  `{schema, enabled, words: {palabra: {destino: {n, last, profiles: {id: n}}}}}`. Solo palabras de nombres de
  carpeta y lo elegido: ni fotos ni rutas completas. Solo en este equipo.
- Aprende solo de elecciones del usuario en el selector (`Shell.open_folder` → `record`), no de lo que se abrió
  solo (contexto guardado o regla `direct`). Palabras ≥ 4 letras, sin números ni relleno (`STOP`, `tmp…`); las de
  las dos carpetas de arriba cuentan la mitad (`PARENT_WEIGHT`).
- `evidence(cfg, carpeta)`: por destino, la palabra que más lo apoya; fuerza = parte de las elecciones de esa
  palabra (con caída por antigüedad, `HALF_LIFE_DAYS` = 180) × confianza por número de veces (plena a las 4);
  nada por debajo de `MIN_TIMES` = 2 elecciones. Entra en `recommend(extra=)` con `SOURCE_WEIGHT[MEMORY]` = 0,6.
  `preferred_profile` preselecciona el perfil más elegido con ese destino.
- Prioridad: contexto del proyecto > regla > memoria y el resto de evidencias. La memoria nunca da `auto`.
- Interfaz: «Lo aprendido…» junto a «Reglas…» (`MemoryDialog`): «Aprender de lo que elijo», lista palabra →
  destino con veces y fecha, «Olvidar esta palabra», «Olvidar todo lo aprendido…» (con confirmación). Apagada no
  escribe ni sugiere; olvidar no cambia reglas, perfiles ni carpetas trabajadas. JSON dañado → `.dañado`.
- Pruebas (`MemoryTest`): palabras, aprende a la segunda, gana lo frecuente, lo antiguo pesa menos, apagada no
  escribe, olvidar, dañado, selector con memoria y regla por encima, `open_folder` lo anota, ventana.
- Siguiente: fase 8, el selector en los demás entornos.
