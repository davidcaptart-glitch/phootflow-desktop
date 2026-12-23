-- 012 · LICENSING: precios de la página web (D-274) y prueba de 30 días (D-273). Necesita la 003, la 005 y la 008.
-- No toca la 003 ni `ajustes`. Idempotente. Reversible con 012_precios_down.sql. NO APLICADA: la aplica David.
--
-- Todo lo que cuesta algo está aquí y solo aquí; el navegador pide el total al servidor (`licencia.presupuesto`) y
-- lo enseña. Dinero en céntimos enteros, IVA incluido, EUR.
--   · `tarifas`: los números (familia, espacio, descuento por número de familias, tope de Completo, meses que se
--     pagan en el anual, días de prueba, PCs por licencia, personas mínimas de un equipo). Una sola activa; cambiar
--     un número = otra fila (versión), así se sabe con qué tarifa se calculó cada cosa.
--   · `oferta`: qué se enseña en Precios, con su papel (familia, espacio o completo), si está a la venta o
--     «Próximamente», y los módulos que se nombran. Los espacios se pueden añadir sobre las familias de
--     `workspace_compatibles` (la tabla de la 003; aquí solo se añaden filas).
-- Las licencias ya dadas no cambian (D-144): las contrataciones guardan su composición y su plan.
--
-- Cuentas (D-274): familia 12,95 €; espacio 4,95 € cada uno; dos familias −10 %, tres −30 % (solo sobre las
-- familias; el total de las familias se redondea al céntimo, la mitad hacia arriba, y el descuento es lo que falta);
-- las cuatro familias = Completo; si lo elegido pasa de Completo (43 €), se cobra Completo. Anual = 10 meses.
-- Errores: peticion, no_existe, proximamente, sin_familia, pasa_de_completo.

begin;

create table if not exists public.tarifas (
    version         integer primary key check (version >= 1),
    moneda          text not null default 'EUR' check (moneda ~ '^[A-Z]{3}$'),
    familia_cent    integer not null check (familia_cent >= 0),
    espacio_cent    integer not null check (espacio_cent >= 0),
    descuentos      jsonb not null,                    -- {"2": 10, "3": 30}: % sobre las familias según cuántas
    completo_cent   integer not null check (completo_cent >= 0),
    meses_anual     integer not null check (meses_anual between 1 and 12),
    prueba_dias     integer not null check (prueba_dias between 1 and 90),
    pcs             integer not null check (pcs >= 1),
    equipo_min      integer not null check (equipo_min >= 2),
    activa          boolean not null default false,
    nota            text not null default '',
    creada          timestamptz not null default now()
);
create unique index if not exists tarifas_activa_idx on public.tarifas ((true)) where activa;

create table if not exists public.oferta (
    producto    text primary key references public.productos(codigo),
    papel       text not null check (papel in ('familia', 'espacio', 'completo')),
    nombre      text not null,                         -- el de la página: «Photography», «En directo»…
    resumen     text not null default '',
    modulos     text[] not null default '{}',          -- lo que se nombra (Events, Studio…), no lo que autoriza
    incluye     text[] not null default '{}',          -- espacios que ya trae una familia (Retrato en Photography)
    estado      text not null check (estado in ('venta', 'proximamente')),
    orden       integer not null default 0
);

alter table public.tarifas enable row level security;
alter table public.oferta enable row level security;
revoke all on public.tarifas, public.oferta from anon, authenticated;

-- ---------------------------------------------------------------------- catálogo que pide D-274 (sin tocar la 003)
insert into public.derechos (codigo, tipo, descripcion) values
    ('workspace.live.access', 'workspace', 'Entrar en EN DIRECTO'),
    ('workspace.jewelry.access', 'workspace', 'Entrar en JOYERÍA')
on conflict (codigo) do nothing;

insert into public.productos (codigo, nombre, categoria, descripcion, vendible, orden, requiere) values
    ('PF-3D', 'PHOOTFLOW 3D DESIGN', 'principal', 'Piezas, figuras y escenas en 3D.', false, 45, '{}'),
    ('WS-LIVE', 'EN DIRECTO', 'workspace', 'Carpeta en directo y pantalla del evento sobre Events.', false, 205,
     array['environment.events.access']),
    ('WS-JEWELRY', 'JOYERÍA', 'workspace', 'Joyería sobre 3D Design.', false, 210, '{}')
on conflict (codigo) do nothing;

insert into public.composiciones (producto, version, derechos, nota)
select x.p, 1, x.d, 'D-274'
  from (values ('PF-3D', array['environment.vector.access', 'ai.vectorization']),
               ('WS-LIVE', array['workspace.live.access']),
               ('WS-JEWELRY', array['workspace.jewelry.access'])) x(p, d)
 where not exists (select 1 from public.composiciones c where c.producto = x.p);

-- COMPLETE con todo (D-274 n.º 4): versión nueva con los espacios nuevos. Quien ya lo tiene sigue con la suya.
insert into public.composiciones (producto, version, derechos, nota)
select 'PF-ALL', v.version + 1,
       (select array_agg(distinct d order by d) from unnest(v.derechos || array['workspace.live.access',
            'workspace.jewelry.access']) d), 'D-274: con En directo y Joyería'
  from public.composiciones v
 where v.producto = 'PF-ALL' and v.version = (select max(version) from public.composiciones where producto = 'PF-ALL')
   and not ('workspace.live.access' = any (v.derechos));

-- Dónde se añade cada espacio (D-274: sin DESIGN aparte; sus espacios pasan a Creative). Las filas de PF-DES se
-- quedan para quien ya lo tiene.
insert into public.workspace_compatibles (workspace, producto) values
    ('WS-TATTOO', 'PF-CRV'), ('WS-SIGNAGE', 'PF-CRV'), ('WS-DTF', 'PF-CRV'), ('WS-LIVE', 'PF-PHO'),
    ('WS-JEWELRY', 'PF-3D')
on conflict do nothing;

-- FASHION a la venta desde el primer día (D-274 n.º 7). DESIGN ya no sale en la página (n.º 3: no está en `oferta`);
-- sigue `vendible` para los planes de la 008 hasta que comprar pase a la tarifa (fase 2 de D-274).
update public.productos set vendible = true where codigo = 'PF-FSH' and not vendible;

insert into public.tarifas (version, familia_cent, espacio_cent, descuentos, completo_cent, meses_anual, prueba_dias,
                            pcs, equipo_min, activa, nota)
values (1, 1295, 495, '{"2": 10, "3": 30}', 4300, 10, 30, 2, 2, true, 'D-274 y D-273 (23/12/2026)')
on conflict (version) do nothing;

insert into public.oferta (producto, papel, nombre, resumen, modulos, incluye, estado, orden) values
    ('PF-PHO', 'familia', 'Photography', 'Sesiones, revelado y retoque. Incluye el espacio Retrato.',
     array['Events', 'Studio', 'Edits'], array['WS-PORTRAIT'], 'venta', 10),
    ('PF-CRV', 'familia', 'Creative', 'Carteles, logotipos, álbumes y catálogos.',
     array['Graphics', 'Vector', 'Flow'], '{}', 'venta', 20),
    ('PF-FSH', 'familia', 'Fashion', 'Diseño de prendas y su ficha técnica.',
     array['Fashion', 'Graphics', 'Vector'], '{}', 'venta', 30),
    ('PF-3D', 'familia', '3D Design', 'Piezas, figuras y escenas en 3D.',
     array['Vector', 'Forms', 'Sculpt', 'Render'], '{}', 'proximamente', 40),
    ('PF-ALL', 'completo', 'Completo', 'Todas las familias y todos los espacios.', '{}', '{}', 'proximamente', 50),
    ('WS-LIVE', 'espacio', 'En directo', '', '{}', '{}', 'proximamente', 110),
    ('WS-CELEBRATION', 'espacio', 'Celebraciones', '', '{}', '{}', 'proximamente', 120),
    ('WS-NIGHTLIFE', 'espacio', 'Noche', '', '{}', '{}', 'proximamente', 130),
    ('WS-SPORTS', 'espacio', 'Deporte', '', '{}', '{}', 'proximamente', 140),
    ('WS-PRODUCT', 'espacio', 'Producto', '', '{}', '{}', 'proximamente', 150),
    ('WS-REAL-ESTATE', 'espacio', 'Inmobiliaria', '', '{}', '{}', 'proximamente', 160),
    ('WS-TATTOO', 'espacio', 'Tatuaje', '', '{}', '{}', 'proximamente', 170),
    ('WS-SIGNAGE', 'espacio', 'Rotulación', '', '{}', '{}', 'proximamente', 180),
    ('WS-DTF', 'espacio', 'DTF', '', '{}', '{}', 'proximamente', 190),
    ('WS-BRAND', 'espacio', 'Marca', '', '{}', '{}', 'proximamente', 200),
    ('WS-JEWELRY', 'espacio', 'Joyería', '', '{}', '{}', 'proximamente', 210)
on conflict (producto) do nothing;

-- ------------------------------------------------------------------------------------------------- funciones
create or replace function licencia.tarifa_activa() returns public.tarifas
language sql stable security definer set search_path = '' as $$
    select * from public.tarifas where activa
$$;

-- La página «Precios»: los números de la tarifa y lo que se ofrece, con las familias sobre las que se añade cada
-- espacio. Sin totales: esos los da `presupuesto`.
create or replace function licencia.tarifa() returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'version', t.version, 'moneda', t.moneda, 'iva_incluido', true,
        'familia_cent', t.familia_cent, 'espacio_cent', t.espacio_cent, 'descuentos', t.descuentos,
        'completo_cent', t.completo_cent, 'meses_anual', t.meses_anual, 'prueba_dias', t.prueba_dias,
        'pcs', t.pcs, 'equipo_min', t.equipo_min,
        'oferta', (select coalesce(jsonb_agg(jsonb_build_object('producto', o.producto, 'papel', o.papel,
                       'nombre', o.nombre, 'resumen', o.resumen, 'modulos', to_jsonb(o.modulos),
                       'incluye', to_jsonb(o.incluye), 'estado', o.estado,
                       'sobre', (select coalesce(jsonb_agg(w.producto order by f.orden), '[]'::jsonb)
                                   from public.workspace_compatibles w
                                   join public.oferta f on f.producto = w.producto and f.papel = 'familia'
                                  where w.workspace = o.producto))
                     order by o.orden), '[]'::jsonb) from public.oferta o))
      from public.tarifas t where t.activa
$$;

-- Cuánto cuesta lo elegido. `venta` = solo lo que está a la venta (la página y comprar); false, para enseñar
-- precios de lo que llega «Próximamente».
create or replace function licencia.presupuesto(familias text[], espacios text[], periodo text,
                                                venta boolean default true) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
    t public.tarifas;
    fams text[] := coalesce((select array_agg(distinct x) from unnest(familias) x), '{}');
    esps text[] := coalesce((select array_agg(distinct x) from unnest(espacios) x), '{}');
    n_total integer;
    n integer;
    pct integer := 0;
    suma integer;
    fam_cent integer;
    mensual integer;
    completo boolean := false;
    supera boolean := false;
    lineas jsonb := '[]';
    o record;
begin
    select * into t from public.tarifas where activa;
    if not found then raise exception 'no_existe'; end if;
    if periodo not in ('mensual', 'anual') then raise exception 'peticion'; end if;
    if cardinality(fams) = 0 then raise exception 'peticion'; end if;
    if cardinality(fams) <> cardinality(familias) or cardinality(esps) <> cardinality(coalesce(espacios, '{}'))
       or cardinality(fams) > 10 or cardinality(esps) > 30 then
        raise exception 'peticion';
    end if;
    -- lo pedido tiene que estar en la oferta con su papel
    if exists (select 1 from unnest(fams) x where not exists (select 1 from public.oferta f
                where f.producto = x and f.papel in ('familia', 'completo')))
       or exists (select 1 from unnest(esps) x where not exists (select 1 from public.oferta f
                where f.producto = x and f.papel = 'espacio')) then
        raise exception 'no_existe';
    end if;
    if venta and exists (select 1 from public.oferta f where f.producto = any (fams || esps)
                          and f.estado <> 'venta') then
        raise exception 'proximamente';
    end if;
    completo := exists (select 1 from public.oferta f where f.producto = any (fams) and f.papel = 'completo');
    fams := array(select x from unnest(fams) x join public.oferta f on f.producto = x and f.papel = 'familia'
                   order by f.orden);
    select count(*) into n_total from public.oferta where papel = 'familia';
    n := cardinality(fams);
    if not completo then
        -- cada espacio, sobre una familia elegida en la que se pueda añadir
        if exists (select 1 from unnest(esps) e where not exists (select 1 from public.workspace_compatibles w
                    where w.workspace = e and w.producto = any (fams))) then
            raise exception 'sin_familia';
        end if;
        if n >= n_total then completo := true; end if;   -- las cuatro familias = Completo
    end if;
    if not completo then
        pct := coalesce((select d.value::integer from jsonb_each_text(t.descuentos) d
                          where d.key::integer <= n order by d.key::integer desc limit 1), 0);
        suma := n * t.familia_cent;
        fam_cent := (suma * (100 - pct) + 50) / 100;
        mensual := fam_cent + cardinality(esps) * t.espacio_cent;
        if mensual > t.completo_cent then
            supera := true;
            completo := true;
        end if;
    end if;
    if completo then
        if venta and (select estado from public.oferta where producto = 'PF-ALL') <> 'venta' then
            raise exception 'pasa_de_completo';
        end if;
        mensual := t.completo_cent;
        lineas := jsonb_build_array(jsonb_build_object('producto', 'PF-ALL', 'nombre',
                    (select nombre from public.oferta where producto = 'PF-ALL'), 'cent', t.completo_cent));
        fams := array['PF-ALL'];
        esps := '{}';
        suma := t.completo_cent;
        pct := 0;
        fam_cent := t.completo_cent;
    else
        for o in select f.producto, f.nombre, f.papel from public.oferta f where f.producto = any (fams || esps)
                  order by f.papel <> 'familia', f.orden loop
            lineas := lineas || jsonb_build_object('producto', o.producto, 'nombre', o.nombre, 'cent',
                        case when o.papel = 'familia' then t.familia_cent else t.espacio_cent end);
        end loop;
    end if;
    return jsonb_build_object(
        'tarifa', t.version, 'moneda', t.moneda, 'iva_incluido', true, 'periodo', periodo,
        'familias', to_jsonb(fams), 'espacios', to_jsonb(esps), 'lineas', lineas,
        'familias_cent', suma, 'descuento_pct', pct, 'descuento_cent', suma - fam_cent,
        'espacios_cent', mensual - fam_cent, 'mensual_cent', mensual,
        'meses', case when periodo = 'anual' then t.meses_anual else 1 end,
        'total_cent', mensual * case when periodo = 'anual' then t.meses_anual else 1 end,
        'completo', completo, 'supera_completo', supera);
end $$;

-- Prueba con todo abierto (D-273): los días salen de la tarifa activa (30), no de una constante. Lo demás, como en
-- la 005. Al acabar quedan las contrataciones que haya (o ninguna = la versión gratuita, fase 4).
create or replace function licencia.prueba_empezar(cuenta uuid, huella text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    h text := lower(trim(prueba_empezar.huella));
    l public.licencias;
    dias integer := coalesce((select t.prueba_dias from public.tarifas t where t.activa), 30);
    fin timestamptz := now() + make_interval(days => dias);
    dchos text[];
begin
    if h !~ '^[0-9a-f]{16,64}$' then raise exception 'peticion'; end if;
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    perform pg_advisory_xact_lock(hashtextextended('prueba:' || cuenta::text, 0));
    perform pg_advisory_xact_lock(hashtextextended('prueba-h:' || h, 0));
    if exists (select 1 from public.pruebas p where p.cuenta_id = cuenta) then raise exception 'prueba_usada'; end if;
    if exists (select 1 from public.pruebas p where p.huella = h) then raise exception 'prueba_usada_equipo'; end if;
    select * into l from public.licencias x where x.cuenta_id = cuenta and x.producto = 'escritorio'
     order by x.creada limit 1 for update;
    if found and (exists (select 1 from public.contrataciones c where c.licencia_id = l.id
                           and c.estado in ('activa', 'impagada'))
               or exists (select 1 from public.concesiones c where c.licencia_id = l.id
                           and (c.hasta is null or c.hasta > now()))) then
        raise exception 'ya_tiene_licencia';
    end if;
    if not found then
        insert into public.licencias (clave, titular, origen, cuenta_id, notas)
        values (licencia.nueva_clave(), '', 'web', cuenta, 'creada con la prueba gratuita')
        returning * into l;
    end if;
    select c.derechos into dchos from public.composiciones c where c.producto = 'PF-ALL'
     order by c.version desc limit 1;
    insert into public.concesiones (licencia_id, derecho, hasta, motivo)
    select l.id, d, fin, 'prueba' from unnest(dchos) d;
    insert into public.pruebas (cuenta_id, huella, licencia_id, hasta) values (cuenta, h, l.id, fin);
    insert into public.historial (licencia_id, quien, accion, despues)
    values (l.id, 'cuenta:' || cuenta, 'prueba', jsonb_build_object('hasta', fin, 'dias', dias));
    return jsonb_build_object('licencia_id', l.id, 'clave', l.clave, 'hasta', fin, 'dias', dias);
end $$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('tarifa_activa', 'tarifa', 'presupuesto',
                                                             'prueba_empezar') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
