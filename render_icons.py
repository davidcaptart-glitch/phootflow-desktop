"""Iconos «Dos tonos» de los módulos 3D (aprobados, D-200; de las hojas de botones del lienzo): línea blanca y una pieza
rellena con el color del módulo. Los usan RENDER, FORMS y SCULPT, cada uno con su color."""
from __future__ import annotations

import theme as T

# nombre → (línea, relleno)
P = {
    "select": ('<path d="M5 3l13 7.5-6 1.6L9.4 18Z"/>',) * 2,
    "move": ('<path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/>',
             '<circle cx="12" cy="12" r="3"/>'),
    "rotate": ('<path d="M20 12a8 8 0 1 1-3-6.2"/><path d="M17.5 2.5v4h4"/>', '<circle cx="12" cy="12" r="3"/>'),
    "scale": ('<rect x="3" y="11" width="10" height="10" rx="1"/><path d="M13 11 21 3M15 3h6v6"/>', '<rect x="3" y="11" width="10" height="10" rx="1"/>'),
    "measure": ('<rect x="3" y="7" width="13" height="10" rx="2"/><path d="M16 12h5M7 7v3M10.5 7v3"/>', '<rect x="3" y="7" width="13" height="10" rx="2"/>'),
    "camera": ('<rect x="3" y="7" width="13" height="10" rx="2"/><path d="m16 11 5-3v8l-5-3"/>', '<rect x="3" y="7" width="13" height="10" rx="2"/>'),
    "sun": ('<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>', '<circle cx="12" cy="12" r="4"/>'),
    "spot": ('<path d="M9 3h6l-1 5h-4Z"/><path d="M10 8 4 21h16L14 8"/>', '<path d="M10 8 4 21h16L14 8Z"/>'),
    "point": ('<circle cx="12" cy="10" r="6"/><path d="M10 16v3h4v-3M10.5 21h3"/>', '<circle cx="12" cy="10" r="6"/>'),
    "area": ('<rect x="5" y="3" width="14" height="6" rx="1"/><path d="M7 12l-2 9M12 12v9M17 12l2 9"/>', '<rect x="5" y="3" width="14" height="6" rx="1"/>'),
    "env": ('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>', '<path d="M3 12a9 9 0 0 1 18 0Z"/>'),
    "backdrop": ('<path d="M3 4h18v8c0 5-4 8-9 8H3"/>', '<path d="M3 4h18v8c0 5-4 8-9 8H3Z"/>'),
    "paint": ('<circle cx="9" cy="15" r="6"/><path d="M14 10 20 4"/><path d="M6 13a3 3 0 0 1 3-3"/>', '<circle cx="9" cy="15" r="6"/>'),
    "dropper": ('<path d="m3 21 3-3m0 0 9-9 3 3-9 9zM14 6l4 4M15 5l2-2 4 4-2 2"/>', '<path d="M6 18 15 9l3 3-9 9Z"/>'),
    "region": ('<path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4"/><rect x="8" y="8" width="8" height="8" rx="1"/>', '<rect x="8" y="8" width="8" height="8" rx="1"/>'),
    "focus": ('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3"/>', '<circle cx="12" cy="12" r="3"/>'),
    "live": ('<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M10 10l4 2-4 2Z"/>', '<rect x="3" y="4" width="18" height="13" rx="2"/>'),
    "image": ('<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
              '<path d="M3 18 16 11l5 5v2a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>'),
    "turntable": ('<ellipse cx="12" cy="17" rx="9" ry="3"/><path d="M12 14V5"/><path d="M8 7a5 2 0 0 1 8 0M16 7l-1-2M16 7l-2 .5"/>', '<ellipse cx="12" cy="17" rx="9" ry="3"/>'),
    "path": ('<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/><path d="M7 10l4 2-4 2Z"/>', '<path d="M7 10l4 2-4 2Z"/>'),
    "cube": ('<path d="M12 3 20 7.5v9L12 21 4 16.5v-9Z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/>', '<path d="M4 7.5 12 12v9L4 16.5Z"/>'),
    "grid4": ('<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="3" y="13" width="8" height="8" rx="1"/>'
              '<rect x="13" y="13" width="8" height="8" rx="1"/>', '<rect x="13" y="3" width="8" height="8" rx="1"/>'),
    # --- FORMS (hoja «Botones3DForms»; taladro, ranura, patrones y simetría, con el mismo trazo)
    'line': ('<path d="M4 19 20 5"/><circle cx="4" cy="19" r="1.6"/><circle cx="20" cy="5" r="1.6"/>',
        '<circle cx="4" cy="19" r="2.2"/><circle cx="20" cy="5" r="2.2"/>'),
    'rect': ('<path d="M3 15 12 10l9 5-9 5Z"/>',
        '<path d="M3 15 12 10l9 5-9 5Z"/>'),
    'circle': ('<ellipse cx="12" cy="14" rx="9" ry="5"/><path d="M12 14h9"/>',
        '<ellipse cx="12" cy="14" rx="9" ry="5"/>'),
    'arc': ('<path d="M3 18a9 9 0 0 1 18 0"/><circle cx="3" cy="18" r="1.4"/><circle cx="21" cy="18" r="1.4"/><circle cx="12" cy="9" r="1.4"/>',
        ''),
    'polygon': ('<path d="M12 8l8 4.5-3 6H7l-3-6Z"/>',
        '<path d="M12 8l8 4.5-3 6H7l-3-6Z"/>'),
    'vector': ('<path d="M5 20V5h4v11h10v4Z"/><path d="M3 22.5h18" stroke-width="1.2"/>',
        '<rect x="3.5" y="3.5" width="3" height="3"/><rect x="17.5" y="14.5" width="3" height="3"/><rect x="3.5" y="18.5" width="3" height="3"/>'),
    'push': ('<path d="M4 15 12 11l8 4-8 4Z"/><path d="M12 15V3M9 6l3-3 3 3"/>',
        '<path d="M4 15 12 11l8 4-8 4Z"/>'),
    'offset': ('<rect x="3" y="3" width="18" height="18" rx="2"/><rect x="7.5" y="7.5" width="9" height="9" rx="1"/>',
        '<rect x="7.5" y="7.5" width="9" height="9" rx="1"/>'),
    'sweep': ('<path d="M3 20c6 0 6-12 12-12h6"/><path d="M15 5v6M21 5v6"/>',
        '<path d="M15 5h6v6h-6z"/>'),
    'revolve': ('<path d="M12 3v18" stroke-dasharray="2 2"/><path d="M12 6c5 0 7 3 7 6s-2 6-7 6"/><path d="M12 6c-5 0-7 3-7 6s2 6 7 6"/>',
        '<path d="M12 6c5 0 7 3 7 6s-2 6-7 6Z"/>'),
    'gear': ('<path d="M13.7 8.8 15.7 9.0 15.7 11.0 13.7 11.2 13.2 12.5 14.4 14.1 13.1 15.4 11.5 14.2 10.2 14.7 10.0 16.7 8.0 16.7 7.8 14.7 6.5 14.2 4.9 15.4 3.6 14.1 4.8 12.5 4.3 11.2 2.3 11.0 2.3 9.0 4.3 8.8 4.8 7.5 3.6 5.9 4.9 4.6 6.5 5.8 7.8 5.3 8.0 3.3 10.0 3.3 10.2 5.3 11.5 5.8 13.1 4.6 14.4 5.9 13.2 7.5Z"/><circle cx="9" cy="10" r="1.7"/><path d="M15.6 16.7 14.4 15.6 15.4 14.4 16.7 15.4 17.6 15.0 17.9 13.5 19.5 13.8 19.3 15.3 20.0 16.0 21.5 15.5 22.0 16.9 20.6 17.6 20.4 18.5 21.6 19.6 20.6 20.8 19.3 19.8 18.4 20.2 18.1 21.7 16.5 21.4 16.7 19.9 16.0 19.2 14.5 19.7 14.0 18.3 15.4 17.6Z"/>',
        '<path d="M13.7 8.8 15.7 9.0 15.7 11.0 13.7 11.2 13.2 12.5 14.4 14.1 13.1 15.4 11.5 14.2 10.2 14.7 10.0 16.7 8.0 16.7 7.8 14.7 6.5 14.2 4.9 15.4 3.6 14.1 4.8 12.5 4.3 11.2 2.3 11.0 2.3 9.0 4.3 8.8 4.8 7.5 3.6 5.9 4.9 4.6 6.5 5.8 7.8 5.3 8.0 3.3 10.0 3.3 10.2 5.3 11.5 5.8 13.1 4.6 14.4 5.9 13.2 7.5Z"/>'),
    'loft': ('<ellipse cx="12" cy="5" rx="7" ry="2.5"/><rect x="7" y="17" width="10" height="4" rx="1"/><path d="M5 5l2 12M19 5l-2 12"/>',
        '<ellipse cx="12" cy="5" rx="7" ry="2.5"/>'),
    'union': ('<circle cx="9" cy="12" r="6"/><circle cx="15" cy="12" r="6"/>',
        '<path d="M12 7.2a6 6 0 1 1 0 9.6 6 6 0 1 1 0-9.6Z"/>'),
    'subtract': ('<circle cx="9" cy="12" r="6"/><circle cx="15" cy="12" r="6" stroke-dasharray="2 2"/>',
        '<path d="M12 7.2A6 6 0 1 0 12 16.8 6 6 0 0 1 12 7.2Z"/>'),
    'intersect': ('<circle cx="9" cy="12" r="6"/><circle cx="15" cy="12" r="6"/>',
        '<path d="M12 7.2a6 6 0 0 1 0 9.6 6 6 0 0 1 0-9.6Z"/>'),
    'fillet': ('<path d="M4 20V10a6 6 0 0 1 6-6h10"/><path d="M4 20h16V4"/>',
        '<path d="M4 20V10a6 6 0 0 1 6-6h10v16Z"/>'),
    'chamfer': ('<path d="M4 20V9l5-5h11v16Z"/>',
        '<path d="M4 20V9l5-5h11v16Z"/>'),
    'shell': ('<rect x="3" y="6" width="18" height="14" rx="2"/><rect x="6.5" y="9.5" width="11" height="10.5" rx="1"/>',
        '<path d="M3 8a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v12h-3.5V9.5h-11V20H3Z"/>'),
    'fix': ('<path d="M4 19h9V9l7-5v10l-7 5z"/>', '<path d="M3 7l2.5 2.5L10 4.5"/>'),
    'flange': ('<path d="M3 20h11a5 5 0 0 0 5-5V4"/><path d="M3 16h11a1 1 0 0 0 1-1V4h4"/>',
        '<path d="M3 16h11a1 1 0 0 0 1-1V4h4v11a5 5 0 0 1-5 5H3Z"/>'),
    'unfold': ('<path d="M8.5 3h7v5.5H21v7h-5.5V21h-7v-5.5H3v-7h5.5Z"/><path d="M8.5 8.5h7v7h-7Z" stroke-dasharray="2 1.6"/>',
        '<path d="M8.5 8.5h7v7h-7Z"/>'),
    'dim': ('<path d="M4 8v8M20 8v8M4 12h16M7 9.5 4 12l3 2.5M17 9.5l3 2.5-3 2.5"/>',
        ''),
    'angle': ('<path d="M4 20h16M4 20 16 6"/><path d="M11 20a7 7 0 0 0-2-5"/>',
        '<path d="M4 20h7a7 7 0 0 0-2-5Z"/>'),
    'constraint': ('<path d="M5 19 19 5"/><path d="M5 13l6 6"/><rect x="9" y="9" width="6" height="6" rx="1" transform="rotate(45 12 12)"/>',
        '<rect x="9" y="9" width="6" height="6" rx="1" transform="rotate(45 12 12)"/>'),
    'text3d': ('<path d="M5 6h12M11 6v13"/><path d="M17 6l2 2v-.1M11 19l2 2"/>',
        '<path d="M5 6h12v3H5z"/>'),
    'bucket': ('<path d="M5 11 11 5l7 7-6 6Z"/><path d="M19 15s2 2.4 2 3.6a2 2 0 0 1-4 0c0-1.2 2-3.6 2-3.6Z"/>',
        '<path d="M5 11h13l-6 7Z"/>'),
    'erase': ('<path d="M4 15 13 6l6 6-8 8H7Z"/><path d="M9 10l6 6M11 20h9"/>',
        '<path d="M9 10l6 6-4 4H7l-3-5Z"/>'),
    'component': ('<path d="M12 3 20 7.5v9L12 21 4 16.5v-9Z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/>',
        '<path d="M4 7.5 12 12v9l-8-4.5Z"/>'),
    'weld': ('<path d="M3 20V9h5v6h13v5Z"/><path d="M8 15l3-3M11 15l3-3"/><path d="M15 3v3M19.5 4.5l-2 2M21 9h-3"/>',
        '<path d="M3 20V9h5v6h13v5Z"/>'),
    # las de una pieza soldada (lámina «FormsSoldada»)
    'wl_line': ('<path d="M5 19 12 9l7-4"/><circle cx="5" cy="19" r="2"/><circle cx="12" cy="9" r="2"/><circle cx="19" cy="5" r="2"/>',
        '<circle cx="12" cy="9" r="2"/>'),
    'wl_rect': ('<path d="M3 15 9 7h12l-6 8Z"/><circle cx="3" cy="15" r="1.6"/><circle cx="21" cy="7" r="1.6"/>',
        '<path d="M3 15 9 7h12l-6 8Z"/>'),
    'wl_member': ('<path d="M3 9l5-5h13v5l-5 5"/><path d="M3 9h13v11H3Z"/><path d="M6 12h7v5H6Z"/><path d="M16 9l5-5M16 20l5-5V9"/>',
        '<path fill-rule="evenodd" d="M3 9h13v11H3ZM6 12h7v5H6Z"/>'),
    'wl_gusset': ('<path d="M4 21V4h17"/><path d="M8 18V8h10Z"/>',
        '<path d="M8 18V8h10Z"/>'),
    'wl_end': ('<path d="M9 3v12M15 3v12"/><path d="M4 15h16v5H4Z"/>',
        '<path d="M4 15h16v5H4Z"/>'),
    'wl_corner': ('<path d="M4 4h16v6H10v10H4Z"/><path d="M4 4l6 6"/>',
        '<path d="M4 4l6 6v10H4Z"/>'),
    'wl_bead': ('<path d="M3 20h18M10 20V4"/><path d="M10 12l8 8"/><path d="M14 4v3M18.5 5.5l-2 2M20 10h-3"/>',
        '<path d="M10 12l8 8h-8Z"/>'),
    'wl_list': ('<path d="M3 5h18v4H3ZM3 13h18v4H3Z"/><path d="M9 5v4M15 5v4M12 13v4"/>',
        '<path d="M3 5h6v4H3ZM12 13h9v4h-9Z"/>'),
    'skim': ('<path d="M3 13h18v7H3Z"/><path d="M3 9h18" stroke-dasharray="2 2.5"/><path d="M12 3v5M9.5 5.5 12 8l2.5-2.5"/>',
        '<path d="M3 13h18v7H3Z"/>'),
    'to_sculpt': ('<rect x="2" y="8" width="8" height="8" rx="1"/><circle cx="18" cy="12" r="4"/><path d="M11 12h3M13 10l2 2-2 2"/>',
        '<circle cx="18" cy="12" r="4"/>'),
    'to_render': ('<rect x="2" y="8" width="8" height="8" rx="1"/><path d="M14 9h5l2 3-2 3h-5Z"/><path d="M11 12h2"/>',
        '<path d="M14 9h5l2 3-2 3h-5Z"/>'),
    'hole': ('<rect x="3.5" y="3.5" width="17" height="17" rx="2.5"/><circle cx="12" cy="12" r="4.2"/>',
        '<circle cx="12" cy="12" r="4.2"/>'),
    'thread': ('<path d="M8 3h8v18H8Z"/>', '<path d="M6 8.500l12-3M6 13l12-3M6 17.500l12-3"/>'),
    'slot': ('<rect x="3.5" y="3.5" width="17" height="17" rx="2.5"/><rect x="6.5" y="9.3" width="11" height="5.4" rx="2.7"/>',
        '<rect x="6.5" y="9.3" width="11" height="5.4" rx="2.7"/>'),
    'helper': ('<path d="M3 15 9 7h12l-6 8Z" stroke-dasharray="2.4 1.8"/><path d="M12 2v18"/><path d="M10 20h4"/>',
        '<path d="M3 15 9 7h12l-6 8Z"/>'),
    'linear': ('<rect x="2.5" y="9" width="5" height="6" rx="1"/><rect x="9.5" y="9" width="5" height="6" rx="1"/><rect x="16.5" y="9" width="5" height="6" rx="1"/>',
        '<rect x="2.5" y="9" width="5" height="6" rx="1"/>'),
    'circular': ('<circle cx="12" cy="12" r="7.5" stroke-dasharray="2 2.6"/><circle cx="12" cy="4.5" r="2.3"/><circle cx="5.5" cy="15.8" r="2.3"/><circle cx="18.5" cy="15.8" r="2.3"/>',
        '<circle cx="12" cy="4.5" r="2.3"/>'),
    'bend': ('<path d="M3 19h9l7-11"/><path d="M3 15h7l6-9.500"/>', '<path d="M11 21v-8" stroke-dasharray="2 2"/>'),
    'fold': ('<path d="M3 18h5v-8h8V5h5"/>', '<path d="M3 21h8v-8h8V8h2"/>'),
    'fit': ('<path d="M3 21V9h5v7h8V9h5v12Z"/><path d="M10.5 3h3v10h-3z"/>',
        '<path d="M10.5 3h3v10h-3z"/>'),
    'split': ('<rect x="2.5" y="7" width="6.5" height="10" rx="1"/><rect x="15" y="7" width="6.5" height="10" rx="1"/><path d="M12 3v18" stroke-dasharray="2 2"/>',
        '<rect x="15" y="7" width="6.5" height="10" rx="1"/>'),
    'mirror': ('<path d="M12 3v18" stroke-dasharray="2 2"/><path d="M9 6 3 18h6ZM15 6l6 12h-6Z"/>',
        '<path d="M9 6 3 18h6Z"/>'),
    # --- ensamblajes de FORMS (lámina «FormsEnsamblaje», D-264)
    'asm_add': ('<path d="M4 9l7-4 7 4v4M4 9v8l7 4M4 9l7 4v8"/><path d="M18 15v6M15 18h6"/>',
        '<path d="M4 9l7-4 7 4-7 4z"/>'),
    'asm_copy': ('<rect x="4" y="9" width="11" height="11" rx="1.5"/><path d="M9 9V4h11v11h-5"/>',
        '<rect x="4" y="9" width="11" height="11" rx="1.5"/>'),
    'asm_fixed': ('<path d="M4 11h16v8H4zM8 11V5h8v6"/><circle cx="12" cy="15" r="1.4"/>',
        '<rect x="4" y="11" width="16" height="8" rx="1"/>'),
    'asm_faces': ('<path d="M3 14l9-4 9 4-9 4zM3 7l9-4 9 4"/><path d="M12 6v3"/>',
        '<path d="M3 14l9-4 9 4-9 4z"/>'),
    'asm_axes': ('<ellipse cx="12" cy="17" rx="7" ry="3"/><ellipse cx="12" cy="8" rx="4" ry="1.8"/><path d="M12 2v20" stroke-dasharray="3 2"/>',
        '<ellipse cx="12" cy="17" rx="7" ry="3"/>'),
    'asm_angle': ('<path d="M4 19h16M4 19 14 5"/><path d="M16 19a12 12 0 0 0-4.6-9.3"/>',
        '<path d="M4 19h12a12 12 0 0 0-4-9z"/>'),
    'asm_clash': ('<rect x="3" y="5" width="12" height="10" rx="1"/><rect x="11" y="9" width="10" height="10" rx="1"/>',
        '<path d="M11 9h4v6h-4z"/>'),
    'laser': ('<path d="M3 15l9-4 9 4-9 5z"/><path d="M10 3h4v4l-2 3-2-3zM12 10v5"/>', '<path d="M10 3h4v4l-2 3-2-3z"/>'),
    'section': ('<path d="M4 8.5 12 4.5v15l-8-4Z"/><path d="M16.5 3v4M16.5 10v4M16.5 17v4"/>', '<path d="M4 8.5 12 4.5v15l-8-4Z"/>'),
    'see': ('<rect x="3.5" y="3.5" width="12" height="12" rx="1.5" stroke-dasharray="2.6 2.6"/><rect x="9" y="9" width="11.5" height="11.5" rx="1.5"/>', '<rect x="9" y="9" width="11.5" height="11.5" rx="1.5"/>'),
    'mass': ('<circle cx="12" cy="12" r="9"/><path d="M12 3v18M3 12h18"/>', '<path d="M12 12V3a9 9 0 0 1 9 9ZM12 12v9a9 9 0 0 1-9-9Z"/>'),
    'asm_list': ('<path d="M4 4h16v16H4zM4 8h16M4 14h16M10 8v12"/>',
        '<rect x="4" y="4" width="16" height="4"/>'),
    'asm_pin': ('<path d="M8 4h8l-1 7 3 3H6l3-3zM12 14v7"/>',
        '<path d="M8 4h8l-1 7H9z"/>'),
    # --- SCULPT (hoja «Botones3DSculpt», con el mismo trazo y su pieza rellena)
    'clay': ('<path d="M3 17c3-4 6-4 9-2s6 2 9-2"/><path d="M3 21h18"/>',
        '<path d="M3 17c3-4 6-4 9-2s6 2 9-2v8H3Z"/>'),
    'draw': ('<path d="M3 18c4-8 8-8 9-6s4 2 9-6"/><circle cx="12" cy="12" r="2"/>',
        '<circle cx="12" cy="12" r="3"/>'),
    'smooth': ('<path d="M3 15c2-3 4 1 6-2s4 1 6-2 4 1 6-2"/><path d="M3 20c6-2 12-2 18 0"/>',
        '<path d="M3 20c6-2 12-2 18 0v1.5H3Z"/>'),
    'grab': ('<path d="M3 18c5 0 5-6 9-6s4 6 9 6"/><path d="M12 12V3M9 6l3-3 3 3"/>',
        '<path d="M3 18c5 0 5-6 9-6s4 6 9 6Z"/>'),
    'inflate': ('<circle cx="12" cy="13" r="7"/><path d="M12 2v3M5 5l2 2M19 5l-2 2"/>',
        '<circle cx="12" cy="13" r="7"/>'),
    'flatten': ('<path d="M3 13h18M3 17c4-3 14-3 18 0"/><path d="M8 4v6M16 4v6"/>',
        '<path d="M3 13h18v4c-4-3-14-3-18 0Z"/>'),
    'pinch': ('<path d="M3 18c5 0 7-10 9-12 2 2 4 12 9 12"/>',
        '<path d="M3 18c5 0 7-10 9-12 2 2 4 12 9 12Z"/>'),
    'texture': ('<path d="M4 5h16M4 5c0 6 8 6 8 0 0 6 8 6 8 0M8 9.500c0 7 8 7 8 0M4 11c0 4 4 5 6 2.500M20 11c0 4-4 5-6 2.500M12 14.700V20"/>',
        '<path d="M8 9.500c0 7 8 7 8 0-2 .5-4-1-4-4.500 0 3.500-2 5-4 4.500Z"/>'),
    'plane_cut': ('<path d="M3 16c4-6 14-6 18 0"/><path d="M3 11h18" stroke-dasharray="3 2"/>',
        '<path d="M3 16c4-6 14-6 18 0Z"/>'),
    'symmetry': ('<path d="M12 3v18" stroke-dasharray="2 2"/><path d="M9 7 4 12l5 5M15 7l5 5-5 5"/>',
        '<path d="M9 7 4 12l5 5Z"/>'),
    'mask': ('<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 0 0 16Z"/>',
        '<path d="M12 4a8 8 0 0 0 0 16Z"/>'),
    'remesh': ('<path d="M4 4h16v16H4z"/><path d="M4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16"/>',
        '<path d="M9.3 9.3h5.3v5.3H9.3z"/>'),
    'subdivide': ('<path d="M4 4h16v16H4z"/><path d="M12 4v16M4 12h16"/><path d="M8 4v16M16 4v16M4 8h16M4 16h16" stroke-width="1"/>',
        '<path d="M4 4h8v8H4z"/>'),
    'reduce': ('<path d="M4 20 12 4l8 16Z"/><path d="M8 12h8"/>',
        '<path d="M8 12 12 4l4 8Z"/>'),
    'puff': ('<path d="M5 14c0-5 3-8 7-8s7 3 7 8"/><path d="M3 18h18"/>',
        '<path d="M5 14c0-5 3-8 7-8s7 3 7 8Z"/>'),
    'tube': ('<path d="M4 17c0-9 5-9 8-6s8 3 8-5" stroke-width="6"/><path d="M4 17c0-9 5-9 8-6s8 3 8-5" stroke="#10141F" stroke-width="2.4"/>', ''),
    'twist': ('<path d="M7 3c0 6 10 6 10 12v6M17 3c0 6-10 6-10 12v6"/><path d="M7 3h10M7 21h10M9.500 18h5"/>', '<path d="M7 3h10c0 3-2.500 4.500-5 6-2.500-1.500-5-3-5-6ZM7 21v-6c0-3 2.500-4.500 5-6 2.500 1.500 5 3 5 6v6Z"/>'),
    'lock': ('<path d="M7 3c-3 7 0 11 4 13s5 3 6 5c2-6-1-9-4-11S9 6 12 3Z"/><path d="M9.5 4c-1.500 6 1 9 4 11"/>', '<path d="M7 3c-3 7 0 11 4 13s5 3 6 5c2-6-1-9-4-11S9 6 12 3Z"/>'),
    'rope': ('<path d="M9 2v20M15 2v20"/><path d="M9 8l6-4M9 13l6-4M9 18l6-4M9 22l6-3.500"/>', '<path d="M9 2h6v20H9Z"/>'),
    'braid': ('<path d="M12 6c-5 1-5 5 0 6s5 5 0 6M12 6c5 1 5 5 0 6s-5 5 0 6"/><path d="M9 3l3 3 3-3M10 21l2-3 2 3"/>', '<path d="M12 6c-5 1-5 5 0 6 5-1 5-5 0-6ZM12 12c-5 1-5 5 0 6 5-1 5-5 0-6Z"/>'),
    'beads': ('<circle cx="5" cy="8" r="2.600"/><circle cx="9.500" cy="12.500" r="2.600"/><circle cx="15.500" cy="12.500" r="2.600"/><circle cx="20" cy="8" r="2.600"/>', '<circle cx="9.500" cy="12.500" r="2.600"/><circle cx="20" cy="8" r="2.600"/>'),
    'lathe': ('<path d="M12 3v18" stroke-dasharray="2 2"/><path d="M12 5c4 0 6 2 6 4s-3 3-3 5 3 3 3 5"/><path d="M8 21h8"/>',
        '<path d="M12 5c4 0 6 2 6 4s-3 3-3 5 3 3 3 5h-6Z"/>'),
    'ribbon': ('<path d="M4 18c3-6 7-6 10-3"/><path d="M8 11c3-6 7-6 10-3"/><path d="M4 18l4-7M14 15l4-7"/>',
        '<path d="M4 18c3-6 7-6 10-3l4-7c-3-3-7-3-10 3Z"/>'),
    "jadd": ('<circle cx="10" cy="14.5" r="6.5"/><circle cx="10" cy="5.5" r="2.6"/><path d="M19 4v6M16 7h6"/>', '<circle cx="10" cy="5.5" r="2.6"/>'),
    "jstone": ('<circle cx="12" cy="16" r="5.5"/><path d="M7.5 5.5 9 3.500h6l1.500 2L12 10.500Z"/><path d="M7.5 5.500h9"/>', '<path d="M7.5 5.5 9 3.500h6l1.500 2L12 10.500Z"/>'),
    "stretch": ('<path d="M3 19c5 0 5-9 9-9s4 9 9 9"/><path d="M12 7V2.5M9.6 4.8 12 2.4l2.4 2.4"/>', '<path d="M3 19c5 0 5-9 9-9s4 9 9 9Z"/>'),
    "fr_solid": ('<path d="M12 3.5c4.7 0 8.5 3.8 8.5 8.5s-3.8 8.5-8.5 8.5S3.5 16.7 3.5 12 7.3 3.5 12 3.5Z"/>', '<circle cx="12" cy="12" r="8.5"/>'),
    "fr_wall": ('<path d="M4 20V13a8 8 0 0 1 16 0v7M9 20v-7a3 3 0 0 1 6 0v7"/>', '<path d="M4 20V13a8 8 0 0 1 16 0v7h-5v-7a3 3 0 0 0-6 0v7Z"/>'),
    "gem_one": ('<path d="M4 9l3.5-4h9L20 9l-8 10Z"/><path d="M4 9h16M9 9l3 10 3-10"/>', '<path d="M4 9h16l-8 10Z"/>'),
    "gem_many": ('<path d="M3 13l2-3h3l2 3-3.5 5Z"/><path d="M14 13l2-3h3l2 3-3.5 5Z"/><path d="M9 6l1.5-2h3L15 6l-3 4Z"/>', '<path d="M3 13h7l-3.5 5ZM14 13h7l-3.5 5Z"/>'),
    "gem_size": ('<path d="M3 12l2.5-3h6L14 12l-5.5 7Z"/><path d="M18 5v14M15.5 7.5 18 5l2.5 2.5M15.5 16.5 18 19l2.5-2.5"/>', '<path d="M3 12h11l-5.5 7Z"/>'),
    "gem_off": ('<path d="M3 10l3-4h7l3 4-6.5 8Z"/><path d="M16 15l5 5M21 15l-5 5"/>', '<path d="M3 10h13l-6.5 8Z"/>'),
}


def svg(name: str, fill: str, line: str = "#FFFFFF", width: float = 1.9) -> bytes:
    a, b = P[name]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="{fill}" fill-opacity="0.85" stroke="none">{b}</g>'
            f'<g fill="none" stroke="{line}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{a}</g></svg>').encode()


def veil(color: str, a: int) -> str:
    """Un color del tema medio transparente (`a` de 0 a 255), para una hoja de estilo."""
    from PySide6.QtGui import QColor
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def dress(viewer) -> None:
    """El fondo y la cuadrícula de un lienzo 3D: de noche, los suyos de siempre; con otro aspecto, los de ese."""
    from render3d import pbr
    night = T.THEME["id"] == T.NIGHT
    for k, v in (("bg", T.VIEW3D), ("grid_color", T.MUTED)):
        viewer.set_option(k, pbr.OPTS[k] if night else v)


def over(color: str, k: float) -> str:
    """Un panel con un poco de ese color, sin transparencia: va encima del dibujo."""
    from PySide6.QtGui import QColor
    a, b = QColor(T.SURFACE), QColor(color)
    return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))


def __getattr__(name: str):
    """`STRONG`: lo que va más fuerte, letra o línea. Blanco de noche; de día, la letra fuerte."""
    if name == "STRONG":
        return T.either(T.WHITE, "TEXT_STRONG")
    raise AttributeError(name)


def ink() -> str:
    """La línea de los dibujos: blanca sobre paneles oscuros y, en un aspecto claro, la letra fuerte (la blanca no se vería)."""
    return T.lit()


def pixmap(name: str, size: int, fill: str, line: str = ""):
    return _pixmap(name, size, fill, line or ink())


@T.picture
def _pixmap(name: str, size: int, fill: str, line: str):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg(name, fill, line))).render(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def icon(name: str, fill: str, size: int = 20):
    from PySide6.QtGui import QIcon
    ic = QIcon(pixmap(name, size, fill))
    ic.addPixmap(pixmap(name, size, T.FAINT, T.FAINT), QIcon.Disabled)
    return ic
