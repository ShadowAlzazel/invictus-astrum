// node picture.check.mjs <dir>: each NN.bin, read as the map reads it, is NN.json (tests/test_wire.py).
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { readPicture } from '../src/lib/picture.js';

const dir = process.argv[2], ids = {};
const sorted = (x) => (Array.isArray(x) ? x.map(sorted) : x && typeof x === 'object'
  ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, sorted(x[k])])) : x);
let failed = 0;
for (const name of readdirSync(dir).filter((n) => n.endsWith('.bin')).sort()) {
  const b = readFileSync(join(dir, name)), buf = b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
  const got = JSON.stringify(sorted(readPicture(buf, ids)));
  const want = JSON.stringify(sorted(JSON.parse(readFileSync(join(dir, name.replace('.bin', '.json')), 'utf8'))));
  if (got !== want) {
    failed++;
    const at = [...got].findIndex((c, i) => c !== want[i]);
    console.error(`FAIL ${name}: from ${at}\n  binary ${got.slice(Math.max(0, at - 80), at + 80)}\n  json   ${want.slice(Math.max(0, at - 80), at + 80)}`);
  }
}
process.exitCode = failed ? 1 : 0;
