<script>
  // The ship registry: every class in data/ships/classes, as the server reads and derives it.
  import { onMount } from 'svelte';
  import { api } from './api.js';
  import { unitSymbol } from './symbols.js';
  import { q, row } from './quantity.js';
  import ArcsDiagram from './ArcsDiagram.svelte';

  export let style;
  export let onback = () => {};

  const TABS = [
    { id: 'overview', label: 'Overview' },
    { id: 'drive', label: 'Drive' },
    { id: 'armament', label: 'Armament' },
    { id: 'systems', label: 'Systems' },
    { id: 'sensors', label: 'Sensors' },
    { id: 'lore', label: 'Lore' },
    { id: 'open', label: 'Open' },
  ];

  let reg = null, cls = null, current = null, tier = 'rated', error = null, tab = 'overview', why = {};
  let query = '', lineageFilter = 'all';
  let mainEl, searchEl;

  $: if (mainEl && (tab || current)) mainEl.scrollTo(0, 0);

  $: lineages = reg ? Object.entries(reg.rules.lineages).map(([id, lin]) => ({
    id,
    label: lin.label,
    count: reg.classes.filter((c) => c.lineage === id).length,
  })).filter((l) => l.count > 0) : [];

  $: groups = reg ? group(reg, query, lineageFilter) : [];
  $: flat = groups.flatMap((g) => g.list);
  $: allClasses = reg ? group(reg, '', 'all').flatMap((g) => g.list) : [];

  function group(r, qText, linId) {
    const needle = (qText || '').trim().toLowerCase();
    const rates = [...Object.keys(r.rules.rates), null];
    const out = [];
    for (const [lid, lin] of Object.entries(r.rules.lineages)) {
      if (linId !== 'all' && lid !== linId) continue;
      for (const rate of rates) {
        const rateLabel = rate ? r.rules.rates[rate].label : 'Not yet rated';
        const list = r.classes.filter((c) => {
          if (c.lineage !== lid || (c.rate ?? null) !== rate) return false;
          if (!needle) return true;
          const hay = [c.name, c.id, lin.label, rateLabel, ...(c.terms ?? [])].join(' ').toLowerCase();
          return hay.includes(needle);
        });
        if (list.length) {
          out.push({
            title: lin.label,
            first: !out.some((g) => g.lineage === lid),
            lineage: lid,
            sub: rateLabel,
            list,
          });
        }
      }
    }
    return out;
  }

  async function open(id) {
    if (!id) return;
    current = id;
    cls = await api.ship(id);
    why = {};
    gBattery = null;
    const tiers = Object.keys(cls.aim.tiers);
    if (tiers.length && !tiers.includes(tier)) tier = tiers.includes('rated') ? 'rated' : tiers[0];
  }

  async function load() {
    try {
      reg = await api.ships();
      if (!current || !reg.classes.some((c) => c.id === current)) {
        await open(reg.classes.find((c) => c.id === 'papilion')?.id ?? reg.classes[0]?.id);
      } else {
        await open(current);
      }
      error = null;
    } catch (e) {
      error = 'The ship registry did not load. Is the server running?';
    }
  }
  onMount(load);
  export function refresh() { load(); }

  function symbol(canvas, { sym, size, color }) {
    const draw = (p) => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2), w = p.size * 2.2, h = p.size * 1.7;
      canvas.width = w * dpr; canvas.height = h * dpr; canvas.style.width = `${w}px`; canvas.style.height = `${h}px`;
      const ctx = canvas.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const st = p.color ? { ...style, affiliation: { ...style.affiliation, friend: { ...style.affiliation.friend, color: p.color } } } : style;
      unitSymbol(ctx, st, { affiliation: 'friend', echelon: 'ship', unit_type: p.sym, callsign: '' }, w / 2, h / 2 + 3, { h: p.size, label: false });
    };
    draw({ sym, size, color });
    return { update: draw };
  }

  const step = (k) => {
    const list = flat.length ? flat : allClasses;
    if (!list.length) return;
    const i = list.findIndex((c) => c.id === current);
    open(list[(i + k + list.length) % list.length].id);
  };
  const stepTab = (k) => {
    const i = TABS.findIndex((t) => t.id === tab);
    tab = TABS[(i + k + TABS.length) % TABS.length].id;
  };
  function key(e) {
    if (e.key === 'Escape') {
      if (document.activeElement === searchEl && query) { query = ''; return; }
      if (document.activeElement === searchEl) { searchEl.blur(); return; }
      onback();
      return;
    }
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
    if (e.key === '/') { e.preventDefault(); searchEl?.focus(); return; }
    if (e.key === 'ArrowDown' || e.key === 'e' || e.key === 'E') { e.preventDefault(); step(1); }
    if (e.key === 'ArrowUp' || e.key === 'q' || e.key === 'Q') { e.preventDefault(); step(-1); }
    if (e.key === 'ArrowRight') { e.preventDefault(); stepTab(1); }
    if (e.key === 'ArrowLeft') { e.preventDefault(); stepTab(-1); }
    const n = Number(e.key);
    if (n >= 1 && n <= TABS.length) tab = TABS[n - 1].id;
  }

  // ---- reading figures ------------------------------------------------------------------------
  const tierLabel = (t) => reg?.rules.crew[t]?.label ?? t;
  const v = (x) => (x && x.lo != null ? (x.lo + x.hi) / 2 : null);
  const num = (x, d = 0) => (x == null || Number.isNaN(x) ? '—' : Number(x).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }));
  const AU_KM = 149597870.7;
  const far = (km) => (km >= 0.1 * AU_KM ? `${num(km / AU_KM, km >= 10 * AU_KM ? 0 : 2)} AU` : `${num(km)} km`);
  const reachAt = (s, mw) => far(s.km * Math.sqrt(mw / s.ref_mw));
  const sweep = (s) => (s.revisit_s >= 120 ? `${num(s.revisit_s / 60)} min` : `${num(s.revisit_s)} s`);
  const AGAINST = [['Cold hull', 0.3], ['Warm', 30], ['Burning', 30000]];
  const g3 = (x) => (x && x.lo != null ? (x.lo === x.hi ? x.lo.toFixed(3) : `${x.lo.toFixed(3)}–${x.hi.toFixed(3)}`) : '—');
  const scale = (x, k) => (x && x.lo != null ? { ...x, lo: x.lo * k, hi: x.hi * k } : x);
  const loadName = (r) => `${r.load || 'hull'}, tanks ${r.tanks}`;
  const hullRow = (k) => cls?.hull.find((r) => r.key === k);
  const pickNamed = (r, prefer = ['full', 'spread', 'loaded']) => {
    if (!r) return null;
    if (r.q) return r.q;
    if (r.named) { const k = prefer.find((p) => r.named[p]) ?? Object.keys(r.named)[0]; return r.named[k]; }
    return null;
  };
  const sci = (x) => (x == null ? '—' : x < 1e-3 ? x.toExponential(2).replace('e-', ' × 10⁻').replace(/(\d+)$/, (m) => [...m].map((c) => '⁰¹²³⁴⁵⁶⁷⁸⁹'[c]).join('')) : String(x));
  const toggle = (k) => (why = { ...why, [k]: !why[k] });
  const simValue = (x, unit, digits) => (x && x.lo != null ? (digits != null ? `${num(v(x), digits)} ${unit}` : q(x, unit)) : '—');

  $: d = cls?.drive ?? null;
  $: called = cls ? [cls.rate_rules.label ?? '', ...cls.terms.filter((t) => t.toLowerCase() !== (cls.rate_rules.label ?? '').toLowerCase())] : [];
  $: pat = d?.pattern ?? null;
  $: heavy = d ? d.cruise?.heaviest ?? [...d.loads].sort((a, b) => (v(b.mass_t) ?? 0) - (v(a.mass_t) ?? 0))[0] ?? null : null;
  $: heavyDry = d && heavy ? d.loads.find((r) => r.load === heavy.load && r.tanks === 'dry') : null;
  $: lightDry = d ? [...d.loads].filter((r) => r.tanks === 'dry').sort((a, b) => (v(a.mass_t) ?? 0) - (v(b.mass_t) ?? 0))[0] ?? null : null;
  $: crew = cls ? v(pickNamed(hullRow('complement'))) : null;
  $: openCount = cls ? cls.blanks.length + cls.findings.length : 0;

  $: overviewKpis = cls ? [
    { label: 'Thrust', value: d ? simValue(d.thrust_mn, '', 1) : '—', unit: 'MN', accent: 'violet' },
    { label: 'Δv', value: heavy?.dv_kms ? simValue(heavy.dv_kms, '', 0) : '—', unit: 'km/s', sub: 'full load', accent: 'cyan' },
    { label: 'Max accel', value: heavy?.accel_g ? g3(heavy.accel_g) : '—', unit: 'g', sub: 'full load', accent: 'fuchsia' },
    { label: 'Full mass', value: heavy ? num(v(heavy.mass_t)) : q(pickNamed(hullRow('mass_t'))), unit: 't', sub: heavy ? 'tanks full' : '' },
    { label: 'Length', value: q(pickNamed(hullRow('length_m'))), unit: 'm' },
    { label: 'Crew', value: crew != null ? num(crew) : '—', unit: 'hands' },
    { label: 'Citadel', value: (() => { const r = hullRow('protection_kgm2'); const x = r?.named?.citadel ?? r?.q; return x ? q(x) : '—'; })(), unit: 'kg/m²' },
  ] : [];

  const pdSummary = (pd) => {
    const best = {};
    for (const p of pd) if (p.at_km != null && p.kills_per_s) best[p.at_km] = Math.max(best[p.at_km] ?? 0, v(p.kills_per_s));
    return Object.entries(best).sort((a, b) => a[0] - b[0]).map(([km, k]) => `${num(k, k < 10 ? 1 : 0)}/s @ ${num(+km)} km`).join(' · ');
  };
  const pdDerived = (c) => {
    const sum = {};
    for (const b of c.batteries) for (const [km, k] of Object.entries(b.pd ?? {})) sum[km] = (sum[km] ?? 0) + k;
    return Object.entries(sum).sort((a, b) => a[0] - b[0]).map(([km, k]) => `${num(k, k < 10 ? 1 : 0)}/s @ ${num(+km)} km`).join(' · ');
  };

  $: simGroups = cls ? [
    {
      title: 'Mobility & Mass',
      jump: 'drive',
      jumpLabel: 'Drive',
      rows: d ? [
        ['Dry mass', heavyDry ? `${num(v(heavyDry.mass_t))} t` : '—'],
        ['Propellant', simValue(d.propellant_t, 't', 0)],
        ['Exhaust velocity', simValue(d.exhaust_kms, 'km/s', 0)],
        ['Max accel (light, dry)', lightDry?.accel_g ? `${g3(lightDry.accel_g)} g` : '—'],
        ['Cruise band', d.cruise ? `${d.cruise.band_g.lo}–${d.cruise.band_g.hi} g` : '—', d.cruise ? (d.cruise.reaches_top ? 'ok' : d.cruise.holds ? 'floor' : 'bad') : '', d.cruise ? (d.cruise.reaches_top ? 'holds' : d.cruise.holds ? 'floor' : 'short') : ''],
      ] : [['Drive', 'not yet stated']],
    },
    {
      title: 'Thermal & Signature',
      jump: 'sensors',
      jumpLabel: 'Sensors',
      rows: [
        ...(d ? [
          ['Plume', simValue(d.jet_pw, 'PW', 2)],
          ['Pulse rate', simValue(d.pulse_rate_hz, 'Hz', 1)],
          ['Hull leak (flat out)', d.heat ? `${num(v(d.heat.leak_gw) * 1e3, 0)} MW` : '—'],
        ] : []),
        ['Manes reject', d?.heat?.mane_gw ? q(d.heat.mane_gw, 'GW') : '—', d?.heat?.mane_gw ? (d.heat.steady === false ? 'bad' : 'ok') : '', d?.heat?.mane_gw ? (d.heat.steady === false ? 'over' : 'steady') : ''],
        ['Thermal store', (() => { const r = cls.endurance.find((x) => x.key === 'thermal_store_tj'); return r ? row(r) : '—'; })()],
        ['Armament heat (all firing)', cls.armament_heat_mw ? `${num(cls.armament_heat_mw, 1)} MW` : '—'],
      ],
    },
    {
      title: 'Combat Envelope',
      jump: 'armament',
      jumpLabel: 'Armament',
      rows: [
        ['Aim (rated crew)', cls.aim.tiers.rated ? q(cls.aim.tiers.rated, 'µrad') : '—'],
        ['Walls (citadel / silhouette)', cls.walls.rated ? `${num(v(cls.walls.rated.citadel))} / ${num(v(cls.walls.rated.silhouette))} km` : '—'],
        ['Point defence', cls.point_defence.length ? pdSummary(cls.point_defence) || '—' : pdDerived(cls) || '—'],
      ],
    },
  ] : [];

  // ---- gunnery simulator ----
  let gTarget = 'phalaena', gAspect = 'broadside', gHp = '', gBattery = null, gun = null;
  $: gunFor = cls && reg ? {
    id: cls.id,
    target: reg.classes.some((c) => c.id === gTarget) ? gTarget : cls.id,
    tier,
    aspect: gAspect,
    hp: Number(gHp) > 0 ? Number(gHp) : null,
    battery: gBattery,
  } : null;
  $: if (gunFor) loadGun(gunFor);
  async function loadGun(f) {
    const { id, ...params } = f;
    try { const g = await api.gunnery(id, params); if (f === gunFor) gun = g; } catch (e) { gun = null; }
  }
  const salvosText = (n) => (n == null || n > 1e6 ? 'never' : n >= 100 ? `~${num(n, 0)}` : num(n, n >= 10 ? 0 : 1));
  const span = (s) => (s == null || s > 365 * 86400 ? '—' : s >= 5400 ? `${num(s / 3600, 1)} h` : s >= 90 ? `${num(s / 60, 0)} min` : `${num(s, 0)} s`);
  const sig = (x) => (x >= 100 ? num(x, 0) : x >= 1 ? num(x, x >= 10 ? 1 : 2) : x >= 0.001 ? num(x, 3) : x > 0 ? x.toExponential(1) : '0');
  const TAKES = { destroyed: 'destroyed', disabled: 'disabled', damaged: 'damaged' };
  const takeItems = (t) => Object.entries(t ?? {}).filter(([, st]) => st).map(([k, st]) => ({ k, st, label: `${k} ${TAKES[st]}` }));

  const engage = (b) => (b.engage?.q ? `${num(v(b.engage.q))}` : '—');
  $: spreadOf = cls?.batteries.filter((b) => b.spread).sort((a, b) => b.focus - a.focus)[0] ?? null;

  // ---- Drive categorized telemetry ----
  $: primaryDrive = d ? [
    {
      k: 'thrust', label: 'Thrust', value: q(d.thrust_mn, 'MN'), typed: false,
      why: d.thrust_sized_g
        ? `sized to ${d.thrust_sized_g.lo} g at full load: ${d.thrust_sized_g.lo} × 9.80665 m/s² × ${num(v(heavy?.mass_t))} t`
        : d.thrust_mn ? `typed on drives.toml [drive.${d.module_id}]${d.count > 1 ? ` × ${d.count} modules` : ''}` : 'not yet stated: give the drive thrust_mn, or the class sized_g',
    },
    {
      k: 've', label: 'Exhaust velocity', value: q(d.exhaust_kms, 'km/s'), typed: d.typed.includes('exhaust_kms'),
      why: pat ? (d.typed.includes('exhaust_kms')
        ? `typed on the drive; the pattern gives ${num(pat.exhaust_kms)} km/s`
        : `ceiling ${num(pat.ceiling_kms)} km/s × √(k ${pat.k.toFixed(3)} × X ${pat.x.toFixed(4)}). k = φ ${pat.phi} × η ${pat.eta}. X = f(1 − c·f²)(1 + capture·n·(1 − f)) = ${pat.f} × (1 − ${pat.tamper.confinement} × ${pat.f}²) × (1 + ${pat.tamper.capture} × ${pat.n_frac} × ${(1 - pat.f).toFixed(2)})`)
        : 'typed on the drive',
    },
    {
      k: 'dv', label: 'Δv (full load)', value: heavy?.dv_kms ? q(heavy.dv_kms, 'km/s') : '—',
      why: heavy?.dv_kms
        ? `vₑ × ln(wet ÷ dry) = ${num(v(d.exhaust_kms))} × ln(${num(v(heavy.mass_t))} ÷ ${num(v(heavyDry?.mass_t))})${d.dv_target_kms ? `; propellant sized to hold ${num(v(d.dv_target_kms))} km/s` : ''}`
        : 'needs propellant',
    },
    {
      k: 'acc', label: 'Max accel (full load)', value: heavy?.accel_g ? `${g3(heavy.accel_g)} g` : '—',
      why: heavy?.accel_ms2 ? `thrust ÷ mass = ${num(v(d.thrust_mn), 1)} MN ÷ ${num(v(heavy.mass_t))} t = ${num(v(heavy.accel_ms2), 3)} m/s²` : '',
    },
  ] : [];

  $: driveSections = d ? [
    {
      title: 'Tankage & Stores',
      items: [
        { k: 'read', label: 'Hull masses read', value: d.hull_mass === 'wet' ? 'tanks full' : 'tanks dry', why: 'what the class\'s hull.mass_t means ([drive] hull_mass)' },
        ...(d.dv_target_kms ? [{ k: 'holds', label: 'Propellant holds', value: q(d.dv_target_kms, 'km/s'), why: 'the class\'s [drive] dv_kms, at the heaviest load' }] : []),
        ...(pat?.rated_dv_kms ? [{ k: 'rated', label: 'Rated to', value: `${num(pat.rated_dv_kms)} km/s`, sub: d.dv_target_kms ? `on ${num(v(d.dv_target_kms))} km/s tank` : '',
          why: `what ${pat.mark_name} is rated to (drives.toml [mark.${pat.mark}] rated_dv_kms); the rest is reserve` }] : []),
        { k: 'prop', label: 'Propellant (full)', value: q(d.propellant_t, 't'),
          why: d.dv_target_kms ? `tank that holds ${num(v(d.dv_target_kms))} km/s at heaviest load: ${d.hull_mass === 'wet' ? 'M × (1 − e^(−Δv / vₑ))' : 'M × (e^(Δv / vₑ) − 1)'}` : 'typed on the class' },
        ...(d.stores ? [
          { k: 'fuel', label: 'Capsule fuel', value: `${num(d.stores.fuel_t)} t`, sub: Object.entries(d.stores.split_t).map(([n, t]) => `${n} ${num(t)} t`).join(' · '), why: `f ${pat.f} of propellant; split by mass from [fuel.${pat.fuel.id}]` },
          { k: 'tamper', label: 'Tamper', value: `${num(d.stores.tamper_t)} t`, sub: pat.tamper.name, why: 'the rest of the propellant' },
        ] : []),
        ...(d.stores?.pbar_mg ? [
          { k: 'pbar', label: 'Antiprotons', value: `${num(d.stores.pbar_mg, 3)} mg`, sub: `${num(d.stores.bunker_share * 100, 1)}% of bunker`, why: `capsule fuel × ${pat.fuel.pbar_mg_per_t} mg per tonne` },
          { k: 'burns', label: 'Burns per bunker', value: num(d.stores.burns_per_bunker, 2), why: `${d.stores.bunker_mg} mg standard bunker ÷ antiprotons per tank` },
          { k: 'vol', label: 'Tank volume', value: `${num(d.stores.volume_m3)} m³`, why: `fuel at ${pat.fuel.density_tm3} t/m³, tamper at ${pat.tamper.density_tm3} t/m³` },
        ] : []),
      ],
    },
    {
      title: 'Burn & Energetics',
      items: [
        { k: 'flow', label: 'Mass flow (flat out)', value: q(d.mass_flow_kgs, 'kg/s'), why: 'thrust ÷ exhaust velocity' },
        { k: 'jet', label: 'Jet power', value: q(d.jet_pw, 'PW'), why: '½ × thrust × exhaust velocity: the plume, constant while burning' },
        { k: 'held', label: 'Full burn (held)', value: d.held_burn_h ? q(scale(d.held_burn_h, 1 / 24), 'days') : '—', why: 'Δv ÷ full-load acceleration, held by throttling as she lightens' },
        { k: 'flat', label: 'Tanks last (flat out)', value: d.full_burn_h ? q(scale(d.full_burn_h, 1 / 24), 'days') : '—', why: 'propellant ÷ mass flow, at full thrust throughout' },
        { k: 'energy', label: 'Jet energy (whole tank)', value: d.jet_energy_zj ? q(d.jet_energy_zj, 'ZJ') : '—', why: '½ × propellant × vₑ²' },
      ],
    },
    ...(d.block || d.pulse_rate_hz ? [{
      title: 'Pulse & Engine Block',
      items: [
        { k: 'rate', label: 'Ship pulse rate', value: q(d.pulse_rate_hz, 'Hz'),
          why: d.block ? `${d.block.engines} engines × ${d.block.hz} Hz, phased: plume stays constant` : 'typed on the drive' },
        ...(d.block ? [
          { k: 'eng', label: 'Per engine', value: `${num(d.block.engine_thrust_mn, 1)} MN`, bad: d.block.engine_rated_share > 1.05,
            sub: `${num(d.block.engine_power_tw, 1)} TW${d.block.engine_rated_share ? ` · ${num(d.block.engine_rated_share * 100)}% rated` : ''}`,
            why: `thrust and jet power ÷ engines${pat.rated_engine_mn ? `; ${pat.mark_name} rates an engine to ${pat.rated_engine_mn} MN` : ''}` },
          { k: 'pellet', label: 'Pellet mass', value: `${num(d.block.pellet_kg, 3)} kg`, why: 'mass flow ÷ ship pulse rate' },
          { k: 'pulse', label: 'Energy per pulse', value: `${num(d.block.pulse_tj, 1)} TJ`, sub: `${num(d.block.pulse_t_tnt)} t TNT`, why: 'jet power ÷ ship pulse rate' },
          { k: 'pulses', label: 'Pulses / engine (tank)', value: num(d.block.pulses_per_engine), why: 'held burn × reactions per engine per second' },
        ] : []),
      ],
    }] : []),
    ...(d.heat ? [{
      title: 'Thermal Balance',
      items: [
        { k: 'leak', label: 'Hull leak (flat out)', value: `${num(v(d.heat.leak_gw) * 1e3, 1)} MW`, sub: `share ${sci(v(d.hull_heat_fraction))}`, why: 'jet power × mark\'s hull heat share' },
        ...(d.heat.mane_gw ? [
          { k: 'mane', label: 'Mane capacity', value: q(d.heat.mane_gw, 'GW'), sub: d.heat.steady ? 'holds' : 'over', bad: !d.heat.steady, why: 'what the manes reject while burning ([endurance] mane_gw)' },
          { k: 'maxleak', label: 'Max hull heat share', value: sci(v(d.heat.max_fraction)), why: 'mane capacity ÷ jet power' },
        ] : []),
        { k: 'fills', label: 'Store full after', value: d.heat.fills_h ? q(d.heat.fills_h, 'h') : d.heat.steady ? 'never (manes keep up)' : '—',
          why: d.heat.mane_gw ? 'thermal store ÷ (leak − mane)' : 'thermal store ÷ leak' },
      ],
    }] : []),
  ] : [];
</script>

<svelte:window on:keydown={key} />

<div class="reg" data-ui>
  <!-- Top tactical bar -->
  <header class="topbar glass rise">
    <button class="back" on:click={onback} title="Back to the menu (Esc)">◂ Menu</button>
    <div class="crumb">
      <span class="sl">//</span>
      <span>Ship registry</span>
      {#if cls}
        <span class="sl">/</span>
        <span class="lin">{cls.lineage_rules?.label ?? cls.lineage}</span>
        <span class="sl">/</span>
        <b>{cls.name}</b>
      {/if}
    </div>
    <div class="meta-r">
      {#if cls?.file}<span class="file" title="{cls.builder ?? 'Builder not stated'} · data/ships/classes/{cls.file}">{cls.file}</span>{/if}
      <span class="keys"><kbd>/</kbd> find · <kbd>Q</kbd><kbd>E</kbd> class · <kbd>1</kbd>–<kbd>7</kbd> tab · <kbd>Esc</kbd> back</span>
    </div>
  </header>

  <div class="workspace">
    <!-- Left roster glass rail -->
    <aside class="roster glass framed rise" style="--delay:40ms">
      <div class="roster-head">
        <p class="strip"><b>//</b>Classes<span>{flat.length}{#if reg && flat.length !== reg.classes.length} / {reg.classes.length}{/if}</span></p>
        <div class="search-box">
          <input bind:this={searchEl} bind:value={query} placeholder="Filter name, role, rate…" aria-label="Filter ship classes" />
          {#if query}<button class="clr" on:click={() => (query = '')} title="Clear filter">×</button>{/if}
        </div>
        {#if lineages.length > 1}
          <div class="filters">
            <button class:on={lineageFilter === 'all'} on:click={() => (lineageFilter = 'all')}>All</button>
            {#each lineages as l (l.id)}
              <button class:on={lineageFilter === l.id} on:click={() => (lineageFilter = l.id)}>{l.label}</button>
            {/each}
          </div>
        {/if}
      </div>

      <div class="scroll">
        {#if error}<p class="err">{error}</p>{/if}
        {#if !groups.length && reg}
          <p class="empty-sm">No classes match "{query}".</p>
        {/if}
        {#each groups as g}
          {#if g.first && lineageFilter === 'all'}<h3>{g.title}</h3>{/if}
          <h4>{g.sub}</h4>
          {#each g.list as c (c.id)}
            <button class="ship" class:on={c.id === current} on:click={() => open(c.id)}>
              {#if style}<canvas use:symbol={{ sym: c.symbol, size: 12, color: c.id === current ? style.palette.cyan : null }}></canvas>{/if}
              <span class="nm">{c.name}</span>
              <span class="tm">{c.terms.slice(0, 2).join(' · ') || '—'}</span>
              {#if c.errors}
                <span class="flag ex" title="{c.errors} errors">{c.errors}</span>
              {:else if c.blanks}
                <span class="flag" title="{c.blanks} figures not yet stated">{c.blanks}</span>
              {/if}
            </button>
          {/each}
        {/each}
      </div>
    </aside>

    <!-- Right dossier glass panel -->
    <section class="dossier glass framed rise" style="--delay:80ms">
      {#if cls}
        <!-- Pinned dossier identity & tab strip -->
        <div class="dossier-head">
          <div class="ident-bar">
            <div class="sym">{#if style}<canvas use:symbol={{ sym: cls.symbol, size: 22 }}></canvas>{/if}</div>
            <div class="ident-txt">
              <div class="title-row">
                <h1>{cls.name}</h1>
                <div class="chips">
                  {#each called as term, i}
                    <span class:blank={!term} class:hl={i === 0 && cls.rate}>{term || 'Not yet rated'}</span>
                  {/each}
                  {#if cls.prototype?.length}
                    <span class="proto" title="Not canon: {cls.prototype.join(', ')} ({reg.rules.prototype?.file})">Prototype</span>
                  {/if}
                </div>
              </div>
              <p class="subline">
                {#if cls.genus || cls.epithet}
                  <b>{cls.genus?.word ?? ''}</b> <i>{cls.genus?.meaning ?? ''}</i> · <b>{cls.epithet?.word ?? ''}</b> <i>{cls.epithet?.meaning ?? ''}</i>
                {/if}
                {#if (cls.genus || cls.epithet) && cls.builder} <span class="sep">|</span> {/if}
                {#if cls.builder}<span>{cls.builder}</span>{/if}
              </p>
            </div>
          </div>

          <div class="tabs" role="tablist">
            {#each TABS as t, i}
              <button role="tab" aria-selected={tab === t.id} class:on={tab === t.id} on:click={() => (tab = t.id)} title="{t.label} ({i + 1})">
                <i class="no">0{i + 1}</i>
                <span>{t.label}</span>
                {#if t.id === 'open' && openCount}<b class="badge" class:warn={cls.findings.some((f) => f.level === 'error')}>{openCount}</b>{/if}
              </button>
            {/each}
          </div>
        </div>

        <!-- Scrollable tab body -->
        <div class="body scroll" bind:this={mainEl}>
          <!-- ============================== 01 OVERVIEW ============================== -->
          {#if tab === 'overview'}
            {#if cls.summary || cls.in_classis || cls.places.length}
              <div class="lead-band">
                {#if cls.summary}<p class="summary">{cls.summary}</p>{/if}
                {#if cls.in_classis || cls.places.length}
                  <p class="desig">
                    {#if cls.in_classis}<span><b>{num(v(cls.in_classis))}</b> in a Classis <small>({q(cls.in_classis)})</small></span>{/if}
                    {#if cls.in_classis && cls.places.length}<i class="dot-sep">·</i>{/if}
                    {#if cls.places.length}<span>{cls.places.join(' · ')}</span>{/if}
                  </p>
                {/if}
              </div>
            {/if}

            <!-- KPI Strip: every headline figure once -->
            <div class="kpi-strip">
              {#each overviewKpis as k}
                <div class="kpi" style={k.accent ? `--ka: var(--${k.accent})` : ''}>
                  <span class="klb">{k.label}</span>
                  <div class="kval"><b class:blank={k.value === '—'}>{k.value}</b>{#if k.value !== '—' && k.unit}<small>{k.unit}</small>{/if}</div>
                  {#if k.sub}<span class="ksub">{k.sub}</span>{/if}
                </div>
              {/each}
            </div>

            <div class="ov-grid">
              <!-- Left: Armament + Firing Arcs + Drive summary -->
              <div class="col">
                {#if cls.batteries.length}
                  <section class="panel-sec">
                    <div class="sec-h"><span><b>//</b>Armament</span><button class="more" on:click={() => (tab = 'armament')}>Full gunnery ▸</button></div>
                    <div class="arm-list">
                      {#each [...cls.batteries].sort((a, b) => b.focus - a.focus) as b}
                        <button class="arm-row" class:focus={b.focus} on:click={() => (tab = 'armament')} title={b.engage ? `engages at ${engage(b)} km: ${b.engage.how}` : 'engagement range not yet stated'}>
                          <span class="mk">{b.mark}</span>
                          <div class="arm-info">
                            <span class="arm-lb">{b.label}{#if b.focus}<i class="pill f">focus</i>{/if}</span>
                            <span class="arm-as">{b.assembly ?? b.kind}{b.count != null ? ` · × ${b.count}` : ''}</span>
                          </div>
                          <span class="arm-rng"><b class:blank={!b.engage}>{engage(b)}</b>{#if b.engage}<small>km</small>{/if}</span>
                        </button>
                      {/each}
                    </div>
                  </section>
                {/if}

                {#if cls.layout}
                  <section class="panel-sec">
                    <div class="sec-h"><span><b>//</b>Layout &amp; Firing Arcs</span><button class="more" on:click={() => (tab = 'armament')}>Armament ▸</button></div>
                    <ArcsDiagram {cls} />
                  </section>
                {/if}

                {#if d}
                  <section class="panel-sec">
                    <div class="sec-h"><span><b>//</b>Propulsion Pattern</span><button class="more" on:click={() => (tab = 'drive')}>Drive bench ▸</button></div>
                    <div class="chips tight">
                      <span class="hl">{pat ? `${pat.mark_name} ${pat.mark_label ?? ''}`.trim() : d.module.name}</span>
                      {#if pat}<span>{pat.mix_name}</span>{/if}
                      {#if pat?.block_name}<span>{pat.block_name}</span>{/if}
                      {#if pat}<span>{pat.fuel.name.split(' ')[0]} / {pat.tamper.name}</span>{/if}
                    </div>
                  </section>
                {/if}
              </div>

              <!-- Right: Categorized Simulation Telemetry -->
              <div class="col">
                {#each simGroups as g}
                  <section class="panel-sec">
                    <div class="sec-h"><span><b>//</b>{g.title}</span><button class="more" on:click={() => (tab = g.jump)}>{g.jumpLabel} ▸</button></div>
                    <dl class="kv">
                      {#each g.rows as [label, value, status, tag], i}
                        <div class="kv-r" class:band={i % 2}>
                          <dt>{label}</dt>
                          <dd class:blank={value === '—'}>
                            {#if tag}<i class="pill {status}">{tag}</i>{/if}
                            <span>{value}</span>
                          </dd>
                        </div>
                      {/each}
                    </dl>
                  </section>
                {/each}
              </div>
            </div>

          <!-- ============================== 02 DRIVE ============================== -->
          {:else if tab === 'drive'}
            {#if !d}
              <p class="empty">No drive yet. Give the class a <code>[drive]</code> naming a module in <code>data/ships/drives.toml</code>.</p>
            {:else}
              <!-- Pattern strip -->
              <div class="kpi-strip four">
                {#if pat}
                  <div class="kpi" style="--ka: var(--fuchsia)" title={pat.designation ?? ''}>
                    <span class="klb">Drive pattern</span>
                    <div class="kval"><b>{pat.mark_name}</b></div>
                    <span class="ksub">{pat.designation ?? pat.mark_label ?? ''}</span>
                  </div>
                  <div class="kpi" style="--ka: var(--cyan)">
                    <span class="klb">Stores mix</span>
                    <div class="kval"><b>f {pat.f}</b></div>
                    <span class="ksub">{pat.mix_name}</span>
                  </div>
                  {#if d.block}
                    <div class="kpi">
                      <span class="klb">Engine block</span>
                      <div class="kval"><b>{d.block.engines}</b><small>@ {d.block.hz} Hz</small></div>
                      <span class="ksub">{pat.block_name}</span>
                    </div>
                  {/if}
                  <div class="kpi">
                    <span class="klb">Reaction mass</span>
                    <div class="kval"><b>{pat.fuel.name.split(' ')[0]}</b></div>
                    <span class="ksub">in {pat.tamper.name.toLowerCase()}</span>
                  </div>
                {:else}
                  <div class="kpi" style="--ka: var(--fuchsia)">
                    <span class="klb">Typed drive</span>
                    <div class="kval"><b>{d.module.name}</b></div>
                    <span class="ksub">figures typed on drive</span>
                  </div>
                {/if}
              </div>

              <!-- Primary telemetry with interactive derivations -->
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Primary Output</span><span class="hint">Click ? for derivation</span></div>
                <div class="prim-grid">
                  {#each primaryDrive as s}
                    <div class="prim-card">
                      <div class="prim-top">
                        <span class="klb">{s.label}{#if s.typed}<i class="pill c">typed</i>{/if}</span>
                        <button class="q" class:on={why[s.k]} on:click={() => toggle(s.k)} title="How this is worked out">?</button>
                      </div>
                      <b class="pval" class:blank={s.value === '—'}>{s.value}</b>
                      {#if why[s.k]}<p class="why">{s.why}</p>{/if}
                    </div>
                  {/each}
                </div>
              </section>

              <!-- 4 Categorized Engineering Sub-panels -->
              <div class="two-grid">
                {#each driveSections as sec}
                  <section class="panel-sec">
                    <div class="sec-h"><span><b>//</b>{sec.title}</span></div>
                    <div class="stat-list">
                      {#each sec.items as s, i}
                        <div class="stat-r" class:band={i % 2}>
                          <span class="slb">{s.label}</span>
                          {#if s.sub}<span class="ssub">{s.sub}</span>{/if}
                          <b class:blank={s.value === '—'} class:bad={s.bad}>{s.value}</b>
                          <button class="q" class:on={why[s.k]} on:click={() => toggle(s.k)} title="How this is worked out">?</button>
                        </div>
                        {#if why[s.k]}<p class="why">{s.why}</p>{/if}
                      {/each}
                    </div>
                  </section>
                {/each}
              </div>

              <!-- Load envelope + cruise verdict -->
              {#if d.loads.length}
                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>By Load</span></div>
                  <table>
                    <thead><tr><th>Load</th><th class="r">Mass</th><th class="r">Max accel</th><th class="r">m/s²</th><th class="r">Δv in tanks</th><th class="r">Per 100 km/s</th></tr></thead>
                    <tbody>
                      {#each d.loads as r, i}
                        <tr class:band={i % 2} class:hl={r === heavy}>
                          <td>{loadName(r)}</td>
                          <td class="r">{q(r.mass_t, 't')}</td>
                          <td class="r strong">{g3(r.accel_g)} g</td>
                          <td class="r dim">{q(r.accel_ms2, 'm/s²')}</td>
                          <td class="r">{r.dv_kms ? q(r.dv_kms, 'km/s') : '—'}</td>
                          <td class="r">{r.per_100kms_t ? q(r.per_100kms_t, 't') : '—'}</td>
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                  {#if d.cruise}
                    {@const c = d.cruise}
                    <p class="verdict" class:ok={c.reaches_top} class:short={!c.holds}>
                      <b>Cruise {c.band_g.lo}–{c.band_g.hi} g</b>
                      {#if c.reaches_top}holds the whole band at her heaviest ({loadName(c.heaviest)}).
                      {:else if c.holds}holds the floor at her heaviest ({loadName(c.heaviest)}, {g3(c.heaviest.accel_g)} g), not the top.
                      {:else}at her heaviest ({loadName(c.heaviest)}) she makes only {g3(c.heaviest.accel_g)} g.{/if}
                      Required thrust: {q(c.thrust_needed_mn, 'MN')}.
                    </p>
                  {/if}
                </section>
              {/if}

              <!-- Mark ladder -->
              {#if d.ladder.length}
                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>Mark Ladder</span><span class="hint">A: same tank · B: tank holding {num(d.ladder_dv_kms)} km/s</span></div>
                  <table>
                    <thead><tr><th>Mark</th><th class="r">k</th><th class="r">Exhaust</th><th class="r">A: Δv</th><th class="r">B: propellant</th><th class="r">B: dry</th></tr></thead>
                    <tbody>
                      {#each d.ladder as r, i}
                        <tr class:band={i % 2} class:cur={r.current}>
                          <td>{#if r.current}<i class="pip"></i>{/if}<b>{r.name}</b> <span class="dim">{r.label ?? ''}</span></td>
                          <td class="r">{r.k.toFixed(3)}</td>
                          <td class="r">{num(r.exhaust_kms)} km/s</td>
                          <td class="r strong">{num(r.dv_same_tank_kms)} km/s</td>
                          <td class="r">{num(r.propellant_held_t)} t</td>
                          <td class="r dim">{num(r.dry_held_t)} t</td>
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                  <p class="note">Refit via <code>mark</code> on <code>[drive.{d.module_id}]</code>; preview with <code>python tools/drive_bench.py {cls.id} --mark mk3</code>.</p>
                </section>
              {/if}
            {/if}

          <!-- ============================== 03 ARMAMENT ============================== -->
          {:else if tab === 'armament'}
            {#if Object.keys(cls.aim.tiers).length}
              <section class="panel-sec">
                <div class="sec-h">
                  <span><b>//</b>Aim &amp; Effective Reach</span>
                  <span class="hint">Beam fixed by ship · aim set by crew</span>
                </div>
                <div class="ctrl-bar">
                  <div class="seg">
                    {#each Object.entries(cls.aim.tiers) as [t, a]}
                      <button class:on={t === tier} on:click={() => (tier = t)}>{tierLabel(t)} <i>{q(a, 'µrad')}</i></button>
                    {/each}
                  </div>
                  {#if cls.aim.demasted}<span class="ctrl-note">de-masted <b>{q(cls.aim.demasted, 'µrad')}</b></span>{/if}
                  {#if cls.walls[tier]}
                    <span class="ctrl-note">walls: citadel <b>{q(cls.walls[tier].citadel, 'km')}</b> · silhouette <b>{q(cls.walls[tier].silhouette, 'km')}</b></span>
                  {/if}
                </div>
                <table>
                  <thead><tr><th>Effect</th><th class="r">Beam carries</th><th class="r">{tierLabel(tier)} crew reaches</th><th>Limited by</th></tr></thead>
                  <tbody>
                    {#each cls.reach as r, i}
                      <tr class:band={i % 2}>
                        <td>{r.label}</td>
                        <td class="r">{r.beam === 'aim' ? 'past every wall' : q(r.beam, 'km')}</td>
                        <td class="r strong">{q(r.by_tier[tier]?.q, 'km')}</td>
                        <td>
                          {#if r.by_tier[tier]?.set_by}
                            <span class="pill" class:c={r.by_tier[tier]?.set_by === 'aim'}>{r.by_tier[tier].set_by}</span>
                          {/if}
                        </td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
                {#if cls.reach_from && cls.reach_from !== 'class'}<p class="note">Beam reaches rated for {cls.reach_from} at 5 nT transverse (assemblies.toml).</p>{/if}
              </section>
            {:else if cls.reach.length}
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Reach</span></div>
                <dl class="kv">{#each cls.reach as r, i}<div class="kv-r" class:band={i % 2}><dt>{r.label}</dt><dd>{q(r.beam, 'km')}</dd></div>{/each}</dl>
              </section>
            {/if}

            {#if gun?.battery}
              <section class="panel-sec accent-cyan">
                <div class="sec-h">
                  <span><b>//</b>Gunnery Simulator</span>
                  <span class="hint">{gun.battery.label} · {gun.battery.channels} ch/salvo · {num(gun.aim_urad, 2)} µrad · mean of {num(gun.draws)} salvos</span>
                </div>
                <div class="ctrl-bar">
                  <label class="fld"><span>Target</span>
                    <select bind:value={gTarget}>{#each allClasses as c}<option value={c.id}>{c.name ?? c.id}</option>{/each}</select>
                  </label>
                  <div class="seg">
                    {#each [['broadside', 'Broadside'], ['bow', 'Bow on']] as [a, l]}
                      <button class:on={gAspect === a} on:click={() => (gAspect = a)}>{l}</button>
                    {/each}
                  </div>
                  <label class="fld"><span>HP (MJ)</span>
                    <input type="number" min="1" step="500" placeholder={num(gun.hp_rate)} bind:value={gHp} />
                  </label>
                  {#if gun.batteries.length > 1}
                    <div class="seg">
                      {#each gun.batteries as b}
                        <button class:on={gun.battery.id === b.id} on:click={() => (gBattery = b.id)}>{b.label}</button>
                      {/each}
                    </div>
                  {/if}
                </div>
                <div class="tbl-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Range</th>
                        <th class="r">Fluence / ch</th>
                        <th class="r">Counted</th>
                        <th class="r">All {gun.battery.channels} (hull / cit)</th>
                        <th class="r">Hits (cit)</th>
                        <th class="r">Exp / salvo</th>
                        <th class="r">Salvos to kill</th>
                        <th class="r">Time</th>
                        <th>1 ch still takes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {#each gun.rows as r, i}
                        <tr class:band={i % 2} class:hl={r.mark}>
                          <td class="nw"><b>{num(r.km)} km</b>{#if r.mark} <i class="mk-note">{r.mark}</i>{/if}</td>
                          <td class="r">{sig(r.fluence_mjm2)} <small class="dim">MJ/m²</small></td>
                          <td class="r">{r.share >= 0.001 ? `${num(r.share * 100, r.share >= 0.1 ? 0 : 1)}%` : '~0'}</td>
                          <td class="r">{sig(r.all_hull_mj)} / {sig(r.all_citadel_mj)} <small class="dim">MJ</small></td>
                          <td class="r">{num(r.hits, 1)} <span class="dim">({num(r.citadel, 1)})</span></td>
                          <td class="r">{sig(r.mean_mj)} <small class="dim">MJ</small></td>
                          <td class="r strong">{salvosText(r.salvos)}</td>
                          <td class="r">{r.salvos != null && r.salvos <= 1e6 ? span(r.time_s) : '—'}</td>
                          <td>
                            {#each takeItems(r.takes) as tk}
                              <i class="pill {tk.st}">{tk.label}</i>
                            {:else}
                              <span class="dim">nothing</span>
                            {/each}
                          </td>
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                </div>
                <p class="note">
                  Against {gun.target === cls.id ? 'her own class' : `a ${reg.classes.find((c) => c.id === gun.target)?.name ?? gun.target}`}, {gAspect === 'broadside' ? 'broadside' : 'bow on'} ({num(gun.presented_m)} m presented), unmoving, wings spread. Hull open threshold {num(gun.open_mjm2, 1)} MJ/m²; citadel factor {num(gun.citadel_factor, 1)}×.
                </p>
              </section>
            {/if}

            {#if spreadOf}
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Concentrate vs. Spread</span><span class="hint">One {spreadOf.assembly}: reach per spot (km) before wall</span></div>
                <table>
                  <thead><tr><th>Effect</th>{#each spreadOf.spread.spots as n}<th class="r">{n} spot{n > 1 ? 's' : ''} of {spreadOf.spread.channels / n}</th>{/each}</tr></thead>
                  <tbody>
                    {#each spreadOf.spread.rows as r, i}
                      <tr class:band={i % 2}><td>{r.label}</td>{#each r.km as km, j}<td class="r" class:strong={j === r.km.length - 1}>{km >= 100000 ? '>100,000' : num(km)}</td>{/each}</tr>
                    {/each}
                  </tbody>
                </table>
                <p class="note">Groups of a few land about a spot apart and gain little against hulls; concentrating the whole stack maximizes hull fluence.</p>
              </section>
            {/if}

            {#if cls.batteries.length}
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Batteries</span><span class="hint">Engagement range first · parts.toml &amp; assemblies.toml</span></div>
                <div class="bats">
                  {#each [...cls.batteries].sort((a, b) => b.focus - a.focus) as b}
                    <div class="bat" class:focus={b.focus}>
                      <header>
                        <span class="mk lg">{b.mark}</span>
                        <div>
                          <div class="bat-top"><h3>{b.label}</h3>{#if b.focus}<i class="pill f">focus</i>{/if}</div>
                          <span class="bat-as">{b.assembly ?? b.kind}</span>
                        </div>
                        <div class="eng">
                          <b class:blank={!b.engage}>{engage(b)}</b>{#if b.engage}<small>km</small>{/if}
                          <i>{b.engage?.how ?? 'engagement range not stated'}</i>
                        </div>
                      </header>
                      <dl class="kv compact">
                        {#each b.figures as r, i}<div class="kv-r" class:band={i % 2}><dt>{r.label}</dt><dd class:blank={r.text === '—'}>{row(r)}</dd></div>{/each}
                        {#each Object.entries(b.reach_km ?? {}) as [what, km], i}<div class="kv-r" class:band={(b.figures.length + i) % 2}><dt>{what}</dt><dd>{num(km)} km</dd></div>{/each}
                      </dl>
                      {#if b.fire}<p class="note">{b.fire}</p>{/if}
                      {#if b.arrangement}<p class="note">{b.arrangement}</p>{/if}
                      {#if b.notes}<p class="note">{b.notes}</p>{/if}
                    </div>
                  {/each}
                </div>
              </section>
            {/if}

            {#if cls.point_defence.length}
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Point Defence</span></div>
                <table>
                  <thead><tr><th>Bearing</th><th class="r">Range</th><th class="r">Kills / s</th></tr></thead>
                  <tbody>
                    {#each cls.point_defence as p, i}<tr class:band={i % 2}><td>{p.bearing}</td><td class="r">{num(p.at_km)} km</td><td class="r strong">{q(p.kills_per_s, '/s')}</td></tr>{/each}
                  </tbody>
                </table>
              </section>
            {/if}
            {#if !cls.batteries.length && !cls.reach.length && !cls.point_defence.length}<p class="empty">No armament stated yet.</p>{/if}

          <!-- ============================== 04 SYSTEMS ============================== -->
          {:else if tab === 'systems'}
            <div class="two-grid">
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Hull &amp; Particulars</span></div>
                {#if cls.hull.length}
                  <dl class="kv">
                    {#each cls.hull as r, i}<div class="kv-r" class:band={i % 2}><dt>{r.label}</dt><dd class:blank={r.blank}>{row(r)}</dd></div>{/each}
                  </dl>
                {:else}<p class="empty">No particulars stated yet.</p>{/if}
              </section>

              <div class="col">
                {#each [['Endurance', cls.endurance], ['Combat Systems', cls.combat], ['Tending & Logistics', cls.tending]] as [title, rows]}
                  {#if rows.length}
                    <section class="panel-sec">
                      <div class="sec-h"><span><b>//</b>{title}</span></div>
                      <dl class="kv">
                        {#each rows as r, i}<div class="kv-r" class:band={i % 2}><dt>{r.label}</dt><dd class:blank={r.blank}>{row(r)}</dd></div>{/each}
                      </dl>
                    </section>
                  {/if}
                {/each}
              </div>
            </div>

          <!-- ============================== 05 SENSORS ============================== -->
          {:else if tab === 'sensors'}
            {@const S = cls.sensing}
            <section class="panel-sec">
              <div class="sec-h"><span><b>//</b>Simulated Sensor Suite</span><span class="hint">Passive reach scales as √P · parts.toml &amp; rules.toml</span></div>
              {#if S?.suite.length}
                <div class="tbl-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Sensor</th>
                        <th>Mounted as</th>
                        <th class="r">Cones</th>
                        <th class="r">Revisit</th>
                        {#each AGAINST as [what, mw]}<th class="r">{what} ({mw >= 1000 ? `${num(mw / 1000)} GW` : `${mw} MW`})</th>{/each}
                      </tr>
                    </thead>
                    <tbody>
                      {#each S.suite as s, i}
                        <tr class:band={i % 2} title={s.notes}>
                          <td class="strong">{s.name}{#if s.active}<i class="pill c">active</i>{/if}</td>
                          <td>{#each s.mounted as m, k}{k ? ' · ' : ''}{m.as}{s.mounted.length > 1 ? ` (${m.cones})` : ''}{/each}</td>
                          <td class="r">{s.cones} × {num(s.cone_deg)}°</td>
                          <td class="r">{sweep(s)}</td>
                          {#if s.active}
                            <td class="r" colspan="3">any hull to <b>{far(s.km)}</b> · ping emits {num(s.emit_mw)} MW{s.emit_est ? ' (est.)' : ''}</td>
                          {:else}
                            {#each AGAINST as [, mw]}<td class="r">{reachAt(s, mw)}</td>{/each}
                          {/if}
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                </div>
                {#each S.suite.filter((s) => s.notes) as s}<p class="note"><b>{s.name}</b>: {s.notes}</p>{/each}
              {:else}<p class="empty">No sensors the simulation sweeps.</p>{/if}
              {#if S?.unsimulated.length}
                <p class="note">Not swept yet: {S.unsimulated.map((u) => `${u.as} (${u.name})`).join(', ')}</p>
              {/if}
            </section>

            <div class="two-grid">
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Emission Signature</span><span class="hint">astrum/signature.py</span></div>
                {#if S?.gives_off}
                  <dl class="kv">
                    <div class="kv-r"><dt>Radiators (spread)</dt><dd>{num(S.gives_off.warm_mw, 1)} MW</dd></div>
                    <div class="kv-r band"><dt>Store emptying</dt><dd>{num(S.gives_off.store_emptying_mw, 1)} MW</dd></div>
                    {#if S.gives_off.cold_mw != null}
                      <div class="kv-r"><dt>Wings folded (cold)</dt><dd>{num(S.gives_off.cold_mw, 2)} MW · up to {num(S.gives_off.cold_h)} h</dd></div>
                    {:else}
                      <div class="kv-r"><dt>Wings</dt><dd class="dim">fixed: always radiating</dd></div>
                    {/if}
                    <div class="kv-r band"><dt>Plume (max, astern)</dt><dd>{d ? simValue(d.jet_pw, 'PW', 2) : '—'}</dd></div>
                    {#each S.suite.filter((s) => s.active) as s, i}
                      <div class="kv-r" class:band={i % 2 === 1}><dt>Active ping ({s.name})</dt><dd>{num(s.emit_mw)} MW{s.emit_est ? ' (est.)' : ''}</dd></div>
                    {/each}
                  </dl>
                {:else}<p class="empty">Not yet stated.</p>{/if}
              </section>

              <div class="col">
                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>Track Classification &amp; Relay</span></div>
                  <dl class="kv">
                    <div class="kv-r"><dt><i class="st-no">01</i> Detected</dt><dd>seen once</dd></div>
                    <div class="kv-r band"><dt><i class="st-no">02</i> Tracked</dt><dd>seen again within {num(S.rules.hold_s / 60)} min</dd></div>
                    <div class="kv-r"><dt><i class="st-no">03</i> Classified</dt><dd>plume {S.rules.classify}× threshold or active return; class in journal</dd></div>
                    <div class="kv-r band"><dt><i class="st-no">04</i> Identified</dt><dd>hull &amp; rads {S.rules.identify}× threshold; friend always</dd></div>
                    <div class="kv-r"><dt>Lost / Old track</dt><dd>missed {S.rules.lost} sweeps / {num(S.rules.hold_s / 60)} min</dd></div>
                    <div class="kv-r band"><dt>Relay path</dt><dd>{S.relay.vigil ? `Vigil direct to flagship at ${S.relay.fast} c` : `leader at ${S.relay.slow} c (up at ${S.relay.fast} c), or Vigil`}</dd></div>
                  </dl>
                </section>
                {#if cls.sensors.length}
                  <section class="panel-sec">
                    <div class="sec-h"><span><b>//</b>Stated in Canon Docs</span></div>
                    <dl class="kv">
                      {#each cls.sensors as s, i}<div class="kv-r" class:band={i % 2}><dt>{s.what}</dt><dd>{s.reach}</dd></div>{/each}
                    </dl>
                  </section>
                {/if}
              </div>
            </div>

          <!-- ============================== 06 LORE ============================== -->
          {:else if tab === 'lore'}
            <div class="two-grid">
              <div class="col">
                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>Taxonomy &amp; Identity</span></div>
                  <p class="prose">{cls.summary || '—'}</p>
                  {#if cls.genus || cls.epithet}
                    <div class="etym">
                      {#if cls.genus}
                        <div class="et-card">
                          <span class="klb">Genus · the body</span>
                          <b>{cls.genus.word}</b>
                          <i>{cls.genus.meaning}</i>
                        </div>
                      {/if}
                      {#if cls.epithet}
                        <div class="et-card">
                          <span class="klb">Epithet · the vocation</span>
                          <b>{cls.epithet.word}</b>
                          <i>{cls.epithet.meaning}</i>
                        </div>
                      {/if}
                    </div>
                  {/if}
                </section>

                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>Service History</span></div>
                  <dl class="kv">
                    {#if cls.body}<div class="kv-r"><dt>Body</dt><dd>{cls.body}</dd></div>{/if}
                    {#if cls.places.length}<div class="kv-r band"><dt>Theaters</dt><dd>{cls.places.join(', ')}</dd></div>{/if}
                    {#if cls.history.built_as}<div class="kv-r"><dt>Built as</dt><dd>{cls.history.built_as}</dd></div>{/if}
                    {#if cls.history.serves_as}<div class="kv-r band"><dt>Serves as</dt><dd>{cls.history.serves_as}</dd></div>{/if}
                    {#if cls.history.refit}<div class="kv-r"><dt>Refit</dt><dd>{cls.history.refit}</dd></div>{/if}
                  </dl>
                  {#each cls.history.notable ?? [] as n}<p class="note">· {n}</p>{/each}
                </section>
              </div>

              <div class="col">
                <section class="panel-sec accent-fuchsia">
                  <div class="sec-h"><span><b>//</b>Classis Allocation &amp; Provenance</span></div>
                  <div class="alloc">
                    <b>{cls.in_classis ? num(v(cls.in_classis)) : '—'}</b>
                    <div>
                      <span class="klb">In a Classis</span>
                      <span class="alloc-sub">{cls.in_classis ? q(cls.in_classis) : 'not yet stated'}{cls.in_classis?.note ? ` · ${cls.in_classis.note}` : ''}</span>
                    </div>
                  </div>
                  <dl class="kv">
                    {#if cls.builder}<div class="kv-r"><dt>Builder</dt><dd>{cls.builder}</dd></div>{/if}
                    {#if cls.old_rating}<div class="kv-r band"><dt>Old Forest rating</dt><dd class:blank={cls.old_rating === '—'}>{cls.old_rating}</dd></div>{/if}
                    {#if cls.successor}<div class="kv-r"><dt>Succeeded by</dt><dd><button class="link" on:click={() => open(cls.successor)}>{cls.successor} ▸</button></dd></div>{/if}
                    {#if cls.derived.successor_of}<div class="kv-r band"><dt>Successor of</dt><dd><button class="link" on:click={() => open(cls.derived.successor_of)}>{cls.derived.successor_of} ▸</button></dd></div>{/if}
                  </dl>
                </section>

                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>{cls.lineage_rules.label ?? 'Lineage'}</span></div>
                  <dl class="kv">
                    {#if cls.lineage_rules.names}<div class="kv-r"><dt>Naming</dt><dd>{cls.lineage_rules.names}</dd></div>{/if}
                    {#if cls.lineage_rules.order}<div class="kv-r band"><dt>Order</dt><dd>{cls.lineage_rules.order}</dd></div>{/if}
                    {#if cls.lineage_rules.design}<div class="kv-r"><dt>Design</dt><dd>{cls.lineage_rules.design}</dd></div>{/if}
                  </dl>
                </section>

                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>{cls.rate_rules.label ?? 'Rate'}</span></div>
                  {#if cls.rate}
                    <dl class="kv">
                      {#if cls.rate_rules.commanded_by}<div class="kv-r"><dt>Commanded by</dt><dd>{cls.rate_rules.commanded_by}</dd></div>{/if}
                      {#if cls.rate_rules.hands}<div class="kv-r band"><dt>Hands</dt><dd>{cls.rate_rules.hands}</dd></div>{/if}
                      {#if cls.rate_rules.covers}<div class="kv-r"><dt>Covers</dt><dd>{cls.rate_rules.covers}</dd></div>{/if}
                    </dl>
                  {:else}<p class="empty">Not yet rated.</p>{/if}
                </section>
              </div>
            </div>

          <!-- ============================== 07 OPEN ============================== -->
          {:else}
            <div class="two-grid">
              <section class="panel-sec">
                <div class="sec-h"><span><b>//</b>Left for the Author</span><span class="hint">{cls.blanks.length} unstated</span></div>
                {#if cls.blanks.length}
                  <dl class="kv">
                    {#each cls.blanks as b, i}<div class="kv-r" class:band={i % 2}><dt>{b}</dt><dd class="blank">—</dd></div>{/each}
                  </dl>
                {:else}<p class="empty">Nothing left open.</p>{/if}
              </section>

              <div class="col">
                {#if cls.prototype?.length}
                  <section class="panel-sec accent-gold">
                    <div class="sec-h"><span><b>//</b>Prototype Overrides</span><span class="hint">{reg.rules.prototype?.file}</span></div>
                    <dl class="kv">
                      {#each cls.prototype as p, i}<div class="kv-r" class:band={i % 2}><dt>{p}</dt><dd class="proto-tag">not canon</dd></div>{/each}
                    </dl>
                  </section>
                {/if}
                <section class="panel-sec">
                  <div class="sec-h"><span><b>//</b>Validation Findings</span><span class="hint">{cls.findings.length}</span></div>
                  {#if cls.findings.length}
                    {#each cls.findings as f}
                      <p class="find {f.level}"><b>{f.level}</b> <code>{f.where}</code>: {f.message}</p>
                    {/each}
                  {:else}<p class="empty">Zero validation findings.</p>{/if}
                  <p class="note">Source: <code>data/ships/classes/{cls.file}</code> · <i>est.</i> marks an estimate; <i>~</i> is approximate.</p>
                </section>
              </div>
            </div>
          {/if}
        </div>
      {/if}
    </section>
  </div>
</div>

<style>
  .reg {
    position: fixed; inset: 0; z-index: 25; color: var(--ink); font-family: var(--mono); font-size: 12px;
    display: flex; flex-direction: column; gap: 12px; padding: 14px 18px 18px;
    background: color-mix(in srgb, var(--void) 44%, transparent);
  }
  button { background: none; border: 0; color: inherit; font: inherit; padding: 0; text-align: left; }
  code { font-family: var(--mono); font-size: 11px; color: var(--cyan); }
  .blank { color: var(--dim) !important; }
  .dim { color: var(--ink-2); }
  .nw { white-space: nowrap; }
  .r { text-align: right; }

  /* ---- top bar ---- */
  .topbar {
    flex: none; display: flex; align-items: center; gap: 14px; padding: 8px 14px;
    --accent: var(--violet);
  }
  .back {
    padding: 4px 10px; border: 1px solid var(--line-strong); border-radius: 3px;
    color: var(--ink-2); font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase;
  }
  .back:hover { color: var(--ink); border-color: var(--fuchsia); background: color-mix(in srgb, var(--fuchsia) 12%, transparent); }
  .crumb { display: flex; align-items: baseline; gap: 6px; font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--dim); }
  .crumb .sl { color: var(--fuchsia); }
  .crumb .lin { color: var(--ink-2); }
  .crumb b { color: var(--ink); font-family: var(--display); font-size: 15px; font-weight: 600; letter-spacing: 0.08em; }
  .meta-r { margin-left: auto; display: flex; align-items: center; gap: 14px; }
  .file { font-size: 10px; color: var(--dim); padding: 2px 7px; border: 1px solid var(--line); border-radius: 2px; }
  .keys { color: var(--dim); font-size: 10px; }
  kbd {
    display: inline-block; min-width: 16px; padding: 0 4px; margin: 0 1px;
    border: 1px solid var(--line-strong); border-radius: 2px; font-family: var(--mono); font-size: 10px;
    text-align: center; color: var(--ink-2);
  }

  /* ---- workspace grid ---- */
  .workspace { flex: 1; min-height: 0; display: grid; grid-template-columns: 286px 1fr; gap: 14px; }

  /* ---- left roster ---- */
  .roster { display: flex; flex-direction: column; min-height: 0; --accent: var(--violet); }
  .roster-head { flex: none; padding: 12px 14px 10px; border-bottom: 1px solid var(--line); }
  .roster-head .strip { margin-bottom: 8px; }
  .search-box { position: relative; display: flex; align-items: center; }
  .search-box input {
    width: 100%; padding: 6px 24px 6px 9px; border-radius: 3px;
    background: color-mix(in srgb, var(--void) 60%, transparent);
    border: 1px solid var(--line-strong); color: var(--ink); font-size: 11px;
  }
  .search-box input::placeholder { color: var(--dim); }
  .search-box input:focus { outline: none; border-color: var(--cyan); }
  .search-box .clr { position: absolute; right: 6px; color: var(--dim); font-size: 14px; padding: 0 4px; }
  .search-box .clr:hover { color: var(--ink); }
  .filters { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 8px; }
  .filters button {
    padding: 2px 7px; font-size: 10px; letter-spacing: 0.08em; text-transform: uppercase;
    border: 1px solid var(--line); border-radius: 2px; color: var(--dim);
  }
  .filters button:hover { color: var(--ink); border-color: var(--line-strong); }
  .filters button.on {
    color: var(--cyan); border-color: color-mix(in srgb, var(--cyan) 55%, transparent);
    background: color-mix(in srgb, var(--cyan) 10%, transparent);
  }
  .scroll { flex: 1; min-height: 0; overflow: auto; }
  .roster .scroll { padding: 8px 10px 14px 12px; }
  .roster h3 {
    margin: 12px 0 4px; padding-bottom: 4px; border-bottom: 1px solid var(--line-strong);
    font-size: 10px; font-weight: 400; letter-spacing: 0.18em; text-transform: uppercase; color: var(--fuchsia);
  }
  .roster h3:first-child { margin-top: 2px; }
  .roster h4 {
    margin: 8px 0 3px; font-size: 10px; font-weight: 400; letter-spacing: 0.12em;
    text-transform: uppercase; color: var(--dim);
  }
  .ship {
    display: grid; grid-template-columns: 28px 1fr auto; grid-template-rows: auto auto;
    column-gap: 8px; align-items: center; width: 100%; padding: 6px 8px; margin: 2px 0;
    border-radius: 3px; border-left: 2px solid transparent;
    background: color-mix(in srgb, var(--ink) 2%, transparent);
  }
  .ship canvas { grid-row: span 2; }
  .ship:hover { background: color-mix(in srgb, var(--violet) 9%, transparent); }
  .ship.on {
    background: color-mix(in srgb, var(--cyan) 10%, transparent);
    border-left-color: var(--cyan);
  }
  .ship .nm { font-family: var(--display); font-weight: 600; font-size: 14px; letter-spacing: 0.03em; color: var(--ink); }
  .ship.on .nm { color: var(--cyan); }
  .ship .tm { grid-column: 2; font-size: 10px; color: var(--dim); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .flag {
    grid-row: 1 / span 2; grid-column: 3; min-width: 18px; padding: 1px 5px;
    font-size: 10px; text-align: center; color: var(--dim); border: 1px solid var(--line); border-radius: 2px;
  }
  .flag.ex { color: var(--pink); border-color: color-mix(in srgb, var(--pink) 60%, transparent); }
  .err { color: var(--pink); margin: 8px 4px; }
  .empty-sm { color: var(--dim); font-size: 11px; margin: 14px 4px; }

  /* ---- right dossier ---- */
  .dossier { display: flex; flex-direction: column; min-height: 0; --accent: var(--cyan); }
  .dossier-head { flex: none; padding: 14px 20px 0; border-bottom: 1px solid var(--line); background: color-mix(in srgb, var(--void) 26%, transparent); }
  .ident-bar { display: flex; align-items: center; gap: 14px; padding-bottom: 12px; }
  .sym {
    flex: none; padding: 6px 8px; border-radius: 3px;
    background: color-mix(in srgb, var(--void) 55%, transparent);
    border: 1px solid var(--line-strong);
  }
  .ident-txt { min-width: 0; flex: 1; }
  .title-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 10px 14px; }
  h1 { margin: 0; font-family: var(--display); font-weight: 600; font-size: 32px; line-height: 1; letter-spacing: 0.03em; }
  .chips { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
  .chips span {
    padding: 2px 8px; font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase;
    border-radius: 2px; border: 1px solid var(--line-strong); color: var(--ink-2);
    background: color-mix(in srgb, var(--ink) 4%, transparent);
  }
  .chips span.hl {
    color: var(--cyan); border-color: color-mix(in srgb, var(--cyan) 55%, transparent);
    background: color-mix(in srgb, var(--cyan) 10%, transparent);
  }
  .chips span.proto { border-style: dashed; border-color: var(--gold); color: var(--gold); }
  .chips.tight { gap: 6px; }
  .subline { margin: 5px 0 0; font-size: 11px; color: var(--dim); }
  .subline b { color: var(--ink-2); font-weight: 400; }
  .subline i { font-style: normal; color: var(--dim); }
  .subline .sep { margin: 0 6px; color: var(--line-strong); }

  /* ---- horizontal tabs ---- */
  .tabs { display: flex; gap: 2px; overflow-x: auto; margin-bottom: -1px; }
  .tabs button {
    display: flex; align-items: center; gap: 6px; padding: 8px 13px 9px;
    border-bottom: 2px solid transparent; color: var(--dim);
    font-size: 11px; letter-spacing: 0.12em; text-transform: uppercase; white-space: nowrap;
  }
  .tabs button:hover { color: var(--ink); background: color-mix(in srgb, var(--violet) 7%, transparent); }
  .tabs button.on { color: var(--ink); border-bottom-color: var(--fuchsia); background: color-mix(in srgb, var(--fuchsia) 8%, transparent); }
  .tabs .no { font-style: normal; font-size: 9px; color: var(--dim); }
  .tabs button.on .no { color: var(--fuchsia); }
  .tabs .badge {
    padding: 0 5px; font-size: 9px; font-weight: 400; border-radius: 2px;
    border: 1px solid var(--line-strong); color: var(--cyan);
  }
  .tabs .badge.warn { border-color: var(--pink); color: var(--pink); }

  /* ---- scrollable body & panels ---- */
  .body { padding: 16px 20px 26px; display: flex; flex-direction: column; gap: 14px; }
  .lead-band { display: flex; flex-direction: column; gap: 6px; }
  .summary { margin: 0; font-size: 13px; line-height: 1.55; color: var(--ink-2); max-width: 78ch; }
  .desig { margin: 0; font-size: 11px; color: var(--dim); display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px; }
  .desig b { color: var(--ink); font-family: var(--display); font-size: 15px; font-weight: 600; }
  .desig small { color: var(--dim); font-size: 10px; }
  .dot-sep { font-style: normal; margin: 0 6px; color: var(--line-strong); }

  .kpi-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(118px, 1fr)); gap: 8px; }
  .kpi-strip.four { grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); }
  .kpi {
    padding: 9px 12px; border-radius: 3px;
    background: color-mix(in srgb, var(--void) 48%, transparent);
    border: 1px solid var(--line); border-left: 2px solid var(--ka, var(--line-strong));
    display: flex; flex-direction: column; gap: 2px;
  }
  .klb { font-size: 9px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--dim); display: flex; align-items: center; gap: 6px; }
  .kval { display: flex; align-items: baseline; gap: 4px; }
  .kval b { font-family: var(--display); font-size: 24px; font-weight: 600; line-height: 1.1; color: var(--ink); }
  .kval small { font-size: 11px; color: var(--ink-2); }
  .ksub { font-size: 10px; color: var(--dim); }

  .ov-grid { display: grid; grid-template-columns: minmax(340px, 1.05fr) minmax(320px, 1fr); gap: 14px; align-items: start; }
  .two-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 14px; align-items: start; }
  .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }

  .panel-sec {
    padding: 12px 14px; border-radius: 3px;
    background: color-mix(in srgb, var(--void) 40%, transparent);
    border: 1px solid var(--line); border-top: 1px solid var(--line-strong);
  }
  .panel-sec.accent-cyan { border-left: 2px solid var(--cyan); }
  .panel-sec.accent-fuchsia { border-left: 2px solid var(--fuchsia); }
  .panel-sec.accent-gold { border-left: 2px dashed var(--gold); }
  .sec-h {
    display: flex; align-items: baseline; justify-content: space-between; gap: 10px;
    margin-bottom: 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line);
    font-size: 10px; letter-spacing: 0.16em; text-transform: uppercase; color: var(--ink-2);
  }
  .sec-h b { color: var(--fuchsia); font-weight: 400; margin-right: 6px; }
  .sec-h .hint { letter-spacing: 0.04em; text-transform: none; color: var(--dim); font-size: 10px; }
  .more { font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--cyan); }
  .more:hover { text-decoration: underline; }

  /* ---- key-value rows ---- */
  dl.kv { margin: 0; display: flex; flex-direction: column; }
  .kv-r { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; padding: 5px 8px; border-bottom: 1px solid color-mix(in srgb, var(--line) 65%, transparent); }
  .kv-r:last-child { border-bottom: 0; }
  .kv-r dt { color: var(--ink-2); font-size: 11px; }
  .kv-r dd { margin: 0; text-align: right; color: var(--ink); font-size: 12px; display: flex; align-items: center; gap: 6px; justify-content: flex-end; }
  dl.kv.compact .kv-r { padding: 4px 8px; }
  .band { background: var(--band); }

  /* ---- pills & status tags ---- */
  .pill {
    display: inline-block; font-style: normal; padding: 1px 6px; border-radius: 2px;
    font-size: 9px; letter-spacing: 0.1em; text-transform: uppercase;
    border: 1px solid var(--line-strong); color: var(--ink-2); margin-right: 3px;
  }
  .pill.f { border-color: color-mix(in srgb, var(--fuchsia) 65%, transparent); color: var(--fuchsia); background: color-mix(in srgb, var(--fuchsia) 10%, transparent); }
  .pill.c { border-color: color-mix(in srgb, var(--cyan) 60%, transparent); color: var(--cyan); background: color-mix(in srgb, var(--cyan) 10%, transparent); }
  .pill.ok { border-color: color-mix(in srgb, var(--ok) 55%, transparent); color: var(--ok); }
  .pill.floor { border-color: color-mix(in srgb, var(--gold) 55%, transparent); color: var(--gold); }
  .pill.bad, .pill.destroyed { border-color: color-mix(in srgb, var(--pink) 65%, transparent); color: var(--pink); }
  .pill.disabled { border-color: color-mix(in srgb, var(--heat) 65%, transparent); color: var(--heat); }
  .pill.damaged { border-color: color-mix(in srgb, var(--gold) 55%, transparent); color: var(--gold); }

  /* ---- overview armament list ---- */
  .arm-list { display: flex; flex-direction: column; gap: 6px; }
  .arm-row {
    display: grid; grid-template-columns: 46px 1fr auto; align-items: center; gap: 10px;
    width: 100%; padding: 7px 10px; border-radius: 3px;
    background: color-mix(in srgb, var(--ink) 3%, transparent);
    border: 1px solid var(--line); border-left: 2px solid var(--line-strong);
  }
  .arm-row:hover { border-color: var(--cyan); background: color-mix(in srgb, var(--cyan) 6%, transparent); }
  .arm-row.focus { border-left-color: var(--fuchsia); background: color-mix(in srgb, var(--fuchsia) 7%, transparent); }
  .mk {
    display: grid; place-items: center; padding: 4px 2px; border-radius: 2px;
    font-family: var(--display); font-weight: 700; font-size: 12px; letter-spacing: 0.08em;
    color: var(--ink); border: 1px solid var(--line-strong);
    background: color-mix(in srgb, var(--void) 60%, transparent);
  }
  .mk.lg { width: 48px; height: 34px; font-size: 13px; }
  .arm-row.focus .mk, .bat.focus .mk { border-color: var(--fuchsia); color: var(--fuchsia); }
  .arm-info { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
  .arm-lb { font-family: var(--display); font-size: 15px; font-weight: 600; color: var(--ink); display: flex; align-items: center; gap: 6px; }
  .arm-as { font-size: 10px; color: var(--dim); }
  .arm-rng { text-align: right; white-space: nowrap; }
  .arm-rng b { font-family: var(--display); font-size: 20px; font-weight: 600; color: var(--ink); }
  .arm-row.focus .arm-rng b { color: var(--fuchsia); }
  .arm-rng small { margin-left: 3px; font-size: 10px; color: var(--dim); }

  /* ---- drive telemetry & derivations ---- */
  .prim-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; }
  .prim-card {
    padding: 10px 12px; border-radius: 3px;
    background: color-mix(in srgb, var(--ink) 3%, transparent);
    border: 1px solid var(--line); display: flex; flex-direction: column; gap: 4px;
  }
  .prim-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
  .pval { font-family: var(--display); font-size: 24px; font-weight: 600; color: var(--ink); line-height: 1.1; }
  .stat-list { display: flex; flex-direction: column; }
  .stat-r { display: grid; grid-template-columns: 1fr auto auto 22px; align-items: center; gap: 8px; padding: 5px 8px; }
  .slb { color: var(--ink-2); font-size: 11px; }
  .ssub { color: var(--dim); font-size: 10px; text-align: right; }
  .stat-r b { font-size: 12px; font-weight: 400; color: var(--ink); text-align: right; }
  .stat-r b.bad { color: var(--pink); }
  .q {
    width: 20px; height: 20px; border-radius: 2px; border: 1px solid var(--line-strong);
    color: var(--dim); display: grid; place-items: center; font-size: 11px; justify-self: end;
  }
  .q:hover, .q.on { border-color: var(--cyan); color: var(--cyan); background: color-mix(in srgb, var(--cyan) 10%, transparent); }
  .why {
    margin: 2px 0 6px; padding: 7px 10px; border-left: 2px solid var(--cyan);
    background: color-mix(in srgb, var(--cyan) 7%, transparent);
    font-size: 11px; line-height: 1.45; color: var(--ink);
  }
  .verdict {
    margin: 10px 0 0; padding: 8px 12px; border-radius: 2px;
    background: var(--band); border-left: 2px solid var(--gold); color: var(--ink-2); font-size: 11px;
  }
  .verdict.ok { border-left-color: var(--ok); }
  .verdict.short { border-left-color: var(--pink); }
  .verdict b { color: var(--ink); margin-right: 6px; }

  /* ---- controls & tables ---- */
  .ctrl-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; margin-bottom: 10px; }
  .ctrl-note { font-size: 11px; color: var(--dim); }
  .ctrl-note b { color: var(--ink); font-weight: 400; }
  .seg { display: flex; flex-wrap: wrap; }
  .seg button {
    padding: 5px 11px; border: 1px solid var(--line-strong); margin-right: -1px;
    background: color-mix(in srgb, var(--void) 50%, transparent); color: var(--ink-2); font-size: 11px;
  }
  .seg button:first-child { border-radius: 3px 0 0 3px; }
  .seg button:last-child { border-radius: 0 3px 3px 0; margin-right: 0; }
  .seg button i { font-style: normal; font-size: 10px; color: var(--dim); margin-left: 4px; }
  .seg button:hover { color: var(--ink); }
  .seg button.on {
    background: color-mix(in srgb, var(--cyan) 16%, transparent);
    border-color: var(--cyan); color: var(--cyan); position: relative; z-index: 1;
  }
  .seg button.on i { color: var(--ink); }
  .fld { display: flex; align-items: center; gap: 6px; font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--dim); }
  .fld select, .fld input {
    padding: 4px 8px; border-radius: 3px;
    background: color-mix(in srgb, var(--void) 65%, transparent);
    border: 1px solid var(--line-strong); color: var(--ink); font: inherit; font-size: 11px; text-transform: none; letter-spacing: 0;
  }
  .fld input { width: 82px; }
  .tbl-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 11px; }
  th {
    text-align: left; font-size: 9px; font-weight: 400; letter-spacing: 0.12em; text-transform: uppercase;
    color: var(--dim); padding: 6px 8px; border-bottom: 1px solid var(--line-strong); white-space: nowrap;
  }
  td { padding: 6px 8px; border-bottom: 1px solid color-mix(in srgb, var(--line) 55%, transparent); }
  td.strong { font-family: var(--display); font-weight: 600; font-size: 14px; color: var(--ink); }
  tr.hl td { box-shadow: inset 0 -1px 0 color-mix(in srgb, var(--cyan) 45%, transparent); }
  tr.cur { background: color-mix(in srgb, var(--fuchsia) 11%, transparent); }
  tr.cur b { color: var(--fuchsia); }
  .pip { display: inline-block; width: 6px; height: 6px; margin-right: 7px; background: var(--fuchsia); transform: rotate(45deg); }
  .mk-note { font-style: normal; font-size: 10px; color: var(--cyan); margin-left: 4px; }

  /* ---- batteries ---- */
  .bats { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 10px; }
  .bat {
    padding: 10px 12px; border-radius: 3px;
    background: color-mix(in srgb, var(--ink) 2.5%, transparent);
    border: 1px solid var(--line); border-left: 2px solid var(--line-strong);
  }
  .bat.focus { grid-column: 1 / -1; border-left-color: var(--fuchsia); background: color-mix(in srgb, var(--fuchsia) 5%, transparent); }
  .bat header { display: flex; align-items: center; gap: 12px; padding-bottom: 8px; margin-bottom: 6px; border-bottom: 1px solid var(--line); }
  .bat-top { display: flex; align-items: center; gap: 8px; }
  .bat h3 { margin: 0; font-family: var(--display); font-size: 16px; font-weight: 600; }
  .bat-as { font-size: 10px; color: var(--dim); }
  .bat .eng { margin-left: auto; text-align: right; }
  .bat .eng b { font-family: var(--display); font-size: 24px; font-weight: 600; color: var(--ink); }
  .bat.focus .eng b { color: var(--fuchsia); }
  .bat .eng small { margin-left: 3px; font-size: 10px; color: var(--dim); }
  .bat .eng i { display: block; font-style: normal; font-size: 10px; color: var(--dim); }
  .bat.focus dl.kv { display: grid; grid-template-columns: 1fr 1fr; column-gap: 24px; }

  /* ---- sensors, lore, open ---- */
  .st-no { font-style: normal; color: var(--fuchsia); font-size: 10px; margin-right: 4px; }
  .prose { margin: 0 0 12px; font-size: 13px; line-height: 1.55; color: var(--ink-2); max-width: 66ch; }
  .etym { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .et-card {
    padding: 9px 11px; border-radius: 3px;
    background: color-mix(in srgb, var(--void) 50%, transparent);
    border: 1px solid var(--line);
  }
  .et-card b { display: block; font-family: var(--display); font-size: 22px; font-weight: 600; color: var(--ink); margin: 2px 0; }
  .et-card i { font-style: normal; font-size: 11px; color: var(--ink-2); }
  .alloc { display: flex; align-items: baseline; gap: 14px; padding: 4px 4px 12px; margin-bottom: 6px; border-bottom: 1px solid var(--line); }
  .alloc b { font-family: var(--display); font-size: 46px; font-weight: 600; line-height: 0.9; color: var(--fuchsia); }
  .alloc-sub { display: block; margin-top: 3px; font-size: 11px; color: var(--ink-2); }
  .link { color: var(--cyan); }
  .link:hover { text-decoration: underline; }
  .proto-tag { color: var(--gold); font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; }
  .find { margin: 6px 0; font-size: 11px; line-height: 1.45; }
  .find b { text-transform: uppercase; font-size: 9px; letter-spacing: 0.12em; margin-right: 6px; }
  .find.error { color: var(--pink); }
  .find.warning { color: var(--warn-text); }
  .note { margin: 8px 0 0; color: var(--dim); font-size: 11px; line-height: 1.45; }
  .empty { color: var(--dim); margin: 12px 0; font-size: 12px; }

  @media (max-width: 980px) {
    .workspace { grid-template-columns: 230px 1fr; }
    .ov-grid { grid-template-columns: 1fr; }
    .keys { display: none; }
  }
</style>
