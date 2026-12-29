"""Iconos de línea propios de PhootFlow (SVG de 24 px dibujados a mano, sin licencias de terceros).

`icon(nombre)` devuelve un QIcon que cambia de color al activarse (magenta) y al pasar por encima."""
from __future__ import annotations

from functools import lru_cache

_P = {
    # acciones generales
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "open": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7"/>'
            '<path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M16 16l5 5"/>',
    "zap": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "scan": '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/>'
            '<circle cx="12" cy="12" r="3"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "monitor": '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
    "export": '<path d="M12 15V3M7 8l5-5 5 5M5 15v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "crop": '<path d="M6 2v14a2 2 0 0 0 2 2h14M2 6h14a2 2 0 0 1 2 2v14"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "wand": '<path d="M4 20L15 9M14 4v2M19 9h2M17.5 5.5l1.5-1.5M18 4l2 2"/>',
    "lut": '<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/>'
           '<rect x="3" y="13" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>',
    "bw": '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="COLOR"/>',
    "splash": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4" fill="COLOR"/>',  # color selectivo
    "dropper": '<path d="M14.5 5.5l4 4M16.5 3.5a2.1 2.1 0 0 1 3 3l-2 2-3-3zM15 8l-8.5 8.5L5 19l2.5-1.5L16 9"/>',
    "sliders": '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/>'
               '<circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    "cloud": '<path d="M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z"/>',
    "cloud_up": '<path d="M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9"/><path d="M12 20v-8M9 15l3-3 3 3"/>',
    "cloud_down": '<path d="M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9"/><path d="M12 12v8M9 17l3 3 3-3"/>',
    "file_off": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9.5 12.5l5 5M14.5 12.5l-5 5"/>',
    "library": '<rect x="3" y="4" width="4" height="16" rx="1"/><rect x="9" y="4" width="4" height="16" rx="1"/><path d="M15.5 5.2l3.6-1 3 15.4-3.7 1z"/>',
    "archive": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9M10 13h4"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18c1.5 0 2-1 2-2s-1-1.5-1-2.5S14 15 15 15h2a4 4 0 0 0 4-4c0-4.4-4-8-9-8z"/>'
               '<circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/>',
    "detail": '<path d="M12 3l8 9-8 9-8-9z"/><path d="M12 3v18M4 12h16"/>',
    "mask": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4" stroke-dasharray="2 2"/>',
    "power": '<path d="M12 3v8"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
    "invert": '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="COLOR"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    "paste": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 12h6M9 16h4"/>',
    "undo": '<path d="M4 9h11a5 5 0 0 1 0 10H8"/><path d="M8 5L4 9l4 4"/>',
    "sync": '<path d="M4 12a8 8 0 0 1 14-5.3M20 12a8 8 0 0 1-14 5.3"/><path d="M18 3v4h-4M6 21v-4h4"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "save": '<path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8V3M7 21v-7h10v7"/>',
    # módulos
    "events": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/>'
              '<rect x="4" y="13" width="7" height="7" rx="1.5"/><path d="M16.5 13l1.2 2.3 2.3 1.2-2.3 1.2-1.2 2.3'
              '-1.2-2.3-2.3-1.2 2.3-1.2z"/>',
    "studio": '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/>'
              '<circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    "edits": '<path d="M15 4l5 5-9 9H6v-5z"/><path d="M13 6l5 5"/>',
    "graphics": '<circle cx="8" cy="8" r="4"/><rect x="13" y="13" width="7" height="7" rx="1"/><path d="M15 3l4 7h-8z"/>',
    # tipos de evento
    "auto": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16l.7 1.8 1.8.7-1.8.7'
            '-.7 1.8-.7-1.8-1.8-.7 1.8-.7z"/>',
    "wedding": '<circle cx="9" cy="14" r="5"/><circle cx="15" cy="14" r="5"/><path d="M10 5l2-2 2 2-2 2z"/>',
    "sport": '<circle cx="12" cy="12" r="9"/><path d="M12 3c-3 3-3 15 0 18M12 3c3 3 3 15 0 18M3.5 9h17M3.5 15h17"/>',
    "party": '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    "communion": '<path d="M12 3v18M7 8h10"/>',
    "birthday": '<path d="M4 21h16M5 21v-8h14v8M5 16c2 1.5 4 1.5 7 0s5-1.5 7 0M12 13V9"/><path d="M12 4.5c1 1 1 2.5 0 3'
                '-1-.5-1-2 0-3z"/>',
    "crown": '<path d="M3 18h18M4 18L3 8l5 4 4-7 4 7 5-4-1 10"/>',
    "dance": '<circle cx="13" cy="4.5" r="1.8"/><path d="M8 9l4-2 3 3 3-1M12 7l-1 6 4 3-1 5M11 13l-4 4"/>',
    "studio_photo": '<rect x="3" y="7" width="18" height="13" rx="2"/><circle cx="12" cy="13.5" r="3.5"/>'
                    '<path d="M8 7l1.5-3h5L16 7"/>',
    "academy": '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c0 1.6 2.7 3 6 3s6-1.4 6-3v-5M22 9v6"/>',
    # espacios (SPORTS y los que lo necesiten): solo añadidos
    "shield": '<path d="M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6z"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/>'
            '<rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "home": '<path d="M4 11.5L12 5l8 6.5"/><path d="M6 10v9h12v-9M10 19v-5h4v5"/>',
    "star": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    # selección automática
    "blur": '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8" stroke-dasharray="2.5 2.5"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4'
           'M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "dupes": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V5a1 1 0 0 1 1-1h11"/>',
    "eyes": '<path d="M2 10s3.5 5 10 5 10-5 10-5M4.5 13l-2 2M19.5 13l2 2M12 15v3M7.5 14.5L6 17M16.5 14.5L18 17"/>',
    "move": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 13h6M13 10.5'
            'l2.5 2.5-2.5 2.5"/>',
    "review": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M8 12l3 3 5-6"/>',
    # VECTOR
    "vector": '<path d="M12 3l6 9-6 9-6-9z"/><circle cx="12" cy="12" r="1.6"/><path d="M12 3v7.4"/>',
    # documentos de FORMS
    "part3d": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "weld3d": '<path d="M3 20V9h5v6h13v5z"/><path d="M8 15l3-3M11 15l3-3"/><path d="M15 3v3M19.5 4.5l-2 2M21 9h-3"/>',
    "assembly3d": '<path d="M8 4l5 2.8v5.6L8 15.2l-5-2.8V6.8z"/><path d="M3 6.8l5 2.8 5-2.8M8 9.6v5.6"/><path d="M16.5 11.5l4.5 2.5v5l-4.5 2.5-4.5-2.5v-2M21 14l-4.5 2.5M16.5 16.5v5"/>',
    "fashion": '<path d="M8.5 3.5L3.5 6.5l2 4 2-1V20.5h9V9.5l2 1 2-4-5-3c-.6 1.6-2 2.5-3.5 2.5S9.1 5.1 8.5 3.5z"/>',
    "vehicle": '<path d="M2.5 16.5V8.5a2 2 0 0 1 2-2h10l4.5 4.5 2 1v4.5h-2M7.5 16.5h7"/><path d="M14.5 6.5v5h6"/>'
               '<circle cx="5.5" cy="16.5" r="2"/><circle cx="16.5" cy="16.5" r="2"/>',
    "flow": '<rect x="3" y="5" width="8" height="14" rx="1.5"/><rect x="13" y="5" width="8" height="14" rx="1.5"/>'
            '<path d="M6 9h2M6 12h2M16 9h2M16 12h2M16 15h2"/>',
    "cursor": '<path d="M5 3l14 8-6.2 1.6L10 19z"/>',
    "direct": '<path d="M5 3l14 8-6.2 1.6L10 19z" fill="COLOR"/>',
    "pen": '<path d="M12 3l6 9-6 9-6-9z"/><circle cx="12" cy="12" r="1.6"/><path d="M12 3v7.4"/>',
    "pencil": '<path d="M4 20l1.2-4.6L16.5 4.1a1.9 1.9 0 0 1 2.7 0l.7.7a1.9 1.9 0 0 1 0 2.7L8.6 18.8z"/>'
              '<path d="M14.5 6l3.5 3.5"/>',
    "rect": '<rect x="4" y="6" width="16" height="12" rx="1"/>',
    "ellipse": '<ellipse cx="12" cy="12" rx="8.5" ry="6.5"/>',
    "polygon": '<path d="M12 3l8.5 6.2-3.2 10H6.7l-3.2-10z"/>',
    "line": '<path d="M5 19L19 5"/>',
    "hand": '<path d="M8 13V6.5a1.5 1.5 0 0 1 3 0V12M11 11V4.5a1.5 1.5 0 0 1 3 0V12M14 11.5V6a1.5 1.5 0 0 1 3 0v7.5'
            'c0 4-2.5 7-6.5 7-2.6 0-4-1.3-5.4-3.4L3.4 14a1.5 1.5 0 0 1 2.4-1.8L8 14.5"/>',
    "zoom": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M8 10.5h5M10.5 8v5"/>',
    "artboard": '<rect x="6" y="6" width="12" height="12"/><path d="M6 2v4M18 2v4M6 18v4M18 18v4M2 6h4M2 18h4'
                'M18 6h4M18 18h4"/>',
    "redo": '<path d="M20 9H9a5 5 0 0 0 0 10h7"/><path d="M16 5l4 4-4 4"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    "group": '<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>'
             '<path d="M3 15v6h6M21 9V3h-6" stroke-dasharray="2 2"/>',
    "ungroup": '<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "unlock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/>',
    "eye_off": '<path d="M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3 3.8M6.6 6.6A17 17 0 0 0 2 12'
               's3.5 7 10 7a9.7 9.7 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "chev_up": '<path d="M6 15l6-6 6 6"/>',
    "chev_down": '<path d="M6 9l6 6 6-6"/>',
    "text": '<path d="M5 7V4h14v3M12 4v16M9 20h6"/>',
    "down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "swap": '<path d="M7 4L3 8l4 4M3 8h13a4 4 0 0 1 4 4v1M17 20l4-4-4-4M21 16H8a4 4 0 0 1-4-4v-1"/>',
    "flip_h": '<path d="M12 3v18M9 6L3 18h6zM15 6l6 12h-6z"/>',
    "flip_v": '<path d="M3 12h18M6 9L18 3v6zM6 15l12 6v-6z"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 9"/>',
    "text_l": '<path d="M4 6h16M4 10h10M4 14h16M4 18h10"/>',
    "text_c": '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"/>',
    "text_r": '<path d="M4 6h16M10 10h10M4 14h16M10 18h10"/>',
    "text_j": '<path d="M4 6h16M4 10h16M4 14h16M4 18h16"/>',
    "align_l": '<path d="M4 3v18"/><rect x="7" y="6" width="12" height="4" rx="1"/><rect x="7" y="14" width="7" height="4" rx="1"/>',
    "align_hc": '<path d="M12 3v18"/><rect x="5" y="6" width="14" height="4" rx="1"/><rect x="8" y="14" width="8" height="4" rx="1"/>',
    "align_r": '<path d="M20 3v18"/><rect x="5" y="6" width="12" height="4" rx="1"/><rect x="10" y="14" width="7" height="4" rx="1"/>',
    "align_t": '<path d="M3 4h18"/><rect x="6" y="7" width="4" height="12" rx="1"/><rect x="14" y="7" width="4" height="7" rx="1"/>',
    "align_vc": '<path d="M3 12h18"/><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="8" width="4" height="8" rx="1"/>',
    "align_b": '<path d="M3 20h18"/><rect x="6" y="5" width="4" height="12" rx="1"/><rect x="14" y="10" width="4" height="7" rx="1"/>',
    "dist_h": '<path d="M3 3v18M21 3v18"/><rect x="9" y="7" width="6" height="10" rx="1"/>',
    "dist_v": '<path d="M3 3h18M3 21h18"/><rect x="7" y="9" width="10" height="6" rx="1"/>',
    # asistente e IA (modo y distintivos de estado de la mascota, 19_AI_API_CONTRACTS §7.1)
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    "waves": '<path d="M8 8a6 6 0 0 0 0 8M5 5a10 10 0 0 0 0 14M16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14"/>',
    "dots": '<path d="M4 6h16v10H9l-5 4z"/><path d="M9 11h.01M12 11h.01M15 11h.01"/>',
    "bulb": '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9V16h7v-2.1A6 6 0 0 0 12 3z"/>',
    "paw": '<circle cx="12" cy="15" r="3.5"/><circle cx="6.5" cy="10" r="1.8"/><circle cx="10" cy="6.5" r="1.8"/>'
           '<circle cx="14" cy="6.5" r="1.8"/><circle cx="17.5" cy="10" r="1.8"/>',
    "done": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "warn": '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
    "coin": '<circle cx="12" cy="12" r="8.5"/><path d="M14.600 9.600c-.4-1-1.400-1.500-2.600-1.500-1.500 0-2.600.7-2.600 1.900 0 2.700 5.300 1.300 5.300 4 0 1.200-1.200 1.900-2.700 1.900-1.300 0-2.400-.6-2.700-1.600M12 6.500v11"/>',
    "expand": '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>',
    "clip": '<path d="M20 11l-8.500 8.500a5 5 0 0 1-7-7L13 4a3.300 3.300 0 0 1 4.700 4.700L9.500 17a1.700 1.700 0 0 1-2.400-2.400L15 6.7"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M6 11a6 6 0 0 0 12 0M12 17v4"/>',
    "send": '<path d="M4 12 20 4l-6 16-3-7z"/>',
    "qr": '<rect x="4" y="4" width="6" height="6"/><rect x="14" y="4" width="6" height="6"/><rect x="4" y="14" width="6" height="6"/><path d="M14 14h2v2M20 14v6h-6"/>',
    "wifi": '<path d="M2 9a15 15 0 0 1 20 0M5.5 12.8a10 10 0 0 1 13 0M9 16.4a5 5 0 0 1 6 0M12 20h.01"/>',
    "camera": '<path d="M4 8h3l2-3h6l2 3h3v11H4Z"/><circle cx="12" cy="13" r="3.5"/>',
    "tablet": '<rect x="3" y="4.5" width="18" height="15" rx="2.2"/><path d="M8.5 15.5l1-3 5-5 2 2-5 5z"/>',
    "phone": '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/>',
    "pause": '<path d="M9 5v14"/><path d="M15 5v14"/>',
    "play": '<path d="M8 5.2v13.6L18.5 12z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "branch": '<circle cx="6" cy="5" r="2.5"/><circle cx="6" cy="19" r="2.5"/><circle cx="18" cy="8" r="2.5"/>'
              '<path d="M6 7.5v9M18 10.5c0 4-6 3-11 6"/>',
    "back": '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "compare": '<path d="M12 3v18"/><rect x="3" y="5" width="18" height="14" rx="2"/>',
    # capa técnica de VECTOR (maqueta aprobada D-216): herramientas y marcas del imán (sketch2d.snap.KINDS)
    "tec_line": '<path d="M4 19 20 5"/><circle cx="4" cy="19" r="1.6"/><circle cx="20" cy="5" r="1.6"/>',
    "tec_circle": '<circle cx="12" cy="12" r="8.5"/><path d="M12 12h8.5"/><circle cx="12" cy="12" r="1.2"/>',
    "tec_arc": '<path d="M3 18a9 9 0 0 1 18 0"/><circle cx="3" cy="18" r="1.4"/><circle cx="21" cy="18" r="1.4"/><circle cx="12" cy="9" r="1.4"/>',
    "tec_ellipse": '<ellipse cx="12" cy="12" rx="9.5" ry="5.5"/><path d="M12 12h9.5M12 12V6.5" stroke-dasharray="1.6 1.6"/>',
    "tec_spline": '<path d="M3 18C6 5 13 21 21 6"/><path d="M3 18 7 6M17 20l4-14" stroke-dasharray="1.6 1.8" stroke-width="1.2"/><circle cx="3" cy="18" r="1.4"/><circle cx="21" cy="6" r="1.4"/>',
    "tec_point": '<path d="M12 4v5M12 15v5M4 12h5M15 12h5"/><circle cx="12" cy="12" r="2.2"/>',
    "tec_trim": '<path d="M3 12h7"/><path d="M14 12h7" stroke-dasharray="2 2"/><path d="M12 3v18"/><path d="M16 7l4 4M20 7l-4 4" stroke-width="1.5"/>',
    "tec_extend": '<path d="M20 3v18"/><path d="M3 12h8"/><path d="M11 12h8" stroke-dasharray="2 2"/><path d="M15.5 9l3 3-3 3"/>',
    "tec_fillet": '<path d="M4 20V11a7 7 0 0 1 7-7h9"/><path d="M4 11a7 7 0 0 1 7-7" stroke-width="2.6"/><path d="M11 11 6 6" stroke-dasharray="1.6 1.6" stroke-width="1.2"/>',
    "tec_split": '<path d="M3 12h7.5M13.5 12H21"/><circle cx="10.5" cy="12" r="1.5"/><circle cx="13.5" cy="12" r="1.5"/><path d="M12 4v4M12 16v4" stroke-dasharray="1.6 1.6"/>',
    "tec_constr": '<path d="M3 21 21 3" stroke-dasharray="3 2.4"/><circle cx="8" cy="16" r="1.6"/><circle cx="16" cy="8" r="1.6"/>',
    "tec_layer": '<path d="M3 20 20 3l1 1L4 21Z"/><path d="M7 16l1.5 1.5M10 13l1.5 1.5M13 10l1.5 1.5M16 7l1.5 1.5"/>',
    "tec_profile": '<path d="M4 6h12l4 4v8H4Z"/><circle cx="10" cy="13" r="2.5"/>',
    "tec_dxf": '<path d="M6 3h8l5 5v13H6Z"/><path d="M14 3v5h5"/><path d="M9 16l2-3 2 3M9 12h6"/>',
    "tec_dim": '<path d="M4 8v8M20 8v8M4 12h16M7 9.5 4 12l3 2.5M17 9.5l3 2.5-3 2.5"/>',
    "tec_constraint": '<path d="M7 4v8a5 5 0 0 0 10 0V4"/><path d="M4 20h16"/><circle cx="12" cy="12" r="1.6"/>',
    "snap_endpoint": '<g transform="translate(12 12)"><rect x="-7" y="-7" width="14" height="14"/></g>',
    "snap_midpoint": '<g transform="translate(12 12)"><path d="M0 -8 L8 7 L-8 7 Z"/></g>',
    "snap_center": '<g transform="translate(12 12)"><circle r="7"/><path d="M-3 0h6M0 -3v6"/></g>',
    "snap_quadrant": '<g transform="translate(12 12)"><path d="M0 -8 L8 0 L0 8 L-8 0 Z"/></g>',
    "snap_intersection": '<g transform="translate(12 12)"><path d="M-7 -7 L7 7 M7 -7 L-7 7"/></g>',
    "snap_tangent": '<g transform="translate(12 12)"><circle cy="2" r="6"/><path d="M-9 -5h18"/></g>',
    "snap_perpendicular": '<g transform="translate(12 12)"><path d="M-7 7 H7 M-7 7 V-7 M-7 1 H-1 V7"/></g>',
    "snap_extension": '<g transform="translate(12 12)"><path d="M-11 0 H-5" stroke-dasharray="2 2.5"/><circle r="2.5" fill="COLOR"/></g>',
    "snap_nearest": '<g transform="translate(12 12)"><path d="M-7 -7 L7 -7 L-7 7 L7 7 Z"/></g>',
}


def names() -> list[str]:
    return list(_P)


def svg(name: str, color: str = "#e6e8ef", width: float = 1.7) -> bytes:
    body = _P.get(name, _P["info"]).replace("COLOR", color)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>').encode()


@lru_cache(maxsize=512)
def pixmap(name: str, size: int = 18, color: str = "#e6e8ef"):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    pm = QPixmap(size * 2, size * 2)  # a doble resolución: nítido en pantallas con escalado
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg(name, color))).render(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def icon(name: str, size: int = 18, color: str | None = None, on: str | None = None):
    """Icono con estados: normal (gris claro), activo/marcado (magenta) y desactivado (apagado)."""
    import theme as T
    from PySide6.QtGui import QIcon
    ic = QIcon()
    base = color or T.ICON
    ic.addPixmap(pixmap(name, size, base), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pixmap(name, size, T.TEXT_STRONG), QIcon.Active, QIcon.Off)
    ic.addPixmap(pixmap(name, size, on or T.ACCENT_HOVER), QIcon.Normal, QIcon.On)
    ic.addPixmap(pixmap(name, size, on or T.ACCENT_HOVER), QIcon.Active, QIcon.On)
    ic.addPixmap(pixmap(name, size, T.FAINT), QIcon.Disabled, QIcon.Off)
    return ic


def for_style(name: str) -> str:
    """Icono para un tipo de sesión (por palabras de su nombre)."""
    n = (name or "").lower()
    for keys, ic in ((("auto",), "auto"), (("boda",), "wedding"), (("deport", "fútbol", "futbol"), "sport"),
                     (("disco", "noche", "fiesta"), "party"), (("comuni", "bautizo"), "communion"),
                     (("cumple",), "birthday"), (("quince", "xv"), "crown"), (("baile", "danza"), "dance"),
                     (("estudio", "retrato"), "studio_photo")):
        if any(k in n for k in keys):
            return ic
    return "star"
