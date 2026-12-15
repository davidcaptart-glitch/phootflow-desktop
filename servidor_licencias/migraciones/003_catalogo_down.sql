-- Deshace 003_catalogo.sql. No toca `licencias`, `equipos` ni `ajustes` (la clave de firma).
-- Antes de ejecutarla, vuelve a desplegar la versión anterior de la función `licencias`: la nueva lee estas tablas.
drop table if exists public.historial;
drop table if exists public.concesiones;
drop table if exists public.contrataciones;
drop table if exists public.planes;
drop table if exists public.workspace_compatibles;
drop table if exists public.composiciones;
drop function if exists public.composiciones_valida();
drop table if exists public.productos;
drop table if exists public.derechos;
