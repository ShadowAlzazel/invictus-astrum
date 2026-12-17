// The map's folding of near marks (web/src/lib/clusters.js): the grid's groups are those of
// comparing every pair, mark for mark and in the same order.
import { clusters } from '../src/lib/clusters.js';
const assert = (c, m) => { if (!c) { console.error('FAIL', m); process.exitCode = 1; } };

function everyPair(blobs, r, apart = null) {
  const near = (a, b) => Math.hypot(a.s.x - b.s.x, a.s.y - b.s.y) < r && (!apart || apart(a, b));
  const seen = new Set(), out = [];
  for (const b of blobs) {
    if (seen.has(b)) continue;
    const group = [b], queue = [b];
    seen.add(b);
    while (queue.length) {
      const x = queue.pop();
      for (const y of blobs) if (!seen.has(y) && near(x, y)) { seen.add(y); group.push(y); queue.push(y); }
    }
    out.push(group);
  }
  return out;
}

let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const marks = (n, w) => Array.from({ length: n }, (_, i) => ({ id: i, s: { x: rand() * w - w / 4, y: rand() * w - w / 4 } }));
const same = (a, b) => JSON.stringify(a.map((g) => g.map((x) => x.id))) === JSON.stringify(b.map((g) => g.map((x) => x.id)));

for (const [n, w] of [[1000, 1500], [1000, 300], [200, 4000], [0, 100], [1, 100]])
  for (const r of [6, 24, 60, 200]) {
    const bs = marks(n, w);
    assert(same(clusters(bs, r), everyPair(bs, r)), `${n} marks over ${w} px at r ${r}`);
    const apart = (a, b) => (a.id + b.id) % 3 !== 0;
    assert(same(clusters(bs, r, apart), everyPair(bs, r, apart)), `${n} marks over ${w} px at r ${r}, kept apart by a rule`);
  }
const line = Array.from({ length: 50 }, (_, i) => ({ id: i, s: { x: 24 * i, y: -24 * i / 2 } }));
const step = Math.hypot(24, 12);
assert(same(clusters(line, step), everyPair(line, step)) && clusters(line, step).length === 50, 'marks exactly r apart stay apart');
assert(clusters(line, step + 1e-9).length === 1, 'just within r: one chain');
assert(same(clusters(marks(30, 50), 0), everyPair(marks(30, 50), 0)), 'r of nothing: each alone');

const many = marks(3000, 1500), time = (f) => { const t = performance.now(); for (let i = 0; i < 5; i++) f(); return (performance.now() - t) / 5; };
console.log(`3,000 marks at r 24: every pair ${time(() => everyPair(many, 24)).toFixed(1)} ms, the grid ${time(() => clusters(many, 24)).toFixed(1)} ms`);
