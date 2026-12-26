-- Deshace la 021: vuelven founder_derechos, _founder_nombres y _founder_conceder de la 011, se quita founder_equipos
-- y la columna `equipos`. Antes, una invitación con `env:` deja de ser válida: se para si queda alguna viva.

begin;

do $$ begin
    if exists (select 1 from public.founder_invitaciones x where x.estado <> 'retirada'
                and exists (select 1 from unnest(x.opciones) o where o like 'env:%')) then
        raise exception 'hay_invitaciones_con_modulos';
    end if;
end $$;

drop function if exists licencia.founder_equipos(uuid, integer, text);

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

create or replace function licencia._founder_nombres(opciones text[]) returns jsonb
language sql stable security definer set search_path = '' as $$
    select case when 'todo' = any (opciones) then '["Todo PhootFlow"]'::jsonb
                else (select coalesce(jsonb_agg(p.nombre order by p.orden), '[]'::jsonb) from public.productos p
                       where p.codigo = any (opciones)) end
$$;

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

alter table public.founder_invitaciones drop column if exists equipos;

commit;
