<!-- The aurora behind the menus (docs/UI.md): drifting light, a fine grid, grain; never over the map. -->
<div class="backdrop" aria-hidden="true">
  <div class="blob b1"></div>
  <div class="blob b2"></div>
  <div class="blob b3"></div>
  <div class="grid"></div>
  <div class="grain"></div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; z-index: 1; overflow: hidden; pointer-events: none; }
  .blob { position: absolute; border-radius: 50%; filter: blur(90px); opacity: 0.16; will-change: transform; }
  .b1 { width: 52vmax; height: 52vmax; left: 8vw; top: -18vmax;
        background: radial-gradient(circle, color-mix(in srgb, var(--violet) 55%, transparent), transparent 65%);
        animation: drift1 38s ease-in-out infinite alternate; }
  .b2 { width: 44vmax; height: 44vmax; right: -14vmax; top: 22vh;
        background: radial-gradient(circle, color-mix(in srgb, var(--fuchsia) 42%, transparent), transparent 65%);
        animation: drift2 46s ease-in-out infinite alternate; }
  .b3 { width: 40vmax; height: 40vmax; left: 26vw; bottom: -22vmax;
        background: radial-gradient(circle, color-mix(in srgb, var(--pink) 30%, transparent), transparent 65%);
        animation: drift3 52s ease-in-out infinite alternate; }
  @keyframes drift1 { to { transform: translate(18vw, 14vh) scale(1.15); } }
  @keyframes drift2 { to { transform: translate(-22vw, -12vh) scale(0.9); } }
  @keyframes drift3 { to { transform: translate(14vw, -18vh) scale(1.1); } }
  .grid { position: absolute; inset: 0; background-size: 64px 64px;
          background-image: linear-gradient(color-mix(in srgb, var(--violet) 4%, transparent) 1px, transparent 1px),
                            linear-gradient(90deg, color-mix(in srgb, var(--violet) 4%, transparent) 1px, transparent 1px);
          mask-image: radial-gradient(ellipse 80% 70% at 50% 40%, black 30%, transparent 100%); }
  .grain { position: absolute; inset: -50%; opacity: 0.05;
           background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' stitchTiles='stitch'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>"); }
  @media (prefers-reduced-motion: reduce) { .blob { animation: none; } }
</style>
