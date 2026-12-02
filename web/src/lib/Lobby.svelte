<script>
  // Play, signed in: the lobbies (astrum/lobby.py), as the server pushes them.
  import { nextTick, stepWarp, tickLabel, utcOf, warpLabel } from './clock.js';

  export let you = null;
  export let lobbies = [];
  export let levels = [];
  export let current = null;           // the level chosen in the list (out of a lobby)
  export let note = '';                // why the map came back here, or what the server said no to
  export let onpreview = () => {};     // (level)
  export let onenter = () => {};       // take the map: your lobby's level, running
  export let onact = () => {};         // (msg): a lobby action
  export let switches = {};            // the picture's switches (astrum/switches.py): { key: { short, label, default, ... } }
  export let ruling = {};              // the lobby's rules (astrum/lobby.py RULES): { key: { short, label, default } }
  export let onsignout = () => {};
  export let onback = () => {};

  let sure = null;                     // restart or stop asked once: a second click does it
  const ask = (what) => { if (sure !== what) { sure = what; return; } sure = null; onact({ do: what }); };
  $: mine = lobbies.find((lb) => lb.members.some((m) => m.user === you)) ?? null;
  $: level = mine ? levels.find((l) => l.id === mine.level) : null;
  $: host = mine?.host === you;
  $: side = mine?.members.find((m) => m.user === you)?.side ?? null;
  $: running = !!level?.clock;
  $: rules = mine?.rules ?? {};
  $: timer = host || rules.anyone_speed;
  $: fixed = running && !host && !rules.switch_sides && !!side;
  $: takenBy = (s) => (!rules.shared_sides && mine?.members.find((m) => m.side === s && m.user !== you)?.user) || null;
  $: lobbyOf = (lid) => lobbies.find((lb) => lb.level === lid);
  $: games = levels.filter((l) => !l.own);
  $: alone = levels.filter((l) => l.own);
  $: order = [...games, ...alone];
  const nameOf = (lid) => levels.find((l) => l.id === lid)?.name ?? lid;
  const sideName = (l, s) => l?.sides.find((x) => x.id === s)?.label ?? 'no side chosen';
  const held = (l) => (l.own ? 'the system alone'
    : l.systems.map((s) => (s.scenario_name && s.scenario_name.toLowerCase() !== l.name.toLowerCase()
      ? `${s.name} · ${s.scenario_name}` : s.name)).join(' / '));
  const stands = (l, warp = true) => !l?.clock ? `from ${l.start_utc.slice(0, 16).replace('T', ' ')} UTC · ${warpLabel(l.warp)}`
    : `${l.clock.paused ? 'paused' : warp ? `running · ${warpLabel(l.clock.warp)}` : 'running'} · ${utcOf(l.clock.t)}`;
  const flags = (o) => Object.entries(o).filter(([, s]) => typeof s.default === 'boolean');
  function key(e) {
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
    if (e.key === 'Escape') { onback(); return; }
    if (mine) { if (e.key === 'Enter' && running) onenter(); return; }
    const i = order.findIndex((l) => l.id === current);
    if (e.key === 'ArrowDown' && order.length) { e.preventDefault(); onpreview(order[(i + 1) % order.length].id); }
    if (e.key === 'ArrowUp' && order.length) { e.preventDefault(); onpreview(order[(i - 1 + order.length) % order.length].id); }
    if (e.key === 'Enter' && current) choose(current);
  }
  function choose(lid) { const lb = lobbyOf(lid); onact(lb ? { do: 'join', lobby: lb.id } : { do: 'make', level: lid }); }
</script>

<svelte:window on:keydown={key} />

<aside class="glass framed menu-rail rise" data-ui>
<div class="scroll">
  <p class="strip"><button on:click={onback} title="Esc">◂ Menu</button><b>//</b>{mine ? 'Lobby' : 'Play'}
    <span>{you} · <button on:click={onsignout}>sign out</button></span></p>
  {#if note}<p class="note">{note}</p>{/if}

  {#if mine && level}
    {#if host && !running}
      <select class="title" value={level.id} on:change={(e) => onact({ do: 'level', level: e.target.value })} title="The level: the host's to change before it starts">
        {#each levels.filter((l) => l.id === level.id || !lobbyOf(l.id)) as l (l.id)}<option value={l.id}>{l.name}</option>{/each}
      </select>
    {:else}<h1>{level.name}</h1>{/if}
    <p class="sub">{held(level)} · <i class:live={running && !level.clock.paused} class:paused={level.clock?.paused}>{stands(level, !timer)}</i></p>

    <ul class="members">
      {#each mine.members as m (m.user)}
        <li><i class="dot" class:online={m.online} title={m.online ? 'connected' : 'not connected'}></i>
          <span class="name">{m.user}</span>{#if m.user === mine.host}<span class="hosttag">host</span>{/if}
          {#if m.user === you}
            <select value={side ?? ''} on:change={(e) => onact({ do: 'side', side: e.target.value })} disabled={fixed}
              title={fixed ? "Sides are fixed while the level runs (the host's rule)" : 'The side you play: its units, and what its ships have seen'}>
              {#if !side}<option value="">choose a side</option>{/if}
              {#each level.sides as s (s.id)}<option value={s.id} disabled={!!takenBy(s.id)}>{s.label}{takenBy(s.id) ? ` · ${takenBy(s.id)}` : ''}</option>{/each}
            </select>
          {:else}<span class="side">{sideName(level, m.side)}</span>{/if}
        </li>
      {/each}
    </ul>

    {#each [['Rules', ruling, rules, 'rules', 'rule'], ['Picture', switches, { ...Object.fromEntries(flags(switches).map(([k, s]) => [k, s.default])), ...(mine.picture ?? {}) }, 'picture', 'switch']] as [head, specs, now, act, id] (act)}
      <h2 title={act === 'picture' ? 'What every member is shown' : ''}>{head}{#if !host}<span class="by">{mine.host}'s</span>{/if}</h2>
      <div class="toggles">
        {#each flags(specs) as [k, s] (k)}
          <button id={`${id}-${k}`} class="toggle" class:on={now[k]} disabled={!host} title={s.label}
            on:click={() => onact({ do: act, [act]: { [k]: !now[k] } })}><i></i>{s.short}</button>
        {/each}
      </div>
    {/each}

    <div class="acts">
      {#if running}<button class="enter" on:click={onenter} disabled={!side} title={side ? 'Enter' : 'Choose a side first'}>Take the map ▸</button>{/if}
      {#if host && !running}<button class="enter" on:click={() => onact({ do: 'start' })}>Start ▸</button>
      {:else if !running}<span class="dim">waiting for {mine.host} to start it</span>{/if}
      <button class="small leave" on:click={() => onact({ do: 'leave' })}
        title={mine.members.length === 1 ? 'The last one out stops its level' : 'The level runs on the server, whoever watches'}>leave</button>
    </div>
    {#if running && (timer || host)}
    <div class="clock">
      {#if running && timer}
        <button class="small" on:click={() => onact({ do: level.clock.paused ? 'run' : 'pause' })}>{level.clock.paused ? 'run' : 'pause'}</button>
        <span class="warp"><button class="small" on:click={() => onact({ do: 'warp', warp: stepWarp(level.clock.warp, false) })}>◀</button>
          {warpLabel(level.clock.warp)}<button class="small" on:click={() => onact({ do: 'warp', warp: stepWarp(level.clock.warp, true) })}>▶</button></span>
        {#if level.clock.tick_s}<button class="small" on:click={() => onact({ do: 'tick', tick_s: nextTick(level.clock) })}
          title="The battle tick: how often an engaged ship is looked at (finer is truer, coarser cheaper)">tick {tickLabel(level.clock.tick_s)}</button>{/if}
      {/if}
      {#if running && host}
        <button class="small" class:sure={sure === 'restart'} on:click={() => ask('restart')} on:blur={() => (sure = null)}
          title="Its clock back to its start, its fleets as their scenarios have them">{sure === 'restart' ? 'restart?' : 'restart'}</button>
        <button class="small" class:sure={sure === 'stop'} on:click={() => ask('stop')} on:blur={() => (sure = null)}
          title="Stop its clock and drop its fleets">{sure === 'stop' ? 'stop?' : 'stop'}</button>
      {/if}
    </div>
    {/if}
  {:else}
    {#if lobbies.length}
      <h2>Lobbies</h2>
      <ul>
        {#each lobbies as lb (lb.id)}
          {@const l = levels.find((x) => x.id === lb.level)}
          <li class:on={lb.level === current}>
            <button class="lvl" on:click={() => onpreview(lb.level)} on:dblclick={() => onact({ do: 'join', lobby: lb.id })}>
              <span class="name">{nameOf(lb.level)}</span>
              <span class="sub">{lb.members.map((m) => m.user + (m.user === lb.host ? ' (host)' : '')).join(', ')}{#if l} · <i class:live={l.clock && !l.clock.paused} class:paused={l.clock?.paused}>{stands(l)}</i>{/if}</span>
            </button>
            {#if lb.level === current}<div class="acts"><button class="enter" on:click={() => onact({ do: 'join', lobby: lb.id })}>Join ▸</button></div>{/if}
          </li>
        {/each}
      </ul>
    {/if}
    {#each [[games.filter((l) => !lobbyOf(l.id)), lobbies.length ? 'New lobby' : ''], [alone.filter((l) => !lobbyOf(l.id)), 'Systems alone']] as [list, head]}
      {#if list.length}
        {#if head}<h2>{head}</h2>{/if}
        <ul>
          {#each list as l (l.id)}
            <li class:on={l.id === current}>
              <button class="lvl" on:click={() => onpreview(l.id)} on:dblclick={() => choose(l.id)}>
                <span class="name">{l.name}</span>{#if !l.own}<span class="sub">{held(l)}</span>{/if}
              </button>
              {#if l.id === current}
                {#if l.notes && !l.own}<p class="notes">{l.notes}</p>{/if}
                <div class="acts"><button class="enter" on:click={() => choose(l.id)}>Make a lobby ▸</button></div>
              {/if}
            </li>
          {/each}
        </ul>
      {/if}
    {/each}
    <p class="keys">↑ ↓ choose · Enter makes its lobby, or joins it</p>
  {/if}
</div>
</aside>

<style>
  h1, .title { font-family: var(--display); font-weight: 600; font-size: 24px; margin: 0; color: var(--ink); }
  .title { background: none; border: 0; padding: 0; max-width: 100%; }
  .title option { font: 14px var(--mono); background: var(--surface); }
  h2 { display: flex; gap: 8px; align-items: baseline; font-weight: 400; font-size: 10px; letter-spacing: 0.18em; text-transform: uppercase; color: var(--dim); margin: 16px 0 6px; }
  .by { text-transform: none; letter-spacing: 0; margin-left: auto; }
  .strip button { color: var(--ink-2); letter-spacing: inherit; text-transform: inherit; }
  .strip button:hover { color: var(--fuchsia); }
  ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 2px; }
  li { border-left: 1px solid transparent; padding: 6px 0 6px 10px; }
  li.on { border-left-color: var(--fuchsia); background: color-mix(in srgb, var(--violet) 7%, transparent); }
  button { background: none; border: 0; color: var(--dim); font: inherit; padding: 0; text-align: left; }
  button:hover { color: var(--ink); }
  button:disabled { color: var(--dim); box-shadow: none; cursor: default; }
  select { background: color-mix(in srgb, var(--void) 50%, transparent); border: 1px solid var(--line-strong); color: var(--ink); font: inherit; font-size: 12px; }
  .lvl { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; width: 100%; }
  .name { font-family: var(--display); font-size: 18px; color: var(--ink); }
  .sub { color: var(--dim); font-size: 11px; margin: 4px 0 0; }
  .lvl .sub { margin: 0; }
  .sub i { font-style: normal; }
  .sub i.live { color: var(--cyan); }
  .sub i.paused { color: var(--warn); }
  .members { margin-top: 12px; }
  .members li { display: flex; gap: 8px; align-items: baseline; padding: 3px 0; }
  .members .name { font-size: 16px; }
  .members .side { margin-left: auto; color: var(--dim); }
  .members select { margin-left: auto; }
  .hosttag { font-size: 10px; color: var(--fuchsia); letter-spacing: 0.1em; text-transform: uppercase; }
  .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--line-strong); align-self: center; }
  .dot.online { background: var(--cyan); }
  .toggles { display: grid; grid-template-columns: 1fr 1fr; gap: 0 18px; }
  .notes { margin: 6px 0 0; color: var(--dim); font-size: 11px; line-height: 1.4; }
  .note { margin: 0 0 10px; color: var(--warn); font-size: 12px; line-height: 1.4; }
  .acts { display: flex; gap: 16px; align-items: baseline; margin-top: 12px; flex-wrap: wrap; }
  .members + h2, .toggles + .acts { margin-top: 16px; }
  .enter { color: var(--ink); font-family: var(--display); font-size: 14px; box-shadow: inset 0 -1px 0 var(--fuchsia); }
  .small { font-size: 11px; }
  .small.sure { color: var(--warn); }
  .leave { margin-left: auto; }
  .clock { display: flex; gap: 14px; align-items: baseline; margin-top: 8px; flex-wrap: wrap; }
  .warp { color: var(--ink); font-size: 11px; display: inline-flex; gap: 6px; }
  .dim { color: var(--dim); font-size: 11px; }
  .keys { color: var(--dim); font-size: 10px; margin: 14px 0 0; }
</style>
