-- Deshace la 012 (precios D-274 y prueba de 30 días). Antes: retirar las acciones `tarifa`/`presupuesto` de
-- `tienda`. Lo que ya se haya vendido con esta tarifa no se toca: productos, composiciones y compatibilidades nuevas
-- solo se quitan si nadie los usa. No toca la 003 ni `ajustes`.
begin;

drop function if exists licencia.presupuesto(text[], text[], text, boolean);
drop function if exists licencia.tarifa();
drop function if exists licencia.tarifa_activa();
drop table if exists public.oferta;
drop table if exists public.tarifas;

-- la prueba vuelve a 14 días (la de la 005)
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
revoke all on function licencia.prueba_empezar(uuid, text) from public, anon, authenticated;
grant execute on function licencia.prueba_empezar(uuid, text) to service_role;

update public.productos set vendible = false where codigo = 'PF-FSH' and vendible;

delete from public.workspace_compatibles where (workspace, producto) in
    (('WS-TATTOO', 'PF-CRV'), ('WS-SIGNAGE', 'PF-CRV'), ('WS-DTF', 'PF-CRV'), ('WS-LIVE', 'PF-PHO'),
     ('WS-JEWELRY', 'PF-3D'));
delete from public.composiciones c where c.nota like 'D-274%'
   and not exists (select 1 from public.contrataciones x where x.composicion_id = c.id);
delete from public.productos p where p.codigo in ('PF-3D', 'WS-LIVE', 'WS-JEWELRY')
   and not exists (select 1 from public.composiciones c where c.producto = p.codigo)
   and not exists (select 1 from public.planes x where x.producto = p.codigo);
delete from public.derechos d where d.codigo in ('workspace.live.access', 'workspace.jewelry.access')
   and not exists (select 1 from public.composiciones c where d.codigo = any (c.derechos))
   and not exists (select 1 from public.concesiones c where c.derecho = d.codigo);

commit;
