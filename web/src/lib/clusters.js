// Marks nearer than r px on screen joined into groups, each a chain of near pairs: found through a
// grid of r-sized cells, so a mark is measured only against the 3 × 3 cells around it.
// The groups, and the order of the marks in each, are those of comparing every pair.

export function clusters(blobs, r, apart = null) {
  const near = (a, b) => Math.hypot(a.s.x - b.s.x, a.s.y - b.s.y) < r && (!apart || apart(a, b));
  const cellOf = (b) => [Math.floor(b.s.x / r), Math.floor(b.s.y / r)];
  const cells = new Map();
  blobs.forEach((b, i) => {
    const [cx, cy] = cellOf(b), k = `${cx},${cy}`;
    if (!cells.has(k)) cells.set(k, []);
    cells.get(k).push(i);
  });
  const around = (b) => {
    const [cx, cy] = cellOf(b), out = [];
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) out.push(...(cells.get(`${cx + dx},${cy + dy}`) ?? []));
    return out.sort((i, j) => i - j);
  };
  const seen = new Uint8Array(blobs.length), out = [];
  blobs.forEach((b, i) => {
    if (seen[i]) return;
    const group = [b], queue = [b];
    seen[i] = 1;
    while (queue.length) {
      const x = queue.pop();
      for (const j of around(x)) if (!seen[j] && near(x, blobs[j])) { seen[j] = 1; group.push(blobs[j]); queue.push(blobs[j]); }
    }
    out.push(group);
  });
  return out;
}
