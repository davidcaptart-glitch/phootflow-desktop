// Resolución de derechos efectivos: copia exacta de `resolve` en derechos.py (la referencia).
// Sin dependencias, para que lo ejecuten Deno (la función) y Node (las pruebas de paridad, tests/test_derechos.py).
// Solo sintaxis de tipos que se puede borrar (Node la quita sin compilar): nada de enum ni namespaces.

export type Producto = { codigo: string; categoria: string };
export type Composicion = { id: string; producto: string; version: number; derechos: string[] };
export type Catalogo = {
  productos: Record<string, Producto>;
  composiciones: Record<string, Composicion>;
  compatibles: Record<string, string[]>;
};
export type Contratacion = {
  id: string;
  producto: string;
  composicion_id: string;
  estado: string;
  inicio?: number | null;
  fin_periodo?: number | null;
  gracia_hasta?: number | null;
};
export type Concesion = { id?: string; derecho: string; desde?: number | null; hasta?: number | null };
export type Resultado = {
  derechos: Record<string, number | null>;
  fuentes: Record<string, string[]>;
  productos: Record<string, number | null>;
  latentes: string[];
  redundantes: string[];
  sugerir_complete: boolean;
};

export const ENV_GRANTS = ["events", "studio", "edits", "graphics", "vector", "fashion", "flow"]
  .map((e) => `environment.${e}.access`);
const WORKSPACE = "workspace";
const INF = Infinity;

const byStr = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

function vence(c: Contratacion, ahora: number): number | null {
  if (c.inicio != null && c.inicio > ahora) return null;
  let fin: number | null | undefined;
  if (c.estado === "activa") fin = c.fin_periodo;
  else if (c.estado === "impagada") {
    fin = c.gracia_hasta;
    if (fin == null) return null;
  } else return null;
  const f = fin == null ? INF : Number(fin);
  return ahora <= f ? f : null;
}

function currentComposition(cat: Catalogo, producto: string): Composicion {
  const cs = Object.values(cat.composiciones).filter((c) => c.producto === producto);
  if (!cs.length) throw new Error(producto);
  return cs.reduce((a, b) => (b.version > a.version ? b : a));
}

const out = (v: number) => (v === INF ? null : v);

function sortedObj<T>(o: Record<string, T>): Record<string, T> {
  const r: Record<string, T> = {};
  for (const k of Object.keys(o).sort(byStr)) r[k] = o[k];
  return r;
}

// Primera versión de PC que respeta los derechos (como VERSION_DERECHOS en derechos.py)
export const VERSION_DERECHOS = "0.12.3";

function ver(v: string): number[] {
  const out = String(v ?? "").split(".").map((x) => {
    const m = /^\d+/.exec(x);
    return m ? parseInt(m[0], 10) : 0;
  });
  return out.length ? out : [0];
}

// Como needs_update en derechos.py: versión antigua con una licencia que no da todos los entornos
export function needsUpdate(derechos: Record<string, number | null>, version: string): boolean {
  if (ENV_GRANTS.every((g) => g in derechos)) return false;
  const a = ver(version), b = ver(VERSION_DERECHOS);
  const n = Math.max(a.length, b.length);
  for (let i = 0; i < n; i++) {
    const x = a[i] ?? 0, y = b[i] ?? 0;
    if (x !== y) return x < y;
  }
  return false;
}

export function resolve(
  licencia: { estado?: string },
  contrataciones: Contratacion[],
  concesiones: Concesion[],
  cat: Catalogo,
  ahora: number,
): Resultado {
  const vacio: Resultado = {
    derechos: {}, fuentes: {}, productos: {}, latentes: [], redundantes: [], sugerir_complete: false,
  };
  if (licencia.estado === "revocada") return vacio;

  type Viva = { c: Contratacion; v: number; g: string[]; cat: string };
  const vivas: Viva[] = [];
  for (const c of [...contrataciones].sort((a, b) => byStr(String(a.id), String(b.id)))) {
    const v = vence(c, ahora);
    const comp = cat.composiciones[c.composicion_id];
    if (v == null || !comp || comp.producto !== c.producto || !cat.productos[c.producto]) continue;
    vivas.push({ c, v, g: [...comp.derechos], cat: cat.productos[c.producto].categoria });
  }

  const best: Record<string, number> = {};
  const fuentes: Record<string, string[]> = {};
  const productos: Record<string, number> = {};
  const give = (code: string, v: number, fuente: string) => {
    best[code] = Math.max(best[code] ?? 0, v);
    (fuentes[code] ??= []).push(fuente);
  };

  const principales = vivas.filter((x) => x.cat !== WORKSPACE);
  for (const { c, v, g } of principales) {
    productos[c.producto] = Math.max(productos[c.producto] ?? 0, v);
    for (const code of g) give(code, v, c.id);
  }

  const latentes = new Set<string>();
  for (const x of vivas) {
    if (x.cat !== WORKSPACE) continue;
    const compat = new Set(cat.compatibles[x.c.producto] ?? []);
    const apoyo = principales.filter((p) => compat.has(p.c.producto)).map((p) => p.v);
    if (!apoyo.length) {
      x.g.forEach((code) => latentes.add(code));
      continue;
    }
    const v = Math.min(x.v, Math.max(...apoyo));
    productos[x.c.producto] = Math.max(productos[x.c.producto] ?? 0, v);
    for (const code of x.g) give(code, v, x.c.id);
  }

  for (const k of [...concesiones].sort((a, b) => byStr(String(a.id), String(b.id)))) {
    if (k.desde != null && k.desde > ahora) continue;
    const fin = k.hasta == null ? INF : Number(k.hasta);
    if (ahora <= fin) give(k.derecho, fin, k.id || "concesion");
  }

  const redundantes: string[] = [];
  const orden = [...vivas].sort((a, b) =>
    new Set(a.g).size - new Set(b.g).size || byStr(String(a.c.id), String(b.c.id))
  );
  for (const x of orden) {
    const otras = new Set<string>();
    for (const y of vivas) {
      if (y === x || redundantes.includes(y.c.id)) continue;
      if (y.cat === WORKSPACE && y.g.some((code) => latentes.has(code))) continue;
      if (y.v >= x.v) y.g.forEach((code) => otras.add(code));
    }
    if (x.g.every((code) => otras.has(code))) redundantes.push(x.c.id);
  }

  const tieneAll = "PF-ALL" in productos;
  const allEnvs = currentComposition(cat, "PF-ALL").derechos.filter((g) => ENV_GRANTS.includes(g));
  const envs = new Set(Object.keys(best).filter((g) => ENV_GRANTS.includes(g)));
  const sugerir = !tieneAll && allEnvs.length > 0 && allEnvs.every((g) => envs.has(g));

  const derechos: Record<string, number | null> = {};
  for (const k of Object.keys(best).sort(byStr)) derechos[k] = out(best[k]);
  const prods: Record<string, number | null> = {};
  for (const k of Object.keys(productos).sort(byStr)) prods[k] = out(productos[k]);
  return {
    derechos,
    fuentes: sortedObj(fuentes),
    productos: prods,
    latentes: [...latentes].filter((c) => !(c in best)).sort(byStr),
    redundantes: redundantes.map(String).sort(byStr),
    sugerir_complete: sugerir,
  };
}

// ------------------------------------------------------------------ versión gratuita (D-274)
// Copia exacta de `uso` en derechos.py: lo que va en el token como `uso`. Los módulos aún no lo aplican.
export const USO_VERSION = 1;
const ENTORNOS = ["events", "studio", "edits", "graphics", "vector", "fashion", "flow"];
export const FAMILIAS: [string, string[]][] = [
  ["PF-PHO", ["events", "studio", "edits"]], ["PF-CRV", ["graphics", "vector", "flow"]],
  ["PF-FSH", ["fashion", "graphics", "vector"]], ["PF-3D", ["vector", "forms", "sculpt", "render"]],
];
export const LIMITES_GRATUITA = { export_max_px: 2048, marca: false, imprenta: false, espacios: false };
export type Uso = {
  v: number;
  gratuita: boolean;
  familias: string[];
  entornos: Record<string, "completo" | "gratuita">;
  limites: typeof LIMITES_GRATUITA;
};

// Los entornos de D-473: copia exacta de ENTORNOS_APP en derechos.py (prueba de paridad en tests/test_derechos.py).
export const ENTORNOS_APP: [string, { nombre: string; modulos: string[]; espacios: string[] }][] = [
  ["PF-PHO", { nombre: "Photography", modulos: ["events", "studio", "edits", "flow"],
    espacios: ["celebration", "portrait", "sports", "nightlife", "real-estate", "product", "live", "food"] }],
  ["PF-CRV", { nombre: "Graphic Design", modulos: ["graphics", "vector", "edits", "flow"],
    espacios: ["brand", "tattoo", "signage", "dtf", "engraving", "illustration"] }],
  ["PF-FSH", { nombre: "Style", modulos: ["fashion", "graphics", "vector"], espacios: ["dtf", "jewelry"] }],
  ["PF-3D", { nombre: "3D Design", modulos: ["forms", "sculpt", "render"], espacios: ["jewelry", "print3d", "engraving"] }],
];
const APP_ENTORNOS = [...ENTORNOS, "render", "forms", "sculpt"];
export type Regla = { gratuito?: string | null; turnos?: unknown };

export function uso(r: { derechos: Record<string, number | null>; productos?: Record<string, number | null> },
  regla?: Regla | null): Uso & Record<string, unknown> {
  const pagados = new Set(ENTORNOS.filter((e) => `environment.${e}.access` in (r.derechos ?? {})));
  const entornos: Record<string, "completo" | "gratuita"> = {};
  for (const e of ENTORNOS) entornos[e] = pagados.has(e) ? "completo" : "gratuita";
  const out = {
    v: USO_VERSION,
    gratuita: pagados.size === 0,
    familias: FAMILIAS.filter(([, es]) => es.every((e) => pagados.has(e))).map(([f]) => f),   // PF-3D: aún nunca
    entornos,
    limites: { ...LIMITES_GRATUITA },
  };
  if (regla == null) return out;          // APAGADO: exactamente lo de siempre
  // D-484/D-485, como _con_regla en derechos.py
  const der = r.derechos ?? {};
  const pag = new Set(APP_ENTORNOS.filter((m) => `environment.${m}.access` in der));
  let gratuito = pag.size ? null : (regla.gratuito ?? null);
  const tabla = new Map(ENTORNOS_APP);
  if (gratuito !== null && !tabla.has(gratuito)) gratuito = null;
  const abiertos = new Set(gratuito ? tabla.get(gratuito)!.modulos : []);
  const estado: Record<string, string> = {};
  for (const m of APP_ENTORNOS) estado[m] = pag.has(m) ? "completo" : abiertos.has(m) ? "gratuita" : "cerrado";
  const prods = r.productos ?? {};
  const antes = new Map(FAMILIAS);
  const tiene = pag.size
    ? ENTORNOS_APP.filter(([c, e]) => "PF-ALL" in prods || c in prods || e.modulos.every((m) => pag.has(m)) ||
      (antes.has(c) && antes.get(c)!.every((m) => pag.has(m)))).map(([c]) => c)
    : (gratuito ? [gratuito] : []);
  return { ...out, regla: "un_entorno", estado, gratuito, tiene, turnos: pag.size ? null : (regla.turnos ?? null) };
}
