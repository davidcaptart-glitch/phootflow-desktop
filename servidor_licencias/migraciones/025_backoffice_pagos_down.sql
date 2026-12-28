-- Vuelta atrás de la 025: quita las funciones. Los días dados se quedan en `gracia_hasta` y en `historial`.
begin;
drop function if exists licencia.admin_mas_dias(uuid, integer, text);
drop function if exists licencia.admin_pago(uuid);
drop function if exists licencia.admin_pagos(text, text, integer, integer);
drop function if exists licencia.admin_pagos_base();
drop function if exists licencia.admin_pago_estado(text, timestamptz, bigint, boolean);
commit;
