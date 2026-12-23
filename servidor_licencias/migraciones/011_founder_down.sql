-- Deshace la 011 (founder). Antes: retirar las acciones founder de `admin` y `tienda`. Las concesiones que dio un
-- founder se quedan con su fin (las «indefinidas» siguen dando derechos): para quitarlas antes, retirar cada founder
-- desde el backoffice. Borra las invitaciones; el historial se queda. No toca la 003, la 005, la 008, la 010 ni
-- `ajustes`.
begin;

drop function if exists licencia.founder_derechos(text[]);
drop function if exists licencia._founder_nombres(text[]);
drop function if exists licencia._founder_evento(public.founder_invitaciones, text, text, jsonb);
drop function if exists licencia._founder_conceder(public.founder_invitaciones);
drop function if exists licencia.founder_invitar(text, text[], timestamptz, text, text, timestamptz, text);
drop function if exists licencia.founder_reenviar(uuid, text, timestamptz, text);
drop function if exists licencia.founder_cambiar(uuid, text[], timestamptz, text, boolean, text);
drop function if exists licencia.founder_retirar(uuid, text);
drop function if exists licencia.founder_aceptar(uuid, text);
drop function if exists licencia.founder_mio(uuid);
drop function if exists licencia.founder_lista();
drop function if exists licencia.founder_ver(uuid);
drop table if exists public.founder_invitaciones;

commit;
