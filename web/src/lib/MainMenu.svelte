<script>
  // The landing page: one place to choose what to do, so no screen carries another's controls.
  import { scramble } from './scramble.js';
  export let onchoose = () => {};
  export let counts = { levels: 0, systems: 0, ships: 0 };
  export let group = null;              // the menu open within this one (its id), else the top
  export let guest = false;             // a guest's menu: the preview, and what may be looked at
  export let preview = null;

  const ITEMS = [
    { id: 'play', title: 'Simulation', text: 'Choose a level and start its clock.' },
    { id: 'build', title: 'System workshop', text: 'Build or copy a stellar system; each one saved is a level.' },
    { id: 'command', title: 'Fleet command', items: [
      { id: 'fleets', title: 'Fleets', text: 'Each fleet by class, and its order of battle.' },
      { id: 'ships', title: 'Ship registry', text: 'Particulars, batteries, reaches by crew.' },
      { id: 'profiles', title: 'Combat profiles', text: 'Each profile as the MINERVA it makes.' },
      { id: 'shipyard', title: 'Ship builder', text: 'Design ship classes.', soon: true },
    ] },
    { id: 'settings', title: 'Settings', text: 'Sizes, folding, what a selection shows.' },
  ];
  const line = (it) => it.text ?? it.items.map((x) => x.title).join(' · ');
  $: items = guest ? [{ id: 'play', title: preview?.name ?? 'Preview', text: preview?.notes ?? '' },
                      ...ITEMS.filter((it) => !['play', 'build'].includes(it.id))] : ITEMS;
  $: open = items.find((it) => it.id === group && it.items);
  $: shown = open ? open.items : items;
  function pick(it) {
    if (it.soon) return;
    if (it.items) group = it.id;
    else onchoose(it.id);
  }
  function key(e) {
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
    if (open && (e.key === 'Escape' || e.key === 'Backspace')) { group = null; return; }
    const i = Number(e.key) - 1;
    if (shown[i]) pick(shown[i]);
  }
</script>

<svelte:window on:keydown={key} />

<main class="glass framed rise" data-ui>
  <p class="strip"><b>//</b>ARCVS Void Command<span>{counts.levels} levels · {counts.systems} systems · {counts.ships} classes</span></p>
  <h1><span use:scramble>INVICTUS</span> <b use:scramble={{ delay: 120 }}>ASTRUM</b></h1>
  {#if open}<p class="crumb"><button on:click={() => (group = null)} title="Back (Esc)">◂</button> {open.title}</p>{/if}
  <nav>
    {#each shown as it, i (it.id)}
      <button class="rise" style="--delay:{120 + i * 60}ms" class:soon={it.soon} disabled={it.soon} on:click={() => pick(it)}>
        <span class="k">{i + 1}</span>
        <span class="t">{it.title}{#if it.items}<i class="more">▸</i>{/if}{#if it.soon}<i>next</i>{/if}</span>
        <span class="d">{line(it)}</span>
      </button>
    {/each}
  </nav>
</main>

<style>
  main {
    position: fixed; top: 50%; left: 6vw; transform: translateY(-50%); width: min(520px, 88vw); z-index: 25;
    padding: 24px 28px 18px; }
  h1 { font-family: var(--display); font-weight: 400; letter-spacing: 0.14em; font-size: 34px; margin: 6px 0 18px; color: var(--dim); }
  h1 b { color: var(--ink); font-weight: 600; }
  nav { display: grid; gap: 2px; }
  button { display: grid; grid-template-columns: 2em 1fr; gap: 2px 10px; background: none; border: 0; text-align: left;
           padding: 8px 10px 8px 8px; align-items: baseline; border-left: 1px solid transparent; color: var(--ink); font: inherit; }
  button:hover:not(:disabled) { border-left-color: var(--fuchsia); background: color-mix(in srgb, var(--violet) 8%, transparent); }
  .k { grid-row: span 2; align-self: start; margin-top: 5px; width: 1.6em; text-align: center; font-size: 10px; color: var(--ink-2);
       border: 1px solid var(--line-strong); border-radius: 2px; line-height: 1.6; }
  button:hover:not(:disabled) .k { color: var(--fuchsia); border-color: var(--fuchsia); }
  .t { font-family: var(--display); font-size: 20px; }
  .t i { font-style: normal; font-size: 10px; color: var(--fuchsia); margin-left: 10px; letter-spacing: 0.1em; vertical-align: middle; }
  .d { color: var(--dim); font-size: 12px; }
  .soon { opacity: 0.5; }
  .t i.more { color: var(--violet); filter: brightness(1.5); }
  .crumb { margin: -14px 0 12px; font-family: var(--mono); letter-spacing: 0.14em; text-transform: uppercase; font-size: 13px; color: var(--fuchsia); }
  .crumb button { display: inline; padding: 0 6px 0 0; color: var(--violet); filter: brightness(1.5); font-size: 15px; }
</style>
