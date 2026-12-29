-- Deshace la 028: vuelve a dejar leer sus filas por la API de la base (como la 004). Vuelve a abrir el G8.
begin;
grant select on public.perfiles, public.dispositivos, public.eventos_seguridad to authenticated;
commit;
