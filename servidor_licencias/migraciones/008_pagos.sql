-- 008 · LICENSING: pagos con un proveedor (Stripe como vendedor, docs/licencias_web.md §4–§5).
-- Dueño: LICENSING. Necesita la 001–005. No toca la 003 (el catálogo ya trae productos.stripe_product,
-- planes.stripe_price, contrataciones.origen 'stripe' y ref_proveedor) ni `ajustes`. Idempotente. Reversible con
-- 008_pagos_down.sql. NO APLICADA: la aplica David cuando él lo diga, primero en `phootflow-pruebas` (§10, L2).
--
-- Principios (§5.1): el pago nunca da derechos directamente, solo cambia `contrataciones` de origen 'stripe' (las
-- 'manual' y 'legado' no se tocan nunca); cada evento una vez (`pagos_eventos`); el estado de la suscripción lo
-- pide la función `pagos` al proveedor y se aplica solo si es más nuevo que el aplicado (`leida`), con la licencia
-- bloqueada, todo en una transacción. Sin cuerpos de eventos ni datos de tarjeta: solo lo necesario.
--
-- Suscripción normalizada (la da proveedor.ts, §4.6): {proveedor, ref, cliente, estado, cancelar_al_final,
-- periodo_fin, terminada, primer_fallo, leida, metadata: {licencia, cuenta, plan, peticion},
-- items: [{ref, price, cantidad}]}. Estados de Stripe: active, trialing, past_due, unpaid, paused, incomplete,
-- incomplete_expired, canceled (§5.2).
-- Códigos de error: cuenta_inactiva, plan_no_valido, falta_desistimiento, ya_incluido, sin_producto_compatible,
-- periodo_distinto, cambio_no_posible, no_existe, huerfano, precio_desconocido, peticion.
--
-- Cambiar de plan (§2.3) sin pagar dos veces: si ya paga algo, `peticion_crear` dice qué elementos de la suscripción
-- cambian (`cambios`). Lo que da más (subir de producto o de mensual a anual) se cambia ya, con prorrateo, en el mismo
-- elemento: lo que el nuevo contiene deja de cobrarse. Lo que da menos (bajar de producto o de anual a mensual) se
-- programa para el final del periodo: hasta entonces sigue con lo que pagó. Nunca hay hueco de derechos.

begin;                                              -- todo o nada

-- ------------------------------------------------------------------------------------------- tablas
create table if not exists public.clientes_pago (
    id               uuid primary key default gen_random_uuid(),
    proveedor        text not null default 'stripe',
    ref_cliente      text not null,                   -- cus_… de Stripe
    cuenta_id        uuid references auth.users(id) on delete set null,
    organizacion_id  uuid,                            -- la 006 (COLLABORATION) pondrá su referencia
    creado           timestamptz not null default now(),
    unique (proveedor, ref_cliente)
);
create unique index if not exists clientes_pago_cuenta_idx on public.clientes_pago (proveedor, cuenta_id)
    where cuenta_id is not null;

-- Lo que preparó `tienda` antes de mandar a la página de pago (para casar el aviso y para «Listo»).
create table if not exists public.peticiones_checkout (
    id               uuid primary key default gen_random_uuid(),
    cuenta_id        uuid references auth.users(id) on delete set null,
    organizacion_id  uuid,
    plan_id          uuid not null references public.planes(id),
    licencia_id      uuid references public.licencias(id) on delete set null,
    desistimiento    timestamptz not null,            -- cuándo marcó «empiezo ya y pierdo el desistimiento» (§6.4)
    estado           text not null default 'creada'
                         check (estado in ('creada', 'programada', 'pagada', 'caducada')),
    modo             text not null default 'checkout' check (modo in ('checkout', 'subir', 'bajar')),
    cambios          jsonb,                           -- subir/bajar: [{item: si_…|null, price: price_…|null}]
    ref_proveedor    text unique,                     -- cs_… (sesión de Checkout)
    creada           timestamptz not null default now()
);
create index if not exists peticiones_cuenta_idx on public.peticiones_checkout (cuenta_id, creada desc);

-- Espejo mínimo de lo que dijo el proveedor (backoffice y no aplicar estados viejos).
create table if not exists public.suscripciones (
    id                     uuid primary key default gen_random_uuid(),
    proveedor              text not null default 'stripe',
    ref                    text not null,             -- sub_…
    licencia_id            uuid references public.licencias(id) on delete set null,
    cliente_id             uuid references public.clientes_pago(id) on delete set null,
    estado                 text not null,
    periodo_fin            timestamptz,
    cancelar_al_final      boolean not null default false,
    actualizada_proveedor  timestamptz,               -- cuándo se leyó del proveedor lo aplicado
    reembolsada            timestamptz,               -- reembolso total: ya no da nada, diga lo que diga después
    disputa                timestamptz,               -- disputa abierta: suspendida hasta que se cierre
    items                  text[] not null default '{}',   -- si_… aplicados la última vez
    creada                 timestamptz not null default now(),
    cambiada               timestamptz not null default now(),
    unique (proveedor, ref)
);
create index if not exists suscripciones_licencia_idx on public.suscripciones (licencia_id);

create table if not exists public.pagos_eventos (
    id          text primary key,                     -- evt_… del proveedor
    proveedor   text not null default 'stripe',
    tipo        text not null,
    ref_objeto  text,
    recibido    timestamptz not null default now(),
    procesado   timestamptz,
    error       text,
    intentos    integer not null default 0
);
create index if not exists pagos_eventos_pendientes_idx on public.pagos_eventos (recibido) where procesado is null;

-- Enlace a la factura del proveedor (no se guardan PDFs) con lo que necesitaría el asesor (§4.5, VERI*FACTU).
create table if not exists public.facturas (
    id               uuid primary key default gen_random_uuid(),
    proveedor        text not null default 'stripe',
    ref              text not null,                   -- in_…
    numero           text,
    cargo            text,                            -- ch_… (reembolsos y disputas)
    suscripcion_ref  text,
    licencia_id      uuid references public.licencias(id) on delete set null,
    cliente_id       uuid references public.clientes_pago(id) on delete set null,
    importe_cent     integer not null default 0,
    impuesto_cent    integer not null default 0,
    moneda           text not null default 'EUR',
    estado           text not null default '',
    url              text,
    pais             text,
    nif_cliente      text,
    emitida          timestamptz,
    unique (proveedor, ref)
);
create index if not exists facturas_cargo_idx on public.facturas (proveedor, cargo) where cargo is not null;

create table if not exists public.devoluciones (
    id             uuid primary key default gen_random_uuid(),
    factura_id     uuid references public.facturas(id) on delete set null,
    importe_cent   integer not null,
    total          boolean not null default false,
    motivo         text not null default '',
    pedida_por     text not null default '',
    ref_proveedor  text unique,                       -- re_…
    creada         timestamptz not null default now()
);

do $$
declare t text;
begin
    foreach t in array array['clientes_pago', 'peticiones_checkout', 'suscripciones', 'pagos_eventos', 'facturas',
                             'devoluciones'] loop
        execute format('alter table public.%I enable row level security', t);
        execute format('revoke all on public.%I from anon, authenticated', t);
    end loop;
end $$;

-- ------------------------------------------------------------------------------------------- tienda
-- La licencia personal de una cuenta (escritorio): la que ya tiene, o una nueva con clave (§2.1).
create or replace function licencia.licencia_personal(cuenta uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare lid uuid;
begin
    perform pg_advisory_xact_lock(hashtextextended('personal:' || cuenta::text, 0));
    select id into lid from public.licencias where cuenta_id = cuenta and producto = 'escritorio'
     order by creada limit 1;
    if lid is null then
        insert into public.licencias (clave, origen, cuenta_id, notas)
        values (licencia.nueva_clave(), 'web', cuenta, 'creada al comprar en la web') returning id into lid;
    end if;
    return lid;
end $$;

-- Derechos que ya da una licencia por sus contrataciones vivas.
create or replace function licencia.derechos_vivos(lic uuid) returns text[]
language sql stable security definer set search_path = '' as $$
    select coalesce(array_agg(distinct d), '{}') from public.contrataciones c
      join public.composiciones k on k.id = c.composicion_id, unnest(k.derechos) d
     where c.licencia_id = lic and c.estado in ('activa', 'impagada')
$$;

-- Antes del Checkout: comprueba el plan y las reglas de §2.1 y deja la petición. Si ya hay una suscripción viva,
-- `modo` = «cambio»: `tienda` añade el elemento a esa suscripción por la API en lugar de abrir otro Checkout.
-- Lo que hay que pedir para comprar `plan`. Sin suscripción: Checkout. Con ella, un cambio en sus elementos:
--   subir  = ya, con prorrateo. Los elementos que el nuevo producto contiene se sustituyen (el primero cambia de
--            precio, los demás se quitan); si no contiene ninguno, se añade uno. Mismo producto de mensual a anual:
--            todos los elementos pasan a su plan anual.
--   bajar  = al final del periodo. El elemento que contiene al nuevo cambia de precio; de anual a mensual, todos.
-- Bajar solo con `bajar` (el botón «Cambiar de plan»): sin él, comprar algo que ya tiene es `ya_incluido`, nunca
-- una bajada sin querer.
-- Un doble clic devuelve la misma petición mientras siga abierta (y la tienda usa su id como clave de idempotencia).
drop function if exists licencia.peticion_crear(uuid, uuid, boolean);
create or replace function licencia.peticion_crear(cuenta uuid, plan uuid, desistimiento boolean,
                                                   bajar boolean default false) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    p public.planes;
    prod public.productos;
    lid uuid;
    quiere text[];
    tiene text[];
    pid uuid;
    sub public.suscripciones;
    cli text;
    per text;                                       -- periodo de la suscripción
    v_modo text := 'checkout';
    v_cambios jsonb := '[]'::jsonb;
    el jsonb;                                       -- lo que paga hoy: [{item, producto, periodo, derechos}]
    r jsonb;
    otro text;
    abierta public.peticiones_checkout;
    orden constant text[] := array['mensual', 'anual'];
begin
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    select * into p from public.planes x where x.id = plan and x.activo and x.stripe_price is not null
       and x.periodo in ('mensual', 'anual');
    if not found then raise exception 'plan_no_valido'; end if;
    select * into prod from public.productos x where x.codigo = p.producto and x.vendible and x.activo;
    if not found then raise exception 'plan_no_valido'; end if;
    lid := licencia.licencia_personal(cuenta);
    perform 1 from public.licencias where id = lid for update;   -- dos clics a la vez: uno espera al otro
    select derechos into quiere from public.composiciones where producto = prod.codigo order by version desc limit 1;
    tiene := licencia.derechos_vivos(lid);
    select * into sub from public.suscripciones s where s.licencia_id = lid and s.reembolsada is null
       and s.estado in ('active', 'trialing', 'past_due') order by s.creada desc limit 1;

    if sub.id is not null then
        -- lo que paga hoy: sus elementos con producto, periodo y derechos
        select coalesce(jsonb_agg(jsonb_build_object('item', c.ref_proveedor, 'producto', c.producto,
                   'periodo', pl.periodo, 'derechos', to_jsonb(k.derechos)) order by c.ref_proveedor), '[]'::jsonb)
          into el
          from public.contrataciones c join public.planes pl on pl.id = c.plan_id
          join public.composiciones k on k.id = c.composicion_id
         where c.licencia_id = lid and c.origen = 'stripe' and c.estado in ('activa', 'impagada')
           and c.ref_proveedor = any (sub.items);
        select min(e->>'periodo') into per from jsonb_array_elements(el) e;
        if exists (select 1 from jsonb_array_elements(el) e where e->>'producto' = prod.codigo) then
            -- mismo producto: cambio de periodo, para todos los elementos (Stripe no mezcla periodos)
            if exists (select 1 from jsonb_array_elements(el) e
                        where e->>'producto' = prod.codigo and e->>'periodo' = p.periodo) then
                raise exception 'ya_incluido';
            end if;
            for r in select e from jsonb_array_elements(el) e loop
                otro := null;
                select x.stripe_price into otro from public.planes x where x.producto = r->>'producto'
                   and x.periodo = p.periodo and x.activo and x.stripe_price is not null order by x.creado desc limit 1;
                if otro is null then raise exception 'cambio_no_posible'; end if;
                v_cambios := v_cambios || jsonb_build_object('item', r->>'item', 'price', otro);
            end loop;
            v_modo := case when array_position(orden, p.periodo) > array_position(orden, per) then 'subir' else 'bajar' end;
        elsif exists (select 1 from jsonb_array_elements(el) e
                       where quiere <@ array(select jsonb_array_elements_text(e->'derechos'))) then
            if p.periodo is distinct from per and jsonb_array_length(el) > 1 then raise exception 'cambio_no_posible'; end if;
            -- el nuevo cabe en lo que ya paga: bajar al final del periodo, en ese elemento
            select e->>'item' into otro from jsonb_array_elements(el) e
             where quiere <@ array(select jsonb_array_elements_text(e->'derechos'))
             order by jsonb_array_length(e->'derechos') limit 1;
            v_cambios := jsonb_build_array(jsonb_build_object('item', otro, 'price', p.stripe_price));
            v_modo := 'bajar';
        elsif p.periodo is distinct from per then
            raise exception 'periodo_distinto';      -- p. ej. paga al mes y elige un plan anual de otro producto
        elsif quiere <@ tiene then
            raise exception 'ya_incluido';           -- lo da algo que no se paga aquí (manual, legado, concesión)
        else
            v_modo := 'subir';
            for r in select e from jsonb_array_elements(el) e
                      where array(select jsonb_array_elements_text(e->'derechos')) <@ quiere order by e->>'item' loop
                v_cambios := v_cambios || jsonb_build_object('item', r->>'item',
                    'price', case when jsonb_array_length(v_cambios) = 0 then p.stripe_price end);
            end loop;
            if jsonb_array_length(v_cambios) = 0 then
                v_cambios := jsonb_build_array(jsonb_build_object('item', null, 'price', p.stripe_price));
            end if;
        end if;
    elsif quiere <@ tiene then
        raise exception 'ya_incluido';
    end if;

    if v_modo = 'bajar' and bajar is not true then raise exception 'ya_incluido'; end if;
    if v_modo <> 'bajar' and desistimiento is not true then raise exception 'falta_desistimiento'; end if;
    if prod.categoria = 'workspace' and not exists (
        select 1 from public.workspace_compatibles w join public.contrataciones c on c.producto = w.producto
         where w.workspace = prod.codigo and c.licencia_id = lid and c.estado in ('activa', 'impagada')) then
        raise exception 'sin_producto_compatible';
    end if;

    if v_modo <> 'checkout' then                       -- doble clic: la misma petición, el mismo cambio
        select * into abierta from public.peticiones_checkout x where x.licencia_id = lid and x.plan_id = p.id
           and x.estado in ('creada', 'programada') and x.modo = v_modo and x.cambios = v_cambios
           and x.creada > now() - interval '1 hour' order by x.creada desc limit 1;
        pid := abierta.id;
    end if;
    if pid is null then
        insert into public.peticiones_checkout (cuenta_id, plan_id, licencia_id, desistimiento, modo, cambios)
        values (cuenta, p.id, lid, now(), v_modo, case when v_modo <> 'checkout' then v_cambios end) returning id into pid;
    end if;
    select c.ref_cliente into cli from public.clientes_pago c where c.cuenta_id = cuenta and c.proveedor = 'stripe';
    return jsonb_build_object('peticion', pid, 'licencia', lid, 'price', p.stripe_price, 'cliente', cli,
        'modo', v_modo, 'suscripcion', sub.ref, 'cambios', case when v_modo <> 'checkout' then v_cambios end,
        'fin', case when v_modo = 'bajar' then sub.periodo_fin end);
end $$;

-- La tienda dejó un cambio para el final del periodo en el proveedor.
create or replace function licencia.peticion_programada(peticion uuid) returns void
language sql security definer set search_path = '' as $$
    update public.peticiones_checkout set estado = 'programada' where id = peticion and estado = 'creada'
$$;

-- El proveedor no aceptó el cambio (o falló): la petición se cierra y el siguiente clic pide otro.
create or replace function licencia.peticion_caducar(peticion uuid) returns void
language sql security definer set search_path = '' as $$
    update public.peticiones_checkout set estado = 'caducada' where id = peticion and estado in ('creada', 'programada')
$$;

create or replace function licencia.peticion_ref(peticion uuid, ref text) returns void
language sql security definer set search_path = '' as $$
    update public.peticiones_checkout set ref_proveedor = ref where id = peticion and ref_proveedor is null
$$;

-- Pantalla «Listo»: ¿llegó ya el pago? Solo las peticiones de esa cuenta.
create or replace function licencia.peticion_estado(cuenta uuid, peticion uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce((select jsonb_build_object('estado', p.estado, 'producto',
                         case when p.estado = 'pagada' then licencia.producto_de(p.licencia_id) end)
                       from public.peticiones_checkout p where p.id = peticion and p.cuenta_id = cuenta),
                    jsonb_build_object('estado', 'no_existe'))
$$;

create or replace function licencia.cliente_guardar(cuenta uuid, proveedor text, ref text) returns void
language sql security definer set search_path = '' as $$
    insert into public.clientes_pago (proveedor, ref_cliente, cuenta_id) values (proveedor, ref, cuenta)
    on conflict (proveedor, ref_cliente) do nothing
$$;

-- «Mi cuenta › Licencias»: lo vigente de cada licencia de la persona. De la clave, solo el final (`clave_fin`).
create or replace function licencia.mis_licencias(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object(
        'licencia', l.id, 'producto', licencia.producto_de(l.id), 'origen', l.origen, 'estado', l.estado,
        'clave_fin', right(l.clave, 5), 'caduca', l.caduca, 'equipos_max', l.max_equipos,
        'equipos_usados', (select count(*) from public.equipos e where e.licencia_id = l.id),
        'contrataciones', coalesce((select jsonb_agg(jsonb_build_object(
                'producto', c.producto, 'nombre', p.nombre, 'estado', c.estado, 'fin_periodo', c.fin_periodo,
                'gracia_hasta', c.gracia_hasta, 'cancelar_al_final', c.cancelar_al_final, 'origen', c.origen,
                'periodo', pl.periodo) order by p.orden)
              from public.contrataciones c join public.productos p on p.codigo = c.producto
              left join public.planes pl on pl.id = c.plan_id
             where c.licencia_id = l.id and c.estado <> 'terminada'), '[]'::jsonb),
        'prueba_hasta', (select max(x.hasta) from public.concesiones x where x.licencia_id = l.id
                           and x.motivo = 'prueba' and x.hasta > now()),
        'cambio_programado', (select jsonb_build_object('producto', pr.nombre, 'periodo', pl.periodo,
                'desde', (select s2.periodo_fin from public.suscripciones s2 where s2.licencia_id = l.id
                           and s2.reembolsada is null order by s2.creada desc limit 1))
              from public.peticiones_checkout x join public.planes pl on pl.id = x.plan_id
              join public.productos pr on pr.codigo = pl.producto
             where x.licencia_id = l.id and x.estado = 'programada' order by x.creada desc limit 1),
        'suscripcion', (select s.ref from public.suscripciones s where s.licencia_id = l.id and s.reembolsada is null
                          and s.estado not in ('canceled', 'incomplete_expired') order by s.creada desc limit 1)
        ) order by l.creada), '[]'::jsonb)
      from public.licencias l where l.cuenta_id = cuenta
$$;

-- ------------------------------------------------------------------------------------------- pagos
-- Cada evento una vez: «nuevo» (procesarlo), «reintento» (llegó antes y falló) o «hecho» (no hacer nada).
create or replace function licencia.pago_evento_empezar(id text, proveedor text, tipo text, ref text) returns text
language plpgsql security definer set search_path = '' as $$
declare e public.pagos_eventos;
begin
    insert into public.pagos_eventos (id, proveedor, tipo, ref_objeto, intentos)
    values (pago_evento_empezar.id, proveedor, tipo, ref, 1)
    on conflict on constraint pagos_eventos_pkey do nothing;
    if found then return 'nuevo'; end if;
    select * into e from public.pagos_eventos x where x.id = pago_evento_empezar.id for update;
    if e.procesado is not null then return 'hecho'; end if;
    update public.pagos_eventos x set intentos = x.intentos + 1 where x.id = e.id;
    return 'reintento';
end $$;

create or replace function licencia.pago_evento_marcar(id text, error text) returns void
language sql security definer set search_path = '' as $$
    update public.pagos_eventos x set procesado = case when pago_evento_marcar.error is null then now() end,
           error = left(pago_evento_marcar.error, 300)
     where x.id = pago_evento_marcar.id
$$;

-- Aplica el estado de una suscripción (§5.2) a las contrataciones 'stripe' de su licencia.
create or replace function licencia.pago_aplicar_suscripcion(s jsonb, evento text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    prov text := coalesce(s->>'proveedor', 'stripe');
    sref text := s->>'ref';
    leida timestamptz := (s->>'leida')::timestamptz;
    meta jsonb := coalesce(s->'metadata', '{}'::jsonb);
    est text := s->>'estado';
    fin timestamptz := (s->>'periodo_fin')::timestamptz;
    terminada timestamptz := (s->>'terminada')::timestamptz;
    fallo timestamptz := (s->>'primer_fallo')::timestamptz;
    sub public.suscripciones;
    l public.licencias;
    lid uuid;
    cli uuid;
    c_estado text;
    c_fin timestamptz;
    it jsonb;
    refs text[] := '{}';
    pl public.planes;
    comp uuid;
    actual public.contrataciones;
    hechos jsonb := '[]'::jsonb;
begin
    if sref is null or leida is null or est is null then raise exception 'peticion'; end if;
    select * into sub from public.suscripciones x where x.proveedor = prov and x.ref = sref;
    lid := coalesce(sub.licencia_id, nullif(meta->>'licencia', '')::uuid);
    select * into l from public.licencias x where x.id = lid for update;
    if not found or (meta ? 'cuenta' and l.cuenta_id is distinct from (meta->>'cuenta')::uuid) then
        raise exception 'huerfano';                   -- sin dueño válido: no se pierde ni da nada (§5.1, 8)
    end if;
    select * into sub from public.suscripciones x where x.proveedor = prov and x.ref = sref
       for update;
    if found and sub.actualizada_proveedor is not null and sub.actualizada_proveedor >= leida then
        return jsonb_build_object('aplicado', false, 'motivo', 'viejo', 'licencia', l.id);
    end if;

    if s->>'cliente' is not null then
        insert into public.clientes_pago (proveedor, ref_cliente, cuenta_id) values (prov, s->>'cliente', l.cuenta_id)
        on conflict (proveedor, ref_cliente) do nothing;
        select id into cli from public.clientes_pago where proveedor = prov and ref_cliente = s->>'cliente';
    end if;

    -- estado de las contrataciones (§5.2)
    c_fin := fin;
    c_estado := case
        when sub.reembolsada is not null then 'terminada'
        when sub.disputa is not null and est in ('active', 'trialing', 'past_due', 'unpaid') then 'suspendida'
        when est in ('active', 'trialing') then 'activa'
        when est in ('past_due', 'unpaid') then 'impagada'
        when est = 'paused' then 'suspendida'
        when est in ('canceled', 'incomplete_expired') then 'terminada'
        else null end;                                -- incomplete: el primer cobro no se completó, no da nada
    if c_estado = 'terminada' then c_fin := coalesce(terminada, now()); end if;

    for it in select * from jsonb_array_elements(coalesce(s->'items', '[]'::jsonb)) loop
        refs := refs || (it->>'ref');
        exit when c_estado is null;
        select * into pl from public.planes x where x.stripe_price = it->>'price';
        if not found then raise exception 'precio_desconocido'; end if;
        select * into actual from public.contrataciones c where c.origen = 'stripe' and c.ref_proveedor = it->>'ref'
           for update;
        if found and actual.licencia_id <> l.id then raise exception 'huerfano'; end if;
        if found and actual.producto <> pl.producto then
            -- subida PF-DES → PF-CRV en el mismo elemento: la vieja termina y la nueva empieza, sin hueco
            update public.contrataciones set estado = 'terminada', fin_periodo = now(), ref_proveedor = null,
                   motivo = 'cambio a ' || pl.producto, cambiada = now() where id = actual.id;
            actual := null;
        end if;
        if actual.id is null and c_estado = 'terminada' then
            null;                                     -- terminada sin haber dado nada (incompleta caducada): nada
        elsif actual.id is null then
            select id into comp from public.composiciones where producto = pl.producto order by version desc limit 1;
            insert into public.contrataciones (licencia_id, producto, composicion_id, plan_id, estado, fin_periodo,
                                               gracia_hasta, cancelar_al_final, origen, ref_proveedor, motivo)
            values (l.id, pl.producto, comp, pl.id, c_estado, c_fin,
                    case when c_estado = 'impagada' then coalesce(fallo, now()) + interval '14 days' end,
                    coalesce((s->>'cancelar_al_final')::boolean, false), 'stripe', it->>'ref', 'pago')
            returning * into actual;
        else
            update public.contrataciones c set estado = c_estado, plan_id = pl.id, fin_periodo = c_fin,
                   gracia_hasta = case when c_estado = 'impagada'
                                       then coalesce(c.gracia_hasta, coalesce(fallo, now()) + interval '14 days') end,
                   cancelar_al_final = coalesce((s->>'cancelar_al_final')::boolean, false),
                   motivo = case when c_estado = 'terminada' and sub.reembolsada is not null then 'reembolso'
                                 else c.motivo end,
                   cambiada = now()
             where c.id = actual.id;
        end if;
        hechos := hechos || jsonb_build_object('producto', pl.producto, 'estado', c_estado);
    end loop;

    -- elementos que ya no están en la suscripción: su contratación termina; las demás siguen
    update public.contrataciones c set estado = 'terminada', fin_periodo = now(), motivo = 'quitado del pago',
           cambiada = now()
     where c.origen = 'stripe' and c.licencia_id = l.id and c.estado <> 'terminada'
       and c.ref_proveedor = any (coalesce(sub.items, '{}')) and not (c.ref_proveedor = any (refs));

    insert into public.suscripciones (proveedor, ref, licencia_id, cliente_id, estado, periodo_fin, cancelar_al_final,
                                      actualizada_proveedor, items)
    values (prov, sref, l.id, cli, est, fin, coalesce((s->>'cancelar_al_final')::boolean, false), leida, refs)
    on conflict (proveedor, ref) do update set estado = excluded.estado, periodo_fin = excluded.periodo_fin,
        cancelar_al_final = excluded.cancelar_al_final, actualizada_proveedor = excluded.actualizada_proveedor,
        items = excluded.items, cliente_id = coalesce(excluded.cliente_id, public.suscripciones.cliente_id),
        cambiada = now();

    if c_estado is not null and meta ? 'peticion' then
        update public.peticiones_checkout set estado = 'pagada'
         where id = (meta->>'peticion')::uuid and licencia_id = l.id;
    end if;
    -- cambios de plan: pagada en cuanto su precio está en la suscripción y da derechos
    if c_estado in ('activa', 'impagada') then
        update public.peticiones_checkout x set estado = 'pagada'
          from public.planes px
         where x.licencia_id = l.id and x.modo <> 'checkout' and x.estado in ('creada', 'programada')
           and px.id = x.plan_id and px.stripe_price in (select it2->>'price'
                                                           from jsonb_array_elements(s->'items') it2);
    end if;
    insert into public.historial (licencia_id, quien, accion, despues)
    values (l.id, 'pagos:' || coalesce(evento, '?'), 'suscripcion',
            jsonb_build_object('ref', sref, 'estado', est, 'contrataciones', hechos));
    return jsonb_build_object('aplicado', true, 'licencia', l.id, 'contrataciones', hechos);
end $$;

create or replace function licencia.pago_registrar_factura(f jsonb) returns void
language plpgsql security definer set search_path = '' as $$
declare lid uuid;
begin
    select licencia_id into lid from public.suscripciones where proveedor = coalesce(f->>'proveedor', 'stripe')
       and ref = f->>'suscripcion';
    insert into public.facturas (proveedor, ref, numero, cargo, suscripcion_ref, licencia_id, importe_cent,
                                 impuesto_cent, moneda, estado, url, pais, nif_cliente, emitida)
    values (coalesce(f->>'proveedor', 'stripe'), f->>'ref', f->>'numero', f->>'cargo', f->>'suscripcion', lid,
            coalesce((f->>'importe_cent')::int, 0), coalesce((f->>'impuesto_cent')::int, 0),
            upper(coalesce(f->>'moneda', 'EUR')), coalesce(f->>'estado', ''), f->>'url', f->>'pais', f->>'nif',
            (f->>'emitida')::timestamptz)
    on conflict (proveedor, ref) do update set estado = excluded.estado, cargo = coalesce(excluded.cargo,
        public.facturas.cargo), numero = coalesce(excluded.numero, public.facturas.numero), url = excluded.url;
end $$;

-- Reembolso (§11 n.º 6): el total quita el acceso ya; el parcial solo se apunta. Devuelve la suscripción para que
-- `pagos` la cancele también en el proveedor.
create or replace function licencia.pago_reembolso(proveedor text, cargo text, ref text, importe_cent integer,
                                                   total boolean, evento text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    f public.facturas;
    sub public.suscripciones;
begin
    select * into f from public.facturas x where x.proveedor = pago_reembolso.proveedor and x.cargo = pago_reembolso.cargo;
    if not found then raise exception 'huerfano'; end if;
    insert into public.devoluciones (factura_id, importe_cent, total, motivo, pedida_por, ref_proveedor)
    values (f.id, importe_cent, total, 'reembolso', 'pagos:' || coalesce(evento, '?'), ref)
    on conflict (ref_proveedor) do nothing;
    if not total then return jsonb_build_object('total', false); end if;
    select * into sub from public.suscripciones x where x.proveedor = pago_reembolso.proveedor
       and x.ref = f.suscripcion_ref for update;
    if not found then return jsonb_build_object('total', true); end if;
    perform 1 from public.licencias where id = sub.licencia_id for update;
    update public.suscripciones set reembolsada = coalesce(reembolsada, now()), cambiada = now() where id = sub.id;
    update public.contrataciones c set estado = 'terminada', fin_periodo = now(), motivo = 'reembolso', cambiada = now()
     where c.origen = 'stripe' and c.licencia_id = sub.licencia_id and c.ref_proveedor = any (sub.items)
       and c.estado <> 'terminada';
    insert into public.historial (licencia_id, quien, accion, despues)
    values (sub.licencia_id, 'pagos:' || coalesce(evento, '?'), 'reembolso', jsonb_build_object('factura', f.ref));
    return jsonb_build_object('total', true, 'suscripcion', sub.ref);
end $$;

-- Disputa de un cargo (§4.7): abierta = suspendida; cerrada a favor = la próxima lectura de la suscripción la
-- devuelve a su estado; cerrada en contra = como un reembolso total.
create or replace function licencia.pago_disputa(proveedor text, cargo text, abierta boolean, ganada boolean,
                                                 evento text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    f public.facturas;
    sub public.suscripciones;
begin
    select * into f from public.facturas x where x.proveedor = pago_disputa.proveedor and x.cargo = pago_disputa.cargo;
    if not found then raise exception 'huerfano'; end if;
    select * into sub from public.suscripciones x where x.proveedor = pago_disputa.proveedor
       and x.ref = f.suscripcion_ref;
    if not found then raise exception 'huerfano'; end if;
    perform 1 from public.licencias where id = sub.licencia_id for update;
    if abierta then
        update public.suscripciones set disputa = coalesce(disputa, now()), cambiada = now() where id = sub.id;
        update public.contrataciones c set estado = 'suspendida', motivo = 'disputa', cambiada = now()
         where c.origen = 'stripe' and c.licencia_id = sub.licencia_id and c.ref_proveedor = any (sub.items)
           and c.estado in ('activa', 'impagada');
    elsif ganada then
        update public.suscripciones set disputa = null, actualizada_proveedor = null, cambiada = now()
         where id = sub.id;
    else
        update public.suscripciones set disputa = null, reembolsada = coalesce(reembolsada, now()), cambiada = now()
         where id = sub.id;
        update public.contrataciones c set estado = 'terminada', fin_periodo = now(), motivo = 'disputa perdida',
               cambiada = now()
         where c.origen = 'stripe' and c.licencia_id = sub.licencia_id and c.ref_proveedor = any (sub.items)
           and c.estado <> 'terminada';
    end if;
    insert into public.historial (licencia_id, quien, accion, despues)
    values (sub.licencia_id, 'pagos:' || coalesce(evento, '?'), 'disputa',
            jsonb_build_object('factura', f.ref, 'abierta', abierta, 'ganada', ganada));
    return jsonb_build_object('suscripcion', sub.ref, 'releer', not abierta and ganada);
end $$;

-- Precios para la página «Precios» (sin importes inventados: los que haya en `planes`, o ninguno).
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
$$;

create or replace function licencia.cliente_de(cuenta uuid) returns text
language sql stable security definer set search_path = '' as $$
    select ref_cliente from public.clientes_pago where cuenta_id = cuenta and proveedor = 'stripe'
$$;

-- Las de 005 y las de aquí: solo la clave de servicio.
do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
