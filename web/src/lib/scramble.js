// The menus' title decrypted (docs/UI.md, stage 5); the rest of the motion is CSS (.rise in app.css).

export const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const GLYPHS = '▚▞▙▟◢◣◤◥#/\\<>0123456789ABCDEFXZ';

/** Its text decrypted once, left to right, as it mounts. */
export function scramble(node, { delay = 0 } = {}) {
  const text = node.textContent ?? '';
  if (reducedMotion()) return {};
  let raf = 0;
  const start = performance.now() + delay, dur = 420 + text.length * 32;
  const tick = (now) => {
    const f = Math.max(0, Math.min(1, (now - start) / dur)), solved = Math.floor(f * text.length);
    let out = text.slice(0, solved);
    for (let i = solved; i < text.length; i++) out += text[i] === ' ' ? ' ' : GLYPHS[(Math.random() * GLYPHS.length) | 0];
    node.textContent = out;
    if (f < 1) raf = requestAnimationFrame(tick);
    else node.textContent = text;
  };
  raf = requestAnimationFrame(tick);
  return { destroy() { cancelAnimationFrame(raf); node.textContent = text; } };
}
