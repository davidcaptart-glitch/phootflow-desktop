-- 010 · Backoffice común (docs/licencias_web.md §8): roles de administración, auditoría de solo añadir y las
-- funciones de LICENSING que usa la función `admin`. La migración es común: «Registro de errores» añadirá las suyas en
-- su esquema `errores` sin tocar estas tablas. Necesita la 004, la 005 y la 008. No toca la 003 ni `ajustes`.
-- Idempotente. Reversible con 010_admin_down.sql. NO APLICADA: la aplica David cuando él lo diga.
--
-- El primer `owner` lo pone David a mano en el SQL Editor (no hay forma de darse un rol desde fuera):
--   insert into public.admin_roles (usuario_id, rol, dado_por) values ('<su id de auth.users>', 'owner', 'david');
-- Roles: owner (todo), soporte (clientes, licencias, equipos y errores; sin dinero), finanzas (pagos y devoluciones).
-- Qué permite cada rol: servidor_licencias/functions/_shared/admin_permisos.json (lo comprueba la función `admin`).

begin;

create table if not exists public.admin_roles (
    usuario_id  uuid primary key references auth.users(id) on delete cascade,
    rol         text not null check (rol in ('owner', 'soporte', 'finanzas')),
    dado_por    text not null default '',
    desde       timestamptz not null default now()
);

create table if not exists public.admin_auditoria (
    id          bigint generated always as identity primary key,
    cuando      timestamptz not null default now(),
    usuario_id  uuid,                                  -- sin FK: la fila sigue aunque se borre la cuenta
    rol         text not null default '',
    accion      text not null,
    objeto      text not null default '',
    antes       jsonb,
    despues     jsonb,
    motivo      text not null default '',
    ip_hash     text not null default ''
);
create index if not exists admin_auditoria_cuando_idx on public.admin_auditoria (cuando desc);

-- Solo añadir: nadie cambia ni borra lo auditado (tampoco la clave de servicio, salvo quitando el disparador).
create or replace function public.admin_auditoria_fija() returns trigger
language plpgsql set search_path = '' as $$
begin
    raise exception 'admin_auditoria es de solo añadir';
end $$;
drop trigger if exists admin_auditoria_fija on public.admin_auditoria;
create trigger admin_auditoria_fija before update or delete on public.admin_auditoria
    for each row execute function public.admin_auditoria_fija();

alter table public.admin_roles enable row level security;
alter table public.admin_auditoria enable row level security;
revoke all on public.admin_roles, public.admin_auditoria from anon, authenticated;

-- ------------------------------------------------------------------------------------------- funciones
create or replace function licencia.admin_rol(usuario uuid) returns text
language sql stable security definer set search_path = '' as $$
    select rol from public.admin_roles where usuario_id = usuario
$$;

create or replace function licencia.admin_auditar(usuario uuid, rol text, accion text, objeto text, antes jsonb,
                                                  despues jsonb, motivo text, ip_hash text) returns void
language sql security definer set search_path = '' as $$
    insert into public.admin_auditoria (usuario_id, rol, accion, objeto, antes, despues, motivo, ip_hash)
    values (usuario, coalesce(rol, ''), accion, coalesce(objeto, ''), antes, despues, coalesce(motivo, ''),
            coalesce(ip_hash, ''))
$$;

-- Dar o quitar un rol. Nunca deja sin ningún owner.
create or replace function licencia.admin_rol_poner(usuario uuid, rol text, por text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare antes text;
begin
    perform pg_advisory_xact_lock(hashtextextended('admin_roles', 0));
    select r.rol into antes from public.admin_roles r where r.usuario_id = usuario;
    if rol is not null and rol not in ('owner', 'soporte', 'finanzas') then raise exception 'peticion'; end if;
    if antes = 'owner' and rol is distinct from 'owner'
       and (select count(*) from public.admin_roles where admin_roles.rol = 'owner') = 1 then
        raise exception 'ultimo_owner';
    end if;
    if rol is null then
        delete from public.admin_roles r where r.usuario_id = usuario;
    else
        if not exists (select 1 from auth.users where id = usuario) then raise exception 'no_existe'; end if;
        insert into public.admin_roles (usuario_id, rol, dado_por) values (usuario, rol, por)
        on conflict (usuario_id) do update set rol = excluded.rol, dado_por = excluded.dado_por, desde = now();
    end if;
    return jsonb_build_object('antes', antes, 'despues', rol);
end $$;

-- Buscar clientes por correo (parte, sin comodines: % y _ son letras) o por clave (exacta). Como mucho 20.
create or replace function licencia.admin_buscar(texto text) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(x order by x->>'correo'), '[]'::jsonb) from (
        select jsonb_build_object('cuenta', u.id, 'correo', u.email, 'alta', u.created_at) as x
          from auth.users u
         where length(texto) >= 3 and (u.email ilike '%' || replace(replace(replace(texto, '\', '\\'), '%', '\%'),
                                                              '_', '\_') || '%'
            or u.id in (select l.cuenta_id from public.licencias l where l.clave = upper(texto)))
         limit 20) t
$$;

-- Ficha de un cliente: sus licencias (como «Mi cuenta», más la clave entera), suscripciones, facturas, equipos y prueba.
create or replace function licencia.admin_cliente(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'cuenta', u.id, 'correo', u.email, 'alta', u.created_at, 'confirmada', u.email_confirmed_at is not null,
        'licencias', licencia.mis_licencias(u.id),
        'claves', (select coalesce(jsonb_agg(jsonb_build_object('licencia', l.id, 'clave', l.clave)), '[]'::jsonb)
                     from public.licencias l where l.cuenta_id = u.id),
        'equipos', licencia.mis_equipos(u.id),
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
        'prueba', (select jsonb_build_object('desde', p.desde, 'hasta', p.hasta) from public.pruebas p
                    where p.cuenta_id = u.id))
      from auth.users u where u.id = cuenta
$$;

-- Lo de pagos que pide atención: avisos con error (huérfanos incluidos), impagos y disputas abiertas.
create or replace function licencia.admin_pagos_pendientes() returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'eventos', (select coalesce(jsonb_agg(jsonb_build_object('id', e.id, 'tipo', e.tipo, 'objeto', e.ref_objeto,
                'recibido', e.recibido, 'error', e.error, 'intentos', e.intentos) order by e.recibido desc), '[]'::jsonb)
              from (select * from public.pagos_eventos where procesado is null order by recibido desc limit 200) e),
        'impagadas', (select coalesce(jsonb_agg(jsonb_build_object('licencia', c.licencia_id, 'producto', c.producto,
                'gracia_hasta', c.gracia_hasta, 'cuenta', l.cuenta_id) order by c.gracia_hasta), '[]'::jsonb)
              from public.contrataciones c join public.licencias l on l.id = c.licencia_id
             where c.estado = 'impagada'),
        'disputas', (select coalesce(jsonb_agg(jsonb_build_object('suscripcion', s.ref, 'licencia', s.licencia_id,
                'desde', s.disputa)), '[]'::jsonb) from public.suscripciones s where s.disputa is not null))
$$;

create or replace function licencia.admin_evento(id text) returns jsonb
language sql stable security definer set search_path = '' as $$
    select to_jsonb(e) - 'proveedor' from public.pagos_eventos e where e.id = admin_evento.id
$$;

-- Para devolver: el cargo de una factura y cuánto queda por devolver.
create or replace function licencia.admin_factura(factura uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object('ref', f.ref, 'cargo', f.cargo, 'importe_cent', f.importe_cent, 'licencia', f.licencia_id,
        'devuelto_cent', (select coalesce(sum(d.importe_cent), 0) from public.devoluciones d where d.factura_id = f.id))
      from public.facturas f where f.id = factura
$$;

-- Alargar la prueba de una cuenta (o dar otra si ya acabó) N días desde hoy o desde su fin, lo que sea más tarde.
create or replace function licencia.admin_prueba_alargar(cuenta uuid, dias integer, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    p public.pruebas;
    nuevo timestamptz;
begin
    if dias is null or dias < 1 or dias > 90 then raise exception 'peticion'; end if;
    select * into p from public.pruebas x where x.cuenta_id = cuenta for update;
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

-- Liberar un equipo desde el backoffice: sin el límite de 3 cada 30 días del cliente.
create or replace function licencia.admin_liberar(equipo uuid, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare e public.equipos;
begin
    select * into e from public.equipos x where x.id = equipo;
    if not found then raise exception 'no_encontrado'; end if;
    perform 1 from public.licencias where id = e.licencia_id for update;
    delete from public.equipos where id = e.id;
    insert into public.historial (licencia_id, quien, accion, antes)
    values (e.licencia_id, quien, 'equipo_liberado_admin',
            jsonb_build_object('equipo', e.id, 'nombre', e.nombre, 'version', e.version));
    return jsonb_build_object('licencia', e.licencia_id, 'nombre', e.nombre);
end $$;

-- Lo auditado, lo más nuevo primero.
create or replace function licencia.admin_auditoria_ver(desde timestamptz, n integer) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(to_jsonb(a) order by a.cuando desc), '[]'::jsonb)
      from (select * from public.admin_auditoria where cuando < coalesce(desde, 'infinity'::timestamptz)
            order by cuando desc limit least(greatest(coalesce(n, 50), 1), 200)) a
$$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname like 'admin\_%' loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
