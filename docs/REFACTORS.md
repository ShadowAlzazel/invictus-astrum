# Refactors

What was measured and done, and how. Figures are sol-demo (154 ships,
four sides) on the owner's machine, 24 October, unless said (18 to 26: 164 ships, the container, 27 October); `docs/SIMULATION.md` "Where the time
goes" has the rest. Compare a change side by side with the code before it, on one machine.

## The plan (27 October)

In this order; each stage is its own module (or block of one), measured before and after with
`tools/bench_flight.py`, and keeps the same answers unless it says. The aim: 1 d/s with fleets moving
and engaged, on the owner's machine (the budget there: about 37 ms of flight a game hour, the
pictures taking the rest of the second).

**A. The AI's look** (the priority). Done 27 October, the same answers (sightings, pictures, orders,
shots, every row; the golden run). Container, 12 game hours, ms, before / after, interleaved:

| case | `catch_up` (the sweep) | its kernel | `side_picture` | `decide` |
|---|---|---|---|---|
| quiet | 115–117 / 105–108 | 66 / 52–53 | – | – |
| the Venus battle | 454–515 / 463–498 | | 826–1,017 / 415–427 | 485–591 / 277–280 |

A1 was first done on every core, and on the owner's machine (Windows) the sweep went from 99 to
255 ms: a parallel loop is dear to start there, and it started once a minute. Taken out: the sweep
is one plain call again, made cheaper by the owner's branch tree and sensor axes when asked (A1
below). What was left as it was: the CAPTAIN's distances per ship (as one array pass their last
bits change, and with them, rarely, which side of a threshold a ship falls); who pings, read off
the whole book each block (`Fleet.pinging_many`, a sixth of the sweep in a quiet 12 h).

1. **The sweep, culled by branch** (`kernels.sweep`, `detect.py`). It is 50–60% of the flight in
   the moving cases, nine tenths of it compiled. A target tests each task force's sphere before its
   formations' (ARCVS: 38 formations in 6), and a ship's sensor axes are made only when a target
   comes to her cones that minute: ARCVS's block 2.0x cheaper, all sides' 1.2x (JADF, whose
   targets are 4–5 AU off, little).
2. **Side pictures by the minute** (20; `detect.Sweeper.arrived`, `pictures.side_picture`). What has
   reached a flagship is made once a side a minute (it gathers an hour of sightings each time
   now), and shared by the CAPTAIN and the map's pictures of that side.
3. **The CAPTAIN's decisions as arrays** (22; `shipai/captain.py`). The conditions (distance,
   envelope, reach, due) over the rows due at once; Python only for the moves between nodes. It
   reads a view made at the front edge (the side picture and the columns it needs, as arrays),
   not the fleet: the boundary D needs.

**B. The timeline ahead** (27). Done 27 October, the same answers (sightings, pictures, orders,
shots, every row; the golden run). In 12 h of the Venus battle (container): no timeline copied (it
was 236 to 472 rows, 0.5–1 s in one block), the whole 2,520–2,817 -> 2,031–2,131 ms; the quiet 12 h
as it was.
1. **Dead leads' rows reused.** A lead given up (her flight over, or lost) gives her row to the
   next once she is older than the timeline's span and the checkpoints' (`LEAD_KEEP_S`, 36 h).
2. **Room sized at the start.** The fleet's rows and 256 more (est.: the battle's lead rows of a
   day and a half), filled once (about 88 MB more a fleet); past it, copied as before.
3. **Who pings, off the ping events alone.** The book keeps its active and passive events apart in
   time order, so `Fleet.pinging` reads those few, not the whole book each block (a quiet 12 h's
   `_block` 16–17 -> 9 ms).

The tests let each fleet's timeline go at its end (`tests/conftest.py`): FastAPI keeps every app's
routes, so the suite's fleets all stayed, and 150 MB each ran it out of memory.

**C. The battle tick** (done)
1. **A setting** (the level's, the host's, as the clock): the engaged ships' tick, 10, 60, 300 or
   600 s (`minerva.toml` `ticks`; 30 s too, the default since the benches: at 10 s a battle at 1 h/s took 1.3 cores); the clock bar's and the lobby's **tick**. Longer
   ticks fire a tick's cycles at once. `merged_s` and `merge_warp` are gone.
2. **Fine ticks for the engaged alone** (19). A piece the AI is due inside is split: the rest
   flown the whole piece first, the ticked rows (`Captain.ticked`, closed over what their flight
   bears on) a tick at a time. TF-3 burning off Mars through 12 h of battle is flown in 72 pieces,
   against 215 (60 s tick) and 2,430 (10 s). The battle itself costs the same: it is the AI and
   the shots at the tick (12 h of it, on this container):

   | tick | before | after | shots | raiders down |
   |---|---|---|---|---|
   | 60 s | 2.04–2.06 s | 2.05–2.10 s | 1,309, the same | 10 |
   | 10 s | 16.3–16.5 s | 16.6–17.0 s | 19,097 → 19,094 | 8 |

   (`Fleet._units` keeps the fleet's units once, a scope a filter of them: kept per scope, it
   thrashed between the split's three, 19.5 s.)
3. **An order in a battle.** The CAPTAIN's later orders to her and to whoever she fights (from the
   order's moment, both sides) are struck and decided again at the front edge, which the run-ahead
   keeps near the clock while ships are engaged (`simhost.front_of`: half a second of wall time, at
   least a tick, against three seconds and a block). Flying them again is cheap (21 rows; 6–12 ms
   to 20 min ahead, 57–86 ms to 3 h); what the front's distance costs is the gap in which they hold.

**C4. The combat loop** (done). The whole of TF-2 (44) at the Venus Raiders, 30 s tick, 12 h
(`tools/bench_flight.py`'s fifth case), on this container:

| | before | after |
|---|---|---|
| TF-2 (44), 12 h | 5.8–6.4 s | 2.1–2.2 s |
| LF-1 (11), 12 h | 2.5–3.0 s | 1.2–1.3 s |
| the fleet's rows at the end | 433 | 165 |
| shots (TF-2) | 7,275 | 681 |

- A ship out of combat goes back to a formation's move as her own order: each return made a
  formation lead of its own (271 rows in 4 h of battle), every row paid for at every tick.
- A ship blind and without radiators is a wreck (as one with her drive and batteries out): light
  could not finish her, and her chasers fired on her for hours (3,240 shots an hour on one).
- Station ships are placed through a split piece once, and pay up to an order first only when it
  is theirs: each tick's fire orders made every station ship take a step of her own.
- The side pictures stay made at each tick (20% of the battle): the sweep's minute could share
  them, at ~10% for a cache; not taken.

What is left of the plan (D, E) and the tables below that were here, numbered as they were, is in
`docs/ROADMAP.md`, with what each needs.

## Done

- **High-warp scaling: F8 sweep spatial grid & F2 non-blocking RunAhead snapshots** (INVA-6, 30
  December): added an adaptive 3D cell grid (16×16×4 for ecliptic-flat fleets, 8×8×8 for 3D)
  over active observer groups inside `kernels.sweep` (`astrum/kernels.py`) with target-branch
  and per-target AABB cell culling, automatic fallback to F7 branch spheres for system-spanning
  bright plumes, and deterministic closest-radar tie-breaking; on synthetic 60-minute sweeps
  (`EXECUTOR-X1`), 500 ships `54.1 → 2.2 ms` (24.3×), 1,000 ships `220.6 → 6.2 ms` (35.6×),
  2,000 ships `796.0 → 17.9 ms` (44.4×), bit-exact against brute force. Decoupled live-level map
  frames from flight (`SimHost._ships_at` with `no_fly` when `RunAhead` drives the level's
  timeline, reading latest flown snapshots without calling `fleet.reach`), narrowed `fleet.lock`
  so `ship_columns` and `flown` dict construction run outside the lock, added `RunAhead.wake()`
  on orders/level clock changes, and skipped redundant `catch_up()` lock acquisition when caught
  up.
  NOTE (2 January): what the `796.0 ms` was measured against is not recorded. Run again on a 4-core
  cloud machine, 2,000 synthetic ships over 60 minutes: brute force `904–918 ms`, the sweep before
  F7 and F8 (`0eeb9e0`) `99–125 ms`, now `16–35 ms` (4–6× over the sweep before, 26–46× over brute force),
  the same sightings as brute force.
- **AI & OrderBook compute reduction plus C1 / C5 / C6 combat upgrades** (INVA-5, 30 December):
  compiled `Fleet.past` (`kernels.timeline_past`), made `SideSweep.summary` fold incrementally
  from `_kept[m - 1]` with sorted `_snap_keys` bisect, trimmed `side_picture` to its 4 used
  kinematic fields, replaced `rng.choice` in `Damage._lands` with bit-exact CDF `searchsorted`
  (~5.6× faster), replaced `np.isin(np.arange(n), scope)` with direct `scope` indexing in
  `_settle`/`_bingo`/`_combat_step`, vectorized `_settle` ETA checks, fast-pathed `"unit"` tracks
  in `_tracks` and single-ship `_units`, keyed `Overseer.standing` by `B._st.ver`, and aligned
  `Overseer.readied` with active attack-move/patrol readiness (`eff_ready`) so non-due ships are
  skipped cleanly. Implemented **C1** (`CombatBook.fire_batch` + batched same-timestamp `FIRE`
  dispatch in `_run`/`_split`/`_mend`), **C6** (`Systems.mark_lit`/`lit_at`, `Place.folded`,
  `Captain.wings` folding onto thermal store under optical fire and unfolding when safe while
  preserving manual stealth `cold` orders), and **C5** (`kernels._track` / `_steer_flyer` target
  thrust feedforward near standoff + quadratic propagation). On `EXECUTOR-X1` (30 s battle tick):
  LF-1 (11) Venus battle `852 → 550 ms` (`1.5 ms/game min`, 10/10 raiders out, 0 ARCVS losses);
  TF-2 (44) Venus battle worst hour `860.9 → 683.6 ms` (10/10 raiders out, 0/44 TF-2 losses,
  55 C6 wing fold/unfold orders); quiet 12 h `272 → 162 ms` (`13.5 ms/game h`).
- **Map frame, timeline & encoder pipeline speedup** (INVA-4, 30 December): compiled `Timeline.at`
  Hermite interpolation + version lookup (`kernels.timeline_at`: `Fleet.picture` `0.34 → 0.04 ms`,
  ~9× faster) and `ship_columns` math + `sig6` (`kernels.ship_figures`, `kernels.sig6_flat`:
  `0.39 → 0.14 ms`, ~2.8× faster); added `_Sorted.ver` and `_w` (wings index) in `astrum/orders.py`
  with version-keyed `Fleet.quarters_at` and `Fleet.pinging` caches; added `zones.magnetopauses`
  (`0.058 → 0.011 ms`); vectorized `bodies_kms`, skipped duplicate `world.resolved` when
  `player == sc.player`, and replaced eager JSON head serialization and `contacts` dict↔ndarray
  round-trips with lazy `pic["head"]` + `Side.place_arrays` in `astrum/simhost.py`; optimized
  `ShipEncoder` diffing (`_diff`), lazy changed-row `_values`, and zero-change `_columns` fast
  paths. On `EXECUTOR-X1` (`tools/bench_tactical.py` & solo frame bench): JSON delta frame
  `2.82–3.0 → 1.7–2.1 ms` (p99 `5.6 → 3.4 ms`, `18.3% → 12.4%` core at 60 fps), binary WebSocket
  frame `2.66 → 1.34 ms` (p99 `7.02 → 1.84 ms`, ~2.0× median / 3.8× p99), with bit-exact wire
  parity (`tests/test_wire.py`, `154.7 / 37.5 KiB`).
- **Server & client transport layer hardening** (INVA-3, 30 December): extracted `World` and pure
  serializers into `astrum/world.py` (`SystemNotFound` handled in `astrum/app.py`) so `simhost.py`
  and the sim child process stay free of FastAPI/Starlette; added thread-safe locking in `World`
  (`_fleet_lock`) and `SimHost` (`_lock` for clocks/shared/sides/dismissed/encoders plus per-conn
  encoder locks); `ProcessSim` rejects all pending futures on child exit/pipe error and shuts down
  its worker pool cleanly; lobby `push()` broadcasts concurrently with per-socket locks and a 5 s
  timeout instead of head-of-line blocking behind a global lock; `send_picture()` drops stale
  in-flight frames on watch switches and logs unexpected errors; `OrderGate._forget()` prunes
  expired `_last` and `_given` entries; proxy-aware `X-Forwarded-Proto` `Secure` cookies; client
  `StateStream` and `LobbySocket` stop reconnecting on `4401`/`4403`, use capped exponential
  backoff, clear timers in `close()`/`watch()`/`reopen()`, defer `/ws` until signed in, skip
  redundant paused static frames on menus, and `encodeURIComponent` all path params.
- **MINERVA combat AI thrashing, effective reach & disarmed benching** (INVA-2, 30 December):
  `turn-to-fire` now slews in-place via `target["turn"]` handled inside `CombatBook._stack`
  (without mutating `Classis.dir` or issuing `coast` + `face` and re-issuing `goto` every tick:
  LF-1 battle `coast` `828 → 0`, `face` `852 → 3`, `goto` `1,042 → 191`, total AI orders
  `6,782 → 1,117`); `Weapon.effective_km` excludes unimplemented `crew`/`crew-kill` effects from AI
  firing/pacing so stacks open fire inside simulated system-damage reach (`38,500` / `18,600 km`,
  keeping canon `reach_km`); disarmed ships (`not weapons[i]`) are benched instead of entering
  combat, ticking at 30 s, or blocking `pick = "spread"` targets, waking on block boundaries when
  damage control restores a battery (`View.next_weapon_back`); `SidePicture.reckoned` adds
  ballistic gravity (`0.5 * g(r) * age²`), fixing ~50–1,400 m relay-delay aiming misses on
  free-falling targets near gravity wells; `OrderBook._q.add` keeps re-derived
  `auto` orders before `ai` orders at equal timestamps for bit-exact checkpoint replays; lazy scalar
  `_holds`, scalar `_fire`, `1.02×` pace margin, and candidate-filtered `Overseer._look`. On
  `EXECUTOR-X1` (30 s tick, 12 h): LF-1 battle `2,472 → 852 ms` (`3,250 ms` before INVA-1, **3.81×**
  overall; 0 ARCVS losses, 9/10 raiders disabled by +71 h); TF-2 (44) `8,023 → 2,836 ms`
  (`11,203 ms` before INVA-1: **3.95×** overall; median hour `948 → 69.9 ms`, worst hour
  `3,025 → 860.9 ms` including map pictures).
- **OrderBook, combat math, sweep branch/revisit culling, arrival-window caching** (F7, 30 December):
  `OrderBook` queues in doubling buffers (O(1) monotonic append, separate stance/quarters indices);
  `CombatBook._geometry` scalar fast path and monotonic log append; `salvo` `@jit` `_envelope` /
  `_count_hits` and scalar 3D `presented`/`offset`; lazy RNG and cached hit tables in `Damage.hit`;
  indexed repairs in `Systems.wear`; target-branch bounding spheres (F7), revisit-aware per-minute
  sensor thresholds, inline `_interp1`, and squared-distance checks in `kernels.sweep`; exact
  arrival-window caching in `Sweeper.arrived`, lean slicing in `Pictures.side_picture`, and
  `Versions.at_rows` in `Fleet.past`. Same shots, sightings, and outcomes. On `EXECUTOR-X1` (30 s
  tick, 12 h): TF-3 toward Sun `482 → 346 ms` (`catch_up` `241 → 107 ms`), LF-1 at Venus
  `3,250 → 2,472 ms`, TF-2 (44) at Venus `11,203 → 8,023 ms` (worst hour `3,025 → 1,818 ms`, median
  `948 → 538 ms`; `_enter` `1,227 → 195 ms`, `CombatBook.fire` `3,963 → 1,489 ms`).
- **Fine ticks for the engaged alone** (19, `37d8456`), **timeline room and leads' rows** (27, `530dfe3`),
  **the CAPTAIN on a view, its conditions as arrays** (22, `babb7db`): the plan's C2, B and A3.
- **The sweep across cores** (28): done and taken out again (`abdb21b`): on Windows a parallel loop
  started once a minute cost 2.5x; the branch cull and sensor axes when asked took its place.
- **Time to target, the reading** (`dev`): the kernel flies on from where a short span ran out instead of again from the start (`state`); the target's knots kept as an array by grid index; the bodies' nodes a window each answer slices. The same answers to the bit, about 2.2× faster (27–39 to 11–18 ms an answer, interleaved runs).
- **Station places, gathered** (`dev`): a station ship placed directly (every one in sol-demo) reads her base row instead of the placement's matrix product, the same bits; the product's own time halved, within the noise of a day's station keeping.

- **The ship AI at the flight's front edge** (`727b9d9`): a step of the flight, its orders at the flight's moment, engaged ships on one tick grid; the 44 h escort fight 13.8 s to 1.4 s, 3 h of battle 17.7 s to 3.5 s.
- **The combat log indexed** (`3354d16`): reload check, last shot and forget no longer read the whole log; at a million shots 22 / 23 / 57 ms to 0.001 / 0.004 / under 0.01 ms.
- **A salvo's spot in closed form** (`d764e20`): 1.07 ms to 29 µs, the same spots to four figures.
- **Systems by state** (`e6fbe58`): lists, not flags; a wreck's sensors cut from the sweep at no cost.
- **Replays cut the same** (`combat`): the AI's moments kept as facts, a station ship's minute samples drawn per grid step (median 676 m, worst 26 km off before, 0.26 m and 0.5 m now), the lists restored in order; a re-fly from a checkpoint gives the same shots.
- **Side pictures, the rest by the minute** (20, `combat`): what a side's picture read of each ship for her sighting kept while it stands (`picture.Readings`), and the hold's sightings read once a minute (`SideSweep.window`); the same to the shot. LF-1's battle at 10 s 2.60 to 2.43 s (side pictures 18.0% to 15.4%; `Fleet.past` 5.2% to 1.7%); TF-2 at 30 s within the noise. A ship's sighting changes once a minute, so five ticks in six at 10 s read nothing anew; the block's looks (every 600 s) read every ship anew and gain nothing. Missiles, rows sighted tick after tick, will be read once a minute each.
- **The version she is on, by stepping back** (30, 12): each row's newest version and each version's one before, so `Versions.at` steps back from the newest past those begun after the moment; the flat lists and their rebuild are gone (863 rebuilds in LF-1's battle, the versions 200 to 8,511 over it). The same answers (182,418 random reads with cuts, old against new). LF-1's battle at 10 s: the fleet's picture 1,501 ms (13.5%) to 517–629 ms (6%); the battle 11.1 s to 8.7–10.6 s. The map (`bench_tactical`, three runs each): its picture 0.3 ms both; an order 6 h behind, 22–30 ms both. Not taken: reading only the rows a side needs; each side shows nearly every row.
- **The OVERSEER** (`combat`): the ship AI split into the OVERSEER (the stepping, the lists), a CAPTAIN a ship (her MINERVA moved on) and MINERVA (data, her machine, her shots apart); proven the same to the shot on four Venus runs before the two changes with it: a tick's shots no new place in her history, and her target out, she goes on to the next at once (the Venus action at 10 s: 10.3 s to 2.4 s).
- **Dazzle and harm** (`combat`): a dazzled sensor spoils her aim while held, light no longer takes masts, her harm (damaged, disabled, destroyed) sent to the map and drawn.

- **Station keeping** (`a014217`, `6f51411`): a place's velocity is its central difference (it was a
  60 s forward difference, 21 m/s off by Io), and a station ship's samples carry the Hermite's
  derivative (they held the block's end velocity, up to 426 m/s off): within a metre and 2 cm/s of
  their places, so pictures read them off the timeline. Gravity for the look-ahead in one call, every
  moment's products batched: a look-ahead 4.9–7.5 → 3.2 ms, the bill unchanged.
- **Bookkeeping** (`0acf9cd`): the timeline's writes one compiled call (`kernels.record`), each
  unit's step another (`kernels.unit_steps`), units kept until a row's mode, lead, order or
  formation changes, targets' knots two hours at a time; pictures rounded in two calls, the encoder
  by column over only what changed (half of 4). A game day 450–501 → 341–405 ms; the map's pictures 15–25% less.
- **The sweep's bound** (`d06c698`): each minute's cones made once; once a ship is seen, groups
  brightest first, and whatever could not see her brighter nor make out more is passed over. The
  compiled sweep with TF-3 under way 48–61 → 19–21 ms a game hour, the same sightings.
- **The relay as a tree** (`81d24dd`): one node a ship, each worked out once a minute in the compiled
  pass that builds the sightings (`kernels.sightings`). The relay and the columns 80 → 11 ms in 12 game hours.
- **Refuel** (`6f51411`): a `refuel` order raises her propellant up to her tanks.
- **8. One home for the picture's switches** (`astrum/switches.py`): one table that `config.toml
  [picture]` is checked against, a map's choice is read through, and the Game tab is drawn from.
- **13. Faction data in one shape** (`astrum/factions.py`): a `Faction` per entry and `Factions`, a
  dict by id, that answers `head`, `owner`, `mine`, `label`, `journal` and `for_map`.
- **1, 3, 9, 11, 14. The sensor sweeper** (`detect.Sweeper`): every side swept every minute as the
  fleet is flown, off the timeline's samples, many minutes in one compiled call; each side's summaries
  as runs of sightings and a whole one every hour; forgotten from a minute an order flies again.

## Why the speedups worked (architecture notes)

Across INVA-1 through INVA-6 the underlying orbital, radiative, and salvo physics barely changed,
yet battle times dropped ~5.9× (LF-1 `3,250 → 550 ms`), worst-hour TF-2 dropped ~4.4×
(`3,025 → 683.6 ms`), binary map frames dropped 2.0× median / 3.8× p99 (`2.66 / 7.02 → 1.34 / 1.84 ms`),
and 2,000-ship sweeps sped up 44.4× (`796 → 17.9 ms`, bit-exact). The gains came from six
computer-architecture and algorithmic levers rather than approximations:

1. **Small-array NumPy dispatch vs. fused compiled loops (memory & cache).** At `n ≈ 164` ships,
   NumPy is dispatch- and allocation-bound rather than arithmetic-bound: every `np.where`, `np.log`,
   or arithmetic operator crosses the Python→C boundary (~1–3 µs) and allocates a fresh heap buffer,
   evicting L1 cache. Fusing 25–40 per-frame NumPy ops into single `@njit(nogil=True)` passes
   (`timeline_at`, `timeline_past`, `ship_figures`, `sig6_flat`) keeps per-ship values in CPU
   registers, walks memory once, and drops the GIL (`Fleet.picture` `0.34 → 0.04 ms`, `ship_columns`
   `0.39 → 0.14 ms`).
2. **Algorithmic complexity ($O(N^2) \to O(N)$, $O(W) \to O(1)$).**
   - *Exact physical broadphase (F7 + F8):* Passive flux obeys $\Phi \le P_{\max} / (4\pi r^2)$,
     so hierarchical branch spheres and an adaptive 3D cell grid (`16×16×4` ecliptic / `8×8×8` 3D)
     cull >95% of observer–target pairs in $O(1)$ per target without losing a single sighting.
   - *Incremental folding:* `SideSweep.summary(m)` folds 1 minute onto `_kept[m - 1]` instead of
     re-folding up to 59 minutes from the last hourly snapshot (`SNAP_MIN`).
   - *Version stamps & direct indexing:* Monotonic `_Sorted.ver` counters replace `tobytes()`
     hashing and linear order-book scans (`quarters_at`, `pinging`, `standing`), and direct `scope`
     indexing replaces `np.isin(np.arange(n), scope)` in `_settle`/`_bingo`/`_combat_step`.
3. **Eliminating serialization round-trips and unused copies.** Live binary map frames previously
   converted `contact_km` (`ndarray → round → list → dict`), ran `json.dumps()` on all 236 contacts,
   discarded that JSON, and converted the dict back to an `ndarray` for `encode.pack()`. Keeping raw
   arrays and materializing JSON lazily removes the entire round-trip on binary streams. Likewise,
   `ShipEncoder` converts only changed rows to Python lists on JSON deltas, and `side_picture` copies
   only the 4 kinematic fields the AI actually reads.
4. **Stopping state-machine work amplification.** Before INVA-2, `turn-to-fire` emitted
   `coast + face + fire` followed by a fresh `goto` on the next tick (`6,782 → 1,117` AI orders),
   each `goto` churning `Versions`, target tracks, and ETA predictions. Before INVA-5, a readiness
   mismatch (`0 != 2`) on attack-moves caused `Overseer.decide` to visit all 44 TF-2 ships every
   30 s (~28,000 no-op visits). Fixing those invariants stopped the AI from manufacturing work.
5. **Amortizing constant per-event overhead.** Same-timestamp `FIRE` orders share kinematics
   (`CombatBook.fire_batch`, C1), and precomputing cumulative probabilities for
   `np.searchsorted(cdf, rng.random(n), side="right")` matches `rng.choice(..., p=probs)` bit-for-bit
   at ~5.6× the speed by skipping per-call probability validation and CDF allocation.
6. **Tail-latency & GIL/lock decoupling (F2).** Perceived browser smoothness depends on p99 jitter.
   Waking `RunAhead` immediately on orders/clock edits (instead of sleeping up to 100 ms), having
   live-level map frames read timeline snapshots without calling `fleet.reach`, and running
   `ship_columns` outside `fleet.lock` cut lock hold times to ~0.1 ms and p99 binary frames from
   `7.02 → 1.84 ms`.

