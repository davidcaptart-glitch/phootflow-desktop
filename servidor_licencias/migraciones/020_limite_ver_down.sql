-- Deshace la 020. Antes, vuelve a desplegar la función `cuenta` anterior: la de ahora no deja entrar sin esta función
-- (si no puede mirar el tope global, responde «servidor» y la persona entra por el navegador, con CAPTCHA).
begin;
drop function if exists identidad.limite_ver(text, integer);
commit;
