-- Deshace la 020. Antes, vuelve a desplegar la función `cuenta` anterior: la de ahora no deja entrar sin esta función
-- (sin ella responde 409 «entrar_no_disponible» y la persona entra por el navegador, con CAPTCHA).
begin;
drop function if exists identidad.limite_ver(text, integer);
commit;
