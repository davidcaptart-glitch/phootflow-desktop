-- 013 · LICENSING: comprar varias familias a la vez (D-274, fase 2). Necesita la 012. No toca la 003 ni `ajustes`.
-- Idempotente. Reversible con 013_cestas_down.sql. NO APLICADA.
--
-- Una «cesta» es lo elegido entre las familias a la venta (Photography + Creative…). Cada cesta es un producto del
-- catálogo con la unión de los derechos de sus familias, y un plan (precio de Stripe) por periodo con el total que da
-- `presupuesto`. Así la suscripción tiene **un** elemento con el importe exacto del servidor, y lo de la 008 sirve tal
-- cual:
--   · añadir una familia = pasar a la cesta mayor (contiene la de antes): «subir», Stripe cobra ya la parte que falta;
--   · quitar una = pasar a la cesta menor (cabe en la de antes): «bajar», al final del periodo, y hasta entonces se
--     sigue con todo;
--   · cambiar una por otra, de una en una (`de_una_en_una`), para que nunca se paguen dos cestas a la vez.
-- Una familia sola es su propio producto (PF-PHO…), y todas juntas son Completo (PF-ALL). Los precios de Stripe los
-- crea el backoffice con «Preparar los precios de la tarifa» (`tarifa_necesarios` dice cuáles faltan).
-- Errores nuevos: precio_no_listo, de_una_en_una.

begin;

create table if not exists public.cestas (
    producto  text primary key references public.productos(codigo),
    familias  text[] not null unique check (cardinality(familias) >= 1)   -- en el orden de la oferta
);
alter table public.cestas enable row level security;
revoke all on public.cestas from anon, authenticated;

-- Las familias en el orden de la página, sin repetir; error si alguna no es familia de la oferta.
create or replace function licencia._familias(familias text[]) returns text[]
language plpgsql stable security definer set search_path = '' as $$
declare r text[];
begin
    r := array(select f.producto from public.oferta f where f.papel = 'familia' and f.producto = any (familias)
                order by f.orden);
    if cardinality(r) = 0 or cardinality(r) <> (select count(distinct x) from unnest(familias) x) then
        raise exception 'no_existe';
    end if;
    return r;
end $$;

-- Código del producto de una cesta: la familia sola, Completo con todas, o «PF-» + las partes (PF-PHO-CRV).
create or replace function licencia.cesta_codigo(familias text[]) returns text
language plpgsql stable security definer set search_path = '' as $$
declare f text[] := licencia._familias(familias);
begin
    if cardinality(f) = 1 then return f[1]; end if;
    if cardinality(f) = (select count(*) from public.oferta where papel = 'familia') then return 'PF-ALL'; end if;
    return 'PF-' || array_to_string(array(select substr(x, 4) from unnest(f) x), '-');
end $$;

-- Crea (o pone al día) el producto de la cesta y su composición: la unión de las composiciones vigentes de sus
-- familias. Si una familia cambió de composición, la cesta tiene una versión nueva (quien ya la paga sigue con la suya).
create or replace function licencia.cesta_asegurar(familias text[]) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    f text[] := licencia._familias(familias);
    cod text := licencia.cesta_codigo(familias);
    dchos text[];
    ult public.composiciones;
begin
    if cod <> 'PF-ALL' and cardinality(f) > 1 then
        insert into public.productos (codigo, nombre, categoria, descripcion, vendible, orden)
        select cod, 'PHOOTFLOW ' || string_agg(upper(o.nombre), ' + ' order by o.orden), 'principal',
               'Varias familias a la vez: ' || string_agg(o.nombre, ', ' order by o.orden), true, 60
          from public.oferta o where o.producto = any (f)
        on conflict (codigo) do nothing;
        select array_agg(distinct d order by d) into dchos
          from unnest(f) x, lateral (select k.derechos from public.composiciones k where k.producto = x
                                      order by k.version desc limit 1) k, unnest(k.derechos) d;
        select * into ult from public.composiciones where producto = cod order by version desc limit 1;
        if ult.id is null or not (ult.derechos @> dchos and ult.derechos <@ dchos) then
            insert into public.composiciones (producto, version, derechos, nota)
            values (cod, coalesce(ult.version, 0) + 1, dchos, 'cesta: ' || array_to_string(f, ' + '));
        end if;
    end if;
    insert into public.cestas (producto, familias) values (cod, case when cod = 'PF-ALL' then
        array(select producto from public.oferta where papel = 'familia' order by orden) else f end)
    on conflict (producto) do nothing;
    return (select jsonb_build_object('producto', p.codigo, 'nombre', p.nombre, 'stripe_product', p.stripe_product,
                                      'familias', to_jsonb(f))
              from public.productos p where p.codigo = cod);
end $$;

create or replace function licencia.producto_stripe(producto text, ref text) returns void
language sql security definer set search_path = '' as $$
    update public.productos set stripe_product = ref where codigo = producto and stripe_product is null
$$;

-- Los planes que pide la tarifa activa: cada combinación de familias a la venta (y Completo si lo está), en los dos
-- periodos, con su importe; `plan` = el que ya existe con ese importe (null = falta crearlo en Stripe).
create or replace function licencia.tarifa_necesarios() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
    v text[] := array(select producto from public.oferta where papel = 'familia' and estado = 'venta' order by orden);
    n integer := cardinality(v);
    m integer;
    sub text[];
    per text;
    pre jsonb;
    cod text;
    out jsonb := '[]';
begin
    for m in 1 .. (1 << n) - 1 loop
        sub := array(select v[i] from generate_series(1, n) i where (m >> (i - 1)) & 1 = 1);
        foreach per in array array['mensual', 'anual'] loop
            begin
                pre := licencia.presupuesto(sub, '{}', per, true);
            exception when others then
                continue;                                  -- p. ej. pasa_de_completo con Completo aún sin vender
            end;
            cod := licencia.cesta_codigo(array(select jsonb_array_elements_text(pre->'familias')));
            if pre->>'completo' = 'true' then cod := 'PF-ALL'; end if;
            if out @> jsonb_build_array(jsonb_build_object('producto', cod, 'periodo', per)) then continue; end if;
            out := out || jsonb_build_object('producto', cod, 'familias', pre->'familias', 'periodo', per,
                'precio_cent', (pre->>'total_cent')::integer, 'moneda', pre->>'moneda',
                'nombre', (select string_agg(o.nombre, ' + ' order by o.orden) from public.oferta o
                            where o.producto = any (sub)),
                'plan', (select p.id from public.planes p where p.producto = cod and p.periodo = per and p.activo
                           and p.stripe_price is not null and p.precio_cent = (pre->>'total_cent')::integer
                         order by p.creado desc limit 1));
        end loop;
    end loop;
    return out;
end $$;

-- Lo que paga hoy la cuenta, en familias (de su contratación de Stripe viva).
create or replace function licencia.familias_de(cuenta uuid) returns text[]
language sql stable security definer set search_path = '' as $$
    select coalesce(array_agg(distinct x), '{}')
      from public.contrataciones c join public.licencias l on l.id = c.licencia_id
      join public.cestas k on k.producto = c.producto, unnest(k.familias) x
     where l.cuenta_id = familias_de.cuenta and c.origen = 'stripe' and c.estado in ('activa', 'impagada')
$$;

-- Comprar familias: el plan de la cesta con el importe de la tarifa activa. Si la cuenta ya paga una cesta, la nueva
-- tiene que contenerla o caber en ella (añadir o quitar, de una vez o varias, pero sin cambiar una por otra).
create or replace function licencia.cesta_plan(cuenta uuid, familias text[], periodo text) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
    pre jsonb := licencia.presupuesto(familias, '{}', periodo, true);
    quiere text[] := array(select jsonb_array_elements_text(pre->'familias'));
    tiene text[] := licencia.familias_de(cuenta);
    cod text;
    plan uuid;
begin
    if pre->>'completo' = 'true' then
        cod := 'PF-ALL';
        quiere := array(select producto from public.oferta where papel = 'familia' order by orden);
    else
        cod := licencia.cesta_codigo(quiere);
    end if;
    if cardinality(tiene) > 0 and not (quiere @> tiene or quiere <@ tiene) then raise exception 'de_una_en_una'; end if;
    select p.id into plan from public.planes p where p.producto = cod and p.periodo = cesta_plan.periodo and p.activo
       and p.stripe_price is not null and p.precio_cent = (pre->>'total_cent')::integer order by p.creado desc limit 1;
    if plan is null then raise exception 'precio_no_listo'; end if;
    return jsonb_build_object('plan', plan, 'producto', cod, 'presupuesto', pre, 'tenia', to_jsonb(tiene));
end $$;

-- «Precios» de la 008 (la lista vieja): sin las cestas de varias familias, que solo se compran por la tarifa.
create or replace function licencia.precios() returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object('producto', p.codigo, 'nombre', p.nombre, 'categoria', p.categoria,
        'descripcion', p.descripcion, 'requiere', (select coalesce(array_agg(w.producto), '{}')
                                                  from public.workspace_compatibles w where w.workspace = p.codigo),
        'planes', (select coalesce(jsonb_agg(jsonb_build_object('plan', pl.id, 'periodo', pl.periodo,
                     'precio_cent', pl.precio_cent, 'moneda', pl.moneda) order by pl.periodo), '[]'::jsonb)
                     from public.planes pl where pl.producto = p.codigo and pl.activo and pl.stripe_price is not null
                       and pl.periodo in ('mensual', 'anual')))
        order by p.orden), '[]'::jsonb)
      from public.productos p where p.vendible and p.activo
       and not exists (select 1 from public.cestas k where k.producto = p.codigo and cardinality(k.familias) > 1
                        and p.codigo <> 'PF-ALL')
$$;

-- Las familias de cada producto de cesta (para «Mis licencias»: una fila por familia).
create or replace function licencia.cestas() returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_object_agg(k.producto, (select jsonb_agg(jsonb_build_object('producto', o.producto,
                    'nombre', o.nombre, 'modulos', to_jsonb(o.modulos)) order by o.orden)
                    from public.oferta o where o.producto = any (k.familias))), '{}'::jsonb)
      from public.cestas k
$$;

-- «Mi cuenta › Licencias» (fase 3): lo que paga cada licencia (importe del plan, periodo, cuándo se renueva), lo que
-- cambiará al final del periodo (familias e importe) y si la cuenta ya probó o ya pagó algo que se acabó (para decir
-- «Prueba terminada» o «Caducada la de pago» en la versión gratuita).
create or replace function licencia.resumen_cuenta(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'pagos', coalesce((select jsonb_object_agg(l.id, jsonb_build_object(
                'precio_cent', pl.precio_cent, 'moneda', pl.moneda, 'periodo', pl.periodo, 'renueva', c.fin_periodo,
                'familias', to_jsonb(k.familias),
                'programado', (select jsonb_build_object('familias', to_jsonb(k2.familias), 'precio_cent', p2.precio_cent,
                                  'periodo', p2.periodo, 'desde', c.fin_periodo)
                                 from public.peticiones_checkout x join public.planes p2 on p2.id = x.plan_id
                                 left join public.cestas k2 on k2.producto = p2.producto
                                where x.licencia_id = l.id and x.estado = 'programada' order by x.creada desc limit 1)))
              from public.licencias l
              join public.contrataciones c on c.licencia_id = l.id and c.origen = 'stripe'
                                          and c.estado in ('activa', 'impagada', 'suspendida')
              join public.planes pl on pl.id = c.plan_id
              left join public.cestas k on k.producto = c.producto
             where l.cuenta_id = resumen_cuenta.cuenta), '{}'::jsonb),
        'prueba_hasta', (select max(p.hasta) from public.pruebas p where p.cuenta_id = resumen_cuenta.cuenta),
        'pago_terminado', exists (select 1 from public.contrataciones c join public.licencias l on l.id = c.licencia_id
                                   where l.cuenta_id = resumen_cuenta.cuenta and c.origen = 'stripe'
                                     and c.estado = 'terminada'))
$$;

-- Las familias de una sola, ya en la tabla (las demás cestas se crean al preparar los precios).
insert into public.cestas (producto, familias)
select o.producto, array[o.producto] from public.oferta o where o.papel = 'familia'
on conflict do nothing;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('_familias', 'cesta_codigo', 'cesta_asegurar',
                 'producto_stripe', 'tarifa_necesarios', 'familias_de', 'cesta_plan', 'precios', 'cestas',
                 'resumen_cuenta') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
