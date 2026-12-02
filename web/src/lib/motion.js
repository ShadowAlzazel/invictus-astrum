// How fast the map's frames move, off its own pictures (nothing asked of the server).
export class Motion {
  constructor() { this.last = null; this.v = {}; }
  feed(s) {
    const was = this.last;
    if (!s.bullseyes) return;
    if (was && s.t > was.t + 1e-6) {
      for (const [bid, b] of Object.entries(s.bullseyes ?? {})) {
        const o = was.origins[bid];
        if (o) this.v[bid] = [0, 1, 2].map((k) => (b.origin[k] - o[k]) / (s.t - was.t));
      }
    }
    if (!was || s.t > was.t + 1e-6 || s.t < was.t - 1e-6) {
      this.last = { t: s.t, origins: Object.fromEntries(Object.entries(s.bullseyes ?? {}).map(([k, b]) => [k, b.origin])) };
    }
  }
  of(bid) { return this.v[bid] ?? [0, 0, 0]; }      // km/s
}
