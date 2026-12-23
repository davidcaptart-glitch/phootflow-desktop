-- 011 · LICENSING: perfiles founder (D-272). Personas invitadas por correo desde el backoffice que usan PhootFlow
-- gratis, con las opciones que se les marquen, sin producto, precio ni Stripe. Necesita la 004, la 005, la 008 (usa
-- licencia_personal) y la 010 (backoffice). No toca la 003 ni `ajustes`. Idempotente. Reversible con
-- 011_founder_down.sql. NO APLICADA: la aplica David cuando él lo diga.
--
-- Sin sistema paralelo: lo que da un founder son **concesiones** (003) de su licencia personal con motivo
-- 'founder:<invitación>', y todo cambio queda en `historial` (con la invitación en `despues`) y, desde el backoffice,
-- en `admin_auditoria`. La invitación solo guarda la huella del token (SHA-256 en hex; el token lo ve una vez quien la
-- envía y el correo), es de un solo uso, caduca y solo la acepta una cuenta con ese correo verificado.
--
-- Opciones: una lista de códigos del catálogo (familias PF-… y espacios WS-…) o ["todo"]. Se traducen a derechos con
-- la composición vigente de cada producto al aceptar y al cambiarlas; «todo» = todos los derechos activos del
-- catálogo en ese momento (un derecho que se cree después no se añade solo: cambiar las opciones lo recalcula).
-- Hasta cuándo: `hasta` null = indefinido.
-- Códigos de error: peticion, no_existe, ya_tiene_founder, invitacion_no_valida, caducada, usada, retirada,
-- otro_correo, correo_sin_verificar, cuenta_inactiva.

begin;

create table if not exists public.founder_invitaciones (
    id            uuid primary key default gen_random_uuid(),
    correo        text not null check (correo = lower(correo) and correo ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    opciones      text[] not null check (cardinality(opciones) > 0),
    hasta         timestamptz,                          -- fin de lo concedido; null = indefinido
    nota          text not null default '',
    huella        text not null unique check (huella ~ '^[0-9a-f]{64}$'),   -- SHA-256 del token
    caduca        timestamptz not null,                 -- la invitación (no lo concedido)
    estado        text not null default 'pendiente'
                      check (estado in ('pendiente', 'aceptada', 'retirada')),
    envios        integer not null default 1,
    cuenta_id     uuid references auth.users(id) on delete set null,
    licencia_id   uuid references public.licencias(id) on delete set null,
    creada_por    text not null default '',
    creada        timestamptz not null default now(),
    aceptada      timestamptz,
    retirada      timestamptz,
    cambiada      timestamptz not null default now()
);
-- Un founder vivo por correo: se cambia la que hay, no se acumulan.
create unique index if not exists founder_correo_vivo_idx on public.founder_invitaciones (correo)
    where estado in ('pendiente', 'aceptada');
alter table public.founder_invitaciones enable row level security;
revoke all on public.founder_invitaciones from anon, authenticated;

-- ------------------------------------------------------------------------------------------- funciones
-- Derechos de unas opciones (ver arriba). Opción desconocida = peticion.
create or replace function licencia.founder_derechos(opciones text[]) returns text[]
language plpgsql stable security definer set search_path = '' as $$
declare
    o text;
    out text[] := '{}';
    d text[];
begin
    if opciones is null or cardinality(opciones) = 0 then raise exception 'peticion'; end if;
    if 'todo' = any (opciones) then
        if cardinality(opciones) > 1 then raise exception 'peticion'; end if;
        return (select coalesce(array_agg(codigo order by codigo), '{}') from public.derechos where activo);
    end if;
    foreach o in array opciones loop
        select k.derechos into d from public.composiciones k join public.productos p on p.codigo = k.producto
         where k.producto = o and p.activo order by k.version desc limit 1;
        if d is null then raise exception 'peticion'; end if;
        out := out || d;
    end loop;
    return (select array_agg(distinct x order by x) from unnest(out) x);
end $$;

-- Nombres para el correo y las pantallas: «Todo PhootFlow» o el nombre de cada producto.
create or replace function licencia._founder_nombres(opciones text[]) returns jsonb
language sql stable security definer set search_path = '' as $$
    select case when 'todo' = any (opciones) then '["Todo PhootFlow"]'::jsonb
                else (select coalesce(jsonb_agg(p.nombre order by p.orden), '[]'::jsonb) from public.productos p
                       where p.codigo = any (opciones)) end
$$;

create or replace function licencia._founder_evento(inv public.founder_invitaciones, accion text, quien text,
                                                    antes jsonb) returns void
language sql security definer set search_path = '' as $$
    insert into public.historial (licencia_id, quien, accion, antes, despues)
    values (inv.licencia_id, quien, accion, antes, jsonb_build_object('invitacion', inv.id, 'correo', inv.correo,
            'opciones', to_jsonb(inv.opciones), 'hasta', inv.hasta, 'estado', inv.estado, 'nota', inv.nota))
$$;

-- Pone las concesiones de una invitación aceptada como dicen sus opciones: termina ahora las de antes e inserta las
-- nuevas (así el historial de concesiones se conserva).
create or replace function licencia._founder_conceder(inv public.founder_invitaciones) returns void
language plpgsql security definer set search_path = '' as $$
begin
    update public.concesiones set hasta = now()
     where licencia_id = inv.licencia_id and motivo = 'founder:' || inv.id and (hasta is null or hasta > now());
    if inv.estado = 'aceptada' and (inv.hasta is null or inv.hasta > now()) then
        insert into public.concesiones (licencia_id, derecho, hasta, motivo)
        select inv.licencia_id, d, inv.hasta, 'founder:' || inv.id from unnest(licencia.founder_derechos(inv.opciones)) d;
    end if;
end $$;

-- Backoffice: invitar. La huella la calcula quien genera el token (la función `admin` o el panel de David).
create or replace function licencia.founder_invitar(correo text, opciones text[], hasta timestamptz, nota text,
                                                    huella text, caduca timestamptz, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare inv public.founder_invitaciones;
begin
    perform licencia.founder_derechos(opciones);          -- opciones válidas
    if hasta is not null and hasta <= now() then raise exception 'peticion'; end if;
    if caduca is null or caduca <= now() then raise exception 'peticion'; end if;
    if exists (select 1 from public.founder_invitaciones x where x.correo = lower(founder_invitar.correo)
                and x.estado in ('pendiente', 'aceptada')) then
        raise exception 'ya_tiene_founder';                -- se cambia o se reenvía la que hay
    end if;
    insert into public.founder_invitaciones (correo, opciones, hasta, nota, huella, caduca, creada_por)
    values (lower(trim(correo)), opciones, hasta, coalesce(nota, ''), huella, caduca, quien) returning * into inv;
    perform licencia._founder_evento(inv, 'founder_invitar', quien, null);
    return to_jsonb(inv) - 'huella' || jsonb_build_object('nombres', licencia._founder_nombres(inv.opciones));
end $$;

-- Reenviar: token nuevo (el anterior deja de valer) y nueva caducidad. Solo pendientes.
create or replace function licencia.founder_reenviar(id uuid, huella text, caduca timestamptz, quien text)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare inv public.founder_invitaciones;
begin
    select * into inv from public.founder_invitaciones x where x.id = founder_reenviar.id for update;
    if not found then raise exception 'no_existe'; end if;
    if inv.estado <> 'pendiente' then raise exception 'peticion'; end if;
    if caduca is null or caduca <= now() then raise exception 'peticion'; end if;
    update public.founder_invitaciones x set huella = founder_reenviar.huella, caduca = founder_reenviar.caduca,
           envios = x.envios + 1, cambiada = now() where x.id = inv.id returning * into inv;
    perform licencia._founder_evento(inv, 'founder_reenviar', quien, null);
    return to_jsonb(inv) - 'huella' || jsonb_build_object('nombres', licencia._founder_nombres(inv.opciones));
end $$;

-- Cambiar opciones, hasta cuándo o la nota (pendiente o aceptada). Aceptada: las concesiones se rehacen ya.
create or replace function licencia.founder_cambiar(id uuid, opciones text[], hasta timestamptz, nota text,
                                                    sin_fin boolean, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare inv public.founder_invitaciones; antes jsonb;
begin
    select * into inv from public.founder_invitaciones x where x.id = founder_cambiar.id for update;
    if not found then raise exception 'no_existe'; end if;
    if inv.estado = 'retirada' then raise exception 'retirada'; end if;
    if inv.licencia_id is not null then perform 1 from public.licencias l where l.id = inv.licencia_id for update; end if;
    if opciones is not null then perform licencia.founder_derechos(opciones); end if;
    if hasta is not null and hasta <= now() then raise exception 'peticion'; end if;
    antes := jsonb_build_object('opciones', to_jsonb(inv.opciones), 'hasta', inv.hasta, 'nota', inv.nota);
    update public.founder_invitaciones x set opciones = coalesce(founder_cambiar.opciones, x.opciones),
           hasta = case when sin_fin then null else coalesce(founder_cambiar.hasta, x.hasta) end,
           nota = coalesce(founder_cambiar.nota, x.nota), cambiada = now()
     where x.id = inv.id returning * into inv;
    if inv.estado = 'aceptada' then perform licencia._founder_conceder(inv); end if;
    perform licencia._founder_evento(inv, 'founder_cambiar', quien, antes);
    return to_jsonb(inv) - 'huella' || jsonb_build_object('nombres', licencia._founder_nombres(inv.opciones));
end $$;

-- Retirar: la invitación deja de valer y, si estaba aceptada, lo concedido acaba ahora. La licencia y sus archivos
-- no se tocan (queda lo que tenga por otro lado).
create or replace function licencia.founder_retirar(id uuid, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare inv public.founder_invitaciones;
begin
    select * into inv from public.founder_invitaciones x where x.id = founder_retirar.id for update;
    if not found then raise exception 'no_existe'; end if;
    if inv.estado = 'retirada' then return to_jsonb(inv) - 'huella' || jsonb_build_object('nombres', licencia._founder_nombres(inv.opciones)); end if;
    if inv.licencia_id is not null then perform 1 from public.licencias l where l.id = inv.licencia_id for update; end if;
    update public.founder_invitaciones x set estado = 'retirada', retirada = now(), cambiada = now()
     where x.id = inv.id returning * into inv;
    if inv.licencia_id is not null then perform licencia._founder_conceder(inv); end if;
    perform licencia._founder_evento(inv, 'founder_retirar', quien, null);
    return to_jsonb(inv) - 'huella' || jsonb_build_object('nombres', licencia._founder_nombres(inv.opciones));
end $$;

-- Quien la recibe, con su sesión (tienda): un solo uso, sin caducar, y el correo verificado de su cuenta tiene que
-- ser el de la invitación. Concede en su licencia personal (la crea si no tiene).
create or replace function licencia.founder_aceptar(cuenta uuid, huella text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    inv public.founder_invitaciones;
    u record;
    lid uuid;
begin
    select * into inv from public.founder_invitaciones x where x.huella = founder_aceptar.huella for update;
    if not found then raise exception 'invitacion_no_valida'; end if;
    if inv.estado = 'retirada' then raise exception 'retirada'; end if;
    if inv.estado = 'aceptada' then
        if inv.cuenta_id = cuenta then
            return jsonb_build_object('licencia', inv.licencia_id, 'ya', true, 'hasta', inv.hasta,
                                      'nombres', licencia._founder_nombres(inv.opciones));
        end if;
        raise exception 'usada';
    end if;
    if inv.caduca <= now() then raise exception 'caducada'; end if;
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    select email, email_confirmed_at into u from auth.users where id = cuenta;
    if u.email_confirmed_at is null then raise exception 'correo_sin_verificar'; end if;
    if lower(u.email) <> inv.correo then raise exception 'otro_correo'; end if;
    lid := licencia.licencia_personal(cuenta);
    perform 1 from public.licencias l where l.id = lid for update;
    update public.founder_invitaciones x set estado = 'aceptada', aceptada = now(), cuenta_id = cuenta,
           licencia_id = lid, cambiada = now() where x.id = inv.id returning * into inv;
    perform licencia._founder_conceder(inv);
    perform licencia._founder_evento(inv, 'founder_aceptar', 'cuenta:' || cuenta, null);
    return jsonb_build_object('licencia', lid, 'ya', false, 'hasta', inv.hasta,
                              'nombres', licencia._founder_nombres(inv.opciones));
end $$;

-- «Mi cuenta › Licencias»: el founder vivo de la persona, por licencia (la tienda lo junta con mis_licencias).
create or replace function licencia.founder_mio(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object('licencia', x.licencia_id, 'hasta', x.hasta,
                    'opciones', to_jsonb(x.opciones), 'nombres', licencia._founder_nombres(x.opciones),
                    'desde', x.aceptada)), '[]'::jsonb)
      from public.founder_invitaciones x
     where x.cuenta_id = founder_mio.cuenta and x.estado = 'aceptada' and (x.hasta is null or x.hasta > now())
$$;

-- Backoffice: la lista (lo más nuevo primero) y una con su historial.
create or replace function licencia.founder_lista() returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(to_jsonb(x) - 'huella' || jsonb_build_object('vencida',
               x.estado = 'pendiente' and x.caduca <= now(), 'nombres', licencia._founder_nombres(x.opciones))
               order by x.creada desc), '[]'::jsonb)
      from public.founder_invitaciones x
$$;

create or replace function licencia.founder_ver(id uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select to_jsonb(x) - 'huella' || jsonb_build_object(
        'vencida', x.estado = 'pendiente' and x.caduca <= now(),
        'nombres', licencia._founder_nombres(x.opciones),
        'derechos', to_jsonb(licencia.founder_derechos(x.opciones)),
        'historial', (select coalesce(jsonb_agg(jsonb_build_object('cuando', h.cuando, 'quien', h.quien,
                          'accion', h.accion, 'antes', h.antes, 'despues', h.despues) order by h.cuando, h.id),
                          '[]'::jsonb)
                        from public.historial h where h.despues->>'invitacion' = x.id::text))
      from public.founder_invitaciones x where x.id = founder_ver.id
$$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and (p.proname like 'founder\_%' or p.proname like '\_founder\_%') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
