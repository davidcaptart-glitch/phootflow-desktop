-- Modelo comercial modular (docs/modelo_comercial.md).
-- Catálogo (productos principales y Specialized Workspaces), derechos (FeatureGrants), composiciones versionadas,
-- planes (precios: los pone David, aquí no se inserta ninguno), contrataciones (varias por licencia), concesiones
-- sueltas e historial. La licencia sigue siendo la tabla `licencias`: no hay una segunda entidad de licencias.
-- Igual que las demás tablas: RLS activo y sin políticas, solo entra el rol de servicio.
-- Reversible con 003_catalogo_down.sql. Idempotente: se puede volver a ejecutar.
-- El catálogo sembrado debe coincidir con derechos.CATALOGO_V1 (lo comprueban las pruebas).

create table if not exists public.derechos (
    codigo       text primary key check (codigo ~ '^[a-z_]+(\.[a-z_]+(-[a-z_]+)*)+$'),
    tipo         text not null check (tipo in ('entorno', 'funcion', 'workspace')),
    descripcion  text not null default '',
    activo       boolean not null default true
);

create table if not exists public.productos (
    codigo          text primary key check (codigo ~ '^(PF|WS|SV)-[A-Z0-9]+(-[A-Z0-9]+)*$'),
    nombre          text not null,
    categoria       text not null check (categoria in ('principal', 'workspace', 'servicio')),
    descripcion     text not null default '',
    vendible        boolean not null default false,   -- se puede contratar en la página comercial
    activo          boolean not null default true,    -- false: retirado del catálogo (las contrataciones siguen)
    orden           integer not null default 0,
    requiere        text[] not null default '{}',     -- entornos que necesita un workspace (informativo)
    stripe_product  text unique,                      -- prod_… de Stripe
    creado          timestamptz not null default now()
);

-- Lo que concede un producto, versionado: la versión más alta es la que se vende.
create table if not exists public.composiciones (
    id        uuid primary key default gen_random_uuid(),
    producto  text not null references public.productos(codigo),
    version   integer not null check (version >= 1),
    derechos  text[] not null,
    nota      text not null default '',
    creada    timestamptz not null default now(),
    unique (producto, version),
    unique (id, producto)
);

-- Dónde se puede comprar un workspace como añadido. Lo incluido va en la composición del producto (PF-ALL).
create table if not exists public.workspace_compatibles (
    workspace  text not null references public.productos(codigo),
    producto   text not null references public.productos(codigo),
    primary key (workspace, producto)
);

create table if not exists public.planes (
    id            uuid primary key default gen_random_uuid(),
    producto      text not null references public.productos(codigo),
    nombre        text not null default '',
    periodo       text not null check (periodo in ('mensual', 'anual', 'perpetuo')),
    precio_cent   integer not null check (precio_cent >= 0),
    moneda        text not null default 'EUR' check (moneda ~ '^[A-Z]{3}$'),
    activo        boolean not null default true,
    stripe_price  text unique,                         -- price_… de Stripe
    creado        timestamptz not null default now()
);

-- Una fila por producto o workspace contratado. Fija la composición con la que se vendió.
-- estado: activa (hasta fin_periodo; null = sin fin), impagada (pago fallido: vale hasta gracia_hasta),
-- suspendida, terminada. «Cancelar al final del periodo» = activa con cancelar_al_final y su fin_periodo.
create table if not exists public.contrataciones (
    id                 uuid primary key default gen_random_uuid(),
    licencia_id        uuid not null references public.licencias(id) on delete cascade,
    producto           text not null references public.productos(codigo),
    composicion_id     uuid not null,
    plan_id            uuid references public.planes(id),
    estado             text not null default 'activa'
                           check (estado in ('activa', 'impagada', 'suspendida', 'terminada')),
    inicio             timestamptz not null default now(),
    fin_periodo        timestamptz,
    gracia_hasta       timestamptz,
    cancelar_al_final  boolean not null default false,
    origen             text not null default 'manual'
                           check (origen in ('manual', 'legado', 'stripe', 'google_play', 'app_store', 'web')),
    ref_proveedor      text,                            -- si_… (elemento de la suscripción de Stripe)
    motivo             text not null default '',
    creada             timestamptz not null default now(),
    cambiada           timestamptz not null default now(),
    foreign key (composicion_id, producto) references public.composiciones(id, producto)
);
create index if not exists contrataciones_licencia_idx on public.contrataciones (licencia_id);
create unique index if not exists contrataciones_ref_idx on public.contrataciones (origen, ref_proveedor)
    where ref_proveedor is not null;

-- Derechos sueltos de una licencia: heredados de una contratación anterior, cortesía, prueba…
create table if not exists public.concesiones (
    id           uuid primary key default gen_random_uuid(),
    licencia_id  uuid not null references public.licencias(id) on delete cascade,
    derecho      text not null references public.derechos(codigo),
    desde        timestamptz not null default now(),
    hasta        timestamptz,
    motivo       text not null,
    creada       timestamptz not null default now()
);
create index if not exists concesiones_licencia_idx on public.concesiones (licencia_id);

create table if not exists public.historial (
    id           bigint generated always as identity primary key,
    licencia_id  uuid references public.licencias(id) on delete set null,
    quien        text not null default '',
    accion       text not null,
    antes        jsonb,
    despues      jsonb,
    cuando       timestamptz not null default now()
);
create index if not exists historial_licencia_idx on public.historial (licencia_id, cuando desc);

-- Una composición solo puede nombrar derechos que existan.
create or replace function public.composiciones_valida() returns trigger
language plpgsql set search_path = public as $$
declare falta text;
begin
    select d into falta from unnest(new.derechos) d where not exists (select 1 from derechos where codigo = d) limit 1;
    if falta is not null then
        raise exception 'derecho desconocido: %', falta;
    end if;
    return new;
end $$;
drop trigger if exists composiciones_valida on public.composiciones;
create trigger composiciones_valida before insert or update on public.composiciones
    for each row execute function public.composiciones_valida();

alter table public.derechos              enable row level security;
alter table public.productos             enable row level security;
alter table public.composiciones         enable row level security;
alter table public.workspace_compatibles enable row level security;
alter table public.planes                enable row level security;
alter table public.contrataciones        enable row level security;
alter table public.concesiones           enable row level security;
alter table public.historial             enable row level security;
revoke all on public.derechos, public.productos, public.composiciones, public.workspace_compatibles,
    public.planes, public.contrataciones, public.concesiones, public.historial from anon, authenticated;
revoke all on function public.composiciones_valida() from public, anon, authenticated;

-- ------------------------------------------------------------------ catálogo v1
insert into public.derechos (codigo, tipo, descripcion) values
    ('environment.events.access', 'entorno', 'Entrar en EVENTS'),
    ('environment.studio.access', 'entorno', 'Entrar en STUDIO'),
    ('environment.edits.access', 'entorno', 'Entrar en EDITS'),
    ('environment.graphics.access', 'entorno', 'Entrar en GRAPHICS'),
    ('environment.vector.access', 'entorno', 'Entrar en VECTOR'),
    ('environment.fashion.access', 'entorno', 'Entrar en FASHION'),
    ('environment.flow.access', 'entorno', 'Entrar en FLOW'),
    ('ai.enhance', 'funcion', 'Mejorar con IA (aclarar, enfocar, restaurar caras)'),
    ('ai.vectorization', 'funcion', 'Vectorizar con el AI Core'),
    ('production.preflight', 'funcion', 'Preflight y salidas de imprenta del motor de producción'),
    ('workspace.tattoo.access', 'workspace', 'Entrar en TATTOO STUDIO'),
    ('workspace.celebration.access', 'workspace', 'Entrar en CELEBRATION STUDIO'),
    ('workspace.dtf.access', 'workspace', 'Entrar en DTF PRODUCTION'),
    ('workspace.nightlife.access', 'workspace', 'Entrar en NIGHTLIFE STUDIO'),
    ('workspace.signage.access', 'workspace', 'Entrar en SIGNAGE STUDIO'),
    ('workspace.product.access', 'workspace', 'Entrar en PRODUCT STUDIO'),
    ('workspace.sports.access', 'workspace', 'Entrar en SPORTS STUDIO'),
    ('workspace.engraving.access', 'workspace', 'Entrar en ENGRAVING STUDIO'),
    ('workspace.brand.access', 'workspace', 'Entrar en BRAND STUDIO'),
    ('workspace.portrait.access', 'workspace', 'Entrar en PORTRAIT STUDIO'),
    ('workspace.real-estate.access', 'workspace', 'Entrar en REAL ESTATE STUDIO')
on conflict (codigo) do nothing;

insert into public.productos (codigo, nombre, categoria, vendible, orden, requiere, descripcion) values
    ('PF-PHO', 'PHOOTFLOW PHOTOGRAPHY', 'principal', true, 10, '{}',
     'Fotografía profesional: sesiones de eventos, revelado RAW, edición y retoque.'),
    ('PF-DES', 'PHOOTFLOW DESIGN', 'principal', true, 20, '{}',
     'Diseño gráfico y vectorial: publicaciones, carteles, ilustración, logotipos e iconos.'),
    ('PF-FSH', 'PHOOTFLOW FASHION SUITE', 'principal', false, 30, '{}',
     'Diseño y personalización de prendas en 3D, estampados, materiales y preparación para producción.'),
    ('PF-CRV', 'PHOOTFLOW CREATIVE', 'principal', true, 40, '{}',
     'Organización, composición, presentación y entrega de proyectos creativos.'),
    ('PF-ALL', 'PHOOTFLOW COMPLETE', 'principal', true, 50, '{}',
     'Todo el ecosistema PhootFlow.'),
    ('WS-TATTOO', 'TATTOO STUDIO', 'workspace', false, 110,
     array['environment.graphics.access', 'environment.vector.access'],
     'Especialización para tatuadores sobre Graphics y Vector.'),
    ('WS-CELEBRATION', 'CELEBRATION STUDIO', 'workspace', false, 120,
     array['environment.events.access'],
     'Especialización para bodas, bautizos, comuniones y celebraciones sobre Events.'),
    ('WS-DTF', 'DTF PRODUCTION', 'workspace', false, 130,
     array['environment.graphics.access', 'environment.vector.access'],
     'Preparación de diseños y planchas para impresión DTF sobre Graphics y Vector.'),
    ('WS-NIGHTLIFE', 'NIGHTLIFE STUDIO', 'workspace', false, 140,
     array['environment.events.access', 'environment.studio.access', 'environment.edits.access'],
     'Especialización para fotografía nocturna, discotecas, conciertos y festivales sobre Events, Studio y Edits.'),
    ('WS-SIGNAGE', 'SIGNAGE STUDIO', 'workspace', false, 150,
     array['environment.graphics.access', 'environment.vector.access'],
     'Rotulación de vehículos y señalética sobre Graphics y Vector.'),
    ('WS-PRODUCT', 'PRODUCT STUDIO', 'workspace', false, 170,
     array['environment.studio.access', 'environment.edits.access'],
     'Fotografía y producción visual de producto (fondos, escenas, ecommerce) sobre Studio y Edits.'),
    ('WS-SPORTS', 'SPORTS STUDIO', 'workspace', false, 160,
     array['environment.events.access'],
     'Fotografía deportiva sobre Events: eventos, equipos, deportistas, galerías y entrega.'),
    ('WS-ENGRAVING', 'ENGRAVING STUDIO', 'workspace', false, 180,
     array['environment.vector.access'],
     'Grabado y marcaje láser sobre Vector: piezas a tamaño real, preparación y producción.'),
    ('WS-BRAND', 'BRAND STUDIO', 'workspace', false, 190,
     array['environment.graphics.access', 'environment.vector.access'],
     'Identidad corporativa y gestión de marca sobre Graphics y Vector (manual de marca con Flow).'),
    ('WS-PORTRAIT', 'PORTRAIT STUDIO', 'workspace', false, 200,
     array['environment.studio.access', 'environment.edits.access'],
     'Fotografía de retrato sobre Studio y Edits: sesiones y clientes, selección, retoque, luz y entrega.'),
    ('WS-REAL-ESTATE', 'REAL ESTATE STUDIO', 'workspace', false, 200,
     array['environment.studio.access', 'environment.edits.access'],
     'Fotografía inmobiliaria sobre Studio y Edits: propiedades, HDR, perspectiva, staging y entrega.')
on conflict (codigo) do nothing;

insert into public.composiciones (producto, version, derechos, nota) values
    ('PF-PHO', 1, array['environment.events.access', 'environment.studio.access', 'environment.edits.access',
                        'ai.enhance', 'workspace.portrait.access'], 'catálogo v1'),
    ('PF-DES', 1, array['environment.graphics.access', 'environment.vector.access', 'ai.vectorization'],
     'catálogo v1'),
    ('PF-FSH', 1, array['environment.fashion.access', 'environment.graphics.access', 'environment.vector.access',
                        'ai.vectorization', 'production.preflight'], 'catálogo v1'),
    ('PF-CRV', 1, array['environment.graphics.access', 'environment.vector.access', 'ai.vectorization',
                        'environment.flow.access', 'production.preflight'], 'catálogo v1'),
    ('PF-ALL', 1, array['environment.events.access', 'environment.studio.access', 'environment.edits.access',
                        'environment.graphics.access', 'environment.vector.access', 'environment.fashion.access',
                        'environment.flow.access', 'ai.enhance', 'ai.vectorization', 'production.preflight',
                        'workspace.tattoo.access', 'workspace.celebration.access', 'workspace.dtf.access',
                        'workspace.nightlife.access', 'workspace.signage.access',
                        'workspace.product.access', 'workspace.sports.access', 'workspace.portrait.access', 'workspace.real-estate.access',
                        'workspace.brand.access'],
     'catálogo v1'),
    ('WS-TATTOO', 1, array['workspace.tattoo.access'], 'catálogo v1'),
    ('WS-CELEBRATION', 1, array['workspace.celebration.access'], 'catálogo v1'),
    ('WS-DTF', 1, array['workspace.dtf.access'], 'catálogo v1'),
    ('WS-NIGHTLIFE', 1, array['workspace.nightlife.access'], 'catálogo v1'),
    ('WS-SIGNAGE', 1, array['workspace.signage.access'], 'catálogo v1'),
    ('WS-PRODUCT', 1, array['workspace.product.access'], 'catálogo v1'),
    ('WS-SPORTS', 1, array['workspace.sports.access'], 'catálogo v1'),
    ('WS-ENGRAVING', 1, array['workspace.engraving.access'], 'catálogo v1'),
    ('WS-BRAND', 1, array['workspace.brand.access'], 'catálogo v1'),
    ('WS-PORTRAIT', 1, array['workspace.portrait.access'], 'catálogo v1'),
    ('WS-REAL-ESTATE', 1, array['workspace.real-estate.access'], 'catálogo v1')
on conflict (producto, version) do nothing;

insert into public.workspace_compatibles (workspace, producto) values
    ('WS-TATTOO', 'PF-DES'),
    ('WS-CELEBRATION', 'PF-PHO'),
    ('WS-DTF', 'PF-DES'),
    ('WS-DTF', 'PF-FSH'),
    ('WS-NIGHTLIFE', 'PF-PHO'),
    ('WS-SIGNAGE', 'PF-DES'),
    ('WS-PRODUCT', 'PF-PHO'),
    ('WS-SPORTS', 'PF-PHO'),
    ('WS-REAL-ESTATE', 'PF-PHO'),
    ('WS-BRAND', 'PF-CRV'),
    ('WS-BRAND', 'PF-DES')
on conflict do nothing;

-- ------------------------------------------------------------------ clientes actuales
-- Toda licencia de escritorio tenía acceso a todo: pasa a PF-ALL sin fin (o hasta su caducidad). Lite y Pro
-- (apps móviles) no cambian.
with nuevas as (
    insert into public.contrataciones (licencia_id, producto, composicion_id, estado, fin_periodo, origen, motivo)
    select l.id, 'PF-ALL', c.id, 'activa', l.caduca, 'legado', 'licencia de escritorio anterior al catálogo'
    from public.licencias l
    join public.composiciones c on c.producto = 'PF-ALL' and c.version = 1
    where l.producto = 'escritorio'
      and not exists (select 1 from public.contrataciones x where x.licencia_id = l.id)
    returning id, licencia_id
)
insert into public.historial (licencia_id, quien, accion, despues)
select licencia_id, 'migración 003', 'contratar', jsonb_build_object('contratacion', id, 'producto', 'PF-ALL',
                                                                  'origen', 'legado')
from nuevas;
