# PhootFlow en directo: cámara conectada, galería del evento e invitados

Decisión de David (22/12/2026, D-210): **todo va dentro de PhootFlow y solo la web de invitados es aparte.** Programado: el
motor del paso 1, sin ventana (§7). Se empieza ya, en paralelo con el cierre de los siete módulos y con el 3D, sin frenarlos (David, 22/12/2026, D-214).

**Es un espacio de trabajo de pago sobre Events** (David, 22/12/2026, D-211), como los demás espacios: se contrata aparte, exige
Events y su derecho propio. Id provisional `live` (`WS-LIVE`, `workspace.live.access`); se vende
**aparte, con Events, y va incluido en COMPLETE** (D-212). Nombre provisional LIVE STUDIO; nombre definitivo y precio, por decidir.
El alta en el catálogo de licencias se hace cuando se programe, con el visto bueno de David. Events sin este espacio sigue igual que hoy. El derecho se comprueba solo en la puerta (`workspaces/gate`); los motores
comunes no se condicionan. Si la contratación acaba, las fotos, la sesión y lo ya publicado no se borran ni se bloquean: se
pueden abrir en Events y retirar. Los invitados nunca pagan ni necesitan licencia.

Los documentos `00`–`14` de `C:\Proyectos\PhootFlow Capture Live\docs` son la visión de partida. Donde choquen con este documento o
con el registro de decisiones, mandan estos.

## 1. Dónde va cada pieza

| En los documentos | Dónde va | Se apoya en |
|---|---|---|
| Capture Desktop | Dentro: el espacio de pago sobre Events | `engine` (análisis, revelado, exportar), `workspaces/photo_sessions` (copiar sin mover ni pisar), `storage/registry` |
| Creator PWA | Dentro; más adelante, una sección en PhootFlow Pro (móvil) | Events, `collab/`, `share_core`, `protection/` |
| Live Wall | Dentro: ventana en otra pantalla | `shell_windows`, `shell_detach` |
| Guest PWA | **Aparte**: web pequeña en `C:\Proyectos\PhootFlow Capture Live` | Permisos y enlaces de COLLABORATION |
| Workflow Engine | No es un sistema nuevo | `session_setup`, `session_presets`, `workspace_context/profiles`, `shell_route` |
| IA | La que ya hay, local | `scene_ai`, `eyes`, `engine.cull` |
| FaceMatch | **Se prepara, apagado** (D-218, §6). No se abre a invitados de verdad sin revisión legal | «Personas» de Events (`people.py`, `engine.face_ids`) |

## 2. Qué no se sigue de los documentos

- **FastAPI, PostgreSQL propio, Redis, MinIO, Next.js, Tauri y Rust.** No existen en el proyecto. Para la nube está decidido
  Supabase (D-42).
- **Guardar las fotos en un servidor nuestro.** Van en el almacenamiento de cada cliente (regla 0; D-63, D-68). Excepción: las copias
  reducidas de la galería de invitados, 30 días (D-350).
- **Studio y Edits como herramientas de Events** (documento 13). Siguen siendo módulos propios.
- **Avisos en tiempo real a los invitados.** Los invitados van sin Realtime (D-58): la web pregunta cada cierto tiempo.

## 3. Orden

1. **Carpeta en directo.** Cada foto que llega a una carpeta entra en la sesión: se espera a que termine de escribirse, se analiza y
   se revela con el estilo elegido. RAW y JPG gemelos son una foto. Sirve para cualquier cámara o programa que deje ahí sus fotos.
   Nunca se mueve ni se borra nada, y al reabrir sigue donde estaba.
2. **Publicar.** Qué sale solo y qué espera el visto bueno, pausar y retirar. Vista reducida, sin ubicación ni otros metadatos, con
   la marca que toque. Pantalla del evento en el segundo monitor.
3. **Web de invitados con QR.** Sin instalar nada y sin cuenta para mirar. Antes hay que medir si el almacenamiento del cliente
   (Drive el primero) aguanta a muchos invitados a la vez; si no, buscar otra vía sin alojar nosotros las fotos.
4. **Control de la cámara.** Proveedores por marca, Sony el primero, en un **proceso aparte**: un fallo de la cámara o de su
   biblioteca no cierra PhootFlow ni pierde fotos.

Sin Internet, los pasos 1 y 4 y la pantalla del evento funcionan igual; lo pendiente de publicar espera en cola y se dice.

## 4. Sony: leído el 22/12/2026

[Camera Remote SDK](https://support.d-imaging.sony.co.jp/app/sdk/en/index.html) 2.02.00. **Leído:** la ILCE-6700 está en la lista de
cámaras admitidas; Windows 11 con Intel o AMD; disparo, ajustes, vista en directo y pasar las fotos al PC; es gratuito y su
[licencia](https://support.d-imaging.sony.co.jp/app/sdk/licenseagreement/en.html) permite vender aplicaciones que lo incluyan.
**Condiciones:** solo para controlar cámaras y accesorios Sony, avisar al usuario de que la garantía de fábrica deja de aplicarse al
controlar la cámara desde la aplicación, dar nosotros el soporte y no dar a entender que Sony nos respalda.

**Sin comprobar:** si la 6700 va por USB, por Wi-Fi o por las dos (lo dice la guía de la API), nada con la cámara de verdad y qué
otros programas de Sony pueden dejar las fotos en una carpeta. La licencia entra en la revisión legal antes de distribuir. Bajar el
SDK y aceptar su licencia lo hace David.

## 5. Decisiones que faltan

Se preguntan al empezar cada paso, no antes: qué se publica solo, descargas de los invitados, cuánto dura la galería, subida de fotos
de los invitados (siempre con moderación), y qué hacer con menores e imágenes de asistentes (revisión legal).

## 6. Caras: agrupar y «Encuentra tus fotos» (D-218)

Pedido por David el 22/12/2026. Programado el motor de la primera (§7), sin ventana; del selfie, nada. Son dos funciones con interruptores separados:

1. **Agrupar caras, para el fotógrafo.** Ya existe en Events («Personas», modelo local, apagado por defecto). En directo se añade
   ir sumando cada foto nueva a sus grupos sin rehacerlos enteros ni perder lo corregido a mano. Las caras se calculan detrás del
   revelado y nunca frenan la entrada de fotos.
2. **Selfie, para el invitado.** Desde la web, sin cuenta: se hace un selfie y ve las fotos en las que podría salir.

**Reglas de las dos:**
- Apagado por defecto, por evento, y nunca se enciende solo. Al apagarlo o cerrar el evento se borran los datos de caras,
  salvo que el fotógrafo elija mantener la búsqueda hasta cerrar la galería (D-220). El borrado incluye la copia de su nube.
- Son datos biométricos. No se guardan en nuestros servidores, ni en los registros, ni sirven para entrenar, ni se comparan entre
  eventos.
- El selfie no se guarda: se usa para esa búsqueda y se borra. El invitado puede salir y borrar lo suyo.
- El resultado es una propuesta («Podrías salir en estas 12 fotos»), nunca una identidad ni un nombre. Solo enseña fotos que ese
  invitado ya podía ver en la galería.
- Siempre hay otra forma de encontrarlas sin dar la cara: por hora, por momento y favoritas.
- Límite de intentos, y una sola cara por selfie: que no sirva para buscar a otra persona a partir de una foto suya en la medida de
  lo posible. Un selfie no demuestra quién lo envía.

**Para la revisión legal** (sin respuesta aquí; no se inventa): base legal y texto del consentimiento; que buscar a una persona obliga
a calcular las caras de **todas** las que salen, también de quien no ha dicho que sí; menores; quién es responsable, el fotógrafo o
nosotros; plazos de borrado y registro.

**Sin medir:** aciertos y errores con caras reales de una fiesta (poca luz, perfil, maquillaje), diferencias entre personas y tiempo de
respuesta. Los umbrales de «Personas» son para agrupar, no para un selfie: se ajustan aparte.

**Dónde se compara: en el PC del fotógrafo** (D-219). El selfie llega cifrado a ese PC, se compara en memoria, se borra y vuelve solo la
lista de fotos. Nuestro servidor, si hace falta de intermediario, no puede abrirlo ni lo guarda. Consecuencias: funciona con el PC
encendido y con Internet; si no, la web lo dice y ofrece la hora, el momento y las favoritas. Cómo se comunican la web y el PC sin
abrir puertos en la red del local está por estudiar.

**La nube del fotógrafo, como opción** (D-220). Las fotos de la galería van en su almacenamiento, como todo. Los datos de caras se quedan
en el PC; si el fotógrafo lo activa, también una copia en su nube, cifrada antes de subir y con la clave solo en sus equipos, hasta
que se cierre la galería. Sirve para seguir en otro PC suyo y para buscar los días siguientes. El selfie no se guarda en ningún caso.
- Drive, OneDrive o Dropbox **guardan, pero no comparan**: hace falta un equipo encendido que abra los datos y busque.
- Pasar los datos al móvil del invitado para comparar allí queda descartado: le daríamos las caras de todos.
- Buscar con el PC apagado pide un **servidor propio del fotógrafo o de su empresa**. Queda para cuando exista ese servidor (D-45).

## 7. Paso 1, carpeta en directo: motor hecho, sin ventana (22/12/2026)

Paquete `live/` (sin Qt). No está registrado como espacio ni en licencias.

**Qué se decide y cuándo**

| Cuándo | Qué |
|---|---|
| Al llegar cada foto | Exposición, giro, recorte con el tipo de sesión, brillo igualado con las 15 anteriores |
| Al llegar, se aparta con su motivo | Solo las quemadas, las negras sin arreglo y las que no se pueden leer |
| Al llegar, solo se propone | Movidas, ojos cerrados y repetidas, comparando con las vecinas |
| Con las 12 primeras | La curva y el color de la sesión. Esas 12 se rehacen una vez; luego no cambia hasta el cierre |
| Al cerrar | La sesión entera por Events. Primero un resumen de lo que cambiaría; se aplica al aceptarlo |

- El JPG del directo va a `<salida>/Directo/` a 3000 px. No es la entrega: no entra en el ZIP, ni en Drive, ni como entrega en
  LIBRARY. La entrega a tamaño completo la hace la exportación de siempre. «Mejorar con IA» espera a ella.
- Hay que elegir estilo. En «Automático» se revela con el básico y se dice qué tipo de evento parece.
- Si el JPG llega antes que su RAW, sale con el JPG y se rehace con el RAW, conservando lo decidido.
- Lo decidido a mano se guarda al momento en el `revision.json` de Events y se puede deshacer (`undo`), sin pisar lo que se haya
  decidido después en Events.

**Cerrar (D-221, `live/closing.py`)**

- **Descartes:** se quedan como propuestas y esas fotos **se entregan** salvo que el fotógrafo las descarte. Queda escrito, así que
  al abrir la carpeta en Events tampoco las quita. No se entregan las quemadas y negras ya apartadas, las ilegibles ni las dañadas.
- **Aspecto:** las que cambiarían se entregan «igualadas con toda la sesión» o «como se vieron en directo» (mismo brillo, curva,
  color y recorte), todas o foto a foto. Se puede cambiar de idea en otro cierre.
- **Candado:** las que alguien ha ajustado a mano (luz, color o recorte) o retocado en Studio o Edits salen siempre como se vieron.
  Aceptar una foto es una decisión, no un ajuste: se entrega y se puede igualar con las demás.
- **Una foto «como se vio en directo» lleva su propio color:** si después se cambia el estilo o el LUT de la sesión en Events, esa
  foto no cambia.
- **Tamaño:** todo se revela otra vez a tamaño completo, también lo de Studio. El JPG rápido nunca se entrega.
- **Resumen** (`Plan.counts()`): se entregan, sin mirar, propuestas, descartadas, apartadas, ilegibles, dañadas, tardías, aún
  llegando y ya exportadas que hay que repetir.
- **Fotos tardías:** la carpeta se mira 30 minutos más. Lo que llegue se apunta y se avisa: ni se analiza, ni se revela, ni lo entrega
  Events, hasta «añadirla al evento» (entra en el siguiente cierre) o «dejarla fuera». También se puede elegir añadirlas solas o
  dejar de mirar al cerrar. El RAW de una foto que ya estaba no cuenta como tardía.
- Se puede cerrar varias veces: solo cuenta lo que cambia desde el cierre anterior.

**Agrupar caras, solo para el fotógrafo (D-218, `live/faces.py`)**

- Dos interruptores: «Reconocer caras» del equipo (encendido de fábrica, D-348) y el **de este evento**, apagado. Con el del evento apagado no se calcula
  ninguna, aunque «Personas» esté encendida en Events.
- Va lo último: solo cuando no queda nada por revelar, y desde la vista previa, sin volver a abrir el RAW.
- Cada foto suma sus caras a los grupos sin rehacerlos; se conserva lo corregido a mano, también si el RAW llega después del JPG.
- Va aparte de «Personas»: sus datos están en `.phootflow/caras_directo/`. No usa ni aprende nombres de otras sesiones.
- Al apagarlo o al cerrar se borra esa carpeta y nada más: lo que «Personas» ya tuviera (vectores, grupos y nombres) no cambia. Si se va la luz a medias, el borrado se termina al
  volver a abrir. Con «mantener» (`keep_faces`), al cerrar se agrupa todo de nuevo y no se borra; borrarlas al cerrar la galería
  está por hacer, con la galería.
- Del selfie no hay nada programado.

**Más detalles**

- Si el archivo pasa a ser otra foto con el mismo nombre, lo decidido de la anterior no se le aplica, y se dice.

**Comprobado con fotos sintéticas:** cortes en cada escritura del trabajo, archivos a ceros tras un apagón, a medias y rotos, ráfagas,
disco lleno, carpeta que desaparece y vuelve, dos cámaras con los mismos nombres, tarjeta que vuelve a empezar la numeración, y que el
cierre da lo mismo que abrir la carpeta entera con «Analizar» de Events, salvo los descartes, que solo se proponen.

**Medido** (`python tools/medir_directo.py`, PC de David con otros programas trabajando, procesador al 70 % aprox.):

- Revelar fotos sintéticas de 26 MP (RAW + JPG, 52 MB) con los modelos de IA locales: **5,1 s por foto** con 2 a la vez (pico de
  1,7 GB de memoria) y 7,5 s con 1 (1,5 GB). La primera aparece a los 8–11 s. Son lotes de 5 fotos. A ese ritmo salen unas 700 por
  hora (cálculo, no medida): en una ráfaga larga se forma cola, y por eso lo recién llegado va delante.
- Llevar la sesión, con el análisis y el revelado simulados para medir solo lo demás:

| Fotos | Llevar cada una, al principio → al final | Mirar la carpeta | Reabrir | Memoria |
|---|---|---|---|---|
| 500 | 26 → 29 ms | 58 ms | 0,5 s | 438 → 452 MB |
| 2000 | 24 → 33 ms | 191 ms | 2,2 s | 439 → 482 MB |

Preparar el resumen del cierre: 4 s con 500 y 16 s con 2000 (mientras tanto el directo espera); aceptarlo, 0,1 y 0,3 s.

- Caras, con vectores al azar (5 por foto, 40 personas): sumar una foto a los grupos, 0,6 ms al empezar y 4,4 ms con 2000 fotos
  (10 000 caras); el agrupado completo, 0,3 s. El modelo, 15 ms por cara; no incluye buscar las caras en la vista previa. No dice nada
  de aciertos: no se ha probado con caras reales.

Al reabrir no se repite ninguna. No se ha hecho una sesión entera de 500 o 2000 fotos de tamaño real.

**Sin comprobar:** ARW y NEF de verdad de sus cámaras, carpetas de red o sincronizadas, una tarjeta real y una sesión larga de verdad.

**Para la ventana:** `status()` da las cifras; `alert()`, el único aviso que toca, con `kind` y `data` (sin frases); `listing()`, las
fotos con lo que se propone (`proposal_code`); `wall()`, las de la pantalla del evento; `decide()`/`undo()`; `late()`, `add_late()`,
`leave_out()` y `reopen()`; `faces.*`; `closing.plan()`/`accept()`; y `on_change` avisa como mucho cuatro veces por segundo. El aviso «sin
Internet» llegará con el paso de publicar.

**La ventana** (`live/view.py`, láminas D-217 y D-221; aún **sin dar de alta** como espacio ni en licencias). Hechas: Panel, «Evento»
(carpeta, estilo y qué pasa con cada foto), «En directo» (`live/now_view.py`), «Revisar», «Cerrar» y «Pantalla del evento». Lo que conviene saber:
- La foto grande sigue a la última **en llegar**, no a la última por hora: dos cámaras pueden no ir a la misma hora. Si miras otra, no
  te mueve; «Ir a la última» vuelve.
- Si acaba de entrar otra foto (0,6 s), P, X, F y R no hacen nada y se dice: ese toque iba para la anterior.
- «¿Cómo editar esta sesión?» es el panel de Events con los valores del evento: no toca lo que haya abierto en Events. Borrar o mover
  originales nunca viene de un perfil.
- «Revisar» (`live/review_view.py`): decidir pasa a la siguiente por revisar y deja «Deshacer» a mano; lo que llega nunca mueve la foto
  que miras. Con el dedo, a la derecha conserva y a la izquierda descarta (el ratón no desliza).
- «Cerrar» (`live/close_view.py`): `closing.plan` en un hilo con Cancelar; resumen, foto a foto con los dos aspectos revelados y qué
  hacer con lo que llegue después. Nada cambia hasta aceptar; si entra otra foto, lo dice y se puede volver a calcular.
- La entrega (`live/deliver.py`, sin Qt) revela a tamaño completo con la exportación de Events. Se para y se sigue otro día. El ZIP de
  originales, la nube y apartar descartadas siguen solo en Events; un JPG ya entregado de una foto que luego descartas se queda.
- Mientras recibe o revela, el PC no se duerme (`session.keep_awake`).
- `edits_engine` se carga al importar `live/deliver.py`, en el hilo principal: cargado por primera vez en el hilo de la entrega, el
  proceso se cerraba solo a veces (4 de 45). Se evita así; la causa última, dentro de Python o PySide, no se ha encontrado.
- «Pantalla del evento» (`live/wall_view.py`; el orden, en `live/wall.py`, sin Qt): qué puede salir lo decide `session.wall()`. De
  fábrica, solo conservadas y favoritas; con «Todas al llegar», también las no miradas, nunca las propuestas, apartadas ni descartadas.
  Esa elección es de cada evento y no pasa al siguiente. Quitar una (Q en «En directo») no la descarta y desaparece sin fundido.
- La ventana de la sala es propia, no `shell_detach.FloatWindow`: aquella lleva barra, asa y atajos. Va por encima en su pantalla, no
  toma el foco y no cuenta para cerrar PhootFlow. Si se desconecta, se esconde antes de que Qt la lleve a la principal y vuelve sola
  con el mismo monitor, aunque cambie su resolución. Nunca se ofrece la pantalla en la que está PhootFlow. El QR espera a la galería.
- Con 2000 fotos, ponerla al día cuesta unos 4 ms.
- Las pruebas usan un `QEventLoop`: `QTest.qWait` no deja trabajar a los hilos del motor.

## 8. Invitados y app de la cámara (D-346, 24/12/2026)

Hecho y probado en local; **nada desplegado**. La web, el servidor simulado y la app están en `C:\Proyectos\PhootFlow Capture Live`
(`LEEME.md`, `docs/CONTRATO.md`, `docs/CAMARAS.md`). Aquí, tres motores sin Qt; **aún sin ventana** (faltan láminas):

- `live/guests.py` (`Guests`): publica solo copias reducidas de lo que elige el fotógrafo, respeta todo «no» y a los menores sin firma
  antes y después de subir, trae las peticiones de retirada y las fotos de los invitados. Apagado sin `invitados.json`. `answer`, `look` y
  `accept` usan la red: desde un hilo.
- `live/ftp.py` (`Receiver`): la cámara manda por FTP a este PC. Solo recibe, solo en red privada, con contraseña y tope de intentos.
  Sin FTPS: no va cifrado, y hay que decirlo.
- `live/phone.py` (`Receiver`): el móvil manda por la red del local. La app cifra con la clave del QR; la página
  `assets/live/recibir.html` vale para cualquier móvil, iPhone incluido, sin cifrar y diciéndolo.

Los dos últimos dejan las fotos en `session.inbox()` (`.phootflow/entrada`), y de ahí pasan a la carpeta del evento con la copia
comprobada de las tarjetas (`ingest.Source(own=True)`): nunca pisa, y la bandeja se vacía solo de lo que ya está entero en la sesión.

**La Sony α6700 no tiene FTP** (guía de Sony, 24/12/2026): con ella, hoy, la tarjeta por cable. Foto a foto, el SDK de Sony (§4).
