// Ejecuta el resolver de la Edge Function (TypeScript, sin compilar: Node quita los tipos) con los casos que le
// pasa tests/test_derechos.py por la entrada estándar, y devuelve los resultados para compararlos con derechos.py.
import { readFileSync } from "node:fs";
import { needsUpdate, resolve, uso, VERSION_DERECHOS } from "../servidor_licencias/functions/licencias/derechos.ts";

const casos = JSON.parse(readFileSync(0, "utf8"));
const out = casos.map((c) => c.uso !== undefined ? uso(c.uso) : c.version !== undefined
  ? { needs: needsUpdate(c.derechos, c.version), minima: VERSION_DERECHOS }
  : resolve(c.licencia, c.contrataciones, c.concesiones, c.catalogo, c.ahora));
process.stdout.write(JSON.stringify(out));
