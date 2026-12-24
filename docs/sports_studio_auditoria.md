# SPORTS STUDIO: auditoría y arquitectura (fase 0)

Estado: auditoría del 15/12/2026. **Fases 1 y 2 hechas** el mismo día (ver §6.1 y §6.2); el resto, pendiente de aprobación.
Base: el repositorio en `main` (0cc63b8 + cambios sin commit de Vector/Fashion de otras sesiones), `CLAUDE.md`,
`docs/hoja_de_ruta/H0-H2_auditoria_arquitectura_matriz.md` (§B.3 ya resumía SPORTS), `docs/modelo_comercial.md`,
`docs/flow.md`, `docs/tattoo_studio_arquitectura.md` y `../PhootFlow-Mobile`.

---

## 0. Resumen en diez líneas

1. No hay un módulo deportivo: lo deportivo **vive dentro de Events** como un *tipo de sesión* («Deporte») que cambia
   el estilo, los descartes y el recorte. Es real, funciona y está probado con sesiones de David.
2. Lo más valioso ya hecho: detección de **personas y pelota** (YOLOX), recorte «pelota + quien la disputa»,
   **ráfagas y casi duplicados** (dHash + hora), nitidez/ojos/descartes, tipo de sesión por CLIP y heurística,
   4 plantillas de Graphics de deporte, combinar datos CSV/XLSX en Flow y galerías por Google Drive en Flow.
3. **No existe nada** de: temporadas, competiciones, partidos, clubes, equipos, deportistas, dorsales, OCR,
   consentimientos, marcas de agua, control de descargas, pedidos, venta de fotos, usuarios u organizaciones.
4. **Problema serio:** Events calcula **vectores faciales (SFace) de todas las caras en cada análisis** y recuerda
   personas **entre sesiones** (`people.Known`). Es identificación biométrica activa por defecto, justo lo que
   SPORTS (y el RGPD con menores) no debe hacer. Hay que poder apagarlo antes de usar SPORTS con clubes.
5. **No hay sistema de pagos que reutilizar.** Lo de Stripe en `modelo_comercial.md` es para cobrar *licencias de
   PhootFlow* (y aún no existe). Vender *fotos a familias o clubes* es otro circuito: hay que decidirlo aparte.
6. Un «portal de clubes» de verdad necesita cuentas y un servidor web: PhootFlow es de escritorio y no tiene
   usuarios. La primera versión realista es **una carpeta compartida por club en Drive**, como ya hace Flow.
7. Encaja como Specialized Workspace (`WS-SPORTS`) con el mismo patrón que TATTOO: registro, derecho, vista propia,
   datos propios, motores compartidos sin condicionar.
8. **Choque comercial:** PF-PHO solo da EVENTS/STUDIO/EDITS. Si SPORTS «requiere» Flow o Graphics, un cliente
   PF-PHO + WS-SPORTS no podría entrar. Propuesta: requiere solo Events y usa los **motores** de Flow (galerías)
   sin abrir el entorno Flow; lo de Graphics (carteles) se ofrece solo a quien tenga Graphics.
9. Nada de lo pedido exige un motor nuevo salvo **leer dorsales** (OCR local) y, opcional, **color de
   equipación** por equipo. Todo lo demás es datos + flujo sobre lo existente.
10. Orden propuesto: apagar la biometría por defecto → modelo de datos (eventos/clubes/equipos/deportistas) →
    asignación asistida y Photo Finder → galerías con permisos → dorsales → venta (con decisión previa) → portal.

---

## 1. Inventario de lo deportivo que existe

Estados: **Completo** (funciona y tiene pruebas o uso real), **Parcial**, **Experimental**, **No existe**.

### 1.1 En Events (`engine.py`, `smartcrop.py`, `styles.py`, `session_setup.py`, `session_presets.py`, `scene_ai.py`)

| Funcionalidad | Dónde | Estado | Nota |
|---|---|---|---|
| Tipo de sesión «Deporte» | `session_setup.TYPES` (`deporte`), `SS.propose` | Completo | Ráfagas fuera, recorte a la pelota, sin B/N |
| Perfil guardado «Deporte» | `session_presets.BUILTIN["Deporte"]` | Completo | Estilo Deporte, look Vivo, enderezar, uniforme |
| Estilo de revelado Deporte | `styles.PRESETS["Deporte"]` | Completo | Contraste 0,32, saturación 1,10, enfoque 0,75 |
| Detección de sesión deportiva | `styles.detect_scene` (velocidad, tele, verde, pocas caras) + `scene_ai` (CLIP) | Completo | **Solo a nivel de sesión** y solo «Deporte»: no distingue disciplina |
| Personas y pelota | `smartcrop.Detector` (YOLOX-tiny, COCO 0 y 32), `Photo.objects` | Completo | Clase 32 = «sports ball» genérica; ≈90 ms/foto |
| Recorte deportivo | `smartcrop._focus`/`_anchor`, `RULES["Deporte"]`, `E.smart_crops`, `ph.crop_why` | Completo | «pelota y 2 jugadores», explicación de composición |
| Ráfagas y casi duplicados | `engine.cull` (dHash + `when` ≤ 1 s), «Ráfaga: la mejor es X» | Completo | Elige la mejor por cara nítida, ojos, quemados |
| Desenfocadas / técnicamente malas | `sharp`, `face_sharp`, `eyes_open`, `clipped`, `noise_*`, `suggest_fixes` | Completo | Relativo a la sesión |
| Selección | `Photo.keep`/`reason`/`reviewed`, `revision.json` | Completo | **Solo conservar/descartar**: no hay favoritas ni estrellas en Events |
| Valoración para Lightroom | XMP `xmp:Rating` = 1 / −1 | Completo | Binaria |
| Informe | `informe.csv` (`engine` ~l. 2295) | Completo | Una fila por foto |
| Efecto velocidad | `bokeh.speed`, `ph.speed` | Completo | Útil en deporte |
| Personas (caras agrupadas) | `people.py`, `people_ui.PeopleBar`, «una carpeta por persona» | Completo | **Biometría**: ver §3.1 |
| Entrega | `Entrega/Color`, `Otros tamaños`, `Formatos/<proporción>`, ZIP de originales | Completo | Sin marca de agua |
| Subida a Drive | `app.py` (`gdrive.Drive`, carpeta de sesión + enlace) | Completo, sin probar con cuenta real | Camino distinto al de Flow |

### 1.2 Fuera de Events

| Funcionalidad | Dónde | Estado | Nota |
|---|---|---|---|
| Plantillas de deporte | `graphics_templates.py`: «Resultado del partido», «Jugador del partido», «Próximo partido», «Foto de equipo» | Completo | Textos fijos de ejemplo; no leen datos del partido |
| Estilo de marca «Deporte» | `graphics_magic.py` (paleta y fuentes) | Completo | |
| Diseñar con las fotos de la sesión | `graphics_magic` | Completo | Lee el análisis de Events |
| Combinar datos (CSV/XLSX → `{{Campo}}`) | `flow_merge.py` | Completo | Ya pensado para «deportista»: sirve para fichas, alineaciones, acreditaciones |
| Biblioteca común | `flow_assets.Library`: etiquetas, favorita, `rating`, colecciones anidadas, carpetas inteligentes, duplicados, vínculos | Completo | Es el COLLECTIONS que pide §8 |
| GALLERY / REVIEW | `flow_share.py` + `drive.py` (`share_link(role="commenter")`, `update_content`, `comments`, `reply`) | Completo en código, **sin probar con cuenta real** | El cliente necesita cuenta de Google para comentar; favoritas → ★ y etiqueta en la biblioteca |
| Entrega web/redes | `flow_render.DELIVERY`, `export_delivery_set` | Completo | |
| Marca | Graphics `marca.json` + Flow `brands` | Parcial (dos modelos, copia) | Ver hoja de ruta §B.4 |
| Prenda «deportiva» | `fashion_garments` | Completo (fase 1–3 de Fashion) | Equipaciones con nombre/dorsal: no existe |
| App móvil | `../PhootFlow-Mobile` (Lite/Pro) | Sin nada deportivo | Sin galerías, ventas ni cuentas |

### 1.3 Plataforma

| Pieza | Estado |
|---|---|
| Registro de workspaces (`workspaces/registry.py`) y puerta en `Shell.switch` | Completo (TATTOO es el único) |
| Derechos (`derechos.py`, `entitlements.py`), catálogo versionado, `workspace_compatibles` | Completo en código; **migración 003 y función sin desplegar** |
| Pagos (Stripe) | **No existe** (decidido para licencias, sin hacer) |
| Usuarios, organizaciones, roles, portal web | **No existe** (la app es por licencia y equipo) |
| Registro de auditoría | Solo `historial` del servidor de licencias (operaciones comerciales) |
| AI Core (`ai_core/jobs.py`, proveedores) | Completo para vectorizar; patrón reutilizable para un proveedor de OCR |

---

## 2. Correspondencia con lo que pide el encargo

| § encargo | Qué hay que reutilizar | Qué falta de verdad |
|---|---|---|
| 3 Eventos deportivos | Sesión de Events (carpeta + `.phootflow` + `.phootflow/`) como unidad de fotos | Jerarquía temporada → competición → partido/sesión, con metadatos; enlazar cada nodo a 0..n sesiones de Events |
| 4 Catálogo de deportes | Patrón de «categorías como datos» de ACADEMY (`assets/academy/categorias.json` + las del usuario) | `assets/sports/disciplinas.json` + propias en `%APPDATA%`; cada disciplina = metadatos y reglas (prompts CLIP, estilo, recorte, posiciones, campos del deportista) |
| 5 Clubes, equipos, deportistas | `flow_merge.read_table` (CSV/XLSX ya leídos) | Modelo de datos, importar/actualizar plantillas por CSV/XLSX con conciliación |
| 6 Clasificación IA | YOLOX (personas, pelota), dHash, ráfagas, nitidez, `scene_ai`, `suggest_fixes` | Disciplina por CLIP con prompts de la disciplina; **dorsales** (OCR local); color de equipación; agrupar secuencias de acción más allá de la ráfaga; confianza visible por sugerencia |
| 7 Flujo | Events entero (importar, analizar, revisar, lotes, exportar, originales) | Favoritas (Events solo tiene conservar/descartar) y organizar por partido/equipo/deportista |
| 8 Galerías | `flow_share` (Drive), `flow_assets` (colecciones, favoritas), `FR.DELIVERY` | Tipos de galería deportiva, **marca de agua**, **impedir descarga** (Drive: `copyRequiresWriterPermission`, no usado), portada, galería por deportista con consentimiento |
| 9 Athlete Photo Finder | Filtro de Events (`visible`), `PeopleBar` como interfaz de referencia | Asignaciones foto↔deportista con origen, confianza y confirmación |
| 10 Venta | — | **Todo**. No hay pedidos, productos de foto, precios ni pago |
| 11 Portal de clubes | Drive por carpeta (como Flow) | Cuentas, multi-organización, web: no existe |
| 12 Media | Graphics (4 plantillas), `flow_merge`, «Diseñar con las fotos de la sesión», marca | Plantillas que lean el partido (rival, marcador, fecha) y la plantilla del equipo |
| 13 Privacidad | Licencia local, nada sale del equipo salvo Drive | Consentimientos, menores, retención, auditoría, **apagar la biometría** |
| 14 Automatización | `Worker("auto")`, ajustes guardados, `session_setup` | Recetas configurables con registro y deshacer |
| 15 Comercial | Catálogo con `categoria = 'workspace'`, `workspace_compatibles`, composiciones versionadas | Fila `WS-SPORTS`, derecho `workspace.sports.access`, composición v2 de PF-ALL |

---

## 3. Problemas detectados

### 3.1 Biometría activa por defecto (bloqueante para SPORTS)

- `app.py` carga SFace al arrancar (`E.setup_faces`) y `analyze` guarda en `Photo.people` el vector de cada cara
  (`analisis.json`); además `face_pass_many` completa las sesiones antiguas. No hay interruptor.
- `people.Known` guarda caras de personas con nombre en `%APPDATA%\PhootFlow\personas\conocidas.json` y las
  **reconoce en otras sesiones**. Con deportistas menores eso es un perfil biométrico persistente.
- Para el uso actual de David (bodas, uso personal) puede ser aceptable; para SPORTS con clubes no lo es por
  defecto (RGPD art. 9: dato biométrico para identificar = categoría especial; con menores, consentimiento de
  los tutores).
- **Propuesta (fase 1):** ajuste global «Reconocer caras (Personas)» **apagado por defecto en las sesiones de
  SPORTS** y, en general, que se pueda apagar; con él apagado no se calculan vectores ni se usa `Known`. Opción
  «Olvidar personas conocidas» y «Borrar vectores de esta sesión». Personas sigue funcionando igual para quien lo
  active.

### 3.2 Pagos y venta: no hay nada que reutilizar

- El encargo dice «integrar los sistemas existentes de pedidos, pagos, productos y licencias». **No existen**
  pedidos ni pagos. El único plan es Stripe Billing para las *suscripciones de PhootFlow* (fase 5 de
  `modelo_comercial.md`, sin empezar).
- Vender fotos a terceros (familias, clubes) implica: un escaparate público, carrito, cobro a clientes de David (no
  a clientes de PhootFlow), IVA de David, entrega tras el pago y, si un club cobra comisión, reparto de ingresos
  (Stripe Connect). Es un producto web, no una pantalla de escritorio.
- No se puede «no crear un sistema de pagos independiente» y a la vez vender fotos sin crearlo. Hay que decidirlo
  (§7).

### 3.3 Sin usuarios ni organizaciones

- La app no tiene cuentas; el servidor solo emite tokens de licencia. «Separar datos entre clubes» hoy solo puede
  ser **separación local por carpeta** y **una carpeta de Drive por club/galería** con su enlace. Un portal con
  inicio de sesión de clubes es un proyecto de servidor + web (posible base: el stack web de PhootFlow-Mobile y
  Supabase con RLS), no del workspace.

### 3.4 Galerías

- `flow_share` comparte con «cualquiera con el enlace puede comentar»: cualquiera con el enlace **puede
  descargar** a tamaño de 2048 px. No hay marca de agua, ni bloqueo de descarga, ni caducidad del enlace, ni
  galería privada con contraseña. Drive admite `copyRequiresWriterPermission` (desactiva descargar/imprimir/copiar
  para lectores y comentaristas) y `expirationTime` en permisos de usuario, no en «anyone».
- Para comentar hace falta cuenta de Google: aceptable para un club, incómodo para familias.
- Sin probar con una cuenta real (lo dicen `docs/flow.md` y la hoja de ruta).

### 3.5 Clasificación

- `scene_ai` decide **el tipo de la sesión** («Deporte»), no la disciplina ni nada por foto. CLIP ya está cargado:
  clasificar disciplina por foto es barato con prompts por disciplina.
- YOLOX solo da «persona» y «pelota» (COCO). No hay dorsal, equipación ni número. COCO no tiene raqueta de pádel
  aparte (sí «tennis racket» 38, «frisbee», «skis», «snowboard», «surfboard», «bicycle», «motorcycle»): se pueden
  añadir clases COCO por disciplina sin modelo nuevo.
- Las ráfagas se agrupan para **descartar**; no hay «secuencia de acción» como grupo navegable.

### 3.6 Deuda y duplicidades

| Duplicidad | Dónde | Propuesta |
|---|---|---|
| Dos caminos a Drive | Events sube la sesión (`app.py`) y Flow comparte galerías (`flow_share`) | SPORTS usa solo `flow_share` (galería = compartición); Events sigue igual |
| Dos marcas | Graphics `marca.json` y Flow `brands` (copia) | Usar la de Flow para clubes hasta el servicio común de marca (hoja de ruta H5c) |
| Dos detectores de duplicados | `engine.cull` (dHash + hora) y `flow_assets.duplicates` | SPORTS lee los de Events (tiene la hora de la ráfaga) |
| Tres capas «Deporte» | `styles` (revelado), `session_setup` (tipo), `session_presets` (perfil) | Correcto por diseño; la disciplina debe **elegir** entre ellas, no añadir una cuarta |
| Favoritas solo en Flow | Events: conservar/descartar; Flow: `favorite`, `rating` | La selección deportiva (favoritas, estrellas) en los datos de SPORTS o en Events, no en ambos (§5.3) |
| Documentos contradictorios | `modelo_comercial.md` §1 dice GALLERY/REVIEW/DELIVERY «pendientes»; `docs/flow.md` los da por hechos | Corregir `modelo_comercial.md` en la fase 1 |

### 3.7 Datos de prueba

- Las pruebas no pueden usar fotos reales (repo público). Dorsales y equipaciones se prueban con imágenes
  sintéticas (números dibujados, camisetas de color); el OCR real necesitará validación manual con sesiones de
  David fuera del repo.

---

## 4. Arquitectura propuesta

### 4.1 Principios

- **Workspace, no entorno:** `WS-SPORTS` registrado en `workspaces/registry.py` como TATTOO (`sports/workspace.py`),
  derecho `workspace.sports.access`, vista creada al entrar, sin condicionar motores.
- **Las fotos no se copian:** un partido apunta a sesiones de Events (ruta del `.phootflow` y de la carpeta de
  salida). El análisis, la revisión y la entrega siguen siendo de Events (`analisis.json`, `revision.json`,
  `Entrega/`).
- **Lo deportivo son datos y configuración:** disciplinas en JSON; ningún `if deporte == "fútbol"` en el núcleo.
- **Toda identificación es una sugerencia con origen y confianza** hasta que una persona la confirma.
- **Privacidad por defecto:** sin biometría, sin publicar nada sin consentimiento registrado.

### 4.2 Paquete `sports/` (sin Qt salvo `view.py`)

| Módulo | Contenido |
|---|---|
| `catalog.py` | Disciplinas como datos (`assets/sports/disciplinas.json` + `%APPDATA%\PhootFlow\sports\disciplinas\*.json` que mandan por id): nombre, icono, `parent` (motor → F1, MotoGP), campos del deportista (posición, peso, categoría), posiciones, tipo de evento (partido/carrera/prueba), prompts CLIP, clases COCO útiles, estilo y perfil de Events sugeridos, plantillas de Graphics |
| `model.py` | Temporadas, competiciones (liga, torneo, campeonato, carrera), eventos (partido, entrenamiento, sesión), clubes, equipos, deportistas, fotógrafos, estado; ids estables; `clean_*` que conserva claves desconocidas (como ACADEMY) |
| `store.py` | `%APPDATA%\PhootFlow\sports\` (base local) **o** un archivo por temporada/organización: decisión en §7. Versiones y recuperación como `flow_store`/`tattoo.store` |
| `roster.py` | Importar/actualizar plantillas desde CSV/XLSX con `flow_merge.read_table`; mapeo de columnas, conciliación (nuevo, cambia, baja) con vista previa antes de aplicar |
| `assign.py` | Asignaciones foto ↔ deportista/equipo: `{photo, athlete/team, source: manual|dorsal|roster|color|face, score, state: suggested|confirmed|rejected, by, when}`. «No es X» manda, como en Personas. Se guarda junto a la sesión (`<salida>/.phootflow/sports.json`) para que viaje con ella |
| `classify.py` | Orquesta sugerencias sobre lo que ya da `analyze`: disciplina por foto (CLIP, prompts del catálogo), dorsales (proveedor de AI Core), color de equipación en la caja de la persona (histograma Lab, sin biometría) → equipo; secuencias (ráfagas de `cull` + continuidad temporal) |
| `consent.py` | Por deportista: menor sí/no, tutor, ámbitos (publicar, vender, galería individual, redes del club, reconocimiento facial), fecha, caducidad, documento adjunto; `allowed(athlete, ámbito)` es lo único que consultan galerías, venta y automatizaciones |
| `audit.py` | Registro local de solo añadir (`sports\registro.jsonl`): importar, confirmar, publicar, despublicar, entregar, borrar |
| `galleries.py` | Tipos (partido, equipo, club, torneo, deportista, temporada) = **comparticiones de `flow_share`** con filtros sobre las asignaciones; respeta `consent.allowed`; marca de agua y bloqueo de descarga |
| `media.py` | Rellena plantillas de Graphics/Flow con el partido y la plantilla (`flow_merge.fill`) |
| `view.py` | Interfaz (§4.5) |

### 4.3 Cambios fuera del paquete (pequeños y comunes)

| Dónde | Cambio | Por qué es común |
|---|---|---|
| `engine`/`app` (Events) | Interruptor de reconocimiento facial; con él apagado no se calculan vectores | Privacidad para todos los usos |
| `export_formats` | `watermark(img, logo/texto, posición, opacidad)` | Galerías de Flow y entrega de Events también |
| `drive.py` | Opción `copyRequiresWriterPermission` al compartir | Flow GALLERY también |
| `ai_core` | Proveedor `ocr/` (detector de texto + reconocedor de dígitos, ONNX local) detrás de la interfaz de proveedores | Lo podrán usar Flow (texto en fotos) o Graphics |
| `derechos.py` + migración 004 | `WS_SPORTS_ACCESS`, fila `WS-SPORTS` (`vendible = false`), compatible con PF-PHO, composición v2 de PF-ALL | Mismo patrón que TATTOO |
| Events | Favorita (★) por foto en la revisión, guardada en `revision.json` y en el XMP (`xmp:Rating` 5 o etiqueta) | La pide el flujo deportivo y sirve a bodas |

### 4.4 Comercial

- `WS-SPORTS` con `categoria = 'workspace'`, `requiere = [environment.events.access]` **solo**.
- `workspace_compatibles`: PF-PHO (opcional). PF-CRV: no (no tiene Events). PF-ALL: incluido con composición v2
  (decisión de David, igual que con TATTOO).
- Galerías: usan el **motor** `flow_share` desde la vista de SPORTS; no abren el entorno Flow, así que no piden
  `environment.flow.access` (regla vigente: los motores compartidos nunca se condicionan).
- Media (carteles, alineaciones): botón «Abrir en Graphics» solo si `environment.graphics.access`; si no, la
  ficha dice qué producto lo incluye (`why_not`).
- Venta de fotos: si llega, sería un **servicio** con coste (`categoria = 'servicio'`, §3.5 del modelo
  comercial), no parte del derecho del workspace.

### 4.5 Interfaz (dentro del Shell, tema común)

Barra lateral del workspace: **Inicio** (temporada actual, próximos partidos, pendientes de confirmar,
galerías publicadas), **Eventos** (árbol temporada → competición → partido; asociar sesiones de Events; «Abrir en
Events»), **Clubes y equipos**, **Deportistas** (con consentimientos), **Clasificar** (sugerencias por confianza,
aceptar/rechazar en lote), **Buscar deportista** (Photo Finder), **Galerías**, **Media**, **Informes**.
«Ventas» y «Portal» no aparecen hasta que existan (no se crean pantallas vacías).

---

## 5. Detalles de diseño que conviene fijar antes de programar

### 5.1 Identificación sin biometría (orden de fuerza)

1. **Selección humana** (siempre gana).
2. **Dorsal leído** + plantilla del equipo del partido: sugiere al deportista con ese número en ese partido. Nunca
   se confirma solo: dos equipos pueden tener el mismo dorsal y el número puede estar tapado o mal leído.
3. **Color de equipación** → equipo (de los dos del partido), útil para «fotos del equipo X».
4. **Contexto**: hora de la foto dentro del calendario del evento (pruebas, mangas, categorías).
5. **Reconocimiento facial**: solo si está activado y el consentimiento del deportista lo permite; nunca entre
   temporadas sin ese consentimiento.

Cada sugerencia muestra su origen y su confianza; las pruebas comprueban que nada pasa a `confirmed` sin acción.

### 5.2 OCR de dorsales

- Local y sin red (como el resto de la IA). Candidatos a evaluar en la fase 3: detector de texto ligero (p. ej.
  DBNet/PP-OCR en ONNX, Apache-2.0) + reconocedor restringido a dígitos, sobre la caja de cada persona de YOLOX.
  Licencias y tamaño a comprobar antes de elegir; descarga con SHA-256 como los demás modelos.
- Medir en sesiones reales de David (fuera del repo) y con dorsales sintéticos en las pruebas.

### 5.3 Selección y favoritas

Events solo tiene conservar/descartar. Propuesta: añadir ★ por foto en Events (útil también en bodas) y que SPORTS
la lea; las selecciones por galería (lo que elige el club) quedan en la compartición de `flow_share`, como hoy.

---

## 6. Plan por fases (sobre lo real)

| Fase | Qué | Resultado comprobable |
|---|---|---|
| **0 ✓** | Esta auditoría | Este documento |
| **1 — Consolidar** | Interruptor de reconocimiento facial y «olvidar»; ★ en Events; corregir `modelo_comercial.md`; `WS-SPORTS` en `derechos` (no vendible) + registro del workspace con vista mínima **útil** (lista de sesiones de Events del tipo Deporte con sus datos ya existentes) | Pruebas: sin vectores con el interruptor apagado; acceso con y sin derecho |
| **2 — Eventos, clubes, equipos** | `catalog`, `model`, `store`, `roster`, `consent`, `audit`; asociar sesiones de Events a partidos | Criterios 1, 2, 3 (importar = sesión de Events asociada) |
| **3 ✓ — Clasificación** | Disciplina por foto (CLIP), color de equipación, secuencias, **OCR de dorsales** (proveedor AI Core), panel de sugerencias con confianza | Criterios 4, 5 |
| **4 — Photo Finder** | Buscar por equipo/deportista/dorsal, confirmar/rechazar, galería individual | Criterio 6 |
| **5 — Galerías** | Tipos de galería sobre `flow_share`, marca de agua, bloqueo de descarga, consentimiento obligatorio, portada; prueba con cuenta real de Drive | Criterios 7, 8, 10 |
| **6 — Venta** | Solo tras decidir §7.3; lo mínimo: pedidos manuales (club pide lista de fotos → entrega por Drive) | Criterio 9 |
| **7 — Portal** | Solo si se decide hacer servidor web con cuentas | — |
| **8 — Media y automatización** | Plantillas rellenas con el partido; recetas («al terminar el partido: analizar → clasificar → galería privada para revisar») con registro y deshacer; nunca publicar sin consentimiento | — |

### 6.1 Fase 1: qué se hizo

- **Reconocer caras apagado por defecto en todo PhootFlow** (decisión de David): `E.FACES["enabled"]`, chip
  «Reconocer caras (Personas)» en ⚙ › Privacidad con confirmación al encender (ajuste del equipo, no de la sesión),
  «Borrar datos de caras…» (vectores de la sesión, `personas.json` y `conocidas.json`). Apagado no se descarga ni
  carga SFace y el panel Personas no se usa aunque haya caras guardadas de antes; lo guardado no se borra solo.
- **Favoritas ★** en Events: tecla F en la ventana y en la revisión, filtro «★», `revision.json` y 5 estrellas en
  el XMP.
- **WS-SPORTS** en `derechos.CATALOGO_V1` y en la migración 003 (`vendible = false`, requiere solo Events,
  opcional con PF-PHO, incluido en PF-ALL). La función de licencias lee el catálogo de la base de datos: no cambia.
- `docs/modelo_comercial.md` corregido (GALLERY/REVIEW/DELIVERY de Flow ya existen).
- **Aplazado a la fase 2:** la vista del workspace. Otras sesiones están creando ahora piezas comunes para
  workspaces sobre Events (`workspaces/project_store.py`, y `workspaces/photo_sessions` que ya importa NIGHTLIFE
  pero aún no existe). SPORTS sigue `planned` en `workspaces/catalog.py` y su vista se hará sobre esas piezas en
  vez de duplicarlas. CELEBRATION tiene ya un modelo de consentimientos con menores (`celebration/model.py`):
  el de SPORTS debe salir de ahí o de una pieza común, no ser un tercero.

### 6.2 Fase 2: qué se hizo

- Un archivo `.pfsports` por club (decisión de David): `sports/model.py` (temporadas, equipos, deportistas,
  eventos con sesiones de Events, consentimiento de `celebration.model`, caras del club solo con el sí de todos,
  registro de solo añadir), `sports/store.py` (`ProjectStore` + copia para otro PC), `sports/catalog.py` +
  `assets/sports/disciplinas.json`, `sports/roster.py` (CSV/XLSX con plan antes de aplicar; nunca importa
  consentimientos ni borra fichas), `sports/view.py` y registro `development` en `sports/workspace.py`.
- La vista usa el kit común de los workspaces (`workspaces/view_kit.py`).

### 6.3 Fase 3: qué se hizo (16/12/2026)

- `sports/assign.py`: asignaciones foto ↔ deportista o equipo en `<salida>/.phootflow/sports.json`, **junto a la
  sesión** (viajan con ella; de otro club o evento no se mezclan). Origen manual/dorsal/equipación/contexto/cara y
  estado sugerida/confirmada/rechazada. Volver a clasificar nunca confirma, no resucita lo rechazado ni toca lo
  confirmado; «Asignar a mano» manda.
- `sports/classify.py`: sobre el análisis de Events (personas de YOLOX, hora, vista previa), sin revelar RAW ni
  tocar Events; las descartadas en la revisión se saltan y lo que no cambió no se vuelve a medir. Disciplina por foto
  con la IA de escena (CLIP) y `assets/sports/disciplinas_embeddings.*` (`tools/crear_embeddings_disciplinas.py`;
  ≈40 ms por foto): marca las que parecen de otro deporte. Secuencias de ≥ 3 disparos con ≤ 2 s entre ellos.
- `sports/kits.py`: color del torso (k-means en Lab) contra los colores escritos en la ficha del equipo y los nuevos
  «Colores del rival» del evento (`rival_colors`; nombres en español, compuestos como «azulgrana», `#hex`). Sin
  sugerencia si dos equipos visten parecido. **No mira caras.**
- `sports/bibs.py` + `ai_core/ocr/` (interfaz de proveedores locales de lectura de números): el dorsal leído se cruza
  con la plantilla de los equipos del evento (o la equipación, si la hay); un dorsal del rival no se asigna. **Aún sin
  proveedor**: falta la decisión §7.7 (modelo de ≈10–20 MB) y elegir modelo y licencia. Sin él se clasifica sin
  dorsales y la vista lo dice.
- Vista: sección «Clasificar» (evento, «Clasificar fotos» en un hilo, avisos de colores que faltan, tabla con
  miniatura, origen, confianza y secuencia; confirmar, rechazar, deshacer, asignar a mano, confirmar las de ≥ 80 %).
  Cada acción va al registro del club.
- Pendiente: proveedor de dorsales; contexto por la hora dentro del calendario del evento (pruebas y mangas); medir
  en sesiones reales de David (fuera del repo).

### 6.4 Fase 4, motor del Photo Finder (23/12/2026; sin pantalla)

- `sports/finder.py` (sin Qt): `find` = las fotos de un deportista o un equipo en todos los eventos del club (lee las
  asignaciones de cada sesión, nada se mide), `with_team` añade las confirmadas de su equipo (lo rechazado para el
  deportista no vuelve por el equipo); `decide` confirma, rechaza o deshace desde el buscador; `assign_photo`.
  `export_athlete` copia **solo lo confirmado** y solo con su permiso de imagen los JPG de entrega que ya exportó
  Events a `<destino>/<deportista>/<fecha evento>/` (nunca mueve, no pisa ni revela; lo no exportado cuenta como
  «falta»). El JPG se busca por el nombre de la foto en el análisis (`data["name"]`): dos cámaras con DSC0001
  (`.ARW` y `.NEF`) son `DSC0001_ARW` y `DSC0001_NEF`.
- Sin la sección «Buscar deportista» de la vista: el catálogo sigue con «finder» planificado hasta que la haya.

### 6.5 Reconocer a cada deportista por fotos de referencia (D-312, D-315; 23/12/2026; solo el motor)

**Ya no espera a la revisión legal (D-345, 24/12/2026).** Sigue apagado de fábrica y persona por persona. El texto
del permiso **no lo ha revisado ningún abogado** y no se dice lo contrario en ningún sitio: la hoja pone «Texto
propuesto por PhootFlow. Compruébalo antes de usarlo con tu club». Nada de esto afirma que cumpla la ley.

Lo que cambia con D-345:
- **Una pantalla al encender** (`faces_ui.NoticeDialog`; también antes de agrupar por primera vez): qué analiza
  (también la cara de quien no ha dado permiso), qué guarda, cuánto tiempo, qué hace con ello y que el responsable es
  el fotógrafo. Se apunta en `privacy.face_notice`; al apagar se olvida.
- **Texto del permiso** (`model.face_text`): el de PhootFlow («phootflow-1») o el del club (`set_face_text`,
  «club-1», «club-2»…; «Texto del permiso…» en Privacidad). Cada permiso guarda versión y huella SHA-256 del texto
  firmado; si el texto cambia, deja de valer y se borran sus datos. «Ver lo firmado» enseña el que se firmó.
- **Borrado**: al retirar se borran en el momento las referencias, las propuestas sin confirmar, el parecido y el
  motivo de lo ya confirmado o rechazado y los grupos a medias; `faces.leftovers` lo comprueba en el disco y avisa
  si queda algo (una carpeta de fotos sin conectar). Deshacer o volver a una versión no devuelve un permiso retirado
  (`model.keep_faces_privacy`). Al abrir SPORTS se borra lo de las temporadas acabadas de **todos** los clubes
  (`store.expire_faces`). Una temporada sin fecha de fin vale un año desde la firma.
- Recorrido entero, mirando el disco: `tests/test_sports_faces_recorrido.py`.
- **Ojo:** SPORTS necesita el interruptor general «Reconocer caras», y con él encendido Events guarda las caras de
  las sesiones que analiza en su `analisis.json`, sin cifrar y de todos los que salen. La pantalla lo dice.

- **Autorización por persona** (`sports/model.py`): `face_auth` de cada deportista = concedida, quién firma, fecha,
  versión y huella del texto, temporada y retirada. `grant_faces`/`revoke_faces` (al
  `log`, sin datos de caras); `face_auth_ok` es la única puerta: activo, concedida y sin retirar, mismo texto, de la
  temporada actual y sin acabar; en un menor firma su tutor, nunca él mismo. Sustituye al «todo el club o nadie»
  de antes en SPORTS (CELEBRATION no cambia): el club se enciende con al menos uno autorizado. El «sí» a caras del
  consentimiento antiguo (`consent.faces`) no vale para esto: se vuelve a pedir. `update` no puede tocar `face_auth`.
- **Referencias** (`sports/faces.py`): de 1 a 5 fotos por persona con YuNet y SFace de Events (ni modelos ni
  dependencias nuevas). Se rechaza, diciendo por qué: sin cara, varias caras sin elegir cuál (devuelve las cajas),
  cara pequeña (< `MIN_SIDE`) o borrosa (< `MIN_BLUR`). Solo se guarda el vector, cifrado con DPAPI
  (`storage.secrets`) en `<cfg>/sports/caras/<club>.bin`: nunca en el `.pfsports`, ni al exportar o duplicar, ni en
  `personas/conocidas.json`, ni en la nube, ni en registros. Borrar el club lo borra (`sports.store.delete`).
- **En los partidos** (`faces.matcher` → `classify_session(…, faces=)`): solo los deportistas de los equipos del
  evento con autorización vigente y referencia. Las caras de la foto se calculan de la vista previa, se comparan en
  memoria y se olvidan (de quien no está en la lista no queda ni vector, ni recorte, ni recuento); no se usan los
  vectores que pueda traer `analisis.json`. Sugerencia de origen `face` con confianza y motivo; si ya la propone el
  dorsal, la cara la refuerza (`face`, `face_note`) sin cambiar su origen; lo rechazado no vuelve; dos que se
  parecen casi igual (≤ `MARGIN`) se proponen los dos con el aviso. Sin `faces=` no se mira ninguna cara.
- **Borrado** (`faces.sync`, idempotente; también antes de añadir o de comparar): retirar, baja, quitar la ficha,
  apagar el club o acabar la temporada borran la referencia y las sugerencias por cara sin confirmar; lo confirmado
  a mano se queda. El `log` dice el hecho («Datos de caras borrados: 1 referencia(s), 2 sugerencia(s)»), nunca el
  dato.
- **Interruptores**: los dos hacen falta, el del club (`privacy.face_recognition`) y el general de PhootFlow
  (`engine.faces_enabled`, ⚙ › Privacidad). Nada los enciende solo.
- **Sin ventana todavía** (la dibuja Diseño): la vista de SPORTS no llama aún a `matcher` ni a `sync`; cuando la
  haya, `sync` al guardar el club y al abrirlo. Recoger fotos por web: sin código (D-210 a D-221).
- **Sin caras reales no se ha podido medir**: los umbrales `MATCH` (0,45) y `MARGIN` (0,05) vienen de `people.py`
  (SFace en LFW) y `MIN_SIDE`/`MIN_BLUR` son de partida; falta ver con fotos de partidos cuántas propuestas
  acierta, cuántas se equivocan, cómo van los niños pequeños (las caras cambian en una temporada), los hermanos,
  las gafas, cascos o caras de perfil, y la luz de pabellón. Las pruebas usan vectores inventados y un describidor
  falso (`tests/test_sports_faces.py`).

- **La otra manera, sin fotos de referencia (D-316, `sports/groups.py`)**: `build` busca las caras de las fotos del
  evento (vista previa de Events) y las agrupa con `people.People` (el mismo agrupador; unir, sacar o pasar una cara,
  «No es X» = `not_this`). `hints` da como pista los deportistas que el dorsal o la equipación ya proponen en esas
  fotos. `name_group` pone nombre (de la plantilla o uno nuevo) y **confirma** las fotos para esa persona; solo con
  su autorización vigente y el club encendido guarda sus mejores caras como referencia (`faces.store_vectors`); sin
  ella, el nombre vale para esas fotos y no se guarda ninguna cara. Los grupos viven en memoria y en un temporal
  cifrado (`grupos_<club>_<evento>.bin`) que se borra al pulsar «Terminar» (`finish`) o, si se cerró a medias, al volver a abrir SPORTS (`sweep`); nunca
  en `analisis.json` ni en `conocidas.json`. Pide solo el interruptor general (no el del club: aún no hay nadie
  autorizado). Pruebas en `tests/test_sports_groups.py`.

- **Pantallas (D-324, `sports/faces_ui.py`)**: «Agrupar por caras» (desde Clasificar), el grupo con «¿Quién es?»,
  el permiso persona a persona (quién firma, qué es del deportista, fecha, «lo ha firmado y tengo el papel»; si
  falta algo no guarda), «Imprimir para firmar», «Ver lo firmado», las fotos de referencia (1 a 5) y la lista de
  permisos de Privacidad con «Retirar…». Todo apagado de fábrica. «Por la cara» solo propone (`groups.propose_names`, `faces.Matcher`).

**Preguntas para un abogado** (sin resolver; desde D-345 no impiden usarlo):
1. El texto de autorización (`model.FACE_TERMS`): qué se trata, para qué, cuánto tiempo, quién lo ve, cómo retirarla; uno
   para mayores y otro para tutores. Al cambiarlo, se sube la versión y las anteriores dejan de valer.
2. Una opción **sin caras** igual de válida para quien no la da (dorsal, equipación, a mano), sin peor servicio.
3. Terceros que salen en las fotos (rivales, público, árbitros): sus caras se comparan aunque luego se tiren; si
   eso es aceptable y cómo se informa.
4. La edad: desde qué edad firma el propio menor (en España se suele citar 14 años) y qué hace falta antes.
5. Plazos: hoy, la temporada; si hace falta menos, y cuánto se guarda el registro de autorizaciones.
6. **Agrupar por caras (D-316) calcula la cara de todos los que salen**: menores sin permiso, rivales y público,
   aunque luego se borre. Va en memoria y en un temporal cifrado que se borra al pulsar «Terminar» o al volver a
   abrir SPORTS si se cerró a medias (D-324). ¿Es tratamiento de datos biométricos de terceros sin base legal?
7. El texto «Qué se acepta» (`FACE_TERMS`) y la hoja «Imprimir para firmar» (`sports/face_form.py`) son
   una propuesta de PhootFlow y lo dicen en cada hoja. PhootFlow no guarda copia escaneada del papel (lo decide David): solo
   quién firma, qué es del deportista, la fecha y la versión del texto. ¿Basta con eso como prueba?
8. Si hace falta una evaluación de impacto (EIPD) antes de usarlo con un club, y quién es responsable y quién
   encargado (el fotógrafo, el club).

Encaje con la hoja de ruta: SPORTS estaba en H7 detrás de TATTOO y DTF. La fase 1 (privacidad) conviene
hacerla ya aunque SPORTS espere, porque afecta a Events tal cual está.

---

## 7. Decisiones que necesito de David

1. **Biometría:** ¿reconocimiento facial apagado por defecto en todo PhootFlow, o solo en sesiones de SPORTS?
2. **Dónde viven los datos:** una base local por equipo (`%APPDATA%\PhootFlow\sports`) o un archivo por
   organización/temporada que se pueda copiar a otro PC (recomiendo **archivo por organización**: separa clubes
   sin servidor).
3. **Venta de fotos:** (a) no por ahora (pedidos manuales de clubes y entrega por Drive); (b) enlaces de pago de
   Stripe por pack, creados a mano, sin carrito; (c) tienda web propia con carrito y Stripe Connect (proyecto web
   aparte). Recomiendo **(a) ahora y (b) después**.
4. **Portal de clubes:** carpeta de Drive por club en v1 (recomendado) o servidor web con cuentas.
5. **Comercial:** confirmar PF-PHO opcional / PF-CRV sin acceso / PF-ALL incluido, y que SPORTS requiere solo
   Events.
6. **Prioridad:** ¿SPORTS sube por delante de DTF (hoja de ruta C.4)?
7. **OCR:** ¿aceptable descargar un modelo de ≈10–20 MB la primera vez, como YOLOX?

---

## 8. Criterios de aceptación de la primera versión consolidada

| # | Criterio | Fase | Con qué |
|---|---|---|---|
| 1 | Crear un evento deportivo | 2 | `sports.model` |
| 2 | Asociar equipos y deportistas | 2 | `roster` (CSV/XLSX) |
| 3 | Importar fotografías | 2 | Sesión de Events asociada (analizar = Events) |
| 4 | Clasificarlas | 3 | `classify` sobre `analyze` |
| 5 | Asociarlas a eventos y equipos | 3 | `assign` |
| 6 | Corregir manualmente | 4 | Photo Finder |
| 7 | Crear galerías | 5 | `galleries` sobre `flow_share` |
| 8 | Compartir con permisos | 5 | Drive + consentimiento + sin descarga |
| 9 | Seleccionar y adquirir | 5 / 6 | Favoritas de la galería; adquirir según §7.3 |
| 10 | Entregar mediante FLOW | 5 | `flow_share` / `FR.DELIVERY` |
