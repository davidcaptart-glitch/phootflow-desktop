-- 014 · LICENSING: la versión gratuita con la cuenta PHOOTFLOW, sin clave (fase 5), y la prueba una sola vez por PC
-- (D-290). Necesita la 012 (y con ella la 005, la 008 y la 010). No toca la 003 ni `ajustes`. Idempotente.
-- Reversible con 014_gratuita_cuenta_down.sql. NO APLICADA: la aplica David, y antes de desplegar la `licencias`
-- nueva (docs/licencias_web.md §1.5).
--
-- Qué hay:
--   · `licencias_config`: valores que se cambian sin migración. `placa_repetida` (3) y `huellas_conservar_dias`
--     (null = PENDIENTE: lo decide David con su asesor; mientras sea null no se borra nada).
--   · Señal 2 del PC: `huella2` = sha256("phootflow-placa|" + UUID de la placa) en `equipos` y `pruebas`. El
--     programa no la manda si la placa da un UUID de relleno. Las filas de antes quedan sin ella y valen con la 1.
--   · `equipos_gratuitos`: los PC que entran con la cuenta en la versión gratuita. Van **aparte** de `equipos`:
--     no cuentan en el límite de PCs ni ocupan un sitio de los de pago, y nada de lo que cuenta equipos cambia.
--   · La prueba, una vez por PC (`prueba_del_equipo`): está usada si coincide la placa (y es fiable) o si coincide
--     Windows y la placa también coincide o falta en un lado. Windows igual con otra placa = otro PC (clones).
--     Una placa que se ve en `placa_repetida` Windows distintos a la vez y en cuentas distintas deja de ser fiable
--     (lotes con el mismo UUID). «A la vez»: conectados después de que apareciera el más nuevo; quien formatea
--     para volver a probar deja de ver el Windows de antes, así que no la vuelve «no fiable».
--   · La prueba solo da sus derechos en el PC donde empezó (`prueba_aqui`): otro PC de la misma licencia va con lo
--     que se haya pagado, o en gratuita.
--   · `cuenta_licencia` y `cuenta_acceso`: el camino «cuenta» de la función `licencias` (sin clave).
--   · Backoffice: `admin_pruebas` y `admin_prueba_reabrir` (permiso `prueba.reabrir`, con motivo). Reabrir no
--     borra la fila: la marca con quién, cuándo y por qué.
--   · `huellas_purgar`: borra las pruebas sin cuenta pasado el plazo (si hay plazo).
-- Errores nuevos: los de siempre (peticion, cuenta_inactiva, no_existe) y `ya_reabierta`.

begin;

-- ------------------------------------------------------------------------------------------- valores
create table if not exists public.licencias_config (
    k         text primary key,
    v         jsonb not null,
    nota      text not null default '',
    cambiada  timestamptz not null default now()
);
alter table public.licencias_config enable row level security;
revoke all on public.licencias_config from anon, authenticated;
insert into public.licencias_config (k, v, nota) values
    ('placa_repetida', '3', 'Windows distintos a la vez, en cuentas distintas, para dar una placa por no fiable'),
    ('huellas_conservar_dias', 'null',
     'PENDIENTE (David con su asesor): días que se guardan las señales de una prueba sin cuenta tras su fin. '
     'null = no se borra nada')
on conflict (k) do nothing;

create or replace function licencia.config_int(clave text, defecto integer) returns integer
language sql stable security definer set search_path = '' as $$
    select coalesce((select case when jsonb_typeof(c.v) = 'number' then (c.v #>> '{}')::integer end
                       from public.licencias_config c where c.k = clave), defecto)
$$;

-- ------------------------------------------------------------------------------------------- columnas
alter table public.equipos add column if not exists huella2 text;
alter table public.pruebas
    add column if not exists huella2 text,
    add column if not exists reabierta timestamptz,
    add column if not exists reabierta_por text,
    add column if not exists reabierta_motivo text;
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'equipos_huella2_ok') then
        alter table public.equipos add constraint equipos_huella2_ok check (huella2 ~ '^[0-9a-f]{32,64}$');
    end if;
    if not exists (select 1 from pg_constraint where conname = 'pruebas_huella2_ok') then
        alter table public.pruebas add constraint pruebas_huella2_ok check (huella2 ~ '^[0-9a-f]{32,64}$');
    end if;
end $$;
-- Una prueba por cuenta y por PC lo decide ahora `prueba_del_equipo` (con las dos señales y las reabiertas): la
-- huella deja de ser única (un clon con otra placa puede probar) y la cuenta, solo entre las no reabiertas.
alter table public.pruebas drop constraint if exists pruebas_huella_key;
alter table public.pruebas drop constraint if exists pruebas_cuenta_id_key;
create unique index if not exists pruebas_cuenta_viva_idx on public.pruebas (cuenta_id)
    where reabierta is null and cuenta_id is not null;
create index if not exists pruebas_huella_idx on public.pruebas (huella);
create index if not exists pruebas_huella2_idx on public.pruebas (huella2) where huella2 is not null;
create index if not exists equipos_huella_idx on public.equipos (huella);
create index if not exists equipos_huella2_idx on public.equipos (huella2) where huella2 is not null;

-- Los PC en la versión gratuita. Borrar la cuenta los borra (nombre y versión incluidos): para no volver a probar
-- basta lo que queda en `pruebas`.
create table if not exists public.equipos_gratuitos (
    id          uuid primary key default gen_random_uuid(),
    cuenta_id   uuid not null references auth.users(id) on delete cascade,
    huella      text not null check (huella ~ '^[0-9a-f]{16,64}$'),
    huella2     text check (huella2 ~ '^[0-9a-f]{32,64}$'),
    nombre      text not null default '',
    version     text not null default '',
    motivo      text,                              -- null = no tiene nada pagado; «limite_equipos» = no cabía
    primera     timestamptz not null default now(),
    ultima      timestamptz not null default now(),
    unique (cuenta_id, huella)
);
create index if not exists equipos_gratuitos_huella_idx on public.equipos_gratuitos (huella);
create index if not exists equipos_gratuitos_huella2_idx on public.equipos_gratuitos (huella2) where huella2 is not null;
alter table public.equipos_gratuitos enable row level security;
revoke all on public.equipos_gratuitos from anon, authenticated;

-- ------------------------------------------------------------------------------------------- las dos señales
create or replace function licencia.h2(v text) returns text
language sql immutable set search_path = '' as $$
    select case when lower(trim(v)) ~ '^[0-9a-f]{32,64}$' then lower(trim(v)) end
$$;

-- ¿Se puede fiar uno de esta placa? No, si `placa_repetida` Windows distintos la han usado a la vez (conectados
-- después de que apareciera el más nuevo) y en más de una cuenta: es un lote de placas con el mismo UUID.
create or replace function licencia.placa_fiable(h2 text) returns boolean
language sql stable security definer set search_path = '' as $$
    with vistos as (
        select e.huella, e.primera, e.ultima, coalesce(e.usuario_id, l.cuenta_id)::text as quien
          from public.equipos e join public.licencias l on l.id = e.licencia_id where e.huella2 = placa_fiable.h2
        union all
        select g.huella, g.primera, g.ultima, g.cuenta_id::text from public.equipos_gratuitos g
         where g.huella2 = placa_fiable.h2
    ), por_pc as (
        select huella, min(primera) as desde, max(ultima) as hasta, array_agg(distinct quien) as quienes
          from vistos group by huella
    ), vivos as (
        select * from por_pc where hasta >= (select max(desde) from por_pc)
    )
    select placa_fiable.h2 is not null and not (
        (select count(*) from vivos) >= licencia.config_int('placa_repetida', 3)
        and (select count(distinct q) from vivos, unnest(quienes) q where q is not null) >= 2)
$$;

-- La prueba (no reabierta) que ya se hizo en este PC, o null.
create or replace function licencia.prueba_del_equipo(huella text, huella2 text) returns uuid
language plpgsql stable security definer set search_path = '' as $$
declare
    h1 text := lower(trim(prueba_del_equipo.huella));
    h2 text := licencia.h2(prueba_del_equipo.huella2);
    fiable boolean := licencia.placa_fiable(h2);
    r uuid;
begin
    if fiable then
        select p.id into r from public.pruebas p where p.reabierta is null and p.huella2 = h2
         order by p.desde limit 1;
        if found then return r; end if;
    end if;
    select p.id into r from public.pruebas p
     where p.reabierta is null and p.huella = h1
       and (not fiable or p.huella2 is null or p.huella2 = h2 or not licencia.placa_fiable(p.huella2))
     order by p.desde limit 1;
    return r;
end $$;

-- ¿Da la prueba de esta licencia sus derechos en este PC? Sí si la licencia no tiene prueba o si es la de este PC.
create or replace function licencia.prueba_aqui(licencia uuid, huella text, huella2 text) returns boolean
language sql stable security definer set search_path = '' as $$
    select not exists (select 1 from public.pruebas p where p.licencia_id = prueba_aqui.licencia
                        and p.reabierta is null)
        or exists (select 1 from public.pruebas p
                    where p.id = licencia.prueba_del_equipo(prueba_aqui.huella, prueba_aqui.huella2)
                    and p.licencia_id = prueba_aqui.licencia)
$$;

-- ------------------------------------------------------------------------------------------- la prueba
-- Como en la 012 (días de la tarifa), con la regla de las dos señales, las reabiertas y los PCs de la tarifa en la
-- licencia nueva. Se cambia la firma (`huella2`): la de dos argumentos se quita.
drop function if exists licencia.prueba_empezar(uuid, text);
create or replace function licencia.prueba_empezar(cuenta uuid, huella text, huella2 text default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    h text := lower(trim(prueba_empezar.huella));
    h2 text := licencia.h2(prueba_empezar.huella2);
    l public.licencias;
    dias integer := coalesce((select t.prueba_dias from public.tarifas t where t.activa), 30);
    fin timestamptz := now() + make_interval(days => dias);
    dchos text[];
begin
    if h !~ '^[0-9a-f]{16,64}$' then raise exception 'peticion'; end if;
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    perform pg_advisory_xact_lock(hashtextextended('prueba:' || cuenta::text, 0));
    perform pg_advisory_xact_lock(hashtextextended('prueba-h:' || h, 0));
    if h2 is not null then perform pg_advisory_xact_lock(hashtextextended('prueba-h2:' || h2, 0)); end if;
    if exists (select 1 from public.pruebas p where p.cuenta_id = cuenta and p.reabierta is null) then
        raise exception 'prueba_usada';
    end if;
    if licencia.prueba_del_equipo(h, h2) is not null then raise exception 'prueba_usada_equipo'; end if;
    select * into l from public.licencias x where x.cuenta_id = cuenta and x.producto = 'escritorio'
     order by x.creada limit 1 for update;
    if found and (exists (select 1 from public.contrataciones c where c.licencia_id = l.id
                           and c.estado in ('activa', 'impagada'))
               or exists (select 1 from public.concesiones c where c.licencia_id = l.id
                           and (c.hasta is null or c.hasta > now()))) then
        raise exception 'ya_tiene_licencia';
    end if;
    if not found then
        insert into public.licencias (clave, titular, origen, cuenta_id, notas, max_equipos)
        values (licencia.nueva_clave(), '', 'web', cuenta, 'creada con la prueba gratuita',
                coalesce((select t.pcs from public.tarifas t where t.activa), 2))
        returning * into l;
    end if;
    select c.derechos into dchos from public.composiciones c where c.producto = 'PF-ALL'
     order by c.version desc limit 1;
    insert into public.concesiones (licencia_id, derecho, hasta, motivo)
    select l.id, d, fin, 'prueba' from unnest(dchos) d;
    insert into public.pruebas (cuenta_id, huella, huella2, licencia_id, hasta) values (cuenta, h, h2, l.id, fin);
    insert into public.historial (licencia_id, quien, accion, despues)
    values (l.id, 'cuenta:' || cuenta, 'prueba', jsonb_build_object('hasta', fin, 'dias', dias));
    return jsonb_build_object('licencia_id', l.id, 'clave', l.clave, 'hasta', fin, 'dias', dias);
end $$;

-- ------------------------------------------------------------------------------------------- entrar con la cuenta
-- `vigente` para ordenar arriba: algo contratado o concedido que sigue en pie.
create or replace function licencia.vigente(l public.licencias) returns boolean
language sql stable security definer set search_path = '' as $$
    select exists (select 1 from public.contrataciones c where c.licencia_id = l.id and c.estado in ('activa', 'impagada'))
        or exists (select 1 from public.concesiones c where c.licencia_id = l.id and (c.hasta is null or c.hasta > now()))
$$;

-- La licencia de escritorio con la que entra este PC con la cuenta (se crea sin nada si no tiene ninguna): la que ya
-- tiene este PC y algo vigente, si no la primera con algo vigente, si no la más antigua. Con `prueba` (lo pide el
-- programa la primera vez que se entra con la cuenta en un PC) empieza la prueba si este PC y la cuenta no la han
-- hecho; si no se puede, lo dice en `prueba` y se sigue (la gratuita no depende de la prueba).
create or replace function licencia.cuenta_licencia(cuenta uuid, huella text, huella2 text default null,
                                                   prueba boolean default false)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    h text := lower(trim(cuenta_licencia.huella));
    l public.licencias;
    estado_prueba text;
begin
    if h !~ '^[0-9a-f]{16,64}$' then raise exception 'peticion'; end if;
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    if prueba then
        begin
            perform licencia.prueba_empezar(cuenta, h, huella2);
            estado_prueba := 'empezada';
        exception when raise_exception then
            if sqlerrm not in ('prueba_usada', 'prueba_usada_equipo', 'ya_tiene_licencia') then raise; end if;
            estado_prueba := sqlerrm;
        end;
    end if;
    perform pg_advisory_xact_lock(hashtextextended('cuenta-licencia:' || cuenta::text, 0));
    select x.* into l from public.licencias x
     where x.cuenta_id = cuenta and x.producto = 'escritorio' and x.estado = 'activa'
     order by (licencia.vigente(x) and exists (select 1 from public.equipos e
                                               where e.licencia_id = x.id and e.huella = h)) desc,
              licencia.vigente(x) desc, x.creada
     limit 1;
    if not found then
        select x.* into l from public.licencias x where x.cuenta_id = cuenta and x.producto = 'escritorio'
         order by x.creada limit 1;
    end if;
    if not found then
        insert into public.licencias (clave, titular, origen, cuenta_id, notas, max_equipos)
        values (licencia.nueva_clave(), '', 'web', cuenta, 'creada al entrar con la cuenta (versión gratuita)',
                coalesce((select t.pcs from public.tarifas t where t.activa), 2))
        returning * into l;
        insert into public.historial (licencia_id, quien, accion, despues)
        values (l.id, 'cuenta:' || cuenta, 'licencia_cuenta', jsonb_build_object('max_equipos', l.max_equipos));
    end if;
    return jsonb_build_object('licencia_id', l.id, 'prueba', estado_prueba);
end $$;

-- El PC en su licencia. `pagado` lo decide la función con los derechos efectivos de este PC (derechos.ts): sin nada
-- pagado, o si la licencia ya está en todos sus PCs, va a `equipos_gratuitos` y la función emite el token de la
-- gratuita. Con algo pagado ocupa un sitio como siempre (`licencia.equipo`, por persona). Nunca falla por el límite.
create or replace function licencia.cuenta_acceso(cuenta uuid, licencia uuid, huella text, huella2 text,
                                                 nombre text, version text, pagado boolean)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    h text := lower(trim(cuenta_acceso.huella));
    h2 text := licencia.h2(cuenta_acceso.huella2);
    r jsonb;
    por_que text;
begin
    if h !~ '^[0-9a-f]{16,64}$' then raise exception 'peticion'; end if;
    if not exists (select 1 from public.licencias x where x.id = cuenta_acceso.licencia and x.cuenta_id = cuenta) then
        raise exception 'no_existe';
    end if;
    if pagado then
        begin
            r := licencia.equipo(cuenta_acceso.licencia, h, nombre, version, cuenta);
            if r->>'equipo_id' is not null then
                update public.equipos e set huella2 = coalesce(h2, e.huella2) where e.id = (r->>'equipo_id')::uuid;
                delete from public.equipos_gratuitos g where g.cuenta_id = cuenta and g.huella = h;
                return jsonb_build_object('modo', 'completo', 'equipo_id', r->'equipo_id', 'motivo', null);
            end if;
            por_que := 'licencia_inactiva';
        exception when raise_exception then
            if sqlerrm not like 'limite_equipos%' then raise; end if;
            por_que := 'limite_equipos';
        end;
    end if;
    insert into public.equipos_gratuitos as g (cuenta_id, huella, huella2, nombre, version, motivo)
    values (cuenta_acceso.cuenta, h, h2, left(coalesce(cuenta_acceso.nombre, ''), 80),
            left(coalesce(cuenta_acceso.version, ''), 20), por_que)
    on conflict on constraint equipos_gratuitos_cuenta_id_huella_key do update
       set ultima = now(), huella2 = coalesce(excluded.huella2, g.huella2), nombre = excluded.nombre,
           version = excluded.version, motivo = excluded.motivo;
    return jsonb_build_object('modo', 'gratuita', 'equipo_id', null, 'motivo', por_que);
end $$;

-- La señal 2 de un PC que entra con su clave (se rellena sola la próxima vez que se conecta).
create or replace function licencia.equipo_placa(licencia uuid, huella text, huella2 text) returns void
language sql security definer set search_path = '' as $$
    update public.equipos e set huella2 = licencia.h2(equipo_placa.huella2)
     where e.licencia_id = equipo_placa.licencia and e.huella = lower(trim(equipo_placa.huella))
       and licencia.h2(equipo_placa.huella2) is not null
$$;

-- ------------------------------------------------------------------------------------------- backoffice
-- Las pruebas que tocan a una cuenta o a un PC (de `equipos` o de `equipos_gratuitos`), reabiertas incluidas.
create or replace function licencia.admin_pruebas(cuenta uuid default null, equipo uuid default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
    h1 text;
    h2 text;
begin
    if equipo is not null then
        select e.huella, e.huella2 into h1, h2 from public.equipos e where e.id = equipo;
        if not found then
            select g.huella, g.huella2 into h1, h2 from public.equipos_gratuitos g where g.id = equipo;
        end if;
        if h1 is null then raise exception 'no_encontrado'; end if;
    end if;
    return (select coalesce(jsonb_agg(jsonb_build_object('prueba', p.id, 'cuenta', p.cuenta_id, 'licencia', p.licencia_id,
                'desde', p.desde, 'hasta', p.hasta, 'con_placa', p.huella2 is not null, 'reabierta', p.reabierta,
                'reabierta_por', p.reabierta_por, 'reabierta_motivo', p.reabierta_motivo,
                'bloquea', p.reabierta is null and (h1 is null or p.id = licencia.prueba_del_equipo(h1, h2)))
              order by p.desde desc), '[]'::jsonb)
              from public.pruebas p
             where (admin_pruebas.cuenta is not null and p.cuenta_id = admin_pruebas.cuenta)
                or (h1 is not null and (p.huella = h1 or (h2 is not null and p.huella2 = h2))));
end $$;

-- «Dar otra prueba a este PC…»: la prueba deja de contar para su PC y su cuenta. No se borra.
create or replace function licencia.admin_prueba_reabrir(prueba uuid, motivo text, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare p public.pruebas;
begin
    if length(trim(coalesce(motivo, ''))) < 5 then raise exception 'peticion'; end if;
    select * into p from public.pruebas x where x.id = prueba for update;
    if not found then raise exception 'no_existe'; end if;
    if p.reabierta is not null then raise exception 'ya_reabierta'; end if;
    update public.pruebas set reabierta = now(), reabierta_por = quien, reabierta_motivo = trim(motivo)
     where id = p.id;
    insert into public.historial (licencia_id, quien, accion, antes, despues)
    values (p.licencia_id, quien, 'prueba_reabierta', jsonb_build_object('prueba', p.id, 'hasta', p.hasta),
            jsonb_build_object('motivo', trim(motivo)));
    return jsonb_build_object('prueba', p.id, 'cuenta', p.cuenta_id, 'licencia', p.licencia_id);
end $$;

-- La ficha del cliente, como en la 010, con la prueba vigente (o la última) entre las suyas.
create or replace function licencia.admin_cliente(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'cuenta', u.id, 'correo', u.email, 'alta', u.created_at, 'confirmada', u.email_confirmed_at is not null,
        'licencias', licencia.mis_licencias(u.id),
        'claves', (select coalesce(jsonb_agg(jsonb_build_object('licencia', l.id, 'clave', l.clave)), '[]'::jsonb)
                     from public.licencias l where l.cuenta_id = u.id),
        'equipos', licencia.mis_equipos(u.id),
        'equipos_gratuitos', (select coalesce(jsonb_agg(jsonb_build_object('equipo_id', g.id, 'nombre', g.nombre,
                'version', g.version, 'motivo', g.motivo, 'ultimo_uso', g.ultima) order by g.ultima desc), '[]'::jsonb)
              from public.equipos_gratuitos g where g.cuenta_id = u.id),
        'cliente_pago', licencia.cliente_de(u.id),
        'suscripciones', (select coalesce(jsonb_agg(jsonb_build_object('ref', s.ref, 'estado', s.estado,
                'periodo_fin', s.periodo_fin, 'cancelar_al_final', s.cancelar_al_final, 'reembolsada', s.reembolsada,
                'disputa', s.disputa) order by s.creada desc), '[]'::jsonb)
              from public.suscripciones s join public.licencias l on l.id = s.licencia_id where l.cuenta_id = u.id),
        'facturas', (select coalesce(jsonb_agg(jsonb_build_object('id', f.id, 'ref', f.ref, 'numero', f.numero,
                'importe_cent', f.importe_cent, 'moneda', f.moneda, 'estado', f.estado, 'url', f.url, 'emitida', f.emitida,
                'devuelto_cent', (select coalesce(sum(d.importe_cent), 0) from public.devoluciones d
                                  where d.factura_id = f.id)) order by f.emitida desc nulls last), '[]'::jsonb)
              from public.facturas f join public.licencias l on l.id = f.licencia_id where l.cuenta_id = u.id),
        'prueba', (select jsonb_build_object('prueba', p.id, 'desde', p.desde, 'hasta', p.hasta,
                                             'reabierta', p.reabierta)
                     from public.pruebas p where p.cuenta_id = u.id
                    order by p.reabierta nulls first, p.desde desc limit 1))
      from auth.users u where u.id = cuenta
$$;

-- Alargar la prueba de una cuenta, como en la 010, sobre la que no está reabierta.
create or replace function licencia.admin_prueba_alargar(cuenta uuid, dias integer, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    p public.pruebas;
    nuevo timestamptz;
begin
    if dias is null or dias < 1 or dias > 90 then raise exception 'peticion'; end if;
    select * into p from public.pruebas x where x.cuenta_id = cuenta and x.reabierta is null for update;
    if not found or p.licencia_id is null then raise exception 'no_existe'; end if;
    nuevo := greatest(p.hasta, now()) + make_interval(days => dias);
    update public.pruebas set hasta = nuevo where id = p.id;
    update public.concesiones set hasta = nuevo where licencia_id = p.licencia_id and motivo = 'prueba';
    if not found then
        insert into public.concesiones (licencia_id, derecho, hasta, motivo)
        select p.licencia_id, d, nuevo, 'prueba'
          from unnest((select derechos from public.composiciones where producto = 'PF-ALL'
                        order by version desc limit 1)) d;
    end if;
    insert into public.historial (licencia_id, quien, accion, antes, despues)
    values (p.licencia_id, quien, 'prueba_alargar', jsonb_build_object('hasta', p.hasta),
            jsonb_build_object('hasta', nuevo));
    return jsonb_build_object('antes', p.hasta, 'hasta', nuevo);
end $$;

-- ------------------------------------------------------------------------------------------- conservación
-- Las pruebas de cuentas ya borradas, pasado el plazo desde su fin. Sin plazo (null, hoy), no borra nada.
create or replace function licencia.huellas_purgar() returns integer
language plpgsql security definer set search_path = '' as $$
declare
    dias integer := licencia.config_int('huellas_conservar_dias', null);
    n integer;
begin
    if dias is null or dias < 1 then return 0; end if;
    delete from public.pruebas p where p.cuenta_id is null and p.hasta < now() - make_interval(days => dias);
    get diagnostics n = row_count;
    return n;
end $$;

-- Founder (D-272): ver una invitación antes de aceptarla, sin tocar nada y sin dar el correo invitado. Los mismos
-- códigos que founder_aceptar (invitacion_no_valida, retirada, usada, caducada, cuenta_inactiva); la del correo no es
-- un error aquí sino `correo`: «tuyo», «otro» o «sin_verificar» (lo mismo que diría aceptar, sin decir cuál es). La
-- 011 crea la tabla: en plpgsql no hace falta al crear la función.
create or replace function licencia.founder_consultar(cuenta uuid, huella text) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
    inv public.founder_invitaciones;
    u record;
begin
    select * into inv from public.founder_invitaciones x where x.huella = founder_consultar.huella;
    if not found then raise exception 'invitacion_no_valida'; end if;
    if inv.estado = 'retirada' then raise exception 'retirada'; end if;
    if inv.estado = 'aceptada' then
        if inv.cuenta_id = cuenta then
            return jsonb_build_object('estado', 'aceptada', 'ya', true, 'hasta', inv.hasta, 'caduca', null,
                                      'nombres', licencia._founder_nombres(inv.opciones), 'correo', 'tuyo');
        end if;
        raise exception 'usada';
    end if;
    if inv.caduca <= now() then raise exception 'caducada'; end if;
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    select email, email_confirmed_at into u from auth.users where id = cuenta;
    return jsonb_build_object('estado', 'pendiente', 'ya', false, 'hasta', inv.hasta, 'caduca', inv.caduca,
        'nombres', licencia._founder_nombres(inv.opciones),
        'correo', case when u.email_confirmed_at is null then 'sin_verificar'
                       when lower(u.email) = inv.correo then 'tuyo' else 'otro' end);
end $$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('config_int', 'h2', 'placa_fiable', 'prueba_del_equipo',
                 'prueba_aqui', 'prueba_empezar', 'cuenta_licencia', 'vigente', 'cuenta_acceso', 'equipo_placa',
                 'admin_pruebas', 'admin_prueba_reabrir', 'admin_cliente', 'admin_prueba_alargar',
                 'huellas_purgar', 'founder_consultar') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
