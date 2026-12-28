-- 025 · Backoffice ampliado, pieza 2 (D-492): Pagos. Quién paga, quién no y quién se va: una fila por suscripción
-- con su estado en palabras (al día, impago, cancelado, devuelto), el último cobro y hasta cuándo funciona; la ficha con
-- facturas, devoluciones y contrataciones, y «Dar más días» a un impago (alarga `gracia_hasta` de sus contrataciones de
-- Stripe; Stripe sigue con sus reintentos, y `pago_aplicar_suscripcion` conserva la gracia que ya hay).
-- Necesita la 003, 004, 005 y 008 (y la 010 para lo auditado). No toca la 003 ni `ajustes`. Idempotente.
-- Reversible con 025_backoffice_pagos_down.sql. NO APLICADA: la aplica David cuando él lo diga.

begin;

-- Cómo se ve una suscripción en el backoffice. Lo más fuerte primero: devuelto > impago > cancelado > al día.
create or replace function licencia.admin_pago_estado(est text, reembolsada timestamptz, devuelto_cent bigint,
                                                      cancelar boolean) returns text
language sql immutable set search_path = '' as $$
    select case
        when reembolsada is not null or coalesce(devuelto_cent, 0) > 0 then 'devuelto'
        when est in ('past_due', 'unpaid') then 'impago'
        when est in ('canceled', 'incomplete_expired') or coalesce(cancelar, false) then 'cancelado'
        when est in ('active', 'trialing') then 'al_dia'
        else 'otro' end
$$;

-- Una fila por suscripción con lo que hace falta para la lista.
create or replace function licencia.admin_pagos_base() returns table (
    suscripcion uuid, ref text, licencia uuid, cuenta uuid, correo text, nombre text, estado text, vista text,
    periodo_fin timestamptz, cancelar_al_final boolean, disputa timestamptz, importe_cent integer, moneda text,
    ultimo_estado text, ultimo_cobro timestamptz, devuelto_cent bigint, gracia_hasta timestamptz, cambiada timestamptz)
language sql stable security definer set search_path = '' as $$
    select s.id, s.ref, s.licencia_id, l.cuenta_id, u.email,
           coalesce(nullif(trim(p.nombre || ' ' || p.apellidos), ''), nullif(p.nombre_publico, ''), ''),
           s.estado,
           licencia.admin_pago_estado(s.estado, s.reembolsada, dv.cent, s.cancelar_al_final),
           s.periodo_fin, s.cancelar_al_final, s.disputa, f.importe_cent, f.moneda, f.estado, f.emitida, dv.cent,
           (select min(c.gracia_hasta) from public.contrataciones c
             where c.licencia_id = s.licencia_id and c.origen = 'stripe' and c.estado = 'impagada'),
           s.cambiada
      from public.suscripciones s
      left join public.licencias l on l.id = s.licencia_id
      left join auth.users u on u.id = l.cuenta_id
      left join public.perfiles p on p.id = l.cuenta_id
      left join lateral (select x.importe_cent, x.moneda, x.estado, x.emitida from public.facturas x
                          where x.suscripcion_ref = s.ref order by x.emitida desc nulls last limit 1) f on true
      left join lateral (select coalesce(sum(d.importe_cent), 0)::bigint as cent from public.devoluciones d
                           join public.facturas x on x.id = d.factura_id where x.suscripcion_ref = s.ref) dv on true
$$;

-- La lista. `filtro`: todos · al_dia · impago · cancelado · devuelto. `texto` (≥ 2) en correo y nombre.
create or replace function licencia.admin_pagos(texto text, filtro text, pagina integer, n integer) returns jsonb
language sql stable security definer set search_path = '' as $$
    with patron as (
        select nullif(trim(coalesce(texto, '')), '') as t
    ), base as (
        select b.* from licencia.admin_pagos_base() b, patron
         where patron.t is null
            or (length(patron.t) >= 2 and (b.correo ilike '%' || replace(replace(replace(patron.t, '\', '\\'), '%', '\%'),
                                                                        '_', '\_') || '%'
                or b.nombre ilike '%' || replace(replace(replace(patron.t, '\', '\\'), '%', '\%'), '_', '\_') || '%'))
    ), pag as (
        select greatest(coalesce(pagina, 0), 0) as p, least(greatest(coalesce(n, 50), 1), 100) as n
    ), elegidas as (
        select * from base where coalesce(filtro, 'todos') = 'todos' or vista = filtro
    )
    select jsonb_build_object(
        'filas', (select coalesce(jsonb_agg(jsonb_build_object(
                         'suscripcion', e.suscripcion, 'ref', e.ref, 'cuenta', e.cuenta, 'correo', e.correo,
                         'nombre', e.nombre, 'estado', e.estado, 'vista', e.vista, 'periodo_fin', e.periodo_fin,
                         'cancelar_al_final', e.cancelar_al_final, 'disputa', e.disputa,
                         'importe_cent', e.importe_cent, 'moneda', e.moneda, 'ultimo_estado', e.ultimo_estado,
                         'ultimo_cobro', e.ultimo_cobro, 'devuelto_cent', e.devuelto_cent, 'gracia_hasta', e.gracia_hasta)
                     order by e.orden, e.cambiada desc), '[]'::jsonb)
                    from (select x.*, case x.vista when 'impago' then 0 when 'cancelado' then 1 when 'devuelto' then 2
                                                    else 3 end as orden
                            from elegidas x
                           order by orden, x.cambiada desc
                          offset (select p * n from pag) limit (select n from pag)) e),
        'cuantas', (select jsonb_build_object('todos', count(*),
                         'al_dia', count(*) filter (where vista = 'al_dia'),
                         'impago', count(*) filter (where vista = 'impago'),
                         'cancelado', count(*) filter (where vista = 'cancelado'),
                         'devuelto', count(*) filter (where vista = 'devuelto'),
                         -- se van: cancelan al final del periodo y aún funcionan
                         'se_van', count(*) filter (where cancelar_al_final and estado in ('active', 'trialing')
                                                          and devuelto_cent = 0))
                      from base),
        'total', (select count(*) from elegidas),
        'pagina', (select p from pag), 'n', (select n from pag))
$$;

-- La ficha de un pago: la fila, sus facturas con lo devuelto y las contrataciones de su licencia.
create or replace function licencia.admin_pago(suscripcion uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select to_jsonb(b) || jsonb_build_object(
        'facturas', (select coalesce(jsonb_agg(jsonb_build_object('id', f.id, 'numero', f.numero,
                'importe_cent', f.importe_cent, 'moneda', f.moneda, 'estado', f.estado, 'emitida', f.emitida,
                'url', f.url, 'con_cargo', f.cargo is not null,
                'devuelto_cent', (select coalesce(sum(d.importe_cent), 0) from public.devoluciones d
                                   where d.factura_id = f.id)) order by f.emitida desc nulls last), '[]'::jsonb)
              from public.facturas f where f.suscripcion_ref = b.ref),
        'devoluciones', (select coalesce(jsonb_agg(jsonb_build_object('importe_cent', d.importe_cent, 'total', d.total,
                'motivo', d.motivo, 'creada', d.creada) order by d.creada desc), '[]'::jsonb)
              from public.devoluciones d join public.facturas f on f.id = d.factura_id where f.suscripcion_ref = b.ref),
        'contrataciones', (select coalesce(jsonb_agg(jsonb_build_object('producto', c.producto, 'estado', c.estado,
                'fin_periodo', c.fin_periodo, 'gracia_hasta', c.gracia_hasta, 'cancelar_al_final', c.cancelar_al_final)
                order by c.inicio), '[]'::jsonb)
              from public.contrataciones c where c.licencia_id = b.licencia and c.origen = 'stripe'
                and c.estado <> 'terminada'))
      from licencia.admin_pagos_base() b where b.suscripcion = admin_pago.suscripcion
$$;

-- «Dar más días» a un impago: la gracia de sus contrataciones de Stripe impagadas se alarga `dias` (1…30) desde la que
-- tenía (o desde ahora, si ya pasó). Queda en `historial`. Sin impago, «no_impagada».
create or replace function licencia.admin_mas_dias(suscripcion uuid, dias integer, quien text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
    s public.suscripciones;
    antes timestamptz;
    nuevo timestamptz;
begin
    if dias is null or dias < 1 or dias > 30 then raise exception 'peticion'; end if;
    select * into s from public.suscripciones x where x.id = admin_mas_dias.suscripcion for update;
    if not found or s.licencia_id is null then raise exception 'no_existe'; end if;
    perform 1 from public.contrataciones c
     where c.licencia_id = s.licencia_id and c.origen = 'stripe' and c.estado = 'impagada' for update;
    select min(c.gracia_hasta) into antes from public.contrataciones c
     where c.licencia_id = s.licencia_id and c.origen = 'stripe' and c.estado = 'impagada';
    if not exists (select 1 from public.contrataciones c where c.licencia_id = s.licencia_id and c.origen = 'stripe'
                   and c.estado = 'impagada') then
        raise exception 'no_impagada';
    end if;
    nuevo := greatest(coalesce(antes, now()), now()) + make_interval(days => dias);
    update public.contrataciones c set gracia_hasta = nuevo, cambiada = now()
     where c.licencia_id = s.licencia_id and c.origen = 'stripe' and c.estado = 'impagada';
    insert into public.historial (licencia_id, quien, accion, antes, despues)
    values (s.licencia_id, coalesce(quien, ''), 'gracia_alargada', jsonb_build_object('gracia_hasta', antes),
            jsonb_build_object('gracia_hasta', nuevo, 'dias', dias));
    return jsonb_build_object('antes', antes, 'hasta', nuevo, 'licencia', s.licencia_id);
end $$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('admin_pago_estado', 'admin_pagos_base', 'admin_pagos',
                 'admin_pago', 'admin_mas_dias') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
