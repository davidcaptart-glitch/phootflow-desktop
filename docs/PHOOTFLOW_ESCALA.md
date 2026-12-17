# PHOOTFLOW · Arquitectura escalable (de pocos usuarios a miles a la vez)

**Estado:** decisiones **ES-01…ES-22 aprobadas por David el 17/12/2026**, todas con la recomendación de §7; en el
registro como **D-49…D-70**. Sigue siendo solo documento: no autoriza código, migraciones, despliegues ni cambios en
Supabase (ni en el panel, ni en la migración 003, ni en la tabla `ajustes`); el gasto de PITR (ES-12) y de la prueba
de carga (ES-13) se pregunta a David con su precio antes de hacerlo.
**Fecha:** 17/12/2026. **Encargo:** sesión coordinadora, a petición de David («pocos usuarios activos al principio,
pero con potencial para miles trabajando a la vez»).
**Parte de** los principios que David ya aprobó (idea base, cuatro capas, tres etapas y siete reglas) y de lo
decidido en D-01…D-48 (`docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`). La regla 0 de David (17/12/2026: PhootFlow Cloud no aloja archivos de clientes) se aplica en toda esta versión.
Las decisiones de este estudio están en §7 con el prefijo **ES-** y en el registro como D-49…D-70.

## 0. Resumen para David

**Regla 0 (David, 17/12/2026): PhootFlow Cloud no aloja los diseños ni las imágenes de los clientes, tampoco sus
derivados** (vistas, renditions con marca de agua, miniaturas). Solo guarda datos de coordinación: cuentas,
organizaciones, permisos, versiones como metadatos y huellas, reservas, actividad, comentarios y anotaciones. Los
bytes están siempre donde elige el cliente: su PC, su NAS o servidor, Drive, OneDrive, Dropbox o su propio S3/R2
o compatible. Esta versión del estudio la aplica a todo (§3); la revisión de lo aprobado que choca está en §5.3.

- **La nube de PhootFlow casi no trabaja.** Con 5.000 personas a la vez, el plano de control (inicios de sesión,
  latidos de reservas, listados, avisos, galerías) se queda en unas **160 peticiones por segundo de media y 600 en
  ráfaga**: cabe en un solo Postgres mediano. Cuesta **≈ 25 $/mes al arrancar, ≈ 130 $ con 100 profesionales,
  ≈ 370 $ con 2.000 y ≈ 4.100 $ con 30.000** (§3.5): menos de 0,20 $ por profesional y mes desde la etapa 2.
- **Lo que crece de verdad son los bytes, y ahora los paga cada cliente en su almacenamiento**: una galería de
  boda vista por 150 invitados son ≈ 9 GB de descargas; un fotógrafo con cuatro eventos al mes, ≈ 45 GB de salida y
  ≈ 56 GB guardados. Lo que eso le cuesta según dónde lo tenga está en §3.6.
- **La pieza nueva es quién firma los enlaces** sin que PhootFlow Cloud tenga las credenciales del almacenamiento
  del cliente (§3.2): el **programa del dueño** (por defecto), el **servidor de la empresa** (D-45) o una
  **credencial delegada, mínima y revocable** que el cliente da a la nube (opcional). Con el PC del dueño apagado,
  lo ya publicado sigue funcionando hasta que caducan sus enlaces (hasta 7 días en S3/R2; sin caducidad en un enlace
  abierto de Drive); lo nuevo espera a que vuelva a encenderse (§3.4).
- **Lo aprobado que choca con la regla 0**: D-03 («Storage privado solo con renditions»), K1/K2 del roadmap de
  COLLABORATION (bucket de renditions nuestro) y la parte de renditions de D-21. Propuesta en ES-15…ES-17. También
  cambia el nivel «seguro» de la PDM: sin almacén nuestro, solo es seguro si firma el servidor de la empresa o una
  credencial delegada (ES-18).
- **Lo que se rompe primero** no es Postgres: en la etapa 1, los límites de Auth por IP de una oficina y que los
  enlaces dependan de un PC encendido; en la 2, las conexiones de Realtime y las tablas que solo crecen; en la 3,
  un único proyecto para todos (§4).
- **Lo ya diseñado cumple casi todo**: URLs firmadas, reglas en SQL, idempotencia por `peticion_id`, avisos que solo
  avisan. Falta sobre todo **`organizacion_id` en todas las tablas**, **cuotas por organización**, **latido por
  dispositivo** y que nadie mueva ni relea bytes al confirmar una versión (§5).
- **Ampliación futura, no ahora**: un almacenamiento de PhootFlow opcional y de pago, como un proveedor más (§8).
- **Etapa 0, hoy: coste fijo 0 $** (comprobado sin tocar nada: proyecto `phootflow` en el plan **gratuito**, Fráncfort,
  solo la función `licencias`). Se queda así mientras seamos pocos; se pasa a **Pro (≈ 25 $/mes)** con el **primer
  cliente que paga** o antes de abrir la colaboración a gente de fuera, porque el plan gratuito **se pausa tras una
  semana sin actividad** y **no tiene copias de seguridad** (y ahí vive la clave que firma las licencias). Límites y
  cifras de cambio en §1.6 (ES-22).
- **Antes de abrir la nube**: prueba de carga con 1.000 usuarios sintéticos en un proyecto de ensayo con k6 y
  monitorización con alertas (§6).

## 1. Modelo de carga

### 1.1 Quién usa la nube y cómo

| Tipo | Qué hace en la nube | Cliente |
|---|---|---|
| **Profesional con licencia** | Inicia sesión, renueva el token, pide su licencia, reserva y confirma archivos de equipo, recibe avisos, registra lo que comparte (las vistas y entregas las sube a **su** almacenamiento, regla 0) | PhootFlow de escritorio (pesado en local, D-01) |
| **Colaborador con cuenta** sin licencia (community manager, cliente de empresa) | Ve, comenta y aprueba en el visor | Web o PWA |
| **Invitado sin cuenta** (los novios, sus familias, un club) | Abre una galería, elige, comenta, descarga | Portal web (D-18), enlace de COLLABORATION (D-48) |

Todo lo pesado (revelar RAW, IA, exportar, la marca de agua de D-07) ocurre en el PC del profesional. La nube solo
coordina: los archivos están siempre en el almacenamiento que elige el cliente (regla 0, §3).

### 1.2 Tamaños reales de PhootFlow (de las mediciones y planes del proyecto)

| Dato | Cifra | Fuente |
|---|---|---|
| Análisis de Events | 0,84 s/foto; `analisis.json` 8,9 MB para 2.000 fotos (≈ 4,5 KB/foto → ≈ 45 MB con 10.000) | `tools/bench_sesion.py`, fila E1 de `docs/hoja_de_ruta/modulos_pendientes.md` |
| Reanudar una sesión de 2.000 | 7 s, pico de memoria 2 GB | Ídem |
| LIBRARY con 10.000 fotos | Lectura ≈ 6–9 s en el hilo, abrir la sesión ≈ 0,9 s; caché de módulos 0,04 s | `tools/bench_library.py`, CLAUDE.md §LIBRARY |
| Empezar a revisar una sesión ya analizada desde la nube | ≈ 200 MB (≈ 50 MB análisis y revisión + ≈ 150 MB de miniaturas de 320 px a ≈ 15 KB) | `plan_almacenamiento_S4.md` §11 |
| Vistas de 1600 px | ≈ 250 KB/foto → 2,5 GB por 10.000 | Ídem |
| RAW Sony | ≈ 25 MB/foto → **250 GB** por 10.000 | Ídem |
| Entregas JPG | ≈ 3 MB/foto | Ídem |
| Sesión máxima | 10.000 fotos | Encargo y E1 |

Las cifras de previas y del análisis por foto de S4 son estimadas por su sesión; las de E1 están medidas.

### 1.3 Supuestos de uso (para dimensionar; se corrigen con datos reales en la etapa 1)

| Supuesto | Valor | Por qué |
|---|---|---|
| Activos al día / cuentas | 40 % | Herramienta de trabajo diario |
| Simultáneos en la hora punta / cuentas | 15 % | Jornada laboral concentrada en una zona horaria |
| Eventos con galería por profesional y mes | 4 (sesión típica de 2.000 fotos, 600 entregadas) | Fotógrafo de eventos |
| Invitados por galería | 150 | Boda media |
| Visita de un invitado | 150 vistas (≈ 37 MB) + 400 miniaturas (≈ 6 MB) + descargas medias (10 % descarga 50 entregas de 3 MB → ≈ 15 MB) ≈ **60 MB** | §1.2 |
| Descarga completa de la entrega por el cliente | 600 × 3 MB ≈ 1,8 GB por evento | §1.2 |
| Salida por profesional y mes | 4 × (150 × 60 MB + 1,8 GB) ≈ **43 GB** (se usa 45 GB) | Cálculo |
| Almacenado por profesional (galerías vivas 6 meses, sin RAW) | 24 eventos × (2.000 vistas y miniaturas ≈ 0,53 GB + 600 entregas ≈ 1,8 GB) ≈ **56 GB** | Cálculo; D-21 propone caducidad + 30 días |
| Reservas de archivos de equipo | La mitad de los simultáneos con 2 reservas abiertas | Diseño, Flow, Vector; Events no reserva (trabaja en local) |
| Documentos de equipo (PDM) | ≈ 5 GB por organización, versiones incluidas | `.pfvector`, `.pfflow`, diseños: pocos MB cada uno |

### 1.4 Usuarios por etapa

| | Etapa 0 (hoy, §1.6) | Etapa 1 | Etapa 2 | Etapa 3 |
|---|---|---|---|---|
| Profesionales con cuenta | pocos (David y primeros usuarios), sin cobrar | 0–100 | 100–2.000 | 2.000–30.000 |
| Simultáneos en hora punta (cuentas) | ≤ 5 | ≤ 25 | ≤ 400 | **≥ 5.000** («miles a la vez») |
| Visitas de invitados al mes | 0 (aún sin portal) | ≤ 60.000 | ≤ 1,2 M | ≤ 18 M |
| Invitados a la vez en un pico (galería publicada el lunes) | 0 | ≤ 100 | ≤ 1.500 | ≤ 20.000 |

### 1.5 Peticiones por segundo del plano de control

Frecuencia por cliente con cuenta abierto (escritorio o web):

| Tipo | Frecuencia | Nota |
|---|---|---|
| Inicio de sesión + `registrar_dispositivo` + token de licencia + listados iniciales | 1 vez al día (≈ 13 peticiones en total; el listado inicial de un Workspace de 10.000 archivos son 10 páginas de 1.000) | Pico de la mañana: el 30 % de los activos del día en 15 min |
| Renovar el access token | 1/h (caducidad por defecto de Supabase Auth: ver §2.4) | 0,00028/s por cliente |
| Token de licencia (`license.watch`) | 1 cada 6 h | Despreciable |
| Latido de reservas (D-46) | 1/min **por reserva** como está escrito; 1/min **por dispositivo** con ES-03 | Media: 1 por usuario y minuto (escrito) o 0,5 (ES-03) |
| Listado incremental (`archivos desde`, `actividad desde_seq`) | Al recibir un aviso + 1 cada 5 min de respaldo | ≈ 0,3/min |
| Acciones (pedir, confirmar, comentar, aprobar, compartir) | 1 cada 5 min | ≈ 0,2/min |
| Firmar subidas | 1 llamada por lote de 100 archivos | Los bytes no pasan por la función |
| Conexiones Realtime | 1,3 por cliente abierto (escritorio + alguna pestaña) | Un mensaje recibido por minuto de media |
| Invitado en una galería | ≈ 5 llamadas por visita (lista + URLs firmadas por páginas de 100) | Los bytes, del almacenamiento del cliente |

Resultado (media en la hora punta / ráfaga de la mañana o de una galería publicada):

| | Etapa 1 (25) | Etapa 2 (400) | Etapa 3 (5.000) |
|---|---|---|---|
| Latidos (escrito / ES-03) | 0,4 / 0,2 rps | 7 / 3,5 rps | 83 / 42 rps |
| Renovación de tokens | 0,01 rps | 0,1 rps | 1,4 rps |
| Listados + acciones | 0,2 rps | 3,5 rps | 42 rps |
| Galerías (invitados) | 0,2 rps (ráfaga 2) | 3 rps (ráfaga 25) | 30 rps (ráfaga 330) |
| **Total funciones, media** | **≈ 1 rps** | **≈ 14 rps** | **≈ 160 rps** |
| **Ráfaga** (mañana + galería viral) | ≈ 5 rps | ≈ 60 rps | ≈ 600 rps |
| Consultas a Postgres (≈ 4 por llamada) | ≈ 4 qps | ≈ 60 qps | ≈ 650 qps (ráfaga 2.500) |
| Conexiones Realtime a la vez | ≈ 35 | ≈ 520 | ≈ 6.500 (los invitados **sin** Realtime) |
| Invocaciones de funciones al mes (22 días × 8 h de punta + resto a un 20 %) | ≈ 0,05 M | ≈ 0,7 M | ≈ 8–10 M |

Bytes (lo que crece de verdad). **Con la regla 0 no pasan por PhootFlow Cloud**: los guarda y los sirve el
almacenamiento de cada cliente (§3.6); a la nube solo le llega la salida de la API (§3.5):

| | Etapa 1 | Etapa 2 | Etapa 3 |
|---|---|---|---|
| Salida al mes (galerías y entregas, 45 GB/profesional) | ≤ 4,5 TB | ≤ 90 TB | ≤ 1,35 PB |
| Almacenado (56 GB/profesional, sin RAW) | ≤ 5,6 TB | ≤ 112 TB | ≤ 1,7 PB |
| Subidas (entrada, gratis en todos los proveedores revisados) | ≈ 1,5 TB/mes | ≈ 30 TB/mes | ≈ 450 TB/mes |
| Si se guardaran los RAW (50 GB por evento de 2.000 fotos) | +2,4 TB por profesional y año | — | — |

**Lectura:** el plano de control de la etapa 3 equivale a un servicio pequeño; la salida de bytes equivale a un
CDN mediano, repartido entre los almacenamientos de los clientes. Una sesión abierta en modo «nube con caché» (S4 §11) son 200 MB para empezar y 2,5 GB si se miran
todas las vistas: tráfico de la propia cuenta, que también cuenta como salida si el almacén la cobra.

### 1.6 Etapa 0 (hoy): sin servidor y con coste fijo cero

Decisión de David (17/12/2026): «por el momento vamos a ser pocos usuarios… no quiero pagar un servidor para
alojarlo todo. De momento vamos sin servidor, como está funcionando ahora. Pero hay que prever escalarlo». La etapa 0
es **lo de hoy**: el escritorio hace todo el trabajo y los archivos están en el PC o el Drive de cada uno (S4); la
nube solo valida licencias. Las etapas 1–3 son el plan de crecimiento y no cambian.

**Estado comprobado el 17/12/2026, solo leyendo, sin tocar nada** (conector de Supabase: lista de proyectos,
organización y funciones):

| Dato | Valor |
|---|---|
| Plan de la organización | **Free** (`tier_free`) |
| Proyecto de PhootFlow | `phootflow`, región **eu-central-1 (Fráncfort)**, activo, Postgres 17 |
| Funciones | Una: `licencias` (versión 4, sin verificación JWT: la protege su propio token) |
| Otros proyectos de la organización | 5 de otros trabajos, todos **pausados**. El plan gratuito permite **2 proyectos activos** por organización y los pausados no cuentan: hoy queda **un hueco** (p. ej. para el proyecto de ensayo de §6, encendido solo para la prueba) |

**Límites del plan gratuito** (https://supabase.com/pricing, https://supabase.com/docs/guides/platform/billing-on-supabase,
https://supabase.com/docs/guides/platform/billing-faq; consultados el 17/12/2026):

| Límite Free | Cifra | Qué consume PhootFlow en la etapa 0 |
|---|---|---|
| Base de datos | 500 MB por proyecto, CPU compartida y 500 MB de RAM | Licencias, equipos, catálogo: unos pocos MB |
| Salida (egress) | 5 GB/mes (+ 5 GB desde caché) | Respuestas de `licencias`: KB al día |
| Usuarios activos al mes (Auth) | 50.000 | Aún sin Auth (licencias por clave) |
| Invocaciones de Edge Functions | 500.000/mes; 150 s como máximo por petición | `license.watch` cada 6 h + arranques: ≈ 5 al día por PC → **≈ 150 al mes por PC**: caben ≈ 3.000 PCs |
| Realtime | 200 conexiones a la vez, 2 M mensajes/mes | No se usa |
| Storage | 1 GB, 50 MB por archivo | No se usa (regla 0) |
| Registros | 1 día | — |
| **Copias de seguridad automáticas** | **No incluidas** | **Riesgo**: la tabla `ajustes` guarda la clave que firma todas las licencias |
| **Pausa por inactividad** | **Tras 1 semana sin actividad** («Free projects are paused after 1 week of inactivity»); qué cuenta como actividad, qué devuelve la API pausada y hasta cuándo se puede restaurar: **NO VERIFICADO** | **Riesgo**: si ningún PhootFlow valida en una semana (vacaciones con pocos usuarios), se pausa; los tokens aguantan 7 días sin conexión y luego los PCs no podrían renovar hasta reactivarlo a mano |
| Al pasar una cuota | Aviso; si sigue, «service restrictions»: pausar el proyecto, base de datos de solo lectura, respuestas 402. Hay un periodo de gracia de duración **NO VERIFICADA**; se levanta al empezar el ciclo siguiente o al pasar a Pro | — |

**Web estática gratuita** (página de PhootFlow, descargas, más adelante el portal de galerías, que es código sin
datos):

| Opción | Límites gratuitos | Para qué |
|---|---|---|
| **Cloudflare Pages** | 500 compilaciones al mes, 20.000 archivos por sitio, 25 MiB por archivo, 100 dominios propios por proyecto; los archivos estáticos son «free and unlimited» (cifra de ancho de banda de Pages: NO VERIFICADO); si se usan Pages Functions, cuentan en el límite de Workers Free: **100.000 peticiones al día** | **Recomendada**: web y portal estático; el portal llama a las funciones de Supabase, no a Workers. https://developers.cloudflare.com/pages/platform/limits/ · https://developers.cloudflare.com/workers/platform/pricing/ |
| GitHub Pages | 1 GB por sitio, 100 GB/mes de ancho de banda (límite blando), 10 compilaciones por hora; **no permite** usarlo para un negocio en línea o un SaaS | Solo la página del repositorio o documentación; **no** para el portal. https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits |

**Cuándo pasar a Pro (25 $/mes; los 10 $ de créditos cubren un Micro, así que el total es ≈ 25 $):** lo que llegue
antes de esto:

| Disparador | Cifra | Por qué |
|---|---|---|
| **Primer cliente que paga** (licencias vendidas con Stripe) | 1 | Un cliente que paga no puede quedarse sin licencia por una pausa, y la clave de firma no puede vivir sin copias. **Es el disparador realista** |
| Se abre la colaboración o el portal de galerías a gente de fuera | Antes del primer invitado | Comentarios y aprobaciones de clientes no pueden depender de la pausa ni quedarse sin copias; y PITR (100 $) antes del trabajo en equipo (ES-12) |
| Funciones | > 400.000 invocaciones/mes (80 % de 500.000) | ≈ 2.500 PCs solo con licencias; con colaboración, ≈ 800 profesionales (≈ 0,05 M/mes por cada 100, etapa 1 de §1.5): antes saltan otros disparadores |
| Salida de la API | > 4 GB/mes | Con galerías: cada visita de invitado ≈ 180 KB de listas → ≈ 25.000 visitas al mes (≈ 40 profesionales con 4 bodas) |
| Realtime | > 150 conexiones a la vez | ≈ 110 clientes abiertos a la vez |
| Base de datos | > 400 MB | Actividad y versiones de la colaboración (≈ 1 KB por fila): ≈ 400.000 filas |
| Necesitar más de 2 proyectos activos | Ensayo + producción + otro trabajo de David | El plan gratuito permite 2 activos por organización |

Mientras tanto, sin pagar (todo opcional, ninguna acción ahora):
- **Copia de la clave de firma fuera de Supabase**, guardada por David (p. ej. en `%APPDATA%\PhootFlow\admin.env`, que
  ya existe y no va al repositorio, o en su gestor de contraseñas). Es la única pieza que no se puede rehacer: sin
  ella, todas las licencias emitidas dejan de validar. Hacerlo **sin borrar ni cambiar** la tabla `ajustes`.
- **Exportación periódica** de las tablas de licencias (`pg_dump` o el CSV del panel) mientras no haya copias.
- **Evitar la pausa**: el propio uso de PhootFlow (validaciones cada 6 h) la evita en cuanto hay usuarios a diario;
  si hace falta antes, una llamada programada semanal desde fuera (p. ej. GitHub Actions, que ya se usa para el
  build). Que esa llamada cuente como actividad: **NO VERIFICADO**; probarlo antes de fiarse.
- Tener ya escrito (sin hacer) el cambio a Pro: es un clic en el panel y no cambia URLs, claves ni código.

Coste fijo de la etapa 0: **0 $** (Supabase Free + Cloudflare Pages Free + GitHub Actions del repositorio público).

## 2. Límites de Supabase comprobados

Leído el **17/12/2026** solo en `supabase.com/docs` y `supabase.com/pricing`. Lo que no aparece en una página
oficial va como **NO VERIFICADO**. Las cifras cambian: se vuelven a comprobar antes de abrir la nube.

### 2.1 Planes y compute

| Dato | Cifra | URL |
|---|---|---|
| Pro | Desde 25 $/mes, con 10 $/mes de créditos de compute (cubren un Micro) | https://supabase.com/pricing · https://supabase.com/docs/guides/platform/billing-on-supabase |
| Team | Desde 599 $/mes | https://supabase.com/pricing |
| Facturación | Por organización de Supabase; cada proyecto suma su compute | https://supabase.com/docs/guides/platform/billing-on-supabase |
| Tope de gasto | Activado por defecto en Pro; al pasar una cuota **se impide seguir usando** ese concepto hasta el siguiente ciclo (incluida la salida de Storage). No cubre compute, réplicas, IOPS extra, IPv4, *log drains* ni PITR | https://supabase.com/docs/guides/platform/cost-control |
| Disco | 8 GB incluidos, luego 0,125 $/GB (gp3); 3.000 IOPS y 125 MB/s incluidos | https://supabase.com/docs/guides/platform/compute-and-disk |
| Copias | Diarias: Pro 7 días, Team 14; PITR 100 $/mes por 7 días | https://supabase.com/pricing |
| SLA de disponibilidad | Solo Enterprise | https://supabase.com/pricing |

Compute (https://supabase.com/docs/guides/platform/compute-and-disk):

| Tamaño | CPU | RAM | ≈ $/mes | Conexiones directas | Clientes del *pooler* |
|---|---|---|---|---|---|
| Micro | compartida | 1 GB | 10 | 60 | 200 |
| Small | compartida | 2 GB | 15 | 90 | 400 |
| Medium | compartida | 4 GB | 60 | 120 | 600 |
| Large | 2 vCPU | 8 GB | 110 | 160 | 800 |
| XL | 4 vCPU | 16 GB | 210 | 240 | 1.000 |
| 2XL | 8 vCPU | 32 GB | 410 | 380 | 1.500 |
| 4XL | 16 vCPU | 64 GB | 960 | 480 | 3.000 |
| 8XL | 32 vCPU | 128 GB | 1.870 | 490 | 6.000 |
| 16XL | 64 vCPU | 256 GB | 3.730 | 500 | 12.000 |

24XL y 48XL aparecen solo en la tabla de disco: CPU, RAM y precio **NO VERIFICADO**.

### 2.2 Conexiones y *pooler* (Supavisor y PgBouncer dedicado)

| Dato | Cifra | URL |
|---|---|---|
| Puertos | 5432 = directa o *pooler* compartido en modo sesión; 6543 = modo transacción (para *serverless*) | https://supabase.com/docs/guides/database/connecting-to-postgres |
| *Pooler* compartido | Solo IPv4; sin sentencias preparadas en modo transacción | Ídem |
| *Pooler* dedicado | Desde Pro, PgBouncer, solo modo transacción, con sentencias preparadas (≥ 1.21) | Ídem |
| Tamaño del *pool* | Ajustable; directas + los dos *poolers* por debajo de `max_connections` | https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits |
| Valor por defecto del *pool* | **NO VERIFICADO** | — |

Consecuencia: las funciones hablan con Postgres por PostgREST (`rpc`) o por el puerto 6543, nunca abren una conexión
directa por petición. Con eso, el límite de conexiones no es el que se rompe (§4).

### 2.3 Realtime

| Dato | Free | Pro / Team | URL |
|---|---|---|---|
| Conexiones a la vez (límite duro) | 200 | **10.000** | https://supabase.com/docs/guides/realtime/limits |
| Mensajes por segundo | 100 | 2.500 | Ídem |
| Uniones a canal por segundo | 100 | 2.500 | Ídem |
| Canales por conexión | 100 | 100 | Ídem |
| Carga de Broadcast / Postgres Changes | 256 KB / 1.024 KB | 3.000 KB / 1.024 KB | Ídem |
| Cómo se cuentan | Postgres Changes: un mensaje por cambio **y por cliente que escucha**; Broadcast: uno enviado + uno por suscriptor | | https://supabase.com/docs/guides/platform/manage-your-usage/realtime-messages |
| Incluido y precio | 5 M mensajes, luego 2,50 $/millón | | Ídem |
| Conexiones pico incluidas | 500, luego 10 $ por cada 1.000 | | https://supabase.com/docs/guides/platform/manage-your-usage/realtime-peak-connections |
| Rendimiento máximo de Postgres Changes | **NO VERIFICADO** (no se publica) | | — |

### 2.4 Auth

| Dato | Cifra | URL |
|---|---|---|
| MAU incluidos | Pro y Team 100.000; luego 0,00325 $/MAU (cuenta quien inicia sesión o renueva) | https://supabase.com/docs/guides/platform/manage-your-usage/monthly-active-users |
| Correo integrado | 2 correos por hora (de ahí ID-12: SMTP propio) | https://supabase.com/docs/guides/auth/rate-limits |
| `/token` (renovar incluido) | 150 cada 5 min **por IP**, ráfagas de 30 | Ídem |
| Registro, enlace mágico, OTP, recuperar | 30 cada 5 min por IP | Ídem |
| Caducidad por defecto del access token | **NO VERIFICADO** en esta lectura (se usa 1 h para el modelo de carga; comprobar en I1) | — |

### 2.5 Storage

Con la regla 0, Supabase Storage solo guardaría la foto de perfil y el logo de la organización (§3.7, ES-20) y,
si un día se hace, nada de la ampliación §8 (que va en R2 aparte). Se deja la tabla como referencia.

| Dato | Cifra | URL |
|---|---|---|
| Tamaño máximo de archivo | Free 50 MB; Pro y Team hasta 500 GB (ajuste global, por defecto **NO VERIFICADO**) | https://supabase.com/docs/guides/storage/uploads/file-limits |
| Subida reanudable (TUS) | Bloques de 6 MB; recomendada por encima de 6 MB; la URL vale 24 h; host directo `<proyecto>.storage.supabase.co` | https://supabase.com/docs/guides/storage/uploads/resumable-uploads |
| Protocolo S3 | Multipart y URLs prefirmadas (SigV4); sin versionado, sin Object Lock; fase (alfa/beta/GA) **NO VERIFICADO** | https://supabase.com/docs/guides/storage/s3/compatibility |
| Suma SHA-256 al subir (para R-05) | **NO VERIFICADO** | — |
| Smart CDN | Desde Pro; invalida en ≤ 60 s; **cada token firmado es una entrada de caché distinta**; caducar un token no vacía la caché | https://supabase.com/docs/guides/storage/cdn/smart-cdn |
| Almacenado | 100 GB incluidos en Pro, luego 0,0213 $/GB-mes | https://supabase.com/docs/guides/platform/manage-your-usage/storage-size |
| Salida | Pro: 250 GB sin caché + 250 GB desde caché; luego **0,09 $/GB** sin caché y **0,03 $/GB** desde caché (cuenta base de datos, Auth, Storage, funciones y Realtime) | https://supabase.com/docs/guides/platform/manage-your-usage/egress |
| Transformaciones de imagen | 100 imágenes de origen, luego 5 $ por 1.000 (no hacen falta: las vistas las hace el escritorio, D-07) | https://supabase.com/docs/guides/platform/manage-your-usage/storage-image-transformations |

### 2.6 Edge Functions

| Dato | Cifra | URL |
|---|---|---|
| Memoria | 256 MB | https://supabase.com/docs/guides/functions/limits |
| CPU por petición | 2 s (sin contar la espera de E/S) | Ídem |
| Duración máxima | Free 150 s, Pro 400 s; sin respuesta en 150 s → 504 | Ídem |
| Tamaño | 20 MB empaquetada con la CLI | Ídem |
| Invocaciones | Pro 2 M incluidas, luego 2 $/millón (OPTIONS no cuenta) | https://supabase.com/docs/guides/platform/manage-your-usage/edge-function-invocations |

Consecuencia: nada que lea un archivo grande, comprima o haga hash de un original cabe en una función (R-04, R-05).

### 2.7 Réplicas de lectura y colas

| Dato | Cifra | URL |
|---|---|---|
| Réplicas | Pro, Team y Enterprise; AWS; compute ≥ Small; Postgres 15+ | https://supabase.com/docs/guides/platform/read-replicas/getting-started |
| Cuántas | Hasta 2 por debajo de XL, hasta 5 desde XL | Ídem |
| Coste | Mismo compute que el primario, por horas; disco × 1,25; **fuera del tope de gasto** y sin créditos | https://supabase.com/docs/guides/platform/manage-your-usage/read-replicas |
| Qué usa la réplica | Solo los GET de la Data API (PostgREST); Auth, Storage y Realtime no | Ídem |
| Regiones de réplica | **NO VERIFICADO** | — |
| Queues (pgmq) | Sobre `pgmq`; entrega garantizada y «exactamente una vez» dentro de la ventana de visibilidad | https://supabase.com/docs/guides/queues |
| Queues: fase, límites, precio | **NO VERIFICADO** | — |

### 2.8 Observabilidad y regiones

| Dato | Cifra | URL |
|---|---|---|
| Retención de registros | Pro 7 días, Team 28, Enterprise 90 | https://supabase.com/pricing |
| Métricas (Prometheus) | `https://<ref>.supabase.co/customer/v1/privileged/metrics`, en **beta**; raspado cada minuto | https://supabase.com/docs/guides/telemetry/metrics |
| Regiones en la UE | eu-central-1 Frankfurt (la general de Europa), eu-west-1 Irlanda, eu-west-3 París, eu-north-1 Estocolmo («la región no prueba cumplimiento normativo») | https://supabase.com/docs/guides/platform/regions |

## 3. Archivos en el almacenamiento del cliente (capa 3) y coste

### 3.1 Qué guarda cada sitio con la regla 0

| Dato | PhootFlow Cloud | Almacenamiento del cliente |
|---|---|---|
| Cuentas, dispositivos, organizaciones, miembros, permisos, invitaciones | Sí | — |
| Archivo lógico (`file_ref`), versiones (SHA-256, tamaño, autor, padre), reservas, generación | Sí (metadatos y huellas) | — |
| Dónde está cada versión (`ubicaciones`: proveedor, cuenta del cliente, clave u id) | Sí, **sin credenciales** | — |
| Shares: lista explícita de versiones, permisos, caducidad, contraseña (huella) | Sí | — |
| Comentarios, anotaciones (coordenadas), selecciones, aprobaciones, actividad | Sí | — |
| Enlaces firmados ya emitidos (cadenas con caducidad, de lectura) | Sí, como dato del Share (§3.2) | — |
| Originales, documentos de trabajo, versiones | **Nunca** | Sí |
| Vistas, miniaturas, renditions con marca de agua (D-07), entregas | **Nunca** | Sí (las fabrica el escritorio y las sube allí) |
| Logo de la organización y foto de perfil | Opcional, §3.7 | O en su almacenamiento |

La regla 0 **no quita** la condición de encargado del tratamiento (RGPD): Cloud sigue guardando correos de
invitados, nombres de archivo, comentarios y actividad de los clientes de los fotógrafos. Sí la reduce mucho: no hay
fotos de personas, ni de menores, ni datos biométricos en nuestros servidores.

### 3.2 Quién firma los enlaces (sin que Cloud guarde las credenciales del cliente)

Tres «firmantes» posibles; cada almacenamiento conectado a un Workspace o a un Share declara cuál usa
(`almacenamientos.firmante`). Las credenciales del proveedor viven siempre en el firmante, nunca en Cloud salvo en
el caso C, que es opcional, limitado y revocable por el cliente.

| | **A · El programa del dueño** (por defecto) | **B · El servidor de la empresa** (D-45) | **C · Credencial delegada** (opcional) |
|---|---|---|---|
| Dónde están las credenciales | En su PC, cifradas con DPAPI (D-06) | En el servidor de la oficina | En Cloud, cifradas, **solo** de lectura y solo del prefijo de PhootFlow, que el cliente crea y puede revocar sin hablar con nosotros |
| Cómo se dan los enlaces | Al publicar un Share, el escritorio firma cada objeto (S3/R2/MinIO: URL prefirmada; Drive/OneDrive/Dropbox: enlace del proveedor) y manda **las cadenas** a Cloud; los renueva antes de que caduquen mientras está encendido | El servidor firma al momento, cuando Cloud o el portal se lo pide (o publica como en A) | La función de Cloud firma al momento con la credencial (firmar SigV4 es un cálculo local: no llama al proveedor ni mueve bytes) |
| Subidas de la PDM (nivel «seguro», CO-07) | No: cada miembro necesitaría permiso de escritura directo → «con detección» | **Sí**: solo el servidor firma subidas a la zona de espera | **Sí**, si la credencial delegada también puede escribir en la zona de espera (escritura acotada al prefijo `espera/`) |
| Con el PC del dueño apagado | Lo publicado sigue hasta que caducan los enlaces; lo nuevo, la renovación y la revocación en el proveedor esperan (§3.4) | Igual que encendido (el servidor está siempre) | Igual que encendido |
| Revocar | Cloud deja de dar el enlace al momento; el enlace ya entregado vive hasta su caducidad (S3/R2) o hasta que el programa quite el permiso (Drive/OneDrive/Dropbox) | Ídem, y el servidor puede cortar ya | Ídem; y el cliente revoca la credencial en su proveedor cuando quiera |
| Para quién | Fotógrafo autónomo | Empresas con servidor | Quien quiere enlaces que no dependan de su PC y no tiene servidor |
| ¿Rompe la regla 0? | No | No | No (no hay bytes), pero sí guarda un secreto del cliente: por eso es **opcional y con su sí explícito** (ES-19) |

Variantes de C que no guardan un secreto de larga vida, a preferir donde existan:
- **AWS**: el cliente crea un rol con permiso de solo lectura sobre su prefijo y confía en la cuenta de PhootFlow
  con un `ExternalId`; la función pide credenciales temporales (`AssumeRole`) y firma con ellas. Revocar = borrar
  la confianza del rol. Las URLs firmadas así **dejan de valer cuando caducan esas credenciales** (§3.3).
- **Cloudflare R2**: credenciales temporales y acotadas (§3.3) que el **programa del dueño** emite y entrega a
  Cloud de vez en cuando, en lugar de una clave fija.
- **Drive/OneDrive/Dropbox**: el equivalente sería guardar en Cloud el permiso OAuth del cliente; **no se
  recomienda** (da acceso a todo lo que creó la app, D-05) — para ellos, A o B.

Reglas comunes:
- Los enlaces se firman **por lotes** (un Share de 2.000 vistas = una operación del firmante, no 2.000 llamadas).
- **Un enlace por objeto y Share, compartido por todos los invitados** del Share (no uno por invitado): así la
  caché del navegador y del CDN del cliente sirve (§2.5: cada token distinto es otra entrada de caché) y el número
  de enlaces no crece con los invitados. La marca por invitado (K5) exige un objeto por invitado: solo en el perfil
  «máximo» y avisando del coste (R-16).
- Cloud **nunca** pide los bytes ni hace de intermediario (regla 2): el navegador del invitado los pide al
  almacenamiento del cliente.
- El portal (código nuestro, sin datos) muestra las imágenes con `<img>` desde la URL del cliente: no necesita CORS
  para verlas; sí lo necesitaría para leer píxeles (no hace falta: las anotaciones son coordenadas).
- Los enlaces firmados que guarda Cloud son de **solo lectura** y con caducidad; se guardan cifrados en reposo y
  nunca se escriben en registros.

### 3.3 Caducidad y límites de los enlaces de cada proveedor

Comprobado el 17/12/2026 en la documentación oficial de cada proveedor. «NO VERIFICADO» = no está en la
documentación oficial; no se deduce.

| Proveedor | Enlace de lectura | Caducidad máxima | Revocar antes | URL |
|---|---|---|---|---|
| **Amazon S3** (y compatibles con SigV4) | URL prefirmada | **7 días** con SigV4 (SDK o CLI); con credenciales temporales, **caduca cuando caducan ellas** | Borrar o desactivar la credencial que firmó; `s3:signatureAge` en la política del bucket. Una descarga empezada antes de caducar termina, pero no se reanuda | https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html |
| **AWS STS AssumeRole** (variante de C) | Credenciales temporales para firmar | Sesión de **15 min a 12 h** (el máximo lo fija el rol, de 1 a 12 h); **1 h** si se encadenan roles. Las URLs firmadas con ellas no duran más | Quitar la confianza del rol; políticas de sesión que solo pueden reducir permisos | https://docs.aws.amazon.com/STS/latest/APIReference/API_AssumeRole.html |
| **Cloudflare R2** | URL prefirmada (SigV4, solo en `<cuenta>.r2.cloudflarestorage.com`, §3.8) | 7 días (SigV4) | Credenciales temporales de **hasta 7 días**, de un solo bucket, limitadas a prefijos u objetos y a `object-read-only` / `object-read-write` o a acciones concretas; nunca más que el token del que salen | https://developers.cloudflare.com/r2/api/s3/temporary-credentials/ |
| **MinIO** (servidor de la empresa, NAS) | `mc share download` / SigV4 | Por defecto 168 h (7 días); el máximo propio **NO VERIFICADO** en su página (el de 7 días es el de SigV4) | Como S3 | https://docs.min.io/enterprise/aistor-object-store/reference/cli/mc-share/mc-share-download/ |
| **Google Drive** | Permiso «cualquiera con el enlace» (`anyone`) o por persona (`user`/`group`) | `expirationTime` **solo** en permisos de persona o grupo, como mucho 1 año; **un enlace «cualquiera con el enlace» no caduca**. URL de descarga directa con caducidad: **NO VERIFICADO** (`webContentLink` no caduca por tiempo) | Quitar el permiso (lo hace quien tiene la cuenta: el programa del dueño o el servidor) | https://developers.google.com/workspace/drive/api/reference/rest/v3/permissions · https://developers.google.com/workspace/drive/api/guides/manage-sharing |
| **OneDrive** (Graph) | `createLink` (`view`, `anonymous`) o `@microsoft.graph.downloadUrl` | `createLink`: no caduca salvo política del administrador; `expirationDateTime` existe pero **qué cuentas lo admiten: NO VERIFICADO**. `downloadUrl`: **≈ 1 h** («puede caducar en minutos»), sin autenticación | Borrar el enlace; quitar permisos **no** invalida al momento una `downloadUrl` ya dada | https://learn.microsoft.com/en-us/graph/api/driveitem-createlink?view=graph-rest-1.0 · https://learn.microsoft.com/en-us/graph/api/resources/driveitem?view=graph-rest-1.0 |
| **Dropbox** | Enlace compartido o `get_temporary_link` | Enlace compartido: **sin caducidad** por defecto; `expires` no lo pueden poner las cuentas gratuitas (qué planes sí: **NO VERIFICADO**). Enlace temporal: **4 h** | Borrar el enlace compartido | https://github.com/dropbox/dropbox-api-spec/blob/master/shared_links.stone · https://github.com/dropbox/dropbox-api-spec/blob/master/files.stone |
| **Supabase Storage** (solo logos, fotos de perfil y la ampliación §8) | `createSignedUrl` | `expiresIn` en segundos; **máximo NO VERIFICADO** | — | https://supabase.com/docs/reference/javascript/storage-from-createsignedurl |

Lo que sale de esta tabla:
- **S3, R2 y MinIO** son los únicos con enlaces de caducidad real y corta: la galería caduca de verdad. Con el
  firmante A, una galería vive como mucho **7 días sin que el PC del dueño se encienda**; con la variante AssumeRole
  de C, los enlaces duran **12 h como mucho**: C tiene que firmar al momento (cada vez que el portal pide una página),
  no por adelantado.
- **Drive y Dropbox**: el enlace público **no caduca**; la caducidad del Share la cumple quien quita el permiso (el
  programa del dueño o el servidor), como ya dice S4 §12. Revocar exige ese programa encendido. Son la opción
  «siempre disponible aunque el PC esté apagado», con menos control.
- **OneDrive**: `downloadUrl` caduca en ≈ 1 h → sirve con B o C (firma al momento), no con A. Con A, `createLink`
  como Drive.
- **Drive para galerías grandes**: la cuota de la API es de 1 TiB de salida al día por proyecto (aún no aplicada) y
  200 unidades por descarga (https://developers.google.com/workspace/drive/api/guides/limits). El bloqueo de un
  archivo público por demasiadas descargas («download quota exceeded») lo citan foros y herramientas, pero **no está
  en la documentación oficial: NO VERIFICADO**. Hay que probarlo antes de recomendar Drive para galerías de 150
  invitados.

### 3.4 Si el PC del dueño está apagado (firmante A)

| Situación | Qué pasa | Cómo se mitiga |
|---|---|---|
| Galería ya publicada, enlaces S3/R2 vigentes | Funciona | El programa firma con la caducidad máxima del proveedor (7 días) y renueva cada día que está encendido; los enlaces se entregan en el portal solo mientras el Share está vivo |
| Galería publicada, enlaces caducados (PC apagado > 7 días) | El portal muestra «Galería en pausa: el fotógrafo debe abrir PhootFlow» y Cloud le avisa por correo | B o C para quien no quiere depender del PC; o Drive/Dropbox con enlaces sin caducidad (menos control) |
| Revocar o caducar un Share | Cloud deja de entregar los enlaces al momento (el portal ya no los recibe); el enlace que un invitado ya copió sigue valiendo hasta su caducidad (S3/R2: ≤ 7 días) o hasta que el programa quite el permiso en Drive/OneDrive/Dropbox | Caducidad corta en los perfiles de protección altos; B o C cortan antes |
| Subir una galería nueva, una versión nueva, cambiar permisos en el proveedor | Espera al PC | Es lo esperable: lo nuevo sale de ese PC |
| PDM: confirmar una versión | Lo hace quien edita (su programa sube a su ubicación); el dueño no hace falta en B y C | En A solo hay nivel «con detección» |
| Solo PC o NAS sin servidor, sin nube | Los invitados no pueden ver nada con el PC apagado; no hay forma de servirlo sin que Cloud haga de intermediario (prohibido) | PhootFlow propone publicar las copias del Share en la nube del cliente (modo «la nube solo para compartir» de S4 §12) |

### 3.5 Coste del plano de control (lo único que paga PhootFlow)

| Concepto | Etapa 0 (hoy, §1.6) | Arranque (10) | Etapa 1 (100) | Etapa 2 (2.000) | Etapa 3 (30.000) |
|---|---|---|---|---|---|
| Plan | **Free 0 $** | Pro 25 $ | Pro 25 $ | Pro 25 $ | Team 599 $ |
| Compute (− 10 $ de créditos) | Compartido: 0 $ | Micro: 0 $ | Small: 5 $ | Large: 100 $ + 1 réplica 110 $ | 4XL: 950 $ + 2 réplicas 1.920 $ |
| PITR (7 días) | — | — | 100 $ | 100 $ | 100 $ |
| Realtime (pico y mensajes por encima de lo incluido) | — | 0 $ | 0 $ | ≈ 20 $ | ≈ 200 $ |
| Funciones (≈ 0,05 / 0,7 / 10 M invocaciones) | 0 $ (≈ 150 al mes por PC) | 0 $ | 0 $ | 0 $ | ≈ 16 $ |
| Salida de la API (respuestas JSON; listas de galería con sus enlaces ≈ 30 KB por página) | 0 $ | 0 $ | 0 $ | ≈ 0 $ (≈ 200 GB, dentro de los 250) | ≈ 250 $ (≈ 3 TB) |
| MAU (profesionales + colaboradores; invitados no cuentan, D-30) | — | 0 $ | 0 $ | 0 $ | 0 $ (≈ 60.000 < 100.000) |
| Logos y fotos de perfil (§3.7; ≤ 1 MB) | — | 0 $ | 0 $ | 0 $ | ≈ 5 $ |
| **Total al mes** | **0 $** | **≈ 25 $** | **≈ 130 $** | **≈ 355–370 $** | **≈ 4.050–4.100 $** |
| Por profesional | 0 $ | 2,5 $ | 1,3 $ | 0,18 $ | 0,14 $ |

Precios de §2. Cuentas: compute de §2.1 menos los 10 $ de créditos; salida de la API = (GB − 250) × 0,09 $;
funciones = (M − 2) × 2 $. Antes de la regla 0 el estudio daba ≈ 250 $ / 2.800 $ / 40.000 $ con las galerías en R2
nuestro: la diferencia (≈ 95 % del coste) pasa a cada cliente, repartida entre su almacenamiento y su salida.

### 3.6 Qué le cuesta al cliente cada opción (orientación)

Profesional típico de §1.3: ≈ 56 GB guardados (galerías vivas 6 meses, sin RAW) y ≈ 45 GB de salida al mes.

Para orientar al cliente, no son precios nuestros. Precios oficiales consultados el 17/12/2026; los de consumo
están en §3.8.

| Dónde lo tiene el cliente | Al mes, profesional típico | Qué incluye y qué no | Fuente |
|---|---|---|---|
| **Su PC o NAS, sin nube** | 0 $ más su equipo y su conexión | Los invitados solo ven con el PC o el NAS encendido y accesible; sin servidor no hay firmante para ellos (§3.4). Con un NAS que haga de servidor (MinIO, D-45) es el firmante B | — |
| **Google One** (Drive) | 100 GB: 1,99 €/mes (no llega para 56 GB + crecimiento con holgura); **2 TB: 9,99 €/mes** | Salida sin coste aparte; enlaces sin caducidad; cuotas de descarga públicas sin cifras oficiales (§3.3) | https://one.google.com/about/plans?hl=es |
| **Microsoft 365** (OneDrive) | Básico 100 GB: 2 €/mes; **Personal (1 TB): 10 €/mes** (99 €/año) | Ídem; `downloadUrl` de 1 h útil con firmante B o C | https://www.microsoft.com/es-es/microsoft-365/basic · https://www.microsoft.com/es-es/microsoft-365/buy/compare-all-microsoft-365-products |
| **Dropbox** Plus 2 TB | 9,99 €/mes (7,99 € en facturación anual; a qué facturación va cada cifra: NO VERIFICADO) | Caducidad de enlaces solo en planes de pago | https://www.dropbox.com/es_ES/plans |
| **Cloudflare R2 propio** | 56 GB × 0,0185 $ ≈ **1,04 $** + operaciones (≈ 0,05 $) | **Salida gratis**; enlaces de 7 días; 10 GB gratis al mes | §3.8 |
| **Amazon S3 propio** (Fráncfort) | 56 GB × 0,0245 $ ≈ 1,37 $ + salida: 45 GB caben en los **100 GB gratis al mes** de salida a Internet de AWS; por encima, 0,09 $/GB | Una agencia con 10 profesionales (450 GB) pagaría ≈ 31 $/mes de salida | §3.8 |
| **Backblaze B2** | 56 GB ≈ 0,39 $ (6,95 $/TB) | Salida gratis hasta 3 × lo guardado | §3.8 |
| **Servidor de la empresa** (D-45) | El de su servidor y su conexión de subida | La conexión de subida de la oficina limita cuántos invitados a la vez (150 invitados × 60 MB en una tarde = 9 GB) | — |

Lectura: para un fotógrafo con galerías, **R2 propio** es lo más barato y el único con caducidad real sin coste de
salida; **Drive/OneDrive/Dropbox de 1–2 TB** son lo más sencillo (10 €/mes, sin claves ni consola) a cambio de
enlaces sin caducidad y cuotas de descarga sin cifras oficiales. PhootFlow debería ofrecer en la ayuda de «Conectar
almacenamiento» esta misma tabla, con la fecha de consulta.

### 3.7 Lo que sí podría alojar PhootFlow sin romper la regla 0

| Qué | Recomendación | Por qué |
|---|---|---|
| **Foto de perfil** de la cuenta | **Sí**, opcional, ≤ 512 px y ≤ 1 MB, bucket privado con URL firmada (ya diseñado: `foto_subir`, 15 API §3) | Es un dato de la cuenta de nuestro usuario, no un archivo de su cliente; la ve gente de varias organizaciones |
| **Logo de la organización** (el que se ve en el portal y en las invitaciones) | **Sí**, ≤ 1 MB, SVG saneado o PNG | El portal y los correos deben verse aunque el almacenamiento del cliente falle o el PC esté apagado; es la marca del profesional, no material de su cliente |
| Paleta, tipografías y resto de la marca | No: están en la marca del cliente (BRAND STUDIO), que es un archivo suyo | Regla 0 |
| Miniaturas «para que el portal cargue rápido» | **No** | Es un derivado de una foto de un cliente: justo lo que la regla 0 excluye |
| Fondos, plantillas o recursos del portal que pone PhootFlow | Sí: son nuestros, no del cliente | — |

### 3.8 Precios de referencia de almacenes y CDN

Precios leídos el **17/12/2026**, en dólares, sin impuestos. Sirven para la orientación al cliente (§3.6) y para la
ampliación (§8); los de AWS salen de su *Price List API* oficial con la fecha de cada archivo.

| Proveedor | Almacenado | Salida a Internet | Operaciones | URL (fecha del dato) |
|---|---|---|---|---|
| **Supabase Storage** (Pro) | 100 GB incluidos, luego 0,0213 $/GB-mes | 250 + 250 GB incluidos; luego 0,09 $/GB sin caché, 0,03 $/GB desde caché | Incluidas | §2.5 |
| **Cloudflare R2** Standard | **0,0185 $/GB-mes desde el 1/1/2027** (hoy 0,015); 10 GB gratis | **Gratis** | Clase A 4,50 $/M; clase B 0,36 $/M | https://developers.cloudflare.com/r2/pricing/ (modificada 15/12/2026) · cambio: https://developers.cloudflare.com/changelog/post/2026-12-08-r2-pricing-update/ |
| R2 Infrequent Access | 0,01 $/GB-mes, 30 días mínimo | Gratis + 0,01 $/GB al recuperar | A 9 $/M; B 0,90 $/M | Ídem |
| **Amazon S3** Frankfurt | 0,0245 $/GB-mes (primeros 50 TB), 0,0235 (450 TB), 0,0225 (> 500 TB) | 0,09 $/GB (10 TB), 0,085 (40 TB), 0,07 (100 TB), 0,05 (> 150 TB); 100 GB/mes gratis; **a CloudFront, 0** | PUT 0,0054 $/1.000; GET 0,00043 $/1.000 | API `AmazonS3/current/eu-central-1` (14/12/2026), `AWSDataTransfer` (16/12/2026); https://aws.amazon.com/s3/pricing/ |
| S3 Glacier Deep Archive | 0,0018 $/GB-mes (180 días mínimo); recuperar 0,005–0,024 $/GB y horas de espera | — | PUT 0,06 $/1.000 | API `AmazonS3GlacierDeepArchive` (10/12/2026) |
| **CloudFront** pago por uso, Europa | — | 1 TB/mes gratis; 0,085 $/GB (9 TB), 0,080 (40 TB), 0,060 (100 TB), 0,040 (350 TB), 0,030 (524 TB), 0,025 (4 PB) | HTTPS 0,012 $/10.000 (10 M gratis) | https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/ · API `AmazonCloudFront` (19/10/2026) |
| CloudFront tarifa plana (por distribución, sin cargos por exceso) | Créditos S3: 50 GB (Pro), 1 TB (Business), 5 TB (Premium) | Pro 15 $/mes y Business 200 $/mes: 50 TB; Premium 1.000 $/mes: 50 TB (ampliable: 2.250 $ = 125 TB) | 10 M / 125 M / 500 M peticiones | https://aws.amazon.com/cloudfront/pricing/ · API `CloudFrontPlans` (11/09/2026) |
| Cloudflare CDN (planes) | — | Free 0 $, Pro 20–25 $/mes, Business 200–250 $/mes; **la página no publica cargo por GB** (gratis por GB: **NO VERIFICADO**). Las condiciones piden servicios de pago (R2, Images, Stream) para servir «archivos grandes» fuera de Enterprise | — | https://www.cloudflare.com/plans/network-cdn/ · https://www.cloudflare.com/service-specific-terms-application-services/ |
| Backblaze B2 (comparación) | 6,95 $/TB-mes | Gratis hasta 3 × lo almacenado, luego 0,01 $/GB; región UE **NO VERIFICADO** | Gratis salvo clase D | https://www.backblaze.com/cloud-storage/pricing |
| Bunny (comparación) | Storage 0,01 $/GB (una región) | CDN Europa 0,01 $/GB; red Volume 0,005 $/GB (≤ 500 TB) | — | https://bunny.net/pricing/ · https://bunny.net/pricing/storage/ |

Datos técnicos que cambian el diseño:
- **R2**: URLs prefirmadas para GET/PUT, de 1 s a 7 días, **solo** en el dominio `<cuenta>.r2.cloudflarestorage.com`
  (no con dominio propio); jurisdicción `eu` garantizada (`<cuenta>.eu.r2.cloudflarestorage.com`); objetos hasta
  5 TiB, multipart de hasta 10.000 partes de 5 MiB–5 GiB; 1 escritura por segundo a la misma clave
  (https://developers.cloudflare.com/r2/api/s3/presigned-urls/, https://developers.cloudflare.com/r2/reference/data-location/,
  https://developers.cloudflare.com/r2/platform/limits/). Suma SHA-256 en la subida: **NO VERIFICADO**.
- **Smart CDN de Supabase**: cada token firmado es otra entrada de caché (§2.5). Si cada invitado recibe su propia
  URL firmada, la caché no ayuda: la salida se cobra como «sin caché» (0,09 $/GB). Para aprovecharla hay que
  repartir **la misma** URL firmada a todos los invitados de un Share (válida hasta que caduque el Share).
- Precio de Cloudflare Workers (para validar un token propio delante de R2 con dominio propio): **NO VERIFICADO**,
  no se consultó. No hace falta para empezar: con salida gratis, las URLs prefirmadas directas a R2 bastan.

## 4. Dónde se rompe primero cada etapa y qué se cambia entonces

### 4.0 Etapa 0 (hoy): se rompe por la pausa o por perder la clave, no por carga

La carga de hoy (licencias) usa menos del 1 % de cada cuota gratuita. Lo que puede fallar: la **pausa tras una
semana sin actividad** y que **no hay copias** de la clave de firma de `ajustes`. Se pasa a Pro con el primer
cliente que paga o antes de abrir la colaboración a gente de fuera (§1.6, ES-22).

### 4.1 Etapa 1 (0–100): se rompen los casos raros, no el servidor

| Qué se rompe primero | Cuándo | Qué se cambia |
|---|---|---|
| **Galerías que dependen de un PC apagado** (firmante A con enlaces de 7 días) | Un fotógrafo de vacaciones con una galería viva | Aviso al portal y al fotógrafo (§3.4); ofrecer B o C; renovar a diario cuando está encendido |
| **Límite de Auth por IP**: registro y enlace mágico 30/5 min, `/token` 150/5 min | Una oficina de 30+ personas detrás de una IP entrando a la vez | El escritorio inicia sesión una vez y renueva; comprobar en I1 si se suben en el panel (**NO VERIFICADO**); L1 lo prueba |
| **Correo de Auth** integrado: 2 por hora | Con la primera invitación | SMTP propio (ya aprobado: ID-12 / D-33) |
| **Ver qué pasó**: registros de 7 días en Pro | Primera incidencia de un cliente | Métricas al Grafana propio desde el día 1; registros estructurados por `organizacion_id` |
| **Perder datos de coordinación** (reservas, versiones, comentarios): copias diarias sin PITR | En cuanto la PDM y las revisiones de clientes vivan en Cloud | PITR (100 $/mes) antes de abrirlas (ES-12) |
| **Almacenamientos del cliente que no responden** (credenciales caducadas, Drive lleno, cuota de descargas de Drive) | Desde el primer cliente con Drive | Estado del almacenamiento visible (`almacenamientos.estado`), aviso al dueño, reintentos en la cola; nunca un intermediario nuestro |
| Plano de control | No se rompe: ≈ 1 rps de media | Micro o Small |

### 4.2 Etapa 2 (100–2.000): crecen las tablas y las conexiones

| Qué se rompe primero | Cuándo | Qué se cambia |
|---|---|---|
| **Conexiones Realtime pico** > 500 incluidas | ≈ 400 a la vez | Se paga (10 $/1.000); una conexión por cliente con varios canales |
| **Tablas que solo crecen** (`actividad`, `versiones`, `ubicaciones`, enlaces firmados de los Shares) y **hinchazón de `reservas`** | Millones de filas; 7 escrituras/s sobre la misma tabla | Latido por dispositivo (R-06), particionar `actividad` por mes (R-03), índices parciales (R-07), borrar los enlaces caducados con la cola |
| **Memoria de Postgres** | Acierto de caché < 99 % | Subir de compute (Medium → Large) |
| **Lecturas** (listados de Library y Workspaces, listas de galería) | CPU > 60 % por lecturas | Réplica de lectura para los GET de PostgREST (listados por RLS, 16 modelo §7) |
| **Renovar enlaces de miles de Shares** | Picos de trabajo de los firmantes A cada mañana | Renovar solo los Shares vivos y con visitas recientes; lotes por la cola |
| **Trabajos en segundo plano** (caducidades, limpieza, avisos por correo, comprobación de almacenamientos) | Cuando dejan de caber en el minuto del cron | Colas (`pgmq`) + `pg_cron` + funciones; cada trabajo idempotente y < 400 s (§2.6) |

### 4.3 Etapa 3 (miles a la vez): un solo proyecto deja de bastar

| Qué se rompe primero | Cuándo | Qué se cambia |
|---|---|---|
| **Realtime: 10.000 conexiones** por proyecto (límite duro en Pro y Team) y 2.500 mensajes/s | ≈ 7.000–8.000 clientes abiertos a la vez | Enterprise, o repartir organizaciones en **celdas** (proyectos de datos), cada una con su Realtime. Como Realtime solo avisa (regla 5), un cliente sin aviso sigue con el respaldo de 5 min |
| **Vecinos ruidosos** | Una organización supera, p. ej., el 20 % de la carga | Esa organización a su celda (proyecto dedicado o su servidor, D-45): mismas migraciones; el directorio central dice dónde vive (ES-06). Posible por la regla 1 |
| **Una sola región** | Clientes fuera de Europa | Celda en otra región; identidad y licencias siguen centrales (ID-18) |
| **Salida de la API** (listas de galería con miles de enlaces) | ≈ 3 TB/mes | Paginación, compresión, enlaces solo de la página visible |
| **El proyecto central** (IDENTITY, LICENSING, directorio) | Muy tarde: 60.000 MAU caben en los 100.000 incluidos | Más compute; nada estructural |
| **Soporte**: SLA solo en Enterprise | Cuando las empresas lo pidan | Enterprise para esas celdas, o su servidor |

Lo que **no** se rompe en ninguna etapa: el *pooler* (las funciones van por PostgREST o el puerto 6543), los bytes
(no son nuestros) y el cálculo pesado (en el escritorio, D-09).

## 5. Revisión de lo ya diseñado contra las siete reglas

Reglas: (1) `organizacion_id` e ids estables en todo; (2) el servidor nunca mueve los bytes, solo firma enlaces;
(3) funciones sin estado y reglas en SQL; (4) operaciones idempotentes y cola de sincronización; (5) los avisos en
vivo solo avisan; (6) cuotas y límites por organización desde el primer día; (7) prueba de carga y monitorización
antes de abrir la nube. No edito esos documentos: son de sus sesiones. Cada fila dice a quién le toca.

### 5.1 Lo que ya cumple (no hay que tocarlo)

- **Regla 2:** las subidas de la PDM van a una URL firmada de la zona de espera y la lectura es `archivo_leer` → URL
  firmada de 5 min (16 API §5); las vistas de invitados, URL firmada corta (STORAGE §2.4); la foto de perfil,
  `foto_subir` → URL firmada (15 API §3).
- **Regla 3:** reglas que no pueden fallar en funciones SQL (`colaboracion.*`, `identidad.activa`,
  `dispositivo_valido`), índice único `reservas_una_viva`, fencing con `generacion` (16 modelo §5–6); servicio en
  TypeScript/Deno sin estado (D-44).
- **Regla 4:** `peticion_id` en todo lo que cambia (16 API §1), check-in en dos pasos y reintento idempotente (16
  PDM §3.3), `operaciones_checkin.id` = `peticion_id`, cola local en `colab.db` (16 PDM §7), `SyncManager` con
  reintentos (S4), `contrataciones_ref_idx` único por `(origen, ref_proveedor)` (003).
- **Regla 5:** «Realtime/SSE como aviso para refrescar; nunca autorizan ni sustituyen al estado real» (16 decisiones,
  CO-16) y canal `ws:<id>` «solo hay novedades» (16 API §6).
- **Regla 1, en parte:** UUID para todo (`gen_random_uuid()`), `file_ref` que no cambia al mover (D-02), versión =
  SHA-256 (D-15), ids opacos en `collab`.

### 5.2 Lo que incumple alguna regla y cómo arreglarlo

| # | Documento · sitio | Regla | Qué pasa | Arreglo propuesto | A quién |
|---|---|---|---|---|---|
| R-01 | `16_COLLABORATION_DATA_MODEL.md` §4: `archivos`, `versiones`, `ubicaciones`, `reservas`, `operaciones_checkin`, `concesiones`, `workspace_ambitos`, `almacenamientos`, `workspace_miembros`, `avisos_leidos` | 1 | No llevan `organizacion_id`: para saber de quién es una fila hay que unir con `workspaces`. Repartir una organización a su propio proyecto o servidor (D-45) o particionar exige esa columna en cada tabla | `organizacion_id uuid not null` en todas, primera columna de las claves e índices principales, comprobada por las funciones SQL (que ya conocen el Workspace) | COLLABORATION |
| R-02 | Ídem, `workspaces.organizacion_id` nulo para el Workspace personal (`check ((organizacion_id is null) <> (dueno_id is null))`) | 1 | Una persona que trabaja sola no tiene clave de reparto; sus filas no se pueden mover con un `where organizacion_id = …` | **Organización personal** implícita (una por cuenta, creada al primer Workspace, `tipo = 'personal'`, la persona como única propietaria); el Workspace personal pasa a ser uno de esa organización y la regla CO-20/D-47 se mira por `tipo` (ES-04) | COLLABORATION (con IDENTITY: se crea al activar la cuenta o en el primer uso) |
| R-03 | Ídem, `actividad.seq bigserial` global y `avisos_leidos.hasta_seq`; `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §7.4 `activity (seq, …)` | 1 | Un contador global no se puede llevar a otro proyecto sin chocar con el de allí; los cursores de los clientes dejarían de valer al mover una organización | Cursor por organización: `(organizacion_id, seq)` con una secuencia por organización (fila en `org_contadores` con `update … returning`), o cursor = `(cuando, id uuid)`. Particionar `actividad` por mes (crece sin parar: 2 años de retención, D-21) | COLLABORATION |
| R-04 | `16_PDM_FILE_CONTROL_SPECIFICATION.md` §3.3 paso 2: «mueve el objeto de espera a su sitio» | 2 | Mover en un almacén de objetos es copiar y borrar (el servicio de Storage lee y vuelve a escribir los bytes): con originales de 50–500 MB, cada confirmación duplica tráfico y tiempo dentro del proveedor | Clave **definitiva desde la subida**, direccionada por contenido, en el almacenamiento del cliente: `PhootFlow/<organizacion_id>/obj/<sha256>`. La «zona de espera» es un **estado** de `ubicaciones` (`espera` → `ok`), no otra carpeta. Los objetos sin confirmar los borra una tarea programada (cola, regla 4). Bonus: dos versiones iguales no ocupan dos veces | COLLABORATION |
| R-05 | Ídem §3.3: «objeto en espera con ese hash y tamaño (`integridad`)» | 2 | Comprobar el SHA-256 en el servidor obliga a **leer** el objeto entero dentro de la función (límites de memoria y tiempo de §2.6) | Que lo compruebe el firmante B o C, o el almacén del cliente al recibirlo (suma SHA-256 en la subida si el proveedor la admite: §2.5) o, si no, una tarea en segundo plano por la cola que marca `validacion = ok/fallo`; la confirmación comprueba tamaño y existencia (metadatos) y deja `validacion = pendiente`. El cliente que descarga también verifica el hash (ya lo hace el registro) | COLLABORATION + STORAGE |
| R-06 | Ídem §3.2 y §4: latido **por reserva** cada 60 s | 6 (y coste) | Una persona con 5 archivos reservados hace 5 llamadas por minuto y 5 escrituras en `reservas`; con 5.000 a la vez, 80–250 escrituras/s sobre la tabla más caliente (hinchazón y vacuum) | **Latido por dispositivo**: una llamada renueva todas las reservas activas de ese dispositivo (`update … where dispositivo_id = $1 and estado = 'activa'`), con un retraso aleatorio de ±10 s. Mismo lease y retención (no cambia D-46) (ES-03) | COLLABORATION |
| R-07 | `16_COLLABORATION_DATA_MODEL.md` §5 `vencer_reservas()` cada minuto | 3 | Bien como regla en SQL, pero sin índice recorre la tabla entera cada minuto | Índice parcial `(caduca) where estado in ('activa','retenida')`; procesar por lotes con `for update skip locked` | COLLABORATION |
| R-08 | `16_COLLABORATION_API_CONTRACTS.md` §5 `archivos {workspace_id, ambito_id?, desde?}`, `archivo_versiones`, `mis_reservas`, `en_uso`, `invitaciones` | 6 | Sin tamaño máximo de página (solo `actividad` tiene `limite≤200`): un Workspace de 10.000 archivos devuelve todo de una vez | `limite ≤ 1.000` y cursor en **todas** las listas; `desde` = cursor del §R-03 | COLLABORATION |
| R-09 | Ídem §1 (429 `demasiadas`), §5 (`demasiado_grande`) y 16 decisiones («pendiente: cuotas y precio») | 6 | Hay códigos de error pero ninguna tabla de cuotas ni contadores de uso por organización | Tabla `org_cuotas` (límites por organización: bytes almacenados, objetos, tamaño máximo por archivo, salida al mes, miembros, Workspaces, invitaciones al día, peticiones por minuto) y `org_uso` (contadores que mueven las mismas funciones SQL en la misma transacción, y la salida diaria por los informes del almacén). Rechazo `cuota` (HTTP 429/413) con qué límite y cuánto queda. Los valores vienen de los derechos del catálogo (D-12, `storage.*`) (ES-05) | COLLABORATION + LICENSING |
| R-10 | `16_COLLABORATION_API_CONTRACTS.md` §6 «Tiempo real: canal Realtime `ws:<id>`» | 5 (cumple) y escala | Cumple la regla, pero no dice cómo se emite. Con *Postgres Changes*, cada cambio se comprueba contra la RLS de cada suscriptor (límite de §2.3) | Emitir con **Broadcast desde la base** (función que publica «hay novedades en ws:X, seq N» tras el commit) en **canales privados** con autorización por RLS; sin datos en el mensaje (solo el cursor). Los invitados no usan Realtime (consultan al abrir) (ES-10) | COLLABORATION |
| R-11 | `15_IDENTITY_API_CONTRACTS.md` §1 «Límites… en una tabla de contadores o **en memoria por instancia** (a decidir en I2)» | 3 | En memoria por instancia no limita nada con varias instancias (cada una cuenta lo suyo) y se pierde al reiniciar | Contadores en Postgres (ventana fija por minuto, `insert … on conflict do update` dentro de la misma llamada SQL) o los límites propios de Supabase Auth donde existan; nunca en memoria | IDENTITY |
| R-12 | `15_IDENTITY_DATA_MODEL.md` §2 `dispositivos.ultimo_uso` | 3 (coste) | Si se actualiza en cada petición (latido incluido), es otra escritura por llamada | Actualizar como mucho cada 5 min (`where ultimo_uso < now() - interval '5 min'`) | IDENTITY |
| R-13 | `15_IDENTITY_API_CONTRACTS.md` §3 `registrar_dispositivo` | 4 | Un reintento tras un corte podría crear dos dispositivos | `peticion_id` o *upsert* por `sesion_id` (ya único: `dispositivos_sesion_idx`) devolviendo el existente | IDENTITY |
| R-14 | `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §7.4 (`space.owner_scope`, `share`, `share_item`, `comment`, `review_request`, `approval`, `notification`…) y `PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` §2.4 | 1 | En Cloud estas tablas no llevan `organizacion_id`; el bucket propuesto es `renditions/<owner>/<share>/<item>/<rendition>.jpg` | En Cloud, `organizacion_id` en todas (la organización personal de R-02 para quien trabaja solo). Local (`colab.db`) puede seguir igual. Clave de objeto **en el almacenamiento del cliente** `PhootFlow/<organizacion_id>/rend/<version_id>/<perfil>.jpg`: estable, deduplicada y buena clave de caché. El bucket de renditions de Cloud desaparece (regla 0, §5.3) | COLLABORATION + STORAGE |
| R-15 | `PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` §2.4 «todas sus lecturas pasan por esa función» (invitados) | 2 | Correcto si la función solo da la lista y firma; no lo dice, y un portal que pidiera los bytes a la función los movería | Escribirlo: la función `compartir` devuelve metadatos y URLs firmadas por lotes (páginas de 100); los bytes, del almacenamiento del cliente, nunca de Cloud | COLLABORATION |
| R-16 | Ídem, `rendition.guest_id`, `protection_profile.dynamic_mark` (marca con el nombre del invitado) | 6 (coste) | Una vista por invitado multiplica el almacenamiento por 150 y anula la caché del CDN (cada invitado, otra URL) | Marca por invitado solo en el perfil «máximo» y con aviso de coste; por defecto, una vista por versión y perfil compartida por todos los invitados del Share | CONTENT PROTECTION |
| R-17 | `plan_almacenamiento_S4.md` §1: la sesión de Events = «project» con id = **huella de la carpeta** | 1 | La huella de una ruta cambia al mover o renombrar la carpeta: no es un id estable para una regla, una cuota ni un objeto de la nube | UUID guardado en la propia sesión (`.phootflow/` o el `.phootflow` de `session_file`) y la huella solo como alias, como `legacy_ids` en el registro | STORAGE (con Events) |
| R-18 | Ídem §12: la caducidad de los enlaces la cumple PhootFlow «al arrancar y cada hora» | 3 | Con Drive no hay otra (está declarado y vale); en Cloud no puede depender de que un PC esté encendido | En Cloud, caducidad en el servidor: `share.expires` comprobado en cada llamada de `compartir` y URLs firmadas más cortas que lo que queda | COLLABORATION (Cloud) |
| R-19 | Ídem §6 (b): coste de Supabase «de memoria y por confirmar» (≈ 0,02 $/GB-mes, salida ≈ 0,09 $/GB, Pro 25 $ con 100 GB) | — | Cifras sin comprobar | Con la regla 0 ya no hay coste de Supabase Storage: sustituir por §3.5 (plano de control) y §3.6 (lo que paga el cliente) | STORAGE |
| R-20 | `docs/modelo_comercial.md` §7.2: «el servidor rechaza asignar si `vivas ≥ cantidad`» | 3 | Comprobar y luego insertar desde la función deja pasar dos asignaciones a la vez por encima de `cantidad` | Función SQL `asiento_asignar` que bloquea la contratación (`select … for update`) y cuenta e inserta en la misma transacción | LICENSING |
| R-21 | Ídem §7.6: «el almacenamiento de la empresa es su propia nube, no una cuota de PhootFlow» | 6 | Choca con «Almacenamiento de PhootFlow» opcional de 16 §4.4 y con las galerías en Cloud: si PhootFlow guarda bytes, hace falta cuota | **Resuelto por la regla 0**: §7.6 queda como está; las cuotas de bytes solo existirían con la ampliación §8 (ES-05, ES-21) | LICENSING + COLLABORATION |
| R-22 | Ídem §4 (Stripe): el webhook «cambia `cantidad` y estado» | 4 | Stripe reenvía eventos y puede entregarlos desordenados | Tabla `stripe_eventos (id primary key)` (el `evt_…` de Stripe) para no aplicar dos veces, y aplicar por `created`/versión de la suscripción, no por orden de llegada | LICENSING |
| R-23 | `servidor_licencias/functions/licencias/index.ts`: alta de equipo | 3 | Lee los equipos, compara con `max_equipos` e inserta, en llamadas separadas: dos PCs nuevos a la vez pueden pasar el límite (el `unique (licencia_id, huella)` solo evita repetir el mismo) | Función SQL `licencia_equipo(licencia, huella, nombre, version)` que bloquea la licencia y cuenta e inserta en una transacción; la función de Deno la llama por `rpc` | LICENSING |
| R-24 | Ídem, sin límite de peticiones | 6 | Cualquiera puede probar claves sin freno (404 `clave_no_valida` dice si existe) | Límite por IP (HMAC, como ID-13) en una tabla de contadores (R-11) | LICENSING |
| R-25 | Ídem, la clave de firma se crea en la primera petición y vive en `ajustes` | 1 (al repartir) | Si un día una organización grande va a su propio proyecto, no debe llevarse ni regenerar la clave | Dejar escrito: **LICENSING e IDENTITY viven solo en el proyecto central** (plano de control); los proyectos o servidores de datos nunca tienen `ajustes` ni firman licencias (ES-06). No tocar `ajustes` | LICENSING |
| R-26 | `servidor_licencias/migraciones/001` y `003` | 1 | `licencias`, `equipos`, `contrataciones`, `historial` sin organización | Ya previsto en `modelo_comercial.md` §7.2 (`licencias.organizacion_id`); como LICENSING queda en el proyecto central (R-25), no necesita repartirse. Sin cambios | — |
| R-27 | `16_STORAGE_PROVIDER_COMPATIBILITY.md` §3: interfaz del almacén del servicio `poner(sha256, bytes)` | 2 y 0 | Tal como está escrita, los bytes entran en el servicio para guardarlos: en Cloud sería mover bytes de clientes por nuestras funciones | La interfaz firma, no recibe: `url_subida(sha256, tamaño)`, `existe(sha256)`, `url_lectura`, `borrar`; «nunca sobrescribe» se cumple con claves por contenido y comprobando antes `existe`. En el servidor de la empresa puede seguir recibiendo bytes (son suyos y en su red) | COLLABORATION + STORAGE |
| R-28 | `16_PHOOTFLOW_COLLABORATION.md` §12 «credenciales de proveedores solo en el servidor (Cloud o de la empresa)» y CO-07 «cuenta de la organización a la que los miembros no tienen acceso de escritura» | 0 | Da por hecho que Cloud guarda las credenciales del Drive o S3 de la organización para ser el único que escribe | Solo como firmante C (§3.2): credencial delegada, mínima (prefijo de PhootFlow, lectura + escritura en `espera/`), revocable por el cliente, cifrada y con su sí explícito; si no, el nivel seguro exige el servidor de la empresa (ES-18) | COLLABORATION |

Ninguno de los documentos revisados tiene todavía la regla 7 (prueba de carga y monitorización antes de abrir):
la cubre §6 de este documento y debería entrar como criterio de salida en `16_COLLABORATION_IMPLEMENTATION_PLAN.md`
y en el plan de IDENTITY (I8).

### 5.3 Lo aprobado que choca con la regla 0 (para decidir)

| Aprobado | Qué dice | Choque | Cómo queda (propuesta) |
|---|---|---|---|
| **D-03** (15/12/2026) | PhootFlow Cloud con «Storage privado **solo con renditions**»; consecuencia: «PhootFlow aloja fotos de clientes» | Las renditions con marca son derivados de fotos de clientes | **ES-15**: D-03 sigue (Cloud = Auth, Postgres, funciones, portal, región UE) pero **sin Storage de archivos de clientes**: las renditions van al almacenamiento del cliente y el portal las pide allí con enlaces firmados (§3.2). Supabase Storage solo para la foto de perfil y el logo (§3.7). Su consecuencia RGPD se reduce a metadatos y comentarios |
| **K1** (roadmap de COLLABORATION) | «bucket privado de renditions» en Cloud | Ídem | **ES-16**: K1 sin bucket; añade a la función `compartir` la entrega de los enlaces del firmante (A, B o C) y el estado «galería en pausa» |
| **K2** (portal) | Galería, descargas por política | Las imágenes salían de nuestro bucket | **ES-16**: el portal carga las imágenes y las descargas desde el almacenamiento del cliente; selección, comentarios y aprobaciones siguen en Cloud |
| **K5** (marca dinámica por invitado) | Una rendition por invitado | No choca con la regla 0 si va al almacenamiento del cliente, pero multiplica su almacenamiento y sus subidas | Solo perfil «máximo», con aviso del coste para el cliente (R-16) |
| **D-21** (propuesta) | Retención en Cloud: caducidad + 30 días (renditions), 2 años (actividad) | La parte de renditions ya no aplica en Cloud | **ES-17**: D-21 queda solo para la actividad y los metadatos (2 años); la limpieza de renditions es del **programa del dueño** en su almacenamiento (al caducar el Share + 30 días, a la Papelera o borrado del proveedor, con aviso) |
| **16 §4.4 y §9**, `16_STORAGE_PROVIDER_COMPATIBILITY.md` §2.8 | «Almacenamiento de PhootFlow (Cloud)» opcional, nivel seguro | Hoy contradice la regla 0 | Pasa a la **ampliación futura** (§8, ES-21): proveedor opcional y de pago, no ahora |
| **D-12** | Derechos `storage.*` y cuotas en el catálogo | Sin almacenamiento nuestro, las cuotas de bytes no tienen sentido hoy | `storage.*` queda reservado para la ampliación; las cuotas de hoy son de **coordinación** (R-09: Workspaces, miembros, archivos registrados, Shares vivos, invitaciones, peticiones) |
| **D-07** | La marca de agua se quema en el escritorio | **Encaja**: la regla 0 la refuerza (el escritorio la fabrica y la sube al almacenamiento del cliente) | Sin cambios |
| **D-16** (Drive: carpeta por Share) y S4 §12 | Compartir por Drive del usuario | **Encaja** | Sin cambios; es el firmante A con Drive |
| `modelo_comercial.md` §7.6 | «El almacenamiento de la empresa es su propia nube, no una cuota de PhootFlow» | **Encaja** | Sin cambios (R-21 queda resuelto por la regla 0) |

## 6. Plan de la prueba de carga y qué monitorizar

### 6.1 Herramienta y entorno

- **k6** (Grafana, código abierto, guiones en JavaScript/TypeScript como el servicio de D-44): HTTP, WebSocket para
  Realtime, rampas, umbrales que hacen fallar la prueba y salida a Prometheus/Grafana. Se ejecuta desde una o dos
  máquinas propias o un servidor alquilado por horas; k6 Cloud no hace falta.
- Un **cliente sintético en Python** (reutiliza `collab/` y `storage/`) para lo que k6 no imita bien: la cola local,
  cortes de red a mitad de un check-in y la reconciliación tras perder avisos. Decenas de instancias, no miles.
- **Proyecto de Supabase de ensayo aparte**, con el mismo tamaño de compute que tendrá producción y las mismas
  migraciones. Nunca contra producción ni contra el proyecto de licencias de hoy (tabla `ajustes`). Usuarios
  sintéticos creados con la API de administración en el ensayo y borrados al acabar. Datos sembrados: 200
  organizaciones, 1.000 cuentas, 50.000 archivos, 2 M filas de actividad, 100 galerías de 2.000 vistas sintéticas
  (imágenes generadas, nunca fotos reales).

### 6.2 Escenarios

| # | Escenario | Carga | Qué demuestra |
|---|---|---|---|
| L1 | **Mañana** | 1.000 usuarios inician sesión en 10 min (rampa), registran dispositivo, piden licencia, listan 2 Workspaces | Auth, límites por IP (todos desde 1–2 IP: simula una oficina con NAT), arranque en frío de funciones |
| L2 | **Jornada** | 1.000 a la vez durante 60 min: latido, listados incrementales, una reserva y un check-in cada 10 min por usuario, Realtime conectado; access token de 5 min para estresar la renovación | Plano de control estable, hinchazón de `reservas`, Realtime |
| L3 | **Contención PDM** | 50 usuarios piden el mismo archivo a la vez, ×100 archivos; cortes de red a mitad del check-in | Exactamente una reserva viva, fencing, idempotencia (pruebas 1–4 de 16 PDM §10 bajo carga) |
| L4 | **Galería viral** | 2.000 invitados abren la misma galería en 5 min y miran 150 vistas cada uno | Función `compartir` con enlaces firmados por lotes (firmante C contra un R2 o MinIO de ensayo que hace de almacenamiento del cliente); salida de la API medida; 0 bytes de imágenes por Cloud |
| L5 | **Subida masiva** | 50 usuarios suben 2.000 vistas cada uno a la vez, con cortes | Subida directa al almacenamiento de ensayo del «cliente», firmas por lotes, cuotas de coordinación |
| L6 | **Fallos** | Reinicio de Postgres, Realtime caído 5 min, una función que devuelve 500 el 5 % de las veces | Los clientes siguen trabajando en local; al volver, reconcilian por la base (regla 5) sin perder nada |
| L7 | **Abuso** | Una organización supera sus cuotas y su límite por minuto | 429 para ella; las demás no notan nada (regla 6) |

### 6.3 Criterios de aceptación (para abrir la nube)

| Medida | Umbral |
|---|---|
| Latencia de las funciones (p95 / p99), sin contar ida y vuelta de red | Latido ≤ 200 / 500 ms; resto ≤ 300 ms / 1 s |
| Errores 5xx | < 0,1 % (409 y 429 esperados aparte) |
| Reservas dobles, check-ins perdidos o versiones a medias | **0** |
| CPU de Postgres en L2 | < 60 % sostenido; conexiones < 70 % del máximo del tamaño elegido |
| Avisos Realtime | p95 de entrega ≤ 2 s; con avisos perdidos, el cliente se pone al día por la base en ≤ 1 ciclo de respaldo (5 min) |
| Portal en L4 | Ningún byte de imagen pasa por Cloud; salida de la API ≤ 30 KB por página de 100 |
| Coste | El de la prueba medido en la factura y extrapolado a la etapa 2 dentro de ±30 % de §3 |

### 6.4 Qué monitorizar (desde el primer día de la nube)

- **Postgres**: el *endpoint* de métricas de Supabase (formato Prometheus) en Grafana (Grafana Cloud gratuito o
  uno propio); `pg_stat_statements` (las 20 consultas más caras cada semana); conexiones directas y del *pooler*;
  hinchazón y *autovacuum* de `reservas` y `actividad`; tamaño de disco y de WAL; réplicas: retraso.
- **Funciones**: invocaciones, duración p95, errores por acción y por organización (registros estructurados con
  `organizacion_id` y `accion`, nunca tokens ni datos personales).
- **Realtime**: conexiones a la vez y mensajes por segundo frente al límite del plan (§2.3).
- **Almacenamientos de los clientes** (sin ver sus bytes): estado de cada almacenamiento conectado, enlaces
  caducados o a punto de caducar, Shares «en pausa», objetos en espera sin confirmar, y salida de la API por
  organización.
- **Negocio**: reservas vivas y retenidas, check-ins por hora, conflictos, colas (profundidad y edad del mensaje
  más viejo), cola de sincronización de los clientes (lo informan en el latido).
- **Alertas** (correo y, si se quiere, al móvil): errores > 1 % 5 min, p95 > 1 s, CPU > 80 % 10 min, una
  organización al 80 % de su cuota, gasto del mes > presupuesto, copia de seguridad o PITR fallidos, cola con
  mensajes de más de 15 min.

## 7. Decisiones para David

**Aprobadas por David el 17/12/2026, una a una y todas con la recomendación (columna «Recomendación» = lo
aprobado); en el registro, ES-nn = D-(48 + nn).** Ninguna toca Supabase hoy: son para cuando se construya la nube,
salvo ES-22, que describe cómo seguir hoy. El gasto de PITR (ES-12) y de la prueba de carga (ES-13) se vuelve a
preguntar con su precio antes de gastar. Con la regla 0,
ES-01, ES-02, ES-05, ES-08 y ES-09 cambian respecto a la primera versión (349f557); ES-15…ES-22 son nuevas.

| # | Pregunta | Opciones | Recomendación (aprobada) |
|---|---|---|---|
| **ES-01** · D-49 ✓ | ¿Dónde viven los archivos que se comparten (vistas, galerías, entregas)? | (a) En PhootFlow Cloud; (b) **en el almacenamiento que elige el cliente** (PC/NAS, servidor, Drive, OneDrive, Dropbox, S3/R2/MinIO), con enlaces firmados por el firmante A, B o C (§3.2) | **(b)**, es la regla 0. Cloud guarda la lista del Share y los enlaces de solo lectura ya firmados, nunca los bytes. Sustituye a la ES-01 anterior (R2 nuestro) |
| **ES-02** · D-50 ✓ | RAW y originales | (a) En la nube del cliente si él quiere; (b) nunca en PhootFlow Cloud | **(b)** por la regla 0; dónde los archiva el cliente (su R2, Glacier, su NAS) es cosa suya, y §3.6 le orienta. Un «archivo» nuestro solo dentro de la ampliación §8 |
| **ES-03** · D-51 ✓ | Latido de las reservas | (a) Por reserva; (b) **por dispositivo** | **(b)**. No cambia D-46 |
| **ES-04** · D-52 ✓ | Quien trabaja solo | (a) `organizacion_id` nulo; (b) **organización personal** implícita | **(b)** |
| **ES-05** · D-53 ✓ | Cuotas por organización | Tabla de límites + contadores en las funciones SQL | **Sí desde el primer día, de coordinación**: Workspaces, miembros, archivos registrados (100.000 por organización para empezar), Shares vivos (200), invitaciones al día (50), peticiones por minuto (600), tamaño de cada lista firmada. Las cuotas de bytes (`storage.*`, D-12) quedan para la ampliación §8 |
| **ES-06** · D-54 ✓ | Crecer cuando un proyecto no basta | (a) Un proyecto más grande; (b) **plano de control central + celdas por organización** | **(b)**, sin hacer nada hasta la etapa 3. Con la regla 0 la celda es solo base de datos: ningún archivo que mover |
| **ES-07** · D-55 ✓ | Región | Frankfurt, París, Irlanda | **Frankfurt**. Comprobar antes (sin tocarlo) en qué región está el proyecto de licencias |
| **ES-08** · D-56 ✓ | Tope de gasto de Supabase | Activado / desactivado | **Activado**, con alertas al 80 %: sin galerías en Supabase, lo que se cortaría al pasar la cuota es poco y nunca los archivos de los clientes |
| **ES-09** · D-57 ✓ | Retención de lo compartido | (a) La decide Cloud; (b) **la cumple el programa del dueño o el servidor** en el almacenamiento del cliente (al caducar el Share + 30 días, a la papelera del proveedor, con aviso) | **(b)**; Cloud solo borra sus metadatos (ES-17). Sustituye a la ES-09 anterior (R2 Infrequent Access) |
| **ES-10** · D-58 ✓ | Avisos en vivo | (a) Postgres Changes; (b) **Broadcast desde la base, canales privados** | **(b)** |
| **ES-11** · D-59 ✓ | Segundo plano de la nube | `pgmq` + `pg_cron` + funciones | **Sí.** Lo pesado, en el escritorio (D-09) |
| **ES-12** · D-60 ✓ | Plan de Supabase | Pro / Team / Enterprise; PITR | **Pro** en las etapas 1 y 2, **PITR** antes del trabajo en equipo, **Team** en la etapa 3 (§3.5) |
| **ES-13** · D-61 ✓ | Prueba de carga | Cuándo y dónde | **Antes de abrir la nube**, en un proyecto de ensayo con k6 (§6); el almacenamiento del ensayo es un R2 o MinIO de pruebas que hace de «cliente» |
| **ES-14** · D-62 ✓ | ¿Quién corrige R-01…R-28? | Cada sesión dueña | COLLABORATION (R-01…R-10, R-14, R-15, R-18, R-27, R-28), IDENTITY (R-11…R-13), STORAGE (R-05, R-17, R-19, R-27), CONTENT PROTECTION (R-16), LICENSING (R-20…R-25) |
| **ES-15** · D-63 ✓ | D-03 «Storage privado solo con renditions» | (a) Mantenerlo; (b) **D-03 sin Storage de archivos de clientes**: Auth, Postgres, funciones, portal y región UE siguen; Supabase Storage solo para foto de perfil y logo (ES-20) | **(b)**. Corrige la consecuencia de D-03: PhootFlow sigue siendo encargado del tratamiento por los metadatos, comentarios y correos, pero no aloja fotos de personas |
| **ES-16** · D-64 ✓ | K1, K2 y K5 del roadmap de COLLABORATION | (a) Como están; (b) **K1 sin bucket**: `compartir` entrega los enlaces del firmante y el estado «galería en pausa»; **K2** carga imágenes y descargas desde el almacenamiento del cliente; **K5** (marca por invitado) solo en el perfil «máximo», con aviso del coste para el cliente | **(b)**. El escritorio sigue fabricando las renditions con marca (D-07) y las sube al almacenamiento del cliente |
| **ES-17** · D-65 ✓ | D-21 (retención) | (a) Como está; (b) **D-21 solo para la actividad y los metadatos** (2 años); las renditions las limpia el firmante (ES-09) | **(b)** |
| **ES-18** · D-66 ✓ | Nivel «seguro» de la PDM (CO-07) | (a) Con cualquier almacenamiento; (b) **solo con firmante B** (servidor de la empresa) **o C con escritura acotada** a `espera/`; con A, el nivel máximo es «con detección» | **(b)**: sin almacén nuestro, nadie más puede ser el único que escribe. Decirlo en la pantalla de conectar almacenamiento |
| **ES-19** · D-67 ✓ | Credencial delegada (firmante C) | (a) No ofrecerla; (b) **opcional**, con el sí explícito del cliente, solo lectura (y escritura en `espera/` si quiere el nivel seguro), solo del prefijo `PhootFlow/<organización>/`, cifrada, revocable por él en su proveedor; preferir AssumeRole (AWS) o credenciales temporales de R2 emitidas por su programa; **nunca** el OAuth de Drive/OneDrive/Dropbox | **(b)**. Es lo único que hace que una galería no dependa de un PC sin pedir un servidor; guarda un secreto del cliente, por eso no es el defecto |
| **ES-20** · D-68 ✓ | ¿Qué alojamos? | (a) Nada; (b) **foto de perfil y logo de la organización** (≤ 1 MB, saneados); (c) además miniaturas | **(b)**: son de nuestro usuario, no de su cliente, y el portal y los correos deben verse con el PC apagado. **Nunca (c)** |
| **ES-21** · D-69 ✓ | Almacenamiento de PhootFlow opcional y de pago (§8) | (a) Ahora; (b) **ampliación, no ahora**; (c) nunca | **(b)**: se puede añadir después sin rehacer nada si se respeta lo de §8.1; se decide con datos de uso reales y el contrato de encargado listo |
| **ES-22** · D-70 ✓ | Etapa 0: ¿cuándo se deja el plan gratuito? | (a) Ya; (b) **Free mientras seamos pocos; Pro con el primer cliente que paga, antes del primer invitado de fuera o al 80 % de una cuota gratuita (§1.6)**; (c) esperar a que se rompa | **(b)**. Mientras tanto, sin coste: copia de la clave de firma fuera de Supabase guardada por David (sin tocar `ajustes`), exportación periódica de las tablas de licencias y comprobar que el uso diario evita la pausa. Web y portal en Cloudflare Pages gratis; GitHub Pages no vale para el portal (prohíbe uso comercial) |

## 8. Ampliación futura: almacenamiento de PhootFlow (opcional, de pago)

**No es para ahora (ES-21).** Si un día se ofrece, es **un proveedor más** en la lista de «Conectar
almacenamiento», al lado de Drive o de un S3 propio: nunca obligatorio, nunca el que viene marcado. La regla 0
sigue para todo lo demás: el plano de control nunca guarda bytes, y quien no contrate esto no nota nada.

### 8.1 ¿Cabe sin rehacer nada?

Sí, si se respetan tres cosas desde ahora. Lo que hay hoy en el código y en los diseños:

| Pieza | Hoy | Qué haría falta para la ampliación |
|---|---|---|
| `storage/providers/` | `StorageProvider` con `caps`, rutas relativas que no salen de la raíz, `write_from` que nunca pisa; proveedores `local`, `synced` (Drive para escritorio, OneDrive, Dropbox) y `gdrive` | Un proveedor **S3 compatible** genérico (también útil para el R2/S3/MinIO del propio cliente, firmante A y B): es el mismo código. El de PhootFlow sería ese proveedor con otra cuenta |
| `storage/config.py` | Cuentas sin secretos + reglas por ámbito y categoría | Un tipo de cuenta `phootflow` que no tiene credenciales en el PC: pide al firmante |
| Firmante | A, B, C (§3.2) | Un **firmante D = función de PhootFlow** con nuestras credenciales, que firma subidas y lecturas **solo** para organizaciones con el derecho contratado. Firmar es un cálculo local: sigue sin mover bytes (regla 2) |
| Ubicaciones y versiones (COLLABORATION) | `ubicaciones` con proveedor y cuenta; clave por contenido `PhootFlow/<org>/obj/<sha256>` (R-04, R-14) | Nada: el proveedor `phootflow` es una ubicación más |
| Derechos (D-12) | `storage.*` reservado en el catálogo | Activar `storage.phootflow.gb` (cuota) y su producto |

Las tres cosas que hay que no romper desde ya: (1) que toda clave de objeto lleve `organizacion_id` (R-14); (2)
que el portal y la PDM pidan los enlaces a «el firmante de esta ubicación» y no supongan cuál (ES-01); (3) que el
plano de control no tenga nunca credenciales de almacenamiento propio en su proyecto (si llega, van en otro).

### 8.2 Cómo sería

- **Almacén**: Cloudflare R2 con jurisdicción `eu`, en una **cuenta de Cloudflare aparte** del plano de control (y
  sus claves fuera del proyecto de Supabase de licencias y cuentas): un fallo o una fuga de uno no toca al otro, y
  se puede facturar y auditar por separado. Un bucket, prefijo por organización.
- **Cuotas por organización**: GB almacenados, objetos, tamaño máximo por archivo y, aunque R2 no cobra salida,
  salida al mes (contra abusos); contadores en Postgres (R-09) y aviso al 80 %. Al pasar la cuota: se rechazan
  subidas nuevas, nunca se borra ni se cortan las lecturas.
- **Facturación**: por plan (p. ej. 100 GB / 1 TB / 5 TB incluidos en un complemento) mejor que por GB exacto: es
  predecible para el cliente y simple en Stripe. El exceso, por bloques.
- **Al irse el cliente**: exportación completa (todo lo suyo con su estructura, por enlaces firmados o copiándolo a
  su Drive/S3 con el programa) durante **30 días**; luego, borrado de objetos y versiones, y certificado de borrado
  si lo pide. Con impago: solo lectura 30 días, aviso, y después igual.
- **Lo legal** (aquí sí habría fotos de personas):
  - PhootFlow pasa a ser **encargado del tratamiento** también de las imágenes: contrato de encargado (DPA) con
    cada cliente con el contenido del art. 28.3 RGPD, que obliga a suprimir o devolver todos los datos al acabar,
    a elección del cliente (art. 28.3.g, comprobado en la publicación del DOUE en el BOE:
    https://www.boe.es/buscar/doc.php?id=DOUE-L-2016-80807).
  - **Subencargados**: Cloudflare (y quien aloje el plano de control), en una lista pública con aviso previo de
    cambios.
  - Datos en la UE (jurisdicción `eu` de R2), cifrado en reposo, registro de accesos, seguridad del art. 32 y
    aviso de brechas del art. 33.
  - Retención: lo que el cliente decida y, al acabar, 30 días de gracia. Copias de seguridad propias: no (el cliente
    puede tener su copia en otro proveedor); si se hicieran, con su plazo de borrado escrito en el DPA.
  - Menores y datos biométricos: los contratos de los fotógrafos ya lo cubren; PhootFlow no analiza nada en la
    nube.

### 8.3 Coste orientativo y margen (no es una propuesta de precio)

| Plan (ejemplo) | Coste para PhootFlow al mes (R2 a 0,0185 $/GB + operaciones ≈ 5 %) | Si se vendiera a… | Margen bruto aproximado |
|---|---|---|---|
| 100 GB | ≈ 1,95 $ | 4 € | ≈ 50 % |
| 1 TB | ≈ 19,5 $ | 12 € | negativo: hay que subir el precio o el plan no compensa frente a un Drive de 2 TB a 9,99 € |
| 1 TB | ≈ 19,5 $ | 29 € | ≈ 35 % |

Lo que el coste directo no incluye: soporte, contrato y gestión de encargado, impuestos, comisiones de Stripe
(≈ 1,5–3 %), los clientes que llenan su plan entero y las cuentas de prueba. Con la salida gratis de R2 el coste es
casi solo almacenamiento, así que el margen depende de cuánto llena cada cliente su plan; antes de poner precio hay
que medirlo en la etapa 1. Y la comparación honesta para el cliente es §3.6: un Drive o un Dropbox de 2 TB cuestan
≈ 10 €/mes; la ampliación solo tiene sentido si da algo que esos no dan (enlaces que caducan de verdad, sin depender
del PC, nivel «seguro» de la PDM sin servidor, una sola factura).
