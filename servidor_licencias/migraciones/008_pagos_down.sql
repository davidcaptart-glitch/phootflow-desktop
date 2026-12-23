-- Deshace la 008 (pagos). Antes: retirar las funciones `tienda` y `pagos` y desactivar el webhook en el
-- proveedor. Las contrataciones de origen 'stripe' que ya existan se quedan como están (dan o no dan derechos por
-- su estado): esto no quita a nadie lo que pagó. No toca la 003, la 004, la 005 ni `ajustes`.
begin;

drop function if exists licencia.licencia_personal(uuid);
drop function if exists licencia.derechos_vivos(uuid);
drop function if exists licencia.peticion_crear(uuid, uuid, boolean, boolean);
drop function if exists licencia.peticion_crear(uuid, uuid, boolean);
drop function if exists licencia.peticion_ref(uuid, text);
drop function if exists licencia.peticion_programada(uuid);
drop function if exists licencia.peticion_caducar(uuid);
drop function if exists licencia.peticion_estado(uuid, uuid);
drop function if exists licencia.cliente_guardar(uuid, text, text);
drop function if exists licencia.mis_licencias(uuid);
drop function if exists licencia.pago_evento_empezar(text, text, text, text);
drop function if exists licencia.pago_evento_marcar(text, text);
drop function if exists licencia.pago_aplicar_suscripcion(jsonb, text);
drop function if exists licencia.pago_registrar_factura(jsonb);
drop function if exists licencia.pago_reembolso(text, text, text, integer, boolean, text);
drop function if exists licencia.pago_disputa(text, text, boolean, boolean, text);
drop function if exists licencia.precios();
drop function if exists licencia.cliente_de(uuid);

drop table if exists public.devoluciones;
drop table if exists public.facturas;
drop table if exists public.pagos_eventos;
drop table if exists public.suscripciones;
drop table if exists public.peticiones_checkout;
drop table if exists public.clientes_pago;

commit;
