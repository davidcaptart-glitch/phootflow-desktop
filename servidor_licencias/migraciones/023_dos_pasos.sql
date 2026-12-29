-- 023 · Verificación en dos pasos (D-491), piezas A y B. SIN APLICAR: la aplica David.
--
-- A) El hueco: quien tiene un factor verificado necesita el código también en las funciones (`cuenta`, `tienda`,
--    `licencias`), no solo en la pantalla. `identidad.segundo_paso(uid, sesion)` lo decide con lo que guarda Auth (el
--    nivel de la sesión `auth.sessions.aal` y los factores `auth.mfa_factors`), no con lo que diga el token:
--      ok           puede seguir
--      codigo       tiene factor y esta sesión no pasó el código
--      poner_movil  usó una recuperación desde ESTA sesión: solo puede poner un móvil nuevo
--      recuperar    hay una recuperación a medias de OTRA sesión: desde aquí solo se puede retomar (otro código o la
--                   retirada). Un móvil puesto por otra sesión durante la recuperación no la termina (G3, G4)
--      activar      todos lo necesitan (modo «todos», pasada la fecha) y aún no lo tiene
--    Las sesiones del programa llegan por el servidor OAuth de Auth y la documentación no dice si conservan `aal2`. Por
--    eso «Permitir» pasa por `cuenta` (`identidad.consentir`, que exige `aal2` a quien tiene factor) y queda atado a ESA
--    petición: se guarda la huella (HMAC de la función) del código de autorización que Auth da para el programa. El
--    programa, tras cambiarlo por su sesión, lo enseña una vez (`consentimiento_usar`) y solo esa sesión hereda el
--    permiso, en `consentimiento_min` minutos. Otra sesión abierta en ese rato con la contraseña no lo tiene (G2), y
--    quien autorice saltándose `cuenta` obtiene una sesión que nadie acepta.
--    No se cierra nada abierto: las sesiones de antes del primer factor de la persona siguen valiendo (D-491.4).
-- B) Códigos de recuperación (10, solo su huella HMAC, un uso; usar uno quita el móvil en la función y deja poner otro
--    solo desde esa sesión) y retirada sin nada en `retirada_dias` (3) días, con enlace para pararla (solo la huella del
--    enlace se guarda) y avisos por correo. Una recuperación nunca da el código del móvil: el backoffice (que pide un
--    TOTP de menos de una hora) sigue cerrado.
--
-- Interruptor: `identidad.dos_pasos_config.modo` = apagado | con_factor (al aplicarla: cierra el hueco) | todos (lo
-- obligatorio, D-491.4: necesita `obligatorio_desde`; antes de esa fecha solo avisa). Nada lo pone en «todos».
-- Necesita la 004. No toca la 003, `ajustes` ni las tablas de Auth (solo las lee). Idempotente. Reversible con
-- 023_dos_pasos_down.sql (se niega si hay códigos o retiradas en marcha).

create table if not exists identidad.dos_pasos_config (
    k         text primary key,
    v         jsonb not null,
    nota      text not null default '',
    cambiada  timestamptz not null default now()
);
revoke all on identidad.dos_pasos_config from public, anon, authenticated;
insert into identidad.dos_pasos_config (k, v, nota) values
    ('modo', '"con_factor"', 'apagado | con_factor | todos. «todos» = obligatorio para todos desde obligatorio_desde'),
    ('obligatorio_desde', 'null', 'Fecha (ISO) desde la que todos lo necesitan; los 30 días antes, solo aviso (D-491.4)'),
    ('aviso_dias', '30', 'Días de aviso antes de que sea obligatorio'),
    ('retirada_dias', '3', 'Espera para quitar el segundo paso sin móvil ni códigos (D-491.3)'),
    ('consentimiento_min', '10', 'Minutos en que la sesión nueva del programa hereda el «Permitir» con código')
on conflict (k) do nothing;

create or replace function identidad._dp(clave text) returns jsonb
language sql stable security definer set search_path = '' as $$
    select v from identidad.dos_pasos_config where k = clave
$$;

create table if not exists identidad.consentimientos (
    id         bigserial primary key,
    uid        uuid not null references auth.users(id) on delete cascade,
    sesion     uuid not null,                       -- la de la web que dio «Permitir» con el código
    huella     text not null check (huella ~ '^[0-9a-f]{64}$'),   -- HMAC del código de autorización de esa petición
    cuando     timestamptz not null default now(),
    usado_por  uuid                                 -- la sesión del programa que lo heredó (una sola)
);
create index if not exists consentimientos_uid on identidad.consentimientos (uid, cuando desc);

-- Cuándo tuvo la persona su primer factor (no cambia al poner otro móvil tras una recuperación): lo de antes no se
-- cierra; lo abierto después necesita el código.
create table if not exists identidad.primer_factor (
    uid    uuid primary key references auth.users(id) on delete cascade,
    desde  timestamptz not null
);

create table if not exists identidad.codigos_recuperacion (
    id      bigserial primary key,
    uid     uuid not null references auth.users(id) on delete cascade,
    huella  text not null check (huella ~ '^[0-9a-f]{64}$'),
    creado  timestamptz not null default now(),
    usado   timestamptz,
    unique (uid, huella)
);

create table if not exists identidad.recuperaciones (
    uid     uuid primary key references auth.users(id) on delete cascade,
    sesion  uuid not null,
    desde   timestamptz not null default now(),
    por     text not null check (por in ('codigo', 'retirada'))
);

create table if not exists identidad.retiradas (
    id           bigserial primary key,
    uid          uuid not null references auth.users(id) on delete cascade,
    sesion       uuid not null,
    pedida       timestamptz not null default now(),
    efectiva     timestamptz not null,
    huella_parar text not null check (huella_parar ~ '^[0-9a-f]{64}$'),
    ultimo_aviso timestamptz not null default now(),
    parada       timestamptz,
    parada_por   text,
    completada   timestamptz
);
create unique index if not exists retiradas_una_viva on identidad.retiradas (uid)
    where parada is null and completada is null;

alter table identidad.primer_factor enable row level security;
alter table identidad.consentimientos enable row level security;
alter table identidad.codigos_recuperacion enable row level security;
alter table identidad.recuperaciones enable row level security;
alter table identidad.retiradas enable row level security;
revoke all on identidad.primer_factor, identidad.consentimientos, identidad.codigos_recuperacion, identidad.recuperaciones, identidad.retiradas
    from public, anon, authenticated;

-- ------------------------------------------------------------------------------------------- A
create or replace function identidad.factor_verificado(uid uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select exists (select 1 from auth.mfa_factors f where f.user_id = uid and f.status::text = 'verified')
$$;

-- Apunta el primer factor (una vez): antes de mirar nada y antes de quitar uno en una recuperación.
create or replace function identidad._fijar_primer(u uuid) returns void
language sql volatile security definer set search_path = '' as $$
    insert into identidad.primer_factor (uid, desde)
    select u, min(f.created_at) from auth.mfa_factors f where f.user_id = u and f.status::text = 'verified'
    having min(f.created_at) is not null
    on conflict on constraint primer_factor_pkey do nothing
$$;

create or replace function identidad._obligatorio() returns boolean
language sql stable security definer set search_path = '' as $$
    select coalesce(identidad._dp('modo') #>> '{}', 'con_factor') = 'todos'
       and jsonb_typeof(identidad._dp('obligatorio_desde')) = 'string'
       and (identidad._dp('obligatorio_desde') #>> '{}')::timestamptz <= now()
$$;

create or replace function identidad.segundo_paso(uid uuid, sesion uuid) returns text
language plpgsql volatile security definer set search_path = '' as $$
declare
    modo text := coalesce(identidad._dp('modo') #>> '{}', 'con_factor');
    s record;
    rec record;
    primero timestamptz;
begin
    if modo = 'apagado' then return 'ok'; end if;
    select x.aal::text as aal, x.created_at into s from auth.sessions x where x.id = sesion and x.user_id = uid;
    if not found then                                          -- cerrada o de otra persona: lo dice sesion_valida, y
        -- aquí, por si acaso, nunca «ok» a una cuenta con móvil o a mitad de una recuperación
        if identidad.factor_verificado(uid)
           or exists (select 1 from identidad.recuperaciones r where r.uid = segundo_paso.uid) then
            return 'codigo';
        end if;
        return 'ok';
    end if;
    select * into rec from identidad.recuperaciones r where r.uid = segundo_paso.uid;
    if found then
        -- Sin factores, Auth deja poner uno a cualquier sesión con la contraseña. Solo termina la recuperación el móvil
        -- que pone la sesión que la empezó: Auth sube ESA sesión a aal2 al verificarlo (G3).
        if rec.sesion is distinct from sesion then
            return 'recuperar';
        end if;
        if not (s.aal = 'aal2' and exists (select 1 from auth.mfa_factors f where f.user_id = segundo_paso.uid
                    and f.status::text = 'verified' and f.updated_at >= rec.desde)) then
            return 'poner_movil';
        end if;
        delete from identidad.recuperaciones r where r.uid = segundo_paso.uid;   -- ya tiene el móvil nuevo
        perform identidad.evento(uid, 'recuperacion_hecha');
    end if;
    if identidad.factor_verificado(uid) then
        perform identidad._fijar_primer(uid);
        if s.aal = 'aal2' then
            -- entró con el código: si alguien había pedido quitarlo, era otra persona o ya no hace falta
            update identidad.retiradas r set parada = now(), parada_por = 'codigo'
             where r.uid = segundo_paso.uid and r.parada is null and r.completada is null;
            return 'ok';
        end if;
        select p.desde into primero from identidad.primer_factor p where p.uid = segundo_paso.uid;
        if s.created_at < primero then return 'ok'; end if;   -- abierta antes de tener el factor: no se cierra
        -- el «Permitir» de una petición concreta, ya reclamado por esta sesión con su código (consentimiento_usar)
        if exists (select 1 from identidad.consentimientos k where k.uid = segundo_paso.uid
                    and k.usado_por = segundo_paso.sesion) then
            return 'ok';
        end if;
        return 'codigo';
    end if;
    if identidad._obligatorio() then return 'activar'; end if;
    return 'ok';
end $$;

-- «Permitir» al programa: exige el código a quien tiene factor. Sin `huella`, solo lo comprueba (antes de preguntar a
-- Auth); con la huella del código de autorización que Auth acaba de dar, deja constancia para esa petición.
drop function if exists identidad.consentir(uuid, uuid);
create or replace function identidad.consentir(uid uuid, sesion uuid, huella text default null) returns text
language plpgsql volatile security definer set search_path = '' as $$
declare paso text := identidad.segundo_paso(uid, sesion);
begin
    if paso <> 'ok' then return paso; end if;
    -- `apagado` es la vuelta atrás de emergencia: lo abre todo, también «Permitir» (sin código ni apunte)
    if coalesce(identidad._dp('modo') #>> '{}', 'con_factor') = 'apagado' then return 'ok'; end if;
    if identidad.factor_verificado(uid) then
        if not exists (select 1 from auth.sessions x where x.id = sesion and x.user_id = uid and x.aal::text = 'aal2') then
            return 'codigo';                                 -- una sesión abierta antes del factor no da permiso
        end if;
        if huella is not null then
            if huella !~ '^[0-9a-f]{64}$' then raise exception 'formato'; end if;
            insert into identidad.consentimientos (uid, sesion, huella) values (uid, sesion, huella);
            perform identidad.evento(uid, 'programa_permitido');
        end if;
    end if;
    return 'ok';
end $$;

-- La sesión del programa enseña el código de autorización que acaba de cambiar (ya no vale para nada más): si es el
-- de un «Permitir» con código de los últimos `consentimiento_min` minutos, aún sin reclamar, y la sesión es posterior,
-- esta sesión lo hereda. Una vez.
create or replace function identidad.consentimiento_usar(uid uuid, sesion uuid, huella text) returns boolean
language plpgsql volatile security definer set search_path = '' as $$
declare
    minutos integer := coalesce((identidad._dp('consentimiento_min') #>> '{}')::integer, 10);
    n integer;
begin
    if huella !~ '^[0-9a-f]{64}$' then raise exception 'formato'; end if;
    update identidad.consentimientos k set usado_por = consentimiento_usar.sesion
      from auth.sessions x
     where k.uid = consentimiento_usar.uid and k.huella = consentimiento_usar.huella and k.usado_por is null
       and k.cuando >= now() - make_interval(mins => minutos)
       and x.id = consentimiento_usar.sesion and x.user_id = consentimiento_usar.uid and x.created_at >= k.cuando;
    get diagnostics n = row_count;
    if n > 0 then perform identidad.evento(uid, 'programa_vinculado'); end if;
    return n > 0;
end $$;

-- Lo que enseña la web y el programa (nunca un código).
create or replace function identidad.dos_pasos_estado(uid uuid, sesion uuid) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
    d jsonb;
    r record;
begin
    select * into r from identidad.retiradas x where x.uid = dos_pasos_estado.uid and x.parada is null
       and x.completada is null                               -- la de una sesión perdida no cuenta: se pide otra (P4)
       and (x.sesion is null or identidad._sesion_viva(x.sesion));
    d := identidad._dp('obligatorio_desde');
    return jsonb_build_object(
        'paso', identidad.segundo_paso(uid, sesion),
        'tiene', identidad.factor_verificado(uid),
        'codigos', (select count(*) from identidad.codigos_recuperacion c where c.uid = dos_pasos_estado.uid
                     and c.usado is null),
        'modo', coalesce(identidad._dp('modo') #>> '{}', 'con_factor'),
        'obligatorio_desde', case when coalesce(identidad._dp('modo') #>> '{}', '') = 'todos'
                                  and jsonb_typeof(d) = 'string' then d end,
        'retirada', case when r.id is null then null else jsonb_build_object('efectiva', r.efectiva,
                         'esta_sesion', r.sesion = dos_pasos_estado.sesion) end);
end $$;

-- ------------------------------------------------------------------------------------------- B: códigos
-- Las huellas las calcula la función (HMAC con su secreto); aquí nunca llega un código.
create or replace function identidad.codigos_guardar(uid uuid, huellas text[]) returns integer
language plpgsql volatile security definer set search_path = '' as $$
begin
    if cardinality(huellas) <> 10 or exists (select 1 from unnest(huellas) h where h !~ '^[0-9a-f]{64}$') then
        raise exception 'formato';
    end if;
    delete from identidad.codigos_recuperacion c where c.uid = codigos_guardar.uid;   -- los de antes ya no valen
    insert into identidad.codigos_recuperacion (uid, huella) select codigos_guardar.uid, h from unnest(huellas) h;
    perform identidad.evento(uid, 'codigos_nuevos');
    return 10;
end $$;

create or replace function identidad.codigo_usar(uid uuid, sesion uuid, huella text) returns boolean
language plpgsql volatile security definer set search_path = '' as $$
declare n integer;
begin
    update identidad.codigos_recuperacion c set usado = now()
     where c.uid = codigo_usar.uid and c.huella = codigo_usar.huella and c.usado is null;
    get diagnostics n = row_count;
    if n = 0 then
        perform identidad.evento(uid, 'codigo_recuperacion_fallo');
        return false;
    end if;
    perform identidad._fijar_primer(uid);
    insert into identidad.recuperaciones (uid, sesion, por) values (uid, sesion, 'codigo')
        on conflict on constraint recuperaciones_pkey do update set sesion = excluded.sesion, desde = now(), por = 'codigo';
    perform identidad.cerrar_otras(uid, sesion);            -- nadie más sigue dentro mientras se pone el móvil (G3)
    perform identidad.evento(uid, 'codigo_recuperacion_usado');
    return true;
end $$;

-- ------------------------------------------------------------------------------------------- B: retirada sin nada
-- ¿Sigue en uso esa sesión? Auth la renueva cada hora mientras está abierta (`updated_at`): un día sin renovarla =
-- perdida (se borró el navegador, se cerró). Para que una retirada pedida desde ella no se quede atascada (P4).
create or replace function identidad._sesion_viva(sesion uuid) returns boolean
language sql stable security definer set search_path = '' as $$
    select exists (select 1 from auth.sessions x where x.id = sesion
                    and coalesce(x.updated_at, x.created_at) > now() - interval '1 day');
$$;
revoke all on function identidad._sesion_viva(uuid) from public, anon, authenticated;

create or replace function identidad.retirada_pedir(uid uuid, sesion uuid, huella_parar text) returns timestamptz
language plpgsql volatile security definer set search_path = '' as $$
declare
    fin timestamptz := now() + make_interval(days => coalesce((identidad._dp('retirada_dias') #>> '{}')::integer, 3));
begin
    if huella_parar !~ '^[0-9a-f]{64}$' then raise exception 'formato'; end if;
    -- también a mitad de una recuperación que se quedó sin móvil y quizá sin códigos (G4): siempre hay salida
    if not identidad.factor_verificado(uid)
       and not exists (select 1 from identidad.recuperaciones r where r.uid = retirada_pedir.uid) then
        raise exception 'no_existe';
    end if;
    -- una pedida desde una sesión que ya no existe (se cerró, se borró el navegador) no se queda atascada: se
    -- para y se pide otra, con su plazo entero y su correo con «parar» (P4). Las de una sesión viva, no.
    update identidad.retiradas r set parada = now(), parada_por = 'sesion_perdida'
     where r.uid = retirada_pedir.uid and r.parada is null and r.completada is null and r.sesion is not null
       and not identidad._sesion_viva(r.sesion);
    if exists (select 1 from identidad.retiradas r where r.uid = retirada_pedir.uid and r.parada is null
                and r.completada is null) then
        raise exception 'pendiente_decision';                  -- ya hay una en marcha
    end if;
    insert into identidad.retiradas (uid, sesion, efectiva, huella_parar) values (uid, sesion, fin, huella_parar);
    perform identidad.evento(uid, 'retirada_pedida');
    return fin;
end $$;

-- Desde el enlace del correo (sin sesión): devuelve a quién era, o null.
create or replace function identidad.retirada_parar(huella_parar text) returns uuid
language plpgsql volatile security definer set search_path = '' as $$
declare u uuid;
begin
    update identidad.retiradas r set parada = now(), parada_por = 'enlace'
     where r.huella_parar = retirada_parar.huella_parar and r.parada is null and r.completada is null
     returning r.uid into u;
    if u is not null then perform identidad.evento(u, 'retirada_parada'); end if;
    return u;
end $$;

create or replace function identidad.retirada_parar_mia(uid uuid) returns boolean
language plpgsql volatile security definer set search_path = '' as $$
declare n integer;
begin
    update identidad.retiradas r set parada = now(), parada_por = 'cuenta'
     where r.uid = retirada_parar_mia.uid and r.parada is null and r.completada is null;
    get diagnostics n = row_count;
    if n > 0 then perform identidad.evento(uid, 'retirada_parada'); end if;
    return n > 0;
end $$;

-- Pasado el plazo, desde la misma sesión que la pidió: queda en «poner_movil» (la función quita el factor).
create or replace function identidad.retirada_completar(uid uuid, sesion uuid) returns text
language plpgsql volatile security definer set search_path = '' as $$
declare r record;
begin
    select * into r from identidad.retiradas x where x.uid = retirada_completar.uid and x.parada is null
       and x.completada is null;
    if not found then return 'no_existe'; end if;
    if r.sesion <> sesion then return 'otra_sesion'; end if;
    if r.efectiva > now() then return 'pronto'; end if;
    perform identidad._fijar_primer(uid);
    update identidad.retiradas set completada = now() where id = r.id;
    insert into identidad.recuperaciones (uid, sesion, por) values (uid, sesion, 'retirada')
        on conflict on constraint recuperaciones_pkey do update set sesion = excluded.sesion, desde = now(), por = 'retirada';
    perform identidad.cerrar_otras(uid, sesion);            -- G3
    delete from identidad.codigos_recuperacion c where c.uid = retirada_completar.uid;
    perform identidad.evento(uid, 'retirada_hecha');
    return 'ok';
end $$;

-- Para la vuelta programada: a quién recordar hoy que hay una retirada en marcha (como mucho una vez al día).
create or replace function identidad.retiradas_avisar() returns table (uid uuid, correo text, efectiva timestamptz)
language sql volatile security definer set search_path = '' as $$
    update identidad.retiradas r set ultimo_aviso = now()
      from auth.users u
     where u.id = r.uid and r.parada is null and r.completada is null and r.ultimo_aviso < now() - interval '20 hours'
    returning r.uid, u.email, r.efectiva
$$;

create or replace function identidad.correo_de(uid uuid) returns text
language sql stable security definer set search_path = '' as $$
    select u.email from auth.users u where u.id = uid
$$;

do $$
declare f text;
begin
    foreach f in array array[
        'identidad._dp(text)', 'identidad.factor_verificado(uuid)', 'identidad._fijar_primer(uuid)', 'identidad._obligatorio()',
        'identidad.segundo_paso(uuid,uuid)', 'identidad.consentir(uuid,uuid,text)',
        'identidad.consentimiento_usar(uuid,uuid,text)', 'identidad.dos_pasos_estado(uuid,uuid)',
        'identidad.codigos_guardar(uuid,text[])', 'identidad.codigo_usar(uuid,uuid,text)',
        'identidad.retirada_pedir(uuid,uuid,text)', 'identidad.retirada_parar(text)',
        'identidad.retirada_parar_mia(uuid)', 'identidad.retirada_completar(uuid,uuid)',
        'identidad.retiradas_avisar()', 'identidad.correo_de(uuid)'] loop
        execute format('revoke all on function %s from public, anon, authenticated', f);
        execute format('grant execute on function %s to service_role', f);
    end loop;
end $$;
