-- 004 · IDENTITY: la cuenta PHOOTFLOW (diseño aprobado en `PhootFlow Capture Live/docs/15_*`, ID-01…ID-20; D-257).
-- Dueño: IDENTITY. Solo crea lo suyo: no lee, cambia ni copia `licencias`, `equipos`, `ajustes` (clave de firma)
-- ni nada de la 003. Idempotente (se puede ejecutar dos veces). Reversible con 004_identidad_down.sql.
-- NO APLICADA: la aplica David cuando él lo diga (docs/hoja_de_ruta/identity_encender.md).
--
-- Qué hay:
--   · perfiles (uno por usuario de auth.users), dispositivos (uno por sesión de Auth, ID-08), eventos_seguridad
--     (solo añadir) y limites (contadores de peticiones en Postgres, R-11).
--   · Disparadores sobre auth.users: alta → perfil PENDING_VERIFICATION; correo confirmado → ACTIVE; cambio de
--     correo → evento.
--   · Esquema `identidad` con las funciones: las de consulta que usan otros dominios (`activa`,
--     `dispositivo_valido`, `perfil_publico`) y las que llama la función `cuenta` con la clave de servicio.
--   · RLS activo: la persona lee lo suyo; escribe solo la función `cuenta` (rol de servicio) por estas funciones.
--   · Preparado para el portfolio público (D-262, sin sus tablas): alias único para `phootflow.com/<alias>`
--     (`alias_poner`, `perfil_por_alias`, palabras reservadas, el viejo retenido 30 días, 3 cambios al año),
--     `publicado_oculto` (la baja lo oculta al momento; cancelarla lo deja oculto, no visible) y la cola
--     `identidad.archivos_por_borrar` (lo de Storage se apunta ANTES de que la cascada borre las filas).

begin;                                              -- todo o nada
create extension if not exists pgcrypto;
create schema if not exists identidad;

-- ------------------------------------------------------------------------------------------- tablas
create table if not exists public.perfiles (
    id               uuid primary key references auth.users(id) on delete cascade,
    estado           text not null default 'PENDING_VERIFICATION'
                         check (estado in ('PENDING_VERIFICATION','ACTIVE','SUSPENDED',
                                           'DEACTIVATION_PENDING','DEACTIVATED')),
    estado_motivo    text not null default '',
    estado_desde     timestamptz not null default now(),
    baja_efectiva    timestamptz,
    nombre           text not null default '' check (length(nombre) <= 120),
    apellidos        text not null default '' check (length(apellidos) <= 120),
    nombre_publico   text not null default '' check (length(nombre_publico) <= 120),
    foto             text check (foto is null or foto ~ '^avatares/[0-9a-f-]{36}/[A-Za-z0-9._-]{1,80}$'),
    descripcion      text not null default '' check (length(descripcion) <= 1000),
    pais             text check (pais is null or pais ~ '^[A-Z]{2}$'),
    idioma           text not null default 'es' check (idioma ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'),
    zona_horaria     text not null default 'Europe/Madrid' check (length(zona_horaria) <= 64),
    contacto         jsonb not null default '{}' check (jsonb_typeof(contacto) = 'object'),
    alias            text check (alias is null or (length(alias) between 3 and 30
                                                    and alias ~ '^[a-z0-9]+(-[a-z0-9]+)*$')),
    publicado_oculto boolean not null default false,
    publico          text[] not null default '{}'
                         check (publico <@ array['nombre_publico','foto','descripcion','pais','contacto']::text[]),
    preferencias     jsonb not null default '{}' check (jsonb_typeof(preferencias) = 'object'),
    condiciones      jsonb not null default '{}' check (jsonb_typeof(condiciones) = 'object'),
    creado           timestamptz not null default now(),
    cambiado         timestamptz not null default now()
);

create table if not exists public.dispositivos (
    id               uuid primary key default gen_random_uuid(),
    usuario_id       uuid not null references auth.users(id) on delete cascade,
    sesion_id        uuid,                              -- auth.sessions.id; null tras revocar
    nombre           text not null default '' check (length(nombre) <= 80),
    tipo             text not null check (tipo in ('escritorio','movil','navegador','otro')),
    app              text not null check (app ~ '^[a-z][a-z0-9-]{1,40}$'),
    version          text not null default '' check (length(version) <= 40),
    equipo_huella    text check (equipo_huella is null or equipo_huella ~ '^[0-9a-f]{32}$'),
    estado           text not null default 'activo' check (estado in ('activo','revocado')),
    vinculado        timestamptz not null default now(),
    ultimo_uso       timestamptz not null default now(),
    revocado         timestamptz,
    revocado_por     text check (revocado_por is null or revocado_por in ('usuario','seguridad','administracion'))
);
create index if not exists dispositivos_usuario_idx on public.dispositivos (usuario_id, estado);
create unique index if not exists dispositivos_sesion_idx on public.dispositivos (sesion_id) where sesion_id is not null;

create table if not exists public.eventos_seguridad (
    id               bigint generated always as identity primary key,
    usuario_id       uuid,                              -- sin FK: se conserva tras la baja (seudonimizado)
    tipo             text not null check (tipo ~ '^[a-z_]{3,40}$'),
    dispositivo_id   uuid,
    ip_hash          text check (ip_hash is null or ip_hash ~ '^[0-9a-f]{64}$'),
    agente           text not null default '' check (length(agente) <= 120),
    detalle          jsonb not null default '{}' check (jsonb_typeof(detalle) = 'object'),
    cuando           timestamptz not null default now()
);
create index if not exists eventos_seguridad_usuario_idx on public.eventos_seguridad (usuario_id, cuando desc);

-- Contadores de peticiones por ventana fija (R-11). La clave ya viene con HMAC (usuario o IP): nunca la IP.
create table if not exists public.limites (
    clave            text not null check (length(clave) <= 120),
    ventana          timestamptz not null,
    n                integer not null default 0,
    primary key (clave, ventana)
);

create unique index if not exists perfiles_alias on public.perfiles (alias);

-- Portfolio (D-262): palabras que nadie puede usar como alias, alias retenidos (el viejo de quien cambia o se
-- borra, 30 días; usuario_id null = de una cuenta borrada) y cambios hechos (para el tope).
create table if not exists identidad.alias_reservados (alias text primary key);
create table if not exists identidad.alias_retenidos (
    alias            text primary key,
    usuario_id       uuid,
    hasta            timestamptz not null
);
create table if not exists identidad.alias_cambios (
    usuario_id       uuid not null references auth.users(id) on delete cascade,
    cuando           timestamptz not null default now()
);
create index if not exists alias_cambios_usuario on identidad.alias_cambios (usuario_id, cuando);
-- Archivos de Storage que hay que quitar («<bucket>/<ruta>»). Se apuntan antes de borrar las filas que los
-- nombran; la acción programada «limpiar» los quita y los saca de aquí. Sin usuario: no depende de nadie.
create table if not exists identidad.archivos_por_borrar (
    ruta             text primary key check (length(ruta) <= 460 and ruta ~ '^[a-z0-9_-]{1,63}/[^\s/][^\s]*$'),
    motivo           text not null default '' check (length(motivo) <= 40),
    creado           timestamptz not null default now(),
    intentos         integer not null default 0
);
insert into identidad.alias_reservados (alias) values
    ('www'),('api'),('app'),('apps'),('admin'),('administrador'),('root'),('soporte'),('ayuda'),('help'),
    ('cuenta'),('cuentas'),('entrar'),('salir'),('login'),('registro'),('signup'),('oauth'),('auth'),
    ('precios'),('comprar'),('tienda'),('licencias'),('licencia'),('descargar'),('descargas'),('download'),
    ('blog'),('noticias'),('prensa'),('legal'),('privacidad'),('condiciones'),('cookies'),('contacto'),
    ('explorar'),('buscar'),('portfolio'),('portfolios'),('galeria'),('galerias'),('perfil'),('perfiles'),
    ('equipo'),('empresa'),('estudio'),('oficial'),('staff'),('moderacion'),('seguridad'),('estado'),
    ('static'),('assets'),('cdn'),('media'),('img'),('mail'),('correo'),('email'),('docs'),('status'),
    ('phootflow'),('photoflow'),('academy'),('library'),('events'),('studio'),('edits'),('graphics'),
    ('vector'),('flow'),('fashion'),('forms'),('sculpt'),('render'),('insights'),('live'),('capture'),
    ('creator'),('lite'),('pro'),('null'),('undefined'),('anonimo'),('invitado'),('usuario'),('usuarios')
on conflict do nothing;

alter table public.perfiles enable row level security;
alter table identidad.alias_reservados enable row level security;
alter table identidad.alias_retenidos enable row level security;
alter table identidad.alias_cambios enable row level security;
alter table identidad.archivos_por_borrar enable row level security;
alter table public.dispositivos enable row level security;
alter table public.eventos_seguridad enable row level security;
alter table public.limites enable row level security;

-- ------------------------------------------------------------------------------------------- consultas comunes
-- ¿La persona puede actuar? Todas las políticas y funciones de otros dominios la usan (ID-10).
create or replace function identidad.activa(uid uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select coalesce((select p.estado = 'ACTIVE' from public.perfiles p where p.id = uid), false)
$$;

-- ¿Sigue valiendo ese dispositivo? Del usuario, activo, con su sesión viva y la cuenta ACTIVE (ID-16).
create or replace function identidad.dispositivo_valido(uid uuid, dispositivo uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select exists (
        select 1 from public.dispositivos d
        join auth.sessions s on s.id = d.sesion_id
        where d.id = dispositivo and d.usuario_id = uid and d.estado = 'activo'
          and (s.not_after is null or s.not_after > now())
    ) and identidad.activa(uid)
$$;

-- ¿Sigue viva esa sesión y la cuenta está activa? (la función `cuenta` en cada petición)
create or replace function identidad.sesion_valida(uid uuid, sesion uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select exists (select 1 from auth.sessions s where s.id = sesion and s.user_id = uid
                   and (s.not_after is null or s.not_after > now()))
       and identidad.activa(uid)
$$;

-- ¿Existe aún esa sesión? (aunque la cuenta no esté activa: para cancelar la baja dentro del plazo)
create or replace function identidad.sesion_existe(uid uuid, sesion uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select exists (select 1 from auth.sessions s where s.id = sesion and s.user_id = uid
                   and (s.not_after is null or s.not_after > now()))
$$;

-- Lo público de un perfil: solo lo que la persona hizo público y solo si está activa (ES-20: la foto, saneada).
create or replace function identidad.perfil_publico(uid uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select case when p.estado <> 'ACTIVE' then null else
        jsonb_strip_nulls(jsonb_build_object(
            'id', p.id,
            'nombre_publico', case when 'nombre_publico' = any(p.publico) then nullif(p.nombre_publico, '') end,
            'foto', case when 'foto' = any(p.publico) then p.foto end,
            'descripcion', case when 'descripcion' = any(p.publico) then nullif(p.descripcion, '') end,
            'pais', case when 'pais' = any(p.publico) then p.pais end,
            'contacto', case when 'contacto' = any(p.publico) then p.contacto end,
            'alias', case when not p.publicado_oculto then p.alias end))
    end
    from public.perfiles p where p.id = uid
$$;

-- ¿Se ve lo que publica? (D-262: el portfolio lo pregunta aquí.) Activa y sin ocultar.
create or replace function identidad.publicado_visible(uid uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select coalesce((select p.estado = 'ACTIVE' and not p.publicado_oculto from public.perfiles p where p.id = uid),
                    false)
$$;

-- `phootflow.com/<alias>`: el perfil público, solo si se ve. Lo que no existe, lo oculto y lo inactivo dan lo
-- mismo (null): desde fuera no se distingue.
create or replace function identidad.perfil_por_alias(alias text) returns jsonb
language sql stable security definer set search_path = '' as $$
    select identidad.perfil_publico(p.id) from public.perfiles p
    where p.alias = lower(btrim(perfil_por_alias.alias)) and identidad.publicado_visible(p.id)
$$;

-- ------------------------------------------------------------------------------------------- límites (R-11)
-- Cuenta una petición y dice si cabe: comprobar y contar en la misma sentencia (sin carreras entre instancias).
-- Las ventanas viejas de esa clave se borran aquí mismo (sin tareas aparte).
create or replace function identidad.limite(clave text, segundos integer, maximo integer) returns boolean
language plpgsql volatile security definer set search_path = '' as $$
#variable_conflict use_column
declare
    v timestamptz := to_timestamp(floor(extract(epoch from now()) / segundos) * segundos);
    total integer;
begin
    insert into public.limites as l (clave, ventana, n) values (limite.clave, v, 1)
        on conflict (clave, ventana) do update set n = l.n + 1
        returning l.n into total;
    delete from public.limites l where l.clave = limite.clave and l.ventana < v;
    return total <= maximo;
end $$;

-- ------------------------------------------------------------------------------------------- eventos
create or replace function identidad.evento(uid uuid, tipo text, dispositivo uuid default null,
                                            ip_hash text default null, agente text default '',
                                            detalle jsonb default '{}') returns void
language sql volatile security definer set search_path = '' as $$
    insert into public.eventos_seguridad (usuario_id, tipo, dispositivo_id, ip_hash, agente, detalle)
    values (uid, tipo, dispositivo, ip_hash, left(coalesce(agente, ''), 120), coalesce(detalle, '{}'))
$$;

-- ------------------------------------------------------------------------------------------- disparadores de Auth
create or replace function identidad.al_crear_usuario() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    insert into public.perfiles (id, estado, condiciones)
    values (new.id,
            case when new.email_confirmed_at is null then 'PENDING_VERIFICATION' else 'ACTIVE' end,
            coalesce(new.raw_user_meta_data -> 'condiciones', '{}'::jsonb))
    on conflict (id) do nothing;
    perform identidad.evento(new.id, 'registro');
    return new;
end $$;

create or replace function identidad.al_cambiar_usuario() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    if old.email_confirmed_at is null and new.email_confirmed_at is not null then
        update public.perfiles set estado = 'ACTIVE', estado_desde = now(), cambiado = now()
            where id = new.id and estado = 'PENDING_VERIFICATION';
        perform identidad.evento(new.id, 'correo_verificado');
    end if;
    if old.email is distinct from new.email and old.email is not null then
        perform identidad.evento(new.id, 'correo_cambiado');     -- sin el correo: lo dice auth.users
    end if;
    if old.encrypted_password is distinct from new.encrypted_password and old.encrypted_password is not null then
        perform identidad.evento(new.id, 'contrasena_cambiada');
    end if;
    return new;
end $$;

drop trigger if exists identidad_al_crear on auth.users;
create trigger identidad_al_crear after insert on auth.users
    for each row execute function identidad.al_crear_usuario();
drop trigger if exists identidad_al_cambiar on auth.users;
create trigger identidad_al_cambiar after update on auth.users
    for each row execute function identidad.al_cambiar_usuario();

-- Usuarios que ya existían antes de la 004 (hoy ninguno: Auth está sin usar): su perfil.
insert into public.perfiles (id, estado)
select u.id, case when u.email_confirmed_at is null then 'PENDING_VERIFICATION' else 'ACTIVE' end
from auth.users u on conflict (id) do nothing;

-- ------------------------------------------------------------------------------------------- lo que llama `cuenta`
-- Perfil privado completo (ID-06).
create or replace function identidad.perfil(uid uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select to_jsonb(p) - 'estado_motivo' from public.perfiles p where p.id = uid
$$;

-- Guardar lo editable. Estado, baja y condiciones no se cambian por aquí.
create or replace function identidad.perfil_guardar(uid uuid, datos jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
    editables text[] := array['nombre','apellidos','nombre_publico','descripcion','pais','idioma','zona_horaria',
                              'contacto','publico','preferencias','publicado_oculto'];
    k text;
begin
    for k in select jsonb_object_keys(datos) loop
        if not k = any(editables) then
            raise exception 'campo_no_valido' using errcode = '22023', detail = k;
        end if;
    end loop;
    update public.perfiles p set
        nombre = coalesce(datos ->> 'nombre', p.nombre),
        apellidos = coalesce(datos ->> 'apellidos', p.apellidos),
        nombre_publico = coalesce(datos ->> 'nombre_publico', p.nombre_publico),
        descripcion = coalesce(datos ->> 'descripcion', p.descripcion),
        pais = case when datos ? 'pais' then nullif(datos ->> 'pais', '') else p.pais end,
        idioma = coalesce(datos ->> 'idioma', p.idioma),
        zona_horaria = coalesce(datos ->> 'zona_horaria', p.zona_horaria),
        contacto = coalesce(datos -> 'contacto', p.contacto),
        publico = case when datos ? 'publico'
                       then array(select jsonb_array_elements_text(datos -> 'publico')) else p.publico end,
        preferencias = coalesce(datos -> 'preferencias', p.preferencias),
        publicado_oculto = coalesce((datos ->> 'publicado_oculto')::boolean, p.publicado_oculto),
        cambiado = now()
    where p.id = uid;
    return identidad.perfil(uid);
end $$;

-- Foto: solo la ruta dentro de `avatares/<usuario>/` (la imagen la sanea la función antes, ES-20).
create or replace function identidad.foto_poner(uid uuid, ruta text) returns void
language plpgsql volatile security definer set search_path = '' as $$
begin
    if ruta is not null and ruta not like 'avatares/' || uid::text || '/%' then
        raise exception 'formato' using errcode = '22023';
    end if;
    insert into identidad.archivos_por_borrar (ruta, motivo)       -- la foto de antes se quita de Storage
        select p.foto, 'foto_cambiada' from public.perfiles p
        where p.id = uid and p.foto is not null and p.foto is distinct from ruta
    on conflict do nothing;
    update public.perfiles set foto = ruta, cambiado = now() where id = uid;
end $$;

-- Alias (D-262). Minúsculas, 3–30, letras, números y guiones sueltos entre ellos. Ocupado, reservado o retenido
-- dan el mismo error, `alias_ocupado`: no se dice de quién es. Tope: 3 cambios en 365 días (elegir el primero no
-- cuenta). El que se deja queda retenido 30 días para su dueño. Vacío o null = quitarlo (cuenta como cambio).
create or replace function identidad.alias_poner(uid uuid, alias text) returns text
language plpgsql volatile security definer set search_path = '' as $$
#variable_conflict use_column
declare
    a text := nullif(lower(btrim(coalesce(alias_poner.alias, ''))), '');
    actual text;
begin
    select p.alias into actual from public.perfiles p where p.id = uid for update;
    if not found then raise exception 'no_existe' using errcode = 'P0002'; end if;
    if a is not distinct from actual then return actual; end if;
    if a is not null and (length(a) not between 3 and 30 or a !~ '^[a-z0-9]+(-[a-z0-9]+)*$') then
        raise exception 'alias_no_valido' using errcode = '22023';
    end if;
    if actual is not null and (select count(*) from identidad.alias_cambios c
                               where c.usuario_id = uid and c.cuando > now() - interval '365 days') >= 3 then
        raise exception 'alias_tope' using errcode = 'P0001';
    end if;
    if a is not null and (
        exists (select 1 from identidad.alias_reservados r where r.alias = a)
        or exists (select 1 from identidad.alias_retenidos t
                   where t.alias = a and t.hasta > now() and t.usuario_id is distinct from uid)
        or exists (select 1 from public.perfiles p where p.alias = a and p.id <> uid)) then
        raise exception 'alias_ocupado' using errcode = 'P0001';
    end if;
    delete from identidad.alias_retenidos t where t.alias = a;          -- el suyo, o uno ya caducado
    if actual is not null then
        insert into identidad.alias_retenidos (alias, usuario_id, hasta) values (actual, uid, now() + interval '30 days')
        on conflict (alias) do update set usuario_id = excluded.usuario_id, hasta = excluded.hasta;
        insert into identidad.alias_cambios (usuario_id) values (uid);
    end if;
    begin
        update public.perfiles set alias = a, cambiado = now() where id = uid;
    exception when unique_violation then                               -- otra persona lo tomó a la vez
        raise exception 'alias_ocupado' using errcode = 'P0001';
    end;
    perform identidad.evento(uid, 'alias_cambiado', null, null, '', jsonb_build_object('alias', a));
    return a;
end $$;

-- Antes de que se borre un perfil (la cascada desde auth.users): apuntar su foto para Storage y retener su alias
-- 30 días. Las tablas del portfolio harán lo mismo con sus archivos (un disparador «before delete» que inserte
-- en identidad.archivos_por_borrar), así la limpieza no depende de filas que ya no existen.
create or replace function identidad.al_borrar_perfil() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    if old.foto is not null then
        insert into identidad.archivos_por_borrar (ruta, motivo) values (old.foto, 'cuenta_borrada')
        on conflict do nothing;
    end if;
    if old.alias is not null then
        insert into identidad.alias_retenidos (alias, usuario_id, hasta) values (old.alias, null, now() + interval '30 days')
        on conflict (alias) do update set usuario_id = null, hasta = excluded.hasta;
    end if;
    return old;
end $$;
drop trigger if exists identidad_al_borrar_perfil on public.perfiles;
create trigger identidad_al_borrar_perfil before delete on public.perfiles
    for each row execute function identidad.al_borrar_perfil();

-- Cola de Storage para «limpiar»: hasta n rutas (cuenta el intento) y, cuando están quitadas, sacarlas.
create or replace function identidad.archivos_pendientes(n integer) returns text[]
language sql volatile security definer set search_path = '' as $$
    with x as (select a.ruta from identidad.archivos_por_borrar a order by a.intentos, a.creado
               limit least(greatest(coalesce(n, 100), 1), 1000) for update skip locked)
    , u as (update identidad.archivos_por_borrar a set intentos = a.intentos + 1 from x where a.ruta = x.ruta
            returning a.ruta)
    select coalesce(array_agg(u.ruta), '{}') from u
$$;
create or replace function identidad.archivos_borrados(rutas text[]) returns integer
language sql volatile security definer set search_path = '' as $$
    with d as (delete from identidad.archivos_por_borrar a where a.ruta = any(rutas) returning 1)
    select count(*)::integer from d
$$;

-- Dar de alta el dispositivo de una sesión. Idempotente (R-13): la misma sesión devuelve el mismo, nuevo = false.
create or replace function identidad.registrar_dispositivo(uid uuid, sesion uuid, tipo text, app text,
                                                           version text, nombre text, huella text default null)
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
    d public.dispositivos;
    es_nuevo boolean := false;
begin
    if not exists (select 1 from auth.sessions s where s.id = sesion and s.user_id = uid) then
        raise exception 'sin_sesion' using errcode = '28000';
    end if;
    select * into d from public.dispositivos x where x.sesion_id = sesion for update;
    if not found then
        insert into public.dispositivos (usuario_id, sesion_id, tipo, app, version, nombre, equipo_huella)
        values (uid, sesion, tipo, app, left(coalesce(version, ''), 40), left(coalesce(nombre, ''), 80), huella)
        on conflict (sesion_id) where sesion_id is not null do nothing
        returning * into d;
        if d.id is null then                      -- otra llamada a la vez lo creó: es el mismo
            select * into d from public.dispositivos x where x.sesion_id = sesion;
        else
            es_nuevo := true;
            perform identidad.evento(uid, 'dispositivo_vinculado', d.id);
        end if;
    else
        update public.dispositivos x set version = left(coalesce(registrar_dispositivo.version, ''), 40),
               ultimo_uso = now() where x.id = d.id;
    end if;
    return jsonb_build_object('dispositivo_id', d.id, 'nuevo', es_nuevo);
end $$;

-- «Se usó»: como mucho una escritura cada 5 minutos (R-12).
create or replace function identidad.tocar(sesion uuid) returns void
language sql volatile security definer set search_path = '' as $$
    update public.dispositivos set ultimo_uso = now()
    where sesion_id = sesion and ultimo_uso < now() - interval '5 min'
$$;

-- Mis dispositivos y sesiones, con cuál es el actual. Qué equipo de licencia ocupa cada uno lo dice LICENSING
-- (`equipos.dispositivo_id`, migración 005): la 004 no sabe nada de licencias.
create or replace function identidad.sesiones(uid uuid, actual uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object(
        'dispositivo_id', d.id, 'nombre', d.nombre, 'tipo', d.tipo, 'app', d.app, 'version', d.version,
        'vinculado', d.vinculado, 'ultimo_uso', d.ultimo_uso,
        'actual', d.sesion_id is not distinct from actual) order by d.ultimo_uso desc), '[]'::jsonb)
    from public.dispositivos d where d.usuario_id = uid and d.estado = 'activo'
$$;

create or replace function identidad.dispositivo_renombrar(uid uuid, dispositivo uuid, nombre text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
begin
    update public.dispositivos d set nombre = left(trim(dispositivo_renombrar.nombre), 80)
        where d.id = dispositivo and d.usuario_id = uid and d.estado = 'activo';
    if not found then raise exception 'no_existe' using errcode = 'P0002'; end if;
    return (select to_jsonb(d) - 'equipo_huella' - 'sesion_id' from public.dispositivos d where d.id = dispositivo);
end $$;

-- Revocar: se borra su sesión de Auth (sus tokens de renovación dejan de valer) y queda marcado (ID-08).
create or replace function identidad.dispositivo_revocar(uid uuid, dispositivo uuid, por text default 'usuario')
returns void
language plpgsql volatile security definer set search_path = '' as $$
declare s uuid;
begin
    select d.sesion_id into s from public.dispositivos d
        where d.id = dispositivo and d.usuario_id = uid and d.estado = 'activo' for update;
    if not found then raise exception 'no_existe' using errcode = 'P0002'; end if;
    if s is not null then delete from auth.sessions where id = s and user_id = uid; end if;
    update public.dispositivos set estado = 'revocado', sesion_id = null, revocado = now(), revocado_por = por
        where id = dispositivo;
    perform identidad.evento(uid, 'dispositivo_revocado', dispositivo, null, '', jsonb_build_object('por', por));
end $$;

-- Tras cerrar sesiones en Auth (salir en todos, recuperación): los dispositivos sin sesión pasan a revocados.
create or replace function identidad.barrer_sesiones(uid uuid) returns integer
language plpgsql volatile security definer set search_path = '' as $$
declare n integer;
begin
    update public.dispositivos d set estado = 'revocado', sesion_id = null, revocado = now(),
           revocado_por = 'seguridad'
     where d.usuario_id = uid and d.estado = 'activo'
       and (d.sesion_id is null or not exists (select 1 from auth.sessions s where s.id = d.sesion_id));
    get diagnostics n = row_count;
    return n;
end $$;

-- Cerrar las demás sesiones (tras recuperar la contraseña, o «salir en todos menos aquí»).
create or replace function identidad.cerrar_otras(uid uuid, actual uuid) returns integer
language plpgsql volatile security definer set search_path = '' as $$
declare n integer;
begin
    delete from auth.sessions where user_id = uid and id is distinct from actual;
    get diagnostics n = row_count;
    perform identidad.barrer_sesiones(uid);
    perform identidad.evento(uid, 'cierre_todas', null, null, '', jsonb_build_object('sesiones', n));
    return n;
end $$;

create or replace function identidad.eventos(uid uuid, desde timestamptz, limite integer) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object('tipo', e.tipo, 'cuando', e.cuando,
                                                 'dispositivo', e.dispositivo_id, 'detalle', e.detalle)
                    order by e.cuando desc), '[]'::jsonb)
    from (select * from public.eventos_seguridad x
          where x.usuario_id = uid and (desde is null or x.cuando >= desde)
          order by x.cuando desc limit least(greatest(coalesce(limite, 50), 1), 100)) e
$$;

-- Baja en dos tiempos (ID-11). El plazo lo decide David: la función `cuenta` no llama aquí sin él.
create or replace function identidad.baja_pedir(uid uuid, dias integer) returns timestamptz
language plpgsql volatile security definer set search_path = '' as $$
declare fin timestamptz := now() + make_interval(days => dias);
begin
    if dias is null or dias < 1 then raise exception 'pendiente_decision' using errcode = '22023'; end if;
    -- lo publicado se oculta al momento (D-262); cancelar la baja no lo vuelve a enseñar
    update public.perfiles set estado = 'DEACTIVATION_PENDING', estado_desde = now(), baja_efectiva = fin,
           publicado_oculto = true, cambiado = now() where id = uid and estado = 'ACTIVE';
    if not found then raise exception 'cuenta_inactiva' using errcode = 'P0001'; end if;
    perform identidad.evento(uid, 'baja_pedida', null, null, '', jsonb_build_object('efectiva', fin));
    return fin;
end $$;

create or replace function identidad.baja_cancelar(uid uuid) returns void
language plpgsql volatile security definer set search_path = '' as $$
begin
    update public.perfiles set estado = 'ACTIVE', estado_desde = now(), baja_efectiva = null, cambiado = now()
     where id = uid and estado = 'DEACTIVATION_PENDING' and baja_efectiva > now();
    if not found then raise exception 'fuera_de_plazo' using errcode = 'P0001'; end if;
    perform identidad.evento(uid, 'baja_cancelada');
end $$;

-- Suspender o reactivar (solo administración). Al suspender se cierran sus sesiones.
create or replace function identidad.suspender(uid uuid, motivo text) returns void
language plpgsql volatile security definer set search_path = '' as $$
begin
    update public.perfiles set estado = 'SUSPENDED', estado_motivo = left(coalesce(motivo, ''), 300),
           estado_desde = now(), cambiado = now() where id = uid;
    if not found then raise exception 'no_existe' using errcode = 'P0002'; end if;
    delete from auth.sessions where user_id = uid;
    perform identidad.barrer_sesiones(uid);
    perform identidad.evento(uid, 'cuenta_suspendida');
end $$;

create or replace function identidad.reactivar(uid uuid) returns void
language plpgsql volatile security definer set search_path = '' as $$
begin
    update public.perfiles set estado = 'ACTIVE', estado_motivo = '', estado_desde = now(), cambiado = now()
     where id = uid and estado = 'SUSPENDED';
    if not found then raise exception 'no_existe' using errcode = 'P0002'; end if;
    perform identidad.evento(uid, 'cuenta_reactivada');
end $$;

-- Bajas cuyo plazo ha vencido: la función `cuenta` (acción programada) las borra con la API de Auth.
create or replace function identidad.bajas_vencidas() returns setof uuid
language sql stable security definer set search_path = '' as $$
    select p.id from public.perfiles p where p.estado = 'DEACTIVATION_PENDING' and p.baja_efectiva <= now()
$$;

-- Sin confirmar tras N días: la función `cuenta` (acción programada) los borra con la API de Auth.
create or replace function identidad.sin_confirmar(dias integer) returns setof uuid
language sql stable security definer set search_path = '' as $$
    select u.id from auth.users u join public.perfiles p on p.id = u.id
    where u.email_confirmed_at is null and p.estado = 'PENDING_VERIFICATION'
      and u.created_at < now() - make_interval(days => greatest(dias, 1))
$$;

-- Exportar mis datos (sin tokens ni huellas).
create or replace function identidad.exportar(uid uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'perfil', identidad.perfil(uid),
        'dispositivos', coalesce((select jsonb_agg(to_jsonb(d) - 'equipo_huella' - 'sesion_id')
                                  from public.dispositivos d where d.usuario_id = uid), '[]'::jsonb),
        'eventos', identidad.eventos(uid, null, 100))
$$;

-- ------------------------------------------------------------------------------------------- permisos
-- Por defecto nadie ejecuta las funciones de `identidad`; se abren solo las que hacen falta.
revoke all on schema identidad from public;
revoke all on all functions in schema identidad from public;
grant usage on schema identidad to authenticated, service_role, anon;
grant execute on all functions in schema identidad to service_role;
grant execute on function identidad.activa(uuid) to authenticated;
grant execute on function identidad.perfil_publico(uuid) to anon, authenticated;
grant execute on function identidad.perfil_por_alias(text) to anon, authenticated;
grant execute on function identidad.publicado_visible(uuid) to authenticated;
revoke all on identidad.alias_reservados, identidad.alias_retenidos, identidad.alias_cambios,
              identidad.archivos_por_borrar from public, anon, authenticated;

-- La persona lee lo suyo (las webs pueden leer por PostgREST); nadie escribe salvo por las funciones.
revoke all on public.perfiles, public.dispositivos, public.eventos_seguridad, public.limites from anon, authenticated;
grant select on public.perfiles, public.dispositivos, public.eventos_seguridad to authenticated;

drop policy if exists perfiles_mio on public.perfiles;
create policy perfiles_mio on public.perfiles for select to authenticated using (id = (select auth.uid()));
drop policy if exists dispositivos_mios on public.dispositivos;
create policy dispositivos_mios on public.dispositivos for select to authenticated
    using (usuario_id = (select auth.uid()));
drop policy if exists eventos_mios on public.eventos_seguridad;
create policy eventos_mios on public.eventos_seguridad for select to authenticated
    using (usuario_id = (select auth.uid()));

commit;
