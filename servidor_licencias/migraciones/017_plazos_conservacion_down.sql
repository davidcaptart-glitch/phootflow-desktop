-- Deshace la 017: quita la tarea diaria y la función, devuelve `huellas_purgar` a la de la 014 y deja los plazos como
-- los dejó la 014 (sin plazo: no se borra nada). Lo que ya se borró no vuelve.

begin;

do $$
begin
    if to_regnamespace('cron') is not null
       and exists (select 1 from cron.job where jobname = 'phootflow-purgar-plazos') then
        perform cron.unschedule('phootflow-purgar-plazos');
    end if;
end $$;

drop function if exists licencia.purgar_plazos();

-- huellas_purgar como en la 014: solo las pruebas de cuentas ya borradas.
create or replace function licencia.huellas_purgar() returns integer
language plpgsql security definer set search_path = '' as $$
declare
    dias integer := licencia.config_int('huellas_conservar_dias', null);
    n integer;
begin
    if dias is null or dias < 1 then return 0; end if;
    delete from public.pruebas p where p.cuenta_id is null and p.hasta < now() - make_interval(days => dias);
    get diagnostics n = row_count;
    return n;
end $$;

update public.licencias_config set v = 'null', cambiada = now(),
       nota = 'PENDIENTE (David con su asesor): días que se guardan las señales de una prueba sin cuenta tras su fin. '
              'null = no se borra nada'
 where k = 'huellas_conservar_dias';
delete from public.licencias_config where k = 'eventos_conservar_meses';

commit;
