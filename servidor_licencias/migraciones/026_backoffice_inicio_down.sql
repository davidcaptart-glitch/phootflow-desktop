-- Vuelta atrás de la 026: quita la consulta de Inicio. No había datos propios.
begin;
drop function if exists licencia.admin_inicio();
commit;
