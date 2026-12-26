PLAN S4 — Trabajar en local, híbrido o solo en la nube (STORAGE, con LIBRARY encima). Sin programar hasta tu visto bueno.

Qué pide David: «que library se apoye con un sistema en la nube y poder trabajar tanto únicamente sobre él, como híbrido, como solo en local; que el usuario pueda decidir». Precisión de David: configurable por el usuario, ver en Library dónde está cada archivo, conectar a la nube; empezar por hacer bien Drive y luego ver más conectores. Encaja con los tres modos de §2.5 de mi documento: local | hybrid | cloud_first (ya están en `storage/config.py` como MODES y se resuelven por niveles).

0. Capas (D1 del enlace de módulos, sin cambios)
- `storage/registry`: identidad y versiones de los BYTES + dónde está cada copia (local, Drive…) y en qué estado. Lo único que S4 escribe.
- `library/`: lo que se VE. Sigue sin escribir en el registro ni el registro en él. Se unen por `file_ref` (la columna ya existe en `catalog.py`): LIBRARY la rellena leyendo `registry.by_path`/`legacy_ids` (mismo sha1 de ruta), en solo lectura.
- Módulos: siguen trabajando con rutas locales. Nada de abrir archivos «en la nube» directamente: siempre `ensure_local` antes.

1. Elegir el modo (S4a, S)
- Por usuario (global), por producto/workspace, por proyecto y POR SESIÓN: ya cabe en `almacenamiento.json` (niveles global<product<workspace<project; la sesión de Events es un «project» con id = huella de la carpeta, la misma que `session:<huella>` de LIBRARY). `resolve()` ya devuelve modo, cuenta y raíz con su porqué.
- Interfaz: ⚙ › «Almacenamiento» (cuentas: Este equipo / Carpeta sincronizada / Google Drive; modo por defecto) y en Library, en la cabecera de una sesión/proyecto, un selector «Solo en este equipo · Híbrido · Solo en la nube» que escribe la regla de ese proyecto. Estilo: kit común y theme.py (pido a la sesión de estilo lo que haga falta en barras).
- Qué significa cada uno:
  * Solo local: como hoy. Nada sube. Las cuentas en la nube no se usan.
  * Híbrido: el original de trabajo está aquí; al terminar cada etapa (análisis, exportación, archivo) se sube una copia a la cuenta. «Liberar espacio local» deja solo lo que se esté usando. Por defecto cuando hay cuenta.
  * Nube con caché de trabajo: ver §11 (sustituye a «solo en la nube»).

2. Estado por archivo en Library y acciones (S4b, M)
- Estado = combinación de `file_location` del registro: «En este equipo», «En la nube», «En los dos», «Subiendo/Bajando», «Solo en la nube (no ocupa)», «Conflicto», «Falta». Se dibuja en la tarjeta y en el panel derecho de Library (icono + texto; lo pinta Library con mis funciones `storage.state(file_ref)` sin Qt).
- «Traer a este equipo» (= ensure_local, en segundo plano con progreso) y «Liberar espacio local» (solo si la nube tiene la MISMA versión verificada por hash; nunca libera originales que solo existen aquí; va a la Papelera, no borrado directo). También en lote sobre una sesión/proyecto, con el tamaño que se libera/baja antes de confirmar.
- Conflicto (cambió aquí y allí): nunca se pisa; se guardan las dos versiones en el registro y Library lo muestra para que se elija.

3. ensure_local en las entradas de los módulos (S4c, M)
- `storage.ensure_local(ruta | file_ref, progress, cancel) -> ruta local`. Si ya está y el hash coincide: inmediato (solo stat; hash solo si cambió tamaño/fecha). Si es un marcador «solo en la nube» de Drive para escritorio/OneDrive (`Entry.cloud_only`): lo hidrata leyéndolo. Si solo está en la cuenta de Drive API: lo baja a la caché o a su ruta de proyecto.
- Puntos de entrada (un gancho en cada uno, dentro de sus archivos y con su sesión dueña): Events al abrir carpeta/sesión (lote: análisis solo necesita las fotos; con sesión «solo en la nube» baja en paralelo con barra y se puede empezar a analizar lo que ya llegó), Studio/Edits al abrir una foto, Graphics/Vector/Flow/Fashion al abrir documento y al colocar un recurso, y Library «Abrir en…»/arrastrar (antes de poner la ruta en el arrastre). Hasta tener los ganchos: `shell_open` (puerta única) llama a ensure_local antes de abrir; con eso cubrimos Library y los saltos entre módulos sin tocar cada módulo.

4. Sesiones de hasta 10.000 fotos (S4d, M) — medidas de S1 (2000 fotos ×200 KB: alta 30 s por el antivirus al abrir archivos; reconocer otra vez 0,9 s; hashear 50 MB 0,27 s)
- Alta en el registro en segundo plano (`SyncManager`, un hilo, por lotes de 500 en una transacción), nunca en el camino del análisis. Primera vez: se hashea mientras se lee para el análisis (una sola lectura del archivo: el analizador ya lo abre) → coste ≈0. Las siguientes: solo stat.
- 10.000 RAW de 25 MB = 250 GB: subida ≈ 5,6 h a 100 Mb/s reales y ≈ 28 h a 20 Mb/s. Por eso en híbrido se sube por prioridades: 1) lo editado/entregado (JPG ≈ 10.000 × 3 MB = 30 GB), 2) el ZIP de originales aprobados, 3) nunca los descartes. Reanudable (subida por trozos de drive.py) y con tope de ancho de banda.
- SQLite: 10.000 archivos × 3 filas ≈ 5 MB; consultas por carpeta con índice. Library ya pide en hilo.

5. Encaje con el flujo nuevo de David (descartes borrados, lo editado en Library, RAW archivados recuperables) (S4e, M; depende de la sesión de Events)
- Tras trabajar la sesión: Events ya tiene `originals_zip` (solo aprobadas, con XMP y `originales.json`), `trash_archived_originals` (a la Papelera solo lo que el ZIP guarda idéntico) y `delete_discards` (opcional, con confirmación). S4 no cambia eso; lo apunta en el registro:
  * el ZIP = un `file_ref` de categoría «archive» con papel `original` y `lock` (nunca se pisa); cada RAW de dentro queda como versión «archivada» de su foto (ubicación `zip:<ref>#<nombre>`), así Library sigue sabiendo de qué RAW sale cada editada aunque el RAW ya no esté suelto.
  * «Recuperar los originales» desde Library = `restore_originals` (ya existe) + `ensure_local` del ZIP si está en la nube.
  * Descartes borrados: el registro marca sus ubicaciones como «borrada» (no se olvidan los ids, para no reaparecer como nuevos) y Library deja de mostrarlos.
- En híbrido/solo nube, el ZIP se sube y, verificado, «Liberar espacio local» puede quitar la copia local. Lo editado (Entrega) queda en local y en la nube según el modo.
- Pendiente de la sesión de Events: el formato final del archivo (ZIP vs. 7z, tamaño de volumen) — lo trato como un archivo más, sirva el que elijan.

6. Proveedores y qué decide David
- Ya: Este equipo, Carpeta sincronizada (Drive escritorio/OneDrive/Dropbox) y Google Drive por API (S3, hecho, permiso guardado con DPAPI).
- DECIDE DAVID:
  (a) D-05 `drive.file`: sin él la app ve todo el Drive (mal para seguridad y para la verificación de Google); con él, solo lo que crea PhootFlow → «subir a una carpeta pegada por enlace» deja de funcionar y hay que crear siempre la carpeta desde la app. Para S4 basta con que PhootFlow cree su propia carpeta «PhootFlow» y trabaje dentro: así S4 funciona igual con drive.file. Recomiendo pasarlo cuando se haga S4.
  (b) D-03 PhootFlow Cloud (Supabase Storage): coste aproximado, de memoria y por confirmar con su tarifa actual: ≈ 0,02 $/GB-mes + salida ≈ 0,09 $/GB, en el plan Pro (≈ 25 $/mes con 100 GB incluidos). 1 sesión de 10.000 fotos con solo JPG = 30 GB ≈ 0,6 $/mes; con RAW archivados 250 GB ≈ 5 $/mes por sesión → hace falta cuota por licencia o que los RAW vayan solo a Drive del usuario. Hasta que lo decidas, solo Drive del usuario (gratis 15 GB, Google One de pago).
  (c) Cuotas: cuánto de PhootFlow Cloud trae cada producto (derechos `storage.*` de D-12, migración nueva del catálogo) y tope de la caché local por defecto (propongo 50 GB o el 10 % del disco libre, lo menor).

7. Orden y tamaños
| Paso | Qué | Tamaño | Depende |
|---|---|---|---|
| S4a | modo por proyecto/sesión en config + `storage.state` + ⚙ Almacenamiento | S | — |
| S4b | SyncManager (subir/bajar en cola, reanudable, prioridades, tope de banda) + CacheManager (tope, último uso) | L | S4a |
| S4c | `ensure_local` + gancho en `shell_open` | M | S4b; `shell_open` es de la sesión de diseño (pido el gancho, 3 líneas) |
| S4d | estado y acciones en Library (iconos, Traer/Liberar, conflicto) | M | S4b + sesión de Library (lo pinta ella con mis funciones) |
| S4e | archivo de originales y descartes en el registro | M | sesión de Events (formato del archivo) |
| S4f | ganchos ensure_local en cada módulo | S c/u | cada sesión dueña |
| — | 10.000 fotos: prueba sintética de alta, estado y caché | S | S4b |
Sin nube real en las pruebas (Drive falso como en S3). Nada se borra: liberar = Papelera y solo con copia verificada.

8. Alcance según la precisión de David
- Solo Google Drive (por su API, `GoogleDriveProvider` de S3) de principio a fin. OneDrive, Dropbox, S3 y PhootFlow Cloud: nada ahora. Todo lo de S4 habla con `StorageProvider` (caps), nunca con Drive: el siguiente conector es solo otro proveedor + su conectar/desconectar.
- La «Carpeta sincronizada» de S2 se queda como está (Events ya la usa), pero no es la nube de Library: Library solo distingue Este equipo y las cuentas conectadas.

9. Panel «Almacenamiento» (motor mío, ventana acordada con la sesión de diseño «Photoflow UI design inspirado en Affinity»)
- Cuentas conectadas: «Conectar Google Drive» (OAuth de drive.py, permiso cifrado con DPAPI), cuenta y espacio libre (`quota`), «Desconectar» (borra el permiso; nunca toca lo subido; avisa de cuántos archivos solo están en Drive).
- Modo por defecto: Solo en este equipo / Híbrido / Solo en la nube (+ cuenta y carpeta de destino, por defecto «PhootFlow/<año>/<proyecto>» dentro de una carpeta que crea la app → vale igual con drive.file).
- Excepciones: lista de proyectos/sesiones con su modo (añadir desde Library o desde aquí, quitar = vuelve al de por defecto). Tope de la caché local.
- Motor sin Qt: `storage.settings` sobre `config.py` (accounts, mode, rules) + `storage.connect.drive_connect/disconnect`. La sesión de diseño pinta el panel con eso.

10. CONTRATO CON LIBRARY (`storage/status.py`, sin Qt; Library lo llama en su hilo, nunca escribe en el registro)
Estados (`STATES`, texto español en `LABELS`, icono a elegir con diseño):
  "local"     Solo en este equipo
  "both"      En este equipo y en Drive (misma versión, por hash)
  "cloud"     Solo en Drive (no ocupa aquí; incluye el marcador de Drive para escritorio)
  "upload"    Pendiente de subir (en cola o subiendo, con %)
  "download"  Pendiente de bajar (en cola o bajando, con %)
  "conflict"  Distinto aquí y en Drive (nunca se pisa; se guardan las dos versiones)
  "missing"   No encontrado en ningún sitio conocido
Funciones:
  status(path=None, file_ref=None) -> FileStatus(state, label, file_ref, local_path, size, cloud: [Place(account, provider, label, remote_path, remote_id, size, synced_at, url)], progress 0..1|None, mode (local/hybrid/cloud y su porqué), actions: {"bring_local"|"free_local"|"upload": None si se puede, o el motivo si no})
  status_many(paths=None, refs=None) -> {clave: FileStatus}   # una consulta; solo stat, sin hashear; objetivo < 50 ms por 1000
  in_state(states, under=None) -> [file_ref]                   # para el filtro de Library (por carpeta/sesión)
  ref_for_path(path) / path_for_ref(ref)                       # Library rellena su columna file_ref con esto
  estimate(action, refs) -> (n, bytes, bloqueados con motivo)  # para el «¿Seguro? Se liberarán 12 GB»
  request(action, refs, account=None) -> job_id                # bring_local / free_local / upload; en cola, en segundo plano
  job(job_id) -> (estado, hecho, total, errores); cancel(job_id)
  changes_since(seq) -> (seq nuevo, [file_ref])                # Library repinta solo lo que cambió (sin señales Qt)
Reglas que garantiza el contrato: «Liberar espacio local» solo con la misma versión verificada en Drive y a la Papelera; nunca sobre un original que solo existe aquí; «Subir a Drive» nunca pisa (Conflict → estado conflict); todo devuelve inmediato y trabaja en cola.
Library pone: la etiqueta/icono en la tarjeta y el panel derecho, el filtro por estado, las tres acciones y su confirmación con `estimate`, y «Abrir en…»/arrastrar llamando antes a `ensure_local` (o deja que lo haga `shell_open`).

11. Modo «Nube con caché de trabajo» (precisión de David: todo en la nube y se baja lo que se trabaja)
Propuesta: es el tercer modo y SUSTITUYE a «solo en la nube» (editar siempre necesita una copia local; esto es ese modo bien hecho). Quedan tres, fáciles de explicar:
  · Solo en este equipo — nada sube.
  · Híbrido — la copia buena está aquí y Drive guarda otra (copia de seguridad y para compartir).
  · Nube con caché de trabajo — la copia buena está en Drive; aquí solo lo que estás usando, que se libera solo.
Valor en config: mode = "local" | "hybrid" | "cloud_cache" (el "cloud_first" de S2 se lee como cloud_cache).

Qué baja al abrir (lo decide un «plan de trabajo» por módulo, `storage.workset`, sin Qt):
  · Events, sesión ya analizada: lo pequeño primero — `.phootflow/analisis.json`, `revision.json`, `ajustes.json`, `exportadas.txt` y las MINIATURAS. Para que haya miniaturas sin bajar RAW, al subir una sesión se sube también `.phootflow/previas/` (miniatura 320 px ≈ 15 KB y vista 1600 px ≈ 250 KB por foto, sacadas del JPEG incrustado o de la entrega). La vista grande de una foto baja al mirarla; el RAW solo cuando hace falta revelar (exportar, Studio, Edits, zoom 100 %).
  · Events, sesión nueva sin analizar: el análisis lee cada RAW → hay que bajarlos todos una vez, en flujo (bajar N por delante, analizar, y la caché suelta los ya analizados si no caben). DEPENDE de Events: si el análisis aceptara el JPEG incrustado como fuente (no lo hace hoy), bastaría con las previas.
  · Studio / Edits: la foto (RAW) al abrirla + su `.json` de ajustes/capas + capas de imagen que use.
  · Graphics / Vector / Flow / Fashion: el documento + los recursos que coloca (se ven en el propio documento).
  · Library: solo metadatos (no baja nada hasta «Abrir», arrastrar o «Traer a este equipo»).
Prebajada en segundo plano: en Events las vistas de las 50 fotos siguientes del orden actual de la rejilla y, al pulsar Exportar, los RAW en flujo (≈ 8 por delante de los hilos de revelado); en Studio las 3 siguientes de la tira; al abrir una sesión en Studio, sus RAW con estrella/aprobadas primero. Con prioridad: lo que pide la pantalla > lo siguiente > lo de fondo, y tope de banda configurable.
Caché: carpeta `%LOCALAPPDATA%\PhootFlow\cache\<cuenta>` (o la que elija el usuario, p. ej. un SSD) con la misma estructura de carpetas que en Drive, así los módulos ven rutas normales. Tamaño máximo configurable (por defecto el menor de 50 GB y el 10 % del disco libre). Se libera solo lo menos usado, NUNCA: lo pendiente de subir, lo abierto ahora, lo de la sesión abierta en las últimas 24 h, ni lo marcado «Mantener en este equipo» (fijar). Liberar = quitar de la caché (no es el original: el original está en Drive, verificado por MD5).
Sin conexión: se sigue trabajando con lo que hay en la caché; lo que se guarda queda «pendiente de subir» y sale solo al volver la red; abrir algo que no está en la caché dice qué falta y su tamaño (no se cuelga). Antes de un viaje: «Mantener en este equipo» sobre una sesión baja todo lo que hace falta. Sin red nunca se libera nada.
Conflictos (nunca se pisa nada): al bajar se apunta la versión de partida (id + md5 + modifiedTime de Drive). Al subir, si en Drive cambió desde entonces: no se sube encima; lo nuestro se sube al lado como «<nombre> (conflicto, <equipo>, <fecha>)», las dos versiones quedan en el registro y Library marca «conflicto» con «Quedarme con esta / con la de Drive / con las dos». Si el archivo local cambió mientras bajaba otra versión: lo local gana y lo de Drive se guarda como versión aparte. Los `.json` de ajustes de Studio/Edits igual (sin mezclar: elige el usuario).
En Library: estado «En Drive (copia de trabajo aquí)» = both + marca «en caché, se libera sola»; «Solo en Drive» = cloud; más la acción «Mantener en este equipo»/«Dejar de mantener» y el tamaño de la caché arriba del filtro. Mismo contrato de §10 con un campo `cached: bool` y `pinned: bool` en FileStatus y la acción "pin"/"unpin".

Cifras, sesión de 10.000 fotos (RAW Sony ≈ 25 MB; previas como arriba):
| Qué | Tamaño | A 100 Mb/s | A 20 Mb/s |
|---|---|---|---|
| Para EMPEZAR a revisar una sesión ya analizada: análisis + revisión (≈ 3–5 KB/foto con vectores de caras) + miniaturas 320 px | ≈ 50 MB + 150 MB = 200 MB | ≈ 16 s | ≈ 80 s |
| Vistas 1600 px de todas (se bajan al mirar o por delante) | ≈ 2,5 GB | ≈ 3,5 min | ≈ 17 min |
| Una foto en Studio/Edits (RAW) | 25 MB | ≈ 2 s | ≈ 10 s |
| Todos los RAW (analizar de cero o exportar todo) | ≈ 250 GB | ≈ 5,6 h | ≈ 28 h |
| Solo los conservados para exportar (típico 30 % → 3.000) | ≈ 75 GB | ≈ 1,7 h | ≈ 8,3 h |
| Entregas JPG (lo que se ve en Library) | ≈ 30 GB | ≈ 40 min | ≈ 3,3 h |
Conclusión: revisar, valorar y elegir una sesión ya analizada empieza en segundos; analizar o exportar desde cero sigue costando lo que pesan los RAW (por eso en el flujo nuevo de David lo normal será: analizar en el equipo con la tarjeta, subir, y luego trabajar con caché). Cifras de previas y análisis por foto: estimadas, las mido en S4 con una sesión sintética de 10.000.
Tamaño: S4g «workset + caché + sin conexión + conflictos» = L, va con S4b (SyncManager/CacheManager) y necesita de Events la subida de `previas/` (o generarla yo al subir, que es lo que propongo: no toca Events).

12. Modo «En este equipo; la nube solo para compartir» (tercera precisión de David) y los cuatro modos
Modos que elige el usuario (por defecto, por proyecto o por sesión):
  1. Solo en este equipo — nada sale.
  2. En este equipo; la nube solo para compartir — trabajo y originales aquí; a Drive solo lo que se comparte.
  3. Híbrido — la copia buena aquí y Drive guarda otra.
  4. Nube con caché de trabajo — la copia buena en Drive, aquí lo que se usa (§11; es el «solo nube» bien hecho).
Valores: "local" | "share" | "hybrid" | "cloud_cache". El 2 es el de por defecto en cuanto se conecta Drive (el 1 sin cuenta).

Cómo funciona el 2 (casi todo existe: flow_share, la subida de Events y mi C1/C2 del documento):
- Compartir = un Share de COLLABORATION (C1, `collab/model.py`): lista EXPLÍCITA de archivos (D-08), propósito revisión / selección / descarga, enlace, caducidad, permisos. Se sube a Drive SOLO lo de la lista y en su versión de entrega (Entrega/Color, B/N, formatos, PDF de Flow…), nunca RAW salvo que el usuario los añada a mano y se le avise.
- Transporte único: `flow_share` pasa a ser el transporte Drive común (C2, D-10); Events deja su subida propia («Editadas» con enlace público sin caducidad, riesgo R1/R2 de la auditoría) y usa el mismo camino. Subida incremental por hash (ya en flow_share): reenviar tras retocar sustituye el contenido en el mismo archivo (mismo enlace y comentarios, `update_content`, ya en S3).
- Revocar: quitar el enlace (`unshare`, ya existe) o mandar a la papelera de Drive lo subido. Caducidad: Drive no deja poner fecha de fin a un enlace «cualquiera con el enlace» (solo a personas concretas), así que la cumple PhootFlow: al arrancar y cada hora revoca lo caducado y avisa; con el PC apagado no caduca hasta que se encienda (se dice en la ventana). Con correos concretos sí usamos la caducidad de Drive.
- Descarga: en revisión y selección se marca «no descargar/copiar/imprimir» de Drive (`copyRequiresWriterPermission`) y se sube una versión reducida con marca de agua (P1, quemada en la copia, D-07); en entrega, la versión final sin marca. Nunca decimos que evite capturas de pantalla.
- Lo que vuelve llega a lo local sin pisar nada: comentarios de Drive (ya los lee flow_share) → anotaciones del Share con el archivo (`file_ref`); selección/aprobación del cliente: con Drive solo hay comentarios, así que se reconoce por comentario («elegida», «me gusta», «✓», «no», texto libre = comentario) con el veredicto que flow_share ya calcula; se aplica al confirmarlo el fotógrafo (nada automático) a `ratings` (campo `client`, que ya existe y leen Studio, el XMP, Flow y Library) y a la revisión de Events (`revision.json`, favorita/elegida del cliente). Una galería web con botón de elegir de verdad necesita PhootFlow Cloud (D-03): DECIDE DAVID, no ahora.
- En Library: estado extra por archivo «Compartido» (con cuántos enlaces, caducidad, comentarios sin leer) sobre el de §10 (FileStatus.shares: [{share_id, purpose, url, expires, unread}]) y las acciones «Compartir…», «Dejar de compartir»; el original sigue «Solo en este equipo».
- Privacidad: compartir pasa por la política de COLLABORATION/PROTECTION (menores, personas identificables, consentimientos de Celebration/Sports): avisa o bloquea antes de subir. Nada se usa para IA.

13. Orden de construcción (Drive único conector; nada de esto hasta que David apruebe)
| Paso | Qué | Tamaño | Valor | Riesgo |
|---|---|---|---|---|
| 1 | Modo 2: C1 (modelo de Share, política) + C2 (flow_share como transporte común, Events por el mismo camino con enlace revocable y caducidad) + P1 (versión reducida con marca de agua) + vuelta de comentarios/elegidas a ratings, revisión y Library | L | el mayor y el más inmediato (David comparte hoy) | bajo: no toca originales, solo sube copias de entrega |
| 2 | Panel «Almacenamiento» (cuentas Drive, modo por defecto y excepciones) + `storage.status` mínimo (estados local/compartido) para Library | M | configurable por el usuario | bajo |
| 3 | Modo 3 híbrido: SyncManager (subir en cola, reanudable, prioridades, tope de banda), estados both/upload/conflict, «Subir a Drive» | L | copia de seguridad en Drive | medio |
| 4 | Modo 4 nube con caché: workset, CacheManager, `ensure_local` en `shell_open`, sin conexión, conflictos, previas al subir, «Traer/Liberar/Mantener» | L | trabajar sin ocupar disco | el más alto (la copia buena sale del equipo) |
| 5 | Archivo de originales y descartes en el registro (con la sesión de Events) y prueba sintética de 10.000 | M | flujo nuevo de David | bajo |
Confirmo tu orden: el modo 2 primero. Las decisiones de David que bloquean: D-05 drive.file (recomiendo pasar en el paso 1, porque todo lo compartido lo crea la app y deja de hacer falta ver todo el Drive; rompe «subir a una carpeta pegada» de Events, que pasa a crearse desde la app), D-03 PhootFlow Cloud (solo para una galería con botón de elegir y para cuotas) y cuotas. Lo visual de cada paso, con la sesión de diseño; lo de Library, con la sesión de Library sobre el contrato §10.

## Copias de seguridad de verdad (D-428, D-429) — plan y estado

Este apartado sirve de memoria de la sesión de almacenamiento: si su contexto se resume, sigue desde aquí. Solo motor,
sin ventana, sobre `storage/` (sin motor paralelo). Un commit por trozo, sin push.

### (a) Lo que hoy se aplica y lo que no (comprobado en el código el 25/12/2026)

- **Híbrido** sube solo dos cosas. Una es la salida de Events al acabar de exportar: `app.py` llama a
  `hooks.after_stage(out)`, que recorre `<sesión>/Editadas` sin las carpetas ocultas ni `Descartadas`. La otra es lo
  exportado con `export_visible.note_exports` → `hooks.after_files`. Nada más llama a la cola.
- **`cloud_cache` hace lo mismo que `hybrid`.** Los dos están en `status.FREE_MODES`. «Liberar espacio» solo se hace
  a mano y ningún código trata los dos modos de forma distinta.
- **`keep_local` se guarda sin que nada lo aplique.** Lo escribe Ajustes (`app_settings.keep_local` /
  `app_settings_ui` «Todo · Lo que uso · Nada») y nada lo lee para decidir.
- **`versions` y `backup` se guardan en `config.FIELDS`/`DEFAULTS` y nadie los lee.** La cola guarda todas las copias
  anteriores en «Versiones anteriores/» sin tope.
- **La cuenta de «Proyectos y documentos» no sube ningún proyecto.** `app_settings.projects_account` pone solo la
  cuenta de la regla global, sin modo. Conectar una cuenta no sube nada, a propósito (`HooksTest.
  test_nothing_without_a_chosen_mode`), y ningún módulo avisa al guardar un proyecto.
- **`Originales.zip` se queda fuera.** Está junto a «Editadas», no dentro, y `after_stage` solo recorre `Editadas`.
  `guess_category` le da la categoría `backups`.
- **Los ajustes por foto de Studio y Edits no salen nunca.** Viven en `<carpeta>/.phootflow/…` y `blocked_reason`
  aparta toda carpeta que empieza por punto (eso protege lo privado: análisis, caras, revisión).

### Diseño, en media página

1. **Proyectos y documentos (trozos b y c).** `hooks.after_save(rutas, módulo, final=False)`, para cuando un módulo
   guarda o cierra un documento suyo. En segundo plano, y nunca falla ni frena:
   - Solo valen las categorías `PROJECT_CATEGORIES`: projects, designs, vectors, documents, presets, resources.
     Nunca un original ni un ZIP de originales: aunque la categoría lo deje pasar, se comprueba aparte.
   - Sube a la cuenta de su regla solo si el usuario la eligió y además eligió un modo híbrido o de caché, o encendió
     `backup` para esa categoría. Con esto, `backup` pasa a hacer algo. Conectar una cuenta sigue sin subir nada.
   - En la nube va a `PhootFlow/<estructura con {project} = el módulo>/<nombre>`, por la misma `_enqueue` y la misma
     cola: nunca pisa, y lo anterior pasa a «Versiones anteriores».
   - Freno: con el archivo ya en cola no se añade, y desde una misma ruta como mucho una subida cada `SAVE_GAP` s
     (600). Lo de en medio se queda como pendiente. Al cerrar (`final=True`) se sube lo último, sin freno; `flush()`
     sube los pendientes antes de salir.
   - Lo que vive en carpetas ocultas (los ajustes por foto de Studio y Edits) va en el trozo c, con una lista
     explícita de qué subcarpeta sale. Nunca caras, análisis ni revisión.
   - Pendiente: el tope `versions` para «Versiones anteriores».
2. **Disco externo.** Hecho en `storage/external.py`, cuenta de proveedor «external».
   - El disco se reconoce por su marca `PhootFlow-copia.json`, aunque cambie de letra.
   - Se copian las carpetas que elige la persona (`folders` de la cuenta) a `<disco>/PhootFlow/<carpeta>/`, por la
     cola de siempre.
   - Cada copia se compara por huella antes de darle su nombre. Nunca se borra ni se pisa nada: lo anterior va a
     «Versiones anteriores» y lo que cambió otro, a un archivo de conflicto al lado.
   - `Watch` mira cada 20 s si se ha enchufado un disco, con `hooks.watch_disks` desde `hooks.start`.
   - CELEBRATION, SPORTS y PORTRAIT no salen a la nube (D-429). Al disco sí: `external.space_sources` los lleva a
     `PhootFlow/Espacios/<espacio>/`, sin nada que esté en una carpeta `caras`. `backup_state.state()["local_only"]`
     dice «Solo en este equipo» y por qué. Lo decide David.
3. **Originales.** Hecho en `storage/originals.py`.
   - Originales = RAW, fotos de partida y `Originales.zip`; `sync.is_original` deja fuera lo de «Editadas».
   - A la nube van apagados de fábrica (`cfg["originals"]["cloud"]`). `Storage.sync_folder` y `hooks.after_files`
     no los suben si no se han encendido. Antes `sync_folder` subía los RAW en modo híbrido; la prueba está cambiada.
   - `estimate` dice cuántos son y cuántos GB, solo con stat.
   - Encendidos, `upload` los lleva a `PhootFlow/Originales/<sesión>/` por la cola.
   - Al disco externo van con sus carpetas (pieza 2).
   - Nunca se mueven ni se tocan.
4. **Estado y recuperar.** Hecho en `storage/backup_state.py`.
   - `state` dice, por cuenta (nube o disco, y si el disco está enchufado), qué está copiado, cuándo, qué falta y qué
     falló. También cuenta lo que quedó en la cola al cerrar: sigue en `cola.db` y `hooks.start` lo retoma.
   - `versions_size` mide «Versiones anteriores»; no borra nada.
   - `restore` trae la copia solo a una carpeta nueva o vacía y compara cada archivo con su huella. Lo que no
     coincide no se queda, y las versiones anteriores solo vienen si se piden.
   - Probado que un diseño de Graphics y un dibujo de Vector recuperados se abren igual.
5. **Conectar Drive** sin subir nada. Pieza 5, pendiente.

Estado: (a) hecho · (b) hecho (`hooks.after_save`, `flush` en `hooks.stop`; `tests/test_storage_backup.py`) · (c)
Graphics, Vector, Fashion y todos los espacios hechos (`ProjectStore.save` y `tattoo/store.save`, cada proyecto con su
carpeta: `base` = `proyectos/`; siempre con el `cfg_dir` del módulo, nunca el de por defecto). Flow no: su sesión está
en IDML. CELEBRATION, SPORTS y PORTRAIT (`hooks.PERSONAL`) no suben: su proyecto guarda datos de otras personas, lo
decide David. Ajustes por foto de Studio y Edits hechos: `sync.SIDECARS` es la lista explícita de lo único de
`.phootflow` que puede salir (`studio/*.json`, `studio/copias`, `studio/instantaneas`, `edits/*.json`, `edits/capas`,
`edits/lienzos`); análisis, caras, `personas.json` y la revisión, nunca. La copia va junto a su sesión, en
`PhootFlow/<sesión>/.phootflow/…`. Sin la carpeta de datos de la ventana (`SE.BACKUP_CFG`/`EE.BACKUP_CFG`, que
pone la vista), no hay copia. Siguen (d) disco externo, originales y (e) estado y recuperación.

Indicaciones de la coordinadora para (c), del 25/12/2026. Se empieza cuando ella avise, después de las 23:30.
- **Orden:** primero Graphics y Vector. Después Flow, Fashion y los espacios. Al final, los ajustes por foto de Studio y
  Edits, con una lista explícita de lo que sale. Nunca `personas.json`, caras ni nada marcado como privado.
- **Interruptor:** al elegir el modo híbrido o el de nube, la copia de proyectos queda encendida, como en la lámina.
  Con solo una cuenta conectada, sigue sin subir nada.
- **`versions`:** no se borra nada solo. Hay que medir lo que ocupa «Versiones anteriores» y dejarlo en el estado
  para la ventana. Limpiar será con una lista que la persona acepta (D-429).
- **`keep_local`:** no se programa. Se quitará de Ajustes cuando se haga la pantalla.
- **Pendientes al cerrar:** lo que se quede sin subir tiene que seguir al abrir y verse en el estado. Hay que
  comprobar que `flush` lo deja en `cola.db` y que `hooks.start` lo retoma.

## D-436: CELEBRATION, SPORTS y PORTRAIT, a la nube (hecho, 25/12/2026)

- Suben como los demás proyectos, con su `privado/` (consentimientos firmados), a `PhootFlow/Privado/<espacio>/`.
- `storage/private.guard` corta `drive.Drive.share_link` y `share_with` antes de llamar a Drive si lo que se comparte
  es esa carpeta, algo de dentro, la carpeta «PhootFlow» que la contiene o la raíz. Las entregas
  (`PhootFlow/Entregas`), «PhootFlow · Compartido», Flow y el paquete de marca van en carpetas propias, así que nunca
  la contienen (`tests/test_storage_private.py`).
- Los datos de caras (`caras/`, `personas.json`, `conocidas.json`) no salen nunca, ni a la nube ni al disco.
  `sync.blocked_reason` lo dice y el estado cuenta cuántos se quedan. Al recuperar, se vuelven a calcular.
- Interruptor en Ajustes › Almacenamiento: «Proyectos con datos de personas», encendido de fábrica
  (`setup.personal_cloud`). El estado dice «Solo en este equipo» únicamente cuando está apagado.

## D-439: un solo sitio para las rutas y la carpeta PhootFlow (hecho, 26/12/2026)

- `storage/home.py` es el único que calcula `%APPDATA%\PhootFlow`. `data()` = lo protegido (licencia, cuenta y
  permisos, caras, colas, catálogos, modelos), `local()` = cachés, `work_dir(cfg_dir, nombre)` = el trabajo.
- Hay 33 archivos que lo calculaban por su cuenta y ahora preguntan a `storage.home`, con el mismo resultado.
  Faltan `champions.py`, `flow_media.py`, `flow_moments.py` y `flow_share.py`: son de otras sesiones. La prueba
  `test_nobody_else_computes_appdata_phootflow` los tiene apuntados como pendientes.
- La carpeta de trabajo de fábrica es `C:\Users\<usuario>\PhootFlow` (`home.default_root`, `setup.default_work_folder`).
- `carpeta.json` (en `cfg_dir`) guarda la carpeta relativa al usuario («~/PhootFlow») y lo que se llevó (`moved`).
  Sin ese archivo, todo sigue donde estaba.
- Llevar el trabajo allí: `storage/home_move.py`.
  - `plan` dice qué se lleva, cuánto ocupa y si cabe. No toca nada.
  - `copy` copia con SHA-256 y nunca pisa. Si se corta, se reanuda.
  - `switch` cambia de carpeta solo si todo llegó igual, y escribe el cartel `.phootflow.json` para D-438.
  - `back` vuelve: lo cambiado allí se trae; si cambió también aquí, se quedan los dos; lo de antes que se sustituye
    va a `.antes_de_volver/`.
  - Nada se borra.
- Por ahora solo se llevan los proyectos, versiones y papelera de los espacios del almacén común
  (`home.WORK`). Graphics, Vector, Flow y Fashion entrarán cuando lean `work_dir`; hasta entonces se quedan en
  `%APPDATA%`, así que no hay nada a medias.
- Sin ventana todavía. No se ha ejecutado sobre los datos de David: las pruebas usan carpetas falsas
  (`tests/test_storage_home.py`).

## D-437: modo Nube de verdad (motor hecho, 26/12/2026)

- **Elegirlo** (Ajustes › Almacenamiento › «En la nube»): antes de cambiar nada, `cloud_mode.estimate` dice qué
  subiría (proyectos, sesiones, entregas), cuántos GB, el sitio libre de la cuenta y el tiempo aproximado. Si no cabe,
  no se enciende.
- **Originales:** aparte, con su propio texto (`ORIGINALS_TEXT`) y los GB que añaden. Solo en este modo y solo si se
  acepta.
- **El espejo** (`storage/mirror.py`): se trabaja con la copia de este equipo y sube en segundo plano
  (`cloud_mode.Loop` cada 10 min, cediendo el paso a Events; arranca con `hooks.start_in_background`). Otro equipo
  con la misma cuenta ve el mismo trabajo y apunta solo las sesiones nuevas en su carpeta de trabajo.
  - Compara lo de aquí, lo de la nube y lo último en que coincidieron (`almacenamiento/espejo.db`).
  - Solo cambió un lado: se copia al otro. Lo de antes se guarda en «Versiones anteriores» en la nube o en
    `almacenamiento/anteriores` aquí.
  - Cambió en los dos: conflicto, se quedan los dos y no se toca hasta elegir.
  - Lo quitado en un lado se aparta en el otro (en la nube, a «Papelera de PhootFlow»). Nunca se borra.
- **Mismo sitio que la copia de seguridad:** los proyectos van donde ya los pone `hooks.after_save`
  (`PhootFlow/<módulo>`, `PhootFlow/Privado/<espacio>`), así que no se suben dos veces. Lo demás va a
  `PhootFlow/Trabajo/<carpeta>`.
- **Qué viaja:** proyectos de todos los módulos y espacios con sus versiones y papelera, recursos colocados, marcas,
  estilos, presets, LUT, pinceles, Academy, perfiles de trabajo, capas guardadas de Edits, `ajustes.json`, el
  historial, el catálogo de LIBRARY, y las sesiones con su `.phootflow`: análisis, revisión, Studio, Edits con capas.
- **Qué no viaja nunca:** caras (el análisis sube sin los vectores, `export_bytes`, y se vuelven a calcular),
  `personas.json`, licencia, cuenta, permisos de la nube, colas, cachés, modelos y «Descartadas».
- **Bases de datos:** nunca se copian abiertas. Sube una copia coherente (copia de seguridad de SQLite, comparada
  por su contenido). La que baja espera al lado como `.desde-la-nube` y sustituye a la de aquí al abrir PhootFlow
  (`mirror.apply_pending` en `app.main`, antes de abrir ninguna).
- **Liberar sitio:** `free_plan` da la lista; solo entra lo que coincide con la nube en ese momento. `free` lo vuelve
  a comprobar, deja una vista si se sabe hacer y lo manda a la Papelera. Un original solo con `allow_originals`
  (modo Nube y su texto aceptado). `bring` lo baja al abrirlo.
- **Lo que falla:** cuenta llena, sin red o permiso retirado → para, lo dice con palabras claras
  (`mirror.MESSAGES`) y no pierde nada; lo hecho vale y lo demás sigue la próxima vez.
- **En el otro equipo:** `cloud_mode.publish_machine` deja en `PhootFlow/Equipos/<equipo>.json` solo nombres de
  fuentes, perfiles de cámara, modelos y las carpetas. `missing` y `missing_text` dicen lo que falta aquí.
- **Rutas absolutas:** `cloud_mode.localize` traduce una ruta escrita en otro equipo (sesión, carpeta de trabajo o
  de datos) a la de este. Dónde se guardan hoy rutas absolutas (lo que tendrá que pasar por `localize` al leer):
  - `flow/biblioteca.json` (`flow_assets`: ruta de cada recurso)
  - el catálogo de LIBRARY y `storage/registry` (rutas de los archivos)
  - `biblioteca/sesiones_events.json`
  - las sesiones enlazadas de los espacios (`workspaces.photo_sessions`: NIGHTLIFE, CELEBRATION, SPORTS, PORTRAIT)
  - la carpeta de fotos de PRODUCT (`folder`)
  - el original de los objetos inteligentes de Edits (`lay["link"]["orig"]`)
  - las capas de Fashion (`orig`)
  - los dibujos de VECTOR enlazados en Graphics (`el["link"]["orig"]`)
  - los diseños de DTF y Tattoo (por `flow_assets`)
  - el `.phootflow` de cada sesión (salida relativa: ya viaja bien)

  Que cada módulo llame a `localize` al leer es el paso siguiente; hoy el espejo lleva los archivos tal cual.

### Resultado de la prueba de cierre (`tests/test_storage_mirror.py`, dos equipos y una nube simulada)

| Caso | Resultado |
|---|---|
| A → B → A en cada área (Graphics, Vector, Flow, Fashion, Tattoo, los 15 almacenes de espacios con versiones, marcas, recetas de DTF, estilos, presets, LUT, pinceles, Academy, perfiles, capas de Edits, ajustes) | ✓ lo creado en A llega igual a B; lo cambiado en B vuelve a A; después, nada que hacer |
| La copia de seguridad al guardar y el espejo usan el mismo sitio | ✓ |
| Interruptor de los espacios con datos de personas apagado | ✓ no viajan |
| Sesión con caras, `personas.json`, «Descartadas» y RAW | ✓ viajan la entrega, la revisión, Studio y el análisis sin caras; lo demás no; el RAW solo si se aceptaron los originales |
| Conflicto (cambiado en los dos) | ✓ se quedan los dos, aquí y en la nube; al elegir «el mío», llega al otro |
| Quitado en un equipo | ✓ en la nube va a «Papelera de PhootFlow» y en el otro equipo a `anteriores`; nada borrado |
| Red cortada a mitad, subiendo y bajando | ✓ para con «Sin conexión», sin `.part` sueltos; al seguir, todo queda igual |
| Cuenta llena / permiso retirado | ✓ para y lo dice; el archivo sigue aquí |
| Base de datos abierta (WAL) | ✓ sube coherente; baja al lado y se cambia al abrir; sin cambios no vuelve a subir |
| Liberar sitio y volver a abrir | ✓ |
| Estimación antes de encender / originales con su texto | ✓ |
| Lo que falta en el otro equipo y traducir rutas | ✓ |

### Llega igual ≠ se abre y funciona (`tests/test_storage_paths.py`)

Que el archivo llegue igual no basta: los documentos guardan rutas absolutas del equipo donde se hicieron. Cada
cargador las traduce **al leer y solo en memoria** (`storage/paths.py`: `find`, `inside`, `fix_doc`; el archivo no
se reescribe). Usa los inventarios de los otros equipos, que el modo Nube guarda en `almacenamiento/equipos.json`
(`cloud_mode.learn`): sus sesiones, sus carpetas de fotos enlazadas, su carpeta de trabajo y la de datos. Si no hay
inventario, traduce la carpeta de otro usuario («C:\Users\<otro>\…» → la tuya). Las carpetas de fotos que enlazan
los proyectos (PRODUCT, sesiones de los espacios, biblioteca de Flow) viajan solas a `PhootFlow/Carpetas/<nombre>`
(`mirror.linked`, `folders`); sus fotos, como las de una sesión, solo si se aceptaron los originales.

Prueba: en el equipo B, con las fotos de A en `E:\…` y en la carpeta de otro usuario, se abre con el cargador real:

| Módulo / espacio | Cargador | Llega igual | Se abre y encuentra las fotos |
|---|---|---|---|
| Events (sesión enlazada) | `photo_sessions.clean` | ✓ | ✓ |
| Edits (capas y objetos inteligentes) | `edits_engine.load`, `edits_smart.state` | ✓ | ✓ |
| Flow (biblioteca y documento) | `flow_assets.Library`, `flow_store.read` | ✓ | ✓ |
| Graphics | `graphics_engine.load` | ✓ | ✓ |
| Vector | `vector_model.load` | ✓ | ✓ |
| Fashion | `fashion_doc.read` | ✓ | ✓ |
| Tattoo (carpeta de otro usuario) | `tattoo.store.read` | ✓ | ✓ |
| PRODUCT (carpeta de fotos) | `product.store.STORE.load` | ✓ | ✓ también de punta a punta: A sincroniza, B baja, aprende las rutas y abre |
| NIGHTLIFE y los demás espacios (`ProjectStore.read`) | `ProjectStore.read` | ✓ | ✓ también de punta a punta |
| Studio y Events (LUT propio, ruta absoluta) | `studio_engine.load` + `luts.load` | ✓ | ✓ (el resto de los ajustes va con la sesión y solo guarda nombres) |
| champions, flow_media, flow_moments, flow_share | (de otras sesiones) | ✓ | sin comprobar: no pasan por estos cargadores |

### Lo que David tiene que probar con su cuenta real

1. Elegir «En la nube» en un PC con Drive conectado. Mirar si los GB y el tiempo que dice se parecen a la realidad.
2. En un segundo PC con la misma cuenta, abrir PhootFlow y esperar unos 10 minutos. Comprobar que aparecen los
   diseños, dibujos, documentos de Flow, proyectos de los espacios y las sesiones, y que se abren.
3. Cambiar algo en cada PC por turnos, y luego lo mismo a la vez en los dos (debe salir un conflicto con las dos
   versiones).
4. Cortar el wifi a mitad de una subida y volver a conectarlo.
5. Con una cuenta casi llena: que lo diga y no pierda nada.
6. Quitar el permiso de PhootFlow en la cuenta de Google: que lo diga.
7. Mirar en Drive que en «PhootFlow/Privado» no hay nada que se pueda compartir, y que en la nube no aparece
   `personas.json` ni ninguna carpeta `caras`.

Conflictos y «Liberar sitio» del modo Nube: las pantallas de siempre de LIBRARY (lámina LibraryNube, D-342), sin
pantallas nuevas. `storage/mirror_status.py` hace que el espejo conteste por el mismo contrato que la cola:
- `storage.status`: en modo Nube, lo de las carpetas del espejo tiene su estado (igual que en la nube, sube en la
  próxima vuelta, liberado, conflicto) con id `mirror:<ruta>`. «Liberar espacio» y «Traer» van al espejo:
  comprueba otra vez que la nube tiene lo mismo, a la Papelera, y nunca un original sin su texto aceptado ni una
  base de datos.
- `storage.conflicts`: `info`, `cloud_copy` (la que bajó al lado) y `resolve`:
  - las dos = sube la de aquí y la de la nube se queda al lado;
  - la de aquí = sube, la de la nube a «Versiones anteriores»;
  - la de la nube = la de aquí a `anteriores`.
  La copia de al lado que ya no hace falta, a la Papelera.
- `library.cloud.active` también cuenta el modo Nube.

Pruebas: `FromLibrary` en `tests/test_storage_mirror.py` y `tests/test_library_cloud_mode.py`, que abre la ventana
real de LIBRARY en los dos equipos.

## D-438 / D-440: otro equipo y la cuenta (hecho, 26/12/2026)

- **El cartel** (`storage/other_pc.py`): `PhootFlow/phootflow.json` en la nube lleva la versión, los equipos que la
  usan (nombre y última vez) y cuántas cosas hay en cada carpeta de arriba. No lleva nombres de archivo. Lo pone al
  día el espejo al acabar bien (`cloud_mode.Loop`).
- **Al conectar una nube** (Ajustes o la entrada, `storage_settings_ui._connect_drive`), `detect` lo busca. Si no
  hay cartel pero «PhootFlow» tiene algo (versiones anteriores, copias de seguridad), también lo reconoce. Si hay
  trabajo, se pregunta:
  - «Seguir con este trabajo» (`join`): modo Nube con esa carpeta. Lo distinto con el mismo nombre se queda dos
    veces, como conflicto.
  - «Empezar aparte» (`apart`): una carpeta propia, «PhootFlow · <equipo>». La carpeta elegida se conserva aunque
    luego se cambie el modo.
  - Sin respuesta no se enciende nada; nunca se mezcla ni se pisa sin preguntar.
- **«Ya uso PhootFlow en otro equipo»** («Buscar mi trabajo…» en «Tus nubes», también en el paso 1 de la entrada):
  conecta la nube, o solo mira si ya estaba conectada, y busca ese trabajo.
- **Cuenta PhootFlow** (apagada sin servidor): `other_pc.hint_from_account` lee de la cuenta qué nube usa la persona
  (proveedor, pista del correo tapada con `mask_email`, carpeta). Nunca tokens ni nombres de archivo.
  - En el servidor haría falta el campo descrito en `other_pc.SERVER_FIELD`: `cloud` en el perfil de /me. No se ha
    tocado el servidor, ni las migraciones, ni Supabase.
- **D-440:** con servidor de cuentas configurado (`entrada.account_on`), la entrada empieza por «Tu cuenta»
  (`cuenta_ui.AccountBox`: entrar o crearla en el navegador, nunca la contraseña aquí). Se puede seguir sin entrar
  y sin red. Sin servidor, el paso no sale y la licencia se pide como hoy.

### La entrada, retocada

- Una sola carpeta de fábrica: `C:\Users\<usuario>\PhootFlow` (D-439).
- «Ya uso PhootFlow en otro equipo» en el paso 1.
- El paso «Tu cuenta» cuando hay servidor.
- Pendiente, si hay sitio (no hecho): logo y nombre del negocio en la entrada, formato de exportación, «¿Qué
  haces?» (oficio) y monitores.

## D-447: lo de cada persona (motor hecho, 26/12/2026; la pantalla espera a la lámina)

**Datos por persona** (`storage/home.py`):
- `data()` da la carpeta de la persona activa: `user_root`, con `usuarios.json` en la del equipo.
  - Con una persona (o ninguna), la de siempre, sin mover nada.
  - La primera cuenta que entra (`user_for`) se queda con esa carpeta.
  - Las demás van en `usuarios/<id>/`, y su carpeta de trabajo de fábrica es «PhootFlow - <nombre>».
- Lo del equipo es de todas (`MACHINE`): modelos, licencia, servidor de la cuenta, perfiles de color y de lente.
- Cuelga de la persona todo lo demás: catálogo de LIBRARY, recientes, atajos, marcas, plantillas, historial,
  personas conocidas, colaboración, nubes y cola de subida.

**Cambiar de persona** (`switch_user`):
- Primero cierra lo abierto (`close`).
- Luego para el espejo, la cola y el historial de la anterior (`stop_running`) y apunta la nueva.
- Lo de la anterior no sube nunca mientras otra está activa (`left`: lo comprueban la cola, el espejo y el modo
  Nube en cada vuelta).
- Hay que volver a abrir PhootFlow.
- `usuarios/` está protegido: el espejo de la primera persona no ve lo de las demás aunque viva dentro.

**Firma en COLLABORATION** (`collab/identity.py`):
- Comentarios, decisiones, aprobaciones, propuestas, hitos y ramas quedan con «account:<id>».
- La bandeja es la de esa persona.
- Lo de antes («Tú») se liga a su dueño preguntando (`needs_claim` → `claim`/`decline`), sin reescribir la actividad.
- Otra persona no decide por otra cuenta ni aprueba en nombre de nadie.
- Sin cuenta, como hoy.

Pruebas: `tests/test_storage_users.py` (dos personas en el mismo equipo: B no ve ni sube nada de A, y al volver A
lo tiene todo) y `tests/test_collab_identity.py`.

De paso: una base de datos dañada ya no para el espejo. Se deja como está, sin subirla ni pisarla (`Result.damaged`).

Falta, con la lámina (la hace dtf): la pantalla para elegir persona y la pregunta de «ligar lo de antes». Además:
- Los recientes de la bienvenida, el modo de entrada y otros ajustes viven en QSettings (registro de Windows,
  uno por usuario de Windows): para separarlos por persona hay que darles una clave por persona.
- Con la cuenta ya no hace falta pedir la licencia por persona.

### D-447: los ajustes de QSettings, de cada persona (26/12/2026)

`user_settings.install()` (en `app.main`, antes de abrir nada) es el único punto. Los módulos siguen escribiendo
`QSettings("PhootFlow", "PhootFlow")` y esto decide a dónde va cada clave:
- Con una persona (o la primera), al registro como siempre.
- Con otra, a su .ini en su carpeta (`usuarios/<id>/ajustes/`): recientes, atajos, bienvenida, modo de la IA,
  última carpeta y todo lo demás.
- Lo del equipo (`user_settings.MACHINE`: ventanas sueltas y pantallas, modo de entrada) va al registro para todas.
- Las tabletas van en `home.machine_dir(cfg)/dibujo`.
- El idioma lo pone Windows.

Pruebas en `tests/test_user_settings.py`.

Salir de la cuenta para la nube en el acto (`storage.people`, D-448): pruebas en `tests/test_storage_people.py`.
