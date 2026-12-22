# 18 · Modelo de datos de INSIGHTS

Estado: **propuesta**. No existe ninguna tabla ni migración. Los nombres siguen el estilo de `registro_errores.md`
§8.3: esquema propio, español, RLS activo y sin políticas, funciones SQL llamadas por la Edge Function con el rol
de servicio. Migración propuesta: `0xx_insights.sql` + `_down` (número a asignar después de la de errores; nunca
toca la 003, `ajustes` ni las tablas de LICENSING).

## 1. En el equipo (`%APPDATA%\PhootFlow\insights\`)

| Archivo | Contenido | Tope |
|---|---|---|
| `id` | id de INSIGHTS (128 bits en hexadecimal); solo existe si se ha dado algún permiso | — |
| `permisos.json` | estado actual: `{texto_version, uso, diagnostico, recorridos, investigacion, cuando}` | — |
| `permisos.jsonl` | historial de cambios (solo se añaden líneas) | 200 líneas |
| `dia\<AAAA-MM-DD>.json` | resumen del día en curso y de los no enviados (forma del lote, §2 de contratos) | 14 días, 2 MB en total |
| `enviados\<AAAA-MM-DD>.json` | copia de lo enviado, para «Ver lo que se ha enviado» | 30 días |
| `estado.json` | último envío, reintentos, versión de catálogo, `rechazos` locales del filtro (contador por motivo, sin el dato) | — |
| `interes.json` | «Me interesa» marcados (para que el botón recuerde su estado aunque no se comparta) | — |

Escritura atómica (`.tmp` + `os.replace`). Si es ilegible: se aparta como `.dañado` y se empieza de cero. Sin
permisos, no se crea la carpeta (salvo `permisos.json` con todo en no, si la persona respondió).

## 2. En el servidor: esquema `insights`

### 2.1 Configuración y catálogo

```sql
create schema if not exists insights;

create table insights.config (          -- topes que se cambian sin desplegar (como errores.config)
    k text primary key, v jsonb not null);
-- lote_max_bytes 65536, ngramas_max 50, contadores_max 2000, catalogos_aceptados [1], umbral_panel 10,
-- retencion_dias {lotes:7, diarios:760, instalaciones_meses:13, respuestas:760}

create table insights.catalogo (        -- los ids aceptados (los carga la migración desde catalogo.json)
    version int not null, evento text not null, categoria text not null
        check (categoria in ('uso','diagnostico','recorridos','investigacion')),
    campos jsonb not null,               -- {campo: {tipo, valores}}
    primary key (version, evento));
```

### 2.2 Idempotencia y rechazos

```sql
create table insights.lotes (           -- solo para no contar dos veces; sin contenido
    lote_id text primary key, instalacion uuid not null, dia date not null,
    recibido timestamptz not null default now());

create table insights.rechazos (        -- qué se descarta y por qué (sin el dato)
    dia date not null, motivo text not null, catalogo int, veces int not null default 0,
    primary key (dia, motivo, catalogo));
```

### 2.3 Actividad por instalación (para activos y retención)

```sql
create table insights.instalaciones_mes (
    instalacion uuid not null, mes date not null,         -- primer día del mes
    dias int not null default 0,                           -- bits 0..30: días con actividad
    primera date,                                          -- primer día visto (solo en su primer mes)
    familia text, modalidad text, version text,            -- los del último lote del mes
    primary key (instalacion, mes));
```

DAU, WAU y MAU, cohortes y retención salen de aquí (§3). Es la única tabla con id, junto a `lotes`, `respuestas` y
`consentimientos`.

### 2.4 Contadores diarios (sin id)

```sql
create table insights.uso_dia (
    dia date not null, catalogo int not null, evento text not null,
    dims jsonb not null default '{}',     -- campos discretos del evento: {entorno, accion, via, formato…}
    version text not null, familia text not null, modalidad text not null,
    instalaciones int not null default 0, -- cuántos lotes lo traían (cada lote = 1 instalación ese día)
    veces bigint not null default 0, ok bigint not null default 0, error bigint not null default 0,
    cancelado bigint not null default 0,
    ms jsonb not null default '{}',       -- {tramo: veces}
    primary key (dia, catalogo, evento, dims, version, familia, modalidad));

create table insights.ngramas_dia (
    dia date not null, pasos text[] not null, version text not null, familia text not null,
    modalidad text not null, instalaciones int not null default 0, veces bigint not null default 0,
    primary key (dia, pasos, version, familia, modalidad));

create table insights.embudos_dia (
    dia date not null, embudo text not null, paso text not null, version text not null,
    familia text not null, modalidad text not null, sesiones bigint not null default 0,
    instalaciones int not null default 0,
    primary key (dia, embudo, paso, version, familia, modalidad));
```

`dims` va ordenado y normalizado por la función (mismo JSON = misma clave). Las dimensiones solo pueden llevar
valores del catálogo, así que el número de combinaciones está acotado.

### 2.5 Consentimiento e investigación

```sql
create table insights.consentimientos (   -- de solo añadir (disparador como collab.activity)
    id bigint generated always as identity primary key,
    instalacion uuid not null, cuando timestamptz not null, texto_version text not null,
    permisos text[] not null,              -- los activos tras el cambio ('{}' = retirada total)
    origen text not null check (origen in ('ventana','ajustes','web')),
    version_app text, recibido timestamptz not null default now());

create table insights.respuestas (        -- encuestas de un clic (con id, para poder borrarlas)
    instalacion uuid not null, encuesta text not null, opcion text not null, dia date not null,
    primary key (instalacion, encuesta));
```

«Me interesa» no necesita tabla propia: es un contador (`uso_dia` con `evento = 'interes.workspace'`). Se cuenta una
vez por instalación y día.

### 2.6 Resúmenes e informes

```sql
create table insights.uso_mes ( like insights.uso_dia including defaults );  -- dia = primer día del mes
-- (igual para ngramas_mes y embudos_mes)

create table insights.informes (
    id bigint generated always as identity primary key, semana date not null, generado timestamptz not null,
    reglas_version int not null, contenido jsonb not null,   -- hallazgos (§ informes automáticos)
    revisado_por uuid, revisado timestamptz, notas text);
```

## 3. Métricas: de dónde sale cada una

| Métrica | Fuente | Cálculo |
|---|---|---|
| Registros (cuentas nuevas) | **LICENSING/IDENTITY, no INSIGHTS** | recuento agregado diario de altas (`auth.users`, licencias FREE). Nunca por persona; solo el total por día, familia y modalidad, que la función `admin` lee aparte |
| Activos diarios, semanales y mensuales | `instalaciones_mes.dias` | bits del día; WAU y MAU = instalaciones con algún bit en la ventana |
| Retención D1/D7/D30, cohortes | `instalaciones_mes.primera` + `dias` | por mes de primera aparición |
| Tiempo hasta la primera acción útil | `embudos_dia` (`onboarding`) | reparto de sesiones por paso |
| Popularidad de entornos | `uso_dia` (`entorno.entrar`, `entorno.tiempo`) | instalaciones y veces por día y entorno |
| Ranking de herramientas | `uso_dia` (`accion.ejecutada`) | por `dims.accion`, con éxito/fallo y tramos |
| No encontradas | `uso_dia` (`paleta.sin_resultado`) | recuento (sin texto) |
| Recorridos | `ngramas_dia`, `embudos_dia` | más frecuentes; abandono = caída entre pasos |
| Rendimiento por versión | `uso_dia` (`rendimiento.*`, `ms`) | p50/p90 aproximados a partir de los tramos |
| Interés por workspaces | `uso_dia` (`workspace.ficha`, `workspace.denegado`, `interes.workspace`, `busqueda.workspace`) | instalaciones por workspace |
| Conversión Free→Paid | **LICENSING**, agregado | contrataciones PAID nuevas por familia y mes / altas FREE; nunca se une a `instalaciones_mes` |

Instalaciones ≠ personas: una persona con dos equipos cuenta dos veces y un id regenerado cuenta como nuevo. El panel
lo dice.

## 4. Conservación y purga (`pg_cron`, cada noche)

| Tabla | Se guarda | Después |
|---|---|---|
| `lotes` | 7 días | se borra |
| `rechazos` | 90 días | se borra |
| `instalaciones_mes` | 13 meses | se borra (las cohortes ya están en `uso_mes`) |
| `uso_dia`, `ngramas_dia`, `embudos_dia` | 25 meses (760 días) | se resumen en `*_mes` y se borran |
| `*_mes` | sin límite (sin id) ⚖ | — |
| `respuestas` | 25 meses | se borra |
| `consentimientos` | mientras exista algo de ese id + 3 años ⚖ | se borra |
| `informes` | sin límite | — |

## 5. Tamaño (orden de magnitud)

- `uso_dia`: con 40 eventos y unas 400 combinaciones de `dims` por versión, 3 versiones vivas y 10 familia ×
  modalidad, el techo teórico son unas 50.000 filas al día. En la práctica son unas 2.000–5.000, porque cada
  instalación usa poco del catálogo. A unos 200 B por fila con índice, son 0,5–1 MB al día y unos 250 MB en 760 días.
  Con 100.000 instalaciones crece poco: suben los contadores, no las filas.
- `instalaciones_mes`: 100.000 instalaciones × 13 meses × unos 80 B ≈ 100 MB.
- `ngramas_dia`: ≤ 50 por instalación, muy repetidos; unas 5.000 filas al día ≈ 1 MB.

Si se acerca al tope del plan, el primer recorte es `uso_dia` a 13 meses (`insights.config`).
