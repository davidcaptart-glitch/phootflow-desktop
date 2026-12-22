-- Deshace 004_identidad.sql. Borra los perfiles, dispositivos y eventos de seguridad: hacer antes una copia.
-- No toca auth.users ni auth.sessions (los usuarios y sus sesiones siguen en Supabase Auth), ni `licencias`,
-- `equipos`, `ajustes` ni nada de la 003. Antes de ejecutarla, retira la función `cuenta` (las usa).
begin;                                              -- todo o nada
drop trigger if exists identidad_al_crear on auth.users;
drop trigger if exists identidad_al_cambiar on auth.users;
-- Sin cascade: si otra migración (005, 006…) usa una función de `identidad`, esto falla y no borra nada de ella.
do $$
declare f record;
begin
    if exists (select 1 from pg_namespace where nspname = 'identidad') then
        for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                 where n.nspname = 'identidad' loop
            execute 'drop function ' || f.sig;
        end loop;
    end if;
end $$;
drop schema if exists identidad;
drop table if exists public.limites;
drop table if exists public.eventos_seguridad;
drop table if exists public.dispositivos;
drop table if exists public.perfiles;

commit;
