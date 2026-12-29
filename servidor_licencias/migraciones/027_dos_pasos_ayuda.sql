-- 027 · Dos pasos, trozo D (D-491): ayudar desde el backoffice a quien se quedó fuera. SIN APLICAR: la aplica David.
--
-- Quien ha perdido el móvil y los códigos ya puede pedir la retirada él mismo (3 días de espera, con avisos y un enlace
-- para pararla: 023). El backoffice solo añade una cosa: ACORTAR esa espera (como poco 24 horas), y para eso hacen
-- falta DOS personas del backoffice distintas:
--   1) una propone (soporte o el dueño) con el motivo y cómo ha comprobado quién es (`comprobado`);
--   2) otra distinta, con el permiso de aprobar (solo el dueño), la aprueba en 48 horas o caduca.
-- Al aprobar se para la retirada que hubiera y empieza otra con la espera elegida, que se completa desde cualquier
-- sesión que entre con la contraseña pasado el plazo (`sesion` vacía); a la persona le llega un correo con el enlace para
-- pararla (su huella es SHA-256: el token tiene 256 bits al azar) y los recordatorios de siempre. Engañar a una sola
-- persona no basta; engañar a dos tampoco quita nada en el acto: la dueña de verdad tiene al menos 24 horas para
-- pararla con el enlace o entrando con su código. A quien tiene un rol del backoffice no se le ayuda así (`es_admin`).
-- Todo queda en `admin_auditoria` (la función admin) y en los eventos de la cuenta.
--
-- Necesita la 023 y la 024. No toca la 003, `ajustes` ni las tablas de Auth (solo las lee). Idempotente. Reversible con
-- 027_dos_pasos_ayuda_down.sql (se niega si hay una retirada ayudada en marcha).

begin;

create table if not exists licencia.dos_pasos_ayudas (
    id             bigserial primary key,
    cuenta         uuid not null references auth.users(id) on delete cascade,
    propuesta_por  uuid not null,
    motivo         text not null check (length(trim(motivo)) >= 5),
    comprobado     text not null check (comprobado in ('factura', 'correo', 'videollamada', 'documento', 'otro')),
    espera_horas   integer not null check (espera_horas between 24 and 72),
    creada         timestamptz not null default now(),
    caduca         timestamptz not null default now() + interval '48 hours',
    aprobada_por   uuid,
    aprobada       timestamptz,
    rechazada_por  uuid,
    rechazada      timestamptz,
    retirada_id    bigint
);
create unique index if not exists dos_pasos_ayudas_una_viva on licencia.dos_pasos_ayudas (cuenta)
    where aprobada is null and rechazada is null;
alter table licencia.dos_pasos_ayudas enable row level security;
revoke all on licencia.dos_pasos_ayudas from public, anon, authenticated;

-- Una retirada ayudada no está atada a la sesión que la pidió.
alter table identidad.retiradas alter column sesion drop not null;
alter table identidad.retiradas add column if not exists ayuda bigint;

create or replace function identidad.retirada_completar(uid uuid, sesion uuid) returns text
language plpgsql volatile security definer set search_path = '' as $$
declare r record;
begin
    select * into r from identidad.retiradas x where x.uid = retirada_completar.uid and x.parada is null
       and x.completada is null;
    if not found then return 'no_existe'; end if;
    if r.sesion is not null and r.sesion <> sesion then return 'otra_sesion'; end if;
    if r.efectiva > now() then return 'pronto'; end if;
    perform identidad._fijar_primer(uid);
    update identidad.retiradas set completada = now() where id = r.id;
    insert into identidad.recuperaciones (uid, sesion, por) values (uid, sesion, 'retirada')
        on conflict on constraint recuperaciones_pkey do update set sesion = excluded.sesion, desde = now(), por = 'retirada';
    perform identidad.cerrar_otras(uid, sesion);            -- nadie más sigue dentro mientras se pone el móvil (G3)
    delete from identidad.codigos_recuperacion c where c.uid = retirada_completar.uid;
    perform identidad.evento(uid, 'retirada_hecha');
    return 'ok';
end $$;

-- Lo que el backoffice puede ver de los dos pasos de una cuenta: nada secreto (ni factores ni huellas).
create or replace function licencia.admin_dos_pasos(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'tiene', identidad.factor_verificado(cuenta),
        'codigos', (select count(*) from identidad.codigos_recuperacion c where c.uid = cuenta and c.usado is null),
        'es_admin', exists (select 1 from public.admin_roles r where r.usuario_id = cuenta),
        'retirada', (select jsonb_build_object('pedida', x.pedida, 'efectiva', x.efectiva, 'ayudada', x.ayuda is not null)
                       from identidad.retiradas x where x.uid = cuenta and x.parada is null and x.completada is null),
        'ayudas', coalesce((select jsonb_agg(jsonb_build_object('id', a.id, 'creada', a.creada, 'caduca', a.caduca,
                       'propuesta_por', a.propuesta_por, 'propuesta_correo', u.email, 'motivo', a.motivo,
                       'comprobado', a.comprobado, 'espera_horas', a.espera_horas, 'aprobada', a.aprobada,
                       'rechazada', a.rechazada,
                       'estado', case when a.aprobada is not null then 'aprobada' when a.rechazada is not null then 'rechazada'
                                      when a.caduca < now() then 'caducada' else 'pendiente' end)
                       order by a.creada desc)
                     from (select * from licencia.dos_pasos_ayudas y where y.cuenta = admin_dos_pasos.cuenta
                            order by y.creada desc limit 10) a
                     left join auth.users u on u.id = a.propuesta_por), '[]'::jsonb))
     where exists (select 1 from auth.users where id = cuenta)
$$;

-- Las que esperan a otra persona (para Inicio y la lista), sin las caducadas.
create or replace function licencia.admin_ayudas() returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object('id', a.id, 'cuenta', a.cuenta, 'correo', v.email,
               'propuesta_por', a.propuesta_por, 'propuesta_correo', u.email, 'motivo', a.motivo,
               'comprobado', a.comprobado, 'espera_horas', a.espera_horas, 'creada', a.creada, 'caduca', a.caduca)
           order by a.creada), '[]'::jsonb)
      from licencia.dos_pasos_ayudas a
      left join auth.users u on u.id = a.propuesta_por
      left join auth.users v on v.id = a.cuenta
     where a.aprobada is null and a.rechazada is null and a.caduca > now()
$$;

create or replace function licencia.admin_ayuda_proponer(cuenta uuid, quien uuid, motivo text, comprobado text,
                                                       espera_horas integer) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare i bigint;
begin
    if length(trim(coalesce(motivo, ''))) < 5 then raise exception 'falta_motivo'; end if;
    if comprobado is null or comprobado not in ('factura', 'correo', 'videollamada', 'documento', 'otro') then
        raise exception 'peticion';
    end if;
    if espera_horas is null or espera_horas < 24 or espera_horas > 72 then raise exception 'peticion'; end if;
    if not exists (select 1 from auth.users where id = cuenta) then raise exception 'no_existe'; end if;
    if cuenta = quien then raise exception 'a_ti_mismo'; end if;
    if exists (select 1 from public.admin_roles r where r.usuario_id = cuenta) then raise exception 'es_admin'; end if;
    if not identidad.factor_verificado(cuenta)                -- o una recuperación a medias sin móvil (G4)
       and not exists (select 1 from identidad.recuperaciones r where r.uid = cuenta) then
        raise exception 'sin_factor';
    end if;
    -- una caducada deja sitio a otra
    update licencia.dos_pasos_ayudas a set rechazada = now(), rechazada_por = null
     where a.cuenta = admin_ayuda_proponer.cuenta and a.aprobada is null and a.rechazada is null and a.caduca <= now();
    if exists (select 1 from licencia.dos_pasos_ayudas a where a.cuenta = admin_ayuda_proponer.cuenta
                and a.aprobada is null and a.rechazada is null) then
        raise exception 'ayuda_pendiente';
    end if;
    insert into licencia.dos_pasos_ayudas (cuenta, propuesta_por, motivo, comprobado, espera_horas)
        values (cuenta, quien, trim(motivo), comprobado, espera_horas) returning id into i;
    perform identidad.evento(cuenta, 'ayuda_propuesta', null, null, '', jsonb_build_object('ayuda', i));
    return jsonb_build_object('id', i, 'cuenta', cuenta, 'espera_horas', espera_horas);
end $$;

-- Aprobar: otra persona, a tiempo y con la cuenta aún con factor. Devuelve a quién escribir y cuándo se quita.
create or replace function licencia.admin_ayuda_aprobar(ayuda bigint, quien uuid, huella_parar text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare a record; fin timestamptz; rid bigint;
begin
    if huella_parar is null or huella_parar !~ '^[0-9a-f]{64}$' then raise exception 'formato'; end if;
    select * into a from licencia.dos_pasos_ayudas x where x.id = ayuda for update;
    if not found then raise exception 'no_existe'; end if;
    if a.aprobada is not null or a.rechazada is not null then raise exception 'ya_decidida'; end if;
    if a.caduca <= now() then raise exception 'caducada'; end if;
    if a.propuesta_por = quien then raise exception 'misma_persona'; end if;      -- hacen falta dos
    if a.cuenta = quien then raise exception 'a_ti_mismo'; end if;
    if exists (select 1 from public.admin_roles r where r.usuario_id = a.cuenta) then raise exception 'es_admin'; end if;
    if not identidad.factor_verificado(a.cuenta)
       and not exists (select 1 from identidad.recuperaciones r where r.uid = a.cuenta) then
        raise exception 'sin_factor';
    end if;
    update identidad.retiradas r set parada = now(), parada_por = 'ayuda'
     where r.uid = a.cuenta and r.parada is null and r.completada is null;
    fin := now() + make_interval(hours => a.espera_horas);
    insert into identidad.retiradas (uid, sesion, efectiva, huella_parar, ayuda)
        values (a.cuenta, null, fin, huella_parar, a.id) returning id into rid;
    update licencia.dos_pasos_ayudas set aprobada = now(), aprobada_por = quien, retirada_id = rid where id = a.id;
    perform identidad.evento(a.cuenta, 'retirada_ayudada', null, null, '', jsonb_build_object('ayuda', a.id));
    return jsonb_build_object('id', a.id, 'cuenta', a.cuenta, 'efectiva', fin,
                              'correo', (select u.email from auth.users u where u.id = a.cuenta));
end $$;

-- Si el correo no sale, la aprobación no vale: se deshace (la retirada se para; la ayuda queda rechazada, con nota).
create or replace function licencia.admin_ayuda_anular(ayuda bigint) returns void
language plpgsql volatile security definer set search_path = '' as $$
begin
    update identidad.retiradas r set parada = now(), parada_por = 'sin_correo'
     where r.ayuda = admin_ayuda_anular.ayuda and r.parada is null and r.completada is null;
    update licencia.dos_pasos_ayudas set rechazada = now(), aprobada = null, aprobada_por = null
     where id = admin_ayuda_anular.ayuda;
end $$;

create or replace function licencia.admin_ayuda_rechazar(ayuda bigint, quien uuid) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare a record;
begin
    select * into a from licencia.dos_pasos_ayudas x where x.id = ayuda for update;
    if not found then raise exception 'no_existe'; end if;
    if a.aprobada is not null or a.rechazada is not null then raise exception 'ya_decidida'; end if;
    update licencia.dos_pasos_ayudas set rechazada = now(), rechazada_por = quien where id = a.id;
    return jsonb_build_object('id', a.id, 'cuenta', a.cuenta);
end $$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('admin_dos_pasos', 'admin_ayudas', 'admin_ayuda_proponer',
                 'admin_ayuda_aprobar', 'admin_ayuda_anular', 'admin_ayuda_rechazar') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
    revoke all on function identidad.retirada_completar(uuid, uuid) from public, anon, authenticated;
    grant execute on function identidad.retirada_completar(uuid, uuid) to service_role;
end $$;

commit;
