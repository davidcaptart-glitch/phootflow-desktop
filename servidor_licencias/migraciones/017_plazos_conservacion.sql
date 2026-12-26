-- 017 · Plazos de conservación aprobados por David (26/12/2026, política de privacidad de phootflow.com/privacidad):
--   · huellas de la prueba gratuita: 3 años (1095 días) desde el fin de la prueba;
--   · avisos de seguridad (`public.eventos_seguridad`, de IDENTITY, 004): 12 meses, también los seudonimizados.
-- Necesita la 014 (licencias_config, huellas_purgar) y la 004. No toca la 003 ni `ajustes`. Idempotente. Reversible
-- con 017_plazos_conservacion_down.sql. NO APLICADA: la enseño antes y se aplica con el sí de David.
--
-- Qué hace:
--   · `huellas_conservar_dias` = 1095 y `eventos_conservar_meses` = 12 en `licencias_config` (se cambian sin migración).
--   · `licencia.purgar_plazos()`: llama a `huellas_purgar` (pruebas de cuentas ya borradas, cuyo fin pasó hace más de
--     1095 días; mientras la cuenta exista, su prueba se guarda: es lo que impide repetirla) y borra los eventos de
--     seguridad con más de 12 meses, tengan usuario o estén seudonimizados. Devuelve cuántas filas quitó de cada uno.
--     Sin plazo (null) no borra nada de ese lado. Ningún disparador impide borrar en esas tablas (comprobado en el real).
--   · Tarea pg_cron `phootflow-purgar-plazos`, cada día a las 03:41 UTC, que solo llama a esa función (sin red ni
--     secretos). Si no hay pg_cron (pruebas locales), se omite. Para quitarla: select cron.unschedule('phootflow-purgar-plazos').

begin;

insert into public.licencias_config (k, v, nota) values
    ('huellas_conservar_dias', '1095', 'Aprobado por David: 3 años desde el fin de la prueba (política de privacidad, 26/12/2026)'),
    ('eventos_conservar_meses', '12', 'Aprobado por David: avisos de seguridad, 12 meses (política de privacidad, 26/12/2026)')
on conflict (k) do update set v = excluded.v, nota = excluded.nota, cambiada = now();

create or replace function licencia.purgar_plazos() returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    meses integer := licencia.config_int('eventos_conservar_meses', null);
    pruebas integer := licencia.huellas_purgar();
    eventos integer := 0;
begin
    if meses is not null and meses >= 1 then
        delete from public.eventos_seguridad e where e.cuando < now() - make_interval(months => meses);
        get diagnostics eventos = row_count;
    end if;
    return jsonb_build_object('pruebas', pruebas, 'eventos', eventos);
end $$;

revoke all on function licencia.purgar_plazos() from public, anon, authenticated;
grant execute on function licencia.purgar_plazos() to service_role;

do $$
begin
    if to_regnamespace('cron') is not null then
        perform cron.schedule('phootflow-purgar-plazos', '41 3 * * *', 'select licencia.purgar_plazos()');
    end if;
end $$;

commit;
