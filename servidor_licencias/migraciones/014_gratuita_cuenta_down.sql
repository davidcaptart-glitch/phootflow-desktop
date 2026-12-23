-- Deshace la 014 (versión gratuita con la cuenta y prueba una vez por PC). Antes: volver a la `licencias` y la
-- `admin` de antes (las de la 014 llaman a estas funciones). Devuelve `prueba_empezar` a la de la 012 y
-- `admin_cliente` y `admin_prueba_alargar` a las de la 010. Se pierden la señal 2, los PC de la gratuita (vuelven a
-- entrar con su clave o con la prueba) y las marcas de «reabierta». No toca la 003 ni `ajustes`.
begin;

drop function if exists licencia.prueba_empezar(uuid, text, text);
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

drop function if exists licencia.huellas_purgar();
drop function if exists licencia.founder_consultar(uuid, text);
drop function if exists licencia.admin_prueba_reabrir(uuid, text, text);
drop function if exists licencia.admin_pruebas(uuid, uuid);
drop function if exists licencia.equipo_placa(uuid, text, text);
drop function if exists licencia.cuenta_acceso(uuid, uuid, text, text, text, text, boolean);
drop function if exists licencia.cuenta_licencia(uuid, text, text, boolean);
drop function if exists licencia.vigente(public.licencias);
drop function if exists licencia.prueba_aqui(uuid, text, text);
drop function if exists licencia.prueba_del_equipo(text, text);
drop function if exists licencia.placa_fiable(text);
drop function if exists licencia.h2(text);
drop function if exists licencia.config_int(text, integer);
drop table if exists public.equipos_gratuitos;
drop table if exists public.licencias_config;

drop index if exists public.pruebas_cuenta_viva_idx;
drop index if exists public.pruebas_huella_idx;
drop index if exists public.pruebas_huella2_idx;
drop index if exists public.equipos_huella_idx;
drop index if exists public.equipos_huella2_idx;
alter table public.equipos drop constraint if exists equipos_huella2_ok;
alter table public.equipos drop column if exists huella2;
alter table public.pruebas drop constraint if exists pruebas_huella2_ok;
alter table public.pruebas drop column if exists huella2, drop column if exists reabierta,
    drop column if exists reabierta_por, drop column if exists reabierta_motivo;
-- Las de la 005 vuelven si caben (con pruebas reabiertas o clones puede haber repetidas: entonces se avisa y la regla
-- la sigue haciendo `prueba_empezar` con sus «exists»).
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'pruebas_huella_key') then
        if exists (select huella from public.pruebas group by huella having count(*) > 1) then
            raise notice 'pruebas: hay huellas repetidas, no vuelve la restricción única';
        else
            alter table public.pruebas add constraint pruebas_huella_key unique (huella);
        end if;
    end if;
    if not exists (select 1 from pg_constraint where conname = 'pruebas_cuenta_id_key') then
        if exists (select cuenta_id from public.pruebas where cuenta_id is not null group by cuenta_id having count(*) > 1) then
            raise notice 'pruebas: hay cuentas con varias pruebas, no vuelve la restricción única';
        else
            alter table public.pruebas add constraint pruebas_cuenta_id_key unique (cuenta_id);
        end if;
    end if;
end $$;

do $$
declare f record;
begin
    for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'licencia' and p.proname in ('prueba_empezar', 'admin_cliente', 'admin_prueba_alargar') loop
        execute 'revoke all on function ' || f.sig || ' from public, anon, authenticated';
        execute 'grant execute on function ' || f.sig || ' to service_role';
    end loop;
end $$;

commit;
