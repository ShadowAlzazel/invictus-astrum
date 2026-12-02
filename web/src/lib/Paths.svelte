<script>
  // Free paths: where the side's free ships go with no drive lit, as the map can tell from its own
  // picture.
  import { onMount, onDestroy } from 'svelte';
  import { rgba, text } from './symbols.js';
  import { G, add, conic, dominant, len, onto, scale, sub, ballisticAim, ballisticAt } from './kepler.js';
  import { G0, groupOf } from './orders.js';

  export let map = null;
  export let style = null;
  export let on = true;                 // [layers] paths
  export let estimates = true;          // [layers] path_estimates
  export let contacts = [];
  export let chosen = null;             // the unit (or group) selected: its ships' estimates are drawn
  export let ordering = null;           // an order being aimed (Orders), and where it is aimed: aim()
  export let aim = () => null;
  export let motion = null;             // motion.js: how fast each bullseye's origin moves

  const N = 96, REDO_MS = 500, ARC = 8, PAD = 32;
  const NOTCH = [[60, '1m'], [600, '10m'], [3600, '1h'], [86400, '1d'], [604800, '1w']], WEEK = 604800, M = 80;
  let canvas, ctx, unhook, W = 0, H = 0;
  const kept = new Map();               // ship (k: as K would give) -> { at, body, pts: Float64Array, closed }
  let scr = new Float32Array(2 * (N + 1));
  const line = new Float64Array(3 * (M + 1)), dots = new Float64Array(3 * NOTCH.length);
  let dotScr = new Float32Array(2 * NOTCH.length);

  $: byId = Object.fromEntries(contacts.map((c) => [c.id, c]));
  $: under = subtree(chosen, byId);
  function subtree(unit, byId) {
    const out = new Set(), walk = (u) => { out.add(u); (byId[u]?.children ?? []).forEach(walk); };
    groupOf(unit).forEach(walk);
    return out;
  }

  const dominantAt = (p) => dominant(map.def.bodies, map.bodies, map.state.bodies, p);
  // how far round a conic about her at p, rn from its body, to draw: all of it (null), unless the
  // view about her is far smaller than it; then ARC views of it either way (rad)
  function halfAt(p, rn) {
    const perKm = map.pxRadius(p, 1), half = perKm > 0 ? (ARC * W) / (perKm * rn) : Infinity;
    return half < Math.PI / 4 ? half : null;
  }
  const sameHalf = (a, b) => (a == null ? b == null : b != null && a / b < 2 && b / a < 2);
  function goingFree(p, v) {
    const st = map.state, b = dominantAt(p), bp = b && st.bodies[b.id], bv = b && st.bodies_kms?.[b.id];
    if (!bp || !bv || !(b.mass_kg > 0)) return null;
    const r = sub(p, bp), mu = G * b.mass_kg, half = halfAt(p, len(r));
    const path = b.kind !== 'star' ? onto(r, mu, N, half) : conic(r, sub(v, bv), mu, Math.max(3 * len(r), 1), N, half);
    return path && { body: b.id, half, rn: len(r), ...path };
  }

  function pathOf(id, s, k) {
    const st = map.state, p = st.contacts?.[id];
    if (!p) return null;
    if (k) return goingFree(p, s.velocity_kms);
    const b = s.orbit_of ? map.bodies[s.orbit_of] : dominantAt(p), bp = b && st.bodies[b.id], bv = b && st.bodies_kms?.[b.id];
    if (!bp || !bv || !(b.mass_kg > 0)) return null;
    const r = sub(p, bp), half = halfAt(p, len(r));
    const path = conic(r, sub(s.velocity_kms, bv), G * b.mass_kg, Math.max(3 * len(r), b.zones?.soi_km ?? 0), N, half);
    return path && { body: b.id, half, rn: len(r), ...path };
  }

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  function stroke(path, origin, color, dash) {
    const n = path.pts.length / 3;
    if (scr.length < 2 * n) scr = new Float32Array(2 * n);
    map.projectMany(origin, path.pts, scr);
    ctx.strokeStyle = color; ctx.setLineDash(dash);
    ctx.beginPath();
    let pen = false;
    for (let k = 1; k < n; k++) {
      const x0 = scr[2 * k - 2], y0 = scr[2 * k - 1], x1 = scr[2 * k], y1 = scr[2 * k + 1];
      if (x0 !== x0 || x1 !== x1 || !clip(x0, y0, x1, y1)) { pen = false; continue; }   // (NaN: behind the camera)
      const dx = x1 - x0, dy = y1 - y0;
      if (!pen || lo > 0) ctx.moveTo(x0 + lo * dx, y0 + lo * dy);
      ctx.lineTo(x0 + hi * dx, y0 + hi * dy);
      pen = hi === 1;
    }
    ctx.stroke();
  }
  // the part of a segment on the screen (PAD px round it), along it from lo to hi (Liang–Barsky)
  let lo = 0, hi = 1;
  function clip(x0, y0, x1, y1) {
    lo = 0; hi = 1;
    return edge(x0 - x1, x0 + PAD) && edge(x1 - x0, W + PAD - x0) && edge(y0 - y1, y0 + PAD) && edge(y1 - y0, H + PAD - y0);
  }
  function edge(p, q) {
    if (p === 0) return q >= 0;
    const r = q / p;
    if (p < 0) { if (r > hi) return false; if (r > lo) lo = r; } else { if (r < lo) return false; if (r < hi) hi = r; }
    return true;
  }
  function ballistic(a, color) {
    const st = map.state, ships = ordering.ships.filter((id) => st.contacts?.[id] && st.ships?.[id]?.velocity_kms);
    if (!ships.length || !(ordering.g > 0)) return;
    const mean = (f) => [0, 1, 2].map((k) => ships.reduce((x, id) => x + f(id)[k], 0) / ships.length);
    const r0 = mean((id) => st.contacts[id]), v0 = mean((id) => st.ships[id].velocity_kms), acc = ordering.g * G0;
    const bv = (id) => st.bodies_kms?.[id] ?? [0, 0, 0];
    let P;
    if (a.kind === 'body') {
      const b = map.bodies[a.id], B0 = st.bodies[a.id], stand = Math.max(3 * (b?.radius_km ?? 0), 1000);
      P = (T) => {
        const Bt = add(B0, scale(bv(a.id), T)), d = sub(Bt, r0), across = [-d[1], d[0], 0], n = len(across);
        return n < 1e-3 ? add(Bt, [stand, 0, 0]) : add(Bt, scale(across, stand / n));
      };
    } else if (a.kind === 'contact') {
      const p = st.contacts[a.id], v = st.ships?.[a.id]?.velocity_kms ?? [0, 0, 0];
      P = (T) => add(p, scale(v, T));
    } else {
      const vb = motion?.of(a.target?.bullseye) ?? [0, 0, 0];
      P = (T) => add(a.to, scale(vb, T));
    }
    const aim = ballisticAim(r0, v0, acc, P);
    const endAt = ballisticAt(r0, v0, acc, aim, aim.tb, null), b = dominantAt(endAt), B = b && st.bodies[b.id];
    const body = B && b.mass_kg > 0 ? { mu: G * b.mass_kg, v: bv(b.id), at: (t) => add(B, scale(bv(b.id), t)) } : null;
    const span = Math.max(WEEK, 1.2 * aim.T);
    for (let k = 0; k <= M; k++) {
      const t = span * (k / M) ** 3, p = ballisticAt(r0, v0, acc, aim, t, body);
      for (let i = 0; i < 3; i++) line[3 * k + i] = p[i] - r0[i];
    }
    NOTCH.forEach(([t], k) => { const p = ballisticAt(r0, v0, acc, aim, t, body); for (let i = 0; i < 3; i++) dots[3 * k + i] = p[i] - r0[i]; });
    stroke({ pts: line }, r0, color, [1, 4]);
    map.projectMany(r0, dots, dotScr);
    ctx.setLineDash([]); ctx.strokeStyle = color;
    NOTCH.forEach(([, label], k) => {
      const x = dotScr[2 * k], y = dotScr[2 * k + 1];
      if (x !== x) return;
      ctx.beginPath(); ctx.moveTo(x - 4, y - 4); ctx.lineTo(x + 4, y + 4); ctx.moveTo(x - 4, y + 4); ctx.lineTo(x + 4, y - 4); ctx.stroke();
      text(ctx, label, x + 6, y - 6, color, 10);
    });
  }
  function draw(now) {
    ctx.clearRect(0, 0, W, H);
    const st = map?.state;
    if (!st || !map.def || !style || (!on && !estimates)) return;
    const marked = new Map();
    for (const m of map.marks ?? []) for (const id of m.group ?? [m.id]) marked.set(id, m.id);
    const friend = rgba((style.affiliation.friend ?? style.affiliation.unknown).color, 0.28);
    const friendOn = rgba((style.affiliation.friend ?? style.affiliation.unknown).color, 0.75), fuchsia = rgba(style.palette.fuchsia, 0.8);
    ctx.lineWidth = 1;
    const drawn = new Set();
    for (const c of contacts) {
      const s = st.ships?.[c.id];
      if (!s || s.propellant_share == null || !s.velocity_kms) continue;
      const free = s.mode === 'orbit' || (s.mode === 'free' && !s.goal && !s.burning);
      const k = !free && s.mode === 'station' && under.has(c.id) && estimates && !ordering;
      if (free ? !on : !k) continue;
      let as = c.id;
      while (as && !marked.has(as)) as = byId[as]?.parent;
      const key = `${k ? 'k' : ''}${marked.get(as) ?? c.id}`;
      if (drawn.has(key)) continue;
      drawn.add(key);
      const tag = `${k ? 'k' : ''}${c.id}`;
      let path = kept.get(tag);
      if (!path || now - path.at > REDO_MS || path.mode !== s.mode || !sameHalf(path.half, halfAt(st.contacts[c.id] ?? [0, 0, 0], path.rn))) {
        path = pathOf(c.id, s, k);
        if (!path) { kept.delete(tag); continue; }
        path.at = now; path.mode = s.mode;
        kept.set(tag, path);
      }
      const o = map.position({ kind: 'body', id: path.body });
      if (o) stroke(path, o, k ? fuchsia : under.has(c.id) ? friendOn : friend, k ? [1, 4] : [3, 4]);
    }
    if (kept.size > 4 * contacts.length) kept.clear();
    const pass = ordering?.mode === 'attack' && ordering.then === 'pass';
    const a = estimates && ordering && ((ordering.mode === 'move' && ordering.then !== 'station') || pass) ? aim() : null;
    if (a && ordering.then === 'free') {
      let path = null;
      const b = a.kind === 'body' && map.bodies[a.id];
      if (b && b.mass_kg > 0 && a.standoff > 0) {
        const d = sub(a.from, a.to);
        const rel = scale(d, a.standoff / len(d));
        path = { body: b.id, ...onto(rel, G * b.mass_kg, N, halfAt(add(a.to, rel), a.standoff)) };
      } else if (a.kind === 'point') {
        path = goingFree(a.to, motion?.of(a.target?.bullseye) ?? [0, 0, 0]);
      }
      const o = path?.pts && (a.kind === 'body' ? a.to : map.position({ kind: 'body', id: path.body }));
      if (o) stroke(path, o, fuchsia, [1, 4]);
    } else if (a && (ordering.then === 'ballistic' || pass)) {
      ballistic(a, fuchsia);
    }
    ctx.setLineDash([]);
  }
  onMount(() => { ctx = canvas.getContext('2d'); resize(); window.addEventListener('resize', resize); });
  $: if (map && ctx && !unhook) unhook = map.onFrame(draw);
  onDestroy(() => { unhook?.(); window.removeEventListener('resize', resize); });
</script>

<canvas bind:this={canvas} aria-hidden="true"></canvas>

<style>
  canvas { position: fixed; inset: 0; width: 100vw; height: 100vh; pointer-events: none; z-index: 17; }
</style>
