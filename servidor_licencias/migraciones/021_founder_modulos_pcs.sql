-- 021 · LICENSING: founders con módulos sueltos y número de ordenadores. Necesita la 011, 018 y 019.
-- No toca la 003 ni `ajustes`. Idempotente. Reversible con 021_founder_modulos_pcs_down.sql.
-- NO APLICADA: la aplica la coordinación con el sí de David.
--   · Opción nueva `env:<módulo>` (events, studio, …, forms, sculpt, render): da `environment.<módulo>.access` si
--     ese derecho existe y está activo. Se combina con productos (PF-…, WS-…); «todo» sigue sin combinarse.
--   · `founder_invitaciones.equipos` (1..10; null = lo de siempre, el de la tarifa o 2): al aceptar, y al cambiarlo
--     con la invitación ya aceptada, la licencia del founder pasa a ese número. Bajar el número no echa a nadie:
--     los ordenadores ya apuntados siguen; solo frena los nuevos.
--   · `licencia.founder_equipos(id, equipos, quien)` lo cambia y lo apunta en el historial.
--   Las firmas de founder_invitar / founder_cambiar no cambian.

begin;

alter table public.founder_invitaciones add column if not exists equipos integer
    check (equipos is null or equipos between 1 and 10);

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
        if o like 'env:%' then
            select array[x.codigo] into d from public.derechos x
             where x.codigo = 'environment.' || substr(o, 5) || '.access' and x.tipo = 'entorno' and x.activo;
        else
            select k.derechos into d from public.composiciones k join public.productos p on p.codigo = k.producto
             where k.producto = o and p.activo order by k.version desc limit 1;
        end if;
        if d is null then raise exception 'peticion'; end if;
        out := out || d;
        d := null;
    end loop;
    return (select array_agg(distinct x order by x) from unnest(out) x);
end $$;

create or replace function licencia._founder_nombres(opciones text[]) returns jsonb
language sql stable security definer set search_path = '' as $$
    select case when 'todo' = any (opciones) then '["Todo PhootFlow"]'::jsonb
                else (select coalesce(jsonb_agg(p.nombre order by p.orden), '[]'::jsonb) from public.productos p
                       where p.codigo = any (opciones))
                     || (select coalesce(jsonb_agg(upper(substr(o, 5)) order by o), '[]'::jsonb)
                           from unnest(opciones) o where o like 'env:%') end
$$;

create or replace function licencia._founder_conceder(inv public.founder_invitaciones) returns void
language plpgsql security definer set search_path = '' as $$
begin
    update public.concesiones set hasta = now()
     where licencia_id = inv.licencia_id and motivo = 'founder:' || inv.id and (hasta is null or hasta > now());
    if inv.estado = 'aceptada' and (inv.hasta is null or inv.hasta > now()) then
        insert into public.concesiones (licencia_id, derecho, hasta, motivo)
        select inv.licencia_id, d, inv.hasta, 'founder:' || inv.id from unnest(licencia.founder_derechos(inv.opciones)) d;
        if inv.equipos is not null then
            update public.licencias set max_equipos = inv.equipos where id = inv.licencia_id;
        end if;
    end if;
end $$;

create or replace function licencia.founder_equipos(id uuid, equipos integer, quien text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare inv public.founder_invitaciones; antes integer;
begin
    if equipos is not null and (equipos < 1 or equipos > 10) then raise exception 'peticion'; end if;
    select * into inv from public.founder_invitaciones x where x.id = founder_equipos.id for update;
    if not found then raise exception 'no_existe'; end if;
    if inv.estado = 'retirada' then raise exception 'retirada'; end if;
    antes := inv.equipos;
    if inv.licencia_id is not null then
        perform 1 from public.licencias l where l.id = inv.licencia_id for update;
    end if;
    update public.founder_invitaciones x set equipos = founder_equipos.equipos, cambiada = now()
     where x.id = inv.id returning * into inv;
    if inv.estado = 'aceptada' then perform licencia._founder_conceder(inv); end if;
    perform licencia._founder_evento(inv, 'founder_equipos', quien, jsonb_build_object('equipos', antes));
    return jsonb_build_object('id', inv.id, 'equipos', inv.equipos);
end $$;

revoke all on function licencia.founder_equipos(uuid, integer, text) from public, anon, authenticated;
grant execute on function licencia.founder_equipos(uuid, integer, text) to service_role;

commit;
