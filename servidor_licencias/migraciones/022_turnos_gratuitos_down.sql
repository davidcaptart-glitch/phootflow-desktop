-- Deshace la 022. Se niega si alguien ya ha elegido un entorno gratuito: borraría su historial de turnos.
do $$
begin
    if exists (select 1 from public.turnos_gratuitos) then
        raise exception 'hay_turnos';
    end if;
end $$;

drop function if exists licencia.turno_regla(uuid, text, text, boolean);
drop function if exists licencia.turno_devolver(bigint, text, text);
drop function if exists licencia.turno_elegir(uuid, text, text, text, boolean, boolean);
drop function if exists licencia.turno_estado(uuid, text, text, boolean);
drop function if exists licencia._turno_elegir(uuid, text, text, text, boolean, boolean, timestamptz);
drop function if exists licencia._turno_status(uuid, text, text, timestamptz, boolean);
drop table if exists public.turnos_gratuitos;
drop table if exists public.entornos_gratuitos;
delete from public.licencias_config where k in ('turno_dias', 'un_entorno');
