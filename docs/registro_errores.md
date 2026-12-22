# PHOOTFLOW · Registro de errores con envío a la nube y backoffice

**Estado:** diseño **aprobado por David el 17/12/2026** (ER-01…ER-11, §11). Fase 2 (capturador local) en curso.
**Pedido por David (17/12/2026):** «tener un registro de los errores que surgen en la plataforma con los usuarios …
que automáticamente nos enviara a la nube, a nuestro backoffice, los errores que tienen los usuarios para poderlos
corregir en código en nuevas versiones».
**Ya aprobado (coordinador → David):** propio sobre Supabase (no Sentry); capturador en el programa con
`sys.excepthook`, `threading.excepthook`, `qInstallMessageHandler` y `faulthandler`; cola local con reintentos; Edge
Function de ingesta que agrupa por huella y limita por equipo; backoffice con versiones, equipos afectados, primera y
última vez, estado y aviso de regresión; nunca archivos, rutas limpias, sin variables locales; interruptor en
⚙ › Privacidad y «Enviar informe» con comentario.

Tiene en cuenta `docs/PHOOTFLOW_ESCALA.md` (siete reglas, ES-xx), `docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`
(D-03, D-42, D-44), `license.py` y `servidor_licencias/`.

---

## 0. Resumen para David

- **Qué hace.** Cuando algo falla en PhootFlow (una excepción que nadie controla, un error en un hilo, un fallo fatal
  de Qt o un cierre en seco por *access violation*), el programa lo **apunta en el equipo**, ya limpio, y —si el
  usuario lo permite— lo **envía** a una función de Supabase. En el backoffice ves cada error **una vez** (agrupado),
  en qué versiones sale, cuántos equipos lo tienen, cuándo empezó y cuándo se vio por última vez, y lo marcas
  «en curso» o «corregido en 0.13.0». Si un corregido vuelve a salir en una versión igual o posterior, se marca
  **regresión** y te avisa.
- **Qué nunca sale del equipo.** Fotos, diseños, archivos, nombres de archivo, rutas completas, nombres de clientes,
  correos, textos que escribe el usuario (salvo su comentario, si lo escribe) y variables del programa. Ni la clave
  de licencia ni la huella del equipo: el informe lleva un **id aleatorio de informes** que no se puede cruzar con
  las licencias (§6.1).
- **Consentimiento (recomendación, §7).** Se **apunta siempre en local** (no sale nada). El **envío automático
  empieza apagado**; la primera vez que algo falla, PhootFlow pregunta «¿Enviar este informe?» con la casilla
  «Enviar los próximos automáticamente». Motivo: es lo seguro con la LSSI/ePrivacy y el RGPD (privacidad por
  defecto), es lo mismo que ya hicimos con las caras, y preguntando en el momento del fallo la mayoría acepta.
- **Bonus.** La función contesta qué errores **ya están corregidos**: el programa puede decir «Esto está arreglado
  en la 0.13.0, actualiza» y enlazar con el actualizador.
- **Sin servidor y gratis (condición de David, 17/12/2026: «de momento vamos sin servidor … pero hay que prever
  escalarlo»).** Todo cabe en el **proyecto de Supabase actual (el de licencias) en el plan gratuito**: una Edge
  Function y unas tablas pequeñas. No se guardan pilas repetidas: de cada error se guarda **una muestra por versión
  principal** (como mucho 3) y del resto **solo contadores**; el programa ni siquiera vuelve a enviar la pila de un
  error que ya mandó. Presupuesto: **< 50 MB** de los 500 MB de base de datos y **< 5 %** de las invocaciones del
  plan gratuito con 200 equipos (§8.5). Hay que pasar a Pro (**25 $/mes**) hacia los **3.000–5.000 equipos
  activos**, y por los errores será lo último: antes lo pedirán copias de seguridad, la pausa por inactividad o Cloud.
- **Backoffice (§9).** Uno solo para todo PhootFlow, **acordado con la sesión «Licencias en la web»**: web estática
  `PhootFlow-Mobile/apps/admin` (sin servidor propio), login de Supabase Auth con TOTP obligatorio y todo por una
  Edge Function `admin` que comprueba rol y deja auditoría. Errores es una sección suya. Las consultas viven en
  funciones SQL `errores.admin_*`, así que una pestaña provisional en `admin_licencias_gui.py` (si se quiere antes
  de la web) usaría lo mismo.
- **Decisiones que te tocan:** ER-01…ER-11 en §11.

---

## 1. Piezas

```
 PhootFlow (escritorio)                         Supabase (proyecto central, el de licencias)
 ┌──────────────────────────────────┐           ┌──────────────────────────────────────────┐
 │ errores/captura.py   (sin Qt)    │           │ Edge Function «errores» (TS/Deno, D-44)  │
 │   excepthook, threading, nativo  │  HTTPS    │   valida, limita, llama a                │
 │ errores/limpiar.py   (sin Qt)    │ ────────▶ │ errores.ingerir(jsonb)  (SQL, 1 trans.)  │
 │ errores/huella.py    (sin Qt)    │  lotes    │ esquema «errores»: grupos, muestras,     │
 │ errores/cola.py      (sin Qt)    │ ◀──────── │   versiones, equipos, límites, historial │
 │ errores/envio.py     (sin Qt)    │  estados  └──────────────────────────────────────────┘
 │ errores_ui.py  (Qt: aviso,       │                          ▲  errores.admin_*  (SQL)
 │   «Enviar informe», ⚙ Privacidad,│                          │
 │   qInstallMessageHandler)        │           Backoffice: pestaña en admin_licencias_gui
 │ %APPDATA%\PhootFlow\errores\     │           (ahora) → web de backoffice (después)
 └──────────────────────────────────┘
```

- **Sin estado en la función** (regla 3): todo lo que decide (límites, agrupar, regresión) está en una función SQL
  que corre en una transacción. La Edge Function solo comprueba forma y tamaño y la llama.
- **Idempotente** (regla 4): cada informe lleva un `id` UUID que pone el cliente; reenviar no duplica.
- **Proyecto central** (R-25 de ESCALA): el registro de errores es dato **de PhootFlow como fabricante**, no de una
  organización cliente; vive junto a LICENSING en el proyecto central y nunca se reparte en celdas. Por eso no
  lleva `organizacion_id` (además, ponerlo identificaría al cliente; ver ER-05).

---

## 2. Captura en el programa (fase 2)

### 2.1 Qué se engancha

| Origen | Cómo | Nivel | Qué hace el usuario |
|---|---|---|---|
| Excepción sin controlar en el hilo principal (también las de *slots* de Qt: PySide6 las pasa por `sys.excepthook`) | `sys.excepthook` | `error` | Aviso no modal: «Algo ha fallado en Studio. [Enviar informe] [Detalles] [Cerrar]». El programa sigue (como hoy, que solo se imprime) |
| Excepción sin controlar en un `threading.Thread` | `threading.excepthook` | `error` | Igual; el aviso se muestra en el hilo principal (señal Qt o `QTimer.singleShot`) |
| `QThread` con excepción en `run()` | PySide6 también la pasa por `sys.excepthook` | `error` | Igual |
| Mensaje **fatal** de Qt (`qFatal`, p. ej. OpenGL o plugin de plataforma) | `qInstallMessageHandler` → `QtFatalMsg` | `fatal` | Se guarda en disco **antes** de que Qt aborte; el aviso sale en el siguiente arranque |
| Mensajes `QtCriticalMsg` | Mismo manejador | — | **No** generan informe: van al **rastro** (§2.4) del siguiente informe. `QtWarningMsg`/`Debug`: se ignoran |
| Cierre nativo (*access violation*, segfault, abort de C) | `faulthandler.enable(archivo, all_threads=True)` sobre `errores/nativo.log`, abierto todo el proceso | `nativo` | Al arrancar de nuevo, si la sesión anterior **no se cerró bien** (§2.3) y `nativo.log` tiene contenido: «PhootFlow se cerró inesperadamente la última vez. [Enviar informe] [Ahora no]» |
| Error controlado que interesa (p. ej. el `except Exception` del `Worker` al exportar) | `errores.report(exc, nivel="aviso", accion=…)` | `aviso` | Nada nuevo en pantalla: ya hay un mensaje propio. Se apunta y entra en el envío automático si está permitido |
| Botón «Informar de un problema» (Ayuda) | `errores.manual(comentario)` | `manual` | Solo contexto + rastro + comentario, sin pila |

Reglas del capturador:

- **Nunca lanza.** Todo el capturador va en `try/except BaseException` y, si falla, escribe una línea en
  `errores/capturador.log` y llama al gancho anterior (`sys.__excepthook__`).
- **Encadena** con el gancho previo (no rompe el selftest ni lo que ya imprime en consola).
- **No usa `os._exit`** ni cierra nada (regla de CLAUDE.md): solo apunta. Los fatales de Qt los cierra Qt.
- **Frena repeticiones:** la misma huella en la misma sesión se apunta una vez y suma `veces`; como mucho un aviso en
  pantalla por huella y sesión, y como mucho 3 avisos por minuto (un error dentro de `paintEvent` no puede inundar).
- **Barato:** limpiar y calcular la huella cuesta < 5 ms; escribir en disco, en el mismo hilo (es un fallo: la
  latencia no importa, la seguridad de escribirlo sí).
- `faulthandler` en Windows registra también excepciones nativas que alguien controla después (p. ej. C++ dentro
  de Qt o de un controlador). Por eso un `nativo.log` **solo cuenta** si además la sesión anterior no se cerró bien.

### 2.2 Dónde se guarda (`%APPDATA%\PhootFlow\errores\`)

```
errores\
  id                    id aleatorio de informes (§6.1), 128 bits en hex; se crea la primera vez
  ajustes.json          {"enviar": "preguntar"|"siempre"|"nunca", "preguntado": fecha}
  pendientes\<id>.json  un informe ya limpio (lo mismo que se enviaría), escritura atómica (.tmp + os.replace)
  enviados.jsonl        últimos 500: id, huella, fecha, respuesta (aceptado/duplicado/rechazado)
  sesion.<pid>.json     {"pid", "inicio", "version", "log"}: se borra al cerrar bien
  nativo.<pid>.log      salida de faulthandler de esta ejecución (uno por ventana: dos PhootFlow abiertos
                        no se pisan; hecho así en la fase 2 en lugar de rotar un único nativo.log)
  capturador.log        fallos del propio capturador (≤ 64 KB, rotado)
```

- Lo que hay en `pendientes\` **ya está limpio**: el usuario puede abrirlo («Ver lo que se enviaría») y es
  exactamente lo que sale. Nunca hay en disco una versión sin limpiar.
- **Topes:** 100 pendientes, 5 MB en total, 30 días. Al pasar, se borran los más antiguos. La misma huella pendiente
  **no crea otro archivo**: suma `veces` y actualiza `ultima` (y guarda como mucho 3 pilas distintas por si
  cambia una línea).
- `PHOOTFLOW_ERRORES_DIR` cambia la carpeta (pruebas y selftest) y `PHOOTFLOW_ERRORES=off` lo apaga todo.

### 2.3 Cierre bien / cierre en seco

- Al arrancar: cada `sesion.<pid>.json` de un `pid` que ya no vive → esa ejecución **no se cerró bien**.
  Si su `nativo.<pid>.log` tiene un volcado, informe `nativo`; si no lo tiene (corte de luz, matar el proceso desde el
  Administrador de tareas), **no** se informa: no hay nada que corregir.
- Después se borran los dos y se escriben `sesion.<pid>.json` y `nativo.<pid>.log` de esta ejecución.
- Al salir por `main()` (después de `app.exec()`) y por `atexit`, se borran los de esta ejecución
  (`errores.closed_well`).
- El volcado de `faulthandler` («Windows fatal exception: access violation» + `File "…", line N in f` por hilo) se
  pasa por el mismo limpiador y la misma huella que las excepciones: tipo `NativeCrash:<código>`, pila = la del hilo
  que falló (la primera del volcado) y el resto de hilos como `hilos` (solo funciones y módulos, sin rutas).

### 2.4 Contexto y rastro (sin datos personales)

| Campo | Ejemplo | De dónde |
|---|---|---|
| `version`, `version_principal`, `canal` | `0.12.2`, `0.12`, `exe`/`source`/`dev` | `version.__version__`, modo de `updater` |
| `so` | `Windows 11 26300 x64` | `platform` (sin nombre del equipo) |
| `python`, `qt`, `libs` | `3.12.7`, `6.8.1`, `{"numpy": "2.1", "opencv": "4.10", "rawpy": "0.27.0", "onnxruntime": "1.19"}` | versiones instaladas de una lista fija |
| `idioma` | `es` | solo el idioma, no la región |
| `memoria` | `{"ram_gb": 32, "proceso_mb": 4120}` | redondeado |
| `entorno`, `workspace` | `studio`, `ws:portrait` | `Shell.current_env` |
| `accion` | `studio.export` | id del registro de acciones (`actions/`), si la hay en curso |
| `sesion_fotos` | `500-2000` | tramo, nunca el número exacto ni el nombre |
| `uptime_s` | `5230` | desde el arranque |
| `rastro` | últimos 20: `[{"t": -42.1, "k": "entorno", "v": "studio"}, {"t": -3.0, "k": "accion", "v": "studio.crop.apply"}, {"t": -0.2, "k": "qt", "v": "QPainter::begin: Paint device returned engine == 0"}]` | cambios de entorno, acciones del registro y mensajes `QtCritical` (limpios) |

El rastro solo admite ids de la lista del registro de acciones y de los entornos (y mensajes de Qt ya limpios).
Nunca textos de la interfaz que haya escrito el usuario.

---

## 3. Limpieza (fase 2, `errores/limpiar.py`)

Se aplica a **todo** texto que entra en un informe: mensaje de la excepción, pilas, volcado nativo, rastro de Qt y
comentario del usuario (en el comentario solo rutas, correos y números largos, §7.3).

### 3.1 Rutas

Se reconocen rutas de Windows (`X:\…`, `\\servidor\…`, también con `/`), `file://` y rutas POSIX. Por orden:

| Lo que es | Queda | Ejemplo |
|---|---|---|
| Código de PhootFlow (carpeta de la app, `_MEIxxxx` de PyInstaller, el clon) | relativa a la app | `C:\Users\Ana\AppData\Local\Temp\_MEI8842\studio_engine.py` → `studio_engine.py` |
| Bibliotecas (`site-packages`, `Lib`) | `<py>/<paquete>/…` (rutas internas de la biblioteca, que son código público) | `…\site-packages\cv2\__init__.py` → `<py>/cv2/__init__.py` |
| Datos de PhootFlow (`%APPDATA%\PhootFlow`) | `<datos>\<primera carpeta>\…\*.<ext>` | `C:\Users\Ana\AppData\Roaming\PhootFlow\estilos\Boda Ana.json` → `<datos>\estilos\…\*.json` |
| Perfil del usuario | `<usuario>\…\*.<ext>` | `C:\Users\Ana\Pictures\Boda Ana y Luis\DSC01234.ARW` → `<usuario>\…\*.ARW` |
| Otra unidad o red | `<unidad>\…\*.<ext>`, `<red>\…\*.<ext>` | `E:\2026\Boda\Editadas\Entrega\Color\DSC0001.jpg` → `<unidad>\…\Editadas\Entrega\Color\*.jpg` |

- **Nombres que se conservan** porque son de PhootFlow y ayudan: `.phootflow`, `Editadas`, `Entrega`, `Color`,
  `Blanco y negro`, `Otros tamaños`, `Formatos`, `Descartadas`, `Originales.zip`, `analisis.json`, `revision.json`,
  `exportadas.txt`, `studio`, `edits`, `capas`, `copias`, `instantaneas`, `modelos` y los nombres de archivo de
  `%APPDATA%\PhootFlow` fijos del código (`licencia.json`, `catalogo.db`, …). Lista cerrada en el código, con prueba.
- **El nombre de archivo nunca:** queda `*.<ext>` (extensión en su caso original: `.ARW` y `.arw` dicen cosas
  distintas del origen). Extensiones de más de 6 caracteres → `*.?`.
- Una ruta que no se reconoce como nada de lo anterior se sustituye entera por `<ruta>`.

### 3.2 Mensajes de excepción

1. Rutas (§3.1).
2. Correos → `<correo>`; URLs → `<url:host>` (solo el dominio; sin ruta, parámetros ni tokens);
   `Bearer …`, `eyJ…` (JWT), claves `PF-…` y cadenas hex/base64 de ≥ 24 caracteres → `<secreto>`.
3. Números de ≥ 7 cifras (teléfonos, DNI, cuentas) → `<num>`. Los números cortos se quedan (tamaños, índices,
   códigos de error: son útiles).
4. **Literales entre comillas** (`'…'` o `"…"`, como en `KeyError('Boda Ana')`): se queda el contenido **solo** si
   parece una clave de código: minúsculas, dígitos, `_`, `.`, `-`, hasta 40 caracteres, sin espacios
   (`KeyError('crop')`). Lo demás → `<texto:N>` con N = longitud.
5. Se corta a 500 caracteres.

Riesgo aceptado: un literal de una palabra en minúsculas que fuera un dato (p. ej. `'ana'`) se quedaría. Para
reducirlo, `KeyError`/`ValueError` sobre diccionarios de datos del usuario (personas, clientes) se pueden marcar en
el código con `errores.privado(...)` y entonces el mensaje entero se sustituye por `<privado>`.

### 3.3 Pilas

- Cada marco: archivo (limpio, §3.1), línea, función y, **solo para el código de PhootFlow y de las bibliotecas**, la
  línea de código fuente (es código, no datos del usuario). Nunca variables locales ni argumentos
  (`traceback.StackSummary` con `capture_locals=False`; no se usa `tb_frame.f_locals` en ningún sitio).
- Excepciones encadenadas (`__cause__`, `__context__`): hasta 3, cada una limpia.
- Como mucho 60 marcos por pila; si hay más, los 20 de arriba y los 40 de abajo, con `{"omitidos": N}`.
- `ExceptionGroup`: las 5 primeras subexcepciones.

---

## 4. Huella (agrupar)

Dos informes son el mismo error si comparten huella:

```
huella = sha256( tipo + "\n" + "\n".join(marcos_normalizados) )[:32]
```

- **`tipo`**: nombre completo de la clase (`numpy.core._exceptions._ArrayMemoryError`, `KeyError`,
  `NativeCrash:0xC0000005`, `QtFatal`). En las encadenadas, la de **fuera** (la que llegó al gancho).
- **Marcos normalizados**: los de **PhootFlow** (como mucho los 8 más internos), y además el **primer marco de
  biblioteca** por debajo del último de PhootFlow (si el error salta dentro de `cv2` u `onnxruntime`, eso distingue
  errores). Cada uno = `módulo:función`, **sin número de línea** (cambia en cada versión aunque el error sea el
  mismo).
  - `<lambda>`, `<listcomp>`, `<genexpr>` se conservan tal cual (sin índice).
  - Recursión: marcos iguales seguidos → uno.
  - Funciones de envoltorio conocidas (`actions.bind._run`, `ai_core.jobs._worker`, el propio capturador) se saltan.
- **Sin pila de PhootFlow** (todo dentro de Qt o de una biblioteca): los 3 marcos más internos.
- **`QtFatal` / mensaje de Qt**: tipo + el mensaje con números, direcciones y rutas quitados.
- **Nativo**: tipo con el código de la excepción + los marcos Python del hilo que falló.
- **`manual`**: sin huella (cada informe manual es su propio grupo de tipo `manual`, que el backoffice lista aparte).

**Por qué la versión no entra en la huella** (cambia lo aprobado; ER-03): si la versión principal formara parte de
la huella, el mismo error en 0.12 y en 0.13 serían dos grupos distintos y **no se podría ver una regresión** (que
un «corregido en 0.13» vuelva a salir en la 0.14 caería en un grupo nuevo, «nuevo», sin historia). La versión va como
**dimensión** de cada grupo (`errores.grupo_versiones`: cuántas veces y equipos por versión). Sigue siendo posible
filtrar por versión principal y ver «solo lo de la 0.13». El código guarda también `huella_v` = huella + versión
principal por si un día se quiere agrupar así sin recalcular nada.

---

## 5. Qué se envía exactamente

### 5.1 Ejemplo de informe (lo que hay en `pendientes\<id>.json` y lo que recibe la función)

```json
{
  "schema": 1,
  "id": "3c1f2b4e-7a51-4d8e-9a2f-0b6d1e2f9c11",
  "equipo": "9f1c7a2e5b3d4c8e1a0f6b2d7c9e3a15",
  "nivel": "error",
  "ocurrido": "2026-12-17T10:42:13Z",
  "primera": "2026-12-17T10:42:13Z",
  "veces": 3,
  "huella": "a7e3c0d94b1f2e86c5d07a9b3e1f4c62",
  "tipo": "ValueError",
  "mensaje": "could not broadcast input array from shape (4000,6000,3) into shape (4000,6000)",
  "pila": [
    {"f": "app.py", "l": 1874, "fn": "Worker.run", "c": "out = E.export_many(self.photos, s, on_event=self._ev)"},
    {"f": "engine.py", "l": 3110, "fn": "export_many", "c": "res = fut.result()"},
    {"f": "engine.py", "l": 2890, "fn": "export", "c": "img = apply_style(img, s.style)"},
    {"f": "styles.py", "l": 512, "fn": "apply_color", "c": "out[..., 0] = lut[L]"},
    {"f": "<py>/numpy/core/_methods.py", "l": 41, "fn": "_amax"}
  ],
  "causas": [],
  "hilo": "ThreadPoolExecutor-0_1",
  "contexto": {
    "version": "0.12.2", "version_principal": "0.12", "canal": "exe",
    "so": "Windows 11 26300 x64", "python": "3.12.7", "qt": "6.8.1",
    "libs": {"numpy": "2.1.3", "opencv": "4.10.0", "rawpy": "0.27.0", "onnxruntime": "1.19.2"},
    "idioma": "es", "memoria": {"ram_gb": 32, "proceso_mb": 4120},
    "entorno": "events", "workspace": null, "accion": "events.export", "sesion_fotos": "500-2000",
    "uptime_s": 5230
  },
  "rastro": [
    {"t": -612.4, "k": "entorno", "v": "events"},
    {"t": -15.2, "k": "accion", "v": "events.export"},
    {"t": -0.3, "k": "qt", "v": "QImage::scaled: Image is a null image"}
  ],
  "comentario": null,
  "contactar": false
}
```

Lo que **no** está y nunca estará: nombre del equipo, usuario de Windows, rutas completas, nombres de archivo o de
carpetas de clientes, contenido de ningún archivo, miniaturas, capturas de pantalla, variables, clave ni token de
licencia, huella de la licencia, correo, IP (la ve la función; no se guarda, §8.4).

### 5.2 Tamaños

- Un informe: ≤ 64 KB (si pasa, se recortan pila y rastro, nunca se manda a medias sin decirlo: `"recortado": true`).
- Un lote: ≤ 20 informes y ≤ 256 KB.

### 5.3 Pila una vez; después, solo contadores (plan gratuito)

- El programa recuerda en `enviados.jsonl` qué **(huella, versión principal)** ya mandó con pila. La siguiente vez
  que sale ese error manda solo una **línea de contador**:
  `{"id", "equipo", "huella", "version", "canal", "veces", "primera", "ultima"}` (≈ 200 bytes).
- Los pendientes de la misma huella se juntan en una línea (suma `veces`), así que un error que sale 300 veces en
  un día es **una** línea en el siguiente envío.
- La pila completa vuelve a ir solo si la función la pide (`"muestras": ["<huella>"]` en la respuesta: p. ej. un
  error marcado «corregido» que reaparece, para ver si es el mismo caso) o si el usuario pulsa «Enviar informe» con
  comentario.
- **Cuándo se envía:** como mucho **una vez al día** por equipo (al arrancar, tras 60 s, si toca), más cada
  «Enviar informe» del usuario. Nunca al cerrar.

---

## 6. Identificación y relación con licencias y selftest

### 6.1 Id de informes (no la huella de la licencia)

`license.fingerprint()` (MachineGuid → SHA-256) **está en la tabla `equipos`** junto a la licencia, su titular y su
correo. Cualquier id derivado de ella (aunque sea con otro prefijo) se puede volver a calcular desde esa tabla para
todos los equipos y **cruzar** errores con personas: sería un dato personal seudonimizado y haría falta tratarlo
como tal.

Propuesta (ER-04): **id aleatorio de informes** (`errores\id`, 128 bits) que no se deriva de nada. Sirve igual para
contar «equipos afectados» y para los límites. No se puede cruzar con licencias ni desde el backoffice. Se ve en
⚙ › Privacidad («Id de informes: 9f1c7a2e…», con «Copiar») para que un usuario pueda pedir que se borren sus
informes o decirle a David «mira mi informe». «Generar otro id» lo cambia (y los informes antiguos quedan sueltos).

**Cuándo sí se liga a la licencia:** solo si el usuario marca **«Podéis contactarme sobre este error»** en «Enviar
informe». Entonces ese informe lleva el **token de licencia** (el firmado que ya guarda `license.py`); la función lo
verifica con la clave pública, guarda **solo** `licencia_id` en ese informe y descarta el token. El backoffice
muestra entonces el titular y el correo de la licencia **en ese informe** (para escribirle), y en ningún otro.

### 6.2 Selftest, pruebas y versiones de desarrollo

- `python app.py --selftest` instala el capturador con `PHOOTFLOW_ERRORES_DIR` en `%TEMP%\phootflow_selftest_errores`
  y **nunca envía**. Comprueba: que los ganchos se instalan y encadenan, que una excepción lanzada en un hilo
  acaba en `pendientes\` limpia (sin el nombre del perfil del usuario ni del archivo de prueba), que `faulthandler`
  abre su archivo (también en el `.exe` de PyInstaller, que es donde puede fallar) y que el capturador no deja
  ningún gancho roto al salir. El resultado va al log del selftest de siempre.
- `canal = "dev"` (clon git, modo `dev` del actualizador): por defecto **no envía**; `PHOOTFLOW_ERRORES=enviar` lo
  fuerza (para probar la función). En el backoffice los de `dev` salen aparte y no cuentan para regresiones.
- Las pruebas (`tests/test_errores*.py`) van sin red; la de envío (fase 3) con un servidor HTTP local, como
  `tests/test_academy_sources.py`.
- CI (`build.yml`): el selftest del `.exe` ya corre; con esto además comprueba la captura en el binario.

---

## 7. Consentimiento y textos

### 7.1 Recomendación: apuntar siempre en local; enviar solo con permiso, y preguntar en el primer fallo

Opciones:

| | Envío automático | Pros | Contras |
|---|---|---|---|
| A | Encendido por defecto, con opción de apagar | Más informes | Leer datos del equipo y enviarlos sin pedir permiso choca con la LSSI art. 22.2 / ePrivacy (no es «estrictamente necesario» para el servicio que pide el usuario) y con la privacidad por defecto del RGPD (art. 25). Para un programa que trabaja con fotos de clientes, mala señal |
| B | Apagado; el usuario tiene que ir a ⚙ a encenderlo | Lo más limpio | Casi nadie lo enciende: el registro no sirve |
| **C** | **Apagado, y en el primer fallo se pregunta** «¿Enviar este informe?» con «Enviar los próximos automáticamente» | Consentimiento informado, en el momento en que tiene sentido y con lo que se va a enviar a la vista; tasa de aceptación alta | Algo más de interfaz |

**Recomiendo C.** Además:

- El **registro local** está siempre encendido (no sale nada del equipo; se puede vaciar). Así, si un usuario llama
  con un problema, puede enviar luego lo que pasó aunque dijera «Ahora no».
- Tres estados en ⚙: **Preguntar cada vez** (por defecto) · **Enviar automáticamente** · **No enviar nunca**.
  «Nunca» tampoco pregunta (pero sigue apuntando en local, y el usuario puede enviar a mano desde ⚙).
- La base jurídica del envío es el **consentimiento** (art. 6.1.a) y se puede retirar en cualquier momento; los datos
  van seudonimizados y minimizados (art. 5.1.c, art. 25). Es el mismo criterio que la biometría de Personas
  (apagada por defecto, se pide al encender).
- Sin revisión legal (ER-06, decisión de David). El texto de §7.2–7.3 dice quién trata los datos (PhootFlow, de
  David), para qué (corregir errores), con qué base (consentimiento, art. 6.1.a RGPD), cuánto tiempo (§8.4), que se
  retira en ⚙ › Privacidad en un clic sin perder nada, y cómo ejercer acceso y supresión (id de informes, §7.4).

### 7.2 Texto en ⚙ › Privacidad (tarjeta «Informes de errores»)

> **Informes de errores**
> Cuando algo falla, PhootFlow lo apunta en este equipo para que se pueda corregir en próximas versiones.
> [ Preguntar cada vez ▾ | Enviar automáticamente | No enviar nunca ]
>
> **Qué se envía:** el tipo de error, en qué parte del código ocurrió, la versión de PhootFlow, Windows y las
> bibliotecas, qué módulo estabas usando y las últimas acciones del programa (sin contenido).
> **Qué no se envía nunca:** tus fotos, diseños ni archivos; nombres de archivos o carpetas; nombres de clientes;
> correos; lo que escribes; tu licencia. Las rutas se envían recortadas (`<usuario>\…\*.ARW`).
> De cada error se guarda una muestra y, del resto, solo cuántas veces sale. Los comentarios se borran a los 30
> días y todo lo demás como mucho a los 180. Solo lo ve el equipo de PhootFlow.
>
> Id de informes: `9f1c7a2e…` [Copiar] [Generar otro]
> [Ver los informes guardados] [Enviar los pendientes ahora] [Borrar los guardados] [Pedir que se borren los enviados]

### 7.3 «Enviar informe» (al fallar)

> **Algo ha fallado en Studio**
> PhootFlow puede seguir, pero conviene guardar lo que estés haciendo.
> ¿Nos envías un informe para corregirlo? No incluye tus fotos ni nombres de archivos. [Ver qué se envía]
>
> ¿Qué estabas haciendo? (opcional) [__________________________________]
> No escribas nombres, correos ni datos de clientes.
> ☐ Podéis contactarme sobre este error (se enviará con mi licencia)
> ☐ Enviar los próximos automáticamente
> [Enviar] [Ahora no]

- El comentario pasa por el limpiador (rutas, correos, URLs, números largos) y se corta a 1000 caracteres.
- «Ver qué se envía» enseña el JSON tal cual (es lo de `pendientes\`).
- Si la función dice que el error **ya está corregido** (§8.2), el aviso cambia a «Este error está corregido en
  PhootFlow 0.13.0. [Actualizar]» (con el actualizador de siempre).

### 7.4 Derecho de supresión

«Pedir que se borren los enviados» llama a `POST /errores/olvidar` con el id de informes: la función borra sus
informes y sus filas de equipos afectados (los contadores agregados de los grupos se quedan, no identifican a nadie).
También lo puede hacer David desde el backoffice con el id que le den.

---

## 8. Nube: ingesta (fase 3)

### 8.1 Edge Function `errores` (TypeScript/Deno, D-44)

- `POST /functions/v1/errores` — `verify_jwt = false` (como `licencias`: la app no lleva claves de Supabase).
- `POST /functions/v1/errores/olvidar` — `{ "equipo": "<id>" }`.
- La función: comprueba `Content-Type`, tamaño (≤ 256 KB), forma (`schema` 1, campos y longitudes; lo que sobra se
  descarta), que no hay nada con pinta de ruta sin limpiar ni correo (**segunda limpieza** en el servidor, por si un
  cliente viejo o falso manda algo sucio: se limpia, no se rechaza), y llama a
  `errores.ingerir(lote jsonb, ip_h text)` con el rol de servicio. Sin estado propio.

**Petición**

```json
{ "schema": 1, "cliente": {"version": "0.12.2", "canal": "exe"},
  "informes": [ { …informe de §5.1… } ],
  "licencia": "<token firmado, solo en los informes con contactar = true>" }
```

**Respuesta 200**

```json
{ "aceptados": ["3c1f…"], "duplicados": [], "rechazados": [{"id": "…", "motivo": "demasiado_grande"}],
  "huellas": { "a7e3c0d9…": {"estado": "corregido", "version": "0.13.0"} },
  "muestras": [],
  "reintentar_en": null }
```

`informes` admite las dos formas: informe completo (§5.1) y línea de contador (§5.3).

- `huellas`: solo de las huellas que ha mandado ese lote, y solo si están `corregido` (para el aviso de §7.3).
- **429** `{ "error": "limite", "reintentar_en": 3600 }` (también en `Retry-After`).
- **413** lote demasiado grande; **400** forma; **503** mantenimiento (el cliente reintenta).
- Los rechazados con motivo definitivo (`forma`, `demasiado_grande`) se borran de la cola; el resto se reintenta.

### 8.2 Límites (en SQL, `errores.limites`)

Pensados para el plan gratuito (§8.5): lo normal es **una petición al día por equipo**.

| Límite | Valor inicial | Qué pasa al pasarlo |
|---|---|---|
| Peticiones por equipo y día | 10 | 429 con `reintentar_en` hasta el día siguiente |
| Líneas (informes o contadores) por petición | 20 | 413 |
| Informes **con pila** por equipo y día | 5 | Se guardan solo sus contadores |
| Muestras automáticas por grupo | 1 por versión principal, como mucho **3** (la primera y las 2 últimas versiones) | La nueva sustituye a la más antigua; el resto solo cuenta |
| Informes con comentario del usuario por grupo | 20 | Se queda el contador; el comentario más antiguo sale |
| Peticiones por IP (huella diaria) y hora | 100 | 429 |
| Todo el servicio, líneas por minuto | 500 | Solo contadores para todos hasta que baje (corta un bucle de un cliente roto en muchos equipos a la vez) |
| Tamaño del esquema `errores` | 100 MB (aviso a 50 MB en el backoffice) | La purga baja primero las muestras más antiguas |

### 8.3 Esquema de datos (migración propia, p. ej. `004_errores.sql`; nunca toca la 003 ni `ajustes`)

Esquema `errores`, RLS activo **sin políticas** y `revoke all … from anon, authenticated` (como 001): solo el rol de
servicio y las funciones `security definer` acceden.

```sql
create schema if not exists errores;

-- Un grupo = un error (una huella).
create table errores.grupos (
    id               uuid primary key default gen_random_uuid(),
    huella           text not null unique,
    tipo             text not null,
    titulo           text not null,              -- tipo + mensaje limpio del primer informe (editable)
    nivel            text not null,              -- error | fatal | nativo | aviso | manual
    entorno          text,                       -- el más frecuente
    lugar            text,                       -- «styles.py:apply_color», el marco de PhootFlow más interno
    estado           text not null default 'nuevo'
                     check (estado in ('nuevo','en_curso','corregido','regresion','ignorado','no_reproducible')),
    corregido_en     text,                       -- versión donde se corrigió (p. ej. '0.13.0')
    regresion_en     text,                       -- versión donde volvió a salir
    responsable      text not null default '',
    notas            text not null default '',
    enlace           text not null default '',   -- commit o issue
    primera          timestamptz not null default now(),
    ultima           timestamptz not null default now(),
    primera_version  text not null,
    ultima_version   text not null,
    total            bigint not null default 0,  -- veces (suma de «veces» de los informes)
    equipos          integer not null default 0, -- equipos distintos (de errores.grupo_equipos)
    solo_dev         boolean not null default true,  -- pasa a false al primer informe que no sea de «dev»
    cambiado         timestamptz not null default now()
);
create index grupos_estado_ultima_idx on errores.grupos (estado, ultima desc);
create index grupos_ultima_idx        on errores.grupos (ultima desc);

-- Por versión: cuántas veces y cuántos equipos.
create table errores.grupo_versiones (
    grupo_id  uuid not null references errores.grupos(id) on delete cascade,
    version   text not null,
    primera   timestamptz not null, ultima timestamptz not null,
    total     bigint not null default 0, equipos integer not null default 0,
    primary key (grupo_id, version)
);

-- Equipos afectados (id aleatorio de informes, nunca la huella de la licencia).
create table errores.grupo_equipos (
    grupo_id  uuid not null references errores.grupos(id) on delete cascade,
    equipo    text not null,
    version   text not null,                     -- la última con la que lo tuvo
    primera   timestamptz not null, ultima timestamptz not null,
    veces     bigint not null default 0,
    primary key (grupo_id, equipo)
);
create index grupo_equipos_equipo_idx on errores.grupo_equipos (equipo);   -- «olvidar» y ficha de un equipo

-- Muestras: NO todos los informes, solo las pilas que hacen falta (§8.2). El resto, contadores arriba.
create table errores.muestras (
    id          uuid primary key,                -- el del cliente: idempotencia
    grupo_id    uuid not null references errores.grupos(id) on delete cascade,
    tipo        text not null check (tipo in ('auto','comentario','pedida')),
    version_principal text not null,
    equipo      text not null,
    recibido    timestamptz not null default now(),
    ocurrido    timestamptz not null,
    version     text not null, canal text not null, nivel text not null,
    entorno     text, accion text,
    comentario  text,                            -- del usuario, limpio, ≤ 1000 (solo tipo «comentario»)
    licencia_id uuid,                            -- solo si «contactar»; sin FK para no atar esquemas
    datos       jsonb not null                   -- el informe entero (§5.1), ≤ 64 KB
);
create index muestras_grupo_idx    on errores.muestras (grupo_id, recibido desc);
create index muestras_recibido_idx on errores.muestras (recibido);
create index muestras_equipo_idx   on errores.muestras (equipo);

-- Ids ya vistos de las líneas de contador (idempotencia sin guardar el informe). Se vacía a los 7 días.
create table errores.recibidos (
    id       uuid primary key,
    recibido timestamptz not null default now()
);

-- Contadores de los límites (se vacían solos).
create table errores.limites (
    clave  text not null,                        -- 'e:<equipo>:d', 'e:<equipo>:<huella>:d', 'ip:<hash>:h', 'm:<minuto>'
    ventana timestamptz not null,
    n      integer not null default 0,
    primary key (clave, ventana)
);

-- Topes de §8.2 (clave → valor), para cambiarlos sin desplegar.
create table errores.config (k text primary key, v jsonb not null);

-- Versiones publicadas (para «la última», ordenar y avisar de regresiones).
create table errores.versiones (
    version   text primary key,
    publicada timestamptz,
    notas     text not null default ''
);

-- Quién cambió qué en un grupo.
create table errores.historial (
    id       bigint generated always as identity primary key,
    grupo_id uuid not null references errores.grupos(id) on delete cascade,
    cuando   timestamptz not null default now(),
    quien    text not null,
    cambio   jsonb not null                      -- {"estado": ["nuevo","corregido"], "corregido_en": [null,"0.13.0"]}
);
```

**Funciones SQL**

- `errores.version_cmp(a text, b text) → int`: compara `MAYOR.MENOR.PARCHE` numéricamente (y `-beta` antes).
- `errores.ingerir(lote jsonb, ip_h text) → jsonb`: en una transacción y por informe: límites → id ya visto en `recibidos`
  o `muestras` (duplicado) → ¿hace falta muestra? (si trae pila y no hay de esa versión principal, o se pidió) → *upsert* de grupo, versión y equipo → **regresión**: si el grupo está `corregido` y
  `version_cmp(version, corregido_en) >= 0` y `canal <> 'dev'`, pasa a `regresion`, guarda `regresion_en`, escribe en
  `historial` (`quien = 'sistema'`) y queda para el aviso (§9.3). Devuelve la respuesta de §8.1.
- `errores.olvidar(equipo text)`: borra sus muestras y sus `grupo_equipos` y recalcula `equipos` de esos grupos.
- `errores.purgar()`: retención (§8.4), por lotes de 5000; con `pg_cron` cada noche.
- `errores.admin_*` (lectura y cambios del backoffice): `admin_grupos(filtros jsonb)`, `admin_grupo(id)`,
  `admin_muestras(grupo, desde, n)`, `admin_cambiar(id, cambios jsonb, quien)`, `admin_resumen(version)`,
  `admin_equipo(equipo)`, `admin_tamano()`. Solo las llama el rol de servicio: desde la Edge Function `admin` del
  backoffice web, que ya comprobó rol, permiso y TOTP y escribe la auditoría (§9.1), o desde una pestaña provisional
  de escritorio. Así **cualquier interfaz usa lo mismo**.

### 8.4 Retención

| Qué | Cuánto |
|---|---|
| `muestras` automáticas | Como mucho 3 por grupo (§8.2); además, **180 días** desde que se recibieron |
| `muestras` con comentario (y, si lo hay, `licencia_id`) | **30 días** |
| `grupo_equipos` | **90 días** desde la última vez (luego solo queda el número en `grupos.equipos`) |
| `grupos` y `grupo_versiones` | Mientras sirvan; un grupo `corregido` o `ignorado` sin verse en **1 año** se borra |
| `historial`, `versiones` | Mientras sirvan (no identifican a nadie) |
| `limites` | 2 días · `recibidos`: 7 días |
| IP | **No se guarda.** Solo `sha256(ip + sal del día)` en `limites`, y la sal (en memoria de la función, rotada a diario) no se guarda |
| Local (`pendientes\`) | 30 días o hasta enviarse; `enviados.jsonl` los últimos 500 |

`errores.purgar()` corre cada noche con `pg_cron` (también en el plan gratuito).

### 8.5 Carga y coste: sin servidor, en el plan gratuito, y cuándo pagar

**Condición de David (17/12/2026):** de momento pocos usuarios y **sin pagar servidor**: todo en el proyecto de
Supabase actual (el de licencias), en el **plan gratuito**, previendo escalar.

Cifras del plan gratuito que importan aquí (de `supabase.com/pricing`; **se vuelven a comprobar antes de desplegar**,
como pide ESCALA §2): base de datos **500 MB**, **500.000** invocaciones de Edge Functions al mes, **5 GB** de salida,
proyecto **en pausa tras 7 días sin actividad**, registros de 1 día y **sin copias de seguridad**. Pro: **25 $/mes**
(compute Micro incluido con los 10 $ de crédito), 8 GB de disco, 2 millones de invocaciones, 250 GB de salida, copias
diarias de 7 días y sin pausa.

Lo que gasta el registro de errores (con §5.3: una petición al día por equipo activo, pila solo la primera vez):

| Equipos activos | Invocaciones/mes (≈ 35 por equipo) | Esquema `errores` en la base | Salida/mes | ¿Cabe en el gratuito? |
|---|---|---|---|---|
| 50 | ≈ 2.000 (0,4 %) | < 5 MB | < 10 MB | Sí |
| 200 | ≈ 7.000 (1,4 %) | ≈ 10–15 MB | < 50 MB | Sí |
| 1.000 | ≈ 35.000 (7 %) | ≈ 30–40 MB | ≈ 200 MB | Sí |
| 5.000 | ≈ 175.000 (35 %) | ≈ 60–80 MB | ≈ 1 GB | Sí, pero con licencias y lo demás ya justo |
| 15.000 | ≈ 525.000 (> 100 %) | ≈ 120 MB | ≈ 3 GB | **No**: Pro |

(Grupos ≈ 1 KB; muestras ≤ 3 × 8 KB por grupo con 2.000 grupos ≈ 50 MB como techo; `grupo_equipos` ≈ 120 B por
equipo y error.)

**Cuándo pasar a pago.** Por los errores, hacia **10.000–15.000 equipos activos** (invocaciones), con el esquema
siempre por debajo de 100 MB gracias a los topes. **Pero no será el registro de errores lo que obligue:** el
gratuito no tiene copias de seguridad, pausa el proyecto si pasa una semana sin peticiones (las comprobaciones de
licencia lo mantienen despierto mientras haya usuarios) y es el mismo proyecto de **licencias**. Recomiendo pasar a
**Pro (25 $/mes, ≈ 24 €)** cuando la primera de estas: hay clientes de pago que dependen de las licencias (por las
copias), se abre IDENTITY/Cloud, el proyecto pasa de 300 MB o las invocaciones del mes pasan de 300.000 (60 %). Por
encima, el registro de errores sigue igual: Pro le da para ≈ 50.000 equipos; las invocaciones de más cuestan
≈ 2 $ por millón (**NO VERIFICADO**, comprobar entonces).

**Preparado para escalar:** funciones sin estado y reglas en SQL (regla 3), idempotencia por id (regla 4), esquema
propio que se puede llevar a otro proyecto sin tocar licencias, y los topes en una tabla de ajustes del esquema
(`errores.config`) para subirlos sin desplegar.

---

## 9. Backoffice

### 9.1 Dónde vive (acordado con la sesión «Licencias en la web»)

Un **único backoffice web** para todo PhootFlow (licencias, clientes, pagos, errores y, más adelante,
organizaciones y Cloud), **sin servidor propio** (condición de David):

- **App:** `PhootFlow-Mobile/apps/admin` (Vite + TypeScript, como las PWA, con `packages/core`), web estática en un
  subdominio propio (`admin.phootflow.com`), alojada gratis como la web pública (GitHub Pages o Cloudflare Pages) y
  sin enlazarla desde la web pública.
- **Entrar:** Supabase Auth (IDENTITY) con **TOTP obligatorio** (`aal2`). Roles en la tabla `admin_roles
  (usuario_id, rol)` — `owner`, `soporte`, `finanzas` —, nunca un *flag* en `user_metadata`.
- **Nunca la clave de servicio en la web.** Todo pasa por la Edge Function **`admin`** (`verify_jwt = true`, de
  «Licencias en la web»), que comprueba rol + `aal2` + permiso y escribe cada acción en `admin_auditoria` (solo
  añadir). `admin_roles`/`admin_auditoria` van en una migración común que escribe quien llegue antes.
- **Sección «Errores»** = un módulo de `apps/admin` (pantallas de §9.2) + un módulo de la función `admin` que llama a
  `errores.admin_*` con el rol de servicio. Permisos:

| Permiso | Qué deja hacer | Roles (propuesta) |
|---|---|---|
| `errores.ver` | Lista, fichas, muestras sin datos de contacto | owner, soporte |
| `errores.gestionar` | Estado, «corregido en», responsable, notas, enlace | owner, soporte |
| `errores.contacto` | Ver titular y correo de la licencia en las muestras con «contactar» (cada vez queda en la auditoría) | owner, soporte |
| `errores.borrar` | «Borrar los datos de un equipo» (`errores.olvidar`) y borrar grupos | owner |

- **Migraciones por dueño:** las de LICENSING son de «Licencias en la web» (005+); la del registro de errores es
  propia (`servidor_licencias/migraciones/0xx_errores.sql`, número al crearla), solo con el esquema `errores`.
- **Hasta que exista la web:** si David quiere ver errores antes, una pestaña provisional en
  `admin_licencias_gui.py` sobre las mismas `errores.admin_*` (1–2 días; usa la clave de `admin.env` que ya usa la
  pestaña de licencias). Opcional (ER-08).

### 9.2 Qué se ve

**Lista de errores**
- Filtros: estado, versión (o «la última»), versión principal, entorno, nivel, canal (sin `dev` por defecto),
  periodo, texto (tipo, lugar, título).
- Columnas: estado (con color; **regresión** en rojo arriba del todo), título, lugar, equipos, veces, primera vez,
  última vez, versiones (p. ej. «0.12.0–0.12.2»), corregido en.
- Orden por defecto: regresiones, luego nuevos por equipos afectados en los últimos 7 días.
- Arriba: resumen de la última versión publicada — «0.12.2: 14 errores, 3 nuevos, 1 regresión, 2,1 % de equipos con
  algún error» (si un día se envía un latido de uso, el porcentaje será exacto; hoy, sobre los equipos que han
  informado alguna vez).

**Ficha de un error**
- Cabecera: título, tipo, lugar, estado y botones: «En curso», «Corregido en…» (desplegable con las versiones de
  `errores.versiones` y la siguiente), «Ignorar», «No se reproduce»; responsable, notas, enlace a commit/issue.
- Gráfica de veces por día y tabla por versión (veces, equipos).
- Informes: los últimos con pila (los marcos de PhootFlow resaltados), mensaje, contexto, rastro y comentario.
  Botones «Copiar como texto» y «Copiar como prueba» (la pila y el contexto en Markdown para pegar en una sesión de
  Claude o en un issue).
- Solo en informes con «contactar»: titular y correo de la licencia (leídos de `licencias` en ese momento).
- Historial de cambios del grupo.

**Equipo** (buscar por id de informes): sus errores, versiones y «Borrar sus datos» (= `errores.olvidar`).

### 9.3 Avisos

- Una **regresión** o un error **nuevo con ≥ 3 equipos en 24 h** → aviso. Ahora: al abrir el backoffice, arriba.
  Después: correo a David (D-17/D-33, el correo transaccional) y, si se quiere, al móvil.
- Al publicar una versión (CI en `build.yml`), un paso añade la fila en `errores.versiones` (con la clave de servicio
  como secreto de GitHub). Hasta entonces, «Corregido en…» también acepta escribir la versión a mano.

### 9.4 GitHub (opcional, apagado)

Crear un issue desde un grupo. **Cuidado:** el repositorio es público; el issue llevaría solo tipo, lugar, pila y
versiones, nunca comentarios, rastro ni contexto. Se decide más adelante (ER-10).

---

## 10. Fases

| Fase | Qué | Necesita |
|---|---|---|
| **1** | Este documento | Aprobación de David |
| **2** | `errores/` (captura, limpieza, huella, cola; sin Qt), `errores_ui.py` (aviso, «Enviar informe» —sin enviar todavía: deja el informe en la cola marcado «para enviar»—, tarjeta en ⚙ › Privacidad, manejador de mensajes de Qt), enganche mínimo en `app.py main()`/`selftest()`, pruebas sin red, selftest | Avisar al coordinador antes de tocar `app.py` |
| **3a** | Migración `0xx_errores.sql` (esquema `errores`) + Edge Function `errores` (+ pruebas de paridad del limpiador Python↔TS, como en `derechos`) | **Sí de David** para crearla y para desplegarla |
| **3b** | `errores/envio.py` (lotes, reintentos con espera 1 min → 6 h, `Retry-After`, `huellas` corregidas → aviso de actualizar) | La función desplegada |
| **3c** | Sección «Errores» de `apps/admin` + su módulo en la función `admin` (con «Licencias en la web»); antes, si se quiere, pestaña provisional en `admin_licencias_gui.py` | **Sí de David**; la función `admin` y `admin_roles` de «Licencias en la web» |
| **3d** | Paso de CI que registra la versión publicada | **Sí de David** (secreto en GitHub) |
| Después | Correo de avisos (regresión, error nuevo extendido) | D-17/D-33 |

---

## 11. Decisiones para David

**Respuestas de David (17/12/2026):** ER-01 C, aprobada · ER-02 aprobada · ER-03 «Sí, aparte» · ER-04 «Sí, código
aleatorio» · ER-05 «Sí, sin organización» · ER-06 **«No hace falta»** revisión legal: el texto de §7 se redacta con
cuidado (claro, concreto, fácil de retirar, conforme a RGPD/LOPDGDD) · ER-07 aprobada · ER-08 **sí** a la pestaña
provisional (cada paso con su sí) · ER-09 aprobada · ER-10 «Más adelante» · ER-11 opción b, decidida con ES-22 (D-70).

| Id | Pregunta | Opciones | Recomendación |
|---|---|---|---|
| **ER-01** | ¿Envío automático por defecto? | A encendido · B apagado · **C apagado y se pregunta en el primer fallo** | **C** (§7.1): consentimiento informado en el momento justo; legalmente seguro; registro local siempre |
| **ER-02** | ¿Qué se captura? | Solo sin controlar · **sin controlar + fatales de Qt + cierres nativos + errores controlados marcados** | **La segunda** (es lo aprobado, más `errores.report` para los `except` amplios del Worker y similares) |
| **ER-03** | ¿La versión entra en la huella? | Sí (lo aprobado) · **No: la versión es una dimensión del grupo** | **No** (§4): con la versión dentro no se puede detectar una regresión; se sigue pudiendo filtrar por versión principal |
| **ER-04** | ¿Qué id identifica al equipo en los informes? | Huella de la licencia · id derivado de la huella · **id aleatorio de informes** | **Aleatorio** (§6.1): no se puede cruzar con las licencias; la licencia solo va si el usuario marca «contactarme» |
| **ER-05** | ¿`organizacion_id` en las tablas de errores? | Sí (regla 1) · **No: tabla del fabricante en el proyecto central** | **No** (§1): como LICENSING (R-25); ponerlo identificaría al cliente |
| **ER-06** | Revisión legal del texto de consentimiento | Sí · No | **Sí**, breve, antes de publicar la versión que envía |
| **ER-07** | Retención | **Muestras: ≤ 3 por grupo y 180 días; con comentario, 30 días; equipos afectados, 90 días; agregados mientras sirvan** · otra | **La propuesta** (§8.4), ajustada al plan gratuito |
| **ER-08** | ¿Pestaña provisional en `admin_licencias_gui.py` hasta que exista `apps/admin`? | Sí · **No, esperar a la web** | **Depende de cuándo llegue la web**: si va a tardar más de un mes, sí (1–2 días, mismas funciones SQL) |
| **ER-09** | Backoffice | **Uno solo: `apps/admin` + Edge Function `admin`, TOTP, roles y auditoría (acordado con «Licencias en la web»)** · otro | **El acordado** (§9.1) |
| **ER-10** | ¿Issues de GitHub desde el backoffice? | Sí · **No por ahora** | **No por ahora** (repositorio público) |
| **ER-11** | ¿Plan gratuito de Supabase y cuándo pagar? | **Gratuito ahora; Pro (25 $/mes) con la primera señal de §8.5** · Pro ya | **Gratuito ahora** (§8.5); por los errores no hará falta pagar hasta ≈ 10.000 equipos; lo decidirán antes licencias y Cloud |

Al aprobarse, ER-01…ER-11 pasan al registro de decisiones (`PHOOTFLOW_ARCHITECTURE_DECISIONS.md`) con su número D-xx.
