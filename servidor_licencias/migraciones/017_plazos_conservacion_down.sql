-- Deshace la 017: quita la tarea diaria y la función, y deja los plazos como los dejó la 014 (sin plazo: no se borra
-- nada). Lo que ya se borró no vuelve.

begin;

do $$
begin
    if to_regnamespace('cron') is not null
       and exists (select 1 from cron.job where jobname = 'phootflow-purgar-plazos') then
        perform cron.unschedule('phootflow-purgar-plazos');
    end if;
end $$;

drop function if exists licencia.purgar_plazos();

update public.licencias_config set v = 'null', cambiada = now(),
       nota = 'PENDIENTE (David con su asesor): días que se guardan las señales de una prueba sin cuenta tras su fin. '
              'null = no se borra nada'
 where k = 'huellas_conservar_dias';
delete from public.licencias_config where k = 'eventos_conservar_meses';

commit;
