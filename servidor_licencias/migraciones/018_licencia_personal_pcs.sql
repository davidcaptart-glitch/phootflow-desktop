-- 018 · LICENSING: la licencia personal que se crea al comprar o al aceptar una invitación founder (`licencia_personal`,
-- de la 008) nace con los PC de la tarifa (2, D-274), como la de la prueba y la de entrar con la cuenta (014). Hasta
-- ahora tomaba el valor por defecto de la tabla (1). Solo cambia las licencias que se creen desde ahora; las que ya
-- hay no se tocan. Necesita la 012 (tarifas) y la 008. No toca la 003 ni `ajustes`. Idempotente. Reversible con
-- 018_licencia_personal_pcs_down.sql. APLICADA en el real (26/12/2026, con el sí de David).

begin;

create or replace function licencia.licencia_personal(cuenta uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare lid uuid;
begin
    perform pg_advisory_xact_lock(hashtextextended('personal:' || cuenta::text, 0));
    select id into lid from public.licencias where cuenta_id = cuenta and producto = 'escritorio'
     order by creada limit 1;
    if lid is null then
        insert into public.licencias (clave, origen, cuenta_id, notas, max_equipos)
        values (licencia.nueva_clave(), 'web', cuenta, 'creada al comprar en la web',
                coalesce((select t.pcs from public.tarifas t where t.activa), 2))
        returning id into lid;
    end if;
    return lid;
end $$;

revoke all on function licencia.licencia_personal(uuid) from public, anon, authenticated;
grant execute on function licencia.licencia_personal(uuid) to service_role;

commit;
