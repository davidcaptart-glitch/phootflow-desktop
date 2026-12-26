# Cifrado local por persona (D-449, D-450): estudio

Estudio, sin código en el programa. Pedido el 26/12/2026: cada persona solo ve lo suyo en el mismo PC.
- **Primero los datos, después las fotos, tras medirlo.**
- Lo que se entrega sale sin cifrar.
- Nada se cifra sin una copia comprobada antes, y nunca en los datos reales de David sin él delante.

Lámina aprobada: `laminas_noche/Desbloqueo.png` (D-450).

## 1. Qué hay que cifrar y dónde vive hoy

La carpeta de datos de cada persona la da `storage.home.data()` (D-447): la de siempre para la primera, `usuarios/<id>/`
para las demás. Medido en el PC de David (solo tamaños, sin abrir nada): 6,1 GB, de los que 5,9 GB son modelos, motores
y herramientas (del equipo, no se cifran) y unos 45 MB son datos de la persona.

| Qué | Dónde | Formato | ¿Cifrar en la fase 1? |
|---|---|---|---|
| Proyectos de los módulos y espacios | `diseños`, `vectores`, `flow`, `fashion`, `dtf`, `tattoo`, `signage`, … | JSON, PNG de recursos | Sí |
| LIBRARY (catálogo, clientes, entidades) | `biblioteca/catalogo.db` | SQLite (WAL) | Sí |
| Historial por acciones | `historial/historial.db` + `obj/` | SQLite + zlib | Sí |
| Colaboración (comentarios, aprobaciones, invitaciones) | `colaboracion/colab.db` | SQLite (WAL) | Sí |
| Cola de subida, espejo, registro de archivos | `almacenamiento/*.db` | SQLite | Sí |
| **Caras** (personas conocidas) | `personas/conocidas.json` | JSON con vectores | Sí, de lo primero |
| Vistas protegidas, miniaturas de LIBRARY | `proteccion/vistas`, cachés | JPEG | Sí |
| Ajustes de la persona | `ajustes/*.ini` (D-447); la primera, en el registro | INI / registro | Sí (la primera pasa a su .ini) |
| Sesión de la cuenta, permiso de Drive | `cuenta_sesion.bin`, `drive_token.bin` | ya cifrados con DPAPI | Además con la clave de la persona |
| **Junto a las fotos**: análisis (con vectores de caras), revisión, personas, Studio, Edits | `<sesión>/.phootflow/` | JSON, PNG | Sí, en la fase 1 b (ver §5) |
| Fotos originales y RAW | carpetas del usuario | ARW, NEF, JPG… | **No** en la fase 1 (§5) |
| Entregas, ZIP de originales, XMP | `Entrega/`, `Originales.zip`, `*.xmp` | JPG, ZIP, XMP | **Nunca**: son para fuera (Lightroom, clientes) |
| Temporales | `%TEMP%\phootflow-*` (`temporales`) | de todo | No se escriben en claro: en memoria o cifrados |
| Miniaturas de Windows | caché del Explorador | — | No está en nuestra mano (§6) |
| Modelos, motores, licencia, servidor de la cuenta | `modelos`, `motores`, `licencia.json`, `cuenta.json` | — | No: son del equipo (`home.MACHINE`) |

Un solo sitio para leer y escribir lo privado. Hoy casi todo sale ya de `storage.home.data()`, pero cada módulo lo abre
con `open()`, `json.load` o `sqlite3.connect`. Para cifrar sin tocar cada módulo hace falta una puerta común:
- `storage.vault.open(ruta, modo)`, `read_bytes`, `write_bytes` y `connect` (SQLite).
- Dentro de la carpeta de la persona, cifra; fuera, deja pasar tal cual.

Pasar los módulos a esa puerta es el grueso del trabajo: unos 130 archivos sacan su carpeta de `home.data()` o de
%APPDATA% (276 sitios) y luego la abren cada uno a su manera. Se puede hacer por partes,
primero LIBRARY, caras, colaboración e historial. Lo que se quede sin pasar seguiría escribiendo en claro: la puerta
lo detecta y lo avisa.

## 2. La biblioteca: estándar, conocida, ya en el equipo

**`cryptography`** (pyca), Apache-2.0 o BSD-3-Clause.
- Versión 50.0.2 instalada en el PC de David: la trae `google-auth`; ocupa 10,7 MB instalada, la rueda ~4 MB.
- **No está en `requirements.txt`**: añadirla (y comprobar que el build la empaqueta) lo decide David.
- No hay que descargar nada.

**Smart App Control** (comprobado aquí el 26/12/2026):
- Su parte nativa, `_rust.pyd` (9,4 MB, OpenSSL 4.0.3 dentro), **no está firmada**, igual que la `_rawpy.pyd` de rawpy
  0.27, que sí carga.
- Smart App Control no mira solo la firma, también la reputación del archivo: por eso la DLL de rawpy 0.28 se bloqueó
  y la 0.27 no.
- `cryptography` 50.0.2 **carga bien en este PC** con Python. `Get-MpComputerStatus` dice `SmartAppControlState = Off`,
  aunque CLAUDE.md lo da por activo: que David lo mire en Seguridad de Windows › Control de aplicaciones y navegador.
- Si un día otra versión se bloqueara, sería lo mismo que con rawpy: fijar en requirements la versión que carga
  (`cryptography==50.0.2`).
- `hashlib.scrypt` (biblioteca estándar) sigue de respaldo para derivar la clave, pero el cifrado necesita
  `cryptography`.

Lo que se usaría, todo de esa biblioteca y nada inventado:
- **AES-256-GCM** (`AESGCM`): cifrado autenticado por trozos de 1 MiB, con un nonce de 96 bits por trozo (número de trozo +
  número al azar del archivo) y la cabecera como datos asociados. Detecta cualquier cambio o archivo cortado.
- **Argon2id** (`kdf.argon2.Argon2id`, RFC 9106) para la clave local. Parámetros de partida: 256 MiB, 3 pasadas, 4 hilos
  (medido abajo). Si en algún equipo no estuviera (OpenSSL < 3.2), **scrypt** de la biblioteca estándar
  (`hashlib.scrypt`, n = 2^17, r = 8).
- **HKDF-SHA256** para sacar claves por archivo o por base de datos de la clave de la persona.
- Envolver la clave: AES-256-GCM con la clave derivada; o AES Key Wrap (RFC 3394, `keywrap`).

SQLite cifrado de verdad (cada página) es **SQLCipher**: paquete `sqlcipher3-wheels`, licencia BSD-3 y la de Zetetic
(estilo BSD), unos 3–5 MB, **no está instalado: no se descarga hasta que lo decida David**. Sin él hay dos caminos:
- **(a)** Abrir la base en memoria. `sqlite3.Connection.deserialize` de Python 3.11 descifra al abrir y al guardar
  escribe cifrada con `serialize`. Vale para bases pequeñas (catálogo, colaboración: pocos MB) y una sola conexión. Pierde
  el WAL entre hilos y procesos, que hoy usan la cola y LIBRARY.
- **(b)** SQLCipher: mismo uso que sqlite3, varias conexiones, cifrado por página. **Recomendado** si David lo aprueba.

## 3. Las claves

- **Clave de datos (DEK)**: 256 bits al azar (`os.urandom`) por persona, creada al activar el cifrado. Es la que cifra;
  nunca se guarda en claro ni sale del equipo en claro.
- **Envuelta con la clave local** (D-450: seis letras o números, o más): Argon2id(clave, sal al azar de 16 bytes) →
  clave que envuelve la DEK. En `usuarios/<id>/llave.json`: versión, sal, parámetros, DEK envuelta.
  Cambiar la clave local solo vuelve a envolver la DEK, sin volver a cifrar nada.
- **Envuelta con el código de recuperación** (obligatorio): 128 bits al azar, enseñados una vez como 26 letras y
  números en grupos (base32 sin letras que se confunden). Tiene entropía alta, así que basta un Argon2id ligero.
  Se pide escribirlo antes de activar y se comprueba pidiendo dos grupos.
- **Windows Hello** (opcional): Hello solo firma (`KeyCredentialManager`, clave RSA en el TPM); no da una clave para
  cifrar. La forma conocida (la usa KeePassWinHello) es firmar un reto fijo, pasar la firma por HKDF y con eso envolver
  la DEK. Necesita el paquete `winrt-Windows.Security.Credentials` (MIT, ~1 MB), **no instalado**: lo decide David.
  Alternativa sin descargar: DPAPI, que ya usamos. Pero DPAPI abre con la sesión de Windows, no con la persona de
  PhootFlow: no separa a dos personas que comparten la misma cuenta de Windows, así que solo valdría como
  «recordar en este equipo».
- **Espera al fallar**: 1 s, 2 s, 4 s… hasta 5 min, guardada fuera de la carpeta cifrada (`usuarios.json`). Argon2id ya
  cuesta 0,37 s por intento. Sin borrar nada nunca por fallar: con D-450, el código de recuperación siempre abre.
- **Bloquear** (cuando se bloquea Windows o pasado el tiempo de Ajustes) = olvidar la DEK de la memoria.
  Lo que estaba exportando o copiando termina (D-450) con una copia de la clave limitada a ese trabajo.

## 4. Coste medido (este PC, 26/12/2026)

| Medida | Resultado |
|---|---|
| Argon2id 256 MiB, 3 pasadas (desbloquear) | 0,37 s |
| scrypt 2^17 (si no hubiera Argon2id) | 0,67 s |
| AES-256-GCM, 25 MB en memoria | 18 ms al cifrar (1,4 GB/s), 13 ms al descifrar |
| ChaCha20-Poly1305, 25 MB | 23 ms (1,1 GB/s) |
| Copia normal de un RAW de 25 MB al disco (con fsync) | 37–40 ms |
| Copia cifrada del mismo RAW (trozos de 1 MiB, fsync) | 49–55 ms (+30–35 %) |
| 2000 miniaturas de 40 KB | 31 ms |

Lo que supone:
- **Datos (fase 1)**: unos 45 MB por persona hoy. Activar ≈ 1 s de cifrado más la copia comprobada; abrir un proyecto,
  milisegundos.
- **Sesión de 2000 fotos**: su `.phootflow` (análisis, revisión, miniaturas) son decenas de MB, menos de 1 s.
- **Las fotos (fase 2)**: 2000 × 25 MB = 50 GB. Copia normal ≈ 80 s, cifrada ≈ 105–110 s.
  - Durante la activación hace falta el doble de sitio.
  - Abrir un RAW para revelarlo cuesta 13 ms más sobre ~1 s de revelado. No se nota.
  - rawpy y OpenCV pueden leer desde memoria (`open_buffer`, `imdecode`).

## 5. Lo que pasa fuera de PhootFlow

Con **solo los datos cifrados** (fase 1), nada cambia para los otros programas:
- **Lightroom** sigue viendo los RAW y los XMP, que no se cifran.
- **Explorador**: las fotos y entregas se ven. El `.phootflow` y la carpeta de datos se ven como archivos que no se
  pueden abrir.
- **Soltar archivos** entre PhootFlow y otros programas sigue igual.

Con **las fotos cifradas** (fase 2) se rompe todo eso:
- Lightroom, el Explorador (y sus miniaturas) y cualquier otro programa dejan de poder abrirlas.
- Soltar una foto en otro programa daría un archivo ilegible: habría que soltar una copia descifrada temporal, y esa
  copia queda en claro.

Por eso la fase 2 solo tiene sentido para las fotos que solo pasan por PhootFlow. Habría que decidirlo por carpeta,
nunca para todas.

**La nube y el otro PC**:
- El espejo y la cola subirían lo cifrado tal cual, junto con `llave.json` (está envuelta: sin la clave o el código no
  sirve).
- En el otro PC se desbloquea con la misma clave local o con el código, y nada viaja en claro.
- Lo que es para compartir o entregar (galerías, enlaces, Entrega) sale sin cifrar, como dice D-449.

## 6. Fallos

- **Se corta a mitad de activar** (apagón, se cierra):
  - Se cifra a una carpeta nueva al lado (`<datos>.cifrando`), con un diario de cada archivo, su huella SHA-256 en claro
    y su estado.
  - Al volver a abrir sigue donde iba.
  - Solo cuando todo está, se descifra cada archivo y se compara su huella; entonces se cambia el puntero de forma
    atómica (`os.replace`).
  - Hasta ese momento manda lo de siempre, en claro e intacto.
- **Vuelta atrás completa**: descifrar a una carpeta nueva, comprobar y cambiar el puntero. La copia cifrada queda hasta
  que la persona la quite.
- **Lo que queda en claro después de activar**:
  - Los archivos de antes van a la Papelera, nunca se borran a mano.
  - En un SSD no se puede garantizar que desaparezcan del disco: TRIM y copias del sistema pueden dejar restos. Hay que
    decirlo así, sin prometer más.
  - Lo que protege de verdad un disco robado es el cifrado del equipo (§7).
- **Archivo dañado**: GCM lo detecta. Ese archivo no se abre y los demás siguen, como hoy con una base dañada (`damaged`
  del espejo). Si existe, se recupera de la copia de la nube.
- **Clave local olvidada**: se abre con el código de recuperación y se pone otra.
- **Clave y código perdidos**: **no se puede abrir, ni nosotros**. Es lo que pide D-449. Solo queda lo que no estaba
  cifrado: fotos, entregas y lo compartido.

## 7. Comparación con lo que trae Windows (David tiene Windows 11 Home)

| | Lo protege de… | No protege de… | En Home |
|---|---|---|---|
| **BitLocker** | robo del disco o del portátil apagado | quien usa el PC con la sesión abierta | **No viene** (es de Pro) |
| **Cifrado del dispositivo** | robo del disco o del portátil | otras personas con la sesión abierta; otra cuenta de Windows con permisos de administrador | **Sí, si el equipo lo admite** (TPM 2.0 y arranque seguro). Se mira en Configuración › Privacidad y seguridad › Cifrado del dispositivo, y la llave de recuperación queda en la cuenta Microsoft |
| **EFS** (cifrar una carpeta) | otras cuentas de Windows del mismo PC | quien entra con tu cuenta de Windows | **No viene**: Home puede abrir lo cifrado, no cifrar |
| **Cuentas de Windows separadas** | que una persona abra la carpeta de otra (permisos NTFS) | un administrador del equipo | Sí |
| **Cifrado dentro de PhootFlow** | otras personas de PhootFlow **aunque compartan la cuenta de Windows**; copias en la nube y en el otro PC | programas que lean la memoria con PhootFlow desbloqueado | Sí, no depende de la edición |

Conclusión:
- **Si cada persona tiene su propia cuenta de Windows**, Windows ya las separa, y el cifrado del dispositivo (si el
  equipo lo admite) cubre el robo. El cifrado de PhootFlow añade sobre todo la nube y el otro PC.
- **Si varias personas usan la misma cuenta de Windows**, y es el caso de D-449, solo el cifrado dentro de PhootFlow
  las separa.
- Recomendación: activar el cifrado del dispositivo de Windows si el equipo lo admite (es gratis y no frena), y además
  la fase 1 de PhootFlow.

## 8. Lo que falta decidir (David)

1. Añadir `cryptography` a `requirements.txt` y al build. Ya está en el PC; no hay que descargar nada.
2. SQLCipher (`sqlcipher3-wheels`, BSD, ~3–5 MB, **no instalado**) o bases abiertas en memoria (a).
3. Windows Hello: `winrt-Windows.Security.Credentials` (MIT, ~1 MB, **no instalado**), o solo clave local + código.
4. La fase 2 (fotos): por carpeta y elegida a mano, o nunca.

## 9. Motor sin pantalla (siguiente paso, cuando esté decidido)

`storage/vault.py`, sin Qt y apagado hasta que exista la pantalla. Partes:
- `create` (DEK + envolturas), `unlock` y `lock`, la espera al fallar, y `change_password`.
- `recover` (con el código).
- `activate` (copia cifrada comprobada, reanudable, puntero atómico) y `deactivate` (vuelta atrás completa).
- Lectura y escritura por la puerta común.

Solo con datos inventados en carpetas de prueba.

## 10. Hecho (26/12/2026): la llave, sin enganchar

`storage/vault.py` está **apagado** (`ENABLED = False`) y nadie lo importa. `cryptography==50.0.2` va en
`requirements.txt`.

El build lo lleva sin compilar nada nuevo: `tools/compilar.py` añade todos los módulos del programa y PyInstaller trae
su propio *hook* de `cryptography`.

Lo que hace:
- Clave de datos al azar por persona, envuelta con la clave local (Argon2id) y con el código de recuperación (HKDF).
- Espera al fallar como la lámina: cinco fallos sin esperar; al quinto, 30 s, y después el doble cada vez hasta
  5 min. También cambiar la clave, código nuevo, bloquear y desbloquear.
- Código de recuperación como la lámina: 120 bits en seis grupos de cuatro (24 signos de Crockford, sin I, L, O ni U;
  acepta minúsculas y guiones, y O vale 0 e I y L valen 1). Se confirma con los cuatro últimos (`confirm_tail`).
- Cifrar y descifrar un archivo o unos bytes con STREAM + AES-256-GCM. Cortado o alterado da `Damaged`, nunca basura,
  y nada a medias en el disco.

Pruebas en `tests/test_storage_vault.py`:
- RFC 9106 y RFC 5869, y el formato fijado con el azar fijado.
- El archivo cortado en cada byte y justo entre trozos, cada byte cambiado y trozos cambiados de sitio.
- Clave y código equivocados, la llave de otra persona y la llave dañada.

Falta, sin prisa: la puerta común de lectura y escritura, convertir los datos con copia comprobada (reanudable y con
vuelta atrás) y las bases (SQLCipher o en memoria, lo decide David).

### Decidido por David (26/12/2026): SQLCipher y Windows Hello

Las dos instaladas en este equipo. En `requirements.txt`, como opcionales y solo en Windows
(`; sys_platform == "win32"`), solo winrt, que la llave ya usa para Windows Hello. **`sqlcipher3-wheels==0.5.7` se
añadirá cuando lo use la puerta común de las bases**: hoy nadie la importa. Si faltan, PhootFlow arranca y funciona igual.

**Windows Hello** (`winrt-Windows.Security.Credentials` y `winrt-Windows.Storage.Streams`, MIT):
- En `storage/vault.py`: `add_hello`, `unlock_with_hello`, `remove_hello`.
- Hello no cifra, solo firma. Se firma un reto al azar con la clave RSA de Hello (RSASSA-PKCS1-v1_5, que da siempre la
  misma firma). La firma se comprueba con la clave pública guardada, y HKDF de esa firma envuelve la clave de datos.
- Si la clave de Hello cambia (otro equipo, otra cuenta de Windows), no abre, y la clave local sigue valiendo.
- Cerrar la ventana de Hello (`Cancelled`) no cuenta como fallo.
- Todo lo de Windows va por `vault.HELLO`, que las pruebas sustituyen. **Nunca se ha llamado al Hello de verdad**:
  saldría una ventana. Lo primero que hay que probar con David delante, cuando exista la pantalla, es esa llamada real
  (`WindowsHello.create`/`sign`).

**SQLCipher** (`sqlcipher3-wheels` 0.5.7, SQLCipher 4.12; para la fase de las bases):
- Con una clave equivocada escribe en stderr «hmac check failed for pgno=1» y dos líneas más. No sale la clave, pero
  se ve.
- Con `PRAGMA cipher_log_level = NONE` antes de `PRAGMA key` no escribe nada (comprobado aquí con datos inventados).
  Lo pondrá la puerta común en cada conexión.
- En el disco no queda nada en claro.

## 11. Hecho (26/12/2026): convertir una carpeta de datos y la vuelta atrás

`storage/vault_convert.py` está **apagado**: solo lo usan las pruebas, y nunca sobre los datos reales ni sobre
%APPDATA%\PhootFlow. Las fotos no se tocan.

`encrypt_folder(carpeta, llave)` y `decrypt_folder(carpeta, llave)` trabajan igual en los dos sentidos:
- **Primero, copia comprobada.** Todo se escribe convertido en `<carpeta>.cifrando` y se comprueba antes de tocar el
  original:
  - Los archivos se descifran otra vez, también lo que quedó en el disco, y se comparan con el original.
  - Las bases van con SQLCipher (`sqlcipher_export`, una clave por base sacada de la llave, `cipher_log_level = NONE`)
    y se comprueban con `integrity_check` y la huella de todo su contenido, `user_version` incluido.
- **Después, el cambio archivo a archivo.** El original pasa a `<carpeta>.antes`, en el mismo disco, y nunca se borra.
- **Diario con fsync por línea.** Un corte de luz copiando o cambiando se retoma volviendo a llamar: lo comprobado no
  se repite, y lo que cambió desde el corte se vuelve a copiar.
- **Disco lleno.** Se mira antes si caben dos veces los datos más un margen. Si aun así se llena a mitad, para con
  `NoSpace` sin perder nada.
- **Qué no se cifra.** `llave.json`, `intentos.json` y lo del equipo (`home.MACHINE`) se quedan como están.
- **Manifiesto.** `cifrado.json` lleva una huella HMAC por archivo (nunca el SHA-256 en claro). `verify()` dice lo que
  no se abre.
- **Vuelta atrás.** Un archivo alterado, o la llave de otra persona, la para sin cambiar nada.

Medido aquí con 625 MB inventados (100 × 5 MB, 2000 × 20 KB y una base de 87 MB):
- Cifrar: 56 s (≈ 91 s/GB). Comprobar: 3,5 s. Descifrar: 42 s (≈ 70 s/GB).
- Va despacio por el fsync de cada archivo y de cada línea del diario, más la lectura de comprobación: es lo que hace
  que un corte no pierda nada.
- Con los ~45 MB de datos que tiene hoy una persona, unos 4 s.

Pruebas en `tests/test_storage_vault_convert.py`: ida y vuelta, el código de recuperación, un corte copiando y otro
cambiando, un original cambiado tras un corte, disco lleno antes y a mitad, un archivo alterado, la llave de otra
persona y la llave cerrada.

Falta, sin prisa, antes de encenderlo:
- la puerta común de lectura y escritura, para que los módulos abran lo cifrado;
- `storage.vault.of(cfg)`, una sola llave por proceso, que pide la pantalla de dtf;
- la clave limitada para que lo que se exporta termine al bloquear (D-450);
- el orden de `app.main`: la llave antes del modo Nube y de los ajustes;
- «Empezar de nuevo y traer mi nube»;
- quitar `.antes` a la Papelera cuando la persona lo pida.

## 12. Hecho (26/12/2026): una sola llave y la puerta común, apagadas; piloto en el registro

**Una sola llave por proceso.** `storage.vault.of(cfg)` da la misma llave, abierta o cerrada, en todo el programa. La
persona es la dueña de la carpeta (`people.owner_of`) o, si no tiene, la activa. `lock_all()` las cierra todas.
La pantalla de dtf (`usuario_clave_ui.vault_of`) puede pasar a llamarla.

**La puerta común**, `storage/door.py`: `open`, `read_bytes`, `write_bytes`, `connect` y `Row(conn)`.
- **Apagada** (`ENABLED = False`, como hoy) es el `open`/`sqlite3.connect` de siempre: los mismos bytes y el mismo
  coste, porque solo mira un booleano (comprobado en la prueba).
- **Encendida y dentro de una carpeta cifrada** (la de `cifrado.json`):
  - Los archivos se descifran en memoria al leer y se cifran al cerrar, de una vez (temporal + `os.replace`).
  - Las bases se abren con SQLCipher y su clave.
  - Fuera de esa carpeta (fotos, entregas), todo como siempre. Con la llave cerrada, `Locked`.
- **Al pasar un módulo a la puerta**:
  - con una base, `row_factory = door.Row(conn)`;
  - los errores de SQLCipher son de `sqlcipher3.dbapi2`, no de `sqlite3`: quien atrape `sqlite3.IntegrityError`
    tendrá que mirar las dos;
  - los modos «r+»/«w+» no se admiten.

**Piloto**: `storage/registry.py` abre su base por la puerta. Con la puerta apagada es igual que antes. Encendida en la
prueba, un registro nuevo dentro de una carpeta cifrada se crea ya cifrado.

### Inventario: quién lee y escribe datos, por módulo (para hacerlo por tandas)

Cuenta, en cada archivo que saca su carpeta de los datos de la persona (`home.data`, %APPDATA%, `cfg_dir`), las
llamadas que abren algo. Es aproximado (no mira si cada `open` es de datos privados o de una foto), pero da el tamaño
de cada tanda. Hecho con un guion de búsqueda el 26/12/2026.

| Módulo | Archivos | sqlite3.connect | open( | json.load/dump | imágenes/np |
|---|---|---|---|---|---|
| storage | 17 | 8 | 32 | 26 | 13 |
| ai_system | 15 | 1 | 31 | 24 | 18 |
| graphics | 9 | 0 | 30 | 20 | 37 |
| library | 10 | 2 | 22 | 13 | 11 |
| forms | 12 | 0 | 26 | 18 | 20 |
| engine | 1 | 0 | 25 | 9 | 13 |
| collab | 9 | 1 | 15 | 12 | 9 |
| fashion | 6 | 0 | 16 | 7 | 11 |
| flow | 7 | 0 | 12 | 10 | 32 |
| academy | 3 | 0 | 11 | 9 | 2 |
| engraving | 7 | 0 | 10 | 8 | 18 |
| edits | 5 | 0 | 10 | 7 | 14 |
| product | 5 | 0 | 10 | 7 | 4 |
| tattoo | 4 | 0 | 11 | 6 | 7 |
| studio | 5 | 0 | 9 | 7 | 13 |
| team | 3 | 0 | 8 | 8 | 12 |
| draw | 2 | 0 | 9 | 7 | 5 |
| workspace_context | 3 | 0 | 8 | 8 | 3 |
| camera | 1 | 0 | 8 | 7 | 0 |
| live | 7 | 0 | 9 | 6 | 7 |
| references | 3 | 0 | 9 | 5 | 6 |
| scan | 3 | 1 | 9 | 0 | 3 |
| drive | 1 | 0 | 8 | 5 | 0 |
| production | 1 | 0 | 10 | 3 | 9 |
| app | 3 | 0 | 9 | 3 | 26 |
| vector | 6 | 0 | 7 | 5 | 5 |
| packs | 3 | 0 | 6 | 6 | 26 |
| events | 4 | 0 | 6 | 5 | 3 |
| render3d | 3 | 0 | 7 | 4 | 2 |
| people | 1 | 0 | 6 | 4 | 1 |
| history | 1 | 1 | 4 | 1 | 0 |
| sports | 5 | 0 | 5 | 5 | 9 |
| body3d | 2 | 0 | 6 | 3 | 0 |
| dtf | 2 | 0 | 6 | 3 | 6 |
| work | 1 | 0 | 4 | 4 | 10 |
| entity_hub | 1 | 0 | 4 | 4 | 12 |
| event | 2 | 0 | 5 | 2 | 4 |
| lens | 1 | 0 | 5 | 2 | 0 |
| license | 1 | 0 | 4 | 3 | 0 |
| ai | 2 | 0 | 5 | 1 | 4 |
| insights | 1 | 0 | 4 | 2 | 0 |
| session | 1 | 0 | 3 | 3 | 0 |
| errores | 1 | 0 | 5 | 1 | 0 |
| protection | 2 | 0 | 3 | 3 | 3 |
| signage | 3 | 0 | 4 | 2 | 6 |
| workspaces | 1 | 0 | 3 | 3 | 4 |
| shell | 2 | 0 | 3 | 2 | 5 |
| ai_core | 2 | 0 | 4 | 1 | 1 |
| celebration | 3 | 0 | 3 | 2 | 5 |
| cuenta | 1 | 0 | 2 | 2 | 0 |
| entrada | 3 | 0 | 2 | 2 | 2 |
| gpu | 1 | 0 | 2 | 2 | 0 |
| luts | 1 | 0 | 3 | 1 | 1 |
| scene | 1 | 0 | 3 | 1 | 1 |
| styles | 1 | 0 | 2 | 2 | 2 |
| illustration | 2 | 0 | 2 | 2 | 5 |
| portrait | 3 | 0 | 2 | 2 | 4 |
| print3d | 2 | 0 | 2 | 2 | 3 |
| realestate | 3 | 0 | 2 | 2 | 6 |
| brand_studio | 2 | 0 | 2 | 1 | 7 |
| jewelry | 2 | 0 | 2 | 1 | 3 |
| mascots | 1 | 0 | 1 | 1 | 0 |
| usuario | 1 | 0 | 2 | 0 | 0 |
| nightlife | 3 | 0 | 2 | 0 | 4 |
| aislar | 1 | 0 | 1 | 0 | 0 |
| dcp | 1 | 0 | 1 | 0 | 0 |
| proposals | 1 | 0 | 1 | 0 | 0 |
| recent | 1 | 0 | 1 | 0 | 2 |
| tablet | 1 | 0 | 1 | 0 | 0 |
| visor | 1 | 0 | 1 | 0 | 0 |
| brand | 1 | 0 | 0 | 0 | 7 |
| champions | 1 | 0 | 0 | 0 | 2 |
| first | 2 | 0 | 0 | 0 | 2 |
| group | 1 | 0 | 0 | 0 | 1 |
| module | 1 | 0 | 0 | 0 | 1 |
| render | 1 | 0 | 0 | 0 | 2 |
| sculpt | 1 | 0 | 0 | 0 | 2 |
| share | 1 | 0 | 0 | 0 | 1 |
| shortcuts | 1 | 0 | 0 | 0 | 1 |
| vectorize | 1 | 0 | 0 | 0 | 5 |
| workspace | 1 | 0 | 0 | 0 | 2 |
| brand_core | 2 | 0 | 0 | 0 | 8 |
| food | 1 | 0 | 0 | 0 | 4 |
| **Total** | 241 | 14 | 506 | 327 | 477 |

Bases (sqlite3.connect) por archivo:
- `ai_system/store.py` (1)
- `collab/store.py` (1)
- `history/store.py` (1)
- `library/catalog.py` (2)
- `recent_works.py` (1)
- `scan/colmap.py` (1)
- `storage/backup_state.py` (1)
- `storage/door.py` (1)
- `storage/mirror.py` (5)
- `storage/people.py` (1)
- `storage/sync.py` (1)
- `storage/vault_convert.py` (4)

Tandas propuestas:
1. **Las bases y lo más delicado**: colaboración (`collab/store.py`), historial, LIBRARY (`library/catalog.py`), la cola
   y el espejo (`storage/sync.py`, `storage/mirror.py`), las caras (`people.py`, `personas/conocidas.json`) y
   `ai_system/store.py`.
2. **Proyectos** por el cargador común de cada módulo: `workspaces/project_store.py` (todos los espacios a la vez),
   `flow_store`, `graphics_engine.load`/`save`, `vector_model`, `fashion_doc`, `tattoo/store`.
3. **El resto** de ajustes y cachés (academy, draw, references, workspace_context, insights, protección).
4. **Junto a las fotos** (`.phootflow` de las sesiones), ya en la fase de las fotos.

## 13. Hecho (26/12/2026): la clave se pide al abrir, aunque todavía no se cifre nada

Petición de David: PhootFlow pide usuario y clave cada vez que se abre, sin esperar al cifrado. Pedir la clave y cifrar son
ahora dos cosas separadas. El cifrado sigue apagado (`storage.vault.ENABLED = False`) hasta que David lo active delante, con
copia comprobada (D-450).

En `usuario_clave_ui.py`, que ya llama `app.main` antes del Shell, también al abrir un archivo con doble clic:
- **`ready(cfg)`**: hay que pedirla si la carpeta de la persona tiene `llave.json`. Ya no depende de `ENABLED`.
- **`due(cfg)`**: hay que crearla si no hay clave, la cuenta está configurada y hay sesión en este equipo. Solo mira lo
  guardado, así que vale sin conexión. Es lo que pasa la primera vez que alguien entra con su cuenta en un PC, y la
  siguiente apertura de quien ya tenía sesión de antes.
  - Clave de 6 letras o números o más y código de recuperación obligatorio (lámina Desbloqueo).
  - Cerrar la ventana = no se entra. «Salir de mi cuenta» (y luego la entrada de siempre) y «Tengo una clave de licencia»
    dejan salir de ahí: un fallo del servidor no deja a nadie fuera (D-448).
- **Cada apertura**: quién eres (o la lista de personas con clave) y la clave. Fallos con espera, como antes. Sin internet,
  igual.
- **«Otra persona…»**: entra con su cuenta en el navegador, en una carpeta de paso. Su sesión pasa a su carpeta y PhootFlow
  se abre otra vez, donde crea su clave. La de quien estaba no se toca.
- **«He olvidado mi clave»**: vale el código, como antes. También «Entrar con mi cuenta en el navegador»:
  - si entra la dueña de la clave, `Vault.reset()` aparta la vieja (`llave.olvidada-<fecha>.json`, nunca se borra) y crea
    otra;
  - solo mientras no haya nada cifrado (`can_reset`: sin `cifrado.json`), porque la clave de datos nueva será otra. Con el
    trabajo cifrado, solo el código.
- **El programa nunca ve la contraseña de la cuenta**: siempre en el navegador.
- **Textos honestos**:
  - Mientras no se cifre (`sealed` False), la página de crear dice: «Por ahora la clave solo impide abrir PhootFlow en
    este equipo: quien mire tus archivos desde Windows los puede ver.»
  - Ni el código ni la clave olvidada dicen que nadie pueda abrir el trabajo, y no se usa «cifrado» ni «protegido».
- **La llave de datos que se crea ya** (`Vault.create`) es la que cifrará después: encender el cifrado no pedirá otra clave.
- **Sin cuenta configurada y sin clave, todo como antes** (la licencia por clave, también).
- **«Bloquear»** del menú del usuario sale para quien tiene clave.

Pruebas en `tests/test_usuario_clave.py` (28, con el servidor de cuentas falso y carpetas temporales): crearla al entrar,
cerrar y volver a abrir (la pide), clave mal y esperas, olvidada con el código y con la cuenta, otra cuenta, con todo
cifrado, dos personas, sin conexión, doble clic, licencia por clave, salir de la cuenta y sin cuenta.

**Qué queda para encender el cifrado**:
1. La pantalla de activarlo en Ajustes, con David delante: copia comprobada y `vault_convert.encrypt_folder` sobre la carpeta
   de la persona.
2. Pasar los módulos a la puerta común por tandas (§12): primero las bases y las caras.
3. El orden de `app.main`: hoy `user_settings`, `mirror.apply_pending` y la licencia van antes de la clave. Con datos
   cifrados tienen que ir después, o leer por la puerta con la llave ya abierta.
4. La clave limitada para que lo exportado termine al bloquear (D-450).
5. «Empezar de nuevo y traer mi nube»: lo que no se abre se aparta.
6. Quitar `.antes` y `llave.olvidada-*` a la Papelera cuando la persona lo pida.
7. Al encender: `ENABLED = True`, y revisar las dos pruebas que vigilan que está apagado.

## 14. Hecho (26/12/2026): la clave recordada (D-464)

Sustituye a «pedirla en cada apertura» del §13. Escrita bien una vez, este equipo la recuerda y PhootFlow entra solo,
con un aviso que no bloquea: «Has entrado como Ana · este equipo recuerda tu clave hasta el 10 de enero», con «Bloquear».

- **Dónde**: `storage/vault.py`, `Vault.remember` / `unlock_remembered` / `forget` / `remembered_until` /
  `remember_days`. Lo recordado va en `<carpeta de la persona>/llave_recordada.bin`, cifrado con DPAPI del usuario de
  Windows (`storage.secrets.SecretFile`, entropía propia). Nunca en claro. Si DPAPI falla, no se recuerda: se pide siempre.
- **Qué se recuerda: la propia clave de datos (DEK)**. Con el cifrado puesto (`ENABLED`), lo recordado abre los datos
  sin escribir nada. **Consecuencia: quien entre en la misma cuenta de Windows, en esos días, entra en PhootFlow y ve
  los datos descifrados.** La protección durante esos días es la de la cuenta de Windows (su contraseña o Hello).
  Fuera de esos días, o copiados los archivos a otro equipo u otro usuario de Windows, no se abre nada: DPAPI no se
  descifra allí.
- **Plazo**: Ajustes › Cuenta y licencia › «Pedir la clave»: siempre · cada 7 · **15 (por defecto)** · 30 días. Se cuenta
  desde la última vez que se escribió la clave; cambiar la opción no alarga el plazo, y «Siempre» olvida ya.
  El plazo se guarda en `llave.json` (`remember_days`).
- **Se pide siempre, aunque no toque**:
  - tras «Bloquear» (y olvida lo recordado);
  - al salir de la cuenta o si la sesión se cerró desde la web: el estado `SIGNED_OUT` o `REVOKED` olvida (`Lock.gone`,
    desde `usuario_ui.show_snapshot` y en cada `check`);
  - al cambiar de persona (la otra persona siempre escribe la suya);
  - si cambian la llave o la contraseña: la huella es persona + fecha de la llave + sal de la contraseña, y `reset`
    olvida;
  - si el reloj del PC vuelve atrás: anterior a la última apertura vista (`seen`) o al momento de recordarla;
  - si lo recordado no se puede leer.
- **Más de una persona en el equipo** (`storage.people`): no se recuerda nunca y la clave se pide en cada apertura, porque
  comparten la sesión de Windows. Ajustes lo dice en una frase y desactiva la opción.
- **Windows bloqueado (D-450)**: con la clave recordada y en plazo, bloquear Windows ya no la pide al volver. Para
  desbloquear ya se ha escrito la de Windows, y al abrir PhootFlow entraría solo igual: pedirla sería incoherente.
  Sin recordar (varias personas, «Siempre», caducada), se pide como antes.
  El tiempo sin usar el equipo (Ajustes, apagado de fábrica) la sigue pidiendo y no olvida lo recordado. Escrita otra
  vez, el plazo vuelve a contar.
- **Pruebas**:
  - `tests/test_storage_vault.py` `Remembered`, con reloj de mentira y sin esperar: 15 días, opciones, reloj atrás,
    contraseña, otra persona, reset, ilegible, sin DPAPI, y que la DEK no está en claro en el archivo;
  - `tests/test_usuario_clave.py` `WithAccount.test_remembered_*`, `test_signed_out_*`, `test_two_people_*`,
    `test_windows_lock_and_bloquear` y `test_settings_row`.
