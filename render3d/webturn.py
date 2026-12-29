"""El giro para la web: un solo archivo .html que se gira con el dedo, el ratón o las flechas. Sin Qt al importar.

Lleva dentro las fotos (JPG) y lo poco que hace falta para moverlas; no pide nada a internet ni guarda nada de quien la mira. Al abrirse da una vuelta
lenta hasta que se toca (no, si en ese equipo se ha pedido menos movimiento).
"""
from __future__ import annotations

import base64
import html
import os

SIDE, QUALITY, PHOTOS = 1200, 86, 36

PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>@NAME@</title>
<style>
html,body{margin:0;height:100%;background:@BG@;overflow:hidden}
#giro{position:relative;width:100%;height:100%;cursor:grab;touch-action:pan-y;outline:none;user-select:none;-webkit-user-select:none}
#giro:active{cursor:grabbing}
#giro:focus-visible{box-shadow:inset 0 0 0 3px #3b82f6}
#giro img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;visibility:hidden;pointer-events:none}
#giro img.on{visibility:visible}
#pista{position:absolute;left:50%;bottom:18px;transform:translateX(-50%);font:14px/1.2 system-ui,sans-serif;color:#fff;background:rgba(0,0,0,.55);
padding:9px 15px;border-radius:99px;transition:opacity .4s;pointer-events:none;white-space:nowrap}
</style></head><body>
<div id="giro" tabindex="0" role="slider" aria-label="@NAME@" aria-valuemin="0" aria-valuemax="359" aria-valuenow="0">
@IMAGES@
<div id="pista">Arrastra para girar</div></div>
<script>
(function(){
var g=document.getElementById('giro'),f=g.querySelectorAll('img'),n=f.length,at=0,x0=null,a0=0,timer=0;
function show(k){f[Math.round(at)%n].className='';at=((k%n)+n)%n;var i=Math.round(at)%n;f[i].className='on';g.setAttribute('aria-valuenow',Math.round(i*360/n));}
function stop(){if(timer){clearInterval(timer);timer=0;}document.getElementById('pista').style.opacity=0;}
g.addEventListener('pointerdown',function(e){stop();x0=e.clientX;a0=at;g.setPointerCapture(e.pointerId);});
g.addEventListener('pointermove',function(e){if(x0!==null)show(a0+@WAY@(e.clientX-x0)*n/Math.max(260,g.clientWidth*.8));});
function end(){x0=null;}
g.addEventListener('pointerup',end);g.addEventListener('pointercancel',end);
g.addEventListener('keydown',function(e){var d={ArrowRight:1,ArrowLeft:-1}[e.key];if(d){stop();show(Math.round(at)+@WAY@d);e.preventDefault();}});
if(!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches))timer=setInterval(function(){show(at+1);},Math.max(60,7000/n));
})();
</script></body></html>
"""


def page(jpgs: list[bytes], name: str, bg: str = "#FFFFFF", clockwise: bool = False) -> str:
    """La página con esas fotos, en el orden de la vuelta. Arrastrar a la derecha lleva lo de delante a la derecha."""
    tags = "\n".join(f'<img alt="" draggable="false"{" class=on" if k == 0 else ""} src="data:image/jpeg;base64,{base64.b64encode(b).decode()}">' for k, b in enumerate(jpgs))
    head = PAGE.replace("@NAME@", html.escape(name, quote=True)).replace("@BG@", html.escape(bg, quote=True)).replace("@WAY@", "-1*" if clockwise else "1*")
    return head.replace("@IMAGES@", tags)


def size(shot_size) -> tuple[int, int]:
    k = min(1.0, SIDE / max(shot_size))
    return tuple(max(2, round(v * k)) for v in shot_size)


def jpg(img) -> bytes:
    """Una foto del giro; lo transparente, sobre blanco."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage, QPainter
    if img.hasAlphaChannel():
        flat = QImage(img.size(), QImage.Format_RGB888)
        flat.fill(0xFFFFFFFF)
        p = QPainter(flat)
        p.drawImage(0, 0, img)
        p.end()
        img = flat
    b = QBuffer()
    b.open(QIODevice.WriteOnly)
    img.save(b, "JPG", QUALITY)
    return bytes(b.data())


def corner(img) -> str:
    """El color de una esquina: lo que sobra alrededor, del mismo."""
    return "#FFFFFF" if img.hasAlphaChannel() else img.pixelColor(2, 2).name().upper()


def write(path: str, text: str) -> None:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def first(path: str) -> bytes:
    """La primera foto de una página ya hecha, para su miniatura; vacío si no la tiene."""
    mark = 'src="data:image/jpeg;base64,'
    with open(path, encoding="utf-8") as f:
        for line in f:
            i = line.find(mark)
            if i >= 0:
                return base64.b64decode(line[i + len(mark):line.index('"', i + len(mark))])
    return b""
