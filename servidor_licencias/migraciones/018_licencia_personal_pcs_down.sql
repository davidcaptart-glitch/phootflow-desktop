-- Deshace la 018: `licencia_personal` vuelve a la de la 008 (las licencias nuevas, con el valor por defecto, 1 PC).
-- Las licencias creadas mientras estuvo la 018 conservan sus 2 PC.

begin;

create or replace function licencia.licencia_personal(cuenta uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare lid uuid;
begin
    perform pg_advisory_xact_lock(hashtextextended('personal:' || cuenta::text, 0));
    select id into lid from public.licencias where cuenta_id = cuenta and producto = 'escritorio'
     order by creada limit 1;
    if lid is null then
        insert into public.licencias (clave, origen, cuenta_id, notas)
        values (licencia.nueva_clave(), 'web', cuenta, 'creada al comprar en la web') returning id into lid;
    end if;
    return lid;
end $$;

revoke all on function licencia.licencia_personal(uuid) from public, anon, authenticated;
grant execute on function licencia.licencia_personal(uuid) to service_role;

commit;
