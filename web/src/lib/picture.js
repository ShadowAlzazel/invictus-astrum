// A binary picture (astrum/encode.py pack) read back into the shape its JSON has: its head, then
// the contacts' places and the ships' figures from their columns. The ids come only when they
// change, so each reader keeps the last it was sent (ids).
const TYPED = { f4: Float32Array, f8: Float64Array, i4: Int32Array, u1: Uint8Array };
const said = (x) => (Number.isFinite(x) ? Number(x.toPrecision(6)) : null);   // the six figures the server sends

export function readPicture(buf, ids = {}) {
  const size = new DataView(buf).getUint32(0, true);
  const s = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, size)));
  const col = {}, wide = {};
  let at = 4 + size;
  for (const [k, type, rows, w = 1] of s.blocks) {
    const T = TYPED[type];
    at = Math.ceil(at / 8) * 8;
    col[k] = new T(buf, at, rows * w);
    wide[k] = w;
    at += rows * w * T.BYTES_PER_ELEMENT;
  }
  delete s.blocks;
  if (s.contact_ids) ids.contacts = s.contact_ids;
  if (s.ship_ids) ids.ships = s.ship_ids;
  delete s.contact_ids; delete s.ship_ids;
  s.contacts = {};
  const km = col.contacts;
  (ids.contacts ?? []).forEach((id, i) => { s.contacts[id] = [km[3 * i], km[3 * i + 1], km[3 * i + 2]]; });
  for (const k of Object.keys(col)) {
    if (k[0] !== '@') continue;
    const name = k.slice(1), rows = col[k], v = col[name], w = wide[name];
    const [within, key] = name.startsWith('goal.') ? ['goal', name.slice(5)] : [null, name];
    const read = v instanceof Uint8Array ? (x) => x === 1 : v instanceof Float64Array ? (x) => (Number.isFinite(x) ? x : null) : said;
    rows.forEach((row, j) => {
      const ship = (s.ships[ids.ships[row]] ??= {}), into = within ? (ship[within] ??= {}) : ship;
      let x = w === 1 ? read(v[j]) : Array.from(v.subarray(w * j, w * j + w), read);
      if (key === 'dir' && x.includes(null)) x = null;          // a heading is all or nothing
      into[key] = x;
    });
  }
  return s;
}
