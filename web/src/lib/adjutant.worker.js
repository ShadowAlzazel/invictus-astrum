// The adjutant's worker: every picture as the map received it, read here, off the map's thread.
import { Officer, config } from './adjutant.js';
import { readPicture } from './picture.js';

const SPEAK_S = 0.5;
let officer = null, due = 0;

onmessage = ({ data: m }) => {
  if (m.kind === 'start') { officer = new Officer(m.cfg, m.context); return; }
  if (!officer) return;
  if (m.kind === 'cfg') { officer.cfg = config(m.cfg); return; }
  if (m.kind === 'bullseye') { officer.bullseye(m.bullseye); return; }
  if (m.kind === 'picture') {
    const s = typeof m.data === 'string' ? JSON.parse(m.data) : readPicture(m.data, { ...m.ids });
    if (s.error) return;
    officer.feed(s);
    const now = Date.now() / 1000;
    if (now < due) return;
    due = now + SPEAK_S;
    const calls = officer.calls(now);
    postMessage({ kind: 'calls', calls, estimates: officer.cfg.estimate_alpha > 0 ? officer.estimates() : null });
  }
};
