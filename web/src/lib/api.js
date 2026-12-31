// Talks to the server. The server computes; this file only fetches.
import { readPicture } from './picture.js';
async function get(path, params) {
  const q = params ? '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v != null)) : '';
  const r = await fetch(`/api${path}${q}`);
  if (!r.ok) throw new Error(`${r.status} ${path}`);
  return r.json();
}

export const api = {
  meta: (view) => get('/meta', view ? { view } : undefined),
  levels: () => get('/levels'),
  me: () => get('/me'),
  fleets: () => get('/fleets'),
  fleet: (id) => get(`/fleets/${encodeURIComponent(id)}`),
  saveFleet: (id, units) => send('PUT', `/fleets/${encodeURIComponent(id)}`, { units }),

  signIn: (name, password) => post('/signin', { name, password }),
  signOut: () => post('/signout', {}),
  guest: () => post('/guest', {}),
  level: (id, req) => post(`/level/${encodeURIComponent(id)}`, req),
  status: () => get('/status'),
  system: (id) => get(`/system/${encodeURIComponent(id)}`),
  orbits: (id, t) => get(`/system/${encodeURIComponent(id)}/orbits`, { t }),
  probe: (id, p, t, player, bullseye) => get(`/system/${encodeURIComponent(id)}/probe`, { x: p[0], y: p[1], z: p[2], t, player, bullseye }),
  display: () => get('/display'),
  saveSettings: (values) => post('/display/settings', values),
  ships: () => get('/ships'),
  ship: (id) => get(`/ships/${encodeURIComponent(id)}`),
  gunnery: (id, q) => get(`/ships/${encodeURIComponent(id)}/gunnery`, q),
  order: (o) => giveOrder(o),
  withdrawOrder: (scenario, id, view, player) => send('DELETE', `/order/${encodeURIComponent(scenario)}/${encodeURIComponent(id)}?${new URLSearchParams(Object.entries({ view, player }).filter(([, v]) => v != null))}`),
  dismissTrack: (scenario, id, view, player) => send('DELETE', `/track/${encodeURIComponent(scenario)}/${encodeURIComponent(id)}?${new URLSearchParams(Object.entries({ view, player }).filter(([, v]) => v != null))}`),
  makeBullseye: (b) => post('/bullseyes', b),
  dropBullseye: (player, id) => send('DELETE', `/bullseyes/${encodeURIComponent(player)}/${encodeURIComponent(id)}`),
  profiles: (player) => get('/profiles', { player }),
  saveProfile: (p) => post('/profiles', p),
  dropProfile: (player, id) => send('DELETE', `/profiles/${encodeURIComponent(player)}/${encodeURIComponent(id)}`),
  engagement: (scenario, unit, q) => get(`/engagement/${encodeURIComponent(scenario)}/${encodeURIComponent(unit)}`, q),
  workshop: {
    schema: () => get('/workshop/schema'),
    source: (id) => get(`/workshop/source/${encodeURIComponent(id)}`),
    check: (doc) => post('/workshop/check', doc),
    save: (doc, overwrite = false) => post(`/workshop/save?overwrite=${overwrite}`, doc),
  },
};

export class Rejected extends Error {}

let orders = 0;
const orderId = () => `${Date.now().toString(36)}-${(++orders).toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
async function giveOrder(o) {
  const body = { ...o, id: orderId() };
  try { return await post('/order', body); }
  catch (err) { if (err instanceof Rejected) throw err; return post('/order', body); }
}

async function post(path, body) { return send('POST', path, body); }

async function send(method, path, body) {
  const r = await fetch(`/api${path}`, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Rejected(data.detail ?? `${r.status} ${path}`);
  return data;
}

// One request in flight at a time.
export class StateStream {
  constructor(onstate, autoOpen = true) {
    this.onstate = onstate;
    this.want = null;
    this.asking = null;
    this.watching = null;
    this.busy = false;
    this.closed = !autoOpen;
    this.rtt = 0;                    // a picture's round trip, seconds (smoothed)
    this.tap = null;                 // (data, ids): another reader of every picture as it came (the adjutant)
    this.ids = {};                   // a binary picture's ids, as last sent (picture.js)
    this.ws = null;
    this._backoff = 500;
    if (autoOpen) this._open();
  }
  open() {
    if (this.ws && (this.ws.readyState === 0 || this.ws.readyState === 1)) return;
    this.closed = false;
    this._backoff = 500;
    this._open();
  }
  _open() {
    if (this.closed) return;
    clearTimeout(this._retry);
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = (this.ws = new WebSocket(`${proto}://${location.host}/ws`));
    ws.binaryType = 'arraybuffer';
    this.ids = {};
    ws.onopen = () => {
      if (this.ws !== ws) return;
      this._backoff = 500;
      if (this.watching) ws.send(this.watching);
      this._send();
    };
    ws.onmessage = (e) => {
      if (this.ws !== ws) return;
      if (this.busy) {
        const dt = (performance.now() - this._sent) / 1000;
        this.rtt = this.rtt ? 0.8 * this.rtt + 0.2 * dt : dt;
      }
      this.busy = false;
      const s = typeof e.data === 'string' ? JSON.parse(e.data) : readPicture(e.data, this.ids);
      this.tap?.(e.data, this.ids); this.onstate(s); this._send();
    };
    ws.onclose = (e) => {
      if (this.ws !== ws) return;
      this.busy = false;
      clearTimeout(this._later);
      if (this.closed || e.code === 4401 || e.code === 4403) return;
      const wait = this._backoff;
      this._backoff = Math.min(this._backoff * 2, 8000);
      this._retry = setTimeout(() => this._open(), wait);
    };
  }
  close() {
    this.closed = true;
    clearTimeout(this._retry);
    clearTimeout(this._later);
    this.busy = false;
    this.want = null;
    this.asking = null;
    this.watching = null;
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.close();
      this.ws = null;
    }
  }
  reopen() {
    clearTimeout(this._retry);
    clearTimeout(this._later);
    this.closed = false;
    this.busy = false;
    this.asking = null;
    this.watching = null;
    this._backoff = 500;
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.close();
      this.ws = null;
    }
    this._open();
  }
  request(req) {
    this.watching = null;
    this.asking = null;
    clearTimeout(this._later);
    this.want = req;
    this._send();
  }
  // a level's pictures, asked for ([server] pictures = "ask"): asked again the moment each lands,
  // at most 60 a second, however fast the map draws (the server says the moment: its clock's)
  ask(req) { this.watching = null; this.asking = req; this._send(); }
  // a level's pictures: asked for once (again only when what is asked changes), then sent by the
  // server some 20 times a second, unasked
  watch(req) {
    const text = JSON.stringify({ ...req, binary: true });
    if (text === this.watching) return;
    this.watching = text;
    this.want = null;
    this.asking = null;
    clearTimeout(this._later);
    if (this.ws?.readyState === 1) this.ws.send(text);
  }
  _send() {
    const want = this.want ?? this.asking;
    if (this.busy || !want || this.ws?.readyState !== 1) return;
    const wait = (this._sent ?? 0) + 1000 / 60 - performance.now();
    if (this.asking && wait > 0) { clearTimeout(this._later); this._later = setTimeout(() => this._send(), wait); return; }
    this.busy = true;
    this._sent = performance.now();
    this.ws.send(JSON.stringify({ ...want, binary: true }));
    this.want = null;
  }
}
