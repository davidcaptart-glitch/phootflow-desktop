-- 022 · Turnos del entorno gratuito (D-484, D-485, D-486, D-488). SIN APLICAR: la aplica David cuando lo encienda.
--
-- Un solo entorno gratuito; se cambia a otro no probado cada `turno_dias` (30) días; a uno probado solo se vuelve para
-- quedárselo; vistos todos, hay que quedarse con uno; un entorno nuevo da un turno también a quien ya eligió; quien deja
-- de pagar elige sin esperar (`sin_esperar`). Es la misma regla que turnos.py: los casos de tests/data/turnos_casos.json
-- se comprueban contra las dos (tests/test_licencias_sql.py, TurnosGratuitos022).
--
--   · `entornos_gratuitos`: los entornos que se pueden elegir (del catálogo, `productos`). Uno nuevo = una fila, sin
--     migración: da un turno solo.
--   · `turnos_gratuitos`: cada elección, por cuenta **y** por las huellas del PC (las de `equipos_gratuitos`, 014): otra
--     cuenta en el mismo ordenador sigue donde iba. Nunca se borra; el backoffice puede devolver una con motivo.
--   · `licencias_config.turno_dias` = 30, para cambiarlo sin migración.
--   · La hora es la del servidor (`now()`): las funciones con `ahora` son internas, para las pruebas.
--
-- Nada de esto cambia lo que hace hoy el servidor: la función `licencias` aún no lo llama (sin la regla en el token, el
-- programa va como siempre). Necesita la 012 (PF-3D) y la 014 (licencias_config, config_int). No toca la 003 ni `ajustes`.
-- Idempotente. Reversible con 022_turnos_gratuitos_down.sql (se niega si ya hay turnos).

create table if not exists public.entornos_gratuitos (
    codigo  text primary key references public.productos(codigo),
    orden   integer not null default 0,
    activo  boolean not null default true,
    alta    timestamptz not null default now()
);
alter table public.entornos_gratuitos enable row level security;
revoke all on public.entornos_gratuitos from anon, authenticated;
insert into public.entornos_gratuitos (codigo, orden)
select p.codigo, v.orden from (values ('PF-PHO', 10), ('PF-CRV', 20), ('PF-FSH', 30), ('PF-3D', 40)) v(codigo, orden)
  join public.productos p on p.codigo = v.codigo
on conflict (codigo) do nothing;

create table if not exists public.turnos_gratuitos (
    id               bigserial primary key,
    cuenta_id        uuid not null references auth.users(id) on delete cascade,
    huella           text not null check (huella ~ '^[0-9a-f]{16,64}$'),
    huella2          text check (huella2 ~ '^[0-9a-f]{32,64}$'),
    entorno          text not null references public.entornos_gratuitos(codigo),
    accion           text not null check (accion in ('turno', 'quedarse')),
    conocidos        text[] not null default '{}',   -- al quedarse: los entornos que había (solo uno de después es nuevo)
    cuando           timestamptz not null default now(),
    devuelto         timestamptz,                    -- el backoffice la devolvió: ya no cuenta
    devuelto_por     text,
    devuelto_motivo  text
);
create index if not exists turnos_gratuitos_cuenta on public.turnos_gratuitos (cuenta_id);
create index if not exists turnos_gratuitos_huella on public.turnos_gratuitos (huella);
create index if not exists turnos_gratuitos_huella2 on public.turnos_gratuitos (huella2) where huella2 is not null;
alter table public.turnos_gratuitos enable row level security;
revoke all on public.turnos_gratuitos from anon, authenticated;

insert into public.licencias_config (k, v, nota) values
    ('turno_dias', '30', 'Días mínimos de cada turno del entorno gratuito (D-485)'),
    ('un_entorno', '0', '1 = la función licencias aplica la regla de un solo entorno (D-484); 0 = como siempre')
on conflict (k) do nothing;

-- ------------------------------------------------------------------------------------------- la regla
create or replace function licencia._turno_status(c uuid, h text, h2 text, ahora timestamptz,
                                                  sin_esperar boolean default false) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
    r record;
    turnos text[] := '{}';
    desde_ult timestamptz;
    fijo text;
    antes text;
    conoc text[] := '{}';
    disp text[];
    probados text[];
    nuevos text[];
    ancla text;
    actual text;
    desde timestamptz;
    dias integer := licencia.config_int('turno_dias', 30);
    puede jsonb := '{}';
    e text;
    why text;
begin
    select coalesce(array_agg(g.codigo order by g.orden, g.codigo), '{}') into disp
      from public.entornos_gratuitos g where g.activo;
    for r in select t.accion, t.entorno, t.conocidos, t.cuando from public.turnos_gratuitos t
              where t.devuelto is null and (t.cuenta_id = c or t.huella = h or (h2 is not null and t.huella2 = h2))
              order by t.cuando, t.id loop
        if r.accion = 'quedarse' and cardinality(turnos) > 0 and turnos[cardinality(turnos)] = r.entorno then
            fijo := r.entorno; antes := null; conoc := r.conocidos;
        elsif r.accion = 'quedarse' then
            turnos := turnos || r.entorno; desde_ult := r.cuando; fijo := r.entorno; antes := null; conoc := r.conocidos;
        else
            ancla := coalesce(fijo, antes);
            turnos := turnos || r.entorno; desde_ult := r.cuando; fijo := null; antes := ancla;
            if ancla is null then conoc := '{}'; end if;
        end if;
    end loop;
    actual := case when cardinality(turnos) > 0 then turnos[cardinality(turnos)] end;
    probados := array(select x from unnest(turnos) with ordinality u(x, o) group by x order by min(o));
    ancla := coalesce(fijo, antes);
    nuevos := array(select d from unnest(disp) with ordinality u(d, o)
                     where d <> all(probados) and (ancla is null or d <> all(conoc)) order by o);
    if actual is null or sin_esperar then
        desde := null;
    else
        desde := desde_ult + make_interval(days => dias);
        if desde <= ahora then desde := null; end if;
    end if;
    foreach e in array disp loop
        why := case when e = actual then 'mismo'
                    when ancla is not null and e <> ancla and e <> all(nuevos) then 'fijo'
                    when desde is not null then 'pronto'
                    when e <> all(nuevos) then 'probado' end;
        puede := puede || jsonb_build_object(e, why);
    end loop;
    return jsonb_build_object(
        'actual', actual, 'probados', to_jsonb(probados), 'fijo', fijo, 'antes', antes, 'nuevos', to_jsonb(nuevos),
        'desde', case when desde is null then null else extract(epoch from desde)::float8 end,
        'quedarse', actual is not null and cardinality(nuevos) = 0 and desde is null and fijo is null,
        'puede', puede, 'disponibles', to_jsonb(disp), 'dias', dias);
end $$;

create or replace function licencia._turno_elegir(c uuid, h text, h2 text, entorno text, quedarse boolean,
                                                  sin_esperar boolean, ahora timestamptz) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
    s jsonb;
    why text;
    disp text[];
begin
    if c is null or h is null or h !~ '^[0-9a-f]{16,64}$' or (h2 is not null and h2 !~ '^[0-9a-f]{32,64}$') then
        return jsonb_build_object('ok', false, 'code', 'datos');
    end if;
    perform pg_advisory_xact_lock(hashtextextended('turno:' || c::text, 0));
    perform pg_advisory_xact_lock(hashtextextended('turno:' || h, 0));
    s := licencia._turno_status(c, h, h2, ahora, sin_esperar);
    if not (s->'disponibles') ? entorno then
        return jsonb_build_object('ok', false, 'code', 'no_existe');
    end if;
    disp := array(select jsonb_array_elements_text(s->'disponibles'));
    why := s->'puede'->>entorno;
    if why = 'mismo' then
        if not quedarse then return jsonb_build_object('ok', false, 'code', 'mismo'); end if;
        if s->>'fijo' = entorno then return jsonb_build_object('ok', false, 'code', 'fijo'); end if;
    elsif why = 'pronto' then
        return jsonb_build_object('ok', false, 'code', 'pronto', 'desde', s->'desde');
    elsif why = 'fijo' then
        return jsonb_build_object('ok', false, 'code', 'fijo');
    elsif why = 'probado' and not quedarse then
        return jsonb_build_object('ok', false, 'code', 'probado');
    end if;
    insert into public.turnos_gratuitos (cuenta_id, huella, huella2, entorno, accion, conocidos, cuando)
    values (c, h, h2, entorno, case when quedarse then 'quedarse' else 'turno' end,
            case when quedarse then disp else '{}' end, ahora);
    s := licencia._turno_status(c, h, h2, ahora, false);
    return jsonb_build_object('ok', true, 'estado', s);
end $$;

-- Lo que llama la función del servidor: siempre con la hora del servidor.
create or replace function licencia.turno_estado(c uuid, h text, h2 text default null,
                                                 sin_esperar boolean default false) returns jsonb
language sql stable security definer set search_path = '' as $$
    select licencia._turno_status(c, h, h2, now(), sin_esperar)
$$;

create or replace function licencia.turno_elegir(c uuid, h text, h2 text, entorno text, quedarse boolean default false,
                                                 sin_esperar boolean default false) returns jsonb
language sql volatile security definer set search_path = '' as $$
    select licencia._turno_elegir(c, h, h2, entorno, quedarse, sin_esperar, now())
$$;

-- Lo que pone la función `licencias` en el token: null con `un_entorno` = 0 (todo como siempre: aplicar la 022 no
-- cambia nada hasta encenderlo); si no, el elegido y el estado de los turnos para `derechos.uso(…, regla)`.
create or replace function licencia.turno_regla(c uuid, h text, h2 text default null,
                                                sin_esperar boolean default false) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare s jsonb;
begin
    if licencia.config_int('un_entorno', 0) <> 1 then return null; end if;
    s := licencia._turno_status(c, h, h2, now(), sin_esperar);
    return jsonb_build_object('gratuito', s->'actual', 'turnos', s);
end $$;

-- Backoffice: devolver un turno (PC de segunda mano, reparación). Con motivo; la fila se queda.
create or replace function licencia.turno_devolver(turno bigint, quien text, motivo text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare n integer;
begin
    if coalesce(btrim(motivo), '') = '' then return jsonb_build_object('ok', false, 'code', 'sin_motivo'); end if;
    update public.turnos_gratuitos set devuelto = now(), devuelto_por = quien, devuelto_motivo = btrim(motivo)
     where id = turno and devuelto is null;
    get diagnostics n = row_count;
    return jsonb_build_object('ok', n = 1, 'code', case when n = 1 then null else 'no_existe' end);
end $$;

revoke all on function licencia._turno_status(uuid, text, text, timestamptz, boolean) from public, anon, authenticated;
revoke all on function licencia._turno_elegir(uuid, text, text, text, boolean, boolean, timestamptz)
    from public, anon, authenticated;
revoke all on function licencia.turno_estado(uuid, text, text, boolean) from public, anon, authenticated;
revoke all on function licencia.turno_elegir(uuid, text, text, text, boolean, boolean) from public, anon, authenticated;
revoke all on function licencia.turno_devolver(bigint, text, text) from public, anon, authenticated;
revoke all on function licencia.turno_regla(uuid, text, text, boolean) from public, anon, authenticated;
grant execute on function licencia.turno_regla(uuid, text, text, boolean) to service_role;
grant execute on function licencia.turno_estado(uuid, text, text, boolean) to service_role;
grant execute on function licencia.turno_elegir(uuid, text, text, text, boolean, boolean) to service_role;
grant execute on function licencia.turno_devolver(bigint, text, text) to service_role;
