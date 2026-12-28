-- 024 · Backoffice ampliado, pieza 1 (D-492): Usuarios e Historial. La lista entera de cuentas con filtros (no hace
-- falta escribir), la ficha con versiones, ordenadores, sesiones y entorno gratuito, cerrar sus sesiones, bloquear y
-- desbloquear (solo el dueño, con motivo: lo comprueba la función `admin`) y «quién ha hecho qué».
-- Necesita la 004, 005, 008, 010, 011 y 014. La 022 (turnos) es opcional: si no está, la ficha no trae el turno.
-- No toca la 003 ni `ajustes`. Solo lee y escribe por funciones de `service_role`. Idempotente.
-- Reversible con 024_backoffice_usuarios_down.sql. NO APLICADA: la aplica David cuando él lo diga.

begin;

-- Un índice para lo último que hizo cada uno en el backoffice, y otro para la historia de una cuenta.
create index if not exists admin_auditoria_usuario_idx on public.admin_auditoria (usuario_id, cuando desc);
create index if not exists admin_auditoria_objeto_idx on public.admin_auditoria (objeto, cuando desc);

-- ------------------------------------------------------------------------------------------- lista
-- Cada cuenta con lo que se ve en la lista: nombre, correo, alta, cuándo se la vio, estado, si paga, si tiene un
-- cobro fallido, si es founder y cuántos ordenadores. `filtro`: todos · gratuitos · de_pago · impago · founders ·
-- bloqueados. `texto` (opcional, ≥ 2 letras) busca en correo y nombre y, entero, en la clave. Lo más reciente
-- primero. Devuelve también cuántas hay en cada filtro con ese texto, para los chips.
create or replace function licencia.admin_usuarios(texto text, filtro text, pagina integer, n integer) returns jsonb
language sql stable security definer set search_path = '' as $$
    with q as (
        select nullif(trim(coalesce(texto, '')), '') as t
    ), patron as (
        select t, '%' || replace(replace(replace(t, '\', '\\'), '%', '\%'), '_', '\_') || '%' as p from q
    ), base as (
        select u.id, u.email, u.created_at,
               coalesce(nullif(trim(p.nombre || ' ' || p.apellidos), ''), nullif(p.nombre_publico, ''), '') as nombre,
               coalesce(p.estado, 'PENDING_VERIFICATION') as estado,
               greatest(u.last_sign_in_at,
                        (select max(d.ultimo_uso) from public.dispositivos d where d.usuario_id = u.id),
                        (select max(e.ultima) from public.equipos e join public.licencias l on l.id = e.licencia_id
                          where l.cuenta_id = u.id)) as visto,
               exists (select 1 from public.suscripciones s join public.licencias l on l.id = s.licencia_id
                        where l.cuenta_id = u.id and s.reembolsada is null
                          and s.estado in ('active', 'trialing', 'past_due', 'unpaid')) as de_pago,
               exists (select 1 from public.suscripciones s join public.licencias l on l.id = s.licencia_id
                        where l.cuenta_id = u.id and s.reembolsada is null
                          and s.estado in ('past_due', 'unpaid')) as impago,
               exists (select 1 from public.founder_invitaciones f
                        where f.cuenta_id = u.id and f.estado = 'aceptada'
                          and (f.hasta is null or f.hasta > now())) as founder,
               (select count(*) from public.equipos e join public.licencias l on l.id = e.licencia_id
                 where l.cuenta_id = u.id and l.estado = 'activa')
             + (select count(*) from public.equipos_gratuitos g where g.cuenta_id = u.id) as ordenadores
          from auth.users u left join public.perfiles p on p.id = u.id, patron
         where patron.t is null
            or (length(patron.t) >= 2 and (u.email ilike patron.p
                or (coalesce(p.nombre, '') || ' ' || coalesce(p.apellidos, '') || ' ' || coalesce(p.nombre_publico, ''))
                   ilike patron.p
                or u.id in (select l.cuenta_id from public.licencias l where l.clave = upper(patron.t))))
    ), marcada as (
        select b.*, (b.estado = 'SUSPENDED') as bloqueada,
               case coalesce(filtro, 'todos')
                   when 'todos' then true
                   when 'gratuitos' then not b.de_pago and not b.founder
                   when 'de_pago' then b.de_pago
                   when 'impago' then b.impago
                   when 'founders' then b.founder
                   when 'bloqueados' then b.estado = 'SUSPENDED'
                   else false end as entra
          from base b
    ), pag as (
        select greatest(coalesce(pagina, 0), 0) as p, least(greatest(coalesce(n, 50), 1), 100) as n
    )
    select jsonb_build_object(
        'filas', (select coalesce(jsonb_agg(jsonb_build_object(
                         'cuenta', m.id, 'correo', m.email, 'nombre', m.nombre, 'alta', m.created_at, 'visto', m.visto,
                         'estado', m.estado, 'de_pago', m.de_pago, 'impago', m.impago, 'founder', m.founder,
                         'bloqueada', m.bloqueada, 'ordenadores', m.ordenadores)
                     order by coalesce(m.visto, m.created_at) desc, m.email), '[]'::jsonb)
                    from (select * from marcada where entra
                          order by coalesce(visto, created_at) desc, email
                          offset (select p * n from pag) limit (select n from pag)) m),
        'cuantas', (select jsonb_build_object(
                         'todos', count(*), 'gratuitos', count(*) filter (where not de_pago and not founder),
                         'de_pago', count(*) filter (where de_pago), 'impago', count(*) filter (where impago),
                         'founders', count(*) filter (where founder), 'bloqueados', count(*) filter (where bloqueada))
                      from marcada),
        'total', (select count(*) from marcada where entra),
        'pagina', (select p from pag), 'n', (select n from pag))
$$;

-- ------------------------------------------------------------------------------------------- ficha
-- El turno del entorno gratuito (022), si está: el último que cuenta. Sin la 022, null.
create or replace function licencia.admin_turno(cuenta uuid) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare r jsonb;
begin
    if to_regclass('public.turnos_gratuitos') is null then return null; end if;
    execute 'select jsonb_build_object(''entorno'', t.entorno, ''accion'', t.accion, ''cuando'', t.cuando, '
         || '''hasta'', t.cuando + make_interval(days => coalesce((select (c.v)::int from public.licencias_config c '
         || 'where c.k = ''turno_dias''), 30))) from public.turnos_gratuitos t '
         || 'where t.cuenta_id = $1 and t.devuelto is null order by t.cuando desc limit 1'
       into r using cuenta;
    return r;
exception when others then
    return null;                                    -- la 022 a medias o con otra forma: la ficha sigue sin el turno
end $$;

-- La ficha de Usuarios: lo de `admin_cliente` (sin las claves) + perfil, estado, dónde ha entrado (con versión),
-- founder, turno gratuito y si tiene la verificación en dos pasos (sin decir con qué).
create or replace function licencia.admin_usuario(cuenta uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select (licencia.admin_cliente(u.id) - 'claves') || jsonb_build_object(
        'nombre', coalesce(nullif(trim(p.nombre || ' ' || p.apellidos), ''), nullif(p.nombre_publico, ''), ''),
        'estado', coalesce(p.estado, 'PENDING_VERIFICATION'), 'estado_motivo', coalesce(p.estado_motivo, ''),
        'estado_desde', p.estado_desde, 'baja_efectiva', p.baja_efectiva, 'ultimo_acceso', u.last_sign_in_at,
        'idioma', p.idioma, 'pais', p.pais,
        'sesiones', identidad.sesiones(u.id, null),
        'dos_pasos', exists (select 1 from auth.mfa_factors f where f.user_id = u.id and f.status::text = 'verified'),
        'founder', (select jsonb_build_object('estado', f.estado, 'opciones', to_jsonb(f.opciones), 'hasta', f.hasta,
                                              'aceptada', f.aceptada)
                      from public.founder_invitaciones f where f.cuenta_id = u.id
                     order by f.cambiada desc limit 1),
        'turno', licencia.admin_turno(u.id),
        'admin', (select r.rol from public.admin_roles r where r.usuario_id = u.id))
      from auth.users u left join public.perfiles p on p.id = u.id
     where u.id = cuenta
$$;

-- ------------------------------------------------------------------------------------------- acciones
-- Cerrar todas sus sesiones (web, móvil y programa: tendrá que volver a entrar). Devuelve cuántas.
create or replace function licencia.admin_cerrar_sesiones(cuenta uuid) returns integer
language plpgsql volatile security definer set search_path = '' as $$
declare n integer;
begin
    if not exists (select 1 from auth.users where id = cuenta) then raise exception 'no_existe'; end if;
    delete from auth.sessions where user_id = cuenta;
    get diagnostics n = row_count;
    perform identidad.barrer_sesiones(cuenta);
    update public.dispositivos set revocado_por = 'administracion'
     where usuario_id = cuenta and revocado > now() - interval '5 seconds' and revocado_por = 'seguridad';
    perform identidad.evento(cuenta, 'sesiones_cerradas_admin', null, null, '', jsonb_build_object('sesiones', n));
    return n;
end $$;

-- Bloquear: la cuenta pasa a SUSPENDED con el motivo y se cierran sus sesiones (identidad.suspender). No a quien tiene
-- un rol del backoffice (antes se le quita el rol) ni dos veces. Desbloquear la deja ACTIVE.
create or replace function licencia.admin_bloquear(cuenta uuid, motivo text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare e text;
begin
    if length(trim(coalesce(motivo, ''))) < 5 then raise exception 'falta_motivo'; end if;
    select p.estado into e from public.perfiles p where p.id = cuenta for update;
    if not found then raise exception 'no_existe'; end if;
    if exists (select 1 from public.admin_roles r where r.usuario_id = cuenta) then raise exception 'es_admin'; end if;
    if e = 'SUSPENDED' then raise exception 'ya_bloqueada'; end if;
    perform identidad.suspender(cuenta, trim(motivo));
    return jsonb_build_object('antes', e, 'despues', 'SUSPENDED');
end $$;

create or replace function licencia.admin_desbloquear(cuenta uuid) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare e text;
begin
    select p.estado into e from public.perfiles p where p.id = cuenta for update;
    if not found then raise exception 'no_existe'; end if;
    if e <> 'SUSPENDED' then raise exception 'no_bloqueada'; end if;
    perform identidad.reactivar(cuenta);
    return jsonb_build_object('antes', e, 'despues', 'ACTIVE');
end $$;

-- ------------------------------------------------------------------------------------------- historial
-- Quién ha hecho qué: lo auditado con el correo de quien lo hizo. Con `cuenta`, solo lo de esa persona (su cuenta, su
-- rol, sus ordenadores, sus facturas y lo que guardó su id en antes/después); con `quien`, lo que hizo esa persona del
-- backoffice; con `accion`, solo esa acción. Lo más nuevo primero, por páginas con `desde`.
create or replace function licencia.admin_historial(desde timestamptz, n integer, cuenta uuid, quien uuid,
                                                    accion text) returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object(
               'id', a.id, 'cuando', a.cuando, 'quien', a.usuario_id, 'quien_correo', u.email, 'rol', a.rol,
               'accion', a.accion, 'objeto', a.objeto, 'antes', a.antes, 'despues', a.despues, 'motivo', a.motivo,
               'sobre_correo', v.email)
           order by a.cuando desc, a.id desc), '[]'::jsonb)
      from (select x.* from public.admin_auditoria x
             where x.cuando < coalesce(admin_historial.desde, 'infinity'::timestamptz)
               and (admin_historial.quien is null or x.usuario_id = admin_historial.quien)
               and (admin_historial.accion is null or x.accion = admin_historial.accion)
               and (admin_historial.cuenta is null
                    or x.objeto in ('cuenta:' || admin_historial.cuenta, 'usuario:' || admin_historial.cuenta)
                    or x.antes ->> 'cuenta' = admin_historial.cuenta::text or x.despues ->> 'cuenta' = admin_historial.cuenta::text
                    or x.objeto in (select 'equipo:' || e.id from public.equipos e
                                      join public.licencias l on l.id = e.licencia_id where l.cuenta_id = admin_historial.cuenta)
                    or x.objeto in (select 'factura:' || f.id from public.facturas f
                                      join public.licencias l on l.id = f.licencia_id where l.cuenta_id = admin_historial.cuenta)
                    or x.objeto in (select 'licencia:' || l.id from public.licencias l where l.cuenta_id = admin_historial.cuenta))
             order by x.cuando desc, x.id desc
             limit least(greatest(coalesce(admin_historial.n, 50), 1), 200)) a
      left join auth.users u on u.id = a.usuario_id
      -- sobre quién: la cuenta del objeto (cuenta:, usuario:) o la que se guardó en antes/después
      left join auth.users v on v.id::text = case when split_part(a.objeto, ':', 1) in ('cuenta', 'usuario')
                                                  then split_part(a.objeto, ':', 2)
                                                  else coalesce(a.antes ->> 'cuenta', a.despues ->> 'cuenta') end
$$;

-- ------------------------------------------------------------------------------------------- permisos
do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('admin_usuarios', 'admin_turno', 'admin_usuario',
                 'admin_cerrar_sesiones', 'admin_bloquear', 'admin_desbloquear', 'admin_historial') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
