# CELEBRATION STUDIO: auditoría, arquitectura y fases

Specialized Workspace para bodas, bautizos, comuniones, cumpleaños, quinceañeras y cualquier celebración. No es un
entorno ni un producto principal: une Events (fotos), Studio/Edits (retoque) y Flow (álbumes y galerías) alrededor
del **evento como proyecto**.

Estado: **fase 1 hecha** (15/12/2026). Decisiones de David (15/12/2026):

1. Biometría: Events sigue como está (Personas con SFace para su uso); en CELEBRATION el reconocimiento de caras
   está **apagado en cada proyecto** y solo se enciende con el consentimiento de todas las personas registradas.
2. Comercial: complemento de PF-PHO, incluido en PF-ALL, no vendible hasta que exista el flujo completo.
3. Fuera de esta versión: portal web propio, pedidos y pagos, música en los vídeos.

## 1. Auditoría (fase 0)

| Área | Qué existe | Qué falta |
|---|---|---|
| Importar, analizar, descartar | Events: análisis, `cull`, dHash, ráfagas (≤ 1 s), nitidez, ojos cerrados, `ph.fix`, revisión, originales intocables | **Una sesión = una carpeta sin subcarpetas** (`E.list_photos`): ni varias cámaras ni fotógrafos en un evento, ni desfase de hora por cámara |
| Metadatos | `ph.when` con subsegundos, marca, modelo, objetivo, artista | Número de serie del cuerpo (dos cámaras iguales) |
| Escena e IA | `styles.detect_scene`, CLIP (`scene_ai`), tipos de sesión de Events | Momentos dentro del evento (ceremonia/banquete/fiesta); comprobar si el CLIP local admite textos nuevos |
| Personas | `people.py` (SFace, agrupación, conocidas) | Biometría activa por defecto en Events (`setup_faces` al arrancar). Sin papeles, familias ni lista de fotos de grupo |
| Edición | Studio, Edits, `portrait_fx`, «Mejorar con IA», propagación, estilos aprendidos, LUT | — |
| Biblioteca | `flow_assets` (referencias, colecciones, duplicados, vínculos) | — |
| Álbum | Flow: dobles páginas, maestras, lomo con el fabricante, `auto_layout`, `graphics_magic.album`, preflight | Plantillas por tipo de celebración, propuesta desde la narrativa |
| GALLERY/REVIEW | `flow_share` por Google Drive (favoritas, comentarios, veredictos) | Sin contraseña, caducidad, marca de agua ni restringir descargas; el cliente necesita cuenta de Google; sin probar con cuenta real |
| Vídeo | `G.export_video` (MP4 sin audio), GIF/WebP, `Presenter` de Flow | Música (ffmpeg + licencias) |
| Imprenta | `production.py` | Sigue acoplado al documento de Flow (para álbumes vale) |
| Diseño | Graphics (47 plantillas, marca), Vector | Plantillas de invitaciones y recordatorios |
| Clientes, pedidos, pagos | **No existen** (Stripe decidido solo para licencias) | Todo |
| Automatización | **No existe** | Todo |
| Consentimientos | **No existían** | Fase 1 (registro); puerta de publicación en la fase de galerías |

Duplicidades que se evitan: una segunda agrupación de personas, un tercer almacén de proyectos (de ahí
`workspaces/project_store.py`), otra galería, otro maquetador de álbumes, un editor de vídeo.

## 2. Arquitectura

```
celebration/
  model.py      sin Qt: proyecto .pfcelebration (ficha, cronología, personas, grupos, fotos de grupo,
                consentimientos, privacidad; referencias de las fases siguientes)
  profiles.py   sin Qt: perfiles como datos (assets/celebration/perfiles/*.json + %APPDATA%\PhootFlow\celebration\perfiles)
  store.py      sin Qt: workspaces.project_store.ProjectStore("celebration", …)
  workspace.py  registro (WS-CELEBRATION, requiere EVENTS; Studio, Edits y Flow opcionales)
  view.py       Qt: CelebrationView
workspaces/project_store.py   almacén común de proyectos de workspace (guardar, autoguardar, recuperar,
                              versiones, papelera, importar sin pisar, duplicar sin lo privado)
```

**Proyecto** (`%APPDATA%\PhootFlow\celebration\proyectos\<id>\proyecto.pfcelebration`):
`type` (14 tipos de `CM.TYPES`), `profile`, `date`, `status` (consulta → cerrado), `client` (nombre, notas),
colecciones `places`, `contacts`, `team`, `services`, `moments`, `participants`, `groups`, `group_shots`,
`privacy` (`face_recognition`, `retention_until`, notas) y, para las fases siguientes, `sources`, `albums`,
`galleries`, `deliverables`.

- Todas las colecciones se editan con `add` / `update` / `remove` / `move`, que mantienen las referencias: quitar a
  alguien lo quita de momentos, grupos y fotos de grupo; quitar un lugar o alguien del equipo deja el momento sin
  él. `normalize` sanea un archivo tocado a mano (tipos desconocidos, horas imposibles, ids repetidos, referencias
  sueltas).
- Cronología ordenada por hora (sin hora, al final); `overlaps` = momentos del mismo responsable que se pisan;
  `next_moments` = lo siguiente el día del evento.
- Fotos de grupo: salen las personas nombradas, las de sus grupos y las de sus **papeles** (`shot_people`), así la
  lista del perfil («Pareja con sus padres») funciona antes de dar nombres.
- Consentimiento por persona: imagen, publicar, caras, entrenar IA (siempre **no** por defecto), quién firma y
  fecha. En un menor un «sí» solo cuenta si consta quién firma (`consent_ok`, estado `tutor`). Sin esa firma, el menor
  cuenta como un «no» al compartir, entregar y en el álbum (`delivery.refuses`/`unsigned`, D-343).
  `publish_blockers` lo usará la galería; `can_enable_faces`/`set_face_recognition` impiden encender las caras sin
  el sí de todos (y la vista las apaga si después se retira uno). Duplicar un proyecto no copia consentimientos.
- Perfiles: momentos, servicios, papeles, fotos de grupo, galerías, álbum, orden de la narrativa (`story`) y tipo de
  sesión de Events. Seis incluidos (boda, bautizo, comunión, cumpleaños, quinceañera, general); los del usuario los
  sustituyen por id; «Guardar como perfil…» crea uno desde un proyecto. Ningún tipo hereda la estructura de boda.

**Comercial** (`derechos.py`, migración 003 aún sin desplegar): `workspace.celebration.access`, fila
WS-CELEBRATION (`vendible = false`, requiere `environment.events.access`), en la composición de PF-ALL y compatible
con PF-PHO. La puerta es la de siempre (`Shell.switch` → `registry.access`).

Un cliente con PF-PHO + WS-CELEBRATION **no tiene FLOW**. Decidido (D-328): el álbum usa el motor de Flow sin abrir el
entorno (los motores compartidos no se condicionan, `docs/modelo_comercial.md` §3.4) y solo retocarlo a mano pide FLOW.

## 3. Interfaz (fase 1)

Panel (pasos del flujo con su estado real, resumen, lo siguiente, avisos, lista de celebraciones), Evento (tipo,
perfil, fecha, estado, cliente, lugares, contactos, equipo, servicios), Cronología, Personas (búsqueda por nombre
sin tildes, papel y grupo; en qué momentos, grupos y fotos está cada uno), Grupos y fotos, Privacidad. Deshacer y
rehacer (`flow_history`), guardado automático, versiones con nombre, papelera. Avisos y preguntas pasan por
`_info`/`_ask` (sustituibles en pruebas). Pruebas: `tests/test_celebration.py`; selftest en `app.selftest`.

## 3b. Fuentes de fotos (fase 2)

- **Fuentes** (`doc["sources"]`): cada carpeta es una sesión de Events, enlazada por referencia con
  `workspaces/photo_sessions.link` o importada de una tarjeta (`PS.import_photos`: copia, nunca mueve ni borra el
  origen). Guardan quién del equipo hizo las fotos (`team`, el nombre en `photographer`) y el desfase de cada cámara
  (`offsets` = {cámara: segundos que se suman a su reloj}, hasta una semana). Quitar una fuente no toca la carpeta.
- **Lectura** (`celebration/photos.py`, sin Qt): solo la caché de Events (`analisis.json`, `revision.json` y las
  miniaturas `<foto>.thumb.jpg` de `<salida>/.phootflow`), con memo por fecha y tamaño. Una sesión sin analizar no
  aporta fotos (aviso: «ábrela en Events»). Cámara = marca + modelo sin repetir la marca (`camera_name`).
- **Hora corregida y momentos**: `time` = hora de la cámara + desfase. Cada momento con hora y no omitido abarca
  de su inicio a su fin, o hasta el siguiente, o `OPEN_END` minutos si es el último; la madrugada va después de la
  noche (`CM.clock`, `DAY_START` = 06:00). Una foto va al momento que la contiene que empezó más tarde (los anillos
  dentro de la ceremonia). Sin fecha en la ficha, el día con más fotos.
- **A mano** (`doc["photo_moments"]` = {«fuente/foto»: momento o «» = ninguno}): manda sobre la hora; «Por la hora»
  lo quita. Se limpia al quitar momentos o fuentes; duplicar como plantilla no lo lleva.
- **Relojes**: «Sincronizar dos cámaras» (`sync_offset`: la misma escena en dos cámaras, la de la izquierda
  manda) y desfase escrito a mano (`±H:MM:SS`); `clock_warnings` avisa de una cámara cuyas fotos caen a más de
  2 h de la cronología.
- **Persona**: sin caras. Las fotos de una persona son las de los momentos en que está nombrada, por sus grupos o
  en una foto de grupo de ese momento (`person_moments`).
- **Vista** (`celebration/photos_view.py`, `PhotosSection`, sección «Fotos»): fuentes con fotos, analizadas,
  conservadas y desfases; abrir en Events; rejilla de miniaturas (hasta `MAX_SHOWN`, con filtros de momento,
  cámara, persona, conservadas y ★) y «Pasar a un momento…». Se vuelve a leer al entrar en la sección.

## 3c. Selección (fase 3, D-320)

- `celebration/curation.py` (sin Qt), sobre lo que lee `celebration/photos.py`: `score` puntúa cada foto **dentro de
  su momento** (nitidez relativa —la de la cara si la hay—, ojos, ★ y conservada en Events, caras en los momentos de
  personas) con los motivos a favor y en contra; `sequences` agrupa disparos seguidos de la misma cámara a ≤ 4 s y
  casi iguales (dHash); `propose` da las mejores de cada momento según su prioridad (`TARGET`), una por secuencia,
  sin descartadas; `narrative` ordena los momentos como el `story` del perfil o el orden propio del proyecto.
- Todo es propuesta: solo `doc["selection"]` ({«fuente/foto»: «in» | «out»}, `CM.set_pick`) guarda lo que decide
  el usuario y manda; `accept` pasa lo propuesto a elegido sin tocar lo ya decidido. `doc["story"]` = orden propio.
- `leave_out` deja una fuera y dice cuál entra en su lugar (la quitada no vuelve); `missing` y `elsewhere` = momentos
  importantes sin fotos y en qué otro pueden estar; `skip_moment` = «No hubo…» (momento omitido, se recupera);
  `doc["story_order"]` = el del perfil, por la hora o el propio (que se conserva al mirar otro).
- **Vista** (`celebration/selection_view.py`, sección «Selección»): por momentos (propuestas y las demás), una a una
  con el porqué, ráfagas, «Lo que falta», la historia (arrastrar un momento = «El mío»; pantalla completa) y el
  resumen. Cada acción es un paso de Ctrl+Z. No escribe en Events ni mueve archivos: la prueba compara la carpeta de
  la sesión byte a byte. La caché de Events se lee en un hilo y solo si ha cambiado.
- `celebration/thumbs.py`: miniaturas en hilos, solo las que se ven (`Thumbs`, `PhotoGrid`), y la foto en grande
  (entrega de Events, JPG de dentro del RAW o la imagen).
- Con 10.000 fotos (caché de 45 MB, medido sin pantalla): entrar ≈1,5 s hasta ver la lista, cambiar de momento
  ≈0,13 s de media, elegir una ≈0,13 s, 25 miniaturas leídas al entrar. Mientras se lee la caché, la ventana puede
  pararse hasta ≈0,6 s. Pruebas en `tests/test_celebration.py` (`TestCuraduria`, `TestSeleccion`).

## 3d. Galería para los novios (hecha)

`celebration/delivery.py` (sin Qt) y `celebration/gallery_view.py` (sección «Galería»). No pide FLOW: usa el «Compartir»
común (`collab.transport.module_share` con enlace, `person_share` por correo) y el acabado de `portrait.delivery`
(`finished`, `render`: Edits, Studio, la entrega de Events o el revelado de partida; con el original archivado, la
entrega de Events).

- **Qué sale**: lo elegido en «Selección», en el orden de la historia, en copias de 2048 px como mucho y con marca.
  Poner al día saca lo que ya no va. Una sola galería abierta: pasar de enlace a correo, o al revés, cierra la otra.
- **Quién sale** (`plan`): un «no» bloquea. Sin caras no se sabe en qué fotos está esa persona, así que las de sus
  momentos quedan «por revisar» y no se envía **nada** hasta decir en cuáles sale (`doc["who"]`, se guarda y se deshace).
  «Fotos sí, publicar no» bloquea con enlace y no por correo (entrega privada). Lo que LIBRARY no deja compartir,
  fuera. No saber quién sale (nadie registrado, permisos pendientes de adultos, un «no» sin momento) solo avisa.
- **Lo que contestan** llega a la bandeja como propuesta (D-20). Al confirmarlo se marca `ratings.client` (♥) en la foto
  original; la Selección no cambia.
- Si cambia un permiso o la selección después de enviar, la página lo dice; no quita ni sube nada sola.
- Pruebas en `tests/test_celebration_gallery.py`, con Drive simulado. **Sin probar con un Drive de verdad.**

## 3e. De la selección al álbum (hecha, D-328 y D-330)

`celebration/album.py` (sin ventanas) + `celebration/album_view.py` (página «Álbum», lámina aprobada). El álbum es un
documento normal de Flow (`flow\documentos`), hecho con `flow_story.build(given=)`; el proyecto solo guarda cuál es
(`doc["albums"]`). Crear, ver, cambiar y sacar el PDF no piden FLOW; solo «Retocar en FLOW», con su motivo.

- **Tamaño**: 30×30, 30×20, 20×20 o a medida; dice cuánto se recorta de media. **Estilo**: Aireado, Normal, Muchas fotos.
- **Qué fotos**: las elegidas o, si el cliente ya ha pedido fotos en la galería, solo esas (favoritas → álbum).
- **Cambiar**: otra forma de página, sustituir (si ya está, se cambian de sitio), foto y título de aperturas y portada,
  otro tamaño o estilo conservando capítulos, títulos y aperturas. Todo con Deshacer.
- **Avisos** (`changes`): fotos nuevas, las que ya no están elegidas, ediciones más nuevas, orden o nombres de la historia y
  personas sin permiso. Nada se rehace solo; «Dejarlo así» calla ese aviso. Sin permiso avisa y no bloquea.
- **FLOW**: con cambios sin guardar allí, aquí solo se mira. Rehacer una página retocada pregunta y guarda versión.
- **PDF**: `production.preflight` y `export_print_pdf` (con progreso y Cancelar). Páginas pares: casilla del perfil de la
  imprenta, nunca impuesta; ofrece añadir la que falte en blanco.
- Con 10 000 fotos en la sesión: abrir una página 22 ms, rehacerla 32 ms, entrar en la sección menos de 1 s.
- Pruebas en `tests/test_celebration_album.py`. **Sin probar en una imprenta de verdad.**

## 3f. Entrega final (hecha, D-338)

`celebration/final.py`: qué fotos (conservadas, elegidas o pedidas por el cliente), una carpeta por momento, copia para el
móvil, PDF del álbum, ZIP y subida a Drive como entrega. Ponerla al día solo rehace lo cambiado, nunca pisa lo que no hizo
o alguien tocó, y lo que sobra va a la Papelera.
Antes de preparar, `preview` dice las carpetas, lo que ocupa, lo editado después, lo que sobra y lo que alguien ha tocado.
Se prepara en una carpeta al lado y pasa de una vez: si se para, no cabe o hay algo abierto, todo queda como estaba. La
subida se para y se retoma (`collab/transport/resume.py`, cuaderno en disco) y al ponerla al día solo sube lo cambiado.
Pruebas en `tests/test_celebration_final.py`, con Drive simulado.

La página es `celebration/final_view.py` (`DeliverySection`, lámina aprobada `CelebrationEntrega`): preparar, «¿Sale…?», ver
unas fotos y preparada. Mirar los archivos, preparar y subir van en un hilo y se puede seguir trabajando; una tira dice por
dónde va y deja parar. Lo hecho se apunta en su celebración aunque se haya abierto otra, y deshacer no lo cambia
(`CM.HAPPENED`). El enlace es el común (`module_share`, ventana `share_ui.ShareDialog`). Un «no» vale también **dentro del
PDF del álbum**: si lleva una foto que no puede salir, el álbum no sube y se dice (`final.album_block`).
Pruebas en `tests/test_celebration_final_view.py`.

## 3g. Lo que cambia después (repaso de cierre)

- **Carpeta movida o disco sin conectar**: `photos.lost` = fuentes con trabajo hecho que hoy no se leen. Mientras falte una,
  ni galería, ni entrega, ni «Rehacer» el álbum: sus fotos parecerían sobrar y se quitarían. «Decir dónde está…»
  (`model.moved_source`) cambia solo la carpeta: la fuente conserva su id, del que cuelga todo.
- **Permiso retirado con las fotos ya compartidas**: `delivery.exposed` las busca en los enlaces abiertos; se dice en
  Panel, Galería y Entrega. No se quita nada sin que se pida.
- **Foto editada después de enviar la galería**: `delivery.edited`, por la huella guardada al enviar (`sigs`).

Pruebas del recorrido entero en `tests/test_celebration_recorrido.py`. Qué falló y qué falta: `docs/celebration_cierre.md`.

## 4. Fases

| Fase | Contenido | Criterios de aceptación |
|---|---|---|
| 1 ✓ | Gestión: registro y puerta, modelo y almacén, perfiles, panel, ficha, cronología, personas y grupos, fotos de grupo, consentimientos | 1–4 |
| 2 ✓ | Fuentes de fotos: varias carpetas/cámaras/fotógrafos por evento con desfase de hora, cada una su sesión de Events (abrir con `Shell.open_session_file`, enlazar con `workspaces/photo_sessions.py`); vista unificada por momento, cámara o persona; asignar fotos a momentos por la hora | 5–6 |
| 3 ✓ | Selección: destacadas por momento, secuencias, narrativa (orden `story` del perfil), todo propuesto y revisable | 6 |
| 4 ✓ | Galería (§3d), álbum (§3e) y favoritas → álbum | — |
| 5 ✓ | Entrega (§3f): carpeta por momentos, ponerla al día y mandarla por Drive | 2–3 |
| 6 | Presentación y vídeo cronológico con lo que hay | — |
| 7 | Productos impresos y gráficos (invitaciones, recordatorios) | — |
| 8+ | Portal web, pedidos y pagos, automatización por recetas | decisión de David |
