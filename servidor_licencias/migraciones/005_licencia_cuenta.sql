-- 005 · LICENSING: la licencia y su cuenta PHOOTFLOW (docs/licencias_web.md §2.1 bis, §5.3, §6.2).
-- Dueño: LICENSING. Necesita la 001–003 y la 004 de IDENTITY (usa `auth.users`, `public.dispositivos`,
-- `identidad.activa` e `identidad.dispositivo_valido`, solo para leer). No toca la 003 ni `ajustes` (la clave de
-- firma): ninguna función de aquí la lee. Idempotente. Reversible con 005_licencia_cuenta_down.sql.
-- NO APLICADA: la aplica David cuando él lo diga, primero en `phootflow-pruebas` (§10, L2).
--
-- Qué hay:
--   · licencias.cuenta_id (la licencia de una persona), equipos.usuario_id y equipos.dispositivo_id (el enlace con
--     «Mis dispositivos» de IDENTITY vive aquí; revocar un dispositivo no lo quita, borrarlo sí).
--   · pruebas: una prueba gratuita por cuenta y una por equipo (huella), aunque se creen cuentas nuevas.
--   · Esquema `licencia` con las funciones que llaman `licencias` y `tienda` con la clave de servicio:
--     vincular, equipo (alta con bloqueo, R-23), mis_equipos, liberar (3 cada 30 días), prueba_empezar,
--     nueva_clave y producto_de.
--   · El límite de peticiones por IP (R-24) usa `identidad.limite` de la 004: no hay otra tabla de contadores.
-- Códigos de error (en el mensaje de la excepción; la función los traduce): clave_no_valida, de_otra_cuenta,
-- cuenta_inactiva, no_existe, peticion, limite_equipos|<n>, no_encontrado, solo_administrador, limite|<iso>,
-- prueba_usada, prueba_usada_equipo, ya_tiene_licencia.

begin;                                              -- todo o nada
create schema if not exists licencia;
revoke all on schema licencia from public, anon, authenticated;
grant usage on schema licencia to service_role;

-- ------------------------------------------------------------------------------------------- columnas
alter table public.licencias
    add column if not exists cuenta_id uuid references auth.users(id) on delete set null;
create index if not exists licencias_cuenta_idx on public.licencias (cuenta_id) where cuenta_id is not null;

alter table public.equipos
    add column if not exists usuario_id uuid references auth.users(id) on delete set null,
    add column if not exists dispositivo_id uuid references public.dispositivos(id) on delete set null;
create index if not exists equipos_usuario_idx on public.equipos (usuario_id) where usuario_id is not null;
create index if not exists equipos_dispositivo_idx on public.equipos (dispositivo_id) where dispositivo_id is not null;

-- ------------------------------------------------------------------------------------------- pruebas
-- La huella es la de `equipos` (SHA-256 del MachineGuid que calcula license.py, nunca el dato en claro).
-- Borrar la cuenta deja la fila (cuenta_id nulo): ese equipo sigue sin poder empezar otra prueba.
create table if not exists public.pruebas (
    id           uuid primary key default gen_random_uuid(),
    cuenta_id    uuid unique references auth.users(id) on delete set null,
    huella       text not null unique,
    licencia_id  uuid references public.licencias(id) on delete set null,
    desde        timestamptz not null default now(),
    hasta        timestamptz not null
);
alter table public.pruebas enable row level security;
revoke all on public.pruebas from anon, authenticated;

-- ------------------------------------------------------------------------------------------- funciones
-- Constantes de §11: prueba de 14 días (n.º 7), 3 liberaciones cada 30 días (n.º 9).
create or replace function licencia.nueva_clave() returns text
language plpgsql volatile security definer set search_path = '' as $$
declare
    a constant text := '0123456789ABCDEFGHJKMNPQRSTVWXYZ';   -- el de admin_licencias.py (Crockford)
    b bytea;
    k text;
begin
    loop
        -- gen_random_uuid() es del núcleo (sin depender de dónde esté pgcrypto); los bits fijos de versión se saltan
        b := decode(replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''), 'hex');
        k := 'PF-';
        for i in 0..19 loop
            k := k || substr(a, (get_byte(b, case when i < 6 then i else i + 4 end) % 32) + 1, 1);
            if i % 5 = 4 and i < 19 then k := k || '-'; end if;
        end loop;
        exit when not exists (select 1 from public.licencias where clave = k);
    end loop;
    return k;
end $$;

-- Lo que se ve de una licencia en una línea («PHOOTFLOW COMPLETE», «Prueba de PHOOTFLOW COMPLETE»…).
create or replace function licencia.producto_de(lic uuid) returns text
language sql stable security definer set search_path = '' as $$
    select coalesce(
        (select string_agg(p.nombre, ' + ' order by p.orden)
           from public.contrataciones c join public.productos p on p.codigo = c.producto
          where c.licencia_id = lic and c.estado in ('activa', 'impagada')),
        (select 'Prueba de PHOOTFLOW COMPLETE' where exists (
            select 1 from public.concesiones x where x.licencia_id = lic and x.motivo = 'prueba'
              and (x.hasta is null or x.hasta > now()))),
        'PhootFlow')
$$;

-- «Añadir una licencia que ya tengo»: la clave pasa a ser de la cuenta, si no es ya de otra.
create or replace function licencia.vincular(clave text, cuenta uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare l public.licencias;
begin
    if not identidad.activa(cuenta) then raise exception 'cuenta_inactiva'; end if;
    select * into l from public.licencias x where x.clave = upper(trim(vincular.clave)) for update;
    if not found then raise exception 'clave_no_valida'; end if;
    if l.cuenta_id = cuenta then return l.id; end if;
    if l.cuenta_id is not null then raise exception 'de_otra_cuenta'; end if;
    update public.licencias set cuenta_id = cuenta, cambiada = now() where id = l.id;
    insert into public.historial (licencia_id, quien, accion, antes, despues)
    values (l.id, 'cuenta:' || cuenta, 'vincular', jsonb_build_object('cuenta_id', null),
            jsonb_build_object('cuenta_id', cuenta));
    return l.id;
end $$;

-- Alta o uso de un equipo, en una transacción con bloqueo (R-23): dos PCs a la vez no pasan del límite.
-- Sin `usuario` (camino de la clave) cuenta como hoy: equipos de esa licencia contra su max_equipos.
-- Con `usuario` y una licencia suya, cuenta por persona (§6.2): PCs distintos en todas sus licencias contra el
-- mayor max_equipos de ellas; un PC que ya tiene en otra licencia suya no gasta otro.
-- `dispositivo` solo se enlaza si es de esa persona, activo y con sesión (identidad.dispositivo_valido).
-- Licencia revocada o caducada: un equipo que ya estaba se actualiza; uno nuevo no se da (equipo_id nulo).
create or replace function licencia.equipo(licencia uuid, huella text, nombre text, version text,
                                           usuario uuid default null, dispositivo uuid default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    l public.licencias;
    e public.equipos;
    h text := lower(trim(equipo.huella));
    disp uuid;
    personal boolean;
    n integer;
    maximo integer;
begin
    if h !~ '^[0-9a-f]{16,64}$' then raise exception 'peticion'; end if;
    if usuario is not null then                        -- primero la persona, luego la licencia: sin interbloqueos
        perform pg_advisory_xact_lock(hashtextextended('equipos:' || usuario::text, 0));
    end if;
    select * into l from public.licencias x where x.id = equipo.licencia for update;
    if not found then raise exception 'no_existe'; end if;
    personal := usuario is not null and l.cuenta_id = usuario;
    disp := case when usuario is not null and dispositivo is not null
                      and identidad.dispositivo_valido(usuario, dispositivo) then dispositivo end;

    select * into e from public.equipos x where x.licencia_id = l.id and x.huella = h;
    if found then
        update public.equipos x set ultima = now(), nombre = left(coalesce(equipo.nombre, ''), 80),
               version = left(coalesce(equipo.version, ''), 20),
               usuario_id = coalesce(equipo.usuario, x.usuario_id),
               dispositivo_id = coalesce(disp, x.dispositivo_id)
         where x.id = e.id;
        return jsonb_build_object('equipo_id', e.id, 'nuevo', false);
    end if;
    if l.estado <> 'activa' or (l.caduca is not null and l.caduca <= now()) then
        return jsonb_build_object('equipo_id', null, 'nuevo', false);
    end if;

    if personal then
        if exists (select 1 from public.equipos x join public.licencias y on y.id = x.licencia_id
                    where x.huella = h and (y.cuenta_id = usuario or x.usuario_id = usuario)) then
            n := -1;                                   -- ya es uno de sus PCs: no gasta otro
        else
            select count(distinct x.huella) into n from public.equipos x join public.licencias y on y.id = x.licencia_id
             where y.cuenta_id = usuario or x.usuario_id = usuario;
        end if;
        select max(y.max_equipos) into maximo from public.licencias y
         where y.cuenta_id = usuario and y.estado = 'activa' and (y.caduca is null or y.caduca > now());
    else
        select count(*) into n from public.equipos x where x.licencia_id = l.id;
        maximo := l.max_equipos;
    end if;
    if n >= coalesce(maximo, l.max_equipos) then
        raise exception 'limite_equipos|%', n;
    end if;
    insert into public.equipos (licencia_id, huella, nombre, version, usuario_id, dispositivo_id)
    values (l.id, h, left(coalesce(nombre, ''), 80), left(coalesce(version, ''), 20), usuario, disp)
    returning * into e;
    return jsonb_build_object('equipo_id', e.id, 'nuevo', true);
end $$;

-- «Mis dispositivos» de la web de IDENTITY (contrato §6.2): los equipos de las licencias de la persona.
create or replace function licencia.mis_equipos(usuario uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object(
               'equipo_id', e.id, 'licencia', l.id, 'producto', licencia.producto_de(l.id),
               'dispositivo_id', e.dispositivo_id, 'nombre', e.nombre, 'version', e.version,
               'ultimo_uso', e.ultima) order by e.ultima desc), '[]'::jsonb)
      from public.equipos e join public.licencias l on l.id = e.licencia_id
     where (l.cuenta_id = usuario or e.usuario_id = usuario) and l.estado = 'activa'
$$;

-- Liberar un equipo: como mucho 3 cada 30 días por persona, contadas en `historial`.
create or replace function licencia.liberar(usuario uuid, equipo uuid) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    e public.equipos;
    duena uuid;
    n integer;
    primera timestamptz;
    cupo constant integer := 3;
    ventana constant interval := interval '30 days';
begin
    select * into e from public.equipos x where x.id = liberar.equipo;
    if not found then raise exception 'no_encontrado'; end if;
    select l.cuenta_id into duena from public.licencias l where l.id = e.licencia_id;
    if duena is distinct from usuario then
        if e.usuario_id = usuario then raise exception 'solo_administrador'; end if;
        raise exception 'no_encontrado';              -- de otra persona: no se dice de quién
    end if;
    perform pg_advisory_xact_lock(hashtextextended('equipos:' || usuario::text, 0));
    select count(*), min(h.cuando) into n, primera from public.historial h
     where h.quien = 'cuenta:' || usuario and h.accion = 'equipo_liberado' and h.cuando > now() - ventana;
    if n >= cupo then
        raise exception 'limite|%', to_char((primera + ventana) at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"');
    end if;
    delete from public.equipos x where x.id = e.id;
    insert into public.historial (licencia_id, quien, accion, antes)
    values (e.licencia_id, 'cuenta:' || usuario, 'equipo_liberado',
            jsonb_build_object('equipo', e.id, 'nombre', e.nombre));
    return jsonb_build_object('ok', true, 'quedan', cupo - n - 1,
        'proxima', to_char((coalesce(primera, now()) + ventana) at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'));
end $$;

-- Prueba gratuita de 14 días de PHOOTFLOW COMPLETE (§2.1 bis): una por cuenta y una por equipo. Crea (o usa) la
-- licencia personal de la cuenta, sin caducidad, con los derechos de PF-ALL como concesiones hasta dentro de
-- 14 días. Comprar después añade contrataciones a la misma licencia: los días que quedan no se pierden.
create or replace function licencia.prueba_empezar(cuenta uuid, huella text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    h text := lower(trim(prueba_empezar.huella));
    l public.licencias;
    fin timestamptz := now() + interval '14 days';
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
    values (l.id, 'cuenta:' || cuenta, 'prueba', jsonb_build_object('hasta', fin));
    return jsonb_build_object('licencia_id', l.id, 'clave', l.clave, 'hasta', fin);
end $$;

-- Solo la clave de servicio (las funciones `licencias` y `tienda`) las ejecuta.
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
