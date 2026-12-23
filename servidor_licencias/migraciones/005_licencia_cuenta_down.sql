-- Deshace 005_licencia_cuenta.sql. Pierde qué licencia es de qué cuenta, el enlace de los equipos con sus
-- dispositivos y las pruebas gratuitas dadas (se podría empezar otra): hacer antes una copia. Las concesiones de
-- prueba ya dadas se quedan (son de la 003). No toca `ajustes`, la 003 ni la 004.
-- Antes de ejecutarla, retira las funciones `tienda` y `pagos` y deshaz la 008 (usa este esquema).
begin;                                              -- todo o nada
-- Sin cascade: si otra migración usa una función de `licencia`, esto falla y no borra nada.
do $$
declare f record;
begin
    if exists (select 1 from pg_namespace where nspname = 'licencia') then
        for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                 where n.nspname = 'licencia' loop
            execute 'drop function ' || f.sig;
        end loop;
    end if;
end $$;
drop schema if exists licencia;
drop table if exists public.pruebas;
drop index if exists public.equipos_dispositivo_idx;
drop index if exists public.equipos_usuario_idx;
alter table public.equipos drop column if exists dispositivo_id, drop column if exists usuario_id;
drop index if exists public.licencias_cuenta_idx;
alter table public.licencias drop column if exists cuenta_id;
commit;
